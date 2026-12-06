"""NHRS 2.0 - Staff, Diagnostic Center, Pharmacy & Admin Web Portal (Flask, port 5000).

Run from the project root with any of:

    python staff_web/app.py
    python -m staff_web.app
    waitress-serve --port=8080 wsgi:application      (wsgi.py also mounts the FastAPI patient API)

Security model
--------------
* Session authentication. Session keys: staff_id, username, full_name, role, _csrf_token.
  The session is rotated on sign-in (only the CSRF token survives).
* CSRF: every POST - including the public doctor-registration form and logout - must carry a
  ``csrf_token`` form field equal to session['_csrf_token'] (constant-time comparison). Anything
  else is rejected by a before_request hook with a flash message and a 302 back to the form.
* RBAC: ``@login_required`` reloads the Staff row from the database on every request (g.staff)
  and signs the user out as soon as the account or its facility is no longer approved
  (Staff.approval_block_reason). ``@role_required(*roles)`` checks g.staff.role from the
  database, never the session. Always stack ``@login_required`` above ``@role_required``.
* Documents: the file type comes from magic bytes (shared.database.detect_mime), never from the
  client. Files live in uploads/<HEALTH_ID>/ and are anchored on the SHA-256 hash-linked ledger in
  the same database transaction as their MedicalRecord (shared.blockchain.store_record_with_block).
* Jinja autoescaping stays on; user data is never marked |safe.

TEMPLATE CONTRACT
-----------------
This module is the single source of truth for the Jinja templates in staff_web/templates/.
Every view docstring names the template it renders and lists every context variable it passes
(name, type, meaning) plus the form fields its POST handler reads.

URL parameters for url_for():
    patient pages ............ health_id      url_for('patient_detail', health_id=patient.health_id)
    record pages ............. record_id      url_for('record_file', record_id=r.id, download=1)
    appointment actions ...... appointment_id url_for('assign_appointment', appointment_id=a.id)
    pharmacy shop ............ product_id / bill_id   url_for('pharmacy_product', product_id=p.id)
                               (the pharmacy site lives in staff_web/pharmacy.py)
    approvals ................ target_type ('center' | 'staff'), target_id

Available in EVERY template (see inject_globals()):
    csrf_token()                    callable -> str; every POST form needs
                                    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    current_staff                   Staff | None    signed-in, approved staff member
    current_role                    str | None      'admin' | 'doctor' | 'assistant' | 'pharmacist'
    current_user_name               str | None      current_staff.full_name
    current_center                  MedicalCenter | None   current_staff.center
    app_name                        'NHRS'
    app_full_name                   'National Digital Health Record System'
    now_year                        int
    max_upload_mb                   int (10)
    record_type_labels              dict record_type -> label ('lab_report' -> 'Lab Report')
    record_type_icons               dict record_type -> Font Awesome class ('fa-x-ray', ...)
    role_labels                     dict role -> label ('assistant' -> 'Medical Assistant')
    role_icons                      dict role -> Font Awesome class
    center_type_labels              dict center_type -> label ('diagnostic_center' -> 'Diagnostic Center')
    appointment_status_labels       dict status -> label ('in_consultation' -> 'In Consultation')
    diagnostic_order_status_labels  dict 'ordered' / 'completed' -> label
    surgery_urgency_labels          dict 'elective' / 'urgent' / 'emergency' -> label
    surgery_status_labels           dict 'recommended' / 'scheduled' / 'completed' -> label
    weekdays                        tuple ('Saturday', ..., 'Friday')  (Bangladesh week order)
    specialties                     tuple of the 9 triage specialties (shared.symptom_triage)
    genders                         tuple ('Male', 'Female', 'Other')
    status_badge_class(status)      -> CSS badge class for any appointment / diagnostic-order /
                                       surgery status ('badge-pending', 'badge-assigned',
                                       'badge-consultation', 'badge-completed', 'badge-ordered',
                                       'badge-recommended', 'badge-scheduled')
    urgency_badge_class(urgency)    -> 'badge-elective' | 'badge-urgent' | 'badge-emergency'
    role_badge_class(role)          -> 'role-admin' | 'role-doctor' | 'role-assistant' | 'role-pharmacist'
    doctor_label(doctor)            -> 'Dr. X - Cardiologist @ Dhaka Central ...' (select option text)

Template filters:
    {{ value|dt }}            datetime or ISO string -> '03 Dec 2026, 14:05 UTC'   (None -> '-')
    {{ value|dt('%d %b %Y, %H:%M:%S') }}   custom strftime ('UTC' appended when it shows a time)
    {{ value|date_only }}     datetime, date or 'YYYY-MM-DD' -> '03 Dec 2026'      (None -> '-')
    {{ value|short_hash }}    hash -> first 16 chars + '...' + last 6              (None -> '-')

Behaviour helpers shipped in base.html (usable by every template, no extra JS needed):
    <form data-confirm="Really revoke?">      asks for confirmation before submitting
    <button data-confirm="...">               same, for a single submit button
    <form data-submit-once>                   disables its submit buttons after the first submit
    <button data-copy="{{ hash }}">           copies the text to the clipboard
    <section data-live-region="name">         LIVE UPDATES: static/js/nhrs.js polls /live/version and,
                                            when data changed anywhere, re-fetches the page and swaps
                                            the inner HTML of every region with the same name (skipping
                                            a region while the user is typing in it).
    <form data-live-form>                     submits with fetch() (no page reload); regions and flash
                                            messages are updated in place from the response.
    data-bs-toggle="tooltip" + title          Bootstrap tooltips are initialised automatically
    Chamber editor rows: <tr class="chamber-row"> containing
        <input type="checkbox" data-chamber-toggle name="chamber_<Day>_available" value="1">
        and inputs/selects marked data-chamber-field -> the row gets .is-off and its fields are
        disabled while the day is unticked.
Styling: staff_web/static/css/style.css starts with a COMPONENT INDEX of every CSS class.
"""

import hmac
import io
import json
import os
import re
import secrets
import sys
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from itertools import zip_longest
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from flask import (  # noqa: E402
    Flask,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    render_template_string,
    request,
    send_file,
    session,
    url_for,
)
from sqlalchemy import func, or_, select  # noqa: E402
from sqlalchemy.exc import IntegrityError, SQLAlchemyError  # noqa: E402
from sqlalchemy.orm import joinedload, selectinload  # noqa: E402
from werkzeug.exceptions import RequestEntityTooLarge  # noqa: E402

from shared.auth_utils import (  # noqa: E402
    ADULT_AGE,
    EMAIL_PATTERN,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    PHONE_PATTERN,
    USERNAME_PATTERN,
    PatientRegistrationError,
    bmdc_number_taken,
    hash_password,
    lookup_patient_by_health_id,
    normalize_bmdc_number,
    verify_password,
)
from shared.auth_utils import register_patient as create_patient_account  # noqa: E402
from shared.blockchain import (  # noqa: E402
    block_link_report,
    chain_summary,
    ensure_genesis_block,
    store_record_with_block,
    verify_record,
)
from shared.database import (  # noqa: E402
    MAX_CONTENT_LENGTH,
    SessionLocal,
    detect_mime,
    init_db,
    live_version,
    patient_upload_dir,
    resolve_storage_path,
    session_scope,
    unique_filename,
    utcnow,
)
from shared import notifications  # noqa: E402
from shared.email_utils import send_diagnostic_report_email, smtp_enabled  # noqa: E402
from shared.models import (  # noqa: E402
    APPOINTMENT_STATUS_LABELS,
    APPOINTMENT_STATUSES,
    CENTER_TYPE_LABELS,
    CENTER_TYPES,
    DIAGNOSTIC_ORDER_STATUS_LABELS,
    DIAGNOSTIC_RECORD_TYPES,
    BILL_STATUS_LABELS,
    GENDERS,
    PAYMENT_METHOD_LABELS,
    PRODUCT_CATEGORY_ICONS,
    PRODUCT_CATEGORY_LABELS,
    RECORD_TYPE_LABELS,
    ROLE_LABELS,
    ROLES,
    SURGERY_STATUS_LABELS,
    SURGERY_URGENCIES,
    SURGERY_URGENCY_LABELS,
    WEEKDAYS,
    Appointment,
    DiagnosticOrder,
    DoctorChamber,
    MedicalCenter,
    MedicalRecord,
    NOTIFICATION_LIST_LIMIT,
    Notification,
    Patient,
    PharmacyBill,
    PrescriptionItem,
    Staff,
    SurgeryOrder,
    calculate_age,
    format_taka,
)
from shared.pdf_generator import (  # noqa: E402
    build_prescription_pdf,
    format_medication_lines,
    format_surgery_lines,
)
from shared.symptom_triage import (  # noqa: E402
    SPECIALTIES,
    analyze_symptoms,
    EMERGENCY_NUMBER,
    detect_red_flags,
    doctor_visit_center,
    is_doctor_listable,
)

# --------------------------------------------------------------------------- application

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32),
    MAX_CONTENT_LENGTH=MAX_CONTENT_LENGTH,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

