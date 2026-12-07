import pytest


def test_production_rejects_default_jwt_secret(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "CHANGE_ME_IN_PRODUCTION")
    with pytest.raises(ValueError):
        Settings()
    monkeypatch.setenv("JWT_SECRET_KEY", "short")
    with pytest.raises(ValueError):
        Settings()
    monkeypatch.setenv("JWT_SECRET_KEY", "a" * 48)
    assert Settings().is_production


def test_database_url_normalised():
    from app.core.config import Settings

    s = Settings(DATABASE_URL="postgres://u:p@h:5432/d")
    assert s.DATABASE_URL.startswith("postgresql+psycopg2://")


def test_password_strength_rules():
    from app.core.security import validate_password_strength as v

    assert v("short", 10)
    assert v("ChangeMe123!", 10)  # known default
    assert v("aaaaaaaaaaaa", 10)
    assert v(" leading-space-pass", 10)
    assert v("Correct-Horse-Battery-9", 10) is None


def test_worker_db_session_retries_while_database_wakes(monkeypatch):
    """Hyperdrive path: first connection attempts fail (Neon waking), then succeed."""
    import asyncio

    from sqlalchemy.exc import OperationalError

    from app.core import database

    attempts = {"n": 0}

    class FakeSession:
        def execute(self, *_):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise OperationalError("SELECT 1", {}, Exception("compute waking"))

        def close(self):
            pass

    class FakeEngine:
        def dispose(self):
            pass

    monkeypatch.setattr(database, "create_engine", lambda *a, **k: FakeEngine())
    monkeypatch.setattr(database, "sessionmaker", lambda **k: FakeSession)
    monkeypatch.setattr(database, "_worker_sessionmakers", {})
    monkeypatch.setattr(database, "WAKE_BACKOFF_SECONDS", 0)

    class HD:
        user, password, host, port, database = "u", "p", "h", 5432, "d"

    class Env:
        HYPERDRIVE = HD()

    class Req:
        scope = {"env": Env()}

    async def run():
        gen = database.get_db(Req())
        session = await gen.__anext__()
        await gen.aclose()
        return session

    assert isinstance(asyncio.run(run()), FakeSession)
    assert attempts["n"] == 3


def test_worker_engine_is_built_once_per_isolate(monkeypatch):
    from app.core import database

    built = []
    monkeypatch.setattr(database, "_worker_sessionmakers", {})
    monkeypatch.setattr(database, "create_engine", lambda *a, **k: built.append(1) or object())
    monkeypatch.setattr(database, "sessionmaker", lambda **k: object())

    class HD:
        user, password, host, port, database = "u", "p", "h", 5432, "d"

    a = database._worker_sessionmaker(HD())
    b = database._worker_sessionmaker(HD())
    assert a is b and len(built) == 1


def test_password_hashing_parameters_and_upgrade():
    from passlib.context import CryptContext

    from app.core.security import DUMMY_PASSWORD_HASH, hash_password, needs_rehash, verify_password

    h = hash_password("Correct-Horse-Battery-9")
    assert h.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert verify_password("Correct-Horse-Battery-9", h) and not needs_rehash(h)
    assert DUMMY_PASSWORD_HASH.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    legacy = CryptContext(schemes=["argon2"]).hash("old-Secret-123")  # m=65536,t=3,p=4
    assert verify_password("old-Secret-123", legacy) and needs_rehash(legacy)
