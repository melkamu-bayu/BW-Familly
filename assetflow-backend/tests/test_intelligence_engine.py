"""Unit tests for the Business Intelligence engine (pure functions, synthetic ledgers)."""
import math
from datetime import date

import pytest

from app.intelligence import alerts, forecasting, metrics, planner, simulator
from app.intelligence.advisor import answer, detect_intent
from app.intelligence.ledger import Ledger, LedgerRow, month_range
from app.intelligence.providers import numbers_grounded
from app.intelligence.research_seed import ITEMS

AS_OF = date(2026, 12, 8)


def row(kind, d, amount, category, code="VEHICLES", unit="u1", name="Truck 1"):
    return LedgerRow(kind, d, amount, category, unit, name, "vehicle", code, code.title())


def synthetic_ledger(months=24, last_month_revenue_factor=1.0, as_of=AS_OF):
    rows = []
    periods = month_range("2024-12", "2026-11")[-months:]
    for i, p in enumerate(periods):
        y, m = map(int, p.split("-"))
        season = 1 + 0.15 * math.sin(2 * math.pi * m / 12)
        rev = (100_000 + 2_000 * i) * season
        if i == len(periods) - 1:
            rev *= last_month_revenue_factor
        rows.append(row("revenue", date(y, m, 10), rev, "trip_income"))
        rows.append(row("revenue", date(y, m, 12), 30_000, "monthly_rent", "RENTAL_HOUSES", "u2", "House A"))
        rows.append(row("expense", date(y, m, 15), 40_000 + 500 * i, "fuel"))
        rows.append(row("expense", date(y, m, 20), 20_000, "salary"))
        rows.append(row("expense", date(y, m, 22), 10_000, "maintenance"))
    return Ledger(rows=rows, as_of=as_of, accounts_balance=500_000,
                  vehicles=[{"id": "v1", "unit_id": "u1", "name": "Truck 1", "business_code": "VEHICLES", "status": "active",
                             "purchase_price": 3_000_000, "current_value": 2_500_000, "mileage": 120_000}],
                  units=[{"id": "u1", "name": "Truck 1", "unit_type": "vehicle", "status": "active", "business_code": "VEHICLES", "business_name": "Vehicles", "deleted": False},
                         {"id": "u2", "name": "House A", "unit_type": "property", "status": "active", "business_code": "RENTAL_HOUSES", "business_name": "Rental", "deleted": False}])


# ---------------- forecasting ----------------

def test_forecast_insufficient_data_below_six_months():
    hist = {p: 100.0 for p in month_range("2026-07", "2026-11")}
    res = forecasting.forecast_series(hist, 12)
    assert res["status"] == "insufficient_data" and res["forecast"] == []


def test_forecast_caps_horizon_to_history_length():
    hist = {p: 100.0 + i for i, p in enumerate(month_range("2026-04", "2026-11"))}
    res = forecasting.forecast_series(hist, 24)
    assert res["status"] == "ok" and len(res["forecast"]) == 8
    assert any("only 8" in msg for msg in res["limitations"])


def test_forecast_intervals_widen_and_are_ordered():
    led = synthetic_ledger()
    res = forecasting.forecast_series(led.monthly("revenue"), 12)
    assert res["status"] == "ok" and len(res["forecast"]) == 12
    widths = [f["hi95"] - f["lo95"] for f in res["forecast"]]
    assert widths == sorted(widths)
    for f in res["forecast"]:
        assert f["lo95"] <= f["lo80"] <= f["value"] <= f["hi80"] <= f["hi95"]
    assert res["validation"]["comparison"], "holdout comparison must be reported"


def test_forecast_holdout_accuracy_on_trend():
    """Train on 18 months of a noiseless trend, check the next 6 within 5%."""
    vals = [1000 + 50 * i for i in range(24)]
    periods = month_range("2025-01", "2026-12")
    train = dict(zip(periods[:18], vals[:18]))
    res = forecasting.forecast_series(train, 6)
    for f, actual in zip(res["forecast"], vals[18:]):
        assert abs(f["value"] - actual) / actual < 0.05


def test_forecast_all_zero_series_is_insufficient():
    res = forecasting.forecast_series({p: 0.0 for p in month_range("2025-01", "2026-11")}, 6)
    assert res["status"] == "insufficient_data"


# ---------------- metrics ----------------

