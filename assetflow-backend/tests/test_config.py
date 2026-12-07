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
