"""Database engine, session factory, idempotent SQLite migration and storage helpers.

Every NHRS process (Flask staff portal, FastAPI patient API, seed.py and the automated
test-suite) imports this module, so they all open exactly the same SQLite database and the
same document repository regardless of the current working directory.
"""

import logging
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Iterator, List, Optional, Sequence, Tuple

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from werkzeug.utils import secure_filename

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

logger = logging.getLogger("nhrs.database")

SQLITE_PREFIX = "sqlite:///"


def _resolve_database_url(raw_url: str) -> str:
    """Anchor relative SQLite paths to the project root.

    Flask, FastAPI, seed.py and the tests may be started from different working
    directories; anchoring guarantees they all open the same health_records.db.
    """
    if raw_url.startswith(SQLITE_PREFIX):
        db_path = raw_url[len(SQLITE_PREFIX):]
        if db_path and db_path != ":memory:" and not Path(db_path).is_absolute():
            return SQLITE_PREFIX + (PROJECT_ROOT / db_path).as_posix()
    return raw_url


DATABASE_URL = _resolve_database_url(os.getenv("DATABASE_URL", "sqlite:///health_records.db"))
IS_SQLITE = DATABASE_URL.startswith("sqlite")

_upload_dir_setting = Path(os.getenv("UPLOAD_DIR", "uploads"))
UPLOAD_ROOT = (
    _upload_dir_setting if _upload_dir_setting.is_absolute() else PROJECT_ROOT / _upload_dir_setting
).resolve()
EMAIL_OUTBOX_DIR = UPLOAD_ROOT / "_email_outbox"

MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", "10485760"))

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
)

if IS_SQLITE:

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        """SQLite only enforces FOREIGN KEY constraints when asked to, per connection."""
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --------------------------------------------------------------------------- live-update version
# Every flush that writes something also increments live_state.version inside the same
# transaction, so the number changes exactly when data is committed (by the staff portal, the
# pharmacy site or the patient API). Pages poll it and refresh their live regions when it moves.
LIVE_STATE_ROW_ID = 1
_live_table_available: Optional[bool] = None


@event.listens_for(Session, "after_flush")
def _bump_live_version(session: Session, _flush_context) -> None:
    global _live_table_available
    if _live_table_available is False:
        return
    try:
        session.connection().exec_driver_sql(
            "UPDATE live_state SET version = version + 1 WHERE id = ?", (LIVE_STATE_ROW_ID,)
        )
        _live_table_available = True
    except Exception:  # table not created yet (old database before init_db): live updates simply stay off
        if _live_table_available is None:
            _live_table_available = False


def ensure_live_state(target_engine: Optional[Engine] = None) -> None:
    """Create the single live_state row if it is missing (idempotent)."""
    global _live_table_available
    target_engine = target_engine or engine
    with target_engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT OR IGNORE INTO live_state (id, version) VALUES (?, 0)"
            if target_engine.dialect.name == "sqlite"
            else "INSERT INTO live_state (id, version) SELECT ?, 0 WHERE NOT EXISTS (SELECT 1 FROM live_state)",
            (LIVE_STATE_ROW_ID,),
        )
    if target_engine is engine:
        _live_table_available = True


def live_version(db: Session) -> int:
    """Current live-update version (0 when the table is unavailable)."""
    try:
        value = db.connection().exec_driver_sql(
            "SELECT version FROM live_state WHERE id = ?", (LIVE_STATE_ROW_ID,)
        ).scalar()
    except Exception:
        return 0
    return int(value or 0)


