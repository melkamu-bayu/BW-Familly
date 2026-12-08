"""Early-warning rules.

Each rule is deterministic, documented and conservative: it needs a minimum
amount of history before firing, so new businesses do not get false alarms.
Alerts carry a stable key (rule + subject + period) for de-duplication.
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import mean, pstdev

from app.intelligence.ledger import Ledger, month_key, month_range, shift_month
from app.intelligence.metrics import asset_utilization, business_lines, cash_position, last_complete_month, window_totals

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _alert(key, rule, severity, category, title, what, evidence, why, action, urgency, impact=None, impact_basis=None, link=None):
    return {
        "key": key, "rule": rule, "severity": severity, "category": category, "title": title,
        "what_happened": what, "evidence": evidence, "why_it_matters": why,
        "estimated_impact_etb": round(impact, 2) if impact is not None else None,
        "impact_basis": impact_basis, "recommended_action": action, "urgency": urgency, "link": link,
    }


def _months_with_revenue(ledger: Ledger) -> list[str]:
    return sorted({month_key(r.txn_date) for r in ledger.revenue_rows})


def evaluate(ledger: Ledger) -> list[dict]:
    alerts: list[dict] = []
    cov = ledger.coverage()
    lm = last_complete_month(ledger.as_of)
    complete = cov["complete_months"]

    # ---------------- data quality ----------------
    if cov["revenue_rows"] + cov["expense_rows"] == 0:
        alerts.append(_alert(
            "no_transactions", "no_transactions", "critical", "data_quality",
            "No revenue or expenses have been recorded",
            "The ledger holds 0 revenue and 0 expense records, so profit, cash flow, growth and forecasts cannot be calculated.",
            {"revenue_rows": 0, "expense_rows": 0, "source": cov["source"]},
            "Every figure in Business Intelligence is calculated from recorded transactions. Without them management decisions rely on memory instead of records.",
            "Record every trip income, rent, sale, fuel purchase and other expense as it happens (the mobile app works offline). Enter past months from receipts if available.",
            "Start this week", link="/transactions"))
    elif cov["last_date"] and date.fromisoformat(cov["last_date"]) < ledger.as_of - timedelta(days=14):
        days = (ledger.as_of - date.fromisoformat(cov["last_date"])).days
        alerts.append(_alert(
            f"stale_data:{cov['last_date']}", "stale_data", "high", "data_quality",
            f"No transactions recorded for {days} days",
            f"The latest transaction is dated {cov['last_date']}.",
            {"last_transaction_date": cov["last_date"]},
            "Missing recent records make this month's figures, alerts and forecasts understate reality.",
            "Ask each business line to enter its outstanding receipts and payments.", "Within 3 days", link="/transactions"))
    if 0 < complete < 6:
        alerts.append(_alert(
            "short_history", "short_history", "low", "data_quality",
            f"Only {complete} complete month(s) of history",
            f"Records span {cov['months_spanned']} month(s); forecasts need at least 6 complete months, seasonal patterns 24.",
            {"complete_months": complete, "first_date": cov["first_date"]},
            "Forecasts are withheld until there is enough history to be meaningful.",
            "Keep recording consistently; forecasts switch on automatically at 6 months.", "Ongoing"))
    for p in ledger.properties:
        if p["monthly_rent"] <= 0:
            alerts.append(_alert(
                f"zero_rent:{p['id']}", "zero_rent", "medium", "data_quality",
                f"{p['name']}: monthly rent is set to 0",
                f"The rental house {p['name']} has a monthly rent of ETB 0 and status '{p['status']}'.",
                {"property_id": p["id"], "monthly_rent": p["monthly_rent"], "status": p["status"]},
                "Rent due, unpaid-rent alerts and rental income expectations are all calculated from this value.",
                "Enter the agreed monthly rent (or mark the house as vacant/under maintenance).", "Within 7 days",
                link="/properties"))
    missing_value = [v for v in ledger.vehicles if v.get("current_value") is None and v.get("purchase_price") is None]
    if missing_value:
        alerts.append(_alert(
            "vehicle_values_missing", "vehicle_values_missing", "low", "data_quality",
            f"{len(missing_value)} of {len(ledger.vehicles)} vehicles/machines have no purchase price or value",
            "Return on assets and payback cannot be calculated without asset values.",
            {"vehicles": [v["name"] for v in missing_value]},
            "Asset values let the system rank which vehicles and machines earn the most per birr invested.",
            "Add purchase price and current estimated value for each vehicle and machine.", "Within 30 days",
            link="/vehicles"))

    # ---------------- financial (need history) ----------------
    rev_months = _months_with_revenue(ledger)
    if complete >= 4 and len(rev_months) >= 4:
        last = window_totals(ledger, lm, lm)["revenue"]
        prev = [window_totals(ledger, m, m)["revenue"] for m in month_range(shift_month(lm, -3), shift_month(lm, -1))]
        base = mean(prev)
        if base > 0:
            drop = (base - last) / base
            two_month = window_totals(ledger, shift_month(lm, -1), shift_month(lm, -1))["revenue"] < mean(
                [window_totals(ledger, m, m)["revenue"] for m in month_range(shift_month(lm, -4), shift_month(lm, -2))] or [0])
            if drop >= 0.25:
                sev = "high" if drop >= 0.5 or two_month else "medium"
                alerts.append(_alert(
                    f"revenue_decline:{lm}", "revenue_decline", sev, "financial",
                    f"Revenue fell {round(drop * 100)}% in {lm}",
                    f"Revenue in {lm} was ETB {last:,.0f} against a 3-month average of ETB {base:,.0f}.",
                    {"month": lm, "revenue": last, "previous_3_month_average": round(base, 2)},
                    "A sustained revenue drop reduces cash available for fuel, salaries and loan payments.",
                    "Check which business line dropped (Business lines table) and whether trips, rents or sales were missed or not recorded.",
                    "Within 7 days", impact=base - last, impact_basis="shortfall vs the previous 3-month average", link="/reports"))
    if complete >= 4:
        last = window_totals(ledger, lm, lm)["expenses"]
        prev = [window_totals(ledger, m, m)["expenses"] for m in month_range(shift_month(lm, -3), shift_month(lm, -1))]
        base = mean(prev)
        if base > 0 and last >= base * 1.3:
            rise = (last - base) / base
            alerts.append(_alert(
                f"expense_increase:{lm}", "expense_increase", "high" if rise >= 0.6 else "medium", "financial",
                f"Expenses rose {round(rise * 100)}% in {lm}",
                f"Expenses in {lm} were ETB {last:,.0f} against a 3-month average of ETB {base:,.0f}.",
                {"month": lm, "expenses": last, "previous_3_month_average": round(base, 2)},
                "Unplanned cost growth erodes profit; fuel and parts costs are rising nationally.",
                "Review the largest expense categories for the month and confirm each large payment.", "Within 7 days",
                impact=last - base, impact_basis="excess over the previous 3-month average", link="/transactions"))
    if complete >= 6:
        cur = window_totals(ledger, shift_month(lm, -2), lm)
        prev = window_totals(ledger, shift_month(lm, -5), shift_month(lm, -3))
        if cur["net_margin_pct"] is not None and prev["net_margin_pct"] is not None:
            delta = cur["net_margin_pct"] - prev["net_margin_pct"]
            if delta <= -5:
                alerts.append(_alert(
                    f"margin_deterioration:{lm}", "margin_deterioration", "high" if delta <= -10 else "medium", "financial",
                    f"Net margin fell {abs(round(delta, 1))} points",
                    f"Net margin was {cur['net_margin_pct']}% in the last 3 months vs {prev['net_margin_pct']}% in the 3 before.",
                    {"current": cur, "previous": prev},
                    "Lower margins mean each birr of revenue keeps less profit, even if revenue is growing.",
                    "Compare cost categories between the two periods and review prices/rates charged.", "Within 14 days",
                    impact=cur["revenue"] * abs(delta) / 100, impact_basis="profit lost at current revenue due to the lower margin",
                    link="/reports"))
        # cost category spikes
        cats = sorted({r.category for r in ledger.expense_rows})
        total_last = window_totals(ledger, lm, lm)["expenses"]
        for cat in cats:
            series = ledger.monthly("expense", categories=frozenset({cat}))
            vals = [series.get(m, 0.0) for m in month_range(shift_month(lm, -6), shift_month(lm, -1))]
            last_val = series.get(lm, 0.0)
            if len(vals) == 6 and total_last > 0 and last_val >= 0.1 * total_last:
                mu, sd = mean(vals), pstdev(vals)
                if last_val > mu + 2 * sd and last_val > mu * 1.25 and mu > 0:
                    alerts.append(_alert(
                        f"category_spike:{cat}:{lm}", "category_spike", "medium", "financial",
                        f"Unusual {cat.replace('_', ' ')} spending in {lm}",
                        f"{cat.replace('_', ' ').title()} was ETB {last_val:,.0f} vs a 6-month average of ETB {mu:,.0f}.",
                        {"category": cat, "month": lm, "amount": last_val, "six_month_average": round(mu, 2), "std_dev": round(sd, 2)},
                        "A cost far outside its normal range may be a price shock, a one-off repair or an entry error.",
                        "Open the month's transactions in this category and confirm them.", "Within 7 days",
                        impact=last_val - mu, impact_basis="excess over the 6-month average",
                        link=f"/transactions?kind=expense&category={cat}"))

    nets = [window_totals(ledger, m, m)["net_profit"] for m in month_range(shift_month(lm, -2), lm)] if complete >= 2 else []
    run = 0
    for n in reversed(nets):
        if n < 0:
            run += 1
        else:
            break
    runway = cash_position(ledger)["runway_months"]["value"]
    if run >= 2:
        sev = "critical" if run >= 3 and runway is not None and runway < 1 else "high"
        loss = -sum(nets[-run:])
        alerts.append(_alert(
            f"negative_cash_flow:{lm}", "negative_cash_flow", sev, "financial",
            f"Cash outflow exceeded inflow for {run} months in a row",
            f"Recorded expenses exceeded recorded revenue in each of the last {run} complete months.",
            {"months": month_range(shift_month(lm, -(run - 1)), lm), "net_by_month": nets[-run:]},
            "Repeated negative months drain cash and can lead to missed salaries or supplier payments.",
            "Delay non-essential spending, collect receivables and unpaid rent, and review loss-making units.", "Immediately",
            impact=loss, impact_basis=f"total net outflow over {run} months", link="/reports"))
    if runway is not None and runway < 2:
        alerts.append(_alert(
            f"low_runway:{lm}", "low_runway", "critical" if runway < 1 else "high", "financial",
            f"Cash covers only {runway} month(s) of expenses",
            f"Cash & bank balance is ETB {ledger.accounts_balance:,.0f}.",
            {"runway_months": runway, "cash_and_bank": ledger.accounts_balance},
            "Low cash reserves leave no buffer for fuel price rises, breakdowns or late customer payments.",
            "Build a cash reserve of at least 2-3 months of expenses before new investments.", "Within 30 days", link="/accounts"))

    # unit profitability over 6 months
    if complete >= 6:
        first = shift_month(lm, -5)
        for u in ledger.units:
            t = window_totals(ledger, first, lm, unit_id=u["id"])
            if t["revenue_rows"] >= 3 and t["net_profit"] < 0:
                alerts.append(_alert(
                    f"unprofitable_unit:{u['id']}:{lm}", "unprofitable_unit",
                    "high" if t["net_profit"] < -0.25 * max(t["revenue"], 1) else "medium", "financial",
                    f"{u['name']} lost money over the last 6 months",
                    f"Revenue ETB {t['revenue']:,.0f}, expenses ETB {t['expenses']:,.0f}.",
                    {"unit_id": u["id"], **t},
                    "A loss-making asset consumes cash that other business lines earn.",
                    "Review pricing, utilization and maintenance costs for this unit; consider re-deploying or selling it.",
                    "Within 30 days", impact=-t["net_profit"], impact_basis="6-month net loss"))

    # concentration
    lines = business_lines(ledger)
    if complete >= 3 and lines and lines[0]["revenue_share_pct"] is not None and lines[0]["revenue_share_pct"] >= 70 and len(lines) > 1:
        alerts.append(_alert(
            f"concentration:{lines[0]['code']}", "concentration", "medium", "financial",
            f"{lines[0]['name']} brings {lines[0]['revenue_share_pct']}% of revenue",
            "One business line dominates income over the last 12 months.",
            {"line": lines[0]["code"], "share_pct": lines[0]["revenue_share_pct"]},
            "A shock to that line (fuel prices, regulation, a breakdown) would hit total income hard.",
            "Grow the smaller business lines or add customers to reduce dependence.", "Within 90 days"))

    # ---------------- operational ----------------
    util = asset_utilization(ledger)
    if util["status"] == "ok":
        for a in util["assets"]:
            if a["status"] == "active" and not a["earning"]:
                alerts.append(_alert(
                    f"idle_asset:{a['unit_id']}:{lm}", "idle_asset", "high" if a["expenses"] > 0 else "medium", "operational",
                    f"{a['name']} earned no revenue in the last {util['window_days']} days",
                    f"No revenue records for {a['name']} since {(ledger.as_of - timedelta(days=util['window_days'])).isoformat()}"
                    + (f", while it cost ETB {a['expenses']:,.0f}." if a["expenses"] > 0 else "."),
                    {"unit_id": a["unit_id"], "expenses": a["expenses"]},
                    "Idle vehicles and machines still cost insurance, depreciation and parking, and earn nothing.",
                    "Confirm whether it is working (and unrecorded), broken, or without a contract; mark it 'maintenance' if under repair.",
                    "Within 7 days", impact=a["expenses"] or None, impact_basis="costs recorded while idle" if a["expenses"] else None,
                    link="/vehicles"))
    since = ledger.as_of - timedelta(days=90)
    before = since - timedelta(days=90)
    for v in ledger.vehicles:
        recent = ledger.total("expense", since, ledger.as_of, unit_id=v["unit_id"], categories=frozenset({"maintenance", "spare_parts"}))
        earlier = ledger.total("expense", before, since, unit_id=v["unit_id"], categories=frozenset({"maintenance", "spare_parts"}))
        if earlier > 0 and recent > 2 * earlier and recent - earlier > 5000:
            alerts.append(_alert(
                f"maintenance_spike:{v['unit_id']}", "maintenance_spike", "medium", "operational",
                f"{v['name']}: maintenance costs doubled",
                f"Maintenance and parts were ETB {recent:,.0f} in the last 90 days vs ETB {earlier:,.0f} in the 90 days before.",
                {"unit_id": v["unit_id"], "last_90_days": recent, "previous_90_days": earlier},
                "Rising repair costs can signal an ageing asset where replacement becomes cheaper than repair.",
                "Review the repair history and get a mechanic's assessment of remaining useful life.", "Within 30 days",
                impact=recent - earlier, impact_basis="increase over the previous 90 days", link="/vehicles"))
    if ledger.outstanding_rent > 0:
        alerts.append(_alert(
            "unpaid_rent", "unpaid_rent", "medium", "operational",
            f"ETB {ledger.outstanding_rent:,.0f} of rent is unpaid",
            "Rental records show rent due that has not been fully paid.",
            {"outstanding_rent": ledger.outstanding_rent},
            "Uncollected rent is income earned but not received.", "Follow up with tenants and record payments.",
            "Within 14 days", impact=ledger.outstanding_rent, impact_basis="unpaid rent", link="/properties"))
    if ledger.receivables > 0 and complete >= 1:
        month_rev = window_totals(ledger, lm, lm)["revenue"]
        if month_rev > 0 and ledger.receivables > month_rev:
            alerts.append(_alert(
                "high_receivables", "high_receivables", "medium", "financial",
                "Customers owe more than a month of revenue",
                f"Receivables are ETB {ledger.receivables:,.0f} vs ETB {month_rev:,.0f} revenue in {lm}.",
                {"receivables": ledger.receivables, "last_month_revenue": month_rev},
                "Credit sales tie up cash the business needs for stock and operations.",
                "Collect overdue balances and tighten credit terms.", "Within 14 days", impact=ledger.receivables,
                impact_basis="cash tied up in receivables", link="/reports"))
    if ledger.low_stock:
        alerts.append(_alert(
            "low_stock", "low_stock", "medium" if len(ledger.low_stock) >= 5 else "low", "operational",
            f"{len(ledger.low_stock)} product(s) at or below their reorder level",
            ", ".join(p["name"] for p in ledger.low_stock[:5]) + ("..." if len(ledger.low_stock) > 5 else ""),
            {"products": ledger.low_stock},
            "Stock-outs lose sales to competitors.", "Reorder, or adjust reorder levels to real demand.", "Within 7 days",
            link="/shop"))

    # unusual single transactions
    for kind, rows in (("revenue", ledger.revenue_rows), ("expense", ledger.expense_rows)):
        if len(rows) >= 20:
            amounts = sorted(r.amount for r in rows)
            q1, q3 = amounts[len(amounts) // 4], amounts[(3 * len(amounts)) // 4]
            limit = q3 + 3 * (q3 - q1)
            recent = [r for r in rows if r.txn_date >= ledger.as_of - timedelta(days=30) and r.amount > limit and limit > 0]
            for r in recent[:3]:
                alerts.append(_alert(
                    f"unusual:{kind}:{r.unit_id}:{r.txn_date.isoformat()}:{round(r.amount)}", "unusual_transaction", "low", "data_quality",
                    f"Unusually large {kind} of ETB {r.amount:,.0f}",
                    f"{r.unit_name}, {r.category.replace('_', ' ')}, {r.txn_date.isoformat()}: above the normal range (> ETB {limit:,.0f}).",
                    {"kind": kind, "amount": r.amount, "upper_normal_limit": round(limit, 2), "unit": r.unit_name},
                    "Large outliers are often typing errors (an extra zero) or one-off events worth confirming.",
                    "Confirm the amount against the receipt.", "Within 7 days", link="/transactions"))

    unique = {a["key"]: a for a in alerts}
    return sorted(unique.values(), key=lambda a: (SEVERITY_ORDER[a["severity"]], -(a["estimated_impact_etb"] or 0)))
