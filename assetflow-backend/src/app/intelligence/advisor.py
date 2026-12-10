"""AI Business Growth Advisor.

Pipeline for every question:
  1. Detect the intent (keyword rules, English + common Amharic terms).
  2. Compute the answer with the same engine as the dashboard (metrics,
     forecasts, alerts, planner, simulator, research) -> facts + draft text.
  3. Optionally let a configured language model rephrase the draft in the
     user's language; accept it only if every number in it is grounded in
     the computed facts. Otherwise return the deterministic draft.
The model never sees raw tables and never computes numbers.
"""
from __future__ import annotations

import json
import re

from app.intelligence import alerts as alert_engine
from app.intelligence.forecasting import combine_difference, forecast_series
from app.intelligence.ledger import Ledger, month_key, month_range, shift_month
from app.intelligence.metrics import _month_bounds, asset_utilization, business_lines, last_complete_month, overview
from app.intelligence.planner import generate_plan
from app.intelligence.simulator import Assumptions, baseline_from_records, simulate

INTENTS = [
    ("whatif", r"what if|what (would|will) happen|what happens if|ቢጨምር|ቢቀንስ|if .*(increase|rise|decline|drop|fall|go up|go down)"),
    ("revenue_target", r"(increase|grow|raise).*(revenue|sales).*\d+\s*%|\d+\s*%.*(more revenue|revenue growth)"),
    ("forecast", r"forecast|project(ed|ion)|predict|next (year|month|quarter)|next \d+ (months?|years?)|outlook|will .* be (next|in)|ትንበያ|የሚቀጥለው"),
    ("risks", r"risk|threat|danger|warning|alert|ስጋት|አደጋ"),
    ("underutilized", r"underutili[sz]ed|idle|utili[sz]ation|not working|unused|ስራ ፈት"),
    ("costs", r"consum|too much money|expens|cost|spend|ወጪ"),
    ("returns", r"highest return|most profitable|best (business|performing)|returns?|which .* (earn|profit)"),
    ("expansion", r"expand|expansion|grow the business|open new|ማስፋፋት"),
    ("market", r"market|opportunit|ethiopia|industry|competitor|ገበያ|ዕድል|እድል"),
    ("improve_profit", r"improve profit|increase profit|profitab|ትርፍ.*(ጨም|መጨመር)"),
    ("priorities", r"prioriti|priority|focus|this month|what should (we|management|i) do|ቅድሚያ"),
    ("growth", r"growing|growth|losing money|making money|profit|loss|ትርፍ|ኪሳራ|እያደግን"),
    ("performance", r"how (is|are|am)|perform|doing|health|overview|summary|status|ሁኔታ|አፈጻጸም"),
]

AMHARIC = re.compile(r"[ሀ-፿]")


VARIABLE_LABELS = {"operating": "operating expenses (incl. salaries)", "employee": "employee costs", "expenses": "all expenses",
                   "fuel": "fuel costs", "price": "prices", "revenue": "sales volume"}

# Where the supporting records live in the admin web (shown under each answer).
RECORD_LINKS = {
    "performance": [("Revenue & expense records", "/transactions"), ("Profit & loss report", "/reports")],
    "growth": [("Revenue & expense records", "/transactions"), ("Profit & loss report", "/reports")],
    "costs": [("Expense records", "/transactions"), ("Profit & loss report", "/reports")],
    "underutilized": [("Vehicles & machines", "/vehicles"), ("Revenue records", "/transactions")],
    "returns": [("Vehicles & machines", "/vehicles"), ("Rental houses", "/properties"), ("Shop", "/shop"), ("Business ventures", "/ventures")],
    "risks": [("Accounts", "/accounts"), ("Revenue & expense records", "/transactions")],
    "default": [("Revenue & expense records", "/transactions"), ("Reports", "/reports")],
}


def detect_intent(question: str) -> str:
    q = question.lower()
    for name, pattern in INTENTS:
        if re.search(pattern, q):
            return name
    return "help"


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"ETB {v:,.0f}"


def _pct(text: str) -> float | None:
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(%|percent|በመቶ)", text.lower())
    return float(m.group(1)) if m else None


