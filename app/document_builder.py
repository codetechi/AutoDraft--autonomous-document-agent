"""
document_builder.py
--------------------
Turns the agent's structured `Section` list into a polished Word document
using python-docx: title page, styled headings, body paragraphs, bullet
lists, tables, and a footer noting this was agent-generated (with
assumptions disclosed for transparency).
"""

from __future__ import annotations

import datetime as _dt
import os
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor, Inches

from .models import Section

ACCENT = RGBColor(0x1F, 0x4E, 0x79)  # deep blue
MUTED = RGBColor(0x59, 0x59, 0x59)


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", title).strip("_").lower()
    return slug[:60] or "document"


def build_document(
    title: str,
    document_type: str,
    user_request: str,
    assumptions: list[str],
    sections: list[Section],
    output_dir: str,
) -> str:
    os.makedirs(output_dir, exist_ok=True)
    doc = Document()

    _set_base_styles(doc)
    _add_title_page(doc, title, document_type, user_request)
    if assumptions:
        _add_assumptions_box(doc, assumptions)

    for section in sections:
        _add_section(doc, section)

    _add_footer(doc)

    timestamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{_slugify(title)}_{timestamp}.docx"
    path = os.path.join(output_dir, filename)
    doc.save(path)
    return path


def _set_base_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)

    heading1 = doc.styles["Heading 1"]
    heading1.font.color.rgb = ACCENT
    heading1.font.size = Pt(16)


def _add_title_page(doc: Document, title: str, document_type: str, user_request: str) -> None:
    heading = doc.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run(title)
    run.font.size = Pt(28)
    run.font.bold = True
    run.font.color.rgb = ACCENT

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_run = subtitle.add_run(document_type.title())
    sub_run.font.size = Pt(14)
    sub_run.font.color.rgb = MUTED
    sub_run.italic = True

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta_run = meta.add_run(f"Generated {_dt.datetime.now().strftime('%B %d, %Y')} by Autonomous Document Agent")
    meta_run.font.size = Pt(9)
    meta_run.font.color.rgb = MUTED

    doc.add_paragraph()
    src = doc.add_paragraph()
    src_run = src.add_run(f"Original request: \u201c{user_request.strip()}\u201d")
    src_run.italic = True
    src_run.font.size = Pt(10)
    src_run.font.color.rgb = MUTED

    doc.add_page_break()


def _add_assumptions_box(doc: Document, assumptions: list[str]) -> None:
    h = doc.add_heading("Agent Assumptions", level=2)
    h.runs[0].font.color.rgb = ACCENT
    p = doc.add_paragraph(
        "To resolve ambiguity or missing information in the original request, "
        "the agent autonomously made the following assumptions:"
    )
    p.runs[0].font.italic = True
    for a in assumptions:
        doc.add_paragraph(a, style="List Bullet")
    doc.add_paragraph()


def _add_section(doc: Document, section: Section) -> None:
    doc.add_heading(section.heading, level=1)

    for para in (section.content or "").split("\n\n"):
        para = para.strip()
        if para:
            doc.add_paragraph(para)

    for bullet in section.bullets or []:
        doc.add_paragraph(str(bullet), style="List Bullet")

    if section.table and section.table.get("headers") and section.table.get("rows"):
        _add_table(doc, section.table)

    doc.add_paragraph()


def _add_table(doc: Document, table_data: dict) -> None:
    headers = table_data["headers"]
    rows = table_data["rows"]
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Light Grid Accent 1"

    hdr_cells = table.rows[0].cells
    for i, h in enumerate(headers):
        hdr_cells[i].text = str(h)
        for p in hdr_cells[i].paragraphs:
            for r in p.runs:
                r.font.bold = True

    for row in rows:
        cells = table.add_row().cells
        for i, val in enumerate(row[: len(headers)]):
            cells[i].text = str(val)


def _add_footer(doc: Document) -> None:
    section = doc.sections[0]
    footer = section.footer
    p = footer.paragraphs[0]
    p.text = "Generated autonomously - review before external distribution."
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in p.runs:
        r.font.size = Pt(8)
        r.font.color.rgb = MUTED
