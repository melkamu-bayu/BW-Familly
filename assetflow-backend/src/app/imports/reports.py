"""Downloadable error reports (formula-injection safe)."""
from __future__ import annotations

from app.models.imports import ImportBatch
from app.services.export_service import to_csv_bytes, to_xlsx_bytes

HEADERS = ["Row", "Column", "Severity", "Message"]


def _rows(batch: ImportBatch) -> list[list]:
    rows = [[i.get("row") or "file", i.get("column") or "", i.get("severity"), i.get("message")] for i in (batch.issues or [])]
    for rec in (batch.result or {}).get("records", []):
        if rec.get("outcome") == "failed" and rec.get("message") and "error report" not in rec["message"]:
            rows.append([", ".join(str(r) for r in rec["rows"]), "", "error", f"{rec['label']}: {rec['message']}"])
    return rows


def error_report(batch: ImportBatch, fmt: str) -> bytes:
    rows = _rows(batch)
    if fmt == "csv":
        return to_csv_bytes(HEADERS, rows)
    return to_xlsx_bytes(HEADERS, rows, sheet_title="Errors")
