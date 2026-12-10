"""Business Ventures, Super Admin user management and audit preservation."""
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.conftest import ADMIN_EMAIL, STRONG_PASSWORD, TEST_DB, auth, login, new_key, today

V = "/api/v1/ventures"


def _type_id(client, admin, name):
    return next(t["id"] for t in client.get(f"{V}/types", headers=admin).json() if t["name"] == name)


def _audit(client, admin, **params):
    r = client.get("/api/v1/audit-logs", headers=admin, params={"per_page": 200, **params})
    assert r.status_code == 200, r.text
    return r.json()["items"]


def _new_venture(client, admin, **kw):
    body = {"name": "Biz " + uuid.uuid4().hex[:6], "business_type_id": _type_id(client, admin, "Commercial Farming"),
            "location": "Bishoftu", "responsible_person": "Abebe", "start_date": today(),
            "initial_capital": "100000", "current_valuation": "120000", "status": "active", **kw}
    r = client.post(V, headers=admin, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _new_asset(client, admin, category="VEHICLES"):
    r = client.post("/api/v1/vehicles", headers=admin, json={"name": f"{category[:3]}-{uuid.uuid4().hex[:6]}", "category": category})
    assert r.status_code == 201, r.text
    return r.json()["business_unit_id"]


# ---------------------------------------------------------------- migration / seed

def test_gold_mining_project_is_preserved_as_a_venture(client, admin):
    ventures = client.get(V, headers=admin).json()
    gold = [v for v in ventures if v["business_type"] == "Gold Mining"]
    assert len(gold) == 1 and gold[0]["project_id"], "existing project must be linked, not converted"
    detail = client.get(f"{V}/{gold[0]['id']}", headers=admin).json()
    assert detail["project"] is not None
    # existing Gold Mining project endpoints still work
    assert client.get("/api/v1/projects/gold-mining", headers=admin).status_code == 200
    cats = {c["code"]: c["name"] for c in client.get(f"{V}/assets/available", headers=admin).json()["categories"]}
    assert {"VEHICLES", "MACHINES", "EQUIPMENT", "ELECTRONICS", "FURNITURE", "OTHER_ASSETS", "RENTAL_HOUSES"} <= set(cats)


def test_default_business_types_seeded(client, admin):
    names = {t["name"] for t in client.get(f"{V}/types", headers=admin).json()}
    assert {"Gold Mining", "Commercial Farming", "Livestock Farming", "Manufacturing", "Software Development",
            "Real Estate Development", "Other Businesses"} <= names


# ---------------------------------------------------------------- business types

def test_business_types_are_configurable_without_code(client, admin):
    name = "Coffee Export " + uuid.uuid4().hex[:4]
    r = client.post(f"{V}/types", headers=admin, json={"name": name, "description": "Green coffee"})
    assert r.status_code == 201
    tid = r.json()["id"]
    assert client.post(f"{V}/types", headers=admin, json={"name": name.upper()}).status_code == 409
    renamed = name + " Ltd"
    assert client.patch(f"{V}/types/{tid}", headers=admin, json={"name": renamed}).json()["name"] == renamed
    assert client.patch(f"{V}/types/{tid}", headers=admin, json={"active": False}).json()["active"] is False
    # an inactive type cannot be used for a new business
    r = client.post(V, headers=admin, json={"name": "X " + uuid.uuid4().hex[:5], "business_type_id": tid})
    assert r.status_code == 422
    assert client.patch(f"{V}/types/{tid}", headers=admin, json={"active": True}).json()["active"] is True
    actions = {a["action"] for a in _audit(client, admin, entity_id=tid)}
    assert {"create", "update", "deactivate", "activate"} <= actions


def test_only_super_admin_manages_ventures(client, admin, make_user):
    venture = _new_venture(client, admin)
    for role in ("manager", "accountant"):
        h, _ = make_user(role)
        assert client.get(V, headers=h).status_code == 200
        assert client.get(f"{V}/{venture['id']}", headers=h).status_code == 200
        assert client.post(f"{V}/types", headers=h, json={"name": "Nope " + role}).status_code == 403
        assert client.patch(f"{V}/{venture['id']}", headers=h, json={"name": "Hacked"}).status_code == 403
        assert client.post(f"{V}/{venture['id']}/assets", headers=h, json={"asset_ids": [str(uuid.uuid4())]}).status_code == 403
    for role in ("staff", "viewer"):
        h, _ = make_user(role)
        assert client.get(V, headers=h).status_code == 403
    denied = _audit(client, admin, result="denied", module="business_ventures")
    assert denied, "refused venture changes must be recorded"


# ---------------------------------------------------------------- ventures

def test_venture_crud_search_and_filters(client, admin):
    v = _new_venture(client, admin, location="Adama Industrial Park")
    assert v["business_type"] == "Commercial Farming" and v["initial_capital"] == 100000
    assert client.post(V, headers=admin, json={"name": v["name"], "business_type_id": v["business_type_id"]}).status_code == 409
    found = client.get(V, headers=admin, params={"search": "adama industrial"}).json()
    assert [x["id"] for x in found] == [v["id"]]
    assert all(x["status"] == "active" for x in client.get(V, headers=admin, params={"status": "active"}).json())
    by_type = client.get(V, headers=admin, params={"type_id": v["business_type_id"]}).json()
    assert v["id"] in {x["id"] for x in by_type}
    r = client.patch(f"{V}/{v['id']}", headers=admin, json={"current_valuation": "150000", "notes": "Revalued"})
    assert r.status_code == 200 and r.json()["current_valuation"] == 150000
    new_type = _type_id(client, admin, "Livestock Farming")
    assert client.patch(f"{V}/{v['id']}", headers=admin, json={"business_type_id": new_type}).json()["business_type"] == "Livestock Farming"
    assert client.patch(f"{V}/{v['id']}", headers=admin, json={"status": "suspended"}).json()["status"] == "suspended"
    actions = [a["action"] for a in _audit(client, admin, entity_id=v["id"])]
    assert {"create", "update", "type_change", "suspend"} <= set(actions)
    change = next(a for a in _audit(client, admin, entity_id=v["id"]) if a["action"] == "type_change")
    assert change["previous_value"]["business_type"] == "Commercial Farming"
    assert change["new_value"]["business_type"] == "Livestock Farming"
    assert change["actor_name"] and change["actor_role"] == "super_admin" and change["module"] == "business_ventures"
    assert change["request_id"] and change["result"] == "success"


def test_revenue_can_be_recorded_against_a_venture(client, admin, accounts):
    v = _new_venture(client, admin)
    r = client.post("/api/v1/revenue", headers=admin, json={
        "business_unit_id": v["business_unit_id"], "account_id": accounts["cash"]["id"], "category": "sales",
        "amount": "2500", "txn_date": today(), "idempotency_key": new_key()})
    assert r.status_code == 201, r.text
    assert client.get(f"{V}/{v['id']}", headers=admin).json()["finance"]["revenue"] == 2500


# ---------------------------------------------------------------- assets

def test_assign_transfer_remove_assets_with_history(client, admin):
    a, b = _new_venture(client, admin), _new_venture(client, admin)
    truck = _new_asset(client, admin, "VEHICLES")
    excavator = _new_asset(client, admin, "MACHINES")
    generator = _new_asset(client, admin, "EQUIPMENT")
    r = client.post(f"{V}/{a['id']}/assets", headers=admin, json={"asset_ids": [truck, excavator, generator], "note": "Start-up"})
    assert r.status_code == 200 and len(r.json()["assigned"]) == 3
    # cannot silently take an asset that belongs to another business
    assert client.post(f"{V}/{b['id']}/assets", headers=admin, json={"asset_ids": [truck]}).status_code == 409
    r = client.post(f"{V}/{b['id']}/assets", headers=admin, json={"asset_ids": [truck], "transfer": True})
    assert r.status_code == 200 and len(r.json()["transferred"]) == 1
    da = client.get(f"{V}/{a['id']}", headers=admin).json()
    db_ = client.get(f"{V}/{b['id']}", headers=admin).json()
    assert {x["asset_id"] for x in da["assets"]} == {excavator, generator}
    assert [x["asset_id"] for x in db_["assets"]] == [truck]
    assert da["asset_history"][0]["end_reason"] == "transferred"
    assert {x["category_code"] for x in da["assets"]} == {"MACHINES", "EQUIPMENT"}
    r = client.delete(f"{V}/{a['id']}/assets/{generator}", headers=admin, params={"note": "Sold"})
    assert r.status_code == 200 and r.json()["asset_kept"] is True
    assert client.delete(f"{V}/{a['id']}/assets/{generator}", headers=admin).status_code == 404
    # the asset record itself is untouched (no duplicates, no deletion)
    assert client.get("/api/v1/vehicles", headers=admin, params={"category": "EQUIPMENT"}).status_code == 200
    avail = client.get(f"{V}/assets/available", headers=admin).json()["items"]
    assert sum(1 for x in avail if x["asset_id"] == truck) == 1
    assert next(x for x in avail if x["asset_id"] == truck)["current_venture"]["venture_id"] == b["id"]
    assert next(x for x in avail if x["asset_id"] == generator)["current_venture"] is None
    acts = {x["action"] for x in _audit(client, admin, module="business_ventures") if x["entity_id"] in (truck, generator)}
    assert {"assign", "transfer", "unassign"} <= acts


def test_assets_cannot_be_assigned_to_closed_business_or_unknown_ids(client, admin):
    v = _new_venture(client, admin)
    assert client.post(f"{V}/{v['id']}/assets", headers=admin, json={"asset_ids": [str(uuid.uuid4())]}).status_code == 422
    assert client.post(f"{V}/{v['id']}/assets", headers=admin, json={"asset_ids": [v["business_unit_id"]]}).status_code == 422
    client.patch(f"{V}/{v['id']}", headers=admin, json={"status": "closed"})
    assert client.post(f"{V}/{v['id']}/assets", headers=admin, json={"asset_ids": [_new_asset(client, admin)]}).status_code == 409


def test_new_asset_categories_register_through_existing_module(client, admin):
    for cat in ("EQUIPMENT", "ELECTRONICS", "FURNITURE", "OTHER_ASSETS"):
        uid = _new_asset(client, admin, cat)
        listed = client.get("/api/v1/vehicles", headers=admin, params={"category": cat}).json()
        assert uid in {x["business_unit_id"] for x in listed}
    assert client.post("/api/v1/vehicles", headers=admin, json={"name": "Bad", "category": "WEAPONS"}).status_code == 422


# ---------------------------------------------------------------- documents

def test_documents_upload_download_remove(client, admin):
    v = _new_venture(client, admin)
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF"
    r = client.post(f"{V}/{v['id']}/documents", headers=admin, files={"file": ("../../licence.pdf", pdf, "application/pdf")})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["filename"] == "licence.pdf"
    got = client.get(f"{V}/{v['id']}/documents/{doc['id']}", headers=admin)
    assert got.status_code == 200 and got.content == pdf
    assert client.post(f"{V}/{v['id']}/documents", headers=admin,
                       files={"file": ("evil.pdf", b"MZ\x90\x00", "application/pdf")}).status_code == 422
    assert client.post(f"{V}/{v['id']}/documents", headers=admin,
                       files={"file": ("run.exe", b"MZ", "application/octet-stream")}).status_code == 422
    assert client.delete(f"{V}/{v['id']}/documents/{doc['id']}", headers=admin).status_code == 200
    assert client.get(f"{V}/{v['id']}/documents/{doc['id']}", headers=admin).status_code == 404
    assert client.get(f"{V}/{v['id']}", headers=admin).json()["documents"] == []


# ---------------------------------------------------------------- users

def _target(client, admin, role="staff"):
    email = f"target-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/v1/users", headers=admin, json={"full_name": "Target User", "email": email, "role": role,
                                                          "password": STRONG_PASSWORD})
    assert r.status_code == 201
    return r.json()["id"], email


