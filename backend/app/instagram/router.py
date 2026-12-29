import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select, update

from app.instagram.folder_automation import automate_account
from app.auth.dependencies import (
    DbSession,
    OwnerAccess,
    OwnerOrCollaboratorAccess,
    WorkspaceMemberAccess,
    require_csrf,
)
from app.core.config import get_settings
from app.core.crypto import decrypt_value, encrypt_value
from app.core.security import WorkspaceRole
from app.instagram.oauth import (
    LOGIN_KIND_INSTAGRAM,
    LOGIN_KIND_UNIFIED,
    UNIFIED_CREDENTIAL_KIND,
    InstagramOAuthError,
    build_authorization_url,
    build_unified_authorization_url,
    exchange_instagram_authorization_code,
    exchange_unified_authorization_code,
    fetch_instagram_profile_metrics,
    graph_base_for,
    instagram_api_error_detail,
    revoke_instagram_permissions,
)
from app.diagnostics.service import resolve_account_diagnostics
from app.instagram.account_state import isolate_inactive_account
from app.partners.permissions import require_partner_feature
from app.models import (
    InstagramAccount,
    InstagramAppCredential,
    User,
    Workspace,
    WorkspaceMember,
)
from app.schemas.instagram import (
    InstagramAccountResponse,
    InstagramAccountsResponse,
    InstagramMetaAppActionResponse,
    InstagramMetaAppCreateRequest,
    InstagramMetaAppResponse,
    InstagramMetaAppsResponse,
    InstagramPlatformApp,
    InstagramMetaAppUpdateRequest,
    InstagramBulkRemoveResponse,
    InstagramConnectResponse,
    InstagramDisconnectResponse,
    InstagramAccountFeedResponse,
    InstagramAccountHighlightsRequest,
    InstagramFeedMediaResponse,
    InstagramVerifyAccountsResponse,
)

router = APIRouter(prefix="/api/instagram", tags=["Instagram accounts"])
logger = logging.getLogger(__name__)
_OAUTH_SESSION_KEY = "instagram_oauth"
_OAUTH_STATE_MAX_AGE_SECONDS = 600


