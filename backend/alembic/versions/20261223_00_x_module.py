"""x_module: Add FlashPost X tables (accounts, folders, loops, media, publications, scheduled posts, API usage).

Revision ID: 20261223_00
Revises: 20261213_00
Create Date: 2026-12-23 00:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261223_00"
down_revision: Union[str, None] = "20261213_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # x_profile_folders — must exist before x_accounts references it
    op.create_table(
        "x_profile_folders",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("workspace_id", "name", name="uq_x_profile_folders_workspace_name"),
    )
    op.create_index("ix_x_profile_folders_workspace_id", "x_profile_folders", ["workspace_id"])

    # x_accounts
    op.create_table(
        "x_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("folder_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_profile_folders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("connected_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("x_user_id", sa.String(64), nullable=False),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False, server_default=""),
        sa.Column("profile_image_url", sa.String(512), nullable=True),
        sa.Column("encrypted_access_token", sa.String(1024), nullable=True),
        sa.Column("encrypted_refresh_token", sa.String(1024), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("publication_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="'connected'"),
        sa.Column("error_message", sa.String(512), nullable=True),
        sa.Column("first_connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("workspace_id", "x_user_id", name="uq_x_accounts_workspace_user"),
        sa.CheckConstraint("status IN ('connected', 'disconnected', 'error')", name="ck_x_accounts_status"),
    )
    op.create_index("ix_x_accounts_workspace_id", "x_accounts", ["workspace_id"])
    op.create_index("ix_x_accounts_status", "x_accounts", ["status"])

    # x_loops
    op.create_table(
        "x_loops",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(512), nullable=True),
        sa.Column("interval_min_minutes", sa.Integer, nullable=False),
        sa.Column("interval_max_minutes", sa.Integer, nullable=False),
        sa.Column("daily_limit_per_account", sa.Integer, nullable=False, server_default="17"),
        sa.Column("status", sa.String(16), nullable=False, server_default="'active'"),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("interval_min_minutes >= 1 AND interval_max_minutes >= interval_min_minutes", name="ck_x_loops_interval_range"),
        sa.CheckConstraint("daily_limit_per_account >= 1", name="ck_x_loops_daily_limit"),
        sa.CheckConstraint("status IN ('active', 'paused')", name="ck_x_loops_status"),
    )
    op.create_index("ix_x_loops_workspace_id", "x_loops", ["workspace_id"])
    op.create_index("ix_x_loops_due", "x_loops", ["status", "next_run_at"])

    # x_loop_accounts
    op.create_table(
        "x_loop_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("loop_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_loops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("loop_id", "account_id", name="uq_x_loop_accounts"),
    )
    op.create_index("ix_x_loop_accounts_loop_id", "x_loop_accounts", ["loop_id"])
    op.create_index("ix_x_loop_accounts_account_id", "x_loop_accounts", ["account_id"])

    # x_loop_account_states
    op.create_table(
        "x_loop_account_states",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("loop_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_loops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("playlist_position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_publish_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("loop_id", "account_id", name="uq_x_loop_account_states"),
    )
    op.create_index("ix_x_loop_account_states_loop_id", "x_loop_account_states", ["loop_id"])

    # x_media
    op.create_table(
        "x_media",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("media_type", sa.String(16), nullable=False, server_default="'text'"),
        sa.Column("storage_key", sa.String(512), nullable=True),
        sa.Column("original_filename", sa.String(256), nullable=True),
        sa.Column("tweet_text", sa.String(4096), nullable=True),
        sa.Column("thread_config", sa.String(16384), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("media_type IN ('image', 'video', 'text')", name="ck_x_media_type"),
    )
    op.create_index("ix_x_media_workspace_id", "x_media", ["workspace_id"])

    # x_loop_media
    op.create_table(
        "x_loop_media",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("loop_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_loops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("media_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_media.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("loop_id", "media_id", name="uq_x_loop_media"),
    )
    op.create_index("ix_x_loop_media_loop_id", "x_loop_media", ["loop_id"])

    # x_scheduled_posts
    op.create_table(
        "x_scheduled_posts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tweet_text", sa.String(4096), nullable=True),
        sa.Column("thread_config", sa.String(16384), nullable=True),
        sa.Column("media_storage_key", sa.String(512), nullable=True),
        sa.Column("media_type", sa.String(16), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="'pending'"),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending', 'publishing', 'done', 'failed', 'cancelled')", name="ck_x_scheduled_posts_status"),
    )
    op.create_index("ix_x_scheduled_posts_workspace_id", "x_scheduled_posts", ["workspace_id"])
    op.create_index("ix_x_scheduled_posts_scheduled_at", "x_scheduled_posts", ["scheduled_at"])

    # x_scheduled_post_targets
    op.create_table(
        "x_scheduled_post_targets",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("post_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_scheduled_posts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="'queued'"),
        sa.Column("tweet_id", sa.String(64), nullable=True),
        sa.Column("error_message", sa.String(1024), nullable=True),
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('queued', 'publishing', 'published', 'failed', 'cancelled')", name="ck_x_scheduled_post_targets_status"),
    )
    op.create_index("ix_x_scheduled_post_targets_post_id", "x_scheduled_post_targets", ["post_id"])
    op.create_index("ix_x_scheduled_post_targets_account_id", "x_scheduled_post_targets", ["account_id"])
    op.create_index("ix_x_scheduled_post_targets_due", "x_scheduled_post_targets", ["status", "post_id"])

    # x_publication_jobs
    op.create_table(
        "x_publication_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("loop_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_loops.id", ondelete="SET NULL"), nullable=True),
        sa.Column("account_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("media_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_media.id", ondelete="SET NULL"), nullable=True),
        sa.Column("scheduled_post_target_id", sa.Uuid(as_uuid=True), sa.ForeignKey("x_scheduled_post_targets.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="'queued'"),
        sa.Column("tweet_id", sa.String(64), nullable=True),
        sa.Column("error_message", sa.String(1024), nullable=True),
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('queued', 'publishing', 'confirmed', 'failed')", name="ck_x_publication_jobs_status"),
    )
    op.create_index("ix_x_publication_jobs_due", "x_publication_jobs", ["status", "scheduled_at"])
    op.create_index("ix_x_publication_jobs_account_id", "x_publication_jobs", ["account_id"])
    # Partial unique index: at most one active job per (loop, account)
    op.execute(
        "CREATE UNIQUE INDEX uq_x_publication_jobs_active ON x_publication_jobs (loop_id, account_id) "
        "WHERE status IN ('queued', 'publishing') AND loop_id IS NOT NULL"
    )

    # x_api_usage
    op.create_table(
        "x_api_usage",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("method", sa.String(8), nullable=False, server_default="'POST'"),
        sa.Column("response_status", sa.Integer, nullable=True),
        sa.Column("rate_limit_remaining", sa.Integer, nullable=True),
        sa.Column("rate_limit_reset", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_x_api_usage_workspace_id", "x_api_usage", ["workspace_id"])
    op.create_index("ix_x_api_usage_recorded_at", "x_api_usage", ["recorded_at"])
    op.create_index("ix_x_api_usage_endpoint", "x_api_usage", ["endpoint"])


def downgrade() -> None:
    op.drop_table("x_api_usage")
    op.execute("DROP INDEX IF EXISTS uq_x_publication_jobs_active")
    op.drop_table("x_publication_jobs")
    op.drop_table("x_scheduled_post_targets")
    op.drop_table("x_scheduled_posts")
    op.drop_table("x_loop_media")
    op.drop_table("x_media")
    op.drop_table("x_loop_account_states")
    op.drop_table("x_loop_accounts")
    op.drop_table("x_loops")
    op.drop_table("x_accounts")
    op.drop_table("x_profile_folders")
