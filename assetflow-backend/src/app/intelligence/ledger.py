"""Business data aggregation from the existing ledger and registers.

All money figures come from revenue_transactions / expense_transactions
(soft-deleted rows excluded), the same tables the Reports module uses, so
intelligence figures always reconcile with the P&L report.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.business import BusinessCategory, BusinessUnit, Property, Vehicle
from app.models.financial import Account, ExpenseTransaction, RentalTransaction, RevenueTransaction
from app.models.shop import Customer, Product, Supplier

# Cost classification (documented in docs/AI_BUSINESS_INTELLIGENCE.md).
# Direct costs vary with activity; everything else is treated as operating
# (largely fixed) cost. Used for gross profit and break-even analysis.
DIRECT_COST_CATEGORIES = frozenset({
    "inventory_purchase", "fuel", "spare_parts", "maintenance", "transport", "project_expense",
    "equipment", "materials", "labor", "transportation",
})


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_range(first: str, last: str) -> list[str]:
    """Inclusive list of YYYY-MM keys between two keys."""
    y, m = int(first[:4]), int(first[5:])
    ly, lm = int(last[:4]), int(last[5:])
    out = []
    while (y, m) <= (ly, lm):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def shift_month(key: str, delta: int) -> str:
    y, m = int(key[:4]), int(key[5:])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


@dataclass
class LedgerRow:
    kind: str  # "revenue" | "expense"
    txn_date: date
    amount: float
    category: str
    unit_id: str
    unit_name: str
    unit_type: str
    business_code: str
    business_name: str


@dataclass
class Ledger:
    """All live ledger rows plus register snapshots, loaded once per request."""

    rows: list[LedgerRow]
    as_of: date
    units: list[dict] = field(default_factory=list)
    accounts_balance: float = 0.0
    accounts: list[dict] = field(default_factory=list)
    receivables: float = 0.0
    receivable_count: int = 0
    payables: float = 0.0
    payable_count: int = 0
    inventory_value: float = 0.0
    low_stock: list[dict] = field(default_factory=list)
    properties: list[dict] = field(default_factory=list)
    vehicles: list[dict] = field(default_factory=list)
    outstanding_rent: float = 0.0

    # ---- coverage -------------------------------------------------------
    @property
    def revenue_rows(self) -> list[LedgerRow]:
        return [r for r in self.rows if r.kind == "revenue"]

    @property
    def expense_rows(self) -> list[LedgerRow]:
        return [r for r in self.rows if r.kind == "expense"]

    def coverage(self) -> dict:
        dates = [r.txn_date for r in self.rows]
        months = sorted({month_key(d) for d in dates})
        first = min(dates) if dates else None
        last = max(dates) if dates else None
        span = len(month_range(months[0], months[-1])) if months else 0
        return {
            "revenue_rows": len(self.revenue_rows),
            "expense_rows": len(self.expense_rows),
            "first_date": first.isoformat() if first else None,
            "last_date": last.isoformat() if last else None,
            "months_with_data": len(months),
            "months_spanned": span,
            "complete_months": len([m for m in months if m < month_key(self.as_of)]),
            "as_of": self.as_of.isoformat(),
            "source": "revenue_transactions, expense_transactions (deleted rows excluded)",
        }

    # ---- series ---------------------------------------------------------
    def monthly(self, kind: str | None = None, *, business_code: str | None = None, unit_id: str | None = None,
                categories: frozenset[str] | None = None, exclude_categories: frozenset[str] | None = None,
                include_current: bool = False) -> dict[str, float]:
        """Monthly totals (YYYY-MM -> amount), zero-filled between the first
        month with any ledger data and the last complete month."""
        sums: dict[str, float] = defaultdict(float)
        for r in self.rows:
            if kind and r.kind != kind:
                continue
            if business_code and r.business_code != business_code:
                continue
            if unit_id and r.unit_id != unit_id:
                continue
            if categories is not None and r.category not in categories:
                continue
            if exclude_categories is not None and r.category in exclude_categories:
                continue
            sums[month_key(r.txn_date)] += r.amount
        all_months = sorted({month_key(r.txn_date) for r in self.rows})
        if not all_months:
            return {}
        current = month_key(self.as_of)
        last = current if include_current else shift_month(current, -1)
        if all_months[0] > last:
            return {}
        return {m: round(sums.get(m, 0.0), 2) for m in month_range(all_months[0], last)}

    def total(self, kind: str, start: date | None = None, end: date | None = None, **filters) -> float:
        total = 0.0
        for r in self.rows:
            if r.kind != kind or (start and r.txn_date < start) or (end and r.txn_date > end):
                continue
            if filters.get("business_code") and r.business_code != filters["business_code"]:
                continue
            if filters.get("unit_id") and r.unit_id != filters["unit_id"]:
                continue
            if filters.get("categories") is not None and r.category not in filters["categories"]:
                continue
            total += r.amount
        return round(total, 2)

    def count(self, kind: str, start: date | None = None, end: date | None = None) -> int:
        return sum(1 for r in self.rows if r.kind == kind and (not start or r.txn_date >= start) and (not end or r.txn_date <= end))


def load_ledger(db: Session, as_of: date | None = None) -> Ledger:
    as_of = as_of or date.today()
    units = db.execute(
        select(BusinessUnit, BusinessCategory).join(BusinessCategory, BusinessCategory.id == BusinessUnit.category_id)
    ).all()
    unit_info = {
        u.id: {"id": str(u.id), "name": u.name, "unit_type": u.unit_type, "status": u.status,
               "business_code": c.code, "business_name": c.name, "category_code": c.code,
               "deleted": u.deleted_at is not None}
        for u, c in units
    }
    rows: list[LedgerRow] = []
    for kind, model in (("revenue", RevenueTransaction), ("expense", ExpenseTransaction)):
        for unit_id, txn_date, amount, category in db.execute(
            select(model.business_unit_id, model.txn_date, model.amount, model.category).where(
                model.deleted_at.is_(None), model.txn_date <= as_of)
        ).all():
            info = unit_info.get(unit_id, {"name": "Unknown unit", "unit_type": "unknown", "business_code": "UNKNOWN", "business_name": "Unknown"})
            rows.append(LedgerRow(kind, txn_date, float(amount), category or "other", str(unit_id), info["name"],
                                  info["unit_type"], info["business_code"], info["business_name"]))

    ledger = Ledger(rows=rows, as_of=as_of, units=[u for u in unit_info.values() if not u["deleted"]])

    accts = db.execute(select(Account)).scalars().all()
    ledger.accounts = [{"id": str(a.id), "name": a.name, "type": a.account_type, "status": a.status, "balance": float(a.current_balance or 0)} for a in accts]
    ledger.accounts_balance = round(sum(a["balance"] for a in ledger.accounts if a["status"] == "active"), 2)

    rec = db.execute(select(func.count(), func.coalesce(func.sum(Customer.outstanding_balance), 0)).where(Customer.outstanding_balance > 0)).one()
    ledger.receivable_count, ledger.receivables = int(rec[0]), float(rec[1])
    pay = db.execute(select(func.count(), func.coalesce(func.sum(Supplier.outstanding_payable), 0)).where(Supplier.outstanding_payable > 0)).one()
    ledger.payable_count, ledger.payables = int(pay[0]), float(pay[1])

    products = db.execute(select(Product).where(Product.deleted_at.is_(None))).scalars().all()
    ledger.inventory_value = round(sum(float(p.current_quantity or 0) * float(p.purchase_price or 0) for p in products), 2)
    ledger.low_stock = [
        {"id": str(p.id), "name": p.name, "quantity": float(p.current_quantity or 0), "min_level": float(p.min_stock_level or 0)}
        for p in products if float(p.current_quantity or 0) <= float(p.min_stock_level or 0)
    ]

    for p, u in db.execute(select(Property, BusinessUnit).join(BusinessUnit, BusinessUnit.id == Property.business_unit_id)
                           .where(BusinessUnit.deleted_at.is_(None))).all():
        ledger.properties.append({"id": str(p.id), "unit_id": str(u.id), "name": u.name, "monthly_rent": float(p.monthly_rent or 0), "status": p.status})
    outstanding = db.execute(select(func.coalesce(func.sum(RentalTransaction.amount_due - RentalTransaction.amount_paid), 0))
                             .where(RentalTransaction.amount_due > RentalTransaction.amount_paid)).scalar()
    ledger.outstanding_rent = float(outstanding or 0)

    for v, u, c in db.execute(select(Vehicle, BusinessUnit, BusinessCategory)
                              .join(BusinessUnit, BusinessUnit.id == Vehicle.business_unit_id)
                              .join(BusinessCategory, BusinessCategory.id == BusinessUnit.category_id)
                              .where(BusinessUnit.deleted_at.is_(None))).all():
        ledger.vehicles.append({
            "id": str(v.id), "unit_id": str(u.id), "name": u.name, "business_code": c.code, "status": v.status,
            "purchase_price": float(v.purchase_price) if v.purchase_price is not None else None,
            "current_value": float(v.current_value) if v.current_value is not None else None,
            "mileage": float(v.mileage or 0),
        })
    return ledger
