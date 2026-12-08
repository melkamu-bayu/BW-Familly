"""Tables for BW AI Business Intelligence (migration 0003).

None of these tables hold accounting records: simulations, plans and
reports are stored as snapshots for history/audit and never write to the
revenue/expense ledger.
"""
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import UUIDPKMixin


class MarketResearchItem(Base, UUIDPKMixin):
    __tablename__ = "market_research_items"

    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    topic: Mapped[str] = mapped_column(String(30), nullable=False)          # macro, transport, construction, mining, real_estate, tax
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    published_on: Mapped[date | None] = mapped_column(Date)
    researched_on: Mapped[date] = mapped_column(Date, nullable=False)
    review_after: Mapped[date | None] = mapped_column(Date)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    reliability: Mapped[str] = mapped_column(String(40), nullable=False)
    fact_type: Mapped[str] = mapped_column(String(20), nullable=False)      # verified_fact, reported, projection, estimate
    findings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    business_lines: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    implications: Mapped[str | None] = mapped_column(Text)                  # AI-generated interpretation (labelled in UI)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="approved")  # approved, pending_review, archived
    origin: Mapped[str] = mapped_column(String(20), nullable=False, default="curated")   # curated, ai_research, manual
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class BusinessTarget(Base, UUIDPKMixin):
    """Management targets (e.g. monthly revenue for a business line)."""
    __tablename__ = "bi_targets"
    __table_args__ = (UniqueConstraint("period_month", "metric", "business_code", name="uq_bi_target"),)

    period_month: Mapped[str] = mapped_column(String(7), nullable=False)    # YYYY-MM
    metric: Mapped[str] = mapped_column(String(30), nullable=False)         # revenue, expenses, net_profit
    business_code: Mapped[str] = mapped_column(String(30), nullable=False, default="ALL")
    value: Mapped[float] = mapped_column(Numeric(16, 2), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IntelligenceReport(Base, UUIDPKMixin):
    """Snapshot of a generated executive report, forecast run, plan or
    simulation, with the engine version and inputs for reproducibility."""
    __tablename__ = "bi_reports"
    __table_args__ = (Index("idx_bi_reports_kind_created", "kind", "created_at"),)

    kind: Mapped[str] = mapped_column(String(30), nullable=False)           # executive, forecast, plan, simulation
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    engine_version: Mapped[str] = mapped_column(String(20), nullable=False)
    ai_provider: Mapped[str | None] = mapped_column(String(40))
    ai_model: Mapped[str | None] = mapped_column(String(80))
    data_as_of: Mapped[date] = mapped_column(Date, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdvisorConversation(Base, UUIDPKMixin):
    __tablename__ = "bi_conversations"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AdvisorMessage(Base, UUIDPKMixin):
    __tablename__ = "bi_messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("bi_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(10), nullable=False)           # user, assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSONB)                     # intent, evidence, tables, chart series, sources
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AIUsage(Base, UUIDPKMixin):
    """Calls to external AI providers, for cost tracking and budget limits."""
    __tablename__ = "bi_ai_usage"

    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Numeric(10, 5), nullable=False, default=0)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)        # ok, error, fallback, blocked_budget
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
