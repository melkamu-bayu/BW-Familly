from datetime import datetime, timedelta, timezone
from typing import Any
from functools import lru_cache

from jose import jwt
from fastapi import Request

from app.core.config import settings



# Initialize Passlib only when password operations are requested.
# Argon2id with the OWASP-recommended minimum (m=19 MiB, t=2, p=1). The
# library default (m=64 MiB, t=3, p=4) cost ~1.5 s of CPU per check on
# Cloudflare Python Workers (single-threaded WebAssembly) and pushed sign-in
# over the Worker CPU limit. Hashes with other parameters still verify and
# are upgraded on the next successful sign-in (see needs_rehash).
ARGON2_MEMORY_KIB = 19456
ARGON2_TIME_COST = 2
ARGON2_PARALLELISM = 1


@lru_cache(maxsize=1)
def _get_pwd_context():
    from passlib.context import CryptContext
    return CryptContext(
        schemes=["argon2"],
        deprecated="auto",
        argon2__type="ID",
        argon2__memory_cost=ARGON2_MEMORY_KIB,
        argon2__rounds=ARGON2_TIME_COST,
        argon2__parallelism=ARGON2_PARALLELISM,
    )


def hash_password(plain_password: str) -> str:
    return _get_pwd_context().hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return _get_pwd_context().verify(plain_password, password_hash)


def needs_rehash(password_hash: str) -> bool:
    return _get_pwd_context().needs_update(password_hash)


# Precomputed hash (same parameters) of a random throwaway string. Verifying
# against it equalises sign-in timing for unknown e-mails without hashing at
# request time.
DUMMY_PASSWORD_HASH = "$argon2id$v=19$m=19456,t=2,p=1$KUWoFQKAkBKidK4VIiQEQA$UUygOo+fbX5DSeTnSHW66zU4NYUlj2PduDH5dXZY7Rw"


def _jwt_secret(request: Request | None = None) -> str:
    env = request.scope.get("env") if request is not None else None
    if env is not None:
        secret = getattr(env, "JWT_SECRET_KEY", None)
        # Length is not enforced here: rejecting an existing (shorter) production
        # secret would log every user out and take the API down. The deploy
        # guide requires >= 32 random bytes when the secret is (re)set.
        if not secret:
            raise RuntimeError("Cloudflare JWT_SECRET_KEY binding is unavailable.")
        return str(secret)
    return settings.JWT_SECRET_KEY


def create_access_token(
    subject: str,
    role: str,
    extra_claims: dict[str, Any] | None = None,
    request: Request | None = None,
) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": subject, "role": role, "type": "access", "exp": expire}
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, _jwt_secret(request), algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(subject: str, jti: str, request: Request | None = None) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {"sub": subject, "type": "refresh", "jti": jti, "exp": expire}
    return jwt.encode(payload, _jwt_secret(request), algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str, request: Request | None = None) -> dict[str, Any]:
    """Raises jose.JWTError if invalid/expired -- caller converts to HTTP 401."""
    return jwt.decode(token, _jwt_secret(request), algorithms=[settings.JWT_ALGORITHM])


def validate_password_strength(password: str, min_length: int) -> str | None:
    """Returns a human-readable problem, or None if the password is acceptable.

    Follows NIST SP 800-63B / OWASP ASVS guidance: favour length over
    composition rules, but reject trivially weak values.
    """
    if len(password) < min_length:
        return f"Password must be at least {min_length} characters long."
    if len(password) > 128:
        return "Password must be at most 128 characters long."
    if password.strip() != password:
        return "Password must not start or end with whitespace."
    lowered = password.lower()
    if lowered in {"changeme123!", "password123", "assetflow123", "1234567890", "qwertyuiop"}:
        return "Password is too common."
    if len(set(password)) < 4:
        return "Password is too repetitive."
    return None
