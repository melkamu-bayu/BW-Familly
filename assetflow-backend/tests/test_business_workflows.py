import threading
import uuid
from datetime import date

from tests.conftest import balance, new_key, today


def _revenue(client, headers, unit, account, amount, key=None, **extra):
    return client.post("/api/v1/revenue", headers=headers, json={
        "business_unit_id": unit, "account_id": account, "category": extra.pop("category", "trip_income"),
        "amount": str(amount), "txn_date": extra.pop("txn_date", today()),
        "idempotency_key": key or new_key(), **extra})


def _expense(client, headers, unit, account, amount, key=None, category="fuel"):
    return client.post("/api/v1/expenses", headers=headers, json={
        "business_unit_id": unit, "account_id": account, "category": category,
        "amount": str(amount), "txn_date": today(), "idempotency_key": key or new_key()})


def _new_account(client, admin, opening="0", currency="ETB"):
    r = client.post("/api/v1/accounts", headers=admin, json={
        "name": f"Acct {uuid.uuid4().hex[:6]}", "account_type": "bank", "opening_balance": opening, "currency": currency})
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------------- Revenue / expenses / balances ----------------

def test_revenue_expense_update_balance_and_soft_delete(client, admin, vehicle_unit):
    acct = _new_account(client, admin, opening="1000")
    assert balance(client, admin, acct) == 1000
    rev = _revenue(client, admin, vehicle_unit, acct, "250.50")
    assert rev.status_code == 201 and rev.json()["transaction_code"].startswith(f"REV-{date.today().year}-")
    exp = _expense(client, admin, vehicle_unit, acct, "100.25")
    assert exp.status_code == 201
    assert balance(client, admin, acct) == 1150.25

    assert client.delete(f"/api/v1/revenue/{rev.json()['id']}", headers=admin).status_code == 204
    assert balance(client, admin, acct) == 899.75
    assert client.get(f"/api/v1/revenue/{rev.json()['id']}", headers=admin).status_code == 404
    assert client.delete(f"/api/v1/revenue/{rev.json()['id']}", headers=admin).status_code == 404


def test_revenue_idempotency_prevents_duplicates(client, admin, vehicle_unit):
    acct = _new_account(client, admin)
    key = new_key()
    a = _revenue(client, admin, vehicle_unit, acct, 75, key=key)
    b = _revenue(client, admin, vehicle_unit, acct, 75, key=key)
    assert a.json()["id"] == b.json()["id"]
    assert balance(client, admin, acct) == 75


def test_transaction_codes_are_unique_and_sequential(client, admin, vehicle_unit):
    acct = _new_account(client, admin)
    codes = [_revenue(client, admin, vehicle_unit, acct, 1).json()["transaction_code"] for _ in range(3)]
    seqs = [int(c.rsplit("-", 1)[1]) for c in codes]
    assert seqs == sorted(seqs) and len(set(seqs)) == 3 and seqs[2] - seqs[0] == 2


def test_validation_errors_are_422_not_500(client, admin, vehicle_unit, accounts):
    acct = accounts["cash"]["id"]
    assert _revenue(client, admin, vehicle_unit, acct, 0).status_code == 422
    assert _revenue(client, admin, vehicle_unit, acct, -5).status_code == 422
    assert _revenue(client, admin, vehicle_unit, acct, 10, category="x" * 61).status_code == 422
    r = _revenue(client, admin, vehicle_unit, acct, "1.999")
    assert r.status_code == 422
    body = _revenue(client, admin, vehicle_unit, acct, 0).json()
    assert body["success"] is False and body["error"] == "Validation failed"


def test_unknown_references_are_404(client, admin, vehicle_unit, accounts):
    assert _revenue(client, admin, vehicle_unit, str(uuid.uuid4()), 5).status_code == 404
    assert _revenue(client, admin, str(uuid.uuid4()), accounts["cash"]["id"], 5).status_code == 404


