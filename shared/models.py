"""SQLAlchemy ORM models: the single schema shared by the Flask staff portal, the FastAPI
patient API, seed.py and the automated test-suite.

Every model exposes ``to_dict()``; the dictionaries use exactly the field names of the
FastAPI response schemas (fastapi_patient_api/schemas.py) so both apps describe the same
data the same way.
"""

import json
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import List, Optional

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from shared.database import Base, utcnow

# --------------------------------------------------------------------------- vocabularies

ROLES = ("admin", "doctor", "assistant", "pharmacist")
ROLE_LABELS = {
    "admin": "Administrator",
    "doctor": "Doctor",
    "assistant": "Medical Assistant",
    "pharmacist": "Pharmacist",
}

CENTER_TYPES = ("medical_center", "diagnostic_center", "pharmacy")
CENTER_TYPE_LABELS = {
    "medical_center": "Medical Center",
    "diagnostic_center": "Diagnostic Center",
    "pharmacy": "Pharmacy",
}

# Bangladesh working week order, used everywhere a chamber schedule is displayed.
WEEKDAYS = ("Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday")

GENDERS = ("Male", "Female", "Other")

APPOINTMENT_STATUSES = ("pending_assignment", "assigned", "in_consultation", "completed")
APPOINTMENT_STATUS_LABELS = {
    "pending_assignment": "Awaiting Doctor Choice",
    "assigned": "Doctor Booked",
    "in_consultation": "In Consultation",
    "completed": "Completed",
}

RECORD_TYPES = ("prescription", "lab_report", "scan", "diagnostic_image")
RECORD_TYPE_LABELS = {
    "prescription": "Prescription",
    "lab_report": "Lab Report",
    "scan": "Scan",
    "diagnostic_image": "Diagnostic Image",
}
DIAGNOSTIC_RECORD_TYPES = ("lab_report", "scan", "diagnostic_image")

# Notification kinds -> (label, Font Awesome icon for the staff portal).
NOTIFICATION_KINDS = {
    "appointment": ("Appointment", "fa-calendar-check"),
    "consultation": ("Consultation", "fa-stethoscope"),
    "test_order": ("Diagnostic test", "fa-flask"),
    "report": ("Report delivered", "fa-file-medical"),
    "prescription": ("Prescription", "fa-prescription"),
    "surgery": ("Surgery", "fa-kit-medical"),
    "bill": ("Pharmacy bill", "fa-receipt"),
    "account": ("Account", "fa-user-check"),
}
NOTIFICATION_LIST_LIMIT = 100

DIAGNOSTIC_ORDER_STATUSES = ("ordered", "completed")
DIAGNOSTIC_ORDER_STATUS_LABELS = {"ordered": "Ordered", "completed": "Completed"}

SURGERY_URGENCIES = ("elective", "urgent", "emergency")
SURGERY_URGENCY_LABELS = {"elective": "Elective", "urgent": "Urgent", "emergency": "Emergency"}
SURGERY_STATUSES = ("recommended", "scheduled", "completed")
SURGERY_STATUS_LABELS = {"recommended": "Recommended", "scheduled": "Scheduled", "completed": "Completed"}

# Pharmacy shop: catalogue categories, bill statuses and payment methods (prices in paisa: 1 Taka = 100).
PRODUCT_CATEGORIES = ("medicine", "surgical", "medical_device", "personal_care", "other")
PRODUCT_CATEGORY_LABELS = {
    "medicine": "Medicine",
    "surgical": "Surgical Item",
    "medical_device": "Medical Device",
    "personal_care": "Personal Care",
    "other": "Other",
}
PRODUCT_CATEGORY_ICONS = {
    "medicine": "fa-pills",
    "surgical": "fa-syringe",
    "medical_device": "fa-stethoscope",
    "personal_care": "fa-pump-soap",
    "other": "fa-box",
}
STOCK_MOVEMENT_REASONS = ("opening", "restock", "sale", "adjustment", "price_change")
STOCK_MOVEMENT_LABELS = {
    "opening": "Opening stock",
    "restock": "Restock",
    "sale": "Sold",
    "adjustment": "Adjustment",
    "price_change": "Price change",
}
BILL_STATUSES = ("unpaid", "paid")
BILL_STATUS_LABELS = {"unpaid": "Unpaid", "paid": "Paid"}
PAYMENT_METHODS = ("cash", "card", "mobile_banking")
PAYMENT_METHOD_LABELS = {"cash": "Cash", "card": "Card", "mobile_banking": "Mobile banking (bKash/Nagad)"}

# Model Pharmacy licensing requirements: ALL six must be submitted by the owner and verified by an
# administrator before a pharmacy can be approved (and stay approved: see Staff.approval_block_reason).
# (key, label, Font Awesome icon, what is required)
PHARMACY_REQUIREMENTS = (
    (
        "air_conditioning",
        "Air conditioning",
        "fa-snowflake",
        "The sales and storage area is air-conditioned so medicines are kept below 25 \u00b0C.",
    ),
    (
        "cold_chain",
        "Cold chain management",
        "fa-temperature-low",
        "A pharmaceutical refrigerator (2-8 \u00b0C) with a daily temperature log for insulin, vaccines and "
        "other cold-chain products.",
    ),
    (
        "grade_a_pharmacist",
        "Grade-A pharmacist",
        "fa-user-graduate",
        "At least one full-time Grade-A pharmacist: a university graduate with a B.Pharm degree, registered "
        "with the Pharmacy Council of Bangladesh.",
    ),
    (
        "dgda_license",
        "DGDA drug licence",
        "fa-file-shield",
        "A valid drug licence issued by the Directorate General of Drug Administration (DGDA).",
    ),
    (
        "business_documents",
        "Business & tax documents",
        "fa-briefcase",
        "Trade licence and e-TIN certificate (plus the VAT BIN when registered).",
    ),
    (
        "pharmacist_contract",
        "Pharmacist contract",
        "fa-file-signature",
        "A signed employment contract with the Grade-A pharmacist.",
    ),
)
PHARMACY_REQUIREMENT_KEYS = tuple(row[0] for row in PHARMACY_REQUIREMENTS)
PHARMACY_REQUIREMENT_LABELS = {row[0]: row[1] for row in PHARMACY_REQUIREMENTS}
# Supporting documents: kind -> (label, the requirement it proves)
PHARMACY_DOCUMENTS = {
    "dgda_license": ("DGDA drug licence (copy)", "dgda_license"),
    "business": ("Trade licence & e-TIN certificate", "business_documents"),
    "pharmacist_certificate": ("Pharmacist's B.Pharm degree & PCB registration", "grade_a_pharmacist"),
    "pharmacist_contract": ("Signed pharmacist contract", "pharmacist_contract"),
}
PHARMACIST_DEGREES = ("B.Pharm", "B.Pharm (Hons)", "M.Pharm")
COMPLIANCE_STATUS_LABELS = {
    "verified": "Verified",
    "awaiting": "Awaiting verification",
    "missing": "Missing",
    "expired": "Expired",
}


