#!/bin/sh
# Container start: apply migrations, run the idempotent seed, start the API.
#   - `alembic upgrade head` is a no-op when the schema is current.
#   - `app.seed` only creates missing rows; it never modifies or deletes data.
set -e

echo "== Running database migrations =="
alembic upgrade head

echo "== Seeding initial data (idempotent, non-destructive) =="
python -m app.seed

echo "== Starting server =="
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers
