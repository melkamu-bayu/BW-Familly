"""User, role and audit-log administration (admin web control centre)."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import is_super_admin, require_permission
from app.core.security import hash_password, validate_password_strength
from app.models.identity import Permission, RefreshToken, Role, User
from app.models.support import AuditLog
from app.schemas.users import (
    AuditLogOut,
    AuditLogPage,
    DeleteUserIn,
    PasswordReset,
    RoleOut,
    SuspendIn,
    UserCreate,
    UserDetail,
    UserOut,
    UserUpdate,
)
from app.services.audit_service import log_action, log_failure

router = APIRouter(tags=["administration"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _role_by_name(db: Session, name: str) -> Role:
    role = db.execute(select(Role).where(Role.name == name)).scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=422, detail=f"Unknown role '{name}'")
    return role


def _status(user: User) -> str:
    if user.deleted_at is not None:
        return "deleted"
    if user.suspended_at is not None:
        return "suspended"
    return "active" if user.active else "inactive"


def _to_out(db: Session, user: User, cls=UserOut, **extra):
    role = db.get(Role, user.role_id)
    locked_until = user.locked_until
    if locked_until is not None and locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    return cls(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        role=role.name if role else "",
        active=bool(user.active),
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        locked=locked_until is not None and locked_until > _now(),
        status=_status(user),
        suspended_at=user.suspended_at,
        suspension_reason=user.suspension_reason,
        deleted_at=user.deleted_at,
        **extra,
    )


def _role_name(db: Session, user: User) -> str | None:
    role = db.get(Role, user.role_id)
    return role.name if role else None


def _revoke_sessions(db: Session, user: User) -> int:
    return db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False)).update(
        {"revoked": True}, synchronize_session=False
    )


def _refuse(current_user: User, target: User, action: str, code: int, reason: str):
    """Record a refused sensitive user operation, then raise."""
    log_failure(user_id=current_user.id, entity_type="user", entity_id=target.id, action=action, reason=reason,
                entity_name=f"{target.full_name} <{target.email}>")
    raise HTTPException(status_code=code, detail=reason)


def _active_super_admins(db: Session) -> int:
    return db.execute(
        select(func.count(User.id))
        .join(Role, Role.id == User.role_id)
        .where(Role.name == "super_admin", User.active.is_(True), User.deleted_at.is_(None),
               User.suspended_at.is_(None))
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
    role: str | None = Query(None, max_length=50),
    status_filter: str | None = Query(None, alias="status", pattern="^(active|inactive|suspended|deleted|all)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "read")),
):
    """Deleted accounts are hidden unless status=deleted or status=all is asked for."""
    stmt = select(User)
    if status_filter == "deleted":
        stmt = stmt.where(User.deleted_at.is_not(None))
    elif status_filter != "all":
        stmt = stmt.where(User.deleted_at.is_(None))
    if status_filter == "active":
        stmt = stmt.where(User.active.is_(True), User.suspended_at.is_(None))
    elif status_filter == "inactive":
        stmt = stmt.where(User.active.is_(False), User.suspended_at.is_(None))
    elif status_filter == "suspended":
        stmt = stmt.where(User.suspended_at.is_not(None))
    if not include_inactive:
        stmt = stmt.where(User.active.is_(True))
    if role:
        stmt = stmt.join(Role, Role.id == User.role_id).where(Role.name == role)
    if search:
        like = f"%{search.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.full_name).like(like),
                              func.lower(func.coalesce(User.phone, "")).like(like)))
    users = db.execute(stmt.order_by(User.full_name)).scalars().all()
    return [_to_out(db, u) for u in users]


@router.get("/users/{user_id}", response_model=UserDetail)
def user_detail(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "read")),
):
    """Details of any account, including deleted ones (read-only)."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    sessions = db.execute(select(func.count(RefreshToken.id)).where(
        RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False), RefreshToken.expires_at > _now())).scalar_one()
    deleted_by = db.get(User, user.deleted_by) if user.deleted_by else None
    logs = db.execute(select(AuditLog).where(or_(AuditLog.user_id == user.id, AuditLog.entity_id == user.id))
                      .order_by(AuditLog.created_at.desc()).limit(20)).scalars().all()
    recent = [{"id": str(a.id), "action": a.action, "module": a.module, "entity_type": a.entity_type,
               "entity_name": a.entity_name, "actor_name": a.actor_name, "result": a.result, "created_at": a.created_at,
               "role": "actor" if a.user_id == user.id else "subject"} for a in logs]
    return _to_out(db, user, UserDetail, active_sessions=sessions, failed_login_attempts=user.failed_login_attempts or 0,
                   password_changed_at=user.password_changed_at,
                   deleted_by=f"{deleted_by.full_name} <{deleted_by.email}>" if deleted_by else None,
                   is_self=user.id == current_user.id, recent_activity=recent)


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "create")),
):
    email = payload.email.strip().lower()
    existing = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    if existing is not None:
        detail = ("This e-mail belongs to a deleted account, which is kept for the audit history. Use another e-mail."
                  if existing.deleted_at is not None else "A user with this e-mail already exists")
        raise HTTPException(status_code=409, detail=detail)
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
    if role.name == "super_admin" and not is_super_admin(db, current_user):
        db.rollback()
        log_failure(user_id=current_user.id, entity_type="user", entity_id=current_user.id, action="create",
                    reason="Only a super admin can create a super admin", entity_name=email)
        raise HTTPException(status_code=403, detail="Only a super admin can create a super admin")
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="create",
               entity_name=f"{user.full_name} <{email}>",
               new_value={"email": email, "full_name": user.full_name, "role": role.name, "phone": user.phone})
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
    changes = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None or k == "phone"}
    current_role = _role_name(db, user)

    demoting = "role" in changes and changes["role"] != current_role
    deactivating = changes.get("active") is False and user.active
    if user.id == current_user.id and (demoting or deactivating):
        _refuse(current_user, user, "update", 400, "You cannot change your own role or deactivate yourself")
    if (demoting and "super_admin" in (current_role, changes["role"])) and not is_super_admin(db, current_user):
        _refuse(current_user, user, "role_change", 403, "Only a super admin can grant or remove the super admin role")
    if current_role == "super_admin" and (demoting or deactivating) and _active_super_admins(db) <= 1:
        _refuse(current_user, user, "update", 400, "At least one active super_admin must remain")

    previous: dict = {}
    new: dict = {}
    if demoting:
        role = _role_by_name(db, changes["role"])
        previous["role"], new["role"] = current_role, role.name
        user.role_id = role.id
    for field in ("full_name", "phone", "active"):
        if field in changes:
            value = changes[field].strip() if field == "full_name" else changes[field]
            if getattr(user, field) != value:
                previous[field], new[field] = getattr(user, field), value
                setattr(user, field, value)
    if not new:
        return _to_out(db, user)

    revoked = _revoke_sessions(db, user) if (deactivating or demoting) else 0   # take effect immediately
    if set(new) == {"role"}:
        action = "role_change"
    elif set(new) == {"active"}:
        action = "activate" if new["active"] else "deactivate"
    else:
        action = "update"
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action=action,
               entity_name=f"{user.full_name} <{user.email}>",
               previous_value=previous, new_value={**new, **({"sessions_revoked": revoked} if revoked else {})})
    db.commit()
    db.refresh(user)
    return _to_out(db, user)


