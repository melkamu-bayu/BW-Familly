"""Bulk Import Center: import batches, expense reference, permission

Purely additive:
- new table import_batches (history, preview and outcome of each upload);
- new nullable column expense_transactions.reference_number (+ index), the
  internal voucher reference used to detect duplicate expense imports
  (revenue_transactions already has reference_number; an index is added);
- permission imports:create for existing manager and accountant roles.

Downgrade removes exactly these objects. No existing row is modified.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB()


def upgrade() -> None:
    op.create_table(
        "import_batches",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("file_format", sa.String(10), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="validated"),
        sa.Column("mode", sa.String(20)),
        sa.Column("total_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("valid_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("invalid_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("raw_rows", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("records", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("issues", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("summary", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("result", JSONB),
        sa.Column("uploaded_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("executed_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("executed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_import_batches_category", "import_batches", ["category"])
    op.create_index("ix_import_batches_file_sha256", "import_batches", ["file_sha256"])
    op.create_index("ix_import_batches_created_at", "import_batches", ["created_at"])

    op.add_column("expense_transactions", sa.Column("reference_number", sa.String(60), nullable=True))
    op.create_index("idx_expense_reference_number", "expense_transactions", [sa.text("lower(reference_number)")])
    op.create_index("idx_revenue_reference_number", "revenue_transactions", [sa.text("lower(reference_number)")])

    conn = op.get_bind()
    for role in ("manager", "accountant"):
        conn.execute(sa.text(
            "INSERT INTO permissions (role_id, resource, action) SELECT id, 'imports', 'create' FROM roles WHERE name = :role "
            "ON CONFLICT ON CONSTRAINT uq_role_resource_action DO NOTHING"), {"role": role})


def downgrade() -> None:
    op.execute("DELETE FROM permissions WHERE resource = 'imports'")
    op.drop_index("idx_revenue_reference_number", table_name="revenue_transactions")
    op.drop_index("idx_expense_reference_number", table_name="expense_transactions")
    op.drop_column("expense_transactions", "reference_number")
    op.drop_index("ix_import_batches_created_at", table_name="import_batches")
    op.drop_index("ix_import_batches_file_sha256", table_name="import_batches")
    op.drop_index("ix_import_batches_category", table_name="import_batches")
    op.drop_table("import_batches")
