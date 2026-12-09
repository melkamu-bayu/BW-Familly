"""Excel and CSV templates, generated from the specs and the live reference data."""
from __future__ import annotations

import csv
import io

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.export_service import safe_cell
from app.imports.specs import COMMON_NOTES, MODES, STATIC_LISTS, Spec
from app.models.business import BusinessUnit
from app.models.financial import Account
from app.models.shop import Product

DATA_ROWS = 5000
NAVY = "0B2545"
REQ_FILL = PatternFill("solid", fgColor="0B6BDC")
OPT_FILL = PatternFill("solid", fgColor="5B7083")
WHITE_BOLD = Font(bold=True, color="FFFFFF")


def header_text(col) -> str:
    return f"{col.header} *" if col.required else col.header


def reference_lists(db: Session) -> dict[str, list[str]]:
    lists = dict(STATIC_LISTS)
    lists["business_units"] = sorted(u.name for u in db.execute(select(BusinessUnit).where(BusinessUnit.deleted_at.is_(None))).scalars())
    lists["accounts"] = sorted(a.name for a in db.execute(select(Account).where(Account.status == "active")).scalars())
    lists["skus"] = sorted(p.sku for p in db.execute(select(Product).where(Product.deleted_at.is_(None), Product.sku.is_not(None))).scalars())
    return lists


def _example(col, value, lists):
    if value == "(a business unit)":
        return lists["business_units"][0] if lists["business_units"] else "Truck 1"
    if value == "(an account)":
        return lists["accounts"][0] if lists["accounts"] else "Main Bank Account"
    return value


def xlsx_template(spec: Spec, db: Session) -> bytes:
    lists = reference_lists(db)
    wb = Workbook()

    ins = wb.active
    ins.title = "Instructions"
    ins.column_dimensions["A"].width = 28
    ins.column_dimensions["B"].width = 12
    ins.column_dimensions["C"].width = 100
    ins["A1"] = f"BW Familly Asset Manager - {spec.title} import template"
    ins["A1"].font = Font(bold=True, size=14, color=NAVY)
    ins["A2"] = spec.description
    ins["A2"].alignment = Alignment(wrap_text=True)
    ins.merge_cells("A2:C2")
    ins.row_dimensions[2].height = 45
    r = 4
    steps = [
        "1. Enter your records on the 'Data' sheet, one per row, starting on row 2. Do not rename or reorder the headers.",
        "2. Columns marked * are required. Use the dropdowns where offered; the 'Lists' sheet shows the allowed values.",
        "3. See the 'Examples' sheet for filled-in examples (they are NOT imported).",
        "4. Upload the file in Admin > Import Center. Nothing is saved until you review the preview and confirm.",
    ]
    for line in steps + [f"- {n}" for n in COMMON_NOTES + spec.notes]:
        ins.cell(row=r, column=1, value=line).alignment = Alignment(wrap_text=True)
        ins.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        ins.row_dimensions[r].height = 30
        r += 1
    r += 1
    ins.cell(row=r, column=1, value="Import modes").font = Font(bold=True, color=NAVY)
    r += 1
    for m in spec.modes:
        ins.cell(row=r, column=1, value=MODES[m]).alignment = Alignment(wrap_text=True)
        ins.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        r += 1
    r += 1
    for i, h in enumerate(("Column", "Required", "Description"), start=1):
        c = ins.cell(row=r, column=i, value=h)
        c.font, c.fill = WHITE_BOLD, PatternFill("solid", fgColor=NAVY)
    for col in spec.columns:
        r += 1
        ins.cell(row=r, column=1, value=col.header)
        ins.cell(row=r, column=2, value="Yes" if col.required else "No")
        allowed = f" Allowed: {', '.join(STATIC_LISTS[col.choices_from])}." if col.choices_from in STATIC_LISTS else ""
        ins.cell(row=r, column=3, value=col.help + allowed).alignment = Alignment(wrap_text=True)

    data = wb.create_sheet("Data")
    ex = wb.create_sheet("Examples")
    lst = wb.create_sheet("Lists")
    for ws in (data, ex):
        for i, col in enumerate(spec.columns, start=1):
            c = ws.cell(row=1, column=i, value=header_text(col))
            c.font, c.fill = WHITE_BOLD, REQ_FILL if col.required else OPT_FILL
            c.alignment = Alignment(vertical="center")
            ws.column_dimensions[get_column_letter(i)].width = max(col.width, len(col.header) + 4)
        ws.freeze_panes = "A2"
    for i, col in enumerate(spec.columns, start=1):
        data.cell(row=1, column=i).comment = Comment(col.help + (" (required)" if col.required else " (optional)"), "BW Familly")
        for rr, val in ((2, col.example), (3, col.example2)):
            v = _example(col, val, lists)
            if v not in (None, ""):
                ex.cell(row=rr, column=i, value=safe_cell(v))

    # Lists sheet (dropdown sources)
    names = list(STATIC_LISTS) + ["business_units", "accounts", "skus"]
    ranges = {}
    for ci, name in enumerate(names, start=1):
        lst.cell(row=1, column=ci, value=name).font = Font(bold=True)
        values = lists.get(name, [])
        for ri, v in enumerate(values, start=2):
            lst.cell(row=ri, column=ci, value=safe_cell(v))
        letter = get_column_letter(ci)
        lst.column_dimensions[letter].width = 24
        if values:
            ranges[name] = f"Lists!${letter}$2:${letter}${len(values) + 1}"

    for i, col in enumerate(spec.columns, start=1):
        letter = get_column_letter(i)
        area = f"{letter}2:{letter}{DATA_ROWS + 1}"
        src = col.choices_from or ("skus" if col.key == "sku" and spec.key in ("sale", "purchase") else None)
        if src and src in ranges:
            dv = DataValidation(type="list", formula1=f"={ranges[src]}", allow_blank=not col.required,
                                showErrorMessage=src in STATIC_LISTS, errorTitle="Invalid value",
                                error="Choose a value from the list (see the Lists sheet).")
            dv.add(area)
            data.add_data_validation(dv)
        if col.kind == "date":
            for rr in range(2, 502):
                data.cell(row=rr, column=i).number_format = "yyyy-mm-dd"
            for rr in (2, 3):
                ex.cell(row=rr, column=i).number_format = "yyyy-mm-dd"
        elif col.kind == "money":
            dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                                showErrorMessage=True, error="Enter a number of 0 or more (ETB).")
            dv.add(area)
            data.add_data_validation(dv)
            for rr in range(2, 502):
                data.cell(row=rr, column=i).number_format = "#,##0.00"
        elif col.kind == "quantity":
            dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                                showErrorMessage=True, error="Enter a quantity of 0 or more.")
            dv.add(area)
            data.add_data_validation(dv)
        elif col.kind == "text" and col.key in ("reference", "invoice_number", "sku"):
            for rr in range(2, 502):
                data.cell(row=rr, column=i).number_format = "@"   # keep leading zeros
    wb.active = 1
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def csv_template(spec: Spec) -> bytes:
    buf = io.StringIO()
    csv.writer(buf).writerow([header_text(c) for c in spec.columns])
    return ("﻿" + buf.getvalue()).encode("utf-8")
