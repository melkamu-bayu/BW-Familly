"""Strategic growth planner.

Initiatives come from a fixed, documented catalogue. Each one is included
only when its trigger is met by BW Familly's own records or by an approved
market-research item, and it cites that evidence. Financial impacts are
calculated only from recorded figures (e.g. "5% of last 12 months' fuel
spend"); when the records needed are missing the initiative says which
inputs are required instead of guessing. Ratings (1-5) are management
judgements encoded in the catalogue and labelled as such.

Ranking score (0-100) = 20 x weighted average of:
  impact 30%, return 20%, feasibility 15%, (6 - cost) 15%,
  (6 - time to benefit) 10%, (6 - risk) 10%
"""
from __future__ import annotations

from app.intelligence.ledger import Ledger
from app.intelligence.ledger import shift_month
from app.intelligence.metrics import _month_bounds, asset_utilization, cash_position, last_complete_month, overview, window_totals

HORIZONS = {
    "30d": {"label": "30-day improvement plan", "max_time": 1},
    "90d": {"label": "90-day growth strategy", "max_time": 2},
    "6m": {"label": "Six-month business plan", "max_time": 3},
    "12m": {"label": "Annual growth strategy", "max_time": 4},
    "36m": {"label": "Three-year strategic outlook", "max_time": 5},
}
SCENARIOS = {"conservative": {"revenue": 0.5, "cost": 1.2}, "base": {"revenue": 1.0, "cost": 1.0}, "optimistic": {"revenue": 1.3, "cost": 0.9}}


def score(r: dict) -> float:
    w = 0.30 * r["impact"] + 0.20 * r["return"] + 0.15 * r["feasibility"] + 0.15 * (6 - r["cost"]) \
        + 0.10 * (6 - r["time_to_benefit"]) + 0.10 * (6 - r["risk"])
    return round(w * 20, 1)


def _research(research: list[dict], slug: str) -> dict | None:
    for item in research:
        if item["slug"] == slug and item.get("status", "approved") == "approved":
            return {"slug": item["slug"], "title": item["title"], "publisher": item["publisher"],
                    "published_on": item.get("published_on"), "url": item["url"]}
    return None


