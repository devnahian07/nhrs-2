import asyncio
import mimetypes
import sys
import traceback
from http import HTTPStatus
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import anyio.to_thread


async def _run_sync_inline(func, *args, **_kwargs):
    return func(*args)


anyio.to_thread.run_sync = _run_sync_inline

from fastapi_patient_api.main import app as fastapi_app
from shared.blockchain import ensure_genesis_block
from shared.database import init_db, session_scope
from staff_web.app import app as flask_application

init_db()
with session_scope() as _db:
    ensure_genesis_block(_db)

_API_PREFIXES = ("/api/", "/docs", "/redoc", "/openapi.json", "/health")

PATIENT_WEB_DIR = PROJECT_ROOT / "patient_web"
_WEB_TYPES = {
    ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
    ".wasm": "application/wasm", ".html": "text/html; charset=utf-8", ".css": "text/css",
    ".png": "image/png", ".ico": "image/x-icon", ".svg": "image/svg+xml", ".otf": "font/otf",
    ".ttf": "font/ttf", ".woff": "font/woff", ".woff2": "font/woff2", ".bin": "application/octet-stream",
}
_NO_CACHE_FILES = {"index.html", "flutter_bootstrap.js", "flutter_service_worker.js", "manifest.json", "version.json"}


def _is_patient_web_path(path):
    return path == "/app" or path.startswith("/app/")


def _serve_patient_web(environ, start_response):
    path = environ.get("PATH_INFO", "")
    method = environ.get("REQUEST_METHOD", "GET").upper()
    if path == "/app":
        query = environ.get("QUERY_STRING", "")
        start_response("301 Moved Permanently", [("Location", "/app/" + ("?" + query if query else ""))])
        return [b""]
    if method not in ("GET", "HEAD"):
        start_response("405 Method Not Allowed", [("Allow", "GET, HEAD"), ("Content-Type", "text/plain")])
        return [b"Method Not Allowed"]

    root = PATIENT_WEB_DIR.resolve()
    index = root / "index.html"
    if not index.is_file():
        body = (b"The patient web app has not been built yet. On your PC run build_patient_web.ps1, "
                b"upload the patient_web folder, then reload the web app.")
        start_response("503 Service Unavailable", [("Content-Type", "text/plain; charset=utf-8"),
                                                   ("Content-Length", str(len(body)))])
        return [body]

    relative = path[len("/app/"):]
    target = (root / relative).resolve() if relative else index
    if root not in target.parents and target != root:
        target = index
    if not target.is_file():
        target = index if "." not in relative.rsplit("/", 1)[-1] else None
    if target is None:
        body = b"Not Found"
        start_response("404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", str(len(body)))])
        return [body]

    data = target.read_bytes()
    ctype = _WEB_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    cache = "no-cache" if target.name in _NO_CACHE_FILES else "public, max-age=3600"
    headers = [("Content-Type", ctype), ("Content-Length", str(len(data))), ("Cache-Control", cache),
               ("X-Content-Type-Options", "nosniff")]
    start_response("200 OK", headers)
    return [b"" if method == "HEAD" else data]


def _asgi_scope(environ):
    headers = [
        (key[5:].replace("_", "-").lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in environ.items()
        if key.startswith("HTTP_")
    ]
    if environ.get("CONTENT_TYPE"):
        headers.append((b"content-type", environ["CONTENT_TYPE"].encode("latin-1")))
    if environ.get("CONTENT_LENGTH"):
        headers.append((b"content-length", environ["CONTENT_LENGTH"].encode("latin-1")))
    raw_path = environ.get("PATH_INFO", "").encode("latin-1")
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": environ.get("SERVER_PROTOCOL", "HTTP/1.1").split("/")[-1],
        "method": environ["REQUEST_METHOD"].upper(),
        "scheme": environ.get("wsgi.url_scheme", "http"),
        "path": raw_path.decode("utf-8", "replace"),
        "raw_path": raw_path,
        "query_string": environ.get("QUERY_STRING", "").encode("latin-1"),
        "root_path": environ.get("SCRIPT_NAME", ""),
        "headers": headers,
        "client": (environ.get("REMOTE_ADDR", ""), int(environ.get("REMOTE_PORT") or 0)),
        "server": (environ.get("SERVER_NAME", ""), int(environ.get("SERVER_PORT") or 0)),
    }


def _call_api(environ):
    length = int(environ.get("CONTENT_LENGTH") or 0)
    body = environ["wsgi.input"].read(length) if length > 0 else b""
    response = {"status": 500, "headers": [], "body": []}
    body_sent = False

    async def receive():
        nonlocal body_sent
        if not body_sent:
            body_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.Event().wait()

    async def send(message):
        if message["type"] == "http.response.start":
            response["status"] = message["status"]
            response["headers"] = message.get("headers", [])
        elif message["type"] == "http.response.body":
            response["body"].append(message.get("body", b""))

    asyncio.run(fastapi_app(_asgi_scope(environ), receive, send))
    return response


def application(environ, start_response):
    if _is_patient_web_path(environ.get("PATH_INFO", "")):
        return _serve_patient_web(environ, start_response)
    if not environ.get("PATH_INFO", "").startswith(_API_PREFIXES):
        return flask_application(environ, start_response)

    try:
        response = _call_api(environ)
    except Exception:
        traceback.print_exc()
        start_response("500 Internal Server Error", [("Content-Type", "text/plain")])
        return [b"Internal Server Error"]

    status = response["status"]
    try:
        reason = HTTPStatus(status).phrase
    except ValueError:
        reason = ""
    headers = [(k.decode("latin-1"), v.decode("latin-1")) for k, v in response["headers"]]
    start_response(f"{status} {reason}".strip(), headers)
    return [b"".join(response["body"])]
