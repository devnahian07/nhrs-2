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
    "pending_assignment": "Pending Assignment",
    "assigned": "Assigned to Doctor",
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

DIAGNOSTIC_ORDER_STATUSES = ("ordered", "completed")
DIAGNOSTIC_ORDER_STATUS_LABELS = {"ordered": "Ordered", "completed": "Completed"}

SURGERY_URGENCIES = ("elective", "urgent", "emergency")
SURGERY_URGENCY_LABELS = {"elective": "Elective", "urgent": "Urgent", "emergency": "Emergency"}
SURGERY_STATUSES = ("recommended", "scheduled", "completed")
SURGERY_STATUS_LABELS = {"recommended": "Recommended", "scheduled": "Scheduled", "completed": "Completed"}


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

    @property
    def center_type_label(self) -> str:
        return CENTER_TYPE_LABELS.get(self.center_type, self.center_type or "")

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
