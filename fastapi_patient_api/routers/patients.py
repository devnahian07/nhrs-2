"""Patient-scoped clinical data for the NHRS mobile app, plus the public facility and doctor
directory (prefix /api).

Data isolation: every patient query is filtered by the id of the patient resolved from the
verified JWT. A record that belongs to another patient yields exactly the same 404 as a record
that does not exist, so record ids cannot be probed.
"""

import hashlib
import json
import logging
from typing import List, Literal, Optional, Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, contains_eager, joinedload, selectinload

from fastapi_patient_api.routers.auth import get_current_patient, get_current_patient_header_or_query
from fastapi_patient_api.schemas import (
    AppointmentResponse,
    BookDoctorRequest,
    MarkNotificationsReadRequest,
    MarkNotificationsReadResponse,
    NotificationFeedResponse,
    NotificationResponse,
    DiagnosticOrderResponse,
    DoctorSuggestion,
    IntegrityVerificationResponse,
    LiveStampResponse,
    MedicalCenterResponse,
    MedicalRecordDetail,
    MedicalRecordSummary,
    PatientProfileResponse,
    PharmacyBillResponse,
    PrescriptionItemResponse,
    SpecialtySuggestion,
    SurgeryOrderResponse,
    SymptomSubmissionRequest,
    SymptomTriageResponse,
)
from shared.blockchain import verify_record
from shared.database import get_db, resolve_storage_path, utcnow
from shared.models import (
    Appointment,
    DiagnosticOrder,
    MedicalCenter,
    MedicalRecord,
    NOTIFICATION_LIST_LIMIT,
    Notification,
    Patient,
    PharmacyBill,
    PharmacyBillItem,
    PrescriptionItem,
    Staff,
    SurgeryOrder,
)
from shared import notifications
from shared.symptom_triage import (
    approved_centers,
    doctor_visit_center,
    is_doctor_listable,
    list_public_doctors,
    suggest_doctors,
)

logger = logging.getLogger("nhrs.api.patients")

router = APIRouter(prefix="/api", tags=["Patient Records"])

VALID_MESSAGE = "Record is authentic and tamper-free."
TAMPERED_PREFIX = "TAMPERING DETECTED!"
RECORD_NOT_FOUND_DETAIL = "Medical record not found"
FILE_NOT_FOUND_DETAIL = "Document file not found"
INVALID_CENTER_DETAIL = "center_id must identify an approved medical center or diagnostic center."
APPOINTMENT_NOT_FOUND_DETAIL = "Appointment not found"
INVALID_DOCTOR_DETAIL = "doctor_id must identify an approved doctor (see /api/doctors)."
BOOKING_CLOSED_DETAIL = "The consultation has already started, so the doctor can no longer be changed."

# Facilities where a patient can be received for symptom intake (pharmacies cannot).
TRIAGE_CENTER_TYPES = ("medical_center", "diagnostic_center")

# Uploads are verified by magic bytes into exactly these types; anything else is never rendered inline.
INLINE_MEDIA_TYPES = frozenset({"application/pdf", "image/jpeg", "image/png"})
FILE_RESPONSE_HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}

# SQLite INTEGER range: larger ids cannot exist and would overflow the driver.
MAX_DATABASE_ID = 2**63 - 1

CenterTypeFilter = Literal["medical_center", "diagnostic_center", "pharmacy"]

_AUTH_RESPONSES = {401: {"description": "Missing, invalid or expired token"}}
_RECORD_RESPONSES = {
    401: {"description": "Missing, invalid or expired token"},
    404: {"description": "No record with this id belongs to the signed-in patient"},
}


# --------------------------------------------------------------------------- helpers


def _valid_database_id(value: int) -> bool:
    return 1 <= value <= MAX_DATABASE_ID


def _get_owned_record(db: Session, record_id: int, patient: Patient) -> MedicalRecord:
    """The record with this id owned by ``patient``; the same 404 for missing and foreign ids."""
    if not _valid_database_id(record_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=RECORD_NOT_FOUND_DETAIL)
    record = (
        db.query(MedicalRecord)
        .filter(MedicalRecord.id == record_id, MedicalRecord.patient_id == patient.id)
        .first()
    )
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=RECORD_NOT_FOUND_DETAIL)
    return record


