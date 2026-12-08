"""API tests for BW AI Business Intelligence: RBAC, insufficient data,
provider failures (timeout / rate limit / budget / ungrounded output) and
the guarantee that simulations never write accounting records."""
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.intelligence import providers
from tests.conftest import new_key, today

BASE = "/api/v1/intelligence"


@pytest.fixture(scope="module")
def roles(make_user):
    return {r: make_user(r)[0] for r in ("manager", "accountant", "staff", "viewer")}


def _count(model):
    from app.core.database import SessionLocal
    with SessionLocal() as s:
        return s.execute(select(func.count()).select_from(model)).scalar()


# ---------------- RBAC ----------------

@pytest.mark.parametrize("path", ["/status", "/overview", "/forecasts?horizon=6", "/alerts", "/market", "/plans", "/reports", "/targets"])
def test_staff_and_viewer_cannot_read(client, roles, path):
    assert client.get(BASE + path, headers=roles["staff"]).status_code == 403
    assert client.get(BASE + path, headers=roles["viewer"]).status_code == 403


def test_unauthenticated_rejected(client):
    assert client.get(BASE + "/overview").status_code == 401


def test_accountant_reads_but_cannot_generate(client, roles):
    h = roles["accountant"]
    assert client.get(BASE + "/overview", headers=h).status_code == 200
    assert client.post(BASE + "/reports/executive", headers=h).status_code == 403
    assert client.post(BASE + "/targets", headers=h, json={"period_month": "2026-12", "metric": "revenue", "value": 1000}).status_code == 403
    assert client.get(BASE + "/market?include_pending=true", headers=h).status_code == 403


def test_manager_generates_but_cannot_manage_research(client, roles):
    h = roles["manager"]
    st = client.get(BASE + "/status", headers=h).json()
    assert st["can_generate"] is True and st["can_manage"] is False
    assert client.post(BASE + "/market/refresh", headers=h).status_code == 403
    r = client.post(BASE + "/reports/executive", headers=h)
    assert r.status_code == 201 and r.json()["payload"]["dashboard"]["engine_version"]


# ---------------- data / insufficient data ----------------

def test_overview_with_no_history_is_honest(client, admin):
    ov = client.get(BASE + "/overview", headers=admin).json()
    assert ov["coverage"]["complete_months"] < 6
    assert ov["health"]["score"] is None
    assert ov["summary"]["headline"]


def test_forecast_insufficient_data_and_validation(client, admin):
    r = client.get(BASE + "/forecasts?horizon=12", headers=admin)
    assert r.status_code == 200
    m = r.json()["metrics"]
    assert m["revenue"]["status"] == "insufficient_data" and m["revenue"]["forecast"] == []
    assert client.get(BASE + "/forecasts?horizon=7", headers=admin).status_code == 422
    assert client.get(BASE + "/forecasts?business_code=XYZ", headers=admin).status_code == 422


def test_overview_reflects_new_ledger_entry(client, admin, accounts, vehicle_unit):
    before = client.get(BASE + "/overview", headers=admin).json()["coverage"]["revenue_rows"]
    r = client.post("/api/v1/revenue", headers=admin, json={
        "business_unit_id": vehicle_unit, "account_id": accounts["cash"]["id"] if "cash" in accounts else next(iter(accounts.values()))["id"],
        "category": "trip_income", "amount": "1500", "txn_date": today(), "idempotency_key": new_key()})
    assert r.status_code in (200, 201), r.text
    after = client.get(BASE + "/overview", headers=admin).json()["coverage"]["revenue_rows"]
    assert after == before + 1


def test_market_research_is_cited(client, roles):
    items = client.get(BASE + "/market", headers=roles["accountant"]).json()["items"]
    assert len(items) >= 18
    for it in items:
        assert it["url"].startswith("http") and it["publisher"] and it["researched_on"] and it["fact_type"]


def test_alerts_contain_data_quality_findings(client, admin):
    body = client.get(BASE + "/alerts", headers=admin).json()
    assert set(body["counts"]) == {"critical", "high", "medium", "low"}
    keys = [a["key"] for a in body["items"]]
    assert len(keys) == len(set(keys))


def test_alert_notifications_are_deduplicated(client, admin):
    first = client.post(BASE + "/alerts/notify", headers=admin).json()["notifications_created"]
    second = client.post(BASE + "/alerts/notify", headers=admin).json()["notifications_created"]
    assert second == 0 and first >= 0


