"""NHRS Pharmacy site: a separate, shop-style portal for pharmacy owners (mounted under /pharmacy/).

Each pharmacy owner signs up (pharmacy + owner account + the six Model Pharmacy licensing
requirements with their documents, all pending until an administrator verifies every requirement
and approves them - see staff_web/compliance.py), then runs their own shop:

* Inventory - their own catalogue of medicines, surgical items, devices ... with a price label
  per item, stock levels, reorder levels and a full stock-movement log (opening, restock, sale,
  adjustment, price change).
* Counter - the patient gives their NID / Unique ID; the pharmacist sees the patient's verified
  prescriptions, allocates products from stock to each prescribed medicine (plus any
  over-the-counter items) in a cart and checks out. Checkout creates a PharmacyBill, takes the
  items out of stock, marks the prescribed medicines as dispensed (only when the prescription
  still verifies against the blockchain) - and the bill appears in the patient's mobile app.
  The same "Serve a patient" workspace is built into the shop overview (dashboard), so a sale can
  be made without leaving it.
* Bills - every sale with paid / unpaid status (patients pay at the counter).

Every query is scoped to the signed-in owner's pharmacy (g.staff.center_id), so a pharmacy can
never see or change another pharmacy's stock, prices or bills.

TEMPLATE CONTRACT: templates are pharmacy_*.html (they extend pharmacy_base.html, which extends
base.html). Each view docstring lists the context it passes. All amounts are integer paisa in
the database; templates show them with format_taka(paisa) and forms take decimal Taka strings.
"""

import re
import secrets
from datetime import timedelta
from functools import wraps
from typing import Dict, List, Optional, Tuple

from flask import abort, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from shared import notifications
from shared.database import utcnow
from staff_web.compliance import (
    apply_compliance_form,
    blank_compliance_form,
    parse_compliance_form,
    register_compliance_routes,
    remove_files,
    store_documents,
)
from shared.models import (
    BILL_STATUSES,
    PAYMENT_METHOD_LABELS,
    PAYMENT_METHODS,
    PHARMACIST_DEGREES,
    PHARMACY_DOCUMENTS,
    PRODUCT_CATEGORIES,
    PRODUCT_CATEGORY_LABELS,
    MedicalCenter,
    Patient,
    PharmacyBill,
    PharmacyBillItem,
    PharmacyCompliance,
    PharmacyProduct,
    PrescriptionItem,
    Staff,
    StockMovement,
    format_taka,
    taka_string,
)

CART_SESSION_KEY = "pharmacy_carts"
MAX_CART_LINES = 40
MAX_CARTS = 5
MAX_QUANTITY = 100000
MAX_PRICE_PAISA = 100_000_000  # 10 lakh Taka per unit
MONEY_PATTERN = re.compile(r"^\d{1,9}(\.\d{1,2})?$")
BILL_LIST_LIMIT = 200
CATALOG_LIMIT = 500


def parse_money(raw) -> Optional[int]:
    """'12', '12.5', '12.50' -> paisa (1250); anything else -> None."""
    text = str(raw or "").strip().replace(",", "")
    if not MONEY_PATTERN.match(text):
        return None
    whole, _, fraction = text.partition(".")
    return int(whole) * 100 + int((fraction + "00")[:2])


