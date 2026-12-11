"""Adopt a database whose schema was created outside the committed history.

Production Neon reports alembic revision ``d9655a10e45b``, which was never
committed. A read-only inspection (scripts/inspect_schema.py) showed its
schema is exactly migration 0001 plus nothing else. This script re-labels it
as 0001 so ``alembic upgrade head`` can apply 0002 -- but ONLY after proving,
inside the same transaction, that:

  * the recorded revision is the expected unknown one (or already 0001/0002);
  * every difference between the live schema and the current models is one
    that migration 0002 itself creates, or a known-harmless variant
    (users.email uniqueness via a unique index instead of a constraint,
    nullability strictness).

Anything else aborts with exit code 2 and changes nothing. Only the single
row in ``alembic_version`` is ever written. Never prints data or secrets.
"""
import argparse
import os
import sys

from sqlalchemy import create_engine, text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import app.models  # noqa: E402,F401
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from app.core.database import Base  # noqa: E402

UNRECORDED_REVISION = "d9655a10e45b"

# Exactly what migration 0002 adds.
ALLOWED_0002 = {
    ("add_column", "users", "failed_login_attempts"),
    ("add_column", "users", "locked_until"),
    ("add_column", "users", "pin_failed_attempts"),
    ("add_column", "users", "pin_locked_until"),
    ("add_column", "users", "password_changed_at"),
    ("add_column", "project_transactions", "idempotency_key"),
    ("add_constraint", "project_transactions", "idempotency_key"),
    ("add_index", "revenue_transactions", "idx_revenue_created_at"),
    ("add_index", "expense_transactions", "idx_expense_created_at"),
    ("add_index", "audit_logs", "idx_audit_created_at"),
}
# users.email: live DB has UNIQUE INDEX ix_users_email; models declare a
# unique constraint + plain index. Both enforce uniqueness.
ALLOWED_HARMLESS = {
    ("remove_index", "users", "ix_users_email"),
    ("add_index", "users", "ix_users_email"),
    ("add_constraint", "users", "email"),
    # address is unbounded VARCHAR vs TEXT depending on how the table was
    # created; identical storage and semantics in PostgreSQL.
    ("modify_type", "customers", "address"),
    ("modify_type", "suppliers", "address"),
}


def classify(diff) -> tuple:
    if isinstance(diff, list):  # column modifications
        return (diff[0][0], diff[0][2], diff[0][3])
    kind = diff[0]
    if kind == "add_column":
        return (kind, diff[2], diff[3].name)
    if kind in ("add_index", "remove_index"):
        return (kind, diff[1].table.name, diff[1].name)
    if kind in ("add_constraint", "remove_constraint"):
        c = diff[1]
        return (kind, c.table.name, ",".join(col.name for col in c.columns))
    return (kind, str(diff)[:120], "")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="write the alembic_version re-label")
    args = parser.parse_args()

    url = os.environ["DATABASE_URL"]
    for legacy in ("postgres://", "postgresql://"):
        if url.startswith(legacy):
            url = "postgresql+psycopg2://" + url[len(legacy):]
    engine = create_engine(url)

    with engine.begin() as conn:
        versions = [r[0] for r in conn.execute(text("SELECT version_num FROM alembic_version"))]
        print("recorded revision:", versions)
        if versions in (["0001"], ["0002"], ["0003"], ["0004"], ["0005"], ["0006"], ["0007"], ["0008"]):
            print("Already on committed history; nothing to adopt.")
            return 0
        if versions != [UNRECORDED_REVISION]:
            print(f"ABORT: unexpected revision {versions}")
            return 2

        unexpected = []
        for d in compare_metadata(MigrationContext.configure(conn), Base.metadata):
            key = classify(d)
            if key[0] == "modify_nullable" or key in ALLOWED_0002 or key in ALLOWED_HARMLESS:
                continue
            unexpected.append(key)
        if unexpected:
            print("ABORT: schema differs from 0001 in ways 0002 does not cover:")
            for u in unexpected:
                print("  ", u)
            return 2
        print("Schema verified: identical to 0001 apart from what 0002 adds.")

        if not args.apply:
            print("Dry run: no changes made.")
            return 0
        updated = conn.execute(
            text("UPDATE alembic_version SET version_num = '0001' WHERE version_num = :v"),
            {"v": UNRECORDED_REVISION},
        ).rowcount
        if updated != 1:
            raise SystemExit("ABORT: expected to relabel exactly one row")
        print("Re-labelled revision d9655a10e45b -> 0001.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
