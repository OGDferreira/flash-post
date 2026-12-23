import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.models import Base

POST_PENDING = "pending"
POST_PUBLISHING = "publishing"
POST_DONE = "done"
POST_FAILED = "failed"
POST_CANCELLED = "cancelled"

TARGET_QUEUED = "queued"
TARGET_PUBLISHING = "publishing"
TARGET_PUBLISHED = "published"
TARGET_FAILED = "failed"
TARGET_CANCELLED = "cancelled"


class XScheduledPost(Base):
    __tablename__ = "x_scheduled_posts"
    __table_args__ = (
        CheckConstraint(
            f"status IN ('{POST_PENDING}', '{POST_PUBLISHING}', '{POST_DONE}', '{POST_FAILED}', '{POST_CANCELLED}')",
            name="ck_x_scheduled_posts_status",
        ),
        Index("ix_x_scheduled_posts_workspace_id", "workspace_id"),
        Index("ix_x_scheduled_posts_scheduled_at", "scheduled_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    # Tweet content (plain text or JSON thread)
    tweet_text: Mapped[str | None] = mapped_column(String(4096))
    thread_config: Mapped[str | None] = mapped_column(String(16384))
    # Supabase Storage key for attached media (if any)
    media_storage_key: Mapped[str | None] = mapped_column(String(512))
    media_type: Mapped[str | None] = mapped_column(String(16))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=POST_PENDING, server_default=text(f"'{POST_PENDING}'"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class XScheduledPostTarget(Base):
    """One row per (post, account) pair — each account gets its own result record."""
    __tablename__ = "x_scheduled_post_targets"
    __table_args__ = (
        CheckConstraint(
            f"status IN ('{TARGET_QUEUED}', '{TARGET_PUBLISHING}', '{TARGET_PUBLISHED}', '{TARGET_FAILED}', '{TARGET_CANCELLED}')",
            name="ck_x_scheduled_post_targets_status",
        ),
        Index("ix_x_scheduled_post_targets_post_id", "post_id"),
        Index("ix_x_scheduled_post_targets_account_id", "account_id"),
        Index("ix_x_scheduled_post_targets_due", "status", "post_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_scheduled_posts.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=TARGET_QUEUED, server_default=text(f"'{TARGET_QUEUED}'"))
    tweet_id: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(1024))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class XApiUsage(Base):
    """X API usage tracking for cost monitoring."""
    __tablename__ = "x_api_usage"
    __table_args__ = (
        Index("ix_x_api_usage_workspace_id", "workspace_id"),
        Index("ix_x_api_usage_recorded_at", "recorded_at"),
        Index("ix_x_api_usage_endpoint", "endpoint"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL")
    )
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    # HTTP method: GET, POST, DELETE
    method: Mapped[str] = mapped_column(String(8), nullable=False, default="POST")
    response_status: Mapped[int | None] = mapped_column(Integer)
    # X-RateLimit headers if present
    rate_limit_remaining: Mapped[int | None] = mapped_column(Integer)
    rate_limit_reset: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
