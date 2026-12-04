"""Seed the NHRS database with approved facilities, staff accounts (doctors with BMDC numbers and
daily chamber schedules), adult + minor demo patients and one blockchain-anchored prescription
with structured medicines.

Run from the project root:  python seed.py

Idempotent: safe to run repeatedly and safe on a migrated Phase-I database. Existing rows are
never duplicated and existing passwords are never reset; missing Phase-II details (patient
e-mail, doctor specialty / BMDC number / qualification / primary center / chambers, staff
facility links, structured prescription items) are back-filled. CarePlus Pharmacy gets a demo catalogue
(medicines, surgical items, devices) with prices and stock; products already listed are never
changed. CarePlus also gets its six Model Pharmacy licensing requirements (with sample documents),
verified by the administrator, so it can be approved; existing licensing details are never changed.
"""

import json
import os
import sys

from shared.auth_utils import bmdc_number_taken, hash_password
from shared.blockchain import CHAIN_LOCK, add_block, ensure_genesis_block, is_chain_valid, verify_record
from datetime import timedelta

from shared.database import (
    DATABASE_URL,
    EMAIL_OUTBOX_DIR,
    UPLOAD_ROOT,
    init_db,
    patient_upload_dir,
    session_scope,
    to_storage_path,
    utcnow,
)
from shared.models import (
    Appointment,
    BlockchainBlock,
    DoctorChamber,
    MedicalCenter,
    MedicalRecord,
    Notification,
    Patient,
    PharmacyCompliance,
    PharmacyProduct,
    PrescriptionItem,
    Staff,
    StockMovement,
)
from shared import notifications
from shared.pdf_generator import build_pdf, build_prescription_pdf, format_medication_lines
from shared.symptom_triage import analyze_symptoms

DEMO_NID = "NID-0001-DEMO"
DEMO_MINOR_UID = "UID-2026-0001"

CENTERS = [
    {
        "key": "dhaka_central",
        "name": "Dhaka Central Medical & Diagnostic Center",
        "center_type": "medical_center",
        "address": "House 12, Road 5, Dhanmondi, Dhaka 1205",
        "phone": "+880 1700-100001",
        "email": "info@dhakacentral.nhrs.local",
    },
    {
        "key": "popular_hub",
        "name": "Popular Approved Diagnostic Hub",
        "center_type": "diagnostic_center",
        "address": "House 16, Road 2, Dhanmondi, Dhaka 1205",
        "phone": "+880 1700-100002",
        "email": "lab@popularhub.nhrs.local",
    },
    {
        "key": "medinova",
        "name": "Medinova Diagnostic & Imaging",
        "center_type": "diagnostic_center",
        "address": "Plot 71, Satmasjid Road, Dhanmondi, Dhaka 1209",
        "phone": "+880 1700-100003",
        "email": "imaging@medinova.nhrs.local",
    },
    {
        "key": "careplus",
        "name": "CarePlus Pharmacy",
        "center_type": "pharmacy",
        "address": "Shop 4, Green Road, Panthapath, Dhaka 1215",
        "phone": "+880 1700-100004",
        "email": "orders@careplus.nhrs.local",
    },
]