def test_user_filters_and_detail(client, admin):
    uid, email = _target(client, admin, "accountant")
    assert uid in {u["id"] for u in client.get("/api/v1/users", headers=admin, params={"role": "accountant"}).json()}
    d = client.get(f"/api/v1/users/{uid}", headers=admin).json()
    assert d["email"] == email and d["status"] == "active" and d["is_self"] is False
    assert any(a["action"] == "create" for a in d["recent_activity"])


def test_suspend_revoke_and_unsuspend(client, admin):
    uid, email = _target(client, admin)
    tokens = login(client, email, STRONG_PASSWORD)
    assert client.get(f"/api/v1/users/{uid}", headers=admin).json()["active_sessions"] >= 1
    r = client.post(f"/api/v1/users/{uid}/suspend", headers=admin, json={"reason": "Investigation"})
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    assert client.get("/api/v1/auth/me", headers=auth(tokens["access_token"])).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": STRONG_PASSWORD}).status_code in (401, 403)
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code in (401, 403)
    assert uid in {u["id"] for u in client.get("/api/v1/users", headers=admin, params={"status": "suspended"}).json()}
    assert client.post(f"/api/v1/users/{uid}/unsuspend", headers=admin).json()["status"] == "active"
    tokens = login(client, email, STRONG_PASSWORD)
    r = client.post(f"/api/v1/users/{uid}/revoke-sessions", headers=admin)
    assert r.status_code == 200 and r.json()["sessions_revoked"] >= 1
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code in (401, 403)
    acts = {a["action"] for a in _audit(client, admin, entity_id=uid)}
    assert {"create", "suspend", "unsuspend", "revoke_sessions"} <= acts


