"""Bot panel API (owner only) plus the public Telegram and payment gateway webhooks."""

import hmac
import json
import logging
import re
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import PurePosixPath
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.orm import aliased
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth.dependencies import AuthenticatedUser, DbSession, OwnerAccess, SuperAdminUser, require_csrf
from app.bots import ab_tests, atenaspay, engine, nexuspag, portable, smokepay, stripe_gateway
from app.bots import translate as translate_svc
from app.bots.flow_schema import FlowDefinition, Offer, UpsellStep, default_flow
from app.bots.telegram import TelegramClient, TelegramError
from app.core.config import get_settings
from app.core.crypto import decrypt_value, encrypt_value
from app.core.database import get_session_factory
from app.models import Affiliation, FinancialWithdrawal, SystemSetting, TgAbTest, TgBot, TgCampaign, TgFlow, TgFlowFolder, TgFlowFolderItem, TgGroup, TgJob, TgLead, TgMedia, TgMessage, TgOrder, TgSubscription, TgUpdateSeen, User, Workspace
from app.partners.service import accepted, billing_route, flow_offered_to, notify_user, owner_workspace, partner_link, shared_funnel_access
from app.analytics.periods import AnalyticsPeriod, period_bounds, period_label, user_time_zone
from app.bots.stats import conversion_stats, partners_ranking_of, recent_activity
from app.core.time import utc_now

logger = logging.getLogger(__name__)
from app.bots.hidden import admin_view, mark_admin_view, not_hidden_bot  # noqa: E402

router = APIRouter(prefix="/api/bots", tags=["Bots"], dependencies=[Depends(mark_admin_view)])
csrf = [Depends(require_csrf)]

MEDIA_TYPES = {
    "image/jpeg": ("photo", 10 * 1024 * 1024),
    "image/png": ("photo", 10 * 1024 * 1024),
    "image/webp": ("photo", 10 * 1024 * 1024),
    "video/mp4": ("video", 50 * 1024 * 1024),
    "audio/ogg": ("audio", 20 * 1024 * 1024),
    "audio/mpeg": ("audio", 20 * 1024 * 1024),
    "audio/mp4": ("audio", 20 * 1024 * 1024),
}


# ---------------------------------------------------------------- schemas


class BotCreate(BaseModel):
    token: Annotated[str, Field(min_length=20, max_length=200, pattern=r"^\d+:[A-Za-z0-9_-]+$")]
    flow_id: uuid.UUID | None = None


class BotUpdate(BaseModel):
    flow_id: uuid.UUID | None = None
    clear_flow: bool = False
    folder_id: uuid.UUID | None = None  # run a folder of funnels instead of a single one
    clear_folder: bool = False
    is_active: bool | None = None
    delivery_group_chat_id: int | None = None
    clear_delivery_group: bool = False
    cache_chat_id: int | None = None
    clear_cache_chat: bool = False


class FlowCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    definition: dict[str, Any] | None = None


class FlowUpdate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    definition: dict[str, Any]


def _cycle_owner_lead_filter():
    """NOT EXISTS subquery: exclude leads whose plan sale went 100% to the owner via cycle rule.
    split_percent IS NULL + split_chief_user_id IS NOT NULL = cycle took the whole sale.
    (split_percent IS NULL alone can mean no affiliation — not a cycle-owner order.)"""
    return ~(
        select(TgOrder.id)
        .where(
            TgOrder.lead_id == TgLead.id,
            TgOrder.status == "paid",
            TgOrder.split_percent.is_(None),
            TgOrder.split_chief_user_id.is_not(None),
        )
        .correlate(TgLead)
        .exists()
    )


def _cycle_owner_order_filter():
    """Exclude orders that belong to a cycle-owner lead (correlated by lead_id)."""
    _o = aliased(TgOrder)
    return ~(
        select(_o.id)
        .where(
            _o.lead_id == TgOrder.lead_id,
            _o.status == "paid",
            _o.split_percent.is_(None),
            _o.split_chief_user_id.is_not(None),
        )
        .correlate(TgOrder)
        .exists()
    )


def _bot_out(bot: TgBot, stats: dict | None = None) -> dict:
    return {
        "id": str(bot.id),
        "username": bot.username,
        "name": bot.name,
        "flow_id": str(bot.flow_id) if bot.flow_id else None,
        "folder_id": str(bot.folder_id) if bot.folder_id else None,
        "ab_test_id": str(bot.ab_test_id) if bot.ab_test_id else None,
        "delivery_group_chat_id": bot.delivery_group_chat_id,
        "cache_chat_id": bot.cache_chat_id,
        "is_active": bot.is_active,
        "status": bot.status,
        "last_error": bot.last_error,
        "scheduled_activate_at": bot.scheduled_activate_at.isoformat() if bot.scheduled_activate_at else None,
        "scheduled_deactivate_at": bot.scheduled_deactivate_at.isoformat() if bot.scheduled_deactivate_at else None,
        "auto_deactivate_after_sales": bot.auto_deactivate_after_sales,
        "schedule_activated_at": bot.schedule_activated_at.isoformat() if bot.schedule_activated_at else None,
        "created_at": bot.created_at.isoformat() if bot.created_at else None,
        "hidden_by_admin": bool(bot.hidden_by_admin),
        # Taken over by the Super Admin from this user's operation (only the Super Admin sees it).
        "taken_from": None,
        **(stats or {"leads": 0, "sales": 0, "revenue": "0.00"}),
    }


def _definition_out(raw: dict) -> dict:
    """Older flows lack the newer keys; hand the editor the full shape with defaults."""
    try:
        return FlowDefinition.model_validate(raw).model_dump(mode="json")
    except ValidationError:
        return raw


def _flow_out(flow: TgFlow, bots: int = 0, protected: bool = False) -> dict:
    return {
        "id": str(flow.id),
        "name": flow.name,
        "protected": protected,
        # a copy received from a chief runs, but its content never reaches the partner
        "definition": None if protected else _definition_out(flow.definition),
        "version": flow.version,
        "bots": bots,
        "updated_at": flow.updated_at.isoformat() if flow.updated_at else None,
        "shared": bool(flow.shared),
        "shared_with": [str(t) for t in flow.shared_with] if flow.shared and flow.shared_with is not None else None,
        "shared_loop_id": str(flow.shared_loop_id) if flow.shared_loop_id else None,
        "from_template": flow.template_flow_id is not None,
        "hidden_by_admin": bool(flow.hidden_by_admin),
    }


async def _is_received_copy(db, flow: TgFlow) -> bool:
    if flow.template_flow_id is None:
        return False
    template = await db.get(TgFlow, flow.template_flow_id)
    return template is not None and template.workspace_id != flow.workspace_id


async def _readable(db, flow_id: uuid.UUID, access) -> TgFlow:
    """A funnel of this operation whose content the owner may read, copy or edit."""
    flow = await _owned(db, TgFlow, flow_id, access)
    if await _is_received_copy(db, flow):
        raise HTTPException(status_code=403, detail="Funil recebido do seu sócio: pode ser usado no bot, mas não pode ser aberto, copiado ou exportado.")
    return flow


async def _usable_flow(db, flow_id: uuid.UUID, access) -> TgFlow:
    """A funnel of this operation, or one the chief shared with this partner (run only, never read)."""
    flow = await db.get(TgFlow, flow_id)
    if flow is None:
        raise HTTPException(status_code=404, detail="Não encontrado.")
    if flow.workspace_id != access.workspace.id and await shared_funnel_access(db, flow, access.workspace.id) is None:
        raise HTTPException(status_code=404, detail="Não encontrado.")
    if flow.hidden_by_admin and not admin_view():
        raise HTTPException(status_code=404, detail="Não encontrado.")
    if (await billing_route(db, access.workspace.id, flow.id)).needs_seller_snakepay:
        raise HTTPException(
            status_code=409,
            detail="Configure a sua SnakePay em Gateways de pagamento para usar este funil compartilhado.",
        )
    return flow


async def _owned(db, model, item_id: uuid.UUID, access) -> Any:
    item = await db.get(model, item_id)
    if item is None or item.workspace_id != access.workspace.id:
        raise HTTPException(status_code=404, detail="Não encontrado.")
    if getattr(item, "hidden_by_admin", False) and not admin_view():
        raise HTTPException(status_code=404, detail="Não encontrado.")  # hidden by the Super Admin
    return item


async def _owned_folder(db, folder_id: uuid.UUID, access) -> TgFlowFolder:
    folder = await db.get(TgFlowFolder, folder_id)
    if folder is None or folder.workspace_id != access.workspace.id:
        raise HTTPException(status_code=404, detail="Pasta não encontrada.")
    return folder


