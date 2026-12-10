import uuid

from app.core.audit_context import Actor, actor_var

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models.identity import User, Permission, Role

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token, request=request)
        if payload.get("type") != "access":
            raise credentials_error
        user_id = uuid.UUID(str(payload.get("sub")))
    except (JWTError, ValueError):
        raise credentials_error

    user = db.get(User, user_id)
    if user is None or not user.can_authenticate:
        raise credentials_error
    # Access tokens name their sign-in session (`sid`); a revoked, expired or
    # signed-out session loses access at once. Tokens issued before sessions
    # existed carry no sid and simply run out (15 minutes).
    sid = payload.get("sid")
    request.state.session_id = None
    if sid is not None:
        from app.services import sessions
        try:
            session_uuid = uuid.UUID(str(sid))
        except ValueError:
            raise credentials_error
        row = sessions.session_is_active(db, user.id, session_uuid)
        if row is None:
            raise credentials_error
        request.state.session_id = session_uuid
        if request.headers.get(sessions.BACKGROUND_HEADER) != "1":   # polling is not user activity
            _touch(row, sessions)
    role = db.get(Role, user.role_id)
    actor_var.set(Actor(id=user.id, name=user.full_name, role=role.name if role else None))
    return user


def _touch(row, sessions) -> None:
    """Records last activity at most every few minutes, in its own transaction."""
    last = row.last_used_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=sessions.now().tzinfo)
    if last is not None and sessions.now() - last < sessions.TOUCH_INTERVAL:
        return
    from app.core.database import SessionLocal
    from app.models.identity import RefreshToken
    try:
        with SessionLocal() as s:
            s.query(RefreshToken).filter(RefreshToken.id == row.id).update({"last_used_at": sessions.now()})
            s.commit()
    except Exception:   # activity time is informational; never block a request on it
        pass


def is_super_admin(db: Session, user: User) -> bool:
    role = db.get(Role, user.role_id)
    return bool(role and role.name == "super_admin")


def has_permission(db: Session, user: User, resource: str, action: str) -> bool:
    if is_super_admin(db, user):
        return True
    stmt = select(Permission.id).where(
        Permission.role_id == user.role_id,
        Permission.resource == resource,
        Permission.action == action,
    )
    return db.execute(stmt).first() is not None


def user_permission_strings(db: Session, user: User) -> list[str]:
    """'resource:action' strings for UI gating; ['*'] for super_admin."""
    if is_super_admin(db, user):
        return ["*"]
    rows = db.execute(
        select(Permission.resource, Permission.action).where(Permission.role_id == user.role_id)
    ).all()
    return sorted(f"{r}:{a}" for r, a in rows)


# Refused changes to these are recorded in the audit trail.
SENSITIVE_RESOURCES = {"users": "users", "ventures": "business_ventures", "backup": "backup", "audit": "audit"}


def require_permission(resource: str, action: str):
    """
    Usage: Depends(require_permission("revenue", "create"))
    Enforced server-side against the permissions table -- never trusts
    role claims embedded in the JWT alone, since permissions can change
    after a token was issued.
    """

    def _checker(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not has_permission(db, current_user, resource, action):
            if resource in SENSITIVE_RESOURCES and action != "read":
                from app.services.audit_service import log_failure
                log_failure(user_id=current_user.id, entity_type="permission", entity_id=current_user.id,
                            action=f"{action}"[:20], reason=f"Not permitted: {action} on {resource}",
                            module=SENSITIVE_RESOURCES[resource])
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not permitted: {action} on {resource}",
            )
        return current_user

    return _checker
