"""Patient authentication for the NHRS patient API (prefix /api/auth).

* ``POST /api/auth/register`` - patient self-registration through the shared
  ``register_patient()`` rules (age >= 18: National ID required; age < 18: a system-generated
  Unique ID ``UID-<year>-<6 digits>`` is issued and any National ID is ignored). Returns a JWT.
* ``POST /api/auth/login`` - sign in with a National ID or a Unique ID plus password.
* ``get_current_patient`` / ``get_current_patient_header_or_query`` - dependencies that verify
  the HS256 JWT and re-load the patient from the database on every request, so a deleted or
  re-identified account can never keep using an old token.

Token claims: ``sub`` = patient.health_id (NID or Unique ID), ``pid`` = patient.id,
``name`` = full name, ``id_type`` = "NID" or "Unique ID (Under 18)", plus ``iat`` / ``exp``.
"""

import logging
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from fastapi_patient_api.schemas import LoginRequest, RegisterRequest, TokenResponse
from shared.auth_utils import (
    PatientRegistrationError,
    create_access_token,
    decode_access_token,
    lookup_patient_by_health_id,
    register_patient,
    verify_password,
)
from shared.database import get_db, patient_upload_dir
from shared.models import Patient

logger = logging.getLogger("nhrs.api.auth")

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

# auto_error=False: a missing or non-Bearer Authorization header yields None, so the
# dependencies below can answer with one consistent 401 (and fall back to ?token= for files).
bearer_scheme = HTTPBearer(
    auto_error=False,
    bearerFormat="JWT",
    description="HS256 JWT returned by POST /api/auth/login or POST /api/auth/register.",
)

AUTHENTICATE_HEADERS = {"WWW-Authenticate": "Bearer"}
AUTH_REQUIRED_DETAIL = "Authentication required. Send 'Authorization: Bearer <token>'."
INVALID_TOKEN_DETAIL = "Invalid or expired token. Please sign in again."
UNKNOWN_PATIENT_DETAIL = "The patient account for this token no longer exists. Please sign in again."
INVALID_CREDENTIALS_DETAIL = "Invalid National ID / Unique ID or password"
DUPLICATE_PATIENT_DETAIL = "A patient with this National ID, Unique ID or e-mail address is already registered."

# Claims that pin a token to one patient row: 'pid' (Phase II) and the legacy Phase-I 'id'.
PATIENT_ID_CLAIMS = ("pid", "id")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers=dict(AUTHENTICATE_HEADERS),
    )


