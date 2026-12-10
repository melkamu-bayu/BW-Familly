"""Business Ventures: configurable business types, venture records and the
assignment of existing assets (vehicles, machines, equipment, houses ...) to
ventures. Assets are NOT copied: an assignment points at the asset's existing
business_units row, and closed assignments are kept as history."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class BusinessType(Base, UUIDPKMixin, TimestampMixin):
    """Configurable from the admin web; never hard-coded."""
    __tablename__ = "business_types"
    __table_args__ = (Index("uq_business_types_name", text("lower(name)"), unique=True),)

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, server_default="100", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BusinessVenture(Base, UUIDPKMixin, TimestampMixin):
    """A business inside Business Ventures. Its business_unit row is what
    revenue/expense transactions reference (same pattern as vehicles/houses).
    The pre-existing Gold-Mining Project keeps its own project + business unit
    and is linked here via business_unit_id/project_id."""
    __tablename__ = "business_ventures"

    business_unit_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("business_units.id"), unique=True, nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id"), unique=True)
    business_type_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("business_types.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(200))
    responsible_person: Mapped[str | None] = mapped_column(String(150))
    start_date: Mapped[date | None] = mapped_column(Date)
    initial_capital: Mapped[float | None] = mapped_column(Numeric(16, 2))
    current_valuation: Mapped[float | None] = mapped_column(Numeric(16, 2))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active", nullable=False)  # planning, active, suspended, closed
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VentureAssetAssignment(Base, UUIDPKMixin):
    """Asset <-> venture assignment history. An asset has at most one OPEN
    assignment (unassigned_at IS NULL); removing or transferring closes it."""
    __tablename__ = "venture_asset_assignments"
    __table_args__ = (
        Index("uq_venture_asset_open", "asset_unit_id", unique=True, postgresql_where=text("unassigned_at IS NULL")),
        Index("ix_venture_asset_venture", "venture_id"),
    )

    venture_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("business_ventures.id"), nullable=False)
    asset_unit_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("business_units.id"), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unassigned_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    end_reason: Mapped[str | None] = mapped_column(String(20))   # removed, transferred
    note: Mapped[str | None] = mapped_column(String(300))


class VentureDocument(Base, UUIDPKMixin):
    """Supporting document stored in the database (the app container's disk is
    not persistent). Soft-deleted only, so the record of what was filed stays."""
    __tablename__ = "venture_documents"

    venture_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("business_ventures.id"), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
