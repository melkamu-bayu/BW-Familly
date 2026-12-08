"""Transparent statistical forecasting for monthly business series.

Pure Python (no numpy/statsmodels) so it runs on the small production
container. Methods, eligibility and validation are deliberately simple and
documented so every forecast can be reproduced by hand:

Eligibility (by complete months of history, n):
  n < 6        -> no forecast ("insufficient_data")
  6 <= n < 12  -> moving average (3), simple exponential smoothing,
                  damped-trend Holt; horizon capped at n months
  12 <= n < 24 -> + seasonal naive; horizon capped at n months
  n >= 24      -> + Holt-Winters additive (season 12); horizon up to 24

Model selection: each eligible method is fitted on the history minus a
holdout (the last k = max(2, min(6, n // 4)) months), forecasts the holdout,
and the method with the lowest mean absolute error wins. The winner is
refitted on the full history. Holdout errors (MAE, sMAPE, MASE) are
reported as the forecast's validation.

Uncertainty: 80% / 95% ranges = point +/- z * sigma * sqrt(h), where sigma
is the standard deviation of the winning method's one-step in-sample
errors. This widens with the horizon and is an approximation (normal,
independent errors); it is labelled as such.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import mean, pstdev

from app.intelligence.ledger import shift_month

MIN_MONTHS = 6
Z80, Z95 = 1.2816, 1.96


@dataclass
class Fit:
    method: str
    label: str
    params: dict
    fitted: list[float]  # one-step-ahead in-sample predictions (aligned with history; NaN where undefined)
    forecast: list[float]


# --------------------------------------------------------------------------
# Methods. Each takes the series and horizon and returns a Fit.
# --------------------------------------------------------------------------

def _moving_average(y: list[float], h: int, k: int = 3) -> Fit:
    fitted = [math.nan] * len(y)
    for t in range(k, len(y)):
        fitted[t] = mean(y[t - k:t])
    level = mean(y[-k:])
    return Fit("moving_average", f"{k}-month moving average", {"window": k}, fitted, [level] * h)


def _ses_run(y: list[float], alpha: float) -> tuple[list[float], float, float]:
    level = y[0]
    fitted = [math.nan]
    sse = 0.0
    for t in range(1, len(y)):
        fitted.append(level)
        err = y[t] - level
        sse += err * err
        level = level + alpha * err
    return fitted, level, sse


def _ses(y: list[float], h: int) -> Fit:
    best = None
    for a in [i / 20 for i in range(1, 20)]:
        fitted, level, sse = _ses_run(y, a)
        if best is None or sse < best[0]:
            best = (sse, a, fitted, level)
    _, a, fitted, level = best
    return Fit("simple_exponential_smoothing", "Simple exponential smoothing", {"alpha": a}, fitted, [level] * h)


def _holt_run(y: list[float], alpha: float, beta: float, phi: float):
    level, trend = y[0], y[1] - y[0]
    fitted = [math.nan]
    sse = 0.0
    for t in range(1, len(y)):
        pred = level + phi * trend
        fitted.append(pred)
        err = y[t] - pred
        sse += err * err
        new_level = pred + alpha * err
        trend = phi * trend + beta * (new_level - level - phi * trend) if alpha else phi * trend
        level = new_level
    return fitted, level, trend, sse


def _holt_damped(y: list[float], h: int) -> Fit:
    best = None
    for a in (0.1, 0.2, 0.3, 0.5, 0.7, 0.9):
        for b in (0.05, 0.1, 0.2, 0.3):
            for phi in (0.8, 0.9, 0.98):
                fitted, level, trend, sse = _holt_run(y, a, b, phi)
                if best is None or sse < best[0]:
                    best = (sse, a, b, phi, fitted, level, trend)
    _, a, b, phi, fitted, level, trend = best
    out, damp = [], 0.0
    for i in range(1, h + 1):
        damp += phi ** i
        out.append(level + damp * trend)
    return Fit("holt_damped", "Damped-trend exponential smoothing (Holt)", {"alpha": a, "beta": b, "phi": phi}, fitted, out)


def _seasonal_naive(y: list[float], h: int, m: int = 12) -> Fit:
    fitted = [math.nan] * len(y)
    for t in range(m, len(y)):
        fitted[t] = y[t - m]
    out = [y[len(y) - m + (i % m)] for i in range(h)]
    return Fit("seasonal_naive", "Seasonal naive (same month last year)", {"season": m}, fitted, out)


def _holt_winters_run(y: list[float], alpha: float, beta: float, gamma: float, m: int = 12):
    level = mean(y[:m])
    trend = (mean(y[m:2 * m]) - mean(y[:m])) / m
    season = [y[i] - level for i in range(m)]
    fitted = [math.nan] * m
    sse = 0.0
    for t in range(m, len(y)):
        s = season[t % m]
        pred = level + trend + s
        fitted.append(pred)
        err = y[t] - pred
        sse += err * err
        new_level = alpha * (y[t] - s) + (1 - alpha) * (level + trend)
        trend = beta * (new_level - level) + (1 - beta) * trend
        season[t % m] = gamma * (y[t] - new_level) + (1 - gamma) * s
        level = new_level
    return fitted, level, trend, season, sse


def _holt_winters(y: list[float], h: int, m: int = 12) -> Fit:
    best = None
    for a in (0.1, 0.3, 0.5):
        for b in (0.01, 0.05, 0.1):
            for g in (0.1, 0.3, 0.5):
                fitted, level, trend, season, sse = _holt_winters_run(y, a, b, g, m)
                if best is None or sse < best[0]:
                    best = (sse, a, b, g, fitted, level, trend, season)
    _, a, b, g, fitted, level, trend, season = best
    n = len(y)
    out = [level + (i + 1) * trend + season[(n + i) % m] for i in range(h)]
    return Fit("holt_winters_additive", "Holt-Winters additive seasonal smoothing", {"alpha": a, "beta": b, "gamma": g, "season": m}, fitted, out)


def _linear_trend(y: list[float], h: int) -> Fit:
    """Ordinary least-squares straight line through time (regression on t)."""
    n = len(y)
    t_mean = (n - 1) / 2
    y_mean = mean(y)
    sxx = sum((t - t_mean) ** 2 for t in range(n))
    slope = sum((t - t_mean) * (v - y_mean) for t, v in enumerate(y)) / sxx if sxx else 0.0
    intercept = y_mean - slope * t_mean
    # one-step-ahead in-sample predictions: refit on data up to t-1 (expanding window, from t=3)
    fitted = [math.nan] * min(3, n)
    for t in range(3, n):
        sub = y[:t]
        tm = (t - 1) / 2
        ym = mean(sub)
        sx = sum((i - tm) ** 2 for i in range(t))
        b = sum((i - tm) * (v - ym) for i, v in enumerate(sub)) / sx if sx else 0.0
        fitted.append(ym - b * tm + b * t)
    out = [intercept + slope * (n + i) for i in range(h)]
    return Fit("linear_trend", "Linear trend regression (least squares)", {"slope_per_month": round(slope, 2), "intercept": round(intercept, 2)}, fitted, out)


def eligible_methods(n: int):
    if n < MIN_MONTHS:
        return []
    methods = [_moving_average, _ses, _holt_damped, _linear_trend]
    if n >= 12:
        methods.append(_seasonal_naive)
    if n >= 24:
        methods.append(_holt_winters)
    return methods


def max_horizon(n: int) -> int:
    return 0 if n < MIN_MONTHS else min(n, 24)


# --------------------------------------------------------------------------
# Accuracy
# --------------------------------------------------------------------------

def accuracy(actual: list[float], predicted: list[float], train: list[float]) -> dict:
    errors = [a - p for a, p in zip(actual, predicted)]
    mae = mean(abs(e) for e in errors)
    smape_terms = [2 * abs(a - p) / (abs(a) + abs(p)) for a, p in zip(actual, predicted) if abs(a) + abs(p) > 0]
    smape = 100 * mean(smape_terms) if smape_terms else 0.0
    naive_mae = mean(abs(train[i] - train[i - 1]) for i in range(1, len(train))) if len(train) > 1 else 0.0
    mase = mae / naive_mae if naive_mae > 0 else None
    return {"mae": round(mae, 2), "smape_pct": round(smape, 1), "mase": round(mase, 2) if mase is not None else None}


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def forecast_series(history: dict[str, float], horizon: int, *, non_negative: bool = True) -> dict:
    """Forecast a monthly series {YYYY-MM: value} `horizon` months ahead."""
    periods = list(history.keys())
    y = [float(history[p]) for p in periods]
    n = len(y)
    result = {
        "status": "ok",
        "months_of_history": n,
        "horizon_requested": horizon,
        "history": [{"period": p, "actual": round(v, 2)} for p, v in zip(periods, y)],
        "forecast": [],
        "limitations": [],
    }
    if n < MIN_MONTHS:
        result.update(status="insufficient_data", horizon_provided=0,
                      reason=f"{n} complete month(s) of records; at least {MIN_MONTHS} are needed for any statistical forecast.")
        return result
    if all(v == 0 for v in y):
        result.update(status="insufficient_data", horizon_provided=0, reason="Every month in the history is zero; there is nothing to extrapolate.")
        return result

    h = min(horizon, max_horizon(n))
    if h < horizon:
        result["limitations"].append(
            f"Requested {horizon} months but only {h} are provided: a forecast should not reach further ahead than the {n} months of history behind it."
        )
    zero_share = sum(1 for v in y if v == 0) / n
    if zero_share > 0.3:
        result["limitations"].append(f"{round(zero_share * 100)}% of months are zero (intermittent activity); point forecasts are unreliable.")

    # --- model selection on a holdout ------------------------------------
    k = max(2, min(6, n // 4))
    train, test = y[:-k], y[-k:]
    min_train = {_moving_average: 3, _ses: 2, _holt_damped: 3, _linear_trend: 4, _seasonal_naive: 12, _holt_winters: 24}
    candidates = eligible_methods(n)
    comparison, scored = [], []
    for method in candidates:
        if len(train) < min_train[method]:
            continue
        try:
            trial = method(train, k)
        except (ZeroDivisionError, IndexError, ValueError):
            continue
        acc = accuracy(test, trial.forecast, train)
        comparison.append({"method": trial.method, "label": trial.label, **acc})
        scored.append((acc["mae"], method))
    comparison.sort(key=lambda c: c["mae"])
    winner = min(scored, key=lambda s: s[0])[1] if scored else _moving_average
    fit = winner(y, h)

    residuals = [a - f for a, f in zip(y, fit.fitted) if not math.isnan(f)]
    sigma = pstdev(residuals) if len(residuals) >= 2 else (pstdev(y) if n > 1 else 0.0)
    last = periods[-1]
    for i, point in enumerate(fit.forecast, start=1):
        spread = sigma * math.sqrt(i)
        row = {
            "period": shift_month(last, i),
            "value": point,
            "lo80": point - Z80 * spread, "hi80": point + Z80 * spread,
            "lo95": point - Z95 * spread, "hi95": point + Z95 * spread,
        }
        if non_negative:
            row = {k2: (max(0.0, v) if isinstance(v, float) else v) for k2, v in row.items()}
        result["forecast"].append({k2: (round(v, 2) if isinstance(v, float) else v) for k2, v in row.items()})

    result.update(
        horizon_provided=h,
        method=fit.method,
        method_label=fit.label,
        params=fit.params,
        residual_sigma=round(sigma, 2),
        validation={"holdout_months": k, "selected_by": "lowest holdout mean absolute error", "comparison": comparison},
        interval_note="80%/95% ranges assume normally distributed, independent one-step errors growing with sqrt(horizon); treat as approximate.",
    )
    return result


def combine_difference(rev: dict, exp: dict) -> dict:
    """Profit = revenue forecast - expense forecast, with ranges combining
    both uncertainties (assumes independence)."""
    if rev.get("status") != "ok" or exp.get("status") != "ok":
        reason = rev.get("reason") or exp.get("reason") or "Revenue and expense forecasts are both required."
        return {"status": "insufficient_data", "reason": reason, "forecast": [], "history": [], "horizon_provided": 0, "limitations": []}
    h = min(len(rev["forecast"]), len(exp["forecast"]))
    history = [{"period": a["period"], "actual": round(a["actual"] - b["actual"], 2)} for a, b in zip(rev["history"], exp["history"])]
    out = []
    for i in range(h):
        r, e = rev["forecast"][i], exp["forecast"][i]
        s80 = math.sqrt(((r["hi80"] - r["lo80"]) / 2) ** 2 + ((e["hi80"] - e["lo80"]) / 2) ** 2)
        s95 = math.sqrt(((r["hi95"] - r["lo95"]) / 2) ** 2 + ((e["hi95"] - e["lo95"]) / 2) ** 2)
        v = r["value"] - e["value"]
        out.append({"period": r["period"], "value": round(v, 2), "lo80": round(v - s80, 2), "hi80": round(v + s80, 2),
                    "lo95": round(v - s95, 2), "hi95": round(v + s95, 2)})
    return {
        "status": "ok", "months_of_history": rev["months_of_history"], "horizon_requested": rev["horizon_requested"],
        "horizon_provided": h, "history": history, "forecast": out,
        "method": "difference", "method_label": f"Revenue forecast ({rev['method_label']}) minus expense forecast ({exp['method_label']})",
        "validation": {"revenue": rev.get("validation"), "expense": exp.get("validation")},
        "interval_note": "Ranges combine revenue and expense uncertainty assuming they are independent; usually conservative.",
        "limitations": sorted(set(rev.get("limitations", []) + exp.get("limitations", []))),
    }
