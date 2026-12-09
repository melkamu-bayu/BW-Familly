"""Safe reading of uploaded .xlsx / .csv files.

Content is checked, not the extension: an .xlsx must be a real Office Open XML
zip (and not a zip bomb), a .csv must be UTF-8 text without NUL bytes. Rows are
streamed (openpyxl read_only / csv reader) and capped at IMPORT_MAX_ROWS.
"""
from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import date, datetime

from openpyxl import load_workbook

from app.imports.specs import Spec

MAX_UNCOMPRESSED_BYTES = 60 * 1024 * 1024


class FileRejected(Exception):
    """The file as a whole cannot be read; nothing in it is imported."""


@dataclass
class ParsedFile:
    file_format: str
    headers: list[str]
    column_map: dict[int, str]          # column index -> spec column key
    rows: list[tuple[int, dict]]        # (spreadsheet row number, {key: raw value})
    warnings: list[str]


def detect_format(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if "xl/workbook.xml" not in names:
                    raise FileRejected("The file is a zip archive but not an Excel workbook (.xlsx).")
                if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED_BYTES:
                    raise FileRejected("The workbook expands to more than 60 MB; split it into smaller files.")
        except zipfile.BadZipFile:
            raise FileRejected("The Excel file is damaged and cannot be opened.") from None
        return "xlsx"
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise FileRejected("Old Excel 97-2003 (.xls) files are not supported. Save the file as .xlsx and upload again.")
    if name.endswith((".xlsx", ".xlsm")):
        raise FileRejected("The file has an .xlsx name but is not an Excel workbook.")
    if b"\x00" in data[:65536]:
        raise FileRejected("The file is not a text CSV file (binary content found).")
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise FileRejected("The CSV file must be saved with UTF-8 encoding (in Excel: Save As > CSV UTF-8).") from None
    return "csv"


def _norm_header(h: object) -> str:
    return " ".join(str(h or "").replace("*", " ").split()).strip().lower()


def _cell(v: object) -> object:
    if isinstance(v, str):
        v = v.strip()
        return v if v != "" else None
    if isinstance(v, datetime):
        return v.date() if (v.hour, v.minute, v.second) == (0, 0, 0) else v
    return v


def parse(filename: str, data: bytes, spec: Spec, max_rows: int) -> ParsedFile:
    fmt = detect_format(filename, data)
    warnings: list[str] = []
    if fmt == "xlsx":
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 - any parser error means an unreadable workbook
            raise FileRejected("The Excel file could not be read. Re-save it in Excel as .xlsx and try again.") from None
        sheet = None
        if "Data" in wb.sheetnames:
            sheet = wb["Data"]
        else:
            for ws in wb.worksheets:
                first = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
                if any(_norm_header(h) == _norm_header(spec.columns[0].header) for h in first):
                    sheet = ws
                    break
        if sheet is None:
            raise FileRejected(f"No sheet named 'Data' (or with the {spec.title} template headers) was found.")
        it = sheet.iter_rows(values_only=True)
        start_row = 1
    else:
        text = data.decode("utf-8-sig")
        sample = text[:4096]
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        it = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        start_row = 1

    try:
        header_row = next(it)
    except StopIteration:
        raise FileRejected("The file is empty.") from None
    headers = [str(h).strip() if h is not None else "" for h in header_row]
    by_header = {_norm_header(c.header): c.key for c in spec.columns}
    column_map: dict[int, str] = {}
    seen: set[str] = set()
    for idx, h in enumerate(headers):
        key = by_header.get(_norm_header(h))
        if key is None:
            if h:
                warnings.append(f"Column '{h}' is not part of the {spec.title} template and was ignored.")
            continue
        if key in seen:
            raise FileRejected(f"Column '{h}' appears more than once.")
        seen.add(key)
        column_map[idx] = key
    missing = [c.header for c in spec.columns if c.required and c.key not in seen]
    if missing:
        raise FileRejected("Required column(s) missing: " + ", ".join(missing) + ". Download the template to see the expected headers.")

    rows: list[tuple[int, dict]] = []
    for offset, raw in enumerate(it, start=start_row + 1):
        values = {key: _cell(raw[idx]) if idx < len(raw) else None for idx, key in column_map.items()}
        if all(v is None for v in values.values()):
            continue
        if len(rows) >= max_rows:
            raise FileRejected(f"The file has more than {max_rows} data rows; split it into smaller files.")
        rows.append((offset, values))
    if not rows:
        raise FileRejected("The file has headers but no data rows.")
    return ParsedFile(fmt, headers, column_map, rows, warnings)


def parse_date(v: object) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < v < 80000:   # Excel serial date stored as a number
        from openpyxl.utils.datetime import from_excel
        return from_excel(v).date()
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError("Invalid date (use YYYY-MM-DD)")
