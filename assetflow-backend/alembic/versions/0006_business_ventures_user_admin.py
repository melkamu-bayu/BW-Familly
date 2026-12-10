"""Business Ventures, account administration and richer, immutable audit log

Additive and data-preserving:

1. business_types (configurable; seeded with common types), business_ventures,
   venture_asset_assignments (history kept; one open assignment per asset),
   venture_documents (supporting documents stored in the database).
2. Category PROJECT is displayed as "Business Ventures" (code unchanged, so
   every existing reference keeps working). The existing project business
   unit(s) are linked to a venture of type "Gold Mining" -- the project, its
   transactions, documents and audit history are untouched.
3. New asset categories EQUIPMENT, ELECTRONICS, FURNITURE, OTHER_ASSETS for the
   existing asset register (data rows only).
4. users: suspended_at, suspension_reason, deleted_by (soft deletion keeps the
   row, so every historical reference still resolves).
5. audit_logs: actor_name, actor_role, module, entity_name, request_id,
   ip_address, result (NULL on older rows, which are not modified), plus a
   trigger that rejects UPDATE/DELETE/TRUNCATE so the application cannot alter
   or erase audit history.
6. Permissions: ventures:read for manager and accountant (writes: super_admin).

Downgrade is deliberately conservative:
- the audit_logs columns and the append-only trigger are KEPT (audit history is
  never stripped or made editable again); upgrade re-uses them;
- the users columns are KEPT; suspended accounts are deactivated first so the
  older code, which does not know about suspension, cannot let them sign in;
- it REFUSES to run while businesses, asset assignments, documents or
  admin-created business types exist, instead of silently dropping them;
- otherwise it removes the venture tables, the new (unused) categories and the
  ventures permission, and restores the "Projects" category name.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
NEW_ID = sa.text("uuid_generate_v4()")
NOW = sa.text("now()")

DEFAULT_TYPES = [
    ("Gold Mining", "Artisanal and small-scale gold mining and processing.", 10),
    ("Commercial Farming", "Crop production for sale.", 20),
    ("Livestock Farming", "Cattle, poultry, dairy and other livestock.", 30),
    ("Manufacturing", "Production and processing of goods.", 40),
    ("Software Development", "Software products and IT services.", 50),
    ("Real Estate Development", "Building and developing property for sale or rent.", 60),
    ("Other Businesses", "Any other business activity.", 90),
]
NEW_ASSET_CATEGORIES = [("EQUIPMENT", "Equipment"), ("ELECTRONICS", "Electronics"), ("FURNITURE", "Furniture"), ("OTHER_ASSETS", "Other assets")]
AUDIT_COLUMNS = [("actor_name", 150), ("actor_role", 50), ("module", 40), ("entity_name", 200), ("request_id", 64), ("ip_address", 64), ("result", 20)]


def upgrade() -> None:
    conn = op.get_bind()

    op.create_table(
        "business_types",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW),
    )
    op.create_index("uq_business_types_name", "business_types", [sa.text("lower(name)")], unique=True)

    op.create_table(
        "business_ventures",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("business_unit_id", UUID, sa.ForeignKey("business_units.id"), nullable=False, unique=True),
        sa.Column("project_id", UUID, sa.ForeignKey("projects.id"), unique=True),
        sa.Column("business_type_id", UUID, sa.ForeignKey("business_types.id"), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("location", sa.String(200)),
        sa.Column("responsible_person", sa.String(150)),
        sa.Column("start_date", sa.Date()),
        sa.Column("initial_capital", sa.Numeric(16, 2)),
        sa.Column("current_valuation", sa.Numeric(16, 2)),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("notes", sa.Text()),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW),
        sa.CheckConstraint("status IN ('planning','active','suspended','closed')", name="ck_business_ventures_status"),
        sa.CheckConstraint("initial_capital IS NULL OR initial_capital >= 0", name="ck_business_ventures_capital"),
        sa.CheckConstraint("current_valuation IS NULL OR current_valuation >= 0", name="ck_business_ventures_valuation"),
    )
    op.create_index("ix_business_ventures_business_type_id", "business_ventures", ["business_type_id"])

    op.create_table(
        "venture_asset_assignments",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("venture_id", UUID, sa.ForeignKey("business_ventures.id"), nullable=False),
        sa.Column("asset_unit_id", UUID, sa.ForeignKey("business_units.id"), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("assigned_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("unassigned_at", sa.DateTime(timezone=True)),
        sa.Column("unassigned_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("end_reason", sa.String(20)),
        sa.Column("note", sa.String(300)),
    )
    op.create_index("ix_venture_asset_venture", "venture_asset_assignments", ["venture_id"])
    op.create_index("uq_venture_asset_open", "venture_asset_assignments", ["asset_unit_id"], unique=True,
                    postgresql_where=sa.text("unassigned_at IS NULL"))

    op.create_table(
        "venture_documents",
        sa.Column("id", UUID, primary_key=True, server_default=NEW_ID),
        sa.Column("venture_id", UUID, sa.ForeignKey("business_ventures.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by", UUID, sa.ForeignKey("users.id")),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("deleted_by", UUID, sa.ForeignKey("users.id")),
    )
    op.create_index("ix_venture_documents_venture_id", "venture_documents", ["venture_id"])

    # Seed default business types (editable data, not code).
    for name, desc, order in DEFAULT_TYPES:
        conn.execute(sa.text("INSERT INTO business_types (name, description, sort_order) SELECT :n, :d, :o "
                             "WHERE NOT EXISTS (SELECT 1 FROM business_types WHERE lower(name) = lower(:n))"),
                     {"n": name, "d": desc, "o": order})

    # Category PROJECT is shown as Business Ventures (code unchanged).
    conn.execute(sa.text("UPDATE business_categories SET name = 'Business Ventures' WHERE code = 'PROJECT'"))
    for code, name in NEW_ASSET_CATEGORIES:
        conn.execute(sa.text("INSERT INTO business_categories (code, name) SELECT :c, :n "
                             "WHERE NOT EXISTS (SELECT 1 FROM business_categories WHERE code = :c)"), {"c": code, "n": name})

    # Link each existing project to a Gold Mining venture (no data is copied or converted).
    conn.execute(sa.text("""
        INSERT INTO business_ventures (business_unit_id, project_id, business_type_id, name, description, initial_capital, status)
        SELECT p.business_unit_id, p.id, t.id,
               CASE WHEN bu.name IN ('Projects', 'Project') THEN 'Gold Mining Project' ELSE bu.name END,
               'Existing gold-mining project, linked to Business Ventures by migration 0006. Its transactions are recorded in the project ledger.',
               NULLIF(p.initial_investment, 0),
               CASE WHEN p.status IN ('planning','active','suspended','closed') THEN p.status
                    WHEN p.status = 'completed' THEN 'closed' ELSE 'active' END
        FROM projects p
        JOIN business_units bu ON bu.id = p.business_unit_id
        JOIN business_types t ON lower(t.name) = 'gold mining'
        WHERE NOT EXISTS (SELECT 1 FROM business_ventures v WHERE v.project_id = p.id OR v.business_unit_id = p.business_unit_id)
    """))

    # Account administration (IF NOT EXISTS: a downgrade keeps these columns).
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS suspended_at TIMESTAMPTZ")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS suspension_reason VARCHAR(300)")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS deleted_by UUID")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_users_deleted_by') THEN
                ALTER TABLE users ADD CONSTRAINT fk_users_deleted_by FOREIGN KEY (deleted_by) REFERENCES users(id);
            END IF;
        END $$
    """)

    # Richer audit context; older rows keep NULLs and are not modified.
    for name, length in AUDIT_COLUMNS:
        op.execute(f"ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS {name} VARCHAR({length})")
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_module ON audit_logs (module, created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs (user_id, created_at)")

    # Append-only enforcement: the application can only INSERT audit rows.
    op.execute("""
        CREATE OR REPLACE FUNCTION audit_logs_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only (% is not allowed)', TG_OP USING ERRCODE = 'insufficient_privilege';
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_update ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs")
    op.execute("CREATE TRIGGER trg_audit_logs_no_update BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION audit_logs_append_only()")
    op.execute("CREATE TRIGGER trg_audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_append_only()")

    for role in ("manager", "accountant"):
        conn.execute(sa.text("INSERT INTO permissions (role_id, resource, action) SELECT id, 'ventures', 'read' FROM roles WHERE name = :r "
                             "ON CONFLICT ON CONSTRAINT uq_role_resource_action DO NOTHING"), {"r": role})


def downgrade() -> None:
    conn = op.get_bind()
    # Refuse rather than silently drop what administrators created.
    blockers = {
        "businesses other than the migrated project link": "SELECT count(*) FROM business_ventures WHERE project_id IS NULL",
        "asset assignments": "SELECT count(*) FROM venture_asset_assignments",
        "venture documents": "SELECT count(*) FROM venture_documents",
        "admin-created business types": "SELECT count(*) FROM business_types WHERE created_by IS NOT NULL",
    }
    found = {k: conn.execute(sa.text(q)).scalar_one() for k, q in blockers.items()}
    found = {k: n for k, n in found.items() if n}
    if found:
        raise RuntimeError("Refusing to downgrade 0006: it would delete " + ", ".join(f"{n} {k}" for k, n in found.items())
                           + ". Export or remove them deliberately (after a backup) first.")

    # Kept on purpose: audit_logs columns, indexes and the append-only trigger
    # (audit history must never be stripped or become editable), and the users
    # columns. Suspended accounts are deactivated so older code cannot let them in.
    conn.execute(sa.text("UPDATE users SET active = false WHERE suspended_at IS NOT NULL AND active"))

    conn.execute(sa.text("DELETE FROM permissions WHERE resource = 'ventures'"))
    # New asset categories are removed only if nothing uses them.
    for code, _ in NEW_ASSET_CATEGORIES:
        conn.execute(sa.text("DELETE FROM business_categories c WHERE c.code = :c "
                             "AND NOT EXISTS (SELECT 1 FROM business_units u WHERE u.category_id = c.id)"), {"c": code})
    conn.execute(sa.text("UPDATE business_categories SET name = 'Projects' WHERE code = 'PROJECT'"))
    op.drop_index("ix_venture_documents_venture_id", table_name="venture_documents")
    op.drop_table("venture_documents")
    op.drop_index("uq_venture_asset_open", table_name="venture_asset_assignments")
    op.drop_index("ix_venture_asset_venture", table_name="venture_asset_assignments")
    op.drop_table("venture_asset_assignments")
    op.drop_index("ix_business_ventures_business_type_id", table_name="business_ventures")
    op.drop_table("business_ventures")
    op.drop_index("uq_business_types_name", table_name="business_types")
    op.drop_table("business_types")
