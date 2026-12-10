"""Business Ventures: configurable business types, ventures, asset assignment
and supporting documents.

Read access: permission ventures:read (manager, accountant). Changes:
ventures:manage, which only super_admin holds. Every change writes an audit
record in the same transaction.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.business import BusinessCategory, BusinessUnit, Project, Property, Vehicle
from app.models.financial import ExpenseTransaction, ProjectTransaction, RevenueTransaction
from app.models.identity import User
from app.models.ventures import BusinessType, BusinessVenture, VentureAssetAssignment, VentureDocument
from app.services.audit_service import log_action

router = APIRouter(prefix="/ventures", tags=["business ventures"])
READ = require_permission("ventures", "read")
MANAGE = require_permission("ventures", "manage")

VENTURE_STATUSES = ("planning", "active", "suspended", "closed")
ASSET_UNIT_TYPES = ("vehicle", "property")   # assets that can belong to a venture
MAX_DOC_BYTES = 10 * 1024 * 1024
DOC_TYPES = {
    "application/pdf": b"%PDF", "image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8\xff",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": b"PK\x03\x04",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": b"PK\x03\x04",
}
EXT_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _s(v):
    """JSON-safe value for audit records."""
    if v is None or isinstance(v, (str, int, bool)):
        return v
    if isinstance(v, (Decimal, float)):
        return str(v)
    if isinstance(v, (date, datetime, uuid.UUID)):
        return str(v)
    return str(v)


# ---------------------------------------------------------------- types

class TypeIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(None, max_length=2000)
    sort_order: int = Field(100, ge=0, le=10000)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Name is too short")
        return v


class TypePatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = Field(None, max_length=2000)
    sort_order: int | None = Field(None, ge=0, le=10000)
    active: bool | None = None

    @field_validator("name")
    @classmethod
    def _strip(cls, v):
        return " ".join(v.split()) if v else v


def _type_out(t: BusinessType, counts: dict) -> dict:
    return {"id": str(t.id), "name": t.name, "description": t.description, "active": t.active, "sort_order": t.sort_order,
            "venture_count": counts.get(t.id, 0), "created_at": t.created_at, "updated_at": t.updated_at}


def _type_counts(db: Session) -> dict:
    return dict(db.execute(select(BusinessVenture.business_type_id, func.count()).group_by(BusinessVenture.business_type_id)).all())


@router.get("/types")
def list_types(include_inactive: bool = True, db: Session = Depends(get_db), user: User = Depends(READ)):
    stmt = select(BusinessType).order_by(BusinessType.sort_order, BusinessType.name)
    if not include_inactive:
        stmt = stmt.where(BusinessType.active.is_(True))
    counts = _type_counts(db)
    return [_type_out(t, counts) for t in db.execute(stmt).scalars()]


def _name_taken(db: Session, name: str, exclude: uuid.UUID | None = None) -> bool:
    stmt = select(BusinessType.id).where(func.lower(BusinessType.name) == name.lower())
    if exclude:
        stmt = stmt.where(BusinessType.id != exclude)
    return db.execute(stmt).first() is not None


@router.post("/types", status_code=201)
def create_type(body: TypeIn, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    if _name_taken(db, body.name):
        raise HTTPException(409, f"A business type named '{body.name}' already exists")
    t = BusinessType(name=body.name, description=body.description, sort_order=body.sort_order, created_by=user.id)
    db.add(t)
    db.flush()
    log_action(db, user_id=user.id, entity_type="business_type", entity_id=t.id, action="create", entity_name=t.name,
               new_value={"name": t.name, "description": t.description, "sort_order": t.sort_order})
    db.commit()
    return _type_out(t, {})


@router.patch("/types/{type_id}")
def update_type(type_id: uuid.UUID, body: TypePatch, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    t = db.get(BusinessType, type_id)
    if t is None:
        raise HTTPException(404, "Business type not found")
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] and _name_taken(db, changes["name"], exclude=t.id):
        raise HTTPException(409, f"A business type named '{changes['name']}' already exists")
    previous = {k: _s(getattr(t, k)) for k in changes}
    changed = {k: v for k, v in changes.items() if v is not None and getattr(t, k) != v}
    if not changed:
        return _type_out(t, _type_counts(db))
    for k, v in changed.items():
        setattr(t, k, v)
    t.updated_at = _now()
    action = "update"
    if set(changed) == {"active"}:
        action = "activate" if changed["active"] else "deactivate"
    log_action(db, user_id=user.id, entity_type="business_type", entity_id=t.id, action=action, entity_name=t.name,
               previous_value={k: previous[k] for k in changed}, new_value={k: _s(v) for k, v in changed.items()})
    db.commit()
    return _type_out(t, _type_counts(db))


# ---------------------------------------------------------------- ventures

class VentureIn(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    business_type_id: uuid.UUID
    description: str | None = Field(None, max_length=5000)
    location: str | None = Field(None, max_length=200)
    responsible_person: str | None = Field(None, max_length=150)
    start_date: date | None = None
    initial_capital: Decimal | None = Field(None, ge=0, max_digits=16, decimal_places=2)
    current_valuation: Decimal | None = Field(None, ge=0, max_digits=16, decimal_places=2)
    status: str = Field("active", pattern="^(planning|active|suspended|closed)$")
    notes: str | None = Field(None, max_length=5000)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        return " ".join(v.split())


class VenturePatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=150)
    business_type_id: uuid.UUID | None = None
    description: str | None = Field(None, max_length=5000)
    location: str | None = Field(None, max_length=200)
    responsible_person: str | None = Field(None, max_length=150)
    start_date: date | None = None
    initial_capital: Decimal | None = Field(None, ge=0, max_digits=16, decimal_places=2)
    current_valuation: Decimal | None = Field(None, ge=0, max_digits=16, decimal_places=2)
    status: str | None = Field(None, pattern="^(planning|active|suspended|closed)$")
    notes: str | None = Field(None, max_length=5000)

    @field_validator("name")
    @classmethod
    def _strip(cls, v):
        return " ".join(v.split()) if v else v


FIELDS = ("name", "business_type_id", "description", "location", "responsible_person", "start_date",
          "initial_capital", "current_valuation", "status", "notes")


def _get_venture(db: Session, venture_id: uuid.UUID) -> BusinessVenture:
    v = db.get(BusinessVenture, venture_id)
    if v is None:
        raise HTTPException(404, "Business not found")
    return v


def _active_type(db: Session, type_id: uuid.UUID, allow_inactive_id: uuid.UUID | None = None) -> BusinessType:
    t = db.get(BusinessType, type_id)
    if t is None:
        raise HTTPException(422, "Unknown business type")
    if not t.active and t.id != allow_inactive_id:
        raise HTTPException(422, f"Business type '{t.name}' is inactive")
    return t


def _venture_name_taken(db: Session, name: str, exclude: uuid.UUID | None = None) -> bool:
    stmt = select(BusinessVenture.id).where(func.lower(BusinessVenture.name) == name.lower())
    if exclude:
        stmt = stmt.where(BusinessVenture.id != exclude)
    return db.execute(stmt).first() is not None


def _venture_summary(db: Session, v: BusinessVenture, types: dict, asset_counts: dict) -> dict:
    return {
        "id": str(v.id), "name": v.name, "business_type_id": str(v.business_type_id),
        "business_type": types.get(v.business_type_id), "status": v.status, "location": v.location,
        "responsible_person": v.responsible_person, "start_date": v.start_date,
        "initial_capital": float(v.initial_capital) if v.initial_capital is not None else None,
        "current_valuation": float(v.current_valuation) if v.current_valuation is not None else None,
        "asset_count": asset_counts.get(v.id, 0), "business_unit_id": str(v.business_unit_id),
        "project_id": str(v.project_id) if v.project_id else None, "updated_at": v.updated_at,
    }


@router.get("")
def list_ventures(search: str | None = Query(None, max_length=100), type_id: uuid.UUID | None = None,
                  status: str | None = Query(None, pattern="^(planning|active|suspended|closed)$"),
                  db: Session = Depends(get_db), user: User = Depends(READ)):
    stmt = select(BusinessVenture)
    if search:
        like = f"%{search.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(BusinessVenture.name).like(like), func.lower(func.coalesce(BusinessVenture.location, "")).like(like),
                              func.lower(func.coalesce(BusinessVenture.responsible_person, "")).like(like),
                              func.lower(func.coalesce(BusinessVenture.description, "")).like(like)))
    if type_id:
        stmt = stmt.where(BusinessVenture.business_type_id == type_id)
    if status:
        stmt = stmt.where(BusinessVenture.status == status)
    rows = db.execute(stmt.order_by(BusinessVenture.name)).scalars().all()
    types = dict(db.execute(select(BusinessType.id, BusinessType.name)).all())
    counts = dict(db.execute(select(VentureAssetAssignment.venture_id, func.count()).where(VentureAssetAssignment.unassigned_at.is_(None))
                             .group_by(VentureAssetAssignment.venture_id)).all())
    return [_venture_summary(db, v, types, counts) for v in rows]


@router.post("", status_code=201)
def create_venture(body: VentureIn, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    t = _active_type(db, body.business_type_id)
    if _venture_name_taken(db, body.name):
        raise HTTPException(409, f"A business named '{body.name}' already exists")
    cat = db.execute(select(BusinessCategory).where(BusinessCategory.code == "PROJECT")).scalar_one_or_none()
    if cat is None:
        raise HTTPException(500, "Business Ventures category is missing")
    unit = BusinessUnit(category_id=cat.id, unit_type="venture", name=body.name, status=body.status)
    db.add(unit)
    db.flush()
    data = body.model_dump()
    v = BusinessVenture(business_unit_id=unit.id, created_by=user.id, **data)
    db.add(v)
    db.flush()
    log_action(db, user_id=user.id, entity_type="business_venture", entity_id=v.id, action="create", entity_name=v.name,
               new_value={**{k: _s(data[k]) for k in FIELDS}, "business_type": t.name})
    db.commit()
    return venture_detail(v.id, db, user)


def _asset_rows(db: Session, unit_ids: list[uuid.UUID]) -> dict:
    if not unit_ids:
        return {}
    rows = db.execute(
        select(BusinessUnit, BusinessCategory, Vehicle, Property)
        .join(BusinessCategory, BusinessCategory.id == BusinessUnit.category_id)
        .outerjoin(Vehicle, Vehicle.business_unit_id == BusinessUnit.id)
        .outerjoin(Property, Property.business_unit_id == BusinessUnit.id)
        .where(BusinessUnit.id.in_(unit_ids))
    ).all()
    out = {}
    for unit, cat, veh, prop in rows:
        out[unit.id] = {
            "asset_id": str(unit.id), "name": unit.name, "category_code": cat.code, "category": cat.name, "unit_type": unit.unit_type,
            "type": (veh.vehicle_type if veh else prop.property_type if prop else None),
            "identifier": (veh.plate_number if veh else prop.address if prop else None),
            "status": (veh.status if veh else prop.status if prop else unit.status),
            "current_value": float(veh.current_value) if veh and veh.current_value is not None else None,
            "deleted": unit.deleted_at is not None,
        }
    return out


@router.get("/assets/available")
def available_assets(search: str | None = Query(None, max_length=100), category: str | None = Query(None, max_length=30),
                     db: Session = Depends(get_db), user: User = Depends(READ)):
    """Existing assets (vehicles, machines, equipment ... and buildings) with their current business, if any."""
    stmt = (select(BusinessUnit.id).join(BusinessCategory, BusinessCategory.id == BusinessUnit.category_id)
            .where(BusinessUnit.unit_type.in_(ASSET_UNIT_TYPES), BusinessUnit.deleted_at.is_(None)))
    if search:
        stmt = stmt.where(func.lower(BusinessUnit.name).like(f"%{search.strip().lower()}%"))
    if category:
        stmt = stmt.where(BusinessCategory.code == category)
    ids = [i for (i,) in db.execute(stmt).all()]
    assets = _asset_rows(db, ids)
    open_ = db.execute(select(VentureAssetAssignment, BusinessVenture.name).join(BusinessVenture, BusinessVenture.id == VentureAssetAssignment.venture_id)
                       .where(VentureAssetAssignment.unassigned_at.is_(None), VentureAssetAssignment.asset_unit_id.in_(ids or [uuid.UUID(int=0)]))).all()
    current = {a.asset_unit_id: {"venture_id": str(a.venture_id), "venture_name": n} for a, n in open_}
    items = []
    for uid, a in assets.items():
        items.append({**a, "current_venture": current.get(uid)})
    items.sort(key=lambda a: (a["category"], a["name"]))
    categories = [{"code": c.code, "name": c.name} for c in db.execute(
        select(BusinessCategory).where(BusinessCategory.code.in_(["VEHICLES", "MACHINES", "EQUIPMENT", "ELECTRONICS", "FURNITURE", "OTHER_ASSETS", "RENTAL_HOUSES"]))
        .order_by(BusinessCategory.name)).scalars()]
    return {"items": items, "categories": categories}


@router.get("/{venture_id}")
def venture_detail(venture_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(READ)):
    v = _get_venture(db, venture_id)
    t = db.get(BusinessType, v.business_type_id)
    assignments = db.execute(select(VentureAssetAssignment).where(VentureAssetAssignment.venture_id == v.id)
                             .order_by(VentureAssetAssignment.assigned_at.desc())).scalars().all()
    assets = _asset_rows(db, list({a.asset_unit_id for a in assignments}))
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(
        {x for a in assignments for x in (a.assigned_by, a.unassigned_by) if x} | ({v.created_by} if v.created_by else set())))).all())
    open_assets, history = [], []
    for a in assignments:
        row = {**assets.get(a.asset_unit_id, {"asset_id": str(a.asset_unit_id), "name": "(unknown asset)"}),
               "assignment_id": str(a.id), "assigned_at": a.assigned_at, "assigned_by": names.get(a.assigned_by),
               "unassigned_at": a.unassigned_at, "unassigned_by": names.get(a.unassigned_by), "end_reason": a.end_reason, "note": a.note}
        (open_assets if a.unassigned_at is None else history).append(row)
    revenue = db.execute(select(func.coalesce(func.sum(RevenueTransaction.amount), 0)).where(
        RevenueTransaction.business_unit_id == v.business_unit_id, RevenueTransaction.deleted_at.is_(None))).scalar_one()
    expenses = db.execute(select(func.coalesce(func.sum(ExpenseTransaction.amount), 0)).where(
        ExpenseTransaction.business_unit_id == v.business_unit_id, ExpenseTransaction.deleted_at.is_(None))).scalar_one()
    project = db.get(Project, v.project_id) if v.project_id else None
    # The gold-mining project ledger is retired (no screens, no endpoints). Any
    # entries it holds stay in the database and are shown here, read-only.
    legacy = db.execute(select(ProjectTransaction).where(ProjectTransaction.project_id == v.project_id)
                        .order_by(ProjectTransaction.txn_date.desc())).scalars().all() if v.project_id else []
    docs = db.execute(select(VentureDocument.id, VentureDocument.filename, VentureDocument.content_type, VentureDocument.size_bytes,
                             VentureDocument.uploaded_at, VentureDocument.uploaded_by)
                      .where(VentureDocument.venture_id == v.id, VentureDocument.deleted_at.is_(None))
                      .order_by(VentureDocument.uploaded_at.desc())).all()
    uploader = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({d.uploaded_by for d in docs if d.uploaded_by}))).all()) if docs else {}
    return {
        **_venture_summary(db, v, {t.id: t.name} if t else {}, {v.id: len(open_assets)}),
        "business_type_active": bool(t and t.active), "description": v.description, "notes": v.notes,
        "created_at": v.created_at, "created_by": names.get(v.created_by),
        "assets": open_assets, "asset_history": history,
        "finance": {"revenue": float(revenue), "expenses": float(expenses), "net": float(revenue) - float(expenses),
                    "basis": "All recorded revenue and expense transactions of this business"},
        "project": {"id": str(project.id), "status": project.status, "initial_investment": float(project.initial_investment),
                    "additional_investment": float(project.additional_investment)} if project else None,
        "legacy_ledger": {
            "entries": [{"id": str(t.id), "txn_type": t.txn_type, "category": t.category, "amount": float(t.amount),
                         "txn_date": t.txn_date} for t in legacy],
            "totals": {k: float(sum(t.amount for t in legacy if t.txn_type == k)) for k in ("investment", "expense", "revenue")},
            "note": "Historical entries of the retired gold-mining project ledger (read-only). Expenses and revenue "
                    "booked to an account are also in Revenue & Expenses.",
        } if legacy else None,
        "documents": [{"id": str(d.id), "filename": d.filename, "content_type": d.content_type, "size_bytes": d.size_bytes,
                       "uploaded_at": d.uploaded_at, "uploaded_by": uploader.get(d.uploaded_by)} for d in docs],
    }


@router.patch("/{venture_id}")
def update_venture(venture_id: uuid.UUID, body: VenturePatch, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    v = _get_venture(db, venture_id)
    changes = body.model_dump(exclude_unset=True)
    for required in ("name", "business_type_id", "status"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, f"{required} cannot be empty")
    if changes.get("name") and _venture_name_taken(db, changes["name"], exclude=v.id):
        raise HTTPException(409, f"A business named '{changes['name']}' already exists")
    if "business_type_id" in changes:
        _active_type(db, changes["business_type_id"], allow_inactive_id=v.business_type_id)
    changed = {k: val for k, val in changes.items() if getattr(v, k) != val and not (
        isinstance(getattr(v, k), Decimal) and val is not None and Decimal(getattr(v, k)) == Decimal(val))}
    if not changed:
        return venture_detail(v.id, db, user)
    previous = {k: _s(getattr(v, k)) for k in changed}
    for k, val in changed.items():
        setattr(v, k, val)
    v.updated_at = _now()
    unit = db.get(BusinessUnit, v.business_unit_id)
    if "name" in changed and unit.unit_type in ("venture", "project"):
        unit.name = v.name   # keep the label used in Revenue & Expenses and reports in step
    if "status" in changed and unit.unit_type == "venture":
        unit.status = v.status
    action = "update"
    if set(changed) == {"status"}:
        action = {"active": "activate", "closed": "close", "suspended": "suspend"}.get(changed["status"], "update")
    elif "business_type_id" in changed:
        action = "type_change"
    new = {k: _s(val) for k, val in changed.items()}
    if "business_type_id" in changed:
        previous["business_type"] = db.get(BusinessType, uuid.UUID(previous["business_type_id"])).name
        new["business_type"] = db.get(BusinessType, changed["business_type_id"]).name
    log_action(db, user_id=user.id, entity_type="business_venture", entity_id=v.id, action=action, entity_name=v.name,
               previous_value=previous, new_value=new)
    db.commit()
    return venture_detail(v.id, db, user)


# ---------------------------------------------------------------- assets

class AssignIn(BaseModel):
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    note: str | None = Field(None, max_length=300)
    transfer: bool = False   # allow moving assets that currently belong to another business


@router.post("/{venture_id}/assets")
def assign_assets(venture_id: uuid.UUID, body: AssignIn, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    v = _get_venture(db, venture_id)
    if v.status == "closed":
        raise HTTPException(409, "Assets cannot be assigned to a closed business")
    ids = list(dict.fromkeys(body.asset_ids))
    units = {u.id: u for u in db.execute(select(BusinessUnit).where(BusinessUnit.id.in_(ids)).with_for_update()).scalars()}
    for aid in ids:
        u = units.get(aid)
        if u is None or u.deleted_at is not None or u.unit_type not in ASSET_UNIT_TYPES:
            raise HTTPException(422, f"Asset {aid} is not an existing vehicle, machine, equipment item or building")
    open_ = {a.asset_unit_id: a for a in db.execute(select(VentureAssetAssignment).where(
        VentureAssetAssignment.asset_unit_id.in_(ids), VentureAssetAssignment.unassigned_at.is_(None)).with_for_update()).scalars()}
    conflicts = [units[a].name for a, asg in open_.items() if asg.venture_id != v.id]
    if conflicts and not body.transfer:
        raise HTTPException(409, "Already assigned to another business: " + ", ".join(conflicts) + ". Confirm a transfer to move them.")
    assigned, transferred, unchanged = [], [], []
    now = _now()
    for aid in ids:
        unit = units[aid]
        current = open_.get(aid)
        if current is not None and current.venture_id == v.id:
            unchanged.append(unit.name)
            continue
        if current is not None:
            from_v = db.get(BusinessVenture, current.venture_id)
            current.unassigned_at, current.unassigned_by, current.end_reason = now, user.id, "transferred"
            db.flush()
            log_action(db, user_id=user.id, entity_type="venture_asset", entity_id=unit.id, action="transfer", entity_name=unit.name,
                       previous_value={"business": from_v.name, "business_id": str(from_v.id)},
                       new_value={"business": v.name, "business_id": str(v.id), "note": body.note})
            transferred.append(unit.name)
        else:
            log_action(db, user_id=user.id, entity_type="venture_asset", entity_id=unit.id, action="assign", entity_name=unit.name,
                       new_value={"business": v.name, "business_id": str(v.id), "note": body.note})
            assigned.append(unit.name)
        db.add(VentureAssetAssignment(venture_id=v.id, asset_unit_id=aid, assigned_by=user.id, note=body.note))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An asset was assigned by someone else at the same time; reload and try again") from None
    return {"assigned": assigned, "transferred": transferred, "already_assigned": unchanged}


@router.delete("/{venture_id}/assets/{asset_id}")
def remove_asset(venture_id: uuid.UUID, asset_id: uuid.UUID, note: str | None = Query(None, max_length=300),
                 db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    v = _get_venture(db, venture_id)
    a = db.execute(select(VentureAssetAssignment).where(VentureAssetAssignment.venture_id == v.id, VentureAssetAssignment.asset_unit_id == asset_id,
                                                       VentureAssetAssignment.unassigned_at.is_(None)).with_for_update()).scalar_one_or_none()
    if a is None:
        raise HTTPException(404, "This asset is not assigned to this business")
    a.unassigned_at, a.unassigned_by, a.end_reason = _now(), user.id, "removed"
    if note:
        a.note = (f"{a.note} | " if a.note else "") + f"Removed: {note}"
        a.note = a.note[:300]
    unit = db.get(BusinessUnit, asset_id)
    log_action(db, user_id=user.id, entity_type="venture_asset", entity_id=asset_id, action="unassign", entity_name=unit.name if unit else None,
               previous_value={"business": v.name, "business_id": str(v.id)}, new_value={"business": None, "note": note})
    db.commit()
    return {"removed": unit.name if unit else str(asset_id), "asset_kept": True}


# ---------------------------------------------------------------- documents

def _safe_name(name: str) -> str:
    base = (name or "document").replace("\\", "/").rsplit("/", 1)[-1]
    return re.sub(r"[^\w.\- ()]", "_", base)[:200] or "document"


@router.post("/{venture_id}/documents", status_code=201)
async def upload_document(venture_id: uuid.UUID, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    v = _get_venture(db, venture_id)
    name = _safe_name(file.filename)
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    ctype = EXT_TYPES.get(ext)
    if ctype is None:
        raise HTTPException(422, "Allowed document types: PDF, PNG, JPG, DOCX, XLSX")
    data = await file.read(MAX_DOC_BYTES + 1)
    if len(data) > MAX_DOC_BYTES:
        raise HTTPException(413, "Documents can be at most 10 MB")
    if not data:
        raise HTTPException(422, "The file is empty")
    if not data.startswith(DOC_TYPES[ctype]):
        raise HTTPException(422, "The file content does not match its extension")
    doc = VentureDocument(venture_id=v.id, filename=name, content_type=ctype, size_bytes=len(data),
                          sha256=hashlib.sha256(data).hexdigest(), content=data, uploaded_by=user.id)
    db.add(doc)
    db.flush()
    log_action(db, user_id=user.id, entity_type="business_venture", entity_id=v.id, action="document_add", entity_name=v.name,
               new_value={"document_id": str(doc.id), "filename": name, "size_bytes": len(data)})
    db.commit()
    return {"id": str(doc.id), "filename": name, "content_type": ctype, "size_bytes": len(data)}


@router.get("/{venture_id}/documents/{doc_id}")
def download_document(venture_id: uuid.UUID, doc_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(READ)):
    doc = db.get(VentureDocument, doc_id)
    if doc is None or doc.venture_id != venture_id or doc.deleted_at is not None:
        raise HTTPException(404, "Document not found")
    return Response(doc.content, media_type=doc.content_type,
                    headers={"Content-Disposition": f'attachment; filename="{doc.filename}"', "X-Content-Type-Options": "nosniff"})


@router.delete("/{venture_id}/documents/{doc_id}")
def remove_document(venture_id: uuid.UUID, doc_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    v = _get_venture(db, venture_id)
    doc = db.get(VentureDocument, doc_id)
    if doc is None or doc.venture_id != v.id or doc.deleted_at is not None:
        raise HTTPException(404, "Document not found")
    doc.deleted_at, doc.deleted_by = _now(), user.id
    log_action(db, user_id=user.id, entity_type="business_venture", entity_id=v.id, action="document_remove", entity_name=v.name,
               previous_value={"document_id": str(doc.id), "filename": doc.filename})
    db.commit()
    return {"removed": doc.filename}