def utcnow() -> datetime:
    """Naive UTC timestamp (equivalent to the deprecated datetime.utcnow())."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: yields a session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Context manager for scripts and tests: ``with session_scope() as db:``.

    The caller commits explicitly; an exception rolls back any pending work.
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# --------------------------------------------------------------------------- storage helpers

# Real file signatures ("magic bytes"). Client-supplied names and Content-Type headers are never trusted.
FILE_SIGNATURES: Tuple[Tuple[bytes, str, str], ...] = (
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
)


def detect_mime(file_bytes: bytes) -> Tuple[Optional[str], Optional[str]]:
    """Return (mime_type, extension) from the file signature, or (None, None) if unsupported."""
    if not file_bytes:
        return None, None
    for signature, mime_type, extension in FILE_SIGNATURES:
        if file_bytes.startswith(signature):
            return mime_type, extension
    return None, None


def to_storage_path(absolute_path: Path) -> str:
    """Convert an absolute file path to the form stored in MedicalRecord.file_path."""
    absolute_path = Path(absolute_path).resolve()
    try:
        return absolute_path.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return absolute_path.as_posix()


def resolve_storage_path(stored_path: str) -> Path:
    """Resolve a stored file_path to an absolute path, refusing anything outside UPLOAD_ROOT."""
    candidate = Path(stored_path)
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    candidate = candidate.resolve()
    if candidate != UPLOAD_ROOT and UPLOAD_ROOT not in candidate.parents:
        raise ValueError("Stored file path escapes the upload directory")
    return candidate


def patient_upload_dir(health_id: str, create: bool = True) -> Path:
    """Return uploads/<HEALTH_ID>/ for a patient (NID or Unique ID), sandboxed inside UPLOAD_ROOT."""
    safe_name = secure_filename(str(health_id or ""))
    if not safe_name or safe_name.startswith("_"):
        raise ValueError("A valid patient health ID is required to build the upload folder")
    folder = (UPLOAD_ROOT / safe_name).resolve()
    if folder.parent != UPLOAD_ROOT:
        raise ValueError("Patient upload folder escapes the document repository")
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def unique_filename(original_name: Optional[str], extension: str) -> str:
    """Collision-free stored filename: <UTC stamp>_<random>_<sanitised stem><extension>."""
    stem = Path(secure_filename(original_name or "")).stem[:60] or "document"
    stamp = utcnow().strftime("%Y%m%d%H%M%S")
    return f"{stamp}_{uuid.uuid4().hex[:8]}_{stem}{extension}"


# --------------------------------------------------------------------------- idempotent SQLite migration

# Target layout of the patients table (identical to what create_all() produces for a fresh database).
_PATIENT_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("id", "INTEGER NOT NULL"),
    ("national_id", "VARCHAR(50)"),
    ("unique_id", "VARCHAR(50)"),
    ("full_name", "VARCHAR(100) NOT NULL"),
    ("date_of_birth", "VARCHAR(20) NOT NULL"),
    ("gender", "VARCHAR(20) NOT NULL"),
    ("phone", "VARCHAR(30)"),
    ("email", "VARCHAR(120)"),
    ("password_hash", "VARCHAR(255) NOT NULL"),
    ("created_at", "DATETIME NOT NULL"),
)

_PATIENT_INDEXES: Tuple[Tuple[str, str], ...] = (
    ("ix_patients_id", "CREATE INDEX ix_patients_id ON patients (id)"),
    ("ix_patients_national_id", "CREATE UNIQUE INDEX ix_patients_national_id ON patients (national_id)"),
    ("ix_patients_unique_id", "CREATE UNIQUE INDEX ix_patients_unique_id ON patients (unique_id)"),
    ("ix_patients_email", "CREATE UNIQUE INDEX ix_patients_email ON patients (email)"),
)

_STAFF_NEW_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("specialty", "VARCHAR(100)"),
    ("center_id", "INTEGER REFERENCES medical_centers (id)"),
    ("is_approved", "BOOLEAN NOT NULL DEFAULT 1"),
    ("bmdc_number", "VARCHAR(50)"),
    ("qualification", "VARCHAR(150)"),
)

_STAFF_INDEXES: Tuple[Tuple[str, str], ...] = (
    ("ix_staff_bmdc_number", "CREATE UNIQUE INDEX ix_staff_bmdc_number ON staff (bmdc_number)"),
)

_MEDICAL_RECORD_NEW_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("email_sent", "BOOLEAN NOT NULL DEFAULT 0"),
    ("email_sent_at", "DATETIME"),
    ("email_recipient", "VARCHAR(120)"),
)


def _table_exists(cursor, table: str) -> bool:
    row = cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    return row is not None


def _index_exists(cursor, index_name: str) -> bool:
    row = cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?", (index_name,)).fetchone()
    return row is not None


def _table_columns(cursor, table: str) -> dict:
    """Map column name -> PRAGMA table_info row (cid, name, type, notnull, dflt_value, pk)."""
    return {row[1]: row for row in cursor.execute(f'PRAGMA table_info("{table}")').fetchall()}


def _ensure_indexes(cursor, table: str, indexes: Sequence[Tuple[str, str]]) -> List[str]:
    actions = []
    for index_name, create_sql in indexes:
        if not _index_exists(cursor, index_name):
            cursor.execute(create_sql)
            actions.append(f"{table}: created index {index_name}")
    return actions


def _add_missing_columns(cursor, table: str, new_columns: Sequence[Tuple[str, str]]) -> List[str]:
    actions = []
    existing = _table_columns(cursor, table)
    for column_name, column_ddl in new_columns:
        if column_name not in existing:
            cursor.execute(f'ALTER TABLE "{table}" ADD COLUMN {column_name} {column_ddl}')
            actions.append(f"{table}: added column {column_name}")
    return actions


def _migrate_patients(cursor) -> List[str]:
    if not _table_exists(cursor, "patients"):
        return []
    actions: List[str] = []
    columns = _table_columns(cursor, "patients")
    national_id_column = columns.get("national_id")

    if national_id_column is not None and national_id_column[3] == 1:
        # Phase-I schema: national_id NOT NULL. SQLite cannot drop a NOT NULL constraint in place,
        # so rebuild the table (official 12-step procedure) while preserving every row and id.
        target_names = [name for name, _ddl in _PATIENT_COLUMNS]
        column_sql = ", ".join(f"{name} {ddl}" for name, ddl in _PATIENT_COLUMNS)
        select_parts = []
        for name in target_names:
            if name == "created_at":
                select_parts.append('COALESCE("created_at", CURRENT_TIMESTAMP)' if name in columns else "CURRENT_TIMESTAMP")
            elif name in columns:
                select_parts.append(f'"{name}"')
            else:
                select_parts.append("NULL")

        before = cursor.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        cursor.execute("DROP TABLE IF EXISTS patients_new")
        cursor.execute(f"CREATE TABLE patients_new ({column_sql}, PRIMARY KEY (id))")
        cursor.execute(
            f"INSERT INTO patients_new ({', '.join(target_names)}) SELECT {', '.join(select_parts)} FROM patients"
        )
        after = cursor.execute("SELECT COUNT(*) FROM patients_new").fetchone()[0]
        if after != before:
            raise RuntimeError(f"patients rebuild copied {after} of {before} rows; aborting migration")
        cursor.execute("DROP TABLE patients")
        cursor.execute("ALTER TABLE patients_new RENAME TO patients")
        actions.append(
            f"patients: rebuilt table (national_id now nullable, unique_id + email added), {after} row(s) preserved"
        )
    else:
        actions += _add_missing_columns(cursor, "patients", (("unique_id", "VARCHAR(50)"), ("email", "VARCHAR(120)")))

    actions += _ensure_indexes(cursor, "patients", _PATIENT_INDEXES)
    return actions


def _migrate_staff(cursor) -> List[str]:
    if not _table_exists(cursor, "staff"):
        return []
    actions = _add_missing_columns(cursor, "staff", _STAFF_NEW_COLUMNS)
    actions += _ensure_indexes(cursor, "staff", _STAFF_INDEXES)
    return actions


def _migrate_medical_records(cursor) -> List[str]:
    if not _table_exists(cursor, "medical_records"):
        return []
    return _add_missing_columns(cursor, "medical_records", _MEDICAL_RECORD_NEW_COLUMNS)


def migrate_db(target_engine: Optional[Engine] = None) -> List[str]:
    """Upgrade an existing SQLite database in place. Safe to run any number of times.

    1. patients: rebuild when national_id is still NOT NULL (Phase-I schema), otherwise add any
       missing unique_id / email columns; ensure the unique indexes exist.
    2. staff: add specialty, center_id, is_approved (DEFAULT 1), bmdc_number, qualification and
       the unique bmdc_number index.
    3. medical_records: add email_sent (DEFAULT 0), email_sent_at, email_recipient.
    4. create any new tables (medical_centers, doctor_chambers, appointments, diagnostic_orders,
       prescription_items, surgery_orders, pharmacy_products, stock_movements, pharmacy_bills,
       pharmacy_compliance, notifications,
       pharmacy_bill_items, live_state) and the single live_state row.

    Returns a human-readable list of the changes that were applied (empty when up to date).
    """
    target_engine = target_engine or engine
    if target_engine.dialect.name != "sqlite":
        from shared import models  # noqa: F401  (registers the models on Base.metadata)

        Base.metadata.create_all(bind=target_engine)
        ensure_live_state(target_engine)
        return []

    actions: List[str] = []
    raw_connection = target_engine.raw_connection()
    driver_connection = raw_connection.driver_connection
    previous_isolation_level = driver_connection.isolation_level
    driver_connection.isolation_level = None  # explicit BEGIN/COMMIT below
    cursor = driver_connection.cursor()
    try:
        # Must be issued outside a transaction, otherwise SQLite silently ignores it.
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.execute("BEGIN IMMEDIATE")
        try:
            actions += _migrate_patients(cursor)
            actions += _migrate_staff(cursor)
            actions += _migrate_medical_records(cursor)
            violations = cursor.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                logger.warning("Database contains %d pre-existing foreign key violation(s)", len(violations))
            cursor.execute("COMMIT")
        except Exception:
            cursor.execute("ROLLBACK")
            raise
    finally:
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()
            driver_connection.isolation_level = previous_isolation_level
            raw_connection.close()

    from shared import models  # noqa: F401  (registers the models on Base.metadata)

    existing_tables = set()
    with target_engine.connect() as connection:
        existing_tables = {
            row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    Base.metadata.create_all(bind=target_engine)
    for table_name in Base.metadata.tables:
        if table_name not in existing_tables:
            actions.append(f"created table {table_name}")
    ensure_live_state(target_engine)
    return actions


def init_db() -> List[str]:
    """Create all tables, upgrade an existing database in place and create the upload folders.

    Returns the list of migration actions applied (empty when the schema was already current).
    """
    from shared import models  # noqa: F401  (registers the models on Base.metadata)

    with engine.connect() as connection:
        tables_before = {
            row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'table'")
        } if IS_SQLITE else set()

    Base.metadata.create_all(bind=engine)
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    EMAIL_OUTBOX_DIR.mkdir(parents=True, exist_ok=True)

    actions: List[str] = []
    if IS_SQLITE and tables_before:
        # Only report tables that were added to an already-existing database.
        for table_name in Base.metadata.tables:
            if table_name not in tables_before:
                actions.append(f"created table {table_name}")
    actions += migrate_db(engine)
    for action in actions:
        logger.info("Schema migration: %s", action)
    return actions
