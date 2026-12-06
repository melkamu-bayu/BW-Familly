import uuid

from tests.conftest import new_key, today


def _item(entity, unit, account, key=None, amount="10"):
    return {"entity_type": entity, "client_created_at": "2026-01-01T00:00:00Z", "payload": {
        "idempotency_key": key or new_key(), "business_unit_id": unit, "account_id": account,
        "category": "trip" if entity == "revenue" else "fuel", "amount": amount, "txn_date": today()}}


def test_sync_push_applies_dedupes_and_rejects_cleanly(client, admin, vehicle_unit, accounts):
    key = new_key()
    good = _item("revenue", vehicle_unit, accounts["cash"]["id"], key=key)
    bad = _item("expense", vehicle_unit, str(uuid.uuid4()))
    r = client.post("/api/v1/sync/push", headers=admin, json={"items": [good, bad]})
    assert r.status_code == 200
    statuses = [x["status"] for x in r.json()["results"]]
    assert statuses == ["applied", "rejected"]
    err = r.json()["results"][1]["error"]
    assert "Account not found" in err and "SELECT" not in err and "psycopg" not in err

    again = client.post("/api/v1/sync/push", headers=admin, json={"items": [good]})
    assert again.json()["results"][0]["status"] == "duplicate"


def test_sync_push_enforces_per_entity_permission(client, admin, vehicle_unit, accounts):
    """A role allowed to create revenue but not expenses must not sneak expenses in via sync."""
    from app.core.database import SessionLocal
    from app.models.identity import Permission, Role

    role_name = "revenue_clerk_" + uuid.uuid4().hex[:4]
    with SessionLocal() as db:
        role = Role(name=role_name)
        db.add(role)
        db.flush()
        db.add(Permission(role_id=role.id, resource="revenue", action="create"))
        db.commit()
    email = f"clerk{uuid.uuid4().hex[:6]}@example.com"
    assert client.post("/api/v1/users", headers=admin, json={
        "full_name": "Clerk", "email": email, "role": role_name, "password": "Correct-Horse-Battery-9"}).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "Correct-Horse-Battery-9"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    r = client.post("/api/v1/sync/push", headers=headers, json={"items": [
        _item("revenue", vehicle_unit, accounts["cash"]["id"]),
        _item("expense", vehicle_unit, accounts["cash"]["id"]),
    ]})
    assert [x["status"] for x in r.json()["results"]] == ["applied", "rejected"]
    only_expense = client.post("/api/v1/sync/push", headers=headers, json={"items": [
        _item("expense", vehicle_unit, accounts["cash"]["id"])]})
    assert only_expense.status_code == 403


def test_sync_pull_returns_new_records_with_server_watermark(client, admin, vehicle_unit, accounts):
    first = client.get("/api/v1/sync/pull", headers=admin, params={"since": "2000-01-01T00:00:00Z"}).json()
    watermark = first["server_time"]
    client.post("/api/v1/sync/push", headers=admin, json={"items": [_item("expense", vehicle_unit, accounts["cash"]["id"])]})
    delta = client.get("/api/v1/sync/pull", headers=admin, params={"since": watermark}).json()
    assert len(delta["expenses"]) == 1 and delta["revenue"] == []


def test_seed_is_idempotent_and_never_deletes_financial_data(client, admin, accounts):
    """Regression: the old seed hard-deleted transactions of units named 'EX-454' on every boot."""
    r = client.post("/api/v1/vehicles", headers=admin, json={"name": "EX-454"})
    assert r.status_code == 201, r.text
    unit = r.json()["business_unit_id"]
    rev = client.post("/api/v1/revenue", headers=admin, json={
        "business_unit_id": unit, "account_id": accounts["cash"]["id"], "category": "hire",
        "amount": "42", "txn_date": today(), "idempotency_key": new_key()}).json()

    from app.core.database import SessionLocal
    from app.seed import seed

    with SessionLocal() as db:
        seed(db)
        seed(db)
    assert client.get(f"/api/v1/revenue/{rev['id']}", headers=admin).status_code == 200
    names = [v["name"] for v in client.get("/api/v1/vehicles", headers=admin).json()]
    assert names.count("EX-454") == 1
    assert len([a for a in client.get("/api/v1/accounts", headers=admin).json() if a["name"] == "Main Cash"]) == 1


def test_seed_refuses_default_admin_password_in_production(monkeypatch):
    import pytest
    from app.core.config import settings
    from app.seed import seed

    class FakeQuery:
        def __init__(self, *a, **k):
            pass

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SEED_ADMIN_PASSWORD", None)
    from app.core.database import SessionLocal
    from app.models.identity import Role, User

    with SessionLocal() as db:
        # Simulate a fresh database with no super_admin by deactivating the check target.
        role = db.query(Role).filter(Role.name == "super_admin").one()
        db.query(User).filter(User.role_id == role.id).update({"deleted_at": __import__("datetime").datetime.now()})
        db.flush()
        with pytest.raises(SystemExit):
            seed(db)
        db.rollback()