def test_plans_all_horizons(client, admin):
    for h in ("30d", "90d", "6m", "12m", "36m"):
        r = client.get(BASE + f"/plans?horizon={h}", headers=admin)
        assert r.status_code == 200 and r.json()["initiatives"], h
    assert client.get(BASE + "/plans?horizon=10y", headers=admin).status_code == 422


def test_targets_roundtrip(client, roles):
    h = roles["manager"]
    r = client.post(BASE + "/targets", headers=h, json={"period_month": "2026-11", "metric": "revenue", "value": 50000})
    assert r.status_code == 201
    items = client.get(BASE + "/targets", headers=h).json()["items"]
    assert any(t["period"] == "2026-11" and t["target"] == 50000 for t in items)
    assert client.post(BASE + "/targets", headers=h, json={"period_month": "2026-13", "metric": "revenue", "value": 1}).status_code == 422


# ---------------- simulator ----------------

def test_simulation_never_writes_ledger(client, roles, admin):
    from app.models.financial import ExpenseTransaction, RevenueTransaction
    rev, exp = _count(RevenueTransaction), _count(ExpenseTransaction)
    body = {"baseline": {"monthly_revenue": 200000, "monthly_direct_costs": 90000, "monthly_operating_costs": 50000, "starting_cash": 100000},
            "assumptions": {"months": 12, "price_change_pct": 10, "loan_amount": 500000, "loan_interest_rate_pct": 15, "loan_term_months": 24}}
    r = client.post(BASE + "/simulate", headers=roles["accountant"], json=body)
    assert r.status_code == 200 and "not recorded" in r.json()["label"]
    assert r.json()["baseline"]["source"] == "manual"
    assert client.post(BASE + "/simulate", headers=roles["accountant"], json={**body, "save": True}).status_code == 403
    saved = client.post(BASE + "/simulate", headers=roles["manager"], json={**body, "save": True, "title": "Loan test"})
    assert saved.status_code == 200 and saved.json()["saved_report_id"]
    assert (_count(RevenueTransaction), _count(ExpenseTransaction)) == (rev, exp)


def test_simulation_requires_baseline_without_history(client, admin):
    assert client.get(BASE + "/simulator/baseline", headers=admin).json()["available"] is False
    assert client.post(BASE + "/simulate", headers=admin, json={}).status_code == 422
    bad = {"baseline": {"monthly_revenue": 1, "monthly_direct_costs": 1, "monthly_operating_costs": 1}, "assumptions": {"months": 0}}
    assert client.post(BASE + "/simulate", headers=admin, json=bad).status_code == 422


# ---------------- advisor and provider failure modes ----------------

def test_advisor_deterministic_and_memory(client, roles):
    h = roles["manager"]
    r = client.post(BASE + "/advisor", headers=h, json={"question": "How is the business performing?"})
    assert r.status_code == 200
    body = r.json()
    assert body["phrased_by"] == "engine" and body["text"] and body["coverage"]
    cid = body["conversation_id"]
    r2 = client.post(BASE + "/advisor", headers=h, json={"question": "What are the biggest risks?", "conversation_id": cid})
    assert r2.json()["conversation_id"] == cid
    conv = client.get(BASE + f"/conversations/{cid}", headers=h).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    # another user cannot read it
    assert client.get(BASE + f"/conversations/{cid}", headers=roles["accountant"]).status_code == 404


