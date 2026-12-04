"""Password hashing (PBKDF2-SHA256), HS256 JWT helpers and the patient registration / lookup
logic shared by the Flask staff portal and the FastAPI patient API.

Keeping registration and lookup here guarantees that a patient registered at a clinic desk
and a patient who self-registers in the mobile app go through exactly the same rules:

* age >= 18  -> a National ID (NID) is mandatory;
* age <  18  -> any NID is ignored and a system Unique ID (UID-<year>-<6 digits>) is issued;
* NID, Unique ID and e-mail are unique across all patients (case-insensitive);
* either identifier works for login, clinic intake and pharmacy lookup.
"""

import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import jwt
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash, generate_password_hash

import shared.database  # noqa: F401  (loads .env before the settings below are read)
from shared.database import utcnow
from shared.models import GENDERS, Patient, Staff, calculate_age

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is not set. Define it in the project .env file.")

ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440"))

PASSWORD_HASH_METHOD = "pbkdf2:sha256:600000"
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256
ADULT_AGE = 18

NID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{2,49}$")
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_PATTERN = re.compile(r"^\+?[0-9 ()-]{6,30}$")
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")
# Bangladesh Medical and Dental Council registration: A-12345 (medical) / D-12345 (dental),
# optionally written with the BMDC- prefix.
BMDC_PATTERN = re.compile(r"^(?:BMDC-)?[AD]-\d{4,6}$", re.IGNORECASE)
UNIQUE_ID_PREFIX = "UID"

# Used to spend the same hashing time when a login names an unknown user,
# so response timing does not reveal which IDs exist.
_DUMMY_HASH = generate_password_hash("nhrs-timing-equaliser", method=PASSWORD_HASH_METHOD)


# --------------------------------------------------------------------------- passwords & JWT


def hash_password(plain_password: str) -> str:
    return generate_password_hash(plain_password, method=PASSWORD_HASH_METHOD)


def verify_password(plain_password: str, hashed_password: Optional[str]) -> bool:
    """Constant-work password check; a missing hash still runs one full PBKDF2 computation."""
    if not hashed_password:
        check_password_hash(_DUMMY_HASH, plain_password or "")
        return False
    try:
        return check_password_hash(hashed_password, plain_password or "")
    except (ValueError, TypeError):
        return False


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta is not None else timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    payload = dict(data)
    payload["iat"] = int(now.timestamp())
    payload["exp"] = int(expire.timestamp())
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    """Return the verified claims, or None for an invalid, forged or expired token."""
    try:
        return jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


# --------------------------------------------------------------------------- BMDC registration numbers


def normalize_bmdc_number(raw_value: Optional[str]) -> Optional[str]:
    """Validate a BMDC registration number and return its canonical form, e.g. 'BMDC-A-12345'.

    Accepts 'A-12345', 'D-1234', 'BMDC-A-123456' in any letter case (surrounding spaces ignored).
    Returns None when the value does not match ^(?:BMDC-)?[AD]-\\d{4,6}$.
    """
    value = re.sub(r"\s+", "", str(raw_value or "")).upper()
    if not BMDC_PATTERN.fullmatch(value):
        return None
    if not value.startswith("BMDC-"):
        value = f"BMDC-{value}"
    return value


def bmdc_number_taken(db: Session, canonical_bmdc: str, exclude_staff_id: Optional[int] = None) -> bool:
    """True when another staff account already holds this BMDC number (with or without prefix)."""
    short_form = canonical_bmdc[len("BMDC-"):] if canonical_bmdc.startswith("BMDC-") else canonical_bmdc
    query = db.query(Staff.id).filter(
        or_(func.upper(Staff.bmdc_number) == canonical_bmdc, func.upper(Staff.bmdc_number) == short_form)
    )
    if exclude_staff_id is not None:
        query = query.filter(Staff.id != exclude_staff_id)
    return query.first() is not None


# --------------------------------------------------------------------------- patient identity helpers


def generate_unique_patient_id(db: Session, year: Optional[int] = None) -> str:
    """Allocate a fresh 'UID-<year>-<6 digits>' that collides with no NID or Unique ID."""
    year = year or utcnow().year
    for _attempt in range(1000):
        candidate = f"{UNIQUE_ID_PREFIX}-{year}-{secrets.randbelow(900000) + 100000}"
        clash = (
            db.query(Patient.id)
            .filter(or_(func.upper(Patient.unique_id) == candidate, func.upper(Patient.national_id) == candidate))
            .first()
        )
        if clash is None:
            return candidate
    raise RuntimeError("Unable to allocate a unique patient ID; please retry")