def test_overlong_string_on_unvalidated_field_is_422(client, admin):
    r = client.post("/api/v1/vehicles", headers=admin, json={"name": "V-" + uuid.uuid4().hex[:6], "plate_number": "P" * 200})
    assert r.status_code == 422


# ---------------- Transfers ----------------

def test_account_transfer_rules(client, admin):
    a = _new_account(client, admin, opening="500")
    b = _new_account(client, admin)
    usd = _new_account(client, admin, currency="USD")
    same = client.post("/api/v1/accounts/transfer", headers=admin, json={
        "from_account_id": a, "to_account_id": a, "amount": "1", "transfer_date": today(), "idempotency_key": new_key()})
    assert same.status_code == 400
    mismatch = client.post("/api/v1/accounts/transfer", headers=admin, json={
        "from_account_id": a, "to_account_id": usd, "amount": "1", "transfer_date": today(), "idempotency_key": new_key()})
    assert mismatch.status_code == 400
    key = new_key()
    for _ in range(2):
        r = client.post("/api/v1/accounts/transfer", headers=admin, json={
            "from_account_id": a, "to_account_id": b, "amount": "120", "transfer_date": today(), "idempotency_key": key})
        assert r.status_code == 201
    assert balance(client, admin, a) == 380 and balance(client, admin, b) == 120
    hist = client.get("/api/v1/accounts/transfers/history", headers=admin, params={"account_id": a}).json()
    assert len(hist) == 1


# ---------------- Vehicles ----------------

def test_vehicle_lifecycle_and_profitability(client, admin):
    name = "TRK-" + uuid.uuid4().hex[:6]
    v = client.post("/api/v1/vehicles", headers=admin, json={"name": name, "mileage": 1000, "plate_number": "AA-1"})
    assert v.status_code == 201, v.text
    vid, unit = v.json()["id"], v.json()["business_unit_id"]
    assert client.patch(f"/api/v1/vehicles/{vid}", headers=admin, json={"status": "maintenance"}).json()["status"] == "maintenance"
    acct = _new_account(client, admin)
    _revenue(client, admin, unit, acct, 900)
    _expense(client, admin, unit, acct, 400)
    prof = client.get(f"/api/v1/vehicles/{vid}/profitability", headers=admin).json()
    assert prof["revenue"] == 900 and prof["expenses"] == 400 and prof["profit"] == 500
    assert prof["cost_per_km"] == 0.4
    m = client.post(f"/api/v1/vehicles/{vid}/maintenance", headers=admin, json={
        "description": "Oil change", "cost": 120, "performed_at": today()})
    assert m.status_code == 201, m.text
    assert len(client.get(f"/api/v1/vehicles/{vid}/maintenance", headers=admin).json()) == 1


# ---------------- Shop ----------------

def _product(client, admin, qty_price=50.0):
    r = client.post("/api/v1/shop/products", headers=admin, json={
        "name": "Cement " + uuid.uuid4().hex[:6], "unit": "bag", "purchase_price": qty_price,
        "selling_price": qty_price * 1.5, "min_stock_level": 5})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_shop_purchase_sale_stock_and_profit(client, admin):
    acct = _new_account(client, admin, opening="10000")
    pid = _product(client, admin, 50)
    before = client.get("/api/v1/shop/dashboard", headers=admin).json()

    p = client.post("/api/v1/shop/purchases", headers=admin, json={
        "invoice_number": "PI-" + uuid.uuid4().hex[:8], "account_id": acct, "payment_status": "paid",
        "items": [{"product_id": pid, "quantity": 20, "unit_price": 50}],
        "purchase_date": today(), "idempotency_key": new_key()})
    assert p.status_code == 201, p.text
    assert balance(client, admin, acct) == 9000

    # Same product on two lines: total (15) is within stock (20).
    s = client.post("/api/v1/shop/sales", headers=admin, json={
        "invoice_number": "SI-" + uuid.uuid4().hex[:8], "account_id": acct, "payment_status": "paid",
        "items": [{"product_id": pid, "quantity": 10, "unit_price": 75}, {"product_id": pid, "quantity": 5, "unit_price": 75}],
        "discount": 25, "sale_date": today(), "idempotency_key": new_key()})
    assert s.status_code == 201, s.text
    assert s.json()["total_amount"] == 1100
    assert balance(client, admin, acct) == 10100

    products = {x["id"]: x for x in client.get("/api/v1/shop/products", headers=admin).json()}
    assert products[pid]["current_quantity"] == 5 and products[pid]["stock_value"] == 250

    after = client.get("/api/v1/shop/dashboard", headers=admin).json()
    assert round(after["revenue"] - before["revenue"], 2) == 1100
    assert round(after["cost_of_goods_sold"] - before["cost_of_goods_sold"], 2) == 750
    # Inventory purchase is not an operating expense (it reaches P&L as COGS).
    assert round(after["operating_expenses"] - before["operating_expenses"], 2) == 0