def format_taka(paisa: Optional[int]) -> str:
    """12345 -> 'Tk 123.45' written with the Taka sign (amounts are integer paisa to avoid float rounding)."""
    value = int(paisa or 0)
    sign = "-" if value < 0 else ""
    value = abs(value)
    return f"{sign}৳{value // 100:,}.{value % 100:02d}"


def taka_string(paisa: Optional[int]) -> str:
    """12345 -> '123.45' (plain decimal string for APIs and form inputs)."""
    value = int(paisa or 0)
    sign = "-" if value < 0 else ""
    value = abs(value)
    return f"{sign}{value // 100}.{value % 100:02d}"


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def calculate_age(date_of_birth: str, today: Optional[date] = None) -> int:
    """Whole years between a YYYY-MM-DD date of birth and today (UTC).

    Raises ValueError for malformed dates and for dates in the future.
    """
    born = datetime.strptime(str(date_of_birth or "").strip(), "%Y-%m-%d").date()
    today = today or utcnow().date()
    if born > today:
        raise ValueError("Date of birth cannot be in the future")
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def weekday_sort_key(day_of_week: str) -> int:
    try:
        return WEEKDAYS.index(day_of_week)
    except ValueError:
        return len(WEEKDAYS)


# --------------------------------------------------------------------------- Patient


class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    national_id = Column(String(50), unique=True, index=True, nullable=True)
    unique_id = Column(String(50), unique=True, index=True, nullable=True)
    full_name = Column(String(100), nullable=False)
    date_of_birth = Column(String(20), nullable=False)  # YYYY-MM-DD
    gender = Column(String(20), nullable=False)
    phone = Column(String(30), nullable=True)
    email = Column(String(120), unique=True, index=True, nullable=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    records = relationship(
        "MedicalRecord",
        back_populates="patient",
        cascade="all, delete-orphan",
        order_by=lambda: (MedicalRecord.uploaded_at.desc(), MedicalRecord.id.desc()),
    )
    appointments = relationship(
        "Appointment",
        back_populates="patient",
        cascade="all, delete-orphan",
        order_by=lambda: (Appointment.created_at.desc(), Appointment.id.desc()),
    )
    diagnostic_orders = relationship(
        "DiagnosticOrder",
        back_populates="patient",
        cascade="all, delete-orphan",
        order_by=lambda: (DiagnosticOrder.created_at.desc(), DiagnosticOrder.id.desc()),
    )
    prescription_items = relationship(
        "PrescriptionItem",
        back_populates="patient",
        cascade="all, delete-orphan",
        order_by=lambda: (PrescriptionItem.created_at.desc(), PrescriptionItem.id.asc()),
    )
    pharmacy_bills = relationship(
        "PharmacyBill",
        back_populates="patient",
        order_by=lambda: (PharmacyBill.created_at.desc(), PharmacyBill.id.desc()),
    )
    surgery_orders = relationship(
        "SurgeryOrder",
        back_populates="patient",
        cascade="all, delete-orphan",
        order_by=lambda: (SurgeryOrder.created_at.desc(), SurgeryOrder.id.desc()),
    )

    @property
    def health_id(self) -> Optional[str]:
        """The identifier used for login, intake, pharmacy lookup and the upload folder."""
        return self.national_id or self.unique_id

    @property
    def id_type(self) -> str:
        return "NID" if self.national_id else "Unique ID (Under 18)"

    @property
    def id_label(self) -> str:
        """Short badge text: NID or UID."""
        return "NID" if self.national_id else "UID"

    @property
    def age(self) -> int:
        try:
            return calculate_age(self.date_of_birth)
        except ValueError:
            return 0

    @property
    def is_minor(self) -> bool:
        return self.age < 18

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "health_id": self.health_id,
            "id_type": self.id_type,
            "national_id": self.national_id,
            "unique_id": self.unique_id,
            "full_name": self.full_name,
            "date_of_birth": self.date_of_birth,
            "age": self.age,
            "is_minor": self.is_minor,
            "gender": self.gender,
            "phone": self.phone,
            "email": self.email,
            "created_at": _iso(self.created_at),
        }

    def __repr__(self) -> str:
        return f"<Patient {self.health_id} {self.full_name!r}>"


# --------------------------------------------------------------------------- MedicalCenter


