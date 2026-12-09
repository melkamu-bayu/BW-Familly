"""Row normalisation and business validation for imports.

Produces, without writing anything:
- records: what would be imported (one per row, or one per invoice for
  sales/purchases), each `new`, `existing` (already in the database) or
  `invalid`;
- issues: row-level errors and warnings (row, column, message);
- summary: counts, financial totals, account and inventory impact.
"""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.imports.parsing import parse_date
from app.imports.specs import STATIC_LISTS, Spec
from app.models.business import BusinessUnit
from app.models.financial import Account, ExpenseTransaction, RevenueTransaction
from app.models.shop import Customer, Product, ProductCategory, Purchase, Sale, Supplier

IMPORT_NAMESPACE = uuid.UUID("6f1d3c52-6a39-4f0e-9a51-0d6f1f2b7c11")
SKU_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_./]*$")


def idempotency_key(kind: str, reference: str) -> uuid.UUID:
    """Same reference => same key, so re-uploading a file can never create a second copy."""
    return uuid.uuid5(IMPORT_NAMESPACE, f"{kind}:{reference.strip().lower()}")


def trade_idempotency_key(kind: str, invoice: str) -> uuid.UUID:
    return uuid.uuid5(IMPORT_NAMESPACE, f"{kind}-ledger:{invoice.strip().lower()}")


@dataclass
class Result:
    records: list[dict] = field(default_factory=list)
    issues: list[dict] = field(default_factory=list)
    summary: dict = field(default_factory=dict)


class _Row:
    def __init__(self, spec: Spec, rownum: int, values: dict, issues: list[dict]):
        self.spec, self.n, self.v, self.issues, self.ok = spec, rownum, values, issues, True

    def err(self, key: str | None, msg: str):
        self.ok = False
        self.issues.append({"row": self.n, "column": self.spec.column(key).header if key else None, "severity": "error", "message": msg})

    def warn(self, key: str | None, msg: str):
        self.issues.append({"row": self.n, "column": self.spec.column(key).header if key else None, "severity": "warning", "message": msg})

    def raw(self, key):
        return self.v.get(key)

    def text(self, key, required=None):
        col = self.spec.column(key)
        v = self.v.get(key)
        if v is None:
            if required if required is not None else col.required:
                self.err(key, f"{col.header} is required")
            return None
        s = str(v).strip()
        if isinstance(v, float) and v.is_integer():
            s = str(int(v))
        if col.max_len and len(s) > col.max_len:
            self.err(key, f"{col.header} is longer than {col.max_len} characters")
            return None
        return s

    def number(self, key, places: int, positive: bool, required=None) -> Decimal | None:
        col = self.spec.column(key)
        v = self.v.get(key)
        if v is None:
            if required if required is not None else col.required:
                self.err(key, f"{col.header} is required")
            return None
        try:
            if isinstance(v, bool):
                raise InvalidOperation
            d = Decimal(str(v).replace(",", "").replace(" ", "")) if isinstance(v, str) else Decimal(repr(v)) if isinstance(v, float) else Decimal(v)
        except (InvalidOperation, ValueError):
            self.err(key, f"Invalid {'amount' if col.kind == 'money' else 'number'}")
            return None
        if not d.is_finite():
            self.err(key, "Invalid number")
            return None
        q = Decimal(1).scaleb(-places)
        rounded = d.quantize(q, rounding=ROUND_HALF_UP)
        if abs(rounded - d) > Decimal("1e-9"):
            self.err(key, f"{col.header} has more than {places} decimals")
            return None
        if d < 0 or (positive and d == 0):
            self.err(key, f"{col.header} must be {'greater than 0' if positive else 'zero or more'}")
            return None
        if rounded >= Decimal("1e13"):
            self.err(key, f"{col.header} is too large")
            return None
        return rounded

    def day(self, key) -> date | None:
        col = self.spec.column(key)
        v = self.v.get(key)
        if v is None:
            if col.required:
                self.err(key, f"{col.header} is required")
            return None
        try:
            d = parse_date(v)
        except (ValueError, TypeError, OverflowError):
            self.err(key, "Invalid date (use YYYY-MM-DD)")
            return None
        if d > date.today():
            self.err(key, "Date is in the future")
            return None
        if d.year < 2000:
            self.err(key, "Date is before 2000; check the value")
            return None
        return d

    def choice(self, key, default=None):
        col = self.spec.column(key)
        v = self.text(key)
        if v is None:
            return default
        val = v.strip().lower().replace(" ", "_")
        allowed = STATIC_LISTS[col.choices_from]
        if val not in allowed:
            self.err(key, f"'{v}' is not a valid {col.header.lower()} (allowed: {', '.join(allowed)})")
            return None
        return val


