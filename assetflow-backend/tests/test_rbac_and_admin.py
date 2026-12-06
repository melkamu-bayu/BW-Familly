import uuid

from tests.conftest import STRONG_PASSWORD, new_key, today


def test_viewer_cannot_write(client, make_user, accounts, vehicle_unit):
    viewer, _ = make_user("viewer")
    payload = {"business_unit_id": vehicle_unit, "account_id": accounts["cash"]["id"], "category": "trip",
               "amount": "10", "txn_date": today(), "idempotency_key": new_key()}
    assert client.post("/api/v1/revenue", headers=viewer, json=payload).status_code == 403
    assert client.get("/api/v1/revenue", headers=viewer).status_code == 200


def test_staff_cannot_delete_or_transfer(client, make_user, admin, accounts, vehicle_unit):
    staff, _ = make_user("staff")
    r = client.post("/api/v1/revenue", headers=staff, json={
        "business_unit_id": vehicle_unit, "account_id": accounts["cash"]["id"], "category": "trip",
        "amount": "10", "txn_date": today(), "idempotency_key": new_key()})
    assert r.status_code == 201
    assert client.delete(f"/api/v1/revenue/{r.json()['id']}", headers=staff).status_code == 403
    assert client.post("/api/v1/accounts/transfer", headers=staff, json={
        "from_account_id": accounts["cash"]["id"], "to_account_id": accounts["bank"]["id"],
        "amount": "1", "transfer_date": today(), "idempotency_key": new_key()}).status_code == 403


def test_non_admins_blocked_from_admin_surfaces(client, make_user):
    for role in ("manager", "accountant", "staff", "viewer"):
        headers, _ = make_user(role)
        assert client.get("/api/v1/users", headers=headers).status_code == 403
        assert client.post("/api/v1/users", headers=headers, json={
            "full_name": "x", "email": f"x{uuid.uuid4().hex[:6]}@e.com", "role": "super_admin",
            "password": STRONG_PASSWORD}).status_code == 403
        assert client.get("/api/v1/backup/manifest", headers=headers).status_code == 403
        assert client.post("/api/v1/accounts", headers=headers, json={
            "name": "x", "account_type": "cash"}).status_code == 403


def test_audit_log_visible_to_manager_not_staff(client, make_user):
    manager, _ = make_user("manager")
    staff, _ = make_user("staff")
    assert client.get("/api/v1/audit-logs", headers=manager).status_code == 200
    assert client.get("/api/v1/audit-logs", headers=staff).status_code == 403


def test_notification_generation_requires_permission(client, make_user, admin):
    viewer, _ = make_user("viewer")
    manager, _ = make_user("manager")
    assert client.post("/api/v1/notifications/generate", headers=viewer).status_code == 403
    assert client.post("/api/v1/notifications/generate", headers=manager).status_code == 200


def test_user_management_rules(client, admin, admin_tokens):
    email = f"Mixed.Case{uuid.uuid4().hex[:6]}@Example.com"
    weak = client.post("/api/v1/users", headers=admin, json={
        "full_name": "W", "email": email, "role": "staff", "password": "weak"})
    assert weak.status_code == 422
    bad_role = client.post("/api/v1/users", headers=admin, json={
        "full_name": "W", "email": email, "role": "god", "password": STRONG_PASSWORD})
    assert bad_role.status_code == 422
    created = client.post("/api/v1/users", headers=admin, json={
        "full_name": "Case User", "email": email, "role": "staff", "password": STRONG_PASSWORD})
    assert created.status_code == 201 and created.json()["email"] == email.lower()
    dup = client.post("/api/v1/users", headers=admin, json={
        "full_name": "Dup", "email": email.upper(), "role": "staff", "password": STRONG_PASSWORD})
    assert dup.status_code == 409

    me = client.get("/api/v1/auth/me", headers=admin).json()
    assert client.patch(f"/api/v1/users/{me['id']}", headers=admin, json={"active": False}).status_code == 400
    assert client.patch(f"/api/v1/users/{me['id']}", headers=admin, json={"role": "viewer"}).status_code == 400

    roles = {r["name"] for r in client.get("/api/v1/roles", headers=admin).json()}
    assert {"super_admin", "manager", "accountant", "staff", "viewer"} <= roles


def test_deactivated_user_loses_access_immediately(client, admin, make_user):
    headers, user = make_user("staff")
    assert client.patch(f"/api/v1/users/{user['id']}", headers=admin, json={"active": False}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": user["email"], "password": STRONG_PASSWORD}).status_code == 401


def test_admin_password_reset(client, admin, make_user):
    _, user = make_user("viewer")
    r = client.post(f"/api/v1/users/{user['id']}/reset-password", headers=admin,
                    json={"new_password": "Brand-New-Secret-77"})
    assert r.status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": user["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": user["email"], "password": "Brand-New-Secret-77"}).status_code == 200


def test_audit_trail_records_user_admin_actions(client, admin):
    page = client.get("/api/v1/audit-logs", headers=admin, params={"entity_type": "user", "per_page": 200}).json()
    actions = {item["action"] for item in page["items"]}
    assert {"create", "update", "password_reset"} <= actions
    assert page["total"] >= len(page["items"])