def _sign_state(pending: dict) -> str:
    """The OAuth ``state`` carries the pending connection itself, signed with the server key.
    The callback then needs no session cookie: on a phone the Instagram login often returns
    through another browser (the Instagram app hands back to Safari), and several connections
    started in a row no longer overwrite each other."""
    body = base64.urlsafe_b64encode(json.dumps(pending, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(get_settings().session_signing_key.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{signature}"


def _read_state(state: str | None) -> dict | None:
    if not state or "." not in state:
        return None
    body, signature = state.rsplit(".", 1)
    expected = hmac.new(get_settings().session_signing_key.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(expected, signature):
        return None
    try:
        pending = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (ValueError, TypeError):
        return None
    if not isinstance(pending, dict) or not isinstance(pending.get("created_at"), int):
        return None
    if int(time.time()) - pending["created_at"] > _OAUTH_STATE_MAX_AGE_SECONDS:
        return None
    return pending


# Instagram sometimes calls the callback twice for one login. The first call connects the
# account; a repeat of the same code (already used at Meta) gets the first call's result
# instead of an error page.
_CALLBACKS_IN_FLIGHT: dict[str, tuple[float, "asyncio.Future[str]"]] = {}


def _platform_app() -> tuple[str, str] | None:
    """The platform Instagram app (IG_APP_ID, IG_APP_SECRET) when both are configured."""
    settings = get_settings()
    app_id = (settings.ig_app_id or "").strip()
    secret = settings.ig_app_secret.get_secret_value().strip() if settings.ig_app_secret else ""
    return (app_id, secret) if app_id and secret else None


async def _ensure_own_apps_allowed(access, db) -> None:
    """Every workspace OWNER manages their own Meta apps. The platform app stays available
    as a one-tap option for the Super Admin, but no longer takes the page away from anyone."""
    return


def _redirect_uri() -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/instagram/callback"


def _result_params(outcome: str, account: str | None, account_id: uuid.UUID | None = None) -> str:
    params = {"instagram": outcome}
    if account:  # the @ of the account just connected, to show it in the success message
        params["account"] = account
    if account_id:  # opens the "connected" pop-up (photo, @, date and who connected it)
        params["connected_account"] = str(account_id)
    return urlencode(params)


def _accounts_page(outcome: str, account: str | None = None, account_id: uuid.UUID | None = None) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/feature/accounts?{_result_params(outcome, account, account_id)}"


def _connection_result_page(
    return_to: str, outcome: str, account: str | None = None, account_id: uuid.UUID | None = None,
) -> str:
    if return_to == "/dashboard":
        return f"{get_settings().public_base_url.rstrip('/')}/dashboard?{_result_params(outcome, account, account_id)}"
    if return_to == "/connect/success":
        return f"{get_settings().public_base_url.rstrip('/')}/connect/success?{_result_params(outcome, account, account_id)}"
    return _accounts_page(outcome, account, account_id)


def _utc_datetime(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


@router.get("/accounts", response_model=InstagramAccountsResponse)
async def list_accounts(
    access: WorkspaceMemberAccess,
    db: DbSession,
) -> InstagramAccountsResponse:
    accounts = (
        await db.scalars(
            select(InstagramAccount)
            .where(InstagramAccount.workspace_id == access.workspace.id)
            .order_by(InstagramAccount.connected_at, InstagramAccount.id)
        )
    ).all()
    connector_ids = {a.connected_by_user_id for a in accounts if a.connected_by_user_id}
    connector_names: dict[uuid.UUID, str] = {}
    if connector_ids:
        for user_id, nickname, full_name in (
            await db.execute(select(User.id, User.nickname, User.full_name).where(User.id.in_(connector_ids)))
        ).all():
            connector_names[user_id] = nickname or full_name
    return InstagramAccountsResponse(
        can_manage=access.membership.role in {WorkspaceRole.OWNER.value, WorkspaceRole.COLLABORATOR.value},
        can_connect=access.membership.role
        in {WorkspaceRole.OWNER.value, WorkspaceRole.COLLABORATOR.value},
        accounts=[
            InstagramAccountResponse(
                id=account.id,
                profile_folder_id=account.profile_folder_id,
                has_highlights=account.has_highlights,
                username=account.username,
                profile_picture_url=account.profile_picture_url,
                follower_count=account.follower_count,
                media_count=account.media_count,
                token_expires_at=_utc_datetime(account.token_expires_at),
                connected_at=_utc_datetime(account.connected_at),
                error_at=_utc_datetime(account.error_at) if account.error_at else None,
                status=account.status,
                status_reason=account.status_reason,
                insights_synced_at=(
                    _utc_datetime(account.insights_synced_at) if account.insights_synced_at else None
                ),
                insights_sync_error=account.insights_sync_error,
                connected_by_name=connector_names.get(account.connected_by_user_id)
                if account.connected_by_user_id
                else None,
            )
            for account in accounts
        ],
    )


@router.patch(
    "/accounts/{account_id}/highlights",
    response_model=InstagramAccountResponse,
    dependencies=[Depends(require_csrf)],
)
async def update_account_highlights(
    account_id: uuid.UUID,
    payload: InstagramAccountHighlightsRequest,
    access: WorkspaceMemberAccess,
    db: DbSession,
) -> InstagramAccountResponse:
    """One tap on the Contas page: highlights made (or not) on this profile. The owner marks
    any account; a collaborator the accounts they connected."""
    account = await db.scalar(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.workspace_id == access.workspace.id,
        )
    )
    if account is None or (
        access.membership.role != WorkspaceRole.OWNER.value
        and account.connected_by_user_id != access.membership.user_id
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")
    account.has_highlights = payload.has_highlights
    await db.commit()
    await db.refresh(account)
    return InstagramAccountResponse(
        id=account.id,
        profile_folder_id=account.profile_folder_id,
        has_highlights=account.has_highlights,
        username=account.username,
        profile_picture_url=account.profile_picture_url,
        follower_count=account.follower_count,
        media_count=account.media_count,
        token_expires_at=_utc_datetime(account.token_expires_at),
        connected_at=_utc_datetime(account.connected_at),
        error_at=_utc_datetime(account.error_at) if account.error_at else None,
        status=account.status,
        status_reason=account.status_reason,
    )


@router.get(
    "/accounts/{account_id}/feed",
    response_model=InstagramAccountFeedResponse,
)
async def get_account_feed(
    account_id: uuid.UUID,
    access: OwnerAccess,
    db: DbSession,
) -> InstagramAccountFeedResponse:
    account = await db.scalar(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.workspace_id == access.workspace.id,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")
    if account.encrypted_access_token is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta conta não possui uma autorização ativa. Reconecte-a no Hub de Contas.",
        )
    try:
        access_token = decrypt_value(account.encrypted_access_token)
    except (RuntimeError, ValueError) as exc:
        logger.error("Instagram token could not be decrypted for feed (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Não foi possível ler a autorização salva desta conta com segurança.",
        ) from None

    profile_metrics_error = None
    follows_count = None
    try:
        followers_count, follows_count, media_count = (
            await fetch_instagram_profile_metrics(
                access_token,
                node=(
                    account.instagram_user_id
                    if account.login_kind == LOGIN_KIND_UNIFIED
                    else "me"
                ),
                graph_base=graph_base_for(account.login_kind),
            )
        )
        if followers_count is not None:
            account.follower_count = followers_count
        if media_count is not None:
            account.media_count = media_count
        await db.commit()
    except (
        httpx.HTTPError,
        InstagramOAuthError,
        RuntimeError,
        ValueError,
    ) as exc:
        profile_metrics_error = instagram_api_error_detail(exc)
        logger.warning(
            "Instagram profile metrics unavailable for account %s: %s",
            account.id,
            profile_metrics_error,
        )

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            response = await client.get(
                f"https://graph.instagram.com/v25.0/{account.instagram_user_id}/media",
                params={
                    "fields": (
                        "id,media_type,media_url,thumbnail_url,permalink,timestamp,"
                        "caption,like_count,comments_count"
                    ),
                    "limit": "25",
                    "access_token": access_token,
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Instagram feed request was rejected for account %s (HTTP %s).",
            account.id,
            exc.response.status_code,
        )
        if exc.response.status_code in {401, 403}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="O Instagram recusou a autorização desta conta. Reconecte-a no Hub de Contas.",
            ) from None
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="O Instagram não conseguiu carregar as mídias recentes. Tente novamente.",
        ) from None
    except httpx.HTTPError as exc:
        logger.warning(
            "Instagram feed request failed for account %s (%s).",
            account.id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Não foi possível conectar ao Instagram para carregar as mídias recentes.",
        ) from None
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="O Instagram retornou uma resposta inválida para as mídias recentes.",
        ) from None

    raw_media = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw_media, list):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="O Instagram retornou uma lista de mídias inválida.",
        )
    media = []
    for item in raw_media:
        if not isinstance(item, dict):
            continue
        media_id = item.get("id")
        if not isinstance(media_id, (str, int)) or not str(media_id):
            continue
        values: dict[str, object] = {}
        for field in ("media_url", "thumbnail_url", "permalink"):
            value = item.get(field)
            values[field] = (
                value
                if isinstance(value, str) and value.startswith("https://")
                else None
            )
        timestamp = item.get("timestamp")
        try:
            parsed_timestamp = datetime.fromisoformat(
                timestamp.replace("Z", "+00:00")
            ) if isinstance(timestamp, str) else None
        except ValueError:
            parsed_timestamp = None
        media.append(
            InstagramFeedMediaResponse(
                id=str(media_id),
                media_type=item.get("media_type")
                if isinstance(item.get("media_type"), str)
                else "UNKNOWN",
                media_url=values["media_url"],
                thumbnail_url=values["thumbnail_url"],
                permalink=values["permalink"],
                timestamp=parsed_timestamp,
                caption=item.get("caption") if isinstance(item.get("caption"), str) else None,
                like_count=item.get("like_count")
                if isinstance(item.get("like_count"), int)
                and not isinstance(item.get("like_count"), bool)
                else None,
                comments_count=item.get("comments_count")
                if isinstance(item.get("comments_count"), int)
                and not isinstance(item.get("comments_count"), bool)
                else None,
            )
        )
    return InstagramAccountFeedResponse(
        account_id=account.id,
        username=account.username,
        followers_count=account.follower_count,
        media_count=account.media_count,
        follows_count=follows_count,
        profile_metrics_error=profile_metrics_error,
        media=media,
    )


def _meta_app_response(
    app: InstagramAppCredential,
    connected_accounts: int = 0,
) -> InstagramMetaAppResponse:
    return InstagramMetaAppResponse(
        connected_accounts=connected_accounts,
        id=app.id,
        display_name=app.display_name,
        meta_app_name=app.meta_app_name,
        app_id=app.app_id,
        credential_kind=app.credential_kind,
        config_id=app.config_id,
        category=app.category,
        app_link=app.app_link,
        is_selected=app.is_selected,
        app_secret_configured=True,
    )


async def _workspace_meta_app(
    workspace_id: uuid.UUID,
    app_id: uuid.UUID,
    db: DbSession,
) -> InstagramAppCredential | None:
    return await db.scalar(
        select(InstagramAppCredential).where(
            InstagramAppCredential.id == app_id,
            InstagramAppCredential.workspace_id == workspace_id,
        )
    )


@router.get("/apps", response_model=InstagramMetaAppsResponse, dependencies=[require_partner_feature("post", "meta_apps")])
async def list_meta_apps(
    access: WorkspaceMemberAccess,
    db: DbSession,
) -> InstagramMetaAppsResponse:
    apps = (
        await db.scalars(
            select(InstagramAppCredential)
            .where(InstagramAppCredential.workspace_id == access.workspace.id)
            .order_by(InstagramAppCredential.display_name, InstagramAppCredential.id)
        )
    ).all()
    selected = next((app.id for app in apps if app.is_selected), None)
    # One grouped query; apps without accounts stay listed with 0 (they are
    # never removed automatically).
    connected_counts = dict(
        (
            await db.execute(
                select(InstagramAccount.app_credential_id, func.count(InstagramAccount.id))
                .where(
                    InstagramAccount.workspace_id == access.workspace.id,
                    InstagramAccount.status == "connected",
                    InstagramAccount.app_credential_id.is_not(None),
                )
                .group_by(InstagramAccount.app_credential_id)
            )
        ).all()
    )
    platform = _platform_app()
    user = await db.get(User, access.membership.user_id)
    is_super_admin = user is not None and user.platform_role == "SUPER_ADMIN"
    # The platform (FlashPost) app is offered to every owner as one option next to their own
    # Meta apps, so they can connect with the tool's app or pick their own. The Super Admin can
    # still block it per user; only the Super Admin sees the raw platform app id.
    platform_blocked = user is not None and user.platform_app_blocked and not is_super_admin
    from app.admin.devilpost import get_devilpost_credentials
    devil_creds = await get_devilpost_credentials(db)
    return InstagramMetaAppsResponse(
        can_manage=access.membership.role in {WorkspaceRole.OWNER.value, WorkspaceRole.COLLABORATOR.value},
        callback_url=_redirect_uri(),
        selected_app_id=selected,
        apps=[
            _meta_app_response(app, connected_counts.get(app.id, 0)) for app in apps
        ],
        platform=InstagramPlatformApp(
            available=platform is not None,
            blocked=platform_blocked,
            app_id=platform[0] if platform is not None and is_super_admin else None,
        ),
        devil_available=devil_creds is not None,
    )


@router.post(
    "/apps",
    response_model=InstagramMetaAppActionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf), require_partner_feature("post", "meta_apps")],
)
async def create_meta_app(
    payload: InstagramMetaAppCreateRequest,
    access: OwnerOrCollaboratorAccess,
    db: DbSession,
) -> InstagramMetaAppActionResponse:
    await _ensure_own_apps_allowed(access, db)
    settings = get_settings()
    if settings.master_encryption_key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Secure credential storage is not configured for this environment.",
        )

    existing = await db.scalar(
        select(InstagramAppCredential.id).where(
            InstagramAppCredential.workspace_id == access.workspace.id,
            InstagramAppCredential.app_id == payload.app_id,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This Meta App ID is already registered in this workspace.",
        )

    existing_selected = await db.scalar(
        select(InstagramAppCredential.id).where(
            InstagramAppCredential.workspace_id == access.workspace.id,
            InstagramAppCredential.is_selected.is_(True),
        )
    )
    try:
        encrypted_secret = encrypt_value(payload.app_secret)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Secure credential storage is unavailable.",
        ) from None

    app = InstagramAppCredential(
        workspace_id=access.workspace.id,
        display_name=payload.display_name,
        meta_app_name=payload.display_name,
        app_id=payload.app_id,
        credential_kind=payload.credential_kind,
        config_id=payload.config_id,
        category=None,
        app_link=None,
        encrypted_app_secret=encrypted_secret,
        is_selected=existing_selected is None,
        revision=uuid.uuid4(),
    )
    db.add(app)
    await db.commit()
    await db.refresh(app)
    return InstagramMetaAppActionResponse(
        selected_app_id=app.id if app.is_selected else existing_selected,
        app=_meta_app_response(app),
    )


