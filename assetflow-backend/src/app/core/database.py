import asyncio
import logging

from fastapi import Request, HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings


class Base(DeclarativeBase):
    pass


# Local database objects are initialized only when requested.
_local_engine = None
_local_session = None


def _get_local_engine():
    global _local_engine

    if _local_engine is None:
        _local_engine = create_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
            future=True,
        )

    return _local_engine


class _LazyEngine:
    def __getattr__(self, name):
        return getattr(_get_local_engine(), name)


class _LazySessionLocal:
    def __call__(self, *args, **kwargs):
        global _local_session

        if _local_session is None:
            _local_session = sessionmaker(
                autocommit=False,
                autoflush=False,
                bind=_get_local_engine(),
                future=True,
            )

        return _local_session(*args, **kwargs)


engine = _LazyEngine()
SessionLocal = _LazySessionLocal()


logger = logging.getLogger("assetflow.db")
WAKE_RETRIES = 3
WAKE_BACKOFF_SECONDS = 0.75

# Serialize synchronous SQLAlchemy operations in Cloudflare Workers.
_hyperdrive_lock = asyncio.Lock()


async def get_db(request: Request):
    """Provide a local or Cloudflare Hyperdrive database session."""

    env = request.scope.get("env")

    # Local development and Docker.
    if env is None:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()
        return

    # Cloudflare Workers.
    hyperdrive = getattr(env, "HYPERDRIVE", None)

    if hyperdrive is None:
        raise HTTPException(
            status_code=503,
            detail="Database binding unavailable.",
        )

    async with _hyperdrive_lock:
        db = None
        try:
            WorkerSession = _worker_sessionmaker(hyperdrive)
            # Neon suspends idle compute; the first connection after idle can
            # fail while it wakes. Probe and retry before handing the session
            # to the endpoint, so users don't get a 503.
            last_error = None
            for attempt in range(WAKE_RETRIES + 1):
                db = WorkerSession()
                try:
                    db.execute(text("SELECT 1"))
                    last_error = None
                    break
                except DBAPIError as exc:
                    last_error = exc
                    db.close()
                    db = None
                    logger.warning("database connect attempt %s failed; retrying", attempt + 1)
                    if attempt < WAKE_RETRIES:
                        await asyncio.sleep(WAKE_BACKOFF_SECONDS * (attempt + 1))
            if last_error is not None:
                raise last_error

            yield db

        finally:
            if db is not None:
                db.close()


# One engine per Worker isolate (keyed by the Hyperdrive connection details).
# Building an engine per request re-ran SQLAlchemy's dialect initialisation
# every time (~0.5-0.8 s of CPU on Python Workers). NullPool keeps the
# per-request connection model; Hyperdrive does the actual pooling.
_worker_sessionmakers: dict = {}


def _worker_sessionmaker(hyperdrive):
    key = (hyperdrive.host, str(hyperdrive.port), hyperdrive.user, hyperdrive.password, hyperdrive.database)
    maker = _worker_sessionmakers.get(key)
    if maker is None:
        database_url = URL.create(
            "postgresql+pg8000",
            username=hyperdrive.user,
            password=hyperdrive.password,
            host=hyperdrive.host,
            port=int(hyperdrive.port),
            database=hyperdrive.database,
        )
        worker_engine = create_engine(
            database_url,
            poolclass=NullPool,
            connect_args={"ssl_context": False},
            future=True,
        )
        maker = sessionmaker(autocommit=False, autoflush=False, bind=worker_engine, future=True)
        _worker_sessionmakers.clear()  # credentials rotated: drop the old engine
        _worker_sessionmakers[key] = maker
    return maker