STAFF_ACCOUNTS = [
    {
        "username": "admin",
        "password": "AdminPass123!",
        "full_name": "System Administrator",
        "role": "admin",
    },
    {
        "username": "dr_john",
        "password": "DoctorPass123!",
        "full_name": "Dr. John Doe, MD (Chief Physician)",
        "role": "doctor",
        "specialty": "Cardiologist",
        "bmdc_number": "BMDC-A-10421",
        "qualification": "MBBS, MD (Cardiology)",
        "center": "dhaka_central",
        "chambers": [
            ("Saturday", "dhaka_central", "16:00", "20:00", "Room 305, 3rd Floor"),
            ("Monday", "dhaka_central", "16:00", "20:00", "Room 305, 3rd Floor"),
            ("Tuesday", "popular_hub", "17:00", "20:00", "Chamber 2, Ground Floor"),
            ("Wednesday", "dhaka_central", "16:00", "20:00", "Room 305, 3rd Floor"),
        ],
    },
    {
        "username": "dr_ayesha",
        "password": "DoctorPass123!",
        "full_name": "Dr. Ayesha Rahman",
        "role": "doctor",
        "specialty": "Neurologist",
        "bmdc_number": "BMDC-A-10422",
        "qualification": "MBBS, FCPS (Neurology)",
        "center": "dhaka_central",
        "chambers": [
            ("Sunday", "dhaka_central", "15:00", "19:00", "Room 410, 4th Floor"),
            ("Monday", "medinova", "18:00", "21:00", "Neuro Clinic, 2nd Floor"),
            ("Tuesday", "dhaka_central", "15:00", "19:00", "Room 410, 4th Floor"),
            ("Thursday", "dhaka_central", "15:00", "19:00", "Room 410, 4th Floor"),
        ],
    },
    {
        "username": "dr_karim",
        "password": "DoctorPass123!",
        "full_name": "Dr. Karim Hossain",
        "role": "doctor",
        "specialty": "Pulmonologist",
        "bmdc_number": "BMDC-A-10423",
        "qualification": "MBBS, DTCD, MD (Chest)",
        "center": "dhaka_central",
        "chambers": [
            ("Saturday", "popular_hub", "17:00", "20:30", "Chest Clinic, 1st Floor"),
            ("Monday", "popular_hub", "17:00", "20:30", "Chest Clinic, 1st Floor"),
            ("Thursday", "popular_hub", "17:00", "20:30", "Chest Clinic, 1st Floor"),
        ],
    },
    {
        "username": "dr_nadia",
        "password": "DoctorPass123!",
        "full_name": "Dr. Nadia Islam",
        "role": "doctor",
        "specialty": "Pediatrician",
        "bmdc_number": "BMDC-A-10424",
        "qualification": "MBBS, DCH, FCPS (Pediatrics)",
        "center": "dhaka_central",
        "chambers": [
            ("Sunday", "dhaka_central", "10:00", "14:00", "Child Health Wing, 2nd Floor"),
            ("Tuesday", "dhaka_central", "10:00", "14:00", "Child Health Wing, 2nd Floor"),
            ("Wednesday", "dhaka_central", "10:00", "14:00", "Child Health Wing, 2nd Floor"),
            ("Friday", "dhaka_central", "10:00", "14:00", "Child Health Wing, 2nd Floor"),
        ],
    },
    {
        "username": "assistant_sarah",
        "password": "AssistPass123!",
        "full_name": "Sarah Jenkins (Lab Assistant)",
        "role": "assistant",
        "center": "popular_hub",
    },
    {
        "username": "pharma_rahim",
        "password": "PharmaPass123!",
        "full_name": "Rahim Uddin (CarePlus Pharmacist)",
        "role": "pharmacist",
        "center": "careplus",
    },
]

DEMO_PATIENTS = [
    {
        "national_id": DEMO_NID,
        "unique_id": None,
        "password": DEMO_NID,
        "full_name": "Al Nahian Demo Patient",
        "date_of_birth": "1998-05-12",
        "gender": "Male",
        "phone": "+8801700000000",
        "email": "nahian.demo@nhrs.local",
    },
    {
        "national_id": None,
        "unique_id": DEMO_MINOR_UID,
        "password": DEMO_MINOR_UID,
        "full_name": "Ariyan Demo Minor",
        "date_of_birth": "2014-06-15",
        "gender": "Male",
        "phone": "+8801700000001",
        "email": "minor.demo@nhrs.local",
    },
]

SAMPLE_MEDICINES = [
    {
        "medicine_name": "Amoxicillin 500mg",
        "dosage": "1 capsule",
        "frequency": "Three times daily (TID)",
        "duration": "7 days",
        "instructions": "Take after meals and complete the full course",
    },
    {
        "medicine_name": "Paracetamol 500mg",
        "dosage": "1 tablet",
        "frequency": "Every 6 hours as needed (max 4 per day)",
        "duration": "5 days",
        "instructions": "For fever or throat pain",
    },
]

