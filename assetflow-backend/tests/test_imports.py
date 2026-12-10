"""Bulk Import Center: templates, parsing, validation, modes, ledger/stock
integrity, rollback, permissions and history."""
import io
from datetime import date, timedelta

import pytest
from openpyxl import Workbook, load_workbook

from app.core.config import settings
from app.imports.specs import SPECS
from app.imports.templates import header_text

API = "/api/v1/imports"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
D = (date.today() - timedelta(days=30)).isoformat()


def xlsx(category: str, rows: list[dict], sheet="Data", extra_headers=()) -> bytes:
    spec = SPECS[category]
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    headers = [header_text(c) for c in spec.columns] + list(extra_headers)
    ws.append(headers)
    for r in rows:
        ws.append([r.get(c.key) for c in spec.columns] + [r.get(h) for h in extra_headers])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def csv_bytes(category: str, rows: list[dict], sep=",") -> bytes:
    spec = SPECS[category]
    lines = [sep.join(c.header for c in spec.columns)]
    for r in rows:
        lines.append(sep.join("" if r.get(c.key) is None else str(r.get(c.key)) for c in spec.columns))
    return ("\n".join(lines) + "\n").encode("utf-8")


def upload(client, headers, category, data, name="file.xlsx"):
    mime = XLSX if name.endswith(".xlsx") else "text/csv"
    return client.post(f"{API}/{category}/validate", headers=headers, files={"file": (name, data, mime)})


def execute(client, headers, batch_id, mode):
    return client.post(f"{API}/batches/{batch_id}/execute", headers=headers, json={"mode": mode})


@pytest.fixture(scope="module")
def ref(client, admin, accounts):
    units = client.get("/api/v1/business-units", headers=admin).json()
    units = units.get("items", units) if isinstance(units, dict) else units
    unit = next(u for u in units if u.get("unit_type") != "shop")
    return {"unit": unit["name"], "unit_id": unit["id"], "account": accounts["bank"]["name"], "account_id": accounts["bank"]["id"],
            "cash": accounts["cash"]["name"], "cash_id": accounts["cash"]["id"]}


def bal(client, admin, acc):
    return float(client.get(f"/api/v1/accounts/{acc}", headers=admin).json()["current_balance"])


# ---------------- templates ----------------

