"""Chief -> affiliate links with the chief's participation percentage."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.models import Base


class Affiliation(Base):
    """An affiliate belongs to at most one chief (``affiliate_user_id`` is unique)."""

    __tablename__ = "affiliations"
    __table_args__ = (
        CheckConstraint("chief_user_id <> affiliate_user_id", name="ck_affiliations_not_self"),
        CheckConstraint(
            "participation_percent >= 0 AND participation_percent <= 100",
            name="ck_affiliations_percent_range",
        ),
        CheckConstraint("status IN ('ACTIVE', 'ENDED')", name="ck_affiliations_status"),
        Index("uq_affiliations_affiliate", "affiliate_user_id", unique=True),
        Index("ix_affiliations_chief", "chief_user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chief_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    affiliate_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    participation_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )
    # What the affiliate agreed to. Splits use this, never the proposal above,
    # so a new percentage only applies after a new acceptance.
    accepted_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE", server_default="ACTIVE")
    # Which Flash Post / Flash Bot features this sócio may use (None = the default set);
    # validated by app.partners.permissions. Only the Super Admin (or the chief) changes it.
    permissions: Mapped[dict | None] = mapped_column(JSON)
    # Commission cycle rule: every ``commission_cycle_every`` sales by this sócio,
    # ``commission_cycle_owner_takes`` of them go fully to the chief (sócio gets 0).
    # Both must be set together and commission_cycle_owner_takes < commission_cycle_every.
    commission_cycle_every: Mapped[int | None] = mapped_column(Integer)
    commission_cycle_owner_takes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