@router.put(
    "/apps/{app_id}/select",
    response_model=InstagramMetaAppActionResponse,
    dependencies=[Depends(require_csrf), require_partner_feature("post", "meta_apps")],
)
async def select_meta_app(
    app_id: uuid.UUID,
    access: OwnerOrCollaboratorAccess,
    db: DbSession,
) -> InstagramMetaAppActionResponse:
    await _ensure_own_apps_allowed(access, db)
    app = await _workspace_meta_app(access.workspace.id, app_id, db)
    if app is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meta app not found.")
    await db.execute(
        update(InstagramAppCredential)
        .where(InstagramAppCredential.workspace_id == access.workspace.id)
        .values(is_selected=False)
    )
    app.is_selected = True
    await db.commit()
    return InstagramMetaAppActionResponse(
        selected_app_id=app.id,
        app=_meta_app_response(app),
    )


@router.patch(
    "/apps/{app_id}",
    response_model=InstagramMetaAppResponse,
    dependencies=[Depends(require_csrf), require_partner_feature("post", "meta_apps")],
)
async def update_meta_app(
    app_id: uuid.UUID,
    payload: InstagramMetaAppUpdateRequest,
    access: OwnerOrCollaboratorAccess,
    db: DbSession,
) -> InstagramMetaAppResponse:
    app = await _workspace_meta_app(access.workspace.id, app_id, db)
    if app is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meta app not found.")

    if payload.display_name is not None:
        app.display_name = payload.display_name
    if payload.config_id is not None:
        app.config_id = payload.config_id
        app.revision = uuid.uuid4()
    if payload.app_secret is not None:
        if get_settings().master_encryption_key is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Secure credential storage is not configured for this environment.",
            )
        try:
            app.encrypted_app_secret = encrypt_value(payload.app_secret)
        except RuntimeError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Secure credential storage is unavailable.",
            ) from None
        app.revision = uuid.uuid4()

    await db.commit()
    await db.refresh(app)
    return _meta_app_response(app)