class FolderPayload(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    flow_ids: list[uuid.UUID] = Field(default_factory=list)


async def _folder_out(db, folder: TgFlowFolder, access) -> dict:
    items = list(await db.scalars(select(TgFlowFolderItem.flow_id).where(TgFlowFolderItem.folder_id == folder.id)))
    names = dict((f.id, f.name) for f in await db.scalars(select(TgFlow).where(TgFlow.id.in_(items or [uuid.uuid4()]))))
    bots = await db.scalar(select(func.count(TgBot.id)).where(TgBot.folder_id == folder.id)) or 0
    return {
        "id": str(folder.id), "name": folder.name, "bots": int(bots),
        "flows": [{"id": str(fid), "name": names.get(fid, "Funil removido")} for fid in items],
    }


@router.get("/folders")
async def list_folders(access: OwnerAccess, db: DbSession) -> dict:
    folders = await db.scalars(
        select(TgFlowFolder).where(TgFlowFolder.workspace_id == access.workspace.id).order_by(TgFlowFolder.name, TgFlowFolder.id)
    )
    return {"folders": [await _folder_out(db, folder, access) for folder in folders]}


async def _set_folder_flows(db, folder: TgFlowFolder, flow_ids: list[uuid.UUID], access) -> None:
    """Only the operation's own funnels, or shared funnels still available to it, may be in a folder."""
    unique = list(dict.fromkeys(flow_ids))
    for flow_id in unique:
        await _usable_flow(db, flow_id, access)
    await db.execute(delete(TgFlowFolderItem).where(TgFlowFolderItem.folder_id == folder.id))
    for flow_id in unique:
        db.add(TgFlowFolderItem(folder_id=folder.id, flow_id=flow_id))


@router.post("/folders", status_code=201, dependencies=csrf)
async def create_folder(payload: FolderPayload, access: OwnerAccess, db: DbSession) -> dict:
    folder = TgFlowFolder(workspace_id=access.workspace.id, name=payload.name.strip())
    db.add(folder)
    await db.flush()
    await _set_folder_flows(db, folder, payload.flow_ids, access)
    await db.commit()
    return await _folder_out(db, folder, access)


@router.put("/folders/{folder_id}", dependencies=csrf)
async def update_folder(folder_id: uuid.UUID, payload: FolderPayload, access: OwnerAccess, db: DbSession) -> dict:
    folder = await _owned_folder(db, folder_id, access)
    folder.name = payload.name.strip()
    await _set_folder_flows(db, folder, payload.flow_ids, access)
    await db.commit()
    return await _folder_out(db, folder, access)


@router.delete("/folders/{folder_id}", dependencies=csrf)
async def delete_folder(folder_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    folder = await _owned_folder(db, folder_id, access)
    # Bots on this folder are disconnected (folder_id SET NULL); leads keep the funnel they got.
    await db.execute(update(TgBot).where(TgBot.folder_id == folder.id).values(folder_id=None))
    await db.delete(folder)
    await db.commit()
    return {"ok": True}


def _validate_definition(raw: dict) -> FlowDefinition:
    try:
        return FlowDefinition.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        raise HTTPException(status_code=422, detail=f"{where}: {first.get('msg')}") from None


def _telegram_webhook_url(bot: TgBot) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/bots/telegram/{bot.id}"


# ---------------------------------------------------------------- status


@router.get("/config")
async def bots_config(access: OwnerAccess) -> dict:
    settings = get_settings()
    return {
        "smokepay_configured": settings.smokepay_api_key is not None,
        "smokepay_webhook_configured": settings.smokepay_webhook_secret is not None,
        "payment_webhook_url": engine.payment_webhook_url(),
    }


class SendRatePayload(BaseModel):
    # Messages/second per bot; 0 = sem limite (desligado). Capped at Telegram's ~30/s ceiling.
    rate: Annotated[float, Field(ge=0, le=30)]


@router.get("/send-rate")
async def get_send_rate(_admin: SuperAdminUser, db: DbSession) -> dict:
    """Current per-bot send rate (fila/rate limit) and the configured default."""
    return {"rate": await engine.get_send_rate_setting(db), "default": float(get_settings().bot_send_rate)}


@router.put("/send-rate", dependencies=csrf)
async def set_send_rate(payload: SendRatePayload, admin: SuperAdminUser, db: DbSession) -> dict:
    """Super Admin sets the per-bot send rate live; applied to running bots at once."""
    value = {"rate": float(payload.rate)}
    row = await db.get(SystemSetting, engine.BOT_SEND_RATE_KEY)
    if row is None:
        db.add(SystemSetting(key=engine.BOT_SEND_RATE_KEY, value=value, updated_by_user_id=admin.id))
    else:
        row.value, row.updated_by_user_id = value, admin.id
    await db.commit()
    rate = await engine.refresh_send_rate(db)
    return {"rate": rate}


# ---------------------------------------------------------------- bots


@router.get("")
async def list_bots(access: OwnerAccess, db: DbSession) -> dict:
    from app.partners.service import partner_link
    query = select(TgBot).where(TgBot.workspace_id == access.workspace.id)
    if not admin_view():
        query = query.where(TgBot.hidden_by_admin.is_(False))
    bots = list(await db.scalars(query.order_by(TgBot.created_at)))
    is_affiliate = not admin_view() and await partner_link(db, access.membership.user_id) is not None
    seller = () if admin_view() else (TgLead.seller_hidden.is_(False),)
    # Cycle-owner leads count in the total (sócio sees them, just masked); only sales stats exclude them
    affiliate_order = (_cycle_owner_order_filter(),) if is_affiliate else ()
    leads = dict(
        (await db.execute(
            select(TgLead.bot_id, func.count()).where(TgLead.workspace_id == access.workspace.id, *seller).group_by(TgLead.bot_id)
        )).all()
    )
    sales = {
        row[0]: (row[1], row[2])
        for row in (await db.execute(
            select(TgOrder.bot_id, func.count(), func.coalesce(func.sum(TgOrder.amount), 0))
            .where(TgOrder.workspace_id == access.workspace.id, TgOrder.status == "paid",
                   *(() if admin_view() else (TgOrder.seller_hidden.is_(False),)), *affiliate_order)
            .group_by(TgOrder.bot_id)
        )).all()
    }
    homes = [b.home_workspace_id for b in bots if b.home_workspace_id]
    home_names = dict((await db.execute(select(Workspace.id, Workspace.name).where(Workspace.id.in_(homes)))).all()) if homes else {}
    return {
        "bots": [
            _bot_out(b, {
                "taken_from": home_names.get(b.home_workspace_id) if b.home_workspace_id else None,
                "leads": int(leads.get(b.id, 0)),
                "sales": int(sales.get(b.id, (0, 0))[0]),
                "revenue": f"{Decimal(sales.get(b.id, (0, 0))[1]):.2f}",
            })
            for b in bots
        ]
    }


@router.post("", status_code=201, dependencies=csrf)
async def connect_bot(payload: BotCreate, access: OwnerAccess, db: DbSession) -> dict:
    tg = TelegramClient(payload.token)
    try:
        me = await tg.get_me()
    except TelegramError as exc:
        detail = "Token inválido. Copie de novo do @BotFather." if exc.status in (401, 404) else "Telegram indisponível, tente de novo."
        raise HTTPException(status_code=422, detail=detail) from None
    if not me.get("is_bot"):
        raise HTTPException(status_code=422, detail="Este token não é de um bot.")
    if await db.scalar(select(TgBot.id).where(TgBot.tg_bot_id == me["id"])):
        raise HTTPException(status_code=409, detail="Este bot já está conectado.")
    if payload.flow_id:
        await _usable_flow(db, payload.flow_id, access)
    bot = TgBot(
        workspace_id=access.workspace.id,
        flow_id=payload.flow_id,
        tg_bot_id=me["id"],
        username=me.get("username") or str(me["id"]),
        name=(me.get("first_name") or me.get("username") or "Bot")[:128],
        encrypted_token=encrypt_value(payload.token),
        webhook_secret=secrets.token_urlsafe(32),
    )
    db.add(bot)
    await db.flush()
    try:
        await tg.set_webhook(_telegram_webhook_url(bot), bot.webhook_secret)
    except TelegramError as exc:
        bot.status, bot.last_error = "error", str(exc)[:500]
    from app.partners import service as partner_service

    await partner_service.notify_admins_partner_activity(
        db, access.membership.user_id, f"cadastrou o bot @{bot.username}", "/bot/robos"
    )
    await db.commit()
    return _bot_out(bot)


_PHOTO_CACHE: dict[uuid.UUID, tuple[float, bytes | None]] = {}
_PHOTO_TTL = 6 * 3600


async def _bot_photo(bot: TgBot) -> bytes | None:
    """Profile photo of the bot from Telegram (small size), cached per process.
    The bot token stays on the server; the browser only sees our URL."""
    cached = _PHOTO_CACHE.get(bot.id)
    if cached and cached[0] > time.time():
        return cached[1]
    from app.bots import http

    tg = engine.telegram(bot)
    content: bytes | None = None
    try:
        photos = await tg.call("getUserProfilePhotos", {"user_id": bot.tg_bot_id, "limit": 1})
        sizes = (photos or {}).get("photos") or []
        if sizes and sizes[0]:
            pick = sizes[0][min(1, len(sizes[0]) - 1)]  # ~160px is enough for an avatar
            file = await tg.call("getFile", {"file_id": pick["file_id"]})
            path = (file or {}).get("file_path")
            if path:
                async with http.client(20.0) as session:
                    response = await session.get(f"https://api.telegram.org/file/bot{tg._token}/{path}")
                if response.status_code == 200:
                    content = response.content
    except (TelegramError, httpx.HTTPError, KeyError, TypeError):
        content = None
    _PHOTO_CACHE[bot.id] = (time.time() + (_PHOTO_TTL if content else 600), content)
    return content


@router.get("/{bot_id}/photo")
async def bot_photo(bot_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> Response:
    bot = await _owned(db, TgBot, bot_id, access)
    content = await _bot_photo(bot)
    if not content:
        raise HTTPException(status_code=404, detail="Sem foto.")
    return Response(content, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=21600"})


@router.patch("/{bot_id}", dependencies=csrf)
async def update_bot(bot_id: uuid.UUID, payload: BotUpdate, access: OwnerAccess, db: DbSession) -> dict:
    bot = await _owned(db, TgBot, bot_id, access)
    # A bot runs either one funnel or a folder of funnels: setting one clears the other.
    if payload.clear_flow:
        bot.flow_id = None
    elif payload.flow_id:
        await _usable_flow(db, payload.flow_id, access)
        bot.flow_id = payload.flow_id
        bot.folder_id = None
        bot.ab_test_id = None  # a single funnel replaces any running A/B test
    if payload.clear_folder:
        bot.folder_id = None
    elif payload.folder_id:
        await _owned_folder(db, payload.folder_id, access)
        bot.folder_id = payload.folder_id
        bot.flow_id = None
        bot.ab_test_id = None  # a folder replaces any running A/B test
    if payload.clear_delivery_group:
        bot.delivery_group_chat_id = None
    elif payload.delivery_group_chat_id is not None:
        group = await db.scalar(
            select(TgGroup).where(TgGroup.bot_id == bot.id, TgGroup.chat_id == payload.delivery_group_chat_id)
        )
        if group is None:
            raise HTTPException(status_code=422, detail="Adicione o bot como admin desse grupo primeiro.")
        bot.delivery_group_chat_id = group.chat_id
    warm = False
    if payload.clear_cache_chat:
        bot.cache_chat_id = None
    elif payload.cache_chat_id is not None:
        await _check_cache_chat(db, bot, payload.cache_chat_id)
        bot.cache_chat_id = payload.cache_chat_id
        warm = True
    if payload.is_active is not None:
        bot.is_active = payload.is_active
    if warm or (bot.cache_chat_id and (payload.flow_id or payload.clear_flow)):
        await _schedule_cache_warm(db, bot)
    await db.commit()
    return _bot_out(bot)


class BotScheduleUpdate(BaseModel):
    # Hold the funnel "aguardando" until this time, then auto-activate. None = no scheduled start.
    activate_at: datetime | None = None
    # Auto turn off at this time. None = no scheduled stop.
    deactivate_at: datetime | None = None
    # Auto turn off once this many paid sales land after activation. None = no sales cap.
    deactivate_after_sales: int | None = Field(default=None, ge=1, le=1_000_000)


@router.put("/{bot_id}/schedule", dependencies=csrf)
async def set_bot_schedule(
    bot_id: uuid.UUID, payload: BotScheduleUpdate, access: OwnerAccess, db: DbSession
) -> dict:
    """Schedule a funnel launch: hold it until a time, then auto-activate; auto turn it off
    at a time or after N sales. Passing all-empty clears the schedule."""
    bot = await _owned(db, TgBot, bot_id, access)
    now = utc_now()

    def _as_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)

    activate_at = _as_utc(payload.activate_at)
    deactivate_at = _as_utc(payload.deactivate_at)
    if activate_at and deactivate_at and deactivate_at <= activate_at:
        raise HTTPException(status_code=422, detail="O horário de desativar deve ser depois do de ativar.")
    if deactivate_at and deactivate_at <= now and payload.deactivate_after_sales is None and not activate_at:
        raise HTTPException(status_code=422, detail="O horário de desativar já passou.")

    if activate_at and activate_at > now:
        # Future launch: hold the bot inactive ("aguardando") until then.
        bot.scheduled_activate_at = activate_at
        bot.is_active = False
        bot.schedule_activated_at = None
    else:
        # No future start: clear any pending start. If a stop/target is set on an already
        # running bot, mark the activation moment now so the sales count starts here.
        bot.scheduled_activate_at = None
        if (deactivate_at or payload.deactivate_after_sales) and bot.is_active:
            bot.schedule_activated_at = now

    bot.scheduled_deactivate_at = deactivate_at
    bot.auto_deactivate_after_sales = payload.deactivate_after_sales
    await db.commit()
    return _bot_out(bot)


async def _check_cache_chat(db, bot: TgBot, chat_id: int) -> TgGroup:
    """The cache chat must be one of this bot's groups/channels, with the bot as admin
    allowed to post (file_ids only work for the bot that uploaded the file)."""
    group = await db.scalar(select(TgGroup).where(TgGroup.bot_id == bot.id, TgGroup.chat_id == chat_id))
    if group is None:
        raise HTTPException(status_code=422, detail="Adicione o bot como admin desse grupo ou canal primeiro.")
    try:
        member = await engine.telegram(bot).get_chat_member(chat_id, bot.tg_bot_id)
    except TelegramError as exc:
        raise HTTPException(status_code=422, detail=f"Não consegui acessar o grupo: {exc.description}") from exc
    status = member.get("status")
    is_admin = status == "creator" or status == "administrator"
    can_post = group.chat_type != "channel" or status == "creator" or bool(member.get("can_post_messages"))
    if not is_admin:
        raise HTTPException(status_code=422, detail="O bot precisa ser admin desse grupo ou canal.")
    if not can_post:
        raise HTTPException(status_code=422, detail="Dê ao bot a permissão de publicar mensagens no canal.")
    return group


async def _schedule_cache_warm(db, bot: TgBot) -> None:
    await engine.schedule(db, bot, "warm_cache", engine.utcnow(), f"warm_cache:{bot.id}:{secrets.token_hex(6)}")


@router.post("/{bot_id}/cache/check", dependencies=csrf)
async def check_media_cache(bot_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    """Re-check the admin rights in the cache chat and send any missing file to it."""
    bot = await _owned(db, TgBot, bot_id, access)
    if not bot.cache_chat_id:
        raise HTTPException(status_code=422, detail="Escolha o grupo ou canal de cache primeiro.")
    await _check_cache_chat(db, bot, int(bot.cache_chat_id))
    await _schedule_cache_warm(db, bot)
    await db.commit()
    flow = await engine.load_flow(db, bot)
    medias = await engine._media_rows(db, bot, sorted(flow.media_ids(), key=str)) if flow else []
    cached = sum(1 for m in medias if (m.file_ids or {}).get(str(bot.id)))
    return {"ok": True, "cached": cached, "total": len(medias)}


@router.post("/{bot_id}/webhook", dependencies=csrf)
async def reconnect_bot(bot_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    bot = await _owned(db, TgBot, bot_id, access)
    try:
        await engine.telegram(bot).set_webhook(_telegram_webhook_url(bot), bot.webhook_secret)
        bot.status, bot.last_error = "online", None
    except TelegramError as exc:
        bot.status, bot.last_error = "error", str(exc)[:500]
    await db.commit()
    return _bot_out(bot)


@router.delete("/{bot_id}", status_code=204, dependencies=csrf)
async def delete_bot(bot_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> None:
    bot = await _owned(db, TgBot, bot_id, access)
    try:
        await engine.telegram(bot).delete_webhook()
    except TelegramError:
        pass
    await db.delete(bot)
    await db.commit()


class ChatLink(BaseModel):
    chat: str = Field(min_length=2, max_length=200)


def _chat_ref(value: str) -> int | str | None:
    """@canal, t.me/canal or the numeric id (-100…). Private invite links carry no id."""
    value = value.strip()
    match = re.fullmatch(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,64})/?", value)
    if match:
        return "@" + match.group(1)
    if re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,63}", value):
        return value if value.startswith("@") else "@" + value
    if re.fullmatch(r"-?\d{5,20}", value):
        return int(value)
    return None


@router.post("/{bot_id}/groups/link", dependencies=csrf)
async def link_group(bot_id: uuid.UUID, payload: ChatLink, access: OwnerAccess, db: DbSession) -> dict:
    """Add a group/channel the bot joined before it was connected here (Telegram never told us)."""
    bot = await _owned(db, TgBot, bot_id, access)
    ref = _chat_ref(payload.chat)
    if ref is None:
        raise HTTPException(status_code=422, detail="Use o @ do canal/grupo, o link t.me/… ou o ID numérico (-100…).")
    try:
        chat = await engine.telegram(bot).get_chat(ref)
    except TelegramError as exc:
        raise HTTPException(
            status_code=422, detail="O bot não encontrou esse grupo ou canal. Confira se ele foi adicionado lá como admin."
        ) from exc
    group = await engine.remember_chat(db, bot, chat, refresh=True)
    if group is None:
        raise HTTPException(status_code=422, detail="O bot não é membro desse grupo ou canal. Adicione-o como admin e tente de novo.")
    # channel posts only reach bots whose webhook asks for them (older connections did not)
    try:
        await engine.telegram(bot).set_webhook(_telegram_webhook_url(bot), bot.webhook_secret)
    except TelegramError:
        pass
    await db.commit()
    return {"chat_id": group.chat_id, "title": group.title, "type": group.chat_type, "can_invite": group.can_invite, "bot": bot.username}


@router.get("/groups/list")
async def list_groups(access: OwnerAccess, db: DbSession) -> dict:
    rows = await db.execute(
        select(TgGroup, TgBot.username).join(TgBot, TgBot.id == TgGroup.bot_id)
        .where(TgGroup.workspace_id == access.workspace.id).order_by(TgGroup.title)
    )
    return {
        "groups": [
            {"chat_id": g.chat_id, "title": g.title, "type": g.chat_type, "can_invite": g.can_invite, "bot": username}
            for g, username in rows.all()
        ]
    }


# ---------------------------------------------------------------- flows


@router.get("/flows/list")
async def list_flows(access: OwnerAccess, db: DbSession) -> dict:
    query = select(TgFlow).where(TgFlow.workspace_id == access.workspace.id)
    using = select(TgBot.flow_id, func.count()).where(TgBot.workspace_id == access.workspace.id)
    if not admin_view():
        query = query.where(TgFlow.hidden_by_admin.is_(False))
        using = using.where(TgBot.hidden_by_admin.is_(False))
    flows = list(await db.scalars(query.order_by(TgFlow.created_at)))
    usage = dict((await db.execute(using.group_by(TgBot.flow_id))).all())
    shared = []
    link = await partner_link(db, access.workspace.owner_id)
    if accepted(link):
        chief_workspace = await owner_workspace(db, link.chief_user_id)
        if chief_workspace is not None:
            # Name only: the chief's funnel content is never sent to a partner.
            shared = [
                {"id": str(f.id), "name": f.name, "shared_from_chief": True}
                for f in await db.scalars(
                    select(TgFlow).where(TgFlow.workspace_id == chief_workspace.id, TgFlow.shared.is_(True)).order_by(TgFlow.name)
                )
                if await flow_offered_to(db, f, access.workspace.owner_id)
            ]
    received = {f.id for f in flows if await _is_received_copy(db, f)}
    return {"flows": [_flow_out(f, int(usage.get(f.id, 0)), f.id in received) for f in flows], "shared_flows": shared}


class ImportCode(BaseModel):
    code: Annotated[str, Field(min_length=10, max_length=300)]


async def _exportable(db, flow_id: uuid.UUID, access) -> TgFlow:
    """Only funnels of this operation; never a copy of a chief's shared funnel."""
    return await _readable(db, flow_id, access)


def _download(data: dict, name: str) -> Response:
    safe = "".join(c for c in name if c.isalnum() or c in " _-").strip().replace(" ", "-") or "funil"
    return Response(
        portable.dumps(data), media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{safe}.flashpost.json"', "Cache-Control": "no-store"},
    )


@router.get("/flows/{flow_id}/export")
async def export_flow(flow_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> Response:
    flow = await _exportable(db, flow_id, access)
    return _download(await portable.export_flow(db, flow), flow.name)


@router.post("/flows/{flow_id}/import-code", dependencies=csrf)
async def flow_import_code(flow_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    flow = await _exportable(db, flow_id, access)
    code = await portable.make_code(db, flow)
    await db.commit()
    return {"code": code, "valid_days": portable.CODE_TTL_SECONDS // 86400}


@router.post("/flows/import", status_code=201, dependencies=csrf)
async def import_flow(request: Request, access: OwnerAccess, db: DbSession) -> dict:
    try:
        data = json.loads(await request.body())
    except ValueError:
        raise HTTPException(status_code=422, detail="Arquivo inválido.") from None
    flow = await portable.import_flow(db, data, access.workspace.id)
    await db.commit()
    await db.refresh(flow)
    return _flow_out(flow)


@router.post("/flows/import-code", status_code=201, dependencies=csrf)
async def import_flow_code(payload: ImportCode, access: OwnerAccess, db: DbSession) -> dict:
    flow = await portable.import_from_code(db, payload.code, access.workspace.id)
    await db.commit()
    await db.refresh(flow)
    return _flow_out(flow)


# ------------------------------------------------ Funil Frankenstein
# Pick the upsell steps that sell the most across every funnel and assemble a new funnel
# from them. Each chosen step is copied whole (price, media, copy, delivery) and made
# self-contained, so the new funnel is a normal, editable draft.


class FrankensteinStep(BaseModel):
    flow_id: uuid.UUID
    index: Annotated[int, Field(ge=0, le=19)]


class FrankensteinCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)] = "Funil Frankenstein"
    steps: Annotated[list[FrankensteinStep], Field(min_length=1, max_length=20)]


def _upsell_offer_index(offer_id: str | None) -> int | None:
    """Upsell orders carry ``offer_id = f"up{index}"`` (0-based position in ``upsells``)."""
    if offer_id and offer_id.startswith("up") and offer_id[2:].isdigit():
        return int(offer_id[2:])
    return None


@router.get("/flows/frankenstein/steps")
async def frankenstein_steps(
    access: OwnerAccess, db: DbSession, period: AnalyticsPeriod = "30d",
    start_date: date | None = None, end_date: date | None = None,
) -> dict:
    """Every upsell step of the operation's own funnels, ranked by what it sold in the
    period, so the owner can build a new funnel from the best-converting steps."""
    start, end = period_bounds(period, start_date, end_date, utc_now())
    hide = not admin_view()

    query = select(TgFlow).where(TgFlow.workspace_id == access.workspace.id)
    if hide:
        query = query.where(TgFlow.hidden_by_admin.is_(False))
    # Only the operation's own funnels (never a copy received from a chief).
    flows = [f for f in await db.scalars(query.order_by(TgFlow.created_at)) if f.template_flow_id is None]

    def window(column):
        return [c for c in ((column >= start) if start else None, (column < end) if end else None) if c is not None]

    metrics: dict[tuple[uuid.UUID, int], dict] = {}

    def bucket(flow_id, index) -> dict:
        return metrics.setdefault((flow_id, index), {"pix": 0, "paid": 0, "revenue": Decimal("0.00")})

    for flow_id, offer_id, total in await db.execute(
        select(TgOrder.flow_id, TgOrder.offer_id, func.count(TgOrder.id))
        .where(TgOrder.workspace_id == access.workspace.id, TgOrder.kind == "upsell", *window(TgOrder.created_at))
        .group_by(TgOrder.flow_id, TgOrder.offer_id)
    ):
        index = _upsell_offer_index(offer_id)
        if flow_id is not None and index is not None:
            bucket(flow_id, index)["pix"] += total
    for flow_id, offer_id, total, amount in await db.execute(
        select(TgOrder.flow_id, TgOrder.offer_id, func.count(TgOrder.id), func.coalesce(func.sum(TgOrder.amount), 0))
        .where(TgOrder.workspace_id == access.workspace.id, TgOrder.kind == "upsell", TgOrder.status == "paid", *window(TgOrder.paid_at))
        .group_by(TgOrder.flow_id, TgOrder.offer_id)
    ):
        index = _upsell_offer_index(offer_id)
        if flow_id is not None and index is not None:
            item = bucket(flow_id, index)
            item["paid"] += total
            item["revenue"] += Decimal(str(amount or 0))

    steps = []
    for flow in flows:
        try:
            definition = FlowDefinition.model_validate(flow.definition)
        except ValidationError:
            continue
        for index, step in enumerate(definition.upsells):
            data = metrics.get((flow.id, index), {"pix": 0, "paid": 0, "revenue": Decimal("0.00")})
            steps.append({
                "flow_id": str(flow.id),
                "flow_name": flow.name,
                "index": index,
                "name": step.name,
                "price": str(step.price),
                "pix": data["pix"],
                "paid": data["paid"],
                "revenue": float(data["revenue"]),
                "conversion": round(data["paid"] / data["pix"] * 100, 1) if data["pix"] else None,
                "has_media": bool(step.media_ids),
            })
    # Best sellers first: revenue, then paid sales, then Pix generated.
    steps.sort(key=lambda s: (s["revenue"], s["paid"], s["pix"]), reverse=True)
    return {"period_label": period_label(start, end), "steps": steps}


@router.post("/flows/frankenstein", status_code=201, dependencies=csrf)
async def create_frankenstein(payload: FrankensteinCreate, access: OwnerAccess, db: DbSession) -> dict:
    wanted = {step.flow_id for step in payload.steps}
    flows = {
        flow.id: flow
        for flow in await db.scalars(
            select(TgFlow).where(TgFlow.id.in_(wanted), TgFlow.workspace_id == access.workspace.id)
        )
    }
    definitions: dict[uuid.UUID, FlowDefinition] = {}
    chosen: list[UpsellStep] = []
    for ref in payload.steps:
        flow = flows.get(ref.flow_id)
        if flow is None:
            raise HTTPException(status_code=404, detail="Um dos funis escolhidos não existe mais.")
        definition = definitions.get(ref.flow_id)
        if definition is None:
            try:
                definition = FlowDefinition.model_validate(flow.definition)
            except ValidationError:
                raise HTTPException(status_code=422, detail=f'O funil "{flow.name}" está inválido e não pode ser reaproveitado.') from None
            definitions[ref.flow_id] = definition
        if ref.index >= len(definition.upsells):
            raise HTTPException(status_code=422, detail=f'Uma etapa escolhida do funil "{flow.name}" não existe mais.')
        step = definition.upsells[ref.index].model_copy(deep=True)
        # Self-contained: bake in the source funnel's default delivery when the step relied on it,
        # so the new funnel doesn't need that funnel's default delivery to be valid.
        if step.delivery is None and definition.default_delivery is not None:
            step.delivery = definition.default_delivery.model_copy(deep=True)
        chosen.append(step)

    definition = default_flow()
    definition.upsells = chosen
    try:
        definition = FlowDefinition.model_validate(definition.model_dump(mode="json"))
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HTTPException(status_code=422, detail=f"Não foi possível montar o funil: {first.get('msg')}") from None

    flow = TgFlow(workspace_id=access.workspace.id, name=payload.name.strip(), definition=definition.model_dump(mode="json"))
    db.add(flow)
    await db.flush()
    from app.partners import service as partner_service

    await partner_service.notify_admins_partner_activity(
        db, access.membership.user_id, f'montou o funil Frankenstein "{flow.name}"', "/bot/funis"
    )
    await db.commit()
    await db.refresh(flow)
    return _flow_out(flow)


# ---------------------------------------------------------------- A/B tests


class AbTestCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    bot_id: uuid.UUID
    flow_a_id: uuid.UUID
    flow_b_id: uuid.UUID
    weight_a: Annotated[int, Field(ge=1, le=99)] = 50


class AbTestUpdate(BaseModel):
    weight_a: Annotated[int, Field(ge=1, le=99)]


async def _ab_out(db, test: TgAbTest, *, with_results: bool = True) -> dict:
    flow_a = await db.get(TgFlow, test.flow_a_id)
    flow_b = await db.get(TgFlow, test.flow_b_id)
    bot = await db.get(TgBot, test.bot_id)
    out = {
        "id": str(test.id),
        "name": test.name,
        "bot_id": str(test.bot_id),
        "bot_username": bot.username if bot else None,
        "status": test.status,
        "weight_a": test.weight_a,
        "flow_a": {"id": str(test.flow_a_id), "name": flow_a.name if flow_a else "—"},
        "flow_b": {"id": str(test.flow_b_id), "name": flow_b.name if flow_b else "—"},
        "created_at": test.created_at.isoformat() if test.created_at else None,
        "stopped_at": test.stopped_at.isoformat() if test.stopped_at else None,
    }
    if with_results and bot is not None:
        out["results"] = await ab_tests.results(db, bot, test)
    return out


@router.get("/ab-tests")
async def list_ab_tests(access: OwnerAccess, db: DbSession) -> dict:
    """Every A/B test of this operation (active and stopped), newest first, with live metrics."""
    rows = await db.scalars(
        select(TgAbTest).where(TgAbTest.workspace_id == access.workspace.id).order_by(TgAbTest.created_at.desc())
    )
    tests = [await _ab_out(db, test) for test in rows]
    return {"tests": tests}


@router.post("/ab-tests", status_code=201, dependencies=csrf)
async def create_ab_test(payload: AbTestCreate, access: OwnerAccess, db: DbSession) -> dict:
    if payload.flow_a_id == payload.flow_b_id:
        raise HTTPException(status_code=422, detail="As duas versões precisam ser funis diferentes.")
    bot = await _owned(db, TgBot, payload.bot_id, access)
    # Both variants must be this operation's own funnels (their media live in this workspace).
    flow_a = await _owned(db, TgFlow, payload.flow_a_id, access)
    flow_b = await _owned(db, TgFlow, payload.flow_b_id, access)
    test = TgAbTest(
        workspace_id=access.workspace.id, bot_id=bot.id, name=payload.name.strip(),
        flow_a_id=flow_a.id, flow_b_id=flow_b.id, weight_a=payload.weight_a,
    )
    db.add(test)
    await db.flush()
    # The A/B test takes over how the bot picks a funnel; a folder would collide with it.
    bot.folder_id = None
    bot.ab_test_id = test.id
    await db.commit()
    await db.refresh(test)
    return await _ab_out(db, test)


@router.get("/ab-tests/{test_id}")
async def get_ab_test(test_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    test = await _owned(db, TgAbTest, test_id, access)
    return await _ab_out(db, test)


@router.patch("/ab-tests/{test_id}", dependencies=csrf)
async def update_ab_test(test_id: uuid.UUID, payload: AbTestUpdate, access: OwnerAccess, db: DbSession) -> dict:
    test = await _owned(db, TgAbTest, test_id, access)
    test.weight_a = payload.weight_a  # applies to leads drawn from now on
    await db.commit()
    await db.refresh(test)
    return await _ab_out(db, test)


@router.post("/ab-tests/{test_id}/stop", dependencies=csrf)
async def stop_ab_test(test_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    test = await _owned(db, TgAbTest, test_id, access)
    if test.status == "active":
        test.status = "stopped"
        test.stopped_at = engine.utcnow()
    # The bot falls back to its single funnel (``flow_id``); leads keep the variant they were given.
    await db.execute(update(TgBot).where(TgBot.ab_test_id == test.id).values(ab_test_id=None))
    await db.commit()
    await db.refresh(test)
    return await _ab_out(db, test)


@router.delete("/ab-tests/{test_id}", status_code=204, dependencies=csrf)
async def delete_ab_test(test_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> None:
    test = await _owned(db, TgAbTest, test_id, access)
    await db.execute(update(TgBot).where(TgBot.ab_test_id == test.id).values(ab_test_id=None))
    await db.delete(test)
    await db.commit()


@router.get("/stats")
async def bot_stats(
    access: OwnerAccess, db: DbSession, period: AnalyticsPeriod = "today",
    start_date: date | None = None, end_date: date | None = None,
) -> dict:
    zone = await user_time_zone(db, access.workspace.id, access.membership.user_id)
    start, end = period_bounds(period, start_date, end_date, utc_now(), zone)
    if start is None or end is None:
        raise HTTPException(status_code=422, detail="Escolha um período limitado para o painel.")
    _is_affiliate = await partner_link(db, access.membership.user_id) is not None
    data = await conversion_stats(db, access.workspace.id, start, end, zone, hide=not admin_view(), is_affiliate=_is_affiliate)
    data["period_label"] = period_label(start, end, zone)
    data["time_zone"] = zone.key
    # Partner commissions use the same local calendar as the daily revenue series.

    per_day: dict[str, Decimal] = {}
    for paid_at, amount in await db.execute(
        select(TgOrder.paid_at, TgOrder.split_amount).where(
            TgOrder.split_chief_user_id == access.workspace.owner_id, TgOrder.status == "paid",
            TgOrder.split_amount.is_not(None), TgOrder.paid_at >= start, TgOrder.paid_at < end,
            *(() if admin_view() else (not_hidden_bot(TgOrder.bot_id, seller=False),)),
        )
    ):
        moment = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
        day = moment.astimezone(zone).date().isoformat()
        per_day[day] = per_day.get(day, Decimal("0")) + Decimal(amount)
    for point in data.get("series", []):
        point["commission"] = float(per_day.get(point["date"], Decimal("0")))
    data["totals"]["commission"] = float(sum(per_day.values(), Decimal("0")))
    return data


@router.get("/stats/hourly")
async def bot_stats_hourly(
    access: OwnerAccess, db: DbSession, period: AnalyticsPeriod = "today",
    start_date: date | None = None, end_date: date | None = None,
) -> dict:
    """Sales grouped by hour-of-day (Brazil timezone) in the requested period."""
    zone = await user_time_zone(db, access.workspace.id, access.membership.user_id)
    start, end = period_bounds(period, start_date, end_date, utc_now(), zone)
    if start is None or end is None:
        return {"rows": []}
    rows = (
        await db.execute(
            select(TgOrder.paid_at, TgOrder.amount).where(
                TgOrder.workspace_id == access.workspace.id,
                TgOrder.status == "paid",
                TgOrder.paid_at >= start,
                TgOrder.paid_at < end,
                *(() if admin_view() else (not_hidden_bot(TgOrder.bot_id),)),
            )
        )
    ).all()
    buckets: dict[int, dict] = {}
    for paid_at, amount in rows:
        moment = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
        hour = moment.astimezone(zone).hour
        b = buckets.setdefault(hour, {"hour": hour, "sales": 0, "revenue": 0.0})
        b["sales"] += 1
        b["revenue"] = round(b["revenue"] + float(amount or 0), 2)
    return {"rows": sorted(buckets.values(), key=lambda r: r["hour"])}


@router.get("/sales/recent")
async def bot_sales_recent(
    access: OwnerAccess, db: DbSession, limit: int = Query(default=8, ge=1, le=50),
) -> dict:
    """Most recent paid orders for the workspace dashboard."""
    rows = (
        await db.execute(
            select(TgOrder.id, TgOrder.offer_name, TgOrder.amount, TgOrder.payer_name, TgOrder.paid_at).where(
                TgOrder.workspace_id == access.workspace.id,
                TgOrder.status == "paid",
                TgOrder.paid_at.is_not(None),
                *(() if admin_view() else (not_hidden_bot(TgOrder.bot_id),)),
            ).order_by(TgOrder.paid_at.desc()).limit(limit)
        )
    ).all()
    return {
        "rows": [
            {
                "id": str(order_id),
                "plan_name": offer_name or "",
                "amount": float(amount or 0),
                "payer_name": payer_name,
                "created_at": paid_at.isoformat() if paid_at else "",
            }
            for order_id, offer_name, amount, payer_name, paid_at in rows
        ]
    }


@router.get("/analytics")
async def bot_analytics(
    access: OwnerAccess, db: DbSession, period: AnalyticsPeriod = "today",
    start_date: date | None = None, end_date: date | None = None,
) -> dict:
    """Análises: which funnels and which plans sold most in the period."""
    from app.bots.stats import flows_ranking, plans_ranking

    zone = await user_time_zone(db, access.workspace.id, access.membership.user_id)
    start, end = period_bounds(period, start_date, end_date, utc_now(), zone)
    if start is None or end is None:
        raise HTTPException(status_code=422, detail="Escolha um período limitado.")
    hide = not admin_view()
    is_aff = await partner_link(db, access.membership.user_id) is not None
    return {
        "period_label": period_label(start, end, zone),
        "funis": await flows_ranking(db, access.workspace.id, start, end, zone, hide=hide, is_affiliate=is_aff),
        "planos": await plans_ranking(db, access.workspace.id, start, end, hide=hide),
    }


@router.get("/analytics/full")
async def bot_analytics_full(
    access: OwnerAccess, db: DbSession, period: AnalyticsPeriod = "today",
    start_date: date | None = None, end_date: date | None = None,
    bot_id: uuid.UUID | None = None, flow_id: uuid.UUID | None = None,
    plan: str | None = Query(default=None, max_length=120),
) -> dict:
    """Análises completas: what sells and what doesn't, filtered by bot, funnel and plan."""
    from app.bots.analytics_full import full_analytics

    zone = await user_time_zone(db, access.workspace.id, access.membership.user_id)
    start, end = period_bounds(period, start_date, end_date, utc_now(), zone)
    if start is None or end is None:
        raise HTTPException(status_code=422, detail="Escolha um período limitado.")
    data = await full_analytics(
        db, access.workspace.id, start, end, zone, bot_id=bot_id, flow_id=flow_id,
        plan=(plan or "").strip() or None, hide=not admin_view(),
    )
    data["period_label"] = period_label(start, end, zone)
    return data


@router.get("/analytics/ltv")
async def bot_analytics_ltv(
    access: OwnerAccess, db: DbSession, period: AnalyticsPeriod = "30d",
    start_date: date | None = None, end_date: date | None = None,
    bot_id: uuid.UUID | None = None, flow_id: uuid.UUID | None = None,
) -> dict:
    """LTV do lead: quanto a safra de leads do período rende ao longo da vida inteira
    (plano + upsell + downsell + remarketing), além do valor da primeira venda."""
    from app.bots.ltv import lead_ltv

    zone = await user_time_zone(db, access.workspace.id, access.membership.user_id)
    start, end = period_bounds(period, start_date, end_date, utc_now(), zone)
    if start is None or end is None:
        raise HTTPException(status_code=422, detail="Escolha um período limitado.")
    data = await lead_ltv(
        db, access.workspace.id, start, end, zone, bot_id=bot_id, flow_id=flow_id, hide=not admin_view(),
    )
    data["period_label"] = period_label(start, end, zone)
    return data


@router.get("/activity")
async def bot_activity(access: OwnerAccess, user: AuthenticatedUser, db: DbSession, limit: int = Query(30, ge=1, le=100)) -> dict:
    """Live log of the operation: new leads, Pix generated and approved sales."""
    is_affiliate = await partner_link(db, user.id) is not None
    chief_id = None if is_affiliate else access.workspace.owner_id
    return {"items": await recent_activity(db, access.workspace.id, limit, hide=not admin_view(), is_affiliate=is_affiliate, chief_user_id=chief_id)}


@router.get("/partners-ranking")
async def partners_ranking(
    access: OwnerAccess, user: AuthenticatedUser, db: DbSession, period: AnalyticsPeriod = "30d",
    start_date: date | None = None, end_date: date | None = None,
) -> dict:
    """Revenue ranking of the chief and their partners. Only positions go out:
    nobody sees how much another member billed (not even the chief)."""
    zone = await user_time_zone(db, access.workspace.id, user.id)
    start, end = period_bounds(period, start_date, end_date, utc_now(), zone)
    if start is None or end is None:
        raise HTTPException(status_code=422, detail="Escolha um período limitado para o ranking.")
    data = await partners_ranking_of(db, user.id, start, end)
    data["period_label"] = period_label(start, end, zone)
    return data


@router.post("/flows", status_code=201, dependencies=csrf)
async def create_flow(payload: FlowCreate, access: OwnerAccess, db: DbSession) -> dict:
    definition = _validate_definition(payload.definition) if payload.definition else default_flow()
    flow = TgFlow(workspace_id=access.workspace.id, name=payload.name.strip(), definition=definition.model_dump(mode="json"))
    db.add(flow)
    await db.flush()
    from app.partners import service as partner_service

    await partner_service.notify_admins_partner_activity(
        db, access.membership.user_id, f'criou o funil "{flow.name}"', "/bot/funis"
    )
    await db.commit()
    return _flow_out(flow)


@router.get("/flows/{flow_id}")
async def get_flow(flow_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    return _flow_out(await _readable(db, flow_id, access))


@router.get("/flows/{flow_id}/summary")
async def flow_summary(flow_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    """Leads, active VIPs and revenue of one flow (all time), like the editor's header card."""
    flow = await _owned(db, TgFlow, flow_id, access)
    seller = () if admin_view() else (TgLead.seller_hidden.is_(False),)
    leads = await db.scalar(select(func.count(TgLead.id)).where(TgLead.flow_id == flow.id, *seller))
    vips = await db.scalar(
        select(func.count(func.distinct(TgSubscription.lead_id)))
        .join(TgLead, TgLead.id == TgSubscription.lead_id)
        .where(TgLead.flow_id == flow.id, TgSubscription.status == "active")
    )
    revenue = await db.scalar(
        select(func.coalesce(func.sum(TgOrder.amount), 0)).where(TgOrder.flow_id == flow.id, TgOrder.status == "paid")
    )
    return {"leads": int(leads or 0), "vips": int(vips or 0), "revenue": f"{Decimal(revenue or 0):.2f}"}


@router.put("/flows/{flow_id}", dependencies=csrf)
async def save_flow(flow_id: uuid.UUID, payload: FlowUpdate, access: OwnerAccess, db: DbSession) -> dict:
    flow = await _readable(db, flow_id, access)
    definition = _validate_definition(payload.definition)
    media_ids = definition.media_ids()
    if media_ids:
        found = set(await db.scalars(
            select(TgMedia.id).where(TgMedia.id.in_(media_ids), TgMedia.workspace_id == access.workspace.id)
        ))
        if found != media_ids:
            raise HTTPException(status_code=422, detail="Alguma mídia do fluxo não existe mais. Envie de novo.")
    flow.name = payload.name.strip()
    flow.definition = definition.model_dump(mode="json")
    flow.version += 1
    await _notify_template_change(db, flow, access.workspace.id)
    if media_ids:  # new files go to each bot's cache chat before the first lead asks
        for bot in await db.scalars(select(TgBot).where(TgBot.flow_id == flow.id, TgBot.cache_chat_id.is_not(None))):
            await _schedule_cache_warm(db, bot)
    await db.commit()
    engine.invalidate_flow(flow.id)  # the hot path caches definitions in-process; show edits at once
    await db.refresh(flow)  # updated_at is set by the database (onupdate)
    return _flow_out(flow)


async def _notify_template_change(db, flow: TgFlow, workspace_id: uuid.UUID) -> None:
    """A partner changed their copy of a shared funnel: tell the chief (at most hourly).
    The chief's original is never touched."""
    if flow.template_flow_id is None:
        return
    now = engine.utcnow()
    last = flow.customized_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    flow.customized_at = now
    if last is not None and now - last < timedelta(hours=1):
        return
    template = await db.get(TgFlow, flow.template_flow_id)
    if template is None or template.workspace_id == workspace_id:
        return
    chief_workspace = await db.get(Workspace, template.workspace_id)
    partner_workspace = await db.get(Workspace, workspace_id)
    partner = await db.get(User, partner_workspace.owner_id) if partner_workspace else None
    if chief_workspace is None or partner is None:
        return
    await notify_user(
        db, chief_workspace.owner_id, "partner-flow-changed", "Sócio alterou um funil",
        f"{partner.full_name} personalizou a cópia do funil “{template.name}”. O seu original não mudou.", "/feature/affiliates",
    )


@router.post("/flows/{flow_id}/duplicate", status_code=201, dependencies=csrf)
async def duplicate_flow(flow_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    source = await _readable(db, flow_id, access)
    flow = TgFlow(workspace_id=access.workspace.id, name=f"{source.name} (cópia)"[:120], definition=source.definition)
    db.add(flow)
    await db.commit()
    return _flow_out(flow)


@router.delete("/flows/{flow_id}", status_code=204, dependencies=csrf)
async def delete_flow(flow_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> None:
    flow = await _owned(db, TgFlow, flow_id, access)
    # Explicit unlink: the FK's SET NULL is not enforced on every backend (e.g. SQLite).
    for model in (TgBot, TgLead, TgOrder):
        await db.execute(update(model).where(model.flow_id == flow.id).values(flow_id=None))
    await db.execute(delete(TgCampaign).where(TgCampaign.flow_id == flow.id))
    await db.delete(flow)
    await db.commit()


# ---------------------------------------------------------------- translate preview


class _TranslatePreviewIn(BaseModel):
    texts: list[str]
    target: str  # 2-letter lang code, e.g. "en", "fr"


@router.post("/translate-preview", dependencies=csrf)
async def translate_preview(_access: OwnerAccess, body: _TranslatePreviewIn) -> dict:
    import asyncio
    if not translate_svc.configured():
        return {"texts": body.texts}
    target = translate_svc.lang_of(body.target) or body.target
    results = await asyncio.gather(*[translate_svc.translate(t, target) for t in body.texts])
    return {"texts": list(results)}


# ---------------------------------------------------------------- media


def _media_out(media: TgMedia) -> dict:
    return {
        "id": str(media.id), "kind": media.kind, "file_name": media.file_name,
        "content_type": media.content_type, "size_bytes": media.size_bytes,
    }


@router.get("/media/list")
async def list_media(access: OwnerAccess, db: DbSession) -> dict:
    rows = await db.scalars(
        select(TgMedia).where(TgMedia.workspace_id == access.workspace.id, TgMedia.locked.is_(False)).order_by(TgMedia.created_at.desc())
    )
    return {"media": [_media_out(m) for m in rows]}


@router.get("/media/{media_id}/preview")
async def preview_media(media_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    from app.instagram.storage import SupabaseStorage, get_storage

    media = await _owned(db, TgMedia, media_id, access)
    if media.locked:
        raise HTTPException(status_code=403, detail="Mídia protegida do seu sócio: não pode ser vista nem baixada.")
    try:
        url = await get_storage().create_signed_url(media.storage_path)
    except Exception:
        raise HTTPException(status_code=502, detail="Prévia indisponível.") from None
    return {"url": url}


@router.post("/media", status_code=201, dependencies=csrf)
async def upload_media(
    request: Request, access: OwnerAccess, db: DbSession,
    filename: str = Query(min_length=1, max_length=255),
) -> dict:
    from app.instagram.storage import SupabaseStorage, SupabaseStorageError, get_storage

    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type in ("video/quicktime", "video/x-m4v"):
        # iPhone .MOV: the same ISO container as MP4; saved and sent to Telegram as MP4
        content_type = "video/mp4"
        filename = PurePosixPath(filename.replace("\\", "/")).stem + ".mp4"
    kind_limit = MEDIA_TYPES.get(content_type)
    if kind_limit is None:
        raise HTTPException(status_code=415, detail="Envie JPG, PNG, WEBP, MP4, MOV, OGG, MP3 ou M4A.")
    kind, limit = kind_limit
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail=f"Arquivo maior que {limit // (1024 * 1024)} MB.")
        chunks.append(chunk)
    if not size:
        raise HTTPException(status_code=400, detail="Arquivo vazio.")
    content = b"".join(chunks)
    signatures = {
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
        "image/png": content.startswith(b"\x89PNG"),
        "image/webp": content[:4] == b"RIFF" and content[8:12] == b"WEBP",
        "video/mp4": content[4:8] == b"ftyp",
        "audio/mp4": content[4:8] == b"ftyp",
        "audio/ogg": content.startswith(b"OggS"),
        "audio/mpeg": content.startswith(b"ID3") or content[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"),
    }
    if not signatures[content_type]:
        raise HTTPException(status_code=415, detail="O conteúdo do arquivo não corresponde ao tipo.")
    safe = PurePosixPath(filename.replace("\\", "/")).name.strip()[:200] or "arquivo"
    media_id = uuid.uuid4()
    # Chave do Storage sem "#"/espaços (Supabase rejeita com 400); o nome
    # original fica em file_name só pra exibição.
    path = f"{access.workspace.id}/bots/{media_id}/{SupabaseStorage.safe_object_name(safe)}"
    try:
        await get_storage().upload(path, content, content_type)
    except (RuntimeError, SupabaseStorageError, httpx.HTTPError) as exc:
        logger.error("Bot media upload failed (%s).", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Não foi possível salvar o arquivo.") from None
    media = TgMedia(
        id=media_id, workspace_id=access.workspace.id, kind=kind, file_name=safe,
        content_type=content_type, size_bytes=size, storage_path=path, file_ids={},
    )
    db.add(media)
    await db.commit()
    return _media_out(media)


@router.delete("/media/{media_id}", status_code=204, dependencies=csrf)
async def delete_media(media_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> None:
    media = await _owned(db, TgMedia, media_id, access)
    flows = await db.scalars(select(TgFlow).where(TgFlow.workspace_id == access.workspace.id))
    if any(media_id in FlowDefinition.model_validate(f.definition).media_ids() for f in flows):
        raise HTTPException(status_code=409, detail="Esta mídia está em uso em um fluxo.")
    await db.delete(media)
    await db.commit()


# ---------------------------------------------------------------- live chat (conversations)

# Telegram file_path extension -> content type for previewing a lead's incoming media.
_INBOUND_TYPES = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif",
    "mp4": "video/mp4", "mov": "video/mp4", "webm": "video/webm",
    "oga": "audio/ogg", "ogg": "audio/ogg", "opus": "audio/ogg", "mp3": "audio/mpeg", "m4a": "audio/mp4",
}
_KIND_LABEL = {
    "photo": "🖼 Imagem", "video": "🎞 Vídeo", "voice": "🎤 Áudio", "audio": "🎵 Áudio",
    "video_note": "🎥 Vídeo", "document": "📎 Arquivo", "sticker": "🌟 Figurinha", "other": "📎 Mídia",
}


class ReplyPayload(BaseModel):
    text: Annotated[str | None, Field(default=None, max_length=4000)] = None
    media_id: uuid.UUID | None = None


async def _owned_lead(db, lead_id: uuid.UUID, access) -> TgLead:
    lead = await db.get(TgLead, lead_id)
    if lead is None or lead.workspace_id != access.workspace.id:
        raise HTTPException(status_code=404, detail="Lead não encontrado.")
    if lead.seller_hidden and not admin_view():
        raise HTTPException(status_code=404, detail="Lead não encontrado.")
    return lead


def _msg_preview(msg: TgMessage | None) -> str:
    if msg is None:
        return ""
    if msg.kind == "text":
        return (msg.text or "")[:120]
    tag = _KIND_LABEL.get(msg.kind, "📎 Mídia")
    return f"{tag} · {msg.text[:80]}" if msg.text else tag


def _message_out(msg: TgMessage) -> dict:
    return {
        "id": str(msg.id),
        "direction": msg.direction,
        "kind": msg.kind,
        "text": msg.text,
        "from_operator": msg.sent_by_user_id is not None,
        "has_media": bool(msg.tg_file_id or msg.media_id),
        "media_id": str(msg.media_id) if msg.media_id else None,  # outbound panel media (preview via /media/{id}/preview)
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


@router.get("/conversations")
async def list_conversations(
    access: OwnerAccess, db: DbSession,
    q: str = Query("", max_length=64),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict:
    """Leads with a conversation, most recently active first."""
    seller = () if admin_view() else (TgLead.seller_hidden.is_(False),)
    latest = (
        select(TgMessage.lead_id, func.max(TgMessage.created_at).label("ts"))
        .where(TgMessage.workspace_id == access.workspace.id)
        .group_by(TgMessage.lead_id)
        .subquery()
    )
    query = (
        select(TgLead, TgBot.username, latest.c.ts)
        .join(latest, latest.c.lead_id == TgLead.id)
        .join(TgBot, TgBot.id == TgLead.bot_id)
        .where(TgLead.workspace_id == access.workspace.id, *seller)
    )
    if not admin_view():
        query = query.where(TgBot.hidden_by_admin.is_(False))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(TgLead.first_name.ilike(like), TgLead.username.ilike(like)))
    rows = (await db.execute(query.order_by(latest.c.ts.desc()).limit(limit).offset(offset))).all()
    conversations = []
    for lead, username, ts in rows:
        last = await db.scalar(
            select(TgMessage).where(TgMessage.lead_id == lead.id).order_by(TgMessage.created_at.desc()).limit(1)
        )
        conversations.append({
            "lead_id": str(lead.id),
            "name": lead.first_name or "Lead",
            "username": lead.username,
            "bot": username,
            "unread": lead.unread_count or 0,
            "blocked": lead.blocked_bot,
            "last_at": ts.isoformat() if ts else None,
            "last_preview": _msg_preview(last),
        })
    return {"conversations": conversations}


@router.get("/conversations/{lead_id}")
async def get_conversation(
    lead_id: uuid.UUID, access: OwnerAccess, user: AuthenticatedUser, db: DbSession, limit: int = Query(200, ge=1, le=500),
) -> dict:
    lead = await _owned_lead(db, lead_id, access)
    is_affiliate = await partner_link(db, user.id) is not None
    # Check if this lead's plan sale went 100% to the owner via cycle rule
    is_cycle_owner_lead = False
    if is_affiliate:
        cycle_sale = await db.scalar(
            select(TgOrder.id).where(
                TgOrder.lead_id == lead.id,
                TgOrder.status == "paid",
                TgOrder.split_percent.is_(None),
                TgOrder.split_chief_user_id.is_not(None),
            )
        )
        is_cycle_owner_lead = cycle_sale is not None
    bot = await db.get(TgBot, lead.bot_id)
    if is_cycle_owner_lead:
        # Sócio view: show the affiliate's own normal orders (split_percent IS NOT NULL) with real
        # data, hide all cycle-owner orders (split_percent IS NULL AND split_chief_user_id IS NOT NULL).
        # Messages are shown only up to the first cycle-owner Pix creation; after that it's "blocked".
        all_orders = list(await db.scalars(
            select(TgOrder).where(TgOrder.lead_id == lead.id).order_by(TgOrder.created_at.asc())
        ))
        normal_orders = [o for o in all_orders if o.split_percent is not None]
        cycle_orders = [o for o in all_orders if o.split_percent is None and o.split_chief_user_id is not None]
        first_cycle_at = cycle_orders[0].created_at if cycle_orders else None
        if first_cycle_at is not None:
            msg_rows = list(await db.scalars(
                select(TgMessage).where(
                    TgMessage.lead_id == lead.id,
                    TgMessage.created_at <= first_cycle_at,
                ).order_by(TgMessage.created_at.asc(), TgMessage.id.asc()).limit(limit)
            ))
        else:
            msg_rows = []
        pix_count = sum(1 for o in normal_orders if o.pix_copy_paste or o.status != "pending" or o.gateway_transaction_id)
        paid_count = sum(1 for o in normal_orders if o.status == "paid")
        return {
            "lead": {
                "id": str(lead.id),
                "name": lead.first_name or "Lead",
                "username": lead.username,
                "bot": bot.username if bot else None,
                "blocked": True,
                "stage": lead.stage,
            },
            "orders": [
                {
                    "id": str(o.id),
                    "kind": o.kind,
                    "name": o.offer_name,
                    "amount": str(o.amount),
                    "status": o.status,
                    "pix": o.pix_copy_paste if o.status == "pending" else None,
                    "created_at": o.created_at.isoformat() if o.created_at else None,
                    "paid_at": o.paid_at.isoformat() if o.paid_at else None,
                }
                for o in normal_orders
            ],
            "pix_generated": pix_count,
            "pix_paid": paid_count,
            "messages": [_message_out(m) for m in msg_rows],
        }
    rows = list(await db.scalars(
        select(TgMessage).where(TgMessage.lead_id == lead.id).order_by(TgMessage.created_at.desc(), TgMessage.id.desc()).limit(limit)
    ))
    rows.reverse()  # oldest first for display
    orders = list(await db.scalars(
        select(TgOrder).where(TgOrder.lead_id == lead.id).order_by(TgOrder.created_at.desc()).limit(20)
    ))
    pix_count = sum(1 for o in orders if o.pix_copy_paste or o.status != "pending" or o.gateway_transaction_id)
    paid_count = sum(1 for o in orders if o.status == "paid")
    return {
        "lead": {
            "id": str(lead.id),
            "name": lead.first_name or "Lead",
            "username": lead.username,
            "bot": bot.username if bot else None,
            "blocked": lead.blocked_bot,
            "stage": lead.stage,
        },
        "orders": [
            {
                "id": str(o.id),
                "kind": o.kind,
                "name": o.offer_name,
                "amount": str(o.amount),
                "status": o.status,
                # The PIX copy-and-paste is only useful while it can still be paid.
                "pix": o.pix_copy_paste if o.status == "pending" else None,
                "created_at": o.created_at.isoformat() if o.created_at else None,
                "paid_at": o.paid_at.isoformat() if o.paid_at else None,
            }
            for o in orders
        ],
        "pix_generated": pix_count,
        "pix_paid": paid_count,
        "messages": [_message_out(m) for m in rows],
    }


@router.post("/conversations/{lead_id}/read", dependencies=csrf)
async def mark_conversation_read(lead_id: uuid.UUID, access: OwnerAccess, db: DbSession) -> dict:
    lead = await _owned_lead(db, lead_id, access)
    lead.unread_count = 0
    await db.commit()
    return {"ok": True}


@router.post("/conversations/{lead_id}/reply", dependencies=csrf)
async def reply_conversation(
    lead_id: uuid.UUID, payload: ReplyPayload, access: OwnerAccess, user: AuthenticatedUser, db: DbSession,
) -> dict:
    lead = await _owned_lead(db, lead_id, access)
    if lead.blocked_bot:
        raise HTTPException(status_code=409, detail="Este lead bloqueou o bot.")
    text = (payload.text or "").strip() or None
    media = None
    if payload.media_id is not None:
        media = await _owned(db, TgMedia, payload.media_id, access)
        if media.locked:
            raise HTTPException(status_code=403, detail="Mídia protegida do seu sócio.")
    if text is None and media is None:
        raise HTTPException(status_code=422, detail="Escreva uma mensagem ou anexe uma mídia.")
    bot = await db.get(TgBot, lead.bot_id)
    if bot is None or not bot.is_active:
        raise HTTPException(status_code=409, detail="Bot inativo.")
    try:
        await engine.send_manual_message(db, bot, lead, text=text, media=media, user_id=user.id)
    except TelegramError as exc:
        if exc.blocked:
            lead.blocked_bot = True
            await db.commit()
            raise HTTPException(status_code=409, detail="Este lead bloqueou o bot.") from None
        raise HTTPException(status_code=502, detail="Telegram indisponível, tente de novo.") from None
    await db.commit()
    return {"ok": True}


@router.get("/conversations/{lead_id}/messages/{message_id}/media")
async def conversation_media(
    lead_id: uuid.UUID, message_id: uuid.UUID, access: OwnerAccess, db: DbSession,
) -> Response:
    lead = await _owned_lead(db, lead_id, access)
    msg = await db.get(TgMessage, message_id)
    if msg is None or msg.lead_id != lead.id:
        raise HTTPException(status_code=404, detail="Mídia não encontrada.")
    cache = {"Cache-Control": "private, max-age=3600"}
    # Inbound (what the lead sent): fetched from Telegram by file id.
    if msg.tg_file_id:
        bot = await db.get(TgBot, lead.bot_id)
        if bot is None:
            raise HTTPException(status_code=404, detail="Bot não encontrado.")
        try:
            data, path = await engine.inbound_media_bytes(bot, msg.tg_file_id)
        except TelegramError:
            raise HTTPException(status_code=502, detail="Mídia indisponível.") from None
        ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
        return Response(data, media_type=_INBOUND_TYPES.get(ext, "application/octet-stream"), headers=cache)
    # Outbound funnel media (what the bot showed the lead): stored in our own storage.
    if msg.media_id:
        media = await db.get(TgMedia, msg.media_id)
        if media is None:
            raise HTTPException(status_code=404, detail="Mídia não encontrada.")
        if getattr(media, "locked", False) and not admin_view():
            raise HTTPException(status_code=403, detail="Mídia protegida do seu sócio.")
        try:
            data = await engine.load_media_bytes(media)
        except Exception:
            raise HTTPException(status_code=502, detail="Mídia indisponível.") from None
        return Response(data, media_type=media.content_type or "application/octet-stream", headers=cache)
    raise HTTPException(status_code=404, detail="Mídia não encontrada.")


# ---------------------------------------------------------------- hidden by the Super Admin


class HiddenUpdate(BaseModel):
    hidden: bool


def _require_admin_view() -> None:
    if not admin_view():
        raise HTTPException(status_code=403, detail="Só o Super Admin, dentro da conta do usuário, oculta bots e funis.")


# Rows that follow a bot when it changes operation (its orders stay where they were charged).
BOT_ROWS = (TgLead, TgGroup, TgSubscription, TgJob, TgMessage)


async def _move_bot(db, bot: TgBot, workspace_id: uuid.UUID) -> None:
    for model in BOT_ROWS:
        await db.execute(update(model).where(model.bot_id == bot.id).values(workspace_id=workspace_id))
    bot.workspace_id = workspace_id


@router.patch("/{bot_id}/hidden", dependencies=csrf)
async def hide_bot(
    bot_id: uuid.UUID, payload: HiddenUpdate, request: Request, access: OwnerAccess, user: AuthenticatedUser, db: DbSession,
) -> dict:
    """Hide: the Super Admin, inside a user's account, takes the bot over. It moves to the Super
    Admin's own operation and keeps running (with the user's funnel until the Super Admin picks
    one of their own); its sales are the platform's, 100%. The user no longer sees it.
    Show: from the Super Admin's own account, the bot goes back to the user, with no funnel."""
    if payload.hidden:
        _require_admin_view()
        bot = await _owned(db, TgBot, bot_id, access)
        admin = await db.get(User, uuid.UUID(request.session["impersonator_id"]))
        admin_workspace = await owner_workspace(db, admin.id) if admin else None
        if admin_workspace is None or admin_workspace.id == bot.workspace_id:
            raise HTTPException(status_code=409, detail="Sua operação não foi encontrada.")
        home = bot.workspace_id
        if bot.flow_id is not None:  # the user's funnel it runs disappears from their account too
            flow = await db.get(TgFlow, bot.flow_id)
            if flow is not None and flow.workspace_id == home:
                flow.hidden_by_admin = True
        await _move_bot(db, bot, admin_workspace.id)
        bot.home_workspace_id = home
        bot.hidden_by_admin = False
        await db.commit()
        return _bot_out(bot)
    bot = await db.get(TgBot, bot_id)
    if bot is None or bot.workspace_id != access.workspace.id:
        raise HTTPException(status_code=404, detail="Não encontrado.")
    if bot.home_workspace_id is not None:
        if user.platform_role != "SUPER_ADMIN":
            raise HTTPException(status_code=404, detail="Não encontrado.")
        await _move_bot(db, bot, bot.home_workspace_id)
        bot.home_workspace_id = None
    elif bot.hidden_by_admin:  # hidden before the take-over existed
        _require_admin_view()
    else:
        raise HTTPException(status_code=409, detail="Este bot não está oculto.")
    bot.hidden_by_admin = False
    bot.flow_id = None  # back to the user with no funnel
    await db.commit()
    return _bot_out(bot)


@router.patch("/flows/{flow_id}/hidden", dependencies=csrf)
async def hide_flow(flow_id: uuid.UUID, payload: HiddenUpdate, access: OwnerAccess, db: DbSession) -> dict:
    _require_admin_view()
    flow = await _owned(db, TgFlow, flow_id, access)
    flow.hidden_by_admin = payload.hidden
    await db.commit()
    return _flow_out(flow)


# ---------------------------------------------------------------- sales


@router.get("/orders/list")
async def list_orders(access: OwnerAccess, db: DbSession, limit: int = Query(50, ge=1, le=200)) -> dict:
    rows = await db.execute(
        select(TgOrder, TgLead, TgBot.username)
        .join(TgLead, TgLead.id == TgOrder.lead_id).join(TgBot, TgBot.id == TgOrder.bot_id)
        .where(TgOrder.workspace_id == access.workspace.id, *(() if admin_view() else (not_hidden_bot(TgOrder.bot_id),)))
        .order_by(TgOrder.created_at.desc()).limit(limit)
    )
    return {
        "orders": [
            {
                "id": str(o.id), "status": o.status, "plan": o.offer_name, "amount": f"{o.amount:.2f}",
                "net_amount": f"{o.net_amount:.2f}" if o.net_amount is not None else None,
                "bot": username, "lead": lead.first_name, "lead_username": lead.username,
                "lead_id": str(lead.id),
                "source": lead.source, "created_at": o.created_at.isoformat() if o.created_at else None,
                "paid_at": o.paid_at.isoformat() if o.paid_at else None,
            }
            for o, lead, username in rows.all()
        ]
    }


@router.get("/leads")
async def list_leads(
    access: OwnerAccess, db: DbSession,
    audience: str = Query("all"),
    q: str = Query("", max_length=64),
    limit: int = Query(100, ge=1, le=300),
    sort: str = Query("start"),
) -> dict:
    """Leads with their PIX status, filterable by audience, each openable in the chat.

    audience: all | paid (pagantes) | pix_unpaid (gerou e não pagou) | no_pix (não gerou).
    sort: start (by /start date, default) | last_message (by last inbound message)."""
    from app.partners.service import partner_link
    ws = access.workspace.id
    is_affiliate = not admin_view() and await partner_link(db, access.membership.user_id) is not None
    seller = () if admin_view() else (TgLead.seller_hidden.is_(False),)
    affiliate_lead = (_cycle_owner_lead_filter(),) if is_affiliate else ()
    agg = (
        select(
            TgOrder.lead_id.label("lead_id"),
            func.count().label("orders"),
            func.coalesce(func.sum(case((TgOrder.status == "paid", 1), else_=0)), 0).label("paid"),
            func.max(TgOrder.created_at).label("last_order"),
        )
        .where(TgOrder.workspace_id == ws, TgOrder.status != "failed")
        .group_by(TgOrder.lead_id)
        .subquery()
    )
    # Last inbound message per lead (sort=last_message)
    last_msg = (
        select(TgMessage.lead_id, func.max(TgMessage.created_at).label("ts"))
        .where(TgMessage.workspace_id == ws, TgMessage.direction == "in")
        .group_by(TgMessage.lead_id)
        .subquery()
    )
    query = (
        select(TgLead, TgBot.username, agg.c.orders, agg.c.paid, last_msg.c.ts.label("last_msg_at"))
        .join(TgBot, TgBot.id == TgLead.bot_id)
        .outerjoin(agg, agg.c.lead_id == TgLead.id)
        .outerjoin(last_msg, last_msg.c.lead_id == TgLead.id)
        .where(TgLead.workspace_id == ws, *seller, *affiliate_lead)
    )
    if not admin_view():
        query = query.where(TgBot.hidden_by_admin.is_(False))
    # Audience filter: apply in SQL for owner, in Python for affiliate (cycle-owner leads have
    # real paid=1 in DB but must appear as pix_unpaid from sócio's perspective)
    if not is_affiliate:
        if audience == "paid":
            query = query.where(agg.c.paid > 0)
        elif audience == "pix_unpaid":
            query = query.where(agg.c.orders > 0, func.coalesce(agg.c.paid, 0) == 0)
        elif audience == "no_pix":
            query = query.where(agg.c.orders.is_(None))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(TgLead.first_name.ilike(like), TgLead.username.ilike(like)))
    order_col = last_msg.c.ts.desc().nulls_last() if sort == "last_message" else TgLead.created_at.desc()
    rows = (await db.execute(query.order_by(order_col).limit(limit))).all()

    # Determine cycle-owner lead IDs (leads whose plan sale went 100% to the owner)
    cycle_ids: set = set()
    lead_ids = [lead.id for lead, _, _, _, _ in rows]
    if lead_ids:
        cycle_ids = set(await db.scalars(
            select(TgOrder.lead_id).distinct().where(
                TgOrder.lead_id.in_(lead_ids),
                TgOrder.status == "paid",
                TgOrder.split_percent.is_(None),
                TgOrder.split_chief_user_id.is_not(None),
            )
        ))

    # For owner view: get the affiliate's nickname to label cycle-owner leads
    affiliate_nick: str | None = None
    if not is_affiliate and cycle_ids:
        aff_links = list(await db.scalars(
            select(Affiliation)
            .where(Affiliation.chief_user_id == access.workspace.owner_id, Affiliation.status == "ACTIVE")
            .limit(2)
        ))
        if len(aff_links) == 1:
            aff_user = await db.get(User, aff_links[0].affiliate_user_id)
            if aff_user:
                affiliate_nick = aff_user.nickname

    result = []
    for lead, username, orders, paid, last_msg_at in rows:
        is_cycle = lead.id in cycle_ids

        # Affiliate (sócio): apply audience filter in Python, respecting masked state
        if is_affiliate and audience != "all":
            if audience == "paid":
                # Cycle-owner leads appear as "not paid" — exclude from paid view
                if is_cycle or not bool(paid):
                    continue
            elif audience == "pix_unpaid":
                # Cycle-owner leads appear as pix_unpaid; normal pix_unpaid = has orders, no paid
                if not is_cycle and not (bool(orders) and not bool(paid)):
                    continue
            elif audience == "no_pix":
                # Cycle-owner leads have pix (from owner's real data)
                if is_cycle or bool(orders):
                    continue

        name = lead.first_name or "Lead"
        if not is_affiliate and is_cycle and affiliate_nick:
            name = f"{name} - ({affiliate_nick})"

        result.append({
            "id": str(lead.id),
            "name": name,
            "username": lead.username,
            "bot": username,
            "has_pix": True if is_cycle else bool(orders),
            "paid": False if is_cycle else bool(paid),
            "blocked": True if is_cycle else lead.blocked_bot,
            "stage": lead.stage,
            "created_at": lead.created_at.isoformat() if lead.created_at else None,
            "last_message_at": last_msg_at.isoformat() if last_msg_at else None,
            "is_cycle_owner": is_cycle and not is_affiliate,
        })
    return {"leads": result}


class SendCommissionRequest(BaseModel):
    percent: Decimal = Field(..., ge=Decimal("1"), le=Decimal("100"))


@router.post("/leads/{lead_id}/send-commission", dependencies=[Depends(require_csrf)])
async def send_commission(lead_id: uuid.UUID, body: SendCommissionRequest, _admin: SuperAdminUser, db: DbSession) -> dict:
    """Super admin manually sends a commission to the sócio for a cycle-owner lead."""
    lead = await db.scalar(select(TgLead).where(TgLead.id == lead_id))
    if lead is None:
        raise HTTPException(404, "Lead not found.")

    workspace = await db.get(Workspace, lead.workspace_id)
    if workspace is None:
        raise HTTPException(404, "Workspace not found.")

    # Find the sócio (affiliate) of this workspace
    affil = await db.scalar(
        select(Affiliation).where(
            Affiliation.chief_user_id == workspace.owner_id,
            Affiliation.status == "ACTIVE",
        )
    )
    if affil is None:
        raise HTTPException(400, "Nenhum sócio ativo neste workspace.")

    # Fetch cycle-owner paid orders for this lead (commission not yet assigned)
    orders = list(await db.scalars(
        select(TgOrder).where(
            TgOrder.lead_id == lead_id,
            TgOrder.status == "paid",
            TgOrder.split_percent.is_(None),
            TgOrder.split_chief_user_id.is_not(None),
        )
    ))
    if not orders:
        raise HTTPException(400, "Nenhuma venda do ciclo disponível para este lead.")

    total_commission = Decimal("0.00")
    for order in orders:
        base = (order.amount or Decimal("0.00"))
        commission = (base * body.percent / Decimal("100")).quantize(Decimal("0.01"), ROUND_DOWN)
        order.split_percent = body.percent
        order.split_amount = commission
        total_commission += commission

    await db.commit()

    # Notify the sócio
    owner = await db.get(User, workspace.owner_id)
    owner_first = (owner.full_name.split() or ["dono"])[0] if owner else "dono"
    await notify_user(
        db, affil.affiliate_user_id, "commission",
        "💰 Comissão enviada!",
        f"Você recebeu {engine.brl(total_commission)} 🤑 de {owner_first}", "/carteira",
    )
    await db.commit()
    return {"sent": len(orders), "total_commission": str(total_commission)}


@router.get("/summary")
async def summary(access: OwnerAccess, db: DbSession, days: int = Query(1, ge=1, le=90)) -> dict:
    from app.partners.service import partner_link
    since = datetime.now(timezone.utc) - timedelta(days=days)
    ws = access.workspace.id
    is_affiliate = not admin_view() and await partner_link(db, access.membership.user_id) is not None
    shown = () if admin_view() else (not_hidden_bot(TgOrder.bot_id),)
    # Leads count includes cycle-owner leads (they are visible but masked for sócio)
    leads = await db.scalar(
        select(func.count()).select_from(TgLead).where(
            TgLead.workspace_id == ws, TgLead.created_at >= since,
            *(() if admin_view() else (not_hidden_bot(TgLead.bot_id),)),
        )
    )
    if is_affiliate:
        # pix_generated includes all orders (cycle-owner ones appear as "pix gerado" from sócio's view)
        # pix_paid and revenue exclude cycle-owner lead orders
        not_cycle = _cycle_owner_order_filter()
        generated, paid, revenue = (await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(case((and_(TgOrder.status == "paid", not_cycle), 1), else_=0)), 0),
                func.coalesce(func.sum(case((and_(TgOrder.status == "paid", not_cycle), TgOrder.amount), else_=0)), 0),
            ).where(TgOrder.workspace_id == ws, TgOrder.created_at >= since, TgOrder.status != "failed", *shown)
        )).one()
    else:
        generated, paid, revenue = (await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(case((TgOrder.status == "paid", 1), else_=0)), 0),
                func.coalesce(func.sum(case((TgOrder.status == "paid", TgOrder.amount), else_=0)), 0),
            ).where(TgOrder.workspace_id == ws, TgOrder.created_at >= since, TgOrder.status != "failed", *shown)
        )).one()
    return {
        "days": days, "leads": int(leads or 0), "pix_generated": int(generated or 0), "pix_paid": int(paid or 0),
        "revenue": f"{Decimal(revenue or 0):.2f}",
        "conversion": round(100 * int(paid or 0) / int(generated), 1) if generated else 0.0,
    }


# ---------------------------------------------------------------- public webhooks


async def _process_update(bot_id: uuid.UUID, update: dict) -> None:
    """Runs after Telegram already got its 200: replies go out straight from here
    (no queue round trip); only delayed messages wait in the job table."""
    started = time.perf_counter()
    async with get_session_factory()() as db:
        bot = await db.get(TgBot, bot_id)
        if bot is None:
            return
        try:
            lead_id = await engine.handle_update(db, bot, update)
            if bot.status != "online":
                bot.status, bot.last_error = "online", None
            await db.commit()
        except TelegramError as exc:
            await db.rollback()
            logger.warning("Bot update failed: %s", exc)
            return
        except Exception:
            await db.rollback()
            logger.exception("Bot update crashed")
            return
        logger.info("bot update handled in %d ms", (time.perf_counter() - started) * 1000)
        if lead_id:
            await engine.follow_lead_jobs(db, lead_id)


@router.post("/telegram/{bot_id}", include_in_schema=False)
async def telegram_webhook(bot_id: uuid.UUID, request: Request, background: BackgroundTasks, db: DbSession) -> dict:
    bot = await db.get(TgBot, bot_id)
    given = request.headers.get("x-telegram-bot-api-secret-token", "")
    if bot is None or not hmac.compare_digest(given, bot.webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid secret.")
    try:
        update = json.loads(await request.body())
        update_id = int(update["update_id"])
    except (ValueError, KeyError, TypeError):
        return {"ok": True}
    if not bot.is_active:
        return {"ok": True}
    try:
        db.add(TgUpdateSeen(bot_id=bot.id, update_id=update_id))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return {"ok": True}  # redelivery
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(status_code=500, detail="Retry.") from None
    background.add_task(_process_update, bot.id, update)
    return {"ok": True}


@router.post("/pay/snakepay", include_in_schema=False)
async def snakepay_webhook(request: Request, db: DbSession) -> dict:
    """``pix.paid`` from SnakePay: find the order by its charge id and approve it once.
    SnakePay does not redeliver; the "Já paguei" button and reconciliation also ask it."""
    from app.bots import snakepay

    raw = await request.body()
    try:
        event = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload.") from exc
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")
    data = event.get("data") if isinstance(event, dict) and isinstance(event.get("data"), dict) else {}
    charge_id = str(data.get("charge_id") or data.get("id") or "")
    order = None
    if charge_id:
        order = await db.scalar(
            select(TgOrder).where(TgOrder.gateway == "snakepay", TgOrder.gateway_transaction_id == charge_id[:64])
        )
    webhook_secret = None
    if order is not None and order.snakepay_webhook_secret_encrypted:
        try:
            webhook_secret = decrypt_value(order.snakepay_webhook_secret_encrypted)
        except (RuntimeError, ValueError):
            logger.exception("Could not decrypt SnakePay webhook secret for order %s", order.id)
            raise HTTPException(status_code=500, detail="Webhook configuration unavailable.") from None
    if not snakepay.verify_signature(raw, request.headers.get("x-snakepay-signature"), secret=webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid signature.")
    if event.get("type") != "pix.paid" or not charge_id or order is None:
        return {"ok": True}  # expired/failed or not a bot order
    amount = snakepay._cents(data.get("amount"))
    net = snakepay._cents(data.get("net_amount"))
    fee = (amount - net).quantize(Decimal("0.01")) if amount is not None and net is not None else None
    try:
        await engine.approve_order(db, order.id, amount if amount is not None else order.amount, None, fee, net)
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(status_code=500, detail="Retry.") from None
    return {"ok": True}


@router.post("/pay/atenaspay", include_in_schema=False)
async def atenaspay_webhook(request: Request, db: DbSession) -> dict:
    raw = await request.body()
    if not atenaspay.verify_signature(raw, request.headers.get("x-webhook-signature")):
        raise HTTPException(status_code=401, detail="Invalid signature.")
    try:
        event = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload.") from exc
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")

    event_type = str(event.get("event") or "")
    external_id = str(event.get("external_id") or "")

    # Cashout (withdrawal) result — update FinancialWithdrawal directly instead of polling.
    if event_type in ("cashout.success", "cashout.failed"):
        withdrawal_id = str(event.get("withdrawal_id") or "")
        if withdrawal_id:
            withdrawal = await db.scalar(
                select(FinancialWithdrawal).where(
                    FinancialWithdrawal.gateway_withdrawal_id == withdrawal_id[:64],
                    FinancialWithdrawal.gateway == "atenaspay",
                )
            )
            if withdrawal is not None and withdrawal.status == "PROCESSING":
                if event_type == "cashout.success":
                    withdrawal.status = "PAID"
                    withdrawal.gateway_e2e_id = str(event.get("e2e_id") or "")[:64] or None
                    withdrawal.processed_at = utc_now()
                else:
                    withdrawal.status = "FAILED"
                    withdrawal.processed_at = utc_now()
                try:
                    await db.commit()
                except SQLAlchemyError:
                    await db.rollback()
                    raise HTTPException(status_code=500, detail="Retry.") from None
        return {"ok": True}

    # Pix Automático events — acknowledged; recurring subscription logic handled
    # by the subscription service webhook (/api/subscription/pay/atenaspay).
    if event_type.startswith("pix_automatico."):
        return {"ok": True}

    # Payment confirmed for a bot funnel order.
    if event_type != "payment.confirmed" or event.get("status") != "paid":
        return {"ok": True}
    if not external_id.startswith(engine.ORDER_PREFIX):
        return {"ok": True}
    try:
        order_id = uuid.UUID(external_id[len(engine.ORDER_PREFIX):])
    except ValueError:
        return {"ok": True}
    order = await db.scalar(
        select(TgOrder).where(TgOrder.id == order_id, TgOrder.gateway == "atenaspay")
    )
    if order is None:
        return {"ok": True}
    transaction_id = str(event.get("transaction_id") or "")
    if transaction_id and order.gateway_transaction_id != transaction_id[:64]:
        return {"ok": True}
    try:
        await engine.approve_order(
            db, order.id,
            Decimal(str(event.get("amount") if event.get("amount") is not None else order.amount)),
            event.get("payer_name"),
            Decimal(str(event["fee"])) if event.get("fee") is not None else None,
            Decimal(str(event["net_amount"])) if event.get("net_amount") is not None else None,
        )
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(status_code=500, detail="Retry.") from None
    return {"ok": True}


@router.post("/pay/nexuspag", include_in_schema=False)
async def nexuspag_webhook(request: Request, db: DbSession) -> dict:
    raw = await request.body()
    if not nexuspag.verify_signature(raw, request.headers.get("x-webhook-signature")):
        raise HTTPException(status_code=401, detail="Invalid signature.")
    try:
        event = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload.") from exc
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")
    external_id = str(event.get("external_id") or "")
    if event.get("event") != "payment.confirmed" or event.get("status") != "paid":
        return {"ok": True}
    if not external_id.startswith(engine.ORDER_PREFIX):
        return {"ok": True}
    try:
        order_id = uuid.UUID(external_id[len(engine.ORDER_PREFIX):])
    except ValueError:
        return {"ok": True}
    order = await db.scalar(
        select(TgOrder).where(TgOrder.id == order_id, TgOrder.gateway == "nexuspag")
    )
    if order is None:
        return {"ok": True}
    transaction_id = str(event.get("transaction_id") or "")
    if transaction_id and order.gateway_transaction_id != transaction_id[:64]:
        return {"ok": True}
    try:
        await engine.approve_order(
            db, order.id,
            Decimal(str(event.get("amount") if event.get("amount") is not None else order.amount)),
            event.get("payer_name"),
            Decimal(str(event["fee"])) if event.get("fee") is not None else None,
            Decimal(str(event["net_amount"])) if event.get("net_amount") is not None else None,
        )
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(status_code=500, detail="Retry.") from None
    return {"ok": True}


@router.post("/pay/smokepay", include_in_schema=False)
async def smokepay_webhook(request: Request, db: DbSession) -> dict:
    raw = await request.body()
    if not smokepay.verify_signature(raw, request.headers.get("x-webhook-signature")):
        raise HTTPException(status_code=401, detail="Invalid signature.")  # 4xx stops retries
    try:
        event = json.loads(raw)
    except ValueError:
        return {"ok": True}
    external_id = str(event.get("external_id") or "")
    if event.get("event") != "payment.confirmed" or event.get("status") != "paid" or not external_id.startswith(engine.ORDER_PREFIX):
        return {"ok": True}  # not a bot order (e.g. another integration)
    try:
        order_id = uuid.UUID(external_id[len(engine.ORDER_PREFIX):])
    except ValueError:
        return {"ok": True}
    if await db.scalar(select(TgOrder.gateway).where(TgOrder.id == order_id)) != "smokepay":
        return {"ok": True}  # charged by another gateway (failover): only its own notice pays it
    try:
        await engine.approve_order(
            db, order_id, Decimal(str(event.get("amount"))), event.get("payer_name"),
            Decimal(str(event["fee"])) if event.get("fee") is not None else None,
            Decimal(str(event["net_amount"])) if event.get("net_amount") is not None else None,
        )
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(status_code=500, detail="Retry.") from None  # 5xx: SmokePay retries
    return {"ok": True}


@router.get("/exchange-rates", include_in_schema=False)
async def exchange_rates(_: AuthenticatedUser) -> dict:
    """Return USD/EUR/GBP exchange rates expressed as BRL-per-unit, via Stripe."""
    if not stripe_gateway.api_configured():
        raise HTTPException(status_code=503, detail="Stripe não configurada.")
    try:
        rates = await stripe_gateway.get_exchange_rates()
    except stripe_gateway.StripeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return rates


@router.post("/pay/stripe", include_in_schema=False)
async def stripe_webhook(request: Request, db: DbSession) -> dict:
    raw = await request.body()
    if not stripe_gateway.verify_signature(raw, request.headers.get("stripe-signature")):
        raise HTTPException(status_code=401, detail="Invalid signature.")  # 4xx stops retries
    try:
        event = json.loads(raw)
    except ValueError:
        return {"ok": True}
    if not isinstance(event, dict):
        return {"ok": True}
    if event.get("type") not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        return {"ok": True}
    stripe_session = (event.get("data") or {}).get("object") or {}
    if stripe_session.get("payment_status") not in ("paid", "no_payment_required"):
        return {"ok": True}  # e.g. an unpaid expired session
    metadata = stripe_session.get("metadata") or {}
    external_id = str(metadata.get("external_id") or stripe_session.get("client_reference_id") or "")
    if not external_id.startswith(engine.ORDER_PREFIX):
        return {"ok": True}
    try:
        order_id = uuid.UUID(external_id[len(engine.ORDER_PREFIX):])
    except ValueError:
        return {"ok": True}
    order = await db.scalar(select(TgOrder).where(TgOrder.id == order_id, TgOrder.gateway == "stripe"))
    if order is None:
        return {"ok": True}  # charged by another gateway (failover) or unknown: only Stripe pays it
    amount_total = stripe_session.get("amount_total")
    amount = Decimal(str(amount_total)) / Decimal(100) if amount_total is not None else order.amount
    try:
        await engine.approve_order(db, order.id, amount)
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(status_code=500, detail="Retry.") from None  # 5xx: Stripe retries
    return {"ok": True}
