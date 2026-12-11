"""Per-user automatic sign-out after inactivity.

Revision ID: 0008
Revises: 0007

Additive and reversible: users.idle_timeout_minutes (NULL = default 15), with a
CHECK constraint so no value outside 1-15 minutes can be stored, whatever writes it.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("idle_timeout_minutes", sa.SmallInteger(), nullable=True))
    op.create_check_constraint("ck_users_idle_timeout_minutes", "users",
                               "idle_timeout_minutes IS NULL OR idle_timeout_minutes BETWEEN 1 AND 15")


def downgrade() -> None:
    op.drop_constraint("ck_users_idle_timeout_minutes", "users", type_="check")
    op.drop_column("users", "idle_timeout_minutes")
