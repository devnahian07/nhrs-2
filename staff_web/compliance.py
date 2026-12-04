"""Model Pharmacy licensing requirements: sign-up fields, document storage and the admin review.

A pharmacy is approved only when all six requirements are met and verified by an administrator
(PHARMACY_REQUIREMENTS in shared/models.py):

1. Air conditioning            4. DGDA drug licence (valid, not expired)
2. Cold chain management       5. Business & tax documents (trade licence, e-TIN, optional BIN)
3. Grade-A pharmacist           6. Pharmacist contract
   (full-time, B.Pharm, registered with the Pharmacy Council of Bangladesh: 'A' register)

The owner submits the facts and four supporting documents (PDF / JPG / PNG, checked by their file
signature) when registering on the pharmacy site. The administrator opens the review page
(/admin/pharmacies/<id>/compliance), checks each document, ticks each requirement as verified and
approves. Staff.approval_block_reason re-checks the requirements at every request, so un-verifying
a requirement or an expired DGDA licence suspends the pharmacy immediately.

Documents are stored in uploads/_pharmacy_documents/<pharmacy id>/ (outside every patient folder)
and are served only to administrators and to the pharmacy's own owner.
"""

import re
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from flask import abort, flash, g, redirect, render_template, request, send_file, url_for

from shared.database import UPLOAD_ROOT, detect_mime, resolve_storage_path, to_storage_path, unique_filename, utcnow
from shared.models import (
    COMPLIANCE_STATUS_LABELS,
    PHARMACIST_DEGREES,
    PHARMACY_DOCUMENTS,
    PHARMACY_REQUIREMENT_KEYS,
    PHARMACY_REQUIREMENT_LABELS,
    PHARMACY_REQUIREMENTS,
    MedicalCenter,
    PharmacyCompliance,
    Staff,
)

DOCUMENT_FOLDER = "_pharmacy_documents"
PCB_PATTERN = re.compile(r"^(?:PCB[\s-]*)?A[\s-]*(\d{3,6})$", re.IGNORECASE)
LICENSE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ./\-]{2,59}$")
TIN_PATTERN = re.compile(r"^\d{12}$")
BIN_PATTERN = re.compile(r"^\d{9}(\d{4})?$")
DGDA_EXPIRY_WARNING_DAYS = 60

TEXT_FIELDS = (
    "air_conditioning_details",
    "cold_chain_details",
    "pharmacist_name",
    "pharmacist_degree",
    "pharmacist_university",
    "pcb_registration_number",
    "dgda_license_number",
    "dgda_license_expiry",
    "trade_license_number",
    "tin_number",
    "bin_number",
    "contract_start_date",
)
BOOL_FIELDS = ("has_air_conditioning", "has_cold_chain", "pharmacist_full_time")


def normalize_pcb_number(raw: str) -> Optional[str]:
    """'a 12345', 'PCB-A-12345', 'A-12345' -> 'A-12345'; B / C register numbers -> None."""
    match = PCB_PATTERN.match(str(raw or "").strip())
    return f"A-{match.group(1)}" if match else None


def blank_compliance_form() -> dict:
    form = {name: "" for name in TEXT_FIELDS}
    form.update({name: False for name in BOOL_FIELDS})
    form["pharmacist_degree"] = "B.Pharm"
    return form


def compliance_form_values(compliance: Optional[PharmacyCompliance]) -> dict:
    form = blank_compliance_form()
    if compliance is not None:
        for name in TEXT_FIELDS:
            form[name] = getattr(compliance, name) or ""
        for name in BOOL_FIELDS:
            form[name] = bool(getattr(compliance, name))
    return form


def _parse_date(raw: str) -> Optional[date]:
    try:
        return date.fromisoformat(raw) if re.match(r"^\d{4}-\d{2}-\d{2}$", raw or "") else None
    except ValueError:
        return None


