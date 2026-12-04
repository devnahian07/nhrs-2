"""Diagnostic report e-mail delivery.

After a lab report, scan or diagnostic image is anchored on the blockchain, the assistant can
e-mail it to the patient. The message carries the original PDF/JPG/PNG (MIME type verified from
the file's magic bytes) plus a plain-text and HTML summary with the blockchain fingerprint, so the
patient can later prove the attachment is byte-for-byte what the diagnostic center recorded.

Delivery modes:
* ``smtp``        - SMTP_HOST is configured and EMAIL_DRY_RUN is false: sent through smtplib.SMTP
                    (STARTTLS when SMTP_USE_TLS is true, login when SMTP_USER is set).
* ``outbox_eml``  - no SMTP server configured or EMAIL_DRY_RUN is true: the complete RFC 5322
                    message is written to uploads/_email_outbox/ as a .eml file (opens in any
                    mail client). Reported as sent.
* ``smtp_failed`` - SMTP was configured but delivery failed: the message is still saved to the
                    outbox for manual follow-up, and reported as NOT sent.
* ``skipped``     - the patient has no valid e-mail address on file.

Outbox filename: <UTC yyyymmddHHMMSS>_<HEALTH_ID>_record<record id>_<8 hex>.eml
"""

import html
import logging
import os
import re
import smtplib
import ssl
import uuid
from email import policy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Optional

from werkzeug.utils import secure_filename

from shared.database import EMAIL_OUTBOX_DIR, detect_mime, utcnow

logger = logging.getLogger("nhrs.email")

_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_TRUE_VALUES = {"1", "true", "yes", "on"}


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in _TRUE_VALUES


def email_settings() -> dict:
    """Current SMTP settings, read from the environment on every call."""
    try:
        port = int(os.getenv("SMTP_PORT", "587") or "587")
    except ValueError:
        port = 587
    return {
        "host": (os.getenv("SMTP_HOST") or "").strip(),
        "port": port,
        "user": (os.getenv("SMTP_USER") or "").strip(),
        "password": os.getenv("SMTP_PASSWORD") or "",
        "sender": (os.getenv("SMTP_FROM") or "noreply@nhrs.local").strip() or "noreply@nhrs.local",
        "use_tls": _env_flag("SMTP_USE_TLS", True),
        "dry_run": _env_flag("EMAIL_DRY_RUN", True),
    }


def smtp_enabled() -> bool:
    settings = email_settings()
    return bool(settings["host"]) and not settings["dry_run"]


def _record_attr(record, name: str, default=None):
    return getattr(record, name, default) if record is not None else default


def _build_message(
    recipient_email: str,
    patient_name: str,
    health_id: str,
    record,
    file_bytes: bytes,
    filename: str,
    block,
    sender: str,
) -> EmailMessage:
    record_id = _record_attr(record, "id")
    record_type = _record_attr(record, "record_type", "diagnostic_report") or "diagnostic_report"
    type_label = _record_attr(record, "record_type_label", None) or record_type.replace("_", " ").title()
    description = _record_attr(record, "description", "") or ""
    uploaded_at = _record_attr(record, "uploaded_at")
    uploaded_by = _record_attr(record, "uploaded_by_name", None) or "NHRS diagnostic staff"
    test_names = _record_attr(record, "linked_test_names", None) or []
    test_label = ", ".join(test_names) if test_names else type_label

    block_index = getattr(block, "index", None)
    data_hash = getattr(block, "data_hash", "") or ""
    block_hash = getattr(block, "block_hash", "") or ""
    previous_hash = getattr(block, "previous_hash", "") or ""
    block_time = getattr(block, "timestamp", None)
    timestamp_text = (uploaded_at or block_time or utcnow()).strftime("%d %b %Y, %H:%M UTC")

    message = EmailMessage()
    message["Subject"] = f"NHRS Diagnostic Report #{record_id} - {test_label}"
    message["From"] = sender
    message["To"] = recipient_email
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain="nhrs.local")
    message["X-NHRS-Health-ID"] = str(health_id or "")
    message["X-NHRS-Record-ID"] = str(record_id)
    message["X-NHRS-Block-Index"] = str(block_index)
    message["X-NHRS-SHA256"] = data_hash

    text_body = "\n".join(
        [
            f"Dear {patient_name},",
            "",
            "Your diagnostic report is ready and is attached to this e-mail.",
            "",
            f"  Health ID        : {health_id}",
            f"  Report           : {test_label} ({type_label})",
            f"  Description      : {description}",
            f"  Uploaded         : {timestamp_text} by {uploaded_by}",
            f"  Record number    : #{record_id}",
            f"  Attachment       : {filename}",
            "",
            "Blockchain integrity fingerprint",
            f"  Block index      : #{block_index}",
            f"  SHA-256 (file)   : {data_hash}",
            f"  Block hash       : {block_hash}",
            f"  Previous hash    : {previous_hash}",
            "",
            "The SHA-256 fingerprint above was anchored on the NHRS hash-linked ledger at upload time.",
            "Open this record in the NHRS patient app and tap 'Verify Document Integrity on Blockchain'",
            "to confirm the attachment has not been altered.",
            "",
            "This is an automated message from the National Digital Health Record System (NHRS).",
            "Please do not reply. Contact your diagnostic center for clinical questions.",
        ]
    )
    message.set_content(text_body)

    def cell(label: str, value: str, mono: bool = False) -> str:
        style = "font-family:Consolas,monospace;font-size:12px;word-break:break-all;" if mono else ""
        return (
            f"<tr><td style='padding:4px 12px 4px 0;color:#03045E;font-weight:600;white-space:nowrap'>"
            f"{html.escape(label)}</td><td style='padding:4px 0;{style}'>{html.escape(str(value))}</td></tr>"
        )

    html_body = (
        "<html><body style='font-family:Segoe UI,Arial,sans-serif;background:#F5F8FA;padding:24px;color:#1b2a3a'>"
        "<div style='max-width:640px;margin:auto;background:#ffffff;border-radius:12px;padding:24px;"
        "border-top:6px solid #0077B6'>"
        "<h2 style='color:#03045E;margin-top:0'>NHRS Diagnostic Report</h2>"
        f"<p>Dear {html.escape(patient_name)},</p>"
        "<p>Your diagnostic report is ready and is attached to this e-mail.</p>"
        "<table style='border-collapse:collapse;font-size:14px'>"
        + cell("Health ID", health_id)
        + cell("Report", f"{test_label} ({type_label})")
        + cell("Description", description)
        + cell("Uploaded", f"{timestamp_text} by {uploaded_by}")
        + cell("Record number", f"#{record_id}")
        + cell("Attachment", filename)
        + "</table>"
        "<h3 style='color:#0077B6'>Blockchain integrity fingerprint</h3>"
        "<table style='border-collapse:collapse;font-size:14px'>"
        + cell("Block index", f"#{block_index}")
        + cell("SHA-256 (file)", data_hash, mono=True)
        + cell("Block hash", block_hash, mono=True)
        + cell("Previous hash", previous_hash, mono=True)
        + "</table>"
        "<p style='font-size:13px;color:#4a5b6c'>Open this record in the NHRS patient app and tap "
        "<strong>Verify Document Integrity on Blockchain</strong> to confirm the attachment has not been altered.</p>"
        "<p style='font-size:12px;color:#7a8a99'>Automated message from the National Digital Health Record System "
        "(NHRS). Please do not reply.</p>"
        "</div></body></html>"
    )
    message.add_alternative(html_body, subtype="html")

    detected_mime, _extension = detect_mime(file_bytes)
    mime_type = detected_mime or _record_attr(record, "file_type", None) or "application/octet-stream"
    maintype, _, subtype = mime_type.partition("/")
    message.add_attachment(
        file_bytes,
        maintype=maintype or "application",
        subtype=subtype or "octet-stream",
        filename=filename,
    )
    return message