MINOR_DEMO_SYMPTOMS = "High fever, sore throat and ear pain for three days"

# Demo catalogue of CarePlus Pharmacy: prices in paisa (100 paisa = 1 Taka).
DEMO_PHARMACY_KEY = "careplus"
DEMO_PHARMACIST = "pharma_rahim"
DEMO_PRODUCTS = [
    # name, strength, category, generic, form, unit, manufacturer, price_paisa, stock, reorder
    ("Napa", "500 mg", "medicine", "Paracetamol", "Tablet", "tablet", "Beximco Pharmaceuticals", 120, 600, 100),
    ("Ace", "500 mg", "medicine", "Paracetamol", "Tablet", "tablet", "Square Pharmaceuticals", 120, 300, 100),
    ("Moxacil", "500 mg", "medicine", "Amoxicillin", "Capsule", "capsule", "Square Pharmaceuticals", 600, 210, 42),
    ("Amoxicillin", "500 mg", "medicine", "Amoxicillin", "Capsule", "capsule", "ACI Limited", 550, 90, 42),
    ("Seclo", "20 mg", "medicine", "Omeprazole", "Capsule", "capsule", "Square Pharmaceuticals", 600, 150, 30),
    ("Fexo", "120 mg", "medicine", "Fexofenadine", "Tablet", "tablet", "Square Pharmaceuticals", 900, 100, 20),
    ("Orsaline-N", None, "medicine", "Oral rehydration salts", "Sachet", "sachet", "SMC Enterprise", 600, 12, 20),
    ("Tusca Plus", "100 ml", "medicine", "Cough syrup", "Syrup", "bottle", "Beximco Pharmaceuticals", 8500, 0, 5),
    ("Disposable syringe", "5 ml", "surgical", None, "Syringe", "piece", "JMI Syringes", 800, 400, 50),
    ("Surgical gloves", "Medium", "surgical", "Latex examination gloves", "Box of 100", "box", "Supermax", 65000, 15, 5),
    ("Gauze bandage", "4 inch", "surgical", None, "Roll", "roll", "Hospicare", 2500, 80, 20),
    ("Surgical face mask", "3-ply", "surgical", None, "Box of 50", "box", "Medimask", 25000, 4, 5),
    ("Absorbent cotton", "100 g", "surgical", None, "Roll", "roll", "Hospicare", 6000, 40, 10),
    ("Digital thermometer", None, "medical_device", None, "Device", "piece", "Omron", 25000, 10, 3),
    ("Glucometer test strips", "50 strips", "medical_device", None, "Box", "box", "Accu-Chek", 120000, 6, 2),
    ("Hand sanitizer", "250 ml", "personal_care", "Ethanol 70%", "Gel", "bottle", "ACI Limited", 18000, 30, 10),
]

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _enable_ansi() -> None:
    if sys.platform == "win32":
        os.system("")
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8")
            except (AttributeError, ValueError):
                pass


def seed_centers(db, created: list) -> dict:
    centers = {}
    for spec in CENTERS:
        center = db.query(MedicalCenter).filter(MedicalCenter.name == spec["name"]).first()
        if center is None:
            center = MedicalCenter(
                name=spec["name"],
                center_type=spec["center_type"],
                address=spec["address"],
                phone=spec["phone"],
                email=spec["email"],
                is_approved=True,
            )
            db.add(center)
            db.flush()
            created.append(f"center '{spec['name']}'")
        centers[spec["key"]] = center
    return centers