class Lookups:
    def __init__(self, db: Session):
        self.units = {u.name.strip().lower(): u for u in db.execute(select(BusinessUnit).where(BusinessUnit.deleted_at.is_(None))).scalars()}
        self.accounts = {a.name.strip().lower(): a for a in db.execute(select(Account)).scalars()}
        self.products = {}
        self.deleted_skus = set()
        for p in db.execute(select(Product).where(Product.sku.is_not(None))).scalars():
            (self.deleted_skus.add(p.sku.lower()) if p.deleted_at is not None else self.products.__setitem__(p.sku.lower(), p))
        self.customers = {c.name.strip().lower(): c for c in db.execute(select(Customer)).scalars()}
        self.suppliers = {s.name.strip().lower(): s for s in db.execute(select(Supplier)).scalars()}
        self.categories = {c.name.strip().lower(): c for c in db.execute(select(ProductCategory)).scalars()}
        shop = db.execute(select(BusinessUnit).where(BusinessUnit.unit_type == "shop")).scalar_one_or_none()
        self.shop_unit = shop

    def account(self, row: _Row, key: str, required: bool, currency: str | None = None):
        name = row.text(key, required=required)
        if name is None:
            return None
        acc = self.accounts.get(name.lower())
        if acc is None:
            row.err(key, f"Account '{name}' not found")
            return None
        if acc.status != "active":
            row.err(key, f"Account '{name}' is inactive")
            return None
        if currency and acc.currency != currency:
            row.err("currency", f"Currency {currency} does not match the account currency {acc.currency}")
            return None
        return acc


def _merge_notes(desc: str | None, notes: str | None) -> str | None:
    if notes:
        return f"{desc}\nNotes: {notes}" if desc else f"Notes: {notes}"
    return desc


def _ledger(spec: Spec, db: Session, rows, lk: Lookups, res: Result):
    kind = spec.key
    Model = RevenueTransaction if kind == "revenue" else ExpenseTransaction
    refs = [str(v.get("reference")).strip() for _, v in rows if v.get("reference") is not None]
    keys = {idempotency_key(kind, r): r for r in refs}
    existing_by_key = {}
    if keys:
        for t in db.execute(select(Model).where(Model.idempotency_key.in_(list(keys)))).scalars():
            existing_by_key[t.idempotency_key] = t
    lower_refs = {r.lower() for r in refs}
    existing_by_ref = {}
    if lower_refs:
        for t in db.execute(select(Model).where(func.lower(Model.reference_number).in_(lower_refs), Model.deleted_at.is_(None))).scalars():
            existing_by_ref.setdefault(t.reference_number.lower(), t)
    seen: dict[str, int] = {}
    status_key = "revenue_statuses" if kind == "revenue" else "expense_statuses"
    for n, values in rows:
        r = _Row(spec, n, values, res.issues)
        d = r.day("txn_date")
        ref = r.text("reference")
        cat = r.choice("category")
        desc = _merge_notes(r.text("description"), r.text("notes"))
        party_key = "customer" if kind == "revenue" else "supplier"
        party = r.text(party_key)
        unit_name = r.text("business_unit")
        unit = lk.units.get(unit_name.lower()) if unit_name else None
        if unit_name and unit is None:
            r.err("business_unit", f"Business unit '{unit_name}' not found")
        currency = (r.choice("currency") or "ETB").upper()
        acc = lk.account(r, "account", True, currency)
        amount = r.number("amount", 2, True)
        method = r.choice("payment_method")
        status = r.choice("payment_status", STATIC_LISTS[status_key][0])
        invoice = r.text("invoice_number") if kind == "expense" else None
        if kind == "revenue" and cat == "product_sales":
            r.warn("category", "Shop sales imported here record revenue only; use the Sales import to also reduce stock.")
        existing = None
        if ref:
            low = ref.lower()
            if low in seen:
                r.err("reference", f"Duplicate reference in this file (also on row {seen[low]})")
            else:
                seen[low] = n
            k = idempotency_key(kind, ref)
            ex = existing_by_key.get(k)
            if ex is not None and ex.deleted_at is not None:
                r.err("reference", "This reference belonged to a transaction that was deleted; use a new reference")
            elif ex is not None:
                existing = ex
            elif low in existing_by_ref:
                existing = existing_by_ref[low]
        fields = None
        if r.ok:
            parties = lk.customers if kind == "revenue" else lk.suppliers
            known = parties.get(party.lower()) if party else None
            fields = {
                "txn_date": d.isoformat(), "reference": ref, "category": cat, "description": desc,
                "party_name": party, "party_id": str(known.id) if known else None,
                "business_unit_id": str(unit.id), "business_unit": unit.name, "account_id": str(acc.id), "account": acc.name,
                "amount": str(amount), "currency": currency, "payment_method": method, "payment_status": status,
                "invoice_number": invoice,
            }
        res.records.append({
            "rows": [n], "status": "invalid" if not r.ok else ("existing" if existing else "new"),
            "existing_id": str(existing.id) if existing is not None else None, "fields": fields,
            "label": ref or f"row {n}",
        })


