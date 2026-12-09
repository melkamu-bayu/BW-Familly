"""Bulk Import Center API.

Flow: download template -> upload (validate + preview, nothing written) ->
confirm with a mode (re-validated against the current database, then applied
in one transaction) -> history / error report.
"""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import has_permission, require_permission
from app.imports import execution, parsing, reports, templates, validation
from app.imports.specs import MODES, SPECS, Spec
from app.models.identity import User
from app.models.imports import ImportBatch
from app.services.audit_service import log_action

router = APIRouter(prefix="/imports", tags=["imports"])
log = logging.getLogger("assetflow.imports")
IMPORT = require_permission("imports", "create")
PREVIEW_LIMIT = 500


def _spec(category: str) -> Spec:
    spec = SPECS.get(category)
    if spec is None:
        raise HTTPException(404, "Unknown import type")
    return spec


def _require_category(db: Session, user: User, spec: Spec, update: bool = False) -> None:
    res, act = spec.update_permission if update else spec.permission
    if not has_permission(db, user, res, act):
        raise HTTPException(403, f"You do not have permission to {'update' if update else 'create'} {spec.title.lower()}")


def _jsonable(v):
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == time(0) else v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, time):
        return v.isoformat()
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    return str(v)


def _safe_filename(name: str) -> str:
    base = (name or "upload").replace("\\", "/").rsplit("/", 1)[-1]
    return re.sub(r"[^\w.\- ()]", "_", base)[:200] or "upload"


def _batch_out(b: ImportBatch, detail: bool = False) -> dict:
    out = {
        "id": str(b.id), "category": b.category, "filename": b.filename, "file_format": b.file_format, "status": b.status,
        "mode": b.mode, "total_rows": b.total_rows, "valid_rows": b.valid_rows, "invalid_rows": b.invalid_rows,
        "duplicate_rows": b.duplicate_rows, "created_count": b.created_count, "updated_count": b.updated_count,
        "skipped_count": b.skipped_count, "failed_count": b.failed_count, "uploaded_by": str(b.uploaded_by) if b.uploaded_by else None,
        "created_at": b.created_at, "executed_at": b.executed_at,
        "error_count": sum(1 for i in (b.issues or []) if i.get("severity") == "error"),
    }
    if detail:
        out.update(summary=b.summary, issues=b.issues[:2000], records=(b.records or [])[:PREVIEW_LIMIT],
                   records_truncated=len(b.records or []) > PREVIEW_LIMIT, result=b.result)
    return out


@router.get("/categories")
def categories(db: Session = Depends(get_db), user: User = Depends(IMPORT)):
    out = []
    for spec in SPECS.values():
        out.append({
            "key": spec.key, "title": spec.title, "description": spec.description, "notes": list(spec.notes),
            "group_by": spec.group_by,
            "modes": [{"key": m, "description": MODES[m]} for m in spec.modes],
            "columns": [{"header": c.header, "required": c.required, "help": c.help} for c in spec.columns],
            "allowed": has_permission(db, user, *spec.permission),
            "can_update": bool(spec.update_permission and has_permission(db, user, *spec.update_permission)),
        })
    return {"categories": out, "limits": {"max_file_mb": settings.IMPORT_MAX_FILE_MB, "max_rows": settings.IMPORT_MAX_ROWS, "formats": ["xlsx", "csv"]}}


