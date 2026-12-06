"""security hardening: lockout counters, password_changed_at, project txn idempotency

Purely additive: new nullable/defaulted columns only. No data is modified
or removed, so this is safe to run against the live Neon database.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql  # noqa: F401  (sa.dialects.postgresql)
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("pin_failed_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("pin_locked_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))
    # Idempotency for project transactions: a retried "investment" request
    # previously added to additional_investment twice. Nullable so existing
    # rows are untouched.
    op.add_column("project_transactions", sa.Column("idempotency_key", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True))
    op.create_unique_constraint("uq_project_txn_idempotency", "project_transactions", ["idempotency_key"])
    # Speeds up /sync/pull and audit listings, which filter by created_at.
    op.create_index("idx_revenue_created_at", "revenue_transactions", ["created_at"])
    op.create_index("idx_expense_created_at", "expense_transactions", ["created_at"])
    op.create_index("idx_audit_created_at", "audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_constraint("uq_project_txn_idempotency", "project_transactions", type_="unique")
    op.drop_column("project_transactions", "idempotency_key")
    op.drop_index("idx_audit_created_at", table_name="audit_logs")
    op.drop_index("idx_expense_created_at", table_name="expense_transactions")
    op.drop_index("idx_revenue_created_at", table_name="revenue_transactions")
    for col in ("password_changed_at", "pin_locked_until", "pin_failed_attempts", "locked_until", "failed_login_attempts"):
        op.drop_column("users", col)
