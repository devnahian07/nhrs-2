# NHRS 2.0 - Viva Defense Notes

**National Digital Health Record System (NHRS) - Secured with Blockchain-Based Tamper Detection**

| | |
|---|---|
| Institution | Daffodil International University (DIU), Department of Computer Science and Engineering |
| Course | Final Year Design Project (FYDP), Phase I + Phase II, Summer 2026 |
| Authors | Al Nahian (0242310005101819) and Md. Jubaer Hossain (0242310005101423) |
| Supervisors | Shah Md. Tanvir Siddiquee and Mushfiqur Rahman |
| Companion documents | `README.md` (setup, routes, credentials), `UNIFIED_MASTER_PROMPT.md` (full specification) |

These notes are for the team's preparation. Every technical statement below refers to code in this
repository (file and function names are given so you can open them if an examiner asks "show me").

---

## Contents

1. [Problem statement](#1-problem-statement)
2. [Objectives](#2-objectives)
3. [System at a glance](#3-system-at-a-glance)
4. [Course Outcome mapping (CO4, CO6, CO7, CO10)](#4-course-outcome-mapping-co4-co6-co7-co10)
5. [Why a single-node hash-linked ledger (vs Ethereum vs Hyperledger Fabric)](#5-why-a-single-node-hash-linked-ledger)
6. [Transport security vs data integrity](#6-transport-security-vs-data-integrity)
7. [Threat model](#7-threat-model)
8. [End-to-end Phase II clinical workflow](#8-end-to-end-phase-ii-clinical-workflow)
9. [Automated tests](#9-automated-tests)
10. [Live demo script](#10-live-demo-script)
11. [Likely examiner questions and answers](#11-likely-examiner-questions-and-answers)
12. [Limitations and future work](#12-limitations-and-future-work)
13. [One-minute summary](#13-one-minute-summary)

---

## 1. Problem statement

Health records in Bangladesh are still largely paper-based or locked inside individual hospital
systems. In practice this causes four problems:

1. **No portable record.** A patient who moves between a clinic, a diagnostic center and a pharmacy
   carries paper prescriptions and reports; they get lost, and the next doctor starts from zero.
2. **Documents can be altered without trace.** A paper or PDF prescription can be edited (a dosage
   changed from 500 mg to 900 mg, a controlled medicine added) and the pharmacy has no way to tell.
   A digital file in a database is no better unless something proves it is unchanged.
3. **Unverified practitioners.** Anyone can claim to be a doctor in an informal referral chain; the
   BMDC (Bangladesh Medical and Dental Council) registration number is rarely checked.
4. **Minors have no national identifier.** Children under 18 do not hold a National ID (NID), so
   NID-only systems cannot register them.

NHRS addresses these with one shared record, verified doctor identities, an age-aware identity scheme,
and a SHA-256 hash-linked ledger that makes any later change to a stored document **detectable** by the
patient, the doctor, the pharmacist and the auditor.

## 2. Objectives

| # | Objective | Delivered by |
|---|---|---|
| O1 | Store prescriptions, lab reports, scans and diagnostic images centrally, per patient | `medical_records` table, `uploads/<HEALTH_ID>/`, `store_record_with_block()` |
| O2 | Detect any modification of a stored document or of the ledger | `shared/blockchain.py`: `verify_record()`, `is_chain_valid()`, `block_link_report()` |
| O3 | Give patients secure, isolated access to their own records from a phone | FastAPI + HS256 JWT (`fastapi_patient_api/`), Flutter app (`patient_app/`) |
| O4 | Support adults (NID) and minors (auto-generated Unique Health ID) | `register_patient()`, `generate_unique_patient_id()` in `shared/auth_utils.py` |
| O5 | Only verified doctors may practise in the system | BMDC format + uniqueness check, admin approval (`/doctors/register`, `/admin/approvals`) |
| O6 | Guide patients to the right specialist | `shared/symptom_triage.py` (9 specialties, chamber schedules) |
| O7 | Digitise the full clinical pipeline: intake, assignment, diagnostics, prescription, dispensing | Flask portal (`staff_web/app.py`) |
| O8 | Pharmacies must refuse tampered prescriptions | the pharmacy counter calls `verify_record()` when a medicine is allocated and again at checkout (`staff_web/pharmacy.py`) |
| O9 | Upgrade a Phase I database without losing data or breaking the chain | idempotent `init_db()` / migration in `shared/database.py` |

## 3. System at a glance

- **Staff portal** - Flask 3 + Jinja2 + Bootstrap 5, port 5000. Roles: `admin`, `doctor`,
  `assistant` (medical assistant / diagnostic center), `pharmacist`. Session cookie + CSRF + role checks.
- **Patient API** - FastAPI + Pydantic v2, port 8000, HS256 JWT bearer tokens, Swagger UI at `/docs`.
- **Patient app** - Flutter 3: tabs *Records*, *Symptoms*, *Care & Orders*, *Profile*; button
  *Verify Document Integrity on Blockchain* on every record.
- **Shared core** (`shared/`) - SQLAlchemy 2 + SQLite (10 tables), PBKDF2-SHA256 passwords
  (`pbkdf2:sha256:600000`), JWT helpers, SHA-256 ledger, PDF generator, symptom triage, e-mail.
- Both servers import the same `shared/` package, so business rules (registration, ledger, triage,
  e-mail) exist exactly once.

**Ledger in one sentence:** every document's raw bytes are hashed with SHA-256 (`data_hash`), and each
block stores `block_hash = SHA-256(f"{index}{timestamp.isoformat()}{data_hash}{previous_hash}")`, chaining
back to a fixed Genesis block #0 (timestamp 2026-01-01 10:00:00, zero hashes) - see
`compute_block_hash()` in `shared/blockchain.py`.

---

## 4. Course Outcome mapping (CO4, CO6, CO7, CO10)

> Note for the team: the CO numbers below are phrased by their outcome area. Before the viva, align the
> exact wording with the official DIU CSE FYDP course outline you were given, and adjust the labels if
> the department's numbering differs.

### CO4 - Design and development of solutions

| Evidence | Where |
|---|---|
| A complex, real-world problem (record integrity, identity, multi-stakeholder clinical workflow) decomposed into a three-tier, two-client architecture with a single shared core | `README.md` Architecture; `shared/` |
| Design choices justified against alternatives (single-node ledger vs Ethereum vs Fabric, Section 5; SQLite vs server DB; deterministic triage vs ML) | Sections 5, 11, 12 |
| Atomic design: a record, its block and its linked rows (medicines, surgeries, completed order or appointment) commit as one transaction, the file is deleted on rollback | `store_record_with_block(..., on_before_commit=...)` |
| Constraint-aware design: minors without NID get `UID-<year>-<6 digits>`; adults need an NID; e-mail is mandatory so reports can be delivered | `register_patient()` |
| Concurrency safety: in-process `CHAIN_LOCK` for appends, primary key on block `index`; conditional `UPDATE ... WHERE is_dispensed = false` against double dispensing | `shared/blockchain.py`; `dispense_item()` in `staff_web/app.py` |
| Backward-compatible evolution: idempotent Phase I -> Phase II migration in one `BEGIN IMMEDIATE` transaction that leaves every block hash unchanged | `init_db()` in `shared/database.py` |
| Verified outcome: automated 8-group test suite (Section 9) plus Flutter tests | `test_tamper_detection.py`, `patient_app/test/widget_test.dart` |

### CO6 - Modern tool usage

| Tool | How it is used |
|---|---|
| Python 3, Flask 3, Jinja2, Werkzeug | Staff portal, templating with autoescaping, PBKDF2 password hashing, `secure_filename` |
| FastAPI, Pydantic v2, Uvicorn | Typed REST API with automatic OpenAPI / Swagger documentation (`/docs`) and 422 validation |
| SQLAlchemy 2 ORM, SQLite | 10-table relational model, parameterised queries, foreign keys enforced on every connection |
| PyJWT | HS256 access tokens with required `exp`, `iat`, `sub` claims |
| `hashlib` SHA-256 | Document fingerprints and block hashes |
| Flutter 3 / Dart 3 | One code base for Android, iOS, web and Windows; `flutter analyze`, `flutter test` (21 tests) |
| Bootstrap 5 | Responsive staff UI |
| `smtplib` with STARTTLS, `email` package | Diagnostic report e-mail with attachment, or `.eml` outbox |
| Virtual environments, `requirements.txt`, `.env` configuration, `wsgi.py` for hosting | Reproducible setup and deployment (`waitress` / `gunicorn`) |

### CO7 - Impact on society, health, safety and legal aspects

| Aspect | How the project addresses it |
|---|---|
| Patient safety | Pharmacies see a live VERIFIED / TAMPERED badge and dispensing is refused for a tampered prescription; a changed dosage cannot silently reach a patient |
| Public health access | Minors get a Unique Health ID; symptom triage points patients to the right specialist and shows real chamber days, hours and addresses |
| Professional regulation | Doctors must give a BMDC registration number in the official format, it must be unique, and an administrator must approve the account before it can sign in or be listed |
| Privacy and confidentiality | Strict per-patient isolation in the API (another patient's record returns the same 404 as a missing one); pharmacists may open prescriptions only; `Cache-Control: no-store` on personal data |
| Accountability | Every record stores who uploaded it and when; every dispensing stores the pharmacist and time; facilities and accounts can be revoked and are signed out at their next request |
| Legal and ethical | Medical records are sensitive personal data. The prototype applies confidentiality, integrity and least privilege; a real deployment must comply with Bangladesh's data-protection and cyber-security law in force at the time and with BMDC rules (Section 12 lists what is still needed: encryption at rest, audit logs, consent management) |
| Honest limits | The system detects tampering; it does not prevent a database administrator from deleting data, and it is not a distributed blockchain (Sections 5 and 12) |

### CO10 - Communication and project documentation

| Artefact | Content |
|---|---|
| `README.md` | Quick start, architecture diagram, 7-step clinical workflow, setup for Windows / Linux / macOS, phone networking, demo credentials, security model, ledger internals, API and portal route tables, schema and migration, testing, deployment, troubleshooting |
| `VIVA_DEFENSE_NOTES.md` (this file) | Design rationale, comparison, threat model, workflow walkthrough, demo script, Q&A |
| `UNIFIED_MASTER_PROMPT.md` | Requirements specification for Phase I + II |
| In-code documentation | Module and route docstrings (for example the context and form-field contract of every Flask route) |
| Self-documenting API | Swagger UI at `/docs`, ReDoc at `/redoc`, endpoint catalogue at `/` |
| User-facing communication | Clear error messages (pending approval reasons, BMDC format help, TAMPERED explanations), click-to-fill demo credentials, in-app explanation of the ledger on the Profile screen |
| Viva presentation | The live demo in Section 10, run by both team members |

---

## 5. Why a single-node hash-linked ledger

### What we built

A single-authority, append-only, SHA-256 hash-linked chain stored in the `blockchain_blocks` table of
the same database as the records. It provides **tamper evidence**: if a document or a block is changed,
re-hashing exposes it. It deliberately does **not** provide distributed consensus.

### Comparison

| Criterion | NHRS single-node hash-linked ledger | Ethereum (public, Proof of Stake) | Hyperledger Fabric (permissioned) |
|---|---|---|---|
| Consensus | None needed: one writer (the NHRS server) appends; ordering by database primary key and an in-process lock | Proof of Stake across a large, open set of public validators | Pluggable ordering service (Raft, crash fault tolerant; BFT ordering available in recent releases) plus endorsement policies |
| Trust model | Trust the operator (health authority) to keep the system running; anyone with read access can **verify** the chain independently | Trustless: no single party is trusted | Consortium trust: known, identified organisations (via certificate authorities / MSP) |
| Throughput / latency | Limited only by the database: an append is one local transaction, verification is milliseconds | Low on the base layer (on the order of tens of transactions per second), seconds per block, minutes to finality | High for a blockchain (hundreds to thousands of transactions per second in published benchmarks), sub-second to seconds latency |
| Cost | Zero per transaction; runs on one laptop or a small server | Gas fee for every write, paid in ETH and volatile | No transaction fees, but significant infrastructure (peers, orderers, CAs) and specialist staff |
| Data privacy | Documents and hashes stay on the operator's server; only authorised roles see them | Everything on chain is public forever; health data (even hashes linked to a patient) must never be written there | Channels and private data collections keep data within authorised organisations |
| Governance | Single authority (for example the Directorate General of Health Services) | Global, open governance; no control by the health system | Consortium agreement among hospitals, labs, pharmacies and the regulator |
| Operational complexity | Very low: Python + SQLite, no extra services | Medium to high: wallets, key management, smart contracts, gas management, node or RPC provider | High: certificates, channels, chaincode lifecycle, multiple node types |
| Suitability for national health records | Good for a prototype and for a single-authority national system where tamper evidence is the goal | Poor: public exposure, fees, regulatory conflict with medical confidentiality | Strong candidate for a future multi-institution production system |

### Justified conclusion

For an FYDP prototype operated by a single authority, the requirement is **"detect any change to a
document after it was stored"**. A hash-linked ledger meets that requirement with the same SHA-256
primitive that Ethereum and Fabric use, at zero cost and minimal operational risk, and it is fully
testable on one machine. Ethereum is unsuitable because medical data must not be public and per-write
fees are unpredictable. Hyperledger Fabric is the right **next step** when several independent
institutions must hold copies of the ledger so that no single operator can rewrite it; our block format
(index, timestamp, record id, data hash, previous hash, block hash) maps directly onto a Fabric
chaincode asset, so the migration path is clear (Section 12).

**The honest limitation to state proactively:** with one writer, an insider who controls both the
files and the database could rewrite a document **and** recompute every later block. Detection then
depends on an external copy of a hash. NHRS already gives one such witness for diagnostic reports: the
e-mail to the patient carries the block index, SHA-256, block hash and previous hash. Multi-node
replication or periodic publication of the chain tip hash closes the gap (Section 12).

---

## 6. Transport security vs data integrity

These solve different problems and the examiners often test whether we know the difference.

| | Transport security (HTTPS / TLS + JWT) | Data integrity (SHA-256 hash-linked ledger) |
|---|---|---|
| Protects | Data **in transit** between app / browser and server; identity of the caller | Data **at rest**, over its whole lifetime |
| Question it answers | "Is anyone reading or changing this request on the network?" and "Who is calling?" | "Is this file exactly the file that was sealed when it was uploaded?" |
| Mechanism in NHRS | TLS must be terminated at the host or reverse proxy in deployment (the development build uses plain HTTP on the LAN, documented in `README.md`); HS256 JWT with `sub`, `pid`, `iat`, `exp` for patients; signed session cookie + CSRF token for staff | `data_hash = SHA-256(file bytes)`; `block_hash` over index, timestamp, data hash and previous hash; `verify_record()` re-hashes the file and the header and checks the link |
| Does NOT protect against | A file changed on the server's disk, a row edited directly in the database, a malicious insider, a backup restored with altered content | Eavesdropping on the network, stolen passwords or tokens, a legitimate user reading data they are allowed to read |
| Failure looks like | Interception, session hijacking, impersonation | Silent alteration of a dosage, diagnosis or lab value |

**Key sentence for the viva:** *TLS makes sure the document arrives exactly as the server sent it; the
ledger makes sure the server is sending exactly the document that was originally stored.* Both are
needed: TLS without the ledger delivers a tampered file perfectly securely; the ledger without TLS lets
an attacker on the network read or alter the response.

**JWT specifics** (`shared/auth_utils.py`, `fastapi_patient_api/routers/auth.py`): HS256, 24-hour
lifetime (`ACCESS_TOKEN_EXPIRE_MINUTES=1440`), decoding requires `exp`, `iat` and `sub`; every request
re-loads the patient by `sub` and checks `pid`, so a token cannot be replayed against another account,
and a token signed with any other key or past its expiry is rejected with 401.

---

## 7. Threat model

| # | Attack / threat | Defence in NHRS | Where |
|---|---|---|---|
| 1 | Edit a stored prescription or lab report on disk (e.g. 500 mg -> 900 mg) | SHA-256 of the file no longer equals `data_hash`: `file_intact = false`, shown as TAMPERED everywhere; pharmacy dispensing refused | `verify_record()`, `dispense_item()` |
| 2 | Delete or move a stored file | `error: "Physical document file missing from server storage"`, TAMPERED | `verify_record()` |
| 3 | Edit a block row in the database (data hash, timestamp, previous hash) | Recomputed header hash differs: `block_intact = false`; `is_chain_valid()` reports `Block #n: stored block_hash does not match recomputed header hash` | `shared/blockchain.py` |
| 4 | Edit a block and recompute its hash | The next block's `previous_hash` no longer matches: link broken, chain invalid | `is_chain_valid()`, `block_link_report()` |
| 5 | Delete a block from the middle | Index gap and broken link reported | `is_chain_valid()` |
| 6 | Replace the Genesis block | Genesis is canonical (fixed time and zero hashes); any change is reported | `is_chain_valid()` |
| 7 | Rewrite a file and every later block (full-chain insider rewrite) | **Not detectable internally** with a single node; partial mitigation: the patient's report e-mail contains the original fingerprint. Future: replicated nodes or published tip hash | Section 12 |
| 8 | Patient A reads patient B's records | Every API query is filtered by the authenticated patient id; other ids return the same 404 as missing ones | `fastapi_patient_api/routers/patients.py` |
| 9 | Forged or expired JWT | Signature verified with the server secret; `exp`, `iat`, `sub` required; patient re-loaded and `pid` checked | `decode_access_token()` |
| 10 | Password database stolen | PBKDF2-HMAC-SHA256, 600,000 iterations, random salt per password | `hash_password()` |
| 11 | Username / ID enumeration by timing | Unknown users still run a dummy hash check (`_DUMMY_HASH`) | `verify_password()` |
| 12 | Fake doctor | BMDC number format (`^(?:BMDC-)?[AD]-\d{4,6}$`), uniqueness, account locked (`is_approved = false`) until an administrator verifies it | `normalize_bmdc_number()`, `/admin/approvals` |
| 13 | Revoked staff or facility keeps working | Approval is re-checked on every request (`approval_block_reason`); the user is signed out at the next request | `login_required` |
| 14 | Privilege escalation by editing the cookie | Role is read from the database on every request, never from the cookie; the cookie is signed | `role_required` |
| 15 | Cross-site request forgery | Per-session CSRF token on every POST, constant-time comparison | `csrf_protect` |
| 16 | Malicious upload (script renamed `.pdf`, polyglot) | Type taken from magic bytes (`%PDF-`, `FF D8 FF`, PNG signature), never from the name; 10 MB limit; served with exact MIME and `nosniff` | `detect_mime()`, `/records/file/<id>` |
| 17 | Path traversal (`../../`) | Stored paths resolved and required to stay inside `UPLOAD_ROOT`; `secure_filename` for folders | `resolve_storage_path()`, `patient_upload_dir()` |
| 18 | Overwriting an existing document | Collision-free names `<UTC stamp>_<8 hex>_<name>.<ext>`; existing files are never overwritten | `unique_filename()`, `store_record_with_block()` |
| 19 | SQL injection | SQLAlchemy ORM with bound parameters | everywhere |
| 20 | Stored XSS through names / symptoms | Jinja2 autoescaping on; `X-Content-Type-Options: nosniff` | templates, `apply_security_headers` |
| 21 | Clickjacking, open redirect | `X-Frame-Options: SAMEORIGIN`; `?next=` accepts relative paths only | `apply_security_headers`, `_safe_next` |
| 22 | Double dispensing by two pharmacists at once | Conditional `UPDATE ... WHERE is_dispensed = false`; the second one sees "dispensed by someone else a moment ago" | `dispense_item()` |
| 23 | Pharmacist browsing lab reports | Pharmacists can open prescription documents only | `/records/file/<record_id>` |
| 24 | Network eavesdropping | HTTPS / TLS at deployment (not provided by the development servers) | `README.md` deployment notes |
| 25 | Brute-force login | **Not yet mitigated** (no rate limiting); listed as required before deployment | Section 12 |

---

## 8. End-to-end Phase II clinical workflow

The seven steps match the table in `README.md` ("Clinical workflow (7 steps)").

### Step 1 - Dual registration

- **Patient** (app *Register* screen -> `POST /api/auth/register`, or a desk at `/patients/register`):
  full name, date of birth, gender, optional phone, mandatory e-mail, password (8+ characters).
  - Age >= 18: a National ID is required (422 *"national_id is required for patients aged 18 or
    older"* from the API).
  - Age < 18: any NID is ignored and the system generates `UID-<year>-<6 digits>`.
  - Duplicate NID, Unique ID or e-mail gives 409. Login accepts either identifier (exact match first,
    then case-insensitive).
- **Doctor** (`/doctors/register`, public, linked from the login page as *Doctor Registration (BMDC)*):
  name, username, password, **BMDC number** (`A-12345`, `D-1234` or `BMDC-A-12345`, stored canonically
  as `BMDC-A-12345`, must be unique), specialty (one of 9), qualification, optional primary center, and a
  7-day chamber editor (Saturday to Friday; approved center, `HH:MM` start and end, room or floor). Saved
  with `is_approved = false`; sign-in gives 403 *"Your doctor account (BMDC verification) is pending
  administrator approval."*
- **Admin** approves on `/admin/approvals` after checking the number against the BMDC register. From
  then the doctor can sign in, appears in `/api/doctors`, in triage results and in assignment lists.

### Step 2 - Symptom triage (patient app, *Symptoms* tab)

- `POST /api/patients/me/symptoms` runs `suggest_doctors()`: a deterministic keyword engine over 9
  specialties returns **up to 3** suggestions with score, matched keywords and a reason; for patients
  under 18 a **Pediatrician is always placed first**; when nothing matches, General Physician is
  suggested.
- It lists approved doctors of those specialties with BMDC number, qualification and every chamber (day,
  hours, room, center name and address). If no doctor matches, all approved doctors are listed
  (`fallback_used = true`).
- An appointment is created with status **Awaiting Doctor Choice** and no doctor.

### Step 3 - The patient chooses the doctor

- Nothing is assigned automatically. The patient taps **Book this doctor** on a suggested doctor, or
  **Choose a doctor** to pick any approved doctor from the directory
  (`POST /api/patients/me/appointments/{id}/doctor`). Status becomes **Doctor Booked**; the choice can be
  changed until the consultation starts (then 409).
- For walk-ins the medical assistant records the symptoms and books the doctor the patient asks for;
  the doctor list has no pre-selection (doctors matching the triage are only grouped first).
- The patient and the doctor both get a notification.

### Notifications

- One `notifications` table; each row belongs to a patient or a staff member and is written in the same
  database transaction as the event, so a notification exists exactly when the change was committed.
- Patients: doctor booked, consultation started / completed, test ordered, report delivered,
  prescription issued, surgery recommended, pharmacy bill created / paid. Doctors: new or moved
  booking, test result ready. Admins: doctor / pharmacy sign-ups. Staff: account approved.
- App: bell with unread count on every tab, list that opens the right screen, pop-up on arrival (via
  the existing live polling). Portal: bell in the top bar, drop-down, **Notifications** page, toast.
- In-app only: lock-screen push would need Web Push / FCM, which is future work.

### Step 4 - Doctor queue and diagnostic orders

- The doctor's dashboard shows **My Queue** (the patients who booked them); **Start Consultation** sets
  **In Consultation**.
- On the patient chart (`/patients/<health_id>`) the doctor orders a test (**Place order**, status
  *ordered*) and can recommend a surgery (**Save recommendation**; urgency elective / urgent /
  emergency; *scheduled* when a date is given).
- The patient sees the orders and the approved diagnostic centers under *Care & Orders*.

### Step 5 - Diagnostic upload, anchoring and e-mail

- The assistant opens **Upload Report** (`/records/upload-image/<health_id>`), selects the pending order,
  the record type (lab report, scan or diagnostic image) and the file, keeps *E-mail the report to the
  patient* ticked, and clicks **Upload & Anchor on Blockchain**.
- The file type is checked by magic bytes; `store_record_with_block()` writes the file, inserts the
  record and its block, completes the diagnostic order, and commits **once**.
- The report is then e-mailed: real SMTP (STARTTLS) when configured, otherwise a complete `.eml`
  (with attachment and the blockchain fingerprint in the body and in `X-NHRS-*` headers) is written to
  `uploads/_email_outbox/` (mode `outbox_eml`, the shipped default).

### Step 6 - Chart review and prescription

- The doctor sees a VERIFIED / TAMPERED badge on every record and can **Verify on blockchain**
  (`/records/verify/<id>`; `?format=json` shows the raw result).
- **New Prescription**: diagnosis, clinical notes, follow-up, medicines (name, dosage, frequency,
  duration, instructions) and recommended surgeries; **Sign & Issue Prescription** renders a PDF
  (`build_prescription_pdf()`), anchors it, and saves the medicine and surgery rows (and, when the
  doctor ticks the option to complete the linked appointment, the completed appointment) in the same
  transaction. Alternatively the doctor attaches an own signed PDF (checked for
  the `%PDF-` signature).

### Step 7 - Pharmacy sale and bill (NHRS Pharmacy site)

- The pharmacy site (`/pharmacy/`) is separate from the staff portal. Pharmacy owners register
  themselves; only an owner whose account **and** pharmacy are approved by the administrator can sign
  in (otherwise a specific reason is shown).
- **Model Pharmacy approval.** At sign-up the owner declares the six requirements and uploads four
  documents: (1) air conditioning, (2) cold chain management (2-8 °C refrigerator, temperature log),
  (3) a full-time Grade-A pharmacist (B.Pharm, Pharmacy Council of Bangladesh 'A' register, e.g.
  A-12345; B / C numbers are rejected), (4) a valid DGDA drug licence (expired licences are rejected),
  (5) business & tax documents (trade licence, 12-digit e-TIN, optional BIN) and (6) a signed
  pharmacist contract. The administrator opens each document on the licensing review page
  (`/admin/pharmacies/<id>/compliance`) and ticks each requirement; **Approve stays locked until all six
  are verified**, and the server refuses it too. The check runs on every request
  (`Staff.approval_block_reason`), so un-verifying one requirement or an expiring DGDA licence
  suspends the pharmacy at once.
- Each pharmacy keeps its own catalogue (medicines, surgical items, devices ...) with a price label per
  item, stock, reorder level and a stock-movement log; no pharmacy can see another one's data.
- **Counter** (also built into the pharmacy dashboard as **Serve a patient**, so the whole sale happens
  there): `/pharmacy/counter?q=<NID or Unique ID>` shows each prescription with a live
  **VERIFIED** or **TAMPERED** badge (computed by `verify_record()` on every page load). The pharmacist
  allocates a product from stock to each verified medicine (matching products are suggested), adds
  any other items and completes the sale.
- A tampered prescription cannot be allocated (*"Prescription #n is TAMPERED - its medicines cannot be
  dispensed"*), and checkout re-verifies every prescription. Checkout is one transaction: stock is
  reduced, the medicines are marked dispensed (race-safe), and an itemised bill (paid / unpaid) is
  created, which the patient sees in the app's **Bills** tab.

The patient follows every step in the app: appointment status, ordered tests, reports and
prescriptions (each verifiable), medicines (awaiting pharmacy / dispensed), recommended surgeries
and pharmacy bills. Staff pages and the app update themselves, without a manual refresh.

---

## 9. Automated tests

Run (after `python seed.py`):

```text
python test_tamper_detection.py
```

It exits with code 0 only when every check passes, and it restores every file and block it tampers
with. The suite is organised in 8 groups:

| # | Group | What it proves |
|---|---|---|
| 1 | Genesis block and chain validity | Block #0 exists with the canonical hash; `is_chain_valid()` is true |
| 2 | Unmodified seeded file verifies | `verify_record()` returns valid for the untouched demo prescription |
| 3 | One-byte file flip | Flipping a single byte gives `valid = false`; restoring it gives `valid = true` again |
| 4 | Edited block hash | Editing a block in the database breaks the chain; restoring it makes the chain valid again |
| 5 | Patient JWT isolation | A patient cannot read another patient's records; forged and expired tokens are rejected |
| 6 | Age-based registration | 18+ requires an NID; under 18 receives an auto-generated Unique ID; login works with both |
| 7 | Doctor BMDC self-registration | Invalid BMDC formats rejected; registration with chambers is pending until admin approval; then sign-in works; symptom triage returns the right specialty and the doctor's chamber schedule |
| 8 | Full clinical pipeline | Intake -> doctor booking -> diagnostic order -> anchored upload + e-mail (`.eml` in the outbox) -> prescription with medicines and surgery -> approved pharmacy sees VERIFIED and dispenses; a tampered prescription is refused |

Groups 1 to 5 are the Phase I core; groups 6 to 8 are the Phase II end-to-end tests. The Flutter app
has its own checks: `flutter analyze` and `flutter test` (21 widget and unit tests) in `patient_app/`.

---

## 10. Live demo script

Target length: about 12 minutes. One person drives, the other narrates. Practise twice.

### Before the examiners arrive

```powershell
# project folder, virtual environment active
Copy-Item health_records.db health_records.backup.db      # keep a safe copy
python seed.py                                             # expect [PASS] lines for the chain and record #1
python test_tamper_detection.py                            # expect exit code 0, all groups pass
python staff_web/app.py                                    # terminal 1 -> http://127.0.0.1:5000
uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000   # terminal 2
cd patient_app; flutter run -d chrome                      # terminal 3 (or an emulator / phone)
```

Open these browser tabs in advance: `http://127.0.0.1:5000/login` (normal window),
`http://127.0.0.1:5000/login` (private window, for a second staff role), `http://127.0.0.1:8000/docs`.
Keep a fourth terminal open in the project folder for the tamper commands.

### Part A - Patient side and the integrity check (2 min)

1. App login screen: tap **Demo Quick Fill -> Adult demo** (`NID-0001-DEMO` / `NID-0001-DEMO`), sign in.
2. *Records* tab -> record #1 (prescription by Dr. John Doe) -> **Verify Document Integrity on
   Blockchain**. Examiners see a green **VERIFIED** result with the block index, the stored hash, the
   recomputed file hash and the three checks (file, block, link).
3. Say: "The app re-hashed the PDF on the server and compared it with block #1, then checked block #1's
   own hash and its link to block #0."

### Part B - Doctor self-registration with BMDC and approval (2 min)

1. Login page -> **Doctor Registration (BMDC)**. First type BMDC `12345` to show the format error, then
   `A-55555`; specialty *Dermatologist*, qualification "MBBS, DDV"; tick Sunday, Dhaka Central, 10:00-13:00, room "Skin Clinic";
   **Submit for BMDC Verification**. The confirmation shows `BMDC-A-55555` and "submitted for
   administrator verification".
2. Try to sign in as the new doctor: refused with *"Your doctor account (BMDC verification) is pending
   administrator approval."*
3. Sign in as `admin` / `AdminPass123!` -> **Approvals** -> pending doctor with BMDC number and chamber
   schedule -> **Approve**. The new doctor can now sign in.

### Part C - Triage, intake, orders, upload and e-mail (4 min)

1. App: sign out, **Demo Quick Fill -> Minor demo** (`UID-2026-0001`). Point out the Unique Health ID.
   *Symptoms* tab: type "chest pain and palpitations". Examiners see Pediatrician first (the patient is
   under 18), then Cardiologist, and Dr. John Doe with `BMDC-A-10421` and his chambers (Saturday, Monday,
   Wednesday 16:00-20:00, Room 305; Tuesday at Popular hub). Submit; the appointment is *Awaiting
   Doctor Choice*.
2. Still in the app: tap **Book this doctor** on Dr. John Doe. The status becomes *Doctor Booked* and the
   bell shows a notification.
3. Normal window: `dr_john` / `DoctorPass123!` -> the bell shows "New patient"; Dashboard -> **My Queue**
   shows the minor and the symptoms -> **Start Consultation** -> patient chart -> order test
   "ECG (12-lead)" -> **Place order**.
4. Private window (assistant): open the minor's chart -> **Upload Report** -> select the ECG order, any
   small PDF / JPG / PNG -> keep *E-mail the report* ticked -> **Upload & Anchor on Blockchain**. The
   flash shows the new block index, the SHA-256 and `delivery mode: outbox_eml`.
5. Open `uploads/_email_outbox/` and double-click the newest `.eml`: subject
   `NHRS Diagnostic Report #<id> - ECG (12-lead)`, the attachment and the fingerprint (block index,
   SHA-256, block hash, previous hash).
6. Optional: show that a renamed `.txt` -> `.pdf` is rejected ("Unsupported file ...") because the magic
   bytes are checked.

### Part D - Prescription and pharmacy (2 min)

1. Doctor: chart shows the ECG report as VERIFIED -> **New Prescription** -> diagnosis, one medicine
   (e.g. "Propranolol 10mg, 1 tablet, twice daily, 14 days") and an elective surgery recommendation ->
   tick the option to complete the linked appointment -> **Sign & Issue Prescription**. A new PDF and
   block appear on the chart and the appointment is completed.
2. Private window: open `/pharmacy/login`, sign in as `pharma_rahim` / `PharmaPass123!` (CarePlus
   Pharmacy) -> **Counter** -> search `UID-2026-0001` -> prescription **VERIFIED** -> **Allocate** a
   product from stock -> **Complete sale & send bill** -> the receipt opens, and the bill appears in the
   patient's app under **Bills** within a few seconds.
3. **Counter** -> search `NID-0001-DEMO`: record #1 with Amoxicillin 500mg and Paracetamol 500mg,
   **VERIFIED**. Leave this page open for Part E.

### Part E - The tamper demo (2 min)

1. Fourth terminal (edits the PDF exactly like a forger raising the dose):

   ```text
   python -c "from pathlib import Path; p = Path('uploads/NID-0001-DEMO/sample_prescription.pdf'); data = p.read_bytes(); Path('tamper_backup.pdf').write_bytes(data); p.write_bytes(data.replace(b'Amoxicillin 500mg', b'Amoxicillin 900mg', 1)); print('Prescription PDF edited: 500mg -> 900mg')"
   ```

2. Refresh the counter page (editing a file outside NHRS changes no database row, so this one needs a
   refresh): the prescription is now **TAMPERED** and its medicines show **Blocked** instead of the
   Allocate button. (Even a hand-crafted POST is refused: "Prescription #1 is TAMPERED - its medicines
   cannot be dispensed".)
3. App (adult demo): record #1 -> **Verify** -> red **TAMPERED**; the file check fails, the block and
   link checks still pass. Say: "The ledger is intact, so we know exactly what changed: the file."
4. Admin -> **Blockchain Audit**: banner "Blockchain VALID" (the chain itself is untouched) but record
   #1 is listed under "Needs attention" with its file status.
5. Restore the file:

   ```text
   python -c "from pathlib import Path; Path('uploads/NID-0001-DEMO/sample_prescription.pdf').write_bytes(Path('tamper_backup.pdf').read_bytes()); Path('tamper_backup.pdf').unlink(); print('Prescription PDF restored')"
   ```

   Refresh: VERIFIED again.
6. Now attack the ledger itself, show the result, revert:

   ```text
   python -c "import sqlite3; db = sqlite3.connect('health_records.db'); db.execute('UPDATE blockchain_blocks SET data_hash = upper(data_hash) WHERE [index] = 1'); db.commit(); print('Block #1 data_hash altered')"
   ```

   Blockchain Audit now shows **Blockchain BROKEN** with
   `Block #1: stored block_hash does not match recomputed header hash`; record #1 is TAMPERED.

   ```text
   python -c "import sqlite3; db = sqlite3.connect('health_records.db'); db.execute('UPDATE blockchain_blocks SET data_hash = lower(data_hash) WHERE [index] = 1'); db.commit(); print('Block #1 restored')"
   ```

   Refresh: **Blockchain VALID**.
7. Close with `python test_tamper_detection.py` running green in the terminal (optional, if time
   allows).

### After the demo

The demo writes real rows (new doctor, appointment, report, prescription, dispensing). To return to
the pristine demo state, stop both servers and restore the backup
(`Copy-Item health_records.backup.db health_records.db -Force`), or start from scratch as described in
`README.md` Troubleshooting (deletes all data, then `python seed.py`).

### If something goes wrong

| Problem | Fallback |
|---|---|
| App cannot reach the API | Show the same steps in Swagger UI (`/docs`, **Authorize** with a token from `/api/auth/login`), especially `GET /api/patients/me/records/1/verify` |
| Port 5000 busy | `flask --app staff_web.app run --host 0.0.0.0 --port 5001` |
| Form says the security token expired | Reload the page and submit again (CSRF token renewed) |
| Record shows TAMPERED unexpectedly | `tamper_backup.pdf` still exists: run the restore command |

---

## 11. Likely examiner questions and answers

**Q1. Is this really a blockchain?**
It is a hash-linked chain of blocks with a fixed genesis block, the same data structure at the heart of
every blockchain. It is a single-node, permissioned ledger without distributed consensus; we claim
tamper *evidence*, not decentralisation. Section 5 explains why that is the right trade-off for the
prototype and how it would move to Hyperledger Fabric.

**Q2. What exactly is hashed?**
`data_hash = SHA-256(raw file bytes)`. `block_hash = SHA-256(f"{index}{timestamp.isoformat()}{data_hash}{previous_hash}")`
(`compute_block_hash()`). The file name, description and `record_id` are not part of the header hash.
The record-to-block binding comes from the unique `record_id` column plus re-hashing: verification
looks up the record's block and compares the record's file with that block's `data_hash`, so a block
re-pointed to another record leaves the original record without a block (TAMPERED) and the other
record's file does not match the stolen fingerprint. Adding `record_id` to the header hash is a cheap
hardening for a future version.

**Q3. Why SHA-256?**
It is a standard (FIPS 180-4) collision- and preimage-resistant hash with no practical attacks; a
single changed bit changes about half of the output bits, so a one-byte edit is always detected. It is
fast (milliseconds for a 10 MB file) and available in every language, so third parties can re-check it
(`Get-FileHash`, `sha256sum`).

**Q4. What happens if someone edits a block in the database?**
Its recomputed hash no longer matches `block_hash` (`block_intact = false`); if they also recompute
that hash, the next block's `previous_hash` breaks. `is_chain_valid()` and the Blockchain Audit page
report it; the affected record shows TAMPERED. We demonstrate both.

**Q5. Can an insider rewrite the whole chain?**
With a single node, yes in theory: someone with write access to both the files and the database could
recompute every later block. That is the inherent limit of a single-authority ledger. Mitigations:
the patient's report e-mail contains the original fingerprint, and future work adds multi-node
replication or periodic publication of the chain tip hash outside the system.

**Q6. Why not store the files on the blockchain?**
Blocks would become huge, and medical documents must stay confidential and deletable under data
protection rules. Storing only the hash (off-chain storage, on-chain fingerprint) is the standard
pattern; the hash reveals nothing about the content.

**Q7. How do you prevent two uploads from creating the same block index?**
Appends run under an in-process lock (`CHAIN_LOCK`) and read the tip from the database (`MAX(index)`)
each time; across processes the primary key on `index` rejects a duplicate and the transaction rolls
back. That is why the deployment notes recommend one worker process.

**Q8. What if the server crashes halfway through an upload?**
`store_record_with_block()` writes the file, inserts the record, block and linked rows and commits
once. Any exception rolls the transaction back and deletes the written file, so there is never a
record without a block or a block without a file.

**Q9. How do patients log in, and how is their data isolated?**
`POST /api/auth/login` with NID or Unique ID and password returns an HS256 JWT (24 h). Every protected
endpoint re-loads the patient from the token's `sub` and checks `pid`; every query is filtered by that
patient's id, and another patient's record id returns the same 404 as a non-existent one, so ids cannot
even be probed.

**Q10. What if a JWT is stolen?**
It is valid until it expires (24 h); there is no server-side revocation list yet. Mitigations in a
deployment: HTTPS only, shorter lifetime with refresh tokens, and a token deny-list (Section 12).

**Q11. How are passwords stored?**
PBKDF2-HMAC-SHA256 with 600,000 iterations and a random salt (`pbkdf2:sha256:600000`, Werkzeug). Unknown
users still trigger a dummy hash check so response time does not reveal whether an ID exists.

**Q12. How do you handle children without a National ID?**
`register_patient()` computes the age from the date of birth: under 18 gets an auto-generated
`UID-<year>-<6 digits>` and any NID typed is ignored; 18 or older must give an NID. Both IDs work for
login, clinic lookup and pharmacy lookup.

**Q13. How do you verify that a doctor is real?**
Two layers: the system enforces the BMDC number format and uniqueness, and an administrator manually
checks it against the BMDC register before approving; until then the account cannot sign in and is not
listed. Automatic verification against an official BMDC API is future work, because no public API was
available to us.

**Q14. How does the symptom checker work? Is it AI?**
It is a deterministic, explainable keyword engine (`shared/symptom_triage.py`): each of 9 specialties
has a keyword list; matches are scored, the top 3 are returned with the matched words and a reason;
under-18 patients always get a Pediatrician first, and General Physician is the fallback. It is a
**referral aid, not a diagnosis**. We chose rules over machine learning because there is no labelled
Bangladeshi triage dataset available to us, and explainability matters in a clinical setting.

**Q15. Why two backends, Flask and FastAPI?**
They serve different clients: the staff portal is server-rendered HTML with sessions and CSRF (Flask
fits naturally); the mobile app needs a typed JSON API with token auth and automatic OpenAPI docs
(FastAPI). Both import the same `shared/` core, so there is no duplicated business logic, and `wsgi.py`
can host both under one domain.

**Q16. Why SQLite? Will it scale nationally?**
SQLite makes the prototype zero-install and fully reproducible for examiners. All access goes through
SQLAlchemy, so moving to PostgreSQL is a `DATABASE_URL` change plus a migration; a national deployment
would use PostgreSQL with replication, and the ledger logic does not change.

**Q17. How is an uploaded file validated?**
By content, not name: `detect_mime()` checks the magic bytes (`%PDF-`, `FF D8 FF`, the PNG signature);
anything else is rejected. The size limit is 10 MB; files are stored under `uploads/<HEALTH_ID>/` with a
collision-free name and served with the stored MIME type and `nosniff`.

**Q18. How does the pharmacy know a prescription is genuine?**
Every page load calls `verify_record()` for each prescription and shows VERIFIED or TAMPERED. The
dispense endpoint verifies again on the server before updating, so even a crafted request cannot
dispense from a tampered prescription; a conditional update prevents double dispensing.

**Q19. Is the prescription digitally signed?**
Not with a cryptographic signature (PKI) yet. The prescription is attributed to the authenticated doctor
(`uploaded_by_id`), its PDF is generated server-side, and its hash is sealed in the ledger, which gives
integrity and attribution inside the system. Per-doctor key pairs held in an HSM or smart card are
future work (Section 12). The UI label "signed" refers to the doctor issuing it from an authenticated
session.

**Q20. What happens if a lab report e-mail fails?**
The record and its block are committed first, so the clinical data is never lost. The mail is sent
afterwards; on SMTP failure the message is still saved to the outbox (`smtp_failed`) and the record is
not marked as e-mailed. With no SMTP configured (shipped default) the `.eml` goes to
`uploads/_email_outbox/`.

**Q21. How did you migrate Phase I data?**
`init_db()` runs an idempotent migration in one `BEGIN IMMEDIATE` transaction: it rebuilds `patients`
(to make `national_id` nullable, with a row-count check), adds the new columns and tables, and never
touches `blockchain_blocks`, so every Phase I block hash stays identical. We tested it on a copy of the
Phase I database: all rows and all block hashes unchanged, all documents verified.

**Q22. How is the staff portal protected against CSRF and XSS?**
A per-session CSRF token is required on every POST (constant-time comparison), the session cookie is
HttpOnly and SameSite=Lax with an 8-hour lifetime, Jinja2 autoescapes all output, and security headers
(`X-Frame-Options`, `nosniff`, `Referrer-Policy`) are set on every response.

**Q23. What if a facility is closed or loses its license?**
The administrator revokes the facility on **Approvals**; every staff account linked to it is signed out
at its next request with the reason shown, and its doctors stop being listed.

**Q24. What is the difference between HTTPS and your blockchain?**
HTTPS protects data in transit; the ledger proves data at rest has not changed since it was stored
(Section 6). You need both.

**Q25. How did you test it?**
`test_tamper_detection.py` covers 8 groups from the Genesis block to the full clinical pipeline,
including a live one-byte flip, a block edit, JWT isolation with forged and expired tokens, and
dispensing refusal for a tampered prescription. It restores everything it tampers with. The Flutter
app has `flutter analyze` and 21 widget and unit tests.

**Q26. What did Phase II add over Phase I?**
Age-based identity (NID or Unique ID), BMDC doctor self-registration with chambers and approval, a
facility registry, symptom triage, assistant intake and assignment, the doctor queue with diagnostic
and surgery orders, diagnostic upload with e-mail, structured prescriptions, the approved pharmacy
portal with VERIFIED / TAMPERED dispensing, the approvals and audit pages, and the Phase I migration.

**Q27. Who can see what?**
Patients: only their own data. Assistants: intake, charts, uploads. Doctors: queue, charts, orders,
prescriptions, audit. Pharmacists: the pharmacy dashboard and prescription PDFs only. Admin: everything
plus approvals. Roles are read from the database on every request.

---

## 12. Limitations and future work

| Limitation today | Future work |
|---|---|
| Single-node ledger: an insider controlling files and database could rewrite the chain | Multi-node consensus: replicate the ledger across independent institutions (Hyperledger Fabric with a Raft or BFT ordering service), or at minimum publish the chain tip hash periodically to an external witness |
| JWT and session secrets live in `.env`; no key rotation; no cryptographic prescription signatures | Keys in a hardware security module (HSM) or cloud KMS, key rotation, per-doctor signing keys for prescriptions |
| Files and database are stored unencrypted on disk | Encryption at rest (full-disk or database encryption plus per-file encryption with managed keys) |
| No dedicated audit log of who viewed which record | Append-only access audit log (views, downloads, verifications, approvals), itself anchored on the ledger |
| Proprietary data model | Interoperability with FHIR / HL7 (Patient, Practitioner, Appointment, DiagnosticReport, MedicationRequest resources) |
| NID is checked for format and uniqueness only | Integration with the national NID verification service (Election Commission) for identity proofing |
| BMDC number is checked for format and uniqueness, then manually by the admin | Automated verification against the official BMDC registry when an API is available |
| No login rate limiting or account lockout; JWT cannot be revoked before expiry | Rate limiting, lockout, refresh tokens and a token deny-list; multi-factor authentication for staff |
| Development servers use plain HTTP | Mandatory HTTPS / TLS, HSTS, secure cookies, restricted CORS origins |
| SQLite, single process | PostgreSQL with replication and backups; horizontal scaling with a central append service |
| Keyword-based triage | Clinically validated triage rules, Bangla-language symptom input, possibly ML once a labelled dataset exists |
| No patient consent management | Consent records controlling which facility may see which records |

---

## 13. One-minute summary

"NHRS 2.0 is a national health record prototype with three parts: a Flask portal for doctors,
diagnostic centers, pharmacies and administrators; a FastAPI patient API; and a Flutter patient app.
Adults register with their NID and children get an auto-generated Unique Health ID. Doctors
self-register with their BMDC number and chamber schedule and are approved by an administrator. Patients
describe symptoms and are matched to specialists; an assistant assigns them, the doctor orders tests,
the diagnostic center uploads and e-mails the report, the doctor prescribes, and an approved pharmacy
dispenses. Every document is fingerprinted with SHA-256 and sealed into a hash-linked ledger in the same
transaction that stores it, so any change - even one byte - is detected by the patient, the doctor, the
pharmacist and the auditor, and a tampered prescription cannot be dispensed. We chose a single-node
ledger for a single-authority prototype, and Hyperledger Fabric is our path to a multi-institution
deployment."