def register_pharmacy_site(app, core) -> None:
    """Add the pharmacy routes to the Flask app. ``core`` is the staff_web.app module (helpers)."""

    get_db = core.get_db
    ViewData = core.ViewData

    # ------------------------------------------------------------------ access control

    def pharmacy_login_required(view):
        """Signed-in, approved pharmacist of an approved pharmacy (g.staff, g.pharmacy)."""

        @wraps(view)
        def wrapped(*args, **kwargs):
            staff_id = session.get("staff_id")
            if staff_id is None:
                flash("Please sign in to your pharmacy account.", "warning")
                if request.method == "GET":
                    return redirect(url_for("pharmacy_login", next=core._current_path()))
                return redirect(url_for("pharmacy_login"))
            staff = get_db().get(Staff, staff_id) if core._valid_db_id(staff_id) else None
            if staff is None:
                session.clear()
                flash("Your account no longer exists. Please contact the NHRS administrator.", "danger")
                return redirect(url_for("pharmacy_login"))
            reason = staff.approval_block_reason
            if reason is not None:
                session.clear()
                flash(reason, "danger")
                return redirect(url_for("pharmacy_login"))
            if staff.role != "pharmacist":
                flash("The pharmacy site is for pharmacy accounts. You are signed in to the staff portal.", "info")
                return redirect(url_for(core._home_endpoint(staff)))
            g.staff = staff
            g.staff_resolved = True
            g.pharmacy = staff.center
            return view(*args, **kwargs)

        return wrapped

    def _owned_product(product_id: int) -> PharmacyProduct:
        product = core._get_or_404(PharmacyProduct, product_id, f"Product #{product_id} was not found.")
        if product.pharmacy_id != g.pharmacy.id:
            abort(404, description=f"Product #{product_id} was not found.")
        return product

    def _owned_bill(bill_id: int) -> PharmacyBill:
        bill = core._get_or_404(PharmacyBill, bill_id, f"Bill #{bill_id} was not found.")
        if bill.pharmacy_id != g.pharmacy.id:
            abort(404, description=f"Bill #{bill_id} was not found.")
        return bill

    def _back(default_endpoint: str, **values) -> str:
        return core._safe_redirect_target(request.form.get("next"), allow_absolute=False) or url_for(
            default_endpoint, **values
        )

    def _start_session(staff: Staff) -> None:
        csrf_token = session.get(core.CSRF_SESSION_KEY)
        session.clear()
        session.permanent = True
        session["staff_id"] = staff.id
        session["username"] = staff.username
        session["full_name"] = staff.full_name
        session["role"] = staff.role
        session[core.CSRF_SESSION_KEY] = (
            csrf_token if isinstance(csrf_token, str) and csrf_token else secrets.token_urlsafe(32)
        )

    # ------------------------------------------------------------------ public pages

    @app.route("/pharmacy")
    def pharmacy_root():
        return redirect(url_for("pharmacy_home"))

    @app.route("/pharmacy/dashboard")
    def pharmacy_dashboard():
        """Old v1 address of the pharmacy portal: kept as a permanent alias of the shop home."""
        return redirect(url_for("pharmacy_home"))

    @app.route("/pharmacy/login", methods=["GET", "POST"])
    def pharmacy_login():
        """Pharmacy sign-in (pharmacy_login.html). Only pharmacist accounts may sign in here.

        Context: username (str). Form: csrf_token, username, password; optional ?next=.
        Bad credentials -> 401; account / pharmacy not approved -> 403 with the reason flashed;
        a staff (non-pharmacy) account -> 403 pointing to the staff portal.
        """
        db = get_db()
        if request.method == "GET":
            staff = core.get_current_staff()
            if staff is not None and staff.role == "pharmacist":
                return redirect(url_for("pharmacy_home"))
            return render_template("pharmacy_login.html", username=core._clean(request.args.get("username"), 50))

        username = core._form_value("username")
        password = request.form.get("password", "") or ""
        staff = None
        if username and len(username) <= 50:
            staff = (
                db.query(Staff)
                .filter(func.lower(Staff.username) == username.lower())
                .order_by(Staff.id.asc())
                .first()
            )
        password_ok = core.verify_password(password, staff.password_hash if staff is not None else None)
        if staff is None or not password_ok:
            flash("Invalid username or password.", "danger")
            return render_template("pharmacy_login.html", username=username[:50]), 401
        if staff.role != "pharmacist":
            flash("This is the pharmacy site. Doctors, assistants and administrators sign in on the staff portal.", "warning")
            return render_template("pharmacy_login.html", username=staff.username), 403
        reason = staff.approval_block_reason
        if reason is not None:
            flash(reason, "danger")
            return render_template("pharmacy_login.html", username=staff.username), 403

        _start_session(staff)
        flash(f"Welcome back, {staff.full_name}.", "success")
        next_target = core._safe_next(request.args.get("next")) or core._safe_next(request.form.get("next"))
        return redirect(next_target or url_for("pharmacy_home"))

    @app.route("/pharmacy/logout", methods=["GET", "POST"])
    def pharmacy_logout():
        was_signed_in = "staff_id" in session
        session.clear()
        if was_signed_in:
            flash("You have been signed out of the pharmacy site.", "info")
        return redirect(url_for("pharmacy_login"))

    def _blank_signup_form() -> dict:
        return {"pharmacy_name": "", "address": "", "phone": "", "email": "", "full_name": "", "username": ""}

    def _render_register(form: dict, compliance_form: dict, status_code: int = 200):
        return (
            render_template(
                "pharmacy_register.html",
                form=form,
                compliance_form=compliance_form,
                degrees=PHARMACIST_DEGREES,
                documents=PHARMACY_DOCUMENTS,
                min_password_length=core.MIN_PASSWORD_LENGTH,
                max_upload_mb=core.MAX_UPLOAD_MB,
            ),
            status_code,
        )

    @app.route("/pharmacy/register", methods=["GET", "POST"])
    def pharmacy_register():
        """Pharmacy owner self-registration (pharmacy_register.html, multipart; errors -> 400).

        Context: form (dict: pharmacy_name, address, phone, email, full_name, username),
        compliance_form (dict: see staff_web.compliance.TEXT_FIELDS / BOOL_FIELDS), degrees,
        documents (PHARMACY_DOCUMENTS), min_password_length, max_upload_mb.
        Form: csrf_token, the fields above, password, confirm_password, the six licensing
        requirements (has_air_conditioning, has_cold_chain, pharmacist_*, pcb_registration_number,
        dgda_license_*, trade_license_number, tin_number, bin_number, contract_start_date) and the
        four documents doc_dgda_license, doc_business, doc_pharmacist_certificate,
        doc_pharmacist_contract (PDF / JPG / PNG).
        Success: MedicalCenter(center_type='pharmacy', is_approved=False) + Staff(role='pharmacist',
        is_approved=False) + PharmacyCompliance (nothing verified yet) in one commit; the
        administrator verifies the six requirements and approves on the Approvals page. Flash + 302
        to pharmacy_login.
        """
        if request.method == "GET":
            return _render_register(_blank_signup_form(), blank_compliance_form())
        db = get_db()
        form = {key: core._form_value(key) for key in _blank_signup_form()}
        password = request.form.get("password", "") or ""
        confirm = request.form.get("confirm_password", "") or ""
        compliance_form, documents, errors = parse_compliance_form(core, signup=True)
        if not (2 <= len(form["pharmacy_name"]) <= 150):
            errors.append("Pharmacy name must be 2-150 characters.")
        if not (5 <= len(form["address"]) <= 255):
            errors.append("Please enter the pharmacy's full address (5-255 characters).")
        if not core.PHONE_PATTERN.match(form["phone"]):
            errors.append("Enter a valid phone number, e.g. +8801712345678.")
        if form["email"] and (len(form["email"]) > 120 or not core.EMAIL_PATTERN.match(form["email"])):
            errors.append("Enter a valid e-mail address or leave it empty.")
        if not (2 <= len(form["full_name"]) <= 100):
            errors.append("Owner name must be 2-100 characters.")
        if not core.USERNAME_PATTERN.match(form["username"]):
            errors.append("Username must be 3-50 characters: letters, digits, dot, underscore or hyphen.")
        elif core._username_taken(db, form["username"]):
            errors.append(f"The username '{form['username']}' is already taken. Please choose another one.")
        if len(password) < core.MIN_PASSWORD_LENGTH:
            errors.append(f"Password must be at least {core.MIN_PASSWORD_LENGTH} characters long.")
        elif len(password) > core.MAX_PASSWORD_LENGTH:
            errors.append(f"Password must be at most {core.MAX_PASSWORD_LENGTH} characters long.")
        elif password != confirm:
            errors.append("Password and confirmation do not match.")
        if errors:
            core._flash_errors(errors)
            return _render_register(form, compliance_form, 400)

        pharmacy = MedicalCenter(
            name=form["pharmacy_name"],
            center_type="pharmacy",
            address=form["address"],
            phone=form["phone"],
            email=form["email"] or None,
            is_approved=False,
        )
        owner = Staff(
            username=form["username"],
            password_hash=core.hash_password(password),
            full_name=form["full_name"],
            role="pharmacist",
            center=pharmacy,
            is_approved=False,
        )
        compliance = PharmacyCompliance(center=pharmacy)
        apply_compliance_form(compliance, compliance_form)
        db.add_all([pharmacy, owner, compliance])
        written = []
        try:
            db.flush()
            written = store_documents(compliance, pharmacy.id, documents)
            notifications.registration_pending(db, owner)
            db.commit()
        except IntegrityError:
            db.rollback()
            remove_files(written)
            flash("This username was just registered by someone else. Please choose another one.", "danger")
            return _render_register(form, compliance_form, 400)
        except Exception:
            db.rollback()
            remove_files(written)
            raise
        flash(
            f"Thank you, {owner.full_name}. {pharmacy.name} and its licensing documents have been submitted. "
            "The NHRS administrator verifies all six Model Pharmacy requirements; you can sign in as soon as "
            "your pharmacy is approved.",
            "success",
        )
        return redirect(url_for("pharmacy_login"))

    # ------------------------------------------------------------------ shop home

    @app.route("/pharmacy/")
    @pharmacy_login_required
    def pharmacy_home():
        """Shop overview / dashboard (pharmacy_home.html) with the "Serve a patient" section.

        Query: q (patient NID / Unique ID) and find, exactly as on the counter page.
        Context: pharmacy (MedicalCenter), kpis (ViewData: sales_today_paisa, bills_today,
        unpaid_paisa, unpaid_bills, products, low_stock, out_of_stock, units_in_stock,
        stock_value_paisa), recent_bills (list[PharmacyBill], 8 newest), low_stock_products
        (list[PharmacyProduct], up to 8: out of stock first), compliance (PharmacyCompliance),
        dgda_days_left (int | None), plus every key of _serve_context() with
        serve_endpoint='pharmacy_home'.
        """
        db = get_db()
        pharmacy = g.pharmacy
        start_of_day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        bills_today = db.query(PharmacyBill).filter(
            PharmacyBill.pharmacy_id == pharmacy.id, PharmacyBill.created_at >= start_of_day
        )
        active = db.query(PharmacyProduct).filter(
            PharmacyProduct.pharmacy_id == pharmacy.id, PharmacyProduct.is_active.is_(True)
        )
        products = active.all()
        unpaid = db.query(PharmacyBill).filter(PharmacyBill.pharmacy_id == pharmacy.id, PharmacyBill.status == "unpaid")
        kpis = ViewData(
            sales_today_paisa=bills_today.with_entities(func.coalesce(func.sum(PharmacyBill.total_paisa), 0)).scalar() or 0,
            bills_today=bills_today.count(),
            unpaid_paisa=unpaid.with_entities(func.coalesce(func.sum(PharmacyBill.total_paisa), 0)).scalar() or 0,
            unpaid_bills=unpaid.count(),
            products=len(products),
            low_stock=sum(1 for p in products if p.is_low_stock),
            out_of_stock=sum(1 for p in products if p.is_out_of_stock),
            units_in_stock=sum(max(p.stock_quantity, 0) for p in products),
            stock_value_paisa=sum(max(p.stock_quantity, 0) * p.unit_price_paisa for p in products),
        )
        recent_bills = (
            db.query(PharmacyBill)
            .options(joinedload(PharmacyBill.patient), selectinload(PharmacyBill.items))
            .filter(PharmacyBill.pharmacy_id == pharmacy.id)
            .order_by(PharmacyBill.created_at.desc(), PharmacyBill.id.desc())
            .limit(8)
            .all()
        )
        low = sorted(
            (p for p in products if p.is_low_stock or p.is_out_of_stock),
            key=lambda p: (p.stock_quantity > 0, p.stock_quantity, p.name.lower()),
        )[:8]
        compliance = pharmacy.compliance
        expiry = compliance.dgda_expiry_date if compliance is not None else None
        return render_template(
            "pharmacy_home.html",
            kpis=kpis,
            recent_bills=recent_bills,
            low_stock_products=low,
            compliance=compliance,
            dgda_days_left=(expiry - utcnow().date()).days if expiry is not None else None,
            **_serve_context(db, "pharmacy_home"),
        )

    # ------------------------------------------------------------------ inventory

    def _blank_product_form() -> dict:
        return {
            "name": "",
            "category": "medicine",
            "generic_name": "",
            "strength": "",
            "dosage_form": "",
            "unit": "",
            "manufacturer": "",
            "sku": "",
            "unit_price": "",
            "stock_quantity": "0",
            "reorder_level": "10",
        }

    def _validate_product_form(form: dict, require_stock: bool) -> Tuple[List[str], dict]:
        errors: List[str] = []
        values: dict = {}
        if not (2 <= len(form["name"]) <= 150):
            errors.append("Product name must be 2-150 characters.")
        if form["category"] not in PRODUCT_CATEGORIES:
            errors.append("Choose a valid category.")
        for key, label, limit in (
            ("generic_name", "Generic name", 150),
            ("strength", "Strength", 60),
            ("dosage_form", "Form", 60),
            ("manufacturer", "Manufacturer", 120),
            ("sku", "SKU / barcode", 60),
        ):
            if len(form[key]) > limit:
                errors.append(f"{label} must be at most {limit} characters.")
        unit = form["unit"] or ("piece" if form["category"] != "medicine" else "tablet")
        if len(unit) > 40:
            errors.append("Unit must be at most 40 characters.")
        price = parse_money(form["unit_price"])
        if price is None or price <= 0 or price > MAX_PRICE_PAISA:
            errors.append("Enter a selling price per unit in Taka, e.g. 12.50.")
        reorder = core._parse_int(form["reorder_level"])
        if reorder is None or reorder > MAX_QUANTITY:
            errors.append("Reorder level must be a whole number (0 or more).")
        stock = 0
        if require_stock:
            stock = core._parse_int(form["stock_quantity"])
            if stock is None or stock > MAX_QUANTITY:
                errors.append("Opening stock must be a whole number (0 or more).")
        values = {
            "name": form["name"],
            "category": form["category"],
            "generic_name": form["generic_name"] or None,
            "strength": form["strength"] or None,
            "dosage_form": form["dosage_form"] or None,
            "unit": unit,
            "manufacturer": form["manufacturer"] or None,
            "sku": form["sku"] or None,
            "unit_price_paisa": price or 0,
            "reorder_level": reorder or 0,
            "stock_quantity": stock or 0,
        }
        return errors, values

    def _duplicate_product(db, name: str, strength: Optional[str], exclude_id: Optional[int] = None) -> bool:
        query = db.query(PharmacyProduct.id).filter(
            PharmacyProduct.pharmacy_id == g.pharmacy.id,
            func.lower(PharmacyProduct.name) == name.lower(),
            func.lower(func.coalesce(PharmacyProduct.strength, "")) == (strength or "").lower(),
        )
        if exclude_id is not None:
            query = query.filter(PharmacyProduct.id != exclude_id)
        return query.first() is not None

    def _render_inventory(form: Optional[dict] = None, status_code: int = 200, open_form: bool = False):
        db = get_db()
        q = core._clean(request.args.get("q"), 80)
        category = core._clean(request.args.get("category"), 30)
        stock = core._clean(request.args.get("stock"), 10)
        show_inactive = request.args.get("show") == "inactive"
        query = db.query(PharmacyProduct).filter(PharmacyProduct.pharmacy_id == g.pharmacy.id)
        if not show_inactive:
            query = query.filter(PharmacyProduct.is_active.is_(True))
        else:
            query = query.filter(PharmacyProduct.is_active.is_(False))
        if q:
            pattern = f"%{core._like_pattern(q)}%"
            query = query.filter(
                or_(
                    PharmacyProduct.name.ilike(pattern, escape="\\"),
                    PharmacyProduct.generic_name.ilike(pattern, escape="\\"),
                    PharmacyProduct.manufacturer.ilike(pattern, escape="\\"),
                    PharmacyProduct.sku.ilike(pattern, escape="\\"),
                )
            )
        if category in PRODUCT_CATEGORIES:
            query = query.filter(PharmacyProduct.category == category)
        products = query.order_by(PharmacyProduct.name.asc(), PharmacyProduct.id.asc()).limit(CATALOG_LIMIT).all()
        if stock == "low":
            products = [p for p in products if p.is_low_stock]
        elif stock == "out":
            products = [p for p in products if p.is_out_of_stock]
        counts = dict(
            db.query(PharmacyProduct.category, func.count(PharmacyProduct.id))
            .filter(PharmacyProduct.pharmacy_id == g.pharmacy.id, PharmacyProduct.is_active.is_(True))
            .group_by(PharmacyProduct.category)
            .all()
        )
        return (
            render_template(
                "pharmacy_inventory.html",
                pharmacy=g.pharmacy,
                products=products,
                q=q,
                category=category if category in PRODUCT_CATEGORIES else "",
                stock=stock if stock in ("low", "out") else "",
                show_inactive=show_inactive,
                category_counts=counts,
                total_active=sum(counts.values()),
                categories=PRODUCT_CATEGORY_LABELS,
                form=form or _blank_product_form(),
                open_form=open_form,
            ),
            status_code,
        )

    @app.route("/pharmacy/inventory")
    @pharmacy_login_required
    def pharmacy_inventory():
        """Shop catalogue (pharmacy_inventory.html): product cards with price labels and stock.

        Query: q (search name / generic / manufacturer / SKU), category, stock ('low' | 'out'),
        show=inactive. Context: pharmacy, products (list[PharmacyProduct]), q, category, stock,
        show_inactive, category_counts (dict category -> active count), total_active, categories
        (PRODUCT_CATEGORY_LABELS), form (new-product values), open_form (bool).
        Quick restock per card: POST url_for('pharmacy_product_stock', product_id=p.id) with
        action=restock, quantity. New product: POST url_for('pharmacy_product_create').
        """
        return _render_inventory()

    @app.route("/pharmacy/products/new", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_product_create():
        """Add a product. Form: name, category, generic_name, strength, dosage_form, unit,
        manufacturer, sku, unit_price (Taka), stock_quantity (opening stock), reorder_level."""
        db = get_db()
        form = {key: core._form_value(key) for key in _blank_product_form()}
        errors, values = _validate_product_form(form, require_stock=True)
        if not errors and _duplicate_product(db, values["name"], values["strength"]):
            errors.append(f"{values['name']} {values['strength'] or ''} is already in your catalogue.".replace("  ", " "))
        if errors:
            core._flash_errors(errors)
            return _render_inventory(form, 400, open_form=True)
        product = PharmacyProduct(pharmacy_id=g.pharmacy.id, **values)
        db.add(product)
        db.flush()
        db.add(
            StockMovement(
                product_id=product.id,
                pharmacy_id=g.pharmacy.id,
                staff_id=g.staff.id,
                reason="opening",
                change=product.stock_quantity,
                balance_after=product.stock_quantity,
                note=f"Added to catalogue at {format_taka(product.unit_price_paisa)} per {product.unit}",
            )
        )
        db.commit()
        flash(
            f"{product.display_name} added at {product.price_label} per {product.unit} "
            f"({product.stock_quantity} in stock).",
            "success",
        )
        return redirect(url_for("pharmacy_inventory"))

    @app.route("/pharmacy/products/<int:product_id>")
    @pharmacy_login_required
    def pharmacy_product(product_id):
        """Product page (pharmacy_product.html): details, price, edit form, stock form and the
        full stock-movement log. Context: product, movements (list[StockMovement], newest
        first, up to 200), form (edit values), units_sold (int), revenue_paisa (int)."""
        db = get_db()
        product = _owned_product(product_id)
        movements = (
            db.query(StockMovement)
            .options(joinedload(StockMovement.staff), joinedload(StockMovement.bill).joinedload(PharmacyBill.patient))
            .filter(StockMovement.product_id == product.id)
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .limit(200)
            .all()
        )
        sold = (
            db.query(
                func.coalesce(func.sum(PharmacyBillItem.quantity), 0),
                func.coalesce(func.sum(PharmacyBillItem.line_total_paisa), 0),
            )
            .filter(PharmacyBillItem.product_id == product.id)
            .one()
        )
        return render_template(
            "pharmacy_product.html",
            pharmacy=g.pharmacy,
            product=product,
            movements=movements,
            form=_product_form_values(product),
            units_sold=int(sold[0] or 0),
            revenue_paisa=int(sold[1] or 0),
            categories=PRODUCT_CATEGORY_LABELS,
        )

    def _product_form_values(product: PharmacyProduct) -> dict:
        return {
            "name": product.name,
            "category": product.category,
            "generic_name": product.generic_name or "",
            "strength": product.strength or "",
            "dosage_form": product.dosage_form or "",
            "unit": product.unit or "",
            "manufacturer": product.manufacturer or "",
            "sku": product.sku or "",
            "unit_price": taka_string(product.unit_price_paisa),
            "stock_quantity": str(product.stock_quantity),
            "reorder_level": str(product.reorder_level),
        }

    @app.route("/pharmacy/products/<int:product_id>/edit", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_product_update(product_id):
        """Edit details and the price label (a price change is written to the stock log)."""
        db = get_db()
        product = _owned_product(product_id)
        form = {key: core._form_value(key) for key in _blank_product_form()}
        errors, values = _validate_product_form(form, require_stock=False)
        if not errors and _duplicate_product(db, values["name"], values["strength"], exclude_id=product.id):
            errors.append("Another product with this name and strength is already in your catalogue.")
        if errors:
            core._flash_errors(errors)
            return redirect(url_for("pharmacy_product", product_id=product.id))
        old_price = product.unit_price_paisa
        values.pop("stock_quantity")
        for key, value in values.items():
            setattr(product, key, value)
        if old_price != product.unit_price_paisa:
            db.add(
                StockMovement(
                    product_id=product.id,
                    pharmacy_id=g.pharmacy.id,
                    staff_id=g.staff.id,
                    reason="price_change",
                    change=0,
                    balance_after=product.stock_quantity,
                    note=f"Price {format_taka(old_price)} -> {format_taka(product.unit_price_paisa)} per {product.unit}",
                )
            )
        db.commit()
        flash(f"{product.display_name} updated. Price: {product.price_label} per {product.unit}.", "success")
        return redirect(url_for("pharmacy_product", product_id=product.id))

    @app.route("/pharmacy/products/<int:product_id>/stock", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_product_stock(product_id):
        """Stock change. Form: action ('restock' adds quantity | 'adjust' sets a signed change
        such as -3 for damaged / expired items), quantity, note, next (optional)."""
        db = get_db()
        product = _owned_product(product_id)
        target = _back("pharmacy_product", product_id=product.id)
        action = core._form_value("action")
        raw = core._form_value("quantity").replace(" ", "")
        note = core._clean(request.form.get("note"), 200) or None
        if action not in ("restock", "adjust"):
            flash("Unknown stock action.", "danger")
            return redirect(target)
        negative = raw.startswith("-")
        amount = core._parse_int(raw.lstrip("+-"))
        if amount is None or amount == 0 or amount > MAX_QUANTITY or (action == "restock" and negative):
            flash("Enter a quantity (a whole number; for an adjustment you may use a minus sign, e.g. -2).", "danger")
            return redirect(target)
        change = -amount if negative else amount
        if action == "adjust" and not note:
            flash("Please give a reason for the adjustment (e.g. damaged, expired, counted).", "danger")
            return redirect(target)
        if product.stock_quantity + change < 0:
            flash(
                f"Cannot remove {abs(change)}: only {product.stock_quantity} {product.unit}(s) of "
                f"{product.display_name} are in stock.",
                "danger",
            )
            return redirect(target)
        updated = (
            db.query(PharmacyProduct)
            .filter(PharmacyProduct.id == product.id, PharmacyProduct.stock_quantity + change >= 0)
            .update(
                {PharmacyProduct.stock_quantity: PharmacyProduct.stock_quantity + change, PharmacyProduct.updated_at: utcnow()},
                synchronize_session=False,
            )
        )
        if not updated:
            db.rollback()
            flash("The stock changed a moment ago - please try again.", "warning")
            return redirect(target)
        db.expire(product)
        db.add(
            StockMovement(
                product_id=product.id,
                pharmacy_id=g.pharmacy.id,
                staff_id=g.staff.id,
                reason=action,
                change=change,
                balance_after=product.stock_quantity,
                note=note,
            )
        )
        db.commit()
        verb = "Restocked" if action == "restock" else "Adjusted"
        flash(
            f"{verb} {product.display_name}: {'+' if change > 0 else ''}{change}. Now {product.stock_quantity} in stock.",
            "success",
        )
        return redirect(target)

    @app.route("/pharmacy/products/<int:product_id>/toggle", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_product_toggle(product_id):
        """Hide a product from the counter (discontinue) or bring it back."""
        db = get_db()
        product = _owned_product(product_id)
        product.is_active = not product.is_active
        db.commit()
        if product.is_active:
            flash(f"{product.display_name} is back in your catalogue.", "success")
        else:
            flash(f"{product.display_name} discontinued; it no longer appears at the counter.", "info")
        return redirect(_back("pharmacy_product", product_id=product.id))

    # ------------------------------------------------------------------ counter: cart in the session

    def _carts() -> Dict[str, list]:
        carts = session.get(CART_SESSION_KEY)
        return carts if isinstance(carts, dict) else {}

    def _cart_lines(patient_id: int) -> List[dict]:
        lines = _carts().get(f"{g.pharmacy.id}:{patient_id}")
        return [line for line in lines if isinstance(line, dict)] if isinstance(lines, list) else []

    def _save_cart(patient_id: int, lines: List[dict]) -> None:
        carts = dict(_carts())
        key = f"{g.pharmacy.id}:{patient_id}"
        if lines:
            carts.pop(key, None)
            carts[key] = lines
            while len(carts) > MAX_CARTS:  # keep only the most recent carts
                carts.pop(next(iter(carts)))
        else:
            carts.pop(key, None)
        session[CART_SESSION_KEY] = carts
        session.modified = True

    def _resolve_cart(db, patient: Patient) -> ViewData:
        """Cart lines joined with live stock and price; problems listed per line."""
        lines = _cart_lines(patient.id)
        product_ids = {line.get("p") for line in lines}
        rx_ids = {line.get("rx") for line in lines if line.get("rx")}
        products = {
            p.id: p
            for p in db.query(PharmacyProduct).filter(PharmacyProduct.id.in_(product_ids or {-1})).all()
        }
        rx_items = {
            item.id: item for item in db.query(PrescriptionItem).filter(PrescriptionItem.id.in_(rx_ids or {-1})).all()
        }
        needed: Dict[int, int] = {}
        for line in lines:
            needed[line.get("p")] = needed.get(line.get("p"), 0) + int(line.get("q") or 0)
        resolved = []
        subtotal = 0
        for line in lines:
            product = products.get(line.get("p"))
            rx = rx_items.get(line.get("rx")) if line.get("rx") else None
            quantity = int(line.get("q") or 0)
            problems = []
            if product is None or product.pharmacy_id != g.pharmacy.id:
                problems.append("This product no longer exists.")
            else:
                if not product.is_active:
                    problems.append("Discontinued.")
                if needed.get(product.id, 0) > product.stock_quantity:
                    problems.append(f"Only {product.stock_quantity} in stock.")
            if line.get("rx"):
                if rx is None or rx.patient_id != patient.id:
                    problems.append("The prescribed medicine was not found.")
                elif rx.is_dispensed:
                    problems.append("Already dispensed.")
            line_total = (product.unit_price_paisa if product else 0) * quantity
            subtotal += line_total
            resolved.append(
                ViewData(key=line.get("k"), product=product, rx=rx, quantity=quantity, line_total=line_total, problems=problems)
            )
        return ViewData(
            lines=resolved,
            subtotal=subtotal,
            count=sum(line["quantity"] for line in resolved),
            has_problems=any(line["problems"] for line in resolved),
        )

    def _patient_from_form(db) -> Optional[Patient]:
        patient_id = core._parse_int(request.form.get("patient_id"))
        return db.get(Patient, patient_id) if patient_id is not None else None

    def _serve_endpoint() -> str:
        """Where the serve forms came from: the dashboard (origin=home) or the counter page."""
        return "pharmacy_home" if request.form.get("origin") == "home" else "pharmacy_counter"

    def _counter_url(patient: Optional[Patient], **extra) -> str:
        endpoint = _serve_endpoint()
        if endpoint == "pharmacy_home":
            extra.setdefault("_anchor", "serve")
        return url_for(endpoint, q=patient.health_id if patient else None, **extra)

    def _suggestions(products: List[PharmacyProduct], medicine_name: str) -> List[PharmacyProduct]:
        """Catalogue products that look like the prescribed medicine (best matches first)."""
        wanted = medicine_name.lower()
        words = [w for w in re.split(r"[^a-z0-9]+", wanted) if len(w) >= 3]
        scored = []
        for product in products:
            haystack = f"{product.name} {product.generic_name or ''} {product.strength or ''}".lower()
            score = 0
            if product.name.lower() in wanted or wanted in haystack:
                score += 10
            score += sum(3 for w in words if w in haystack)
            if score:
                scored.append((score, product.stock_quantity > 0, product.name.lower(), product))
        scored.sort(key=lambda row: (-row[0], not row[1], row[2]))
        return [row[3] for row in scored[:6]]

    def _serve_context(db, serve_endpoint: str) -> dict:
        """Everything the "Serve a patient" workspace (_pharmacy_serve.html) needs.

        Query: q (patient NID / Unique ID), find (catalogue search for extra items).
        Keys: pharmacy, serve_endpoint ('pharmacy_counter' | 'pharmacy_home'), serve_origin
        ('counter' | 'home', posted back by every form so redirects return to the same page),
        query, find, patient (Patient | None), not_found (bool),
        prescriptions (list[ViewData] from _pharmacy_prescriptions: record, items, verified,
            integrity_label, doctor, dispensed_count, pending_count, all_dispensed),
        suggestions (dict prescription_item.id -> list[PharmacyProduct]) for undispensed items,
        in_cart_rx (set of prescription item ids already in the cart),
        catalog (list[PharmacyProduct]): active products (for the add-item select),
        find_results (list[PharmacyProduct]), cart (ViewData: lines [key, product, rx, quantity,
            line_total, problems], subtotal, count, has_problems),
        payment_methods (dict), patient_bills (list[PharmacyBill]: this patient's bills here).
        """
        query = core._clean(request.args.get("q"), 50)
        find = core._clean(request.args.get("find"), 80)
        patient = None
        not_found = False
        prescriptions: list = []
        suggestions: Dict[int, List[PharmacyProduct]] = {}
        catalog = (
            db.query(PharmacyProduct)
            .filter(PharmacyProduct.pharmacy_id == g.pharmacy.id, PharmacyProduct.is_active.is_(True))
            .order_by(PharmacyProduct.name.asc())
            .limit(CATALOG_LIMIT)
            .all()
        )
        find_results: List[PharmacyProduct] = []
        cart = ViewData(lines=[], subtotal=0, count=0, has_problems=False)
        recent_bills: List[PharmacyBill] = []
        in_cart_rx = set()
        if query:
            patient = core.lookup_patient_by_health_id(db, query)
            if patient is None:
                not_found = True
            else:
                prescriptions = core._pharmacy_prescriptions(db, patient)
                for group in prescriptions:
                    for item in group["items"]:
                        if not item.is_dispensed:
                            suggestions[item.id] = _suggestions(catalog, item.medicine_name)
                cart = _resolve_cart(db, patient)
                in_cart_rx = {line["rx"].id for line in cart["lines"] if line["rx"] is not None}
                recent_bills = (
                    db.query(PharmacyBill)
                    .options(selectinload(PharmacyBill.items))
                    .filter(PharmacyBill.pharmacy_id == g.pharmacy.id, PharmacyBill.patient_id == patient.id)
                    .order_by(PharmacyBill.created_at.desc(), PharmacyBill.id.desc())
                    .limit(5)
                    .all()
                )
                if find:
                    needle = find.lower()
                    find_results = [
                        p
                        for p in catalog
                        if needle in f"{p.name} {p.generic_name or ''} {p.manufacturer or ''} {p.sku or ''}".lower()
                    ][:20]
        return dict(
            pharmacy=g.pharmacy,
            serve_endpoint=serve_endpoint,
            serve_origin="home" if serve_endpoint == "pharmacy_home" else "counter",
            query=query,
            find=find,
            patient=patient,
            not_found=not_found,
            prescriptions=prescriptions,
            suggestions=suggestions,
            in_cart_rx=in_cart_rx,
            catalog=catalog,
            find_results=find_results,
            cart=cart,
            payment_methods=PAYMENT_METHOD_LABELS,
            patient_bills=recent_bills,
        )

    @app.route("/pharmacy/counter")
    @pharmacy_login_required
    def pharmacy_counter():
        """Serve a patient on a page of its own (pharmacy_counter.html; context: _serve_context())."""
        return render_template("pharmacy_counter.html", **_serve_context(get_db(), "pharmacy_counter"))

    @app.route("/pharmacy/counter/cart/add", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_cart_add():
        """Add to the patient's cart. Form: patient_id, product_id, quantity, prescription_item_id
        (optional: allocates the product to that prescribed medicine), find (optional)."""
        db = get_db()
        patient = _patient_from_form(db)
        if patient is None:
            flash("Look up the patient first.", "warning")
            return redirect(_counter_url(None))
        target = _counter_url(patient, find=core._clean(request.form.get("find"), 80) or None)
        product_id = core._parse_int(request.form.get("product_id"))
        product = db.get(PharmacyProduct, product_id) if product_id is not None else None
        quantity = core._parse_int(request.form.get("quantity"))
        if product is None or product.pharmacy_id != g.pharmacy.id or not product.is_active:
            flash("Choose a product from your catalogue.", "danger")
            return redirect(target)
        if quantity is None or not (1 <= quantity <= MAX_QUANTITY):
            flash("Quantity must be at least 1.", "danger")
            return redirect(target)
        rx_id = core._parse_int(request.form.get("prescription_item_id"))
        rx = None
        if rx_id is not None:
            rx = db.get(PrescriptionItem, rx_id)
            if rx is None or rx.patient_id != patient.id:
                flash("That prescribed medicine does not belong to this patient.", "danger")
                return redirect(target)
            if rx.is_dispensed:
                flash(f"{rx.medicine_name} was already dispensed.", "info")
                return redirect(target)
            verification = core.verify_record(db, rx.record_id)
            if not verification.get("valid"):
                flash(
                    f"Prescription #{rx.record_id} is TAMPERED - its medicines cannot be dispensed. "
                    "Contact the prescribing doctor.",
                    "danger",
                )
                return redirect(target)
        lines = _cart_lines(patient.id)
        in_cart = sum(int(line.get("q") or 0) for line in lines if line.get("p") == product.id)
        if in_cart + quantity > product.stock_quantity:
            flash(
                f"Only {product.stock_quantity} {product.unit}(s) of {product.display_name} in stock "
                f"({in_cart} already in the cart).",
                "danger",
            )
            return redirect(target)
        for line in lines:
            if line.get("rx") and rx is not None and line.get("rx") == rx.id:
                if line.get("p") != product.id:
                    lines.remove(line)  # re-allocating a prescribed medicine to another product
                    break
            if line.get("p") == product.id and line.get("rx") == (rx.id if rx else None):
                line["q"] = int(line.get("q") or 0) + quantity
                _save_cart(patient.id, lines)
                flash(f"{product.display_name}: quantity now {line['q']}.", "success")
                return redirect(target)
        if len(lines) >= MAX_CART_LINES:
            flash(f"A bill can hold at most {MAX_CART_LINES} lines.", "warning")
            return redirect(target)
        lines.append({"k": secrets.token_hex(4), "p": product.id, "q": quantity, "rx": rx.id if rx else None})
        _save_cart(patient.id, lines)
        suffix = f" for {rx.medicine_name}" if rx else ""
        flash(f"Added {quantity} x {product.display_name}{suffix} ({format_taka(product.unit_price_paisa * quantity)}).", "success")
        return redirect(target)

    @app.route("/pharmacy/counter/cart/update", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_cart_update():
        """Change a cart line. Form: patient_id, key, quantity (0 removes the line)."""
        db = get_db()
        patient = _patient_from_form(db)
        if patient is None:
            return redirect(_counter_url(None))
        key = core._clean(request.form.get("key"), 20)
        quantity = core._parse_int(request.form.get("quantity"))
        lines = _cart_lines(patient.id)
        line = next((line for line in lines if line.get("k") == key), None)
        if line is None:
            flash("That cart line no longer exists.", "info")
        elif quantity is None or quantity > MAX_QUANTITY:
            flash("Quantity must be a whole number.", "danger")
        elif quantity == 0:
            lines.remove(line)
            _save_cart(patient.id, lines)
            flash("Item removed from the cart.", "info")
        else:
            line["q"] = quantity
            _save_cart(patient.id, lines)
        return redirect(_counter_url(patient))

    @app.route("/pharmacy/counter/cart/clear", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_cart_clear():
        db = get_db()
        patient = _patient_from_form(db)
        if patient is not None:
            _save_cart(patient.id, [])
            flash("Cart cleared.", "info")
        return redirect(_counter_url(patient))

    @app.route("/pharmacy/counter/checkout", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_checkout():
        """Create the bill. Form: patient_id, discount (Taka, optional), payment_status
        ('paid' | 'unpaid'), payment_method (required when paid), note.

        In ONE transaction: re-checks stock (conditional decrements), re-verifies every linked
        prescription against the blockchain, marks those medicines dispensed (conditional, so two
        counters can never dispense the same medicine twice), writes PharmacyBill + items + stock
        movements. Success: cart cleared, 302 to the bill (which the patient now sees in the app).
        """
        db = get_db()
        patient = _patient_from_form(db)
        if patient is None:
            flash("Look up the patient first.", "warning")
            return redirect(_counter_url(None))
        target = _counter_url(patient)
        cart = _resolve_cart(db, patient)
        if not cart["lines"]:
            flash("The cart is empty.", "warning")
            return redirect(target)
        if cart["has_problems"]:
            flash("Fix the highlighted cart lines before completing the sale.", "danger")
            return redirect(target)
        discount_raw = core._form_value("discount")
        discount = parse_money(discount_raw) if discount_raw else 0
        if discount is None or discount > cart["subtotal"]:
            flash("Discount must be an amount in Taka no larger than the subtotal.", "danger")
            return redirect(target)
        status = core._form_value("payment_status") or "unpaid"
        method = core._form_value("payment_method") or None
        if status not in BILL_STATUSES:
            flash("Choose whether the bill was paid.", "danger")
            return redirect(target)
        if status == "paid" and method not in PAYMENT_METHODS:
            flash("Choose how the patient paid.", "danger")
            return redirect(target)
        if status == "unpaid":
            method = None
        for line in cart["lines"]:
            if line["rx"] is not None and not core.verify_record(db, line["rx"].record_id).get("valid"):
                flash(
                    f"Prescription #{line['rx'].record_id} no longer verifies (TAMPERED). "
                    f"Remove {line['rx'].medicine_name} from the cart and contact the doctor.",
                    "danger",
                )
                return redirect(target)

        now = utcnow()
        bill = PharmacyBill(
            pharmacy_id=g.pharmacy.id,
            patient_id=patient.id,
            pharmacist_id=g.staff.id,
            subtotal_paisa=cart["subtotal"],
            discount_paisa=discount,
            total_paisa=cart["subtotal"] - discount,
            status=status,
            payment_method=method,
            note=core._clean(request.form.get("note"), 250) or None,
            created_at=now,
            paid_at=now if status == "paid" else None,
        )
        db.add(bill)
        db.flush()
        bill.bill_number = f"PH{g.pharmacy.id}-{now:%Y%m%d}-{bill.id:05d}"
        for line in cart["lines"]:
            product: PharmacyProduct = line["product"]
            quantity = line["quantity"]
            taken = (
                db.query(PharmacyProduct)
                .filter(PharmacyProduct.id == product.id, PharmacyProduct.stock_quantity >= quantity)
                .update(
                    {PharmacyProduct.stock_quantity: PharmacyProduct.stock_quantity - quantity, PharmacyProduct.updated_at: now},
                    synchronize_session=False,
                )
            )
            if not taken:
                db.rollback()
                flash(f"{product.display_name} sold out a moment ago - check the cart.", "danger")
                return redirect(target)
            if line["rx"] is not None:
                dispensed = (
                    db.query(PrescriptionItem)
                    .filter(PrescriptionItem.id == line["rx"].id, PrescriptionItem.is_dispensed.is_(False))
                    .update(
                        {"is_dispensed": True, "dispensed_by_id": g.staff.id, "dispensed_at": now},
                        synchronize_session=False,
                    )
                )
                if not dispensed:
                    db.rollback()
                    flash(f"{line['rx'].medicine_name} was dispensed by someone else a moment ago.", "warning")
                    return redirect(target)
            balance = db.query(PharmacyProduct.stock_quantity).filter(PharmacyProduct.id == product.id).scalar()
            db.add(
                PharmacyBillItem(
                    bill_id=bill.id,
                    product_id=product.id,
                    prescription_item_id=line["rx"].id if line["rx"] is not None else None,
                    product_name=product.display_name,
                    category=product.category,
                    unit=product.unit,
                    unit_price_paisa=product.unit_price_paisa,
                    quantity=quantity,
                    line_total_paisa=line["line_total"],
                )
            )
            db.add(
                StockMovement(
                    product_id=product.id,
                    pharmacy_id=g.pharmacy.id,
                    staff_id=g.staff.id,
                    bill_id=bill.id,
                    reason="sale",
                    change=-quantity,
                    balance_after=int(balance or 0),
                    note=f"Bill {bill.bill_number} - {patient.full_name}",
                )
            )
        notifications.bill_created(db, bill, g.pharmacy.name)
        db.commit()
        _save_cart(patient.id, [])
        flash(
            f"Bill {bill.bill_number} created for {patient.full_name}: {format_taka(bill.total_paisa)} "
            f"({'paid' if status == 'paid' else 'unpaid'}). It now appears in the patient's NHRS app.",
            "success",
        )
        return redirect(url_for("pharmacy_bill", bill_id=bill.id))

    # ------------------------------------------------------------------ bills

    @app.route("/pharmacy/bills")
    @pharmacy_login_required
    def pharmacy_bills():
        """Sales history (pharmacy_bills.html). Query: status ('paid' | 'unpaid'), q (bill number,
        patient name or health ID), days (7 | 30 | 90). Context: bills (list[PharmacyBill]),
        status, q, days, totals (ViewData: count, total_paisa, paid_paisa, unpaid_paisa)."""
        db = get_db()
        status = core._clean(request.args.get("status"), 10)
        q = core._clean(request.args.get("q"), 60)
        days = core._parse_int(request.args.get("days"))
        query = (
            db.query(PharmacyBill)
            .join(PharmacyBill.patient)
            .options(joinedload(PharmacyBill.patient), selectinload(PharmacyBill.items), joinedload(PharmacyBill.pharmacist))
            .filter(PharmacyBill.pharmacy_id == g.pharmacy.id)
        )
        if status in BILL_STATUSES:
            query = query.filter(PharmacyBill.status == status)
        if q:
            pattern = f"%{core._like_pattern(q)}%"
            query = query.filter(
                or_(
                    PharmacyBill.bill_number.ilike(pattern, escape="\\"),
                    Patient.full_name.ilike(pattern, escape="\\"),
                    Patient.national_id.ilike(pattern, escape="\\"),
                    Patient.unique_id.ilike(pattern, escape="\\"),
                )
            )
        if days in (7, 30, 90):
            query = query.filter(PharmacyBill.created_at >= utcnow() - timedelta(days=days))
        bills = query.order_by(PharmacyBill.created_at.desc(), PharmacyBill.id.desc()).limit(BILL_LIST_LIMIT).all()
        totals = ViewData(
            count=len(bills),
            total_paisa=sum(b.total_paisa for b in bills),
            paid_paisa=sum(b.total_paisa for b in bills if b.status == "paid"),
            unpaid_paisa=sum(b.total_paisa for b in bills if b.status == "unpaid"),
        )
        return render_template(
            "pharmacy_bills.html",
            pharmacy=g.pharmacy,
            bills=bills,
            status=status if status in BILL_STATUSES else "",
            q=q,
            days=days if days in (7, 30, 90) else None,
            totals=totals,
        )

    @app.route("/pharmacy/bills/<int:bill_id>")
    @pharmacy_login_required
    def pharmacy_bill(bill_id):
        """Printable receipt (pharmacy_bill.html). Context: bill (PharmacyBill with items, patient,
        pharmacist, pharmacy), payment_methods (dict)."""
        bill = _owned_bill(bill_id)
        return render_template("pharmacy_bill.html", pharmacy=g.pharmacy, bill=bill, payment_methods=PAYMENT_METHOD_LABELS)

    @app.route("/pharmacy/bills/<int:bill_id>/status", methods=["POST"])
    @pharmacy_login_required
    def pharmacy_bill_status(bill_id):
        """Mark a bill paid (Form: status=paid, payment_method) or unpaid (status=unpaid)."""
        db = get_db()
        bill = _owned_bill(bill_id)
        target = _back("pharmacy_bill", bill_id=bill.id)
        status = core._form_value("status")
        method = core._form_value("payment_method") or None
        if status not in BILL_STATUSES:
            flash("Unknown bill status.", "danger")
            return redirect(target)
        if status == "paid":
            if method not in PAYMENT_METHODS:
                flash("Choose how the patient paid.", "danger")
                return redirect(target)
            was_paid = bill.status == "paid"
            bill.status, bill.payment_method, bill.paid_at = "paid", method, utcnow()
            if not was_paid:
                notifications.bill_paid(db, bill)
            flash(f"Bill {bill.bill_number} marked as paid ({PAYMENT_METHOD_LABELS[method]}).", "success")
        else:
            bill.status, bill.payment_method, bill.paid_at = "unpaid", None, None
            flash(f"Bill {bill.bill_number} marked as unpaid.", "info")
        db.commit()
        return redirect(target)

    # ------------------------------------------------------------------ template helpers

    @app.context_processor
    def _pharmacy_globals() -> dict:
        return {"parse_money": parse_money, "taka_string": taka_string}

    register_compliance_routes(app, core, pharmacy_login_required)