def _integrity_message(result: dict) -> str:
    """Human-readable outcome of verify_record() for the mobile app's verification sheet."""
    if result.get("valid"):
        return VALID_MESSAGE

    error = result.get("error")
    if error:
        return f"{TAMPERED_PREFIX} {str(error).rstrip('.')}."

    block_index = result.get("block_index")
    block_label = f"block #{block_index}" if block_index is not None else "its blockchain block"
    problems = []
    if result.get("file_intact") is False:
        problems.append(
            f"The document file has been modified: its SHA-256 hash no longer matches the "
            f"fingerprint anchored in {block_label}."
        )
    if result.get("block_intact") is False:
        problems.append(
            f"The header of {block_label} has been altered: its stored hash does not match the recomputed hash."
        )
    if result.get("link_intact") is False:
        problems.append(f"The hash link between {block_label} and the previous block is broken.")
    if not problems:
        problems.append("File content or blockchain block has been altered.")
    return f"{TAMPERED_PREFIX} {' '.join(problems)}"


def _approved_triage_center(db: Session, center_id: int) -> MedicalCenter:
    if not _valid_database_id(center_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_CENTER_DETAIL)
    center = (
        db.query(MedicalCenter)
        .filter(
            MedicalCenter.id == center_id,
            MedicalCenter.is_approved.is_(True),
            MedicalCenter.center_type.in_(TRIAGE_CENTER_TYPES),
        )
        .first()
    )
    if center is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_CENTER_DETAIL)
    return center


def _triage_message(
    patient: Patient,
    appointment: Appointment,
    center: Optional[MedicalCenter],
    suggestions: Sequence[dict],
    fallback_used: bool,
) -> str:
    id_label = "National ID" if patient.national_id else "Unique Health ID"
    specialties = ", ".join(entry["specialty"] for entry in suggestions)
    parts = [
        f"Your symptoms have been recorded as appointment #{appointment.id} ({appointment.status_label}).",
        f"Suggested specialist(s): {specialties}.",
    ]
    parts.append(
        "Choose the doctor you want to see from the list below (or any doctor in the directory)"
        + (f", then visit {center.name} ({center.address})" if center is not None else ", then visit their chamber")
        + f" and show your {id_label} {patient.health_id}."
    )
    if fallback_used:
        parts.append(
            "No approved doctor of the suggested specialties is registered yet, so all approved doctors are listed."
        )
    parts.append("If your symptoms are severe or getting worse, go to the nearest emergency department or call 999.")
    return " ".join(parts)


# --------------------------------------------------------------------------- profile & records


@router.get(
    "/patients/me",
    response_model=PatientProfileResponse,
    summary="My patient profile",
    responses=_AUTH_RESPONSES,
)
def read_my_profile(current_patient: Patient = Depends(get_current_patient)) -> PatientProfileResponse:
    return PatientProfileResponse.model_validate(current_patient)