def initiatives(ledger: Ledger, research: list[dict]) -> list[dict]:
    cov = ledger.coverage()
    lm = last_complete_month(ledger.as_of)
    ttm = window_totals(ledger, shift_month(lm, -11), lm) if cov["complete_months"] else None
    y_start, _ = _month_bounds(shift_month(lm, -11))
    _, y_end = _month_bounds(lm)
    fuel_12m = ledger.total("expense", y_start, y_end, categories=frozenset({"fuel"}))
    util = asset_utilization(ledger)
    cash = cash_position(ledger)
    out: list[dict] = []

    def add(key, title, line, objective, actions, evidence, ratings, kpis, risks, quantified=None, inputs_needed=None):
        out.append({
            "key": key, "title": title, "business_line": line, "objective": objective, "actions": actions,
            "evidence": [e for e in evidence if e], "ratings": ratings, "ratings_basis": "management judgement encoded in the planner catalogue (hypothesis)",
            "score": score(ratings), "kpis": kpis, "risks": risks, "quantified": quantified, "inputs_needed": inputs_needed or [],
        })

    if cov["revenue_rows"] + cov["expense_rows"] < 30 or cov["complete_months"] < 3:
        add("record_keeping", "Record every transaction in the system", "ALL",
            "Give management reliable monthly profit, cash and asset figures within 30 days.",
            ["Each business line enters income and expenses the same day (mobile app works offline).",
             "Enter past months from receipts, starting with the most recent.",
             "Weekly 15-minute check that every vehicle, house and the shop has entries."],
            [{"type": "records", "detail": f"{cov['revenue_rows']} revenue and {cov['expense_rows']} expense records on file."}],
            {"impact": 5, "return": 5, "feasibility": 5, "cost": 1, "time_to_benefit": 1, "risk": 1},
            ["Days with transactions recorded per business line", "Complete months of history"],
            ["Staff time; incomplete back-entry of past months."])

    for p in ledger.properties:
        if p["monthly_rent"] <= 0:
            add(f"set_rent:{p['id']}", f"Set and collect rent for {p['name']}", "RENTAL_HOUSES",
                "Turn the house into a recorded, collected income stream.",
                ["Agree or confirm the lease and enter the monthly rent.", "Record each payment when received.",
                 "If in Addis Ababa, apply rent increases only on renewal and within the city's cap."],
                [{"type": "records", "detail": f"Monthly rent recorded as ETB 0 (status '{p['status']}')."},
                 {"type": "research", **(_research(research, "addis-rent-cap-2026-27") or {})} if _research(research, "addis-rent-cap-2026-27") else None],
                {"impact": 4, "return": 5, "feasibility": 5, "cost": 1, "time_to_benefit": 1, "risk": 1},
                ["Monthly rent collected vs due", "Vacancy days"], ["Tenant default", "Rent-control limits on increases"],
                inputs_needed=["Agreed monthly rent for this house"])

    if ledger.vehicles:
        fuel_ev = _research(research, "fuel-prices-apr-2026")
        quantified = None
        if fuel_12m > 0:
            saving = round(fuel_12m * 0.05, 2)
            quantified = {"annual_saving": saving, "investment": 0.0, "monthly_operating_cost": 0.0,
                          "basis": f"5% of recorded fuel spend over the last 12 months (ETB {fuel_12m:,.0f}); 5% is a planning assumption, adjust in the simulator."}
        add("fuel_control", "Fuel cost control for trucks and machines", "VEHICLES",
            "Cut fuel cost per trip / per machine-hour.",
            ["Log litres and km (or hours) for every refuel.", "Compare litres per 100 km across vehicles monthly.",
             "Plan routes and loads to avoid empty return trips.", "Investigate vehicles consuming far above the fleet average."],
            [{"type": "records", "detail": f"{len(ledger.vehicles)} vehicles/machines registered; fuel spend on file ETB {fuel_12m:,.0f}."},
             {"type": "research", **fuel_ev} if fuel_ev else None],
            {"impact": 4, "return": 4, "feasibility": 4, "cost": 2, "time_to_benefit": 2, "risk": 2},
            ["Litres per 100 km by vehicle", "Fuel cost as % of transport revenue"], ["Driver resistance", "Measurement discipline"],
            quantified=quantified, inputs_needed=None if quantified else ["Recorded fuel expenses (category 'fuel')"])

        rev_vehicles = ledger.total("revenue", y_start, y_end, business_code="VEHICLES")
        fuel_share = fuel_12m / rev_vehicles if rev_vehicles > 0 else None
        add("rate_review", "Review transport and machine-hire rates for fuel costs", "VEHICLES",
            "Keep trip margins intact after fuel price rises.",
            ["Add a fuel-adjustment clause to new contracts.", "Re-quote regular customers using current diesel prices.",
             "Track margin per trip after each fuel price change."],
            [{"type": "calculation", "detail": f"Fuel is {round(fuel_share * 100, 1)}% of recorded vehicle revenue; a 16.6% diesel rise needs about {round(fuel_share * 16.6, 1)}% higher rates to hold margins."}
             if fuel_share else {"type": "records", "detail": "Fuel share of revenue not yet computable (needs fuel and trip income records)."},
             {"type": "research", **fuel_ev} if fuel_ev else None],
            {"impact": 4, "return": 5, "feasibility": 3, "cost": 1, "time_to_benefit": 2, "risk": 3},
            ["Average rate per km / per hour", "Trip margin %"], ["Customers switching to cheaper transporters"],
            inputs_needed=None if fuel_share else ["Fuel expenses and trip income per vehicle"])

    if util["status"] == "ok" and util["active_assets"] and util["earning_assets"] < util["active_assets"]:
        idle = util["active_assets"] - util["earning_assets"]
        earners = [a for a in util["assets"] if a["earning"]]
        avg = sum(a["revenue"] for a in earners) / len(earners) if earners else 0
        add("redeploy_idle", f"Put {idle} idle vehicle(s)/machine(s) back to work", "VEHICLES",
            "Raise fleet utilization.",
            ["Confirm each idle asset's condition.", "Offer idle machines for hire on public infrastructure projects.",
             "Sell or lease assets that stay idle for 90 days."],
            [{"type": "records", "detail": f"{idle} of {util['active_assets']} active assets earned nothing in {util['window_days']} days."},
             {"type": "research", **(_research(research, "cement-market-jul-2026") or {})} if _research(research, "cement-market-jul-2026") else None],
            {"impact": 4, "return": 4, "feasibility": 3, "cost": 2, "time_to_benefit": 2, "risk": 2},
            ["Utilization %", "Revenue per vehicle per month"], ["Repair costs before redeployment"],
            quantified={"monthly_revenue": round(avg * idle, 2), "investment": 0.0, "monthly_operating_cost": 0.0,
                        "basis": f"idle assets x average 30-day revenue of earning assets (ETB {avg:,.0f})"} if avg > 0 else None)

    construction = _research(research, "cement-market-jul-2026")
    add("infrastructure_hire", "Target machine hire to public construction projects", "MACHINES",
        "Secure longer contracts for machines from road, energy and urban projects.",
        ["List machines with hourly/daily rates and availability.", "Register with regional road authorities and contractors as a plant-hire supplier.",
         "Bid for sub-contracts with fuel-adjustment terms."],
        [{"type": "research", **construction} if construction else None,
         {"type": "records", "detail": f"{len([v for v in ledger.vehicles if v['business_code'] == 'MACHINES'])} machines registered."}],
        {"impact": 4, "return": 3, "feasibility": 3, "cost": 2, "time_to_benefit": 3, "risk": 3},
        ["Contracted machine-days per month", "Days sales outstanding on contracts"], ["Late payment by contractors", "Security conditions on remote sites"],
        inputs_needed=["Machine hire rates and expected contract days"])

    if any(u["business_code"] == "SHOP" for u in ledger.units):
        add("shop_stock_plan", "Stock planning and supplier diversification for the shop", "SHOP",
            "Avoid stock-outs and buy before price jumps.",
            ["Set reorder levels from actual monthly sales.", "Keep at least two suppliers for cement and rebar.",
             "Record every purchase and sale to see real margins per product."],
            [{"type": "records", "detail": f"{len(ledger.low_stock)} product(s) at or below reorder level."},
             {"type": "research", **construction} if construction else None],
            {"impact": 3, "return": 3, "feasibility": 4, "cost": 2, "time_to_benefit": 2, "risk": 2},
            ["Stock-out days", "Gross margin per product"], ["Cash tied up in stock", "Price volatility"],
            inputs_needed=["Product purchase and sale records"])

    gold = _research(research, "gold-nbe-premium-nov-2026")
    if any(u["business_code"] == "PROJECT" for u in ledger.units) and gold:
        add("gold_buyer_readiness", "Prepare the gold project for buyer and premium changes", "PROJECT",
            "Protect gold revenue if the central bank premium or buying channel changes.",
            ["Record every gold sale with weight, purity and price received.", "Model a premium cut in the simulator (price change).",
             "Keep licences and purity certificates ready for any licensed buyer."],
            [{"type": "research", **gold}, {"type": "research", **(_research(research, "gold-private-banks-imf") or {})}],
            {"impact": 3, "return": 3, "feasibility": 4, "cost": 1, "time_to_benefit": 3, "risk": 2},
            ["Price received per gram vs world price", "Monthly gold sales recorded"], ["Policy timing is uncertain"],
            inputs_needed=["Gold sales records (weight, purity, price)"])

    runway = cash["runway_months"]["value"]
    if runway is None or runway < 3:
        add("cash_reserve", "Build a cash reserve of 3 months of expenses", "ALL",
            "Absorb fuel shocks, repairs and late payments without new borrowing.",
            ["Set aside a fixed share of monthly profit.", "Keep the reserve in a separate account.",
             "Review before any new investment."],
            [{"type": "records", "detail": f"Cash runway: {runway} months." if runway is not None else "Runway not computable yet (needs 3 months of expenses)."},
             {"type": "research", **(_research(research, "nbe-policy-rate-nov-2026") or {})} if _research(research, "nbe-policy-rate-nov-2026") else None],
            {"impact": 3, "return": 2, "feasibility": 4, "cost": 2, "time_to_benefit": 3, "risk": 1},
            ["Months of expenses covered by cash"], ["Lower short-term investment capacity"])

    fx = _research(research, "birr-rate-dec-2026")
    if ledger.vehicles and fx:
        add("fx_parts_buffer", "Reduce exposure to imported spare-parts price rises", "VEHICLES",
            "Limit the impact of birr depreciation on repair costs.",
            ["Keep a small stock of fast-moving parts (filters, tyres) bought at current prices.",
             "Standardise vehicle models where possible to share parts."],
            [{"type": "research", **fx}],
            {"impact": 2, "return": 3, "feasibility": 3, "cost": 3, "time_to_benefit": 3, "risk": 2},
            ["Parts cost per vehicle per month"], ["Cash tied up in parts stock"])

    if ledger.receivables > 0:
        add("collect_receivables", "Collect customer balances", "SHOP",
            "Turn credit sales into cash.", ["Call customers with overdue balances weekly.", "Limit new credit to customers who pay on time."],
            [{"type": "records", "detail": f"ETB {ledger.receivables:,.0f} owed by {ledger.receivable_count} customer(s)."}],
            {"impact": 3, "return": 4, "feasibility": 4, "cost": 1, "time_to_benefit": 1, "risk": 2},
            ["Receivables balance", "Days to collect"], ["Customer relationships"],
            quantified={"one_off_cash": ledger.receivables, "basis": "current outstanding customer balances"})

    if any(v.get("current_value") is None and v.get("purchase_price") is None for v in ledger.vehicles):
        add("asset_register", "Complete the asset register (values, purchase dates)", "VEHICLES",
            "Measure return on each vehicle and machine.", ["Enter purchase price, date and current value for every vehicle and machine."],
            [{"type": "records", "detail": "Vehicles/machines without value on file."}],
            {"impact": 2, "return": 3, "feasibility": 5, "cost": 1, "time_to_benefit": 1, "risk": 1},
            ["Assets with values recorded"], [])

    if ttm and ttm["revenue"] > 0 and util["status"] == "ok" and (util["utilization_pct"] or 0) >= 85:
        add("capacity_expansion", "Evaluate adding a vehicle or machine", "VEHICLES",
            "Grow capacity where demand already exceeds the fleet.",
            ["Use the simulator with the purchase price, expected monthly revenue and running costs.", "Only proceed if payback is within the asset's useful life and cash reserve stays above 3 months."],
            [{"type": "records", "detail": f"Fleet utilization {util['utilization_pct']}%."},
             {"type": "research", **(_research(research, "nbe-policy-rate-nov-2026") or {})} if _research(research, "nbe-policy-rate-nov-2026") else None],
            {"impact": 4, "return": 3, "feasibility": 3, "cost": 5, "time_to_benefit": 4, "risk": 4},
            ["Payback months", "Utilization after purchase"], ["High interest rates", "Demand may not hold"],
            inputs_needed=["Purchase price, expected monthly revenue and costs"])

    out.sort(key=lambda i: i["score"], reverse=True)
    return out


