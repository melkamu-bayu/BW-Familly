"""Small existence checks that turn dangling foreign keys into clean 404s
(instead of a database IntegrityError / ValueError surfacing as a 500)."""
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.business import BusinessUnit
from app.models.financial import Account


def require_account(db: Session, account_id: uuid.UUID) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


def require_business_unit(db: Session, business_unit_id: uuid.UUID) -> BusinessUnit:
    unit = db.get(BusinessUnit, business_unit_id)
    if unit is None or unit.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Business unit not found")
    return unit


def ensure_unique_unit_name(db: Session, name: str, unit_type: str) -> None:
    """Prevents registering the same vehicle/house twice (case-insensitive)."""
    clash = db.execute(
        select(BusinessUnit.id).where(
            func.lower(BusinessUnit.name) == name.strip().lower(),
            BusinessUnit.unit_type == unit_type,
            BusinessUnit.deleted_at.is_(None),
        )
    ).first()
    if clash:
        raise HTTPException(status_code=409, detail=f"A {unit_type} named '{name.strip()}' already exists")