@router.get(
    "/patients/me/records",
    response_model=List[MedicalRecordSummary],
    summary="My medical records (newest first)",
    responses=_AUTH_RESPONSES,
)
def list_my_records(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> List[MedicalRecordSummary]:
    records = (
        db.query(MedicalRecord)
        .options(joinedload(MedicalRecord.uploaded_by), joinedload(MedicalRecord.blockchain_block))
        .filter(MedicalRecord.patient_id == current_patient.id)
        .order_by(MedicalRecord.uploaded_at.desc(), MedicalRecord.id.desc())
        .all()
    )
    return [MedicalRecordSummary.model_validate(record) for record in records]


@router.get(
    "/patients/me/records/{record_id}",
    response_model=MedicalRecordDetail,
    summary="One of my medical records, with its medicines, surgeries and linked tests",
    responses=_RECORD_RESPONSES,
)
def read_my_record(
    record_id: int,
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> MedicalRecordDetail:
    record = _get_owned_record(db, record_id, current_patient)
    prescription_items = [item for item in record.prescription_items if item.patient_id == current_patient.id]
    surgery_orders = [order for order in record.surgery_orders if order.patient_id == current_patient.id]
    linked_test_names = [order.test_name for order in record.fulfilled_orders if order.patient_id == current_patient.id]
    return MedicalRecordDetail(
        id=record.id,
        patient_id=record.patient_id,
        record_type=record.record_type,
        record_type_label=record.record_type_label,
        description=record.description,
        file_type=record.file_type,
        file_url=f"/api/files/{record.id}",
        uploaded_at=record.uploaded_at,
        uploaded_by_name=record.uploaded_by_name,
        blockchain_block_index=record.blockchain_block_index,
        email_sent=bool(record.email_sent),
        email_sent_at=record.email_sent_at,
        email_recipient=record.email_recipient,
        linked_test_names=linked_test_names,
        prescription_items=[PrescriptionItemResponse.model_validate(item.to_dict()) for item in prescription_items],
        surgery_orders=[SurgeryOrderResponse.model_validate(order.to_dict()) for order in surgery_orders],
    )


@router.get(
    "/patients/me/records/{record_id}/verify",
    response_model=IntegrityVerificationResponse,
    summary="Verify one of my records against the blockchain ledger",
    description=(
        "Re-hashes the stored document (SHA-256 of the raw bytes) and the block header and compares "
        "them with the ledger. valid is true only when the file, the block header and the link to the "
        "previous block are all intact."
    ),
    responses=_RECORD_RESPONSES,
)
def verify_my_record(
    record_id: int,
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> IntegrityVerificationResponse:
    record = _get_owned_record(db, record_id, current_patient)
    result = verify_record(db, record.id)
    return IntegrityVerificationResponse(
        valid=bool(result.get("valid")),
        record_id=record.id,
        block_index=result.get("block_index"),
        stored_data_hash=result.get("stored_data_hash"),
        computed_file_hash=result.get("computed_file_hash"),
        block_hash=result.get("block_hash"),
        previous_hash=result.get("previous_hash"),
        checked_at=result.get("checked_at") or utcnow().isoformat(),
        file_intact=result.get("file_intact"),
        block_intact=result.get("block_intact"),
        link_intact=result.get("link_intact"),
        message=_integrity_message(result),
    )


@router.get(
    "/files/{record_id}",
    response_class=FileResponse,
    summary="Stream the document file of one of my records",
    description=(
        "Authenticate with the Authorization: Bearer header or, for inline image / PDF viewers that "
        "cannot send headers, with the ?token= query parameter. The verified MIME type stored with the "
        "record is used as the response Content-Type."
    ),
    responses={
        200: {
            "description": "The document, served inline",
            "content": {"application/pdf": {}, "image/jpeg": {}, "image/png": {}},
        },
        401: {"description": "Missing, invalid or expired token"},
        404: {"description": "No record with this id belongs to the signed-in patient, or its file is missing"},
    },
)
def download_my_file(
    record_id: int,
    current_patient: Patient = Depends(get_current_patient_header_or_query),
    db: Session = Depends(get_db),
) -> FileResponse:
    record = _get_owned_record(db, record_id, current_patient)
    try:
        absolute_path = resolve_storage_path(record.file_path)
    except (ValueError, OSError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=FILE_NOT_FOUND_DETAIL)
    if not absolute_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=FILE_NOT_FOUND_DETAIL)

    if record.file_type in INLINE_MEDIA_TYPES:
        media_type, disposition = record.file_type, "inline"
    else:
        logger.warning("Record #%s has unexpected file type %r; serving as a download", record.id, record.file_type)
        media_type, disposition = "application/octet-stream", "attachment"

    return FileResponse(
        path=str(absolute_path),
        media_type=media_type,
        filename=absolute_path.name,
        content_disposition_type=disposition,
        headers=dict(FILE_RESPONSE_HEADERS),
    )


# --------------------------------------------------------------------------- symptom triage & care


@router.post(
    "/patients/me/symptoms",
    response_model=SymptomTriageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit my symptoms: specialty triage, matching doctors and a pending appointment",
    description=(
        "Runs the deterministic symptom triage (a Pediatrician is always suggested first for patients "
        "under 18), lists approved doctors of the suggested specialties with their BMDC number and "
        "daily chamber schedule, and saves an Appointment with status pending_assignment (awaiting the "
        "patient's doctor choice: POST /api/patients/me/appointments/{id}/doctor). No doctor is ever "
        "assigned automatically. The optional center_id must be an approved medical or diagnostic center."
    ),
    responses={
        400: {"description": "center_id is not an approved medical or diagnostic center"},
        401: {"description": "Missing, invalid or expired token"},
    },
)
def submit_symptoms(
    payload: SymptomSubmissionRequest,
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> SymptomTriageResponse:
    center = _approved_triage_center(db, payload.center_id) if payload.center_id is not None else None

    triage = suggest_doctors(db, payload.symptoms, current_patient.age)
    suggestions = triage["suggested_specialties"]
    fallback_used = bool(triage["fallback_used"])

    appointment = Appointment(
        patient_id=current_patient.id,
        center_id=center.id if center is not None else None,
        symptoms=payload.symptoms,
        suggested_specialties=json.dumps([entry["specialty"] for entry in suggestions]),
        status="pending_assignment",
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    logger.info("Patient #%s submitted symptoms -> appointment #%s", current_patient.id, appointment.id)

    return SymptomTriageResponse(
        appointment=AppointmentResponse.model_validate(appointment.to_dict()),
        suggested_specialties=[SpecialtySuggestion.model_validate(entry) for entry in suggestions],
        doctors=[DoctorSuggestion.model_validate(doctor) for doctor in triage["doctors"]],
        fallback_used=fallback_used,
        emergency=bool(triage["emergency"]),
        red_flags=list(triage["red_flags"]),
        emergency_message=triage["emergency_message"],
        message=_triage_message(current_patient, appointment, center, suggestions, fallback_used),
    )


@router.get(
    "/patients/me/appointments",
    response_model=List[AppointmentResponse],
    summary="My appointments and symptom submissions (newest first)",
    responses=_AUTH_RESPONSES,
)
def list_my_appointments(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> List[AppointmentResponse]:
    appointments = (
        db.query(Appointment)
        .options(
            joinedload(Appointment.center),
            joinedload(Appointment.doctor),
            joinedload(Appointment.assigned_by),
        )
        .filter(Appointment.patient_id == current_patient.id)
        .order_by(Appointment.created_at.desc(), Appointment.id.desc())
        .all()
    )
    return [AppointmentResponse.model_validate(appointment.to_dict()) for appointment in appointments]


@router.post(
    "/patients/me/appointments/{appointment_id}/doctor",
    response_model=AppointmentResponse,
    summary="Choose (or change) the doctor I want to see for one of my requests",
    description=(
        "The patient decides whom to see: any approved doctor from /api/doctors (the triage list is a "
        "suggestion only). Allowed while the request is awaiting a doctor or booked; once the "
        "consultation has started it returns 409. The appointment becomes 'assigned' (Doctor Booked); "
        "the doctor's own center is used when none was chosen. The patient and the doctor are notified."
    ),
    responses={
        400: {"description": "doctor_id is not an approved doctor"},
        401: {"description": "Missing, invalid or expired token"},
        404: {"description": "No appointment with this id belongs to the signed-in patient"},
        409: {"description": "The consultation has already started or is completed"},
    },
)
def book_my_doctor(
    appointment_id: int,
    payload: BookDoctorRequest,
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    appointment = db.get(Appointment, appointment_id) if _valid_database_id(appointment_id) else None
    if appointment is None or appointment.patient_id != current_patient.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=APPOINTMENT_NOT_FOUND_DETAIL)
    if appointment.status not in ("pending_assignment", "assigned"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=BOOKING_CLOSED_DETAIL)
    doctor = db.get(Staff, payload.doctor_id) if _valid_database_id(payload.doctor_id) else None
    if doctor is None or not is_doctor_listable(doctor):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_DOCTOR_DETAIL)

    if appointment.doctor_id != doctor.id or appointment.status != "assigned":
        previous = appointment.doctor
        appointment.doctor = doctor
        appointment.assigned_by_id = None  # chosen by the patient themselves
        appointment.assigned_at = utcnow()
        appointment.status = "assigned"
        practises_here = appointment.center_id is not None and (
            doctor.center_id == appointment.center_id
            or any(c.is_available and c.center_id == appointment.center_id for c in doctor.chambers)
        )
        if not practises_here:
            center = doctor_visit_center(doctor)
            if center is not None:
                appointment.center = center
        notifications.appointment_booked(db, appointment, doctor, by_patient=True, previous_doctor=previous)
        db.commit()
        db.refresh(appointment)
        logger.info("Patient #%s booked doctor #%s for appointment #%s", current_patient.id, doctor.id, appointment.id)
    return AppointmentResponse.model_validate(appointment.to_dict())


@router.get(
    "/patients/me/notifications",
    response_model=NotificationFeedResponse,
    summary="My notifications (newest first) and the unread count",
    description=(
        "Important updates: doctor booked, consultation started / completed, test ordered, report "
        "delivered, prescription issued, surgery recommended and pharmacy bills. At most "
        f"{NOTIFICATION_LIST_LIMIT} are returned."
    ),
    responses=_AUTH_RESPONSES,
)
def list_my_notifications(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> NotificationFeedResponse:
    rows = (
        db.query(Notification)
        .filter(Notification.patient_id == current_patient.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(NOTIFICATION_LIST_LIMIT)
        .all()
    )
    return NotificationFeedResponse(
        unread_count=notifications.unread_count(db, patient_id=current_patient.id),
        notifications=[NotificationResponse.model_validate(row.to_dict()) for row in rows],
    )


@router.post(
    "/patients/me/notifications/read",
    response_model=MarkNotificationsReadResponse,
    summary="Mark my notifications as read (all, or only the given ids)",
    responses=_AUTH_RESPONSES,
)
def mark_my_notifications_read(
    payload: Optional[MarkNotificationsReadRequest] = None,
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> MarkNotificationsReadResponse:
    ids = payload.ids if payload is not None else None
    if ids is not None:
        ids = [value for value in ids if _valid_database_id(value)]
    updated = notifications.mark_read(db, patient_id=current_patient.id, ids=ids)
    db.commit()
    return MarkNotificationsReadResponse(
        updated=updated, unread_count=notifications.unread_count(db, patient_id=current_patient.id)
    )


@router.get(
    "/patients/me/diagnostic-orders",
    response_model=List[DiagnosticOrderResponse],
    summary="Diagnostic tests ordered for me (newest first)",
    responses=_AUTH_RESPONSES,
)
def list_my_diagnostic_orders(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> List[DiagnosticOrderResponse]:
    orders = (
        db.query(DiagnosticOrder)
        .options(joinedload(DiagnosticOrder.doctor))
        .filter(DiagnosticOrder.patient_id == current_patient.id)
        .order_by(DiagnosticOrder.created_at.desc(), DiagnosticOrder.id.desc())
        .all()
    )
    return [DiagnosticOrderResponse.model_validate(order.to_dict()) for order in orders]


@router.get(
    "/patients/me/prescriptions",
    response_model=List[PrescriptionItemResponse],
    summary="Medicines prescribed to me (newest prescription first)",
    responses=_AUTH_RESPONSES,
)
def list_my_prescriptions(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> List[PrescriptionItemResponse]:
    items = (
        db.query(PrescriptionItem)
        .join(PrescriptionItem.record)
        .options(
            contains_eager(PrescriptionItem.record),
            joinedload(PrescriptionItem.doctor),
            joinedload(PrescriptionItem.dispensed_by),
        )
        .filter(PrescriptionItem.patient_id == current_patient.id, MedicalRecord.patient_id == current_patient.id)
        .order_by(MedicalRecord.uploaded_at.desc(), MedicalRecord.id.desc(), PrescriptionItem.id.asc())
        .all()
    )
    return [PrescriptionItemResponse.model_validate(item.to_dict()) for item in items]


@router.get(
    "/patients/me/surgeries",
    response_model=List[SurgeryOrderResponse],
    summary="Surgeries recommended for me (newest first)",
    responses=_AUTH_RESPONSES,
)
def list_my_surgeries(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> List[SurgeryOrderResponse]:
    orders = (
        db.query(SurgeryOrder)
        .options(joinedload(SurgeryOrder.doctor))
        .filter(SurgeryOrder.patient_id == current_patient.id)
        .order_by(SurgeryOrder.created_at.desc(), SurgeryOrder.id.desc())
        .all()
    )
    return [SurgeryOrderResponse.model_validate(order.to_dict()) for order in orders]


# --------------------------------------------------------------------------- public directory


@router.get(
    "/centers",
    response_model=List[MedicalCenterResponse],
    summary="Approved medical centers, diagnostic centers and pharmacies (public)",
)
def list_centers(
    center_type: Optional[CenterTypeFilter] = Query(
        default=None,
        description="Only list facilities of this type: medical_center, diagnostic_center or pharmacy.",
    ),
    db: Session = Depends(get_db),
) -> List[MedicalCenterResponse]:
    return [MedicalCenterResponse.model_validate(center.to_dict()) for center in approved_centers(db, center_type)]


@router.get(
    "/doctors",
    response_model=List[DoctorSuggestion],
    summary="Approved doctors with BMDC number and daily chamber schedule (public)",
)
def list_doctors(
    specialty: Optional[str] = Query(
        default=None,
        max_length=100,
        description="Only list doctors of this specialty (case-insensitive), e.g. Cardiologist.",
    ),
    db: Session = Depends(get_db),
) -> List[DoctorSuggestion]:
    return [DoctorSuggestion.model_validate(entry) for entry in list_public_doctors(db, specialty)]


@router.get(
    "/patients/me/bills",
    response_model=List[PharmacyBillResponse],
    summary="My pharmacy bills with the medicines and items handed over (newest first)",
    responses=_AUTH_RESPONSES,
)
def list_my_bills(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> List[PharmacyBillResponse]:
    bills = (
        db.query(PharmacyBill)
        .options(
            joinedload(PharmacyBill.pharmacy),
            joinedload(PharmacyBill.pharmacist),
            selectinload(PharmacyBill.items).joinedload(PharmacyBillItem.prescription_item),
        )
        .filter(PharmacyBill.patient_id == current_patient.id)
        .order_by(PharmacyBill.created_at.desc(), PharmacyBill.id.desc())
        .all()
    )
    return [PharmacyBillResponse.model_validate(bill.to_dict()) for bill in bills]


def patient_live_stamp(db: Session, patient_id: int) -> str:
    """Fingerprint of everything the app shows for one patient; changes when any of it changes."""
    parts = []
    parts.append(
        db.query(MedicalRecord.id, MedicalRecord.email_sent)
        .filter(MedicalRecord.patient_id == patient_id)
        .order_by(MedicalRecord.id)
        .all()
    )
    parts.append(
        db.query(Appointment.id, Appointment.status, Appointment.doctor_id, Appointment.center_id)
        .filter(Appointment.patient_id == patient_id)
        .order_by(Appointment.id)
        .all()
    )
    parts.append(
        db.query(DiagnosticOrder.id, DiagnosticOrder.status, DiagnosticOrder.result_record_id)
        .filter(DiagnosticOrder.patient_id == patient_id)
        .order_by(DiagnosticOrder.id)
        .all()
    )
    parts.append(
        db.query(PrescriptionItem.id, PrescriptionItem.is_dispensed)
        .filter(PrescriptionItem.patient_id == patient_id)
        .order_by(PrescriptionItem.id)
        .all()
    )
    parts.append(
        db.query(SurgeryOrder.id, SurgeryOrder.status, SurgeryOrder.scheduled_date)
        .filter(SurgeryOrder.patient_id == patient_id)
        .order_by(SurgeryOrder.id)
        .all()
    )
    parts.append(
        db.query(PharmacyBill.id, PharmacyBill.status, PharmacyBill.payment_method, PharmacyBill.total_paisa)
        .filter(PharmacyBill.patient_id == patient_id)
        .order_by(PharmacyBill.id)
        .all()
    )
    parts.append(
        db.query(Notification.id, Notification.read_at)
        .filter(Notification.patient_id == patient_id)
        .order_by(Notification.id)
        .all()
    )
    patient = db.get(Patient, patient_id)
    if patient is not None:
        parts.append([(patient.full_name, patient.phone, patient.email)])
    raw = repr([[tuple(row) for row in rows] for rows in parts]).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


@router.get(
    "/patients/me/live",
    response_model=LiveStampResponse,
    summary="Live-update stamp: poll every few seconds and refetch your data when it changes",
    responses=_AUTH_RESPONSES,
)
def read_my_live_stamp(
    current_patient: Patient = Depends(get_current_patient),
    db: Session = Depends(get_db),
) -> LiveStampResponse:
    return LiveStampResponse(stamp=patient_live_stamp(db, current_patient.id))