@router.get("/templates/{category}")
def template(category: str, format: str = Query("xlsx", pattern="^(xlsx|csv)$"), db: Session = Depends(get_db), user: User = Depends(IMPORT)):
    spec = _spec(category)
    _require_category(db, user, spec)
    if format == "csv":
        return Response(templates.csv_template(spec), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="bw-familly-{spec.key}-import-template.csv"'})
    return Response(templates.xlsx_template(spec, db), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="bw-familly-{spec.key}-import-template.xlsx"'})


async def _read_limited(file: UploadFile) -> bytes:
    limit = int(settings.IMPORT_MAX_FILE_MB * 1024 * 1024)
    chunks, size = [], 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, f"The file is larger than {settings.IMPORT_MAX_FILE_MB:g} MB")
        chunks.append(chunk)
    if size == 0:
        raise HTTPException(422, "The file is empty")
    return b"".join(chunks)


@router.post("/{category}/validate", status_code=201)
async def validate_upload(category: str, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(IMPORT)):
    spec = _spec(category)
    _require_category(db, user, spec)
    data = await _read_limited(file)
    digest = hashlib.sha256(data).hexdigest()
    name = _safe_filename(file.filename)
    try:
        parsed = parsing.parse(name, data, spec, settings.IMPORT_MAX_ROWS)
    except parsing.FileRejected as e:
        raise HTTPException(422, str(e)) from None
    raw = [[n, {k: _jsonable(v) for k, v in values.items()}] for n, values in parsed.rows]
    res = validation.validate(spec, db, [(n, v) for n, v in raw])
    for w in parsed.warnings:
        res.issues.insert(0, {"row": None, "column": None, "severity": "warning", "message": w})
        res.summary["warnings"] += 1
    previous = db.execute(select(ImportBatch).where(ImportBatch.file_sha256 == digest, ImportBatch.category == spec.key,
                                                    ImportBatch.status.in_(["completed", "partially_completed"]))
                          .order_by(ImportBatch.created_at.desc())).scalars().first()
    if previous is not None:
        res.summary["same_file_imported_before"] = {"batch_id": str(previous.id), "at": previous.executed_at.isoformat() if previous.executed_at else None}
    s = res.summary
    batch = ImportBatch(category=spec.key, filename=name, file_format=parsed.file_format, file_sha256=digest, file_size=len(data),
                        status="validated", total_rows=s["total_rows"], valid_rows=s["valid_rows"], invalid_rows=s["invalid_rows"],
                        duplicate_rows=s["duplicate_rows"], raw_rows=raw, records=res.records, issues=res.issues, summary=s,
                        uploaded_by=user.id)
    db.add(batch)
    db.commit()
    db.refresh(batch)
    log.info("import validated: batch=%s category=%s rows=%s errors=%s", batch.id, spec.key, s["total_rows"], s["errors"])
    return _batch_out(batch, detail=True)


class ExecuteIn(BaseModel):
    mode: str


@router.post("/batches/{batch_id}/execute")
def execute_batch(batch_id: uuid.UUID, body: ExecuteIn, db: Session = Depends(get_db), user: User = Depends(IMPORT)):
    batch = db.execute(select(ImportBatch).where(ImportBatch.id == batch_id).with_for_update()).scalar_one_or_none()
    if batch is None:
        raise HTTPException(404, "Import batch not found")
    if batch.uploaded_by != user.id and not has_permission(db, user, "users", "manage"):
        raise HTTPException(403, "Only the user who uploaded this file can import it")
    if batch.status != "validated":
        raise HTTPException(409, f"This file has already been processed (status: {batch.status}). Upload it again to re-import.")
    spec = _spec(batch.category)
    if body.mode not in spec.modes:
        raise HTTPException(422, f"Mode '{body.mode}' is not available for {spec.title}")
    _require_category(db, user, spec)
    if body.mode == "update":
        _require_category(db, user, spec, update=True)
    # Re-validate against the database as it is now (it may have changed since the preview).
    raw = [(n, v) for n, v in batch.raw_rows]
    res = validation.validate(spec, db, raw)
    try:
        result = execution.execute(db, spec, batch, res.records, body.mode, user.id)
    except Exception:
        db.rollback()
        log.exception("import failed: batch=%s", batch_id)
        batch = db.get(ImportBatch, batch_id)
        batch.status, batch.mode, batch.executed_by = "failed", body.mode, user.id
        batch.executed_at = datetime.now(timezone.utc)
        batch.result = {"status": "failed", "message": "An unexpected error occurred; nothing was imported."}
        db.commit()
        raise HTTPException(500, "The import failed and was rolled back; nothing was imported.") from None
    batch = db.get(ImportBatch, batch_id)
    batch.records, batch.issues = res.records, ([i for i in batch.issues if i.get("row") is None and i["severity"] == "warning"] + res.issues)
    batch.summary = {**res.summary, **{k: v for k, v in (batch.summary or {}).items() if k == "same_file_imported_before"}}
    batch.total_rows, batch.valid_rows, batch.invalid_rows, batch.duplicate_rows = (res.summary["total_rows"], res.summary["valid_rows"],
                                                                                   res.summary["invalid_rows"], res.summary["duplicate_rows"])
    batch.status, batch.mode, batch.executed_by = result["status"], body.mode, user.id
    batch.executed_at = datetime.now(timezone.utc)
    batch.created_count, batch.updated_count = result["created"], result["updated"]
    batch.skipped_count, batch.failed_count = result["skipped"], result["failed"]
    batch.result = result
    log_action(db, user_id=user.id, entity_type="import_batch", entity_id=batch.id, action="import",
               new_value={"category": spec.key, "mode": body.mode, "status": result["status"], "created": result["created"],
                          "updated": result["updated"], "skipped": result["skipped"], "failed": result["failed"], "file": batch.filename})
    db.commit()
    log.info("import executed: batch=%s status=%s created=%s updated=%s skipped=%s failed=%s",
             batch.id, result["status"], result["created"], result["updated"], result["skipped"], result["failed"])
    return _batch_out(batch, detail=True)


@router.get("/batches")
def list_batches(category: str | None = None, page: int = Query(1, ge=1), per_page: int = Query(25, ge=1, le=100),
                 db: Session = Depends(get_db), user: User = Depends(IMPORT)):
    stmt = select(ImportBatch).order_by(ImportBatch.created_at.desc())
    if category:
        stmt = stmt.where(ImportBatch.category == _spec(category).key)
    allowed = [k for k, s in SPECS.items() if has_permission(db, user, *s.permission)]
    stmt = stmt.where(ImportBatch.category.in_(allowed))
    rows = db.execute(stmt.offset((page - 1) * per_page).limit(per_page)).scalars().all()
    names = {}
    if rows:
        from app.models.identity import User as U
        ids = {b.uploaded_by for b in rows if b.uploaded_by}
        names = {u.id: u.full_name for u in db.execute(select(U).where(U.id.in_(ids))).scalars()}
    return {"items": [{**_batch_out(b), "uploaded_by_name": names.get(b.uploaded_by)} for b in rows]}


def _visible_batch(db: Session, user: User, batch_id: uuid.UUID) -> ImportBatch:
    batch = db.get(ImportBatch, batch_id)
    if batch is None or not has_permission(db, user, *SPECS[batch.category].permission):
        raise HTTPException(404, "Import batch not found")
    return batch


@router.get("/batches/{batch_id}")
def get_batch(batch_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(IMPORT)):
    return _batch_out(_visible_batch(db, user, batch_id), detail=True)


@router.get("/batches/{batch_id}/errors")
def batch_errors(batch_id: uuid.UUID, format: str = Query("xlsx", pattern="^(xlsx|csv)$"), db: Session = Depends(get_db), user: User = Depends(IMPORT)):
    batch = _visible_batch(db, user, batch_id)
    data = reports.error_report(batch, format)
    media = "text/csv; charset=utf-8" if format == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="import-{batch.category}-{str(batch.id)[:8]}-errors.{format}"'})
