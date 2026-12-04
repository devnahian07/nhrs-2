"""Automated proof of NHRS 2.0 tamper detection and the Phase II clinical workflow (FYDP viva).

Run from the project root after seeding:
    python seed.py
    python test_tamper_detection.py

The script drives the real code paths: the shared blockchain module, the FastAPI patient API
(fastapi.testclient.TestClient) and the Flask staff portal (app.test_client() with CSRF tokens).
Every test creates uniquely named data (NID-TEST-<random>, test_<random> usernames,
<random>@test.nhrs.local e-mails) and removes it again in a finally block, in foreign-key-safe
order. Files it changes are restored byte for byte. At the end it proves that the table row
counts, the chain tip, the uploads folder and the e-mail outbox are exactly as they were found.

Exit code is 0 when every check passes, 1 otherwise.
"""

import email
import io
import os
import secrets
import struct
import sys
import traceback
import zlib
from datetime import date, timedelta
from email import policy

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import func, or_, select

from fastapi_patient_api.main import app as api_app
from shared.auth_utils import bmdc_number_taken, create_access_token, hash_password
from shared.blockchain import (
    GENESIS_TIME,
    ZERO_HASH,
    compute_block_hash,
    get_chain_tip,
    is_chain_valid,
    verify_record,
)
from shared.database import (
    EMAIL_OUTBOX_DIR,
    UPLOAD_ROOT,
    Base,
    init_db,
    resolve_storage_path,
    session_scope,
    to_storage_path,
)
from shared.models import (
    Appointment,
    BlockchainBlock,
    DiagnosticOrder,
    DoctorChamber,
    MedicalCenter,
    MedicalRecord,
    Notification,
    Patient,
    PharmacyBill,
    PharmacyBillItem,
    PharmacyCompliance,
    PharmacyProduct,
    PrescriptionItem,
    Staff,
    StockMovement,
    SurgeryOrder,
)
from staff_web.app import app as web_app

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"

DEMO_NID = "NID-0001-DEMO"
DEMO_FILE = UPLOAD_ROOT / DEMO_NID / "sample_prescription.pdf"
SEEDED_PASSWORDS = {
    "admin": "AdminPass123!",
    "dr_john": "DoctorPass123!",
    "assistant_sarah": "AssistPass123!",
    "pharma_rahim": "PharmaPass123!",
}
TEST_PASSWORD = "TestPass123!"

results = []


# --------------------------------------------------------------------------- output helpers
def check(name: str, condition: bool, detail: str = "") -> bool:
    condition = bool(condition)
    results.append((name, condition))
    tag = f"{GREEN}[PASS]{RESET}" if condition else f"{RED}[FAIL]{RESET}"
    print(f"  {tag} {name}")
    if detail and not condition:
        print(f"         {YELLOW}{detail}{RESET}")
    return condition


def note(text: str) -> None:
    print(f"         {YELLOW}{text}{RESET}")


def section(title: str) -> None:
    print(f"\n{BOLD}{CYAN}{title}{RESET}")


def rand_hex(length: int = 8) -> str:
    return secrets.token_hex(length)[:length].upper()