def test_empty_ledger_has_no_health_score_and_no_fabricated_values():
    led = Ledger(rows=[], as_of=AS_OF)
    ov = metrics.overview(led)
    assert ov["health"]["score"] is None
    assert ov["last_12_months"]["revenue"] == 0
    assert all(c["status"] != "ok" for c in ov["comparisons"])


def test_window_totals_and_comparisons():
    led = synthetic_ledger()
    t = metrics.window_totals(led, "2026-11", "2026-11")
    assert t["revenue"] > 0 and t["net_profit"] == pytest.approx(t["revenue"] - t["expenses"])
    assert t["gross_profit"] == pytest.approx(t["revenue"] - t["direct_costs"])
    comps = {c["key"] if "key" in c else c["label"]: c for c in metrics.comparisons(led)}
    assert all(c["status"] == "ok" for c in comps.values())
    hs = metrics.health_score(led)
    assert hs["score"] is not None and 0 <= hs["score"] <= 100


# ---------------- alerts ----------------

def test_no_transactions_is_critical():
    items = alerts.evaluate(Ledger(rows=[], as_of=AS_OF))
    assert items[0]["rule"] == "no_transactions" and items[0]["severity"] == "critical"
    for a in items:
        for k in ("what_happened", "evidence", "why_it_matters", "recommended_action", "urgency"):
            assert a[k]


def test_revenue_drop_raises_alert_and_no_duplicates():
    items = alerts.evaluate(synthetic_ledger(last_month_revenue_factor=0.4))
    rules = [a["rule"] for a in items]
    assert "revenue_decline" in rules
    keys = [a["key"] for a in items]
    assert len(keys) == len(set(keys))


def test_stable_business_has_no_financial_false_alarms():
    items = alerts.evaluate(synthetic_ledger())
    assert not [a for a in items if a["rule"] in ("revenue_decline", "negative_cash_flow", "unprofitable_unit") and a["severity"] in ("critical", "high")]


# ---------------- simulator ----------------

def test_simulator_baseline_needs_three_months():
    assert simulator.baseline_from_records(Ledger(rows=[], as_of=AS_OF)) is None
    b = simulator.baseline_from_records(synthetic_ledger())
    assert b and b.source == "records" and b.monthly_revenue > 0


def test_simulator_price_increase_and_loan():
    base = simulator.Baseline(monthly_revenue=100_000, monthly_direct_costs=40_000, monthly_operating_costs=30_000, starting_cash=10_000)
    same = simulator.simulate(base, simulator.Assumptions(months=12), "2027-01")
    up = simulator.simulate(base, simulator.Assumptions(months=12, price_change_pct=10), "2027-01")
    assert "not recorded" in up["label"]
    assert up["totals"]["net_profit"] == pytest.approx(same["totals"]["net_profit"] + 12 * 10_000, rel=1e-6)
    loan = simulator.simulate(base, simulator.Assumptions(months=12, loan_amount=120_000, loan_interest_rate_pct=12, loan_term_months=12), "2027-01")
    assert loan["months"][-1]["loan_principal"] > 0
    with pytest.raises(ValueError):
        simulator.simulate(simulator.Baseline(100, 10, 10, monthly_employee_costs=50), simulator.Assumptions(), "2027-01")


def test_simulator_warns_on_negative_cash():
    base = simulator.Baseline(monthly_revenue=10_000, monthly_direct_costs=8_000, monthly_operating_costs=5_000)
    res = simulator.simulate(base, simulator.Assumptions(months=6), "2027-01")
    assert any("negative" in w for w in res["warnings"])


# ---------------- planner ----------------

def test_plan_ranked_and_honest_without_data():
    plan = planner.generate_plan(Ledger(rows=[], as_of=AS_OF), ITEMS, "90d")
    scores = [i["score"] for i in plan["initiatives"]]
    assert scores == sorted(scores, reverse=True)
    assert plan["initiatives"][0]["key"] == "record_keeping"
    # With no records nothing may be quantified from the ledger.
    assert not any(i["quantified"] for i in plan["initiatives"])
    full = planner.generate_plan(synthetic_ledger(), ITEMS, "12m")
    fuel = [i for i in full["initiatives"] if i["key"] == "fuel_control"]
    assert fuel and fuel[0]["quantified"]["annual_saving"] > 0
    assert set(plan["scenarios"]) == {"conservative", "base", "optimistic"}
    with pytest.raises(ValueError):
        planner.generate_plan(Ledger(rows=[], as_of=AS_OF), ITEMS, "5y")


# ---------------- advisor & grounding ----------------