def parse_compliance_form(core, signup: bool) -> Tuple[dict, Dict[str, Tuple[bytes, str, str]], List[str]]:
    """Read and validate the compliance fields of the current request.

    signup=True (owner registration): every requirement must be declared and every document
    attached, the DGDA licence must be valid today. signup=False (administrator review): fields are
    format-checked when filled in; documents are optional (a new upload replaces the old one).
    Returns (form values, documents {kind: (bytes, extension, original name)}, errors).
    """
    form = {name: core._form_value(name) for name in TEXT_FIELDS}
    for name in BOOL_FIELDS:
        form[name] = core._is_checked(request.form.get(name))
    errors: List[str] = []
    today = utcnow().date()

    for flag, details, label in (
        ("has_air_conditioning", "air_conditioning_details", "Air conditioning"),
        ("has_cold_chain", "cold_chain_details", "Cold chain management"),
    ):
        if len(form[details]) > 200:
            errors.append(f"{label}: details must be at most 200 characters.")
        if signup and not form[flag]:
            errors.append(f"{label} is required for a Model Pharmacy: confirm that your pharmacy has it.")

    # Grade-A pharmacist
    if form["pharmacist_name"] and not 3 <= len(form["pharmacist_name"]) <= 100:
        errors.append("Pharmacist's name must be 3-100 characters.")
    elif signup and not form["pharmacist_name"]:
        errors.append("Enter the full name of your Grade-A pharmacist.")
    if form["pharmacist_degree"] not in PHARMACIST_DEGREES:
        errors.append("A Grade-A pharmacist must hold a B.Pharm degree (B.Pharm, B.Pharm (Hons) or M.Pharm).")
    if len(form["pharmacist_university"]) > 150:
        errors.append("University name must be at most 150 characters.")
    elif signup and len(form["pharmacist_university"]) < 3:
        errors.append("Enter the university that awarded the pharmacist's B.Pharm degree.")
    if form["pcb_registration_number"]:
        canonical = normalize_pcb_number(form["pcb_registration_number"])
        if canonical is None:
            errors.append(
                "Pharmacy Council of Bangladesh registration must be a Grade-A ('A' register) number, "
                "e.g. A-12345. B and C register numbers are not Grade-A."
            )
        else:
            form["pcb_registration_number"] = canonical
    elif signup:
        errors.append("Enter the pharmacist's Pharmacy Council of Bangladesh registration number (e.g. A-12345).")
    if signup and not form["pharmacist_full_time"]:
        errors.append("The Grade-A pharmacist must be employed full-time.")

    # DGDA drug licence
    if form["dgda_license_number"] and not LICENSE_PATTERN.match(form["dgda_license_number"]):
        errors.append("DGDA drug licence number: 3-60 letters, digits, spaces, '.', '/' or '-'.")
    elif signup and not form["dgda_license_number"]:
        errors.append("Enter your DGDA drug licence number.")
    expiry = _parse_date(form["dgda_license_expiry"])
    if form["dgda_license_expiry"] and expiry is None:
        errors.append("DGDA licence expiry must be a valid date.")
    elif signup and expiry is None:
        errors.append("Enter the expiry date of your DGDA drug licence.")
    elif signup and expiry is not None and expiry <= today:
        errors.append("Your DGDA drug licence has expired. Renew it before registering.")

    # Business & tax documents
    if form["trade_license_number"] and not LICENSE_PATTERN.match(form["trade_license_number"]):
        errors.append("Trade licence number: 3-60 letters, digits, spaces, '.', '/' or '-'.")
    elif signup and not form["trade_license_number"]:
        errors.append("Enter your trade licence number.")
    if form["tin_number"] and not TIN_PATTERN.match(form["tin_number"]):
        errors.append("e-TIN must be exactly 12 digits.")
    elif signup and not form["tin_number"]:
        errors.append("Enter the business's 12-digit e-TIN.")
    if form["bin_number"] and not BIN_PATTERN.match(form["bin_number"]):
        errors.append("VAT BIN must be 9 or 13 digits (or leave it empty).")

    # Pharmacist contract
    start = _parse_date(form["contract_start_date"])
    if form["contract_start_date"] and start is None:
        errors.append("Contract start date must be a valid date.")
    elif signup and start is None:
        errors.append("Enter the start date of the pharmacist's contract.")
    elif start is not None and start > today + timedelta(days=366):
        errors.append("Contract start date cannot be more than a year ahead.")

    documents: Dict[str, Tuple[bytes, str, str]] = {}
    for kind, (label, _requirement) in PHARMACY_DOCUMENTS.items():
        uploaded = request.files.get(f"doc_{kind}")
        if uploaded is None or not uploaded.filename:
            if signup:
                errors.append(f"Attach the {label} (PDF, JPG or PNG).")
            continue
        data = uploaded.read()
        _mime, extension = detect_mime(data)
        if extension is None:
            errors.append(f"{label}: the file must be a PDF, JPG or PNG.")
            continue
        documents[kind] = (data, extension, uploaded.filename)
    return form, documents, errors