@pytest.fixture
def ai_configured(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "anthropic")
    monkeypatch.setattr(settings, "AI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(settings, "AI_MONTHLY_BUDGET_USD", 10.0)
    monkeypatch.setattr(settings, "AI_PRICE_INPUT_PER_MTOK_USD", 1.0)
    monkeypatch.setattr(settings, "AI_PRICE_OUTPUT_PER_MTOK_USD", 5.0)


def _reply(text):
    return lambda url, headers, body: {"content": [{"type": "text", "text": text}], "usage": {"input_tokens": 100, "output_tokens": 50}}


def test_advisor_accepts_grounded_ai_wording(client, admin, ai_configured, monkeypatch):
    monkeypatch.setattr(providers, "_post", _reply("Records are still thin, so focus on entering every transaction."))
    body = client.post(BASE + "/advisor", headers=admin, json={"question": "What should management prioritize this month?"}).json()
    assert body["phrased_by"].startswith("anthropic:")
    assert body["deterministic_text"] != body["text"]


def test_advisor_rejects_invented_numbers(client, admin, ai_configured, monkeypatch):
    monkeypatch.setattr(providers, "_post", _reply("Revenue will be ETB 7,654,321 next year."))
    body = client.post(BASE + "/advisor", headers=admin, json={"question": "How is the business performing?"}).json()
    assert body["phrased_by"] == "engine" and "7,654,321" not in body["text"]
    assert "rejected" in body["ai_note"]


@pytest.mark.parametrize("error", ["AI provider unreachable (TimeoutError)", "AI provider rate limited", "AI provider HTTP 500"])
def test_advisor_falls_back_on_provider_errors(client, admin, ai_configured, monkeypatch, error):
    def boom(url, headers, body):
        raise providers.ProviderUnavailable(error)
    monkeypatch.setattr(providers, "_post", boom)
    r = client.post(BASE + "/advisor", headers=admin, json={"question": "What are the biggest risks?"})
    assert r.status_code == 200 and r.json()["phrased_by"] == "engine" and error in r.json()["ai_note"]


def test_budget_limit_blocks_calls(client, admin, ai_configured, monkeypatch):
    monkeypatch.setattr(settings, "AI_MONTHLY_BUDGET_USD", 0.0000001)
    monkeypatch.setattr(providers, "_post", _reply("x"))
    client.post(BASE + "/advisor", headers=admin, json={"question": "How is the business performing?"})  # spends > budget
    called = []
    monkeypatch.setattr(providers, "_post", lambda *a: called.append(1) or _reply("y")(*a))
    body = client.post(BASE + "/advisor", headers=admin, json={"question": "How is the business performing?"}).json()
    assert not called and "budget" in body["ai_note"]
    st = client.get(BASE + "/status", headers=admin).json()["ai"]
    assert st["configured"] and st["spent_this_month_usd"] > 0
    assert "test-key" not in str(st)


def test_live_research_unavailable_without_provider(client, admin):
    r = client.post(BASE + "/market/refresh", headers=admin)
    assert r.status_code == 503 and "Curated research remains available" in r.json()["detail"]


def test_ai_research_is_pending_until_approved(client, admin, roles, ai_configured, monkeypatch):
    item = ('[{"topic":"transport","title":"Test source on Ethiopian freight","publisher":"Example Publisher","published_on":"2026-11-01",'
            '"url":"https://example.org/freight-2026","reliability":"established_media","fact_type":"reported","findings":["A stated finding."],'
            '"business_lines":["VEHICLES"],"implications":"Interpretation."},{"title":"bad"}]')
    monkeypatch.setattr(providers, "_post", _reply(item))
    r = client.post(BASE + "/market/refresh?topic=transport", headers=admin)
    assert r.status_code == 200 and r.json()["rejected_malformed"] == 1 and len(r.json()["saved_pending_review"]) == 1
    public = client.get(BASE + "/market", headers=roles["manager"]).json()["items"]
    assert not any(i["url"] == "https://example.org/freight-2026" for i in public)
    pending = [i for i in client.get(BASE + "/market?include_pending=true", headers=admin).json()["items"] if i["status"] == "pending_review"]
    assert client.post(BASE + f"/market/{pending[0]['id']}/approve", headers=admin).status_code == 200
    assert any(i["url"] == "https://example.org/freight-2026" for i in client.get(BASE + "/market", headers=roles["manager"]).json()["items"])


def test_web_search_cost_is_tracked(client, admin, ai_configured, monkeypatch):
    from app.core.database import SessionLocal
    from app.models.intelligence import AIUsage
    monkeypatch.setattr(settings, "AI_WEB_SEARCH_PRICE_USD", 0.01)
    monkeypatch.setattr(providers, "_post", lambda url, headers, body: {
        "content": [{"type": "text", "text": "[]"}],
        "usage": {"input_tokens": 1_000_000, "output_tokens": 0, "server_tool_use": {"web_search_requests": 3}}})
    assert client.post(BASE + "/market/refresh?topic=macro", headers=admin).status_code == 200
    with SessionLocal() as s:
        last = s.execute(select(AIUsage).where(AIUsage.purpose == "market_research").order_by(AIUsage.created_at.desc())).scalars().first()
    assert float(last.estimated_cost_usd) == pytest.approx(1.0 + 0.03)


def test_background_job_researches_once_per_day(client, admin, ai_configured, monkeypatch):
    from app.api.v1 import intelligence as bi
    calls = []
    monkeypatch.setattr(providers, "_post", lambda url, headers, body: calls.append(body) or {
        "content": [{"type": "text", "text": "[]"}], "usage": {"input_tokens": 10, "output_tokens": 5}})
    bi._scan_alerts_job()
    bi._scan_alerts_job()
    bi._scan_alerts_job()
    assert len([c for c in calls if c.get("tools")]) <= 1  # at most one web-research attempt per day