def seed_staff(db, centers: dict, created: list, updated: list) -> dict:
    accounts = {}
    for spec in STAFF_ACCOUNTS:
        staff = db.query(Staff).filter(Staff.username == spec["username"]).first()
        center = centers.get(spec.get("center")) if spec.get("center") else None
        if staff is None:
            staff = Staff(
                username=spec["username"],
                password_hash=hash_password(spec["password"]),
                full_name=spec["full_name"],
                role=spec["role"],
                specialty=spec.get("specialty"),
                bmdc_number=spec.get("bmdc_number"),
                qualification=spec.get("qualification"),
                center_id=center.id if center else None,
                is_approved=True,
            )
            db.add(staff)
            db.flush()
            created.append(f"staff '{spec['username']}'")
        else:
            changes = []
            if spec.get("specialty") and not staff.specialty:
                staff.specialty = spec["specialty"]
                changes.append("specialty")
            if spec.get("qualification") and not staff.qualification:
                staff.qualification = spec["qualification"]
                changes.append("qualification")
            if spec.get("bmdc_number") and not staff.bmdc_number:
                if not bmdc_number_taken(db, spec["bmdc_number"], exclude_staff_id=staff.id):
                    staff.bmdc_number = spec["bmdc_number"]
                    changes.append("bmdc_number")
            if center is not None and staff.center_id is None:
                staff.center_id = center.id
                changes.append("center")
            if changes:
                updated.append(f"staff '{spec['username']}' ({', '.join(changes)})")
        accounts[spec["username"]] = staff

        if spec.get("chambers") and not staff.chambers:
            for day, center_key, start_time, end_time, room in spec["chambers"]:
                staff.chambers.append(
                    DoctorChamber(
                        center_id=centers[center_key].id,
                        day_of_week=day,
                        start_time=start_time,
                        end_time=end_time,
                        room_or_floor=room,
                        is_available=True,
                    )
                )
            db.flush()
            created.append(f"{len(spec['chambers'])} chamber(s) for '{spec['username']}'")
    return accounts


def seed_patients(db, created: list, updated: list) -> dict:
    patients = {}
    for spec in DEMO_PATIENTS:
        if spec["national_id"]:
            patient = db.query(Patient).filter(Patient.national_id == spec["national_id"]).first()
        else:
            patient = db.query(Patient).filter(Patient.unique_id == spec["unique_id"]).first()
        health_id = spec["national_id"] or spec["unique_id"]
        email_free = db.query(Patient.id).filter(Patient.email == spec["email"]).first() is None
        if patient is None:
            patient = Patient(
                national_id=spec["national_id"],
                unique_id=spec["unique_id"],
                full_name=spec["full_name"],
                date_of_birth=spec["date_of_birth"],
                gender=spec["gender"],
                phone=spec["phone"],
                email=spec["email"] if email_free else None,
                password_hash=hash_password(spec["password"]),
            )
            db.add(patient)
            db.flush()
            created.append(f"patient '{health_id}'")
        elif not patient.email and email_free:
            patient.email = spec["email"]
            updated.append(f"patient '{health_id}' (email)")
        patient_upload_dir(health_id)
        patients[health_id] = patient
    return patients


def seed_sample_prescription(db, patient: Patient, doctor: Staff, created: list, updated: list) -> MedicalRecord:
    sample_path = patient_upload_dir(patient.health_id) / "sample_prescription.pdf"
    stored_path = to_storage_path(sample_path)
    record = db.query(MedicalRecord).filter(MedicalRecord.file_path == stored_path).first()

    if record is None:
        pdf_bytes = build_prescription_pdf(
            patient_name="Al Nahian",
            national_id=patient.health_id,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            physician_name="Dr. John Doe",
            issued_at="2026-01-02 09:30",
            diagnosis="Acute Pharyngitis",
            medications=format_medication_lines(SAMPLE_MEDICINES),
            clinical_notes=(
                "Patient: Al Nahian | Diagnosis: Acute Pharyngitis | "
                "Rx: Amoxicillin 500mg TID, Paracetamol 500mg PRN | Signature: Dr. John Doe\n"
                "Warm saline gargles, adequate hydration and rest advised."
            ),
            follow_up="Review after 7 days or earlier if symptoms worsen.",
            physician_specialty=doctor.specialty,
            physician_bmdc=doctor.bmdc_number,
            physician_qualification=doctor.qualification,
        )
        sample_path.write_bytes(pdf_bytes)
        file_bytes = sample_path.read_bytes()
        try:
            with CHAIN_LOCK:
                record = MedicalRecord(
                    patient_id=patient.id,
                    uploaded_by_id=doctor.id,
                    record_type="prescription",
                    description="Initial consultation and antibiotic prescription for pharyngitis.",
                    file_path=stored_path,
                    file_type="application/pdf",
                    uploaded_at=utcnow(),
                )
                db.add(record)
                db.flush()
                add_block(db, record.id, file_bytes)
                for medicine in SAMPLE_MEDICINES:
                    db.add(PrescriptionItem(record_id=record.id, patient_id=patient.id, doctor_id=doctor.id, **medicine))
                db.commit()
        except Exception:
            db.rollback()
            sample_path.unlink(missing_ok=True)
            raise
        created.append(f"medical record #{record.id} (blockchain-anchored) + {len(SAMPLE_MEDICINES)} prescription items")
    elif not record.prescription_items:
        for medicine in SAMPLE_MEDICINES:
            db.add(
                PrescriptionItem(record_id=record.id, patient_id=patient.id, doctor_id=record.uploaded_by_id, **medicine)
            )
        db.commit()
        updated.append(f"medical record #{record.id} ({len(SAMPLE_MEDICINES)} structured prescription items)")
    db.refresh(record)
    return record


