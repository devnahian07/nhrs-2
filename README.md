# National Digital Health Record System (NHRS) 2.0
### Secured with Blockchain-Based Tamper Detection — DIU CSE Final Year Design Project (Phase I + Phase II)

NHRS is a working prototype of a national digital health record platform for Bangladesh. Patients
register with their National ID (adults) or a system-generated Unique Health ID (under 18), describe
their symptoms in a Flutter mobile app and are shown matching BMDC-registered specialists with their
daily chamber schedules. The patient chooses the doctor they want to see (no doctor is assigned
automatically); the doctor orders
diagnostic tests, a diagnostic center uploads the report (which is e-mailed to the patient), the doctor
issues a prescription with medicines and recommended surgeries, and an approved pharmacy dispenses the
medicines. Every document in this chain (prescription PDF, lab report, scan or diagnostic image) is
fingerprinted with SHA-256 and sealed into a hash-linked ledger in the same database transaction that
stores it, so any later change to a file or to the ledger is detected on demand by the patient, the
doctor, the pharmacist and the auditor.

| | |
|---|---|
| Staff, diagnostic center, pharmacy and admin portal | Flask 3 + Jinja2 + Bootstrap 5 with a Material Design 3 theme, port **5000** |
| Patient REST API | FastAPI + Pydantic v2 + Uvicorn, port **8000** |
| Patient mobile app | Flutter 3 (Android, iOS, web, Windows) |
| Shared core | SQLAlchemy 2, SQLite, PBKDF2-SHA256, HS256 JWT, SHA-256 ledger |

---

## Contents

