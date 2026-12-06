import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models.identity import User
from app.models.financial import Account, AccountTransfer
from app.schemas.financial import AccountCreate, AccountOut, AccountTransferCreate, AccountTransferOut, AccountUpdate
from app.services.audit_service import log_action
from app.services.financial_calculator import recompute_account_balance

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountOut])
def list_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("accounts", "read")),
):
    return db.execute(select(Account).order_by(Account.name)).scalars().all()


@router.post("", response_model=AccountOut, status_code=201)
def create_account(
    payload: AccountCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("accounts", "create")),
):
    account = Account(
        name=payload.name.strip(),
        account_type=payload.account_type,
        account_number=payload.account_number,
        opening_balance=payload.opening_balance,
        current_balance=payload.opening_balance,
        currency=payload.currency,
        status="active",
    )
    db.add(account)
    db.flush()
    log_action(db, user_id=current_user.id, entity_type="account", entity_id=account.id, action="create",
               new_value={"name": account.name, "opening_balance": str(payload.opening_balance)})
    db.commit()
    db.refresh(account)
    return account


@router.patch("/{account_id}", response_model=AccountOut)
def update_account(
    account_id: uuid.UUID,
    payload: AccountUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("accounts", "update")),
):
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    changes = payload.model_dump(exclude_unset=True)
    previous = {k: str(getattr(account, k)) for k in changes}
    for key, value in changes.items():
        setattr(account, key, value.strip() if isinstance(value, str) and key == "name" else value)
    if "opening_balance" in changes:
        recompute_account_balance(db, account.id)
    log_action(db, user_id=current_user.id, entity_type="account", entity_id=account.id, action="update",
               previous_value=previous, new_value={k: str(v) for k, v in changes.items()})
    db.commit()
    db.refresh(account)
    return account


@router.get("/transfers/history", response_model=list[AccountTransferOut])
def list_transfers(
    account_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("accounts", "read")),
):
    stmt = select(AccountTransfer)
    if account_id:
        stmt = stmt.where(or_(AccountTransfer.from_account_id == account_id, AccountTransfer.to_account_id == account_id))
    stmt = stmt.order_by(AccountTransfer.transfer_date.desc(), AccountTransfer.created_at.desc())
    return db.execute(stmt.offset((page - 1) * per_page).limit(per_page)).scalars().all()


@router.get("/{account_id}", response_model=AccountOut)
def get_account(
    account_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("accounts", "read")),
):
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.post("/transfer", status_code=201)
def transfer_between_accounts(
    payload: AccountTransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("accounts", "update")),
):
    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(status_code=400, detail="Cannot transfer to the same account")

    existing = db.execute(
        select(AccountTransfer).where(AccountTransfer.id == payload.idempotency_key)
    ).scalar_one_or_none()
    if existing is not None:
        return {"id": str(existing.id), "status": "already_applied"}

    from_account = db.get(Account, payload.from_account_id)
    to_account = db.get(Account, payload.to_account_id)
    if from_account is None or to_account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if (from_account.currency or "ETB") != (to_account.currency or "ETB"):
        raise HTTPException(status_code=400, detail="Cannot transfer between accounts with different currencies")
    if from_account.status != "active" or to_account.status != "active":
        raise HTTPException(status_code=400, detail="Both accounts must be active")

    transfer = AccountTransfer(
        id=payload.idempotency_key,  # client-supplied UUID doubles as PK for natural idempotency
        from_account_id=payload.from_account_id,
        to_account_id=payload.to_account_id,
        amount=payload.amount,
        transfer_date=payload.transfer_date,
        created_by=current_user.id,
    )
    db.add(transfer)
    db.flush()

    log_action(
        db,
        user_id=current_user.id,
        entity_type="account_transfer",
        entity_id=transfer.id,
        action="create",
        new_value={"amount": str(payload.amount), "from": str(payload.from_account_id), "to": str(payload.to_account_id)},
    )

    recompute_account_balance(db, payload.from_account_id)
    recompute_account_balance(db, payload.to_account_id)

    db.commit()
    return {"id": str(transfer.id), "status": "applied"}