def apply_compliance_form(compliance: PharmacyCompliance, form: dict) -> None:
    for name in TEXT_FIELDS:
        setattr(compliance, name, form[name] or None)
    for name in BOOL_FIELDS:
        setattr(compliance, name, bool(form[name]))


def store_documents(compliance: PharmacyCompliance, center_id: int, documents: Dict[str, Tuple[bytes, str, str]]) -> List:
    """Write the uploaded documents to uploads/_pharmacy_documents/<id>/ and record their paths.
    Returns the written paths (so the caller can remove them if the commit fails)."""
    written = []
    if not documents:
        return written
    folder = (UPLOAD_ROOT / DOCUMENT_FOLDER / str(int(center_id))).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    for kind, (data, extension, original_name) in documents.items():
        path = folder / unique_filename(f"{kind}_{original_name}", extension)
        path.write_bytes(data)
        written.append(path)
        setattr(compliance, f"doc_{kind}", to_storage_path(path))
    return written


def remove_files(paths) -> None:
    for path in paths:
        try:
            path.unlink()
        except OSError:
            pass


def _send_document(compliance: Optional[PharmacyCompliance], kind: str):
    if compliance is None or kind not in PHARMACY_DOCUMENTS:
        abort(404, description="Document not found.")
    stored = compliance.document_path(kind)
    if not stored:
        abort(404, description="This document has not been uploaded.")
    try:
        path = resolve_storage_path(stored)
    except ValueError:
        abort(404, description="Document not found.")
    if not path.is_file():
        abort(404, description="The document file is missing from the server.")
    with path.open("rb") as handle:
        mime_type, extension = detect_mime(handle.read(16))
    label = PHARMACY_DOCUMENTS[kind][0]
    response = send_file(
        path,
        mimetype=mime_type or "application/octet-stream",
        as_attachment=False,
        download_name=f"{re.sub(r'[^A-Za-z0-9]+', '_', label).strip('_')}{extension or ''}",
        max_age=0,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


def register_compliance_routes(app, core, pharmacy_login_required) -> None:
    """Add the admin review routes and the owner's compliance page (called by register_pharmacy_site)."""
    get_db = core.get_db

    def _pharmacy_or_404(center_id: int) -> MedicalCenter:
        center = core._get_or_404(MedicalCenter, center_id, f"Pharmacy #{center_id} was not found.")
        if not center.is_pharmacy:
            abort(404, description=f"Pharmacy #{center_id} was not found.")
        return center

    def _render_review(center: MedicalCenter, form: dict, status_code: int = 200):
        compliance = center.compliance
        rows = (compliance or PharmacyCompliance()).requirement_rows()
        owners = (
            get_db()
            .query(Staff)
            .filter(Staff.center_id == center.id, Staff.role == "pharmacist")
            .order_by(Staff.created_at.asc(), Staff.id.asc())
            .all()
        )
        return (
            render_template(
                "admin_pharmacy_compliance.html",
                center=center,
                compliance=compliance,
                rows=rows,
                form=form,
                owners=owners,
                degrees=PHARMACIST_DEGREES,
                documents=PHARMACY_DOCUMENTS,
                complete=all(row["status"] == "verified" for row in rows),
            ),
            status_code,
        )

    @app.route("/admin/pharmacies/<int:center_id>/compliance", methods=["GET", "POST"])
    @core.login_required
    @core.role_required("admin")
    def admin_pharmacy_compliance(center_id):
        """Review a pharmacy's licensing requirements (admin_pharmacy_compliance.html).

        Context: center (MedicalCenter), compliance (PharmacyCompliance | None), rows
        (requirement_rows()), form (dict of the fields), owners (list[Staff]), degrees, documents
        (PHARMACY_DOCUMENTS), complete (bool).
        POST form: csrf_token, the compliance fields, optional doc_<kind> uploads, verify_<key>
        ('1' = the administrator checked this requirement), review_note, action ('save' |
        'approve'). 'approve' saves and then approves the pharmacy and its pending owner accounts,
        only when every requirement is verified. Validation errors -> 400.
        """
        db = get_db()
        center = _pharmacy_or_404(center_id)
        if request.method == "GET":
            return _render_review(center, compliance_form_values(center.compliance))

        form, documents, errors = parse_compliance_form(core, signup=False)
        review_note = core._form_value("review_note")
        if len(review_note) > 500:
            errors.append("Review note must be at most 500 characters.")
        if errors:
            core._flash_errors(errors)
            return _render_review(center, form, 400)

        compliance = center.compliance
        if compliance is None:
            compliance = PharmacyCompliance(center=center)
            db.add(compliance)
        apply_compliance_form(compliance, form)
        written = store_documents(compliance, center.id, documents)
        not_verifiable = []
        for key in PHARMACY_REQUIREMENT_KEYS:
            wanted = core._is_checked(request.form.get(f"verify_{key}"))
            if wanted and not compliance._submitted(key):
                not_verifiable.append(PHARMACY_REQUIREMENT_LABELS[key])
                wanted = False
            setattr(compliance, f"verified_{key}", wanted)
        compliance.review_note = review_note or None
        compliance.reviewed_by_id = g.staff.id
        compliance.reviewed_at = utcnow()
        db.flush()

        action = core._form_value("action")
        approved_now = False
        if action == "approve":
            if compliance.is_complete:
                center.is_approved = True
                for owner in db.query(Staff).filter(Staff.center_id == center.id, Staff.role == "pharmacist"):
                    owner.is_approved = True
                approved_now = True
            else:
                flash(
                    "Not approved: every requirement must be submitted and verified first "
                    f"(still open: {', '.join(compliance.open_requirement_labels)}).",
                    "danger",
                )
        try:
            db.commit()
        except Exception:
            db.rollback()
            remove_files(written)
            raise
        if not_verifiable:
            flash(
                f"Not marked as verified because the pharmacy has not submitted them yet: {', '.join(not_verifiable)}.",
                "warning",
            )
        if approved_now:
            flash(
                f"{center.name} meets all six Model Pharmacy requirements and is now approved; "
                "its owner can sign in to the NHRS Pharmacy site.",
                "success",
            )
        elif center.is_approved and not compliance.is_complete:
            flash(
                f"{center.name} no longer meets every requirement ({', '.join(compliance.open_requirement_labels)}): "
                "its pharmacists cannot sign in until all requirements are verified again.",
                "warning",
            )
        elif action != "approve":
            flash(f"Licensing review of {center.name} saved ({compliance.verified_count}/6 verified).", "success")
        return redirect(url_for("admin_pharmacy_compliance", center_id=center.id))

    @app.route("/admin/pharmacies/<int:center_id>/documents/<kind>")
    @core.login_required
    @core.role_required("admin")
    def admin_pharmacy_document(center_id, kind):
        """Open a supporting document of a pharmacy (inline PDF / image)."""
        return _send_document(_pharmacy_or_404(center_id).compliance, kind)

    @app.route("/pharmacy/compliance")
    @pharmacy_login_required
    def pharmacy_compliance():
        """The owner's own licensing status (pharmacy_compliance.html).

        Context: pharmacy (MedicalCenter), compliance (PharmacyCompliance), rows
        (requirement_rows()), documents (PHARMACY_DOCUMENTS), dgda_days_left (int | None).
        """
        compliance = g.pharmacy.compliance
        expiry = compliance.dgda_expiry_date if compliance is not None else None
        return render_template(
            "pharmacy_compliance.html",
            pharmacy=g.pharmacy,
            compliance=compliance,
            rows=(compliance or PharmacyCompliance()).requirement_rows(),
            documents=PHARMACY_DOCUMENTS,
            dgda_days_left=(expiry - utcnow().date()).days if expiry is not None else None,
        )

    @app.route("/pharmacy/compliance/documents/<kind>")
    @pharmacy_login_required
    def pharmacy_compliance_document(kind):
        return _send_document(g.pharmacy.compliance, kind)

    @app.context_processor
    def _compliance_globals() -> dict:
        return {
            "compliance_status_labels": COMPLIANCE_STATUS_LABELS,
            "pharmacy_requirements": PHARMACY_REQUIREMENTS,
            "dgda_warning_days": DGDA_EXPIRY_WARNING_DAYS,
            "empty_compliance_rows": lambda: PharmacyCompliance().requirement_rows(),
        }