def test_shop_prevents_overselling_and_bad_discounts(client, admin):
    acct = _new_account(client, admin)
    pid = _product(client, admin)
    client.post("/api/v1/shop/purchases", headers=admin, json={
        "invoice_number": "PI-" + uuid.uuid4().hex[:8], "account_id": acct, "payment_status": "pending",
        "items": [{"product_id": pid, "quantity": 10, "unit_price": 50}], "purchase_date": today(),
        "idempotency_key": new_key()})
    over = client.post("/api/v1/shop/sales", headers=admin, json={
        "invoice_number": "SI-" + uuid.uuid4().hex[:8], "account_id": acct,
        "items": [{"product_id": pid, "quantity": 6, "unit_price": 75}, {"product_id": pid, "quantity": 6, "unit_price": 75}],
        "sale_date": today(), "idempotency_key": new_key()})
    assert over.status_code == 400
    disc = client.post("/api/v1/shop/sales", headers=admin, json={
        "invoice_number": "SI-" + uuid.uuid4().hex[:8], "account_id": acct,
        "items": [{"product_id": pid, "quantity": 1, "unit_price": 75}], "discount": 100,
        "sale_date": today(), "idempotency_key": new_key()})
    assert disc.status_code == 400
    bad_status = client.post("/api/v1/shop/sales", headers=admin, json={
        "invoice_number": "SI-" + uuid.uuid4().hex[:8], "account_id": acct, "payment_status": "whatever",
        "items": [{"product_id": pid, "quantity": 1, "unit_price": 75}], "sale_date": today(), "idempotency_key": new_key()})
    assert bad_status.status_code == 422