def _product(spec: Spec, db: Session, rows, lk: Lookups, res: Result):
    seen: dict[str, int] = {}
    if lk.shop_unit is None:
        res.issues.append({"row": None, "column": None, "severity": "error", "message": "The shop business unit has not been set up; products cannot be imported."})
    for n, values in rows:
        r = _Row(spec, n, values, res.issues)
        sku = r.text("sku")
        if sku and not SKU_RE.match(sku):
            r.err("sku", "SKU may only contain letters, digits and - _ . /")
        name = r.text("name")
        cat = r.text("category")
        unit = r.choice("unit")
        pp = r.number("purchase_price", 2, False)
        sp = r.number("selling_price", 2, False)
        init = r.number("initial_stock", 3, False, required=False)
        mn = r.number("min_stock", 3, False, required=False)
        barcode = r.text("barcode")
        loc = r.text("location")
        existing = None
        if sku:
            low = sku.lower()
            if low in seen:
                r.err("sku", f"Duplicate SKU in this file (also on row {seen[low]})")
            else:
                seen[low] = n
            if low in lk.deleted_skus and low not in lk.products:
                r.err("sku", "This SKU belonged to a deleted product; use a different SKU")
            existing = lk.products.get(low)
        if pp is not None and sp is not None and sp < pp:
            r.warn("selling_price", "Selling price is below the purchase price")
        if existing is not None and init not in (None, Decimal(0)):
            r.warn("initial_stock", "Ignored for an existing product: stock only changes through purchases, sales and adjustments")
        if lk.shop_unit is None:
            r.ok = False
        fields = None
        if r.ok:
            fields = {"sku": sku, "name": name, "category": cat, "unit": unit, "purchase_price": str(pp), "selling_price": str(sp),
                      "initial_stock": str(init) if init is not None and existing is None else None,
                      "min_stock": str(mn) if mn is not None else None, "barcode": barcode, "location": loc}
            if existing is not None:
                fields["current"] = {"name": existing.name, "purchase_price": str(existing.purchase_price), "selling_price": str(existing.selling_price),
                                     "current_quantity": str(existing.current_quantity)}
        res.records.append({"rows": [n], "status": "invalid" if not r.ok else ("existing" if existing else "new"),
                            "existing_id": str(existing.id) if existing else None, "fields": fields, "label": sku or f"row {n}"})


