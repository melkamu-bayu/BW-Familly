"""
Test harness: runs against a REAL PostgreSQL database (the same engine as
production), migrated with Alembic and seeded exactly like a deployment.

Set TEST_DATABASE_URL to point at a disposable database. The schema in that
database is dropped and recreated at the start of the session.
"""
import os
import sys
import uuid
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg2://assetflow:assetflow@localhost:5432/assetflow_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-secret-" + "x" * 40
os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"  # unreachable -> limiter fails open

ADMIN_EMAIL = "admin@assetflow.app"
ADMIN_PASSWORD = "ChangeMe123!"
STRONG_PASSWORD = "Correct-Horse-Battery-9"


@pytest.fixture(scope="session", autouse=True)
def database():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")

    from app.core.database import SessionLocal
    from app.seed import seed

    with SessionLocal() as session:
        seed(session)
    yield


@pytest.fixture(scope="session")
def client(database):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def login(client, email, password):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def admin_tokens(client):
    return login(client, ADMIN_EMAIL, ADMIN_PASSWORD)


@pytest.fixture(scope="session")
def admin(admin_tokens):
    return auth(admin_tokens["access_token"])


@pytest.fixture(scope="session")
def make_user(client, admin):
    def _make(role: str) -> tuple[dict, dict]:
        email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
        r = client.post("/api/v1/users", headers=admin, json={
            "full_name": f"Test {role}", "email": email, "role": role, "password": STRONG_PASSWORD,
        })
        assert r.status_code == 201, r.text
        tokens = login(client, email, STRONG_PASSWORD)
        return auth(tokens["access_token"]), {"email": email, "id": r.json()["id"], **tokens}
    return _make


@pytest.fixture(scope="session")
def accounts(client, admin):
    r = client.get("/api/v1/accounts", headers=admin)
    by_type = {a["account_type"]: a for a in r.json()}
    return by_type


@pytest.fixture(scope="session")
def vehicle_unit(client, admin):
    return client.get("/api/v1/vehicles", headers=admin).json()[0]["business_unit_id"]


def new_key() -> str:
    return str(uuid.uuid4())


def today() -> str:
    return date.today().isoformat()


def balance(client, headers, account_id) -> float:
    return float(client.get(f"/api/v1/accounts/{account_id}", headers=headers).json()["current_balance"])
