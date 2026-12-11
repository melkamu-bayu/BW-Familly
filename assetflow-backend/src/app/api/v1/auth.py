import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import JWTError
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, user_permission_strings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    DUMMY_PASSWORD_HASH,
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.models.identity import RefreshToken, Role, User
from app.schemas.auth import (
    ChangePasswordRequest,
    CurrentUser,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    TokenResponse,
)
from app.schemas.security import (
    BiometricEnableRequest,
    PinSetRequest,
    PinVerifyRequest,
    SessionUnlockResponse,
)
from app.services import sessions
from app.services.audit_service import log_action

IDLE_MESSAGE = "You have been logged out due to inactivity. Please sign in again."

router = APIRouter(prefix="/auth", tags=["auth"])

# Re-presenting a token this soon after it was rotated is treated as a
# concurrent-request race (HTTP 409), not as token theft.
REFRESH_REUSE_GRACE_SECONDS = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _issue_tokens(db: Session, user: User, request: Request, *, session_id: uuid.UUID | None = None,
                  started_at: datetime | None = None, last_activity: datetime | None = None) -> TokenResponse:
    """New session (sign-in) when session_id is None, otherwise the next token of that session."""
    role = db.get(Role, user.role_id)
    sid = session_id or uuid.uuid4()
    access_token = create_access_token(subject=str(user.id), role=role.name if role else "",
                                       extra_claims={"sid": str(sid)}, request=request)
    jti = str(uuid.uuid4())
    refresh_token = create_refresh_token(subject=str(user.id), jti=jti, request=request)
    now = _now()
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=jti,
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            session_id=sid,
            session_started_at=started_at or now,
            last_used_at=last_activity or now,   # a token refresh is not user activity
            **sessions.request_meta(request),
        )
    )
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


def current_user_payload(db: Session, user: User) -> CurrentUser:
    role = db.get(Role, user.role_id)
    return CurrentUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=role.name if role else "",
        biometric_enabled=bool(user.biometric_enabled),
        pin_is_set=user.pin_hash is not None,
        permissions=user_permission_strings(db, user),
        idle_timeout_minutes=sessions.effective_idle_minutes(user.idle_timeout_minutes),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    invalid = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    user = db.execute(
        select(User).where(func.lower(User.email) == payload.email.strip().lower())
    ).scalar_one_or_none()

    if user is None or not user.can_authenticate:
        # Equalise timing so responses don't reveal which e-mails exist.
        verify_password(payload.password, DUMMY_PASSWORD_HASH)
        raise invalid

    locked_until = _aware(user.locked_until)
    if locked_until is not None and locked_until > _now():
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Try again later.",
        )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= settings.MAX_FAILED_LOGINS:
            user.locked_until = _now() + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
            user.failed_login_attempts = 0
            log_action(db, user_id=user.id, entity_type="user", entity_id=user.id, action="lockout",
                       new_value={"reason": "failed_logins"})
        db.commit()
        raise invalid

    if needs_rehash(user.password_hash):
        # Upgrade to the current (cheaper, still OWASP-compliant) parameters.
        user.password_hash = hash_password(payload.password)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = _now()
    tokens = _issue_tokens(db, user, request)
    db.commit()
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    """
    Rotating refresh: the presented refresh token is revoked and a new one
    issued. If a token that was rotated more than a short grace period ago is
    presented again (replay/theft), every session of that user is revoked.

    The grace period exists because mobile clients legitimately fire several
    requests at once when the access token expires; without it, the second
    concurrent refresh looked like theft and logged the user out everywhere.
    """
    try:
        decoded = decode_token(payload.refresh_token, request=request)
        if decoded.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user_id = uuid.UUID(decoded["sub"])
        jti = decoded["jti"]
    except (JWTError, KeyError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    stored = db.execute(
        select(RefreshToken).where(RefreshToken.jti == jti).with_for_update()
    ).scalar_one_or_none()
    if stored is None or stored.user_id != user_id:
        raise HTTPException(status_code=401, detail="Refresh token revoked or invalid")

    if stored.revoked:
        # Signed out or ended from Active Sessions: no successor exists, so this
        # is not a replay. Refuse it without touching the user's other sessions
        # (otherwise a revoked device refreshing would sign the user out everywhere).
        if not stored.replaced_by_jti:
            raise HTTPException(status_code=401, detail="Session ended. Sign in again.")
        # Rotated: theft unless it was just rotated by a concurrent request.
        if stored.replaced_by_jti:
            successor = db.execute(
                select(RefreshToken).where(RefreshToken.jti == stored.replaced_by_jti)
            ).scalar_one_or_none()
            rotated_at = _aware(successor.created_at) if successor is not None else None
            if rotated_at is not None and _now() - rotated_at < timedelta(seconds=REFRESH_REUSE_GRACE_SECONDS):
                raise HTTPException(status_code=409, detail="Refresh token was just rotated; retry with the new token")
        db.query(RefreshToken).filter(
            RefreshToken.user_id == stored.user_id, RefreshToken.revoked.is_(False)
        ).update({"revoked": True})
        log_action(db, user_id=stored.user_id, entity_type="user", entity_id=stored.user_id,
                   action="token_replay", new_value={"jti": jti})
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token revoked or invalid")

    user = db.get(User, user_id)
    if user is None or not user.can_authenticate:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    idle_minutes = sessions.effective_idle_minutes(user.idle_timeout_minutes)
    if stored.session_id is not None and sessions.is_idle(stored, idle_minutes):
        stored.revoked = True
        log_action(db, user_id=user.id, entity_type="session", entity_id=stored.session_id, action="idle_timeout",
                   new_value={"idle_minutes": idle_minutes, "last_activity": sessions.last_activity(stored).isoformat()})
        db.commit()
        raise HTTPException(status_code=401, detail=IDLE_MESSAGE)

    stored.revoked = True
    tokens = _issue_tokens(db, user, request, session_id=stored.session_id or stored.id,
                           started_at=stored.session_started_at or stored.created_at,
                           last_activity=sessions.last_activity(stored) if stored.session_id else None)
    new_jti = decode_token(tokens.refresh_token, request=request)["jti"]
    stored.replaced_by_jti = new_jti
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: LogoutRequest, request: Request, db: Session = Depends(get_db)):
    """Ends this sign-in on the server: every token of its session is revoked."""
    try:
        decoded = decode_token(payload.refresh_token, request=request)
        jti = decoded.get("jti")
    except JWTError:
        return
    if not jti:
        return
    stored = db.execute(select(RefreshToken).where(RefreshToken.jti == jti)).scalar_one_or_none()
    if stored is None:
        return
    sid = stored.session_id or stored.id
    ended = sessions.revoke_sessions(db, stored.user_id, only=sid) if stored.session_id else 0
    db.query(RefreshToken).filter(RefreshToken.jti == jti).update({"revoked": True})
    log_action(db, user_id=stored.user_id, entity_type="session", entity_id=sid,
               action="idle_logout" if payload.reason == "idle" else "logout",
               new_value={"sessions_ended": max(ended, 1), "reason": payload.reason})
    db.commit()


