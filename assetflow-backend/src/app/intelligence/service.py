"""Assembles dashboard payloads, forecasts and executive reports."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.intelligence import ENGINE_VERSION
from app.intelligence import alerts as alert_engine
from app.intelligence.forecasting import combine_difference, forecast_series
from app.intelligence.ledger import DIRECT_COST_CATEGORIES, Ledger, load_ledger, month_key
from app.intelligence.metrics import overview
from app.intelligence.planner import generate_plan
from app.models.intelligence import BusinessTarget, MarketResearchItem


def research_items(db: Session, *, include_pending: bool = False) -> list[dict]:
    stmt = select(MarketResearchItem).order_by(MarketResearchItem.published_on.desc().nullslast())
    if not include_pending:
        stmt = stmt.where(MarketResearchItem.status == "approved")
    else:
        stmt = stmt.where(MarketResearchItem.status != "archived")
    today = date.today()
    out = []
    for r in db.execute(stmt).scalars().all():
        out.append({
            "id": str(r.id), "slug": r.slug, "topic": r.topic, "title": r.title, "publisher": r.publisher,
            "published_on": r.published_on.isoformat() if r.published_on else None,
            "researched_on": r.researched_on.isoformat(), "review_after": r.review_after.isoformat() if r.review_after else None,
            "stale": bool(r.review_after and r.review_after < today), "url": r.url, "reliability": r.reliability,
            "fact_type": r.fact_type, "findings": r.findings or [], "business_lines": r.business_lines or [],
            "implications": r.implications, "status": r.status, "origin": r.origin,
        })
    return out


def targets_vs_actuals(db: Session, ledger: Ledger) -> list[dict]:
    from app.intelligence.metrics import window_totals

    rows = db.execute(select(BusinessTarget).order_by(BusinessTarget.period_month.desc())).scalars().all()
    out = []
    for t in rows[:36]:
        filters = {} if t.business_code == "ALL" else {"business_code": t.business_code}
        actual_t = window_totals(ledger, t.period_month, t.period_month, **filters)
        actual = actual_t.get(t.metric)
        target = float(t.value)
        out.append({
            "id": str(t.id), "period": t.period_month, "metric": t.metric, "business_code": t.business_code,
            "target": target, "actual": actual,
            "achievement_pct": round(actual / target * 100, 1) if actual is not None and target else None,
            "complete": t.period_month < f"{ledger.as_of.year:04d}-{ledger.as_of.month:02d}",
        })
    return out


FORECAST_METRICS = {
    "revenue": {"label": "Revenue", "kind": "revenue"},
    "expenses": {"label": "Expenses", "kind": "expense"},
    "direct_costs": {"label": "Direct costs", "kind": "expense", "categories": frozenset(DIRECT_COST_CATEGORIES)},
    "operating_costs": {"label": "Operating costs (all expenses except direct costs)", "kind": "expense", "exclude": frozenset(DIRECT_COST_CATEGORIES)},
    "maintenance": {"label": "Maintenance & spare parts", "kind": "expense", "categories": frozenset({"maintenance", "spare_parts"})},
    "fuel": {"label": "Fuel", "kind": "expense", "categories": frozenset({"fuel"})},
    "inventory_purchases": {"label": "Inventory purchases (shop demand proxy)", "kind": "expense", "categories": frozenset({"inventory_purchase"})},
}


def forecasts(ledger: Ledger, horizon: int, business_code: str | None = None) -> dict:
    filters = {"business_code": business_code} if business_code and business_code != "ALL" else {}
    out = {}
    for key, spec in FORECAST_METRICS.items():
        series = ledger.monthly(spec["kind"], categories=spec.get("categories"), exclude_categories=spec.get("exclude"), **filters)
        res = forecast_series(series, horizon)
        res["label"] = spec["label"]
        out[key] = res
    out["gross_profit"] = {**combine_difference(out["revenue"], out["direct_costs"]), "label": "Gross profit (revenue - direct costs)"}
    out["net_profit"] = {**combine_difference(out["revenue"], out["expenses"]), "label": "Net profit = net cash flow (cash-basis ledger)"}
    out["utilization"] = {**forecast_series(utilization_series(ledger, business_code), horizon), "label": "Asset utilization % (vehicles & machines earning revenue)",
                          "unit": "%"}
    if out["utilization"]["status"] == "ok":
        out["utilization"]["limitations"].append("Denominator is today's count of active vehicles/machines; assets added or sold earlier are not reflected.")
        for f in out["utilization"]["forecast"]:
            for k in ("value", "lo80", "hi80", "lo95", "hi95"):
                f[k] = max(0.0, min(100.0, f[k]))
    out["working_capital"] = {"status": "not_supported", "label": "Working capital", "forecast": [], "history": [], "horizon_provided": 0, "limitations": [],
                              "reason": "The system stores current balances (cash, receivables, payables, stock) but not their month-end history, "
                                        "so a working-capital trend cannot be forecast yet. Current working capital is shown on the overview."}
    return {
        "as_of": ledger.as_of.isoformat(), "scope": business_code or "ALL", "horizon_requested": horizon,
        "coverage": ledger.coverage(), "metrics": out,
        "assumptions": [
            "Future months behave like the recorded past (same mix of business, prices and costs) unless changed in the simulator.",
            "The ledger is cash basis: profit equals net cash flow from recorded transactions.",
            "Unrecorded transactions are not included.",
        ],
        "influencing_factors": [
            "Diesel prices and supply (trucks, machines, cement production)",
            "Inflation (~15% in mid-2026) and birr depreciation (imported parts)",
            "Public construction spending (machine hire, building materials)",
            "Central bank gold purchasing policy (gold project)",
        ],
        "methodology": "See docs/AI_BUSINESS_INTELLIGENCE.md: eligibility by months of history, holdout model selection, sqrt-horizon error ranges.",
        "engine_version": ENGINE_VERSION,
    }


def utilization_series(ledger: Ledger, business_code: str | None = None) -> dict[str, float]:
    """Monthly % of active vehicles/machines that recorded any revenue."""
    assets = {u["id"] for u in ledger.units if u.get("unit_type") in ("vehicle", "machine") and u.get("status") == "active"
              and u.get("category_code", "VEHICLES") in ("VEHICLES", "MACHINES")
              and not u.get("deleted") and (not business_code or business_code == "ALL" or u.get("business_code") == business_code)}
    months = ledger.monthly("revenue")
    if not assets or not months:
        return {}
    earning: dict[str, set] = {m: set() for m in months}
    for r in ledger.rows:
        if r.kind == "revenue" and r.unit_id in assets:
            m = month_key(r.txn_date)
            if m in earning:
                earning[m].add(r.unit_id)
    return {m: round(100 * len(earning[m]) / len(assets), 1) for m in months}


def executive_summary(ledger: Ledger, research: list[dict]) -> dict:
    ov = overview(ledger)
    al = alert_engine.evaluate(ledger)
    plan = generate_plan(ledger, research, "90d")
    cov = ov["coverage"]
    going_well, deteriorating, attention, opportunities = [], [], [], []

    for c in ov["comparisons"]:
        if c["status"] != "ok":
            continue
        ch = c["change"]
        if ch["revenue_pct"] is not None and ch["revenue_pct"] >= 5:
            going_well.append(f"Revenue up {ch['revenue_pct']}% ({c['label'].lower()}).")
        if ch["revenue_pct"] is not None and ch["revenue_pct"] <= -5:
            deteriorating.append(f"Revenue down {abs(ch['revenue_pct'])}% ({c['label'].lower()}).")
        if ch["net_margin_pts"] is not None and ch["net_margin_pts"] >= 2:
            going_well.append(f"Net margin improved {ch['net_margin_pts']} points ({c['label'].lower()}).")
        if ch["net_margin_pts"] is not None and ch["net_margin_pts"] <= -2:
            deteriorating.append(f"Net margin fell {abs(ch['net_margin_pts'])} points ({c['label'].lower()}).")
    best = next((b for b in ov["business_lines"] if b["net_profit"] > 0), None)
    if best:
        going_well.append(f"{best['name']} is the strongest business line: {best['net_profit']:,.0f} ETB net profit in the last 12 months.")
    for a in al:
        if a["severity"] in ("critical", "high"):
            attention.append(f"[{a['severity']}] {a['title']} - {a['recommended_action']}")
        elif a["category"] == "financial" and a["rule"] in ("revenue_decline", "margin_deterioration", "expense_increase"):
            deteriorating.append(a["title"] + ".")
    for i in plan["initiatives"][:3]:
        opportunities.append(f"{i['title']} (priority score {i['score']}).")
    for r in research:
        if r["topic"] in ("construction", "mining") and r.get("status", "approved") == "approved" and not r.get("stale"):
            opportunities.append(f"Market: {r['title']} ({r['publisher']}, {r['published_on'] or 'date not stated'}).")
            if len(opportunities) >= 5:
                break
    if cov["revenue_rows"] + cov["expense_rows"] == 0:
        headline = ("BW Family's business structure is set up (vehicles, machines, rental houses, shop and gold project), "
                    "but no revenue or expense has been recorded yet, so performance cannot be measured. Recording transactions is the first priority.")
    else:
        l12 = ov["last_12_months"]
        headline = (f"Last 12 months: revenue ETB {l12['revenue']:,.0f}, expenses ETB {l12['expenses']:,.0f}, "
                    f"net profit ETB {l12['net_profit']:,.0f}" + (f" ({l12['net_margin_pct']}% margin)." if l12["net_margin_pct"] is not None else "."))
    return {
        "headline": headline,
        "going_well": going_well or ["Nothing can be identified as improving yet: comparisons need records for the earlier period."],
        "deteriorating": deteriorating or ["No deterioration detected in recorded figures."],
        "needs_attention": attention or ["No critical or high alerts."],
        "opportunities": opportunities,
        "priorities": [i["title"] for i in plan["initiatives"][:5]],
        "basis": "Generated from recorded transactions, alert rules, the 90-day planner and approved market research; see each section for evidence.",
    }


def revenue_streams(ledger: Ledger) -> list[dict]:
    """Revenue by (business line, revenue category) over the last 12 complete
    months, with share of total. Product/service level profitability."""
    from app.intelligence.metrics import _month_bounds, last_complete_month
    from app.intelligence.ledger import shift_month

    end_m = last_complete_month(ledger.as_of)
    start, _ = _month_bounds(shift_month(end_m, -11))
    _, end = _month_bounds(end_m)
    sums: dict[tuple, float] = {}
    names: dict[str, str] = {}
    for r in ledger.rows:
        if r.kind == "revenue" and start <= r.txn_date <= end:
            k = (r.business_code, r.category)
            sums[k] = sums.get(k, 0.0) + r.amount
            names[r.business_code] = r.business_name
    total = sum(sums.values())
    rows = [{"business_code": b, "business_name": names[b], "category": c, "revenue": round(v, 2),
             "share_pct": round(100 * v / total, 1) if total else None} for (b, c), v in sums.items()]
    return sorted(rows, key=lambda x: x["revenue"], reverse=True)


def dashboard(db: Session) -> dict:
    ledger = load_ledger(db)
    research = research_items(db)
    ov = overview(ledger)
    al = alert_engine.evaluate(ledger)
    return {
        **ov,
        "alerts": al,
        "alert_counts": {s: sum(1 for a in al if a["severity"] == s) for s in ("critical", "high", "medium", "low")},
        "summary": executive_summary(ledger, research),
        "targets": targets_vs_actuals(db, ledger),
        "revenue_streams": revenue_streams(ledger),
        "engine_version": ENGINE_VERSION,
    }
