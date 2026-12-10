import time

from jose import jwt

from tests.conftest import ADMIN_EMAIL, STRONG_PASSWORD, auth, login


def test_health_and_readiness(client):
    assert client.get("/health").json()["status"] == "ok"
    ready = client.get("/health/ready").json()
    assert ready["status"] == "ready" and ready["schema_revision"] == "0007"


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-request-id"]


def test_login_success_and_me_reports_permissions(client, admin):
    me = client.get("/api/v1/auth/me", headers=admin).json()
    assert me["email"] == ADMIN_EMAIL and me["role"] == "super_admin"
    assert me["permissions"] == ["*"]


def test_login_is_case_insensitive_on_email(client):
    tokens = login(client, ADMIN_EMAIL.upper(), "ChangeMe123!")
    assert tokens["access_token"]


def test_invalid_credentials_and_unknown_user_look_identical(client):
    a = client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong"})
    b = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"] == b.json()["error"] == "Invalid credentials"


def test_missing_and_tampered_tokens_rejected(client, admin_tokens):
    assert client.get("/api/v1/auth/me").status_code == 401
    forged = jwt.encode({"sub": "x", "type": "access"}, "wrong-secret", algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers=auth(forged)).status_code == 401
    # A refresh token must not be usable as an access token.
    assert client.get("/api/v1/auth/me", headers=auth(admin_tokens["refresh_token"])).status_code == 401


def test_expired_access_token_rejected(client):
    from app.core.security import create_access_token
    from app.core import security
    from datetime import timedelta
    from app.core.config import settings

    original = settings.ACCESS_TOKEN_EXPIRE_MINUTES
    settings.ACCESS_TOKEN_EXPIRE_MINUTES = -1
    try:
        token = create_access_token(subject="00000000-0000-0000-0000-000000000000", role="super_admin")
    finally:
        settings.ACCESS_TOKEN_EXPIRE_MINUTES = original
    assert security  # imported for clarity
    assert timedelta  # noqa
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 401


def test_login_lockout_after_repeated_failures(client, make_user):
    _, user = make_user("viewer")
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"email": user["email"], "password": "bad"}).status_code == 401
    locked = client.post("/api/v1/auth/login", json={"email": user["email"], "password": STRONG_PASSWORD})
    assert locked.status_code == 429


def test_admin_can_unlock_locked_user(client, admin, make_user):
    _, user = make_user("viewer")
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": user["email"], "password": "bad"})
    assert client.post(f"/api/v1/users/{user['id']}/unlock", headers=admin).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": user["email"], "password": STRONG_PASSWORD}).status_code == 200


def test_refresh_rotation_and_replay_detection(client, make_user):
    headers, user = make_user("viewer")
    first = user["refresh_token"]
    r1 = client.post("/api/v1/auth/refresh", json={"refresh_token": first})
    assert r1.status_code == 200
    second = r1.json()["refresh_token"]
    assert second != first

    # Immediate reuse of the rotated token = concurrent client request -> 409, no mass revocation.
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": first}).status_code == 409
    r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": second})
    assert r2.status_code == 200
    third = r2.json()["refresh_token"]

    # Reuse after the grace period = theft -> every session revoked.
    from app.api.v1 import auth as auth_module

    original = auth_module.REFRESH_REUSE_GRACE_SECONDS
    auth_module.REFRESH_REUSE_GRACE_SECONDS = 0
    try:
        time.sleep(0.01)
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": second}).status_code == 401
    finally:
        auth_module.REFRESH_REUSE_GRACE_SECONDS = original
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": third}).status_code == 401


def test_logout_revokes_refresh_token(client, make_user):
    _, user = make_user("viewer")
    assert client.post("/api/v1/auth/logout", json={"refresh_token": user["refresh_token"]}).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 401


def test_change_password_policy_and_session_revocation(client, make_user):
    headers, user = make_user("viewer")
    bad = client.post("/api/v1/auth/change-password", headers=headers,
                      json={"current_password": "nope", "new_password": "Another-Strong-Pass-1"})
    assert bad.status_code == 400
    weak = client.post("/api/v1/auth/change-password", headers=headers,
                       json={"current_password": STRONG_PASSWORD, "new_password": "short"})
    assert weak.status_code == 422
    other = login(client, user["email"], STRONG_PASSWORD)   # a second device
    ok = client.post("/api/v1/auth/change-password", headers=headers,
                     json={"current_password": STRONG_PASSWORD, "new_password": "Another-Strong-Pass-1"})
    assert ok.status_code == 204
    # every other sign-in ends at once; the device that changed the password stays signed in
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": other["refresh_token"]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {other['access_token']}"}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 200
    assert login(client, user["email"], "Another-Strong-Pass-1")["access_token"]


def test_pin_set_verify_and_lockout(client, make_user):
    headers, _ = make_user("staff")
    assert client.post("/api/v1/auth/pin/verify", headers=headers, json={"pin": "1234"}).status_code == 400
    assert client.post("/api/v1/auth/pin/set", headers=headers, json={"pin": "12ab"}).status_code == 422
    assert client.post("/api/v1/auth/pin/set", headers=headers, json={"pin": "4821"}).status_code == 204
    assert client.post("/api/v1/auth/pin/verify", headers=headers, json={"pin": "4821"}).json()["unlocked"]
    for _ in range(5):
        assert client.post("/api/v1/auth/pin/verify", headers=headers, json={"pin": "0000"}).status_code == 401
    assert client.post("/api/v1/auth/pin/verify", headers=headers, json={"pin": "4821"}).status_code == 429


def test_biometric_toggle(client, make_user):
    headers, _ = make_user("staff")
    r = client.post("/api/v1/auth/biometric", headers=headers, json={"enabled": True})
    assert r.status_code == 200 and r.json()["biometric_enabled"] is True


def test_environment_adopted_from_worker_env_binding():
    """On Cloudflare, vars arrive on scope['env'] (not os.environ)."""
    from fastapi.testclient import TestClient
    from app.core.config import settings
    from app.main import app

    class Env:
        ENVIRONMENT = "production"

    original = settings.ENVIRONMENT

    async def asgi_with_env(scope, receive, send):
        scope = {**scope, "env": Env()}
        await app(scope, receive, send)

    try:
        settings.ENVIRONMENT = "development"
        with TestClient(asgi_with_env) as c:
            # The rate limiter needs the real Cloudflare runtime and answers 503
            # here; the environment middleware runs before it.
            c.get("/health")
        assert settings.ENVIRONMENT == "production"
    finally:
        settings.ENVIRONMENT = original


def test_login_upgrades_legacy_password_hash(client, make_user):
    from passlib.context import CryptContext

    from app.core.database import SessionLocal
    from app.models.identity import User
    from tests.conftest import STRONG_PASSWORD

    _, user = make_user("viewer")
    with SessionLocal() as db:
        u = db.get(User, user["id"])
        u.password_hash = CryptContext(schemes=["argon2"]).hash(STRONG_PASSWORD)
        db.commit()
    assert login(client, user["email"], STRONG_PASSWORD)["access_token"]
    with SessionLocal() as db:
        assert db.get(User, user["id"]).password_hash.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