def seed_minor_intake(db, minor: Patient, center: MedicalCenter, created: list) -> None:
    if db.query(Appointment.id).filter(Appointment.patient_id == minor.id).first() is not None:
        return
    suggestions = analyze_symptoms(MINOR_DEMO_SYMPTOMS, minor.age)
    db.add(
        Appointment(
            patient_id=minor.id,
            center_id=center.id,
            symptoms=MINOR_DEMO_SYMPTOMS,
            suggested_specialties=json.dumps([entry["specialty"] for entry in suggestions]),
            status="pending_assignment",
        )
    )
    db.flush()
    created.append(f"pending symptom intake for '{minor.health_id}'")


def seed_notifications(db, adult: Patient, minor: Patient, record: MedicalRecord, doctor: Staff, created: list) -> None:
    """Welcome notifications so the bell is not empty on a fresh install (only for owners without any)."""
    added = 0
    if db.query(Notification.id).filter(Notification.patient_id == adult.id).first() is None:
        notifications.prescription_issued(db, record, doctor, len(SAMPLE_MEDICINES))
        added += 1
    if db.query(Notification.id).filter(Notification.patient_id == minor.id).first() is None:
        notifications.notify_patient(
            db, minor.id, "appointment", "Choose your doctor",
            "Your symptoms were recorded. Pick the doctor you want to see in the Symptoms tab.", "appointments",
        )
        added += 1
    if db.query(Notification.id).filter(Notification.staff_id == doctor.id).first() is None:
        notifications.notify_staff(
            db, doctor.id, "account", "Welcome to NHRS",
            "Patients choose their doctor in the NHRS app; new bookings appear in My Queue.", "/dashboard",
        )
        added += 1
    if added:
        db.flush()
        created.append(f"{added} demo notification(s)")


def seed_pharmacy_products(db, pharmacy: MedicalCenter, pharmacist: Staff, created: list) -> None:
    """Demo catalogue for CarePlus Pharmacy (only products not listed yet are added)."""
    added = 0
    for name, strength, category, generic, form, unit, maker, price, stock, reorder in DEMO_PRODUCTS:
        exists = (
            db.query(PharmacyProduct.id)
            .filter(
                PharmacyProduct.pharmacy_id == pharmacy.id,
                PharmacyProduct.name == name,
                PharmacyProduct.strength.is_(None) if strength is None else PharmacyProduct.strength == strength,
            )
            .first()
        )
        if exists:
            continue
        product = PharmacyProduct(
            pharmacy_id=pharmacy.id,
            name=name,
            strength=strength,
            category=category,
            generic_name=generic,
            dosage_form=form,
            unit=unit,
            manufacturer=maker,
            unit_price_paisa=price,
            stock_quantity=stock,
            reorder_level=reorder,
            is_active=True,
        )
        db.add(product)
        db.flush()
        db.add(
            StockMovement(
                product_id=product.id,
                pharmacy_id=pharmacy.id,
                staff_id=pharmacist.id if pharmacist is not None else None,
                reason="opening",
                change=stock,
                balance_after=stock,
                note="Demo opening stock",
            )
        )
        added += 1
    if added:
        created.append(f"{added} pharmacy products for '{pharmacy.name}'")