@router.post("/users/{user_id}/suspend", response_model=UserOut)
def suspend_user(
    user_id: uuid.UUID,
    payload: SuspendIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "update")),
):
    """Suspension blocks sign-in and ends every session until lifted; unlike deactivation it carries a reason."""
    user = _get_user(db, user_id)
    if user.id == current_user.id:
        _refuse(current_user, user, "suspend", 400, "You cannot suspend yourself")
    if user.suspended_at is not None:
        raise HTTPException(status_code=409, detail="This user is already suspended")
    role = _role_name(db, user)
    if role == "super_admin" and not is_super_admin(db, current_user):
        _refuse(current_user, user, "suspend", 403, "Only a super admin can suspend a super admin")
    if role == "super_admin" and user.active and _active_super_admins(db) <= 1:
        _refuse(current_user, user, "suspend", 400, "At least one active super_admin must remain")
    user.suspended_at = _now()
    user.suspension_reason = payload.reason.strip()
    revoked = _revoke_sessions(db, user)
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="suspend",
               entity_name=f"{user.full_name} <{user.email}>",
               new_value={"reason": user.suspension_reason, "sessions_revoked": revoked})
    db.commit()
    db.refresh(user)
    return _to_out(db, user)


@router.post("/users/{user_id}/unsuspend", response_model=UserOut)
def unsuspend_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "update")),
):
    user = _get_user(db, user_id)
    if user.suspended_at is None:
        raise HTTPException(status_code=409, detail="This user is not suspended")
    previous = {"suspended_at": str(user.suspended_at), "reason": user.suspension_reason}
    user.suspended_at = None
    user.suspension_reason = None
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="unsuspend",
               entity_name=f"{user.full_name} <{user.email}>", previous_value=previous)
    db.commit()
    db.refresh(user)
    return _to_out(db, user)