1. [Quick start](#quick-start)
2. [Features](#features)
3. [Architecture](#architecture)
4. [Clinical workflow (7 steps)](#clinical-workflow-7-steps)
5. [Project structure](#project-structure)
6. [Prerequisites](#prerequisites)
7. [Setup and run](#setup-and-run)
8. [Mobile app: which API address to use](#mobile-app-which-api-address-to-use)
9. [Demo credentials](#demo-credentials)
10. [Doctor self-registration and admin approval](#doctor-self-registration-and-admin-approval)
11. [Diagnostic report e-mail](#diagnostic-report-e-mail)
12. [Configuration (.env)](#configuration-env)
13. [Security model](#security-model)
14. [Blockchain ledger](#blockchain-ledger)
15. [Patient REST API](#patient-rest-api)
16. [Staff web portal routes](#staff-web-portal-routes)
17. [Database schema and Phase I migration](#database-schema-and-phase-i-migration)
18. [Testing](#testing)
19. [Deployment with wsgi.py](#deployment-with-wsgipy)
20. [Troubleshooting](#troubleshooting)
21. [Project team](#project-team)

---

## Quick start

Windows PowerShell, from the project folder (the folder that contains `seed.py`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py
python staff_web/app.py                                            # terminal 1 -> http://127.0.0.1:5000
uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000    # terminal 2 -> http://127.0.0.1:8000/docs
cd patient_app; flutter pub get; flutter run                       # terminal 3
```

Sign in to the portal as `admin` / `AdminPass123!` and to the app as `NID-0001-DEMO` / `NID-0001-DEMO`.
Full instructions for Windows, Linux and macOS follow below.

---

## Features

### Phase I (foundation)

- **Staff web portal** (Flask) with session sign-in, CSRF protection and role-based access for
  administrators, doctors and medical assistants: register patients, issue prescriptions, upload lab
  reports, scans and diagnostic images.
- **Patient REST API** (FastAPI) with HS256 JWT login and strict per-patient data isolation.
- **Flutter patient app**: list own records, open the original PDF or image, and run
  **"Verify Document Integrity on Blockchain"** on any record.
- **SHA-256 hash-linked ledger**: a fixed Genesis block #0, one block per document, written in the
  same transaction as the record; the chain tip is re-read from the database on every append, so it
  survives restarts.
- **Upload safety**: file type detected from magic bytes (PDF, JPEG, PNG only), 10 MB limit, files
  sandboxed in `uploads/<HEALTH_ID>/`, MIME-accurate streaming.
- **Seeder and automated tamper-detection tests** (genesis, unmodified file, 1-byte file flip,
  block-header edit, JWT isolation).

### Phase II (this release)

- **Age-based identity**: adults (18+) register with a National ID; patients under 18 automatically
  receive a Unique Health ID `UID-<year>-<6 digits>`. Both work for app login, clinic intake and
  pharmacy lookup. An e-mail address is mandatory so diagnostic reports can be delivered.
- **Doctor self-registration** with a BMDC (Bangladesh Medical and Dental Council) registration
  number, specialty, qualification and a 7-day chamber schedule; accounts stay locked until an
  administrator verifies and approves them.
- **Facility registry**: medical centers, diagnostic centers and pharmacies with approval status;
  staff are linked to facilities, and revoking a facility blocks every account linked to it.
- **Symptom triage in the app**: a deterministic keyword engine over 9 specialties suggests up to 3
  specialties (a Pediatrician first for under-18 patients), lists approved doctors with BMDC number
  and chamber days, hours, rooms and center addresses, and creates an *Awaiting Doctor Choice*
  appointment.
- **The patient chooses the doctor**: nothing is assigned automatically. In the app the patient taps
  **Book this doctor** on a suggested doctor, or **Choose a doctor** to pick anyone from the directory,
  and can change the choice until the consultation starts. At the front desk a medical assistant can
  record a walk-in and book the doctor the patient asks for (nothing is pre-selected).
- **Notifications**: every important update creates a notification. Patients get one when a doctor is
  booked, a consultation starts or is completed, a test is ordered, a report is delivered, a
  prescription is issued, a surgery is recommended, and a pharmacy bill is created or paid. Doctors
  get one for a new or moved booking and for a test result; administrators for doctor / pharmacy
  sign-ups; staff when their account is approved. The app shows a bell with the unread count on every
  tab, a list that opens the right screen, and a pop-up when one arrives; the staff portal shows the
  same bell in the top bar with a drop-down, a **Notifications** page and a toast.
- **Doctor queue and orders**: each doctor sees **My Queue** (the patients who booked them), starts
  and completes consultations, orders diagnostic tests and recommends surgeries.
- **Diagnostic upload, anchoring and e-mail**: the assistant uploads the report against the
  diagnostic order; the file is anchored on the ledger and e-mailed to the patient with the
  blockchain fingerprint (real SMTP, or a `.eml` outbox when SMTP is not configured).
- **Structured prescriptions**: medicines (dosage, frequency, duration, instructions) and recommended
  surgeries are rendered into a PDF and anchored on the ledger together with their rows in one
  transaction (or the doctor uploads a signed PDF).
- **NHRS Pharmacy site** (`/pharmacy/`, a separate shop-style portal): pharmacy owners sign up
  themselves with their licensing documents, keep their own catalogue of medicines, surgical items,
  devices and personal-care products with a **price label per item**, stock, reorder levels and a full
  stock-movement log. At the **counter** the patient gives their NID / Unique ID; the pharmacist sees
  the patient's prescriptions with a live **VERIFIED** / **TAMPERED** badge, allocates products from
  stock to each prescribed medicine (plus any other items) in a cart and completes the sale. Checkout
  takes the items out of stock, marks the medicines dispensed (refused for a tampered prescription,
  race-safe) and creates an itemised **bill** (paid at the counter or left unpaid) that appears in the
  patient's app. Every pharmacy sees only its own stock, prices and bills. The whole counter is also
  built into the pharmacy **dashboard** ("Serve a patient"), so a sale can be made without leaving it.
- **Model Pharmacy approval**: a pharmacy is approved only when all six requirements are met and
  verified by the administrator: **air conditioning**, **cold chain management** (2-8 °C refrigerator
  with a temperature log), a full-time **Grade-A pharmacist** (B.Pharm, Pharmacy Council of Bangladesh
  'A' register number), a valid **DGDA drug licence**, **business & tax documents** (trade licence,
  12-digit e-TIN, optional VAT BIN) and a signed **pharmacist contract**. The owner uploads the four
  supporting documents (PDF / JPG / PNG) when registering; the administrator opens each one on the
  licensing review page, ticks each requirement and approves. If a requirement is later un-verified or
  the DGDA licence expires, the pharmacy is suspended immediately (its owner cannot sign in).
- **Material Design 3 look**: blue Material You colour roles, Roboto type, pill buttons with a ripple,
  elevated cards, outlined text fields and chip-style badges on every staff and pharmacy page (the
  Flutter patient app already uses Material 3).
- **Live updates, no manual refresh**: every staff and pharmacy page updates itself when anything
  changes (another user's action, a patient's app, a sale); forms such as Start Consultation, Book,
  Restock or Add to cart update the page in place. The patient app refreshes itself the same way.
- **Doctor workspace**: the dashboard shows only the doctor's own queue and the recent records of
  patients who booked them; starting a consultation opens the chart with the patient's **past
  history** (visits, prescriptions, tests, reports, surgeries, pharmacy purchases, medicines of the last
  90 days), which is also shown next to the prescription pad. Patient registration (admin, assistant)
  and the blockchain audit (admin) are not part of the doctor's workspace.
- **Administration**: approvals page for facilities, staff and pending doctors; create facilities and
  staff accounts; blockchain audit explorer showing every block's header hash, link and file status.
- **Mobile app Phase II**: self-registration (NID or auto UID), Symptom Checker, doctor directory,
  Care & Orders (diagnostics, medicines, surgeries), profile.
- **Idempotent migration** of a Phase I `health_records.db`, preserving every row and every block.
- **`wsgi.py`** to host the portal and the API under one domain.

---

## Architecture

```text
  PATIENTS                                      STAFF
  +------------------------------------+        +----------------------------------------+
  | Flutter patient app (patient_app/) |        | Web browser: admin, doctor, medical    |
  | Android, iOS, web, Windows         |        | assistant, pharmacist                  |
  | records, verify, symptoms, orders  |        | Bootstrap 5 pages rendered by Flask    |
  +------------------------------------+        +----------------------------------------+
                     |                                               |
                     | JSON over HTTP(S)                             | HTML forms over HTTP(S)
                     | Bearer <JWT> header                           | session cookie + CSRF token
                     v                                               v
  +------------------------------------+        +----------------------------------------+
  | FastAPI Patient API     port 8000  |        | Flask Staff Web Portal     port 5000   |
  | fastapi_patient_api/               |        | staff_web/                             |
  | /api/auth/*   /api/patients/me/*   |        | session login, CSRF, role checks       |
  | /api/files/*  /api/centers         |        | intake, charts, uploads, pharmacy,     |
  | /api/doctors  /docs  /health       |        | approvals, blockchain audit            |
  +------------------------------------+        +----------------------------------------+
                     |                                               |
                     +-----------------------+-----------------------+
                                             |  both servers import the same core
                                             v
  +--------------------------------------------------------------------------------------+
  | shared/   core package (also used by seed.py, wsgi.py and the tests)                 |
  | database.py      engine, sessions, idempotent migration, safe file paths             |
  | models.py        10 SQLAlchemy tables                                                |
  | auth_utils.py    PBKDF2 passwords, HS256 JWT, NID / UID / BMDC rules                 |
  | blockchain.py    SHA-256 hash-linked ledger: anchor, verify, validate                |
  | pdf_generator.py, symptom_triage.py, email_utils.py                                  |
  +--------------------------------------------------------------------------------------+
                   |                                    |                          |
                   v                                    v                          v
  +---------------------------------+   +-------------------------------+   +------------+
  | SQLite: health_records.db       |   | Document repository (disk)    |   | SMTP       |
  | patients, staff,                |   | uploads/<HEALTH_ID>/<file>    |   | server     |
  | medical_centers,                |   |   PDF, JPG, PNG up to 10 MB   |   | (optional) |
  | doctor_chambers, appointments,  |   | uploads/_email_outbox/*.eml   |   | STARTTLS   |
  | diagnostic_orders,              |   |   report e-mails saved when   |   | port 587   |
  | medical_records,                |   |   SMTP is off or fails        |   +------------+
  | prescription_items,             |   +-------------------------------+
  | surgery_orders                  |
  |                                 |
  | +-----------------------------+ |
  | | blockchain_blocks (ledger)  | |
  | | #0 genesis <- #1 <- #2      | |
  | | one block per document:     | |
  | | SHA-256 of the file plus    | |
  | | hash of the previous block  | |
  | +-----------------------------+ |
  +---------------------------------+
```

- The two servers are separate processes that share one SQLite file and one document folder through
  the `shared/` package, so business rules (registration, ledger, triage, e-mail) exist exactly once.
- Relative `DATABASE_URL` and `UPLOAD_DIR` values are anchored to the project folder, so the portal,
  the API, `seed.py` and the tests always open the same `health_records.db` and `uploads/`, whatever
  the current working directory is.
- Both servers create or migrate the schema and the Genesis block at start-up (`init_db()` and
  `ensure_genesis_block()`); `python seed.py` additionally loads the demo data.

---

## Clinical workflow (7 steps)

| Step | Who / where | What happens | Data written |
|---|---|---|---|
| 1. Dual registration | Patient in the app (or a desk at `/patients/register`); doctor at `/doctors/register` | Adults register with their NID; under-18s get an auto-generated `UID-<year>-<6 digits>`. Doctors submit BMDC number, specialty, qualification and chamber schedule and wait for admin approval. | `patients`; `staff` (`is_approved = false`) + `doctor_chambers` |
| 2. Symptom triage | Patient app, Symptoms tab | Symptoms (+ age) give up to 3 suggested specialties and the approved doctors of those specialties with BMDC number and chambers. | `appointments` (`pending_assignment`) |
| 3. Doctor choice | Patient app (Book this doctor / Choose a doctor), or the front desk for walk-ins | The patient picks any approved doctor; the patient and the doctor are notified. The choice can be changed until the consultation starts. | `appointments` (`assigned`), `notifications` |
| 4. Doctor queue and diagnostic orders | Doctor, Dashboard queue and patient chart | The doctor starts the consultation and orders tests; the patient sees them, with the approved diagnostic centers, under Care & Orders. | `appointments` (`in_consultation`), `diagnostic_orders` (`ordered`) |
| 5. Diagnostic upload, anchoring and e-mail | Assistant at an approved diagnostic center, Upload Report | The report is checked by magic bytes, stored, anchored on the ledger in the same transaction, the order is completed and the report is e-mailed to the patient. | `medical_records` + `blockchain_blocks`, `diagnostic_orders` (`completed`), `.eml` or SMTP |
| 6. Chart review and prescription | Doctor, patient chart and New Prescription | The doctor verifies the reports (VERIFIED / TAMPERED), writes the diagnosis, medicines and recommended surgeries; a PDF is generated and anchored. | `medical_records` + `blockchain_blocks` + `prescription_items` + `surgery_orders`, appointment `completed` |
| 7. Pharmacy sale and bill | Approved pharmacy owner, Pharmacy site counter | Lookup by NID / Unique ID shows every medicine with a live VERIFIED / TAMPERED badge; products from the shop's stock are allocated to verified medicines, checkout dispenses them once, reduces stock and sends an itemised bill to the patient's app. | `pharmacy_products`, `stock_movements`, `pharmacy_bills`, `pharmacy_bill_items`, `prescription_items` (`is_dispensed`, `dispensed_by`, `dispensed_at`) |

The patient follows every step in the app: appointment status, ordered tests, report and prescription
documents (with on-demand ledger verification), medicines (awaiting pharmacy / dispensed),
recommended surgeries and pharmacy bills (Bills tab, paid / unpaid).

---

## Project structure

```text
National Health Record System 2.0/
|-- .env                        configuration: secrets, database, uploads, SMTP
|-- .gitignore
|-- requirements.txt            Python dependencies
|-- seed.py                     idempotent demo seeder + integrity self-check
|-- test_tamper_detection.py    automated tamper-detection and Phase II workflow tests
|-- wsgi.py                     WSGI entry: portal + mounted patient API under one domain
|-- README.md                   this file
|-- VIVA_DEFENSE_NOTES.md       viva preparation: design rationale, demo script, Q&A
|-- UNIFIED_MASTER_PROMPT.md    full Phase I + Phase II specification
|-- health_records.db           SQLite database (created by seed.py or by either server)
|-- uploads/                    document repository (created automatically)
|   |-- NID-0001-DEMO/          one folder per patient, named by NID or Unique ID
|   `-- _email_outbox/          .eml copies of diagnostic report e-mails
|-- shared/
|   |-- __init__.py
|   |-- database.py             engine, sessions, magic-byte detection, safe paths, migration
|   |-- models.py               11 ORM models and label constants
|   |-- auth_utils.py           password hashing, JWT, patient registration, NID/UID/BMDC rules
|   |-- blockchain.py           genesis, add_block, store_record_with_block, verify_record,
|   |                           is_chain_valid, block_link_report, chain_summary
|   |-- pdf_generator.py        dependency-free prescription PDF (PDF 1.4)
|   |-- symptom_triage.py       symptoms -> specialties -> approved doctors and chambers
|   |-- notifications.py        notification helpers for every important event (patients and staff)
|   `-- email_utils.py          report e-mail: SMTP or .eml outbox
|-- fastapi_patient_api/
|   |-- __init__.py
|   |-- main.py                 app, CORS, no-store middleware, / and /health
|   |-- schemas.py              Pydantic request and response models
|   `-- routers/
|       |-- __init__.py
|       |-- auth.py             /api/auth/register, /api/auth/login, JWT dependencies
|       `-- patients.py         records, verify, files, symptoms, doctor booking, orders,
|                               notifications, directory
|-- staff_web/
|   |-- __init__.py
|   |-- app.py                  Flask portal: routes, CSRF, RBAC, uploads, admin, /live/version
|   |-- pharmacy.py             NHRS Pharmacy site: inventory, counter, cart, checkout, bills
|   |-- compliance.py           Model Pharmacy licensing: sign-up fields, documents, admin review
|   |-- static/css/style.css
|   |-- static/js/nhrs.js       shared behaviour + live updates (polling, region swap, live forms)
|   `-- templates/              base, login, dashboard, appointments, patient_detail,
|                               _patient_history, register_patient, register_doctor,
|                               doctor_profile, new_prescription, upload_image, admin_approvals,
|                               blockchain_audit, pharmacy_base, pharmacy_login, pharmacy_register,
|                               pharmacy_home, pharmacy_inventory, pharmacy_product,
|                               pharmacy_counter, _pharmacy_serve, pharmacy_bills, pharmacy_bill,
|                               pharmacy_compliance, admin_pharmacy_compliance, _compliance,
|                               notifications (.html)
`-- patient_app/                Flutter patient app
    |-- pubspec.yaml
    |-- README.md
    |-- lib/
    |   |-- main.dart
    |   |-- theme/palette.dart
    |   |-- widgets/fade_slide_in.dart
    |   |-- models/             patient.dart, medical_record.dart, clinical_models.dart,
    |   |                       pharmacy_bill.dart, app_notification.dart
    |   |-- services/           api_service.dart (base URL, JWT storage, all API calls),
    |   |                       live_sync.dart, notification_center.dart
    |   `-- screens/            login, register, home_shell, records_list, record_detail,
    |                           symptoms, orders_centers, bills, notifications, profile
    |-- test/widget_test.dart   21 widget and unit tests
    `-- android/ ios/ web/ windows/
```

`health_records.db`, `uploads/`, `.venv/`, `patient_app/build/` and `patient_app/.dart_tool/` are
listed in `.gitignore`.

---

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.10 or newer | Developed and tested on Python 3.14.6 (current FastAPI, Starlette and Uvicorn releases require 3.10+). On Windows tick "Add python.exe to PATH" during installation. |
| pip / venv | bundled with Python | |
| Flutter SDK | stable channel, Dart 3.4 or newer | Tested with Flutter 3.44.8 / Dart 3.12.2. Needed only for the mobile app. |
| Android Studio or Xcode | current | Android emulator / iOS simulator, or a physical phone. Chrome or Edge is enough for `flutter run -d chrome`. |
| Git | any | optional |

Python packages (installed by `requirements.txt`): FastAPI, Uvicorn, Flask, SQLAlchemy 2, Pydantic 2,
PyJWT, Werkzeug, python-multipart, python-dotenv, requests, httpx and flask-login (the last one is listed
but not imported by the code). Tested versions: Flask 3.1.3, FastAPI 0.141.1, Starlette 1.3.1,
SQLAlchemy 2.0.51, Pydantic 2.13.4, Uvicorn 0.52.0, PyJWT 2.13.0.

---

## Setup and run

Open a terminal in the project folder (the folder that contains `seed.py`), for example
`Set-Location "$HOME\OneDrive\Documents\National Health Record System 2.0"` on Windows.

### Windows (PowerShell)

One-time setup:

```powershell
python --version                       # must print 3.10 or newer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python seed.py                         # creates / migrates the database and loads the demo data
```

Terminal 1 - staff web portal (port 5000):

```powershell
.\.venv\Scripts\Activate.ps1
python staff_web/app.py
```

Terminal 2 - patient API (port 8000):

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000
# equivalent: python fastapi_patient_api/main.py
```

Terminal 3 - Flutter patient app:

```powershell
cd patient_app
flutter pub get
flutter run
# a phone on the same Wi-Fi:
flutter run --dart-define=NHRS_API_BASE_URL=http://192.168.0.105:8000
```

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or skip activation and call the venv's
interpreter directly: `.\.venv\Scripts\python.exe staff_web/app.py`.

### Linux / macOS (bash)

One-time setup:

```bash
python3 --version                      # must print 3.10 or newer
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python seed.py
```

Terminal 1 - staff web portal (port 5000):

```bash
source .venv/bin/activate
python staff_web/app.py
```

Terminal 2 - patient API (port 8000):

```bash
source .venv/bin/activate
uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000
# equivalent: python fastapi_patient_api/main.py
```

Terminal 3 - Flutter patient app:

```bash
cd patient_app
flutter pub get
flutter run
# a phone on the same Wi-Fi:
flutter run --dart-define=NHRS_API_BASE_URL=http://192.168.0.105:8000
```

In Git Bash on Windows the activation script is `source .venv/Scripts/activate`.

### What you should see

- `python seed.py` prints the database path, the Genesis block hash, the credentials tables and
  `[PASS]` lines for the chain check and for demo record #1. It can be run any number of times: it
  never resets passwords and only adds what is missing ("Created : nothing (database was already
  seeded)" on a second run).
- `python staff_web/app.py` serves the portal on all interfaces, port 5000 (debugger off unless
  `FLASK_DEBUG=1`). Open <http://127.0.0.1:5000>; `/` redirects to the login page.
- The API serves <http://127.0.0.1:8000/docs> (Swagger UI with an **Authorize** button for the JWT),
  <http://127.0.0.1:8000/redoc>, <http://127.0.0.1:8000/health> (`{"status":"ok", ...}`) and
  <http://127.0.0.1:8000/> (service information plus a catalogue of every `/api/` endpoint).
- `python fastapi_patient_api/main.py` prints
  `NHRS Patient API v2.0.0 - listening on port 8000 (docs: http://127.0.0.1:8000/docs)`.

Useful variants:

| Need | Command |
|---|---|
| Run the portal as a module | `python -m staff_web.app` |
| Portal on another port (for example when 5000 is taken) | `flask --app staff_web.app run --host 0.0.0.0 --port 5001` |
| API when `uvicorn` is not on PATH | `python -m uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000` |
| Choose a Flutter device | `flutter devices`, then `flutter run -d chrome`, `flutter run -d windows` or `flutter run -d emulator-5554` |
| Android release APK for a phone | `flutter build apk --release --dart-define=NHRS_API_BASE_URL=http://192.168.0.105:8000` (output: `patient_app/build/app/outputs/flutter-apk/app-release.apk`) |

`python staff_web/app.py` and `python fastapi_patient_api/main.py` add the project folder to the import
path themselves and work from any directory; the `uvicorn ...` and `flask --app ...` commands must be
started from the project folder.

---

## Mobile app: which API address to use

The app picks its API base URL as follows (`patient_app/lib/services/api_service.dart`):
`--dart-define=NHRS_API_BASE_URL=...` when given; otherwise `--dart-define=NHRS_USE_LOCAL=true`
selects a local dev server (`http://10.0.2.2:8000` on the Android emulator, `http://127.0.0.1:8000`
elsewhere); otherwise the **hosted default `https://nhrs.pythonanywhere.com`**. The login screen
shows the address in use ("Server: ...").

| Where the app runs | Base URL | How it is set |
|---|---|---|
| Released / default build | `https://nhrs.pythonanywhere.com` | automatic (baked-in default; no flags) |
| Android emulator against a local API | `http://10.0.2.2:8000` | `--dart-define=NHRS_USE_LOCAL=true` (`10.0.2.2` is the emulator's alias for the host computer) |
| iOS simulator / web / desktop against a local API | `http://127.0.0.1:8000` | `--dart-define=NHRS_USE_LOCAL=true` |
| Physical phone on the same Wi-Fi as a local API | the PC's LAN IP, e.g. `http://192.168.0.105:8000` | `flutter run --dart-define=NHRS_API_BASE_URL=http://192.168.0.105:8000` |
| Physical Android phone over USB to a local API | `http://127.0.0.1:8000` | `adb reverse tcp:8000 tcp:8000`, then `--dart-define=NHRS_API_BASE_URL=http://127.0.0.1:8000` |
| A different hosted deployment | that HTTPS domain, e.g. `https://otheruser.pythonanywhere.com` | `--dart-define=NHRS_API_BASE_URL=https://otheruser.pythonanywhere.com` at build time |

Checklist for a physical phone:

1. Start the API on all interfaces: `uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000`
   (`--host 127.0.0.1` would refuse the phone).
2. Find the PC's address: `ipconfig` (Windows, "IPv4 Address" of the Wi-Fi adapter),
   `ipconfig getifaddr en0` (macOS) or `hostname -I` (Linux). Phone and PC must be on the same network.
3. Allow inbound TCP 8000 on the PC:
   - **Windows**: when the "Windows Security Alert" appears for Python, allow it on **Private
     networks**, and make sure the Wi-Fi network profile is *Private*. Or, in an administrator
     PowerShell:
     `New-NetFirewallRule -DisplayName "NHRS Patient API 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private`
   - **Linux (ufw)**: `sudo ufw allow 8000/tcp`
   - **macOS**: allow incoming connections for Python when prompted.
4. Open `http://192.168.0.105:8000/health` (with your PC's address) in the phone's browser; it must
   show `{"status":"ok", ...}` before the app can connect.
5. Run the app with `--dart-define=NHRS_API_BASE_URL=http://192.168.0.105:8000`.

The development build allows plain HTTP (`android:usesCleartextTraffic="true"` on Android, App
Transport Security exception on iOS) so it can reach a laptop on the local network. A production build
must use HTTPS and drop those exceptions.

---

## Demo credentials

Created by `python seed.py`. The staff login page has a click-to-fill table of these accounts and the
app's login screen has **Demo Quick Fill** buttons (Adult demo / Minor demo).

### Staff portal (http://127.0.0.1:5000)

| Username | Password | Role | Name | Facility | Specialty / BMDC / qualification |
|---|---|---|---|---|---|
| `admin` | `AdminPass123!` | Administrator | System Administrator | none | - |
| `dr_john` | `DoctorPass123!` | Doctor | Dr. John Doe, MD (Chief Physician) | Dhaka Central Medical & Diagnostic Center | Cardiologist, `BMDC-A-10421`, MBBS, MD (Cardiology) |
| `dr_ayesha` | `DoctorPass123!` | Doctor | Dr. Ayesha Rahman | Dhaka Central Medical & Diagnostic Center | Neurologist, `BMDC-A-10422`, MBBS, FCPS (Neurology) |
| `dr_karim` | `DoctorPass123!` | Doctor | Dr. Karim Hossain | Dhaka Central Medical & Diagnostic Center | Pulmonologist, `BMDC-A-10423`, MBBS, DTCD, MD (Chest) |
| `dr_nadia` | `DoctorPass123!` | Doctor | Dr. Nadia Islam | Dhaka Central Medical & Diagnostic Center | Pediatrician, `BMDC-A-10424`, MBBS, DCH, FCPS (Pediatrics) |
| `assistant_sarah` | `AssistPass123!` | Medical Assistant | Sarah Jenkins (Lab Assistant) | Popular Approved Diagnostic Hub | - |
| `pharma_rahim` | `PharmaPass123!` | Pharmacist | Rahim Uddin (CarePlus Pharmacist) | CarePlus Pharmacy | - |

What each role can do:

| Role | Can do |
|---|---|
| Administrator | Everything a medical assistant can do, plus facility / staff / doctor / pharmacy approvals, creating facilities and staff accounts, and the blockchain audit |
| Doctor | Dashboard with **My Queue** (patients who booked them), a notification bell and the recent records of their own patients, patient charts with past history, start / complete own consultations, order diagnostic tests, recommend surgeries, issue prescriptions, verify records, edit own profile and chambers |
| Medical Assistant | Dashboard with requests awaiting the patient's doctor choice, Appointments (walk-in intake, book the doctor the patient chose), register patients, patient charts, upload reports / scans / images and e-mail them, verify records |
| Pharmacist (pharmacy owner) | The NHRS Pharmacy site only (`/pharmacy/`): own inventory and prices, counter (look up a patient by NID / Unique ID, VERIFIED / TAMPERED prescriptions, cart, checkout), bills (mark paid / unpaid), open prescription PDFs (no other documents) |

### Patients (mobile app and API, http://127.0.0.1:8000)

| Login ID | Password | Type | Name | Date of birth | Gender | Phone | E-mail |
|---|---|---|---|---|---|---|---|
| `NID-0001-DEMO` | `NID-0001-DEMO` | National ID (adult) | Al Nahian Demo Patient | 1998-05-12 | Male | +8801700000000 | nahian.demo@nhrs.local |
| `UID-2026-0001` | `UID-2026-0001` | Unique ID (under 18) | Ariyan Demo Minor | 2014-06-15 | Male | +8801700000001 | minor.demo@nhrs.local |

Login IDs are matched exactly first and then case-insensitively. The demo passwords equal the login IDs
for convenience only; every new account needs a password of at least 8 characters.

### Facilities (all approved)

| # | Name | Type | Address | Phone |
|---|---|---|---|---|
| 1 | Dhaka Central Medical & Diagnostic Center | Medical Center | House 12, Road 5, Dhanmondi, Dhaka 1205 | +880 1700-100001 |
| 2 | Popular Approved Diagnostic Hub | Diagnostic Center | House 16, Road 2, Dhanmondi, Dhaka 1205 | +880 1700-100002 |
| 3 | Medinova Diagnostic & Imaging | Diagnostic Center | Plot 71, Satmasjid Road, Dhanmondi, Dhaka 1209 | +880 1700-100003 |
| 4 | CarePlus Pharmacy | Pharmacy | Shop 4, Green Road, Panthapath, Dhaka 1215 | +880 1700-100004 |

### Doctor chambers

| Doctor | Days | Hours | Center | Room / floor |
|---|---|---|---|---|
| Dr. John Doe (Cardiologist) | Saturday, Monday, Wednesday | 16:00-20:00 | Dhaka Central Medical & Diagnostic Center | Room 305, 3rd Floor |
| Dr. John Doe (Cardiologist) | Tuesday | 17:00-20:00 | Popular Approved Diagnostic Hub | Chamber 2, Ground Floor |
| Dr. Ayesha Rahman (Neurologist) | Sunday, Tuesday, Thursday | 15:00-19:00 | Dhaka Central Medical & Diagnostic Center | Room 410, 4th Floor |
| Dr. Ayesha Rahman (Neurologist) | Monday | 18:00-21:00 | Medinova Diagnostic & Imaging | Neuro Clinic, 2nd Floor |
| Dr. Karim Hossain (Pulmonologist) | Saturday, Monday, Thursday | 17:00-20:30 | Popular Approved Diagnostic Hub | Chest Clinic, 1st Floor |
| Dr. Nadia Islam (Pediatrician) | Sunday, Tuesday, Wednesday, Friday | 10:00-14:00 | Dhaka Central Medical & Diagnostic Center | Child Health Wing, 2nd Floor |

### Demo records

- **Record #1** (block #1): `uploads/NID-0001-DEMO/sample_prescription.pdf`, a prescription from
  Dr. John Doe (diagnosis "Acute Pharyngitis") with two structured medicines that the pharmacy can
  dispense: Amoxicillin 500mg (1 capsule, three times daily, 7 days, take after meals and complete the
  full course) and Paracetamol 500mg (1 tablet, every 6 hours as needed, max 4 per day, 5 days, for
  fever or throat pain).
- **Appointment #1**: an *Awaiting Doctor Choice* intake for the minor ("High fever, sore throat and ear
  pain for three days"; suggestions Pediatrician, ENT Specialist, General Physician; Dhaka Central), so
  the assistant's intake queue is populated immediately.

---

## Doctor self-registration and admin approval

1. Open <http://127.0.0.1:5000/doctors/register> (the login page links to it as
   **Doctor Registration (BMDC)**). No sign-in is needed.
2. Fill in full name, username (3-50 characters: letters, digits, `.`, `_`, `-`), password (at least 8
   characters) and confirmation, **BMDC registration number**, specialty (one of the 9 triage
   specialties: Cardiologist, Pulmonologist, Neurologist, Gastroenterologist, Dermatologist, Orthopedic
   Surgeon, ENT Specialist, Pediatrician, General Physician), qualification and, optionally, a primary
   center.
3. Fill in the 7-day chamber editor (Saturday to Friday): tick each day you practise and give an
   approved medical or diagnostic center, start and end time (24-hour `HH:MM`, end after start) and a
   room or floor. At least one day is required. Without a primary center, the center of the first
   ticked day is used.
4. **BMDC number format**: `A-12345`, `D-1234` or `BMDC-A-12345` (prefix `A` or `D`, 4 to 6 digits,
   case-insensitive, optional `BMDC-` prefix; pattern `^(?:BMDC-)?[AD]-\d{4,6}$`). It is stored in the
   canonical form `BMDC-A-12345` and must be unique. A wrong format gives *"Invalid BMDC registration
   number. Use the Bangladesh Medical and Dental Council format, e.g. A-12345, D-1234 or BMDC-A-12345."*
5. On success the account and all chamber rows are saved in one transaction with
   `is_approved = false`, and the page confirms *"... Your BMDC registration (BMDC-A-12345) with N
   chamber day(s) has been submitted for administrator verification ..."*. Signing in now returns
   HTTP 403 with *"Your doctor account (BMDC verification) is pending administrator approval."*
6. The administrator opens **Approvals** (`/admin/approvals`). Pending doctors are listed oldest first
   with BMDC number, specialty, qualification, username and the full chamber schedule. The
   administrator checks the number against the BMDC register and clicks **Approve**:
   *"Dr. ... (BMDC BMDC-A-12345) approved. The doctor can now sign in and appears in patient
   referrals."*
7. From then on the doctor can sign in, appears in `/api/doctors`, in symptom-triage results and in the
   the doctor lists patients choose from (only doctors who are approved and whose primary center, if set, is
   approved are listed), and can change name, specialty, qualification, primary center and chambers at
   **My Profile & Chambers** (`/doctor/profile`). The BMDC number is read-only there.

Administrators can also create doctor accounts directly on the Approvals page (same BMDC rules; a
specialty is required), approve or revoke any facility or account (never their own account or their own
facility), and create pharmacists, who must be linked to a pharmacy. Revoking an account or its facility
signs the user out at their next request with the reason shown on the login page.

---

## Diagnostic report e-mail

When an assistant uploads a lab report, scan or diagnostic image with **E-mail the report to the
patient** ticked (the default), the record and its block are committed first and the report is then
e-mailed to the patient's registered address. The message contains:

- subject `NHRS Diagnostic Report #<record id> - <test name>`;
- a plain-text and HTML summary: health ID, report, description, upload time and uploader, record
  number, attachment name;
- the **blockchain integrity fingerprint**: block index, SHA-256 of the file, block hash and previous
  hash, plus the instruction to tap *Verify Document Integrity on Blockchain* in the app;
- headers `X-NHRS-Health-ID`, `X-NHRS-Record-ID`, `X-NHRS-Block-Index`, `X-NHRS-SHA256`;
- the original PDF / JPG / PNG as an attachment.

Delivery modes (shown in the upload confirmation as `delivery mode: ...`):

| Mode | When | Result |
|---|---|---|
| `outbox_eml` | `SMTP_HOST` is empty **or** `EMAIL_DRY_RUN=true` (the shipped default) | The complete message is written to `uploads/_email_outbox/<UTC yyyymmddHHMMSS>_<HEALTH_ID>_record<id>_<8 hex>.eml` and the record is marked as e-mailed. |
| `smtp` | `SMTP_HOST` set and `EMAIL_DRY_RUN=false` | Sent through the SMTP server (STARTTLS when `SMTP_USE_TLS=true`, login when `SMTP_USER` is set). |
| `smtp_failed` | SMTP configured but delivery failed | The message is still saved to the outbox and the record is **not** marked as e-mailed. |
| `skipped` | The patient has no valid e-mail address | Nothing is sent. |

Example outbox file: `uploads/_email_outbox/20261203042903_NID-0001-DEMO_record2_b12d9d03.eml` with
subject `NHRS Diagnostic Report #2 - ECG (12-lead)`.

**Opening a `.eml` file**: double-click it on Windows (Outlook, Mail or Thunderbird), macOS (Mail) or
Linux (Thunderbird, Evolution); the attachment opens like any e-mail attachment. Any text editor shows
the headers, including `X-NHRS-SHA256`. To check the attachment yourself, save it and compare its hash
with that header: `Get-FileHash .\report.pdf -Algorithm SHA256` (PowerShell, prints upper-case hex) or
`certutil -hashfile report.pdf SHA256` (Windows), `sha256sum report.pdf` (Linux),
`shasum -a 256 report.pdf` (macOS).

**Sending real e-mail** (example: Gmail with an App Password, which requires 2-Step Verification):

```dotenv
SMTP_HOST="smtp.gmail.com"
SMTP_PORT=587
SMTP_USER="nhrs.reports@gmail.com"
SMTP_PASSWORD="the 16-character app password"
SMTP_FROM="nhrs.reports@gmail.com"
SMTP_USE_TLS=true
EMAIL_DRY_RUN=false
```

Put these in `.env` (or set them as environment variables, which take precedence over `.env`) and
restart the staff portal. Only port 587 with STARTTLS (or a plain server with `SMTP_USE_TLS=false`) is
supported; implicit-TLS port 465 is not. The demo patients use `@nhrs.local` addresses, which cannot
receive mail: register a patient with a real address to test end-to-end delivery.

---

## Configuration (.env)

`.env` is loaded by `shared/database.py` at start-up. Real environment variables take precedence over
`.env`. Restart both servers after changing it.

| Key | Shipped value | Meaning |
|---|---|---|
| `SECRET_KEY` | demo value | HS256 signing key of the patient JWT. Change for any real deployment. |
| `ALGORITHM` | `HS256` | JWT algorithm. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | JWT lifetime (24 hours). |
| `FLASK_SECRET_KEY` | demo value | Signs the staff session cookie. If empty, a random key is generated at every start (everyone is signed out on restart). |
| `DATABASE_URL` | `sqlite:///health_records.db` | Relative SQLite paths are anchored to the project folder. |
| `UPLOAD_DIR` | `uploads` | Document repository; relative paths are anchored to the project folder. |
| `MAX_CONTENT_LENGTH` | `10485760` | Upload limit in bytes (10 MB). |
| `FLASK_DEBUG` | `0` | `1` enables the Werkzeug debugger. Never enable it while listening on `0.0.0.0`. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` | empty, `587`, empty, empty, `noreply@nhrs.local`, `true` | SMTP delivery of diagnostic reports. |
| `EMAIL_DRY_RUN` | `true` | `true` always writes `.eml` files to the outbox instead of using SMTP. |

Generate production secrets with `python -c "import secrets; print(secrets.token_hex(32))"`.

---

## Security model

| Concern | Control | Where |
|---|---|---|
| Staff passwords and patient passwords | PBKDF2-HMAC-SHA256, 600,000 iterations, random salt (`pbkdf2:sha256:600000`); unknown users get a dummy hash check so response time does not reveal valid IDs | `shared/auth_utils.py` |
| Patient authentication | HS256 JWT with claims `sub` (NID or Unique ID), `pid` (patient row id), `name`, `id_type`, `iat`, `exp` (24 h); decoding requires `exp`, `iat` and `sub`; every request re-loads the patient by exact `sub` and checks `pid` | `shared/auth_utils.py`, `fastapi_patient_api/routers/auth.py` |
| Patient data isolation | Every query is filtered by the authenticated patient's id; another patient's record id returns the same 404 as a missing one | `fastapi_patient_api/routers/patients.py` |
| Staff authentication | Signed session cookie (HttpOnly, SameSite=Lax, 8-hour lifetime), rotated at sign-in | `staff_web/app.py` |
| CSRF | Per-session token required on every POST, including logout and the public doctor registration form, compared in constant time | `staff_web/app.py` (`csrf_protect`) |
| Authorisation | Role read from the database on every request (never from the cookie); accounts and facilities that lose approval are signed out at their next request | `login_required`, `role_required`, `Staff.approval_block_reason` |
| Doctor identity | BMDC format and uniqueness check, then manual administrator verification before sign-in or listing | `shared/auth_utils.py`, `/admin/approvals` |
| Uploaded files | Type from magic bytes (`%PDF-`, `FF D8 FF`, `89 50 4E 47 0D 0A 1A 0A`), never the file name; 10 MB limit (HTTP 413 handled); collision-free names `<UTC stamp>_<8 hex>_<name>.<ext>`; existing files are never overwritten | `shared/database.py`, `shared/blockchain.py` |
| Paths | Every stored path is resolved and must stay inside `UPLOAD_ROOT`; patient folders use `secure_filename` | `resolve_storage_path`, `patient_upload_dir` |
| Serving files | Exact stored MIME type, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`; pharmacists can open prescriptions only | `/records/file/<id>`, `/api/files/<id>` |
| Document integrity | SHA-256 fingerprint anchored on the hash-linked ledger in the same transaction; verified on demand everywhere a document is shown | `shared/blockchain.py` |
| Atomicity | Record + block (+ medicines, surgeries, completed order or appointment) commit together; on any error the transaction rolls back and the written file is deleted | `store_record_with_block` |
| Dispensing | Refused unless the prescription verifies (checked when allocating and again at checkout); checkout is one transaction with conditional `UPDATE ... WHERE is_dispensed = false` and `WHERE stock_quantity >= n`, so a medicine is never dispensed twice and stock never goes negative | `/pharmacy/counter/checkout` |
| Pharmacy isolation | Every pharmacy query is scoped to the signed-in owner's pharmacy; another shop's products and bills answer 404 | `staff_web/pharmacy.py` |
| Pharmacy licensing | Approval (of the pharmacy or its pending owner) is refused until all six Model Pharmacy requirements are submitted and verified; re-checked on every request, so an un-verified requirement or an expired DGDA licence suspends the pharmacy at once. Licensing documents are type-checked by signature, stored in `uploads/_pharmacy_documents/<id>/` and served only to administrators and the pharmacy's own owner | `staff_web/compliance.py`, `Staff.approval_block_reason` |
| Browser hardening | `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: same-origin`, `nosniff`; signed-in pages are `no-store`; `?next=` only accepts relative paths; Jinja autoescaping on | `apply_security_headers`, `_safe_next` |
| API hardening | CORS without credentials (GET, POST, OPTIONS; headers Authorization and Content-Type); `no-store` on `/api/auth`, `/api/patients`, `/api/files` | `fastapi_patient_api/main.py` |
| Database | SQLite foreign keys enforced on every connection; ORM parameterised queries; unique indexes on NID, Unique ID, e-mail, username and BMDC number | `shared/database.py`, `shared/models.py` |

Before any real deployment: serve both apps over HTTPS only, replace both secrets, set
`SESSION_COOKIE_SECURE`, restrict CORS origins, remove the demo accounts and the click-to-fill
credentials table on the login page, remove the cleartext-HTTP exceptions from the mobile app, and add
rate limiting. `VIVA_DEFENSE_NOTES.md` contains the full threat model and limitations.

---

## Blockchain ledger

NHRS uses a **single-node, SHA-256 hash-linked ledger** stored in the `blockchain_blocks` table. It
provides tamper *evidence* (not distributed consensus): one authority writes the chain, and anyone with
access can re-check it at any time.

### Block structure

| Field | Content |
|---|---|
| `index` | 0, 1, 2, ... (primary key, so no two blocks can share an index) |
| `timestamp` | UTC time of anchoring |
| `record_id` | the medical record this block seals (unique; empty for the Genesis block) |
| `data_hash` | `SHA-256(raw file bytes)` of the document |
| `previous_hash` | `block_hash` of the block before it |
| `block_hash` | `SHA-256(f"{index}{timestamp.isoformat()}{data_hash}{previous_hash}")` |

- **Genesis block #0** is canonical: timestamp `2026-01-01 10:00:00`, `data_hash` and `previous_hash`
  are 64 zeros, so its hash is always
  `f51794863447c1e8b8e35ba1b2c21d9e247ecadec95cde673f177b2828715899`.
- **Appending** (`store_record_with_block`): write the file (never overwriting), insert the medical
  record, read the chain tip from the database (`MAX(index)`), compute and insert the new block, add
  any linked rows (medicines, surgeries, completed order, completed appointment) and commit **once**.
  Appends are serialised by an in-process lock; across processes the primary key on `index` rejects a
  duplicate. Any failure rolls everything back and deletes the file.
- **`verify_record(record_id)`** re-hashes the stored file and the block header and returns `valid`,
  `block_index`, `stored_data_hash`, `computed_file_hash`, `block_hash`, `previous_hash`, `checked_at`,
  `file_intact`, `block_intact`, `link_intact` (plus `error` when the record, block or file is missing,
  unreadable or outside the repository). `valid` is true only when all three checks pass.
- **`is_chain_valid()`** walks the whole chain: canonical Genesis block, no index gaps, every
  `previous_hash` link and every recomputed header hash.

### What gets detected

| Change | Detected by | Shown as |
|---|---|---|
| One byte of a stored file changed, or the file replaced | `file_intact = false` | TAMPERED for that record (app, chart, pharmacy, audit); dispensing blocked |
| File deleted or moved | `error: "Physical document file missing from server storage"` | TAMPERED |
| A block header field (`data_hash`, `timestamp`, `previous_hash`) edited in the database | `block_intact = false`; `is_chain_valid()` reports `Block #n: stored block_hash does not match recomputed header hash` | TAMPERED; audit page shows the chain as invalid |
| A block's `record_id` link re-pointed, or swapped between two blocks | the per-record check: a record left without a block reports `error: "Blockchain block not found for this record"`, and a record now linked to another document's block fails `file_intact` (its file does not match that block's sealed `data_hash`) | TAMPERED for the affected records. `record_id` is not part of the header hash, so `is_chain_valid()` alone does not flag this edit; `verify_record` does |
| A block edited **and** its hash recomputed | the next block's `previous_hash` no longer matches (`link_intact = false` for it) | chain invalid |
| A block deleted from the middle | index gap and broken link | chain invalid |

### Where it is checked

- **Patient app**: record detail, *Verify Document Integrity on Blockchain* (green VERIFIED or red
  TAMPERED with the three checks and all hashes).
- **Patient chart** (staff): VERIFIED / TAMPERED badge on every record, and a *Verify* action
  (`/records/verify/<id>`, add `?format=json` for the raw result).
- **Pharmacy counter**: a live badge on every prescription; allocating and dispensing are refused when it fails.
- **Blockchain Audit** (`/blockchain/audit`, admin): every block with header-hash and link
  status, the record and patient it belongs to, and the file status of every anchored record.
- **`seed.py`** and **`test_tamper_detection.py`** run the checks from the command line.

### Try it (project folder, servers may keep running)

Back up first if the database holds anything you care about
(`Copy-Item health_records.db health_records.backup.db` or `cp health_records.db health_records.backup.db`).
These commands work unchanged in PowerShell and bash:

```text
python -c "from pathlib import Path; p = Path('uploads/NID-0001-DEMO/sample_prescription.pdf'); data = p.read_bytes(); Path('tamper_backup.pdf').write_bytes(data); p.write_bytes(data.replace(b'Amoxicillin 500mg', b'Amoxicillin 900mg', 1)); print('Prescription PDF edited: 500mg -> 900mg')"
```

Record #1 now shows **TAMPERED** in the app, the chart and the pharmacy (the chain itself is still valid,
because only the file changed). Restore it:

```text
python -c "from pathlib import Path; Path('uploads/NID-0001-DEMO/sample_prescription.pdf').write_bytes(Path('tamper_backup.pdf').read_bytes()); Path('tamper_backup.pdf').unlink(); print('Prescription PDF restored')"
```

Edit the ledger itself, then revert:

```text
python -c "import sqlite3; db = sqlite3.connect('health_records.db'); db.execute('UPDATE blockchain_blocks SET data_hash = upper(data_hash) WHERE [index] = 1'); db.commit(); print('Block #1 data_hash altered')"
python -c "import sqlite3; db = sqlite3.connect('health_records.db'); db.execute('UPDATE blockchain_blocks SET data_hash = lower(data_hash) WHERE [index] = 1'); db.commit(); print('Block #1 restored')"
```

After the first command the audit page reports the chain as invalid
(`Block #1: stored block_hash does not match recomputed header hash`) and record #1 as TAMPERED; after
the second everything verifies again. `VIVA_DEFENSE_NOTES.md` contains the full live-demo script.

---

## Patient REST API

Base URL `http://127.0.0.1:8000` (interactive documentation at `/docs`). Protected endpoints need
`Authorization: Bearer <access_token>`. Errors use FastAPI's `{"detail": ...}` format; request
validation errors return 422.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/register` | public | Register a patient: `full_name`, `date_of_birth` (`YYYY-MM-DD`), `gender` (Male / Female / Other), `phone` (optional), `email`, `password` (8+), `national_id` (required at 18+, ignored under 18). 201 returns the token; 409 duplicate NID / Unique ID / e-mail; 400 other rule violations; 422 schema errors such as *"national_id is required for patients aged 18 or older"*. |
| POST | `/api/auth/login` | public | `{"identifier": "...", "password": "..."}` (the Phase I body `{"national_id": ..., "password": ...}` also works). Returns `access_token`, `token_type`, `patient_id`, `health_id`, `id_type`, `national_id`, `unique_id`, `full_name`, `is_minor`. 401 *"Invalid National ID / Unique ID or password"*. |
| GET | `/api/patients/me` | Bearer | Profile: `health_id`, `id_type`, NID / Unique ID, name, date of birth, `age`, `is_minor`, gender, phone, e-mail. |
| GET | `/api/patients/me/records` | Bearer | Own records, newest first, with block index and e-mail status. |
| GET | `/api/patients/me/records/{record_id}` | Bearer | One record with `file_url` (`/api/files/{id}`), linked test names, prescription items and surgery orders. |
| GET | `/api/patients/me/records/{record_id}/verify` | Bearer | Ledger verification (all `verify_record` fields plus `message`, e.g. *"Record is authentic and tamper-free."* or *"TAMPERING DETECTED! ..."*). |
| GET | `/api/files/{record_id}` | Bearer header or `?token=` | Streams the document inline with its verified MIME type (`?token=` exists for external PDF viewers). |
| POST | `/api/patients/me/symptoms` | Bearer | `{"symptoms": "...", "center_id": optional}`; 201 with `appointment` (status `pending_assignment`, no doctor), `suggested_specialties` (specialty, score, matched keywords, reason), `doctors` (BMDC number, qualification, center, chambers), `fallback_used`, `message`. A `center_id` that is not an approved medical or diagnostic center gives 400. |
| GET | `/api/patients/me/appointments` | Bearer | Own appointments, newest first. |
| POST | `/api/patients/me/appointments/{id}/doctor` | Bearer | `{"doctor_id": n}`: the patient chooses (or changes) the doctor; any approved doctor. 200 with the appointment (`assigned`, the doctor's center when none was chosen); 400 not an approved doctor; 404 not the patient's appointment; 409 once the consultation has started. Notifies the patient and the doctor. |
| GET | `/api/patients/me/notifications` | Bearer | `{"unread_count": n, "notifications": [...]}` newest first (at most 100): `kind`, `title`, `body`, `target` (`appointments`, `orders`, `records/<id>`, `bills/<id>`), `created_at`, `read`. |
| POST | `/api/patients/me/notifications/read` | Bearer | `{"ids": [..]}` marks those as read; no body marks all. Returns `updated` and the new `unread_count`. |
| GET | `/api/patients/me/diagnostic-orders` | Bearer | Tests ordered for the patient. |
| GET | `/api/patients/me/prescriptions` | Bearer | Every prescribed medicine with dispensing status. |
| GET | `/api/patients/me/surgeries` | Bearer | Recommended surgeries with urgency, date and status. |
| GET | `/api/patients/me/bills` | Bearer | Pharmacy bills, newest first: bill number, pharmacy, items (product, price, quantity, prescribed medicine), subtotal, discount, total (Taka), paid / unpaid, payment method. |
| GET | `/api/patients/me/live` | Bearer | `{"stamp": "..."}`, a fingerprint of everything the app shows; the app polls it and reloads only when it changes. |
| GET | `/api/centers` | public | Approved facilities; optional `?center_type=medical_center`, `diagnostic_center` or `pharmacy`. |
| GET | `/api/doctors` | public | Approved doctors with BMDC number and chambers; optional `?specialty=` (case-insensitive). |
| GET | `/health` | public | `{"status": "ok", "timestamp": ...}` |
| GET | `/` | public | Service information and the endpoint catalogue. |

Example, PowerShell:

```powershell
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/login -ContentType "application/json" -Body '{"identifier":"NID-0001-DEMO","password":"NID-0001-DEMO"}'
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/patients/me/records -Headers $headers
(Invoke-RestMethod -Uri http://127.0.0.1:8000/api/patients/me/records/1/verify -Headers $headers).message
```

Example, bash:

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/auth/login -H "Content-Type: application/json" \
  -d '{"identifier":"NID-0001-DEMO","password":"NID-0001-DEMO"}' \
  | python -c "import sys, json; print(json.load(sys.stdin)['access_token'])")
curl -s http://127.0.0.1:8000/api/patients/me/records/1/verify -H "Authorization: Bearer $TOKEN"
curl -s "http://127.0.0.1:8000/api/doctors?specialty=cardiologist"
```

---

## Staff web portal routes

Base URL `http://127.0.0.1:5000`. Every POST needs the form field `csrf_token`. A user without the
required role is redirected to their home page with *"Access denied. This page is restricted to: ..."*.

| Route | Methods | Who | Purpose |
|---|---|---|---|
| `/` | GET | everyone | Redirects to the login page, the dashboard or (pharmacists) the pharmacy site |
| `/login` | GET, POST | public | Staff sign-in (401 wrong credentials, 403 pending / unapproved account or facility); honours a relative `?next=` |
| `/logout` | GET, POST | signed-in | Sign out |
| `/doctors/register` | GET, POST | public | Doctor self-registration with BMDC number and chambers |
| `/doctor/profile` | GET, POST | doctor | My Profile & Chambers |
| `/dashboard` | GET | admin, doctor, assistant (pharmacists are redirected) | Metrics, chain status, patient search, doctor queue, requests awaiting the patient's doctor choice (inline Book, nothing pre-selected), recent records |
| `/appointments` | GET, POST | assistant, admin | All appointments with status filter and search; walk-in intake form |
| `/appointments/create` | POST | assistant, admin | Walk-in symptom intake (optionally book the doctor the patient chose) |
| `/appointments/<appointment_id>/assign` | POST | assistant, admin | Book or change the doctor the patient chose |
| `/appointments/<appointment_id>/start` | POST | doctor (assigned), admin | Start consultation |
| `/appointments/<appointment_id>/complete` | POST | doctor (assigned), admin | Complete appointment |
| `/patients/register` | GET, POST | admin, assistant | Desk registration with age-based NID / Unique ID |
| `/patients/<health_id>` | GET | admin, doctor, assistant | Central patient chart |
| `/patients/<health_id>/order-diagnosis` | POST | doctor, admin | Order a diagnostic test |
| `/patients/<health_id>/order-surgery` | POST | doctor, admin | Recommend a surgery (status *scheduled* when a date is given) |
| `/records/new-prescription/<health_id>` | GET, POST | doctor, admin | Structured prescription to anchored PDF (or upload a signed PDF) |
| `/records/upload-image/<health_id>` | GET, POST | assistant, admin | Upload lab report / scan / diagnostic image, anchor, e-mail |
| `/records/file/<record_id>` | GET | admin, doctor, assistant, pharmacist (prescriptions only) | Stream a document; `?download=1` downloads it |
| `/records/verify/<record_id>` | GET | admin, doctor, assistant | Verify against the ledger (flash + back to chart, or `?format=json`) |
| `/live/version` | GET | signed-in | `{"v": n}`, the change counter the pages poll for live updates |
| `/notifications` | GET | admin, doctor, assistant | My notifications, newest first (the top-bar bell shows the latest 6 and the unread count) |
| `/notifications/<id>/open` | GET | owner | Mark one notification read and go to what it is about |
| `/notifications/read-all` | POST | admin, doctor, assistant | Mark all my notifications read |
| `/pharmacy/login`, `/pharmacy/register`, `/pharmacy/logout` | GET, POST | public | Pharmacy sign-in (pharmacists only) and owner self-registration with the six licensing requirements and four documents (pending until an admin verifies and approves) |
| `/pharmacy/` | GET | pharmacist | Dashboard: sales today, unpaid bills, stock value, low / out of stock, latest bills, licence status and the **Serve a patient** section (`?q=<NID or Unique ID>`, `&find=`, same as the counter) |
| `/pharmacy/compliance`, `/pharmacy/compliance/documents/<kind>` | GET | pharmacist | The pharmacy's own licence status and documents |
| `/pharmacy/inventory` | GET | pharmacist | Catalogue with price labels and stock; `?q=`, `?category=`, `?stock=low|out`, `?show=inactive` |
| `/pharmacy/products/new` | POST | pharmacist | Add a product (price in Taka, opening stock, reorder level) |
| `/pharmacy/products/<id>` | GET | pharmacist | Product details, price, edit form, stock change form, stock-movement log |
| `/pharmacy/products/<id>/edit`, `/stock`, `/toggle` | POST | pharmacist | Edit details / price; restock or adjust (with reason); discontinue / bring back |
| `/pharmacy/counter` | GET | pharmacist | `?q=<NID or Unique ID>`: prescriptions with VERIFIED / TAMPERED, product suggestions, cart; `&find=` searches other items |
| `/pharmacy/counter/cart/add`, `/update`, `/clear` | POST | pharmacist | Cart of the patient being served (kept in the session); `origin=home` returns to the dashboard |
| `/pharmacy/counter/checkout` | POST | pharmacist | Sell, dispense and create the bill (discount, paid / unpaid, payment method, note) |
| `/pharmacy/bills`, `/pharmacy/bills/<id>` | GET | pharmacist | Sales history (`?status=`, `?q=`, `?days=`) and the printable receipt |
| `/pharmacy/bills/<id>/status` | POST | pharmacist | Mark a bill paid (with payment method) or unpaid |
| `/admin/approvals` | GET | admin | Facilities, staff and pending doctors; create forms |
| `/admin/centers/create` | POST | admin | Create a medical center, diagnostic center or pharmacy |
| `/admin/staff/create` | POST | admin | Create a staff account |
| `/admin/toggle-approval/<target_type>/<target_id>` | POST | admin | Approve / revoke a `center` or `staff` account (a pharmacy only when its licensing is verified) |
| `/admin/pharmacies/<id>/compliance` | GET, POST | admin | Licensing review: open documents, correct details, verify each requirement, save or approve |
| `/admin/pharmacies/<id>/documents/<kind>` | GET | admin | Open a licensing document (`dgda_license`, `business`, `pharmacist_certificate`, `pharmacist_contract`) |
| `/blockchain/audit` | GET | admin | Blockchain explorer and audit |

Navigation by role: **Dashboard** (everyone except pharmacists), **Register Patient** (admin,
assistant), **Appointments** (assistant, admin), **Approvals** (admin), **Blockchain Audit** (admin),
**My Profile & Chambers** (doctor), **Sign out**. Pharmacists use the separate NHRS Pharmacy site
(**Dashboard** with Serve a patient, **Counter**, **Inventory**, **Bills**, **Licence**).

**Live updates.** Pages mark their changing parts with `data-live-region`. `static/js/nhrs.js` polls
`/live/version` every 4 seconds (20 seconds in a background tab); the number changes whenever any
data is committed, and then the page is fetched in the background and only those regions are
swapped, never one you are typing in. Forms marked `data-live-form` submit in the background and
update the page in place. PythonAnywhere has no websockets, so polling is used deliberately.

---

## Database schema and Phase I migration

### Main tables

| Table | Key columns | Purpose |
|---|---|---|
| `patients` | `national_id` (unique, nullable), `unique_id` (unique, nullable), `full_name`, `date_of_birth`, `gender`, `phone`, `email` (unique), `password_hash` | Patients identified by NID (adults) or Unique ID (minors) |
| `medical_centers` | `name`, `center_type` (`medical_center` / `diagnostic_center` / `pharmacy`), `address`, `phone`, `email`, `is_approved` | Facility registry |
| `staff` | `username` (unique), `password_hash`, `full_name`, `role` (`admin` / `doctor` / `assistant` / `pharmacist`), `specialty`, `bmdc_number` (unique), `qualification`, `center_id`, `is_approved` | Staff accounts and their primary facility |
| `doctor_chambers` | `doctor_id`, `center_id`, `day_of_week` (Saturday to Friday), `start_time`, `end_time`, `room_or_floor`, `is_available` | Weekly chamber schedule |
| `appointments` | `patient_id`, `center_id`, `doctor_id`, `assigned_by_id`, `symptoms`, `suggested_specialties` (JSON list), `status` (`pending_assignment` / `assigned` / `in_consultation` / `completed`), `assigned_at`, `completed_at` | Symptom submissions and visits |
| `diagnostic_orders` | `appointment_id`, `patient_id`, `doctor_id`, `test_name`, `instructions`, `status` (`ordered` / `completed`), `result_record_id` | Tests ordered by doctors |
| `medical_records` | `patient_id`, `uploaded_by_id`, `record_type` (`prescription` / `lab_report` / `scan` / `diagnostic_image`), `description`, `file_path`, `file_type` (verified MIME), `uploaded_at`, `email_sent`, `email_sent_at`, `email_recipient` | Documents in `uploads/` |
| `prescription_items` | `record_id`, `patient_id`, `doctor_id`, `medicine_name`, `dosage`, `frequency`, `duration`, `instructions`, `is_dispensed`, `dispensed_by_id`, `dispensed_at` | Structured medicines of a prescription |
| `surgery_orders` | `patient_id`, `doctor_id`, `record_id`, `procedure_name`, `urgency` (`elective` / `urgent` / `emergency`), `notes`, `scheduled_date`, `status` (`recommended` / `scheduled` / `completed`) | Recommended surgeries |
| `blockchain_blocks` | `index` (primary key), `timestamp`, `record_id` (unique), `data_hash`, `previous_hash`, `block_hash` | The ledger |
| `notifications` | `patient_id` or `staff_id`, `kind`, `title`, `body`, `link` (app target or portal URL), `created_at`, `read_at` | Important updates for patients and staff |

### Upgrading a Phase I database

`init_db()` (run by `seed.py` and at the start of both servers) migrates an existing SQLite database in
place. It is idempotent and runs the table changes in one `BEGIN IMMEDIATE` transaction, so a failure
leaves the database unchanged:

- **patients**: Phase I declared `national_id NOT NULL`, which SQLite cannot relax in place, so the
  table is rebuilt with the same ids, names, password hashes and creation times (the copied row count
  is checked before the old table is dropped); `national_id` becomes nullable and `unique_id` and
  `email` are added, with unique indexes on `national_id`, `unique_id` and `email`.
- **staff**: adds `specialty`, `center_id`, `is_approved` (existing accounts stay approved),
  `bmdc_number` (unique index) and `qualification`.
- **medical_records**: adds `email_sent` (default false), `email_sent_at`, `email_recipient`.
- **new tables**: `medical_centers`, `doctor_chambers`, `appointments`, `diagnostic_orders`,
  `prescription_items`, `surgery_orders`.
- **blockchain_blocks** is not touched: every block hash stays identical and every document keeps
  verifying.

Steps (stop all servers first). PowerShell, from this project folder, with the Phase I project in the
sibling folder `..\National Health Record System`:

```powershell
$phase1 = "..\National Health Record System"
if (Test-Path health_records.db) { Rename-Item health_records.db health_records.phase2-backup.db }
if (Test-Path uploads) { Rename-Item uploads uploads_phase2_backup }
Copy-Item "$phase1\health_records.db" .
Copy-Item "$phase1\uploads" . -Recurse
python seed.py
```

bash:

```bash
phase1="../National Health Record System"
[ -f health_records.db ] && mv health_records.db health_records.phase2-backup.db
[ -d uploads ] && mv uploads uploads_phase2_backup
cp "$phase1/health_records.db" .
cp -r "$phase1/uploads" .
python seed.py
```

Copy the **whole** `uploads/` folder together with the database: Phase I stored file paths relative
to the project folder (`uploads/NID-0001-DEMO/...`), so the documents verify in the new location, but a
missing file is reported as TAMPERED. `python seed.py` then migrates the schema and back-fills the Phase
II demo data: the four facilities, chambers for `dr_john`, the new doctors, `pharma_rahim`, the minor
`UID-2026-0001` and the pending intake, plus `dr_john`'s specialty, BMDC number, qualification and center,
`assistant_sarah`'s center, the e-mail of `NID-0001-DEMO` and the two structured medicines of record #1.
Starting a server on the old database also migrates the schema safely, but only `seed.py` adds the demo
data, so run it.

Verified on a copy of the Phase I database (1 patient, 3 staff accounts, 3 records, 4 blocks): after
`python seed.py` every pre-existing patient, staff account (including password hashes), record and all
4 block hashes were unchanged, the chain was valid and all 3 documents verified; a second run reported
"Created : nothing (database was already seeded)". The same preservation held when only the API or only
the portal was started on the old database. The Phase I project folder itself is never modified.

---

## Testing

```text
python seed.py
python test_tamper_detection.py
```

`test_tamper_detection.py` exits with code 0 only when every check passes. It runs 96 checks in 8 test
groups plus a final residue check, and a clean run ends with:

```text
  96 passed, 0 failed  (96 checks)
```

| # | Group (as printed) | What is proven |
|---|---|---|
| 1 | Genesis block & full chain validation | Block #0 exists with zero `data_hash` / `previous_hash`, the fixed timestamp and the canonical hash; `is_chain_valid()` is true |
| 2 | Unmodified document verifies as authentic | `verify_record()` returns valid for the seeded `uploads/NID-0001-DEMO/sample_prescription.pdf` and the computed SHA-256 equals the stored one |
| 3 | Simulated live file tampering (single byte flip) | Flipping one byte gives `valid = false`, `file_intact = false`, `block_intact = true`; restoring the byte gives `valid = true` |
| 4 | Blockchain header tampering in SQLite | Editing block #1 `data_hash` makes `is_chain_valid()` false and `verify_record()` reports `block_intact = false`; reverting makes it valid again |
| 5 | JWT patient data scoping (FastAPI) | Login works with `{"identifier": ...}` and legacy `{"national_id": ...}`; another patient's record is 404 on detail, verify and file (header and `?token=`); own file is 200 `application/pdf` and own verify is valid; missing, forged and expired tokens get 401 |
| 6 | Age-based registration: NID for adults, auto Unique ID for minors | Under 18 receives `UID-<year>-<6 digits>` with `national_id = None`; 18+ without a National ID gets 422 and with one 201; login works with the NID and with the Unique ID; duplicate NID / e-mail get 409; the portal's `/patients/register` flash shows the generated Unique ID |
| 7 | Doctor BMDC registration, chamber schedule, symptom triage & the patient's doctor choice | `12345-X` is rejected with 400 and no account; `a-NNNNN` creates a doctor with canonical `BMDC-A-NNNNN`, `is_approved = false` and 2 chamber rows; login is 403 until the admin approves, then 302 to `/dashboard`; the doctor appears in `/api/doctors`; "chest pain and palpitations" returns Cardiologist first and `dr_john` (BMDC-A-10421) with chamber days, hours, center name and address; a `pending_assignment` appointment is stored with no doctor; booking a non-doctor gives 400; the patient books `dr_john` (200, `assigned`) and both the patient and `dr_john` are notified |
| 8 | Full clinical pipeline: triage -> book doctor -> test -> report e-mail -> prescription -> pharmacy | The assistant books `dr_john` (the patient's choice), whose dashboard shows the patient and symptoms; the doctor orders a test that the patient sees in the API; the assistant uploads a PNG report linked to the order, which is anchored and verified, completes the order and lands as an `.eml` with the PNG attached in the outbox; the doctor prescribes 2 medicines + 1 surgery that the patient sees in the API; `pharma_rahim` sees VERIFIED items and dispenses one; after a 1-byte flip the page shows TAMPERED and dispensing is refused; an unapproved pharmacist and a pharmacist whose pharmacy was revoked are blocked |
| - | Database, ledger, uploads and outbox left exactly as found | Row counts of every table, the chain tip index, the `uploads/` tree and the outbox file count equal the values captured at start, and the chain is still valid |

Groups 1 to 5 are the Phase I core tests; groups 6 to 8 are the Phase II end-to-end tests. Every test
uses uniquely named data (`NID-TEST-<random>`, `test_<random>` usernames, `<random>@test.nhrs.local`
e-mails), restores every file and block it tampers with, and deletes what it created in foreign-key-safe
order (its blockchain blocks newest first), so the script can be run repeatedly against the demo
database. Run `python seed.py` first so the demo accounts exist.

Flutter app checks (in `patient_app/`):

```text
flutter analyze
flutter test                 # 35 widget and unit tests
flutter build web --release
```

---

## Deployment with wsgi.py

`wsgi.py` exposes `application`: the Flask portal with the FastAPI patient API mounted under the same
domain. Requests for `/api/...`, `/docs`, `/redoc`, `/openapi.json` and `/health` go to the API;
everything else (`/login`, `/dashboard`, `/static/...`) goes to the portal. `flask_application` is the
portal alone. Importing `wsgi.py` creates or migrates the schema and the Genesis block.

The module is thread-free by design (some hosts, such as PythonAnywhere web workers, do not run
background threads): each API request runs on its own short-lived event loop in the worker's thread.
Neither WSGI server is in `requirements.txt`; install the one you use:

```text
pip install waitress
waitress-serve --port=8080 wsgi:application

pip install gunicorn                                   # Linux / macOS only
gunicorn -w 1 -b 0.0.0.0:8080 wsgi:application
```

- Use **one worker process**: ledger appends are serialised by an in-process lock; with several
  processes a simultaneous upload is rejected by the primary key and rolled back instead of waiting.
- On a host with a WSGI configuration file (for example PythonAnywhere), put the project folder on
  `sys.path` and import `application` from `wsgi`.
- Terminate HTTPS at the host or a reverse proxy, change both secrets, keep `FLASK_DEBUG=0`, then build
  the app against the domain: `flutter build apk --release --dart-define=NHRS_API_BASE_URL=https://nhrs.example.org`.
- In this mode the portal answers `/` (redirect to login); the API's own `/` catalogue is only
  available when the API runs on its own.

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ModuleNotFoundError: No module named 'flask'` (or `fastapi`, `sqlalchemy`) | The virtual environment is not active. Activate it (`.\.venv\Scripts\Activate.ps1` or `source .venv/bin/activate`) and run `pip install -r requirements.txt`. |
| `ModuleNotFoundError: No module named 'shared'` or `Could not import module "fastapi_patient_api.main"` | `uvicorn ...` and `flask --app ...` must be started from the project folder. `python staff_web/app.py` and `python fastapi_patient_api/main.py` work from anywhere. |
| `uvicorn` or `flask` is "not recognized" / "command not found" | Use `python -m uvicorn ...` or `python -m flask ...`. |
| `python` opens the Microsoft Store (Windows) | Install Python from python.org with "Add python.exe to PATH", or use `py -3` instead of `python`. |
| PowerShell: "running scripts is disabled on this system" | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or run `.\.venv\Scripts\python.exe` directly. |
| Port 5000 or 8000 already in use | Find the owner (`Get-NetTCPConnection -LocalPort 5000 -State Listen` on Windows, `lsof -i :5000` on Linux / macOS) and close it, or use another port: `flask --app staff_web.app run --host 0.0.0.0 --port 5001`, `uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8001` (then pass that URL to the app with `--dart-define`). On macOS the AirPlay Receiver occupies port 5000. |
| App: "Cannot reach the NHRS server at http://10.0.2.2:8000 ..." on a physical phone | `10.0.2.2` only exists inside the Android emulator. Run with `--dart-define=NHRS_API_BASE_URL=http://<the PC's LAN IP>:8000`, e.g. `http://192.168.0.105:8000`. |
| App cannot reach the API from a phone although the URL is right | API started with `--host 127.0.0.1`, Windows Firewall blocking port 8000, the Wi-Fi profile set to *Public*, or the phone on a guest / isolated network. See [the checklist](#mobile-app-which-api-address-to-use); test `/health` in the phone's browser first. |
| App: "Your session has expired. Please sign in again." | The JWT is valid for 24 hours (`ACCESS_TOKEN_EXPIRE_MINUTES`). Sign in again. |
| Portal: "Your form session expired or its security token was invalid, so nothing was saved." | The CSRF token was missing or stale (page opened before a restart with a changed `FLASK_SECRET_KEY`, cookies blocked, or an expired session). Reload the page and submit again. |
| Login refused with "... pending administrator approval." | The account (doctor, pharmacist or staff) has not been approved yet. An administrator approves it on **Approvals**. |
| "Your facility (...) is not currently approved." | The facility linked to the account was revoked. An administrator re-approves the facility on **Approvals**. |
| "... does not meet all Model Pharmacy licensing requirements (...)" | A requirement of the pharmacy is not verified or its DGDA licence expired. The administrator opens **Approvals** -> the pharmacy's **Licensing** link, checks the documents and ticks the requirements again. After an update of an existing installation run `python seed.py` once, which adds the verified licensing of the demo pharmacy CarePlus. |
| "Your pharmacy account is not linked to an approved pharmacy." | Pharmacists must belong to a pharmacy. The administrator creates the pharmacist account with a pharmacy selected. |
| A record shows TAMPERED although nobody changed it | The file is missing or was rewritten: `uploads/` was not copied with the database, a program re-saved the file, or it was opened and saved by an editor. Any byte change is tampering by design. Restore the original file from a backup. |
| "File is too large. The maximum upload size is 10 MB." | Upload limit `MAX_CONTENT_LENGTH`. Compress the scan or raise the value in `.env` and restart. |
| "Unsupported file. Only genuine JPG, PNG or PDF files are accepted ..." | The file signature is checked, not the name. Convert HEIC, Word or other formats to PDF, JPG or PNG. |
| E-mail not received | With `EMAIL_DRY_RUN=true` or no `SMTP_HOST`, reports go to `uploads/_email_outbox/` only. For real delivery see [Diagnostic report e-mail](#diagnostic-report-e-mail): port 587 with STARTTLS, a Gmail App Password, `EMAIL_DRY_RUN=false`, restart the portal, and a real recipient address (`@nhrs.local` cannot receive mail). |
| `flutter run -d windows` fails with "Building with plugins requires symlink support" | Enable Windows Developer Mode: `start ms-settings:developers`. |
| `DeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead` | Harmless message from Starlette's test client when only `httpx` is installed. `pip install httpx2` silences it. |
| Start the demo again from scratch | Stop both servers, then `Remove-Item health_records.db; Remove-Item uploads -Recurse -Force; python seed.py` (PowerShell) or `rm -f health_records.db && rm -rf uploads && python seed.py` (bash). This deletes all data. |

---

## Project team

- **Project**: National Digital Health Record System (NHRS) – Secured with Blockchain-Based Tamper
  Detection; Daffodil International University, Department of CSE, Final Year Design Project
  (Phase I and Phase II), Summer 2026.
- **Authors**: Al Nahian (0242310005101819) and Md. Jubaer Hossain (0242310005101423).
- **Supervisors**: Shah Md. Tanvir Siddiquee and Mushfiqur Rahman.