def test_concurrent_sales_cannot_oversell(client, admin):
    acct = _new_account(client, admin)
    pid = _product(client, admin)
    client.post("/api/v1/shop/purchases", headers=admin, json={
        "invoice_number": "PI-" + uuid.uuid4().hex[:8], "account_id": acct, "payment_status": "pending",
        "items": [{"product_id": pid, "quantity": 5, "unit_price": 50}], "purchase_date": today(),
        "idempotency_key": new_key()})

    from fastapi.testclient import TestClient
    from app.main import app

    results = []

    def sell():
        with TestClient(app, raise_server_exceptions=False) as c:
            r = c.post("/api/v1/shop/sales", headers=admin, json={
                "invoice_number": "SI-" + uuid.uuid4().hex[:8], "account_id": acct, "payment_status": "paid",
                "items": [{"product_id": pid, "quantity": 1, "unit_price": 75}], "sale_date": today(),
                "idempotency_key": new_key()})
            results.append(r.status_code)

    threads = [threading.Thread(target=sell) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(201) == 5 and results.count(400) == 3, results
    product = next(p for p in client.get("/api/v1/shop/products", headers=admin).json() if p["id"] == pid)
    assert product["current_quantity"] == 0


# ---------------- Rental properties ----------------

def test_rent_collection_partial_full_and_idempotent(client, admin):
    acct = _new_account(client, admin)
    prop = client.post("/api/v1/properties", headers=admin, json={"name": "House-" + uuid.uuid4().hex[:6], "monthly_rent": 8000})
    assert prop.status_code == 201, prop.text
    pid = prop.json()["id"]
    tenant = client.post(f"/api/v1/properties/{pid}/tenants", headers=admin, json={"name": "Abebe", "contract_start": today()})
    assert tenant.status_code == 201

    k1 = new_key()
    r1 = client.post(f"/api/v1/properties/{pid}/rent", headers=admin, json={
        "period_month": today(), "amount_due": 8000, "amount_paid": 3000, "account_id": acct, "idempotency_key": k1})
    assert r1.json()["status"] == "partial"
    replay = client.post(f"/api/v1/properties/{pid}/rent", headers=admin, json={
        "period_month": today(), "amount_due": 8000, "amount_paid": 3000, "account_id": acct, "idempotency_key": k1})
    assert float(replay.json()["amount_paid"]) == 3000
    dash = client.get(f"/api/v1/properties/{pid}/dashboard", headers=admin).json()
    assert dash["outstanding_rent"] == 5000 and dash["collected_rent"] == 3000

    r2 = client.post(f"/api/v1/properties/{pid}/rent", headers=admin, json={
        "period_month": today(), "amount_due": 8000, "amount_paid": 5000, "account_id": acct, "idempotency_key": new_key()})
    assert r2.json()["status"] == "paid"
    assert balance(client, admin, acct) == 8000
    assert client.get(f"/api/v1/properties/{pid}/dashboard", headers=admin).json()["outstanding_rent"] == 0


# ---------------- Retired gold-mining project ledger ----------------

def test_retired_project_ledger_has_no_endpoints(client, admin):
    for method, path in (("GET", "/api/v1/projects/gold-mining"), ("GET", "/api/v1/projects/gold-mining/dashboard"),
                         ("GET", "/api/v1/projects/gold-mining/transactions"), ("POST", "/api/v1/projects/gold-mining/transactions"),
                         ("PATCH", "/api/v1/projects/gold-mining/status")):
        assert client.request(method, path, headers=admin, json={}).status_code == 404, (method, path)


def test_retired_project_ledger_history_stays_readable(client, admin):
    """Entries recorded with the old ledger are kept and shown read-only on the Gold Mining business."""
    from sqlalchemy import create_engine, text

    from tests.conftest import TEST_DB
    gold = next(v for v in client.get("/api/v1/ventures", headers=admin).json() if v["business_type"] == "Gold Mining")
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:   # an installation upgraded from the project ledger
        pid = conn.execute(text("SELECT id FROM projects WHERE business_unit_id = :u"), {"u": gold["business_unit_id"]}).scalar()
        if pid is None:
            pid = conn.execute(text("INSERT INTO projects (business_unit_id, status) VALUES (:u, 'active') RETURNING id"),
                               {"u": gold["business_unit_id"]}).scalar_one()
            conn.execute(text("UPDATE business_ventures SET project_id = :p WHERE id = :v"), {"p": pid, "v": gold["id"]})
        conn.execute(text("INSERT INTO project_transactions (project_id, txn_type, category, amount, txn_date) "
                          "VALUES (:p, 'investment', 'equipment', 1500, CURRENT_DATE), (:p, 'expense', 'fuel', 250, CURRENT_DATE)"), {"p": pid})
    engine.dispose()
    ledger = client.get(f"/api/v1/ventures/{gold['id']}", headers=admin).json()["legacy_ledger"]
    assert ledger["totals"]["investment"] >= 1500 and ledger["totals"]["expense"] >= 250
    assert {"investment", "expense"} <= {e["txn_type"] for e in ledger["entries"]}


# ---------------- Dashboard & reports ----------------

def test_dashboard_reflects_new_transactions(client, admin, vehicle_unit):
    acct = _new_account(client, admin)
    before = client.get("/api/v1/dashboard/summary", headers=admin).json()
    _revenue(client, admin, vehicle_unit, acct, 333)
    _expense(client, admin, vehicle_unit, acct, 111)
    after = client.get("/api/v1/dashboard/summary", headers=admin).json()
    assert round(after["today"]["revenue"] - before["today"]["revenue"], 2) == 333
    assert round(after["today"]["expense"] - before["today"]["expense"], 2) == 111
    assert round(after["cash_and_bank_balance"] - before["cash_and_bank_balance"], 2) == 222


def test_profit_and_loss_matches_ledger(client, admin):
    pl = client.get("/api/v1/reports/profit-loss", headers=admin).json()
    summary = client.get("/api/v1/dashboard/summary", headers=admin).json()
    assert round(pl["consolidated"]["revenue"], 2) == round(summary["all_time"]["revenue"], 2)


def test_report_exports(client, admin):
    for fmt, ctype in (("csv", "text/csv"), ("xlsx", "spreadsheetml"), ("pdf", "application/pdf")):
        r = client.get("/api/v1/reports/export", headers=admin, params={"report": "revenue", "format": fmt})
        assert r.status_code == 200 and ctype in r.headers["content-type"], (fmt, r.headers)
        assert len(r.content) > 50
    csv_rows = client.get("/api/v1/reports/export", headers=admin, params={"report": "revenue", "format": "csv"}).text
    listed = client.get("/api/v1/revenue", headers=admin, params={"per_page": 200}).json()
    for row in listed[:5]:
        assert row["transaction_code"] in csv_rows


def test_list_filters_and_pagination(client, admin, vehicle_unit):
    acct = _new_account(client, admin)
    cat = "filter-" + uuid.uuid4().hex[:6]
    for _ in range(3):
        _revenue(client, admin, vehicle_unit, acct, 5, category=cat)
    page1 = client.get("/api/v1/revenue", headers=admin, params={"category": cat, "per_page": 2, "page": 1}).json()
    page2 = client.get("/api/v1/revenue", headers=admin, params={"category": cat, "per_page": 2, "page": 2}).json()
    assert len(page1) == 2 and len(page2) == 1
    assert {r["id"] for r in page1}.isdisjoint({r["id"] for r in page2})


def test_business_units_lookup_and_shop_history(client, admin):
    units = client.get("/api/v1/business-units", headers=admin).json()
    types = {u["unit_type"] for u in units}
    assert {"vehicle", "property", "shop", "venture"} <= types
    vehicles_only = client.get("/api/v1/business-units", headers=admin, params={"unit_type": "vehicle"}).json()
    assert vehicles_only and all(u["unit_type"] == "vehicle" for u in vehicles_only)
    assert client.get("/api/v1/shop/purchases", headers=admin).status_code == 200
    sales = client.get("/api/v1/shop/sales", headers=admin, params={"per_page": 5}).json()
    assert len(sales) <= 5


def test_duplicate_asset_registration_is_rejected(client, admin):
    name = "DUP-" + uuid.uuid4().hex[:6]
    assert client.post("/api/v1/vehicles", headers=admin, json={"name": name, "plate_number": "PL-" + name}).status_code == 201
    assert client.post("/api/v1/vehicles", headers=admin, json={"name": name.lower()}).status_code == 409
    assert client.post("/api/v1/vehicles", headers=admin, json={"name": name + "x", "plate_number": "pl-" + name.lower()}).status_code == 409
    house = "H-" + uuid.uuid4().hex[:6]
    assert client.post("/api/v1/properties", headers=admin, json={"name": house, "monthly_rent": 100}).status_code == 201
    assert client.post("/api/v1/properties", headers=admin, json={"name": house, "monthly_rent": 100}).status_code == 409


def test_machines_can_be_registered_in_their_own_category(client, admin):
    r = client.post("/api/v1/vehicles", headers=admin, json={"name": "EXC-" + uuid.uuid4().hex[:6], "category": "MACHINES"})
    assert r.status_code == 201 and r.json()["category_code"] == "MACHINES"
    machines = client.get("/api/v1/vehicles", headers=admin, params={"category": "MACHINES"}).json()
    assert any(m["id"] == r.json()["id"] for m in machines)