def test_role_change_is_audited(client, admin):
    uid, _ = _target(client, admin)
    assert client.patch(f"/api/v1/users/{uid}", headers=admin, json={"role": "manager"}).json()["role"] == "manager"
    entry = next(a for a in _audit(client, admin, entity_id=uid) if a["action"] == "role_change")
    assert entry["previous_value"] == {"role": "staff"} and entry["new_value"] == {"role": "manager"}


def test_delete_user_requires_confirmation_and_preserves_history(client, admin, accounts, vehicle_unit):
    uid, email = _target(client, admin, "staff")
    staff = auth(login(client, email, STRONG_PASSWORD)["access_token"])
    rev = client.post("/api/v1/revenue", headers=staff, json={
        "business_unit_id": vehicle_unit, "account_id": accounts["cash"]["id"], "category": "trip",
        "amount": "77", "txn_date": today(), "idempotency_key": new_key()})
    assert rev.status_code == 201
    # no confirmation / wrong confirmation -> refused and recorded
    assert client.request("DELETE", f"/api/v1/users/{uid}", headers=admin).status_code == 422
    assert client.request("DELETE", f"/api/v1/users/{uid}", headers=admin,
                          json={"confirm_email": "someone@else.com", "reason": "Left"}).status_code == 422
    r = client.request("DELETE", f"/api/v1/users/{uid}", headers=admin, json={"confirm_email": email.upper(), "reason": "Left the family business"})
    assert r.status_code == 200, r.text
    # gone from normal lists, cannot sign in, but still visible as deleted
    assert uid not in {u["id"] for u in client.get("/api/v1/users", headers=admin).json()}
    assert uid in {u["id"] for u in client.get("/api/v1/users", headers=admin, params={"status": "deleted"}).json()}
    assert client.get("/api/v1/auth/me", headers=staff).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": email, "password": STRONG_PASSWORD}).status_code in (401, 403)
    d = client.get(f"/api/v1/users/{uid}", headers=admin).json()
    assert d["status"] == "deleted" and d["deleted_by"]
    # history kept: the transaction and the deleted user's own audit records remain, with identity
    assert client.get(f"/api/v1/revenue/{rev.json()['id']}", headers=admin).status_code == 200
    by_user = _audit(client, admin, user_id=uid)
    assert by_user and all(a["user_email"] == email for a in by_user)
    deletion = next(a for a in _audit(client, admin, entity_id=uid) if a["action"] == "delete")
    assert deletion["previous_value"]["email"] == email and deletion["new_value"]["history_preserved"] is True
    refused = [a for a in _audit(client, admin, entity_id=uid, result="denied") if a["action"] == "delete"]
    assert len(refused) == 2
    # deleted again / mutating a deleted user
    assert client.request("DELETE", f"/api/v1/users/{uid}", headers=admin, json={"confirm_email": email, "reason": "x x"}).status_code == 409
    assert client.patch(f"/api/v1/users/{uid}", headers=admin, json={"active": True}).status_code == 404
    # e-mail cannot be reused to impersonate the deleted identity
    r = client.post("/api/v1/users", headers=admin, json={"full_name": "New", "email": email, "role": "staff", "password": STRONG_PASSWORD})
    assert r.status_code == 409 and "deleted account" in r.json()["detail"]


