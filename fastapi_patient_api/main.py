"""NHRS Patient API - FastAPI REST service for the patient mobile app (port 8000).

Run from the project root with either:
    python fastapi_patient_api/main.py
    uvicorn fastapi_patient_api.main:app --host 0.0.0.0 --port 8000

Interactive documentation: http://127.0.0.1:8000/docs (Swagger UI) and /redoc.

The API shares the SQLite database, the document repository (uploads/<HEALTH_ID>/) and the
blockchain ledger with the Flask staff portal through the ``shared`` package. wsgi.py can also
mount this ``app`` next to the Flask portal under one domain.
"""

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from starlette.datastructures import MutableHeaders  # noqa: E402
from starlette.types import ASGIApp, Message, Receive, Scope, Send  # noqa: E402

from fastapi_patient_api.routers import auth, patients  # noqa: E402
from shared.blockchain import ensure_genesis_block  # noqa: E402
from shared.database import init_db, session_scope, utcnow  # noqa: E402

logger = logging.getLogger("nhrs.api")

API_TITLE = "NHRS Patient API"
API_VERSION = "2.0.0"
API_SUMMARY = "National Digital Health Record System - patient REST API secured with blockchain-based tamper detection."
API_DESCRIPTION = """
Patient-facing REST API of the **National Digital Health Record System (NHRS)** - DIU FYDP Phase I + II.

**Authentication**
* `POST /api/auth/register` - self-registration. Patients aged 18 or older register with their National ID;
  patients under 18 automatically receive a Unique Health ID (`UID-<year>-<6 digits>`).
* `POST /api/auth/login` - sign in with a National ID **or** a Unique ID plus password.
* Both return an HS256 JWT. Send it as `Authorization: Bearer <token>` on every protected endpoint
  (use the **Authorize** button above). `GET /api/files/{record_id}` also accepts `?token=<JWT>` for inline
  image and PDF viewers.

**Data isolation** - every protected endpoint re-loads the signed-in patient from the database and filters
every query by that patient's id; another patient's record id returns the same 404 as a missing one.

**Tamper detection** - every prescription, lab report, scan and diagnostic image is fingerprinted with
SHA-256 and anchored in a hash-linked blockchain block written in the same database transaction.
`GET /api/patients/me/records/{record_id}/verify` re-hashes the stored file and block header on demand.

**Clinical workflow** - submit symptoms (`POST /api/patients/me/symptoms`) to receive suggested specialties and
approved doctors with their BMDC registration number and daily chamber schedule, then follow appointments,
diagnostic orders, prescribed medicines and recommended surgeries. The approved facility and doctor directory
(`GET /api/centers`, `GET /api/doctors`) is public.
"""

OPENAPI_TAGS = [
    {"name": "Authentication", "description": "Patient registration and sign-in (National ID or Unique ID)."},
    {
        "name": "Patient Records",
        "description": (
            "Records, blockchain verification, document files, symptom triage, appointments, diagnostic orders, "
            "medicines, surgeries and the public facility / doctor directory."
        ),
    },
    {"name": "Status", "description": "Service information and health check."},
]

# Responses of these routes carry patient data or credentials and must never be cached.
NO_STORE_PATH_PREFIXES = ("/api/auth", "/api/patients", "/api/files")
NO_STORE_VALUE = "private, no-store"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Create / migrate the schema, the upload folders and the genesis block before serving."""
    for action in init_db():
        logger.info("Schema migration applied: %s", action)
    with session_scope() as db:
        genesis = ensure_genesis_block(db)
        logger.info("Blockchain genesis block #%s ready (%s)", genesis.index, genesis.block_hash)
    yield


class PatientDataNoStoreMiddleware:
    """Pure ASGI middleware adding 'Cache-Control: private, no-store' to patient data responses.

    Responses that already set Cache-Control (e.g. document downloads) are left untouched. Being a
    plain ASGI wrapper it needs no background task or thread, so it also works under wsgi.py.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @staticmethod
    def _route_path(scope: Scope) -> str:
        path = scope.get("path", "") or ""
        root_path = scope.get("root_path", "") or ""
        if root_path and path.startswith(root_path):
            path = path[len(root_path):]
        return path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self._route_path(scope).startswith(NO_STORE_PATH_PREFIXES):
            await self.app(scope, receive, send)
            return

        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                headers = MutableHeaders(scope=message)
                if "cache-control" not in headers:
                    headers["Cache-Control"] = NO_STORE_VALUE
            await send(message)

        await self.app(scope, receive, send_no_store)


app = FastAPI(
    title=API_TITLE,
    version=API_VERSION,
    summary=API_SUMMARY,
    description=API_DESCRIPTION,
    openapi_tags=OPENAPI_TAGS,
    swagger_ui_parameters={"persistAuthorization": True},
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(PatientDataNoStoreMiddleware)

app.include_router(auth.router)
app.include_router(patients.router)


# --------------------------------------------------------------------------- status endpoints

OPENAPI_OPERATION_KEYS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


def _operation_authentication(operation: Dict[str, Any]) -> str:
    """How an OpenAPI operation authenticates: Bearer header, header or ?token=, or public."""
    if not operation.get("security"):
        return "Public"
    accepts_query_token = any(
        parameter.get("name") == "token" and parameter.get("in") == "query"
        for parameter in operation.get("parameters", [])
    )
    if accepts_query_token:
        return "Bearer token (Authorization header or ?token= query parameter)"
    return "Bearer token (Authorization header)"


def _endpoint_catalogue() -> List[Dict[str, str]]:
    """Every /api/ operation, read from the generated (cached) OpenAPI schema so it never drifts."""
    endpoints: List[Dict[str, str]] = []
    for path, path_item in app.openapi().get("paths", {}).items():
        if not path.startswith("/api/"):
            continue
        for method in OPENAPI_OPERATION_KEYS:
            operation = path_item.get(method)
            if operation is None:
                continue
            endpoints.append(
                {
                    "method": method.upper(),
                    "path": path,
                    "summary": operation.get("summary", ""),
                    "authentication": _operation_authentication(operation),
                }
            )
    return endpoints


@app.get("/", tags=["Status"], summary="Service information and endpoint catalogue")
def root() -> Dict[str, Any]:
    return {
        "service": API_TITLE,
        "version": API_VERSION,
        "status": "running",
        "description": API_SUMMARY,
        "docs": "/docs",
        "redoc": "/redoc",
        "openapi": "/openapi.json",
        "health": "/health",
        "authentication": (
            "POST /api/auth/login (or /api/auth/register) returns a JWT; "
            "send it as 'Authorization: Bearer <token>'."
        ),
        "endpoints": _endpoint_catalogue(),
    }


@app.get("/health", tags=["Status"], summary="Health check")
def health() -> Dict[str, str]:
    return {"status": "ok", "timestamp": utcnow().isoformat()}


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print(f"{API_TITLE} v{API_VERSION} - listening on port 8000 (docs: http://127.0.0.1:8000/docs)")
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