@router.post("/users/{user_id}/revoke-sessions")
def revoke_sessions(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "update")),
):
    """Signs the user out everywhere (refresh tokens revoked; access tokens expire within minutes)."""
    user = _get_user(db, user_id)
    revoked = _revoke_sessions(db, user)
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="revoke_sessions",
               entity_name=f"{user.full_name} <{user.email}>", new_value={"sessions_revoked": revoked})
    db.commit()
    return {"sessions_revoked": revoked}


@router.delete("/users/{user_id}")
def delete_user(
    user_id: uuid.UUID,
    payload: DeleteUserIn | None = Body(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("users", "delete")),
):
    """
    Soft-deletes an account. The row is kept (its id, name and e-mail stay
    referenced by transactions, assets and audit records); the user can no
    longer sign in and all sessions are revoked. Guards are enforced here,
    not only in the admin web.
    """
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if not is_super_admin(db, current_user):
        _refuse(current_user, user, "delete", 403, "Only a super admin can delete users")
    if user.deleted_at is not None:
        raise HTTPException(status_code=409, detail="This user has already been deleted")
    if payload is None:
        _refuse(current_user, user, "delete", 422, "Deletion must be confirmed by typing the user's e-mail and a reason")
    if user.id == current_user.id:
        _refuse(current_user, user, "delete", 400, "You cannot delete your own account")
    if payload.confirm_email.strip().lower() != user.email.lower():
        _refuse(current_user, user, "delete", 422, "The confirmation e-mail does not match this user")
    role = _role_name(db, user)
    if role == "super_admin" and user.active and user.suspended_at is None and _active_super_admins(db) <= 1:
        _refuse(current_user, user, "delete", 400, "The last active super admin cannot be deleted")

    snapshot = {"email": user.email, "full_name": user.full_name, "role": role, "phone": user.phone,
                "status": _status(user), "created_at": str(user.created_at) if user.created_at else None,
                "last_login_at": str(user.last_login_at) if user.last_login_at else None}
    user.deleted_at = _now()
    user.deleted_by = current_user.id
    user.active = False
    revoked = _revoke_sessions(db, user)
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="delete",
               entity_name=f"{user.full_name} <{user.email}>", previous_value=snapshot,
               new_value={"deleted": True, "reason": payload.reason.strip(), "sessions_revoked": revoked,
                          "history_preserved": True})
    db.commit()
    return {"deleted": True, "id": str(user.id), "sessions_revoked": revoked}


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
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="password_reset",
               entity_name=f"{user.full_name} <{user.email}>", new_value={"sessions_revoked": True})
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
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=user.id, action="unlock",
               entity_name=f"{user.full_name} <{user.email}>")
    db.commit()
    db.refresh(user)
    return _to_out(db, user)


@router.get("/audit-logs", response_model=AuditLogPage)
def list_audit_logs(
    entity_type: str | None = Query(None, max_length=50),
    entity_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    action: str | None = Query(None, max_length=20),
    module: str | None = Query(None, max_length=40),
    result: str | None = Query(None, max_length=20),
    q: str | None = Query(None, max_length=100),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("audit", "read")),
):
    """Read-only. The audit table is append-only at the database level; no endpoint edits or deletes it."""
    stmt = select(AuditLog, User.email, User.full_name).outerjoin(User, User.id == AuditLog.user_id)
    count_stmt = select(func.count(AuditLog.id)).outerjoin(User, User.id == AuditLog.user_id)
    filters = []
    if entity_type:
        filters.append(AuditLog.entity_type == entity_type)
    if entity_id:
        filters.append(AuditLog.entity_id == entity_id)
    if user_id:
        filters.append(AuditLog.user_id == user_id)
    if action:
        filters.append(AuditLog.action == action)
    if module:
        filters.append(AuditLog.module == module)
    if result:
        filters.append(AuditLog.result == result)
    if q:
        like = f"%{q.strip().lower()}%"
        filters.append(or_(func.lower(func.coalesce(AuditLog.entity_name, "")).like(like),
                           func.lower(func.coalesce(AuditLog.actor_name, "")).like(like),
                           func.lower(func.coalesce(User.email, "")).like(like),
                           func.lower(AuditLog.action).like(like), func.lower(AuditLog.entity_type).like(like),
                           func.lower(func.coalesce(AuditLog.request_id, "")).like(like)))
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
            actor_name=log.actor_name or full_name, actor_role=log.actor_role, module=log.module,
            entity_name=log.entity_name, request_id=log.request_id, ip_address=log.ip_address,
            result=log.result or "success",
        )
        for log, email, full_name in rows
    ]
    return AuditLogPage(items=items, total=total, page=page, per_page=per_page)
