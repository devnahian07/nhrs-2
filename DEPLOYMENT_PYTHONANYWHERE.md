# Deploying NHRS 2.0 on PythonAnywhere (replacing your v1)

This guide replaces your existing PythonAnywhere v1 (web + API) with this version and points the
Flutter patient app at it. Replace `yourusername` everywhere with your real PythonAnywhere username.

---

## 0. The key idea: ONE web app serves BOTH

PythonAnywhere web apps are **WSGI only**. FastAPI is **ASGI**, so you cannot run `uvicorn` as a
separate always-on API there (the free tier has no always-on server at all). This project is built
for exactly that limitation: [`wsgi.py`](wsgi.py) is a single WSGI app that routes

```
/api/...  /docs  /redoc  /openapi.json  /health   ->  FastAPI patient API
everything else (/login, /dashboard, /static, ...) ->  Flask staff portal
```

So you deploy **one** web app at `https://yourusername.pythonanywhere.com`, and it answers both the
browser portal and the app's REST calls. Your Flutter app's base URL is just that domain — the app
appends `/api/...` itself. No second web app, no port number, and you get HTTPS for free.

---

## 1. Back up the old version first (PythonAnywhere Bash console)

Open a **Bash console** on PythonAnywhere (Consoles tab → Bash) and back up the old code and — most
importantly — its database and uploads, in case you want to keep real data:

```bash
cd ~
# adjust 'oldprojectfolder' to whatever your v1 directory is called
cp -r oldprojectfolder oldprojectfolder_backup_$(date +%F)
# keep a copy of the live data in your home dir
cp oldprojectfolder/health_records.db ~/health_records_backup_$(date +%F).db 2>/dev/null || echo "no old db"
cp -r oldprojectfolder/uploads ~/uploads_backup_$(date +%F) 2>/dev/null || echo "no old uploads"
```

---

## 2. Put the new code on PythonAnywhere

Pick **one** of these.

### Option A — Git (best; makes future updates one command)

Locally (your PC), if this folder is not a git repo yet:

```powershell
cd "C:\Users\devna\OneDrive\Documents\National Health Record System 2.0"
git init
git add .
git commit -m "NHRS 2.0"
```

> ⚠️ `.env` is **not** in `.gitignore`, so it would be committed. It only holds demo secrets right
> now (you will replace them in step 4), but **keep the GitHub repo private**, or run
> `git rm --cached .env` and add `.env` to `.gitignore` before pushing. `health_records.db` and
> `uploads/` are already ignored, so your data never goes to GitHub.

Create an empty repo on GitHub, then:

```powershell
git remote add origin https://github.com/yourname/nhrs-2.git
git branch -M main
git push -u origin main
```

On PythonAnywhere (Bash console):

```bash
cd ~
git clone https://github.com/yourname/nhrs-2.git nhrs
```

### Option B — Zip upload (no git)

1. On your PC, zip the project folder (exclude `patient_app/build`, `.dart_tool`, `.venv`, and the
   `health_records.db` if you want a clean start).
2. PythonAnywhere → **Files** → upload the zip into your home directory.
3. In a Bash console: `cd ~ && unzip yourzip.zip -d nhrs`

Either way you now have the code at **`~/nhrs`** (that is your *project root* — the folder that
contains `wsgi.py`, `staff_web/`, `fastapi_patient_api/`, `shared/`, `seed.py`). Use your real path
below.

---

## 3. Virtualenv + dependencies

In a Bash console, create a virtualenv on a Python version PythonAnywhere offers (check with
`ls /usr/bin/python3.*`; use 3.11 or newer):

```bash
mkvirtualenv --python=/usr/bin/python3.11 nhrs-venv
# (next time, just: workon nhrs-venv)
pip install -r ~/nhrs/requirements.txt
```

If you hit the free-tier disk quota, install the slim runtime set instead (PythonAnywhere never
uses `uvicorn`, `requests` or `httpx` here):

```bash
pip install --no-cache-dir fastapi flask sqlalchemy pydantic pyjwt werkzeug python-multipart python-dotenv
```

Note the virtualenv path it prints (usually `/home/yourusername/.virtualenvs/nhrs-venv`) — you need
it in step 5.

---

## 4. Production secrets (`.env`)

The committed `.env` secrets are public demo values. **You must change the two keys**, or anyone can
forge staff sessions and patient JWTs. Generate fresh ones:

```bash
python -c "import secrets; print('SECRET_KEY=\"'+secrets.token_hex(32)+'\"'); print('FLASK_SECRET_KEY=\"'+secrets.token_hex(32)+'\"')"
```

Edit `~/nhrs/.env` (Files tab or `nano ~/nhrs/.env`) and set at least:

```
SECRET_KEY="<the first generated value>"
FLASK_SECRET_KEY="<the second generated value>"
FLASK_DEBUG=0
EMAIL_DRY_RUN=true
```

Leave `DATABASE_URL="sqlite:///health_records.db"` and `UPLOAD_DIR="uploads"` as they are (both are
resolved relative to the project root, i.e. inside `~/nhrs`).

