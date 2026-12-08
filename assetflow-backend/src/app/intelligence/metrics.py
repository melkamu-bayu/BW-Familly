"""Business health metrics computed from the ledger.

Every metric is returned with its formula, period and record coverage so
it can be traced back to the transactions that produced it. Metrics whose
inputs are missing are returned with status "insufficient_data" (value
None) rather than a misleading zero.
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import mean, pstdev

from app.intelligence.ledger import DIRECT_COST_CATEGORIES, Ledger, month_key, month_range, shift_month

SOURCE = "revenue_transactions / expense_transactions"


def _pct(new: float, old: float) -> float | None:
    if old == 0:
        return None
    return round((new - old) / abs(old) * 100, 1)


def _margin(revenue: float, expense: float) -> float | None:
    return round((revenue - expense) / revenue * 100, 1) if revenue > 0 else None


def metric(key: str, label: str, value, *, unit: str = "ETB", formula: str, period: str | None = None,
           source: str = SOURCE, status: str | None = None, note: str | None = None) -> dict:
    return {
        "key": key, "label": label, "value": value, "unit": unit, "formula": formula, "period": period,
        "source": source, "status": status or ("ok" if value is not None else "insufficient_data"), "note": note,
    }


# --------------------------------------------------------------------------
# Period helpers (calendar months; "complete" = before the current month)
# --------------------------------------------------------------------------

def last_complete_month(as_of: date) -> str:
    return shift_month(month_key(as_of), -1)


def _month_bounds(key: str) -> tuple[date, date]:
    y, m = int(key[:4]), int(key[5:])
    start = date(y, m, 1)
    end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    return start, end


def window_totals(ledger: Ledger, first_month: str, last_month: str, **filters) -> dict:
    start, _ = _month_bounds(first_month)
    _, end = _month_bounds(last_month)
    rev = ledger.total("revenue", start, end, **filters)
    exp = ledger.total("expense", start, end, **filters)
    direct = ledger.total("expense", start, end, categories=DIRECT_COST_CATEGORIES, **{k: v for k, v in filters.items() if k != "categories"})
    return {
        "period": f"{first_month}..{last_month}" if first_month != last_month else first_month,
        "revenue": rev, "expenses": exp, "direct_costs": direct, "operating_costs": round(exp - direct, 2),
        "gross_profit": round(rev - direct, 2), "net_profit": round(rev - exp, 2),
        "net_margin_pct": _margin(rev, exp), "gross_margin_pct": _margin(rev, direct),
        "revenue_rows": ledger.count("revenue", start, end), "expense_rows": ledger.count("expense", start, end),
    }


def _covered(ledger: Ledger, first_month: str) -> bool:
    cov = ledger.coverage()
    return bool(cov["first_date"]) and month_key(date.fromisoformat(cov["first_date"])) <= first_month


def comparisons(ledger: Ledger) -> list[dict]:
    """Month-on-month, quarter-on-quarter and year-on-year comparisons of
    complete periods. A comparison is only 'ok' when the earlier period is
    inside the recorded history (otherwise a zero would look like growth)."""
    lm = last_complete_month(ledger.as_of)
    y, m = int(lm[:4]), int(lm[5:])
    q_end_month = ((m - 1) // 3) * 3 + 3
    q_end = f"{y:04d}-{q_end_month:02d}"
    if q_end > lm:  # current quarter not complete -> use the previous one
        q_end = shift_month(q_end, -3)
    defs = [
        ("month", "This month vs previous month", lm, lm, shift_month(lm, -1), shift_month(lm, -1)),
        ("quarter", "This quarter vs previous quarter", shift_month(q_end, -2), q_end, shift_month(q_end, -5), shift_month(q_end, -3)),
        ("year", "Last 12 months vs the 12 before", shift_month(lm, -11), lm, shift_month(lm, -23), shift_month(lm, -12)),
    ]
    out = []
    for key, label, cs, ce, ps, pe in defs:
        cur, prev = window_totals(ledger, cs, ce), window_totals(ledger, ps, pe)
        ok = _covered(ledger, ps) and (cur["revenue_rows"] + cur["expense_rows"]) > 0
        out.append({
            "key": key, "label": label, "current": cur, "previous": prev,
            "status": "ok" if ok else "insufficient_data",
            "reason": None if ok else f"Records do not cover the comparison period starting {ps}.",
            "change": {
                "revenue_pct": _pct(cur["revenue"], prev["revenue"]) if ok else None,
                "expenses_pct": _pct(cur["expenses"], prev["expenses"]) if ok else None,
                "net_profit_pct": _pct(cur["net_profit"], prev["net_profit"]) if ok else None,
                "net_margin_pts": (round(cur["net_margin_pct"] - prev["net_margin_pct"], 1)
                                   if ok and cur["net_margin_pct"] is not None and prev["net_margin_pct"] is not None else None),
            },
            "formula": "change % = (current - previous) / |previous| x 100; margin = (revenue - expenses) / revenue",
        })
    return out


def business_lines(ledger: Ledger, months: int = 12) -> list[dict]:
    """Revenue, cost and profit by business line and by unit over the last
    `months` complete months."""
    lm = last_complete_month(ledger.as_of)
    first = shift_month(lm, -(months - 1))
    total_rev = window_totals(ledger, first, lm)["revenue"]
    lines = {}
    for u in ledger.units:
        code = u["business_code"]
        line = lines.setdefault(code, {"code": code, "name": u["business_name"], "units": []})
        t = window_totals(ledger, first, lm, unit_id=u["id"])
        line["units"].append({"id": u["id"], "name": u["name"], "unit_type": u["unit_type"], **t})
    out = []
    for line in lines.values():
        rev = round(sum(x["revenue"] for x in line["units"]), 2)
        exp = round(sum(x["expenses"] for x in line["units"]), 2)
        out.append({
            **line, "period": f"{first}..{lm}", "revenue": rev, "expenses": exp, "net_profit": round(rev - exp, 2),
            "net_margin_pct": _margin(rev, exp),
            "revenue_share_pct": round(rev / total_rev * 100, 1) if total_rev > 0 else None,
        })
    out.sort(key=lambda x: x["revenue"], reverse=True)
    return out


def asset_utilization(ledger: Ledger, days: int = 30) -> dict:
    """Share of vehicles/machines that earned revenue in the last `days` days."""
    since = ledger.as_of - timedelta(days=days)
    rows = []
    for v in ledger.vehicles:
        rev = ledger.total("revenue", since, ledger.as_of, unit_id=v["unit_id"])
        exp = ledger.total("expense", since, ledger.as_of, unit_id=v["unit_id"])
        rows.append({**v, "revenue": rev, "expenses": exp, "earning": rev > 0,
                     "revenue_to_value_pct": round(rev / v["current_value"] * 100, 2) if v.get("current_value") else None})
    active = [r for r in rows if r["status"] == "active"]
    earning = [r for r in active if r["earning"]]
    has_history = ledger.count("revenue") > 0
    rate = round(len(earning) / len(active) * 100, 1) if active and has_history else None
    return {
        "window_days": days, "assets": rows, "active_assets": len(active), "earning_assets": len(earning),
        "utilization_pct": rate,
        "status": "ok" if rate is not None else "insufficient_data",
        "formula": f"active vehicles/machines with at least one revenue record in the last {days} days / active vehicles/machines",
        "reason": None if rate is not None else "No revenue has been recorded for any vehicle or machine yet.",
    }


def cash_position(ledger: Ledger) -> dict:
    lm = last_complete_month(ledger.as_of)
    last3 = [window_totals(ledger, m, m) for m in month_range(shift_month(lm, -2), lm)]
    avg_exp = mean(t["expenses"] for t in last3) if last3 else 0.0
    covered = _covered(ledger, shift_month(lm, -2))
    runway = round(ledger.accounts_balance / avg_exp, 1) if covered and avg_exp > 0 else None
    working_capital = round(ledger.accounts_balance + ledger.receivables + ledger.inventory_value - ledger.payables, 2)
    return {
        "cash_and_bank": metric("cash_and_bank", "Cash & bank balance", ledger.accounts_balance,
                                formula="sum of current_balance over active accounts", source="accounts", period="now"),
        "receivables": metric("receivables", "Receivables (customers owe)", ledger.receivables,
                              formula="sum of customers.outstanding_balance > 0", source="customers", period="now",
                              note=f"{ledger.receivable_count} customer(s)"),
        "payables": metric("payables", "Payables (owed to suppliers)", ledger.payables,
                           formula="sum of suppliers.outstanding_payable > 0", source="suppliers", period="now",
                           note=f"{ledger.payable_count} supplier(s)"),
        "inventory_value": metric("inventory_value", "Inventory at cost", ledger.inventory_value,
                                  formula="sum of quantity x purchase price over live products", source="products", period="now"),
        "working_capital": metric("working_capital", "Working capital (approx.)", working_capital,
                                  formula="cash & bank + receivables + inventory - payables", source="accounts, customers, products, suppliers",
                                  period="now", note="Excludes loans and other liabilities not recorded in the system."),
        "outstanding_rent": metric("outstanding_rent", "Unpaid rent", ledger.outstanding_rent,
                                   formula="sum of (amount_due - amount_paid) where unpaid", source="rental_transactions", period="now"),
        "runway_months": metric("runway_months", "Cash runway", runway, unit="months",
                                formula="cash & bank / average monthly expenses (last 3 complete months)",
                                period=f"{shift_month(lm, -2)}..{lm}",
                                note=None if runway is not None else "Needs 3 complete months of expense records."),
    }


def health_score(ledger: Ledger) -> dict:
    """0-100 composite of documented components. Components without enough
    data are excluded and the remaining weights re-normalised; below 50% of
    total weight no score is given."""
    lm = last_complete_month(ledger.as_of)
    cov = ledger.coverage()
    components = []

    def add(key, label, weight, score, value, rule, available, reason=None):
        components.append({"key": key, "label": label, "weight": weight, "available": available,
                           "score": round(score, 1) if available else None, "value": value if available else None,
                           "rule": rule, "reason": None if available else reason})

    def lin(x, lo, hi):
        return max(0.0, min(100.0, (x - lo) / (hi - lo) * 100))

    w12 = window_totals(ledger, shift_month(lm, -11), lm)
    have = cov["complete_months"]
    margin = w12["net_margin_pct"]
    add("profitability", "Profitability (net margin, last 12 months)", 30, lin(margin or 0, -10, 25), margin,
        "-10% margin or worse = 0, +25% or better = 100", margin is not None and have >= 3, "Needs revenue in at least 3 complete months.")

    cur3 = window_totals(ledger, shift_month(lm, -2), lm)["revenue"]
    prev3 = window_totals(ledger, shift_month(lm, -5), shift_month(lm, -3))["revenue"]
    growth = _pct(cur3, prev3)
    add("growth", "Revenue growth (last 3 months vs previous 3)", 20, lin(growth or 0, -20, 20), growth,
        "-20% or worse = 0, +20% or better = 100", growth is not None and have >= 6, "Needs 6 complete months with revenue.")

    cash = cash_position(ledger)["runway_months"]["value"]
    add("liquidity", "Liquidity (cash runway)", 20, lin(cash or 0, 0, 3), cash,
        "0 months of expenses in cash = 0, 3 months or more = 100", cash is not None, "Needs 3 complete months of expenses.")

    nets = [window_totals(ledger, m, m)["net_profit"] for m in month_range(shift_month(lm, -11), lm)]
    nets = nets[-have:] if have else []
    cv = (pstdev(nets) / abs(mean(nets))) if len(nets) >= 6 and mean(nets) != 0 else None
    add("stability", "Stability of monthly profit", 15, 100 - lin(cv or 0, 0.2, 1.5), round(cv, 2) if cv is not None else None,
        "variation (std/mean) of monthly net profit: 0.2 or less = 100, 1.5 or more = 0", cv is not None, "Needs 6 complete months.")

    lines = business_lines(ledger)
    top_share = lines[0]["revenue_share_pct"] if lines and lines[0]["revenue_share_pct"] is not None else None
    add("diversification", "Revenue diversification", 15, 100 - lin(top_share or 0, 40, 90), top_share,
        "largest business line's share of revenue: 40% or less = 100, 90% or more = 0", top_share is not None and have >= 3,
        "Needs revenue in at least 3 complete months.")

    avail = [c for c in components if c["available"]]
    weight = sum(c["weight"] for c in avail)
    score = round(sum(c["score"] * c["weight"] for c in avail) / weight, 0) if weight >= 50 else None
    band = None
    if score is not None:
        band = "strong" if score >= 75 else "fair" if score >= 55 else "weak" if score >= 35 else "critical"
    return {
        "score": score, "band": band, "status": "ok" if score is not None else "insufficient_data",
        "weight_available": weight, "components": components,
        "reason": None if score is not None else
        f"Only {weight}% of the score's inputs have enough records ({have} complete month(s) of transactions). A score needs at least 50%.",
        "method": "Weighted average of the available components (weights re-normalised).",
    }


def overview(ledger: Ledger) -> dict:
    lm = last_complete_month(ledger.as_of)
    ytd_start = f"{ledger.as_of.year:04d}-01"
    return {
        "as_of": ledger.as_of.isoformat(),
        "coverage": ledger.coverage(),
        "health": health_score(ledger),
        "last_month": window_totals(ledger, lm, lm),
        "last_12_months": window_totals(ledger, shift_month(lm, -11), lm),
        "year_to_date": window_totals(ledger, ytd_start, month_key(ledger.as_of)) if ytd_start <= month_key(ledger.as_of) else None,
        "comparisons": comparisons(ledger),
        "business_lines": business_lines(ledger),
        "cash": cash_position(ledger),
        "utilization": asset_utilization(ledger),
        "low_stock": ledger.low_stock,
        "definitions": {
            "gross_profit": "revenue - direct costs (fuel, spare parts, maintenance, inventory purchases, transport, project costs); cash basis",
            "net_profit": "revenue - all expenses; cash basis, same as the Reports module",
            "net_margin": "net profit / revenue",
        },
    }