def test_delete_guards(client, admin, admin_tokens, make_user):
    me = client.get("/api/v1/auth/me", headers=admin).json()
    # self-deletion blocked
    r = client.request("DELETE", f"/api/v1/users/{me['id']}", headers=admin, json={"confirm_email": ADMIN_EMAIL, "reason": "test"})
    assert r.status_code == 400
    # non-super-admins cannot delete
    uid, email = _target(client, admin)
    for role in ("manager", "accountant", "staff", "viewer"):
        h, _ = make_user(role)
        assert client.request("DELETE", f"/api/v1/users/{uid}", headers=h, json={"confirm_email": email, "reason": "test"}).status_code == 403
        assert client.post(f"/api/v1/users/{uid}/suspend", headers=h, json={"reason": "test"}).status_code == 403
    assert client.get(f"/api/v1/users/{uid}", headers=admin).json()["status"] == "active"


def test_last_active_super_admin_guard(client, admin, monkeypatch):
    """Defense in depth: even if every other check passes, the last active
    super admin cannot be deleted, suspended, deactivated or demoted."""
    from app.api.v1 import users as users_api
    sid, semail = _target(client, admin, "super_admin")
    monkeypatch.setattr(users_api, "_active_super_admins", lambda db: 1)
    assert client.request("DELETE", f"/api/v1/users/{sid}", headers=admin, json={"confirm_email": semail, "reason": "test"}).status_code == 400
    assert client.post(f"/api/v1/users/{sid}/suspend", headers=admin, json={"reason": "test"}).status_code == 400
    assert client.patch(f"/api/v1/users/{sid}", headers=admin, json={"active": False}).status_code == 400
    assert client.patch(f"/api/v1/users/{sid}", headers=admin, json={"role": "viewer"}).status_code == 400
    monkeypatch.undo()
    assert client.request("DELETE", f"/api/v1/users/{sid}", headers=admin, json={"confirm_email": semail, "reason": "test"}).status_code == 200
    me = client.get("/api/v1/auth/me", headers=admin).json()
    assert client.get(f"/api/v1/users/{me['id']}", headers=admin).json()["status"] == "active"