> E-mail: on the **free** tier outbound SMTP is blocked, so keep `EMAIL_DRY_RUN=true`. Diagnostic
> report e-mails are then written as `.eml` files to `uploads/_email_outbox/` instead of being sent
> — which is exactly what the demo and tests expect. On a paid tier you can set the real `SMTP_*`
> values and `EMAIL_DRY_RUN=false`.

---

## 5. Configure the Web tab

PythonAnywhere → **Web** tab.

- If your v1 is a web app here already, **reuse it** (just repoint it below) and skip creating a new
  one. Otherwise **Add a new web app** → **Manual configuration** → the Python version that matches
  your virtualenv.
- Set these fields:
  - **Source code:** `/home/yourusername/nhrs`
  - **Working directory:** `/home/yourusername/nhrs`
  - **Virtualenv:** `/home/yourusername/.virtualenvs/nhrs-venv`
- **WSGI configuration file** (click the link near the top, e.g.
  `/var/www/yourusername_pythonanywhere_com_wsgi.py`): delete everything in it and put exactly:

  ```python
  import sys

  project_home = "/home/yourusername/nhrs"
  if project_home not in sys.path:
      sys.path.insert(0, project_home)

  from wsgi import application  # NHRS dual dispatcher (Flask portal + FastAPI API)
  ```

  (`wsgi.py` itself runs `init_db()` and creates the ledger genesis block on import, so there is
  nothing else to wire up.)

- **Static files** (optional but makes the portal snappier — PythonAnywhere serves the CSS directly):
  - URL: `/static/`  →  Directory: `/home/yourusername/nhrs/staff_web/static`

---

## 6. Database: keep old data OR start fresh

The schema migration in [`shared/database.py`](shared/database.py) is **idempotent** and safely
upgrades a Phase‑I database (tested: all rows and ledger blocks preserved).

- **Keep your real v1 data:** copy the old DB and uploads into the new project root *before* the
  first load; the migration upgrades the schema automatically on first import:

  ```bash
  cp ~/health_records_backup_*.db ~/nhrs/health_records.db
  cp -r ~/uploads_backup_*/.  ~/nhrs/uploads/   2>/dev/null || true
  ```

- **Start clean with the demo accounts instead:**

  ```bash
  workon nhrs-venv
  cd ~/nhrs
  python seed.py        # creates centers, staff, demo patients, genesis + sample record
  ```

Either way, you can confirm integrity any time with `python test_tamper_detection.py` from `~/nhrs`.

---

## 7. Reload and smoke-test

Click the big green **Reload** button on the Web tab. Then check (in a browser):

- `https://yourusername.pythonanywhere.com/login` → staff portal login page
- `https://yourusername.pythonanywhere.com/health` → `{"status":"ok", ...}`
- `https://yourusername.pythonanywhere.com/docs` → FastAPI Swagger UI
- `https://yourusername.pythonanywhere.com/api/centers` → JSON list of approved centers
- `https://yourusername.pythonanywhere.com/pharmacy/login` → NHRS Pharmacy site (pharmacy owners
  sign in here, e.g. `pharma_rahim`; new pharmacies use **Register your Pharmacy** and appear on the
  admin's **Approvals** page)

Pages update themselves (no manual refresh): open the dashboard in two browsers, assign a patient in
one and watch the doctor's queue change in the other within a few seconds.

If something 500s, open the **Error log** link on the Web tab — it shows the Python traceback.

---

## 8. Point the Flutter app at PythonAnywhere

The app's **default server is already `https://nhrs.pythonanywhere.com`** (baked into
`patient_app/lib/services/api_service.dart`), so a plain release build needs no flags:

```powershell
cd "C:\Users\devna\OneDrive\Documents\National Health Record System 2.0\patient_app"
flutter build apk --release
# output: build\app\outputs\flutter-apk\app-release.apk
```

That APK installs on any phone and works over mobile data, not just your Wi‑Fi, because
PythonAnywhere is public HTTPS.

To point a build at a **different** server (another account, or a LAN IP), pass the full URL **with
the scheme** — without `https://`/`http://` the app assumes `http://`, and PythonAnywhere's HTTPS
redirect would drop your login POST:

```powershell
flutter run --dart-define=NHRS_API_BASE_URL=https://otheruser.pythonanywhere.com
```

To run against a **local** dev server instead (Android emulator → `10.0.2.2:8000`, otherwise
`127.0.0.1:8000`):

```powershell
flutter run --dart-define=NHRS_USE_LOCAL=true
```

Optional web build (uses the default server):

```powershell
flutter build web --release
```

Log in with a demo patient (`NID-0001-DEMO` / `NID-0001-DEMO`) to confirm the app reaches the API.
Since the server is HTTPS you can also set `android:usesCleartextTraffic="false"` in
`android/app/src/main/AndroidManifest.xml` for release hardening (optional; leaving it `true` is
harmless and keeps local `http` testing working).

---

