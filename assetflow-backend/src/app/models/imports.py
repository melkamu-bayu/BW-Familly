import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import UUIDPKMixin


class ImportBatch(Base, UUIDPKMixin):
    """One uploaded file: validation result, then (once confirmed) the import outcome."""
    __tablename__ = "import_batches"

    category: Mapped[str] = mapped_column(String(20), nullable=False, index=True)   # revenue, expense, product, sale, purchase
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="validated")  # validated, completed, partially_completed, failed, rejected
    mode: Mapped[str | None] = mapped_column(String(20))
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0)
    invalid_rows: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0)
    created_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    raw_rows: Mapped[list] = mapped_column(JSONB, default=list)    # parsed cell values, re-validated at confirmation
    records: Mapped[list] = mapped_column(JSONB, default=list)     # normalised records shown in the preview
    issues: Mapped[list] = mapped_column(JSONB, default=list)      # row-level errors and warnings
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)     # preview totals
    result: Mapped[dict | None] = mapped_column(JSONB)             # execution outcome per record
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    executed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