DEMO_COMPLIANCE = {
    "has_air_conditioning": True,
    "air_conditioning_details": "2 split air conditioners, room kept at 22-24 C, wall thermometer",
    "has_cold_chain": True,
    "cold_chain_details": "Pharmaceutical refrigerator 2-8 C with data logger and daily temperature log",
    "pharmacist_name": "Farhana Akter",
    "pharmacist_degree": "B.Pharm (Hons)",
    "pharmacist_university": "University of Dhaka",
    "pcb_registration_number": "A-10234",
    "pharmacist_full_time": True,
    "dgda_license_number": "DC-45120",
    "trade_license_number": "DNCC-TRAD-2026-0815",
    "tin_number": "512345678901",
    "bin_number": "001234567",
}
DEMO_COMPLIANCE_DOCUMENTS = {
    "dgda_license": "DGDA Drug Licence DC-45120 - CarePlus Pharmacy",
    "business": "Trade Licence DNCC-TRAD-2026-0815 and e-TIN 512345678901 - CarePlus Pharmacy",
    "pharmacist_certificate": "B.Pharm (Hons), University of Dhaka - PCB Grade-A registration A-10234 - Farhana Akter",
    "pharmacist_contract": "Full-time employment contract: CarePlus Pharmacy and Farhana Akter (Grade-A pharmacist)",
}


def seed_pharmacy_compliance(db, pharmacy: MedicalCenter, admin: Staff, created: list) -> None:
    """Six verified Model Pharmacy requirements for CarePlus (created once, never overwritten)."""
    if pharmacy.compliance is not None:
        return
    today = utcnow().date()
    compliance = PharmacyCompliance(
        center=pharmacy,
        dgda_license_expiry=(today + timedelta(days=730)).isoformat(),
        contract_start_date=(today - timedelta(days=365)).isoformat(),
        review_note="Demo pharmacy: documents checked during seeding.",
        reviewed_by_id=admin.id if admin is not None else None,
        reviewed_at=utcnow(),
        **DEMO_COMPLIANCE,
    )
    folder = UPLOAD_ROOT / "_pharmacy_documents" / "demo"
    folder.mkdir(parents=True, exist_ok=True)
    for kind, title in DEMO_COMPLIANCE_DOCUMENTS.items():
        path = folder / f"careplus_{kind}.pdf"
        if not path.exists():
            path.write_bytes(
                build_pdf([("title", "SAMPLE DOCUMENT (demo data)"), ("blank", ""), ("heading", title), ("blank", ""),
                           ("body", "Generated by seed.py for the NHRS demo. Not a real licence.")])
            )
        setattr(compliance, f"doc_{kind}", to_storage_path(path))
    for key in ("air_conditioning", "cold_chain", "grade_a_pharmacist", "dgda_license", "business_documents",
                "pharmacist_contract"):
        setattr(compliance, f"verified_{key}", True)
    db.add(compliance)
    created.append(f"Model Pharmacy licensing (6/6 verified) for '{pharmacy.name}'")