def _time_ok(init: dict, horizon: str) -> bool:
    return init["ratings"]["time_to_benefit"] <= HORIZONS[horizon]["max_time"]


def generate_plan(ledger: Ledger, research: list[dict], horizon: str) -> dict:
    if horizon not in HORIZONS:
        raise ValueError(f"Unknown horizon {horizon}")
    ov = overview(ledger)
    chosen = [i for i in initiatives(ledger, research) if _time_ok(i, horizon)]
    scenarios = {}
    for name, f in SCENARIOS.items():
        rev = sum((i["quantified"] or {}).get("monthly_revenue", 0) * 12 + (i["quantified"] or {}).get("annual_saving", 0) for i in chosen) * f["revenue"]
        inv = sum((i["quantified"] or {}).get("investment", 0) for i in chosen) * f["cost"]
        scenarios[name] = {"annual_benefit_quantified": round(rev, 2), "investment_quantified": round(inv, 2), "revenue_factor": f["revenue"], "cost_factor": f["cost"]}
    unquantified = [i["title"] for i in chosen if not i["quantified"]]
    months = {"30d": 1, "90d": 3, "6m": 6, "12m": 12, "36m": 36}[horizon]
    timeline = []
    for idx, i in enumerate(chosen):
        start = 0 if i["ratings"]["time_to_benefit"] <= 2 else min(months - 1, months // 3)
        timeline.append({"initiative": i["title"], "start_month": start + 1, "benefit_from_month": min(months, start + i["ratings"]["time_to_benefit"])})
    return {
        "horizon": horizon, "title": HORIZONS[horizon]["label"],
        "current_position": {
            "coverage": ov["coverage"], "health": {"score": ov["health"]["score"], "band": ov["health"]["band"], "reason": ov["health"]["reason"]},
            "last_12_months": ov["last_12_months"], "cash": {k: v["value"] for k, v in ov["cash"].items()},
        },
        "objectives": list(dict.fromkeys(i["objective"] for i in chosen))[:5],
        "initiatives": chosen,
        "scenarios": scenarios,
        "scenario_note": "Scenarios scale only the quantified benefits (revenue x0.5/1.0/1.3, costs x1.2/1.0/0.9). "
                         + (f"{len(unquantified)} initiative(s) are not quantified because the records needed are missing." if unquantified else ""),
        "timeline": timeline,
        "risks": sorted({r for i in chosen for r in i["risks"]}),
        "success_indicators": sorted({k for i in chosen for k in i["kpis"]}),
        "disclaimer": "A plan is a set of recommendations, not a guarantee of results. Estimates are labelled with their basis.",
    }