def _parse_patient_id_claim(value: Any) -> Optional[int]:
    """Return the integer patient id carried by a 'pid'/'id' claim, or None when malformed."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _patient_from_token(token: Optional[str], db: Session) -> Patient:
    """Verify a JWT and return the patient it belongs to; raise 401 otherwise.

    Rejected: missing token; bad signature, malformed or expired token (decode_access_token
    returns None); a 'sub' claim that is not a non-empty string; a 'pid' / legacy 'id' claim
    that does not match the patient row; a subject that matches no patient.
    """
    if token is None or not token.strip():
        raise _unauthorized(AUTH_REQUIRED_DETAIL)

    claims = decode_access_token(token.strip())
    if claims is None:
        raise _unauthorized(INVALID_TOKEN_DETAIL)

    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise _unauthorized(INVALID_TOKEN_DETAIL)

    expected_ids: List[int] = []
    for claim_name in PATIENT_ID_CLAIMS:
        if claim_name in claims:
            parsed = _parse_patient_id_claim(claims[claim_name])
            if parsed is None:
                raise _unauthorized(INVALID_TOKEN_DETAIL)
            expected_ids.append(parsed)

    # Exact match only: the subject is the health_id this server issued, never user input.
    candidates = (
        db.query(Patient)
        .filter(or_(Patient.national_id == subject, Patient.unique_id == subject))
        .order_by(Patient.id.asc())
        .all()
    )
    if not candidates:
        raise _unauthorized(UNKNOWN_PATIENT_DETAIL)

    if expected_ids:
        patient = next(
            (candidate for candidate in candidates if all(candidate.id == pid for pid in expected_ids)),
            None,
        )
        if patient is None:
            raise _unauthorized(INVALID_TOKEN_DETAIL)
        return patient

    if len(candidates) > 1:
        # A token without a patient-id claim cannot be bound to one row unambiguously.
        raise _unauthorized(INVALID_TOKEN_DETAIL)
    return candidates[0]


def get_current_patient(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Patient:
    """Dependency: the patient identified by the 'Authorization: Bearer <JWT>' header."""
    if credentials is None:
        raise _unauthorized(AUTH_REQUIRED_DETAIL)
    return _patient_from_token(credentials.credentials, db)


def get_current_patient_header_or_query(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    token: Optional[str] = Query(
        default=None,
        description=(
            "JWT for clients that cannot send an Authorization header "
            "(inline image viewers, external PDF viewers). The header takes precedence."
        ),
    ),
    db: Session = Depends(get_db),
) -> Patient:
    """Dependency: the patient identified by the Bearer header or, failing that, by ?token=."""
    if credentials is not None:
        return _patient_from_token(credentials.credentials, db)
    return _patient_from_token(token, db)


def _token_response(patient: Patient) -> TokenResponse:
    access_token = create_access_token(
        {
            "sub": patient.health_id,
            "pid": patient.id,
            "name": patient.full_name,
            "id_type": patient.id_type,
        }
    )
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        patient_id=patient.id,
        health_id=patient.health_id,
        id_type=patient.id_type,
        national_id=patient.national_id,
        unique_id=patient.unique_id,
        full_name=patient.full_name,
        is_minor=patient.is_minor,
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new patient account",
    description=(
        "Adults (18 or older) must supply their National ID. For patients under 18 any National ID "
        "is ignored and the server issues a Unique Health ID (UID-<year>-<6 digits>). National ID, "
        "Unique ID and e-mail address must be unique. On success the patient is signed in and the "
        "response carries the JWT plus the assigned health ID."
    ),
    responses={
        400: {"description": "The registration data broke a business rule (e.g. invalid phone or e-mail)"},
        409: {"description": "The National ID / Unique ID or e-mail address is already registered"},
    },
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        patient = register_patient(
            db,
            full_name=payload.full_name,
            date_of_birth=payload.date_of_birth,
            gender=payload.gender,
            email=payload.email,
            password=payload.password,
            national_id=payload.national_id,
            phone=payload.phone,
        )
        db.commit()
    except PatientRegistrationError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT if exc.conflict else status.HTTP_400_BAD_REQUEST,
            detail=" ".join(exc.errors),
        )
    except IntegrityError:
        # Two registrations raced past the duplicate check; the UNIQUE indexes caught it.
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_PATIENT_DETAIL)

    db.refresh(patient)
    try:
        patient_upload_dir(patient.health_id)
    except (OSError, ValueError) as exc:
        # The account is committed; the folder is created again on the first upload anyway.
        logger.warning("Could not create the upload folder for patient %s: %s", patient.health_id, exc)

    logger.info("Registered patient #%s (%s)", patient.id, patient.id_type)
    return _token_response(patient)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Sign in with a National ID or Unique ID",
    description=(
        'Send {"identifier": "<National ID or Unique ID>", "password": "..."}. The legacy '
        'Phase-I body {"national_id": "...", "password": "..."} is accepted as well. '
        "The identifier is matched exactly first, then case-insensitively."
    ),
    responses={401: {"description": INVALID_CREDENTIALS_DETAIL}},
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    patient = lookup_patient_by_health_id(db, payload.identifier)
    if patient is None:
        # Spend the same PBKDF2 work as a real check so response timing does not reveal valid IDs.
        verify_password(payload.password, None)
        raise _unauthorized(INVALID_CREDENTIALS_DETAIL)
    if not verify_password(payload.password, patient.password_hash):
        raise _unauthorized(INVALID_CREDENTIALS_DETAIL)
    return _token_response(patient)
