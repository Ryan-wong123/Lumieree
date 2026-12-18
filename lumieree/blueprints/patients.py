"""Patients and their visit records."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal
from itertools import zip_longest

from flask import Blueprint, current_app, flash, redirect, render_template, request, send_file, url_for
from sqlalchemy import func, or_

from .. import audit
from ..auth import current_uid
from ..extensions import db
from ..models import CONDITION_FIELDS, Appointment, Medicine, Patient, QueueItem, Visit
from ..patient_pdf import build_patient_pdf
from ..translations import SERVICE_CATALOG
from ..utils import ValidationError, clean, parse_date, to_decimal, to_int, today
from .receipts import _cjk_fonts

bp = Blueprint("patients", __name__)


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def _patient_from_form(form) -> dict:
    name = clean(form.get("name"), 255)
    if not name:
        raise ValidationError("Patient name is required.")
    dob_raw = clean(form.get("dob"), 40)
    dob = parse_date(dob_raw)
    if dob_raw and dob is None:
        raise ValidationError("Invalid date of birth.")
    western = clean(form.get("taking_western_medicine"), 8)
    conditions = {}
    for field in CONDITION_FIELDS:
        value = clean(form.get(field), 8)
        conditions[field] = value if value in ("Yes", "No") else ""
    return {
        "name": name,
        "nric": clean(form.get("nric"), 32) or None,
        "dob": dob,
        "gender": clean(form.get("gender"), 20) or None,
        "contact": clean(form.get("contact"), 64) or None,
        "email": clean(form.get("email"), 255) or None,
        "address": clean(form.get("address"), 500) or None,
        "conditions": conditions,
        "taking_western_medicine": western if western in ("Yes", "No") else None,
        "western_medicine_duration": clean(form.get("western_medicine_duration"), 255) or None,
        "other_conditions": clean(form.get("other_conditions"), 5000) or None,
        "drug_allergies": clean(form.get("drug_allergies"), 5000) or None,
    }


@bp.get("/patients")
def list_patients():
    q = clean(request.args.get("q"), 100)
    visit_counts = (
        db.select(Visit.patient_id, func.count(Visit.id).label("n"))
        .where(Visit.owner_id == current_uid())
        .group_by(Visit.patient_id)
        .subquery()
    )
    stmt = (
        db.select(Patient, func.coalesce(visit_counts.c.n, 0))
        .outerjoin(visit_counts, visit_counts.c.patient_id == Patient.id)
        .where(Patient.owner_id == current_uid())
        .order_by(Patient.name)
    )
    if q:
        pattern = _like(q)
        stmt = stmt.where(
            or_(
                Patient.name.ilike(pattern, escape="\\"),
                Patient.contact.ilike(pattern, escape="\\"),
                Patient.nric.ilike(pattern, escape="\\"),
            )
        )
    patients = []
    for patient, count in db.session.execute(stmt):
        data = patient.to_dict()
        data["visit_count"] = count
        patients.append(data)
    return render_template("patients.html", patients=patients)


@bp.route("/patients/add", methods=["GET", "POST"])
def add_patient():
    if request.method == "POST":
        try:
            data = _patient_from_form(request.form)
        except ValidationError as exc:
            flash(f"❌ {exc}")
            return render_template("add_patient.html"), 400
        patient = Patient(owner_id=current_uid(), **data)
        db.session.add(patient)
        db.session.commit()
        audit.record("patient.create", target_type="patient", target_id=patient.id)
        flash("Patient added!")
        return redirect(url_for("patients.list_patients"))
    return render_template("add_patient.html")


@bp.route("/patients/edit/<int:patient_id>", methods=["GET", "POST"])
def edit_patient(patient_id: int):
    patient = Patient.get_owned(current_uid(), patient_id)
    if patient is None:
        flash("❌ Patient not found.")
        return redirect(url_for("patients.list_patients"))

    if request.method == "POST":
        try:
            for key, value in _patient_from_form(request.form).items():
                setattr(patient, key, value)
        except ValidationError as exc:
            db.session.rollback()
            flash(f"❌ {exc}")
            return render_template("edit_patient.html", patient=patient.to_dict()), 400
        db.session.commit()
        audit.record("patient.update", target_type="patient", target_id=patient.id)
        flash("Patient updated successfully!")
        return redirect(url_for("patients.list_patients"))

    return render_template("edit_patient.html", patient=patient.to_dict())


def _delete_appointments_for(patient: Patient) -> int:
    """Erase the patient's appointment entries too. Appointments are free text and not linked to patients, so they are
    matched by name (case-insensitive) and, when both sides have a contact number, by that number."""
    conditions = [
        Appointment.owner_id == current_uid(),
        func.lower(func.trim(Appointment.patient_name)) == (patient.name or "").strip().lower(),
    ]
    contact = (patient.contact or "").strip()
    if contact:
        conditions.append(or_(Appointment.contact.is_(None), Appointment.contact == "", Appointment.contact == contact))
    return db.session.execute(db.delete(Appointment).where(*conditions)).rowcount or 0


@bp.post("/patients/delete/<int:patient_id>")
def delete_patient(patient_id: int):
    patient = Patient.get_owned(current_uid(), patient_id)
    if patient is None:
        flash("❌ Patient not found.")
    else:
        patient_id = patient.id
        removed = _delete_appointments_for(patient)
        db.session.delete(patient)  # visits cascade; queue rows keep history with patient_id NULL
        db.session.commit()
        audit.record(
            "patient.delete",
            target_type="patient",
            target_id=patient_id,
            detail=f"erased with visits and {removed} appointment entries",
        )
        flash(f"✅ Patient, their visit records and {removed} appointment entries deleted.")
    return redirect(url_for("patients.list_patients"))


@bp.get("/patients/<int:patient_id>/export.pdf")
def export_patient(patient_id: int):
    """Everything held about one patient (data-access request): their record and all visits, as a readable PDF."""
    patient = Patient.get_owned(current_uid(), patient_id)
    if patient is None:
        flash("❌ Patient not found.")
        return redirect(url_for("patients.list_patients"))
    visits = db.session.execute(
        db.select(Visit)
        .where(Visit.owner_id == current_uid(), Visit.patient_id == patient.id)
        .order_by(Visit.date, Visit.id)
    ).scalars()
    pdf = build_patient_pdf(
        patient.to_dict(), [v.to_dict() for v in visits], current_app.config["CLINIC_NAME"], _cjk_fonts()
    )
    audit.record("patient.export", target_type="patient", target_id=patient.id)
    safe_name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", patient.name or "").strip() or "patient"
    return send_file(pdf, as_attachment=True, download_name=f"{safe_name}.pdf", mimetype="application/pdf")


# ---------------------------------------------------------------------- visits
def _parse_meds(form, owned_medicine_ids: set[int]) -> list[dict]:
    meds = []
    rows = zip_longest(
        form.getlist("med_id"),
        form.getlist("med_name"),
        form.getlist("med_quantity"),
        form.getlist("med_dosage"),
        fillvalue="",
    )
    for med_id, name, qty, dosage in rows:
        name = clean(name, 255)
        if not name:
            continue
        med_id = clean(med_id, 20)
        meds.append(
            {
                "medicine_id": med_id if med_id.isdigit() and int(med_id) in owned_medicine_ids else "",
                "name": name,
                "quantity": to_int(qty, 1, minimum=1),
                "dosage": clean(dosage, 40),
            }
        )
    return meds


def _parse_services(form) -> list[dict]:
    services = []
    for name, amount in zip(form.getlist("service_name"), form.getlist("service_amount"), strict=False):
        name = clean(name, 255)
        if name:
            services.append({"name": name, "amount": float(to_decimal(amount, Decimal("0")))})
    for name, amount in zip(form.getlist("other_name"), form.getlist("other_amount"), strict=False):
        name = clean(name, 255)
        if name:
            services.append({"name": name, "amount": float(to_decimal(amount, Decimal("0"))), "other": True})
    return services


def _sync_waiting_queue(owner: int, visit: Visit, meds: list[dict]) -> None:
    """Mirror an edited visit's medicines into its front-desk queue entry, unless already completed."""
    queue_items = list(
        db.session.execute(
            db.select(QueueItem).where(QueueItem.owner_id == owner, QueueItem.visit_id == visit.id)
        ).scalars()
    )
    if any(q.status == "completed" for q in queue_items):
        return
    if not queue_items:
        if meds:
            db.session.add(QueueItem(owner_id=owner, patient_id=visit.patient_id, visit_id=visit.id, items=meds))
        return
    for q in queue_items:
        q.items = meds  # kept even when empty: the front-desk entry is also used for the receipt