@router.delete(
    "/apps/{app_id}",
    response_model=InstagramMetaAppsResponse,
    dependencies=[Depends(require_csrf), require_partner_feature("post", "meta_apps")],
)
async def delete_meta_app(
    app_id: uuid.UUID,
    access: OwnerOrCollaboratorAccess,
    db: DbSession,
) -> InstagramMetaAppsResponse:
    app = await _workspace_meta_app(access.workspace.id, app_id, db)
    if app is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meta app not found.")

    linked_account = await db.scalar(
        select(InstagramAccount.id)
        .where(InstagramAccount.app_credential_id == app.id)
        .limit(1)
    )
    if linked_account is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Disconnect the Instagram accounts connected with this app before removing it.",
        )

    was_selected = app.is_selected
    await db.delete(app)
    if was_selected:
        replacement = await db.scalar(
            select(InstagramAppCredential)
            .where(
                InstagramAppCredential.workspace_id == access.workspace.id,
                InstagramAppCredential.id != app_id,
            )
            .order_by(InstagramAppCredential.display_name, InstagramAppCredential.id)
            .limit(1)
        )
        if replacement is not None:
            replacement.is_selected = True
    await db.commit()
    return await list_meta_apps(access, db)


@router.post(
    "/connect",
    response_model=InstagramConnectResponse,
    dependencies=[Depends(require_csrf)],
)
async def connect_account(
    request: Request,
    access: WorkspaceMemberAccess,
    db: DbSession,
    app_id: uuid.UUID | None = Query(default=None),
    use_platform: bool = Query(default=False),
    use_devil: bool = Query(default=False),
    return_to: Literal["/dashboard", "/feature/accounts"] = "/feature/accounts",
) -> InstagramConnectResponse:
    settings = get_settings()

    if use_devil:
        from app.admin.devilpost import get_devilpost_credentials
        from app.instagram.devil_client import DevilPostError, initiate_connect
        creds = await get_devilpost_credentials(db)
        if creds is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="A integração com a DevilPost não está configurada ou habilitada.",
            )
        api_url, api_key, _webhook_secret = creds
        state = _sign_state({
            "nonce": secrets.token_urlsafe(8),
            "user_id": request.session["user_id"],
            "workspace_id": str(access.workspace.id),
            "devil": True,
            "created_at": int(time.time()),
            "return_to": return_to,
        })
        base = settings.public_base_url.rstrip("/")
        notify_url = f"{base}/api/instagram/devil-notify"
        redirect_url = f"{base}/feature/accounts"
        try:
            result = await initiate_connect(
                api_url=api_url,
                api_key=api_key,
                workspace_id=str(access.workspace.id),
                user_id=request.session["user_id"],
                state=state,
                notify_url=notify_url,
                redirect_url=redirect_url,
            )
        except DevilPostError as exc:
            logger.error("DevilPost initiate failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Não foi possível iniciar a conexão via DevilPost.",
            ) from None
        return InstagramConnectResponse(authorization_url=result.redirect_url)

    platform = _platform_app()
    # The platform (FlashPost) app is one explicit choice in the picker, offered to every owner
    # next to their own apps; the Super Admin can block it per user. Picked with use_platform.
    user_for_platform = await db.get(User, access.membership.user_id) if use_platform and platform is not None else None
    platform_blocked = (
        user_for_platform is not None
        and user_for_platform.platform_app_blocked
        and user_for_platform.platform_role != "SUPER_ADMIN"
    )
    if use_platform and platform is not None and not platform_blocked:
        if settings.master_encryption_key is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Secure credential storage must be enabled to connect accounts.",
            )
        state = _sign_state({
            "nonce": secrets.token_urlsafe(8),
            "user_id": request.session["user_id"],
            "workspace_id": str(access.workspace.id),
            "platform": True,
            "created_at": int(time.time()),
            "return_to": return_to,
        })
        return InstagramConnectResponse(authorization_url=build_authorization_url(platform[0], _redirect_uri(), state))
    if use_platform:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="O app do FlashPost não está liberado para a sua conta.",
        )

    credential_query = select(InstagramAppCredential).where(
        InstagramAppCredential.workspace_id == access.workspace.id,
    )
    if app_id is not None:
        credential_query = credential_query.where(
            InstagramAppCredential.id == app_id
        )
    else:
        credential_query = credential_query.where(
            InstagramAppCredential.is_selected.is_(True)
        )
    credential = await db.scalar(credential_query)
    if credential is None and app_id is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Instagram Login app not found in this workspace.",
        )
    if credential is None or settings.master_encryption_key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The workspace Instagram App ID and App Secret must be configured, and "
                "secure credential storage must be enabled."
            ),
        )
    try:
        app_secret = decrypt_value(credential.encrypted_app_secret)
    except (RuntimeError, ValueError) as exc:
        logger.error("Instagram App Secret could not be decrypted (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The workspace Meta App Secret cannot be read securely.",
        ) from None

    state = _sign_state({
        "nonce": secrets.token_urlsafe(8),
        "user_id": request.session["user_id"],
        "workspace_id": str(access.workspace.id),
        "meta_app_id": str(credential.id),
        "credential_revision": str(credential.revision),
        "created_at": int(time.time()),
        "return_to": return_to,
    })
    if credential.credential_kind == UNIFIED_CREDENTIAL_KIND:
        if not credential.config_id:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "O app de Login Unificado está sem o ID da configuração (config_id). "
                    "Edite o app e informe o config_id."
                ),
            )
        authorization_url = build_unified_authorization_url(
            credential.app_id, _redirect_uri(), state, credential.config_id
        )
    else:
        authorization_url = build_authorization_url(
            credential.app_id, _redirect_uri(), state
        )
    return InstagramConnectResponse(authorization_url=authorization_url)