def _no_data_note(cov: dict) -> str | None:
    if cov["revenue_rows"] + cov["expense_rows"] == 0:
        return ("No revenue or expense transactions are recorded yet, so I cannot measure performance. "
                "Everything below about BW Family's own results will become available as transactions are entered.")
    if cov["complete_months"] < 3:
        return f"Only {cov['complete_months']} complete month(s) of records exist; figures are early indications, not trends."
    return None


def answer(question: str, ledger: Ledger, research: list[dict], *, previous: dict | None = None) -> dict:
    intent = detect_intent(question)
    if intent == "help" and previous and previous.get("intent") == "whatif" and _pct(question) is not None:
        intent = "whatif"
        question = f"{previous.get('variable', 'revenue')} {previous.get('direction', 'increase')} {_pct(question)}%"
    ov = overview(ledger)
    cov = ov["coverage"]
    note = _no_data_note(cov)
    facts: list[dict] = []
    table = None
    chart = None
    sources: list[dict] = []
    actions: list[str] = []
    uncertainty = note or "Figures are calculated from recorded transactions; anything not recorded is not included."
    extra: dict = {}

    def fact(label, value, unit="ETB", source="ledger"):
        facts.append({"label": label, "value": value, "unit": unit, "source": source})

    l12 = ov["last_12_months"]
    if intent in ("performance", "growth", "improve_profit"):
        fact("Revenue, last 12 months", l12["revenue"])
        fact("Expenses, last 12 months", l12["expenses"])
        fact("Net profit, last 12 months", l12["net_profit"])
        fact("Net margin, last 12 months", l12["net_margin_pct"], "%")
        fact("Cash & bank balance", ov["cash"]["cash_and_bank"]["value"], source="accounts")
        h = ov["health"]
        if h["score"] is not None:
            fact("Business health score", h["score"], "/100", "health score")
        lines = [f"Over the last 12 complete months BW Family recorded revenue of {_fmt(l12['revenue'])}, expenses of {_fmt(l12['expenses'])} "
                 f"and net profit of {_fmt(l12['net_profit'])}" + (f" (margin {l12['net_margin_pct']}%)." if l12["net_margin_pct"] is not None else ".")]
        comp = next((c for c in ov["comparisons"] if c["key"] == "quarter"), None)
        if comp and comp["status"] == "ok":
            ch = comp["change"]
            lines.append(f"Quarter on quarter, revenue changed {ch['revenue_pct']}% and net profit {ch['net_profit_pct']}%.")
            fact("Revenue change, quarter on quarter", ch["revenue_pct"], "%")
        if intent == "growth":
            verdict = ("making money" if l12["net_profit"] > 0 else "losing money" if l12["net_profit"] < 0 else "breaking even")
            lines.insert(0, f"On recorded figures the business is {verdict}." if cov["revenue_rows"] else "")
        if h["score"] is not None:
            lines.append(f"The health score is {h['score']}/100 ({h['band']}).")
        if intent == "improve_profit" or intent == "performance":
            plan = generate_plan(ledger, research, "90d")
            actions = [f"{i['title']} (priority score {i['score']})" for i in plan["initiatives"][:4]]
        table = {"columns": ["Business line", "Revenue", "Expenses", "Net profit", "Margin %"],
                 "rows": [[b["name"], b["revenue"], b["expenses"], b["net_profit"], b["net_margin_pct"]] for b in ov["business_lines"]]}
        text = " ".join(x for x in lines if x)

    elif intent == "forecast":
        rev = forecast_series(ledger.monthly("revenue"), 12)
        exp = forecast_series(ledger.monthly("expense"), 12, non_negative=True)
        prof = combine_difference(rev, exp)
        if prof["status"] != "ok":
            text = ("I can't give a reliable forecast yet: " + (rev.get("reason") or prof.get("reason", "")) +
                    " Until then, use the what-if simulator with your own expected figures - results there are clearly marked as assumptions.")
            fact("Complete months of history", cov["complete_months"], "months")
        else:
            total_rev = sum(p["value"] for p in rev["forecast"])
            total_prof = sum(p["value"] for p in prof["forecast"])
            lo, hi = sum(p["lo80"] for p in prof["forecast"]), sum(p["hi80"] for p in prof["forecast"])
            fact(f"Forecast revenue, next {rev['horizon_provided']} months", round(total_rev, 2), source=rev["method_label"])
            fact(f"Forecast net profit, next {prof['horizon_provided']} months", round(total_prof, 2), source=prof["method_label"])
            fact("80% range, net profit (low)", round(lo, 2))
            fact("80% range, net profit (high)", round(hi, 2))
            text = (f"Based on {rev['months_of_history']} months of records ({rev['method_label']}), revenue over the next {rev['horizon_provided']} months "
                    f"is projected at about {_fmt(total_rev)} and net profit at about {_fmt(total_prof)}, with an 80% range of {_fmt(lo)} to {_fmt(hi)}.")
            uncertainty = (rev["interval_note"] + " " + " ".join(rev["limitations"] + prof["limitations"])).strip()
            chart = {"type": "forecast", "series": {"revenue": rev, "net_profit": prof}}

    elif intent == "risks":
        al = alert_engine.evaluate(ledger)[:5]
        text = f"The {len(al)} most important risks right now:" if al else "No risk rules are triggered on the current records."
        table = {"columns": ["Severity", "Risk", "Why it matters", "Action"],
                 "rows": [[a["severity"], a["title"], a["why_it_matters"], a["recommended_action"]] for a in al]}
        for a in al:
            if a["estimated_impact_etb"] is not None:
                fact(a["title"], a["estimated_impact_etb"], source=a["impact_basis"])
        market = [r for r in research if r.get("topic") in ("macro", "transport", "mining")][:3]
        if market:
            text += " External risks from current Ethiopian market research are listed under sources."
            sources = market

    elif intent == "costs":
        first = shift_month(last_complete_month(ledger.as_of), -11)
        start, _ = _month_bounds(first)
        _, end = _month_bounds(last_complete_month(ledger.as_of))
        cats: dict[str, float] = {}
        for r in ledger.expense_rows:
            if start <= r.txn_date <= end:
                cats[r.category] = cats.get(r.category, 0) + r.amount
        top = sorted(cats.items(), key=lambda kv: kv[1], reverse=True)[:6]
        units = sorted(((u["name"], ledger.total("expense", start, end, unit_id=u["id"])) for u in ledger.units), key=lambda x: x[1], reverse=True)[:5]
        if not top:
            text = "No expenses are recorded yet, so I cannot say which operations consume the most money."
        else:
            total = sum(cats.values())
            text = f"Over the last 12 complete months the largest recorded cost categories are {', '.join(f'{c.replace(chr(95), chr(32))} ({_fmt(v)}, {round(v / total * 100)}%)' for c, v in top[:3])}."
            for c, v in top:
                fact(f"Expenses: {c.replace('_', ' ')}", round(v, 2))
            table = {"columns": ["Unit", "Total expenses"], "rows": [[n, v] for n, v in units]}
            actions = ["Review the top category's transactions for avoidable spend.", "Compare cost per unit of output (per trip, per machine-hour) across assets."]

    elif intent == "returns":
        lines = business_lines(ledger)
        ranked = sorted((u for b in lines for u in b["units"] if u["revenue"] > 0), key=lambda u: u["net_profit"], reverse=True)
        if not ranked:
            text = "No revenue is recorded yet for any business line, so returns cannot be compared."
        else:
            best = ranked[0]
            text = f"{best['name']} generated the highest net profit over the last 12 months: {_fmt(best['net_profit'])} on revenue of {_fmt(best['revenue'])}."
            fact(f"{best['name']} net profit (12 months)", best["net_profit"])
            table = {"columns": ["Unit", "Revenue", "Net profit", "Margin %"],
                     "rows": [[u["name"], u["revenue"], u["net_profit"], u["net_margin_pct"]] for u in ranked[:8]]}
            if any(v.get("current_value") is None for v in ledger.vehicles):
                uncertainty = "Return on investment per vehicle needs asset values, which are not recorded yet; ranking is by profit."

    elif intent == "underutilized":
        util = asset_utilization(ledger)
        if util["status"] != "ok":
            text = util["reason"] + " Utilization is measured as vehicles/machines with at least one revenue record in the last 30 days."
        else:
            idle = [a for a in util["assets"] if a["status"] == "active" and not a["earning"]]
            fact("Fleet utilization (30 days)", util["utilization_pct"], "%")
            text = (f"{util['earning_assets']} of {util['active_assets']} active vehicles/machines earned revenue in the last 30 days."
                    + (f" Idle: {', '.join(a['name'] for a in idle)}." if idle else ""))
            table = {"columns": ["Asset", "Revenue 30d", "Expenses 30d"], "rows": [[a["name"], a["revenue"], a["expenses"]] for a in util["assets"]]}

    elif intent in ("market", "expansion"):
        relevant = [r for r in research if r.get("status", "approved") == "approved"]
        topics = ("construction", "transport", "mining", "real_estate", "macro") if intent == "market" else ("macro", "construction", "transport")
        picked = [r for r in relevant if r["topic"] in topics][:6]
        sources = picked
        text = "Current Ethiopian market research relevant to BW Family's business lines (facts are from the cited sources; implications are AI interpretations):"
        table = {"columns": ["Topic", "Finding", "Implication (interpretation)"],
                 "rows": [[r["topic"], r["findings"][0], r.get("implications") or ""] for r in picked]}
        if intent == "expansion":
            util = asset_utilization(ledger)
            gate = ("Before expanding, the records should show high utilization (85%+) of existing vehicles and machines, positive profit and at least "
                    "3 months of cash reserve. ")
            status = (f"Current utilization: {util['utilization_pct']}%." if util["status"] == "ok" else "Utilization cannot be measured yet (no revenue records).")
            text = gate + status + " " + text
            actions = ["Run the simulator with the purchase price, expected monthly revenue and running cost before deciding.",
                       "Check payback against the asset's useful life at current interest rates (NBE policy rate 16%)."]

    elif intent == "priorities":
        plan = generate_plan(ledger, research, "30d")
        top = plan["initiatives"][:5]
        al = [a for a in alert_engine.evaluate(ledger) if a["severity"] in ("critical", "high")][:3]
        text = "Management priorities for the next 30 days, ranked by impact, cost, return, feasibility, speed and risk:"
        table = {"columns": ["#", "Initiative", "Why", "Score"],
                 "rows": [[i + 1, x["title"], (x["evidence"][0]["detail"] if x["evidence"] and "detail" in x["evidence"][0] else x["objective"]), x["score"]] for i, x in enumerate(top)]}
        actions = [a["recommended_action"] for a in al]

    elif intent == "revenue_target":
        target = _pct(question) or 20.0
        fact("Target revenue increase", target, "%")
        if l12["revenue"] > 0:
            needed = round(l12["revenue"] * target / 100, 2)
            fact("Additional revenue needed per year", needed)
            fact("Additional revenue needed per month", round(needed / 12, 2))
            text = (f"Raising revenue by {target}% means about {_fmt(needed)} more per year ({_fmt(needed / 12)} a month) on the last 12 months' "
                    f"revenue of {_fmt(l12['revenue'])}. Combine rate increases, putting idle assets to work and new contracts:")
        else:
            text = f"A {target}% revenue increase cannot be sized until revenue is recorded. Options to grow revenue:"
        plan = generate_plan(ledger, research, "12m")
        actions = [i["title"] for i in plan["initiatives"] if i["business_line"] != "ALL"][:5]

    elif intent == "whatif":
        q = question.lower()
        pct = _pct(question)
        direction = -1 if re.search(r"decline|drop|fall|decrease|down|lower|ቢቀንስ|cut", q) else 1
        variable = ("operating" if re.search(r"operat|overhead", q) else "fuel" if "fuel" in q or "ነዳጅ" in q
                    else "price" if "price" in q else "employee" if re.search(r"salar|wage|employee|staff", q)
                    else "expenses" if re.search(r"expens|cost", q) else "revenue")
        extra = {"variable": variable, "direction": "decline" if direction < 0 else "increase"}
        base = baseline_from_records(ledger)
        if pct is None:
            text = "Tell me the size of the change, for example 'what if operating expenses increased by 15%?'."
        elif base is None:
            text = (f"I need at least 3 complete months of records to run '{variable} {'down' if direction < 0 else 'up'} {pct}%' on your real figures. "
                    "You can run it now in the simulator by entering your own baseline (it will be labelled as assumptions).")
        else:
            change = direction * pct
            a = Assumptions(months=12)
            if variable == "operating":
                # Operating expenses = everything except direct costs, salaries included.
                a.operating_cost_change_pct = change
                a.employee_cost_change_pct = change
            elif variable == "employee":
                a.employee_cost_change_pct = change
            elif variable == "expenses":
                a.operating_cost_change_pct = change
                a.employee_cost_change_pct = change
                a.purchase_cost_change_pct = change
            elif variable == "fuel":
                # Only the fuel share of direct costs changes.
                d_total = base.monthly_direct_costs
                fuel_m = 0.0
                if base.period:
                    f_start, f_end = base.period.split("..")
                    fs, _ = _month_bounds(f_start)
                    _, fe = _month_bounds(f_end)
                    n_m = len(month_range(f_start, f_end))
                    fuel_m = ledger.total("expense", fs, fe, categories=frozenset({"fuel"})) / max(1, n_m)
                fuel_share = (fuel_m / d_total) if d_total > 0 else 0.0
                a.purchase_cost_change_pct = change * fuel_share
                fact("Fuel share of direct costs", round(fuel_share * 100, 1), unit="%", source="ledger")
            elif variable == "price":
                a.price_change_pct = change
            else:
                a.price_change_pct = change
                a.purchase_cost_change_pct = 0
            sim = simulate(base, a, month_key(ledger.as_of))
            t = sim["totals"]
            fact("Baseline net profit, 12 months", t["baseline_net_profit"], source="simulation baseline from records")
            fact("Simulated net profit, 12 months", t["net_profit"], source="simulation")
            fact("Change vs baseline", t["change_vs_baseline"], source="simulation")
            text = (f"If {VARIABLE_LABELS.get(variable, variable)} {'fell' if direction < 0 else 'rose'} by {pct}% (all else equal), 12-month net profit would move from "
                    f"{_fmt(t['baseline_net_profit'])} to {_fmt(t['net_profit'])}, a change of {_fmt(t['change_vs_baseline'])}. "
                    "This is a simulation on your recent averages, not a forecast.")
            if variable == "fuel":
                uncertainty = "Only recorded fuel expenses change; knock-on effects (transport prices, customer demand) are not modelled."
            if sim["warnings"]:
                actions = sim["warnings"]
            extra["simulation"] = {"label": sim["label"], "assumptions": sim["assumptions"], "totals": t}

    else:
        text = ("I can answer questions about BW Family's recorded performance, growth or losses, forecasts, risks, costs, best-performing assets, "
                "idle assets, Ethiopian market opportunities, expansion, priorities, revenue targets and what-if changes "
                "(e.g. 'what if sales declined by 10%?').")

    if note and intent not in ("market", "help"):
        text = note + " " + text
    links = [{"label": label, "path": path} for label, path in RECORD_LINKS.get(intent, RECORD_LINKS["default"])]
    return {
        "intent": intent, "text": text.strip(), "facts": facts, "table": table, "chart": chart, "links": links,
        "sources": [{"slug": s["slug"], "title": s["title"], "publisher": s["publisher"], "published_on": s.get("published_on"), "url": s["url"],
                     "fact_type": s["fact_type"]} for s in sources],
        "actions": actions, "uncertainty": uncertainty, "coverage": cov, "language": "am" if AMHARIC.search(question) else "en",
        **extra,
    }


SYSTEM_PROMPT = (
    "You are the business advisor inside BW Family Asset Manager. Rewrite the DRAFT answer for the company's management "
    "in clear, plain language, in the same language as the QUESTION (English or Amharic). Rules: use only the FACTS and DRAFT; "
    "never introduce a number, date, competitor, price or statistic that is not in them; keep every uncertainty statement; "
    "do not promise outcomes; at most 170 words; no markdown tables."
)


def phrase_prompt(question: str, result: dict) -> str:
    return json.dumps({"QUESTION": question, "DRAFT": result["text"], "FACTS": result["facts"],
                       "ACTIONS": result["actions"], "UNCERTAINTY": result["uncertainty"]}, ensure_ascii=False, default=str)