@bp.post("/patients/<int:patient_id>/visits/<int:visit_id>/delete")
def delete_visit(patient_id: int, visit_id: int):
    visit = Visit.get_owned(current_uid(), visit_id)
    if visit is None or visit.patient_id != patient_id:
        flash("❌ Visit not found.")
    else:
        queue_items = db.session.execute(
            db.select(QueueItem).where(QueueItem.owner_id == current_uid(), QueueItem.visit_id == visit.id)
        ).scalars()
        for q in queue_items:
            if q.status == "waiting":
                db.session.delete(q)
            else:  # completed entries keep their data, including the visit's charges for the receipt
                q.visit_snapshot = {
                    "services": visit.services or [],
                    "consultation_fee": float(visit.consultation_fee or 0),
                }
        db.session.delete(visit)
        db.session.commit()
        audit.record("visit.delete", target_type="patient", target_id=patient_id)
        flash("Visit deleted.")
    return redirect(url_for("patients.patient_visits", patient_id=patient_id))


@bp.route("/patients/<int:patient_id>/visits", methods=["GET", "POST"])
def patient_visits(patient_id: int):
    owner = current_uid()
    patient = Patient.get_owned(owner, patient_id)
    if patient is None:
        flash("❌ Patient not found.")
        return redirect(url_for("patients.list_patients"))

    if request.method == "POST":
        action = request.form.get("action")
        owned_ids = set(db.session.execute(db.select(Medicine.id).where(Medicine.owner_id == owner)).scalars())
        meds = _parse_meds(request.form, owned_ids)
        services = _parse_services(request.form)
        fee = max(to_decimal(request.form.get("consultation_fee"), Decimal("0")), Decimal("0"))

        edit_id = to_int(request.form.get("visit_id"), 0, minimum=0)
        if edit_id:
            # Editing a confirmed past visit in place (scoped to this owner and patient).
            visit = Visit.get_owned(owner, edit_id)
            if visit is None or visit.patient_id != patient.id or visit.status != "confirmed":
                flash("❌ Visit not found.")
                return redirect(url_for("patients.patient_visits", patient_id=patient.id))
            visit.date = parse_date(request.form.get("date")) or visit.date
            visit.condition = clean(request.form.get("condition"), 5000) or None
            visit.notes = clean(request.form.get("notes"), 5000) or None
            visit.discharge_advice = clean(request.form.get("discharge_advice"), 5000) or None
            visit.prescribed_meds = meds
            visit.services = services
            visit.consultation_fee = fee
            _sync_waiting_queue(owner, visit, meds)
            db.session.commit()
            audit.record("visit.update", target_type="patient", target_id=patient.id)
            flash("Visit updated.")
            return redirect(url_for("patients.patient_visits", patient_id=patient.id))

        status = "draft" if action == "save_draft" else "confirmed"

        # Only one draft per patient: replace any earlier one.
        db.session.execute(
            db.delete(Visit).where(Visit.owner_id == owner, Visit.patient_id == patient.id, Visit.status == "draft")
        )
        visit = Visit(
            owner_id=owner,
            patient_id=patient.id,
            date=parse_date(request.form.get("date")) or today(),
            condition=clean(request.form.get("condition"), 5000) or None,
            notes=clean(request.form.get("notes"), 5000) or None,
            discharge_advice=clean(request.form.get("discharge_advice"), 5000) or None,
            status=status,
            prescribed_meds=meds,
            services=services,
            consultation_fee=fee,
        )
        db.session.add(visit)
        db.session.flush()

        if status == "confirmed":
            patient.last_visit_at = datetime.now(UTC)
            if meds:
                db.session.add(QueueItem(owner_id=owner, patient_id=patient.id, visit_id=visit.id, items=meds))
        db.session.commit()
        audit.record("visit.create", target_type="patient", target_id=patient.id, detail=status)
        flash("Visit saved as draft." if status == "draft" else "Visit confirmed and sent to front desk.")
        return redirect(url_for("patients.patient_visits", patient_id=patient.id))

    audit.record("patient.view", target_type="patient", target_id=patient.id)
    visits = db.session.execute(
        db.select(Visit)
        .where(Visit.owner_id == owner, Visit.patient_id == patient.id, Visit.status == "confirmed")
        .order_by(Visit.date, Visit.id)
    ).scalars()
    draft = db.session.execute(
        db.select(Visit)
        .where(Visit.owner_id == owner, Visit.patient_id == patient.id, Visit.status == "draft")
        .order_by(Visit.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    editing_id = 0
    form_visit = draft.to_dict() if draft else None
    wanted = to_int(request.args.get("edit"), 0, minimum=0)
    if wanted:
        target = Visit.get_owned(owner, wanted)
        if target and target.patient_id == patient.id and target.status == "confirmed":
            editing_id = target.id
            form_visit = target.to_dict()

    medicine_names, price_map = [], {}
    for m in db.session.execute(Medicine.owned_by(owner)).scalars():
        if m.name:
            medicine_names.append(m.name)
            price_map[m.name] = float(m.price or 0)

    return render_template(
        "patient_visits.html",
        patient=patient.to_dict(),
        visits=[v.to_dict() for v in visits],
        draft=form_visit,
        editing_id=editing_id,
        medicine_names=medicine_names,
        medicine_price_map=price_map,
        service_catalog=SERVICE_CATALOG,
    )