@pytest.mark.parametrize("q,intent", [
    ("Why did profit decrease?", "growth"),
    ("What will revenue be next 6 months?", "forecast"),
    ("Which assets are underutilized?", "underutilized"),
    ("What happens if fuel prices increase by 20%?", "whatif"),
    ("What are the biggest risks?", "risks"),
    ("ትርፍ እንዴት እንጨምራለን?", "improve_profit"),
])
def test_intents(q, intent):
    assert detect_intent(q) == intent


def test_advisor_answers_without_data_honestly():
    res = answer("How is the business performing?", Ledger(rows=[], as_of=AS_OF), ITEMS)
    assert "no revenue or expense" in res["text"].lower() or "not been recorded" in res["text"].lower() or res["uncertainty"]
    assert res["coverage"]["revenue_rows"] == 0


def test_advisor_whatif_returns_simulation_label():
    res = answer("What happens if fuel prices increase by 20%?", synthetic_ledger(), ITEMS)
    assert res["intent"] == "whatif"
    assert "not recorded" in res["simulation"]["label"]
    # only the fuel share of direct costs moves, so the hit is below 20% of all direct costs
    assert res["simulation"]["assumptions"]["purchase_cost_change_pct"] < 20


def test_numbers_grounded():
    facts = '{"revenue": 1234567.89, "margin": 12.5}'
    assert numbers_grounded("Revenue was ETB 1,234,568 in 2026 over 3 months", facts)[0]
    ok, bad = numbers_grounded("Revenue will reach ETB 9,999,999", facts)
    assert not ok and bad


def test_research_seed_has_required_citation_fields():
    slugs = set()
    for it in ITEMS:
        for k in ("slug", "title", "publisher", "url", "reliability", "fact_type", "findings", "topic"):
            assert it.get(k), (it.get("slug"), k)
        assert it["url"].startswith("https://")
        assert it["slug"] not in slugs
        slugs.add(it["slug"])


# ---------------- additions: regression, extra forecast series, streams ----------------

def test_linear_trend_regression_recovers_slope():
    vals = {p: 500 + 25 * i for i, p in enumerate(month_range("2025-06", "2026-11"))}
    fit = forecasting._linear_trend(list(vals.values()), 3)
    assert fit.params["slope_per_month"] == pytest.approx(25)
    assert fit.forecast[0] == pytest.approx(500 + 25 * 18)


def test_all_forecast_series_present_and_honest():
    from app.intelligence import service
    res = service.forecasts(synthetic_ledger(), 12)["metrics"]
    for key in ("revenue", "expenses", "direct_costs", "operating_costs", "gross_profit", "net_profit", "maintenance", "fuel", "utilization", "working_capital"):
        assert key in res, key
    assert res["working_capital"]["status"] == "not_supported" and res["working_capital"]["reason"]
    assert res["gross_profit"]["status"] == "ok"
    gp, np_ = res["gross_profit"]["forecast"][0]["value"], res["net_profit"]["forecast"][0]["value"]
    assert gp >= np_  # direct costs are a subset of all expenses
    assert all(0 <= f["value"] <= 100 for f in res["utilization"]["forecast"])
    empty = service.forecasts(Ledger(rows=[], as_of=AS_OF), 12)["metrics"]
    assert all(m["status"] in ("insufficient_data", "not_supported") for m in empty.values())


def test_revenue_streams_shares_sum_to_100():
    from app.intelligence import service
    rows = service.revenue_streams(synthetic_ledger())
    assert {r["category"] for r in rows} == {"trip_income", "monthly_rent"}
    assert sum(r["share_pct"] for r in rows) == pytest.approx(100, abs=0.2)
    assert service.revenue_streams(Ledger(rows=[], as_of=AS_OF)) == []


@pytest.mark.parametrize("q,var", [
    ("What would happen if operating expenses increased by 15%?", "operating"),
    ("What would happen if sales declined by 10%?", "revenue"),
])
def test_whatif_examples_from_brief(q, var):
    res = answer(q, synthetic_ledger(), ITEMS)
    assert res["intent"] == "whatif" and res["variable"] == var
    t = res["simulation"]["totals"]
    assert t["net_profit"] < t["baseline_net_profit"]  # both scenarios reduce profit
    assert res["links"]


def test_revenue_target_question():
    res = answer("How can we increase revenue by 20%?", synthetic_ledger(), ITEMS)
    assert res["intent"] == "revenue_target" and res["facts"]