## 8b. iPhone users: the web app at `/app/` (no Mac, no App Store)

The same server also hosts the patient app as a web app at **`https://nhrs.pythonanywhere.com/app/`**.
On an iPhone it installs to the home screen with the NHRS icon and opens full-screen like a normal
app. It talks to the API on the same site, so nothing else needs configuring.

**1. Build it on your PC** (whenever the Flutter app changes):

```powershell
cd "C:\Users\devna\OneDrive\Documents\National Health Record System 2.0"
.\build_patient_web.ps1
```

This runs `flutter build web --release --base-href /app/` and puts the result (~5 MB) in the
`patient_web\` folder. (If PowerShell blocks the script, run
`powershell -ExecutionPolicy Bypass -File .\build_patient_web.ps1`.)

**2. Put `patient_web` on PythonAnywhere** at `~/nhrs/patient_web`:
- Git: `git add patient_web && git commit -m "Patient web app" && git push`, then `git pull` in `~/nhrs`.
- Zip: zip the `patient_web` folder, upload it in the **Files** tab, then
  `cd ~/nhrs && rm -rf patient_web && unzip ~/patient_web.zip`.

**3. Reload** the web app on the Web tab, then open `https://nhrs.pythonanywhere.com/app/` in a
browser — you should see the NHRS logo loading screen, then the login screen.
(Do **not** add a static-files mapping for `/app/`; `wsgi.py` serves it with the right caching.)

**4. On the iPhone:**
1. Open **Safari** (it must be Safari, not Chrome) and go to `https://nhrs.pythonanywhere.com/app/`.
2. Tap the **Share** button (square with an arrow) → **Add to Home Screen** → **Add**.
3. Open **NHRS Patient** from the home screen and log in (e.g. `NID-0001-DEMO` / `NID-0001-DEMO`).

Notes:
- The first open needs internet to download the app engine (from Google's CDN); later opens are faster.
- The home-screen app keeps its own login, separate from Safari.
- After you rebuild and upload a new version, users just close and reopen the app to get it.
- This works on Android too (Chrome → ⋮ → **Add to Home screen**), but Android users should prefer the APK.

---

## 9. Updating later

With the Git option, every future update is:

```bash
workon nhrs-venv
cd ~/nhrs
git pull
pip install -r requirements.txt   # only if dependencies changed
```

then **Reload** on the Web tab. (With the zip option, re-upload and unzip over `~/nhrs`, then
Reload.) The database and uploads are untouched by a code update, and any new schema is migrated on
reload.

If the Flutter app changed, also rebuild and upload `patient_web` (step 8b). After the pharmacy-shop
and Model Pharmacy licensing updates run `python seed.py` once more: it only adds what is missing (the
demo catalogue of CarePlus Pharmacy and its six verified licensing requirements with sample documents)
and never changes existing data or passwords. **Without this step `pharma_rahim` cannot sign in**,
because a pharmacy now needs verified licensing; other existing pharmacies must be reviewed by the
administrator (Approvals -> Licensing).

After the notifications update the `notifications` table is created automatically on reload; running
`python seed.py` again is optional and only adds a few demo notifications. Rebuild and upload
`patient_web` (step 8b) so the iPhone web app gets the notification bell and the doctor choice.

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `ImportError: No module named 'wsgi'` | The `project_home` path in the WSGI file is wrong, or the file wasn't saved. It must be the folder that contains `wsgi.py`. |
| 500 on every page | Open the Web tab **Error log**. Usually a missing dependency (activate the venv and `pip install -r requirements.txt`) or a wrong virtualenv path. |
| `ModuleNotFoundError: fastapi` / `flask` | The web app's **Virtualenv** field is empty or wrong — set it to `/home/yourusername/.virtualenvs/nhrs-venv`. |
| App shows "Cannot reach the NHRS server" | Use the full `https://yourusername.pythonanywhere.com` in `--dart-define` (with scheme, no port). Open `/health` in a browser to confirm the server is up. |
| App login POST fails but GETs work | You used `http://` (or no scheme). PythonAnywhere redirects to HTTPS and the redirect drops the POST body — use `https://`. |
| Disk quota exceeded on `pip install` | Use the slim install in step 3 (`--no-cache-dir`, without `uvicorn`/`requests`/`httpx`). |
| Diagnostic e-mails not arriving | Expected on the free tier — they are saved to `uploads/_email_outbox/*.eml`. Open those files to see them, or upgrade and set real `SMTP_*`. |
| `/app/` says "The patient web app has not been built yet" | The `patient_web` folder is missing from `~/nhrs`. Run `build_patient_web.ps1` on your PC, upload the folder (step 8b), Reload. |
| `/app/` stays on the loading screen | The phone needs internet access to Google's CDN (`gstatic.com`) on first load. Also check the browser console / Error log. |
| iPhone home-screen icon is a screenshot instead of the logo | You added it from Chrome; delete it and add it again from **Safari**. |
| Uploaded files vanish after redeploy | Keep `uploads/` out of git (it already is) and never delete the folder; back it up before big changes. |