class MedicalCenter(Base):
    __tablename__ = "medical_centers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    center_type = Column(String(30), nullable=False)  # medical_center | diagnostic_center | pharmacy
    address = Column(String(255), nullable=False)
    phone = Column(String(30), nullable=True)
    email = Column(String(120), nullable=True)
    is_approved = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    staff_members = relationship("Staff", back_populates="center", order_by=lambda: Staff.full_name.asc())
    appointments = relationship("Appointment", back_populates="center")
    chambers = relationship("DoctorChamber", back_populates="center")
    compliance = relationship(
        "PharmacyCompliance",
        back_populates="center",
        uselist=False,
        cascade="all, delete-orphan",
        foreign_keys="PharmacyCompliance.center_id",
    )

    @property
    def center_type_label(self) -> str:
        return CENTER_TYPE_LABELS.get(self.center_type, self.center_type or "")

    @property
    def is_pharmacy(self) -> bool:
        return self.center_type == "pharmacy"

    @property
    def compliance_complete(self) -> bool:
        """Pharmacies: all six licensing requirements verified (other facility types: always True)."""
        if not self.is_pharmacy:
            return True
        return self.compliance is not None and self.compliance.is_complete

    @property
    def compliance_problems(self) -> List[str]:
        """Pharmacies: labels of the requirements that are not verified yet (empty when complete)."""
        if not self.is_pharmacy:
            return []
        if self.compliance is None:
            return [label for _key, label, _icon, _text in PHARMACY_REQUIREMENTS]
        return self.compliance.open_requirement_labels

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "center_type": self.center_type,
            "center_type_label": self.center_type_label,
            "address": self.address,
            "phone": self.phone,
            "email": self.email,
            "is_approved": bool(self.is_approved),
            "created_at": _iso(self.created_at),
        }

    def __repr__(self) -> str:
        return f"<MedicalCenter #{self.id} {self.name!r} ({self.center_type})>"


# --------------------------------------------------------------------------- PharmacyCompliance


