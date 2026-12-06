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