def _trade(spec: Spec, db: Session, rows, lk: Lookups, res: Result):
    is_sale = spec.key == "sale"
    party_key = "customer" if is_sale else "supplier"
    phone_key = "customer_phone" if is_sale else "supplier_phone"
    groups: dict[str, list[_Row]] = defaultdict(list)
    order: list[str] = []
    parsed: dict[int, dict] = {}
    if lk.shop_unit is None:
        res.issues.append({"row": None, "column": None, "severity": "error", "message": "The shop business unit has not been set up."})
    for n, values in rows:
        r = _Row(spec, n, values, res.issues)
        inv = r.text("invoice_number")
        line = {
            "date": r.day("date"), "party": r.text(party_key), "phone": r.text(phone_key),
            "sku": r.text("sku"), "product_name": r.text("product_name"),
            "quantity": r.number("quantity", 3, True), "unit_price": r.number("unit_price", 2, False),
            "discount": r.number("discount", 2, False, required=False) if is_sale else None,
            "status": r.choice("payment_status"), "method": r.choice("payment_method") if is_sale else None,
            "account": r.text("account", required=False),
        }
        if line["sku"]:
            p = lk.products.get(line["sku"].lower())
            if p is None:
                r.err("sku", f"Product '{line['sku']}' not found (import Products first)")
            else:
                line["product"] = p
                if line["product_name"] and line["product_name"].strip().lower() != p.name.strip().lower():
                    r.warn("product_name", f"Name differs from the product's name '{p.name}'")
        parsed[n] = line
        key = (inv or f"__row{n}").lower()
        if key not in groups:
            order.append(key)
        groups[key].append(r)

    existing_numbers = set()
    invs = [g[0].v.get("invoice_number") for g in groups.values() if g[0].v.get("invoice_number") is not None]
    if invs:
        Model = Sale if is_sale else Purchase
        existing_numbers = {x.lower() for (x,) in db.execute(select(Model.invoice_number).where(func.lower(Model.invoice_number).in_([str(i).strip().lower() for i in invs]))).all()}

    stock = {sku: Decimal(str(p.current_quantity)) for sku, p in lk.products.items()}
    plan = []
    for key in order:
        lines = groups[key]
        first = parsed[lines[0].n]
        inv_no = lines[0].text("invoice_number")
        # header consistency
        for fld, col in (("date", "date"), ("party", party_key), ("status", "payment_status"), ("method", "payment_method"), ("account", "account")):
            if fld == "method" and not is_sale:
                continue
            vals = {str(parsed[r.n][fld]).lower() if parsed[r.n][fld] is not None else None for r in lines}
            if len(vals) > 1:
                for r in lines[1:]:
                    if (str(parsed[r.n][fld]).lower() if parsed[r.n][fld] is not None else None) != (str(first[fld]).lower() if first[fld] is not None else None):
                        r.err(col, f"Differs from the first line of {inv_no} (row {lines[0].n}); header fields must match on every line")
        acc = None
        if first["status"] == "paid":
            acc = lk.account(lines[0], "account", True)
        elif first["account"]:
            acc = lk.account(lines[0], "account", False)
        exists = inv_no is not None and inv_no.lower() in existing_numbers
        plan.append((key, lines, first, inv_no, acc, exists))

    # Stock check for sales, in date order, against current stock plus nothing else.
    if is_sale:
        for key, lines, first, inv_no, acc, exists in sorted(plan, key=lambda x: (x[2]["date"] or date.min, x[1][0].n)):
            if exists or not all(r.ok for r in lines):
                continue
            need: dict[str, Decimal] = defaultdict(Decimal)
            for r in lines:
                need[parsed[r.n]["sku"].lower()] += parsed[r.n]["quantity"]
            short = {s: q for s, q in need.items() if stock.get(s, Decimal(0)) < q}
            if short:
                for r in lines:
                    s = parsed[r.n]["sku"].lower()
                    if s in short:
                        r.err("quantity", f"Insufficient stock for {parsed[r.n]['sku']}: available {stock.get(s, 0)}, needed {short[s]} on this invoice")
            else:
                for s, q in need.items():
                    stock[s] -= q

    for key, lines, first, inv_no, acc, exists in plan:
        ok = all(r.ok for r in lines)
        subtotal = sum((parsed[r.n]["quantity"] * parsed[r.n]["unit_price"] for r in lines if parsed[r.n]["quantity"] is not None and parsed[r.n]["unit_price"] is not None), Decimal(0))
        discount = sum((parsed[r.n]["discount"] or Decimal(0) for r in lines), Decimal(0)) if is_sale else Decimal(0)
        if ok and discount > subtotal:
            lines[0].err("discount", "Total discount is larger than the invoice subtotal")
            ok = False
        fields = None
        if ok:
            party = first["party"]
            known = (lk.customers if is_sale else lk.suppliers).get(party.lower()) if party else None
            fields = {
                "invoice_number": inv_no, "date": first["date"].isoformat(), "party_name": party, "party_phone": first["phone"],
                "party_id": str(known.id) if known else None, "payment_status": first["status"], "payment_method": first["method"],
                "account_id": str(acc.id) if acc else None, "account": acc.name if acc else None,
                "lines": [{"row": r.n, "product_id": str(parsed[r.n]["product"].id), "sku": parsed[r.n]["product"].sku, "name": parsed[r.n]["product"].name,
                           "quantity": str(parsed[r.n]["quantity"]), "unit_price": str(parsed[r.n]["unit_price"]),
                           "line_total": str((parsed[r.n]["quantity"] * parsed[r.n]["unit_price"]).quantize(Decimal("0.01"))),
                           "discount": str(parsed[r.n]["discount"] or 0) if is_sale else None} for r in lines],
                "subtotal": str(subtotal.quantize(Decimal("0.01"))), "discount": str(discount), "total": str((subtotal - discount).quantize(Decimal("0.01"))),
            }
        res.records.append({"rows": [r.n for r in lines], "status": "invalid" if not ok else ("existing" if exists else "new"),
                            "existing_id": None, "fields": fields, "label": inv_no or f"row {lines[0].n}"})


def validate(spec: Spec, db: Session, rows: list[tuple[int, dict]]) -> Result:
    res = Result()
    lk = Lookups(db)
    {"revenue": _ledger, "expense": _ledger, "product": _product, "sale": _trade, "purchase": _trade}[spec.key](spec, db, rows, lk, res)
    res.issues.sort(key=lambda i: (i["row"] or 0, i["severity"] != "error"))
    res.summary = summarize(spec, res.records, res.issues, lk)
    return res