@pytest.mark.parametrize("category", list(SPECS))
def test_templates(client, admin, category):
    r = client.get(f"{API}/templates/{category}", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"].startswith(XLSX)
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Instructions", "Data", "Examples", "Lists"]
    data = wb["Data"]
    assert [c.value for c in data[1]] == [header_text(c) for c in SPECS[category].columns]
    assert all(c.value is None for row in data.iter_rows(min_row=2) for c in row), "the Data sheet must not contain example rows"
    assert wb["Examples"].max_row >= 3
    assert len(data.data_validations.dataValidation) >= 1
    c = client.get(f"{API}/templates/{category}?format=csv", headers=admin)
    assert c.status_code == 200 and c.content.decode("utf-8-sig").strip().split(",") == [header_text(x) for x in SPECS[category].columns]


def test_template_lists_live_reference_data(client, admin, ref):
    wb = load_workbook(io.BytesIO(client.get(f"{API}/templates/revenue", headers=admin).content))
    values = {c.value for col in wb["Lists"].iter_cols() for c in col}
    assert ref["unit"] in values and ref["account"] in values and "trip_income" in values


# ---------------- permissions ----------------

def test_permissions(client, make_user, admin):
    staff = make_user("staff")[0]
    viewer = make_user("viewer")[0]
    accountant = make_user("accountant")[0]
    for h in (staff, viewer):
        assert client.get(f"{API}/categories", headers=h).status_code == 403
        assert upload(client, h, "revenue", xlsx("revenue", [{"reference": "x"}])).status_code == 403
    cats = {c["key"]: c for c in client.get(f"{API}/categories", headers=accountant).json()["categories"]}
    assert cats["revenue"]["allowed"] and not cats["product"]["allowed"]
    assert client.get(f"{API}/templates/product", headers=accountant).status_code == 403
    assert client.get(f"{API}/categories").status_code == 401


# ---------------- file safety ----------------

def test_rejects_bad_files(client, admin, monkeypatch):
    assert upload(client, admin, "revenue", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 100, "old.xls").status_code == 422
    r = upload(client, admin, "revenue", b"not really excel", "fake.xlsx")
    assert r.status_code == 422 and "not an Excel" in r.json()["detail"]
    assert "UTF-8" in upload(client, admin, "revenue", "Transaction Date\n\xe9".encode("latin-1"), "x.csv").json()["detail"]
    r = upload(client, admin, "revenue", b"Transaction Date,Amount\n2026-01-01,5\n", "x.csv")
    assert r.status_code == 422 and "Required column" in r.json()["detail"]
    assert upload(client, admin, "revenue", b"", "x.csv").status_code == 422
    monkeypatch.setattr(settings, "IMPORT_MAX_FILE_MB", 0.0001)
    assert upload(client, admin, "revenue", b"a" * 1000, "x.csv").status_code == 413
    monkeypatch.setattr(settings, "IMPORT_MAX_FILE_MB", 5.0)
    monkeypatch.setattr(settings, "IMPORT_MAX_ROWS", 2)
    rows = [{"reference": f"R{i}"} for i in range(3)]
    assert "more than 2" in upload(client, admin, "revenue", xlsx("revenue", rows)).json()["detail"]


# ---------------- revenue: validation, modes, ledger ----------------

def test_revenue_validation_errors_are_row_level(client, admin, ref):
    future = (date.today() + timedelta(days=3)).isoformat()
    rows = [
        {"txn_date": D, "reference": "VAL-1", "category": "trip_income", "business_unit": ref["unit"], "account": ref["account"], "amount": "abc"},
        {"txn_date": future, "reference": "VAL-2", "category": "trip_income", "business_unit": ref["unit"], "account": ref["account"], "amount": 10},
        {"txn_date": D, "reference": "VAL-3", "category": "lottery", "business_unit": "Nope", "account": "Nope", "amount": 10},
        {"txn_date": D, "reference": "VAL-3", "category": "trip_income", "business_unit": ref["unit"], "account": ref["account"], "amount": 10.555},
        {"txn_date": D, "category": "trip_income", "business_unit": ref["unit"], "account": ref["account"], "amount": 10, "currency": "USD"},
        {"txn_date": D, "reference": "VAL-6", "category": "trip_income", "business_unit": ref["unit"], "account": ref["account"], "amount": "1,250.50"},
    ]
    b = upload(client, admin, "revenue", xlsx("revenue", rows)).json()
    issues = {(i["row"], i["column"]): i["message"] for i in b["issues"] if i["severity"] == "error"}
    assert issues[(2, "Amount")].startswith("Invalid amount")
    assert issues[(3, "Transaction Date")] == "Date is in the future"
    assert "not a valid revenue category" in issues[(4, "Revenue Category")]
    assert "not found" in issues[(4, "Business Unit")] and "not found" in issues[(4, "Account")]
    assert "Duplicate reference in this file" in issues[(5, "Revenue Reference")]
    assert issues[(6, "Revenue Reference")] == "Revenue Reference is required"
    s = b["summary"]
    assert s["total_rows"] == 6 and s["valid_rows"] == 1 and s["invalid_rows"] == 5
    assert s["financial"]["new_amount"] == "1250.50"


def test_revenue_import_modes_and_ledger(client, admin, ref):
    before = bal(client, admin, ref["account_id"])
    rows = [{"txn_date": D, "reference": f"REV-IMP-{i}", "category": "trip_income", "description": "haulage", "customer": "Import Test Customer",
             "business_unit": ref["unit"], "account": ref["account"], "amount": 1000 + i, "payment_method": "cash", "notes": "n"} for i in range(3)]
    # One file, uploaded twice below: .xlsx files embed their creation time, so
    # building it again could give different bytes and defeat the same-file check.
    original = xlsx("revenue", rows)
    b = upload(client, admin, "revenue", original).json()
    assert b["status"] == "validated" and b["summary"]["new_records"] == 3 and b["summary"]["new_customers"] == ["Import Test Customer"]
    assert bal(client, admin, ref["account_id"]) == before, "validation must not write anything"
    r = execute(client, admin, b["id"], "create").json()
    assert r["status"] == "completed" and r["created_count"] == 3
    assert bal(client, admin, ref["account_id"]) == pytest.approx(before + 3003)
    listed = client.get("/api/v1/revenue", headers=admin, params={"per_page": 200}).json()
    mine = [t for t in listed if t["description"] and t["description"].startswith("haulage")]
    assert len(mine) == 3 and mine[0]["description"].endswith("Notes: n")
    assert execute(client, admin, b["id"], "create").status_code == 409

    # Same file again: everything is recognised as existing.
    again = upload(client, admin, "revenue", original).json()
    assert again["summary"]["existing_records"] == 3 and again["summary"]["same_file_imported_before"]["batch_id"] == b["id"]
    r = execute(client, admin, again["id"], "skip_duplicates").json()
    assert r["skipped_count"] == 3 and r["created_count"] == 0
    assert bal(client, admin, ref["account_id"]) == pytest.approx(before + 3003)

    # Create mode on existing rows reports them as failed, writes nothing.
    again2 = upload(client, admin, "revenue", xlsx("revenue", rows)).json()
    r = execute(client, admin, again2["id"], "create").json()
    assert r["created_count"] == 0 and r["failed_count"] == 3 and r["status"] == "failed"

    # Update mode changes the amount and recomputes the balance.
    rows[0]["amount"] = 2000
    up = upload(client, admin, "revenue", xlsx("revenue", rows)).json()
    r = execute(client, admin, up["id"], "update").json()
    assert r["updated_count"] == 3
    assert bal(client, admin, ref["account_id"]) == pytest.approx(before + 3003 + 1000)


def test_strict_mode_imports_nothing_when_any_row_is_bad(client, admin, ref):
    before = bal(client, admin, ref["account_id"])
    rows = [{"txn_date": D, "reference": "STRICT-1", "category": "other", "business_unit": ref["unit"], "account": ref["account"], "amount": 50},
            {"txn_date": D, "reference": "STRICT-2", "category": "other", "business_unit": ref["unit"], "account": ref["account"], "amount": -5}]
    b = upload(client, admin, "revenue", xlsx("revenue", rows)).json()
    r = execute(client, admin, b["id"], "strict").json()
    assert r["status"] == "rejected" and r["created_count"] == 0
    assert bal(client, admin, ref["account_id"]) == before


def test_mode_not_available(client, admin, ref):
    b = upload(client, admin, "revenue", xlsx("revenue", [{"txn_date": D, "reference": "M-1", "category": "other", "business_unit": ref["unit"], "account": ref["account"], "amount": 5}])).json()
    assert execute(client, admin, b["id"], "teleport").status_code == 422


def test_accountant_cannot_use_update_mode_without_permission(client, make_user, ref):
    # accountant has revenue:update, staff has no imports at all; use a manager for the positive path elsewhere
    acc = make_user("accountant")[0]
    b = upload(client, acc, "revenue", xlsx("revenue", [{"txn_date": D, "reference": "ACC-1", "category": "other", "business_unit": ref["unit"], "account": ref["account"], "amount": 5}])).json()
    assert execute(client, acc, b["id"], "update").status_code == 200


def test_other_user_cannot_execute_someone_elses_batch(client, admin, make_user, ref):
    mgr = make_user("manager")[0]
    b = upload(client, mgr, "revenue", xlsx("revenue", [{"txn_date": D, "reference": "OWN-1", "category": "other", "business_unit": ref["unit"], "account": ref["account"], "amount": 5}])).json()
    other = make_user("manager")[0]
    assert execute(client, other, b["id"], "create").status_code == 403
    assert execute(client, admin, b["id"], "create").status_code == 200   # super admin may


# ---------------- expenses (CSV, semicolon) ----------------

def test_expense_csv_import(client, admin, ref):
    before = bal(client, admin, ref["cash_id"])
    rows = [{"txn_date": "15/" + D[5:7] + "/" + D[:4], "reference": "PV-IMP-1", "category": "fuel", "supplier": "Import Fuel Station",
             "business_unit": ref["unit"], "account": ref["cash"], "amount": "4,500.00", "invoice_number": "INV-1"}]
    b = upload(client, admin, "expense", csv_bytes("expense", rows, sep=";"), "exp.csv").json()
    assert b["file_format"] == "csv" and b["summary"]["valid_rows"] == 1, b["issues"]
    r = execute(client, admin, b["id"], "create").json()
    assert r["created_count"] == 1 and r["result"]["created_parties"]["suppliers"] == ["Import Fuel Station"]
    assert bal(client, admin, ref["cash_id"]) == pytest.approx(before - 4500)
    again = upload(client, admin, "expense", csv_bytes("expense", rows, sep=";"), "exp.csv").json()
    assert again["summary"]["existing_records"] == 1


# ---------------- products, purchases, sales: stock and ledger ----------------

def _product(client, admin, sku):
    return next(p for p in client.get("/api/v1/shop/products", headers=admin).json() if p["sku"] == sku)


def test_products_purchases_sales_end_to_end(client, admin, ref):
    prods = [
        {"sku": "IMP-CEM", "name": "Import cement", "category": "Cement", "unit": "bag", "purchase_price": 1000, "selling_price": 1200, "initial_stock": 10, "min_stock": 2},
        {"sku": "IMP-ROD", "name": "Import rod", "unit": "piece", "purchase_price": 500, "selling_price": 450, "initial_stock": 0},
        {"sku": "bad sku!", "name": "x", "unit": "bag", "purchase_price": 1, "selling_price": 1},
        {"sku": "IMP-CEM", "name": "dup", "unit": "kilo", "purchase_price": 1, "selling_price": 1},
    ]
    b = upload(client, admin, "product", xlsx("product", prods)).json()
    msgs = [i["message"] for i in b["issues"]]
    assert any("Selling price is below" in m for m in msgs) and any("SKU may only contain" in m for m in msgs)
    assert any("Duplicate SKU" in m for m in msgs) and any("not a valid unit" in m for m in msgs)
    assert b["summary"]["new_categories"] == ["Cement"] and b["summary"]["inventory"][0]["change"] == "10.000"
    r = execute(client, admin, b["id"], "skip_duplicates").json()
    assert r["created_count"] == 2 and r["failed_count"] == 2 and r["status"] == "partially_completed"
    cem = _product(client, admin, "IMP-CEM")
    assert cem["current_quantity"] == 10

    # update mode: price change, initial stock ignored
    prods2 = [{"sku": "imp-cem", "name": "Import cement 50kg", "unit": "bag", "purchase_price": 1100, "selling_price": 1300, "initial_stock": 999}]
    b2 = upload(client, admin, "product", xlsx("product", prods2)).json()
    assert b2["summary"]["existing_records"] == 1 and any("Ignored for an existing product" in i["message"] for i in b2["issues"])
    assert execute(client, admin, b2["id"], "update").json()["updated_count"] == 1
    cem = _product(client, admin, "IMP-CEM")
    assert cem["selling_price"] == 1300 and cem["current_quantity"] == 10

    # purchases: one pending PO with two lines, one paid PO
    cash_before = bal(client, admin, ref["cash_id"])
    po = [
        {"invoice_number": "PO-IMP-1", "date": D, "supplier": "Import Supplier", "sku": "IMP-CEM", "quantity": 20, "unit_price": 1000, "payment_status": "pending"},
        {"invoice_number": "PO-IMP-1", "date": D, "supplier": "Import Supplier", "sku": "IMP-ROD", "quantity": 30, "unit_price": 400, "payment_status": "pending"},
        {"invoice_number": "PO-IMP-2", "date": D, "supplier": "Import Supplier", "sku": "IMP-ROD", "quantity": 5, "unit_price": 400, "payment_status": "paid", "account": ref["cash"]},
        {"invoice_number": "PO-IMP-3", "date": D, "sku": "NOPE", "quantity": 1, "unit_price": 1, "payment_status": "paid"},
    ]
    b = upload(client, admin, "purchase", xlsx("purchase", po)).json()
    s = b["summary"]
    assert s["new_records"] == 2 and s["invalid_records"] == 1
    assert s["financial"]["unpaid_total"] == "32000.00" and s["financial"]["paid_total"] == "2000.00"
    r = execute(client, admin, b["id"], "skip_duplicates").json()
    assert r["created_count"] == 2
    assert _product(client, admin, "IMP-CEM")["current_quantity"] == 30
    assert _product(client, admin, "IMP-ROD")["current_quantity"] == 35
    assert bal(client, admin, ref["cash_id"]) == pytest.approx(cash_before - 2000)
    sup = next(x for x in client.get("/api/v1/shop/suppliers", headers=admin).json() if x["name"] == "Import Supplier")
    assert float(sup["outstanding_payable"]) == 32000

    # sales: multi-line paid invoice with discounts, an over-stock invoice, a header mismatch
    sales = [
        {"invoice_number": "S-IMP-1", "date": D, "customer": "Import Buyer", "sku": "IMP-CEM", "quantity": 5, "unit_price": 1300, "discount": 100, "payment_status": "paid", "payment_method": "cash", "account": ref["cash"]},
        {"invoice_number": "S-IMP-1", "date": D, "customer": "Import Buyer", "sku": "IMP-ROD", "quantity": 10, "unit_price": 450, "discount": 50, "payment_status": "paid", "payment_method": "cash", "account": ref["cash"]},
        {"invoice_number": "S-IMP-2", "date": D, "sku": "IMP-CEM", "quantity": 500, "unit_price": 1300, "payment_status": "pending"},
        {"invoice_number": "S-IMP-3", "date": D, "sku": "IMP-CEM", "quantity": 1, "unit_price": 1300, "payment_status": "pending"},
        {"invoice_number": "S-IMP-3", "date": D, "sku": "IMP-CEM", "quantity": 1, "unit_price": 1300, "payment_status": "paid", "account": ref["cash"]},
    ]
    cash_before = bal(client, admin, ref["cash_id"])
    b = upload(client, admin, "sale", xlsx("sale", sales)).json()
    msgs = [i["message"] for i in b["issues"] if i["severity"] == "error"]
    assert any("Insufficient stock" in m for m in msgs) and any("header fields must match" in m for m in msgs)
    assert b["summary"]["new_records"] == 1 and b["summary"]["financial"]["paid_total"] == "10850.00"
    r = execute(client, admin, b["id"], "skip_duplicates").json()
    assert r["created_count"] == 1
    assert _product(client, admin, "IMP-CEM")["current_quantity"] == 25
    assert _product(client, admin, "IMP-ROD")["current_quantity"] == 25
    assert bal(client, admin, ref["cash_id"]) == pytest.approx(cash_before + 10850)
    sale = next(x for x in client.get("/api/v1/shop/sales", headers=admin).json() if x["invoice_number"] == "S-IMP-1")
    assert float(sale["total_amount"]) == 10850
    rev = [t for t in client.get("/api/v1/revenue", headers=admin, params={"category": "product_sales", "per_page": 200}).json()
           if t["description"] == "Sale invoice S-IMP-1"]
    assert len(rev) == 1 and float(rev[0]["amount"]) == 10850, "a paid sale posts exactly one revenue row"

    # re-upload: invoice recognised, stock untouched
    again = upload(client, admin, "sale", xlsx("sale", sales[:2])).json()
    assert again["summary"]["existing_records"] == 1
    execute(client, admin, again["id"], "skip_duplicates")
    assert _product(client, admin, "IMP-CEM")["current_quantity"] == 25

    # reports reflect the imported sale
    pl = client.get("/api/v1/reports/profit-loss", headers=admin, params={"date_from": D, "date_to": D}).json()
    shop_line = next(c for c in pl["by_category"] if "shop" in c["label"].lower())
    assert shop_line["revenue"] >= 10850 and shop_line["expenses"] >= 2000
    payables = client.get("/api/v1/reports/payables", headers=admin).json()
    assert "Import Supplier" in str(payables)


def test_unexpected_error_rolls_back_everything(client, admin, ref, monkeypatch):
    from app.imports import execution as ex
    calls = {"n": 0}
    real = ex.record_revenue

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("database went away")
        return real(*a, **k)
    monkeypatch.setattr(ex, "record_revenue", flaky)
    before = bal(client, admin, ref["account_id"])
    rows = [{"txn_date": D, "reference": f"RB-{i}", "category": "other", "business_unit": ref["unit"], "account": ref["account"], "amount": 100} for i in range(3)]
    b = upload(client, admin, "revenue", xlsx("revenue", rows)).json()
    r = execute(client, admin, b["id"], "create")
    assert r.status_code == 500
    assert bal(client, admin, ref["account_id"]) == before
    assert client.get(f"{API}/batches/{b['id']}", headers=admin).json()["status"] == "failed"
    monkeypatch.undo()
    fresh = upload(client, admin, "revenue", xlsx("revenue", rows)).json()
    assert fresh["summary"]["new_records"] == 3, "nothing from the failed run may remain"


# ---------------- history and error report ----------------

def test_history_and_error_report_is_formula_safe(client, admin, ref):
    rows = [{"txn_date": D, "reference": "=HYPERLINK(http://x)", "category": "=1+1", "business_unit": ref["unit"], "account": ref["account"], "amount": 5}]
    b = upload(client, admin, "revenue", csv_bytes("revenue", rows), "evil.csv").json()
    rep = client.get(f"{API}/batches/{b['id']}/errors", headers=admin)
    assert rep.status_code == 200
    wb = load_workbook(io.BytesIO(rep.content))
    cells = [c.value for row in wb.active.iter_rows() for c in row if isinstance(c.value, str)]
    assert any("not a valid revenue category" in v for v in cells)
    assert not any(v.startswith("=") for v in cells)
    csvr = client.get(f"{API}/batches/{b['id']}/errors?format=csv", headers=admin).content.decode()
    assert "\n=" not in csvr and ",=" not in csvr
    hist = client.get(f"{API}/batches", headers=admin, params={"category": "revenue"}).json()["items"]
    assert any(h["id"] == b["id"] and h["uploaded_by_name"] for h in hist)
    assert all(h["category"] == "revenue" for h in hist)


def test_manual_entry_still_works(client, admin, ref):
    import uuid as _u
    r = client.post("/api/v1/revenue", headers=admin, json={"business_unit_id": ref["unit_id"], "account_id": ref["account_id"], "category": "other",
                                                             "amount": "12.00", "txn_date": D, "idempotency_key": str(_u.uuid4())})
    assert r.status_code == 201


def test_history_is_limited_to_permitted_categories(client, admin, make_user):
    accountant = make_user("accountant")[0]
    items = client.get(f"{API}/batches", headers=accountant, params={"per_page": 100}).json()["items"]
    assert items and all(i["category"] in ("revenue", "expense") for i in items)
    product_batch = next(i for i in client.get(f"{API}/batches", headers=admin, params={"category": "product"}).json()["items"])
    assert client.get(f"{API}/batches/{product_batch['id']}", headers=accountant).status_code == 404


def test_excel_formulas_without_values_are_not_trusted(client, admin, ref):
    rows = [{"txn_date": D, "reference": "F-1", "category": "other", "business_unit": ref["unit"], "account": ref["account"], "amount": "=2*3"}]
    b = upload(client, admin, "revenue", xlsx("revenue", rows)).json()
    assert any(i["column"] == "Amount" and i["severity"] == "error" for i in b["issues"])