# ---------------------------------------------------------------- audit integrity

def test_audit_log_is_append_only_in_the_database(client, admin):
    assert _audit(client, admin)  # there are rows
    engine = create_engine(TEST_DB)
    try:
        for sql in ("UPDATE audit_logs SET action = 'tampered'", "DELETE FROM audit_logs", "TRUNCATE audit_logs"):
            with pytest.raises(DBAPIError):
                with engine.begin() as conn:
                    conn.execute(text(sql))
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'tampered'")).scalar_one() == 0
    finally:
        engine.dispose()


def test_no_endpoint_can_modify_audit_logs(client, admin):
    entry = _audit(client, admin)[0]
    for method in ("DELETE", "PATCH", "PUT"):
        assert client.request(method, f"/api/v1/audit-logs/{entry['id']}", headers=admin).status_code in (404, 405)
    assert client.request("DELETE", "/api/v1/audit-logs", headers=admin).status_code in (404, 405)


def test_audit_records_carry_no_secrets(client, admin):
    uid, _ = _target(client, admin)
    client.post(f"/api/v1/users/{uid}/reset-password", headers=admin, json={"new_password": "Another-Strong-Pass-42"})
    blob = str(_audit(client, admin, entity_id=uid))
    assert STRONG_PASSWORD not in blob and "Another-Strong-Pass-42" not in blob
    assert "password_hash" not in blob and "$2b$" not in blob


def test_audit_search_and_module_filters(client, admin):
    v = _new_venture(client, admin)
    items = _audit(client, admin, q=v["name"][-6:])
    assert any(i["entity_id"] == v["id"] for i in items)
    assert all(i["module"] == "users" for i in _audit(client, admin, module="users"))
