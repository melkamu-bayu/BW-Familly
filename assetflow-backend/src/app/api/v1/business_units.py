"""Lookup of every revenue/expense-bearing business unit (for pickers)."""
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.business import BusinessCategory, BusinessUnit
from app.models.identity import User

router = APIRouter(prefix="/business-units", tags=["business units"])


class BusinessUnitOut(BaseModel):
    id: uuid.UUID
    name: str
    unit_type: str
    status: str | None
    category_code: str
    category_name: str


@router.get("", response_model=list[BusinessUnitOut])
def list_business_units(
    unit_type: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    stmt = (
        select(BusinessUnit, BusinessCategory)
        .join(BusinessCategory, BusinessCategory.id == BusinessUnit.category_id)
        .where(BusinessUnit.deleted_at.is_(None))
    )
    if unit_type:
        stmt = stmt.where(BusinessUnit.unit_type == unit_type)
    rows = db.execute(stmt.order_by(BusinessCategory.name, BusinessUnit.name)).all()
    return [
        BusinessUnitOut(
            id=u.id, name=u.name, unit_type=u.unit_type, status=u.status,
            category_code=c.code, category_name=c.name,
        )
        for u, c in rows
    ]
