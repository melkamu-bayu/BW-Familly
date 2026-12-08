"""Provider-independent language-model layer.

The business engine never depends on a model: every number is computed in
Python. A model, when configured, only rewrites an already-computed answer
in natural language. Its output is accepted only if every number in it can
be found in the computed facts (see `numbers_grounded`); otherwise the
deterministic answer is used. Uses only the standard library (urllib).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.intelligence import AIUsage


class ProviderUnavailable(Exception):
    """Not configured, over budget, timed out, rate limited or failed."""


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    provider: str
    model: str


def provider_status(db: Session | None = None) -> dict:
    configured = settings.AI_PROVIDER in ("anthropic", "openai_compatible") and bool(settings.AI_API_KEY)
    spent = month_spend(db) if db is not None else None
    return {
        "provider": settings.AI_PROVIDER if configured else "none",
        "model": _model() if configured else None,
        "configured": configured,
        "monthly_budget_usd": settings.AI_MONTHLY_BUDGET_USD,
        "spent_this_month_usd": spent,
        "mode": "language model phrases answers from computed facts" if configured else "deterministic engine only (no AI provider configured)",
    }


def _model() -> str:
    if settings.AI_MODEL:
        return settings.AI_MODEL
    return "claude-haiku-5-5" if settings.AI_PROVIDER == "anthropic" else "unset"


def month_spend(db: Session) -> float:
    start = date.today().replace(day=1)
    total = db.execute(select(func.coalesce(func.sum(AIUsage.estimated_cost_usd), 0)).where(AIUsage.created_at >= start)).scalar()
    return round(float(total or 0), 4)


def _cost(inp: int, out: int, searches: int = 0) -> float:
    return (inp / 1e6 * settings.AI_PRICE_INPUT_PER_MTOK_USD + out / 1e6 * settings.AI_PRICE_OUTPUT_PER_MTOK_USD
            + searches * settings.AI_WEB_SEARCH_PRICE_USD)


def _post(url: str, headers: dict, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=settings.AI_TIMEOUT_SECONDS) as resp:  # noqa: S310 (fixed https endpoints)
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        kind = "rate limited" if e.code == 429 else f"HTTP {e.code}"
        raise ProviderUnavailable(f"AI provider {kind}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ProviderUnavailable(f"AI provider unreachable ({type(e).__name__})") from None


def complete(db: Session, system: str, prompt: str, *, purpose: str, user_id=None, max_tokens: int = 700,
             tools: list | None = None) -> Completion:
    status = provider_status()
    if not status["configured"]:
        raise ProviderUnavailable("No AI provider configured")
    if month_spend(db) >= settings.AI_MONTHLY_BUDGET_USD > 0:
        db.add(AIUsage(provider=settings.AI_PROVIDER, model=_model(), purpose=purpose, outcome="blocked_budget", user_id=user_id))
        db.commit()
        raise ProviderUnavailable("Monthly AI budget reached")
    if tools and settings.AI_PROVIDER != "anthropic":
        raise ProviderUnavailable("Web research needs the anthropic provider")
    model = _model()
    try:
        if settings.AI_PROVIDER == "anthropic":
            body = {"model": model, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": prompt}]}
            if tools:
                body["tools"] = tools
            data = _post((settings.AI_BASE_URL or "https://api.anthropic.com") + "/v1/messages",
                         {"x-api-key": settings.AI_API_KEY, "anthropic-version": "2023-06-01"}, body)
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            usage = data.get("usage", {})
            inp, out = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
            searches = int((usage.get("server_tool_use") or {}).get("web_search_requests", 0))
        else:
            base = (settings.AI_BASE_URL or "https://api.openai.com/v1").rstrip("/")
            data = _post(base + "/chat/completions", {"Authorization": f"Bearer {settings.AI_API_KEY}"},
                         {"model": model, "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
            text = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage", {})
            inp, out = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
            searches = 0
    except ProviderUnavailable:
        db.add(AIUsage(provider=settings.AI_PROVIDER, model=model, purpose=purpose, outcome="error", user_id=user_id))
        db.commit()
        raise
    except (KeyError, IndexError, ValueError, TypeError):
        db.add(AIUsage(provider=settings.AI_PROVIDER, model=model, purpose=purpose, outcome="error", user_id=user_id))
        db.commit()
        raise ProviderUnavailable("Unexpected AI provider response") from None
    db.add(AIUsage(provider=settings.AI_PROVIDER, model=model, purpose=purpose, input_tokens=inp, output_tokens=out,
                   estimated_cost_usd=_cost(inp, out, searches), outcome="ok", user_id=user_id))
    db.commit()
    return Completion(text.strip(), inp, out, settings.AI_PROVIDER, model)


_NUM = re.compile(r"(?<![A-Za-z])-?\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> list[float]:
    out = []
    for m in _NUM.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            continue
    return out


def numbers_grounded(answer: str, facts_text: str) -> tuple[bool, list[float]]:
    """Every number of 3+ digits (or with decimals) in `answer` must match a
    number in the computed facts (within 0.5% or 1 unit)."""
    known = _numbers(facts_text)
    bad = []
    for n in _numbers(answer):
        if abs(n) < 100 and float(n).is_integer():
            continue  # small integers (counts, months, years-in-text) are not checked
        if 1900 <= n <= 2100 and float(n).is_integer():
            continue  # years
        if not any(abs(n - k) <= max(1.0, abs(k) * 0.005) for k in known):
            bad.append(n)
    return (not bad), bad