def _write_outbox(message: EmailMessage, health_id: str, record_id) -> Path:
    EMAIL_OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    stamp = utcnow().strftime("%Y%m%d%H%M%S")
    safe_health_id = secure_filename(str(health_id or "patient")) or "patient"
    outbox_path = EMAIL_OUTBOX_DIR / f"{stamp}_{safe_health_id}_record{record_id}_{uuid.uuid4().hex[:8]}.eml"
    outbox_path.write_bytes(message.as_bytes(policy=policy.SMTP))
    return outbox_path


def send_diagnostic_report_email(
    recipient_email: Optional[str],
    patient_name: str,
    health_id: str,
    record,
    file_bytes: bytes,
    filename: str,
    block,
) -> dict:
    """E-mail a diagnostic report (attachment + blockchain summary) to the patient.

    ``record`` is the MedicalRecord and ``block`` its BlockchainBlock. Returns
    {"sent", "mode", "recipient", "subject", "message_id", "outbox_path", "error", "sent_at"}.
    """
    recipient = (recipient_email or "").strip()
    record_id = _record_attr(record, "id")
    sent_at = utcnow()
    result = {
        "sent": False,
        "mode": "skipped",
        "recipient": recipient or None,
        "subject": None,
        "message_id": None,
        "outbox_path": None,
        "error": None,
        "sent_at": None,
    }
    if not recipient or not _EMAIL_PATTERN.match(recipient):
        result["error"] = "Patient has no valid e-mail address on file"
        return result

    settings = email_settings()
    message = _build_message(
        recipient, patient_name, health_id, record, file_bytes, filename, block, settings["sender"]
    )
    result["subject"] = str(message["Subject"])
    result["message_id"] = str(message["Message-ID"])

    if settings["host"] and not settings["dry_run"]:
        try:
            with smtplib.SMTP(settings["host"], settings["port"], timeout=20) as server:
                server.ehlo()
                if settings["use_tls"]:
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                if settings["user"]:
                    server.login(settings["user"], settings["password"])
                server.send_message(message)
            result.update({"sent": True, "mode": "smtp", "sent_at": sent_at.isoformat()})
            logger.info("Diagnostic report #%s e-mailed to %s via SMTP", record_id, recipient)
            return result
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            logger.warning("SMTP delivery of record #%s failed: %s", record_id, exc)
            outbox_path = _write_outbox(message, health_id, record_id)
            result.update(
                {
                    "sent": False,
                    "mode": "smtp_failed",
                    "outbox_path": str(outbox_path),
                    "error": f"SMTP delivery failed ({exc.__class__.__name__}: {exc}); saved to outbox instead",
                }
            )
            return result

    outbox_path = _write_outbox(message, health_id, record_id)
    result.update({"sent": True, "mode": "outbox_eml", "outbox_path": str(outbox_path), "sent_at": sent_at.isoformat()})
    logger.info("Diagnostic report #%s saved to e-mail outbox %s", record_id, outbox_path.name)
    return result
