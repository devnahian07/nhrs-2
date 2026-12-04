"""Notifications: important updates for patients (NHRS app) and staff (staff portal bell).

Every helper only ADDS Notification rows to the session; the caller commits them together with
the change they describe, so a notification exists exactly when its event was saved.

Patient targets are app destinations ("appointments", "orders", "records/<id>", "bills/<id>");
staff links are relative staff-portal URLs.
"""

from typing import Iterable, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from shared.database import utcnow
from shared.models import (
    Appointment,
    DiagnosticOrder,
    MedicalRecord,
    Notification,
    PharmacyBill,
    RECORD_TYPE_LABELS,
    Staff,
    SurgeryOrder,
    format_taka,
)


def doctor_title(doctor: Optional[Staff]) -> str:
    """'Dr. John Doe' (never 'Dr. Dr. ...')."""
    if doctor is None:
        return "your doctor"
    name = (doctor.full_name or "").strip()
    return name if name.lower().startswith("dr") else f"Dr. {name}"


def _short(text: Optional[str], limit: int = 140) -> Optional[str]:
    text = " ".join((text or "").split())
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def notify_patient(db: Session, patient_id: int, kind: str, title: str, body: Optional[str] = None,
                   target: Optional[str] = None) -> Notification:
    note = Notification(patient_id=patient_id, kind=kind, title=title[:160], body=_short(body, 500), link=target)
    db.add(note)
    return note


def notify_staff(db: Session, staff_id: int, kind: str, title: str, body: Optional[str] = None,
                 link: Optional[str] = None) -> Notification:
    note = Notification(staff_id=staff_id, kind=kind, title=title[:160], body=_short(body, 500), link=link)
    db.add(note)
    return note


def notify_admins(db: Session, kind: str, title: str, body: Optional[str] = None, link: Optional[str] = None) -> None:
    admins = db.query(Staff.id).filter(Staff.role == "admin", Staff.is_approved.is_(True)).all()
    for (admin_id,) in admins:
        notify_staff(db, admin_id, kind, title, body, link)


def _chart_link(patient) -> Optional[str]:
    return f"/patients/{patient.health_id}" if patient is not None and patient.health_id else None


# --------------------------------------------------------------------------- appointments


def appointment_booked(db: Session, appointment: Appointment, doctor: Staff, *, by_patient: bool,
                       previous_doctor: Optional[Staff] = None) -> None:
    """The patient (app) or the front desk (on the patient's behalf) booked ``doctor``."""
    patient = appointment.patient
    where = appointment.center.name if appointment.center is not None else None
    specialty = f" ({doctor.specialty})" if doctor.specialty else ""
    notify_patient(
        db,
        appointment.patient_id,
        "appointment",
        f"Appointment booked with {doctor_title(doctor)}",
        f"Request #{appointment.id}{specialty}" + (f" at {where}" if where else "")
        + ". Visit during the doctor's chamber hours and show your health ID.",
        "appointments",
    )
    notify_staff(
        db,
        doctor.id,
        "appointment",
        f"New patient: {patient.full_name if patient else 'a patient'}",
        ("Booked by the patient in the NHRS app. " if by_patient else "Booked at the front desk. ")
        + (f"Symptoms: {appointment.symptoms}" if appointment.symptoms else ""),
        _chart_link(patient),
    )
    if previous_doctor is not None and previous_doctor.id != doctor.id:
        notify_staff(
            db,
            previous_doctor.id,
            "appointment",
            f"Booking moved: {patient.full_name if patient else 'a patient'}",
            f"Appointment #{appointment.id} is now with {doctor_title(doctor)}.",
            "/dashboard",
        )


def consultation_started(db: Session, appointment: Appointment) -> None:
    notify_patient(
        db,
        appointment.patient_id,
        "consultation",
        f"{doctor_title(appointment.doctor)} is ready to see you",
        f"Your consultation for request #{appointment.id} has started.",
        "appointments",
    )


def appointment_completed(db: Session, appointment: Appointment) -> None:
    notify_patient(
        db,
        appointment.patient_id,
        "consultation",
        f"Consultation with {doctor_title(appointment.doctor)} completed",
        f"Request #{appointment.id} is complete. Prescriptions and tests appear in the app.",
        "appointments",
    )


# --------------------------------------------------------------------------- clinical orders & records


def test_ordered(db: Session, order: DiagnosticOrder, doctor: Optional[Staff]) -> None:
    notify_patient(
        db,
        order.patient_id,
        "test_order",
        f"Test ordered: {order.test_name}",
        f"Ordered by {doctor_title(doctor)}. Visit an approved diagnostic center."
        + (f" Instructions: {order.instructions}" if order.instructions else ""),
        "orders",
    )


