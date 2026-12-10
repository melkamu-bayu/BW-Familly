"""Session metadata on refresh tokens; Business Ventures access for roles that
used the retired gold-mining project ledger.

Revision ID: 0007
Revises: 0006

Additive and reversible. No row is deleted:
- refresh_tokens gains session_id (one login = one session, kept across token
  rotation), session_started_at, last_used_at, user_agent and ip_address.
  Existing rows become one session each (session_id = id).
- roles that had projects:read get ventures:read, because the gold-mining
  ledger screens are replaced by Business Ventures. The projects and
  project_transactions tables and their rows are kept unchanged.
Downgrade drops the session columns (session metadata only) and removes only
the ventures:read rows this migration added.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MARK = "granted by 0007"
OLD_DESC = ("Existing gold-mining project, linked to Business Ventures by migration 0006. "
            "Its transactions are recorded in the project ledger.")   # written by 0006
OLD_SEED_DESC = "Existing gold-mining project. Its transactions are recorded in the project ledger."   # written by the seed
NEW_DESC = "Gold-mining business. Record its revenue and expenses under Revenue & Expenses."


def upgrade() -> None:
    op.add_column("refresh_tokens", sa.Column("session_id", postgresql.UUID(as_uuid=True)))
    op.add_column("refresh_tokens", sa.Column("session_started_at", sa.DateTime(timezone=True)))
    op.add_column("refresh_tokens", sa.Column("last_used_at", sa.DateTime(timezone=True)))
    op.add_column("refresh_tokens", sa.Column("user_agent", sa.String(300)))
    op.add_column("refresh_tokens", sa.Column("ip_address", sa.String(64)))
    op.execute("UPDATE refresh_tokens SET session_id = id, session_started_at = created_at, last_used_at = created_at WHERE session_id IS NULL")
    op.create_index("ix_refresh_tokens_session", "refresh_tokens", ["user_id", "session_id"])

    # Remember which grants this migration adds so downgrade removes only those.
    op.execute(f"""
        CREATE TABLE IF NOT EXISTS migration_0007_grants (permission_id UUID PRIMARY KEY, note TEXT DEFAULT '{MARK}')
    """)
    op.execute("""
        WITH added AS (
            INSERT INTO permissions (role_id, resource, action)
            SELECT DISTINCT p.role_id, 'ventures', 'read' FROM permissions p
            WHERE p.resource = 'projects' AND p.action = 'read'
              AND NOT EXISTS (SELECT 1 FROM permissions q WHERE q.role_id = p.role_id AND q.resource = 'ventures' AND q.action = 'read')
            RETURNING id
        )
        INSERT INTO migration_0007_grants (permission_id) SELECT id FROM added
    """)
    # The default description pointed to the retired ledger; only the untouched default text is updated.
    op.execute(sa.text("UPDATE business_ventures SET description = :new WHERE description IN (:old, :old_seed)")
               .bindparams(old=OLD_DESC, old_seed=OLD_SEED_DESC, new=NEW_DESC))


def downgrade() -> None:
    op.execute(sa.text("UPDATE business_ventures SET description = :old WHERE description = :new AND project_id IS NOT NULL")
               .bindparams(old=OLD_DESC, new=NEW_DESC))
    op.execute("DELETE FROM permissions WHERE id IN (SELECT permission_id FROM migration_0007_grants)")
    op.execute("DROP TABLE IF EXISTS migration_0007_grants")
    op.drop_index("ix_refresh_tokens_session", table_name="refresh_tokens")
    for col in ("ip_address", "user_agent", "last_used_at", "session_started_at", "session_id"):
        op.drop_column("refresh_tokens", col)
