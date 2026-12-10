import logging
import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.core.audit_context import actor_var, client_ip, client_ip_var, request_id_var
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import RateLimitMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("assetflow")

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AssetFlow business, revenue & expense management API. "
    "Authenticate with POST /api/v1/auth/login and send `Authorization: Bearer <access_token>`.",
)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    # Auth uses the Authorization header, never cookies, so credentials are
    # not needed. Keeping this False prevents a "*" origin from being
    # reflected together with Access-Control-Allow-Credentials.
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID", "X-Background-Request"],
    expose_headers=["Content-Disposition", "X-Request-ID"],
    max_age=600,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    # Cloudflare Python Workers expose wrangler "vars" on the request's env
    # binding, not in os.environ; adopt ENVIRONMENT from there once.
    env = request.scope.get("env")
    if env is not None:
        configured = getattr(env, "ENVIRONMENT", None)
        if configured and settings.ENVIRONMENT != str(configured):
            settings.ENVIRONMENT = str(configured)
    request_id = (request.headers.get("x-request-id") or uuid.uuid4().hex)[:64]
    request.state.request_id = request_id
    request_id_var.set(request_id)
    client_ip_var.set(client_ip(request))
    actor_var.set(None)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith(settings.API_V1_PREFIX):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def _error(status_code: int, message: str, request: Request, details=None) -> JSONResponse:
    body = {
        "success": False,
        "error": message,
        # `detail` is kept for backward compatibility with existing clients
        # (the mobile app reads response.data['detail']).
        "detail": details if details is not None else message,
        "request_id": getattr(request.state, "request_id", None),
    }
    return JSONResponse(status_code=status_code, content=body)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "Request failed"
    response = _error(exc.status_code, message, request, exc.detail)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = [
        {"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")}
        for e in exc.errors()
    ]
    return _error(422, "Validation failed", request, errors)


@app.exception_handler(IntegrityError)
async def integrity_exception_handler(request: Request, exc: IntegrityError):
    logger.warning("integrity error on %s: %s", request.url.path, exc.orig)
    return _error(409, "The record conflicts with existing data or references a missing record.", request)


@app.exception_handler(DataError)
async def data_exception_handler(request: Request, exc: DataError):
    logger.warning("data error on %s: %s", request.url.path, exc.orig)
    return _error(422, "A value is too long or out of range.", request)


@app.exception_handler(OperationalError)
async def operational_exception_handler(request: Request, exc: OperationalError):
    logger.error("database unavailable on %s: %s", request.url.path, exc.orig)
    return _error(503, "Database temporarily unavailable. Please retry.", request)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    return _error(500, "Internal server error", request)


app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["health"])
def health_check():
    """Liveness: the process is up (no dependencies checked)."""
    return {"status": "ok", "environment": settings.ENVIRONMENT, "version": settings.APP_VERSION}


@app.get("/health/ready", tags=["health"])
def readiness_check(db: Session = Depends(get_db)):
    """Readiness: the database answers and the schema is migrated."""
    db.execute(text("SELECT 1"))
    revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    return {"status": "ready", "database": "ok", "schema_revision": revision, "version": settings.APP_VERSION}


# ---------------------------------------------------------------------------
# Admin web console (single-service deployments, e.g. EthioDeploy).
# When ADMIN_STATIC_DIR points at the built assetflow-admin `dist/`, the API
# also serves the admin site from the same origin, so the browser calls
# /api/v1 directly (no CORS, no second host).
# ---------------------------------------------------------------------------
import os  # noqa: E402
from pathlib import Path  # noqa: E402

from fastapi.responses import FileResponse  # noqa: E402

ADMIN_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
_admin_dir = os.environ.get("ADMIN_STATIC_DIR")
ADMIN_ROOT = Path(_admin_dir).resolve() if _admin_dir else None

if ADMIN_ROOT is not None and (ADMIN_ROOT / "index.html").is_file():

    @app.get("/", include_in_schema=False)
    @app.get("/{path:path}", include_in_schema=False)
    def admin_site(path: str = ""):
        if path.startswith(("api/", "docs", "redoc", "openapi.json", "health")):
            raise StarletteHTTPException(status_code=404, detail="Not Found")
        candidate = (ADMIN_ROOT / path).resolve()
        # Serve real files (hashed assets, logo); anything else is a client-side
        # route -> index.html. resolve() + relative_to() blocks path traversal.
        try:
            candidate.relative_to(ADMIN_ROOT)
        except ValueError:
            raise StarletteHTTPException(status_code=404, detail="Not Found")
        if path and candidate.is_file():
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "public, max-age=3600"
            return FileResponse(candidate, headers={"Cache-Control": cache})
        return FileResponse(
            ADMIN_ROOT / "index.html",
            headers={"Cache-Control": "no-cache", "Content-Security-Policy": ADMIN_CSP},
        )
