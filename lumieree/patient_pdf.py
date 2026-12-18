"""Readable PDF of everything held about one patient (used for data-access requests)."""

from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import CONDITION_FIELDS
from .utils import now_sgt

_LABELS = {"High Cholesterol": "High cholesterol"}


def _text(value) -> str:
    """Escape for a Paragraph and keep typed line breaks."""
    return escape(str(value or "")).replace("\n", "<br/>")


def build_patient_pdf(patient: dict, visits: list[dict], clinic_name: str, fonts: tuple[str, str]) -> io.BytesIO:
    regular, bold = fonts
    base = ParagraphStyle("base", fontName=regular, fontSize=10, leading=14, wordWrap="CJK")
    small = ParagraphStyle("small", parent=base, fontSize=9, textColor=colors.grey)
    label = ParagraphStyle("label", parent=base, fontName=bold)
    h1 = ParagraphStyle("h1", parent=base, fontName=bold, fontSize=18, leading=22, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base, fontName=bold, fontSize=13, leading=16, spaceBefore=12, spaceAfter=4)
    h3 = ParagraphStyle("h3", parent=base, fontName=bold, fontSize=11, leading=14, spaceBefore=10, spaceAfter=2)

    def rows_table(rows: list[tuple[str, str]]) -> Table:
        table = Table(
            [[Paragraph(_text(k), label), Paragraph(_text(v) or "-", base)] for k, v in rows],
            colWidths=[45 * mm, 125 * mm],
        )
        table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        return table

    story = [
        Paragraph("Patient Record", h1),
        Paragraph(f"{_text(clinic_name)} · exported {now_sgt():%d-%m-%Y %H:%M} SGT", small),
        Paragraph("Personal details", h2),
        rows_table(
            [
                ("Name", patient["name"]),
                ("NRIC / ID", patient["nric"]),
                ("Date of birth", patient["dob"]),
                ("Gender", patient["gender"]),
                ("Contact", patient["contact"]),
                ("E-mail", patient["email"]),
                ("Address", patient["address"]),
            ]
        ),
        Paragraph("Medical history", h2),
        rows_table(
            [(_LABELS.get(f, f.replace("_", " ").capitalize()), patient.get(f, "")) for f in CONDITION_FIELDS]
            + [
                ("Taking western medicine", patient["taking_western_medicine"]),
                ("Duration", patient["western_medicine_duration"]),
                ("Other conditions", patient["other_conditions"]),
                ("Drug allergies", patient["drug_allergies"]),
            ]
        ),
        Paragraph(f"Visits ({len(visits)})", h2),
    ]
    if not visits:
        story.append(Paragraph("No visits recorded.", base))

    for visit in visits:
        meds = [
            f"• {_text(m.get('name'))} - {_text(m.get('quantity'))} {_text(m.get('dosage'))}"
            for m in visit["prescribed_meds"]
        ]
        services = [f"• {_text(s.get('name'))} - ${float(s.get('amount') or 0):.2f}" for s in visit["services"]]
        fee = float(visit.get("consultation_fee") or 0)
        if fee:
            services.append(f"• Consultation fee - ${fee:.2f}")
        draft = " (draft)" if visit["status"] == "draft" else ""
        story.append(
            KeepTogether(
                [
                    Paragraph(f"{_text(visit['date'])}{draft}", h3),
                    rows_table(
                        [
                            ("Condition", visit["condition"]),
                            ("Medications", "\n".join(meds)),
                            ("Services", "\n".join(services)),
                            ("Notes", visit["notes"]),
                            ("Discharge advice", visit["discharge_advice"]),
                        ]
                    ),
                ]
            )
        )
        story.append(Spacer(1, 4))

    buffer = io.BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title="Patient Record",
    ).build(story)
    buffer.seek(0)
    return buffer
