"""SQLAlchemy models and shared metadata."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


from app.models.system_setting import SystemSetting
from app.models.diagnostics_event import DiagnosticsEvent
from app.models.smokepay import SmokepayOperation
from app.models.collaborator_invite import CollaboratorInvite
from app.models.collaborator_payment import CollaboratorPayment
from app.models.collaborator_work_day import CollaboratorWorkDay
from app.models.email_account import EmailAccount
from app.models.financial_expense import FinancialExpense
from app.models.financial_withdrawal import FinancialWithdrawal
from app.models.instagram_account import InstagramAccount
from app.models.instagram_app_credential import InstagramAppCredential
from app.models.instagram_connection_link import InstagramConnectionLink
from app.models.instagram_automation import (
    InstagramAutomationEvent,
    InstagramCommentAutomation,
)
from app.models.instagram_profile_folder import InstagramProfileFolder
from app.models.instagram_scheduled_post import (
    InstagramScheduledPost,
    InstagramScheduledPostTarget,
)
from app.models.instagram_loop import (
    InstagramLoop,
    InstagramLoopAccount,
    InstagramLoopAccountState,
    InstagramLoopMedia,
    InstagramMedia,
    InstagramPublicationJob,
    SharkEvent,
)
from app.models.user import User
from app.models.admin_audit_log import AdminAuditLog
from app.models.affiliation import Affiliation
from app.models.app_notification import AppNotification
from app.models.shark_account import SharkAccount
from app.models.extension import Extension
from app.models.ig_extension import IgExtensionConfig
from app.models.support import SupportTicket
from app.models.global_chat import GlobalChatMessage
from app.models.daily_views import InstagramAccountDailyViews
from app.models.sharkbot import SharkLead, SharkTransaction
from app.models.media_insight import InstagramMediaInsight
from app.models.push import (
    DailyViewsGoal,
    DailyViewsGoalNotification,
    AccountFollowerMilestone,
    MilestoneNotification,
    PushSubscription,
)
from app.models.workspace import Workspace, WorkspaceMember
from app.models.fee_change_log import FeeChangeLog
from app.models.bot_partner import BotPartner, BotPartnerSale, BotPartnerPayout
from app.models.forwarded_sale import ForwardedSale
from app.models.x_account import XAccount, XProfileFolder
from app.models.x_loop import (
    XLoop,
    XLoopAccount,
    XLoopAccountState,
    XLoopMedia,
    XMedia,
    XPublicationJob,
)
from app.models.x_scheduled_post import (
    XScheduledPost,
    XScheduledPostTarget,
    XApiUsage,
)
from app.models.platform_subscription import (
    PlatformLiberationCode,
    PlatformPlan,
    PlatformRetentionCoupon,
    PlatformSubscription,
    PlatformSubscriptionCharge,
)
from app.models.telegram_bot import (
    AuditEvent,
    TgAbTest,
    TgBot,
    TgCampaign,
    TgCampaignRun,
    TgFlow,
    TgFlowFolder,
    TgFlowFolderItem,
    TgFlowImportCode,
    TgFlowShare,
    TgGatewaySetting,
    TgGroup,
    TgJob,
    TgLead,
    TgMedia,
    TgMessage,
    TgOrder,
    TgSubscription,
    TgUpdateSeen,
)

__all__ = [
    "AuditEvent",
    "TgFlowFolder",
    "TgFlowFolderItem",
    "TgFlowImportCode",
    "TgFlowShare",
    "TgGatewaySetting",
    "AdminAuditLog",
    "AppNotification",
    "TgAbTest",
    "TgBot",
    "TgCampaign",
    "TgCampaignRun",
    "TgFlow",
    "TgGroup",
    "TgJob",
    "TgLead",
    "TgMedia",
    "TgMessage",
    "TgOrder",
    "TgSubscription",
    "TgUpdateSeen",
    "Affiliation",
    "Base",
    "Extension",
    "IgExtensionConfig",
    "FeeChangeLog",
    "BotPartner",
    "BotPartnerSale",
    "BotPartnerPayout",
    "PlatformPlan",
    "PlatformSubscription",
    "PlatformSubscriptionCharge",
    "PlatformLiberationCode",
    "PlatformRetentionCoupon",
    "InstagramAccountDailyViews",
    "SharkAccount",
    "SupportTicket",
    "CollaboratorInvite",
    "CollaboratorPayment",
    "CollaboratorWorkDay",
    "DailyViewsGoal",
    "DailyViewsGoalNotification",
    "DiagnosticsEvent",
    "EmailAccount",
    "FinancialExpense",
    "FinancialWithdrawal",
    "ForwardedSale",
    "GlobalChatMessage",
    "InstagramAccount",
    "InstagramAppCredential",
    "InstagramConnectionLink",
    "InstagramAutomationEvent",
    "InstagramCommentAutomation",
    "InstagramLoop",
    "InstagramLoopAccount",
    "InstagramLoopAccountState",
    "InstagramLoopMedia",
    "InstagramMediaInsight",
    "InstagramMedia",
    "InstagramProfileFolder",
    "InstagramScheduledPost",
    "InstagramScheduledPostTarget",
    "InstagramPublicationJob",
    "PushSubscription",
    "MilestoneNotification",
    "AccountFollowerMilestone",
    "SharkEvent",
    "SharkLead",
    "SharkTransaction",
    "SmokepayOperation",
    "SystemSetting",
    "User",
    "Workspace",
    "WorkspaceMember",
    "XAccount",
    "XProfileFolder",
    "XLoop",
    "XLoopAccount",
    "XLoopAccountState",
    "XLoopMedia",
    "XMedia",
    "XPublicationJob",
    "XScheduledPost",
    "XScheduledPostTarget",
    "XApiUsage",
]