def main() -> int:
    _enable_ansi()
    migration_actions = init_db()

    created: list = []
    updated: list = []
    with session_scope() as db:
        genesis = ensure_genesis_block(db)

        centers = seed_centers(db, created)
        accounts = seed_staff(db, centers, created, updated)
        patients = seed_patients(db, created, updated)
        db.commit()

        adult = patients[DEMO_NID]
        minor = patients[DEMO_MINOR_UID]
        record = seed_sample_prescription(db, adult, accounts["dr_john"], created, updated)
        seed_minor_intake(db, minor, centers["dhaka_central"], created)
        seed_pharmacy_products(db, centers[DEMO_PHARMACY_KEY], accounts.get(DEMO_PHARMACIST), created)
        seed_pharmacy_compliance(db, centers[DEMO_PHARMACY_KEY], accounts.get("admin"), created)
        seed_notifications(db, adult, minor, record, accounts["dr_john"], created)
        db.commit()

        chain_ok, chain_errors = is_chain_valid(db)
        verification = verify_record(db, record.id)
        block_count = db.query(BlockchainBlock).count()

        line = "=" * 78
        print(f"\n{CYAN}{line}{RESET}")
        print(f"{BOLD}  NHRS - National Digital Health Record System : Database Seeder (Phase I + II){RESET}")
        print(f"{CYAN}{line}{RESET}")
        print(f"  Database      : {DATABASE_URL}")
        print(f"  Upload folder : {UPLOAD_ROOT}")
        print(f"  E-mail outbox : {EMAIL_OUTBOX_DIR}")
        print(f"  Genesis block : #{genesis.index}  {genesis.block_hash}")
        print(f"  Total blocks  : {block_count}")
        if migration_actions:
            print("  Migrated      : " + "; ".join(migration_actions))
        print("  Created       : " + (", ".join(created) if created else "nothing (database was already seeded)"))
        if updated:
            print("  Back-filled   : " + ", ".join(updated))

        print(f"\n{BOLD}  Staff / Diagnostic / Pharmacy / Admin Web Portal  (http://127.0.0.1:5000){RESET}")
        print(f"  {'Username':<18}{'Password':<18}{'Role':<12}Details")
        for spec in STAFF_ACCOUNTS:
            details = []
            if spec.get("specialty"):
                details.append(spec["specialty"])
            if spec.get("bmdc_number"):
                details.append(spec["bmdc_number"])
            if spec.get("center"):
                details.append(next(c["name"] for c in CENTERS if c["key"] == spec["center"]))
            print(f"  {spec['username']:<18}{spec['password']:<18}{spec['role']:<12}{' | '.join(details)}")
        print("  Doctor self-registration (BMDC): http://127.0.0.1:5000/doctors/register")
        print("  Pharmacy site (sign in / self-registration): http://127.0.0.1:5000/pharmacy/login")

        print(f"\n{BOLD}  Patient Mobile App / REST API  (http://127.0.0.1:8000){RESET}")
        print(f"  {'Login ID':<18}{'Password':<18}{'Type':<24}Patient")
        for spec in DEMO_PATIENTS:
            health_id = spec["national_id"] or spec["unique_id"]
            id_type = "NID (adult)" if spec["national_id"] else "Unique ID (under 18)"
            print(f"  {health_id:<18}{spec['password']:<18}{id_type:<24}{spec['full_name']} <{spec['email']}>")

        print(f"\n{BOLD}  Integrity checks{RESET}")
        if chain_ok:
            print(f"  {GREEN}[PASS]{RESET} Blockchain chain is valid ({block_count} blocks)")
        else:
            print(f"  {RED}[FAIL]{RESET} Blockchain chain is invalid:")
            for error in chain_errors:
                print(f"         - {error}")
        if verification.get("valid"):
            print(
                f"  {GREEN}[PASS]{RESET} Demo record #{record.id} verified against block "
                f"#{verification['block_index']} (SHA-256 {verification['stored_data_hash'][:16]}...)"
            )
        else:
            print(f"  {RED}[FAIL]{RESET} Demo record #{record.id} failed verification: {verification}")
        item_count = db.query(PrescriptionItem).filter(PrescriptionItem.record_id == record.id).count()
        status = f"{GREEN}[PASS]{RESET}" if item_count >= len(SAMPLE_MEDICINES) else f"{YELLOW}[WARN]{RESET}"
        print(f"  {status} Demo prescription #{record.id} carries {item_count} structured medicine item(s)")
        print(f"{CYAN}{line}{RESET}\n")

        return 0 if chain_ok and verification.get("valid") else 1


if __name__ == "__main__":
    sys.exit(main())