class PharmacyCompliance(Base):
    """Licensing details of a pharmacy (one row per pharmacy) and the administrator's verification.

    A requirement is *submitted* when the owner has provided everything it needs (facts and the
    supporting document), and *verified* when an administrator has checked it. A pharmacy can only
    be approved, and its owner can only sign in, while all six requirements are submitted and
    verified and the DGDA drug licence has not expired.
    """

    __tablename__ = "pharmacy_compliance"

    id = Column(Integer, primary_key=True, index=True)
    center_id = Column(Integer, ForeignKey("medical_centers.id"), unique=True, index=True, nullable=False)

    has_air_conditioning = Column(Boolean, default=False, nullable=False)
    air_conditioning_details = Column(String(200), nullable=True)
    has_cold_chain = Column(Boolean, default=False, nullable=False)
    cold_chain_details = Column(String(200), nullable=True)

    pharmacist_name = Column(String(100), nullable=True)
    pharmacist_degree = Column(String(30), nullable=True)
    pharmacist_university = Column(String(150), nullable=True)
    pcb_registration_number = Column(String(30), nullable=True)
    pharmacist_full_time = Column(Boolean, default=False, nullable=False)

    dgda_license_number = Column(String(60), nullable=True)
    dgda_license_expiry = Column(String(10), nullable=True)  # YYYY-MM-DD

    trade_license_number = Column(String(60), nullable=True)
    tin_number = Column(String(12), nullable=True)
    bin_number = Column(String(13), nullable=True)

    contract_start_date = Column(String(10), nullable=True)  # YYYY-MM-DD

    doc_dgda_license = Column(String(500), nullable=True)
    doc_business = Column(String(500), nullable=True)
    doc_pharmacist_certificate = Column(String(500), nullable=True)
    doc_pharmacist_contract = Column(String(500), nullable=True)

    verified_air_conditioning = Column(Boolean, default=False, nullable=False)
    verified_cold_chain = Column(Boolean, default=False, nullable=False)
    verified_grade_a_pharmacist = Column(Boolean, default=False, nullable=False)
    verified_dgda_license = Column(Boolean, default=False, nullable=False)
    verified_business_documents = Column(Boolean, default=False, nullable=False)
    verified_pharmacist_contract = Column(Boolean, default=False, nullable=False)

    review_note = Column(String(500), nullable=True)
    reviewed_by_id = Column(Integer, ForeignKey("staff.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    center = relationship("MedicalCenter", back_populates="compliance", foreign_keys=[center_id])
    reviewed_by = relationship("Staff", foreign_keys=[reviewed_by_id])

    def document_path(self, kind: str) -> Optional[str]:
        return getattr(self, f"doc_{kind}", None) if kind in PHARMACY_DOCUMENTS else None

    @property
    def dgda_expiry_date(self) -> Optional[date]:
        try:
            return datetime.strptime(str(self.dgda_license_expiry or ""), "%Y-%m-%d").date()
        except ValueError:
            return None

    def dgda_expired(self, today: Optional[date] = None) -> bool:
        expiry = self.dgda_expiry_date
        return expiry is not None and expiry < (today or utcnow().date())

    def _submitted(self, key: str) -> bool:
        if key == "air_conditioning":
            return bool(self.has_air_conditioning)
        if key == "cold_chain":
            return bool(self.has_cold_chain)
        if key == "grade_a_pharmacist":
            return bool(
                self.pharmacist_name
                and self.pharmacist_degree in PHARMACIST_DEGREES
                and self.pcb_registration_number
                and self.pharmacist_full_time
                and self.doc_pharmacist_certificate
            )
        if key == "dgda_license":
            return bool(self.dgda_license_number and self.dgda_expiry_date and self.doc_dgda_license)
        if key == "business_documents":
            return bool(self.trade_license_number and self.tin_number and self.doc_business)
        if key == "pharmacist_contract":
            return bool(self.contract_start_date and self.doc_pharmacist_contract)
        return False

    def _detail(self, key: str) -> str:
        if key == "air_conditioning":
            return self.air_conditioning_details or ("Declared" if self.has_air_conditioning else "Not declared")
        if key == "cold_chain":
            return self.cold_chain_details or ("Declared" if self.has_cold_chain else "Not declared")
        if key == "grade_a_pharmacist":
            if not self.pharmacist_name:
                return "No pharmacist given"
            parts = [self.pharmacist_name, self.pharmacist_degree or "degree?", f"PCB {self.pcb_registration_number or '?'}"]
            parts.append("full-time" if self.pharmacist_full_time else "NOT full-time")
            return ", ".join(parts)
        if key == "dgda_license":
            if not self.dgda_license_number:
                return "No licence number"
            return f"{self.dgda_license_number}, valid until {self.dgda_license_expiry or '?'}"
        if key == "business_documents":
            parts = [f"Trade licence {self.trade_license_number or '?'}", f"e-TIN {self.tin_number or '?'}"]
            if self.bin_number:
                parts.append(f"BIN {self.bin_number}")
            return ", ".join(parts)
        if key == "pharmacist_contract":
            return f"Signed, starting {self.contract_start_date}" if self.contract_start_date else "No contract date"
        return ""

    def requirement_rows(self, today: Optional[date] = None) -> List[dict]:
        """One dict per requirement: key, label, icon, description, detail, submitted, verified,
        status ('verified' | 'awaiting' | 'missing' | 'expired'), status_label, documents
        (list of (kind, label, present))."""
        rows = []
        for key, label, icon, description in PHARMACY_REQUIREMENTS:
            submitted = self._submitted(key)
            verified = bool(getattr(self, f"verified_{key}", False))
            if key == "dgda_license" and self.dgda_expired(today):
                status = "expired"
            elif not submitted:
                status = "missing"
            elif not verified:
                status = "awaiting"
            else:
                status = "verified"
            rows.append(
                {
                    "key": key,
                    "label": label,
                    "icon": icon,
                    "description": description,
                    "detail": self._detail(key),
                    "submitted": submitted,
                    "verified": verified,
                    "status": status,
                    "status_label": COMPLIANCE_STATUS_LABELS[status],
                    "documents": [
                        (kind, doc_label, bool(self.document_path(kind)))
                        for kind, (doc_label, requirement) in PHARMACY_DOCUMENTS.items()
                        if requirement == key
                    ],
                }
            )
        return rows

    @property
    def open_requirement_labels(self) -> List[str]:
        return [row["label"] for row in self.requirement_rows() if row["status"] != "verified"]

    @property
    def is_complete(self) -> bool:
        return not self.open_requirement_labels

    @property
    def verified_count(self) -> int:
        return sum(1 for row in self.requirement_rows() if row["status"] == "verified")

    def __repr__(self) -> str:
        return f"<PharmacyCompliance center={self.center_id} complete={self.is_complete}>"


# --------------------------------------------------------------------------- Staff


class Staff(Base):
    __tablename__ = "staff"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(100), nullable=False)
    role = Column(String(20), nullable=False)  # admin | doctor | assistant | pharmacist
    specialty = Column(String(100), nullable=True)
    bmdc_number = Column(String(50), unique=True, index=True, nullable=True)
    qualification = Column(String(150), nullable=True)
    center_id = Column(Integer, ForeignKey("medical_centers.id"), nullable=True)  # primary center
    is_approved = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    center = relationship("MedicalCenter", back_populates="staff_members")
    chambers = relationship(
        "DoctorChamber",
        back_populates="doctor",
        cascade="all, delete-orphan",
        order_by=lambda: DoctorChamber.id.asc(),
    )
    uploaded_records = relationship("MedicalRecord", back_populates="uploaded_by")
    doctor_appointments = relationship(
        "Appointment",
        foreign_keys="Appointment.doctor_id",
        back_populates="doctor",
    )

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role or "")

    @property
    def sorted_chambers(self) -> List["DoctorChamber"]:
        """Chambers in Saturday -> Friday order, then by start time."""
        return sorted(self.chambers, key=lambda chamber: (weekday_sort_key(chamber.day_of_week), chamber.start_time))

    @property
    def approval_block_reason(self) -> Optional[str]:
        """Why this account may not sign in right now, or None when it is fully approved."""
        if not self.is_approved:
            if self.role == "doctor":
                return "Your doctor account (BMDC verification) is pending administrator approval."
            if self.role == "pharmacist":
                return "Your pharmacy account is pending administrator approval."
            return "Your staff account is pending administrator approval."
        if self.center is not None and not self.center.is_approved:
            return (
                f"Your facility ({self.center.name}) is not currently approved. "
                "Please contact the NHRS administrator."
            )
        if self.role == "pharmacist" and (self.center is None or self.center.center_type != "pharmacy"):
            return "Your pharmacy account is not linked to an approved pharmacy."
        if self.role == "pharmacist" and not self.center.compliance_complete:
            return (
                f"{self.center.name} does not meet all Model Pharmacy licensing requirements "
                f"({', '.join(self.center.compliance_problems)}). Please contact the NHRS administrator."
            )
        return None

    @property
    def is_active_account(self) -> bool:
        return self.approval_block_reason is None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "full_name": self.full_name,
            "role": self.role,
            "role_label": self.role_label,
            "specialty": self.specialty,
            "bmdc_number": self.bmdc_number,
            "qualification": self.qualification,
            "center_id": self.center_id,
            "center_name": self.center.name if self.center else None,
            "is_approved": bool(self.is_approved),
            "created_at": _iso(self.created_at),
            "chambers": [chamber.to_dict() for chamber in self.sorted_chambers],
        }

    def __repr__(self) -> str:
        return f"<Staff {self.username} ({self.role})>"


# --------------------------------------------------------------------------- DoctorChamber