@router.post("/devil-notify", include_in_schema=False)
async def devil_notify(request: Request, db: DbSession) -> Response:
    """Server-to-server webhook from DevilPost after a successful Instagram OAuth.

    DevilPost signs the raw body with HMAC-SHA256(webhook_secret, body).
    We verify on raw bytes before parsing JSON (constant-time compare).
    """
    from app.admin.devilpost import get_devilpost_credentials
    from app.models import Workspace

    raw_body = await request.body()

    creds = await get_devilpost_credentials(db)
    if creds is None:
        logger.warning("DevilPost webhook received but integration is not enabled/configured.")
        return Response(status_code=204)

    _api_url, _api_key, webhook_secret = creds

    signature_header = request.headers.get("x-devil-signature", "")
    expected_prefix = "sha256="
    if not signature_header.startswith(expected_prefix):
        logger.warning("DevilPost webhook: missing or malformed X-Devil-Signature header.")
        return Response(status_code=204)

    received_hex = signature_header[len(expected_prefix):]
    expected_hex = hmac.new(
        webhook_secret.encode(), raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(received_hex, expected_hex):
        logger.warning("DevilPost webhook: HMAC signature mismatch — rejecting.")
        return Response(status_code=204)

    try:
        payload = json.loads(raw_body)
    except (ValueError, TypeError):
        logger.warning("DevilPost webhook: invalid JSON body.")
        return Response(status_code=204)

    # Validate the signed state so we know which workspace/user this belongs to.
    state_token = payload.get("state")
    pending = _read_state(state_token)
    if pending is None or not pending.get("devil"):
        logger.warning("DevilPost webhook: invalid or expired state.")
        return Response(status_code=204)

    try:
        workspace_id = uuid.UUID(str(pending.get("workspace_id")))
        user_id = uuid.UUID(str(pending.get("user_id")))
    except (ValueError, TypeError, AttributeError):
        logger.warning("DevilPost webhook: bad workspace/user in state.")
        return Response(status_code=204)

    devil_account_id = str(payload.get("account_id") or "").strip()
    username = str(payload.get("username") or "").strip().lstrip("@")
    instagram_user_id = str(payload.get("instagram_user_id") or "").strip()
    profile_picture_url = payload.get("profile_picture_url")
    follower_count = payload.get("follower_count")
    media_count = payload.get("media_count")

    if not devil_account_id or not username or not instagram_user_id:
        logger.warning("DevilPost webhook: missing required fields (account_id/username/instagram_user_id).")
        return Response(status_code=204)

    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        logger.warning("DevilPost webhook: workspace %s not found.", workspace_id)
        return Response(status_code=204)

    from datetime import timedelta

    # Upsert by devil_account_id: reconnecting the same Instagram account returns the same id.
    from sqlalchemy import select as sa_select
    existing = await db.scalar(
        sa_select(InstagramAccount).where(
            InstagramAccount.workspace_id == workspace_id,
            InstagramAccount.devil_account_id == devil_account_id,
        )
    )

    now = datetime.now(timezone.utc)
    far_future = now + timedelta(days=36500)  # DevilPost manages token lifecycle

    if existing is not None:
        existing.username = username
        existing.instagram_user_id = instagram_user_id
        if profile_picture_url:
            existing.profile_picture_url = str(profile_picture_url)[:2048]
        if follower_count is not None:
            try:
                existing.follower_count = int(follower_count)
            except (ValueError, TypeError):
                pass
        if media_count is not None:
            try:
                existing.media_count = int(media_count)
            except (ValueError, TypeError):
                pass
        existing.status = "connected"
        existing.status_reason = None
        existing.error_at = None
        existing.token_expires_at = far_future
        existing.connected_by_user_id = user_id
        await db.commit()
        logger.info("DevilPost webhook: updated existing account %s (@%s).", existing.id, username)
        return Response(status_code=204)

    account = InstagramAccount(
        workspace_id=workspace_id,
        connected_by_user_id=user_id,
        instagram_user_id=instagram_user_id,
        username=username,
        profile_picture_url=str(profile_picture_url)[:2048] if profile_picture_url else None,
        follower_count=int(follower_count) if follower_count is not None else None,
        media_count=int(media_count) if media_count is not None else None,
        login_kind="instagram_login",
        connection_kind="devilpost",
        devil_account_id=devil_account_id,
        encrypted_access_token=None,
        status="connected",
        token_expires_at=far_future,
        first_connected_at=now,
    )
    db.add(account)
    try:
        await db.commit()
    except Exception as exc:
        await db.rollback()
        logger.error("DevilPost webhook: failed to create account for @%s: %s", username, exc)
        return Response(status_code=204)

    await automate_account(db, account)
    logger.info("DevilPost webhook: created account %s (@%s) for workspace %s.", account.id, username, workspace_id)
    return Response(status_code=204)


@router.get("/callback", name="instagram_callback")
async def instagram_callback(
    request: Request,
    db: DbSession,
    code: str | None = Query(default=None, max_length=4096),
    state: str | None = Query(default=None, max_length=2048),
    error: str | None = Query(default=None, max_length=128),
) -> Response:
    if not code:
        return await _instagram_callback(request, db, code, state, error)
    # code + state: only the very same login (not a forged state reusing a code) is a repeat
    key = hashlib.sha256(f"{code}|{state}".encode()).hexdigest()
    now = time.monotonic()
    for stale in [k for k, (at, _) in _CALLBACKS_IN_FLIGHT.items() if now - at > _OAUTH_STATE_MAX_AGE_SECONDS]:
        _CALLBACKS_IN_FLIGHT.pop(stale, None)
    running = _CALLBACKS_IN_FLIGHT.get(key)
    if running is not None:
        try:
            location = await asyncio.wait_for(asyncio.shield(running[1]), timeout=60)
        except Exception:
            return RedirectResponse(_accounts_page("error"), status_code=303)
        return RedirectResponse(location, status_code=303)
    future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
    _CALLBACKS_IN_FLIGHT[key] = (now, future)
    try:
        response = await _instagram_callback(request, db, code, state, error)
    except BaseException as exc:
        future.set_exception(exc)
        future.exception()  # mark retrieved: a repeat may never come
        raise
    future.set_result(response.headers.get("location") or _accounts_page("error"))
    return response


async def _instagram_callback(
    request: Request, db, code: str | None, state: str | None, error: str | None,
) -> Response:
    pending = _read_state(state)
    session_user = request.session.get("user_id")
    if pending is None or (session_user is not None and session_user != pending.get("user_id")):
        logger.warning("Instagram OAuth callback with an invalid or expired state.")
        return RedirectResponse(_accounts_page("error"), status_code=303)
    return_to = pending.get("return_to")
    if return_to not in {"/dashboard", "/feature/accounts", "/connect/success"}:
        return_to = "/feature/accounts"

    if error:
        outcome = "cancelled" if error == "access_denied" else "error"
        return RedirectResponse(_connection_result_page(return_to, outcome), status_code=303)
    if not code:
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)

    try:
        user_id = uuid.UUID(str(pending.get("user_id")))
        workspace_id = uuid.UUID(str(pending.get("workspace_id")))
    except (ValueError, TypeError, AttributeError):
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)

    user = await db.scalar(
        select(User).where(User.id == user_id, User.is_active.is_(True))
    )
    workspace = await db.scalar(
        select(Workspace).where(
            Workspace.id == workspace_id,
            Workspace.status == "ACTIVE",
        )
    )
    membership = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.status == "ACTIVE",
            WorkspaceMember.role.in_(
                (WorkspaceRole.OWNER.value, WorkspaceRole.COLLABORATOR.value)
            ),
        )
    )
    if user is None or workspace is None or membership is None:
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)

    credential: InstagramAppCredential | None = None
    if pending.get("platform") is True:
        # Re-checked here: the app may have been removed, or the user blocked, meanwhile.
        platform = _platform_app()
        if platform is None or (user.platform_app_blocked and user.platform_role != "SUPER_ADMIN"):
            return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
        meta_app_client_id, app_secret = platform
    else:
        try:
            meta_app_id = uuid.UUID(str(pending.get("meta_app_id")))
        except (ValueError, TypeError, AttributeError):
            return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
        credential = await _workspace_meta_app(workspace_id, meta_app_id, db)
        if (
            credential is None
            or str(credential.revision) != pending.get("credential_revision")
        ):
            return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
        try:
            app_secret = decrypt_value(credential.encrypted_app_secret)
        except (RuntimeError, ValueError) as exc:
            logger.error("Instagram App Secret could not be decrypted (%s).", type(exc).__name__)
            return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
        meta_app_client_id = credential.app_id

    # Release the database connection while Meta answers (several HTTP calls): the pool is
    # small and busy, and holding it here made other requests (and this one) time out.
    await db.commit()
    if credential is not None and credential.credential_kind == UNIFIED_CREDENTIAL_KIND:
        # Unified Login: one system-user token covers every account the client shared.
        return await _complete_unified_callback(
            db,
            credential,
            meta_app_client_id,
            app_secret,
            code,
            workspace_id,
            user,
            membership,
            return_to,
            pending,
        )
    try:
        (
            instagram_user_id,
            username,
            profile_picture_url,
            follower_count,
            media_count,
            access_token,
            expires_at,
        ) = (
            await exchange_instagram_authorization_code(
                code,
                _redirect_uri(),
                meta_app_client_id,
                app_secret,
            )
        )
    except InstagramOAuthError as exc:
        logger.warning("Instagram OAuth validation failed: %s", exc)
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Instagram OAuth token exchange was rejected by Meta (HTTP %s).",
            exc.response.status_code,
        )
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        logger.warning("Instagram OAuth callback failed (%s).", type(exc).__name__)
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)

    try:
        encrypted_token = encrypt_value(access_token)
    except RuntimeError as exc:
        logger.error("Instagram token encryption failed (%s).", type(exc).__name__)
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)

    account = await db.scalar(
        select(InstagramAccount).where(
            InstagramAccount.workspace_id == workspace_id,
            InstagramAccount.instagram_user_id == instagram_user_id,
        )
    )
    if account is None:
        account = InstagramAccount(
            workspace_id=workspace_id,
            app_credential_id=credential.id if credential else None,
            instagram_user_id=instagram_user_id,
            username=username,
            profile_picture_url=profile_picture_url,
            follower_count=follower_count,
            media_count=media_count,
            encrypted_access_token=encrypted_token,
            token_expires_at=expires_at,
            status="connected",
            connected_by_user_id=user.id,
            first_connected_at=datetime.now(timezone.utc),
            collaborator_rate_at_connection=(
                membership.rate_per_connection
                if membership.role == WorkspaceRole.COLLABORATOR.value
                else None
            ),
        )
        db.add(account)
        await db.flush()
        # Auto-detect: file by name prefix and join the folder's loops.
        await automate_account(db, account, datetime.now(timezone.utc))
    else:
        account.app_credential_id = credential.id if credential else None
        account.username = username
        account.profile_picture_url = profile_picture_url
        account.follower_count = follower_count
        account.media_count = media_count
        account.encrypted_access_token = encrypted_token
        account.token_expires_at = expires_at
        account.status = "connected"
        account.connected_at = datetime.now(timezone.utc)
        account.status_reason = None
        account.error_at = None
        await resolve_account_diagnostics(db, account.id)
    await db.flush()
    connected_id = account.id
    if pending.get("connection_link") is True:
        from app.models import InstagramConnectionLink
        from sqlalchemy import update as sa_update
        await db.execute(
            sa_update(InstagramConnectionLink)
            .where(InstagramConnectionLink.token == pending.get("connection_link_token", ""))
            .values(used_count=InstagramConnectionLink.used_count + 1)
        )
    await db.commit()
    return RedirectResponse(
        _connection_result_page(return_to, "connected", username, connected_id), status_code=303
    )


