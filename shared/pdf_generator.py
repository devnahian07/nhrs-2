import textwrap
from typing import Iterable, List, Mapping, Optional, Sequence, Tuple

PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN_LEFT = 56
MARGIN_TOP = 64
MARGIN_BOTTOM = 64

Line = Tuple[str, str]

_STYLES = {
    "title": ("F2", 18, 26, 60),
    "heading": ("F2", 12, 20, 80),
    "body": ("F1", 11, 16, 92),
    "mono": ("F3", 9, 13, 95),
}


def _escape(text: str) -> bytes:
    encoded = text.encode("cp1252", errors="replace")
    return encoded.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _clean(text: str) -> str:
    return "".join(ch if ch >= " " or ch == "\t" else " " for ch in (text or "")).replace("\t", "    ")


def _layout(lines: Sequence[Line]) -> List[List[bytes]]:
    pages: List[List[bytes]] = [[]]
    y = PAGE_HEIGHT - MARGIN_TOP

    def new_page():
        nonlocal y
        pages.append([])
        y = PAGE_HEIGHT - MARGIN_TOP

    for style, text in lines:
        if style == "blank":
            y -= 10
            continue
        if style == "rule":
            if y - 12 < MARGIN_BOTTOM:
                new_page()
            y -= 6
            pages[-1].append(f"0.6 w {MARGIN_LEFT} {y} m {PAGE_WIDTH - MARGIN_LEFT} {y} l S".encode("ascii"))
            y -= 12
            continue

        font, size, leading, width = _STYLES[style]
        wrapped = textwrap.wrap(_clean(text), width=width) or [""]
        for chunk in wrapped:
            if y - leading < MARGIN_BOTTOM:
                new_page()
            y -= leading
            pages[-1].append(
                b"BT /" + font.encode("ascii") + f" {size} Tf {MARGIN_LEFT} {y} Td (".encode("ascii")
                + _escape(chunk)
                + b") Tj ET"
            )
    return pages


def build_pdf(lines: Sequence[Line]) -> bytes:
    pages = _layout(lines)
    page_count = len(pages)

    objects: List[bytes] = []
    first_page_obj = 6
    kids = " ".join(f"{first_page_obj + 2 * i} 0 R" for i in range(page_count))

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")

    for i, operations in enumerate(pages):
        page_obj = first_page_obj + 2 * i
        content_obj = page_obj + 1
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> /Contents {content_obj} 0 R >>"
            ).encode("ascii")
        )
        stream = b"\n".join(operations)
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream")

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"

    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    output += b"0000000000 65535 f \n"
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode("ascii")
    output += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode(
        "ascii"
    )
    return bytes(output)


def format_medication_lines(items: Iterable[Mapping[str, Optional[str]]]) -> str:

    lines = []
    for number, item in enumerate(items, start=1):
        name = (item.get("medicine_name") or "").strip()
        if not name:
            continue
        details = " | ".join(
            part for part in ((item.get("dosage") or "").strip(), (item.get("frequency") or "").strip(),
                              (item.get("duration") or "").strip()) if part
        )
        line = f"{number}. {name}"
        if details:
            line += f" - {details}"
        instructions = (item.get("instructions") or "").strip()
        if instructions:
            line += f" ({instructions})"
        lines.append(line)
    return "\n".join(lines)


def format_surgery_lines(items: Iterable[Mapping[str, Optional[str]]]) -> str:

    lines = []
    for number, item in enumerate(items, start=1):
        procedure = (item.get("procedure_name") or "").strip()
        if not procedure:
            continue
        parts = []
        urgency = (item.get("urgency") or "").strip()
        if urgency:
            parts.append(f"Urgency: {urgency.capitalize()}")
        scheduled = (item.get("scheduled_date") or "").strip()
        if scheduled:
            parts.append(f"Scheduled: {scheduled}")
        line = f"{number}. {procedure}"
        if parts:
            line += " - " + " | ".join(parts)
        notes = (item.get("notes") or "").strip()
        if notes:
            line += f" ({notes})"
        lines.append(line)
    return "\n".join(lines)


def build_prescription_pdf(
    patient_name: str,
    national_id: str,
    date_of_birth: str,
    gender: str,
    physician_name: str,
    issued_at: str,
    diagnosis: str,
    medications: str,
    clinical_notes: str,
    follow_up: str = "",
    surgeries: Optional[str] = None,
    *,
    id_label: str = "National ID",
    patient_age: Optional[int] = None,
    physician_specialty: Optional[str] = None,
    physician_bmdc: Optional[str] = None,
    physician_qualification: Optional[str] = None,
    center_name: Optional[str] = None,
) -> bytes:

    lines: List[Line] = [
        ("title", "National Digital Health Record System"),
        ("body", "Electronic Prescription  -  Blockchain-anchored medical document"),
    ]
    if center_name:
        lines.append(("body", f"Issuing facility: {center_name}"))
    lines += [
        ("rule", ""),
        ("heading", "Patient"),
        ("body", f"Name: {patient_name}"),
        ("body", f"{id_label}: {national_id}"),
    ]
    dob_line = f"Date of Birth: {date_of_birth}"
    if patient_age is not None:
        dob_line += f" (age {patient_age})"
    lines += [("body", f"{dob_line}    Gender: {gender}"), ("blank", ""), ("heading", "Diagnosis")]
    for paragraph in (diagnosis or "Not specified").splitlines() or [""]:
        lines.append(("body", paragraph))
    lines += [("blank", ""), ("heading", "Rx  -  Medications & Dosage")]
    for paragraph in (medications or "None").splitlines() or [""]:
        lines.append(("body", paragraph))
    if surgeries and surgeries.strip():
        lines += [("blank", ""), ("heading", "Recommended Surgical Procedures")]
        for paragraph in surgeries.splitlines():
            lines.append(("body", paragraph))
    lines += [("blank", ""), ("heading", "Clinical Notes")]
    for paragraph in (clinical_notes or "None").splitlines() or [""]:
        lines.append(("body", paragraph))
    if follow_up:
        lines += [("blank", ""), ("heading", "Follow-up")]
        for paragraph in follow_up.splitlines() or [""]:
            lines.append(("body", paragraph))

    physician_line = f"Prescribing Physician: {physician_name}"
    if physician_specialty:
        physician_line += f" ({physician_specialty})"
    lines += [("blank", ""), ("rule", ""), ("body", physician_line)]
    if physician_qualification:
        lines.append(("body", f"Qualification: {physician_qualification}"))
    if physician_bmdc:
        lines.append(("body", f"BMDC Registration No.: {physician_bmdc}"))
    lines += [
        ("body", f"Signature: {physician_name} (digitally issued)"),
        ("body", f"Issued (UTC): {issued_at}"),
        ("blank", ""),
        ("mono", "The SHA-256 hash of this exact file is recorded in the NHRS ledger."),
        ("mono", "Any modification to this document will be detected on verification."),
    ]
    return build_pdf(lines)