def summarize(spec: Spec, records: list[dict], issues: list[dict], lk: Lookups | None = None) -> dict:
    rows_total = sum(len(r["rows"]) for r in records)
    by = defaultdict(int)
    rows_by = defaultdict(int)
    for r in records:
        by[r["status"]] += 1
        rows_by[r["status"]] += len(r["rows"])
    s = {
        "total_rows": rows_total, "valid_rows": rows_by["new"] + rows_by["existing"], "invalid_rows": rows_by["invalid"],
        "duplicate_rows": rows_by["existing"], "records": len(records), "new_records": by["new"], "existing_records": by["existing"],
        "invalid_records": by["invalid"], "errors": sum(1 for i in issues if i["severity"] == "error"),
        "warnings": sum(1 for i in issues if i["severity"] == "warning"),
    }
    valid = [r for r in records if r["status"] in ("new", "existing")]
    if spec.key in ("revenue", "expense"):
        new_amt = sum((Decimal(r["fields"]["amount"]) for r in valid if r["status"] == "new"), Decimal(0))
        ex_amt = sum((Decimal(r["fields"]["amount"]) for r in valid if r["status"] == "existing"), Decimal(0))
        accounts = defaultdict(Decimal)
        for r in valid:
            if r["status"] == "new":
                accounts[r["fields"]["account"]] += Decimal(r["fields"]["amount"]) * (1 if spec.key == "revenue" else -1)
        s["financial"] = {"new_amount": str(new_amt), "existing_amount": str(ex_amt), "currency": "ETB",
                          "account_impact_new": [{"account": a, "change": str(v)} for a, v in sorted(accounts.items())]}
        party = "customers" if spec.key == "revenue" else "suppliers"
        s["new_" + party] = sorted({r["fields"]["party_name"] for r in valid if r["status"] == "new" and r["fields"]["party_name"] and not r["fields"]["party_id"]})
    elif spec.key == "product":
        s["new_categories"] = sorted({r["fields"]["category"] for r in valid if r["fields"]["category"] and lk and r["fields"]["category"].lower() not in lk.categories})
        s["inventory"] = [{"sku": r["fields"]["sku"], "name": r["fields"]["name"], "change": r["fields"]["initial_stock"]}
                          for r in valid if r["status"] == "new" and r["fields"]["initial_stock"] not in (None, "0", "0.000")]
        s["stock_value_new"] = str(sum((Decimal(r["fields"]["initial_stock"] or 0) * Decimal(r["fields"]["purchase_price"]) for r in valid if r["status"] == "new"), Decimal(0)).quantize(Decimal("0.01")))
    else:
        sign = -1 if spec.key == "sale" else 1
        new = [r for r in valid if r["status"] == "new"]
        inv = defaultdict(lambda: {"sku": None, "name": None, "change": Decimal(0)})
        for r in new:
            for ln in r["fields"]["lines"]:
                e = inv[ln["sku"]]
                e["sku"], e["name"] = ln["sku"], ln["name"]
                e["change"] += Decimal(ln["quantity"]) * sign
        for e in inv.values():
            p = lk.products.get(e["sku"].lower()) if lk else None
            e["current"] = str(p.current_quantity) if p else None
            e["resulting"] = str(Decimal(str(p.current_quantity)) + e["change"]) if p else None
            e["change"] = str(e["change"])
        paid = sum((Decimal(r["fields"]["total"]) for r in new if r["fields"]["payment_status"] == "paid"), Decimal(0))
        unpaid = sum((Decimal(r["fields"]["total"]) for r in new if r["fields"]["payment_status"] != "paid"), Decimal(0))
        s["financial"] = {"new_total": str(paid + unpaid), "paid_total": str(paid), "unpaid_total": str(unpaid),
                          "discount_total": str(sum((Decimal(r["fields"]["discount"]) for r in new), Decimal(0))), "currency": "ETB",
                          "posted_to_ledger_as": "product_sales revenue" if spec.key == "sale" else "inventory_purchase expense",
                          "unpaid_goes_to": "customer outstanding balance" if spec.key == "sale" else "supplier payable"}
        s["inventory"] = sorted(inv.values(), key=lambda e: e["sku"])
        party = "customers" if spec.key == "sale" else "suppliers"
        s["new_" + party] = sorted({r["fields"]["party_name"] for r in new if r["fields"]["party_name"] and not r["fields"]["party_id"]})
    return s
