import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.models import Base

# XPublicationJob terminal statuses
JOB_CONFIRMED = "confirmed"
JOB_FAILED = "failed"
# In-flight statuses
JOB_QUEUED = "queued"
JOB_PUBLISHING = "publishing"
ACTIVE_JOB_STATUSES = (JOB_QUEUED, JOB_PUBLISHING)


class XLoop(Base):
    __tablename__ = "x_loops"
    __table_args__ = (
        CheckConstraint(
            "interval_min_minutes >= 1 AND interval_max_minutes >= interval_min_minutes",
            name="ck_x_loops_interval_range",
        ),
        CheckConstraint("daily_limit_per_account >= 1", name="ck_x_loops_daily_limit"),
        CheckConstraint("status IN ('active', 'paused')", name="ck_x_loops_status"),
        Index("ix_x_loops_due", "status", "next_run_at"),
        Index("ix_x_loops_workspace_id", "workspace_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(512))
    interval_min_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    interval_max_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    daily_limit_per_account: Mapped[int] = mapped_column(Integer, nullable=False, default=17)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", server_default=text("'active'"))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class XLoopAccount(Base):
    __tablename__ = "x_loop_accounts"
    __table_args__ = (
        UniqueConstraint("loop_id", "account_id", name="uq_x_loop_accounts"),
        Index("ix_x_loop_accounts_loop_id", "loop_id"),
        Index("ix_x_loop_accounts_account_id", "account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_loops.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class XLoopAccountState(Base):
    """Per-account playlist cursor — independent of other accounts in the same loop."""
    __tablename__ = "x_loop_account_states"
    __table_args__ = (
        UniqueConstraint("loop_id", "account_id", name="uq_x_loop_account_states"),
        Index("ix_x_loop_account_states_loop_id", "loop_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_loops.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False
    )
    # 0-based index into the loop's ordered media playlist
    playlist_position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    next_publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class XMedia(Base):
    __tablename__ = "x_media"
    __table_args__ = (
        CheckConstraint(
            "media_type IN ('image', 'video', 'text')",
            name="ck_x_media_type",
        ),
        Index("ix_x_media_workspace_id", "workspace_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    media_type: Mapped[str] = mapped_column(String(16), nullable=False, default="text")
    # Supabase Storage key (sanitized) or null for text-only tweets
    storage_key: Mapped[str | None] = mapped_column(String(512))
    original_filename: Mapped[str | None] = mapped_column(String(256))
    # Tweet text (up to 280 chars for standard, more for X Blue)
    tweet_text: Mapped[str | None] = mapped_column(String(4096))
    # For thread support: JSON list of tweet texts/media
    thread_config: Mapped[str | None] = mapped_column(String(16384))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class XLoopMedia(Base):
    __tablename__ = "x_loop_media"
    __table_args__ = (
        UniqueConstraint("loop_id", "media_id", name="uq_x_loop_media"),
        Index("ix_x_loop_media_loop_id", "loop_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_loops.id", ondelete="CASCADE"), nullable=False
    )
    media_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_media.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class XPublicationJob(Base):
    __tablename__ = "x_publication_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'publishing', 'confirmed', 'failed')",
            name="ck_x_publication_jobs_status",
        ),
        # At most one active job per (loop, account) — prevents double-publishing
        UniqueConstraint(
            "loop_id", "account_id",
            name="uq_x_publication_jobs_active",
            # partial — only while in-flight; enforced at app layer for SQLite compat
        ),
        Index("ix_x_publication_jobs_due", "status", "scheduled_at"),
        Index("ix_x_publication_jobs_account_id", "account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    loop_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_loops.id", ondelete="SET NULL")
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False
    )
    media_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_media.id", ondelete="SET NULL")
    )
    # For one-off (non-loop) publications
    scheduled_post_target_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_scheduled_post_targets.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", server_default=text("'queued'"))
    # X API tweet ID on success
    tweet_id: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(1024))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
