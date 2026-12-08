"""BW AI Business Intelligence: new tables, permissions and curated research

Purely additive. Creates six new tables, adds `intelligence` permission rows
for existing roles (manager: read+generate, accountant: read) and inserts the
curated Ethiopian market research items. No existing table or row is
modified or removed.

Downgrade drops only the six new tables and the `intelligence` permission
rows; no business records are touched.

Revision ID: 0003
Revises: 0002
"""
import json

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB()
NOW = sa.text("now()")
NEW_ID = sa.text("uuid_generate_v4()")

ROLE_GRANTS = {"manager": ["read", "generate"], "accountant": ["read"]}


def upgrade() -> None:
    op.create_table(
        "market_research_items",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("topic", sa.String(30), nullable=False),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("publisher", sa.String(200), nullable=False),
        sa.Column("published_on", sa.Date()),
        sa.Column("researched_on", sa.Date(), nullable=False),
        sa.Column("review_after", sa.Date()),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("reliability", sa.String(40), nullable=False),
        sa.Column("fact_type", sa.String(20), nullable=False),
        sa.Column("findings", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("business_lines", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("implications", sa.Text()),
        sa.Column("status", sa.String(20), nullable=False, server_default="approved"),
        sa.Column("origin", sa.String(20), nullable=False, server_default="curated"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW),
    )
    op.create_table(
        "bi_targets",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("period_month", sa.String(7), nullable=False),
        sa.Column("metric", sa.String(30), nullable=False),
        sa.Column("business_code", sa.String(30), nullable=False, server_default="ALL"),
        sa.Column("value", sa.Numeric(16, 2), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
        sa.UniqueConstraint("period_month", "metric", "business_code", name="uq_bi_target"),
    )
    op.create_table(
        "bi_reports",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("params", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("payload", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("engine_version", sa.String(20), nullable=False),
        sa.Column("ai_provider", sa.String(40)),
        sa.Column("ai_model", sa.String(80)),
        sa.Column("data_as_of", sa.Date(), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
    )
    op.create_index("idx_bi_reports_kind_created", "bi_reports", ["kind", "created_at"])
    op.create_table(
        "bi_conversations",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW),
    )
    op.create_index("ix_bi_conversations_user_id", "bi_conversations", ["user_id"])
    op.create_table(
        "bi_messages",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("conversation_id", UUID, sa.ForeignKey("bi_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("payload", JSONB),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
    )
    op.create_index("ix_bi_messages_conversation_id", "bi_messages", ["conversation_id"])
    op.create_table(
        "bi_ai_usage",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Numeric(10, 5), nullable=False, server_default="0"),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
    )
    op.create_index("ix_bi_ai_usage_created_at", "bi_ai_usage", ["created_at"])

    conn = op.get_bind()
    # Permissions for roles that already exist (idempotent).
    for role, actions in ROLE_GRANTS.items():
        for action in actions:
            conn.execute(sa.text(
                "INSERT INTO permissions (role_id, resource, action) "
                "SELECT id, 'intelligence', :action FROM roles WHERE name = :role "
                "ON CONFLICT ON CONSTRAINT uq_role_resource_action DO NOTHING"), {"role": role, "action": action})

    # Curated market research (snapshot frozen in this migration).
    from app.intelligence.research_seed import ITEMS, RESEARCH_DATE
    for it in ITEMS:
        conn.execute(sa.text(
            "INSERT INTO market_research_items (slug, topic, title, publisher, published_on, researched_on, review_after, url, "
            "reliability, fact_type, findings, business_lines, implications, status, origin) VALUES (:slug, :topic, :title, :publisher, "
            "CAST(:published_on AS date), CAST(:researched_on AS date), CAST(:review_after AS date), :url, :reliability, :fact_type, "
            "CAST(:findings AS jsonb), CAST(:business_lines AS jsonb), :implications, 'approved', 'curated') ON CONFLICT (slug) DO NOTHING"),
            {**{k: it.get(k) for k in ("slug", "topic", "title", "publisher", "published_on", "review_after", "url", "reliability", "fact_type", "implications")},
             "researched_on": RESEARCH_DATE, "findings": json.dumps(it["findings"]), "business_lines": json.dumps(it["business_lines"])})


def downgrade() -> None:
    op.execute("DELETE FROM permissions WHERE resource = 'intelligence'")
    op.drop_index("ix_bi_ai_usage_created_at", table_name="bi_ai_usage")
    op.drop_table("bi_ai_usage")
    op.drop_index("ix_bi_messages_conversation_id", table_name="bi_messages")
    op.drop_table("bi_messages")
    op.drop_index("ix_bi_conversations_user_id", table_name="bi_conversations")
    op.drop_table("bi_conversations")
    op.drop_index("idx_bi_reports_kind_created", table_name="bi_reports")
    op.drop_table("bi_reports")
    op.drop_table("bi_targets")
    op.drop_table("market_research_items")
