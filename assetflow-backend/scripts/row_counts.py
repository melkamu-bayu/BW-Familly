"""Writes per-table row counts (no data) to a JSON file; with --compare, fails
if any table has fewer rows than in the baseline (integrity check)."""
import json
import os
import sys

from sqlalchemy import create_engine, inspect, text

url = os.environ["DATABASE_URL"]
for legacy in ("postgres://", "postgresql://"):
    if url.startswith(legacy):
        url = "postgresql+psycopg2://" + url[len(legacy):]
engine = create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})
with engine.connect() as conn:
    counts = {t: conn.execute(text(f'SELECT count(*) FROM "{t}"')).scalar() for t in sorted(inspect(conn).get_table_names())}
    orphans = conn.execute(text(
        "SELECT count(*) FROM revenue_transactions r LEFT JOIN accounts a ON a.id = r.account_id WHERE a.id IS NULL"
    )).scalar()

if len(sys.argv) > 2 and sys.argv[1] == "--compare":
    base = json.load(open(sys.argv[2]))
    lost = {t: (n, counts.get(t, 0)) for t, n in base.items() if counts.get(t, 0) < n}
    for t in sorted(set(base) | set(counts)):
        print(f"{t:28s} {base.get(t, '-'):>6} -> {counts.get(t, '-'):>6}")
    print("orphaned revenue rows:", orphans)
    if lost or orphans:
        print("INTEGRITY FAILURE: rows lost", lost)
        sys.exit(2)
    print("Integrity OK: no table lost rows.")
else:
    json.dump(counts, open(sys.argv[1], "w"))
    print(json.dumps(counts))
