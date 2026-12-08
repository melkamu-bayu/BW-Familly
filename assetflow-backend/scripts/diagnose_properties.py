"""Read-only diagnosis of the rental-house endpoints against a database.

Runs the same code as GET /properties/{id}/dashboard and /rent-history for
every property inside a READ ONLY database session, validates the results
with the API response models, and prints failures with tracebacks. Prints
no tenant data and no credentials. Usage: DATABASE_URL=... python
scripts/diagnose_properties.py
"""
import os
import sys
import traceback

from pydantic import TypeAdapter
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
url = os.environ["DATABASE_URL"].replace("postgres://", "postgresql+psycopg2://", 1)
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
engine = create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})

import app.models  # noqa: E402,F401
from app.api.v1.properties import property_dashboard, rent_history  # noqa: E402
from app.models.business import BusinessUnit, Property  # noqa: E402
from app.models.financial import RentalTransaction  # noqa: E402
from app.schemas.property import PropertyDashboard, RentalTransactionOut  # noqa: E402

failures = 0
with Session(engine) as db:
    props = db.execute(select(Property)).scalars().all()
    print(f"{len(props)} properties")
    for p in props:
        unit = db.get(BusinessUnit, p.business_unit_id)
        rows = db.execute(select(RentalTransaction).where(RentalTransaction.property_id == p.id)).scalars().all()
        label = unit.name if unit else f"<no business unit {p.business_unit_id}>"
        print(f"\n== {label} (property {p.id})")
        print(f"   unit_found={unit is not None} unit_active={getattr(unit, 'is_active', None)} monthly_rent={p.monthly_rent!r} "
              f"status={p.status!r} rooms={p.rooms!r} type={p.property_type!r} rent_rows={len(rows)}")
        for r in rows[:5]:
            print(f"   row period={r.period_month!r} due={r.amount_due!r} paid={r.amount_paid!r} status={r.status!r} "
                  f"tenant_set={r.tenant_id is not None}")
        for name, call, model in (
            ("dashboard", lambda: property_dashboard(p.id, db, None), TypeAdapter(PropertyDashboard)),
            ("rent-history", lambda: rent_history(p.id, db, None), TypeAdapter(list[RentalTransactionOut])),
        ):
            try:
                out = call()
                model.validate_python(out, from_attributes=True)
                print(f"   {name}: OK")
            except Exception:  # noqa: BLE001
                failures += 1
                print(f"   {name}: FAILED")
                traceback.print_exc(limit=6, file=sys.stdout)
            db.rollback()
print(f"\n{failures} failing endpoint call(s)")