def surgery_recommended(db: Session, surgery: SurgeryOrder, doctor: Optional[Staff]) -> None:
    when = f" on {surgery.scheduled_date}" if surgery.scheduled_date else ""
    notify_patient(
        db,
        surgery.patient_id,
        "surgery",
        f"{surgery.urgency_label} surgery {surgery.status_label.lower()}: {surgery.procedure_name}{when}",
        f"Recommended by {doctor_title(doctor)}.",
        "orders",
    )


def prescription_issued(db: Session, record: MedicalRecord, doctor: Optional[Staff], medicines: int,
                        surgeries: int = 0) -> None:
    detail = f"{medicines} medicine{'' if medicines == 1 else 's'}. " if medicines else ""
    if surgeries:
        detail += f"{surgeries} surgery recommendation{'' if surgeries == 1 else 's'}. "
    notify_patient(
        db,
        record.patient_id,
        "prescription",
        f"New prescription from {doctor_title(doctor)}",
        detail + "Show it at any NHRS pharmacy.",
        f"records/{record.id}",
    )


def report_delivered(db: Session, record: MedicalRecord, order: Optional[DiagnosticOrder], patient=None) -> None:
    label = RECORD_TYPE_LABELS.get(record.record_type, "Report")
    name = order.test_name if order is not None else label
    notify_patient(
        db,
        record.patient_id,
        "report",
        f"{label} ready: {name}",
        _short(record.description) or "Your report is in your records, sealed on the blockchain.",
        f"records/{record.id}",
    )
    if order is not None and order.doctor_id:
        patient = patient or record.patient
        notify_staff(
            db,
            order.doctor_id,
            "report",
            f"Result ready: {order.test_name}",
            f"For {patient.full_name if patient else 'your patient'}.",
            (_chart_link(patient) or "/dashboard") + f"#record-{record.id}",
        )


# --------------------------------------------------------------------------- pharmacy bills


def bill_created(db: Session, bill: PharmacyBill, pharmacy_name: Optional[str] = None) -> None:
    pharmacy = pharmacy_name or (bill.pharmacy.name if bill.pharmacy is not None else "a pharmacy")
    paid = bill.status == "paid"
    notify_patient(
        db,
        bill.patient_id,
        "bill",
        f"{'Receipt' if paid else 'New bill'} from {pharmacy}: {format_taka(bill.total_paisa)}",
        f"Bill {bill.bill_number} - {'paid' if paid else 'unpaid'}.",
        f"bills/{bill.id}",
    )


def bill_paid(db: Session, bill: PharmacyBill) -> None:
    notify_patient(
        db,
        bill.patient_id,
        "bill",
        f"Bill {bill.bill_number} paid: {format_taka(bill.total_paisa)}",
        f"Paid by {bill.payment_method_label or 'cash'}.",
        f"bills/{bill.id}",
    )


# --------------------------------------------------------------------------- accounts


def registration_pending(db: Session, member: Staff) -> None:
    """A doctor or pharmacy owner registered themselves and waits for an administrator."""
    if member.role == "doctor":
        title = f"Doctor awaiting BMDC verification: {member.full_name}"
        body = f"BMDC {member.bmdc_number or '-'}" + (f", {member.specialty}" if member.specialty else "")
    else:
        pharmacy = member.center.name if member.center is not None else "a pharmacy"
        title = f"Pharmacy sign-up: {pharmacy}"
        body = f"Owner {member.full_name}. Review the six licensing requirements."
    notify_admins(db, "account", title, body, "/admin/approvals")


def account_approved(db: Session, member: Staff) -> None:
    notify_staff(db, member.id, "account", "Your account was approved", "Welcome to NHRS.", "/dashboard")


# --------------------------------------------------------------------------- reading


def unread_count(db: Session, *, patient_id: Optional[int] = None, staff_id: Optional[int] = None) -> int:
    query = db.query(func.count(Notification.id)).filter(Notification.read_at.is_(None))
    query = query.filter(Notification.patient_id == patient_id) if patient_id is not None else query.filter(
        Notification.staff_id == staff_id
    )
    return int(query.scalar() or 0)


def mark_read(db: Session, *, patient_id: Optional[int] = None, staff_id: Optional[int] = None,
              ids: Optional[Iterable[int]] = None) -> int:
    """Mark the owner's unread notifications (all, or only ``ids``) as read. Returns how many."""
    query = db.query(Notification).filter(Notification.read_at.is_(None))
    query = query.filter(Notification.patient_id == patient_id) if patient_id is not None else query.filter(
        Notification.staff_id == staff_id
    )
    if ids is not None:
        wanted = [int(i) for i in ids]
        if not wanted:
            return 0
        query = query.filter(Notification.id.in_(wanted))
    return query.update({Notification.read_at: utcnow()}, synchronize_session=False)