class DoctorChamber(Base):
    __tablename__ = "doctor_chambers"

    id = Column(Integer, primary_key=True, index=True)
    doctor_id = Column(Integer, ForeignKey("staff.id"), nullable=False, index=True)
    center_id = Column(Integer, ForeignKey("medical_centers.id"), nullable=False)
    day_of_week = Column(String(15), nullable=False)  # Saturday .. Friday
    start_time = Column(String(20), nullable=False)  # "16:00"
    end_time = Column(String(20), nullable=False)  # "20:00"
    room_or_floor = Column(String(100), nullable=True)
    is_available = Column(Boolean, default=True, nullable=False)

    doctor = relationship("Staff", back_populates="chambers")
    center = relationship("MedicalCenter", back_populates="chambers")

    @property
    def hours_label(self) -> str:
        return f"{self.start_time} - {self.end_time}"

    def to_dict(self) -> dict:
        center = self.center
        return {
            "id": self.id,
            "doctor_id": self.doctor_id,
            "day_of_week": self.day_of_week,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "room_or_floor": self.room_or_floor,
            "is_available": bool(self.is_available),
            "center_id": self.center_id,
            "center_name": center.name if center else None,
            "center_type": center.center_type if center else None,
            "center_address": center.address if center else None,
            "center_phone": center.phone if center else None,
        }

    def __repr__(self) -> str:
        return f"<DoctorChamber doctor={self.doctor_id} {self.day_of_week} {self.hours_label}>"


# --------------------------------------------------------------------------- Appointment


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    center_id = Column(Integer, ForeignKey("medical_centers.id"), nullable=True)
    doctor_id = Column(Integer, ForeignKey("staff.id"), nullable=True)
    assigned_by_id = Column(Integer, ForeignKey("staff.id"), nullable=True)
    symptoms = Column(Text, nullable=False)
    suggested_specialties = Column(Text, nullable=True)  # JSON list of specialty names
    status = Column(String(30), default="pending_assignment", nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    assigned_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    patient = relationship("Patient", back_populates="appointments")
    center = relationship("MedicalCenter", back_populates="appointments")
    doctor = relationship("Staff", foreign_keys=[doctor_id], back_populates="doctor_appointments")
    assigned_by = relationship("Staff", foreign_keys=[assigned_by_id])
    diagnostic_orders = relationship(
        "DiagnosticOrder",
        back_populates="appointment",
        order_by=lambda: DiagnosticOrder.created_at.desc(),
    )

    @property
    def suggested_specialty_list(self) -> List[str]:
        """Decode suggested_specialties (JSON list of names, or list of triage dicts)."""
        if not self.suggested_specialties:
            return []
        try:
            decoded = json.loads(self.suggested_specialties)
        except (TypeError, ValueError):
            return []
        names: List[str] = []
        if isinstance(decoded, list):
            for entry in decoded:
                if isinstance(entry, str) and entry.strip():
                    names.append(entry.strip())
                elif isinstance(entry, dict) and str(entry.get("specialty", "")).strip():
                    names.append(str(entry["specialty"]).strip())
        return names

    @property
    def status_label(self) -> str:
        return APPOINTMENT_STATUS_LABELS.get(self.status, self.status or "")

    @property
    def is_active(self) -> bool:
        return self.status != "completed"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "patient_id": self.patient_id,
            "patient_health_id": self.patient.health_id if self.patient else None,
            "patient_name": self.patient.full_name if self.patient else None,
            "symptoms": self.symptoms,
            "suggested_specialties": self.suggested_specialty_list,
            "status": self.status,
            "status_label": self.status_label,
            "center_id": self.center_id,
            "center_name": self.center.name if self.center else None,
            "doctor_id": self.doctor_id,
            "doctor_name": self.doctor.full_name if self.doctor else None,
            "doctor_specialty": self.doctor.specialty if self.doctor else None,
            "assigned_by_name": self.assigned_by.full_name if self.assigned_by else None,
            "created_at": _iso(self.created_at),
            "assigned_at": _iso(self.assigned_at),
            "completed_at": _iso(self.completed_at),
        }

    def __repr__(self) -> str:
        return f"<Appointment #{self.id} patient={self.patient_id} {self.status}>"


# --------------------------------------------------------------------------- MedicalRecord


class MedicalRecord(Base):
    __tablename__ = "medical_records"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    uploaded_by_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    record_type = Column(String(50), nullable=False)  # prescription | lab_report | scan | diagnostic_image
    description = Column(Text, nullable=False)
    file_path = Column(String(255), nullable=False)
    file_type = Column(String(50), nullable=False)  # verified MIME type
    uploaded_at = Column(DateTime, default=utcnow, nullable=False)
    email_sent = Column(Boolean, default=False, nullable=False)
    email_sent_at = Column(DateTime, nullable=True)
    email_recipient = Column(String(120), nullable=True)

    patient = relationship("Patient", back_populates="records")
    uploaded_by = relationship("Staff", back_populates="uploaded_records")
    blockchain_block = relationship(
        "BlockchainBlock",
        back_populates="record",
        uselist=False,
        cascade="all, delete-orphan",
    )
    prescription_items = relationship(
        "PrescriptionItem",
        back_populates="record",
        cascade="all, delete-orphan",
        order_by=lambda: PrescriptionItem.id.asc(),
    )
    surgery_orders = relationship(
        "SurgeryOrder",
        back_populates="record",
        order_by=lambda: SurgeryOrder.id.asc(),
    )
    fulfilled_orders = relationship(
        "DiagnosticOrder",
        back_populates="result_record",
        foreign_keys="DiagnosticOrder.result_record_id",
    )

    @property
    def record_type_label(self) -> str:
        return RECORD_TYPE_LABELS.get(self.record_type, self.record_type or "")

    @property
    def is_image(self) -> bool:
        return (self.file_type or "").startswith("image/")

    @property
    def is_pdf(self) -> bool:
        return self.file_type == "application/pdf"

    @property
    def filename(self) -> str:
        return PurePosixPath(self.file_path or "").name

    @property
    def uploaded_by_name(self) -> str:
        return self.uploaded_by.full_name if self.uploaded_by else "Unknown staff member"

    @property
    def blockchain_block_index(self) -> Optional[int]:
        return self.blockchain_block.index if self.blockchain_block else None

    @property
    def linked_test_names(self) -> List[str]:
        return [order.test_name for order in self.fulfilled_orders]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "patient_id": self.patient_id,
            "patient_health_id": self.patient.health_id if self.patient else None,
            "uploaded_by_id": self.uploaded_by_id,
            "uploaded_by_name": self.uploaded_by_name,
            "record_type": self.record_type,
            "record_type_label": self.record_type_label,
            "description": self.description,
            "file_path": self.file_path,
            "file_type": self.file_type,
            "uploaded_at": _iso(self.uploaded_at),
            "email_sent": bool(self.email_sent),
            "email_sent_at": _iso(self.email_sent_at),
            "email_recipient": self.email_recipient,
            "blockchain_block_index": self.blockchain_block_index,
            "linked_test_names": self.linked_test_names,
        }

    def __repr__(self) -> str:
        return f"<MedicalRecord #{self.id} {self.record_type}>"


