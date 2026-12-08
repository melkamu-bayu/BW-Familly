"""What-if business simulator.

A pure function: it never reads or writes accounting records itself. The
baseline is either derived from recorded history (average of the last
complete months) or entered by management, and is labelled accordingly.
All adjustments are explicit inputs; nothing is assumed silently.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.intelligence.ledger import Ledger, shift_month
from app.intelligence.metrics import _month_bounds, last_complete_month, window_totals


@dataclass
class Baseline:
    monthly_revenue: float
    monthly_direct_costs: float
    monthly_operating_costs: float
    monthly_employee_costs: float = 0.0     # part of operating costs
    monthly_inventory_costs: float = 0.0    # part of direct costs
    starting_cash: float = 0.0
    source: str = "manual"                  # "records" or "manual"
    period: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class Assumptions:
    months: int = 12
    revenue_growth_pct_per_year: float = 0.0   # volume growth
    price_change_pct: float = 0.0              # applied to revenue from month 1
    operating_cost_change_pct: float = 0.0     # non-employee operating costs
    purchase_cost_change_pct: float = 0.0      # direct costs (fuel, parts, materials...)
    employee_cost_change_pct: float = 0.0
    inventory_cost_change_pct: float = 0.0     # extra on inventory purchases
    fx_depreciation_pct: float = 0.0           # birr depreciation vs today
    import_share_pct: float = 0.0              # share of direct costs priced in foreign currency
    investment_amount: float = 0.0             # one-off, month 1
    investment_monthly_revenue: float = 0.0    # extra revenue the investment brings
    investment_monthly_cost: float = 0.0       # extra running cost of the investment
    expansion_cost: float = 0.0                # one-off, month 1
    loan_amount: float = 0.0                   # received month 1
    loan_interest_rate_pct: float = 0.0        # annual
    loan_term_months: int = 0


def baseline_from_records(ledger: Ledger, months: int = 6) -> Baseline | None:
    """Average monthly figures over the last `months` complete months that
    fall inside recorded history; None when fewer than 3 such months."""
    cov = ledger.coverage()
    if cov["complete_months"] < 3:
        return None
    lm = last_complete_month(ledger.as_of)
    use = min(months, cov["complete_months"])
    first = shift_month(lm, -(use - 1))
    t = window_totals(ledger, first, lm)
    start, _ = _month_bounds(first)
    _, end = _month_bounds(lm)
    emp = ledger.total("expense", start, end, categories=frozenset({"salary", "labor"}))
    inv = ledger.total("expense", start, end, categories=frozenset({"inventory_purchase"}))
    return Baseline(
        monthly_revenue=round(t["revenue"] / use, 2),
        monthly_direct_costs=round(t["direct_costs"] / use, 2),
        monthly_operating_costs=round(t["operating_costs"] / use, 2),
        monthly_employee_costs=round(emp / use, 2),
        monthly_inventory_costs=round(inv / use, 2),
        starting_cash=ledger.accounts_balance,
        source="records",
        period=f"{first}..{lm}",
        notes=[f"Average of {use} complete month(s) of recorded transactions ({first} to {lm}); cash from account balances."],
    )


def _annuity(principal: float, annual_rate_pct: float, months: int) -> float:
    if principal <= 0 or months <= 0:
        return 0.0
    r = annual_rate_pct / 100 / 12
    if r == 0:
        return principal / months
    return principal * r / (1 - (1 + r) ** -months)


def simulate(base: Baseline, a: Assumptions, start_month: str) -> dict:
    months = max(1, min(int(a.months), 60))
    if base.monthly_employee_costs > base.monthly_operating_costs:
        raise ValueError("Employee costs cannot exceed operating costs.")
    if base.monthly_inventory_costs > base.monthly_direct_costs:
        raise ValueError("Inventory costs cannot exceed direct costs.")
    payment = _annuity(a.loan_amount, a.loan_interest_rate_pct, a.loan_term_months)
    balance = a.loan_amount
    cash_sim = base.starting_cash + a.loan_amount - a.investment_amount - a.expansion_cost
    cash_base = base.starting_cash
    rows = []
    cum_invest_net = 0.0
    payback_month = None
    for i in range(1, months + 1):
        volume = (1 + a.revenue_growth_pct_per_year / 100) ** (i / 12)
        revenue = base.monthly_revenue * (1 + a.price_change_pct / 100) * volume + a.investment_monthly_revenue
        other_direct = base.monthly_direct_costs - base.monthly_inventory_costs
        fx = 1 + (a.fx_depreciation_pct / 100) * (a.import_share_pct / 100)
        direct = (other_direct * (1 + a.purchase_cost_change_pct / 100)
                  + base.monthly_inventory_costs * (1 + a.purchase_cost_change_pct / 100) * (1 + a.inventory_cost_change_pct / 100)) * volume * fx
        operating = ((base.monthly_operating_costs - base.monthly_employee_costs) * (1 + a.operating_cost_change_pct / 100)
                     + base.monthly_employee_costs * (1 + a.employee_cost_change_pct / 100) + a.investment_monthly_cost)
        interest = principal = 0.0
        if balance > 0 and i <= a.loan_term_months:
            interest = balance * a.loan_interest_rate_pct / 100 / 12
            principal = min(balance, payment - interest)
            balance -= principal
        net = revenue - direct - operating - interest
        cash_sim += net - principal
        base_net = base.monthly_revenue - base.monthly_direct_costs - base.monthly_operating_costs
        cash_base += base_net
        cum_invest_net += a.investment_monthly_revenue - a.investment_monthly_cost
        if payback_month is None and a.investment_amount > 0 and cum_invest_net >= a.investment_amount:
            payback_month = i
        rows.append({
            "month": shift_month(start_month, i - 1),
            "revenue": round(revenue, 2), "direct_costs": round(direct, 2), "operating_costs": round(operating, 2),
            "interest": round(interest, 2), "net_profit": round(net, 2), "loan_principal": round(principal, 2),
            "cash_balance": round(cash_sim, 2), "baseline_net_profit": round(base_net, 2), "baseline_cash_balance": round(cash_base, 2),
        })

    total = lambda k: round(sum(r[k] for r in rows), 2)  # noqa: E731
    first = rows[0]
    contribution = 1 - first["direct_costs"] / first["revenue"] if first["revenue"] > 0 else None
    fixed = first["operating_costs"] + first["interest"]
    break_even = round(fixed / contribution, 2) if contribution and contribution > 0 else None
    min_cash = min(rows, key=lambda r: r["cash_balance"])
    warnings = []
    if min_cash["cash_balance"] < 0:
        warnings.append(f"Cash goes negative in {min_cash['month']} (ETB {min_cash['cash_balance']:,.0f}) under these assumptions.")
    if contribution is not None and contribution <= 0:
        warnings.append("Direct costs exceed revenue: every extra sale loses money, so there is no break-even point.")
    if a.investment_amount > 0 and payback_month is None:
        warnings.append(f"The investment does not pay back within {months} months.")
    return {
        "label": "SIMULATION - assumptions only, not recorded in the accounts",
        "baseline": base.__dict__,
        "assumptions": a.__dict__,
        "months": rows,
        "totals": {
            "revenue": total("revenue"), "costs": round(total("direct_costs") + total("operating_costs") + total("interest"), 2),
            "net_profit": total("net_profit"), "baseline_net_profit": total("baseline_net_profit"),
            "change_vs_baseline": round(total("net_profit") - total("baseline_net_profit"), 2),
            "ending_cash": rows[-1]["cash_balance"], "baseline_ending_cash": rows[-1]["baseline_cash_balance"],
        },
        "break_even_monthly_revenue": break_even,
        "contribution_margin_pct": round(contribution * 100, 1) if contribution is not None else None,
        "investment_payback_months": payback_month,
        "loan_monthly_payment": round(payment, 2) if payment else None,
        "warnings": warnings,
        "method": [
            "revenue = baseline revenue x (1 + price change) x (1 + volume growth)^(month/12) + investment revenue",
            "direct costs = baseline direct costs x (1 + purchase cost change) [x (1 + inventory change) on inventory] x volume x (1 + FX depreciation x import share)",
            "operating costs = other operating x (1 + change) + employee costs x (1 + change) + investment running cost",
            "loan: fixed monthly annuity; interest is a cost, principal reduces cash only",
            "break-even revenue = (operating costs + interest) / contribution margin, using month 1",
            "payback = first month when cumulative (investment revenue - investment cost) >= investment amount",
        ],
    }
