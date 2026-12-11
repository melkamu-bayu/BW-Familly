from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRETS = {
    "",
    "CHANGE_ME_IN_PRODUCTION",
    "replace-with-a-long-random-secret",
    "dev-secret-change-in-production",
}


class Settings(BaseSettings):
    """
    Central application configuration.
    All values are overridable via environment variables (.env in dev,
    real env vars / Cloudflare secrets in production).
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "AssetFlow API"
    APP_VERSION: str = "1.1.0"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"

    # --- Database ---
    DATABASE_URL: str = "postgresql+psycopg2://assetflow:assetflow@localhost:5432/assetflow"

    @field_validator("DATABASE_URL")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        # Some hosts (Neon, Heroku-style) hand out "postgres://..." which
        # SQLAlchemy 2.x refuses; pin psycopg2 explicitly for local/Docker.
        # (Cloudflare Workers build their own pg8000 URL from Hyperdrive.)
        for legacy in ("postgres://", "postgresql://"):
            if value.startswith(legacy):
                return "postgresql+psycopg2://" + value[len(legacy):]
        return value

    # --- Auth / JWT ---
    JWT_SECRET_KEY: str = "CHANGE_ME_IN_PRODUCTION"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    # Default automatic sign-out after inactivity, for users who have not chosen
    # their own (1-15 minutes, see app.services.sessions.IDLE_MIN/IDLE_MAX).
    # Values outside 1-15 are clamped: 15 minutes is the maximum.
    SESSION_IDLE_TIMEOUT_MINUTES: int = 15

    # --- Brute-force protection ---
    MAX_FAILED_LOGINS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    MAX_FAILED_PINS: int = 5
    PIN_LOCKOUT_MINUTES: int = 15
    MIN_PASSWORD_LENGTH: int = 10

    # --- Rate limiting ---
    REDIS_URL: str = "redis://localhost:6379/0"
    RATE_LIMIT_PER_MINUTE: int = 100

    # --- Currency ---
    DEFAULT_CURRENCY: str = "ETB"

    # --- CORS ---
    # Bearer tokens are sent in the Authorization header (never cookies), so
    # credentials are not needed and "*" is safe. Restrict to the admin web
    # origin in production if desired, e.g. ["https://assetflow-admin.pages.dev"].
    CORS_ORIGINS: list[str] = ["*"]

    # --- Seeding ---
    # Initial super_admin credentials. In production the seed refuses to use
    # the built-in development password -- set SEED_ADMIN_PASSWORD instead.
    # --- BW AI Business Intelligence: optional language-model provider ---
    # Keys live only here (server environment), never in the mobile/web apps.
    # AI_PROVIDER: "none" (default: deterministic engine only), "anthropic",
    # or "openai_compatible" (OpenAI, Gemini's OpenAI endpoint, OpenRouter...).
    AI_PROVIDER: str = "none"
    AI_API_KEY: str | None = None
    AI_MODEL: str | None = None
    AI_BASE_URL: str | None = None
    AI_TIMEOUT_SECONDS: int = 30
    AI_MONTHLY_BUDGET_USD: float = 10.0
    # Cost tracking. Defaults = Claude Haiku 5.5 list price (prompts <= 100K tokens,
    # platform.claude.com pricing, checked 2026-12-08); override for other models.
    AI_PRICE_INPUT_PER_MTOK_USD: float = 0.10
    AI_PRICE_OUTPUT_PER_MTOK_USD: float = 0.50
    AI_WEB_SEARCH_PRICE_USD: float = 0.01      # per search request (Anthropic: $10 / 1,000)
    # Bulk import limits
    IMPORT_MAX_FILE_MB: float = 5.0
    IMPORT_MAX_ROWS: int = 5000

    SEED_ADMIN_EMAIL: str = "admin@assetflow.app"
    SEED_ADMIN_PASSWORD: str | None = None

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() in {"production", "prod"}

    @model_validator(mode="after")
    def _refuse_insecure_production_secret(self):
        if self.is_production and (
            self.JWT_SECRET_KEY in _INSECURE_SECRETS or len(self.JWT_SECRET_KEY) < 32
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be set to a random value of at least 32 characters "
                "when ENVIRONMENT=production."
            )
        return self


def running_on_workers() -> bool:
    """Cloudflare Python Workers run on Pyodide (sys.platform == 'emscripten')."""
    import sys

    return sys.platform == "emscripten"


def _load_settings() -> Settings:
    try:
        return Settings()
    except ValueError:
        # On Cloudflare Workers the JWT secret arrives as a request-scoped
        # binding (see core/security._jwt_secret), not an environment
        # variable, so this module-level check cannot see it. The Workers
        # path validates the binding per request instead.
        if running_on_workers():
            import os

            return Settings.model_construct(ENVIRONMENT=os.environ.get("ENVIRONMENT", "production"))
        raise


settings = _load_settings()