def tiny_png() -> bytes:
    """A genuine 1x1 RGB PNG (signature, IHDR, IDAT, IEND)."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\x2a\x9d\x8f")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def years_ago(years: int, extra_days: int = 0) -> str:
    today = date.today()
    try:
        born = today.replace(year=today.year - years)
    except ValueError:  # 29 February
        born = today.replace(year=today.year - years, day=28)
    return (born - timedelta(days=extra_days)).isoformat()


# --------------------------------------------------------------------------- snapshots & cleanup
def snapshot_counts() -> dict:
    with session_scope() as db:
        counts = {table.name: db.execute(select(func.count()).select_from(table)).scalar_one() for table in Base.metadata.sorted_tables}
        tip = get_chain_tip(db)
        counts["__chain_tip__"] = tip.index if tip is not None else None
    return counts


def snapshot_uploads() -> set:
    if not UPLOAD_ROOT.exists():
        return set()
    return {path.relative_to(UPLOAD_ROOT).as_posix() for path in UPLOAD_ROOT.rglob("*")}


def outbox_files() -> set:
    if not EMAIL_OUTBOX_DIR.exists():
        return set()
    return {path.name for path in EMAIL_OUTBOX_DIR.glob("*.eml")}


class Tracker:
    """Remembers everything a test creates so it can be removed in foreign-key-safe order."""

    def __init__(self) -> None:
        self.patient_ids = set()
        self.staff_ids = set()
        self.center_ids = set()
        self.health_ids = set()
        self.extra_files = set()
        self.product_ids = set()
        # Notifications created from here on (also those sent to seeded staff) are removed by purge().
        with session_scope() as db:
            self.notification_floor = db.query(func.max(Notification.id)).scalar() or 0

    def purge(self, initial_uploads: set, initial_outbox: set) -> None:
        record_files = []
        with session_scope() as db:
            pids = list(self.patient_ids)
            sids = list(self.staff_ids)
            cids = list(self.center_ids)
            for patient in db.query(Patient).filter(Patient.id.in_(pids)).all():
                self.health_ids.add(patient.health_id)
            records = (
                db.query(MedicalRecord)
                .filter(or_(MedicalRecord.patient_id.in_(pids), MedicalRecord.uploaded_by_id.in_(sids)))
                .all()
            )
            rids = [record.id for record in records]
            record_files = [record.file_path for record in records]
            appointment_ids = [
                row[0]
                for row in db.query(Appointment.id)
                .filter(
                    or_(
                        Appointment.patient_id.in_(pids),
                        Appointment.doctor_id.in_(sids),
                        Appointment.assigned_by_id.in_(sids),
                        Appointment.center_id.in_(cids),
                    )
                )
                .all()
            ]
            # Pharmacy sales of the test patients / test pharmacies and the test products.
            item_ids = [
                row[0]
                for row in db.query(PrescriptionItem.id)
                .filter(or_(PrescriptionItem.patient_id.in_(pids), PrescriptionItem.record_id.in_(rids)))
                .all()
            ]
            prod_ids = list(self.product_ids) + [
                row[0] for row in db.query(PharmacyProduct.id).filter(PharmacyProduct.pharmacy_id.in_(cids)).all()
            ]
            bill_ids = [
                row[0]
                for row in db.query(PharmacyBill.id)
                .filter(
                    or_(
                        PharmacyBill.patient_id.in_(pids),
                        PharmacyBill.pharmacist_id.in_(sids),
                        PharmacyBill.pharmacy_id.in_(cids),
                    )
                )
                .all()
            ]
            db.query(Notification).filter(
                or_(
                    Notification.id > self.notification_floor,
                    Notification.patient_id.in_(pids),
                    Notification.staff_id.in_(sids),
                )
            ).delete(synchronize_session=False)
            db.query(PharmacyBillItem).filter(
                or_(
                    PharmacyBillItem.bill_id.in_(bill_ids),
                    PharmacyBillItem.product_id.in_(prod_ids),
                    PharmacyBillItem.prescription_item_id.in_(item_ids),
                )
            ).delete(synchronize_session=False)
            db.query(StockMovement).filter(
                or_(
                    StockMovement.bill_id.in_(bill_ids),
                    StockMovement.product_id.in_(prod_ids),
                    StockMovement.staff_id.in_(sids),
                )
            ).delete(synchronize_session=False)
            db.query(PharmacyBill).filter(PharmacyBill.id.in_(bill_ids)).delete(synchronize_session=False)
            db.query(PharmacyProduct).filter(PharmacyProduct.id.in_(prod_ids)).delete(synchronize_session=False)
            db.query(PrescriptionItem).filter(
                or_(
                    PrescriptionItem.patient_id.in_(pids),
                    PrescriptionItem.record_id.in_(rids),
                    PrescriptionItem.doctor_id.in_(sids),
                    PrescriptionItem.dispensed_by_id.in_(sids),
                )
            ).delete(synchronize_session=False)
            db.query(SurgeryOrder).filter(
                or_(SurgeryOrder.patient_id.in_(pids), SurgeryOrder.record_id.in_(rids), SurgeryOrder.doctor_id.in_(sids))
            ).delete(synchronize_session=False)
            db.query(DiagnosticOrder).filter(
                or_(
                    DiagnosticOrder.patient_id.in_(pids),
                    DiagnosticOrder.doctor_id.in_(sids),
                    DiagnosticOrder.appointment_id.in_(appointment_ids),
                    DiagnosticOrder.result_record_id.in_(rids),
                )
            ).delete(synchronize_session=False)
            db.query(Appointment).filter(Appointment.id.in_(appointment_ids)).delete(synchronize_session=False)
            db.flush()
            # The test's blocks are the chain tip: remove them newest first.
            blocks = (
                db.query(BlockchainBlock)
                .filter(BlockchainBlock.record_id.in_(rids))
                .order_by(BlockchainBlock.index.desc())
                .all()
            )
            for block in blocks:
                db.delete(block)
                db.flush()
            db.query(MedicalRecord).filter(MedicalRecord.id.in_(rids)).delete(synchronize_session=False)
            db.query(DoctorChamber).filter(
                or_(DoctorChamber.doctor_id.in_(sids), DoctorChamber.center_id.in_(cids))
            ).delete(synchronize_session=False)
            db.query(Staff).filter(Staff.id.in_(sids)).delete(synchronize_session=False)
            db.query(Patient).filter(Patient.id.in_(pids)).delete(synchronize_session=False)
            db.query(PharmacyCompliance).filter(PharmacyCompliance.center_id.in_(cids)).delete(synchronize_session=False)
            db.query(MedicalCenter).filter(MedicalCenter.id.in_(cids)).delete(synchronize_session=False)
            db.commit()

        for stored in record_files:
            try:
                path = resolve_storage_path(stored)
            except ValueError:
                continue
            if path.is_file():
                path.unlink()
        for path in self.extra_files:
            if path.is_file():
                path.unlink()
        for health_id in self.health_ids:
            folder = UPLOAD_ROOT / health_id
            if folder.relative_to(UPLOAD_ROOT).as_posix() in initial_uploads:
                continue
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
            for name in outbox_files() - initial_outbox:
                if f"_{health_id}_" in name:
                    (EMAIL_OUTBOX_DIR / name).unlink()
        self.patient_ids.clear()
        self.staff_ids.clear()
        self.center_ids.clear()


# --------------------------------------------------------------------------- client helpers
def csrf(client) -> str:
    with client.session_transaction() as session:
        token = session.get("_csrf_token")
    if not token:
        client.get("/login")
        with client.session_transaction() as session:
            token = session.get("_csrf_token")
    return token


def web_login(client, username: str, password: str):
    client.get("/login")
    return client.post("/login", data={"username": username, "password": password, "csrf_token": csrf(client)})


def web_post(client, url: str, data: dict, **kwargs):
    payload = dict(data)
    payload["csrf_token"] = csrf(client)
    return client.post(url, data=payload, **kwargs)


def flashes(client) -> str:
    with client.session_transaction() as session:
        return " ".join(str(message) for _category, message in session.get("_flashes", []))


def location(response) -> str:
    return response.headers.get("Location", "")


def api_register(api, **fields):
    return api.post("/api/auth/register", json=fields)


def api_auth(api, identifier: str, password: str) -> dict:
    response = api.post("/api/auth/login", json={"identifier": identifier, "password": password})
    return {"Authorization": f"Bearer {response.json().get('access_token', '')}"} if response.status_code == 200 else {}


def register_test_adult(api, tracker: Tracker, label: str):
    nid = f"NID-TEST-{rand_hex()}"
    mail = f"{rand_hex().lower()}@test.nhrs.local"
    response = api_register(
        api,
        full_name=f"{label} Testpatient {rand_hex(4)}",
        date_of_birth=years_ago(30),
        gender="Female",
        email=mail,
        password=TEST_PASSWORD,
        national_id=nid,
        phone="01700000000",
    )
    if response.status_code == 201:
        tracker.patient_ids.add(response.json()["patient_id"])
        tracker.health_ids.add(nid)
    return response, nid, mail


def staff_id(username: str) -> int:
    with session_scope() as db:
        staff = db.query(Staff).filter(Staff.username == username).first()
        if staff is None:
            raise RuntimeError(f"Seeded staff account {username} not found. Run `python seed.py` first.")
        return staff.id


def get_demo_record_id(db) -> int:
    record = db.query(MedicalRecord).filter(MedicalRecord.file_path == to_storage_path(DEMO_FILE)).first()
    if record is None:
        raise RuntimeError("Seeded demo record not found. Run `python seed.py` first.")
    return record.id


# --------------------------------------------------------------------------- TEST 1
def test_genesis_and_chain(ctx):
    section("TEST 1  Genesis block & full chain validation")
    with session_scope() as db:
        genesis = db.query(BlockchainBlock).filter(BlockchainBlock.index == 0).first()
        check("Genesis block #0 exists", genesis is not None)
        if genesis is not None:
            check(
                "Genesis has zero data_hash and previous_hash",
                genesis.data_hash == ZERO_HASH and genesis.previous_hash == ZERO_HASH,
            )
            canonical = compute_block_hash(0, GENESIS_TIME, ZERO_HASH, ZERO_HASH)
            check(
                "Genesis has the fixed timestamp and the canonical SHA-256 header hash",
                genesis.timestamp == GENESIS_TIME and genesis.block_hash == canonical,
                f"{genesis.timestamp} / {genesis.block_hash} != {canonical}",
            )
        valid, errors = is_chain_valid(db)
        check("is_chain_valid() returns True", valid, "; ".join(errors))


# --------------------------------------------------------------------------- TEST 2
def test_unmodified_file(ctx):
    section("TEST 2  Unmodified document verifies as authentic")
    with session_scope() as db:
        record_id = get_demo_record_id(db)
        result = verify_record(db, record_id)
        check(f"verify_record({record_id}) -> valid == True", result.get("valid") is True, str(result.get("error", "")))
        check(
            "computed_file_hash == stored_data_hash",
            result.get("computed_file_hash") == result.get("stored_data_hash"),
        )
        note(f"SHA-256 {result.get('stored_data_hash')}")


# --------------------------------------------------------------------------- TEST 3
def test_live_file_tampering(ctx):
    section("TEST 3  Simulated live file tampering (single byte flip)")
    with session_scope() as db:
        record_id = get_demo_record_id(db)
        record = db.get(MedicalRecord, record_id)
        path = resolve_storage_path(record.file_path)
        if not check("Demo file located on disk", path.is_file(), str(path)):
            return
        original = path.read_bytes()
        try:
            tampered = bytearray(original)
            position = len(tampered) // 2
            tampered[position] = (tampered[position] + 1) % 256
            path.write_bytes(bytes(tampered))
            note(f"Flipped 1 byte at offset {position} of {len(original)}")

            result = verify_record(db, record_id)
            check("verify_record() -> valid == False after tampering", result.get("valid") is False)
            check(
                "computed_file_hash != stored_data_hash",
                result.get("computed_file_hash") != result.get("stored_data_hash"),
            )
            check(
                "file_intact == False and block_intact == True",
                result.get("file_intact") is False and result.get("block_intact") is True,
            )
        finally:
            path.write_bytes(original)

        restored = verify_record(db, record_id)
        check("Original bytes restored -> valid == True again", restored.get("valid") is True)


# --------------------------------------------------------------------------- TEST 4
def test_block_header_tampering(ctx):
    section("TEST 4  Blockchain header tampering in SQLite")
    with session_scope() as db:
        block = db.query(BlockchainBlock).filter(BlockchainBlock.index == 1).first()
        if not check("Block #1 exists", block is not None):
            return
        original_hash = block.data_hash
        try:
            block.data_hash = "f" * 64
            db.commit()
            valid, errors = is_chain_valid(db)
            check("is_chain_valid() fails after editing block #1 data_hash", valid is False)
            if errors:
                note(errors[0])
            if block.record_id is not None:
                result = verify_record(db, block.record_id)
                check("verify_record() also reports block_intact == False", result.get("block_intact") is False)
        finally:
            block.data_hash = original_hash
            db.commit()
        valid, errors = is_chain_valid(db)
        check("Chain valid again after revert", valid, "; ".join(errors))


# --------------------------------------------------------------------------- TEST 5
def test_patient_scoping(ctx):
    section("TEST 5  JWT patient data scoping (FastAPI)")
    tracker = Tracker()
    other_nid = f"NID-TEST-{rand_hex()}"
    other_dir = UPLOAD_ROOT / other_nid
    other_file = other_dir / "private_lab_report.pdf"
    tracker.health_ids.add(other_nid)
    tracker.extra_files.add(other_file)
    try:
        with session_scope() as db:
            demo_record_id = get_demo_record_id(db)
            doctor = db.query(Staff).filter(Staff.role == "doctor").order_by(Staff.id).first()
            other_dir.mkdir(parents=True, exist_ok=True)
            other_file.write_bytes(b"%PDF-1.4\n% confidential lab report of another patient\n%%EOF\n")
            other = Patient(
                national_id=other_nid,
                full_name="Scope Test Patient",
                date_of_birth="1990-01-01",
                gender="Female",
                email=f"{rand_hex().lower()}@test.nhrs.local",
                password_hash=hash_password(TEST_PASSWORD),
            )
            db.add(other)
            db.flush()
            tracker.patient_ids.add(other.id)
            other_record = MedicalRecord(
                patient_id=other.id,
                uploaded_by_id=doctor.id,
                record_type="lab_report",
                description="Confidential record that must never be visible to NID-0001-DEMO.",
                file_path=to_storage_path(other_file),
                file_type="application/pdf",
            )
            db.add(other_record)
            db.commit()
            other_record_id = other_record.id

        with TestClient(api_app) as client:
            login = client.post("/api/auth/login", json={"national_id": DEMO_NID, "password": DEMO_NID})
            check("Login with legacy {\"national_id\": ...} -> 200 + token", login.status_code == 200 and "access_token" in login.json())
            login2 = client.post("/api/auth/login", json={"identifier": DEMO_NID, "password": DEMO_NID})
            check("Login with {\"identifier\": ...} -> 200 + token", login2.status_code == 200 and "access_token" in login2.json())
            token = login.json().get("access_token", "")
            auth = {"Authorization": f"Bearer {token}"}

            bad_login = client.post("/api/auth/login", json={"identifier": DEMO_NID, "password": "wrong-password"})
            check("Wrong password -> 401", bad_login.status_code == 401)

            records = client.get("/api/patients/me/records", headers=auth)
            ids = [r["id"] for r in records.json()] if records.status_code == 200 else []
            check("Own record list contains own record", demo_record_id in ids)
            check("Own record list excludes other patient's record", other_record_id not in ids)

            check("GET other patient's record detail -> 404",
                  client.get(f"/api/patients/me/records/{other_record_id}", headers=auth).status_code == 404)
            check("GET other patient's verify endpoint -> 404",
                  client.get(f"/api/patients/me/records/{other_record_id}/verify", headers=auth).status_code == 404)
            check("GET other patient's file (Bearer header) -> 404",
                  client.get(f"/api/files/{other_record_id}", headers=auth).status_code == 404)
            check("GET other patient's file (?token= query) -> 404",
                  client.get(f"/api/files/{other_record_id}", params={"token": token}).status_code == 404)

            own_file = client.get(f"/api/files/{demo_record_id}", params={"token": token})
            check(
                "GET own file via ?token= -> 200 with application/pdf",
                own_file.status_code == 200 and own_file.headers.get("content-type", "").startswith("application/pdf"),
            )
            own_verify = client.get(f"/api/patients/me/records/{demo_record_id}/verify", headers=auth)
            check("GET own verify -> valid == True", own_verify.status_code == 200 and own_verify.json().get("valid") is True)

            check("No token -> 401", client.get("/api/patients/me/records").status_code == 401)
            claims = jwt.decode(token, options={"verify_signature": False})
            base_claims = {key: value for key, value in claims.items() if key not in ("exp", "iat")}
            forged = create_access_token(base_claims).rsplit(".", 1)[0] + ".forgedsignature"
            check("Forged signature -> 401",
                  client.get("/api/patients/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401)
            expired = create_access_token(base_claims, expires_delta=timedelta(seconds=-10))
            check("Expired token -> 401",
                  client.get("/api/patients/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401)
    finally:
        tracker.purge(ctx["uploads"], ctx["outbox"])


# --------------------------------------------------------------------------- TEST 6
def test_age_based_registration(ctx):
    section("TEST 6  Age-based registration: NID for adults, auto Unique ID for minors")
    tracker = Tracker()
    try:
        with TestClient(api_app) as api:
            minor_mail = f"{rand_hex().lower()}@test.nhrs.local"
            minor = api_register(
                api,
                full_name=f"Minor Testpatient {rand_hex(4)}",
                date_of_birth=years_ago(12),
                gender="Male",
                email=minor_mail,
                password=TEST_PASSWORD,
                national_id=f"NID-TEST-{rand_hex()}",
            )
            minor_body = minor.json() if minor.status_code == 201 else {}
            if minor.status_code == 201:
                tracker.patient_ids.add(minor_body["patient_id"])
            uid = minor_body.get("health_id", "")
            check("Minor (12 y) registration -> 201", minor.status_code == 201, minor.text[:200])
            year = str(date.today().year)
            check(
                "Minor receives health_id UID-<year>-<6 digits>",
                uid.startswith(f"UID-{year}-") and len(uid) == len(f"UID-{year}-") + 6 and uid[-6:].isdigit(),
                uid,
            )
            note(f"Generated Unique ID: {uid}")
            with session_scope() as db:
                row = db.get(Patient, minor_body.get("patient_id", 0))
                check("Minor stored with national_id NULL and unique_id set",
                      row is not None and row.national_id is None and row.unique_id == uid)

            adult_nid = f"NID-TEST-{rand_hex()}"
            adult_mail = f"{rand_hex().lower()}@test.nhrs.local"
            no_nid = api_register(api, full_name="Adult Without NID", date_of_birth=years_ago(25), gender="Female",
                                  email=adult_mail, password=TEST_PASSWORD)
            check("Adult (25 y) without national_id -> 422", no_nid.status_code == 422, str(no_nid.status_code))
            adult = api_register(api, full_name=f"Adult Testpatient {rand_hex(4)}", date_of_birth=years_ago(25),
                                 gender="Female", email=adult_mail, password=TEST_PASSWORD, national_id=adult_nid)
            if adult.status_code == 201:
                tracker.patient_ids.add(adult.json()["patient_id"])
                tracker.health_ids.add(adult_nid)
            check("Adult with national_id -> 201, health_id == NID",
                  adult.status_code == 201 and adult.json().get("health_id") == adult_nid, adult.text[:200])

            check("Login with the NID -> 200",
                  api.post("/api/auth/login", json={"identifier": adult_nid, "password": TEST_PASSWORD}).status_code == 200)
            uid_login = api.post("/api/auth/login", json={"identifier": uid, "password": TEST_PASSWORD})
            check("Login with the Unique ID -> 200, is_minor True",
                  uid_login.status_code == 200 and uid_login.json().get("is_minor") is True)

            dup_nid = api_register(api, full_name="Duplicate NID Person", date_of_birth=years_ago(40), gender="Male",
                                   email=f"{rand_hex().lower()}@test.nhrs.local", password=TEST_PASSWORD, national_id=adult_nid)
            check("Duplicate NID -> 409", dup_nid.status_code == 409, str(dup_nid.status_code))
            if dup_nid.status_code == 201:
                tracker.patient_ids.add(dup_nid.json()["patient_id"])
            dup_mail = api_register(api, full_name="Duplicate Mail Person", date_of_birth=years_ago(40), gender="Male",
                                    email=adult_mail, password=TEST_PASSWORD, national_id=f"NID-TEST-{rand_hex()}")
            check("Duplicate e-mail -> 409", dup_mail.status_code == 409, str(dup_mail.status_code))
            if dup_mail.status_code == 201:
                tracker.patient_ids.add(dup_mail.json()["patient_id"])

        # Staff portal registration of a minor shows the generated Unique ID.
        web = web_app.test_client()
        web_login(web, "assistant_sarah", SEEDED_PASSWORDS["assistant_sarah"])
        portal_mail = f"{rand_hex().lower()}@test.nhrs.local"
        response = web_post(web, "/patients/register", {
            "full_name": f"Portal Minor {rand_hex(4)}",
            "date_of_birth": years_ago(9),
            "gender": "Female",
            "phone": "01800000000",
            "email": portal_mail,
            "national_id": "",
            "password": TEST_PASSWORD,
            "confirm_password": TEST_PASSWORD,
        })
        with session_scope() as db:
            row = db.query(Patient).filter(Patient.email == portal_mail).first()
            if row is not None:
                tracker.patient_ids.add(row.id)
            portal_uid = row.unique_id if row is not None else None
        check("Portal /patients/register (minor) -> 302 to the new chart",
              response.status_code == 302 and portal_uid is not None and location(response).endswith(f"/patients/{portal_uid}"),
              f"{response.status_code} {location(response)}")
        message = flashes(web)
        check("Portal flash shows the generated Unique ID", portal_uid is not None and portal_uid in message, message[:200])
        check("Portal minor stored without NID", portal_uid is not None and portal_uid.startswith("UID-"))
    finally:
        tracker.purge(ctx["uploads"], ctx["outbox"])


# --------------------------------------------------------------------------- TEST 7
def test_doctor_registration_and_triage(ctx):
    section("TEST 7  Doctor BMDC registration, chamber schedule, symptom triage & the patient's doctor choice")
    tracker = Tracker()
    username = f"test_dr_{rand_hex(6).lower()}"
    try:
        anon = web_app.test_client()
        anon.get("/doctors/register")
        form = {
            "full_name": f"Dr. Test {rand_hex(4)}",
            "username": username,
            "password": TEST_PASSWORD,
            "confirm_password": TEST_PASSWORD,
            "bmdc_number": "12345-X",
            "specialty": "Dermatologist",
            "qualification": "MBBS, FCPS (Dermatology)",
            "center_id": "1",
            "chamber_Saturday_available": "1",
            "chamber_Saturday_center_id": "1",
            "chamber_Saturday_start": "10:00",
            "chamber_Saturday_end": "13:00",
            "chamber_Saturday_room": "Room 101",
            "chamber_Tuesday_available": "1",
            "chamber_Tuesday_center_id": "2",
            "chamber_Tuesday_start": "17:00",
            "chamber_Tuesday_end": "20:30",
            "chamber_Tuesday_room": "Floor 3",
        }
        invalid = web_post(anon, "/doctors/register", form)
        with session_scope() as db:
            leaked = db.query(Staff).filter(func.lower(Staff.username) == username).first()
            if leaked is not None:
                tracker.staff_ids.add(leaked.id)
        check("Invalid BMDC '12345-X' -> 400 and no staff row", invalid.status_code == 400 and leaked is None,
              str(invalid.status_code))
        check("Error message names the invalid BMDC number", b"Invalid BMDC registration number" in invalid.data)

        with session_scope() as db:
            while True:
                digits = str(secrets.randbelow(80000) + 20000)
                if not bmdc_number_taken(db, f"BMDC-A-{digits}"):
                    break
        form["bmdc_number"] = f"a-{digits}"
        valid = web_post(anon, "/doctors/register", form)
        with session_scope() as db:
            doctor = db.query(Staff).filter(func.lower(Staff.username) == username).first()
            if doctor is not None:
                tracker.staff_ids.add(doctor.id)
                doctor_id = doctor.id
                chambers = sorted((c.day_of_week, c.start_time, c.end_time, c.center_id) for c in doctor.chambers)
                facts = (doctor.role, doctor.is_approved, doctor.bmdc_number)
            else:
                doctor_id, chambers, facts = None, [], (None, None, None)
        check(f"Valid BMDC 'a-{digits}' -> 302 to login", valid.status_code == 302 and location(valid).endswith("/login"),
              str(valid.status_code))
        check("Staff row: role doctor, is_approved False, canonical BMDC",
              facts == ("doctor", False, f"BMDC-A-{digits}"), str(facts))
        check("2 DoctorChamber rows (Saturday + Tuesday) stored",
              chambers == [("Saturday", "10:00", "13:00", 1), ("Tuesday", "17:00", "20:30", 2)], str(chambers))
        check("Flash says the BMDC registration awaits verification", "BMDC registration" in flashes(anon))

        pending = web_app.test_client()
        response = web_login(pending, username, TEST_PASSWORD)
        check("Pending doctor login -> 403 'pending administrator approval'",
              response.status_code == 403 and b"pending administrator approval" in response.data, str(response.status_code))
        with pending.session_transaction() as session:
            check("No session created for the pending doctor", "staff_id" not in session)

        admin = web_app.test_client()
        web_login(admin, "admin", SEEDED_PASSWORDS["admin"])
        toggle = web_post(admin, f"/admin/toggle-approval/staff/{doctor_id}", {})
        check("Admin approves via /admin/toggle-approval/staff/<id> -> 302", toggle.status_code == 302)
        approved = web_app.test_client()
        response = web_login(approved, username, TEST_PASSWORD)
        check("Approved doctor login -> 302 to /dashboard",
              response.status_code == 302 and location(response).endswith("/dashboard"), location(response))

        with TestClient(api_app) as api:
            listed = api.get("/api/doctors")
            listed_ids = [d["id"] for d in listed.json()] if listed.status_code == 200 else []
            check("Newly approved doctor appears in GET /api/doctors", doctor_id in listed_ids)

            registered, nid, _mail = register_test_adult(api, tracker, "Triage")
            auth = api_auth(api, nid, TEST_PASSWORD)
            triage = api.post("/api/patients/me/symptoms", json={"symptoms": "chest pain and palpitations"}, headers=auth)
            body = triage.json() if triage.status_code == 201 else {}
            check("POST /api/patients/me/symptoms -> 201", triage.status_code == 201, triage.text[:200])
            specialties = [s["specialty"] for s in body.get("suggested_specialties", [])]
            check("First suggested specialty is Cardiologist", specialties[:1] == ["Cardiologist"], str(specialties))
            john = next((d for d in body.get("doctors", []) if d.get("bmdc_number") == "BMDC-A-10421"), None)
            check("Suggested doctors include dr_john (BMDC-A-10421, Cardiologist)",
                  john is not None and john.get("specialty") == "Cardiologist")
            chamber_keys = ("day_of_week", "start_time", "end_time", "center_name", "center_address")
            check("dr_john's chambers carry day, hours, center name and address",
                  john is not None and len(john.get("chambers", [])) >= 1
                  and all(all(c.get(key) for key in chamber_keys) for c in john["chambers"]))
            appointment_id = body.get("appointment", {}).get("id")
            with session_scope() as db:
                appointment = db.get(Appointment, appointment_id) if appointment_id else None
                check("Appointment stored with status pending_assignment and NO doctor (the patient chooses)",
                      appointment is not None and appointment.status == "pending_assignment"
                      and appointment.doctor_id is None
                      and appointment.patient_id == registered.json().get("patient_id"))

            # The patient chooses the doctor; an unapproved doctor is refused.
            refused = api.post(f"/api/patients/me/appointments/{appointment_id}/doctor",
                               json={"doctor_id": staff_id("assistant_sarah")}, headers=auth)
            check("Booking a non-doctor -> 400", refused.status_code == 400, str(refused.status_code))
            booked = api.post(f"/api/patients/me/appointments/{appointment_id}/doctor",
                              json={"doctor_id": john["id"] if john else 0}, headers=auth)
            check("Patient books dr_john -> 200, status assigned", booked.status_code == 200
                  and booked.json().get("status") == "assigned" and booked.json().get("doctor_id") == (john or {}).get("id"),
                  booked.text[:200])
            feed = api.get("/api/patients/me/notifications", headers=auth)
            titles = [n["title"] for n in feed.json().get("notifications", [])] if feed.status_code == 200 else []
            check("Patient notified: 'Appointment booked with Dr. John Doe...'",
                  any(t.startswith("Appointment booked with Dr. John Doe") for t in titles), str(titles))
            with session_scope() as db:
                doctor_note = (
                    db.query(Notification)
                    .filter(Notification.staff_id == staff_id("dr_john"), Notification.title.like("New patient: Triage%"))
                    .first()
                )
                check("dr_john notified of the new patient (link to the chart)",
                      doctor_note is not None and doctor_note.link == f"/patients/{nid}")
    finally:
        tracker.purge(ctx["uploads"], ctx["outbox"])


# --------------------------------------------------------------------------- TEST 8
def test_clinical_pipeline(ctx):
    section("TEST 8  Full clinical pipeline: triage -> book doctor -> test -> report e-mail -> prescription -> pharmacy")
    tracker = Tracker()
    john_id = staff_id("dr_john")
    rahim_id = staff_id("pharma_rahim")
    symptoms_text = "Persistent dry cough with chest tightness and mild fever for five days"
    tampered_path = None
    tampered_original = None
    try:
        with TestClient(api_app) as api:
            registered, hid, patient_mail = register_test_adult(api, tracker, "Pipeline")
            patient_name = registered.json().get("full_name", "")
            check("Test patient registered through the API", registered.status_code == 201, registered.text[:200])
            auth = api_auth(api, hid, TEST_PASSWORD)
            triage = api.post("/api/patients/me/symptoms", json={"symptoms": symptoms_text}, headers=auth)
            appointment_id = triage.json().get("appointment", {}).get("id") if triage.status_code == 201 else None
            check("Patient submits symptoms -> appointment created", appointment_id is not None, triage.text[:200])

            assistant = web_app.test_client()
            web_login(assistant, "assistant_sarah", SEEDED_PASSWORDS["assistant_sarah"])
            assign = web_post(assistant, f"/appointments/{appointment_id}/assign", {"doctor_id": str(john_id)})
            with session_scope() as db:
                appointment = db.get(Appointment, appointment_id)
                assigned = (appointment.status, appointment.doctor_id, appointment.assigned_by_id) if appointment else None
            check("assistant_sarah assigns the appointment to dr_john",
                  assign.status_code == 302 and assigned == ("assigned", john_id, staff_id("assistant_sarah")), str(assigned))

            doctor = web_app.test_client()
            web_login(doctor, "dr_john", SEEDED_PASSWORDS["dr_john"])
            dashboard = doctor.get("/dashboard").get_data(as_text=True)
            check("dr_john's dashboard queue shows the patient's name and symptoms",
                  patient_name in dashboard and symptoms_text in dashboard and hid in dashboard)

            order = web_post(doctor, f"/patients/{hid}/order-diagnosis", {
                "test_name": "Chest X-Ray PA view",
                "instructions": "Fasting not required.",
                "appointment_id": str(appointment_id),
            })
            with session_scope() as db:
                orders = db.query(DiagnosticOrder).filter(DiagnosticOrder.patient_id == tracker_patient(tracker)).all()
                order_id = orders[0].id if len(orders) == 1 else None
                order_ok = len(orders) == 1 and orders[0].status == "ordered" and orders[0].doctor_id == john_id
            check("dr_john orders a diagnostic test (status ordered)", order.status_code == 302 and order_ok)
            api_orders = api.get("/api/patients/me/diagnostic-orders", headers=auth)
            check("Patient sees the order in GET /api/patients/me/diagnostic-orders",
                  api_orders.status_code == 200 and any(o["id"] == order_id and o["test_name"] == "Chest X-Ray PA view" for o in api_orders.json()))

            png = tiny_png()
            upload = web_post(assistant, f"/records/upload-image/{hid}", {
                "record_type": "lab_report",
                "description": "",
                "diagnostic_order_id": str(order_id),
                "send_email": "1",
                "file": (io.BytesIO(png), "chest_xray.png"),
            }, content_type="multipart/form-data")
            check("Assistant uploads the PNG report -> 302", upload.status_code == 302, str(upload.status_code))
            with session_scope() as db:
                report = (
                    db.query(MedicalRecord)
                    .filter(MedicalRecord.patient_id == tracker_patient(tracker), MedicalRecord.record_type == "lab_report")
                    .first()
                )
                report_id = report.id if report else None
                result = verify_record(db, report_id) if report else {}
                block_index = report.blockchain_block_index if report else None
                order_row = db.get(DiagnosticOrder, order_id) if order_id else None
                order_state = (order_row.status, order_row.result_record_id, order_row.completed_at is not None) if order_row else None
                mail_state = (report.email_sent, report.email_recipient) if report else None
                file_type = report.file_type if report else None
            check("Report anchored on the blockchain and verify_record valid",
                  report is not None and block_index is not None and result.get("valid") is True, str(result.get("error", "")))
            note(f"Report record #{report_id} sealed in block #{block_index}, SHA-256 {str(result.get('stored_data_hash'))[:16]}...")
            check("Stored as image/png", file_type == "image/png", str(file_type))
            check("Diagnostic order completed with result_record_id", order_state == ("completed", report_id, True), str(order_state))
            check("record.email_sent True, recipient = patient e-mail", mail_state == (True, patient_mail), str(mail_state))
            new_mails = sorted(name for name in outbox_files() - ctx["outbox"] if f"_{hid}_record{report_id}_" in name)
            check("An .eml for this record exists in the e-mail outbox", len(new_mails) == 1, str(new_mails))
            if new_mails:
                message = email.message_from_bytes((EMAIL_OUTBOX_DIR / new_mails[0]).read_bytes(), policy=policy.default)
                attachments = [part for part in message.iter_attachments()]
                check("E-mail addressed to the patient", patient_mail in str(message.get("To", "")), str(message.get("To")))
                check("E-mail carries the PNG report as attachment",
                      any(part.get_content_type() == "image/png" and part.get_payload(decode=True) == png for part in attachments))

            prescription = web_post(doctor, f"/records/new-prescription/{hid}", {
                "diagnosis": "Acute bronchitis",
                "clinical_notes": "Chest X-ray clear. Supportive care.",
                "follow_up": "Review after 7 days",
                "description": "Bronchitis prescription",
                "appointment_id": str(appointment_id),
                "complete_appointment": "1",
                "medicine_name": ["Azithromycin 500mg", "Salbutamol Inhaler 100mcg"],
                "dosage": ["1 tablet", "2 puffs"],
                "frequency": ["Once daily", "Every 6 hours as needed"],
                "duration": ["5 days", "14 days"],
                "medicine_instructions": ["After meal", "Rinse mouth after use"],
                "surgery_procedure": ["Bronchoscopy"],
                "surgery_urgency": ["elective"],
                "surgery_notes": ["Only if symptoms persist after the antibiotic course"],
                "surgery_date": [""],
            })
            check("dr_john issues the prescription -> 302", prescription.status_code == 302, str(prescription.status_code))
            with session_scope() as db:
                pid = tracker_patient(tracker)
                items = db.query(PrescriptionItem).filter(PrescriptionItem.patient_id == pid).order_by(PrescriptionItem.id).all()
                item_ids = [item.id for item in items]
                surgeries = db.query(SurgeryOrder).filter(SurgeryOrder.patient_id == pid).all()
                rx_record_id = items[0].record_id if items else None
                rx_valid = verify_record(db, rx_record_id).get("valid") if rx_record_id else False
                rx_record = db.get(MedicalRecord, rx_record_id) if rx_record_id else None
                rx_path = resolve_storage_path(rx_record.file_path) if rx_record else None
                appointment_status = db.get(Appointment, appointment_id).status
                items_ok = (
                    len(items) == 2
                    and [i.medicine_name for i in items] == ["Azithromycin 500mg", "Salbutamol Inhaler 100mcg"]
                    and all(i.doctor_id == john_id and i.record_id == rx_record_id and not i.is_dispensed for i in items)
                    and items[1].instructions == "Rinse mouth after use"
                )
                surgery_ok = (
                    len(surgeries) == 1
                    and surgeries[0].procedure_name == "Bronchoscopy"
                    and surgeries[0].status == "recommended"
                    and surgeries[0].record_id == rx_record_id
                )
            check("2 PrescriptionItem rows linked to the new prescription record", items_ok)
            check("1 SurgeryOrder row (Bronchoscopy, recommended) linked to it", surgery_ok)
            check("Prescription PDF anchored and verified", rx_valid is True and rx_record is not None and rx_record.file_type == "application/pdf")
            check("Linked appointment marked completed", appointment_status == "completed", appointment_status)
            api_rx = api.get("/api/patients/me/prescriptions", headers=auth)
            check("Patient sees both medicines via /api/patients/me/prescriptions",
                  api_rx.status_code == 200 and {i["id"] for i in api_rx.json()} == set(item_ids))
            api_surgery = api.get("/api/patients/me/surgeries", headers=auth)
            check("Patient sees the surgery via /api/patients/me/surgeries",
                  api_surgery.status_code == 200 and [s["procedure_name"] for s in api_surgery.json()] == ["Bronchoscopy"])

        pharmacist = web_app.test_client()
        response = web_login(pharmacist, "pharma_rahim", SEEDED_PASSWORDS["pharma_rahim"])
        check("pharma_rahim login -> 302 to the pharmacy site /pharmacy/",
              response.status_code == 302 and location(response).endswith("/pharmacy/"), location(response))
        product_name = f"Test Azithro {rand_hex(6)}"
        created = web_post(pharmacist, "/pharmacy/products/new", {
            "name": product_name, "strength": "500 mg", "category": "medicine", "generic_name": "Azithromycin",
            "dosage_form": "Tablet", "unit": "tablet", "manufacturer": "Test", "sku": "", "unit_price": "35.00",
            "stock_quantity": "50", "reorder_level": "5",
        })
        with session_scope() as db:
            product = db.query(PharmacyProduct).filter(PharmacyProduct.name == product_name).first()
            product_id = product.id if product is not None else None
            product_price = product.unit_price_paisa if product is not None else None
            if product_id is not None:
                tracker.product_ids.add(product_id)
        check("Pharmacist adds a priced product to the shop inventory",
              created.status_code == 302 and product_id is not None and product_price == 3500)
        page = pharmacist.get(f"/pharmacy/counter?q={hid}").get_data(as_text=True)
        check("Pharmacy counter shows both medicines and VERIFIED",
              "Azithromycin 500mg" in page and "Salbutamol Inhaler 100mcg" in page and "VERIFIED" in page and "TAMPERED" not in page)
        with session_scope() as db:
            patient_pk = db.get(PrescriptionItem, item_ids[0]).patient_id
        web_post(pharmacist, "/pharmacy/counter/cart/add",
                 {"patient_id": patient_pk, "product_id": product_id, "quantity": "3", "prescription_item_id": item_ids[0]})
        sale = web_post(pharmacist, "/pharmacy/counter/checkout",
                        {"patient_id": patient_pk, "payment_status": "paid", "payment_method": "cash"})
        with session_scope() as db:
            item = db.get(PrescriptionItem, item_ids[0])
            dispensed = (item.is_dispensed, item.dispensed_by_id, item.dispensed_at is not None)
            stock_left = db.get(PharmacyProduct, product_id).stock_quantity if product_id else None
            bill = db.query(PharmacyBill).filter(PharmacyBill.patient_id == patient_pk).first()
            bill_total = bill.total_paisa if bill is not None else None
        check("Checkout -> medicine dispensed by pharma_rahim, stock reduced, bill created",
              sale.status_code == 302 and "/pharmacy/bills/" in location(sale) and dispensed == (True, rahim_id, True)
              and stock_left == 47 and bill_total == 3 * 3500,
              f"{dispensed} stock={stock_left} total={bill_total}")
        api_bills = api.get("/api/patients/me/bills", headers=auth)
        check("Patient sees the itemised bill via /api/patients/me/bills",
              api_bills.status_code == 200 and len(api_bills.json()) == 1 and api_bills.json()[0]["status"] == "paid")

        # Tampered prescription: the pharmacy must refuse to dispense.
        tampered_path = rx_path
        tampered_original = rx_path.read_bytes()
        flipped = bytearray(tampered_original)
        flipped[len(flipped) // 2] ^= 0x01
        rx_path.write_bytes(bytes(flipped))
        page = pharmacist.get(f"/pharmacy/counter?q={hid}").get_data(as_text=True)
        check("After a 1-byte flip the pharmacy counter shows TAMPERED", "TAMPERED" in page)
        refused = web_post(pharmacist, "/pharmacy/counter/cart/add",
                           {"patient_id": patient_pk, "product_id": product_id, "quantity": "1", "prescription_item_id": item_ids[1]})
        with session_scope() as db:
            still = db.get(PrescriptionItem, item_ids[1]).is_dispensed
        with pharmacist.session_transaction() as flask_session:
            cart_lines = (flask_session.get("pharmacy_carts") or {}).values()
            in_cart = any(line.get("rx") == item_ids[1] for lines in cart_lines for line in lines)
        check("Allocating a TAMPERED prescription is refused server-side", refused.status_code == 302 and still is False and not in_cart)
        rx_path.write_bytes(tampered_original)
        tampered_path = None
        with session_scope() as db:
            check("Restored prescription verifies again", verify_record(db, rx_record_id).get("valid") is True)

        # Pharmacist approval gates.
        with session_scope() as db:
            careplus = db.query(MedicalCenter).filter(MedicalCenter.center_type == "pharmacy").order_by(MedicalCenter.id).first()
            unapproved = Staff(
                username=f"test_ph_{rand_hex(6).lower()}",
                password_hash=hash_password(TEST_PASSWORD),
                full_name="Unapproved Test Pharmacist",
                role="pharmacist",
                center_id=careplus.id,
                is_approved=False,
            )
            test_pharmacy = MedicalCenter(
                name=f"Test Pharmacy {rand_hex(6)}",
                center_type="pharmacy",
                address="House 1, Test Road, Dhaka",
                phone="01900000000",
                is_approved=True,
            )
            # A copy of CarePlus's verified Model Pharmacy licensing (all six requirements met).
            source = careplus.compliance
            licensing = PharmacyCompliance(
                center=test_pharmacy,
                **{
                    column.name: getattr(source, column.name)
                    for column in PharmacyCompliance.__table__.columns
                    if column.name not in ("id", "center_id", "reviewed_by_id", "created_at", "updated_at")
                },
            )
            unlicensed = MedicalCenter(
                name=f"Unlicensed Test Pharmacy {rand_hex(6)}",
                center_type="pharmacy",
                address="House 2, Test Road, Dhaka",
                is_approved=False,
            )
            db.add_all([unapproved, test_pharmacy, licensing, unlicensed])
            db.flush()
            tracker.center_ids.add(unlicensed.id)
            unlicensed_id = unlicensed.id
            revoked = Staff(
                username=f"test_ph_{rand_hex(6).lower()}",
                password_hash=hash_password(TEST_PASSWORD),
                full_name="Revoked-Pharmacy Test Pharmacist",
                role="pharmacist",
                center_id=test_pharmacy.id,
                is_approved=True,
            )
            db.add(revoked)
            db.commit()
            tracker.staff_ids.update({unapproved.id, revoked.id})
            tracker.center_ids.add(test_pharmacy.id)
            unapproved_name, revoked_name, test_pharmacy_id = unapproved.username, revoked.username, test_pharmacy.id

        blocked = web_app.test_client()
        response = web_login(blocked, unapproved_name, TEST_PASSWORD)
        check("Unapproved pharmacist login -> 403 'pending administrator approval'",
              response.status_code == 403 and b"pending administrator approval" in response.data, str(response.status_code))
        away = blocked.get("/pharmacy/")
        check("Unapproved pharmacist is redirected away from the pharmacy site",
              away.status_code == 302 and "/login" in location(away))

        revoked_client = web_app.test_client()
        response = web_login(revoked_client, revoked_name, TEST_PASSWORD)
        check("Pharmacist of an approved pharmacy signs in", response.status_code == 302)
        admin = web_app.test_client()
        web_login(admin, "admin", SEEDED_PASSWORDS["admin"])
        web_post(admin, f"/admin/toggle-approval/center/{test_pharmacy_id}", {})
        with session_scope() as db:
            revoked_state = db.get(MedicalCenter, test_pharmacy_id).is_approved
        check("Admin revokes the pharmacy center", revoked_state is False)
        kicked = revoked_client.get("/pharmacy/")
        check("Open session of that pharmacist is ended (302 to login)", kicked.status_code == 302 and "/login" in location(kicked))
        again = web_login(web_app.test_client(), revoked_name, TEST_PASSWORD)
        check("New login is refused with 403 (facility not approved)",
              again.status_code == 403 and b"not currently approved" in again.data, str(again.status_code))
        web_post(admin, f"/admin/toggle-approval/center/{test_pharmacy_id}", {})
        with session_scope() as db:
            check("Pharmacy approval restored", db.get(MedicalCenter, test_pharmacy_id).is_approved is True)

        # Model Pharmacy licensing gates (air conditioning, cold chain, Grade-A pharmacist, DGDA
        # licence, business & tax documents, pharmacist contract).
        web_post(admin, f"/admin/toggle-approval/center/{unlicensed_id}", {})
        with session_scope() as db:
            check("A pharmacy without verified licensing cannot be approved",
                  db.get(MedicalCenter, unlicensed_id).is_approved is False)
            db.get(MedicalCenter, test_pharmacy_id).compliance.verified_cold_chain = False
            db.commit()
        blocked_licence = web_login(web_app.test_client(), revoked_name, TEST_PASSWORD)
        check("Un-verifying one requirement (cold chain) blocks the pharmacist's sign-in",
              blocked_licence.status_code == 403 and b"Cold chain management" in blocked_licence.data,
              str(blocked_licence.status_code))
    finally:
        if tampered_path is not None and tampered_original is not None:
            tampered_path.write_bytes(tampered_original)
        tracker.purge(ctx["uploads"], ctx["outbox"])


def tracker_patient(tracker: Tracker) -> int:
    return next(iter(tracker.patient_ids))


# --------------------------------------------------------------------------- residue check
def test_no_residue(ctx):
    section("FINAL  Database, ledger, uploads and outbox left exactly as found")
    after = snapshot_counts()
    before = ctx["counts"]
    changed = {name: (before.get(name), after.get(name)) for name in before if before.get(name) != after.get(name)}
    check("Row counts of every table unchanged", not {k: v for k, v in changed.items() if k != "__chain_tip__"}, str(changed))
    check("Chain tip index unchanged", before["__chain_tip__"] == after["__chain_tip__"],
          f"{before['__chain_tip__']} -> {after['__chain_tip__']}")
    check("E-mail outbox file count unchanged", len(outbox_files()) == len(ctx["outbox"]),
          f"{len(ctx['outbox'])} -> {len(outbox_files())}")
    uploads = snapshot_uploads()
    check("Uploads folder tree unchanged", uploads == ctx["uploads"], str(sorted(uploads ^ ctx["uploads"]))[:300])
    with session_scope() as db:
        valid, errors = is_chain_valid(db)
    check("is_chain_valid() is True at the end", valid, "; ".join(errors))


def main() -> int:
    if sys.platform == "win32":
        os.system("")
    print(f"{BOLD}{'=' * 72}{RESET}")
    print(f"{BOLD}  NHRS 2.0 Blockchain Tamper Detection & Clinical Workflow - Automated Proof{RESET}")
    print(f"{BOLD}{'=' * 72}{RESET}")

    init_db()
    web_app.config["TESTING"] = True
    ctx = {"counts": snapshot_counts(), "uploads": snapshot_uploads(), "outbox": outbox_files()}
    tests = [
        test_genesis_and_chain,
        test_unmodified_file,
        test_live_file_tampering,
        test_block_header_tampering,
        test_patient_scoping,
        test_age_based_registration,
        test_doctor_registration_and_triage,
        test_clinical_pipeline,
        test_no_residue,
    ]
    for test in tests:
        try:
            test(ctx)
        except Exception as exc:
            check(f"{test.__name__} raised {exc.__class__.__name__}: {exc}", False)
            traceback.print_exc()

    passed = sum(1 for _, ok in results if ok)
    failed = len(results) - passed
    colour = GREEN if failed == 0 else RED
    print(f"\n{BOLD}{'=' * 72}{RESET}")
    print(f"{BOLD}{colour}  {passed} passed, {failed} failed  ({len(results)} checks){RESET}")
    print(f"{BOLD}{'=' * 72}{RESET}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
