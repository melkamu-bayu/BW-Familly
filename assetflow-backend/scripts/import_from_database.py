"""One-time copy of all AssetFlow data from another PostgreSQL database
(e.g. the old Neon production DB) into the current DATABASE_URL.

Runs only when SOURCE_DATABASE_URL is set AND the target has no users yet,
so it is safe to leave in the start command: after the first successful
import it does nothing. Both databases must be on the same schema revision.
Rows are inserted with ON CONFLICT DO NOTHING (never overwrites, never
deletes). Prints table names and counts only -- never data or credentials.
"""
import os
import sys

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.dialects.postgresql import insert

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import app.models  # noqa: E402,F401
from app.core.config import settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.models.identity import User  # noqa: E402


def _normalize(url: str) -> str:
    for legacy in ("postgres://", "postgresql://"):
        if url.startswith(legacy):
            return "postgresql+psycopg2://" + url[len(legacy):]
    return url


def main() -> int:
    source_url = os.environ.get("SOURCE_DATABASE_URL")
    if not source_url:
        print("import: SOURCE_DATABASE_URL not set; skipping")
        return 0
    target = create_engine(settings.DATABASE_URL)
    with target.connect() as conn:
        if conn.execute(select(func.count()).select_from(User)).scalar() > 0:
            print("import: target already has users; skipping (already imported)")
            return 0

    source = create_engine(
        _normalize(source_url), connect_args={"options": "-c default_transaction_read_only=on"}
    )
    with source.connect() as src:
        src_rev = src.execute(text("SELECT version_num FROM alembic_version")).scalar()
    with target.connect() as conn:
        tgt_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    if src_rev != tgt_rev:
        print(f"import: ABORT schema mismatch source={src_rev} target={tgt_rev}")
        return 2

    total = 0
    with source.connect() as src, target.begin() as dst:
        for table in Base.metadata.sorted_tables:  # parents before children
            rows = [dict(r._mapping) for r in src.execute(select(table))]
            if rows:
                for i in range(0, len(rows), 500):
                    dst.execute(insert(table).values(rows[i:i + 500]).on_conflict_do_nothing())
            print(f"import: {table.name}: {len(rows)}")
            total += len(rows)
    print(f"import: done, {total} rows copied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
