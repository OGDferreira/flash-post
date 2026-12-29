from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class InstagramAccountAnalytics(BaseModel):
    account_id: UUID
    username: str
    profile_picture_url: str | None
    follower_count: int | None
    follows_count: int | None
    media_count: int | None
    insights: dict[str, int | None]
    insights_metric_errors: dict[str, str]
    published_posts: int
    queued_posts: int
    failed_posts: int
    status: str
    insights_error: str | None
    profile_metrics_error: str | None
    leads: int
    pix_generated: int
    pix_paid: int
    pix_paid_amount: Decimal
    # Lifetime views of the videos published in the period (cumulative).
    views_count: int | None = None
    # Views that happened during the period (account-level Insights).
    period_views_count: int | None = None


class DailyPublicationMetric(BaseModel):
    day: date
    published_posts: int


class DailyRevenueMetric(BaseModel):
    day: date
    amount: Decimal


class DailyAccountConnectionMetric(BaseModel):
    day: date
    connected_accounts: int


class AccountConnectionRank(BaseModel):
    user_id: UUID
    full_name: str
    role: str
    connected_accounts: int
    avatar_url: str | None = None


class ConnectedAccountItem(BaseModel):
    username: str
    at: datetime | None = None


class DisconnectedAccountToday(BaseModel):
    username: str
    # expired | restricted | suspended | manual
    kind: str
    reason: str | None = None
    at: datetime | None = None
    connected_at: datetime | None = None


class InstagramAnalyticsSummary(BaseModel):
    period: str
    followers_count: int | None
    media_count: int | None
    # None means "not checked or unavailable" — never a silent zero.
    views_count: int | None
    period_views_count: int | None = None
    views_partial: bool = False
    insights_checked: bool
    missing_permissions: list[str]
    insights_unavailable: bool
    profile_metrics_unavailable: bool
    active_accounts: int
    errored_accounts: int
    disconnected_accounts: int
    expired_accounts: int
    active_collaborators: int
    published_posts: int
    queued_posts: int
    failed_posts: int
    owner_connections_today: int
    team_connections_today: int
    leads: int
    pix_generated: int
    pix_paid: int
    pix_paid_amount: Decimal
    # Approved payments whose amount SharkBot did not send (excluded from the
    # revenue sum, which is therefore incomplete when > 0).
    pix_paid_without_amount: int = 0
    # Paid sales of the period, Flash bot + SharkBot (count and gross amount).
    period_sales: int = 0
    period_revenue: Decimal = Decimal("0.00")
    accounts: list[InstagramAccountAnalytics]
    daily_publications: list[DailyPublicationMetric]
    daily_revenue: list[DailyRevenueMetric]
    daily_account_connections: list[DailyAccountConnectionMetric]
    account_connection_ranking: list[AccountConnectionRank]
    account_connection_ranking_today: list[AccountConnectionRank] = []
    account_connection_ranking_month: list[AccountConnectionRank] = []
    connected_today: int = 0
    disconnected_today: int = 0
    disconnected_today_accounts: list[DisconnectedAccountToday] = []
    connected_period: int = 0
    disconnected_period: int = 0
    connected_period_accounts: list[ConnectedAccountItem] = []
    disconnected_period_accounts: list[DisconnectedAccountToday] = []
