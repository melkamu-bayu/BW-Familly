"""Read-only production schema inspection.

Prints table/column/index structure, the alembic version and row counts,
and compares them with the SQLAlchemy models. Never prints row data or
credentials. The session is forced READ ONLY at the database level.
"""
import os
import sys

from sqlalchemy import create_engine, inspect, text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

url = os.environ["DATABASE_URL"]
for legacy in ("postgres://", "postgresql://"):
    if url.startswith(legacy):
        url = "postgresql+psycopg2://" + url[len(legacy):]
engine = create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})

import app.models  # noqa: E402,F401
from app.core.database import Base  # noqa: E402
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402

with engine.connect() as conn:
    assert conn.execute(text("SHOW transaction_read_only")).scalar() == "on"
    print("server:", conn.execute(text("SHOW server_version")).scalar())
    print("connected as role:", conn.execute(text("SELECT current_user")).scalar())
    print("table owners:", [tuple(r) for r in conn.execute(text(
        "SELECT tableowner, count(*) FROM pg_tables WHERE schemaname = 'public' GROUP BY 1"))])
    print("member of assetflow_owner:", conn.execute(text(
        "SELECT pg_has_role(current_user, 'assetflow_owner', 'MEMBER')")).scalar())
    print("can create in public:", conn.execute(text("SELECT has_schema_privilege('public', 'CREATE')")).scalar())
    try:
        print("alembic_version:", [r[0] for r in conn.execute(text("SELECT version_num FROM alembic_version"))])
    except Exception as e:  # noqa: BLE001
        print("alembic_version: <missing>", type(e).__name__)
        conn.rollback()
    insp = inspect(conn)
    tables = sorted(insp.get_table_names())
    print(f"\n== {len(tables)} tables ==")
    for t in tables:
        n = conn.execute(text(f'SELECT count(*) FROM "{t}"')).scalar()
        cols = ", ".join(f"{c['name']}:{str(c['type'])}{'' if c['nullable'] else '!'}" for c in insp.get_columns(t))
        print(f"- {t} ({n} rows): {cols}")
        for ix in insp.get_indexes(t):
            print(f"    index {ix['name']} {ix['column_names']} unique={ix['unique']}")
        for uc in insp.get_unique_constraints(t):
            print(f"    unique {uc['name']} {uc['column_names']}")
    print("\n== differences: database vs current models (excluding nullability) ==")
    diffs = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    shown = 0
    for d in diffs:
        flat = d if isinstance(d, tuple) else d[0]
        if isinstance(d, list) and d and d[0][0] == "modify_nullable":
            continue
        print(" ", str(flat)[:300])
        shown += 1
    print("total non-nullability differences:", shown)
    conn.rollback()