async def _complete_unified_callback(
    db,
    credential: InstagramAppCredential,
    meta_app_id: str,
    app_secret: str,
    code: str,
    workspace_id: uuid.UUID,
    user: User,
    membership: WorkspaceMember,
    return_to: str,
    pending: dict | None = None,
) -> Response:
    """Finish a Unified Login connection: exchange the code once and connect every
    Instagram account the client shared, all sharing the one system-user token."""
    try:
        access_token, expires_at, client_business_id, accounts = (
            await exchange_unified_authorization_code(
                code, _redirect_uri(), meta_app_id, app_secret
            )
        )
    except InstagramOAuthError as exc:
        logger.warning("Instagram Unified OAuth validation failed: %s", exc)
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Instagram Unified token exchange was rejected by Meta (HTTP %s).",
            exc.response.status_code,
        )
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        logger.warning("Instagram Unified callback failed (%s).", type(exc).__name__)
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)

    try:
        encrypted_token = encrypt_value(access_token)
    except RuntimeError as exc:
        logger.error("Instagram token encryption failed (%s).", type(exc).__name__)
        return RedirectResponse(_connection_result_page(return_to, "error"), status_code=303)

    first_account_id: uuid.UUID | None = None
    first_username: str | None = None
    for entry in accounts:
        instagram_user_id = str(entry["instagram_user_id"])
        username = str(entry["username"])
        account = await db.scalar(
            select(InstagramAccount).where(
                InstagramAccount.workspace_id == workspace_id,
                InstagramAccount.instagram_user_id == instagram_user_id,
            )
        )
        if account is None:
            account = InstagramAccount(
                workspace_id=workspace_id,
                app_credential_id=credential.id,
                instagram_user_id=instagram_user_id,
                username=username,
                profile_picture_url=entry["profile_picture_url"],
                follower_count=entry["follower_count"],
                media_count=entry["media_count"],
                encrypted_access_token=encrypted_token,
                token_expires_at=expires_at,
                status="connected",
                login_kind=LOGIN_KIND_UNIFIED,
                client_business_id=client_business_id,
                connected_by_user_id=user.id,
                first_connected_at=datetime.now(timezone.utc),
                collaborator_rate_at_connection=(
                    membership.rate_per_connection
                    if membership.role == WorkspaceRole.COLLABORATOR.value
                    else None
                ),
            )
            db.add(account)
            await db.flush()
            await automate_account(db, account, datetime.now(timezone.utc))
        else:
            account.app_credential_id = credential.id
            account.username = username
            account.profile_picture_url = entry["profile_picture_url"]
            account.follower_count = entry["follower_count"]
            account.media_count = entry["media_count"]
            account.encrypted_access_token = encrypted_token
            account.token_expires_at = expires_at
            account.status = "connected"
            account.login_kind = LOGIN_KIND_UNIFIED
            account.client_business_id = client_business_id
            account.connected_at = datetime.now(timezone.utc)
            account.status_reason = None
            account.error_at = None
            await resolve_account_diagnostics(db, account.id)
        await db.flush()
        if first_account_id is None:
            first_account_id = account.id
            first_username = username
    if pending is not None and pending.get("connection_link") is True:
        from app.models import InstagramConnectionLink
        from sqlalchemy import update as sa_update
        await db.execute(
            sa_update(InstagramConnectionLink)
            .where(InstagramConnectionLink.token == pending.get("connection_link_token", ""))
            .values(used_count=InstagramConnectionLink.used_count + 1)
        )
    await db.commit()
    return RedirectResponse(
        _connection_result_page(return_to, "connected", first_username, first_account_id),
        status_code=303,
    )


