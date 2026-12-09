"""Brand spelling: 'BW Familly' -> 'BW Family' in curated market research text

Data-only, non-destructive. Migration 0003 copied the curated research items
(including their 'implications' text) into market_research_items; the curated
text contained the old misspelling. Only rows with origin='curated' and the
known slugs are touched, and only the brand words are replaced. No schema
change, no row deleted.

Downgrade restores the old spelling in the same rows (exact inverse).

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SLUGS = ("addis-rent-cap-2026-27", "income-tax-1395-2025", "inflation-sep-2026")
OLD, NEW = "BW Familly", "BW Family"


def _swap(old: str, new: str) -> None:
    op.get_bind().execute(sa.text(
        "UPDATE market_research_items SET implications = replace(implications, :old, :new), updated_at = now() "
        "WHERE origin = 'curated' AND slug = ANY(:slugs) AND implications LIKE '%' || :old || '%'"),
        {"old": old, "new": new, "slugs": list(SLUGS)})


def upgrade() -> None:
    _swap(OLD, NEW)


def downgrade() -> None:
    _swap(NEW, OLD)
