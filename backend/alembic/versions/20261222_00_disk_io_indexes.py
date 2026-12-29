"""disk_io_indexes: add missing FK indexes and drop unused indexes to reduce Disk IO.

72 unindexed foreign keys cause sequential scans on joins/cascades.
28 never-used indexes waste disk and increase write amplification.

Revision ID: 20261222_00
Revises: 20261213_00
Create Date: 2026-12-22 05:00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261222_00"
down_revision: Union[str, None] = "20261213_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Drop 28 unused indexes (confirmed never-used by pg_stat_user_indexes) ──
    op.drop_index("ix_instagram_automation_events_automation", table_name="instagram_automation_events", if_exists=True)
    op.drop_index("ix_tg_flow_import_codes_flow", table_name="tg_flow_import_codes", if_exists=True)
    op.drop_index("ix_forwarded_sales_chief", table_name="forwarded_sales", if_exists=True)
    op.drop_index("ix_bot_partner_sales_partnership_paid", table_name="bot_partner_sales", if_exists=True)
    op.drop_index("ix_bot_partner_sales_partner_paid", table_name="bot_partner_sales", if_exists=True)
    op.drop_index("ix_bot_partner_sales_owner_paid", table_name="bot_partner_sales", if_exists=True)
    op.drop_index("ix_bot_partner_sales_status", table_name="bot_partner_sales", if_exists=True)
    op.drop_index("ix_bot_partner_payouts_partnership_at", table_name="bot_partner_payouts", if_exists=True)
    op.drop_index("ix_ig_extension_config_token", table_name="ig_extension_configs", if_exists=True)
    op.drop_index("ix_admin_audit_logs_created", table_name="admin_audit_logs", if_exists=True)
    op.drop_index("ix_affiliations_chief", table_name="affiliations", if_exists=True)
    op.drop_index("ix_audit_events_entity", table_name="audit_events", if_exists=True)
    op.drop_index("ix_collaborator_invites_workspace", table_name="collaborator_invites", if_exists=True)
    op.drop_index("ix_email_accounts_import_batch_id", table_name="email_accounts", if_exists=True)
    op.drop_index("ix_fee_change_logs_changed_by", table_name="fee_change_logs", if_exists=True)
    op.drop_index("ix_fee_change_logs_created", table_name="fee_change_logs", if_exists=True)
    op.drop_index("ix_fee_change_logs_user", table_name="fee_change_logs", if_exists=True)
    op.drop_index("ix_global_chat_created_at", table_name="global_chat_messages", if_exists=True)
    op.drop_index("ix_global_chat_expires_at", table_name="global_chat_messages", if_exists=True)
    op.drop_index("ix_instagram_profile_folders_workspace_id", table_name="instagram_profile_folders", if_exists=True)
    op.drop_index("ix_shark_accounts_workspace", table_name="shark_accounts", if_exists=True)
    op.drop_index("ix_shark_events_operation_occurred_at", table_name="shark_events", if_exists=True)
    op.drop_index("ix_shark_leads_workspace_bot", table_name="shark_leads", if_exists=True)
    op.drop_index("ix_shark_transactions_workspace_bot", table_name="shark_transactions", if_exists=True)
    op.drop_index("ix_smokepay_operations_workspace", table_name="smokepay_operations", if_exists=True)
    op.drop_index("ix_tg_flow_shares_owner", table_name="tg_flow_shares", if_exists=True)
    op.drop_index("ix_tg_flow_shares_partner", table_name="tg_flow_shares", if_exists=True)
    op.drop_index("ix_tg_groups_workspace", table_name="tg_groups", if_exists=True)

    # ── Add indexes for all 72 unindexed foreign keys ──────────────────────────
    # Ordered hottest-first by seq_tup_read to get maximum impact early.

    # tg_leads (7.5B seq_tup_read) ─────────────────────────────────────────────
    op.create_index("ix_tg_leads_flow", "tg_leads", ["flow_id"], unique=False)

    # instagram_publication_jobs (3.2B seq_tup_read) ───────────────────────────
    op.create_index("ix_instagram_publication_jobs_workspace", "instagram_publication_jobs", ["workspace_id"], unique=False)
    op.create_index("ix_instagram_publication_jobs_media", "instagram_publication_jobs", ["media_id"], unique=False)

    # tg_jobs (59M seq_tup_read) ───────────────────────────────────────────────
    op.create_index("ix_tg_jobs_workspace", "tg_jobs", ["workspace_id"], unique=False)
    op.create_index("ix_tg_jobs_bot", "tg_jobs", ["bot_id"], unique=False)
    op.create_index("ix_tg_jobs_lead", "tg_jobs", ["lead_id"], unique=False)

    # tg_messages (85M seq_tup_read) ───────────────────────────────────────────
    op.create_index("ix_tg_messages_workspace", "tg_messages", ["workspace_id"], unique=False)
    op.create_index("ix_tg_messages_bot", "tg_messages", ["bot_id"], unique=False)
    op.create_index("ix_tg_messages_media", "tg_messages", ["media_id"], unique=False)
    op.create_index("ix_tg_messages_sent_by", "tg_messages", ["sent_by_user_id"], unique=False)

    # tg_bots (cascade-delete hotspot) ─────────────────────────────────────────
    op.create_index("ix_tg_bots_flow", "tg_bots", ["flow_id"], unique=False)
    op.create_index("ix_tg_bots_home_workspace", "tg_bots", ["home_workspace_id"], unique=False)
    op.create_index("ix_tg_bots_folder", "tg_bots", ["folder_id"], unique=False)

    # instagram_accounts (cascade-delete hotspot) ──────────────────────────────
    op.create_index("ix_instagram_accounts_app_credential", "instagram_accounts", ["app_credential_id"], unique=False)
    op.create_index("ix_instagram_accounts_connected_by", "instagram_accounts", ["connected_by_user_id"], unique=False)
    op.create_index("ix_instagram_accounts_folder", "instagram_accounts", ["profile_folder_id"], unique=False)

    # tg_subscriptions ──────────────────────────────────────────────────────────
    op.create_index("ix_tg_subscriptions_bot", "tg_subscriptions", ["bot_id"], unique=False)
    op.create_index("ix_tg_subscriptions_lead", "tg_subscriptions", ["lead_id"], unique=False)
    op.create_index("ix_tg_subscriptions_order", "tg_subscriptions", ["order_id"], unique=False)

    # tg_orders ─────────────────────────────────────────────────────────────────
    op.create_index("ix_tg_orders_bot", "tg_orders", ["bot_id"], unique=False)
    op.create_index("ix_tg_orders_lead", "tg_orders", ["lead_id"], unique=False)
    op.create_index("ix_tg_orders_flow", "tg_orders", ["flow_id"], unique=False)

    # instagram_loop_account_states ─────────────────────────────────────────────
    op.create_index("ix_instagram_loop_account_states_last_media", "instagram_loop_account_states", ["last_media_id"], unique=False)

    # instagram_scheduled_posts ─────────────────────────────────────────────────
    op.create_index("ix_instagram_scheduled_posts_created_by", "instagram_scheduled_posts", ["created_by_user_id"], unique=False)
    op.create_index("ix_instagram_scheduled_posts_media", "instagram_scheduled_posts", ["media_id"], unique=False)

    # instagram_scheduled_post_targets ──────────────────────────────────────────
    op.create_index("ix_instagram_scheduled_post_targets_post", "instagram_scheduled_post_targets", ["post_id"], unique=False)
    op.create_index("ix_instagram_scheduled_post_targets_workspace", "instagram_scheduled_post_targets", ["workspace_id"], unique=False)

    # platform_subscriptions & charges ──────────────────────────────────────────
    op.create_index("ix_platform_subscriptions_plan", "platform_subscriptions", ["plan_id"], unique=False)
    op.create_index("ix_platform_subscription_charges_plan", "platform_subscription_charges", ["plan_id"], unique=False)

    # push_subscriptions ────────────────────────────────────────────────────────
    op.create_index("ix_push_subscriptions_workspace", "push_subscriptions", ["workspace_id"], unique=False)

    # tg_flows ──────────────────────────────────────────────────────────────────
    op.create_index("ix_tg_flows_shared_loop", "tg_flows", ["shared_loop_id"], unique=False)
    op.create_index("ix_tg_flows_template", "tg_flows", ["template_flow_id"], unique=False)

    # tg_campaigns & campaign_runs ──────────────────────────────────────────────
    op.create_index("ix_tg_campaigns_flow", "tg_campaigns", ["flow_id"], unique=False)
    op.create_index("ix_tg_campaign_runs_workspace", "tg_campaign_runs", ["workspace_id"], unique=False)

    # tg_ab_tests ───────────────────────────────────────────────────────────────
    op.create_index("ix_tg_ab_tests_bot", "tg_ab_tests", ["bot_id"], unique=False)
    op.create_index("ix_tg_ab_tests_flow_a", "tg_ab_tests", ["flow_a_id"], unique=False)
    op.create_index("ix_tg_ab_tests_flow_b", "tg_ab_tests", ["flow_b_id"], unique=False)

    # tg_flow_folder_items & flow_import_codes & flow_shares ────────────────────
    op.create_index("ix_tg_flow_folder_items_flow", "tg_flow_folder_items", ["flow_id"], unique=False)
    op.create_index("ix_tg_flow_import_codes_workspace", "tg_flow_import_codes", ["workspace_id"], unique=False)
    op.create_index("ix_tg_flow_shares_updated_by", "tg_flow_shares", ["updated_by_user_id"], unique=False)

    # instagram_automations & connection_links ──────────────────────────────────
    op.create_index("ix_instagram_automations_created_by", "instagram_automations", ["created_by_user_id"], unique=False)
    op.create_index("ix_instagram_connection_links_app", "instagram_connection_links", ["app_id"], unique=False)
    op.create_index("ix_instagram_connection_links_created_by", "instagram_connection_links", ["created_by_user_id"], unique=False)

    # shark tables ──────────────────────────────────────────────────────────────
    op.create_index("ix_shark_leads_account", "shark_leads", ["account_id"], unique=False)
    op.create_index("ix_shark_transactions_account", "shark_transactions", ["account_id"], unique=False)

    # financial tables ──────────────────────────────────────────────────────────
    op.create_index("ix_financial_withdrawals_created_by", "financial_withdrawals", ["created_by_user_id"], unique=False)
    op.create_index("ix_financial_withdrawals_processed_by", "financial_withdrawals", ["processed_by_user_id"], unique=False)
    op.create_index("ix_financial_expenses_created_by", "financial_expenses", ["created_by_user_id"], unique=False)

    # platform liberation codes ─────────────────────────────────────────────────
    op.create_index("ix_platform_liberation_codes_created_by", "platform_liberation_codes", ["created_by_user_id"], unique=False)
    op.create_index("ix_platform_liberation_codes_redeemed_by", "platform_liberation_codes", ["redeemed_by_user_id"], unique=False)

    # collaborator tables ───────────────────────────────────────────────────────
    op.create_index("ix_collaborator_invites_created_by", "collaborator_invites", ["created_by_user_id"], unique=False)
    op.create_index("ix_collaborator_payments_paid_by", "collaborator_payments", ["paid_by_user_id"], unique=False)
    op.create_index("ix_collaborator_payments_workspace", "collaborator_payments", ["workspace_id"], unique=False)
    op.create_index("ix_collaborator_work_days_workspace", "collaborator_work_days", ["workspace_id"], unique=False)

    # bot_partners & payouts ────────────────────────────────────────────────────
    op.create_index("ix_bot_partner_payouts_created_by", "bot_partner_payouts", ["created_by_user_id"], unique=False)
    op.create_index("ix_bot_partners_invited_by", "bot_partners", ["invited_by_user_id"], unique=False)

    # forwarded_sales ───────────────────────────────────────────────────────────
    op.create_index("ix_forwarded_sales_target_user", "forwarded_sales", ["target_user_id"], unique=False)

    # audit & admin tables ──────────────────────────────────────────────────────
    op.create_index("ix_admin_audit_logs_actor", "admin_audit_logs", ["actor_user_id"], unique=False)
    op.create_index("ix_admin_audit_logs_target", "admin_audit_logs", ["target_user_id"], unique=False)
    op.create_index("ix_audit_events_actor", "audit_events", ["actor_user_id"], unique=False)
    op.create_index("ix_support_tickets_resolved_by", "support_tickets", ["resolved_by_user_id"], unique=False)
    op.create_index("ix_system_settings_updated_by", "system_settings", ["updated_by_user_id"], unique=False)

    # notifications ─────────────────────────────────────────────────────────────
    op.create_index("ix_daily_views_goal_notifications_user", "daily_views_goal_notifications", ["user_id"], unique=False)
    op.create_index("ix_daily_views_goal_notifications_workspace", "daily_views_goal_notifications", ["workspace_id"], unique=False)
    op.create_index("ix_daily_views_goals_updated_by", "daily_views_goals", ["updated_by_user_id"], unique=False)
    op.create_index("ix_daily_views_goals_user", "daily_views_goals", ["user_id"], unique=False)
    op.create_index("ix_milestone_notifications_user", "milestone_notifications", ["user_id"], unique=False)
    op.create_index("ix_diagnostics_events_user", "diagnostics_events", ["user_id"], unique=False)

    # misc ──────────────────────────────────────────────────────────────────────
    op.create_index("ix_extensions_created_by", "extensions", ["created_by_user_id"], unique=False)
    op.create_index("ix_global_chat_messages_author", "global_chat_messages", ["author_user_id"], unique=False)
    op.create_index("ix_users_invited_by", "users", ["invited_by_user_id"], unique=False)
    op.create_index("ix_workspaces_alerts_bot", "workspaces", ["alerts_telegram_bot_id"], unique=False)


def downgrade() -> None:
    # Remove new FK indexes
    for idx in [
        ("ix_tg_leads_flow", "tg_leads"),
        ("ix_instagram_publication_jobs_workspace", "instagram_publication_jobs"),
        ("ix_instagram_publication_jobs_media", "instagram_publication_jobs"),
        ("ix_tg_jobs_workspace", "tg_jobs"),
        ("ix_tg_jobs_bot", "tg_jobs"),
        ("ix_tg_jobs_lead", "tg_jobs"),
        ("ix_tg_messages_workspace", "tg_messages"),
        ("ix_tg_messages_bot", "tg_messages"),
        ("ix_tg_messages_media", "tg_messages"),
        ("ix_tg_messages_sent_by", "tg_messages"),
        ("ix_tg_bots_flow", "tg_bots"),
        ("ix_tg_bots_home_workspace", "tg_bots"),
        ("ix_tg_bots_folder", "tg_bots"),
        ("ix_instagram_accounts_app_credential", "instagram_accounts"),
        ("ix_instagram_accounts_connected_by", "instagram_accounts"),
        ("ix_instagram_accounts_folder", "instagram_accounts"),
        ("ix_tg_subscriptions_bot", "tg_subscriptions"),
        ("ix_tg_subscriptions_lead", "tg_subscriptions"),
        ("ix_tg_subscriptions_order", "tg_subscriptions"),
        ("ix_tg_orders_bot", "tg_orders"),
        ("ix_tg_orders_lead", "tg_orders"),
        ("ix_tg_orders_flow", "tg_orders"),
        ("ix_instagram_loop_account_states_last_media", "instagram_loop_account_states"),
        ("ix_instagram_scheduled_posts_created_by", "instagram_scheduled_posts"),
        ("ix_instagram_scheduled_posts_media", "instagram_scheduled_posts"),
        ("ix_instagram_scheduled_post_targets_post", "instagram_scheduled_post_targets"),
        ("ix_instagram_scheduled_post_targets_workspace", "instagram_scheduled_post_targets"),
        ("ix_platform_subscriptions_plan", "platform_subscriptions"),
        ("ix_platform_subscription_charges_plan", "platform_subscription_charges"),
        ("ix_push_subscriptions_workspace", "push_subscriptions"),
        ("ix_tg_flows_shared_loop", "tg_flows"),
        ("ix_tg_flows_template", "tg_flows"),
        ("ix_tg_campaigns_flow", "tg_campaigns"),
        ("ix_tg_campaign_runs_workspace", "tg_campaign_runs"),
        ("ix_tg_ab_tests_bot", "tg_ab_tests"),
        ("ix_tg_ab_tests_flow_a", "tg_ab_tests"),
        ("ix_tg_ab_tests_flow_b", "tg_ab_tests"),
        ("ix_tg_flow_folder_items_flow", "tg_flow_folder_items"),
        ("ix_tg_flow_import_codes_workspace", "tg_flow_import_codes"),
        ("ix_tg_flow_shares_updated_by", "tg_flow_shares"),
        ("ix_instagram_automations_created_by", "instagram_automations"),
        ("ix_instagram_connection_links_app", "instagram_connection_links"),
        ("ix_instagram_connection_links_created_by", "instagram_connection_links"),
        ("ix_shark_leads_account", "shark_leads"),
        ("ix_shark_transactions_account", "shark_transactions"),
        ("ix_financial_withdrawals_created_by", "financial_withdrawals"),
        ("ix_financial_withdrawals_processed_by", "financial_withdrawals"),
        ("ix_financial_expenses_created_by", "financial_expenses"),
        ("ix_platform_liberation_codes_created_by", "platform_liberation_codes"),
        ("ix_platform_liberation_codes_redeemed_by", "platform_liberation_codes"),
        ("ix_collaborator_invites_created_by", "collaborator_invites"),
        ("ix_collaborator_payments_paid_by", "collaborator_payments"),
        ("ix_collaborator_payments_workspace", "collaborator_payments"),
        ("ix_collaborator_work_days_workspace", "collaborator_work_days"),
        ("ix_bot_partner_payouts_created_by", "bot_partner_payouts"),
        ("ix_bot_partners_invited_by", "bot_partners"),
        ("ix_forwarded_sales_target_user", "forwarded_sales"),
        ("ix_admin_audit_logs_actor", "admin_audit_logs"),
        ("ix_admin_audit_logs_target", "admin_audit_logs"),
        ("ix_audit_events_actor", "audit_events"),
        ("ix_support_tickets_resolved_by", "support_tickets"),
        ("ix_system_settings_updated_by", "system_settings"),
        ("ix_daily_views_goal_notifications_user", "daily_views_goal_notifications"),
        ("ix_daily_views_goal_notifications_workspace", "daily_views_goal_notifications"),
        ("ix_daily_views_goals_updated_by", "daily_views_goals"),
        ("ix_daily_views_goals_user", "daily_views_goals"),
        ("ix_milestone_notifications_user", "milestone_notifications"),
        ("ix_diagnostics_events_user", "diagnostics_events"),
        ("ix_extensions_created_by", "extensions"),
        ("ix_global_chat_messages_author", "global_chat_messages"),
        ("ix_users_invited_by", "users"),
        ("ix_workspaces_alerts_bot", "workspaces"),
    ]:
        op.drop_index(idx[0], table_name=idx[1], if_exists=True)