@router.get("/accounts/{account_id}/connection")
async def connection_receipt(account_id: uuid.UUID, access: WorkspaceMemberAccess, db: DbSession) -> dict:
    """The success pop-up after connecting: photo, @, when it was connected and by whom (the
    person who just went through the authorization, i.e. the one asking)."""
    account = await db.scalar(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id, InstagramAccount.workspace_id == access.workspace.id,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")
    me = await db.get(User, access.membership.user_id)
    return {
        "id": str(account.id),
        "username": account.username,
        "profile_picture_url": account.profile_picture_url,
        "follower_count": account.follower_count,
        "connected_at": _utc_datetime(account.connected_at).isoformat(),
        "connected_by": (me.nickname or me.full_name) if me else None,
    }


@router.delete(
    "/accounts/{account_id}",
    response_model=InstagramDisconnectResponse,
    dependencies=[Depends(require_csrf)],
)
async def disconnect_account(
    account_id: uuid.UUID,
    access: OwnerAccess,
    db: DbSession,
) -> InstagramDisconnectResponse:
    account = await db.scalar(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.workspace_id == access.workspace.id,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")
    try:
        access_token = (
            decrypt_value(account.encrypted_access_token)
            if account.encrypted_access_token is not None
            else None
        )
    except (RuntimeError, ValueError) as exc:
        logger.warning("Instagram token could not be decrypted for revocation (%s).", type(exc).__name__)
        access_token = None
    login_kind = account.login_kind
    connection_kind = account.connection_kind
    devil_account_id = account.devil_account_id
    account.encrypted_access_token = None
    account.app_credential_id = None
    await isolate_inactive_account(
        db, account, "disconnected", "Conta desconectada manualmente."
    )
    await db.commit()

    if connection_kind == "devilpost" and devil_account_id:
        from app.admin.devilpost import get_devilpost_credentials
        from app.instagram.devil_client import disconnect_account as devil_disconnect
        from app.core.database import get_session_factory
        async with get_session_factory()() as notify_db:
            creds = await get_devilpost_credentials(notify_db)
        if creds is not None:
            api_url, api_key, _ = creds
            await devil_disconnect(api_url=api_url, api_key=api_key, devil_account_id=devil_account_id)
        return InstagramDisconnectResponse(meta_revoked=False)

    meta_revoked = False
    if access_token is not None:
        try:
            meta_revoked = await revoke_instagram_permissions(
                access_token, login_kind=login_kind
            )
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Instagram permission revocation failed (%s).", type(exc).__name__)
    if not meta_revoked:
        logger.warning("Instagram account was removed locally without confirmed Meta revocation.")
    return InstagramDisconnectResponse(meta_revoked=meta_revoked)


@router.delete(
    "/accounts/{account_id}/remove",
    response_model=InstagramDisconnectResponse,
    dependencies=[Depends(require_csrf)],
)
async def remove_error_account(
    account_id: uuid.UUID,
    access: OwnerAccess,
    db: DbSession,
) -> InstagramDisconnectResponse:
    account = await db.scalar(
        select(InstagramAccount).where(
            InstagramAccount.id == account_id,
            InstagramAccount.workspace_id == access.workspace.id,
        )
    )
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Instagram account not found.")
    if account.status != "error":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only accounts marked with an error can be removed here.",
        )
    try:
        access_token = (
            decrypt_value(account.encrypted_access_token)
            if account.encrypted_access_token is not None
            else None
        )
    except (RuntimeError, ValueError) as exc:
        logger.warning("Instagram token could not be decrypted for revocation (%s).", type(exc).__name__)
        access_token = None
    login_kind = account.login_kind
    await db.delete(account)
    await db.commit()

    meta_revoked = False
    if access_token is not None:
        try:
            meta_revoked = await revoke_instagram_permissions(
                access_token, login_kind=login_kind
            )
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Instagram permission revocation failed (%s).", type(exc).__name__)
    if not meta_revoked:
        logger.warning("Errored Instagram account was removed locally without confirmed Meta revocation.")
    return InstagramDisconnectResponse(meta_revoked=meta_revoked)


@router.post(
    "/accounts/remove-broken",
    response_model=InstagramBulkRemoveResponse,
    dependencies=[Depends(require_csrf)],
)
async def remove_broken_accounts(
    access: OwnerAccess,
    db: DbSession,
) -> InstagramBulkRemoveResponse:
    """Remove every account in error or disconnected state at once, revoking each on Meta."""
    accounts = list(
        await db.scalars(
            select(InstagramAccount).where(
                InstagramAccount.workspace_id == access.workspace.id,
                InstagramAccount.status.in_(("error", "disconnected")),
            )
        )
    )
    tokens: list[tuple[str, str]] = []
    for account in accounts:
        if account.encrypted_access_token is not None:
            try:
                tokens.append((decrypt_value(account.encrypted_access_token), account.login_kind))
            except (RuntimeError, ValueError) as exc:
                logger.warning("Instagram token could not be decrypted for revocation (%s).", type(exc).__name__)
        await db.delete(account)
    await db.commit()

    meta_revoked = 0
    for token, login_kind in tokens:
        try:
            if await revoke_instagram_permissions(token, login_kind=login_kind):
                meta_revoked += 1
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Instagram permission revocation failed (%s).", type(exc).__name__)
    if meta_revoked < len(tokens):
        logger.warning("Some broken Instagram accounts were removed locally without confirmed Meta revocation.")
    return InstagramBulkRemoveResponse(removed=len(accounts), meta_revoked=meta_revoked)


@router.post(
    "/accounts/verify",
    response_model=InstagramVerifyAccountsResponse,
    dependencies=[Depends(require_csrf)],
)
async def verify_accounts(
    access: WorkspaceMemberAccess,
    db: DbSession,
) -> InstagramVerifyAccountsResponse:
    """Check every 'connected' account against the Graph API and mark unreachable ones as disconnected."""
    connected_accounts = list(
        await db.scalars(
            select(InstagramAccount).where(
                InstagramAccount.workspace_id == access.workspace.id,
                InstagramAccount.status == "connected",
            )
        )
    )

    _VERIFY_CONCURRENCY = 8
    semaphore = asyncio.Semaphore(_VERIFY_CONCURRENCY)
    deactivated: list[InstagramAccount] = []

    async def _check(account: InstagramAccount) -> bool:
        """Return True if account is still reachable, False if it failed."""
        if account.encrypted_access_token is None:
            return False
        try:
            token = decrypt_value(account.encrypted_access_token)
        except (RuntimeError, ValueError):
            return False
        async with semaphore:
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(12.0)) as client:
                    resp = await client.get(
                        f"{graph_base_for(account.login_kind)}/me",
                        params={"fields": "user_id", "access_token": token},
                    )
                    resp.raise_for_status()
                return True
            except httpx.HTTPStatusError as exc:
                detail = instagram_api_error_detail(exc)
                logger.info(
                    "verify_accounts: account %s (@%s) failed — %s",
                    account.id,
                    account.username,
                    detail,
                )
                await isolate_inactive_account(db, account, "disconnected", detail)
                deactivated.append(account)
                return False
            except httpx.HTTPError as exc:
                logger.warning(
                    "verify_accounts: network error checking @%s — %s",
                    account.username,
                    type(exc).__name__,
                )
                return True  # network hiccup — don't mark as disconnected

    results = await asyncio.gather(*(_check(a) for a in connected_accounts))
    await db.commit()

    still_active = sum(1 for ok in results if ok)
    return InstagramVerifyAccountsResponse(
        checked=len(connected_accounts),
        still_active=still_active,
        deactivated=len(deactivated),
        deactivated_usernames=[a.username for a in deactivated],
    )
