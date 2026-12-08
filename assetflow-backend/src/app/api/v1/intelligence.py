"""BW AI Business Intelligence API.

Every figure is computed on the server from recorded transactions. Optional
language models only rephrase computed answers (numbers are verified) or
propose market research items that stay `pending_review` until a super
admin approves them. Nothing here writes to the revenue/expense ledger.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone

import logging
import time

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import has_permission, require_permission
from app.intelligence import ENGINE_VERSION
from app.intelligence import advisor as advisor_engine
from app.intelligence import alerts as alert_engine
from app.intelligence import providers
from app.intelligence import service
from app.intelligence.ledger import load_ledger, month_key
from app.intelligence.planner import HORIZONS, generate_plan
from app.intelligence.simulator import Assumptions, Baseline, baseline_from_records, simulate
from app.models.identity import User
from app.models.intelligence import (
    AdvisorConversation, AdvisorMessage, AIUsage, BusinessTarget, IntelligenceReport, MarketResearchItem,
)

router = APIRouter(prefix="/intelligence", tags=["intelligence"])

READ = require_permission("intelligence", "read")
GENERATE = require_permission("intelligence", "generate")
MANAGE = require_permission("intelligence", "manage")

BUSINESS_CODES = {"ALL", "VEHICLES", "MACHINES", "RENTAL_HOUSES", "SHOP", "PROJECT"}


def _snapshot(db: Session, *, kind: str, title: str, params: dict, payload: dict, user: User, ai: dict | None = None) -> IntelligenceReport:
    rep = IntelligenceReport(kind=kind, title=title, params=params, payload=json.loads(json.dumps(payload, default=str)),
                             engine_version=ENGINE_VERSION, ai_provider=(ai or {}).get("provider"), ai_model=(ai or {}).get("model"),
                             data_as_of=date.today(), created_by=user.id)
    db.add(rep)
    db.commit()
    db.refresh(rep)
    return rep


# ---------- status / overview ----------

@router.get("/status")
def status(db: Session = Depends(get_db), user: User = Depends(READ)):
    ledger = load_ledger(db)
    return {"engine_version": ENGINE_VERSION, "ai": providers.provider_status(db), "coverage": ledger.coverage(),
            "can_generate": has_permission(db, user, "intelligence", "generate"),
            "can_manage": has_permission(db, user, "intelligence", "manage")}


log = logging.getLogger("assetflow.intelligence")
ALERT_SCAN_INTERVAL_SECONDS = 6 * 3600
_last_alert_scan = 0.0


def _scan_alerts_job() -> None:
    """Background job: notify management of new critical/high alerts.
    Runs at most every 6 hours, triggered by dashboard use (the free host
    sleeps when idle, so an in-process timer would not fire reliably).
    De-duplicated per alert for 7 days."""
    from app.core.database import SessionLocal
    from app.services.notification_rules import check_business_intelligence
    try:
        with SessionLocal() as db:
            created = check_business_intelligence(db)
            db.commit()
            log.info("BI alert scan: %s notification(s) created", created)
            # Continuous market research: when a provider is configured, research
            # one topic per day (rotating), results wait for admin approval.
            if providers.provider_status(db).get("configured"):
                latest = db.execute(select(AIUsage.created_at).where(AIUsage.purpose == "market_research")
                                    .order_by(AIUsage.created_at.desc()).limit(1)).scalar_one_or_none()  # last attempt, success or not
                if latest is None or datetime.now(timezone.utc) - latest > timedelta(days=1):
                    topic = TOPICS[date.today().toordinal() % len(TOPICS)]
                    try:
                        r = refresh_research(db, topic)
                        log.info("BI research refresh (%s): %s pending item(s)", topic, len(r["saved_pending_review"]))
                    except providers.ProviderUnavailable as e:
                        log.info("BI research refresh skipped: %s", e)
    except Exception:  # noqa: BLE001 - a failed scan must never break the dashboard
        log.exception("BI alert scan failed")


@router.get("/overview")
def overview(background: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(READ)):
    global _last_alert_scan
    if time.monotonic() - _last_alert_scan > ALERT_SCAN_INTERVAL_SECONDS or _last_alert_scan == 0.0:
        _last_alert_scan = time.monotonic()
        background.add_task(_scan_alerts_job)
    return service.dashboard(db)


@router.get("/forecasts")
def forecasts(horizon: int = Query(12), business_code: str = Query("ALL"), db: Session = Depends(get_db), user: User = Depends(READ)):
    if horizon not in (3, 6, 12, 24):
        raise HTTPException(422, "horizon must be 3, 6, 12 or 24 months")
    if business_code not in BUSINESS_CODES:
        raise HTTPException(422, "Unknown business_code")
    return service.forecasts(load_ledger(db), horizon, business_code)


# ---------- alerts ----------

@router.get("/alerts")
def alerts(db: Session = Depends(get_db), user: User = Depends(READ)):
    items = alert_engine.evaluate(load_ledger(db))
    return {"items": items, "counts": {s: sum(1 for a in items if a["severity"] == s) for s in ("critical", "high", "medium", "low")}}


@router.post("/alerts/notify")
def alerts_notify(db: Session = Depends(get_db), user: User = Depends(GENERATE)):
    from app.services.notification_rules import check_business_intelligence
    created = check_business_intelligence(db)
    db.commit()
    return {"notifications_created": created}


# ---------- market research ----------

class ResearchIn(BaseModel):
    topic: str = Field(pattern=r"^(macro|transport|construction|mining|real_estate|tax|retail)$")
    title: str = Field(min_length=5, max_length=250)
    publisher: str = Field(min_length=2, max_length=200)
    published_on: date | None = None
    url: str = Field(pattern=r"^https?://", max_length=2000)
    reliability: str = Field(pattern=r"^(official|international_institution|established_media|professional_firm|academic|market_research_vendor|secondary_aggregator|secondary_official_data|other)$")
    fact_type: str = Field(pattern=r"^(verified_fact|reported|projection|estimate)$")
    findings: list[str] = Field(min_length=1, max_length=10)
    business_lines: list[str] = Field(default_factory=list)
    implications: str | None = None


@router.get("/market")
def market(include_pending: bool = False, db: Session = Depends(get_db), user: User = Depends(READ)):
    if include_pending and not has_permission(db, user, "intelligence", "manage"):
        raise HTTPException(403, "Only administrators can see research awaiting review")
    items = service.research_items(db, include_pending=include_pending)
    return {"items": items, "research_date": max((i["researched_on"] for i in items), default=None),
            "note": "Findings are paraphrased from the cited source. 'Implications' are interpretations, not facts."}


@router.post("/market", status_code=201)
def market_create(body: ResearchIn, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    item = MarketResearchItem(slug=f"manual-{uuid.uuid4().hex[:10]}", researched_on=date.today(),
                              review_after=date.today() + timedelta(days=90), status="approved", origin="manual",
                              created_by=user.id, **body.model_dump())
    db.add(item)
    db.commit()
    return {"id": str(item.id), "slug": item.slug}


@router.post("/market/{item_id}/{action}")
def market_action(item_id: uuid.UUID, action: str, db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    if action not in ("approve", "archive"):
        raise HTTPException(404, "Unknown action")
    item = db.get(MarketResearchItem, item_id)
    if item is None:
        raise HTTPException(404, "Research item not found")
    item.status = "approved" if action == "approve" else "archived"
    db.commit()
    return {"id": str(item.id), "status": item.status}


RESEARCH_SYSTEM = (
    "You research the Ethiopian market for a family business (trucks, construction machines, rental houses, a shop, a gold project). "
    "Use web search. Return ONLY a JSON array (max 5 objects) with keys: topic (macro|transport|construction|mining|real_estate|tax|retail), "
    "title, publisher, published_on (YYYY-MM-DD or null), url, reliability (official|international_institution|established_media|professional_firm|academic|market_research_vendor|secondary_aggregator|secondary_official_data|other), "
    "fact_type (verified_fact|reported|projection|estimate), findings (list of short paraphrased statements, each with its figure exactly as the source states it), "
    "business_lines, implications. Never invent a figure, competitor, price or URL; skip anything you cannot cite."
)


TOPICS = ("macro", "transport", "construction", "mining", "real_estate", "tax", "retail")


def refresh_research(db: Session, topic: str, user_id=None) -> dict:
    """Ask the configured provider (web search) for new cited sources on one
    topic. Results are stored as pending_review; raises ProviderUnavailable."""
    res = providers.complete(db, RESEARCH_SYSTEM, f"Find the most recent reliable sources on: Ethiopia {topic.replace('_', ' ')} (today is {date.today()}).",
                             purpose="market_research", user_id=user_id, max_tokens=2500,
                             tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 5}])
    m = re.search(r"\[.*\]", res.text, re.S)
    try:
        raw = json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        raw = []
    saved, rejected = [], 0
    existing = {u for (u,) in db.execute(select(MarketResearchItem.url)).all()}
    for r in raw[:5] if isinstance(raw, list) else []:
        try:
            body = ResearchIn(**r)
        except Exception:  # noqa: BLE001 - malformed model output is rejected, not stored
            rejected += 1
            continue
        if body.url in existing:
            continue
        item = MarketResearchItem(slug=f"ai-{uuid.uuid4().hex[:10]}", researched_on=date.today(), review_after=date.today() + timedelta(days=90),
                                  status="pending_review", origin="ai_research", created_by=user_id, **body.model_dump())
        db.add(item)
        saved.append(body.title)
    db.commit()
    return {"saved_pending_review": saved, "rejected_malformed": rejected,
            "note": "AI-found items are not shown to other users until an administrator verifies the source and approves them."}


@router.post("/market/refresh")
def market_refresh(topic: str = Query("macro", pattern=r"^(macro|transport|construction|mining|real_estate|tax|retail)$"),
                   db: Session = Depends(get_db), user: User = Depends(MANAGE)):
    try:
        return refresh_research(db, topic, user.id)
    except providers.ProviderUnavailable as e:
        raise HTTPException(503, f"Live research unavailable: {e}. Curated research remains available.") from None


# ---------- targets ----------

class TargetIn(BaseModel):
    period_month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    metric: str = Field(pattern=r"^(revenue|expenses|net_profit|gross_profit)$")
    business_code: str = "ALL"
    value: float = Field(gt=0)

    @field_validator("business_code")
    @classmethod
    def _code(cls, v):
        if v not in BUSINESS_CODES:
            raise ValueError("Unknown business_code")
        return v


@router.get("/targets")
def targets(db: Session = Depends(get_db), user: User = Depends(READ)):
    return {"items": service.targets_vs_actuals(db, load_ledger(db))}


@router.post("/targets", status_code=201)
def target_upsert(body: TargetIn, db: Session = Depends(get_db), user: User = Depends(GENERATE)):
    t = db.execute(select(BusinessTarget).where(BusinessTarget.period_month == body.period_month, BusinessTarget.metric == body.metric,
                                                BusinessTarget.business_code == body.business_code)).scalar_one_or_none()
    if t is None:
        t = BusinessTarget(created_by=user.id, **body.model_dump())
        db.add(t)
    else:
        t.value = body.value
    db.commit()
    return {"id": str(t.id)}


@router.delete("/targets/{target_id}", status_code=204)
def target_delete(target_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(GENERATE)):
    t = db.get(BusinessTarget, target_id)
    if t is None:
        raise HTTPException(404, "Target not found")
    db.delete(t)
    db.commit()


# ---------- simulator ----------

class BaselineIn(BaseModel):
    monthly_revenue: float = Field(ge=0)
    monthly_direct_costs: float = Field(ge=0)
    monthly_operating_costs: float = Field(ge=0)
    monthly_employee_costs: float = Field(0, ge=0)
    monthly_inventory_costs: float = Field(0, ge=0)
    starting_cash: float = 0


class AssumptionsIn(BaseModel):
    months: int = Field(12, ge=1, le=60)
    revenue_growth_pct_per_year: float = Field(0, ge=-100, le=500)
    price_change_pct: float = Field(0, ge=-90, le=500)
    operating_cost_change_pct: float = Field(0, ge=-90, le=500)
    purchase_cost_change_pct: float = Field(0, ge=-90, le=500)
    employee_cost_change_pct: float = Field(0, ge=-90, le=500)
    inventory_cost_change_pct: float = Field(0, ge=-90, le=500)
    fx_depreciation_pct: float = Field(0, ge=-50, le=500)
    import_share_pct: float = Field(0, ge=0, le=100)
    investment_amount: float = Field(0, ge=0)
    investment_monthly_revenue: float = Field(0, ge=0)
    investment_monthly_cost: float = Field(0, ge=0)
    expansion_cost: float = Field(0, ge=0)
    loan_amount: float = Field(0, ge=0)
    loan_interest_rate_pct: float = Field(0, ge=0, le=100)
    loan_term_months: int = Field(0, ge=0, le=360)


class SimulateIn(BaseModel):
    baseline: BaselineIn | None = None   # None = derive from recorded transactions
    assumptions: AssumptionsIn = AssumptionsIn()
    save: bool = False
    title: str | None = Field(None, max_length=200)


@router.get("/simulator/baseline")
def simulator_baseline(db: Session = Depends(get_db), user: User = Depends(READ)):
    b = baseline_from_records(load_ledger(db))
    if b is None:
        return {"available": False, "reason": "Fewer than 3 complete months of recorded transactions; enter a manual baseline (it will be labelled as assumptions)."}
    return {"available": True, "baseline": b.__dict__}


@router.post("/simulate")
def simulate_endpoint(body: SimulateIn, db: Session = Depends(get_db), user: User = Depends(READ)):
    if body.baseline is None:
        base = baseline_from_records(load_ledger(db))
        if base is None:
            raise HTTPException(422, "Not enough recorded history for a baseline: provide a manual baseline.")
    else:
        base = Baseline(**body.baseline.model_dump(), source="manual", notes=["Baseline entered by the user (assumptions, not records)."])
    a = Assumptions(**body.assumptions.model_dump())
    try:
        result = simulate(base, a, month_key(date.today()))
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    result["baseline"] = base.__dict__
    if body.save:
        if not has_permission(db, user, "intelligence", "generate"):
            raise HTTPException(403, "Not permitted to save scenarios")
        rep = _snapshot(db, kind="simulation", title=body.title or "What-if scenario", params=body.model_dump(), payload=result, user=user)
        result["saved_report_id"] = str(rep.id)
    return result


# ---------- planner ----------

@router.get("/plans")
def plans(horizon: str = Query("90d"), db: Session = Depends(get_db), user: User = Depends(READ)):
    if horizon not in HORIZONS:
        raise HTTPException(422, f"horizon must be one of {', '.join(HORIZONS)}")
    return generate_plan(load_ledger(db), service.research_items(db), horizon)


# ---------- reports ----------

@router.post("/reports/executive", status_code=201)
def executive_report(db: Session = Depends(get_db), user: User = Depends(GENERATE)):
    ledger = load_ledger(db)
    research = service.research_items(db)
    payload = {
        "dashboard": service.dashboard(db),
        "forecast_12m": service.forecasts(ledger, 12),
        "plan_90d": generate_plan(ledger, research, "90d"),
        "plan_12m": generate_plan(ledger, research, "12m"),
        "research": research,
    }
    rep = _snapshot(db, kind="executive", title=f"Executive report {date.today():%Y-%m-%d}", params={}, payload=payload, user=user)
    return {"id": str(rep.id), "title": rep.title, "created_at": rep.created_at, "payload": payload}


@router.get("/reports")
def report_list(db: Session = Depends(get_db), user: User = Depends(READ)):
    rows = db.execute(select(IntelligenceReport).order_by(IntelligenceReport.created_at.desc()).limit(50)).scalars().all()
    return {"items": [{"id": str(r.id), "kind": r.kind, "title": r.title, "engine_version": r.engine_version, "data_as_of": r.data_as_of,
                       "ai_provider": r.ai_provider, "created_at": r.created_at} for r in rows]}


@router.get("/reports/{report_id}")
def report_get(report_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(READ)):
    r = db.get(IntelligenceReport, report_id)
    if r is None:
        raise HTTPException(404, "Report not found")
    return {"id": str(r.id), "kind": r.kind, "title": r.title, "params": r.params, "payload": r.payload, "engine_version": r.engine_version,
            "ai_provider": r.ai_provider, "ai_model": r.ai_model, "data_as_of": r.data_as_of, "created_at": r.created_at}


# ---------- advisor ----------

class AdvisorIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    conversation_id: uuid.UUID | None = None


def _own_conversation(db: Session, cid: uuid.UUID, user: User) -> AdvisorConversation:
    conv = db.get(AdvisorConversation, cid)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    return conv


@router.post("/advisor")
def advisor(body: AdvisorIn, db: Session = Depends(get_db), user: User = Depends(READ)):
    previous = None
    if body.conversation_id:
        conv = _own_conversation(db, body.conversation_id, user)
        last = db.execute(select(AdvisorMessage).where(AdvisorMessage.conversation_id == conv.id, AdvisorMessage.role == "assistant")
                          .order_by(AdvisorMessage.created_at.desc()).limit(1)).scalar_one_or_none()
        previous = (last.payload or None) if last else None
    else:
        conv = AdvisorConversation(user_id=user.id, title=body.question[:120])
        db.add(conv)
        db.flush()
    result = advisor_engine.answer(body.question, load_ledger(db), service.research_items(db), previous=previous)
    result["deterministic_text"] = result["text"]
    result["phrased_by"] = "engine"
    try:
        comp = providers.complete(db, advisor_engine.SYSTEM_PROMPT, advisor_engine.phrase_prompt(body.question, result),
                                  purpose="advisor", user_id=user.id)
        facts_text = json.dumps([result["text"], result["facts"], result.get("table")], default=str, ensure_ascii=False)
        ok, bad = providers.numbers_grounded(comp.text, facts_text)
        if ok and comp.text:
            result["text"] = comp.text
            result["phrased_by"] = f"{comp.provider}:{comp.model}"
        else:
            result["ai_note"] = "AI wording was rejected because it contained numbers not in the computed facts; showing the engine's answer."
    except providers.ProviderUnavailable as e:
        result["ai_note"] = None if str(e) == "No AI provider configured" else f"AI provider unavailable ({e}); showing the engine's answer."
    db.add(AdvisorMessage(conversation_id=conv.id, role="user", content=body.question))
    db.add(AdvisorMessage(conversation_id=conv.id, role="assistant", content=result["text"], payload=json.loads(json.dumps(result, default=str))))
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"conversation_id": str(conv.id), **result}


@router.get("/conversations")
def conversations(db: Session = Depends(get_db), user: User = Depends(READ)):
    rows = db.execute(select(AdvisorConversation).where(AdvisorConversation.user_id == user.id)
                      .order_by(AdvisorConversation.updated_at.desc()).limit(30)).scalars().all()
    return {"items": [{"id": str(c.id), "title": c.title, "updated_at": c.updated_at} for c in rows]}


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(READ)):
    conv = _own_conversation(db, conversation_id, user)
    msgs = db.execute(select(AdvisorMessage).where(AdvisorMessage.conversation_id == conv.id).order_by(AdvisorMessage.created_at)).scalars().all()
    return {"id": str(conv.id), "title": conv.title,
            "messages": [{"role": m.role, "content": m.content, "payload": m.payload, "created_at": m.created_at} for m in msgs]}