FLASK_DEBUG = os.getenv("FLASK_DEBUG", "0")
MAX_UPLOAD_MB = max(1, MAX_CONTENT_LENGTH // (1024 * 1024))
CSRF_SESSION_KEY = "_csrf_token"
MAX_DB_INT = 2**63 - 1

INTAKE_CENTER_TYPES = ("medical_center", "diagnostic_center")
QUEUE_STATUSES = ("assigned", "in_consultation")
APPOINTMENT_LIST_LIMIT = 200
SEARCH_RESULT_LIMIT = 50
RECENT_RECORD_LIMIT = 10

MAX_SYMPTOMS_LENGTH = 2000
MAX_DESCRIPTION_LENGTH = 500
MAX_NOTES_LENGTH = 5000

TRUE_VALUES = {"1", "true", "on", "yes", "y"}
TIME_PATTERN = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INT_PATTERN = re.compile(r"^[0-9]{1,18}$")

STATUS_BADGE_CLASSES = {
    "pending_assignment": "badge-pending",
    "assigned": "badge-assigned",
    "in_consultation": "badge-consultation",
    "completed": "badge-completed",
    "ordered": "badge-ordered",
    "recommended": "badge-recommended",
    "scheduled": "badge-scheduled",
}
URGENCY_BADGE_CLASSES = {
    "elective": "badge-elective",
    "urgent": "badge-urgent",
    "emergency": "badge-emergency",
}
ROLE_BADGE_CLASSES = {
    "admin": "role-admin",
    "doctor": "role-doctor",
    "assistant": "role-assistant",
    "pharmacist": "role-pharmacist",
}
ROLE_ICONS = {
    "admin": "fa-user-shield",
    "doctor": "fa-user-doctor",
    "assistant": "fa-user-nurse",
    "pharmacist": "fa-prescription-bottle-medical",
}
RECORD_TYPE_ICONS = {
    "prescription": "fa-prescription",
    "lab_report": "fa-flask-vial",
    "scan": "fa-x-ray",
    "diagnostic_image": "fa-image",
}
EMAIL_MODE_LABELS = {
    "smtp": "sent through the configured SMTP server",
    "outbox_eml": "saved to the local e-mail outbox as an .eml file because SMTP is not configured",
    "smtp_failed": "SMTP delivery failed; the message was saved to the outbox for manual follow-up",
    "skipped": "not sent",
}

ERROR_PAGE_TEMPLATE = """{% extends "base.html" %}
{% block title %}{{ error_title }}{% endblock %}
{% block content %}
<div class="error-state">
  <div class="error-code">{{ error_code }}</div>
  <div class="empty-state-icon"><i class="fa-solid {{ error_icon }}" aria-hidden="true"></i></div>
  <h1 class="h3 page-title mb-2">{{ error_title }}</h1>
  <p class="text-secondary mb-4">{{ error_message }}</p>
  <div class="d-flex justify-content-center gap-2 flex-wrap">
    {% if current_staff %}
      <a class="btn btn-teal" href="{{ url_for('index') }}"><i class="fa-solid fa-house me-1"></i>Back to my dashboard</a>
    {% else %}
      <a class="btn btn-teal" href="{{ url_for('login') }}"><i class="fa-solid fa-right-to-bracket me-1"></i>Staff sign in</a>
    {% endif %}
  </div>
</div>
{% endblock %}"""


# --------------------------------------------------------------------------- database session


def get_db():
    """Per-request SQLAlchemy session stored on flask.g and closed on teardown."""
    db = g.get("db")
    if db is None:
        db = SessionLocal()
        g.db = db
    return db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            if exception is not None:
                db.rollback()
        finally:
            db.close()


# --------------------------------------------------------------------------- small helpers


class ViewData:
    """Read-only bag of template values usable as ``obj.key`` and ``obj["key"]`` in Jinja and Python.

    A plain dict is not safe for grouped view data: Jinja resolves ``group.items`` to the dict's
    built-in ``items()`` method before it looks at the key, so a key named ``items`` (or ``keys``,
    ``values``, ``get`` ...) would silently break templates. Used for prescription groups and totals.
    """

    __slots__ = ("_values",)

    def __init__(self, **values):
        object.__setattr__(self, "_values", dict(values))

    def __getattr__(self, name):
        try:
            return self._values[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        raise AttributeError("ViewData is read-only")

    def __getitem__(self, name):
        return self._values[name]

    def __contains__(self, name):
        return name in self._values

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def __repr__(self):
        return f"ViewData({self._values!r})"


def _clean(value, max_length: Optional[int] = None) -> str:
    """Strip a query-string value; optionally cap its length (used for search boxes only)."""
    text = str(value if value is not None else "").strip()
    if max_length is not None:
        text = text[:max_length]
    return text


def _form_value(name: str) -> str:
    """A stripped form field ('' when absent). Length limits are validated by each view."""
    return str(request.form.get(name, "") or "").strip()


def _is_checked(value) -> bool:
    return str(value if value is not None else "").strip().lower() in TRUE_VALUES


def _valid_db_id(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MAX_DB_INT


def _parse_int(raw) -> Optional[int]:
    """Positive database id from user input, or None (never raises, never overflows SQLite)."""
    text = str(raw if raw is not None else "").strip()
    if not INT_PATTERN.match(text):
        return None
    value = int(text)
    return value if _valid_db_id(value) else None


def _parse_iso_date(raw) -> Optional[date]:
    text = str(raw if raw is not None else "").strip()
    if not DATE_PATTERN.match(text):
        return None
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None
    if parsed.year < 1900 or parsed.year > 2100:
        return None
    return parsed


def _normalize_time(raw) -> Optional[str]:
    """'9:5' is rejected; '9:05', '09:05' and '09:05:00' become '09:05'."""
    match = TIME_PATTERN.match(str(raw if raw is not None else "").strip())
    if not match:
        return None
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def _like_pattern(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _patient_search_clause(query: str):
    pattern = _like_pattern(query)
    return or_(
        Patient.national_id.ilike(pattern, escape="\\"),
        Patient.unique_id.ilike(pattern, escape="\\"),
        Patient.full_name.ilike(pattern, escape="\\"),
    )


def _safe_redirect_target(target, allow_absolute: bool = True) -> Optional[str]:
    """Return a same-site path (with query/fragment) for redirects, or None when unsafe."""
    if not target or not isinstance(target, str):
        return None
    target = target.strip()
    if not target or "\\" in target or any(ord(ch) < 32 for ch in target):
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        if not allow_absolute:
            return None
        if parts.scheme not in ("http", "https") or parts.netloc != request.host:
            return None
    elif not target.startswith("/") or target.startswith("//"):
        return None
    path = parts.path or "/"
    if not path.startswith("/") or path.startswith("//"):
        return None
    result = path
    if parts.query:
        result += f"?{parts.query}"
    if parts.fragment:
        result += f"#{parts.fragment}"
    return result


def _safe_next(target) -> Optional[str]:
    """A relative ?next= target that is not the login/logout page itself."""
    candidate = _safe_redirect_target(target, allow_absolute=False)
    if candidate is None:
        return None
    if urlsplit(candidate).path in (url_for("login"), url_for("logout")):
        return None
    return candidate


def _current_path() -> str:
    return request.full_path.rstrip("?") if request.query_string else request.path


def _redirect_back_target(default_endpoint: str = "index") -> str:
    """Where to send the user after a rejected POST: the referring page, the same URL when it
    supports GET, or a safe default."""
    referrer = _safe_redirect_target(request.referrer)
    if referrer:
        return referrer
    rule = request.url_rule
    if rule is not None and rule.methods and "GET" in rule.methods:
        return _current_path()
    return url_for(default_endpoint)


def _wants_json() -> bool:
    if (request.args.get("format") or "").strip().lower() == "json":
        return True
    accept = request.accept_mimetypes
    return accept.best == "application/json" or accept["application/json"] > accept["text/html"]


def _home_endpoint(staff: Optional[Staff]) -> str:
    if staff is None:
        return "login"
    return "pharmacy_home" if staff.role == "pharmacist" else "dashboard"


def _get_or_404(model, ident, description: str):
    if not _valid_db_id(ident):
        abort(404, description=description)
    instance = get_db().get(model, ident)
    if instance is None:
        abort(404, description=description)
    return instance


def _flash_errors(errors: Sequence[str]) -> None:
    for error in errors:
        flash(error, "danger")


def _parse_sent_at(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _canonical_specialty(raw: str) -> Optional[str]:
    wanted = (raw or "").strip().lower()
    return next((specialty for specialty in SPECIALTIES if specialty.lower() == wanted), None)


# --------------------------------------------------------------------------- template helpers


def status_badge_class(status: Optional[str]) -> str:
    """CSS badge class for appointment, diagnostic-order and surgery statuses."""
    return STATUS_BADGE_CLASSES.get(status or "", "badge-soft")


def urgency_badge_class(urgency: Optional[str]) -> str:
    return URGENCY_BADGE_CLASSES.get(urgency or "", "badge-soft")


def role_badge_class(role: Optional[str]) -> str:
    return ROLE_BADGE_CLASSES.get(role or "", "role-assistant")


def doctor_label(doctor: Optional[Staff]) -> str:
    """Plain-text option label: 'Dr. X - Cardiologist @ Dhaka Central Medical & Diagnostic Center'."""
    if doctor is None:
        return "-"
    label = doctor.full_name
    if doctor.specialty:
        label += f" - {doctor.specialty}"
    if doctor.center is not None:
        label += f" @ {doctor.center.name}"
    return label


def _coerce_datetime(value):
    """datetime / date / ISO string -> datetime or date (naive UTC), else None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if len(text) == 10:
            try:
                return date.fromisoformat(text)
            except ValueError:
                return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed
    return None


@app.template_filter("dt")
def format_datetime(value, fmt: str = "%d %b %Y, %H:%M") -> str:
    """'03 Dec 2026, 14:05 UTC'. Plain dates render as '03 Dec 2026'; None renders as '-'."""
    parsed = _coerce_datetime(value)
    if parsed is None:
        return "-" if value in (None, "") else str(value)
    if not isinstance(parsed, datetime):
        return parsed.strftime("%d %b %Y")
    text = parsed.strftime(fmt)
    return f"{text} UTC" if ("%H" in fmt or "%I" in fmt) else text


@app.template_filter("date_only")
def format_date_only(value, fmt: str = "%d %b %Y") -> str:
    """'03 Dec 2026' from a datetime, date or 'YYYY-MM-DD' string; None renders as '-'."""
    parsed = _coerce_datetime(value)
    if parsed is None:
        return "-" if value in (None, "") else str(value)
    return parsed.strftime(fmt)


@app.template_filter("short_hash")
def short_hash(value, length: int = 16) -> str:
    """First ``length`` characters + '...' + last 6 characters of a hash."""
    if not value:
        return "-"
    text = str(value)
    if len(text) <= length + 6:
        return text
    return f"{text[:length]}...{text[-6:]}"


@app.template_filter("red_flags")
def red_flags_filter(symptoms) -> list:
    """Emergency red-flag terms in a symptom description (shared.symptom_triage)."""
    return detect_red_flags(symptoms)


# --------------------------------------------------------------------------- CSRF


def get_csrf_token() -> str:
    """The per-session CSRF token (created on first use)."""
    token = session.get(CSRF_SESSION_KEY)
    if not token or not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def _csrf_token_matches(sent) -> bool:
    expected = session.get(CSRF_SESSION_KEY)
    if not expected or not isinstance(expected, str) or not sent:
        return False
    return hmac.compare_digest(str(sent).encode("utf-8"), expected.encode("utf-8"))


@app.before_request
def csrf_protect():
    """Reject every POST without the session's CSRF token; make sure GETs always have one."""
    if request.endpoint == "static":
        return None
    if request.method == "POST":
        if not _csrf_token_matches(request.form.get("csrf_token", "")):
            app.logger.warning("Rejected POST %s: missing or invalid CSRF token", request.path)
            flash(
                "Your form session expired or its security token was invalid, so nothing was saved. "
                "Please try again.",
                "danger",
            )
            return redirect(_redirect_back_target())
        return None
    get_csrf_token()
    return None


# --------------------------------------------------------------------------- authentication & RBAC


def get_current_staff() -> Optional[Staff]:
    """The signed-in, approved Staff row for this request, or None (cached on g)."""
    if g.get("staff_resolved"):
        return g.get("staff")
    staff = None
    staff_id = session.get("staff_id")
    if _valid_db_id(staff_id):
        candidate = get_db().get(Staff, staff_id)
        if candidate is not None and candidate.approval_block_reason is None:
            staff = candidate
    g.staff = staff
    g.staff_resolved = True
    return staff


def login_required(view):
    """Require a signed-in staff member whose account and facility are approved (g.staff)."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        staff_id = session.get("staff_id")
        if staff_id is None:
            flash("Please sign in to continue.", "warning")
            if request.method == "GET":
                return redirect(url_for("login", next=_current_path()))
            return redirect(url_for("login"))
        staff = get_db().get(Staff, staff_id) if _valid_db_id(staff_id) else None
        if staff is None:
            session.clear()
            flash("Your staff account no longer exists. Please contact the NHRS administrator.", "danger")
            return redirect(url_for("login"))
        reason = staff.approval_block_reason
        if reason is not None:
            session.clear()
            flash(reason, "danger")
            return redirect(url_for("login"))
        g.staff = staff
        g.staff_resolved = True
        return view(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Allow only the given roles (checked against g.staff.role from the database).

    Denied users get an 'Access denied...' flash and a 302 to their home page
    (pharmacists -> pharmacy_home, everyone else -> dashboard).
    """

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            staff = g.get("staff")
            if staff is None:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("login"))
            if staff.role not in allowed_roles:
                allowed = ", ".join(ROLE_LABELS.get(role, role) for role in allowed_roles)
                flash(f"Access denied. This page is restricted to: {allowed}.", "danger")
                return redirect(url_for(_home_endpoint(staff)))
            return view(*args, **kwargs)

        wrapped.allowed_roles = tuple(allowed_roles)
        return wrapped

    return decorator


# --------------------------------------------------------------------------- context, headers, errors


NOTIFICATION_MENU_LIMIT = 6


def _bell(staff: Optional[Staff]) -> Optional[dict]:
    """Unread count + latest notifications for the navbar bell (None for pharmacists / guests)."""
    if staff is None or staff.role == "pharmacist":
        return None
    db = get_db()
    recent = (
        db.query(Notification)
        .filter(Notification.staff_id == staff.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(NOTIFICATION_MENU_LIMIT)
        .all()
    )
    return {"unread": notifications.unread_count(db, staff_id=staff.id), "recent": recent}


def _live_version_now() -> int:
    """Live-update version for <body data-live-version> (0 when unavailable)."""
    try:
        return live_version(get_db())
    except SQLAlchemyError:
        return 0


@app.context_processor
def inject_globals() -> dict:
    """Globals available in every template (documented in the module docstring)."""
    try:
        staff = get_current_staff()
    except SQLAlchemyError:
        staff = None
    return {
        "csrf_token": get_csrf_token,
        "current_staff": staff,
        "current_role": staff.role if staff is not None else None,
        "current_user_name": staff.full_name if staff is not None else None,
        "current_center": staff.center if staff is not None else None,
        "app_name": "NHRS",
        "app_full_name": "National Digital Health Record System",
        "now_year": utcnow().year,
        "max_upload_mb": MAX_UPLOAD_MB,
        "record_type_labels": RECORD_TYPE_LABELS,
        "record_type_icons": RECORD_TYPE_ICONS,
        "role_labels": ROLE_LABELS,
        "role_icons": ROLE_ICONS,
        "center_type_labels": CENTER_TYPE_LABELS,
        "appointment_status_labels": APPOINTMENT_STATUS_LABELS,
        "diagnostic_order_status_labels": DIAGNOSTIC_ORDER_STATUS_LABELS,
        "surgery_urgency_labels": SURGERY_URGENCY_LABELS,
        "surgery_status_labels": SURGERY_STATUS_LABELS,
        "weekdays": WEEKDAYS,
        "specialties": SPECIALTIES,
        "genders": GENDERS,
        "status_badge_class": status_badge_class,
        "urgency_badge_class": urgency_badge_class,
        "role_badge_class": role_badge_class,
        "doctor_label": doctor_label,
        "format_taka": format_taka,
        "product_category_labels": PRODUCT_CATEGORY_LABELS,
        "product_category_icons": PRODUCT_CATEGORY_ICONS,
        "bill_status_labels": BILL_STATUS_LABELS,
        "payment_method_labels": PAYMENT_METHOD_LABELS,
        "live_version_now": _live_version_now,
        "bell": _bell(staff),
    }


@app.after_request
def apply_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.endpoint != "static" and "staff_id" in session and "Cache-Control" not in response.headers:
        # Signed-in pages carry patient data: never keep them in shared or back-button caches.
        response.headers["Cache-Control"] = "private, no-store"
    return response


def _render_error(code: int, title: str, message: str, icon: str):
    return (
        render_template_string(
            ERROR_PAGE_TEMPLATE,
            error_code=code,
            error_title=title,
            error_message=message,
            error_icon=icon,
        ),
        code,
    )


@app.errorhandler(404)
def handle_not_found(error):
    description = getattr(error, "description", None)
    if not description or description.startswith("The requested URL was not found"):
        description = "The page or record you requested does not exist or is no longer available."
    if request.path.startswith("/records/verify") or _wants_json():
        return jsonify({"valid": False, "error": description, "status": 404}), 404
    return _render_error(404, "Not found", description, "fa-file-circle-question")


@app.errorhandler(RequestEntityTooLarge)
def handle_too_large(_error):
    message = f"File is too large. The maximum upload size is {MAX_UPLOAD_MB} MB."
    if _wants_json():
        return jsonify({"error": message, "status": 413}), 413
    flash(message, "danger")
    return redirect(_redirect_back_target())


@app.errorhandler(500)
def handle_server_error(_error):
    db = g.get("db")
    if db is not None:
        try:
            db.rollback()
        except SQLAlchemyError:
            app.logger.exception("Rollback after an internal error failed")
    if _wants_json():
        return jsonify({"error": "Internal server error", "status": 500}), 500
    return _render_error(
        500,
        "Something went wrong",
        "The server could not complete this request. No partial changes were saved; please try again.",
        "fa-triangle-exclamation",
    )


# --------------------------------------------------------------------------- shared data helpers


def intake_centers(db) -> List[MedicalCenter]:
    """Approved medical centers + diagnostic centers (chamber, intake and assignment choices)."""
    return (
        db.query(MedicalCenter)
        .filter(MedicalCenter.is_approved.is_(True), MedicalCenter.center_type.in_(INTAKE_CENTER_TYPES))
        .order_by(MedicalCenter.name.asc())
        .all()
    )


def assignable_doctors(db) -> List[Staff]:
    """Approved, listable doctors (primary center approved), ordered by specialty then name."""
    doctors = (
        db.query(Staff)
        .options(joinedload(Staff.center))
        .filter(Staff.role == "doctor", Staff.is_approved.is_(True))
        .order_by(Staff.specialty.asc(), Staff.full_name.asc())
        .all()
    )
    return [doctor for doctor in doctors if is_doctor_listable(doctor)]


def _approved_intake_center(db, center_id: Optional[int]) -> Optional[MedicalCenter]:
    if center_id is None:
        return None
    center = db.get(MedicalCenter, center_id)
    if center is not None and center.is_approved and center.center_type in INTAKE_CENTER_TYPES:
        return center
    return None


def _staff_intake_center(staff: Optional[Staff]) -> Optional[MedicalCenter]:
    center = staff.center if staff is not None else None
    if center is not None and center.is_approved and center.center_type in INTAKE_CENTER_TYPES:
        return center
    return None


def _doctor_intake_center(doctor: Optional[Staff]) -> Optional[MedicalCenter]:
    """The doctor's primary center, else the center of their first available chamber."""
    return doctor_visit_center(doctor)


def _listable_doctor(db, doctor_id: Optional[int]) -> Optional[Staff]:
    if doctor_id is None:
        return None
    doctor = db.get(Staff, doctor_id)
    if doctor is not None and is_doctor_listable(doctor):
        return doctor
    return None


def _recommended_doctor_ids(appointments: Sequence[Appointment], doctors: Sequence[Staff]) -> Dict[int, List[int]]:
    """appointment.id -> ids of doctors whose specialty matches the triage suggestions."""
    result: Dict[int, List[int]] = {}
    for appointment in appointments:
        wanted = {name.lower() for name in appointment.suggested_specialty_list}
        result[appointment.id] = [
            doctor.id for doctor in doctors if (doctor.specialty or "").strip().lower() in wanted
        ]
    return result


def _patient_appointment(db, patient: Patient, raw_id) -> Optional[Appointment]:
    appointment_id = _parse_int(raw_id)
    if appointment_id is None:
        return None
    appointment = db.get(Appointment, appointment_id)
    if appointment is None or appointment.patient_id != patient.id:
        return None
    return appointment


def _active_appointments(db, patient: Patient) -> List[Appointment]:
    """The patient's non-completed appointments, newest first."""
    return (
        db.query(Appointment)
        .options(joinedload(Appointment.doctor), joinedload(Appointment.center))
        .filter(Appointment.patient_id == patient.id, Appointment.status != "completed")
        .order_by(Appointment.created_at.desc(), Appointment.id.desc())
        .all()
    )


def _my_active_appointments(appointments: Sequence[Appointment], staff: Staff) -> List[Appointment]:
    """Doctors: their own assigned / in-consultation appointments. Admins: every active one."""
    if staff.role == "doctor":
        return [a for a in appointments if a.doctor_id == staff.id and a.status in QUEUE_STATUSES]
    if staff.role == "admin":
        return [a for a in appointments if a.status != "completed"]
    return []


def _default_appointment_id(appointments: Sequence[Appointment]) -> str:
    """Pre-selects the consultation in progress, else the first assigned appointment."""
    for wanted in ("in_consultation", "assigned"):
        for appointment in appointments:
            if appointment.status == wanted:
                return str(appointment.id)
    return ""


def _pending_orders(db, patient: Patient) -> List[DiagnosticOrder]:
    """The patient's diagnostic orders still waiting for a result (status 'ordered'), oldest first."""
    return (
        db.query(DiagnosticOrder)
        .options(joinedload(DiagnosticOrder.doctor))
        .filter(DiagnosticOrder.patient_id == patient.id, DiagnosticOrder.status == "ordered")
        .order_by(DiagnosticOrder.created_at.asc(), DiagnosticOrder.id.asc())
        .all()
    )


def _prescription_group(record: MedicalRecord, items: Sequence[PrescriptionItem], verification: dict) -> ViewData:
    """One prescription record with its medicines (ViewData: group.items is the list of items)."""
    verified = bool(verification.get("valid"))
    dispensed = sum(1 for item in items if item.is_dispensed)
    doctor = items[0].doctor if items and items[0].doctor is not None else record.uploaded_by
    return ViewData(
        record=record,
        items=list(items),
        verification=verification,
        verified=verified,
        integrity_label="VERIFIED" if verified else "TAMPERED",
        doctor=doctor,
        dispensed_count=dispensed,
        pending_count=len(items) - dispensed,
        all_dispensed=bool(items) and dispensed == len(items),
    )


def _pharmacy_prescriptions(db, patient: Patient) -> List[ViewData]:
    """All PrescriptionItems of a patient grouped by prescription record, newest record first."""
    items = (
        db.query(PrescriptionItem)
        .options(
            joinedload(PrescriptionItem.record).joinedload(MedicalRecord.uploaded_by),
            joinedload(PrescriptionItem.record).joinedload(MedicalRecord.blockchain_block),
            joinedload(PrescriptionItem.doctor),
            joinedload(PrescriptionItem.dispensed_by),
        )
        .filter(PrescriptionItem.patient_id == patient.id)
        .order_by(PrescriptionItem.id.asc())
        .all()
    )
    grouped: Dict[int, List[PrescriptionItem]] = {}
    for item in items:
        grouped.setdefault(item.record_id, []).append(item)
    groups = [
        _prescription_group(record_items[0].record, record_items, verify_record(db, record_id))
        for record_id, record_items in grouped.items()
    ]
    groups.sort(key=lambda group: (group["record"].uploaded_at or datetime.min, group["record"].id), reverse=True)
    return groups


def _patient_history(db, patient: Patient) -> ViewData:
    """The patient's complete past history as one newest-first timeline plus a summary.

    ViewData fields:
        events (list[ViewData]): kind ('visit' | 'prescription' | 'test' | 'report' | 'surgery' |
            'purchase'), icon (Font Awesome class), when (datetime), title (str), subtitle (str),
            lines (list[str]), badge (str), badge_class (str), anchor (str | None: in-chart link),
            record_id (int | None).
        visit_count (int), last_visit (Appointment | None),
        current_medicines (list[PrescriptionItem]): prescribed in the last 90 days, newest first,
        pending_tests (list[DiagnosticOrder]), open_surgeries (list[SurgeryOrder]),
        purchase_count (int), doctors_seen (list[str]).
    """
    appointments = (
        db.query(Appointment)
        .options(joinedload(Appointment.doctor), joinedload(Appointment.center))
        .filter(Appointment.patient_id == patient.id)
        .all()
    )
    records = (
        db.query(MedicalRecord)
        .options(
            joinedload(MedicalRecord.uploaded_by),
            selectinload(MedicalRecord.prescription_items),
            selectinload(MedicalRecord.fulfilled_orders),
        )
        .filter(MedicalRecord.patient_id == patient.id)
        .all()
    )
    orders = (
        db.query(DiagnosticOrder)
        .options(joinedload(DiagnosticOrder.doctor))
        .filter(DiagnosticOrder.patient_id == patient.id)
        .all()
    )
    surgeries = (
        db.query(SurgeryOrder)
        .options(joinedload(SurgeryOrder.doctor))
        .filter(SurgeryOrder.patient_id == patient.id)
        .all()
    )
    bills = (
        db.query(PharmacyBill)
        .options(joinedload(PharmacyBill.pharmacy), selectinload(PharmacyBill.items))
        .filter(PharmacyBill.patient_id == patient.id)
        .all()
    )

    events: List[ViewData] = []
    for a in appointments:
        doctor = f"Dr. {a.doctor.full_name}".replace("Dr. Dr. ", "Dr. ") if a.doctor else "No doctor assigned yet"
        where = a.center.name if a.center else ""
        events.append(
            ViewData(
                kind="visit",
                icon="fa-stethoscope",
                when=a.completed_at or a.created_at,
                title="Visit" + (f" with {doctor}" if a.doctor else ""),
                subtitle=" \u00b7 ".join(part for part in (where, f"Appointment #{a.id}") if part),
                lines=[f"Symptoms: {a.symptoms}"],
                badge=a.status_label,
                badge_class=status_badge_class(a.status),
                anchor=f"appt-{a.id}",
                record_id=None,
            )
        )
    for r in records:
        uploader = r.uploaded_by_name
        if r.record_type == "prescription" or r.prescription_items:
            lines = [
                f"{item.medicine_name} {item.dosage} \u00b7 {item.frequency} \u00b7 {item.duration}"
                + (" (dispensed)" if item.is_dispensed else "")
                for item in r.prescription_items
            ]
            events.append(
                ViewData(
                    kind="prescription",
                    icon="fa-prescription",
                    when=r.uploaded_at,
                    title="Prescription",
                    subtitle=f"by {uploader}" if uploader else "",
                    lines=[r.description] + lines if r.description else lines,
                    badge=f"{len(r.prescription_items)} medicine(s)" if r.prescription_items else "Document",
                    badge_class="badge-recommended",
                    anchor=f"record-{r.id}",
                    record_id=r.id,
                )
            )
        else:
            tests = r.linked_test_names
            events.append(
                ViewData(
                    kind="report",
                    icon=RECORD_TYPE_ICONS.get(r.record_type, "fa-file-medical"),
                    when=r.uploaded_at,
                    title=r.record_type_label,
                    subtitle=f"uploaded by {uploader}" if uploader else "",
                    lines=[r.description] + ([f"Result for: {', '.join(tests)}"] if tests else []),
                    badge="Report",
                    badge_class="badge-completed",
                    anchor=f"record-{r.id}",
                    record_id=r.id,
                )
            )
    for o in orders:
        events.append(
            ViewData(
                kind="test",
                icon="fa-vial",
                when=o.created_at,
                title=f"Test ordered: {o.test_name}",
                subtitle=f"by Dr. {o.doctor.full_name}".replace("Dr. Dr. ", "Dr. ") if o.doctor else "",
                lines=[o.instructions] if o.instructions else [],
                badge=o.status_label,
                badge_class=status_badge_class(o.status),
                anchor="section-3",
                record_id=o.result_record_id,
            )
        )
    for sx in surgeries:
        events.append(
            ViewData(
                kind="surgery",
                icon="fa-user-doctor",
                when=sx.created_at,
                title=f"Surgery recommended: {sx.procedure_name}",
                subtitle=f"{sx.urgency_label}" + (f" \u00b7 scheduled {sx.scheduled_date}" if sx.scheduled_date else ""),
                lines=[sx.notes] if sx.notes else [],
                badge=sx.status_label,
                badge_class=status_badge_class(sx.status),
                anchor="section-6",
                record_id=sx.record_id,
            )
        )
    for b in bills:
        events.append(
            ViewData(
                kind="purchase",
                icon="fa-bag-shopping",
                when=b.created_at,
                title=f"Pharmacy purchase \u00b7 {b.pharmacy.name if b.pharmacy else 'Pharmacy'}",
                subtitle=f"Bill {b.bill_number} \u00b7 {format_taka(b.total_paisa)}",
                lines=[f"{item.product_name} \u00d7 {item.quantity}" for item in b.items],
                badge=b.status_label,
                badge_class="badge-completed" if b.status == "paid" else "badge-pending",
                anchor=None,
                record_id=None,
            )
        )
    events.sort(key=lambda event: event["when"] or datetime.min, reverse=True)

    cutoff = utcnow() - timedelta(days=90)
    current_medicines = sorted(
        (
            item
            for r in records
            for item in r.prescription_items
            if (r.uploaded_at or item.created_at or datetime.min) >= cutoff
        ),
        key=lambda item: (item.created_at or datetime.min, item.id),
        reverse=True,
    )
    finished = sorted(
        (a for a in appointments if a.status == "completed"),
        key=lambda a: (a.completed_at or a.created_at or datetime.min, a.id),
        reverse=True,
    )
    doctors_seen: List[str] = []
    for a in sorted(appointments, key=lambda a: (a.created_at or datetime.min, a.id), reverse=True):
        if a.doctor is not None and a.doctor.full_name not in doctors_seen:
            doctors_seen.append(a.doctor.full_name)
    return ViewData(
        events=events,
        visit_count=len(appointments),
        last_visit=finished[0] if finished else None,
        current_medicines=current_medicines,
        pending_tests=[o for o in orders if o.status == "ordered"],
        open_surgeries=[sx for sx in surgeries if sx.status != "completed"],
        purchase_count=len(bills),
        doctors_seen=doctors_seen,
    )


def _blank_chamber_form() -> Dict[str, dict]:
    return {
        day: {"available": False, "center_id": "", "start": "", "end": "", "room": ""}
        for day in WEEKDAYS
    }


def chamber_form_from_doctor(doctor: Staff) -> Dict[str, dict]:
    """chamber_form pre-filled from a doctor's saved chambers (first chamber per weekday)."""
    chamber_form = _blank_chamber_form()
    for chamber in doctor.sorted_chambers:
        entry = chamber_form.get(chamber.day_of_week)
        if entry is None or entry["center_id"]:
            continue
        entry.update(
            available=bool(chamber.is_available),
            center_id=str(chamber.center_id),
            start=chamber.start_time or "",
            end=chamber.end_time or "",
            room=chamber.room_or_floor or "",
        )
    return chamber_form


def parse_chamber_form(form, db=None) -> Tuple[List[dict], List[str], Dict[str, dict]]:
    """Read and validate the 7-day chamber editor shared by doctor registration and profile.

    Reads, for every day D in WEEKDAYS: chamber_<D>_available ('1' when ticked),
    chamber_<D>_center_id, chamber_<D>_start ('HH:MM'), chamber_<D>_end ('HH:MM'),
    chamber_<D>_room.

    Returns (chambers, errors, chamber_form):
        chambers      list of dicts for the valid available days, Saturday -> Friday:
                      {day_of_week, center_id (int), center (MedicalCenter), start_time,
                       end_time, room_or_floor (str | None)}
        errors        list of user-facing error messages (empty when everything is valid)
        chamber_form  dict day -> {available (bool), center_id (str), start, end, room} holding the
                      submitted values, for re-rendering the editor.
    Rules: at least one available day; every available day needs an approved medical or
    diagnostic center, valid 24-hour HH:MM times with end later than start, and a room / floor
    of at most 100 characters.
    """
    db = db if db is not None else get_db()
    centers = {center.id: center for center in intake_centers(db)}
    chambers: List[dict] = []
    errors: List[str] = []
    chamber_form: Dict[str, dict] = {}

    for day in WEEKDAYS:
        available = _is_checked(form.get(f"chamber_{day}_available"))
        center_raw = str(form.get(f"chamber_{day}_center_id", "") or "").strip()
        start_raw = str(form.get(f"chamber_{day}_start", "") or "").strip()
        end_raw = str(form.get(f"chamber_{day}_end", "") or "").strip()
        room = str(form.get(f"chamber_{day}_room", "") or "").strip()
        chamber_form[day] = {
            "available": available,
            "center_id": center_raw,
            "start": start_raw,
            "end": end_raw,
            "room": room,
        }
        if not available:
            continue

        day_errors: List[str] = []
        center_id = _parse_int(center_raw)
        center = centers.get(center_id) if center_id is not None else None
        if not center_raw:
            day_errors.append(f"{day}: choose the medical or diagnostic center of this chamber.")
        elif center is None:
            day_errors.append(f"{day}: the selected center is not an approved medical or diagnostic center.")
        start_time = _normalize_time(start_raw)
        end_time = _normalize_time(end_raw)
        if start_time is None or end_time is None:
            day_errors.append(f"{day}: enter valid 24-hour start and end times (HH:MM).")
        elif end_time <= start_time:
            day_errors.append(f"{day}: the end time must be later than the start time.")
        if len(room) > 100:
            day_errors.append(f"{day}: room / floor must be at most 100 characters.")
        if day_errors:
            errors.extend(day_errors)
            continue

        chamber_form[day]["start"] = start_time
        chamber_form[day]["end"] = end_time
        chambers.append(
            {
                "day_of_week": day,
                "center_id": center.id,
                "center": center,
                "start_time": start_time,
                "end_time": end_time,
                "room_or_floor": room or None,
            }
        )

    if not any(entry["available"] for entry in chamber_form.values()):
        errors.append(
            "Select at least one available chamber day so patients know where and when to reach you."
        )
    return chambers, errors, chamber_form


def _validate_doctor_profile_fields(form: dict) -> List[str]:
    errors = []
    if not 3 <= len(form["full_name"]) <= 100:
        errors.append("Full name must be between 3 and 100 characters.")
    specialty = _canonical_specialty(form["specialty"])
    if specialty is None:
        errors.append("Choose your medical specialty from the list.")
    else:
        form["specialty"] = specialty
    if not 2 <= len(form["qualification"]) <= 150:
        errors.append("Qualification must be between 2 and 150 characters (e.g. MBBS, FCPS).")
    return errors


def _resolve_primary_center(db, raw_center_id: str, chambers: Sequence[dict]):
    """(center, errors): the chosen approved medical/diagnostic center, else the first chamber's."""
    if raw_center_id:
        center = _approved_intake_center(db, _parse_int(raw_center_id))
        if center is None:
            return None, ["The primary center must be an approved medical or diagnostic center."]
        return center, []
    return (chambers[0]["center"] if chambers else None), []


def _username_taken(db, username: str) -> bool:
    return db.query(Staff.id).filter(func.lower(Staff.username) == username.lower()).first() is not None


# --------------------------------------------------------------------------- auth routes


@app.route("/")
def index():
    """Redirect to the signed-in user's home (dashboard / pharmacy dashboard) or to the login page."""
    staff = get_current_staff()
    return redirect(url_for(_home_endpoint(staff)))


@app.route("/login", methods=["GET", "POST"])
def login():
    """Staff sign-in.

    Template: login.html (GET 200; POST bad credentials 401; POST correct password but account or
    facility not approved 403 with the exact Staff.approval_block_reason flashed as 'danger').
    Context:
        username (str): the username to pre-fill ('' on first visit).
    Form fields (POST): csrf_token, username, password; optional ?next=<relative path>.
    Success: rotates the session (keeps the CSRF token), stores staff_id, username, full_name, role
    and redirects pharmacists to /pharmacy/dashboard, everyone else to /dashboard (or ?next=).
    """
    db = get_db()
    if request.method == "GET":
        staff_id = session.get("staff_id")
        if staff_id is not None:
            staff = db.get(Staff, staff_id) if _valid_db_id(staff_id) else None
            if staff is not None and staff.approval_block_reason is None:
                return redirect(url_for(_home_endpoint(staff)))
            session.clear()
            if staff is not None:
                flash(staff.approval_block_reason, "danger")
        return render_template("login.html", username=_clean(request.args.get("username"), 50))

    username = _form_value("username")
    password = request.form.get("password", "") or ""
    staff = None
    if username and len(username) <= 50:
        staff = db.query(Staff).filter(Staff.username == username).first()
        if staff is None:
            staff = (
                db.query(Staff)
                .filter(func.lower(Staff.username) == username.lower())
                .order_by(Staff.id.asc())
                .first()
            )
    if staff is None:
        verify_password(password, None)  # equalise timing for unknown usernames
        password_ok = False
    else:
        password_ok = verify_password(password, staff.password_hash)

    if not password_ok:
        flash("Invalid username or password.", "danger")
        return render_template("login.html", username=username[:50]), 401

    reason = staff.approval_block_reason
    if reason is not None:
        flash(reason, "danger")
        return render_template("login.html", username=staff.username), 403

    csrf_token = session.get(CSRF_SESSION_KEY)
    session.clear()
    session.permanent = True
    session["staff_id"] = staff.id
    session["username"] = staff.username
    session["full_name"] = staff.full_name
    session["role"] = staff.role
    session[CSRF_SESSION_KEY] = csrf_token if isinstance(csrf_token, str) and csrf_token else secrets.token_urlsafe(32)
    flash(f"Welcome back, {staff.full_name}.", "success")

    next_target = _safe_next(request.args.get("next")) or _safe_next(request.form.get("next"))
    if next_target:
        return redirect(next_target)
    return redirect(url_for(_home_endpoint(staff)))


@app.route("/logout", methods=["GET", "POST"])
def logout():
    """Clear the session and return to the login page (GET link or CSRF-protected POST form)."""
    was_signed_in = "staff_id" in session
    session.clear()
    if was_signed_in:
        flash("You have been signed out securely.", "info")
    return redirect(url_for("login"))


# --------------------------------------------------------------------------- doctor self-registration & profile


def _blank_doctor_form() -> dict:
    return {
        "full_name": "",
        "username": "",
        "bmdc_number": "",
        "specialty": "",
        "qualification": "",
        "center_id": "",
    }


def _render_doctor_registration(form: dict, chamber_form: dict, status_code: int = 200):
    db = get_db()
    return (
        render_template(
            "register_doctor.html",
            form=form,
            specialties=SPECIALTIES,
            chamber_centers=intake_centers(db),
            weekdays=WEEKDAYS,
            chamber_form=chamber_form,
            min_password_length=MIN_PASSWORD_LENGTH,
        ),
        status_code,
    )


@app.route("/doctors/register", methods=["GET", "POST"])
def register_doctor():
    """Public doctor self-registration with BMDC number and 7-day chamber schedule (no login).

    Template: register_doctor.html (GET 200; validation failure 400 with the entered values kept).
    Context:
        form (dict): full_name, username, bmdc_number, specialty, qualification, center_id - str
            values to pre-fill (passwords are never echoed back).
        specialties (tuple[str]): allowed specialties (SPECIALTIES).
        chamber_centers (list[MedicalCenter]): approved medical + diagnostic centers for the
            primary-center select and every chamber row.
        weekdays (tuple[str]): Saturday .. Friday.
        chamber_form (dict): day -> {available (bool), center_id (str), start (str 'HH:MM'),
            end (str), room (str)} for the 7-day editor.
        min_password_length (int): 8.
    Form fields (POST): csrf_token, full_name, username, password, confirm_password, bmdc_number,
        specialty, qualification, center_id (optional primary center; default = center of the
        first available chamber) and, for every day D in weekdays: chamber_<D>_available ('1'),
        chamber_<D>_center_id, chamber_<D>_start, chamber_<D>_end, chamber_<D>_room.
    Success: Staff(role='doctor', is_approved=False) + all DoctorChamber rows in ONE commit,
    flash 'success' and 302 to login.
    """
    if request.method == "GET":
        return _render_doctor_registration(_blank_doctor_form(), _blank_chamber_form())

    db = get_db()
    form = {key: _form_value(key) for key in _blank_doctor_form()}
    password = request.form.get("password", "") or ""
    confirm_password = request.form.get("confirm_password", "") or ""
    errors = _validate_doctor_profile_fields(form)

    if not USERNAME_PATTERN.match(form["username"]):
        errors.append("Username must be 3-50 characters: letters, digits, dot, underscore or hyphen.")
    elif _username_taken(db, form["username"]):
        errors.append(f"The username '{form['username']}' is already taken. Please choose another one.")

    if len(password) < MIN_PASSWORD_LENGTH:
        errors.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    elif len(password) > MAX_PASSWORD_LENGTH:
        errors.append(f"Password must be at most {MAX_PASSWORD_LENGTH} characters long.")
    elif password != confirm_password:
        errors.append("Password and confirmation do not match.")

    canonical_bmdc = normalize_bmdc_number(form["bmdc_number"])
    if canonical_bmdc is None:
        errors.append(
            "Invalid BMDC registration number. Use the Bangladesh Medical and Dental Council format, "
            "e.g. A-12345, D-1234 or BMDC-A-12345."
        )
    elif bmdc_number_taken(db, canonical_bmdc):
        errors.append(f"BMDC registration number {canonical_bmdc} is already registered to another account.")

    chambers, chamber_errors, chamber_form = parse_chamber_form(request.form, db)
    errors.extend(chamber_errors)
    primary_center, center_errors = _resolve_primary_center(db, form["center_id"], chambers)
    errors.extend(center_errors)

    if errors:
        _flash_errors(errors)
        return _render_doctor_registration(form, chamber_form, 400)

    doctor = Staff(
        username=form["username"],
        password_hash=hash_password(password),
        full_name=form["full_name"],
        role="doctor",
        specialty=form["specialty"],
        bmdc_number=canonical_bmdc,
        qualification=form["qualification"],
        center_id=primary_center.id if primary_center is not None else None,
        is_approved=False,
    )
    for chamber in chambers:
        doctor.chambers.append(
            DoctorChamber(
                center_id=chamber["center_id"],
                day_of_week=chamber["day_of_week"],
                start_time=chamber["start_time"],
                end_time=chamber["end_time"],
                room_or_floor=chamber["room_or_floor"],
                is_available=True,
            )
        )
    db.add(doctor)
    try:
        db.flush()
        notifications.registration_pending(db, doctor)
        db.commit()
    except IntegrityError:
        db.rollback()
        flash(
            "This username or BMDC registration number was just registered by another account. "
            "Please check your details and try again.",
            "danger",
        )
        return _render_doctor_registration(form, chamber_form, 400)

    flash(
        f"Thank you, {doctor.full_name}. Your BMDC registration ({canonical_bmdc}) with "
        f"{len(chambers)} chamber day(s) has been submitted for administrator verification. "
        "You can sign in as soon as an administrator approves your account.",
        "success",
    )
    return redirect(url_for("login"))


def _render_doctor_profile(doctor: Staff, form: dict, chamber_form: dict, status_code: int = 200):
    db = get_db()
    return (
        render_template(
            "doctor_profile.html",
            doctor=doctor,
            form=form,
            specialties=SPECIALTIES,
            chamber_centers=intake_centers(db),
            weekdays=WEEKDAYS,
            chamber_form=chamber_form,
        ),
        status_code,
    )


@app.route("/doctor/profile", methods=["GET", "POST"])
@login_required
@role_required("doctor")
def doctor_profile():
    """A signed-in doctor's profile and 7-day chamber schedule (BMDC number is read-only).

    Template: doctor_profile.html (GET 200; validation failure 400 with the entered values kept).
    Context:
        doctor (Staff): the signed-in doctor (doctor.bmdc_number shown read-only,
            doctor.sorted_chambers = saved schedule, doctor.center = primary center).
        form (dict): full_name, specialty, qualification, center_id (str values).
        specialties (tuple[str]), chamber_centers (list[MedicalCenter]), weekdays (tuple[str]),
        chamber_form (dict day -> {available, center_id, start, end, room}) - exactly as for
            register_doctor.html.
    Form fields (POST): csrf_token, full_name, specialty, qualification, center_id and the
        chamber_<D>_* fields (see register_doctor). Saving replaces the doctor's whole chamber set
        atomically (at least one available day is required); then flash 'success' + 302 back here.
    """
    db = get_db()
    doctor = g.staff
    if request.method == "GET":
        form = {
            "full_name": doctor.full_name or "",
            "specialty": doctor.specialty or "",
            "qualification": doctor.qualification or "",
            "center_id": str(doctor.center_id) if doctor.center_id else "",
        }
        return _render_doctor_profile(doctor, form, chamber_form_from_doctor(doctor))

    form = {key: _form_value(key) for key in ("full_name", "specialty", "qualification", "center_id")}
    errors = _validate_doctor_profile_fields(form)
    chambers, chamber_errors, chamber_form = parse_chamber_form(request.form, db)
    errors.extend(chamber_errors)
    primary_center, center_errors = _resolve_primary_center(db, form["center_id"], chambers)
    errors.extend(center_errors)
    if errors:
        _flash_errors(errors)
        return _render_doctor_profile(doctor, form, chamber_form, 400)

    doctor.full_name = form["full_name"]
    doctor.specialty = form["specialty"]
    doctor.qualification = form["qualification"]
    doctor.center_id = primary_center.id if primary_center is not None else None
    doctor.chambers = [
        DoctorChamber(
            center_id=chamber["center_id"],
            day_of_week=chamber["day_of_week"],
            start_time=chamber["start_time"],
            end_time=chamber["end_time"],
            room_or_floor=chamber["room_or_floor"],
            is_available=True,
        )
        for chamber in chambers
    ]
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        app.logger.exception("Saving the profile of doctor #%s failed", doctor.id)
        flash("Your profile could not be saved; nothing was changed. Please try again.", "danger")
        return _render_doctor_profile(doctor, form, chamber_form, 500)

    session["full_name"] = doctor.full_name
    flash(
        f"Profile saved with {len(chambers)} chamber day(s). Patients now see your updated availability.",
        "success",
    )
    return redirect(url_for("doctor_profile"))


# --------------------------------------------------------------------------- dashboard


@app.route("/live/version")
def live_version_endpoint():
    """Live-update poll target: {"v": <int>} for signed-in staff, 401 JSON otherwise.

    The number increases with every committed change made by anyone (staff portal, pharmacy
    site or patient app). static/js/nhrs.js polls it every few seconds and refreshes the
    page's data-live-region blocks in place when it moves.
    """
    staff = get_current_staff()
    if staff is None:
        response = jsonify({"error": "not signed in"})
        response.status_code = 401
    else:
        response = jsonify({"v": live_version(get_db())})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/dashboard")
@login_required
def dashboard():
    """Clinical dashboard for admins, doctors and assistants (pharmacists -> 302 pharmacy_home).

    Template: dashboard.html
    Context:
        query (str): the ?q= patient search text ('' when not searching).
        search_results (list[Patient]): up to 50 patients whose national_id, unique_id or
            full_name contains query (case-insensitive); [] without a query.
        metrics (dict): total_patients (int), total_records (int), total_blocks (int),
            chain_valid (bool), chain_errors (list[str]), pending_intakes (int, all
            pending_assignment appointments), my_queue (int, the doctor's queue length, else 0),
            pending_doctor_approvals (int, unapproved doctors - meaningful for admins).
        doctor_queue (list[Appointment]): doctors only - "My Queue":
            appointments with doctor_id == current doctor and status assigned / in_consultation,
            oldest first (appointment.patient, .center, .symptoms, .status_label,
            .suggested_specialty_list, .assigned_at are ready to use); [] for other roles.
        pending_intakes (list[Appointment]): assistants and admins only - status
            pending_assignment, oldest first, each rendered with an inline "Book" form (the doctor the PATIENT chose; nothing pre-selected)
            (POST url_for('assign_appointment', appointment_id=a.id) with doctor_id, optional
            center_id, next=url_for('dashboard')); [] for doctors.
        assignable_doctors (list[Staff]): approved listable doctors (use doctor_label(d) for the
            option text: name, specialty and primary center).
        recommended_doctor_ids (dict[int, list[int]]): appointment.id -> ids of doctors whose
            specialty matches the triage suggestions (pre-select / mark "recommended").
        recent_records (list[MedicalRecord]): the 10 most recent medical records (record.patient,
            record.uploaded_by_name, record.blockchain_block_index, record.record_type_label).
            Doctors only see records of patients who were assigned to THEM (any appointment
            with doctor_id == the doctor); everyone else sees all records.
        metrics also carries, for doctors: my_patients (distinct assigned patients),
            my_patient_records (records of those patients), in_consultation (int).
        is_doctor (bool), can_assign (bool: assistant/admin), can_register_patients (bool:
            assistant/admin - doctors no longer register patients), can_audit (bool: admin).
    """
    staff = g.staff
    if staff.role == "pharmacist":
        return redirect(url_for("pharmacy_home"))
    db = get_db()

    query = _clean(request.args.get("q"), 100)
    search_results: List[Patient] = []
    if query:
        search_results = (
            db.query(Patient)
            .filter(_patient_search_clause(query))
            .order_by(Patient.full_name.asc(), Patient.id.asc())
            .limit(SEARCH_RESULT_LIMIT)
            .all()
        )

    summary = chain_summary(db)
    doctor_queue: List[Appointment] = []
    if staff.role == "doctor":
        doctor_queue = (
            db.query(Appointment)
            .options(joinedload(Appointment.patient), joinedload(Appointment.center))
            .filter(Appointment.doctor_id == staff.id, Appointment.status.in_(QUEUE_STATUSES))
            .order_by(Appointment.created_at.asc(), Appointment.id.asc())
            .all()
        )

    pending_intakes: List[Appointment] = []
    if staff.role in ("assistant", "admin"):
        pending_intakes = (
            db.query(Appointment)
            .options(joinedload(Appointment.patient), joinedload(Appointment.center))
            .filter(Appointment.status == "pending_assignment")
            .order_by(Appointment.created_at.asc(), Appointment.id.asc())
            .all()
        )

    doctors = assignable_doctors(db)
    records_query = db.query(MedicalRecord).options(
        joinedload(MedicalRecord.patient),
        joinedload(MedicalRecord.uploaded_by),
        joinedload(MedicalRecord.blockchain_block),
    )
    my_patient_ids = None
    if staff.role == "doctor":
        # A doctor only sees records of patients who were assigned to them.
        my_patient_ids = select(Appointment.patient_id).where(Appointment.doctor_id == staff.id).distinct()
        records_query = records_query.filter(MedicalRecord.patient_id.in_(my_patient_ids))
    recent_records = (
        records_query.order_by(MedicalRecord.uploaded_at.desc(), MedicalRecord.id.desc())
        .limit(RECENT_RECORD_LIMIT)
        .all()
    )
    metrics = {
        "total_patients": db.query(func.count(Patient.id)).scalar() or 0,
        "total_records": db.query(func.count(MedicalRecord.id)).scalar() or 0,
        "total_blocks": summary["total_blocks"],
        "chain_valid": summary["valid"],
        "chain_errors": summary["errors"],
        "pending_intakes": db.query(func.count(Appointment.id))
        .filter(Appointment.status == "pending_assignment")
        .scalar()
        or 0,
        "my_queue": len(doctor_queue),
        "pending_doctor_approvals": db.query(func.count(Staff.id))
        .filter(Staff.role == "doctor", Staff.is_approved.is_(False))
        .scalar()
        or 0,
        "pending_pharmacy_approvals": db.query(func.count(Staff.id))
        .filter(Staff.role == "pharmacist", Staff.is_approved.is_(False))
        .scalar()
        or 0,
    }
    if my_patient_ids is not None:
        metrics["my_patients"] = (
            db.query(func.count(func.distinct(Appointment.patient_id)))
            .filter(Appointment.doctor_id == staff.id)
            .scalar()
            or 0
        )
        metrics["my_patient_records"] = (
            db.query(func.count(MedicalRecord.id)).filter(MedicalRecord.patient_id.in_(my_patient_ids)).scalar() or 0
        )
        metrics["in_consultation"] = sum(1 for a in doctor_queue if a.status == "in_consultation")
    return render_template(
        "dashboard.html",
        query=query,
        search_results=search_results,
        metrics=metrics,
        doctor_queue=doctor_queue,
        pending_intakes=pending_intakes,
        assignable_doctors=doctors,
        recommended_doctor_ids=_recommended_doctor_ids(pending_intakes, doctors),
        recent_records=recent_records,
        is_doctor=staff.role == "doctor",
        can_assign=staff.role in ("assistant", "admin"),
        can_register_patients=staff.role in ("admin", "assistant"),
        can_audit=staff.role == "admin",
    )


# --------------------------------------------------------------------------- appointments (intake & assignment)


def _blank_intake_form(staff: Staff) -> dict:
    center = _staff_intake_center(staff)
    return {
        "health_id": _clean(request.args.get("health_id"), 50),
        "symptoms": "",
        "center_id": str(center.id) if center is not None else "",
        "doctor_id": "",
        "next": "",
    }


def _render_appointments_page(form: Optional[dict] = None, status_code: int = 200):
    db = get_db()
    staff = g.staff
    status_filter = _clean(request.args.get("status"), 30)
    if status_filter not in APPOINTMENT_STATUSES and status_filter != "active":
        status_filter = ""
    query = _clean(request.args.get("q"), 100)

    listing = db.query(Appointment).options(
        joinedload(Appointment.patient),
        joinedload(Appointment.doctor).joinedload(Staff.center),
        joinedload(Appointment.center),
        joinedload(Appointment.assigned_by),
    )
    if status_filter == "active":
        listing = listing.filter(Appointment.status != "completed")
    elif status_filter:
        listing = listing.filter(Appointment.status == status_filter)
    if query:
        listing = listing.filter(Appointment.patient_id.in_(select(Patient.id).where(_patient_search_clause(query))))
    rows = (
        listing.order_by(Appointment.created_at.desc(), Appointment.id.desc())
        .limit(APPOINTMENT_LIST_LIMIT)
        .all()
    )

    counts = {status: 0 for status in APPOINTMENT_STATUSES}
    for status, count in db.query(Appointment.status, func.count(Appointment.id)).group_by(Appointment.status):
        counts[status] = count
    counts["all"] = sum(counts[status] for status in APPOINTMENT_STATUSES)
    counts["active"] = counts["all"] - counts["completed"]

    doctors = assignable_doctors(db)
    return (
        render_template(
            "appointments.html",
            appointments=rows,
            status_filter=status_filter,
            query=query,
            status_labels=APPOINTMENT_STATUS_LABELS,
            status_counts=counts,
            assignable_doctors=doctors,
            recommended_doctor_ids=_recommended_doctor_ids(rows, doctors),
            intake_centers=intake_centers(db),
            form=form if form is not None else _blank_intake_form(staff),
            my_center=staff.center,
            list_limit=APPOINTMENT_LIST_LIMIT,
        ),
        status_code,
    )


def _handle_create_appointment():
    """Shared POST handler of /appointments and /appointments/create (walk-in symptom intake)."""
    db = get_db()
    staff = g.staff
    form = {key: _form_value(key) for key in ("health_id", "symptoms", "center_id", "doctor_id", "next")}
    errors: List[str] = []

    patient = None
    if not form["health_id"]:
        errors.append("Enter the patient's National ID (NID) or Unique ID (UID).")
    else:
        patient = lookup_patient_by_health_id(db, form["health_id"])
        if patient is None:
            errors.append(
                f"No patient found with NID or Unique ID {form['health_id']}. Register the patient first."
            )

    if len(form["symptoms"]) < 3:
        errors.append("Describe the patient's symptoms (at least 3 characters).")
    elif len(form["symptoms"]) > MAX_SYMPTOMS_LENGTH:
        errors.append(f"Symptoms must be at most {MAX_SYMPTOMS_LENGTH} characters.")

    center = None
    if form["center_id"]:
        center = _approved_intake_center(db, _parse_int(form["center_id"]))
        if center is None:
            errors.append("The selected center is not an approved medical or diagnostic center.")

    doctor = None
    if form["doctor_id"]:
        doctor = _listable_doctor(db, _parse_int(form["doctor_id"]))
        if doctor is None:
            errors.append("The selected doctor is not an approved doctor at an approved facility.")

    if errors:
        _flash_errors(errors)
        return _render_appointments_page(form=form, status_code=400)

    if center is None:
        center = _staff_intake_center(staff)
    if center is None and doctor is not None:
        center = _doctor_intake_center(doctor)

    suggestions = [entry["specialty"] for entry in analyze_symptoms(form["symptoms"], patient.age)]
    appointment = Appointment(
        patient=patient,
        center=center,
        symptoms=form["symptoms"],
        suggested_specialties=json.dumps(suggestions),
        status="pending_assignment",
    )
    if doctor is not None:
        # The doctor the patient asked for at the front desk (never chosen automatically).
        appointment.doctor = doctor
        appointment.assigned_by_id = staff.id
        appointment.assigned_at = utcnow()
        appointment.status = "assigned"
    db.add(appointment)
    if doctor is not None:
        db.flush()
        notifications.appointment_booked(db, appointment, doctor, by_patient=False)
    db.commit()

    message = (
        f"Symptom intake #{appointment.id} recorded for {patient.full_name} ({patient.health_id}). "
        f"Suggested specialties: {', '.join(suggestions)}."
    )
    if doctor is not None:
        message += f" Booked with {doctor.full_name} ({doctor.specialty or 'Doctor'})."
    flash(message, "success")
    flags = detect_red_flags(form["symptoms"])
    if flags:
        # Stays on screen until closed (see base.html / nhrs.js).
        flash(
            f"Possible emergency for {patient.full_name}: reported {', '.join(flags)}. Send the patient to the "
            f"emergency department or call {EMERGENCY_NUMBER} now; do not wait for the appointment.",
            "emergency",
        )
    return redirect(_safe_redirect_target(form["next"], allow_absolute=False) or url_for("appointments"))


@app.route("/appointments", methods=["GET", "POST"])
@login_required
@role_required("assistant", "admin")
def appointments():
    """All appointments with filters, walk-in symptom intake and doctor assignment.

    Template: appointments.html (GET 200; a POST behaves exactly like create_appointment and
    re-renders this page with 400 on validation errors).
    Context:
        appointments (list[Appointment]): newest first, at most list_limit rows, filtered by
            ?status= and ?q= (appointment.patient, .doctor, .doctor.center, .center,
            .assigned_by, .symptoms, .suggested_specialty_list, .status, .status_label,
            .created_at, .assigned_at, .completed_at).
        status_filter (str): '' (all), 'active' (not completed) or one of APPOINTMENT_STATUSES.
        query (str): ?q= text matched against NID, Unique ID or patient name.
        status_labels (dict): APPOINTMENT_STATUS_LABELS.
        status_counts (dict): status -> int for every status, plus 'all' and 'active'.
        assignable_doctors (list[Staff]): approved listable doctors (doctor_label(d) for options).
        recommended_doctor_ids (dict[int, list[int]]): appointment.id -> matching doctor ids.
        intake_centers (list[MedicalCenter]): approved medical + diagnostic centers.
        form (dict): walk-in intake values health_id, symptoms, center_id, doctor_id, next
            (center_id defaults to the staff member's own medical/diagnostic center; ?health_id=
            pre-fills the patient).
        my_center (MedicalCenter | None): the signed-in staff member's facility.
        list_limit (int): maximum rows listed (200).
    Walk-in form: POST url_for('create_appointment') (or this URL) with health_id, symptoms,
        center_id (optional), doctor_id (optional -> assigned immediately), next (optional).
    Assign form: POST url_for('assign_appointment', appointment_id=a.id) with doctor_id,
        center_id (optional), next (optional).
    """
    if request.method == "POST":
        return _handle_create_appointment()
    return _render_appointments_page()


@app.route("/appointments/create", methods=["POST"])
@login_required
@role_required("assistant", "admin")
def create_appointment():
    """Walk-in symptom intake (assistant / admin).

    Form fields: csrf_token, health_id (NID or Unique ID), symptoms (3-2000 chars), center_id
    (optional approved medical/diagnostic center; default = the staff member's own center when it
    is medical/diagnostic), doctor_id (optional approved doctor -> status 'assigned' immediately),
    next (optional safe relative URL to return to).
    suggested_specialties = JSON list of analyze_symptoms(symptoms, patient.age) specialty names.
    Success: flash + 302 to next or appointments. Errors: appointments.html re-rendered with 400.
    """
    return _handle_create_appointment()


@app.route("/appointments/<int:appointment_id>/assign", methods=["POST"])
@login_required
@role_required("assistant", "admin")
def assign_appointment(appointment_id):
    """Book (or change) the doctor the patient chose for an appointment (never chosen automatically).

    Form fields: csrf_token, doctor_id (required; approved listable doctor), center_id (optional
    approved medical/diagnostic center), next (optional safe relative URL, e.g. the dashboard).
    Sets doctor_id, assigned_by_id, assigned_at and status 'assigned'; center = the one given,
    else the existing one, else the staff member's center, else the doctor's primary center.
    Completed appointments cannot be reassigned (warning flash). Unknown appointment -> 404.
    Success: flash + 302 to next or appointments. Invalid input: appointments.html with 400.
    """
    db = get_db()
    appointment = _get_or_404(Appointment, appointment_id, f"Appointment #{appointment_id} was not found.")
    next_target = _safe_redirect_target(request.form.get("next"), allow_absolute=False)

    if appointment.status == "completed":
        flash(f"Appointment #{appointment.id} is already completed and cannot be changed.", "warning")
        return redirect(next_target or url_for("appointments"))

    errors: List[str] = []
    doctor = _listable_doctor(db, _parse_int(request.form.get("doctor_id")))
    if doctor is None:
        errors.append("Choose the approved doctor the patient wants to see.")
    center = None
    center_raw = _form_value("center_id")
    if center_raw:
        center = _approved_intake_center(db, _parse_int(center_raw))
        if center is None:
            errors.append("The selected center is not an approved medical or diagnostic center.")
    if errors:
        _flash_errors(errors)
        return _render_appointments_page(status_code=400)

    if center is None:
        center = appointment.center or _staff_intake_center(g.staff) or _doctor_intake_center(doctor)

    previous = appointment.doctor
    changed = previous is None or previous.id != doctor.id or appointment.status != "assigned"
    appointment.doctor = doctor
    appointment.assigned_by_id = g.staff.id
    appointment.assigned_at = utcnow()
    appointment.status = "assigned"
    if center is not None:
        appointment.center = center
    if changed:
        notifications.appointment_booked(db, appointment, doctor, by_patient=False, previous_doctor=previous)
    db.commit()

    patient = appointment.patient
    flash(
        f"Appointment #{appointment.id} for {patient.full_name} ({patient.health_id}) booked with "
        f"{doctor.full_name} ({doctor.specialty or 'Doctor'}).",
        "success",
    )
    return redirect(next_target or url_for("appointments"))


def _appointment_action_target(appointment: Appointment) -> str:
    return _safe_redirect_target(request.form.get("next"), allow_absolute=False) or url_for(
        "patient_detail", health_id=appointment.patient.health_id
    )


@app.route("/appointments/<int:appointment_id>/start", methods=["POST"])
@login_required
@role_required("doctor", "admin")
def start_consultation(appointment_id):
    """Mark an assigned appointment 'in_consultation'.

    Form fields: csrf_token, next (optional safe relative URL; default = the patient's chart).
    Only the assigned doctor (or an admin) may start it; completed appointments and appointments
    without a doctor are refused with a flash. Unknown appointment -> 404.
    """
    db = get_db()
    staff = g.staff
    appointment = _get_or_404(Appointment, appointment_id, f"Appointment #{appointment_id} was not found.")
    target = _appointment_action_target(appointment)

    if staff.role != "admin" and appointment.doctor_id != staff.id:
        flash("Access denied. Only the assigned doctor or an administrator can start this consultation.", "danger")
        return redirect(url_for("dashboard"))
    if appointment.status == "completed":
        flash(f"Appointment #{appointment.id} is already completed.", "warning")
        return redirect(target)
    if appointment.status == "in_consultation":
        flash(f"The consultation for appointment #{appointment.id} is already in progress.", "info")
        return redirect(target)
    if appointment.doctor_id is None:
        flash(f"Appointment #{appointment.id} has no doctor yet: the patient has not chosen one.", "warning")
        return redirect(target)

    appointment.status = "in_consultation"
    notifications.consultation_started(db, appointment)
    db.commit()
    flash(
        f"Consultation started for {appointment.patient.full_name} (appointment #{appointment.id}).",
        "success",
    )
    return redirect(target)


@app.route("/appointments/<int:appointment_id>/complete", methods=["POST"])
@login_required
@role_required("doctor", "admin")
def complete_appointment(appointment_id):
    """Mark an appointment 'completed' and stamp completed_at.

    Form fields: csrf_token, next (optional safe relative URL; default = the patient's chart).
    Only the assigned doctor (or an admin) may complete it. Unknown appointment -> 404.
    """
    db = get_db()
    staff = g.staff
    appointment = _get_or_404(Appointment, appointment_id, f"Appointment #{appointment_id} was not found.")
    target = _appointment_action_target(appointment)

    if staff.role != "admin" and appointment.doctor_id != staff.id:
        flash("Access denied. Only the assigned doctor or an administrator can complete this appointment.", "danger")
        return redirect(url_for("dashboard"))
    if appointment.status == "completed":
        flash(f"Appointment #{appointment.id} is already completed.", "info")
        return redirect(target)

    appointment.status = "completed"
    appointment.completed_at = utcnow()
    notifications.appointment_completed(db, appointment)
    db.commit()
    flash(f"Appointment #{appointment.id} for {appointment.patient.full_name} marked as completed.", "success")
    return redirect(target)


# --------------------------------------------------------------------------- patients


def _render_register_patient(form: dict, status_code: int = 200):
    age_preview = None
    if form.get("date_of_birth"):
        try:
            age_preview = calculate_age(form["date_of_birth"])
        except ValueError:
            age_preview = None
    return (
        render_template(
            "register_patient.html",
            form=form,
            genders=GENDERS,
            adult_age=ADULT_AGE,
            today_iso=utcnow().date().isoformat(),
            age_preview=age_preview,
            min_password_length=MIN_PASSWORD_LENGTH,
        ),
        status_code,
    )


@app.route("/patients/register", methods=["GET", "POST"])
@login_required
@role_required("admin", "assistant")
def register_patient():
    """Register a patient at the clinic desk (age-dynamic NID / Unique ID rules).

    Template: register_patient.html (GET 200; validation errors 400; duplicate NID / e-mail 409).
    Context:
        form (dict): full_name, date_of_birth ('YYYY-MM-DD'), gender, phone, email, national_id
            (str values; passwords are never echoed back).
        genders (tuple[str]): ('Male', 'Female', 'Other').
        adult_age (int): 18 - aged >= 18 must enter a National ID; < 18 shows the notice
            "Unique ID will be auto-generated" (toggle with JS on the date-of-birth field).
        today_iso (str): today's date 'YYYY-MM-DD' (max attribute of the date input).
        age_preview (int | None): age computed from the submitted date of birth (re-render only).
        min_password_length (int): 8.
    Form fields (POST): csrf_token, full_name, date_of_birth, gender, phone (optional), email,
        national_id (adults only; ignored for minors), password, confirm_password.
    Success: flash showing the generated Unique ID (or the NID) and 302 to patient_detail.
    """
    form = {key: "" for key in ("full_name", "date_of_birth", "gender", "phone", "email", "national_id")}
    if request.method == "GET":
        return _render_register_patient(form)

    for key in form:
        form[key] = _form_value(key)
    password = request.form.get("password", "") or ""
    confirm_password = request.form.get("confirm_password", "") or ""
    db = get_db()
    try:
        patient = create_patient_account(
            db,
            full_name=form["full_name"],
            date_of_birth=form["date_of_birth"],
            gender=form["gender"],
            email=form["email"],
            password=password,
            national_id=form["national_id"] or None,
            phone=form["phone"] or None,
            confirm_password=confirm_password,
        )
        db.commit()
    except PatientRegistrationError as exc:
        db.rollback()
        _flash_errors(exc.errors)
        return _render_register_patient(form, 409 if exc.conflict else 400)
    except IntegrityError:
        db.rollback()
        flash(
            "A patient with this National ID, Unique ID or e-mail address was registered at the same moment. "
            "Please check the details and try again.",
            "danger",
        )
        return _render_register_patient(form, 409)

    try:
        patient_upload_dir(patient.health_id)
    except (OSError, ValueError):
        app.logger.exception("Could not create the upload folder for patient %s", patient.health_id)

    if patient.national_id:
        flash(
            f"Patient {patient.full_name} registered with National ID (NID) {patient.national_id}. "
            "Use this NID for login, clinic intake and pharmacy lookup.",
            "success",
        )
    else:
        flash(
            f"Patient {patient.full_name} is under {ADULT_AGE}: Unique Health ID {patient.unique_id} was "
            "generated. Give this Unique ID to the patient or guardian - it is used for login, clinic "
            "intake and pharmacy lookup.",
            "success",
        )
    return redirect(url_for("patient_detail", health_id=patient.health_id))


def _blank_order_form(default_appointment_id: str = "") -> dict:
    return {"test_name": "", "instructions": "", "appointment_id": default_appointment_id}


def _blank_surgery_form() -> dict:
    return {"procedure_name": "", "urgency": "elective", "notes": "", "scheduled_date": ""}


def _render_patient_chart(
    patient: Patient,
    status_code: int = 200,
    order_form: Optional[dict] = None,
    surgery_form: Optional[dict] = None,
    open_form: Optional[str] = None,
):
    """Build the central chart context (see patient_detail for the full contract)."""
    db = get_db()
    staff = g.staff
    role = staff.role

    appointments_list = (
        db.query(Appointment)
        .options(
            joinedload(Appointment.doctor).joinedload(Staff.center),
            joinedload(Appointment.center),
            joinedload(Appointment.assigned_by),
        )
        .filter(Appointment.patient_id == patient.id)
        .order_by(Appointment.created_at.desc(), Appointment.id.desc())
        .all()
    )
    active_appointments = [a for a in appointments_list if a.status != "completed"]
    my_active = _my_active_appointments(appointments_list, staff)
    appointment_permissions = {}
    for appointment in appointments_list:
        is_owner = role == "admin" or (role == "doctor" and appointment.doctor_id == staff.id)
        appointment_permissions[appointment.id] = {
            "can_start": is_owner and appointment.status == "assigned",
            "can_complete": is_owner and appointment.status in QUEUE_STATUSES,
            "can_assign": role in ("assistant", "admin") and appointment.status != "completed",
        }

    diagnostic_orders = (
        db.query(DiagnosticOrder)
        .options(joinedload(DiagnosticOrder.doctor), joinedload(DiagnosticOrder.result_record))
        .filter(DiagnosticOrder.patient_id == patient.id)
        .order_by(DiagnosticOrder.created_at.desc(), DiagnosticOrder.id.desc())
        .all()
    )
    pending_orders = [order for order in diagnostic_orders if order.status == "ordered"]

    records = (
        db.query(MedicalRecord)
        .options(
            joinedload(MedicalRecord.uploaded_by),
            joinedload(MedicalRecord.blockchain_block),
            selectinload(MedicalRecord.prescription_items).joinedload(PrescriptionItem.doctor),
            selectinload(MedicalRecord.prescription_items).joinedload(PrescriptionItem.dispensed_by),
            selectinload(MedicalRecord.fulfilled_orders),
        )
        .filter(MedicalRecord.patient_id == patient.id)
        .order_by(MedicalRecord.uploaded_at.desc(), MedicalRecord.id.desc())
        .all()
    )
    verifications = {record.id: verify_record(db, record.id) for record in records}
    verified_count = sum(1 for result in verifications.values() if result.get("valid"))
    prescription_groups = [
        _prescription_group(record, list(record.prescription_items), verifications[record.id])
        for record in records
        if record.record_type == "prescription" or record.prescription_items
    ]
    prescription_items = (
        db.query(PrescriptionItem)
        .options(joinedload(PrescriptionItem.doctor), joinedload(PrescriptionItem.dispensed_by))
        .filter(PrescriptionItem.patient_id == patient.id)
        .order_by(PrescriptionItem.created_at.desc(), PrescriptionItem.id.asc())
        .all()
    )
    surgery_orders = (
        db.query(SurgeryOrder)
        .options(joinedload(SurgeryOrder.doctor), joinedload(SurgeryOrder.record))
        .filter(SurgeryOrder.patient_id == patient.id)
        .order_by(SurgeryOrder.created_at.desc(), SurgeryOrder.id.desc())
        .all()
    )

    return (
        render_template(
            "patient_detail.html",
            patient=patient,
            appointments=appointments_list,
            active_appointments=active_appointments,
            my_active_appointments=my_active,
            appointment_permissions=appointment_permissions,
            diagnostic_orders=diagnostic_orders,
            pending_orders=pending_orders,
            records=records,
            diagnostic_records=[r for r in records if r.record_type in DIAGNOSTIC_RECORD_TYPES],
            prescription_records=[r for r in records if r.record_type == "prescription"],
            verifications=verifications,
            integrity_summary={
                "total": len(records),
                "verified": verified_count,
                "tampered": len(records) - verified_count,
            },
            prescription_groups=prescription_groups,
            prescription_items=prescription_items,
            surgery_orders=surgery_orders,
            surgery_urgencies=SURGERY_URGENCY_LABELS,
            surgery_statuses=SURGERY_STATUS_LABELS,
            order_form=order_form if order_form is not None else _blank_order_form(_default_appointment_id(my_active)),
            surgery_form=surgery_form if surgery_form is not None else _blank_surgery_form(),
            open_form=open_form,
            can_order=role in ("doctor", "admin"),
            can_upload=role in ("assistant", "admin"),
            can_prescribe=role in ("doctor", "admin"),
            can_assign=role in ("assistant", "admin"),
            assignable_doctors=assignable_doctors(db) if role in ("assistant", "admin") else [],
            intake_centers=intake_centers(db) if role in ("assistant", "admin") else [],
            history=_patient_history(db, patient),
            active_visit=my_active[0] if my_active else None,
        ),
        status_code,
    )


@app.route("/patients/<health_id>")
@login_required
@role_required("admin", "doctor", "assistant")
def patient_detail(health_id):
    """Central patient chart, resolved by National ID or Unique ID (unknown -> flash + 302 dashboard).

    Template: patient_detail.html (also re-rendered with 400 by order_diagnosis / order_surgery).
    Context:
        patient (Patient): .full_name, .health_id, .id_label ('NID' | 'UID'), .id_type,
            .national_id, .unique_id, .age, .is_minor, .date_of_birth, .gender, .phone, .email,
            .created_at.
        Section 2 - appointments & reported symptoms:
        appointments (list[Appointment]): all of the patient's appointments, newest first.
        active_appointments (list[Appointment]): the non-completed ones.
        my_active_appointments (list[Appointment]): doctors - their own assigned / in-consultation
            appointments with this patient; admins - every active appointment; else [].
        appointment_permissions (dict[int, dict]): appointment.id -> {can_start, can_complete,
            can_assign} booleans. Start: POST url_for('start_consultation', appointment_id=a.id);
            complete: POST url_for('complete_appointment', appointment_id=a.id); assign: POST
            url_for('assign_appointment', appointment_id=a.id) with doctor_id (+ next).
        Section 3 - diagnostic orders:
        diagnostic_orders (list[DiagnosticOrder]): newest first (.test_name, .instructions,
            .status, .status_label, .doctor, .created_at, .completed_at, .result_record).
        pending_orders (list[DiagnosticOrder]): status 'ordered' only.
        order_form (dict): test_name, instructions, appointment_id - values for the "Order
            Diagnostic Test" form (POST url_for('order_diagnosis', health_id=...)).
        Section 4 - medical records & diagnostic images:
        records (list[MedicalRecord]): newest first (.record_type_label, .description,
            .is_image, .is_pdf, .filename, .file_type, .uploaded_at, .uploaded_by_name,
            .blockchain_block_index, .email_sent, .email_sent_at, .email_recipient,
            .linked_test_names). Preview: url_for('record_file', record_id=r.id); download:
            url_for('record_file', record_id=r.id, download=1); verify:
            url_for('verify_record_route', record_id=r.id) (add format='json' for fetch()).
            verify_record_route redirects back to this chart with the fragment #record-<id>.
        diagnostic_records / prescription_records (list[MedicalRecord]): records split by type.
        verifications (dict[int, dict]): record.id -> verify_record() result (valid, block_index,
            stored_data_hash, computed_file_hash, block_hash, previous_hash, checked_at,
            file_intact, block_intact, link_intact, error?) -> VERIFIED / TAMPERED badges.
        integrity_summary (dict): total, verified, tampered record counts.
        Section 5 - prescribed medicines:
        prescription_groups (list[ViewData] - attribute access, so group.items is the medicine
            list): one per prescription record, newest first: record,
            items (list[PrescriptionItem]), verification (dict), verified (bool),
            integrity_label ('VERIFIED' | 'TAMPERED'), doctor (Staff), dispensed_count,
            pending_count, all_dispensed.
        prescription_items (list[PrescriptionItem]): every medicine of the patient, newest first
            (.is_dispensed, .dispensed_by, .dispensed_at).
        Section 6 - recommended surgeries:
        surgery_orders (list[SurgeryOrder]): newest first (.procedure_name, .urgency,
            .urgency_label, .status, .status_label, .scheduled_date, .notes, .doctor, .record_id).
        surgery_urgencies (dict): SURGERY_URGENCY_LABELS; surgery_statuses (dict).
        surgery_form (dict): procedure_name, urgency, notes, scheduled_date for the "Recommend
            Surgery" form (POST url_for('order_surgery', health_id=...)).
        open_form (str | None): 'order' or 'surgery' when that form was re-rendered with errors.
        Permissions & choices:
        can_order (bool, doctor/admin), can_prescribe (bool, doctor/admin -> link
            url_for('new_prescription', health_id=...)), can_upload (bool, assistant/admin -> link
            url_for('upload_image', health_id=...)), can_assign (bool, assistant/admin).
        assignable_doctors (list[Staff]) and intake_centers (list[MedicalCenter]) for assign /
            walk-in forms (assistant/admin only, else []).
        Past history (loaded for every consultation):
        history (ViewData): _patient_history() - newest-first timeline of visits, prescriptions,
            tests, reports, surgeries and pharmacy purchases plus a summary.
        active_visit (Appointment | None): the doctor's own consultation in progress / assigned
            visit with this patient (the single 'Write prescription' button links to it).
    """
    patient = lookup_patient_by_health_id(get_db(), health_id)
    if patient is None:
        flash(f"No patient found with NID or Unique ID {health_id}.", "warning")
        return redirect(url_for("dashboard"))
    return _render_patient_chart(patient)


def _patient_or_redirect(health_id: str):
    """(patient, None) or (None, redirect response) for patient-scoped actions."""
    patient = lookup_patient_by_health_id(get_db(), health_id)
    if patient is None:
        flash(f"No patient found with NID or Unique ID {health_id}.", "warning")
        return None, redirect(url_for("dashboard"))
    return patient, None


@app.route("/patients/<health_id>/order-diagnosis", methods=["POST"])
@login_required
@role_required("doctor", "admin")
def order_diagnosis(health_id):
    """Order a diagnostic test for the patient (doctor / admin).

    Form fields: csrf_token, test_name (2-150 chars), instructions (optional, <= 2000 chars),
    appointment_id (optional; must belong to this patient).
    Creates DiagnosticOrder(doctor_id=current staff, status 'ordered'); flash + 302 to the chart.
    Validation errors: patient_detail.html re-rendered with 400, order_form kept, open_form='order'.
    """
    patient, response = _patient_or_redirect(health_id)
    if response is not None:
        return response
    db = get_db()
    form = {key: _form_value(key) for key in ("test_name", "instructions", "appointment_id")}
    errors: List[str] = []
    if not 2 <= len(form["test_name"]) <= 150:
        errors.append("Test name must be between 2 and 150 characters.")
    if len(form["instructions"]) > 2000:
        errors.append("Instructions must be at most 2000 characters.")
    appointment = None
    if form["appointment_id"]:
        appointment = _patient_appointment(db, patient, form["appointment_id"])
        if appointment is None:
            errors.append("The selected appointment does not belong to this patient.")
    if errors:
        _flash_errors(errors)
        return _render_patient_chart(patient, 400, order_form=form, open_form="order")

    order = DiagnosticOrder(
        appointment_id=appointment.id if appointment is not None else None,
        patient_id=patient.id,
        doctor_id=g.staff.id,
        test_name=form["test_name"],
        instructions=form["instructions"] or None,
        status="ordered",
    )
    db.add(order)
    notifications.test_ordered(db, order, g.staff)
    db.commit()
    flash(
        f"Diagnostic test '{order.test_name}' ordered for {patient.full_name} (order #{order.id}). "
        "The patient can see it in the NHRS app and visit an approved diagnostic center.",
        "success",
    )
    return redirect(url_for("patient_detail", health_id=patient.health_id))


@app.route("/patients/<health_id>/order-surgery", methods=["POST"])
@login_required
@role_required("doctor", "admin")
def order_surgery(health_id):
    """Recommend a surgical procedure for the patient (doctor / admin).

    Form fields: csrf_token, procedure_name (2-200 chars), urgency ('elective' | 'urgent' |
    'emergency'), notes (optional, <= 2000 chars), scheduled_date (optional 'YYYY-MM-DD').
    status = 'scheduled' when a date is given, else 'recommended'; flash + 302 to the chart.
    Validation errors: patient_detail.html re-rendered with 400, surgery_form kept,
    open_form='surgery'.
    """
    patient, response = _patient_or_redirect(health_id)
    if response is not None:
        return response
    db = get_db()
    form = {key: _form_value(key) for key in ("procedure_name", "urgency", "notes", "scheduled_date")}
    form["urgency"] = form["urgency"].lower() or "elective"
    errors: List[str] = []
    if not 2 <= len(form["procedure_name"]) <= 200:
        errors.append("Procedure name must be between 2 and 200 characters.")
    if form["urgency"] not in SURGERY_URGENCIES:
        errors.append("Urgency must be Elective, Urgent or Emergency.")
    if len(form["notes"]) > 2000:
        errors.append("Notes must be at most 2000 characters.")
    if form["scheduled_date"] and _parse_iso_date(form["scheduled_date"]) is None:
        errors.append("Scheduled date must be a real date in YYYY-MM-DD format.")
    if errors:
        _flash_errors(errors)
        return _render_patient_chart(patient, 400, surgery_form=form, open_form="surgery")

    surgery = SurgeryOrder(
        patient_id=patient.id,
        doctor_id=g.staff.id,
        procedure_name=form["procedure_name"],
        urgency=form["urgency"],
        notes=form["notes"] or None,
        scheduled_date=form["scheduled_date"] or None,
        status="scheduled" if form["scheduled_date"] else "recommended",
    )
    db.add(surgery)
    notifications.surgery_recommended(db, surgery, g.staff)
    db.commit()
    flash(
        f"{surgery.urgency_label} surgery '{surgery.procedure_name}' {surgery.status_label.lower()} for "
        f"{patient.full_name}" + (f" on {surgery.scheduled_date}." if surgery.scheduled_date else "."),
        "success",
    )
    return redirect(url_for("patient_detail", health_id=patient.health_id))


# --------------------------------------------------------------------------- prescriptions


def _blank_medicine_row() -> dict:
    return {"medicine_name": "", "dosage": "", "frequency": "", "duration": "", "instructions": ""}


def _blank_surgery_row() -> dict:
    return {"procedure_name": "", "urgency": "elective", "notes": "", "scheduled_date": ""}


def _parse_medicine_rows(form) -> Tuple[List[dict], List[str]]:
    """Repeated medicine rows -> (rows as entered, errors). Rows with a blank name are ignored."""
    columns = (
        form.getlist("medicine_name"),
        form.getlist("dosage"),
        form.getlist("frequency"),
        form.getlist("duration"),
        form.getlist("medicine_instructions"),
    )
    rows: List[dict] = []
    errors: List[str] = []
    for number, values in enumerate(zip_longest(*columns, fillvalue=""), start=1):
        name, dosage, frequency, duration, instructions = (str(value or "").strip() for value in values)
        row = {
            "medicine_name": name,
            "dosage": dosage,
            "frequency": frequency,
            "duration": duration,
            "instructions": instructions,
        }
        if not any(row.values()):
            continue
        rows.append(row)
        if not name:
            continue
        missing = [label for key, label in (("dosage", "dosage"), ("frequency", "frequency"), ("duration", "duration")) if not row[key]]
        if missing:
            errors.append(f"Medicine {number} ({name}): enter the {', '.join(missing)}.")
        if len(name) > 150:
            errors.append(f"Medicine {number}: the name must be at most 150 characters.")
        if any(len(row[key]) > 100 for key in ("dosage", "frequency", "duration")):
            errors.append(f"Medicine {number} ({name[:40]}): dosage, frequency and duration must be at most 100 characters each.")
        if len(instructions) > 500:
            errors.append(f"Medicine {number} ({name[:40]}): instructions must be at most 500 characters.")
    return rows, errors


def _parse_surgery_rows(form) -> Tuple[List[dict], List[str]]:
    """Repeated surgery rows -> (rows as entered, errors). Rows with a blank procedure are ignored."""
    columns = (
        form.getlist("surgery_procedure"),
        form.getlist("surgery_urgency"),
        form.getlist("surgery_notes"),
        form.getlist("surgery_date"),
    )
    rows: List[dict] = []
    errors: List[str] = []
    for number, values in enumerate(zip_longest(*columns, fillvalue=""), start=1):
        procedure, urgency, notes, scheduled = (str(value or "").strip() for value in values)
        row = {
            "procedure_name": procedure,
            "urgency": urgency.lower() or "elective",
            "notes": notes,
            "scheduled_date": scheduled,
        }
        if not procedure and not notes and not scheduled:
            continue
        rows.append(row)
        if not procedure:
            continue
        if not 2 <= len(procedure) <= 200:
            errors.append(f"Surgery {number}: the procedure name must be between 2 and 200 characters.")
        if row["urgency"] not in SURGERY_URGENCIES:
            errors.append(f"Surgery {number} ({procedure[:40]}): urgency must be Elective, Urgent or Emergency.")
        if scheduled and _parse_iso_date(scheduled) is None:
            errors.append(f"Surgery {number} ({procedure[:40]}): the scheduled date must be YYYY-MM-DD.")
        if len(notes) > 2000:
            errors.append(f"Surgery {number} ({procedure[:40]}): notes must be at most 2000 characters.")
    return rows, errors


def _render_prescription_form(
    patient: Patient,
    form: dict,
    medicine_rows: Sequence[dict],
    surgery_rows: Sequence[dict],
    status_code: int = 200,
):
    db = get_db()
    recent_reports = (
        db.query(MedicalRecord)
        .options(joinedload(MedicalRecord.blockchain_block), selectinload(MedicalRecord.fulfilled_orders))
        .filter(MedicalRecord.patient_id == patient.id, MedicalRecord.record_type.in_(DIAGNOSTIC_RECORD_TYPES))
        .order_by(MedicalRecord.uploaded_at.desc(), MedicalRecord.id.desc())
        .limit(10)
        .all()
    )
    return (
        render_template(
            "new_prescription.html",
            patient=patient,
            form=form,
            medicine_rows=[dict(row) for row in medicine_rows] or [_blank_medicine_row()],
            surgery_rows=[dict(row) for row in surgery_rows],
            blank_medicine_row=_blank_medicine_row(),
            blank_surgery_row=_blank_surgery_row(),
            surgery_urgencies=SURGERY_URGENCY_LABELS,
            active_appointments=_active_appointments(db, patient),
            recent_reports=recent_reports,
            prescriber=g.staff,
            id_label="National ID" if patient.national_id else "Unique Health ID",
            history=_patient_history(db, patient),
        ),
        status_code,
    )


@app.route("/records/new-prescription/<health_id>", methods=["GET", "POST"])
@login_required
@role_required("doctor", "admin")
def new_prescription(health_id):
    """Digitally signed prescription: structured medicines + surgeries -> PDF anchored on the chain.

    Template: new_prescription.html (GET 200; validation errors 400; storage failure 500).
    Context:
        patient (Patient): the patient being prescribed for.
        form (dict): diagnosis, clinical_notes, follow_up, description (str), appointment_id (str;
            on GET pre-selected from ?appointment_id= or the doctor's consultation in progress),
            complete_appointment (bool).
        medicine_rows (list[dict]): at least one row; keys medicine_name, dosage, frequency,
            duration, instructions. Render each row with the REPEATED form fields
            medicine_name, dosage, frequency, duration, medicine_instructions.
        surgery_rows (list[dict]): may be empty; keys procedure_name, urgency, notes,
            scheduled_date. Repeated form fields: surgery_procedure, surgery_urgency,
            surgery_notes, surgery_date.
        blank_medicine_row / blank_surgery_row (dict): empty row templates for "Add row" JS.
        surgery_urgencies (dict): SURGERY_URGENCY_LABELS.
        active_appointments (list[Appointment]): the patient's non-completed appointments
            (appointment_id select + "mark the appointment completed" checkbox).
        recent_reports (list[MedicalRecord]): the patient's 10 latest diagnostic reports.
        history (ViewData): the patient's past history (see _patient_history) shown beside the form.
        prescriber (Staff): the signed-in doctor / admin (name, specialty, BMDC, qualification).
        id_label (str): 'National ID' or 'Unique Health ID' (as printed on the PDF).
    Form fields (POST, multipart/form-data): csrf_token, diagnosis, clinical_notes, follow_up,
        description (optional summary), appointment_id (optional), complete_appointment ('1'),
        repeated medicine and surgery fields above, prescription_file (optional genuine PDF).
    Rules: at least one medicine row, one surgery row or an uploaded PDF; diagnosis required
    unless a PDF is uploaded; a named medicine needs dosage, frequency and duration.
    Without an upload the PDF is generated by build_prescription_pdf(). The record, its block,
    every PrescriptionItem / SurgeryOrder and (optionally) the completed appointment are committed
    in ONE transaction. Success: flash record id + block index + SHA-256 prefix, 302 to the chart.
    """
    patient, response = _patient_or_redirect(health_id)
    if response is not None:
        return response
    db = get_db()
    staff = g.staff

    if request.method == "GET":
        active = _active_appointments(db, patient)
        requested = _parse_int(request.args.get("appointment_id"))
        default_id = ""
        if requested is not None and any(a.id == requested for a in active):
            default_id = str(requested)
        else:
            default_id = _default_appointment_id(_my_active_appointments(active, staff))
        form = {
            "diagnosis": "",
            "clinical_notes": "",
            "follow_up": "",
            "description": "",
            "appointment_id": default_id,
            "complete_appointment": bool(default_id),
        }
        return _render_prescription_form(patient, form, [_blank_medicine_row()], [])

    form = {key: _form_value(key) for key in ("diagnosis", "clinical_notes", "follow_up", "description", "appointment_id")}
    form["complete_appointment"] = _is_checked(request.form.get("complete_appointment"))
    medicine_rows, medicine_errors = _parse_medicine_rows(request.form)
    surgery_rows, surgery_errors = _parse_surgery_rows(request.form)
    errors = medicine_errors + surgery_errors

    uploaded = request.files.get("prescription_file")
    has_upload = uploaded is not None and bool(uploaded.filename)
    file_bytes = b""
    if has_upload:
        file_bytes = uploaded.read()
        mime_type, _extension = detect_mime(file_bytes)
        if not file_bytes:
            errors.append("The uploaded prescription file is empty.")
        elif mime_type != "application/pdf":
            errors.append("Uploaded prescriptions must be genuine PDF documents (the file signature is checked).")

    medicines = [row for row in medicine_rows if row["medicine_name"]]
    surgeries = [row for row in surgery_rows if row["procedure_name"]]
    if not medicines and not surgeries and not has_upload:
        errors.append("Add at least one medicine or recommended surgery, or upload a signed prescription PDF.")
    if not form["diagnosis"] and not has_upload:
        errors.append("A diagnosis is required (unless you upload a signed prescription PDF).")
    if len(form["diagnosis"]) > 500:
        errors.append("Diagnosis must be at most 500 characters.")
    if len(form["clinical_notes"]) > MAX_NOTES_LENGTH:
        errors.append(f"Clinical notes must be at most {MAX_NOTES_LENGTH} characters.")
    if len(form["follow_up"]) > 500:
        errors.append("Follow-up advice must be at most 500 characters.")
    if len(form["description"]) > MAX_DESCRIPTION_LENGTH:
        errors.append(f"The record summary must be at most {MAX_DESCRIPTION_LENGTH} characters.")

    appointment = None
    complete_target = None
    if form["appointment_id"]:
        appointment = _patient_appointment(db, patient, form["appointment_id"])
        if appointment is None:
            errors.append("The selected appointment does not belong to this patient.")
        elif form["complete_appointment"] and appointment.status != "completed":
            if staff.role != "admin" and appointment.doctor_id != staff.id:
                errors.append(
                    f"Appointment #{appointment.id} is not assigned to you; only the assigned doctor or an "
                    "administrator can complete it."
                )
            else:
                complete_target = appointment

    if errors:
        _flash_errors(errors)
        return _render_prescription_form(patient, form, medicine_rows, surgery_rows, 400)

    issued_at = utcnow()
    if has_upload:
        filename = unique_filename(uploaded.filename, ".pdf")
    else:
        center = appointment.center if appointment is not None and appointment.center is not None else staff.center
        file_bytes = build_prescription_pdf(
            patient_name=patient.full_name,
            national_id=patient.health_id,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            physician_name=staff.full_name,
            issued_at=issued_at.strftime("%Y-%m-%d %H:%M UTC"),
            diagnosis=form["diagnosis"],
            medications=format_medication_lines(medicines),
            clinical_notes=form["clinical_notes"],
            follow_up=form["follow_up"],
            surgeries=format_surgery_lines(surgeries) or None,
            id_label="National ID" if patient.national_id else "Unique Health ID",
            patient_age=patient.age,
            physician_specialty=staff.specialty,
            physician_bmdc=staff.bmdc_number,
            physician_qualification=staff.qualification,
            center_name=center.name if center is not None else None,
        )
        filename = unique_filename(f"prescription_{patient.health_id}", ".pdf")

    summary = form["description"]
    if not summary:
        if form["diagnosis"]:
            summary = f"Prescription - {form['diagnosis']}"
        else:
            summary = "Signed prescription (uploaded PDF)"
        counts = []
        if medicines:
            counts.append(f"{len(medicines)} medicine{'s' if len(medicines) != 1 else ''}")
        if surgeries:
            counts.append(f"{len(surgeries)} recommended surgery" if len(surgeries) == 1 else f"{len(surgeries)} recommended surgeries")
        if counts:
            summary += f" ({', '.join(counts)})"
    elif form["diagnosis"] and form["diagnosis"].lower() not in summary.lower():
        summary = f"{summary} | Diagnosis: {form['diagnosis']}"

    def attach_prescription_rows(record: MedicalRecord, _block) -> None:
        for row in medicines:
            db.add(
                PrescriptionItem(
                    record_id=record.id,
                    patient_id=patient.id,
                    doctor_id=staff.id,
                    medicine_name=row["medicine_name"],
                    dosage=row["dosage"],
                    frequency=row["frequency"],
                    duration=row["duration"],
                    instructions=row["instructions"] or None,
                )
            )
        for row in surgeries:
            db.add(
                SurgeryOrder(
                    patient_id=patient.id,
                    doctor_id=staff.id,
                    record_id=record.id,
                    procedure_name=row["procedure_name"],
                    urgency=row["urgency"],
                    notes=row["notes"] or None,
                    scheduled_date=row["scheduled_date"] or None,
                    status="scheduled" if row["scheduled_date"] else "recommended",
                )
            )
        if complete_target is not None:
            complete_target.status = "completed"
            complete_target.completed_at = utcnow()
            notifications.appointment_completed(db, complete_target)
        notifications.prescription_issued(db, record, staff, len(medicines), len(surgeries))

    try:
        record, block = store_record_with_block(
            db,
            patient=patient,
            uploaded_by_id=staff.id,
            record_type="prescription",
            description=summary,
            file_bytes=file_bytes,
            filename=filename,
            mime_type="application/pdf",
            on_before_commit=attach_prescription_rows,
        )
    except Exception as exc:  # noqa: BLE001 - everything was rolled back by store_record_with_block
        app.logger.exception("Saving a prescription for %s failed", patient.health_id)
        flash(
            f"The prescription could not be saved and nothing was recorded ({exc.__class__.__name__}). "
            "Please try again.",
            "danger",
        )
        return _render_prescription_form(patient, form, medicine_rows, surgery_rows, 500)

    message = (
        f"Prescription #{record.id} issued for {patient.full_name} and anchored to blockchain block "
        f"#{block.index} (SHA-256 {block.data_hash[:16]}...). {len(medicines)} medicine(s), "
        f"{len(surgeries)} recommended surgery(ies) recorded."
    )
    if complete_target is not None:
        message += f" Appointment #{complete_target.id} marked as completed."
    flash(message, "success")
    return redirect(url_for("patient_detail", health_id=patient.health_id))


# --------------------------------------------------------------------------- diagnostic uploads


def _render_upload_form(patient: Patient, form: dict, status_code: int = 200):
    db = get_db()
    return (
        render_template(
            "upload_image.html",
            patient=patient,
            form=form,
            record_types={record_type: RECORD_TYPE_LABELS[record_type] for record_type in DIAGNOSTIC_RECORD_TYPES},
            pending_orders=_pending_orders(db, patient),
            patient_email=patient.email,
            max_upload_mb=MAX_UPLOAD_MB,
            email_transport="smtp" if smtp_enabled() else "outbox",
        ),
        status_code,
    )


@app.route("/records/upload-image/<health_id>", methods=["GET", "POST"])
@login_required
@role_required("assistant", "admin")
def upload_image(health_id):
    """Upload a lab report, scan or diagnostic image, anchor it and e-mail it to the patient.

    Template: upload_image.html (GET 200; validation errors 400; storage failure 500).
    Context:
        patient (Patient): the patient the report belongs to.
        form (dict): record_type (str, default 'lab_report'), description (str),
            diagnostic_order_id (str; on GET pre-selected from ?diagnostic_order_id= or
            ?order_id=), send_email (bool - True on GET, so the checkbox is CHECKED by default).
        record_types (dict): 'lab_report' / 'scan' / 'diagnostic_image' -> label.
        pending_orders (list[DiagnosticOrder]): the patient's 'ordered' diagnostic orders, oldest
            first (.id, .test_name, .instructions, .doctor, .created_at).
        patient_email (str | None): where the report will be e-mailed.
        max_upload_mb (int): 10.
        email_transport (str): 'smtp' (real SMTP configured) or 'outbox' (.eml outbox mode).
    Form fields (POST, multipart/form-data): csrf_token, record_type, description (required
        unless a diagnostic order is chosen -> default '<test name> report'), file (JPG / PNG /
        PDF, verified by magic bytes; empty or unsupported -> 400), diagnostic_order_id
        (optional; must be this patient's 'ordered' order), send_email ('1').
    The record + block (+ the completed diagnostic order) commit as ONE transaction; the e-mail is
    sent afterwards and, when delivered, record.email_sent / email_sent_at / email_recipient are
    saved. Success: flash block index + SHA-256 + e-mail delivery, 302 to the chart.
    """
    patient, response = _patient_or_redirect(health_id)
    if response is not None:
        return response
    db = get_db()
    staff = g.staff

    if request.method == "GET":
        requested = _parse_int(request.args.get("diagnostic_order_id") or request.args.get("order_id"))
        pending_ids = {order.id for order in _pending_orders(db, patient)}
        form = {
            "record_type": "lab_report",
            "description": "",
            "diagnostic_order_id": str(requested) if requested in pending_ids else "",
            "send_email": True,
        }
        return _render_upload_form(patient, form)

    form = {
        "record_type": _form_value("record_type").lower() or "lab_report",
        "description": _form_value("description"),
        "diagnostic_order_id": _form_value("diagnostic_order_id"),
        "send_email": _is_checked(request.form.get("send_email")),
    }
    errors: List[str] = []
    if form["record_type"] not in DIAGNOSTIC_RECORD_TYPES:
        errors.append("Choose a valid record type: Lab Report, Scan or Diagnostic Image.")

    order = None
    order_problem = False
    if form["diagnostic_order_id"]:
        order_id = _parse_int(form["diagnostic_order_id"])
        order = db.get(DiagnosticOrder, order_id) if order_id is not None else None
        if order is None or order.patient_id != patient.id:
            errors.append("The selected diagnostic order does not belong to this patient.")
            order, order_problem = None, True
        elif order.status != "ordered":
            errors.append(f"Diagnostic order #{order.id} ({order.test_name}) has already been completed.")
            order, order_problem = None, True

    description = form["description"]
    if not description:
        if order is not None:
            description = f"{order.test_name} report"
        elif not order_problem:
            errors.append("A clinical description is required (or choose the diagnostic order this report fulfils).")
    if len(description) > MAX_DESCRIPTION_LENGTH:
        errors.append(f"The description must be at most {MAX_DESCRIPTION_LENGTH} characters.")

    uploaded = request.files.get("file")
    file_bytes = b""
    mime_type = extension = None
    if uploaded is None or not uploaded.filename:
        errors.append("Choose a JPG, PNG or PDF file to upload.")
    else:
        file_bytes = uploaded.read()
        mime_type, extension = detect_mime(file_bytes)
        if not file_bytes:
            errors.append("The uploaded file is empty.")
        elif mime_type is None:
            errors.append(
                "Unsupported file. Only genuine JPG, PNG or PDF files are accepted "
                "(the file signature is checked, not the file name)."
            )

    if errors:
        _flash_errors(errors)
        return _render_upload_form(patient, form, 400)

    filename = unique_filename(uploaded.filename, extension)

    def complete_diagnostic_order(record: MedicalRecord, _block) -> None:
        if order is not None:
            order.status = "completed"
            order.result_record_id = record.id
            order.completed_at = utcnow()
        notifications.report_delivered(db, record, order, patient)

    try:
        record, block = store_record_with_block(
            db,
            patient=patient,
            uploaded_by_id=staff.id,
            record_type=form["record_type"],
            description=description,
            file_bytes=file_bytes,
            filename=filename,
            mime_type=mime_type,
            on_before_commit=complete_diagnostic_order,
        )
    except Exception as exc:  # noqa: BLE001 - everything was rolled back by store_record_with_block
        app.logger.exception("Saving a diagnostic upload for %s failed", patient.health_id)
        flash(
            f"The upload could not be saved and nothing was recorded ({exc.__class__.__name__}). Please try again.",
            "danger",
        )
        return _render_upload_form(patient, form, 500)

    message = (
        f"{RECORD_TYPE_LABELS[record.record_type]} #{record.id} uploaded and anchored to blockchain block "
        f"#{block.index} (SHA-256 {block.data_hash[:16]}...)."
    )
    if order is not None:
        message += f" Diagnostic order #{order.id} ({order.test_name}) marked as completed."

    email_warning = None
    if form["send_email"]:
        if not patient.email:
            email_warning = "The report was not e-mailed: the patient has no e-mail address on file."
        else:
            try:
                result = send_diagnostic_report_email(
                    patient.email,
                    patient.full_name,
                    patient.health_id,
                    record,
                    file_bytes,
                    filename,
                    block,
                )
            except Exception as exc:  # noqa: BLE001 - delivery must never undo a committed upload
                app.logger.exception("E-mailing record #%s failed", record.id)
                result = {"sent": False, "mode": "error", "error": f"{exc.__class__.__name__}: {exc}"}
            if result.get("sent"):
                recipient = (result.get("recipient") or patient.email)[:120]
                record.email_sent = True
                record.email_sent_at = _parse_sent_at(result.get("sent_at")) or utcnow()
                record.email_recipient = recipient
                try:
                    db.commit()
                except SQLAlchemyError:
                    db.rollback()
                    app.logger.exception("Saving the e-mail status of record #%s failed", record.id)
                mode = result.get("mode") or "smtp"
                message += (
                    f" Report e-mailed to {recipient} (delivery mode: {mode} - "
                    f"{EMAIL_MODE_LABELS.get(mode, mode)})."
                )
            else:
                email_warning = (
                    f"The report was saved, but e-mail delivery failed: {result.get('error') or 'unknown error'}."
                )

    flash(message, "success")
    if email_warning:
        flash(email_warning, "warning")
    return redirect(url_for("patient_detail", health_id=patient.health_id))


# --------------------------------------------------------------------------- record files & verification


@app.route("/records/file/<int:record_id>")
@login_required
@role_required("admin", "doctor", "assistant", "pharmacist")
def record_file(record_id):
    """Stream a stored document with its verified MIME type (inline; ?download=1 -> attachment).

    Pharmacists may open prescriptions only. Unknown record, a path outside UPLOAD_ROOT or a
    missing file -> 404. Headers: Cache-Control: private, no-store; X-Content-Type-Options: nosniff.
    """
    record = _get_or_404(MedicalRecord, record_id, f"Medical record #{record_id} was not found.")
    if g.staff.role == "pharmacist" and record.record_type != "prescription":
        flash("Access denied. Pharmacists can only open prescription documents.", "danger")
        return redirect(url_for("pharmacy_home"))
    try:
        path = resolve_storage_path(record.file_path)
    except ValueError:
        abort(404, description=f"The document of record #{record_id} is outside the document repository.")
    if not path.is_file():
        abort(404, description=f"The document of record #{record_id} is missing from server storage.")
    try:
        file_bytes = path.read_bytes()
        modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    except OSError:
        abort(404, description=f"The document of record #{record_id} could not be read.")

    response = send_file(
        io.BytesIO(file_bytes),
        mimetype=record.file_type or "application/octet-stream",
        as_attachment=request.args.get("download") == "1",
        download_name=path.name,
        last_modified=modified,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.route("/records/verify/<int:record_id>")
@login_required
@role_required("admin", "doctor", "assistant")
def verify_record_route(record_id):
    """Re-verify one record against the blockchain.

    ?format=json (or Accept: application/json) -> JSON verify_record() result (HTTP 404 when the
    record does not exist). Otherwise flash 'VERIFIED' (success) or 'TAMPERING DETECTED' (danger)
    and 302 to the patient's chart (fragment #record-<id>).
    """
    db = get_db()
    record = db.get(MedicalRecord, record_id) if _valid_db_id(record_id) else None
    if record is None:
        if _wants_json():
            result = verify_record(db, record_id) if _valid_db_id(record_id) else {
                "valid": False,
                "record_id": record_id,
                "checked_at": utcnow().isoformat(),
                "file_intact": False,
                "block_intact": False,
                "link_intact": False,
                "error": "Medical record not found",
            }
            return jsonify(result), 404
        flash(f"Medical record #{record_id} was not found.", "warning")
        return redirect(url_for("dashboard"))

    result = verify_record(db, record_id)
    if _wants_json():
        return jsonify(result)

    if result.get("valid"):
        flash(
            f"Record #{record_id} VERIFIED: the file's SHA-256 matches blockchain block #{result.get('block_index')} "
            "and the block is correctly linked to the chain.",
            "success",
        )
    else:
        problems = []
        if result.get("error"):
            problems.append(result["error"])
        else:
            if not result.get("file_intact"):
                problems.append("the stored file no longer matches the SHA-256 fingerprint sealed in the block")
            if not result.get("block_intact"):
                problems.append("the block header hash no longer recomputes")
            if not result.get("link_intact"):
                problems.append("the block is no longer linked to its predecessor")
        flash(f"Record #{record_id} TAMPERING DETECTED: {'; '.join(problems) or 'ledger mismatch'}.", "danger")
    return redirect(url_for("patient_detail", health_id=record.patient.health_id) + f"#record-{record_id}")


# --------------------------------------------------------------------------- pharmacy


# --------------------------------------------------------------------------- administration


def _blank_center_form() -> dict:
    return {
        "name": "",
        "center_type": "diagnostic_center",
        "address": "",
        "phone": "",
        "email": "",
        "is_approved": True,
    }


def _blank_staff_form() -> dict:
    return {
        "username": "",
        "full_name": "",
        "role": "assistant",
        "center_id": "",
        "specialty": "",
        "bmdc_number": "",
        "qualification": "",
        "is_approved": True,
    }


def _render_admin_approvals(
    center_form: Optional[dict] = None,
    staff_form: Optional[dict] = None,
    status_code: int = 200,
    open_form: Optional[str] = None,
):
    db = get_db()
    centers = db.query(MedicalCenter).order_by(MedicalCenter.name.asc()).all()
    centers_by_type: Dict[str, List[MedicalCenter]] = {center_type: [] for center_type in CENTER_TYPES}
    for center in centers:
        centers_by_type.setdefault(center.center_type, []).append(center)

    role_order = {role: position for position, role in enumerate(ROLES)}
    staff_accounts = (
        db.query(Staff)
        .options(joinedload(Staff.center), selectinload(Staff.chambers).joinedload(DoctorChamber.center))
        .all()
    )
    staff_accounts.sort(key=lambda member: (role_order.get(member.role, len(ROLES)), member.full_name.lower()))
    doctors = [member for member in staff_accounts if member.role == "doctor"]
    pending_doctors = sorted(
        (doctor for doctor in doctors if not doctor.is_approved),
        key=lambda doctor: (doctor.created_at or datetime.min, doctor.id),
    )
    staff_counts: Dict[int, int] = {}
    for member in staff_accounts:
        if member.center_id is not None:
            staff_counts[member.center_id] = staff_counts.get(member.center_id, 0) + 1

    return (
        render_template(
            "admin_approvals.html",
            centers_by_type=centers_by_type,
            center_type_labels=CENTER_TYPE_LABELS,
            pending_doctors=pending_doctors,
            doctors=doctors,
            pharmacists=[member for member in staff_accounts if member.role == "pharmacist"],
            staff_accounts=staff_accounts,
            roles=ROLE_LABELS,
            specialties=SPECIALTIES,
            all_centers=sorted(centers, key=lambda center: (center.center_type, center.name.lower())),
            center_staff_counts=staff_counts,
            pending_counts={
                "doctors": len(pending_doctors),
                "staff": sum(1 for member in staff_accounts if not member.is_approved),
                "centers": sum(1 for center in centers if not center.is_approved),
            },
            center_form=center_form if center_form is not None else _blank_center_form(),
            staff_form=staff_form if staff_form is not None else _blank_staff_form(),
            open_form=open_form,
            current_admin_id=g.staff.id,
        ),
        status_code,
    )


@app.route("/admin/approvals")
@login_required
@role_required("admin")
def admin_approvals():
    """Facility and account approvals, BMDC verification and account creation (admin).

    Template: admin_approvals.html (also re-rendered with 400 by admin_create_center /
    admin_create_staff on validation errors).
    Context:
        centers_by_type (dict[str, list[MedicalCenter]]): 'medical_center', 'diagnostic_center',
            'pharmacy' (always present, in that order) -> centers by name (.is_approved,
            .address, .phone, .email, .center_type_label).
        center_type_labels (dict): CENTER_TYPE_LABELS.
        pending_doctors (list[Staff]): unapproved doctors, oldest registration first - show
            .bmdc_number, .specialty, .qualification, .username, .created_at, .center and the
            full schedule doctor.sorted_chambers (chamber.day_of_week, chamber.hours_label /
            start_time / end_time, chamber.center.name, chamber.room_or_floor) + Approve button.
        doctors (list[Staff]): every doctor (approved or not).
        pharmacists (list[Staff]): every pharmacist (.center = their pharmacy).
        staff_accounts (list[Staff]): every account ordered admin, doctor, assistant, pharmacist.
        roles (dict): ROLE_LABELS (create-staff role select).
        specialties (tuple[str]): SPECIALTIES.
        all_centers (list[MedicalCenter]): every center ordered by type then name.
        center_staff_counts (dict[int, int]): center.id -> number of linked staff accounts.
        pending_counts (dict): doctors, staff, centers awaiting approval.
        center_form (dict): name, center_type, address, phone, email (str), is_approved (bool).
        staff_form (dict): username, full_name, role, center_id, specialty, bmdc_number,
            qualification (str), is_approved (bool).
        open_form (str | None): 'center' or 'staff' when that form was re-rendered with errors.
        current_admin_id (int): the signed-in admin (their own account cannot be revoked).
    Toggle form: POST url_for('toggle_approval', target_type='center'|'staff', target_id=x.id)
        with csrf_token (optional next). Create forms: POST url_for('admin_create_center') and
        url_for('admin_create_staff') - see those views for the field names.
    """
    return _render_admin_approvals()


@app.route("/admin/centers/create", methods=["POST"])
@login_required
@role_required("admin")
def admin_create_center():
    """Create a medical center, diagnostic center or pharmacy (admin).

    Form fields: csrf_token, name (3-150 chars, unique), center_type ('medical_center' |
    'diagnostic_center' | 'pharmacy'), address (5-255 chars), phone (optional), email
    (optional), is_approved ('1'; ignored for a pharmacy, which always starts pending and is sent
    to its licensing review page). Success: flash + 302 to admin_approvals; errors:
    admin_approvals.html with 400 and the values kept (center_form, open_form='center').
    """
    db = get_db()
    form = {key: _form_value(key) for key in ("name", "center_type", "address", "phone", "email")}
    form["center_type"] = form["center_type"].lower()
    form["email"] = form["email"].lower()
    form["is_approved"] = _is_checked(request.form.get("is_approved"))
    errors: List[str] = []
    if not 3 <= len(form["name"]) <= 150:
        errors.append("Facility name must be between 3 and 150 characters.")
    elif db.query(MedicalCenter.id).filter(func.lower(MedicalCenter.name) == form["name"].lower()).first():
        errors.append(f"A facility named '{form['name']}' already exists.")
    if form["center_type"] not in CENTER_TYPES:
        errors.append("Choose the facility type: Medical Center, Diagnostic Center or Pharmacy.")
    if not 5 <= len(form["address"]) <= 255:
        errors.append("Address must be between 5 and 255 characters.")
    if form["phone"] and not PHONE_PATTERN.match(form["phone"]):
        errors.append("Phone number may contain digits, spaces, +, -, ( and ) only.")
    if form["email"] and (len(form["email"]) > 120 or not EMAIL_PATTERN.match(form["email"])):
        errors.append("Please enter a valid facility e-mail address.")
    if errors:
        _flash_errors(errors)
        return _render_admin_approvals(center_form=form, status_code=400, open_form="center")

    pharmacy_needs_review = form["center_type"] == "pharmacy"
    if pharmacy_needs_review:
        # A pharmacy is approved only after its six licensing requirements are verified.
        form["is_approved"] = False
    center = MedicalCenter(
        name=form["name"],
        center_type=form["center_type"],
        address=form["address"],
        phone=form["phone"] or None,
        email=form["email"] or None,
        is_approved=form["is_approved"],
    )
    db.add(center)
    db.commit()
    if pharmacy_needs_review:
        flash(
            f"Pharmacy '{center.name}' created (pending). Enter and verify its six Model Pharmacy licensing "
            "requirements below, then approve it.",
            "success",
        )
        return redirect(url_for("admin_pharmacy_compliance", center_id=center.id))
    flash(
        f"{center.center_type_label} '{center.name}' created"
        + (" and approved." if center.is_approved else " (pending approval)."),
        "success",
    )
    return redirect(url_for("admin_approvals"))


@app.route("/admin/staff/create", methods=["POST"])
@login_required
@role_required("admin")
def admin_create_staff():
    """Create a staff account (admin).

    Form fields: csrf_token, username, full_name, password, role ('admin' | 'doctor' |
    'assistant' | 'pharmacist'), center_id, specialty, bmdc_number, qualification,
    is_approved ('1'). Doctors need a valid, unique BMDC number and a specialty from SPECIALTIES;
    pharmacists need a pharmacy; doctors and assistants may only be linked to medical or
    diagnostic centers. Success: flash + 302 to admin_approvals; errors: admin_approvals.html
    with 400 and the values kept (staff_form, open_form='staff').
    """
    db = get_db()
    form = {
        key: _form_value(key)
        for key in ("username", "full_name", "role", "center_id", "specialty", "bmdc_number", "qualification")
    }
    form["role"] = form["role"].lower()
    form["is_approved"] = _is_checked(request.form.get("is_approved"))
    password = request.form.get("password", "") or ""
    errors: List[str] = []

    if not USERNAME_PATTERN.match(form["username"]):
        errors.append("Username must be 3-50 characters: letters, digits, dot, underscore or hyphen.")
    elif _username_taken(db, form["username"]):
        errors.append(f"The username '{form['username']}' is already taken.")
    if not 3 <= len(form["full_name"]) <= 100:
        errors.append("Full name must be between 3 and 100 characters.")
    if len(password) < MIN_PASSWORD_LENGTH:
        errors.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    elif len(password) > MAX_PASSWORD_LENGTH:
        errors.append(f"Password must be at most {MAX_PASSWORD_LENGTH} characters long.")
    if form["role"] not in ROLES:
        errors.append("Choose a role: Administrator, Doctor, Medical Assistant or Pharmacist.")

    center = None
    if form["center_id"]:
        center_id = _parse_int(form["center_id"])
        center = db.get(MedicalCenter, center_id) if center_id is not None else None
        if center is None:
            errors.append("The selected facility does not exist.")
    if form["role"] == "pharmacist" and (center is None or center.center_type != "pharmacy"):
        errors.append("Pharmacists must be linked to a pharmacy.")
    if form["role"] in ("doctor", "assistant") and center is not None and center.center_type not in INTAKE_CENTER_TYPES:
        errors.append("Doctors and medical assistants can only be linked to a medical center or a diagnostic center.")

    canonical_bmdc = None
    specialty = None
    qualification = None
    if form["role"] == "doctor":
        canonical_bmdc = normalize_bmdc_number(form["bmdc_number"])
        if canonical_bmdc is None:
            errors.append(
                "Invalid BMDC registration number. Use the Bangladesh Medical and Dental Council format, "
                "e.g. A-12345, D-1234 or BMDC-A-12345."
            )
        elif bmdc_number_taken(db, canonical_bmdc):
            errors.append(f"BMDC registration number {canonical_bmdc} is already registered to another account.")
        specialty = _canonical_specialty(form["specialty"])
        if specialty is None:
            errors.append("Doctors need a medical specialty from the list.")
        qualification = form["qualification"] or None
        if qualification is not None and not 2 <= len(qualification) <= 150:
            errors.append("Qualification must be between 2 and 150 characters.")

    if errors:
        _flash_errors(errors)
        return _render_admin_approvals(staff_form=form, status_code=400, open_form="staff")

    member = Staff(
        username=form["username"],
        password_hash=hash_password(password),
        full_name=form["full_name"],
        role=form["role"],
        specialty=specialty,
        bmdc_number=canonical_bmdc,
        qualification=qualification,
        center_id=center.id if center is not None else None,
        is_approved=form["is_approved"],
    )
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        flash("This username or BMDC number was just registered by another account. Please try again.", "danger")
        return _render_admin_approvals(staff_form=form, status_code=400, open_form="staff")

    flash(
        f"{member.role_label} account '{member.username}' created"
        + (" and approved." if member.is_approved else " (pending approval).")
        + (" Add chamber details from the doctor's profile." if member.role == "doctor" else ""),
        "success",
    )
    return redirect(url_for("admin_approvals"))


@app.route("/admin/toggle-approval/<target_type>/<int:target_id>", methods=["POST"])
@login_required
@role_required("admin")
def toggle_approval(target_type, target_id):
    """Approve / revoke a facility ('center') or a staff account ('staff'); any other type -> 404.

    A pharmacy (or the owner of a pending pharmacy) is approved only when all six Model Pharmacy
    licensing requirements are verified (otherwise the request is refused with the open items).

    Form fields: csrf_token, next (optional safe relative URL; default admin_approvals).
    An admin can never revoke their own account (nor the facility their own account belongs to).
    Unknown id -> 404. Always 302.
    """
    if target_type not in ("center", "staff"):
        abort(404, description="Unknown approval target.")
    db = get_db()
    admin = g.staff
    target = _safe_redirect_target(request.form.get("next"), allow_absolute=False) or url_for("admin_approvals")

    if target_type == "center":
        center = _get_or_404(MedicalCenter, target_id, f"Facility #{target_id} was not found.")
        if center.is_approved and admin.center_id == center.id:
            flash("You cannot revoke the facility your own administrator account is linked to.", "danger")
            return redirect(target)
        if not center.is_approved and not center.compliance_complete:
            flash(
                f"{center.name} cannot be approved yet: every Model Pharmacy requirement must be submitted and "
                f"verified first (open: {', '.join(center.compliance_problems)}). Open its licensing review.",
                "danger",
            )
            return redirect(target)
        center.is_approved = not center.is_approved
        db.commit()
        linked = db.query(func.count(Staff.id)).filter(Staff.center_id == center.id).scalar() or 0
        if center.is_approved:
            flash(f"{center.center_type_label} '{center.name}' approved.", "success")
        else:
            flash(
                f"{center.center_type_label} '{center.name}' approval revoked. {linked} linked staff account(s) "
                "cannot sign in until it is approved again.",
                "warning",
            )
        return redirect(target)

    member = _get_or_404(Staff, target_id, f"Staff account #{target_id} was not found.")
    if member.id == admin.id:
        flash("You cannot revoke your own administrator account.", "danger")
        return redirect(target)
    if (
        not member.is_approved
        and member.role == "pharmacist"
        and member.center is not None
        and member.center.is_pharmacy
        and not member.center.is_approved
        and not member.center.compliance_complete
    ):
        flash(
            f"{member.full_name} cannot be approved yet: {member.center.name} has not met every Model Pharmacy "
            f"requirement (open: {', '.join(member.center.compliance_problems)}). Review its licensing documents first.",
            "danger",
        )
        return redirect(target)
    member.is_approved = not member.is_approved
    approved_pharmacy = None
    if (
        member.is_approved
        and member.role == "pharmacist"
        and member.center is not None
        and member.center.center_type == "pharmacy"
        and not member.center.is_approved
    ):
        # A self-registered pharmacy owner: approving the owner opens their shop as well.
        member.center.is_approved = True
        approved_pharmacy = member.center.name
    if member.is_approved:
        notifications.account_approved(db, member)
    db.commit()
    if member.is_approved:
        if member.role == "doctor":
            flash(
                f"{member.full_name} (BMDC {member.bmdc_number or 'not provided'}) approved. The doctor can now "
                "sign in and appears in patient referrals.",
                "success",
            )
        elif member.role == "pharmacist":
            pharmacy = member.center.name if member.center is not None else "no pharmacy"
            extra = f" The pharmacy '{approved_pharmacy}' was approved too." if approved_pharmacy else ""
            flash(f"Pharmacist {member.full_name} ({pharmacy}) approved.{extra}", "success")
        else:
            flash(f"{member.role_label} account '{member.username}' approved.", "success")
    else:
        flash(f"{member.role_label} account '{member.username}' revoked; it can no longer sign in.", "warning")
    return redirect(target)


# --------------------------------------------------------------------------- notifications


def _own_notification(notification_id: int) -> Notification:
    note = _get_or_404(Notification, notification_id, "Notification not found.")
    if note.staff_id != g.staff.id:
        abort(404, description="Notification not found.")
    return note


@app.route("/notifications")
@login_required
def notifications_page():
    """The signed-in staff member's notifications, newest first (notifications.html).

    Context: items (list[Notification]: .title, .body, .kind_label, .icon, .created_at, .is_read,
    .link), unread (int), list_limit (int). Opening an item: url_for('notification_open', ...).
    """
    db = get_db()
    items = (
        db.query(Notification)
        .filter(Notification.staff_id == g.staff.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(NOTIFICATION_LIST_LIMIT)
        .all()
    )
    return render_template(
        "notifications.html",
        items=items,
        unread=notifications.unread_count(db, staff_id=g.staff.id),
        list_limit=NOTIFICATION_LIST_LIMIT,
    )


@app.route("/notifications/<int:notification_id>/open")
@login_required
def notification_open(notification_id):
    """Mark one of my notifications as read and go to what it is about (else the list)."""
    note = _own_notification(notification_id)
    if note.read_at is None:
        note.read_at = utcnow()
        get_db().commit()
    return redirect(_safe_redirect_target(note.link, allow_absolute=False) or url_for("notifications_page"))


@app.route("/notifications/read-all", methods=["POST"])
@login_required
def notifications_read_all():
    """Mark all my notifications as read. Form: csrf_token, next (optional safe relative URL)."""
    db = get_db()
    notifications.mark_read(db, staff_id=g.staff.id)
    db.commit()
    return redirect(_safe_redirect_target(request.form.get("next"), allow_absolute=False) or url_for("notifications_page"))


# --------------------------------------------------------------------------- blockchain audit


@app.route("/blockchain/audit")
@login_required
@role_required("admin")
def blockchain_audit():
    """Full blockchain explorer and audit (administrators only; hidden from doctors).

    Template: blockchain_audit.html
    Context:
        chain_valid (bool): is_chain_valid() verdict.
        chain_errors (list[str]): every problem found (empty when valid).
        report (list[dict]): block_link_report() rows, genesis first: block (BlockchainBlock:
            .index, .timestamp, .data_hash, .previous_hash, .block_hash, .record_id), hash_ok
            (bool), link_ok (bool), recomputed_hash (str), is_genesis (bool), record
            (MedicalRecord | None), patient_health_id (str | None), record_type_label (str).
        total_blocks (int): number of blocks (genesis included).
        summary (dict): chain_summary() - total_blocks, valid, errors, tip_index, tip_hash.
        genesis_ok (bool): block #0 exists with a canonical hash and zero previous hash.
        broken_blocks (int): blocks whose header hash or link is broken.
        record_verifications (dict[int, dict]): record_id -> verify_record() result for every
            anchored record (file-level tamper evidence per block: .valid, .file_intact).
        tampered_files (int): anchored records whose file no longer verifies.
    """
    db = get_db()
    summary = chain_summary(db)
    report = block_link_report(db)
    record_verifications = {
        row["record"].id: verify_record(db, row["record"].id) for row in report if row["record"] is not None
    }
    genesis_row = report[0] if report else None
    return render_template(
        "blockchain_audit.html",
        chain_valid=summary["valid"],
        chain_errors=summary["errors"],
        report=report,
        total_blocks=len(report),
        summary=summary,
        genesis_ok=bool(
            genesis_row is not None and genesis_row["is_genesis"] and genesis_row["hash_ok"] and genesis_row["link_ok"]
        ),
        broken_blocks=sum(1 for row in report if not (row["hash_ok"] and row["link_ok"])),
        record_verifications=record_verifications,
        tampered_files=sum(1 for result in record_verifications.values() if not result.get("valid")),
    )


# --------------------------------------------------------------------------- pharmacy site

from staff_web.pharmacy import register_pharmacy_site  # noqa: E402

register_pharmacy_site(app, sys.modules[__name__])


# --------------------------------------------------------------------------- startup


def bootstrap() -> None:
    """Create / migrate the schema and the upload folders, and make sure Genesis block #0 exists."""
    init_db()
    with session_scope() as db:
        ensure_genesis_block(db)


bootstrap()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=FLASK_DEBUG == "1")
