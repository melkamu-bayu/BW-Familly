#!/bin/sh
# Single-service start (EthioDeploy / any Docker host):
#   migrate -> one-time import (if SOURCE_DATABASE_URL) -> seed -> serve.
set -e

if [ -z "$DATABASE_URL" ]; then
  echo "FATAL: DATABASE_URL is not set (add a PostgreSQL database to the project)." >&2
  exit 1
fi
if [ -z "$JWT_SECRET_KEY" ]; then
  echo "FATAL: JWT_SECRET_KEY is not set (>= 32 random characters)." >&2
  exit 1
fi

echo "== migrations =="
alembic upgrade head

echo "== one-time data import =="
python scripts/import_from_database.py

echo "== seed (create-only) =="
python -m app.seed || echo "WARNING: seed did not complete (see message above); continuing."

echo "== serving on port ${PORT:-8000} =="
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips '*' --workers 1 --timeout-keep-alive 30