# --------------------------------------------------------------------------- DiagnosticOrder


class DiagnosticOrder(Base):
    __tablename__ = "diagnostic_orders"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    test_name = Column(String(150), nullable=False)
    instructions = Column(Text, nullable=True)
    status = Column(String(30), default="ordered", nullable=False)  # ordered | completed
    result_record_id = Column(Integer, ForeignKey("medical_records.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)

    patient = relationship("Patient", back_populates="diagnostic_orders")
    doctor = relationship("Staff", foreign_keys=[doctor_id])
    appointment = relationship("Appointment", back_populates="diagnostic_orders")
    result_record = relationship("MedicalRecord", back_populates="fulfilled_orders", foreign_keys=[result_record_id])

    @property
    def status_label(self) -> str:
        return DIAGNOSTIC_ORDER_STATUS_LABELS.get(self.status, self.status or "")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "appointment_id": self.appointment_id,
            "patient_id": self.patient_id,
            "doctor_id": self.doctor_id,
            "doctor_name": self.doctor.full_name if self.doctor else None,
            "doctor_specialty": self.doctor.specialty if self.doctor else None,
            "test_name": self.test_name,
            "instructions": self.instructions,
            "status": self.status,
            "status_label": self.status_label,
            "result_record_id": self.result_record_id,
            "created_at": _iso(self.created_at),
            "completed_at": _iso(self.completed_at),
        }

    def __repr__(self) -> str:
        return f"<DiagnosticOrder #{self.id} {self.test_name!r} {self.status}>"


# --------------------------------------------------------------------------- PrescriptionItem


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"

    id = Column(Integer, primary_key=True, index=True)
    record_id = Column(Integer, ForeignKey("medical_records.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    medicine_name = Column(String(150), nullable=False)
    dosage = Column(String(100), nullable=False)
    frequency = Column(String(100), nullable=False)
    duration = Column(String(100), nullable=False)
    instructions = Column(Text, nullable=True)
    is_dispensed = Column(Boolean, default=False, nullable=False)
    dispensed_by_id = Column(Integer, ForeignKey("staff.id"), nullable=True)
    dispensed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    record = relationship("MedicalRecord", back_populates="prescription_items")
    patient = relationship("Patient", back_populates="prescription_items")
    doctor = relationship("Staff", foreign_keys=[doctor_id])
    dispensed_by = relationship("Staff", foreign_keys=[dispensed_by_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "record_id": self.record_id,
            "patient_id": self.patient_id,
            "doctor_id": self.doctor_id,
            "doctor_name": self.doctor.full_name if self.doctor else None,
            "medicine_name": self.medicine_name,
            "dosage": self.dosage,
            "frequency": self.frequency,
            "duration": self.duration,
            "instructions": self.instructions,
            "is_dispensed": bool(self.is_dispensed),
            "dispensed_by_id": self.dispensed_by_id,
            "dispensed_by_name": self.dispensed_by.full_name if self.dispensed_by else None,
            "dispensed_at": _iso(self.dispensed_at),
            "prescribed_at": _iso(self.record.uploaded_at) if self.record else _iso(self.created_at),
            "created_at": _iso(self.created_at),
        }

    def __repr__(self) -> str:
        return f"<PrescriptionItem #{self.id} {self.medicine_name!r} dispensed={self.is_dispensed}>"


# --------------------------------------------------------------------------- SurgeryOrder


class SurgeryOrder(Base):
    __tablename__ = "surgery_orders"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    record_id = Column(Integer, ForeignKey("medical_records.id"), nullable=True)
    procedure_name = Column(String(200), nullable=False)
    urgency = Column(String(30), default="elective", nullable=False)  # elective | urgent | emergency
    notes = Column(Text, nullable=True)
    scheduled_date = Column(String(20), nullable=True)  # YYYY-MM-DD
    status = Column(String(30), default="recommended", nullable=False)  # recommended | scheduled | completed
    created_at = Column(DateTime, default=utcnow, nullable=False)

    patient = relationship("Patient", back_populates="surgery_orders")
    doctor = relationship("Staff", foreign_keys=[doctor_id])
    record = relationship("MedicalRecord", back_populates="surgery_orders")

    @property
    def urgency_label(self) -> str:
        return SURGERY_URGENCY_LABELS.get(self.urgency, self.urgency or "")

    @property
    def status_label(self) -> str:
        return SURGERY_STATUS_LABELS.get(self.status, self.status or "")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "patient_id": self.patient_id,
            "doctor_id": self.doctor_id,
            "doctor_name": self.doctor.full_name if self.doctor else None,
            "doctor_specialty": self.doctor.specialty if self.doctor else None,
            "record_id": self.record_id,
            "procedure_name": self.procedure_name,
            "urgency": self.urgency,
            "urgency_label": self.urgency_label,
            "notes": self.notes,
            "scheduled_date": self.scheduled_date,
            "status": self.status,
            "status_label": self.status_label,
            "created_at": _iso(self.created_at),
        }

    def __repr__(self) -> str:
        return f"<SurgeryOrder #{self.id} {self.procedure_name!r} {self.status}>"


# --------------------------------------------------------------------------- BlockchainBlock


class BlockchainBlock(Base):
    __tablename__ = "blockchain_blocks"

    index = Column(Integer, primary_key=True, autoincrement=False)
    timestamp = Column(DateTime, default=utcnow, nullable=False)
    record_id = Column(Integer, ForeignKey("medical_records.id"), nullable=True, unique=True)
    data_hash = Column(String(64), nullable=False)
    previous_hash = Column(String(64), nullable=False)
    block_hash = Column(String(64), nullable=False)

    record = relationship("MedicalRecord", back_populates="blockchain_block")

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "timestamp": _iso(self.timestamp),
            "record_id": self.record_id,
            "data_hash": self.data_hash,
            "previous_hash": self.previous_hash,
            "block_hash": self.block_hash,
        }

    def __repr__(self) -> str:
        return f"<BlockchainBlock #{self.index} {self.block_hash[:12]}...>"


# --------------------------------------------------------------------------- Pharmacy shop


class PharmacyProduct(Base):
    """One stock-keeping item a pharmacy sells (medicine, surgical item, device...), with its price."""

    __tablename__ = "pharmacy_products"

    id = Column(Integer, primary_key=True, index=True)
    pharmacy_id = Column(Integer, ForeignKey("medical_centers.id"), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    category = Column(String(30), default="medicine", nullable=False)
    generic_name = Column(String(150), nullable=True)
    strength = Column(String(60), nullable=True)  # "500 mg", "5 ml"
    dosage_form = Column(String(60), nullable=True)  # Tablet, Syrup, Box ...
    unit = Column(String(40), default="piece", nullable=False)  # what one quantity means: tablet, strip, box
    manufacturer = Column(String(120), nullable=True)
    sku = Column(String(60), nullable=True)
    unit_price_paisa = Column(Integer, default=0, nullable=False)
    stock_quantity = Column(Integer, default=0, nullable=False)
    reorder_level = Column(Integer, default=10, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    pharmacy = relationship("MedicalCenter")
    movements = relationship(
        "StockMovement",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by=lambda: (StockMovement.created_at.desc(), StockMovement.id.desc()),
    )

    @property
    def category_label(self) -> str:
        return PRODUCT_CATEGORY_LABELS.get(self.category, self.category or "")

    @property
    def category_icon(self) -> str:
        return PRODUCT_CATEGORY_ICONS.get(self.category, "fa-box")

    @property
    def price_label(self) -> str:
        return format_taka(self.unit_price_paisa)

    @property
    def unit_price(self) -> str:
        return taka_string(self.unit_price_paisa)

    @property
    def is_out_of_stock(self) -> bool:
        return (self.stock_quantity or 0) <= 0

    @property
    def is_low_stock(self) -> bool:
        return 0 < (self.stock_quantity or 0) <= (self.reorder_level or 0)

    @property
    def stock_state(self) -> str:
        if self.is_out_of_stock:
            return "out"
        return "low" if self.is_low_stock else "ok"

    @property
    def display_name(self) -> str:
        return " ".join(part for part in (self.name, self.strength) if part)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "pharmacy_id": self.pharmacy_id,
            "name": self.name,
            "display_name": self.display_name,
            "category": self.category,
            "category_label": self.category_label,
            "generic_name": self.generic_name,
            "strength": self.strength,
            "dosage_form": self.dosage_form,
            "unit": self.unit,
            "manufacturer": self.manufacturer,
            "sku": self.sku,
            "unit_price": self.unit_price,
            "unit_price_paisa": self.unit_price_paisa,
            "stock_quantity": self.stock_quantity,
            "reorder_level": self.reorder_level,
            "is_active": bool(self.is_active),
        }

    def __repr__(self) -> str:
        return f"<PharmacyProduct #{self.id} {self.name!r} stock={self.stock_quantity}>"


class StockMovement(Base):
    """Audit trail of every stock change (opening, restock, sale, manual adjustment, price change)."""

    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("pharmacy_products.id"), nullable=False, index=True)
    pharmacy_id = Column(Integer, ForeignKey("medical_centers.id"), nullable=False, index=True)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=True)
    bill_id = Column(Integer, ForeignKey("pharmacy_bills.id"), nullable=True)
    reason = Column(String(20), nullable=False)
    change = Column(Integer, default=0, nullable=False)
    balance_after = Column(Integer, default=0, nullable=False)
    note = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)

    product = relationship("PharmacyProduct", back_populates="movements")
    staff = relationship("Staff")
    bill = relationship("PharmacyBill")

    @property
    def reason_label(self) -> str:
        return STOCK_MOVEMENT_LABELS.get(self.reason, self.reason or "")


