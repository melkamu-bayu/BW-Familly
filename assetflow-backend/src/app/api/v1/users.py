"""User, role and audit-log administration (admin web control centre)."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import require_permission
from app.core.security import hash_password, validate_password_strength
from app.models.identity import Permission, RefreshToken, Role, User
from app.models.support import AuditLog
from app.schemas.users import (
    AuditLogOut,
    AuditLogPage,
    PasswordReset,
    RoleOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.audit_service import log_action

router = APIRouter(tags=["administration"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _role_by_name(db: Session, name: str) -> Role:
    role = db.execute(select(Role).where(Role.name == name)).scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=422, detail=f"Unknown role '{name}'")
    return role


def _to_out(db: Session, user: User) -> UserOut:
    role = db.get(Role, user.role_id)
    locked_until = user.locked_until
    if locked_until is not None and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    return UserOut(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        role=role.name if role else "",
        active=bool(user.active),
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        locked=locked_until is not None and locked_until > _now(),
    )


def _active_super_admins(db: Session) -> int:
    return db.execute(
        select(func.count(User.id))
        .join(Role, Role.id == User.role_id)
        .where(Role.name == "super_admin", User.active.is_(True), User.deleted_at.is_(None))
    ).scalar_one()


def _get_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.get("/roles", response_model=list[RoleOut])
def list_roles(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "read")),
):
    roles = db.execute(select(Role).order_by(Role.name)).scalars().all()
    out = []
    for role in roles:
        perms = db.execute(
            select(Permission.resource, Permission.action).where(Permission.role_id == role.id)
        ).all()
        out.append(RoleOut(
            id=role.id, name=role.name, description=role.description,
            permissions=["*"] if role.name == "super_admin" else sorted(f"{r}:{a}" for r, a in perms),
        ))
    return out


@router.get("/users", response_model=list[UserOut])
def list_users(
    search: str | None = Query(None, max_length=100),
    include_inactive: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "read")),
):
    stmt = select(User).where(User.deleted_at.is_(None))
    if not include_inactive:
        stmt = stmt.where(User.active.is_(True))
    if search:
        like = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(User.email).like(like) | func.lower(User.full_name).like(like))
    users = db.execute(stmt.order_by(User.full_name)).scalars().all()
    return [_to_out(db, u) for u in users]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "create")),
):
    email = payload.email.strip().lower()
    if db.execute(select(User.id).where(func.lower(User.email) == email)).first():
        raise HTTPException(status_code=409, detail="A user with this e-mail already exists")
    problem = validate_password_strength(payload.password, settings.MIN_PASSWORD_LENGTH)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    role = _role_by_name(db, payload.role)

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role_id=role.id,
        active=True,
        password_changed_at=_now(),
    )
    db.add(user)
    db.flush()
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="create",
               new_value={"email": email, "role": role.name})
    db.commit()
    db.refresh(user)
    return _to_out(db, user)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "update")),
):
    user = _get_user(db, user_id)
    changes = payload.model_dump(exclude_unset=True)
    previous: dict = {}
    current_role = db.get(Role, user.role_id)

    demoting = "role" in changes and changes["role"] != (current_role.name if current_role else None)
    deactivating = changes.get("active") is False and user.active
    if user.id == current_user.id and (demoting or deactivating):
        raise HTTPException(status_code=400, detail="You cannot change your own role or deactivate yourself")
    if current_role and current_role.name == "super_admin" and (demoting or deactivating):
        if _active_super_admins(db) <= 1:
            raise HTTPException(status_code=400, detail="At least one active super_admin must remain")

    if "role" in changes:
        role = _role_by_name(db, changes["role"])
        previous["role"] = current_role.name if current_role else None
        user.role_id = role.id
    for field in ("full_name", "phone", "active"):
        if field in changes:
            previous[field] = getattr(user, field)
            setattr(user, field, changes[field].strip() if field == "full_name" else changes[field])

    if deactivating or demoting:
        # Revoke sessions so the change takes effect immediately.
        db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False)).update(
            {"revoked": True}
        )
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="update",
               previous_value={k: str(v) for k, v in previous.items()},
               new_value={k: str(v) for k, v in changes.items()})
    db.commit()
    db.refresh(user)
    return _to_out(db, user)


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    user_id: uuid.UUID,
    payload: PasswordReset,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "update")),
):
    """Admin sets a new password for a user; all of that user's sessions are revoked."""
    user = _get_user(db, user_id)
    problem = validate_password_strength(payload.new_password, settings.MIN_PASSWORD_LENGTH)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = _now()
    user.failed_login_attempts = 0
    user.locked_until = None
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False)).update(
        {"revoked": True}
    )
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="password_reset")
    db.commit()


@router.post("/users/{user_id}/unlock", response_model=UserOut)
def unlock_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "update")),
):
    user = _get_user(db, user_id)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="unlock")
    db.commit()
    db.refresh(user)
    return _to_out(db, user)


@router.get("/audit-logs", response_model=AuditLogPage)
def list_audit_logs(
    entity_type: str | None = Query(None, max_length=50),
    entity_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    action: str | None = Query(None, max_length=20),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("audit", "read")),
):
    stmt = select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
    count_stmt = select(func.count(AuditLog.id))
    filters = []
    if entity_type:
        filters.append(AuditLog.entity_type == entity_type)
    if entity_id:
        filters.append(AuditLog.entity_id == entity_id)
    if user_id:
        filters.append(AuditLog.user_id == user_id)
    if action:
        filters.append(AuditLog.action == action)
    if date_from:
        filters.append(AuditLog.created_at >= date_from)
    if date_to:
        filters.append(AuditLog.created_at <= date_to)
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)
    total = db.execute(count_stmt).scalar_one()
    rows = db.execute(
        stmt.order_by(AuditLog.created_at.desc()).offset((page - 1) * per_page).limit(per_page)
    ).all()
    items = [
        AuditLogOut(
            id=log.id, user_id=log.user_id, user_email=email, entity_type=log.entity_type,
            entity_id=log.entity_id, action=log.action, previous_value=log.previous_value,
            new_value=log.new_value, created_at=log.created_at,
        )
        for log, email in rows
    ]
    return AuditLogPage(items=items, total=total, page=page, per_page=per_page)