def lookup_patient_by_health_id(db: Session, identifier: Optional[str]) -> Optional[Patient]:
    """Find a patient by National ID or Unique ID (exact match first, then case-insensitive)."""
    value = (identifier or "").strip()
    if not value:
        return None
    patient = db.query(Patient).filter(or_(Patient.national_id == value, Patient.unique_id == value)).first()
    if patient is not None:
        return patient
    upper_value = value.upper()
    return (
        db.query(Patient)
        .filter(or_(func.upper(Patient.national_id) == upper_value, func.upper(Patient.unique_id) == upper_value))
        .order_by(Patient.id.asc())
        .first()
    )


class PatientRegistrationError(ValueError):
    """Raised by register_patient(); ``errors`` lists every problem, ``conflict`` marks duplicates."""

    def __init__(self, errors: List[str], conflict: bool = False):
        super().__init__("; ".join(errors))
        self.errors = list(errors)
        self.conflict = conflict


def register_patient(
    db: Session,
    *,
    full_name: str,
    date_of_birth: str,
    gender: str,
    email: str,
    password: str,
    national_id: Optional[str] = None,
    phone: Optional[str] = None,
    confirm_password: Optional[str] = None,
) -> Patient:
    """Validate and create a patient. Adds and flushes the row; the caller commits.

    Adults (>= 18) must provide a National ID; minors (< 18) get an auto-generated Unique ID and
    any National ID supplied for them is ignored. Raises PatientRegistrationError on failure.
    """
    errors: List[str] = []

    full_name = (full_name or "").strip()
    date_of_birth = (date_of_birth or "").strip()
    gender_input = (gender or "").strip()
    email = (email or "").strip().lower()
    phone = (phone or "").strip() or None
    national_id = (national_id or "").strip().upper() or None
    password = password or ""

    if len(full_name) < 3 or len(full_name) > 100:
        errors.append("Full name must be between 3 and 100 characters.")

    age: Optional[int] = None
    try:
        age = calculate_age(date_of_birth)
        if int(date_of_birth[:4]) < 1900:
            errors.append("Date of birth must be on or after 1900-01-01.")
            age = None
    except ValueError:
        errors.append("Date of birth must be a real past date in YYYY-MM-DD format.")

    gender_value = next((option for option in GENDERS if option.lower() == gender_input.lower()), None)
    if gender_value is None:
        errors.append(f"Gender must be one of: {', '.join(GENDERS)}.")

    if phone and not PHONE_PATTERN.match(phone):
        errors.append("Phone number may contain digits, spaces, +, -, ( and ) only.")

    if not email:
        errors.append("An e-mail address is required (diagnostic reports are delivered by e-mail).")
    elif len(email) > 120 or not EMAIL_PATTERN.match(email):
        errors.append("Please enter a valid e-mail address.")

    if len(password) < MIN_PASSWORD_LENGTH:
        errors.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    elif len(password) > MAX_PASSWORD_LENGTH:
        errors.append(f"Password must be at most {MAX_PASSWORD_LENGTH} characters long.")
    if confirm_password is not None and password != confirm_password:
        errors.append("Password and confirmation do not match.")

    if age is not None:
        if age >= ADULT_AGE:
            if not national_id:
                errors.append("National ID is required for patients aged 18 or older.")
            elif not NID_PATTERN.match(national_id):
                errors.append("National ID must be 3-50 characters: letters, digits and hyphens only.")
            elif national_id.startswith(f"{UNIQUE_ID_PREFIX}-"):
                errors.append("National ID cannot start with 'UID-' (reserved for system-generated Unique IDs).")
        else:
            national_id = None  # minors are identified by a system-generated Unique ID

    if errors:
        raise PatientRegistrationError(errors)

    conflicts: List[str] = []
    if national_id:
        clash = (
            db.query(Patient.id)
            .filter(or_(func.upper(Patient.national_id) == national_id, func.upper(Patient.unique_id) == national_id))
            .first()
        )
        if clash is not None:
            conflicts.append(f"A patient with National ID {national_id} is already registered.")
    if db.query(Patient.id).filter(func.lower(Patient.email) == email).first() is not None:
        conflicts.append(f"The e-mail address {email} is already registered to another patient.")
    if conflicts:
        raise PatientRegistrationError(conflicts, conflict=True)

    patient = Patient(
        national_id=national_id,
        unique_id=None if national_id else generate_unique_patient_id(db),
        full_name=full_name,
        date_of_birth=date_of_birth,
        gender=gender_value,
        phone=phone,
        email=email,
        password_hash=hash_password(password),
    )
    db.add(patient)
    db.flush()
    return patient
