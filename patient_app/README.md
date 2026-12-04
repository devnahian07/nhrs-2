# NHRS 2.0 Patient App (Flutter)

Patient app of the National Digital Health Record System: view blockchain-anchored medical
records, verify each document against the SHA-256 hash chain, describe symptoms to get matching
specialists with BMDC numbers and chamber schedules, and track diagnostic orders, medicines and
surgeries.

## Run

1. Start the patient API from the project root (port 8000):
   `python -m uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000`
2. In this folder:
   ```
   flutter pub get
   flutter run
   ```

The API address is chosen automatically:

| Target | Default base URL |
| --- | --- |
| Android emulator | `http://10.0.2.2:8000` |
| iOS simulator, web, Windows desktop | `http://127.0.0.1:8000` |

A physical phone must use the computer's LAN IP (same Wi-Fi network):

```
flutter run --dart-define=NHRS_API_BASE_URL=http://192.168.0.105:8000
```

## Demo accounts (created by `python seed.py`)

| Patient | Login ID | Password |
| --- | --- | --- |
| Adult (NID) | `NID-0001-DEMO` | `NID-0001-DEMO` |
| Minor (Unique ID) | `UID-2026-0001` | `UID-2026-0001` |

The login screen has quick-fill buttons for both.

## Checks

```
flutter analyze
flutter test
flutter build web --release
```
