from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class InstagramAccountResponse(BaseModel):
    id: UUID
    profile_folder_id: UUID | None
    has_highlights: bool
    username: str
    profile_picture_url: str | None
    follower_count: int | None
    media_count: int | None
    token_expires_at: datetime
    connected_at: datetime
    error_at: datetime | None
    status: str
    status_reason: str | None
    insights_synced_at: datetime | None = None
    insights_sync_error: str | None = None
    connected_by_name: str | None = None


class InstagramAccountsResponse(BaseModel):
    can_manage: bool
    can_connect: bool
    accounts: list[InstagramAccountResponse]


class InstagramMetaAppCreateRequest(BaseModel):
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    app_id: Annotated[str, Field(min_length=1, max_length=64, pattern=r"^\d+$")]
    app_secret: Annotated[str, Field(min_length=1, max_length=512)]
    # "instagram_business_login" = Instagram API with Instagram Login (Instagram App ID).
    # "instagram_unified_login" = Instagram API with Unified Login (Meta App ID + config_id).
    credential_kind: Literal[
        "instagram_business_login", "instagram_unified_login"
    ] = "instagram_business_login"
    config_id: Annotated[str | None, Field(max_length=64)] = None

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Enter a name for this Instagram Login app.")
        return normalized

    @field_validator("app_id", mode="before")
    @classmethod
    def strip_app_id(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("app_secret")
    @classmethod
    def strip_app_secret(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Enter the Instagram App Secret.")
        return normalized

    @field_validator("config_id", mode="before")
    @classmethod
    def strip_config_id(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def require_config_for_unified(self) -> "InstagramMetaAppCreateRequest":
        if self.credential_kind == "instagram_unified_login":
            if not self.config_id or not self.config_id.isdigit():
                raise ValueError(
                    "Informe o ID da configuração (config_id) do Login Unificado."
                )
        else:
            # config_id only applies to Unified Login.
            self.config_id = None
        return self


class InstagramMetaAppUpdateRequest(BaseModel):
    display_name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    app_secret: Annotated[str | None, Field(min_length=1, max_length=512)] = None
    config_id: Annotated[str | None, Field(max_length=64)] = None

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Enter a name for this Instagram Login app.")
        return normalized

    @field_validator("app_secret")
    @classmethod
    def strip_app_secret(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Enter the Instagram App Secret.")
        return normalized

    @field_validator("config_id", mode="before")
    @classmethod
    def strip_config_id(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def require_update_value(self) -> "InstagramMetaAppUpdateRequest":
        if (
            self.display_name is None
            and self.app_secret is None
            and self.config_id is None
        ):
            raise ValueError(
                "Provide a name, a new Instagram App Secret or a config_id."
            )
        if self.config_id is not None and not self.config_id.isdigit():
            raise ValueError("O config_id deve conter apenas números.")
        return self


class InstagramMetaAppResponse(BaseModel):
    id: UUID
    display_name: str
    meta_app_name: str
    app_id: str
    credential_kind: Literal[
        "legacy", "instagram_business_login", "instagram_unified_login"
    ]
    config_id: str | None = None
    category: str | None
    app_link: str | None
    is_selected: bool
    app_secret_configured: bool
    # Accounts currently connected through this app (status "connected").
    connected_accounts: int = 0


class InstagramPlatformApp(BaseModel):
    # The platform app is configured (IG_APP_ID / IG_APP_SECRET on the server).
    available: bool
    # The Super Admin took the platform app away from this user.
    blocked: bool = False
    # Only shown to the Super Admin; regular users never see the app's details.
    app_id: str | None = None


class InstagramMetaAppsResponse(BaseModel):
    can_manage: bool
    # Exact URI to register under "OAuth redirect URIs" in the Meta app.
    callback_url: str
    selected_app_id: UUID | None
    apps: list[InstagramMetaAppResponse]
    platform: InstagramPlatformApp = InstagramPlatformApp(available=False)
    # True when DevilPost integration is configured and enabled.
    devil_available: bool = False


class InstagramMetaAppActionResponse(BaseModel):
    selected_app_id: UUID | None
    app: InstagramMetaAppResponse | None


class InstagramConnectResponse(BaseModel):
    authorization_url: str


class InstagramDisconnectResponse(BaseModel):
    meta_revoked: bool


class InstagramBulkRemoveResponse(BaseModel):
    removed: int
    meta_revoked: int


class InstagramVerifyAccountsResponse(BaseModel):
    checked: int
    still_active: int
    deactivated: int
    deactivated_usernames: list[str]


class InstagramAccountHighlightsRequest(BaseModel):
    has_highlights: bool


class InstagramFeedMediaResponse(BaseModel):
    id: str
    media_type: str
    media_url: str | None
    thumbnail_url: str | None
    permalink: str | None
    timestamp: datetime | None
    caption: str | None
    like_count: int | None
    comments_count: int | None


class InstagramAccountFeedResponse(BaseModel):
    account_id: UUID
    username: str
    followers_count: int | None
    media_count: int | None
    follows_count: int | None
    profile_metrics_error: str | None
    media: list[InstagramFeedMediaResponse]
