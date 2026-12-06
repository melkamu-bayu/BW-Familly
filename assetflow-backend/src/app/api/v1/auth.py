import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import JWTError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, user_permission_strings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.models.identity import RefreshToken, Role, User
from app.schemas.auth import (
    ChangePasswordRequest,
    CurrentUser,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
)
from app.schemas.security import (
    BiometricEnableRequest,
    PinSetRequest,
    PinVerifyRequest,
    SessionUnlockResponse,
)
from app.services.audit_service import log_action

router = APIRouter(prefix="/auth", tags=["auth"])

# A constant argon2 hash used to equalise response time when the e-mail is
# unknown, so login timing does not reveal which accounts exist.
_DUMMY_HASH: str | None = None

# Re-presenting a token this soon after it was rotated is treated as a
# concurrent-request race (HTTP 409), not as token theft.
REFRESH_REUSE_GRACE_SECONDS = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _issue_tokens(db: Session, user: User, request: Request) -> TokenResponse:
    role = db.get(Role, user.role_id)
    access_token = create_access_token(subject=str(user.id), role=role.name if role else "", request=request)
    jti = str(uuid.uuid4())
    refresh_token = create_refresh_token(subject=str(user.id), jti=jti, request=request)
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=jti,
            expires_at=_now() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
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
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    global _DUMMY_HASH
    invalid = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    user = db.execute(
        select(User).where(func.lower(User.email) == payload.email.strip().lower())
    ).scalar_one_or_none()

    if user is None or user.deleted_at is not None or not user.active:
        if _DUMMY_HASH is None:
            _DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")
        verify_password(payload.password, _DUMMY_HASH)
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
        # Rotated (or logged out). Treat as theft only when it was not just
        # rotated by a concurrent request from the same client.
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
    if user is None or not user.active or user.deleted_at is not None:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    stored.revoked = True
    tokens = _issue_tokens(db, user, request)
    new_jti = decode_token(tokens.refresh_token, request=request)["jti"]
    stored.replaced_by_jti = new_jti
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    try:
        decoded = decode_token(payload.refresh_token, request=request)
        jti = decoded.get("jti")
    except JWTError:
        return
    if jti:
        db.query(RefreshToken).filter(RefreshToken.jti == jti).update({"revoked": True})
        db.commit()


@router.get("/me", response_model=CurrentUser)
def me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return current_user_payload(db, current_user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: ChangePasswordRequest,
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
    db.query(RefreshToken).filter(
        RefreshToken.user_id == current_user.id, RefreshToken.revoked.is_(False)
    ).update({"revoked": True})
    log_action(db, user_id=current_user.id, entity_type="user", entity_id=current_user.id,
               action="password_change")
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
