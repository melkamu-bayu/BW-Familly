"""Security & Active Sessions: list, revoke one, log out others, log out everywhere."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.services.sessions import describe_device
from tests.conftest import STRONG_PASSWORD, auth

UA_CHROME_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UA_SAFARI_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
UA_APP = "Dart/3.9 (dart:io)"


def _signin(client: TestClient, email: str, ua: str, ip: str = "196.188.1.10"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": STRONG_PASSWORD},
                    headers={"User-Agent": ua, "X-Forwarded-For": f"10.9.9.9, {ip}"})
    assert r.status_code == 200, r.text
    t = r.json()
    return auth(t["access_token"]), t


@pytest.fixture()
def three_devices(client, make_user):
    _, user = make_user("accountant")
    devices = {name: _signin(client, user["email"], ua, ip) for name, ua, ip in (
        ("laptop", UA_CHROME_WIN, "196.188.1.10"), ("phone", UA_SAFARI_IPHONE, "196.188.1.11"), ("app", UA_APP, "196.188.1.12"))}
    return user, devices


def _sessions(client, headers):
    r = client.get("/api/v1/auth/sessions", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_lists_own_sessions_with_current_marked(client, three_devices):
    user, d = three_devices
    data = _sessions(client, d["laptop"][0])
    items = data["items"]
    # the make_user login is a fourth session
    assert len(items) == 4
    assert items[0]["current"] is True and sum(i["current"] for i in items) == 1
    assert items[0]["browser"] == "Chrome" and items[0]["os"] == "Windows" and items[0]["device_type"] == "Computer"
    assert items[0]["ip_address"] == "196.188.1.10", "right-most X-Forwarded-For entry (added by our proxy) is used"
    assert items[0]["signed_in_at"] and items[0]["last_active_at"] and items[0]["status"] == "active"
    assert {i["client"] for i in items} >= {"Chrome on Windows", "Safari on iOS 18", "BW Family mobile app"}
    blob = str(data)
    assert d["laptop"][1]["refresh_token"] not in blob and d["laptop"][1]["access_token"] not in blob and "jti" not in blob
    assert "location" not in items[0], "no location is invented"


def test_session_survives_token_rotation(client, three_devices):
    _, d = three_devices
    before = {i["id"] for i in _sessions(client, d["phone"][0])["items"]}
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": d["phone"][1]["refresh_token"]}, headers={"User-Agent": UA_SAFARI_IPHONE})
    assert r.status_code == 200
    new = auth(r.json()["access_token"])
    after = _sessions(client, new)
    assert {i["id"] for i in after["items"]} == before
    assert next(i for i in after["items"] if i["current"])["client"] == "Safari on iOS 18"


def test_revoke_one_session_cuts_its_access_immediately(client, three_devices):
    _, d = three_devices
    laptop, phone = d["laptop"][0], d["phone"][0]
    phone_sid = _sessions(client, phone)["current_session_id"]
    r = client.delete(f"/api/v1/auth/sessions/{phone_sid}", headers=laptop)
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=phone).status_code == 401, "access token of a revoked session is refused"
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": d["phone"][1]["refresh_token"]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=laptop).status_code == 200
    assert phone_sid not in {i["id"] for i in _sessions(client, laptop)["items"]}
    # already revoked / unknown -> 404, never a 500
    assert client.delete(f"/api/v1/auth/sessions/{phone_sid}", headers=laptop).status_code == 404
    assert client.delete(f"/api/v1/auth/sessions/{uuid.uuid4()}", headers=laptop).status_code == 404
    assert client.delete("/api/v1/auth/sessions/not-a-uuid", headers=laptop).status_code == 422


def test_current_session_cannot_be_revoked_by_mistake(client, three_devices):
    _, d = three_devices
    sid = _sessions(client, d["laptop"][0])["current_session_id"]
    r = client.delete(f"/api/v1/auth/sessions/{sid}", headers=d["laptop"][0])
    assert r.status_code == 400
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).status_code == 200


def test_log_out_all_other_devices_keeps_this_one(client, three_devices):
    _, d = three_devices
    r = client.post("/api/v1/auth/sessions/revoke-others", headers=d["app"][0])
    assert r.status_code == 200 and r.json()["sessions_ended"] == 3
    assert client.get("/api/v1/auth/me", headers=d["app"][0]).status_code == 200
    for name in ("laptop", "phone"):
        assert client.get("/api/v1/auth/me", headers=d[name][0]).status_code == 401
    items = _sessions(client, d["app"][0])["items"]
    assert len(items) == 1 and items[0]["current"]
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": d["app"][1]["refresh_token"]}).status_code == 200


def test_log_out_everywhere_ends_every_session(client, three_devices):
    _, d = three_devices
    r = client.post("/api/v1/auth/sessions/revoke-all", headers=d["laptop"][0])
    assert r.status_code == 200 and r.json()["sessions_ended"] == 4
    for name in ("laptop", "phone", "app"):
        assert client.get("/api/v1/auth/me", headers=d[name][0]).status_code == 401
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": d[name][1]["refresh_token"]}).status_code == 401


def test_normal_logout_ends_the_session_server_side(client, three_devices):
    _, d = three_devices
    assert client.post("/api/v1/auth/logout", json={"refresh_token": d["phone"][1]["refresh_token"]}).status_code == 204
    assert client.get("/api/v1/auth/me", headers=d["phone"][0]).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": d["phone"][1]["refresh_token"]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).status_code == 200
    # logging out twice or with garbage is harmless
    assert client.post("/api/v1/auth/logout", json={"refresh_token": d["phone"][1]["refresh_token"]}).status_code == 204
    assert client.post("/api/v1/auth/logout", json={"refresh_token": "garbage"}).status_code == 204


def test_users_cannot_see_or_revoke_each_others_sessions(client, three_devices, make_user):
    victim, d = three_devices
    attacker, _ = make_user("manager")
    victim_sid = _sessions(client, d["laptop"][0])["current_session_id"]
    assert victim_sid not in str(_sessions(client, attacker))
    assert client.delete(f"/api/v1/auth/sessions/{victim_sid}", headers=attacker).status_code == 404
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).status_code == 200


def test_unauthenticated_and_invalid_requests_are_rejected(client):
    assert client.get("/api/v1/auth/sessions").status_code == 401
    assert client.post("/api/v1/auth/sessions/revoke-others").status_code == 401
    assert client.post("/api/v1/auth/sessions/revoke-all").status_code == 401
    assert client.delete(f"/api/v1/auth/sessions/{uuid.uuid4()}").status_code == 401
    assert client.get("/api/v1/auth/sessions", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401


def test_expired_session_is_not_listed_and_has_no_access(client, three_devices):
    from sqlalchemy import create_engine, text

    from tests.conftest import TEST_DB
    _, d = three_devices
    sid = _sessions(client, d["phone"][0])["current_session_id"]
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        conn.execute(text("UPDATE refresh_tokens SET expires_at = now() - interval '1 minute' WHERE session_id = :s"), {"s": sid})
    engine.dispose()
    assert client.get("/api/v1/auth/me", headers=d["phone"][0]).status_code == 401
    assert sid not in {i["id"] for i in _sessions(client, d["laptop"][0])["items"]}
    assert client.delete(f"/api/v1/auth/sessions/{sid}", headers=d["laptop"][0]).status_code == 404


def test_session_actions_are_audited_without_secrets(client, admin, three_devices):
    user, d = three_devices
    phone_sid = _sessions(client, d["phone"][0])["current_session_id"]
    client.delete(f"/api/v1/auth/sessions/{phone_sid}", headers=d["laptop"][0])
    client.post("/api/v1/auth/sessions/revoke-others", headers=d["laptop"][0])
    client.post("/api/v1/auth/logout", json={"refresh_token": d["laptop"][1]["refresh_token"]})
    logs = client.get("/api/v1/audit-logs", headers=admin, params={"user_id": user["id"], "module": "auth", "per_page": 50}).json()["items"]
    actions = {a["action"] for a in logs}
    assert {"session_revoke", "logout_others", "logout"} <= actions
    rev = next(a for a in logs if a["action"] == "session_revoke")
    assert rev["entity_id"] == phone_sid and rev["actor_name"] and rev["request_id"] and rev["result"] == "success"
    blob = str(logs)
    for t in (d["laptop"][1]["refresh_token"], d["laptop"][1]["access_token"], STRONG_PASSWORD):
        assert t not in blob


def test_admin_revocation_also_cuts_access_immediately(client, admin, three_devices):
    user, d = three_devices
    r = client.post(f"/api/v1/users/{user['id']}/revoke-sessions", headers=admin)
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).status_code == 401


def test_session_actions_are_rate_limited(client, make_user):
    headers, _ = make_user("viewer")
    codes = [client.delete(f"/api/v1/auth/sessions/{uuid.uuid4()}", headers=headers).status_code for _ in range(25)]
    assert 429 in codes and codes[0] == 404


def test_describe_device_never_guesses():
    assert describe_device(None) == {"browser": None, "os": None, "device_type": None, "client": None}
    assert describe_device("curl/8.5")["client"] is None
    assert describe_device(UA_CHROME_WIN)["client"] == "Chrome on Windows"
    app = describe_device("BWFamilyAssetManager (Android)")
    assert app["client"] == "BW Family mobile app" and app["os"] == "Android" and app["device_type"] == "Mobile app"
    assert describe_device("Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36")["os"] == "Android 14"


# ---------------------------------------------------------------- idle timeout

def _set_last_activity(session_id: str, minutes_ago: int):
    from sqlalchemy import create_engine, text

    from tests.conftest import TEST_DB
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        conn.execute(text("UPDATE refresh_tokens SET last_used_at = now() - make_interval(mins => :m) WHERE session_id = :s"),
                     {"m": minutes_ago, "s": session_id})
    engine.dispose()


def _last_activity(session_id: str):
    from sqlalchemy import create_engine, text

    from tests.conftest import TEST_DB
    engine = create_engine(TEST_DB)
    with engine.connect() as conn:
        v = conn.execute(text("SELECT extract(epoch FROM now() - max(last_used_at)) FROM refresh_tokens WHERE session_id = :s AND NOT revoked"),
                         {"s": session_id}).scalar()
    engine.dispose()
    return float(v)


def test_idle_limit_is_published(client, three_devices):
    _, d = three_devices
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).json()["idle_timeout_minutes"] == 15
    assert client.post("/api/v1/auth/activity", headers=d["laptop"][0]).json() == {"idle_timeout_minutes": 15}


def test_idle_session_is_signed_out_on_the_server(client, admin, three_devices):
    user, d = three_devices
    sid = _sessions(client, d["phone"][0])["current_session_id"]
    _set_last_activity(sid, 16)
    assert client.get("/api/v1/auth/me", headers=d["phone"][0]).status_code == 401
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": d["phone"][1]["refresh_token"]})
    assert r.status_code == 401 and "inactivity" in r.json()["detail"]
    assert sid not in {i["id"] for i in _sessions(client, d["laptop"][0])["items"]}
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).status_code == 200, "other sessions are not affected"
    logs = client.get("/api/v1/audit-logs", headers=admin, params={"entity_id": sid, "per_page": 20}).json()["items"]
    assert any(a["action"] == "idle_timeout" and a["module"] == "auth" for a in logs)


def test_just_under_the_limit_is_still_signed_in(client, three_devices):
    _, d = three_devices
    sid = _sessions(client, d["app"][0])["current_session_id"]
    _set_last_activity(sid, 14)
    assert client.get("/api/v1/auth/me", headers=d["app"][0]).status_code == 200
    assert _last_activity(sid) < 30, "a user request counts as activity"


def test_background_polling_and_token_refresh_are_not_activity(client, three_devices):
    _, d = three_devices
    sid = _sessions(client, d["laptop"][0])["current_session_id"]
    _set_last_activity(sid, 5)
    assert client.get("/api/v1/auth/sessions", headers={**d["laptop"][0], "X-Background-Request": "1"}).status_code == 200
    assert _last_activity(sid) > 290
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": d["laptop"][1]["refresh_token"]})
    assert r.status_code == 200
    assert _last_activity(sid) > 290, "refreshing tokens does not reset the idle clock"
    # an activity heartbeat does
    assert client.post("/api/v1/auth/activity", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).status_code == 200
    assert _last_activity(sid) < 30


def test_background_polling_cannot_keep_an_idle_session_alive(client, three_devices):
    _, d = three_devices
    sid = _sessions(client, d["laptop"][0])["current_session_id"]
    _set_last_activity(sid, 16)
    r = client.get("/api/v1/notifications", headers={**d["laptop"][0], "X-Background-Request": "1"})
    assert r.status_code == 401


def test_idle_sign_out_by_the_app_is_audited(client, admin, three_devices):
    _, d = three_devices
    sid = _sessions(client, d["phone"][0])["current_session_id"]
    assert client.post("/api/v1/auth/logout", json={"refresh_token": d["phone"][1]["refresh_token"], "reason": "idle"}).status_code == 204
    logs = client.get("/api/v1/audit-logs", headers=admin, params={"entity_id": sid, "per_page": 20}).json()["items"]
    assert any(a["action"] == "idle_logout" for a in logs)
    assert client.post("/api/v1/auth/logout", json={"refresh_token": "x", "reason": "sideways"}).status_code == 422


def test_cors_allows_the_background_header(client):
    """The admin site may run on another origin; its polling sends X-Background-Request."""
    from app.core.config import settings
    origin = settings.CORS_ORIGINS[0] if settings.CORS_ORIGINS else "http://127.0.0.1:4173"
    r = client.options("/api/v1/auth/sessions", headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization,x-background-request"})
    assert r.status_code == 200, r.text
    assert "x-background-request" in r.headers.get("access-control-allow-headers", "").lower()


# ---------------------------------------------------------------- user-chosen idle timeout

def test_idle_setting_defaults_to_15_minutes(client, make_user):
    h, _ = make_user("viewer")
    s = client.get("/api/v1/auth/me/security", headers=h).json()
    assert s == {"idle_timeout_minutes": 15, "is_default": True, "default": 15, "min": 1, "max": 15, "options": [1, 2, 3, 5, 10, 15]}
    assert client.get("/api/v1/auth/me", headers=h).json()["idle_timeout_minutes"] == 15


@pytest.mark.parametrize("bad", [0, -1, 16, 60, 1000, 5.5, "5", None, True])
def test_idle_setting_rejects_values_outside_1_to_15(client, make_user, bad):
    h, _ = make_user("viewer")
    r = client.put("/api/v1/auth/me/security", headers=h, json={"idle_timeout_minutes": bad})
    assert r.status_code == 422, (bad, r.text)
    assert client.get("/api/v1/auth/me/security", headers=h).json()["idle_timeout_minutes"] == 15


def test_idle_setting_cannot_bypass_the_maximum_in_the_database(client):
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import IntegrityError

    from tests.conftest import TEST_DB
    engine = create_engine(TEST_DB)
    try:
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(text("UPDATE users SET idle_timeout_minutes = 30"))
    finally:
        engine.dispose()


def test_idle_setting_is_saved_and_shared_by_all_devices(client, admin, three_devices):
    user, d = three_devices
    r = client.put("/api/v1/auth/me/security", headers=d["laptop"][0], json={"idle_timeout_minutes": 3})
    assert r.status_code == 200 and r.json()["idle_timeout_minutes"] == 3 and r.json()["is_default"] is False
    # the mobile app sees it on its next heartbeat or sign-in
    assert client.post("/api/v1/auth/activity", headers=d["app"][0]).json() == {"idle_timeout_minutes": 3}
    assert client.get("/api/v1/auth/me", headers=d["phone"][0]).json()["idle_timeout_minutes"] == 3
    # changed from the app, seen on the web
    client.put("/api/v1/auth/me/security", headers=d["app"][0], json={"idle_timeout_minutes": 10})
    assert client.get("/api/v1/auth/me/security", headers=d["laptop"][0]).json()["idle_timeout_minutes"] == 10
    logs = client.get("/api/v1/audit-logs", headers=admin, params={"user_id": user["id"], "action": "idle_setting_change"}).json()["items"]
    assert {(a["previous_value"]["idle_timeout_minutes"], a["new_value"]["idle_timeout_minutes"]) for a in logs} == {(15, 3), (3, 10)}


def test_chosen_timeout_applies_to_existing_sessions_each_on_its_own_activity(client, three_devices):
    _, d = three_devices
    sids = {k: _sessions(client, v[0])["current_session_id"] for k, v in d.items()}
    client.put("/api/v1/auth/me/security", headers=d["laptop"][0], json={"idle_timeout_minutes": 2})
    _set_last_activity(sids["phone"], 3)      # idle longer than the new 2-minute limit
    _set_last_activity(sids["app"], 1)        # within it
    assert client.get("/api/v1/auth/me", headers=d["phone"][0]).status_code == 401
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": d["phone"][1]["refresh_token"]})
    assert r.status_code == 401 and r.json()["detail"] == "You have been logged out due to inactivity. Please sign in again."
    # an idle device never signs out an active one
    assert client.get("/api/v1/auth/me", headers=d["app"][0]).status_code == 200
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).status_code == 200


def test_one_minute_timeout(client, three_devices):
    _, d = three_devices
    client.put("/api/v1/auth/me/security", headers=d["laptop"][0], json={"idle_timeout_minutes": 1})
    sid = _sessions(client, d["laptop"][0])["current_session_id"]
    _set_last_activity(sid, 2)
    assert client.get("/api/v1/auth/me", headers=d["laptop"][0]).status_code == 401


def test_users_cannot_change_each_others_setting(client, make_user):
    a, _ = make_user("viewer")
    b, b_user = make_user("viewer")
    client.put("/api/v1/auth/me/security", headers=a, json={"idle_timeout_minutes": 2})
    assert client.get("/api/v1/auth/me/security", headers=b).json()["idle_timeout_minutes"] == 15
    assert client.put("/api/v1/auth/me/security", json={"idle_timeout_minutes": 2}).status_code == 401


# ---------------------------------------------------------------- client IP behind the hosting proxies

@pytest.mark.parametrize("xff,expected", [
    ("196.188.1.10, 10.0.250.1", "196.188.1.10"),            # edge, then internal ingress: the device, not the proxy
    ("6.6.6.6, 196.188.1.10, 10.0.250.1", "196.188.1.10"),   # forged left-most entry is ignored
    ("196.188.1.10", "196.188.1.10"),
    ("10.1.2.3, 10.0.250.1", "10.1.2.3"),                    # all internal: the left-most is the device
    ("garbage, 196.188.1.10", "196.188.1.10"),
])
def test_client_ip_skips_internal_proxies(xff, expected):
    from types import SimpleNamespace

    from app.core.audit_context import client_ip
    req = SimpleNamespace(headers={"x-forwarded-for": xff}, client=SimpleNamespace(host="10.0.250.9"))
    assert client_ip(req) == expected
