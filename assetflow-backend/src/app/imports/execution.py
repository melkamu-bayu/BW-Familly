"""Applies a validated import inside ONE database transaction.

Each record runs in a SAVEPOINT. In Strict mode any problem rolls back the
whole import; otherwise a record that fails is rolled back on its own and
reported, and the rest is committed. An unexpected error always rolls back the
whole import. Records are written through the same services as manual entry
(ledger_service / shop_service), so ledger, stock, balances and audit log stay
consistent and nothing is double counted.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.imports.specs import Spec
from app.imports.validation import idempotency_key, trade_idempotency_key
from app.models.financial import ExpenseTransaction, RevenueTransaction
from app.models.imports import ImportBatch
from app.models.shop import Customer, InventoryTransaction, Product, ProductCategory, Supplier
from app.schemas.shop import PurchaseCreate, PurchaseItemIn, SaleCreate, SaleItemIn
from app.services.audit_service import log_action
from app.services.financial_calculator import recompute_account_balance
from app.services.ledger_service import record_expense, record_revenue
from app.services.shop_service import get_shop_unit, record_purchase, record_sale

log = logging.getLogger("assetflow.imports")
NIL = uuid.UUID(int=0)   # account placeholder for unpaid sales/purchases (never used unless paid)


class StrictAbort(Exception):
    pass


class _Ctx:
    def __init__(self, db: Session, user_id, batch: ImportBatch):
        self.db, self.user_id, self.batch = db, user_id, batch
        self.accounts: set[uuid.UUID] = set()
        self._customers: dict[str, uuid.UUID] = {}
        self._suppliers: dict[str, uuid.UUID] = {}
        self._categories: dict[str, uuid.UUID] = {}
        self.created_parties = {"customers": [], "suppliers": [], "categories": []}

    def _get_or_create(self, model, cache, name: str, kind: str, **extra) -> uuid.UUID:
        key = name.strip().lower()
        if key in cache:
            return cache[key]
        obj = self.db.execute(select(model).where(func.lower(func.trim(model.name)) == key)).scalars().first()
        if obj is None:
            obj = model(name=name.strip(), **{k: v for k, v in extra.items() if v})
            self.db.add(obj)
            self.db.flush()
            self.created_parties[kind].append(obj.name)
            log_action(self.db, user_id=self.user_id, entity_type=kind[:-1] if kind != "categories" else "product_category", entity_id=obj.id,
                       action="create", new_value={"name": obj.name, "source": f"import {self.batch.id}"})
        cache[key] = obj.id
        return obj.id

    def checkpoint(self):
        return {k: len(v) for k, v in self.created_parties.items()}

    def forget(self, snapshot):
        """After a savepoint rollback: rows created inside it are gone, so drop the caches."""
        self._customers.clear()
        self._suppliers.clear()
        self._categories.clear()
        for k, n in snapshot.items():
            del self.created_parties[k][n:]

    def customer(self, name, phone=None):
        return self._get_or_create(Customer, self._customers, name, "customers", phone=phone) if name else None

    def supplier(self, name, phone=None):
        return self._get_or_create(Supplier, self._suppliers, name, "suppliers", phone=phone) if name else None

    def category(self, name):
        return self._get_or_create(ProductCategory, self._categories, name, "categories") if name else None


def _ledger_fields(spec: Spec, f: dict, ctx: _Ctx) -> dict:
    common = dict(
        business_unit_id=uuid.UUID(f["business_unit_id"]), account_id=uuid.UUID(f["account_id"]), category=f["category"],
        description=f["description"], amount=Decimal(f["amount"]), currency=f["currency"], payment_method=f["payment_method"],
        payment_status=f["payment_status"], reference_number=f["reference"], txn_date=date.fromisoformat(f["txn_date"]),
    )
    if spec.key == "revenue":
        common["customer_id"] = ctx.customer(f["party_name"])
    else:
        common["supplier_id"] = ctx.supplier(f["party_name"])
        common["invoice_number"] = f["invoice_number"]
    return common


def _apply_ledger(spec: Spec, rec: dict, action: str, ctx: _Ctx) -> str:
    f = rec["fields"]
    fields = _ledger_fields(spec, f, ctx)
    if action == "create":
        fn = record_revenue if spec.key == "revenue" else record_expense
        txn = fn(ctx.db, user_id=ctx.user_id, recompute_balance=False, idempotency_key=idempotency_key(spec.key, f["reference"]), **fields)
        ctx.accounts.add(fields["account_id"])
        return str(txn.id)
    Model = RevenueTransaction if spec.key == "revenue" else ExpenseTransaction
    txn = ctx.db.get(Model, uuid.UUID(rec["existing_id"]))
    if txn is None or txn.deleted_at is not None:
        raise HTTPException(409, "The matching record no longer exists")
    previous = {k: str(getattr(txn, k)) for k in fields}
    changed = {k: v for k, v in fields.items() if str(getattr(txn, k)) != str(v)}
    if not changed:
        return str(txn.id)
    ctx.accounts.add(txn.account_id)
    for k, v in changed.items():
        setattr(txn, k, v)
    ctx.accounts.add(fields["account_id"])
    log_action(ctx.db, user_id=ctx.user_id, entity_type=f"{spec.key}_transaction", entity_id=txn.id, action="update",
               previous_value={k: previous[k] for k in changed}, new_value={**{k: str(v) for k, v in changed.items()}, "source": f"import {ctx.batch.id}"})
    return str(txn.id)


def _apply_product(rec: dict, action: str, ctx: _Ctx) -> str:
    f = rec["fields"]
    db = ctx.db
    values = dict(name=f["name"], unit=f["unit"], purchase_price=Decimal(f["purchase_price"]), selling_price=Decimal(f["selling_price"]))
    if f["category"]:
        values["category_id"] = ctx.category(f["category"])
    if f["min_stock"] is not None:
        values["min_stock_level"] = Decimal(f["min_stock"])
    if f["barcode"]:
        values["barcode"] = f["barcode"]
    if f["location"]:
        values["warehouse_location"] = f["location"]
    if action == "create":
        shop = get_shop_unit(db)
        p = Product(business_unit_id=shop.id, sku=f["sku"], current_quantity=0, **{"min_stock_level": 0, **values})
        db.add(p)
        db.flush()
        log_action(db, user_id=ctx.user_id, entity_type="product", entity_id=p.id, action="create",
                   new_value={"name": p.name, "sku": p.sku, "source": f"import {ctx.batch.id}"})
        qty = Decimal(f["initial_stock"]) if f["initial_stock"] else Decimal(0)
        if qty > 0:
            p.current_quantity = qty
            db.add(InventoryTransaction(product_id=p.id, txn_type="adjustment", reference_id=ctx.batch.id,
                                        quantity_change=qty, resulting_quantity=qty))
            log_action(db, user_id=ctx.user_id, entity_type="product", entity_id=p.id, action="stock_adjustment",
                       new_value={"quantity_change": str(qty), "reason": "opening stock (bulk import)", "batch": str(ctx.batch.id)})
        return str(p.id)
    p = db.get(Product, uuid.UUID(rec["existing_id"]))
    if p is None or p.deleted_at is not None:
        raise HTTPException(409, "The matching product no longer exists")
    changed = {k: v for k, v in values.items() if str(getattr(p, k)) != str(v)}
    if changed:
        previous = {k: str(getattr(p, k)) for k in changed}
        for k, v in changed.items():
            setattr(p, k, v)
        log_action(db, user_id=ctx.user_id, entity_type="product", entity_id=p.id, action="update",
                   previous_value=previous, new_value={**{k: str(v) for k, v in changed.items()}, "source": f"import {ctx.batch.id}"})
    return str(p.id)


def _apply_trade(spec: Spec, rec: dict, ctx: _Ctx) -> str:
    f = rec["fields"]
    account = uuid.UUID(f["account_id"]) if f["account_id"] else NIL
    if spec.key == "sale":
        payload = SaleCreate(
            invoice_number=f["invoice_number"], customer_id=ctx.customer(f["party_name"], f["party_phone"]), account_id=account,
            items=[SaleItemIn(product_id=uuid.UUID(ln["product_id"]), quantity=float(ln["quantity"]), unit_price=float(ln["unit_price"])) for ln in f["lines"]],
            discount=float(f["discount"]), payment_method=f["payment_method"], payment_status=f["payment_status"],
            sale_date=date.fromisoformat(f["date"]), idempotency_key=trade_idempotency_key("sale", f["invoice_number"]))
        obj = record_sale(ctx.db, payload, ctx.user_id)
    else:
        payload = PurchaseCreate(
            invoice_number=f["invoice_number"], supplier_id=ctx.supplier(f["party_name"], f["party_phone"]), account_id=account,
            items=[PurchaseItemIn(product_id=uuid.UUID(ln["product_id"]), quantity=float(ln["quantity"]), unit_price=float(ln["unit_price"])) for ln in f["lines"]],
            payment_status=f["payment_status"], purchase_date=date.fromisoformat(f["date"]),
            idempotency_key=trade_idempotency_key("purchase", f["invoice_number"]))
        obj = record_purchase(ctx.db, payload, ctx.user_id)
    return str(obj.id)


def execute(db: Session, spec: Spec, batch: ImportBatch, records: list[dict], mode: str, user_id) -> dict:
    ctx = _Ctx(db, user_id, batch)
    outcome = {"created": 0, "updated": 0, "skipped": 0, "failed": 0}
    per_record: list[dict] = []
    if mode == "strict":
        bad = [r for r in records if r["status"] != "new"]
        if bad:
            return {"status": "rejected", **outcome, "failed": len(records),
                    "message": f"Strict mode: nothing imported because {sum(1 for r in bad if r['status'] == 'invalid')} record(s) are invalid "
                               f"and {sum(1 for r in bad if r['status'] == 'existing')} already exist.",
                    "records": []}
    try:
        for rec in records:
            entry = {"label": rec["label"], "rows": rec["rows"]}
            if rec["status"] == "invalid":
                entry.update(outcome="failed", message="Invalid row(s); see the error report")
                outcome["failed"] += 1
                per_record.append(entry)
                continue
            if rec["status"] == "existing":
                if mode == "skip_duplicates":
                    entry.update(outcome="skipped", message="Already exists")
                    outcome["skipped"] += 1
                    per_record.append(entry)
                    continue
                if mode != "update":
                    entry.update(outcome="failed", message="Already exists (choose Skip duplicates or Update existing)")
                    outcome["failed"] += 1
                    per_record.append(entry)
                    continue
            action = "update" if rec["status"] == "existing" else "create"
            snap = ctx.checkpoint()
            sp = db.begin_nested()
            try:
                if spec.key in ("revenue", "expense"):
                    rid = _apply_ledger(spec, rec, action, ctx)
                elif spec.key == "product":
                    rid = _apply_product(rec, action, ctx)
                else:
                    rid = _apply_trade(spec, rec, ctx)
                sp.commit()
                outcome["created" if action == "create" else "updated"] += 1
                entry.update(outcome="created" if action == "create" else "updated", id=rid)
            except HTTPException as e:
                sp.rollback()
                ctx.forget(snap)
                if mode == "strict":
                    raise StrictAbort(f"{rec['label']}: {e.detail}") from None
                outcome["failed"] += 1
                entry.update(outcome="failed", message=str(e.detail))
            per_record.append(entry)
        for acc in ctx.accounts:
            recompute_account_balance(db, acc)
    except StrictAbort as e:
        db.rollback()
        return {"status": "rejected", "created": 0, "updated": 0, "skipped": 0, "failed": len(records),
                "message": f"Strict mode: nothing imported ({e}).", "records": []}
    status = "completed" if outcome["failed"] == 0 else ("failed" if outcome["created"] + outcome["updated"] + outcome["skipped"] == 0 else "partially_completed")
    return {"status": status, **outcome, "records": per_record, "created_parties": ctx.created_parties,
            "accounts_recomputed": len(ctx.accounts), "finished_at": datetime.now(timezone.utc).isoformat()}
