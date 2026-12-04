# National Digital Health Record System (NHRS)
## Unified Master Implementation Prompt (Phase I + Phase II Complete)

> **Project Reference**: Daffodil International University (DIU) — Department of CSE  
> **Course**: Final Year Design Project (FYDP Phase-I & Phase-II), Summer 2026  
> **Project Title**: *National Digital Health Record System (NHRS) – Secured with Blockchain-Based Tamper Detection*  
> **Authors**: Al Nahian (0242310005101819) & Md. Jubaer Hossain (0242310005101423)  
> **Supervisors**: Shah Md. Tanvir Siddiquee & Mushfiqur Rahman  

---

### About This Unified Prompt

This document merges **100% of [MASTER_PROJECT_PROMPT.md](file:///c:/Users/devna/OneDrive/Documents/National%20Health%20Record%20System/MASTER_PROJECT_PROMPT.md)** and **100% of [PHASE2_MODIFICATION_PROMPT.md](file:///c:/Users/devna/OneDrive/Documents/National%20Health%20Record%20System/PHASE2_MODIFICATION_PROMPT.md)** into **one single, cohesive, unabridged master prompt**.

It works both:
- **From scratch** (building the entire NHRS system end-to-end in one run), and
- **On an existing NHRS repository** (upgrading and migrating the database and codebase cleanly in place without breaking `NID-0001-DEMO` or existing blockchain records).

Copy everything inside the prompt block below and pass it to your coding agent.

---

```markdown
You are an expert principal software engineer, healthcare systems architect, and cybersecurity specialist. You are tasked with building (or upgrading in place, if files already exist) the complete, production-grade, bug-free codebase for the "National Digital Health Record System (NHRS) - Secured with Blockchain-Based Tamper Detection" according to the Daffodil International University (DIU) FYDP Phase-I and Phase-II specifications.

CRITICAL INSTRUCTIONS:
1. DO NOT USE PLACEHOLDERS, TRUNCATIONS, ABBREVIATIONS, OR `# TODO` COMMENTS. Every Python module, SQLAlchemy model, FastAPI endpoint, Flask route, Jinja2 template, Flutter screen, seed script, test suite, and documentation file must be 100% complete and runnable.
2. If you are running inside an existing NHRS workspace, inspect existing files first (`shared/`, `fastapi_patient_api/`, `staff_web/`, `patient_app/`, `seed.py`, `test_tamper_detection.py`, `.env`) and preserve all working blockchain integrity guarantees, existing demo credentials (`NID-0001-DEMO`, `admin`, `dr_john`, `assistant_sarah`), and backwards compatibility.
3. Implement an idempotent SQLite migration helper inside `shared/database.py` (invoked by `init_db()`) so that if `health_records.db` already exists on disk, new tables are created and existing tables (such as `patients`, `staff`, and `medical_records`) are safely migrated without losing existing rows.

================================================================================
SECTION 1: SYSTEM ARCHITECTURE, CLINICAL WORKFLOW & CORE SAFEGUARDS
================================================================================

1. Multi-Service Dual-Client Architecture:
- Client Layer:
  * Medical Staff, Diagnostic Center, Pharmacy & Admin Web Portal: Flask + Jinja2 + Bootstrap 5 (Port 5000), Session authentication + CSRF protection + Role-Based Access Control (RBAC: `admin`, `doctor`, `assistant`, `pharmacist`) + facility/account approval checks.
  * Patient Mobile App: Flutter 3.x (Material 3 clinical light theme matching the staff portal), connects to FastAPI Patient API (Port 8000) via Bearer JWT.
- Application Layer:
  * Flask Web Portal (`staff_web/`, Port 5000)
  * FastAPI Patient REST API (`fastapi_patient_api/`, Port 8000)
- Shared Core Package (`shared/`):
  * `database.py`: SQLAlchemy engine, `SessionLocal`, `init_db()`, idempotent SQLite schema migration, `get_db()`, `session_scope()`, `to_storage_path()`, `resolve_storage_path()`.
  * `models.py`: Single source of truth ORM schema (`Patient`, `MedicalCenter`, `Staff`, `DoctorChamber`, `Appointment`, `DiagnosticOrder`, `MedicalRecord`, `PrescriptionItem`, `SurgeryOrder`, `BlockchainBlock`).
  * `auth_utils.py`: PBKDF2-SHA256 (`pbkdf2:sha256:600000`) password hashing via `werkzeug.security` + HS256 JWT tokens via `PyJWT`.
  * `blockchain.py`: Single-node, SHA-256 hash-linked ledger with Genesis Block #0, restart-resilient dynamic tip recovery (`MAX(index)`), atomic transaction anchoring, single-record verification (`verify_record`), and full-chain validation (`is_chain_valid`, `block_link_report`).
  * `pdf_generator.py`: Dependency-free standards-compliant A4 PDF generator for digitally signed prescriptions (supporting diagnosis, structured medicines, clinical notes, follow-up, and recommended surgeries).
  * `symptom_triage.py`: Deterministic clinical symptom-to-specialty triage engine matching patient symptoms + age to medical specialties and approved doctors.
  * `email_utils.py`: Diagnostic report email delivery service sending PDF/image attachments + blockchain verification summary to `patient.email` via SMTP, with an automatic local `.eml` outbox fallback (`uploads/_email_outbox/`) when SMTP is not configured.
- Data Layer:
  * Central SQLite database (`health_records.db`) holding all patient profiles, symptoms, appointments, diagnostic orders, uploaded reports, medicines, surgeries, and blockchain blocks.
  * Document repository (`uploads/<HEALTH_ID>/<filename>`) storing verified PDF, JPG, and PNG files up to 10 MB.

2. Security Separation & Integrity Guarantees:
- Transport Security (HTTPS + JWT): The Flutter app sends `Authorization: Bearer <token>` (HS256 JWT carrying `sub = patient.health_id`). Every protected FastAPI route verifies the signature and re-queries the database (`Patient.national_id == sub OR Patient.unique_id == sub`), enforcing strict per-patient data isolation.
- Data Integrity (Blockchain Ledger): Every uploaded prescription, lab report, scan, or diagnostic image is fingerprinted with `SHA-256(raw_file_bytes)` and anchored in a `BlockchainBlock` (`block_hash = SHA-256(f"{index}{timestamp.isoformat()}{data_hash}{previous_hash}")`) inside the EXACT SAME database transaction as `MedicalRecord`.
- File Signature & Path Safety: File types are verified via magic bytes (`%PDF-`, JPEG `\xff\xd8\xff`, PNG `\x89PNG\r\n\x1a\n`), never trusting client extensions, and paths are sandboxed inside `UPLOAD_ROOT`.
- MIME-Accurate Streaming: `MedicalRecord.file_type` is passed directly to FastAPI `FileResponse(media_type=...)` and Flask `send_file(mimetype=...)`.

3. End-to-End Clinical Workflow (Phase I + Phase II):
- Step 1 (Dual Registration — Patients & Doctors):
  * Patients >= 18 years old register with their National ID (`national_id`); patients < 18 years old automatically receive a system-generated Unique ID (`unique_id`, e.g., `UID-2026-849201`) with `national_id = None`. All new patients provide an `email`. Both IDs work for login, mobile access, clinic intake, and pharmacy lookup.
  * Doctors can self-register on the web portal (`/doctors/register`) with a valid **BMDC (Bangladesh Medical and Dental Council) registration number**, their **medical specialty**, qualification, and **daily chamber details** (available medical/diagnostic centers, days of week, hours, and room for each day). Newly self-registered doctors enter pending Admin BMDC verification (`is_approved=False`) and appear in patient referrals once approved.
- Step 2 (Symptom Triage & Doctor/Chamber Reachability): In the Flutter app, the patient writes their illness symptoms. The system analyzes symptoms (+ age, surfacing `Pediatrician` if < 18), suggests matching medical specialties, lists matching approved doctors along with their **BMDC number, specialty, and daily chamber schedule (medical/diagnostic center name, address, phone, available days & hours)** so the patient can reach them, and saves an `Appointment` (`status="pending_assignment"`).
- Step 3 (Center Intake & Assistant Assignment): The patient visits a medical/diagnostic center. A medical assistant looks up the patient by NID or Unique ID, reviews their reported symptoms (or records walk-in symptoms), and appoints them to the respective specialist doctor.
- Step 4 (Doctor Queue & Diagnostic Orders): The doctor sees their assigned patients and symptoms on their dashboard, opens the patient's centralized chart, and assigns necessary diagnostic tests (`DiagnosticOrder`). The patient sees ordered tests and approved diagnostic centers in the Flutter app.
- Step 5 (Diagnostic Upload, Blockchain Anchoring & Email Delivery): The patient visits an approved diagnostic center. The assistant uploads the lab report or diagnostic image (linking it to the `DiagnosticOrder`), anchors it atomically on the blockchain, and emails the report + image/PDF attachment to the patient's `email`.
- Step 6 (Central Chart Review, Prescriptions & Surgeries): The doctor views the uploaded reports and images in the patient's central chart, verifies blockchain integrity, and issues a digitally signed prescription containing structured medicines (`PrescriptionItem`) and/or recommended surgeries (`SurgeryOrder`)—anchored atomically as a PDF in `MedicalRecord` + `BlockchainBlock`.
- Step 7 (Approved Pharmacy Owner Portal): An approved pharmacist (`role="pharmacist"`, `is_approved=True`, linked to an approved pharmacy) logs into the Pharmacy Dashboard, enters the patient's NID or Unique ID, views all prescribed medicines along with real-time blockchain verification badges (`VERIFIED` vs `TAMPERED`), and marks dispensed items as `Dispensed`.

================================================================================
SECTION 2: COMPLETE FILE TREE TO GENERATE
================================================================================

Ensure every file below exists and is 100% implemented:

.env
requirements.txt
wsgi.py
seed.py
test_tamper_detection.py
README.md
VIVA_DEFENSE_NOTES.md

shared/__init__.py
shared/database.py
shared/models.py
shared/auth_utils.py
shared/blockchain.py
shared/pdf_generator.py
shared/symptom_triage.py
shared/email_utils.py

fastapi_patient_api/__init__.py
fastapi_patient_api/schemas.py
fastapi_patient_api/routers/__init__.py
fastapi_patient_api/routers/auth.py
fastapi_patient_api/routers/patients.py
fastapi_patient_api/main.py

staff_web/__init__.py
staff_web/app.py
staff_web/static/css/style.css
staff_web/templates/base.html
staff_web/templates/login.html
staff_web/templates/dashboard.html
staff_web/templates/appointments.html
staff_web/templates/patient_detail.html
staff_web/templates/register_patient.html
staff_web/templates/register_doctor.html
staff_web/templates/doctor_profile.html
staff_web/templates/new_prescription.html
staff_web/templates/upload_image.html
staff_web/templates/pharmacy_dashboard.html
staff_web/templates/admin_approvals.html
staff_web/templates/blockchain_audit.html

patient_app/pubspec.yaml
patient_app/lib/main.dart
patient_app/lib/theme/palette.dart
patient_app/lib/widgets/fade_slide_in.dart
patient_app/lib/models/patient.dart
patient_app/lib/models/medical_record.dart
patient_app/lib/models/clinical_models.dart
patient_app/lib/services/api_service.dart
patient_app/lib/screens/login_screen.dart
patient_app/lib/screens/register_screen.dart
patient_app/lib/screens/home_shell.dart
patient_app/lib/screens/records_list_screen.dart
patient_app/lib/screens/record_detail_screen.dart
patient_app/lib/screens/symptoms_screen.dart
patient_app/lib/screens/orders_centers_screen.dart
patient_app/lib/screens/profile_screen.dart

================================================================================
SECTION 3: DETAILED MODULE & FILE SPECIFICATIONS
================================================================================

--------------------------------------------------------------------------------
1. ENVIRONMENT & DEPENDENCIES (`.env`, `requirements.txt`, `wsgi.py`)
--------------------------------------------------------------------------------
`.env`:
- SECRET_KEY="nhrs-super-secure-production-ready-jwt-and-session-secret-key-2026"
- ALGORITHM="HS256"
- ACCESS_TOKEN_EXPIRE_MINUTES=1440
- FLASK_SECRET_KEY="nhrs-flask-staff-web-portal-secret-key-2026"
- DATABASE_URL="sqlite:///health_records.db"
- UPLOAD_DIR="uploads"
- MAX_CONTENT_LENGTH=10485760
- FLASK_DEBUG=0
- SMTP_HOST=""
- SMTP_PORT=587
- SMTP_USER=""
- SMTP_PASSWORD=""
- SMTP_FROM="noreply@nhrs.local"
- SMTP_USE_TLS=true
- EMAIL_DRY_RUN=true

`requirements.txt`:
fastapi>=0.110.0
uvicorn[standard]>=0.28.0
flask>=3.0.2
flask-login>=0.6.3
sqlalchemy>=2.0.28
pydantic>=2.6.4
pyjwt>=2.8.0
werkzeug>=3.0.1
python-multipart>=0.0.9
python-dotenv>=1.0.1
requests>=2.31.0
httpx>=0.27.0

`wsgi.py`:
- Exposes `application` (Flask app from `staff_web.app`) for production WSGI servers if needed.

--------------------------------------------------------------------------------
2. SHARED DATABASE & MIGRATION (`shared/database.py`)
--------------------------------------------------------------------------------
- Anchor relative SQLite paths to `PROJECT_ROOT` so Flask, FastAPI, `seed.py`, and tests always open the exact same `health_records.db`.
- `engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})`
- `SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)`
- `Base = declarative_base()`
- `utcnow() -> datetime`: naive UTC (`datetime.now(timezone.utc).replace(tzinfo=None)`).
- `get_db()` generator for FastAPI, `session_scope()` context manager for scripts/tests.
- `to_storage_path(absolute_path)` & `resolve_storage_path(stored_path)` (enforcing `UPLOAD_ROOT` boundary).
- `init_db()`:
  * Registers all models on `Base.metadata`, calls `Base.metadata.create_all(bind=engine)`, creates `UPLOAD_ROOT` and `UPLOAD_ROOT / "_email_outbox"`.
  * Runs idempotent `migrate_db(engine)`:
    1. Inspects `patients` table columns & nullability via SQLite `PRAGMA table_info(patients)`:
       - If `national_id` is currently `notnull == 1`, safely rebuilds the `patients` table inside a transaction (`PRAGMA foreign_keys=OFF`, create `patients_new` with `national_id` nullable + `unique_id` + `email`, copy all existing rows, drop old `patients`, rename `patients_new`, recreate indexes, `PRAGMA foreign_keys=ON`).
       - Otherwise, uses `ALTER TABLE patients ADD COLUMN ...` for any missing columns (`unique_id`, `email`) + unique indexes.
    2. Inspects `staff` table: adds missing `specialty`, `center_id`, `is_approved` (`DEFAULT 1`), `bmdc_number`, `qualification` columns (plus unique index on `bmdc_number` if missing).
    3. Inspects `medical_records` table: adds missing `email_sent` (`DEFAULT 0`), `email_sent_at`, `email_recipient` columns.
    4. Creates any new tables (`medical_centers`, `doctor_chambers`, `appointments`, `diagnostic_orders`, `prescription_items`, `surgery_orders`).

--------------------------------------------------------------------------------
3. SHARED ORM MODELS (`shared/models.py`)
--------------------------------------------------------------------------------
Implement 10 SQLAlchemy models:

1. `Patient`:
   - `id` (PK), `national_id` (String(50), unique, index, nullable=True), `unique_id` (String(50), unique, index, nullable=True), `full_name` (String(100), nullable=False), `date_of_birth` (String(20), nullable=False, YYYY-MM-DD), `gender` (String(20), nullable=False), `phone` (String(30), nullable=True), `email` (String(120), unique, index, nullable=True), `password_hash` (String(255), nullable=False), `created_at` (DateTime, default=utcnow).
   - Helper properties:
     * `health_id`: returns `self.national_id or self.unique_id`.
     * `id_type`: returns `"NID"` if `self.national_id` else `"Unique ID (Under 18)"`.
     * `age`: integer age calculated from `date_of_birth` against `utcnow().date()`.
     * `is_minor`: `self.age < 18`.
   - Relationships: `records` (`MedicalRecord`, ordered desc), `appointments` (`Appointment`), `diagnostic_orders` (`DiagnosticOrder`), `prescription_items` (`PrescriptionItem`), `surgery_orders` (`SurgeryOrder`).

2. `MedicalCenter`:
   - `id` (PK), `name` (String(150), nullable=False), `center_type` (String(30), nullable=False: `"medical_center"`, `"diagnostic_center"`, `"pharmacy"`), `address` (String(255), nullable=False), `phone` (String(30), nullable=True), `email` (String(120), nullable=True), `is_approved` (Boolean, default=True, nullable=False), `created_at` (DateTime, default=utcnow).
   - Relationships: `staff_members`, `appointments`.

3. `Staff`:
   - `id` (PK), `username` (String(50), unique, index, nullable=False), `password_hash` (String(255), nullable=False), `full_name` (String(100), nullable=False), `role` (String(20), nullable=False: `"admin"`, `"doctor"`, `"assistant"`, `"pharmacist"`), `specialty` (String(100), nullable=True), `bmdc_number` (String(50), unique, index, nullable=True — required for doctors, validated against BMDC format e.g. `A-12345`, `D-12345`, or `BMDC-A-12345`), `qualification` (String(150), nullable=True, e.g. `"MBBS, FCPS (Cardiology)"`), `center_id` (Integer, ForeignKey("medical_centers.id"), nullable=True — primary center), `is_approved` (Boolean, default=True, nullable=False), `created_at` (DateTime, default=utcnow).
   - Relationships: `center` (`MedicalCenter`), `chambers` (`DoctorChamber`, back_populates="doctor", cascade="all, delete-orphan"), `uploaded_records` (`MedicalRecord`).

4. `DoctorChamber`:
   - `id` (PK), `doctor_id` (Integer, ForeignKey("staff.id"), nullable=False, index=True), `center_id` (Integer, ForeignKey("medical_centers.id"), nullable=False), `day_of_week` (String(15), nullable=False: `"Saturday"`, `"Sunday"`, `"Monday"`, `"Tuesday"`, `"Wednesday"`, `"Thursday"`, `"Friday"`), `start_time` (String(20), nullable=False, e.g. `"16:00"`), `end_time` (String(20), nullable=False, e.g. `"20:00"`), `room_or_floor` (String(100), nullable=True), `is_available` (Boolean, default=True, nullable=False).
   - Relationships: `doctor` (`Staff`, back_populates="chambers"), `center` (`MedicalCenter`).

5. `Appointment`:
   - `id` (PK), `patient_id` (FK `patients.id`, nullable=False, index=True), `center_id` (FK `medical_centers.id`, nullable=True), `doctor_id` (FK `staff.id`, nullable=True), `assigned_by_id` (FK `staff.id`, nullable=True), `symptoms` (Text, nullable=False), `suggested_specialties` (Text, nullable=True, JSON string), `status` (String(30), default="pending_assignment", nullable=False: `"pending_assignment"`, `"assigned"`, `"in_consultation"`, `"completed"`), `created_at` (DateTime, default=utcnow), `assigned_at` (DateTime, nullable=True), `completed_at` (DateTime, nullable=True).
   - Relationships: `patient`, `center`, `doctor` (foreign_keys=[doctor_id]), `assigned_by` (foreign_keys=[assigned_by_id]), `diagnostic_orders`.

6. `MedicalRecord`:
   - `id` (PK), `patient_id` (FK `patients.id`, nullable=False, index=True), `uploaded_by_id` (FK `staff.id`, nullable=False), `record_type` (String(50), nullable=False: `"prescription"`, `"lab_report"`, `"scan"`, `"diagnostic_image"`), `description` (Text, nullable=False), `file_path` (String(255), nullable=False), `file_type` (String(50), nullable=False), `uploaded_at` (DateTime, default=utcnow, nullable=False), `email_sent` (Boolean, default=False, nullable=False), `email_sent_at` (DateTime, nullable=True), `email_recipient` (String(120), nullable=True).
   - Relationships: `patient`, `uploaded_by`, `blockchain_block` (`BlockchainBlock`, uselist=False, cascade="all, delete-orphan"), `prescription_items` (`PrescriptionItem`), `surgery_orders` (`SurgeryOrder`).

7. `DiagnosticOrder`:
   - `id` (PK), `appointment_id` (FK `appointments.id`, nullable=True), `patient_id` (FK `patients.id`, nullable=False, index=True), `doctor_id` (FK `staff.id`, nullable=False), `test_name` (String(150), nullable=False), `instructions` (Text, nullable=True), `status` (String(30), default="ordered", nullable=False: `"ordered"`, `"completed"`), `result_record_id` (FK `medical_records.id`, nullable=True), `created_at` (DateTime, default=utcnow), `completed_at` (DateTime, nullable=True).
   - Relationships: `patient`, `doctor`, `appointment`, `result_record`.

8. `PrescriptionItem`:
   - `id` (PK), `record_id` (FK `medical_records.id`, nullable=False, index=True), `patient_id` (FK `patients.id`, nullable=False, index=True), `doctor_id` (FK `staff.id`, nullable=False), `medicine_name` (String(150), nullable=False), `dosage` (String(100), nullable=False), `frequency` (String(100), nullable=False), `duration` (String(100), nullable=False), `instructions` (Text, nullable=True), `is_dispensed` (Boolean, default=False, nullable=False), `dispensed_by_id` (FK `staff.id`, nullable=True), `dispensed_at` (DateTime, nullable=True), `created_at` (DateTime, default=utcnow).
   - Relationships: `record`, `patient`, `doctor` (foreign_keys=[doctor_id]), `dispensed_by` (foreign_keys=[dispensed_by_id]).

9. `SurgeryOrder`:
   - `id` (PK), `patient_id` (FK `patients.id`, nullable=False, index=True), `doctor_id` (FK `staff.id`, nullable=False), `record_id` (FK `medical_records.id`, nullable=True), `procedure_name` (String(200), nullable=False), `urgency` (String(30), default="elective", nullable=False: `"elective"`, `"urgent"`, `"emergency"`), `notes` (Text, nullable=True), `scheduled_date` (String(20), nullable=True), `status` (String(30), default="recommended", nullable=False: `"recommended"`, `"scheduled"`, `"completed"`), `created_at` (DateTime, default=utcnow).
   - Relationships: `patient`, `doctor`, `record`.

10. `BlockchainBlock`:
   - `index` (Integer, primary_key=True, autoincrement=False), `timestamp` (DateTime, default=utcnow, nullable=False), `record_id` (Integer, ForeignKey("medical_records.id"), nullable=True, unique=True), `data_hash` (String(64), nullable=False), `previous_hash` (String(64), nullable=False), `block_hash` (String(64), nullable=False).
   - Relationship: `record`.

Include `to_dict()` methods on all models.

--------------------------------------------------------------------------------
4. SHARED AUTH, BLOCKCHAIN, PDF, TRIAGE & EMAIL (`shared/`)
--------------------------------------------------------------------------------
- `shared/auth_utils.py`:
  * `hash_password()`, `verify_password()` (`pbkdf2:sha256:600000`, constant-time dummy hash check when user missing), `create_access_token()`, `decode_access_token()` (HS256, `require: ["exp", "iat", "sub"]`).
  * Also provide `calculate_age(date_of_birth: str) -> int` and `generate_unique_patient_id(db: Session) -> str` (producing unique `UID-{year}-{6_digits}` not present in `patients.unique_id`) and `lookup_patient_by_health_id(db: Session, identifier: str) -> Optional[Patient]` (matching either `national_id` or `unique_id`) — either here or in `shared/patient_helpers.py` / `shared/models.py` so FastAPI and Flask share the exact same registration & lookup logic!
- `shared/blockchain.py`:
  * `compute_block_hash(index, timestamp, data_hash, previous_hash)` -> `SHA-256(f"{index}{timestamp.isoformat()}{data_hash}{previous_hash}")`.
  * `sha256_bytes(file_bytes)`.
  * `ensure_genesis_block(db, commit=True)` -> creates Block #0 (`GENESIS_TIME = datetime(2026, 1, 1, 10, 0, 0)`, `data_hash = "0"*64`, `previous_hash = "0"*64`).
  * `add_block(db, record_id, file_bytes)` -> queries tip via `order_by(BlockchainBlock.index.desc()).first()`, adds block to session and flushes (caller commits atomically with `MedicalRecord`).
  * `verify_record(db, record_id)` -> verifies record exists, block exists, file exists within `UPLOAD_ROOT`, recomputes raw file SHA-256 and block header SHA-256, returns detailed verification dict (`valid`, `record_id`, `block_index`, `stored_data_hash`, `computed_file_hash`, `block_hash`, `previous_hash`, `checked_at`, `file_intact`, `block_intact`).
  * `is_chain_valid(db)` -> walks blocks `0..N`, returns `(bool, List[str])`.
  * `block_link_report(db)` -> per-block `hash_ok` and `link_ok` statuses for `blockchain_audit.html`.
- `shared/pdf_generator.py`:
  * Dependency-free valid PDF 1.4 generator (`build_pdf`, `build_prescription_pdf`).
  * Extend `build_prescription_pdf(...)` to accept optional `surgeries: Optional[str] = None` so recommended surgical procedures are printed clearly on the digitally signed prescription PDF.
- `shared/symptom_triage.py`:
  * Deterministic clinical keyword & phrase matching across specialties:
    `Cardiologist`, `Pulmonologist`, `Neurologist`, `Gastroenterologist`, `Dermatologist`, `Orthopedic Surgeon`, `ENT Specialist`, `Pediatrician`, `General Physician`.
  * `analyze_symptoms(symptoms_text: str, patient_age: Optional[int] = None) -> List[dict]` returning ranked specialties with `specialty`, `score`, `matched_keywords`, and `reason`. If `patient_age is not None and patient_age < 18`, include `Pediatrician` in suggestions.
  * `suggest_doctors(db: Session, symptoms_text: str, patient_age: Optional[int] = None) -> dict` querying approved doctors (`Staff.role == "doctor"`, `Staff.is_approved == True`) whose `specialty` matches the suggested specialties (falling back to all approved doctors if needed), returning each doctor's `full_name`, `specialty`, `bmdc_number`, `qualification`, primary `MedicalCenter`, AND their full daily `chambers` schedule (`day_of_week`, `start_time`, `end_time`, `room_or_floor`, `center_name`, `center_type`, `center_address`, `center_phone`) so patients know which medical/diagnostic center to visit on each day.
- `shared/email_utils.py`:
  * `send_diagnostic_report_email(recipient_email, patient_name, health_id, record, file_bytes, filename, block) -> dict`.
  * Builds multipart `EmailMessage` attaching the PDF/JPG/PNG report with verified MIME type and body detailing test/description, timestamp, and blockchain SHA-256 fingerprint.
  * Uses `smtplib.SMTP` when `SMTP_HOST` is set and `EMAIL_DRY_RUN` is false; otherwise saves `.eml` to `UPLOAD_ROOT / "_email_outbox"` and returns `{"sent": True, "mode": "outbox_eml", "outbox_path": ...}`.

--------------------------------------------------------------------------------
5. FASTAPI PATIENT REST API (`fastapi_patient_api/`, PORT 8000)
--------------------------------------------------------------------------------
- `schemas.py` (Pydantic v2):
  * `RegisterRequest`: `full_name`, `date_of_birth` (`YYYY-MM-DD`), `gender`, `phone` (Optional), `email`, `password`, `national_id` (Optional — required by validator/endpoint when age >= 18, forbidden/ignored when age < 18).
  * `LoginRequest`: accepts `identifier` with `AliasChoices("identifier", "national_id")` + `password` so both new clients and existing `national_id` tests work seamlessly!
  * `TokenResponse`: `access_token`, `token_type="bearer"`, `patient_id`, `health_id`, `id_type`, `national_id` (Optional), `unique_id` (Optional), `full_name`, `is_minor`.
  * `PatientProfileResponse`: `id`, `health_id`, `id_type`, `national_id` (Optional), `unique_id` (Optional), `full_name`, `date_of_birth`, `age`, `is_minor`, `gender`, `phone`, `email`, `created_at`.
  * `MedicalRecordSummary`, `MedicalRecordDetail`, `IntegrityVerificationResponse`.
  * `SymptomSubmissionRequest` (`symptoms`, optional `center_id`), `SpecialtySuggestion`, `DoctorChamberInfo` (`day_of_week`, `start_time`, `end_time`, `room_or_floor`, `center_id`, `center_name`, `center_type`, `center_address`, `center_phone`), `DoctorSuggestion` (`id`, `full_name`, `specialty`, `bmdc_number`, `qualification`, `center_name`, `center_address`, `chambers: List[DoctorChamberInfo]`), `SymptomTriageResponse`, `AppointmentResponse`, `MedicalCenterResponse`, `DiagnosticOrderResponse`, `PrescriptionItemResponse`, `SurgeryOrderResponse`.
- `routers/auth.py`:
  * `POST /api/auth/register`: enforces age >= 18 (NID required) vs age < 18 (auto-generates `UID-...`), validates unique NID/UID/email, creates `Patient`, creates upload dir, returns `TokenResponse` (HTTP 201).
  * `POST /api/auth/login`: looks up patient by `national_id == identifier OR unique_id == identifier`, verifies password, sets JWT `"sub": patient.health_id`, returns `TokenResponse`.
  * `get_current_patient` & `get_current_patient_header_or_query` (accepting Bearer header or `?token=`): resolves `sub` against either `national_id` or `unique_id`.
- `routers/patients.py` (prefix `/api`):
  * `GET /api/patients/me`
  * `GET /api/patients/me/records`
  * `GET /api/patients/me/records/{record_id}`
  * `GET /api/patients/me/records/{record_id}/verify`
  * `GET /api/files/{record_id}` (Bearer or `?token=`, strict ownership check, `FileResponse(..., media_type=record.file_type)`)
  * `POST /api/patients/me/symptoms` (runs triage, saves `Appointment` with `status="pending_assignment"`, returns `SymptomTriageResponse`)
  * `GET /api/patients/me/appointments`
  * `GET /api/patients/me/diagnostic-orders`
  * `GET /api/patients/me/prescriptions`
  * `GET /api/patients/me/surgeries`
  * `GET /api/centers` (optional `?center_type=diagnostic_center|medical_center|pharmacy`, filters `is_approved == True`)
  * `GET /api/doctors` (optional `?specialty=...`, returns approved doctors with their `bmdc_number`, `specialty`, `qualification`, and daily `chambers` schedule)
- `main.py`: lifespan (`init_db()`, `ensure_genesis_block()`), `CORSMiddleware(allow_origins=["*"])`, routers, `/`, `/health`.

--------------------------------------------------------------------------------
6. FLASK STAFF, DIAGNOSTIC, PHARMACY & ADMIN PORTAL (`staff_web/`, PORT 5000)
--------------------------------------------------------------------------------
Implement `staff_web/app.py`, `staff_web/static/css/style.css`, and all 13 Jinja2 templates:

- Auth, CSRF & RBAC:
  * `@login_required`: checks `staff_id` in session AND verifies `staff.is_approved` (and if `staff.center` exists, `staff.center.is_approved`); if unapproved, clears session and rejects.
  * `@role_required(*allowed_roles)`: enforces roles (`admin`, `doctor`, `assistant`, `pharmacist`).
  * `POST /login`: on login, if `role == "pharmacist"` or `role == "doctor"`, verify `staff.is_approved` (and `staff.center.is_approved` if assigned) before signing in; if pending approval, flash clear message (e.g. `"Your doctor account (BMDC verification) is pending administrator approval."` or `"Your pharmacy account is pending administrator approval."`). Redirect pharmacists to `/pharmacy/dashboard`, others to `/dashboard`.

- Public Doctor Self-Registration & Profile/Chamber Management:
  * `GET, POST /doctors/register` (Public — no login required, linked prominently from `login.html`):
    - Form fields:
      * Full Name, Username, Password, Confirm Password
      * **BMDC Registration Number** (`bmdc_number`): validate against Bangladesh Medical and Dental Council format (`^(?:BMDC-)?[AD]-\d{4,6}$` case-insensitive, normalized uppercase e.g. `BMDC-A-12345` or `A-12345`, must be unique in `staff.bmdc_number`).
      * **Medical Specialty** (`specialty` select/list matching `symptom_triage.py` specialties: `Cardiologist`, `Pulmonologist`, `Neurologist`, `Gastroenterologist`, `Dermatologist`, `Orthopedic Surgeon`, `ENT Specialist`, `Pediatrician`, `General Physician`) + Qualification (`MBBS, FCPS...`).
      * **Daily Chamber Schedule (Saturday – Friday)**: Dynamic or 7-day table where the doctor can configure each day they are available: toggle `Available` checkbox, select an approved Medical or Diagnostic Center (`center_id`), `start_time`, `end_time`, and `room_or_floor` (requires at least 1 active chamber day!).
    - Persists `Staff` with `role="doctor"`, `is_approved=False` (pending Admin BMDC verification), plus all `DoctorChamber` rows atomically. Flashes confirmation telling the doctor their BMDC registration is submitted for Admin approval.
  * `GET, POST /doctor/profile` (`@login_required`, `@role_required("doctor")`):
    - Allows a logged-in doctor to view their verified BMDC number (read-only), update their **Specialty** and **Qualification**, and edit/add/remove their **Daily Chamber Details (Sat–Fri)** across medical/diagnostic centers so patients always see accurate availability.

- Routes:
  * `GET /dashboard`:
    - If `role == "pharmacist"`, redirect to `/pharmacy/dashboard`.
    - Search patients by **NID or Unique ID** or Full Name.
    - Metrics row: Total Patients, Total Records, Blockchain Blocks, Chain Integrity Status.
    - If `role == "doctor"`: display **"My Assigned Patients & Symptoms Queue"** (`Appointment` where `doctor_id == current_staff.id` and `status in ("assigned", "in_consultation")`), showing Patient Name, Health ID (`NID` / `UID` + Minor badge), Age, **Reported Symptoms**, Center, and `"Open Chart"` button.
    - If `role in ("assistant", "admin")`: display **"Pending Symptom Intakes"** (`status == "pending_assignment"`) with one-click `"Assign to Doctor"` controls.
    - Recent Medical Records table.
  * `GET, POST /appointments` & `POST /appointments/<int:appointment_id>/assign` & `POST /appointments/create` (`assistant`, `admin`):
    - View all appointments, create walk-in symptom intake for any patient (by NID or Unique ID), and appoint patients to specialized doctors (showing doctor specialty and medical center).
  * `GET, POST /patients/register` (`admin`, `doctor`, `assistant`):
    - Age-dynamic registration form (NID required if >= 18; auto-generated `UID-YYYY-XXXXXX` if < 18; Email required for diagnostic report delivery). Flashes generated Unique ID clearly.
  * `GET /patients/<health_id>` (`admin`, `doctor`, `assistant`):
    - Resolves patient by `national_id` OR `unique_id`.
    - Displays complete central chart:
      1. Demographics + Health ID (`NID` or `Unique ID` + Minor badge) + Email.
      2. Active Appointments & Reported Symptoms.
      3. Ordered Diagnostic Tests (`DiagnosticOrder` list + `"Order Diagnostic Test"` form for `doctor`/`admin`).
      4. Uploaded Medical Records & Diagnostic Images (inline preview/download, email delivery badge, blockchain Verify button).
      5. Prescribed Medicines (`PrescriptionItem` list with dispense status).
      6. Recommended Surgeries (`SurgeryOrder` list + `"Recommend Surgery"` form for `doctor`/`admin`).
  * `POST /patients/<health_id>/order-diagnosis` (`doctor`, `admin`): creates `DiagnosticOrder`.
  * `POST /patients/<health_id>/order-surgery` (`doctor`, `admin`): creates `SurgeryOrder`.
  * `GET, POST /records/new-prescription/<health_id>` (`doctor`, `admin`):
    - Dynamic JS multi-row structured medicines form (Medicine Name, Dosage, Frequency, Duration, Instructions) + optional Recommended Surgeries rows + Diagnosis + Clinical Notes + Follow-up + optional signed PDF upload.
    - Generates PDF via `build_prescription_pdf(...)`, stores `MedicalRecord` + `BlockchainBlock` + `PrescriptionItem` rows + `SurgeryOrder` rows atomically in one transaction. Optionally marks linked `Appointment` completed.
  * `GET, POST /records/upload-image/<health_id>` (`assistant`, `admin`):
    - Supports `lab_report`, `scan`, `diagnostic_image` (JPG, PNG, PDF up to 10MB verified by magic bytes).
    - Dropdown to fulfill a pending `DiagnosticOrder`.
    - Checkbox (checked by default) to **Send report & image to patient's email** (`send_diagnostic_report_email`).
    - Saves `MedicalRecord` + `BlockchainBlock` atomically, marks `DiagnosticOrder` completed, sends email, flashes delivery + hash confirmation.
  * `GET /records/file/<int:record_id>` & `GET /records/verify/<int:record_id>` (`admin`, `doctor`, `assistant`).
  * `GET /pharmacy/dashboard` & `POST /pharmacy/dispense/<int:item_id>` (`pharmacist`, `admin`):
    - Approved pharmacy owner portal.
    - Search patient by **NID or Unique ID**.
    - Displays patient identity verification banner, all `PrescriptionItem` medicines grouped by prescription, live blockchain integrity badge (`verify_record` status: `VERIFIED` vs `TAMPERED`), and `"Mark as Dispensed"` button (`is_dispensed=True`, `dispensed_by_id`, `dispensed_at`). Disables dispensing if underlying prescription is tampered!
  * `GET /admin/approvals` & `POST /admin/centers/create` & `POST /admin/staff/create` & `POST /admin/toggle-approval/<target_type>/<int:target_id>` (`admin`):
    - Manage & approve/revoke Medical Centers, Diagnostic Centers, Pharmacies, and Staff accounts (displaying self-registered Doctors with their **BMDC Registration Number**, **Specialty**, and **Chamber Schedule** for BMDC verification, as well as Pharmacy Owners).
  * `GET /blockchain/audit` (`admin`, `doctor`): full visual blockchain block explorer with Genesis check and tamper indicators.

- Templates (`staff_web/templates/`):
  `base.html`, `login.html`, `dashboard.html`, `appointments.html`, `patient_detail.html`, `register_patient.html`, `register_doctor.html`, `doctor_profile.html`, `new_prescription.html`, `upload_image.html`, `pharmacy_dashboard.html`, `admin_approvals.html`, `blockchain_audit.html`.
  Use Bootstrap 5.3 + FontAwesome + clean clinical navy/teal palette (`#03045E`, `#0077B6`, `#00B4D8`, `#F5F8FA`), role-specific nav links (hide clinical links from `pharmacist`, show `Pharmacy` nav link for `pharmacist`/`admin`, `Approvals` for `admin`, `Appointments` for `assistant`/`admin`, `My Profile & Chambers` for `doctor`, `Blockchain Audit` for `doctor`/`admin`, and `"Doctor Registration (BMDC)"` link on `login.html`).

--------------------------------------------------------------------------------
7. FLUTTER MOBILE APP (`patient_app/`, MATERIAL 3 CLINICAL LIGHT THEME)
--------------------------------------------------------------------------------
- `pubspec.yaml`: `http: ^1.2.1`, `flutter_secure_storage: ^9.2.2`, `url_launcher: ^6.3.0`, `intl: ^0.19.0`.
- `theme/palette.dart` & `main.dart`:
  * Material 3 clinical light theme (`ThemeMode.light`) using `Palette` (`navy: #03045E`, `blue: #0077B6`, `cyan: #00B4D8`, `sky: #90E0EF`, `ice: #CAF0F8`, `background: #F5F8FA`, `surface: Colors.white`, `verified: #2E7D32`, `tampered: #C62828`).
  * Checks `apiService.isLoggedIn()` on startup -> `HomeShell()` or `LoginScreen()`.
- `models/patient.dart`, `models/medical_record.dart`, `models/clinical_models.dart`:
  * Full typed Dart models for `Patient` (with `healthId`, `idType`, `nationalId`, `uniqueId`, `email`, `age`, `isMinor`), `MedicalRecord`, `IntegrityResult`, `SpecialtySuggestion`, `DoctorChamberInfo`, `DoctorSuggestion` (including `bmdcNumber`, `specialty`, `qualification`, `chambers`), `SymptomTriageResponse`, `AppointmentModel`, `MedicalCenterModel`, `DiagnosticOrderModel`, `PrescriptionItemModel`, `SurgeryOrderModel`.
- `services/api_service.dart`:
  * Multi-environment `baseUrl`: `--dart-define=NHRS_API_BASE_URL=...`, Android emulator `http://10.0.2.2:8000`, iOS/Web/Desktop `http://127.0.0.1:8000`.
  * `FlutterSecureStorage` token persistence.
  * Methods for `register(...)`, `login(identifier, password)`, `getProfile()`, `getRecords()`, `getRecordDetail(id)`, `verifyRecordIntegrity(id)`, `submitSymptoms(symptoms, {centerId})`, `getAppointments()`, `getCenters({centerType})`, `getDoctors({specialty})`, `getDiagnosticOrders()`, `getPrescriptions()`, `getSurgeries()`, `getFileDownloadUrl(id, token)`.
- Screens:
  * `login_screen.dart`: Sign in with **National ID or Unique ID** + password, demo quick-fill buttons (`NID-0001-DEMO` adult & `UID-2026-0001` minor), and link to `RegisterScreen`.
  * `register_screen.dart`: Full registration form with Date of Birth picker; dynamically shows NID field when age >= 18 or "Under 18 — Unique Health ID will be auto-generated" banner when age < 18; requires Email; shows generated Health ID confirmation dialog upon registration.
  * `home_shell.dart`: Bottom `NavigationBar` with 4 destinations: `Records`, `Symptoms`, `Care & Orders`, `Profile`.
  * `records_list_screen.dart`: Pull-to-refresh list of medical record cards with type badges, date, description, tap -> `RecordDetailScreen`.
  * `record_detail_screen.dart`: Metadata, inline image preview (`Image.network` with auth header) or external PDF button (`url_launcher`), and prominent **"Verify Document Integrity on Blockchain"** button opening the green VERIFIED / red TAMPERED bottom sheet showing Block Index, SHA-256 hashes, and timestamp.
  * `symptoms_screen.dart`: Symptom input form -> calls `submitSymptoms()` -> displays suggested specialties (with keyword reason chips), matching specialized doctors (showing **Specialty**, **BMDC Reg. No.**, and **Daily Chamber Availability** with medical/diagnostic center name, address, phone, day & hours so patients know where and when to visit), and recent appointment status cards (`pending_assignment`, `assigned`, `completed`).
  * `orders_centers_screen.dart`: Tabbed or sectioned view showing:
    1. **Diagnostic Orders** (pending vs completed with jump to report) + **Approved Diagnostic Centers** directory.
    2. **Prescribed Medicines** (dosage, frequency, duration, dispense status).
    3. **Recommended Surgeries** (procedure, urgency badge, scheduled date, status).
  * `profile_screen.dart`: Shows Patient `healthId` (`NID` or `Unique ID`), minor badge if `< 18`, Email, DOB, Gender, Phone, blockchain security note, and Sign Out button.

--------------------------------------------------------------------------------
8. SEEDING, AUTOMATED TESTS & DOCUMENTATION (`seed.py`, `test_tamper_detection.py`, `README.md`, `VIVA_DEFENSE_NOTES.md`)
--------------------------------------------------------------------------------
1. `seed.py` (idempotent):
   - Calls `init_db()` and `ensure_genesis_block(db)`.
   - Seeds approved `MedicalCenter` facilities:
     * `"Dhaka Central Medical & Diagnostic Center"` (`medical_center`, approved=True)
     * `"Popular Approved Diagnostic Hub"` (`diagnostic_center`, approved=True)
     * `"Medinova Diagnostic & Imaging"` (`diagnostic_center`, approved=True)
     * `"CarePlus Pharmacy"` (`pharmacy`, approved=True)
   - Seeds Staff accounts + Daily Chambers:
     * `admin` / `AdminPass123!` (`admin`)
     * `dr_john` / `DoctorPass123!` (`doctor`, `specialty="Cardiologist"`, `bmdc_number="BMDC-A-10421"`, `qualification="MBBS, MD (Cardiology)"`, linked to Dhaka Central, with `DoctorChamber` schedules e.g. Saturday/Monday/Wednesday 16:00–20:00 at Dhaka Central & Tuesday 17:00–20:00 at Popular Approved Diagnostic Hub)
     * `dr_ayesha` / `DoctorPass123!` (`doctor`, `specialty="Neurologist"`, `bmdc_number="BMDC-A-10422"`, `qualification="MBBS, FCPS (Neurology)"`, linked to Dhaka Central, with `DoctorChamber` schedule e.g. Sunday/Tuesday/Thursday 15:00–19:00 at Dhaka Central & Monday 18:00–21:00 at Medinova Diagnostic & Imaging)
     * `dr_karim` / `DoctorPass123!` (`doctor`, `specialty="Pulmonologist"`, `bmdc_number="BMDC-A-10423"`, `qualification="MBBS, DTCD, MD (Chest)"`, linked to Dhaka Central, with `DoctorChamber` schedule e.g. Saturday/Monday/Thursday 17:00–20:30 at Popular Approved Diagnostic Hub)
     * `dr_nadia` / `DoctorPass123!` (`doctor`, `specialty="Pediatrician"`, `bmdc_number="BMDC-A-10424"`, `qualification="MBBS, DCH, FCPS (Pediatrics)"`, linked to Dhaka Central, with `DoctorChamber` schedule e.g. Sunday/Tuesday/Wednesday/Friday 10:00–14:00 at Dhaka Central)
     * `assistant_sarah` / `AssistPass123!` (`assistant`, linked to Popular Approved Diagnostic Hub)
     * `pharma_rahim` / `PharmaPass123!` (`pharmacist`, `is_approved=True`, linked to CarePlus Pharmacy)
   - Seeds Demo Patients:
     * Adult: `national_id="NID-0001-DEMO"`, `unique_id=None`, `email="nahian.demo@nhrs.local"`, `date_of_birth="1998-05-12"`, `password="NID-0001-DEMO"`.
     * Minor (< 18): `national_id=None`, `unique_id="UID-2026-0001"`, `email="minor.demo@nhrs.local"`, `date_of_birth="2014-06-15"`, `password="UID-2026-0001"`.
   - Seeds sample `MedicalRecord` (`sample_prescription.pdf`) + Block #1 + sample `PrescriptionItem` rows (`Amoxicillin 500mg`, `Paracetamol 500mg`) so both the patient app and pharmacy dashboard work immediately.
   - Prints complete credentials table and runs `is_chain_valid()` & `verify_record()`.

2. `test_tamper_detection.py`:
   - Preserves and runs all 5 core blockchain & JWT tests:
     1. Genesis block #0 & `is_chain_valid()`
     2. Unmodified file `verify_record()` -> True
     3. Live 1-byte file flip tampering detection -> False, then byte restore -> True
     4. SQLite blockchain header tampering -> `is_chain_valid()` False, then revert
     5. Patient JWT isolation & invalid token rejection
   - Adds automated Phase II end-to-end verification tests (all cleaning up or using isolated test records so DB/files stay clean):
     6. Age-based registration: `< 18` auto-generates `UID-...` (`national_id is None`) & `>= 18` requires `national_id`; login succeeds with both `NID` and `Unique ID`.
     7. Doctor BMDC Registration, Chamber Schedule & Symptom Triage:
        - Invalid BMDC format rejected; valid BMDC registration + daily chamber schedule (`DoctorChamber` rows) creates doctor with `is_approved=False`, login blocked until Admin approves, then login succeeds and symptom submission (`"chest pain and palpitations"` -> `Cardiologist` + `dr_john`) returns specialty, BMDC number, and daily chamber center/day/hours!
     8. Full clinical pipeline: Assistant assigns appointment -> Doctor queue shows patient + symptoms -> Doctor orders diagnostic test -> Assistant uploads report + anchors on blockchain + delivers `.eml` email to patient outbox -> Doctor prescribes medicines + surgery order -> Approved pharmacist queries by NID/UID, sees verified prescription items, and marks dispensed -> Unapproved pharmacist is blocked.

3. `README.md` & `VIVA_DEFENSE_NOTES.md`:
   - `README.md`: Complete architecture diagram, PowerShell & Linux run commands (Flask port 5000, FastAPI port 8000, Flutter), demo credentials table (all roles + adult/minor patients), email outbox notes, and mobile base URL reference (`10.0.2.2` vs `127.0.0.1` vs LAN IP).
   - `VIVA_DEFENSE_NOTES.md`: DIU CSE FYDP Course Outcomes (CO4, CO6, CO7, CO10), single-node hash-linked ledger vs Ethereum/Hyperledger Fabric comparison table, transport security vs data integrity explanation, and end-to-end Phase II clinical workflow walkthrough.

Implement or update every file completely now, then run `python seed.py` and `python test_tamper_detection.py` (plus any syntax/import checks) and report exact verified results.
```