class PharmacyBill(Base):
    """A sale to a patient at a pharmacy counter; shown to the patient in the mobile app."""

    __tablename__ = "pharmacy_bills"

    id = Column(Integer, primary_key=True, index=True)
    bill_number = Column(String(40), unique=True, index=True, nullable=True)
    pharmacy_id = Column(Integer, ForeignKey("medical_centers.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    pharmacist_id = Column(Integer, ForeignKey("staff.id"), nullable=True)
    subtotal_paisa = Column(Integer, default=0, nullable=False)
    discount_paisa = Column(Integer, default=0, nullable=False)
    total_paisa = Column(Integer, default=0, nullable=False)
    status = Column(String(20), default="unpaid", nullable=False)  # unpaid | paid
    payment_method = Column(String(30), nullable=True)
    note = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    paid_at = Column(DateTime, nullable=True)

    pharmacy = relationship("MedicalCenter")
    patient = relationship("Patient", back_populates="pharmacy_bills")
    pharmacist = relationship("Staff")
    items = relationship(
        "PharmacyBillItem",
        back_populates="bill",
        cascade="all, delete-orphan",
        order_by=lambda: PharmacyBillItem.id.asc(),
    )

    @property
    def status_label(self) -> str:
        return BILL_STATUS_LABELS.get(self.status, self.status or "")

    @property
    def payment_method_label(self) -> str:
        return PAYMENT_METHOD_LABELS.get(self.payment_method, self.payment_method or "")

    @property
    def total_label(self) -> str:
        return format_taka(self.total_paisa)

    @property
    def subtotal_label(self) -> str:
        return format_taka(self.subtotal_paisa)

    @property
    def discount_label(self) -> str:
        return format_taka(self.discount_paisa)

    @property
    def item_count(self) -> int:
        return sum(item.quantity for item in self.items)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "bill_number": self.bill_number,
            "pharmacy_id": self.pharmacy_id,
            "pharmacy_name": self.pharmacy.name if self.pharmacy else None,
            "pharmacy_address": self.pharmacy.address if self.pharmacy else None,
            "pharmacy_phone": self.pharmacy.phone if self.pharmacy else None,
            "pharmacist_name": self.pharmacist.full_name if self.pharmacist else None,
            "subtotal": taka_string(self.subtotal_paisa),
            "discount": taka_string(self.discount_paisa),
            "total": taka_string(self.total_paisa),
            "subtotal_paisa": self.subtotal_paisa,
            "discount_paisa": self.discount_paisa,
            "total_paisa": self.total_paisa,
            "status": self.status,
            "status_label": self.status_label,
            "payment_method": self.payment_method,
            "payment_method_label": self.payment_method_label or None,
            "note": self.note,
            "created_at": _iso(self.created_at),
            "paid_at": _iso(self.paid_at),
            "items": [item.to_dict() for item in self.items],
        }

    def __repr__(self) -> str:
        return f"<PharmacyBill {self.bill_number} {self.total_label} {self.status}>"


class PharmacyBillItem(Base):
    """One line of a bill. Name and price are snapshots, so later catalogue edits never change a bill."""

    __tablename__ = "pharmacy_bill_items"

    id = Column(Integer, primary_key=True, index=True)
    bill_id = Column(Integer, ForeignKey("pharmacy_bills.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("pharmacy_products.id"), nullable=True)
    prescription_item_id = Column(Integer, ForeignKey("prescription_items.id"), nullable=True, index=True)
    product_name = Column(String(220), nullable=False)
    category = Column(String(30), nullable=False)
    unit = Column(String(40), nullable=False)
    unit_price_paisa = Column(Integer, nullable=False)
    quantity = Column(Integer, nullable=False)
    line_total_paisa = Column(Integer, nullable=False)

    bill = relationship("PharmacyBill", back_populates="items")
    product = relationship("PharmacyProduct")
    prescription_item = relationship("PrescriptionItem")

    @property
    def category_label(self) -> str:
        return PRODUCT_CATEGORY_LABELS.get(self.category, self.category or "")

    @property
    def unit_price_label(self) -> str:
        return format_taka(self.unit_price_paisa)

    @property
    def line_total_label(self) -> str:
        return format_taka(self.line_total_paisa)

    def to_dict(self) -> dict:
        prescribed = self.prescription_item
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_name": self.product_name,
            "category": self.category,
            "category_label": self.category_label,
            "unit": self.unit,
            "unit_price": taka_string(self.unit_price_paisa),
            "quantity": self.quantity,
            "line_total": taka_string(self.line_total_paisa),
            "prescription_item_id": self.prescription_item_id,
            "prescribed_medicine": prescribed.medicine_name if prescribed else None,
            "prescription_record_id": prescribed.record_id if prescribed else None,
        }


# --------------------------------------------------------------------------- live-update version


class LiveState(Base):
    """Single row whose version increases with every committed change (drives live page updates)."""

    __tablename__ = "live_state"

    id = Column(Integer, primary_key=True)
    version = Column(Integer, default=0, nullable=False)


# --------------------------------------------------------------------------- notifications


class Notification(Base):
    """An important update for one patient (shown in the NHRS app) or one staff member (staff
    portal / pharmacy site bell). Exactly one of patient_id / staff_id is set.

    link: for staff a relative portal URL; for patients an app target such as "appointments",
    "records/12", "orders" or "bills/5" (tab[/id]).
    """

    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True, index=True)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=True, index=True)
    kind = Column(String(30), nullable=False)
    title = Column(String(160), nullable=False)
    body = Column(Text, nullable=True)
    link = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    read_at = Column(DateTime, nullable=True)

    @property
    def is_read(self) -> bool:
        return self.read_at is not None

    @property
    def kind_label(self) -> str:
        return NOTIFICATION_KINDS.get(self.kind, (self.kind or "Update", ""))[0]

    @property
    def icon(self) -> str:
        return NOTIFICATION_KINDS.get(self.kind, ("", "fa-bell"))[1]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "kind_label": self.kind_label,
            "title": self.title,
            "body": self.body,
            "target": self.link,
            "created_at": _iso(self.created_at),
            "read": self.is_read,
            "read_at": _iso(self.read_at),
        }

    def __repr__(self) -> str:
        who = f"patient={self.patient_id}" if self.patient_id else f"staff={self.staff_id}"
        return f"<Notification #{self.id} {who} {self.kind}>"