# ---------------------------------------------------------------- my sessions

@router.post("/activity")
def activity(request: Request, current_user: User = Depends(get_current_user)):
    """Heartbeat sent by the apps while the user is active (typing, clicking,
    scrolling) so reading a page counts as activity. Authentication itself
    records the activity. Returns the user's current limit, so a change made on
    another device reaches this one within a minute of use."""
    return {"idle_timeout_minutes": sessions.effective_idle_minutes(current_user.idle_timeout_minutes)}


class IdleSetting(BaseModel):
    # strict: 5.5, "5", true and null are refused, not coerced
    idle_timeout_minutes: StrictInt = Field(ge=sessions.IDLE_MIN, le=sessions.IDLE_MAX)


def _security_out(user: User) -> dict:
    return {"idle_timeout_minutes": sessions.effective_idle_minutes(user.idle_timeout_minutes),
            "is_default": user.idle_timeout_minutes is None, "default": sessions.default_idle_minutes(),
            "min": sessions.IDLE_MIN, "max": sessions.IDLE_MAX, "options": list(sessions.IDLE_OPTIONS)}


@router.get("/me/security")
def my_security(current_user: User = Depends(get_current_user)):
    return _security_out(current_user)


@router.put("/me/security")
def update_my_security(payload: IdleSetting, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Saves 'Log out after inactivity' for the signed-in user. It applies at once
    to every session of the user (web and mobile), new and existing."""
    sessions.rate_limit(f"security:{current_user.id}")
    previous = sessions.effective_idle_minutes(current_user.idle_timeout_minutes)
    user = db.get(User, current_user.id)
    user.idle_timeout_minutes = payload.idle_timeout_minutes
    if previous != payload.idle_timeout_minutes:
        log_action(db, user_id=user.id, entity_type="user", entity_id=user.id, action="idle_setting_change",
                   entity_name=f"{user.full_name} <{user.email}>",
                   previous_value={"idle_timeout_minutes": previous}, new_value={"idle_timeout_minutes": payload.idle_timeout_minutes})
    db.commit()
    return _security_out(user)


def _current_sid(request: Request) -> uuid.UUID | None:
    return getattr(request.state, "session_id", None)


def _session_out(row: RefreshToken, current: uuid.UUID | None) -> dict:
    sid = row.session_id or row.id
    return {
        "id": str(sid), "current": current is not None and sid == current, "status": "active",
        **sessions.describe_device(row.user_agent),
        "ip_address": row.ip_address,
        "signed_in_at": row.session_started_at or row.created_at,
        "last_active_at": row.last_used_at or row.created_at,
        "expires_at": row.expires_at,
    }


@router.get("/sessions")
def my_sessions(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Active sign-ins of the signed-in user only. Tokens are never returned."""
    current = _current_sid(request)
    newest: dict = {}
    for row in sessions.active_session_rows(db, current_user.id):
        newest.setdefault(row.session_id, row)   # rows are newest first
    items = sorted((_session_out(r, current) for r in newest.values()),
                   key=lambda x: (not x["current"], -(x["last_active_at"].timestamp() if x["last_active_at"] else 0)))
    return {"items": items, "current_session_id": str(current) if current else None}


@router.delete("/sessions/{session_id}")
def revoke_my_session(session_id: uuid.UUID, request: Request, current_user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    sessions.rate_limit(f"sessions:{current_user.id}")
    if session_id == _current_sid(request):
        raise HTTPException(status_code=400, detail="This is the session you are using. Use Log out or Log Out Everywhere instead.")
    row = sessions.session_is_active(db, current_user.id, session_id)
    if row is None:   # someone else's, already ended, expired or unknown: same answer
        raise HTTPException(status_code=404, detail="Session not found or already ended")
    device = sessions.describe_device(row.user_agent)["client"]
    sessions.revoke_sessions(db, current_user.id, only=session_id)
    log_action(db, user_id=current_user.id, entity_type="session", entity_id=session_id, action="session_revoke",
               entity_name=device, new_value={"ip_address": row.ip_address, "device": device})
    db.commit()
    return {"revoked": True}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions.rate_limit(f"sessions:{current_user.id}")
    current = _current_sid(request)
    if current is None:
        raise HTTPException(status_code=409, detail="Sign out and sign in again first, so this device can be kept signed in.")
    ended = sessions.revoke_sessions(db, current_user.id, keep=current)
    log_action(db, user_id=current_user.id, entity_type="session", entity_id=current, action="logout_others",
               new_value={"sessions_ended": ended, "kept_session": str(current)})
    db.commit()
    return {"sessions_ended": ended}


@router.post("/sessions/revoke-all")
def revoke_all_sessions(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions.rate_limit(f"sessions:{current_user.id}")
    ended = sessions.revoke_sessions(db, current_user.id)
    log_action(db, user_id=current_user.id, entity_type="session", entity_id=_current_sid(request) or current_user.id,
               action="logout_everywhere", new_value={"sessions_ended": ended})
    db.commit()
    return {"sessions_ended": ended}


@router.get("/me", response_model=CurrentUser)
def me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return current_user_payload(db, current_user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Changes the caller's password and signs out every other session."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    problem = validate_password_strength(payload.new_password, settings.MIN_PASSWORD_LENGTH)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    if verify_password(payload.new_password, current_user.password_hash):
        raise HTTPException(status_code=422, detail="New password must differ from the current one")

    current_user.password_hash = hash_password(payload.new_password)
    current_user.password_changed_at = _now()
    # Every other sign-in ends; this device stays signed in.
    ended = sessions.revoke_sessions(db, current_user.id, keep=_current_sid(request))
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=current_user.id,
               action="password_change", new_value={"other_sessions_ended": ended})
    db.commit()


@router.post("/pin/set", status_code=status.HTTP_204_NO_CONTENT)
def set_pin(
    payload: PinSetRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Sets/replaces the device unlock PIN. This PIN unlocks the *local* app
    session on a device that already holds a valid token -- it is never a
    substitute for the password/JWT login flow.
    """
    current_user.pin_hash = hash_password(payload.pin)
    current_user.pin_failed_attempts = 0
    current_user.pin_locked_until = None
    db.commit()


@router.post("/pin/verify", response_model=SessionUnlockResponse)
def verify_pin(
    payload: PinVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.pin_hash:
        raise HTTPException(status_code=400, detail="No PIN has been set for this account")

    locked_until = _aware(current_user.pin_locked_until)
    if locked_until is not None and locked_until > _now():
        raise HTTPException(status_code=429, detail="Too many incorrect PIN attempts. Sign in with your password.")

    if not verify_password(payload.pin, current_user.pin_hash):
        current_user.pin_failed_attempts = (current_user.pin_failed_attempts or 0) + 1
        if current_user.pin_failed_attempts >= settings.MAX_FAILED_PINS:
            current_user.pin_locked_until = _now() + timedelta(minutes=settings.PIN_LOCKOUT_MINUTES)
            current_user.pin_failed_attempts = 0
        db.commit()
        raise HTTPException(status_code=401, detail="Incorrect PIN")

    current_user.pin_failed_attempts = 0
    current_user.pin_locked_until = None
    db.commit()
    return SessionUnlockResponse(unlocked=True, message="Session unlocked")


@router.post("/biometric", response_model=CurrentUser)
def set_biometric_enabled(
    payload: BiometricEnableRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Toggles whether this account accepts biometric unlock on-device. Like the
    PIN, biometric unlock only re-opens a local session backed by an
    already-valid token -- it never bypasses server-side authentication.
    """
    current_user.biometric_enabled = payload.enabled
    db.commit()
    return current_user_payload(db, current_user)


@router.post("/token", response_model=TokenResponse, include_in_schema=True)
def token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """OAuth2 password flow for the interactive /docs 'Authorize' button."""
    login_data = LoginRequest(email=form_data.username, password=form_data.password)
    return login(login_data, request, db)
