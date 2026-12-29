from decimal import Decimal
from functools import lru_cache
import logging
from pathlib import Path
import secrets
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    environment: str = "development"
    public_base_url: str = "https://flashpost.onrender.com"
    allowed_hosts: str = "flashpost.onrender.com,localhost,127.0.0.1,testserver"
    instagram_webhook_verify_token: SecretStr | None = None
    database_url: SecretStr | None = None
    supabase_url: str | None = None
    supabase_service_role_key: SecretStr | None = None
    instagram_publishing_enabled: bool = False
    # Parallel Instagram publishers per scheduler tick. Each one holds a database connection
    # only for the brief claim/record steps and none during the ~40 s Meta video transcode, so
    # the fixed pool (10) and the Supabase pooler's 15-client cap bound the *connections*, not
    # this number. Raise it to lift publishing throughput (each worker ≈ 90 Reels/hour).
    publication_workers: Annotated[int, Field(ge=1, le=32)] = 16
    # Parallel workers for one-off scheduled posts and stories (same reasoning as above).
    # Video stories each take ~40 s for Meta to transcode; with 1 worker that's ~1/min.
    # Set via SCHEDULED_POST_WORKERS env var.
    scheduled_post_workers: Annotated[int, Field(ge=1, le=32)] = 20
    # Default per-bot outbound send rate (messages/second) for the Telegram sales bots, smoothing
    # bursts to avoid a mass-send ban. 0 = unlimited (off). The Super Admin can override it live in
    # the panel (system_settings key "bot_send_rate"); this is only the fallback/default.
    bot_send_rate: Annotated[float, Field(ge=0, le=30)] = 25.0
    # Instagram automations (comment keyword -> reply + DM). Until Meta App Review
    # approves the messaging/comment scopes, this stays off: rules are still saved and
    # webhooks still match them, but the engine only logs what it *would* send
    # ("simulated") instead of calling the Graph API. Flip to true once reviewed.
    instagram_automation_enabled: bool = False
    # Free trial days for a new operation owner before the paywall shows. Default 0:
    # a new owner must pick a plan (pay PIX) or redeem a liberation code to get in.
    # Set >0 to grant a trial window again.
    subscription_trial_days: int = 0
    # Platform-wide Instagram Business Login app (env IG_APP_ID / IG_APP_SECRET), shared by
    # every user unless the Super Admin blocks someone. Never stored in the database or sent to
    # the browser. When unset, connecting falls back to each workspace's own Meta app.
    ig_app_id: str | None = None
    ig_app_secret: SecretStr | None = None
    session_secret: SecretStr | None = None
    master_encryption_key: SecretStr | None = None
    # Web Push (optional): when unset, keys are generated once and stored
    # encrypted in system_settings. Subject must be a mailto: or https: URL.
    vapid_private_key: SecretStr | None = None
    smokepay_api_key: SecretStr | None = None
    smokepay_webhook_secret: SecretStr | None = None
    # Key with the "Saques" scope; falls back to SMOKEPAY_API_KEY when unset.
    smokepay_withdraw_api_key: SecretStr | None = None
    # SmokePay takes its withdrawal fee from the balance on top of the amount.
    smokepay_withdraw_fee: Decimal = Decimal("3.00")
    # Flash: fixed platform fee on every sale of operations that are not the Super Admin's.
    flashbot_transaction_fee: Decimal = Decimal("0.40")
    smokepay_base_url: str = "https://smokepay.com.br"
    # SnakePay (second PIX gateway): the platform owner's key and webhook secret.
    snakepay_api_key: SecretStr | None = None
    snakepay_webhook_secret: SecretStr | None = None
    # Cash Out (withdrawals) of the platform's own SnakePay account; signs each request.
    snakepay_cashout_secret: SecretStr | None = None
    snakepay_base_url: str = "https://snakepay.com.br/api/public/v1"
    # Athenas Pay: central account; each workspace is routed through its own subaccount.
    atenaspay_api_key: SecretStr | None = None
    atenaspay_webhook_secret: SecretStr | None = None
    atenaspay_base_url: str = "https://atenaspay.com.br"
    # Stripe (card / international checkout): the platform's secret key and the webhook signing
    # secret. The buyer pays on a hosted Stripe Checkout link; money lands in the platform account
    # and each seller's share is tracked in the order like any other gateway.
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_base_url: str = "https://api.stripe.com"
    # LibreTranslate (self-hosted on the VPS) for the funnels' auto-translation.
    # Defaults to the internal Docker service name used in production.
    # Set LIBRETRANSLATE_URL="" to disable. In dev without the service the connection
    # fails fast (DNS/refused) and translate() falls back to the original text.
    libretranslate_url: str = "http://libretranslate:5000"
    # NexusPag: central account; each workspace is routed through its own subaccount (shop_id).
    nexuspag_api_key: SecretStr | None = None
    nexuspag_webhook_secret: SecretStr | None = None
    nexuspag_base_url: str = "https://nexuspag.com"
    # Cloudflare R2 (zero-egress S3-compatible storage). When set, replaces Supabase Storage.
    r2_account_id: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: SecretStr | None = None
    r2_bucket_name: str = "flashpost-media"
    # Public r2.dev URL prefix for the bucket (enable in R2 dashboard → Public Development URL).
    # When set, create_signed_url returns a plain public URL with no expiry.
    # When unset, falls back to 24-hour presigned S3 URLs (still zero egress).
    r2_public_url: str | None = None
    # X (Twitter) Developer App credentials — OAuth 2.0 Authorization Code + PKCE.
    # Set via env vars X_CLIENT_ID, X_CLIENT_SECRET, X_CALLBACK_URL in flashpost.env on the VPS.
    x_client_id: str | None = None
    x_client_secret: SecretStr | None = None
    x_callback_url: str = "https://flashpost.tech/api/x/callback"
    # Whether the X publishing worker is active. Flip to True once credentials are configured.
    x_publishing_enabled: bool = False
    vapid_subject: str | None = None
    daily_views_goal_check_minutes: Annotated[int, Field(ge=5, le=240)] = 15
    session_max_age_seconds: Annotated[int, Field(ge=900, le=2592000)] = 2592000
    login_max_attempts: Annotated[int, Field(ge=3, le=20)] = 5
    login_window_seconds: Annotated[int, Field(ge=60, le=3600)] = 900
    registration_max_attempts: Annotated[int, Field(ge=3, le=20)] = 5
    registration_window_seconds: Annotated[int, Field(ge=60, le=86400)] = 3600
    nickname_check_max_attempts: Annotated[int, Field(ge=10, le=200)] = 60
    nickname_check_window_seconds: Annotated[int, Field(ge=60, le=3600)] = 900

    model_config = SettingsConfigDict(
        case_sensitive=False,
        env_file=Path(__file__).resolve().parents[3] / ".env",
        extra="ignore",
    )

    @field_validator(
        "database_url",
        "instagram_webhook_verify_token",
        "supabase_service_role_key",
        "session_secret",
        "master_encryption_key",
        "vapid_private_key",
        "snakepay_api_key",
        "snakepay_webhook_secret",
        "snakepay_cashout_secret",
        "atenaspay_api_key",
        "atenaspay_webhook_secret",
        "stripe_secret_key",
        "stripe_webhook_secret",
        "nexuspag_api_key",
        "nexuspag_webhook_secret",
        "r2_secret_access_key",
        mode="before",
    )
    @classmethod
    def empty_secrets_are_missing(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def trusted_hosts(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]

    @field_validator("supabase_url", mode="before")
    @classmethod
    def normalize_supabase_url(cls, value):
        if isinstance(value, str):
            value = value.strip().rstrip("/")
            if not value:
                return None
        return value

    @property
    def vapid_subject_value(self) -> str:
        subject = (self.vapid_subject or "").strip()
        if subject.startswith(("mailto:", "https://")):
            return subject
        return self.public_base_url.rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def session_signing_key(self) -> str:
        if self.session_secret is not None:
            return self.session_secret.get_secret_value()
        if self.is_production:
            raise RuntimeError("SESSION_SECRET must be configured in production.")
        return _development_session_secret

    def validate_runtime(self) -> None:
        if self.is_production and self.session_secret is None:
            raise RuntimeError("SESSION_SECRET must be configured in production.")
        if self.is_production and self.master_encryption_key is None:
            # Not fatal (existing deploys keep booting), but Instagram tokens,
            # Meta app secrets and e-mail credentials cannot be stored or read.
            logging.getLogger(__name__).error(
                "MASTER_ENCRYPTION_KEY is not configured; encrypted credentials are unavailable."
            )
        has_supabase = self.supabase_url and self.supabase_service_role_key
        has_r2 = self.r2_account_id and self.r2_access_key_id and self.r2_secret_access_key
        if self.instagram_publishing_enabled and not has_supabase and not has_r2:
            raise RuntimeError(
                "Either Supabase (SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY) or "
                "Cloudflare R2 (R2_ACCOUNT_ID + R2_ACCESS_KEY_ID + R2_SECRET_ACCESS_KEY) "
                "must be configured when INSTAGRAM_PUBLISHING_ENABLED is true."
            )

    def database_url_value(self) -> str:
        if self.database_url is None:
            raise RuntimeError("DATABASE_URL is required for database operations.")
        raw_url = self.database_url.get_secret_value().strip()
        parsed_url = make_url(raw_url)
        if parsed_url.get_backend_name() != "postgresql":
            return raw_url

        driver_name = parsed_url.drivername
        if driver_name in {"postgres", "postgresql"}:
            driver_name = "postgresql+asyncpg"
        query = {
            key: value
            for key, value in parsed_url.query.items()
            if key.casefold() not in {"ssl", "sslmode"}
        }
        return parsed_url.set(drivername=driver_name, query=query).render_as_string(
            hide_password=False
        )


_development_session_secret = secrets.token_urlsafe(48)

@lru_cache
def get_settings() -> Settings:
    return Settings()
