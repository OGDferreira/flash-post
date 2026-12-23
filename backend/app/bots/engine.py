"""Runs a lead through the flow: /start -> (+18) -> welcome -> offer -> (order bump) -> PIX
-> delivery -> upsells; leads that do not pay get the downsell sequence.

Telegram updates and payment webhooks only *record* intent and schedule
``TgJob`` rows; messages that must wait (welcome delays, PIX expiry, the end of
a subscription) are executed by ``run_due_jobs`` from the worker. Every state
change is a conditional UPDATE so a redelivered update, a double tap or a
webhook racing the "Já paguei" button never pays or delivers twice.
"""

import base64
import io
import html
import re
import logging
import re
import secrets
import time
import uuid
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bots import atenaspay, nexuspag, smokepay, stripe_gateway
from app.bots.flow_schema import Block, CustomOffer, Delivery, DownsellStep, FlowDefinition, FollowUp, FollowUpStep, OrderBump, Plan, SmartReplies, SmartReplyRule, UpsellStep
from app.bots.richtext import sanitize
from app.bots.telegram import InputFile, TelegramClient, TelegramError, set_send_rate, translate_target
from app.partners.service import billing_route
from app.core.config import get_settings
from app.core.crypto import decrypt_value
from app.core.time import BRAZIL_TIME_ZONE
from app.models import (
    SystemSetting,
    TgBot,
    TgFlow,
    TgGroup,
    TgJob,
    TgLead,
    TgMedia,
    TgMessage,
    TgOrder,
    TgSubscription,
)

logger = logging.getLogger(__name__)

ORDER_PREFIX = "tgo_"
INVITE_LINK_TTL = timedelta(hours=24)
JOB_MAX_ATTEMPTS = 5
_SEND = {
    "photo": ("sendPhoto", "photo"),
    "video": ("sendVideo", "video"),
    "voice": ("sendVoice", "voice"),
    "video_note": ("sendVideoNote", "video_note"),
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def brl(value: Decimal) -> str:
    whole, cents = f"{value:.2f}".split(".")
    return f"R$ {int(whole):,}".replace(",", ".") + f",{cents}"


def greeting(now: datetime | None = None) -> str:
    hour = (now or utcnow()).astimezone(BRAZIL_TIME_ZONE).hour
    return "Bom dia" if 5 <= hour < 12 else "Boa tarde" if 12 <= hour < 18 else "Boa noite"


def render(
    text: str | None, lead: TgLead, plan: str | None = None, amount: Decimal | None = None,
    bot: TgBot | None = None, extra: dict[str, str] | None = None,
) -> str:
    """Owner copy -> valid Telegram HTML with the variables filled (lead data escaped)."""
    if not text:
        return ""
    text = sanitize(text)
    values = {
        "{nome}": html.escape(lead.first_name or "você"),
        "{username}": html.escape(f"@{lead.username}" if lead.username else (lead.first_name or "")),
        "{plano}": html.escape(plan or ""),
        "{valor}": brl(amount) if amount is not None else "",
        "{saudacao}": greeting(),
        "{bot.nome}": html.escape(bot.name if bot else ""),
        "{bot.username}": html.escape(f"@{bot.username}" if bot else ""),
        **{key: html.escape(value) for key, value in (extra or {}).items()},
    }
    for key, value in values.items():
        text = text.replace(key, value)
    return text


def button(text: str, style: str = "default", **action: object) -> dict:
    """Inline button; ``style`` colors it in Telegram apps from Feb 2026 on (ignored before)."""
    data: dict = {"text": text, **action}
    if style and style != "default":
        data["style"] = style
    return data


def log_message(
    db: AsyncSession, bot: TgBot, lead: TgLead, direction: str, kind: str, *,
    text: str | None = None, tg_file_id: str | None = None,
    media_id: uuid.UUID | None = None, sent_by_user_id: uuid.UUID | None = None,
    unread: bool = True,
) -> None:
    """Record one line of the lead's conversation (live-chat inbox). Best effort: a
    logging row must never break the funnel, and incoming text is bounded.
    ``unread=False``: a funnel event (``/start``, a button tap) that should not raise
    the operator's unread badge."""
    db.add(TgMessage(
        workspace_id=bot.workspace_id, bot_id=bot.id, lead_id=lead.id,
        direction=direction, kind=kind, text=(text or None) and text[:4096],
        tg_file_id=tg_file_id, media_id=media_id, sent_by_user_id=sent_by_user_id,
        # Postgres now() is the transaction start time, identical for every row written
        # in one update; stamp each message with the wall clock so the inbox keeps the
        # real order (e.g. /start before the offer it triggered).
        created_at=utcnow(),
    ))
    if direction == "in" and unread:
        lead.unread_count = (lead.unread_count or 0) + 1


def telegram(bot: TgBot) -> TelegramClient:
    return TelegramClient(decrypt_value(bot.encrypted_token))


BOT_SEND_RATE_KEY = "bot_send_rate"


async def get_send_rate_setting(db: AsyncSession) -> float:
    """The live per-bot send rate (msgs/sec): the Super Admin's override if set, else the
    configured default. 0 = unlimited (throttling off)."""
    row = await db.get(SystemSetting, BOT_SEND_RATE_KEY)
    if row is not None and isinstance(row.value, dict) and "rate" in row.value:
        try:
            return max(0.0, float(row.value["rate"]))
        except (TypeError, ValueError):
            pass
    return max(0.0, float(get_settings().bot_send_rate))


async def refresh_send_rate(db: AsyncSession) -> float:
    """Push the current send rate into the Telegram client (called each bot tick)."""
    rate = await get_send_rate_setting(db)
    set_send_rate(rate)
    return rate


async def send_manual_message(
    db: AsyncSession, bot: TgBot, lead: TgLead, *,
    text: str | None = None, media: TgMedia | None = None, user_id: uuid.UUID | None = None,
) -> None:
    """An operator's manual reply from the live-chat inbox: send it through the bot and
    log it as an outbound message. Text is sanitized to the same safe HTML the funnel uses."""
    tg = telegram(bot)
    caption = sanitize(text) if text else None
    if media is not None:
        kind = "voice" if media.kind == "audio" else media.kind  # photo | video | voice
        await send_media_message(db, tg, bot, lead.chat_id, kind, media, caption)
        log_message(db, bot, lead, "out", kind, text=text, media_id=media.id, sent_by_user_id=user_id)
    elif caption:
        await tg.send_message(lead.chat_id, caption)
        log_message(db, bot, lead, "out", "text", text=text, sent_by_user_id=user_id)


async def inbound_media_bytes(bot: TgBot, file_id: str) -> tuple[bytes, str]:
    """Download a lead's incoming media so the panel can preview it. Returns (bytes,
    telegram file_path) — the caller maps the extension to a content type."""
    tg = telegram(bot)
    info = await tg.get_file(file_id)
    return await tg.download_file(info.get("file_path") or ""), (info.get("file_path") or "")


def _set_translate_target(flow: "FlowDefinition | None", lead: TgLead) -> None:
    """Point outgoing copy at the lead's language for the rest of this update, when the funnel's
    auto-translation is on. No-op (copy stays as written) otherwise."""
    from app.bots import translate

    target = translate.lang_of(lead.language_code) if flow and flow.international.translate else None
    translate_target.set(target)


# A tiny in-process cache of funnel definitions, keyed by flow id. The hot /start path would
# otherwise re-read the same TgFlow row on every update, and the database can be a continent
# away (one round-trip ~100ms). We cache the raw definition dict (not the parsed model) and
# re-validate per call, so no mutable model is ever shared between leads. ``save_flow`` evicts
# on edit; the short TTL is a backstop for any other write path and for multi-process deploys.
_FLOW_DEF_CACHE: dict[uuid.UUID, tuple[float, dict]] = {}
_FLOW_DEF_TTL = 20.0


def invalidate_flow(flow_id: uuid.UUID) -> None:
    _FLOW_DEF_CACHE.pop(flow_id, None)


async def _flow_definition(db: AsyncSession, flow_id: uuid.UUID) -> dict | None:
    hit = _FLOW_DEF_CACHE.get(flow_id)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    flow = await db.get(TgFlow, flow_id)
    if flow is None:
        return None
    _FLOW_DEF_CACHE[flow_id] = (time.monotonic() + _FLOW_DEF_TTL, flow.definition)
    return flow.definition


async def load_flow(db: AsyncSession, bot: TgBot, lead: TgLead | None = None) -> FlowDefinition | None:
    """The funnel this interaction runs. For a folder bot it is the lead's own drawn funnel; for a
    single-funnel bot it is the bot's funnel (``lead`` ignored)."""
    from app.bots.folders import flow_id_for

    uses_lead_flow = bot.folder_id is not None or bot.ab_test_id is not None
    flow_id = flow_id_for(bot, lead) if uses_lead_flow else bot.flow_id
    if flow_id is None:
        return None
    definition = await _flow_definition(db, flow_id)
    return FlowDefinition.model_validate(definition) if definition is not None else None


# ---------------------------------------------------------------- media


async def load_media_bytes(media: TgMedia) -> bytes:
    """Download an uploaded file from Supabase Storage (patched in tests)."""
    from app.bots import http
    from app.instagram.storage import SupabaseStorage

    url = await SupabaseStorage.from_settings().create_signed_url(media.storage_path)
    async with http.client(120.0) as session:
        response = await session.get(url)
        response.raise_for_status()
        return response.content


async def _media_rows(db: AsyncSession, bot: TgBot, ids: list[uuid.UUID]) -> list[TgMedia]:
    if not ids:
        return []
    # A bot may run a funnel shared by the chief: its media live in the funnel's workspace. A
    # folder bot can run any funnel in the folder, so every one of their workspaces is allowed.
    from app.models import TgFlowFolderItem

    workspaces = {bot.workspace_id}
    flow_ids = [bot.flow_id] if bot.flow_id else []
    if bot.folder_id is not None:
        flow_ids = list(await db.scalars(select(TgFlowFolderItem.flow_id).where(TgFlowFolderItem.folder_id == bot.folder_id)))
    if flow_ids:
        for workspace_id in await db.scalars(select(TgFlow.workspace_id).where(TgFlow.id.in_(flow_ids))):
            workspaces.add(workspace_id)
    rows = {
        m.id: m
        for m in await db.scalars(
            select(TgMedia).where(TgMedia.id.in_(ids), TgMedia.workspace_id.in_(workspaces))
        )
    }
    return [rows[i] for i in ids if i in rows]


async def _first_media(db: AsyncSession, bot: TgBot, media_ids: list[uuid.UUID]) -> TgMedia | None:
    """The first still-existing media of a list, so the live-chat inbox can show the
    image the lead was shown alongside the copy."""
    rows = await _media_rows(db, bot, list(media_ids)[:1])
    return rows[0] if rows else None


def _log_kind(media: TgMedia | None) -> str:
    """Live-chat message kind for an attached funnel media (audio -> voice bubble)."""
    return {"photo": "photo", "video": "video", "audio": "voice"}.get(media.kind, "photo") if media else "text"


def _cache_kind(media: TgMedia) -> str:
    return {"video": "video", "audio": "voice"}.get(media.kind, "photo")


async def store_in_cache(tg: TelegramClient, bot: TgBot, media: TgMedia) -> str | None:
    """Upload the file to the bot's cache channel/group (a CDN-like backup) and keep
    Telegram's file_id, so leads always get the file by id instead of a fresh upload."""
    if not bot.cache_chat_id:
        return None
    method, field = _SEND[_cache_kind(media)]
    file = InputFile(media.file_name, await load_media_bytes(media), media.content_type)
    try:
        message = await tg.send_media(method, field, int(bot.cache_chat_id), file, silent=True)
    except TelegramError as exc:  # lost admin rights or the chat is gone: upload straight to the lead
        logger.warning("Media cache upload failed for bot %s: %s", bot.id, exc)
        return None
    _remember_file_id(bot, media, message, field)
    return (media.file_ids or {}).get(str(bot.id))


async def _source(tg: TelegramClient, bot: TgBot, media: TgMedia, kind: str | None = None) -> str | InputFile:
    cached = (media.file_ids or {}).get(str(bot.id))
    if cached:
        return cached
    # The cache only holds the default kind of each file (a video note needs its own upload).
    if kind in (None, _cache_kind(media)):
        file_id = await store_in_cache(tg, bot, media)
        if file_id:
            return file_id
    return InputFile(media.file_name, await load_media_bytes(media), media.content_type)


def _forget_file_id(bot: TgBot, media: TgMedia) -> None:
    media.file_ids = {k: v for k, v in (media.file_ids or {}).items() if k != str(bot.id)}


def _stale_file(exc: TelegramError) -> bool:
    text = exc.description.lower()
    return exc.status == 400 and ("file" in text or "wrong remote" in text)


async def warm_cache(db: AsyncSession, tg: TelegramClient, bot: TgBot) -> int:
    """Put every file of the bot's funnel in the cache chat ahead of the first lead."""
    flow = await load_flow(db, bot)
    if flow is None or not bot.cache_chat_id:
        return 0
    stored = 0
    for media in await _media_rows(db, bot, sorted(flow.media_ids(), key=str)):
        if (media.file_ids or {}).get(str(bot.id)):
            continue
        if await store_in_cache(tg, bot, media):
            stored += 1
            await db.commit()
    return stored


def _remember_file_id(bot: TgBot, media: TgMedia, message: dict, field: str) -> None:
    node = message.get(field)
    if isinstance(node, list):  # photos come in several sizes; keep the largest
        node = node[-1] if node else None
    file_id = node.get("file_id") if isinstance(node, dict) else None
    if file_id:
        media.file_ids = {**(media.file_ids or {}), str(bot.id): file_id}


async def send_media_message(
    db: AsyncSession,
    tg: TelegramClient,
    bot: TgBot,
    chat_id: int,
    kind: str,
    media: TgMedia,
    caption: str | None = None,
    reply_markup: dict | None = None,
    spoiler: bool = False,
    protect: bool = False,
) -> dict:
    if kind not in _SEND:  # a "photo/video" block follows the uploaded file
        kind = "video" if media.kind == "video" else "photo"
    method, field = _SEND[kind]

    async def send(source: str | InputFile) -> dict:
        return await tg.send_media(
            method,
            field,
            chat_id,
            source,
            caption=caption,
            reply_markup=reply_markup,
            spoiler=spoiler and kind in ("photo", "video"),
            protect=protect,
        )

    source = await _source(tg, bot, media, kind)
    try:
        message = await send(source)
    except TelegramError as exc:
        if isinstance(source, InputFile) or not _stale_file(exc):
            raise
        _forget_file_id(bot, media)  # the cached id went bad: upload again
        message = await send(await _source(tg, bot, media, kind))
    _remember_file_id(bot, media, message, field)
    return message


async def send_album(
    db: AsyncSession, tg: TelegramClient, bot: TgBot, chat_id: int, medias: list[TgMedia],
    caption: str | None, spoiler: bool = False, protect: bool = False,
) -> list:
    items, files = [], {}
    for index, media in enumerate(medias):
        kind = "video" if media.kind == "video" else "photo"
        source = await _source(tg, bot, media, kind)
        if isinstance(source, InputFile):
            files[f"file{index}"] = source
            source = f"attach://file{index}"
        item = {"type": kind, "media": source}
        if spoiler:
            item["has_spoiler"] = True
        if index == 0 and caption:
            item.update({"caption": caption, "parse_mode": "HTML"})
        items.append(item)
    messages = await tg.send_media_group(chat_id, items, files, protect=protect)
    messages = messages if isinstance(messages, list) else []
    for media, message in zip(medias, messages):
        _remember_file_id(bot, media, message, "video" if media.kind == "video" else "photo")
    return messages


async def send_medias(
    db: AsyncSession, tg: TelegramClient, bot: TgBot, chat_id: int, media_ids: list[uuid.UUID],
    spoiler: bool = False, caption: str | None = None, reply_markup: dict | None = None,
) -> bool:
    """Send up to 3 media before a message. Returns True when ``caption`` and
    ``reply_markup`` rode on the media (a single photo/video with a short caption)."""
    medias = await _media_rows(db, bot, media_ids)
    if not medias:
        return False
    if len(medias) == 1:
        media = medias[0]
        fits = caption is not None and len(caption) <= 1024
        kind = "voice" if media.kind == "audio" else media.kind
        await send_media_message(
            db, tg, bot, chat_id, kind, media, caption if fits else None, reply_markup if fits else None, spoiler=spoiler,
        )
        return fits
    if all(m.kind != "audio" for m in medias):
        await send_album(db, tg, bot, chat_id, medias, None, spoiler=spoiler)
    else:
        for media in medias:
            await send_media_message(db, tg, bot, chat_id, "voice" if media.kind == "audio" else media.kind, media, spoiler=spoiler)
    return False


async def send_media_then_text(
    db: AsyncSession, tg: TelegramClient, bot: TgBot, chat_id: int, media_ids: list[uuid.UUID],
    spoiler: bool, text: str, reply_markup: dict | None,
) -> None:
    """The SharkBot pattern: media first, then the message carrying the buttons."""
    if await send_medias(db, tg, bot, chat_id, media_ids, spoiler, text, reply_markup):
        return
    if text or reply_markup:
        await tg.send_message(chat_id, text or "👇", reply_markup)


async def send_block(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, block: Block) -> None:
    caption = render(block.text, lead, bot=bot)
    if block.type == "text":
        await tg.send_chat_action(lead.chat_id, "typing")
        await tg.send_message(lead.chat_id, caption)
        log_message(db, bot, lead, "out", "text", text=caption)
        return
    medias = await _media_rows(db, bot, block.media_ids)
    if not medias:
        if caption:
            await tg.send_message(lead.chat_id, caption)
            log_message(db, bot, lead, "out", "text", text=caption)
        return
    if block.type == "album":
        await send_album(db, tg, bot, lead.chat_id, medias, caption, spoiler=block.spoiler)
    else:
        if block.type == "voice":
            await tg.send_chat_action(lead.chat_id, "record_voice")
        await send_media_message(db, tg, bot, lead.chat_id, block.type, medias[0], caption or None, spoiler=block.spoiler)
    # Keep the media id so the live-chat inbox can show the exact image/audio the lead got.
    log_message(db, bot, lead, "out", "photo" if block.type == "album" else block.type, text=caption, media_id=medias[0].id)


# ---------------------------------------------------------------- jobs


async def schedule(
    db: AsyncSession, bot: TgBot, kind: str, run_at: datetime, key: str,
    lead: TgLead | None = None, payload: dict | None = None,
) -> None:
    exists = await db.scalar(select(TgJob.id).where(TgJob.idempotency_key == key))
    if exists:
        return
    db.add(
        TgJob(
            workspace_id=bot.workspace_id,
            bot_id=bot.id,
            lead_id=lead.id if lead else None,
            kind=kind,
            payload=payload or {},
            run_at=run_at,
            idempotency_key=key[:200],
        )
    )


async def cancel_lead_jobs(db: AsyncSession, lead: TgLead, kinds: tuple[str, ...]) -> None:
    await db.execute(
        update(TgJob)
        .where(TgJob.lead_id == lead.id, TgJob.status == "pending", TgJob.kind.in_(kinds))
        .values(status="cancelled")
    )


async def arm_followups(db: AsyncSession, bot: TgBot, lead: TgLead, flow: FlowDefinition) -> None:
    """(Re)start the retomada chain: cancel any pending follow-up and queue the first attempt.
    Called whenever the lead acts, so a follow-up only fires after real silence; skipped once
    the lead has paid or if the funnel has no follow-ups configured."""
    await cancel_lead_jobs(db, lead, ("followup",))
    steps = flow.follow_up.steps
    if not flow.follow_up.enabled or not steps or lead.blocked_bot:
        return
    if await _has_paid(db, lead):
        return
    nonce = secrets.token_hex(4)
    run_at = utcnow() + timedelta(minutes=steps[0].delay_minutes)
    await schedule(db, bot, "followup", run_at, f"followup:{lead.id}:{nonce}:0", lead, {"index": 0, "nonce": nonce})


async def send_followup_step(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, step: FollowUpStep) -> None:
    caption = render(step.text, lead, bot=bot)
    medias = await _media_rows(db, bot, step.media_ids)
    if not medias:
        await tg.send_chat_action(lead.chat_id, "typing")
        await tg.send_message(lead.chat_id, caption)
        log_message(db, bot, lead, "out", "text", text=caption)
        return
    if len(medias) > 1:
        await send_album(db, tg, bot, lead.chat_id, medias, caption or None, spoiler=step.spoiler)
        log_message(db, bot, lead, "out", "photo", text=caption, media_id=medias[0].id)
    else:
        kind = _cache_kind(medias[0])
        await send_media_message(db, tg, bot, lead.chat_id, kind, medias[0], caption or None, spoiler=step.spoiler)
        log_message(db, bot, lead, "out", _log_kind(medias[0]), text=caption, media_id=medias[0].id)


async def start_welcome(db: AsyncSession, bot: TgBot, lead: TgLead, flow: FlowDefinition) -> None:
    """Send the welcome right away; blocks after a delay (and what follows them)
    are queued as jobs with their delays. When the "conversa humanizada" sequence uses
    "wait for reply" blocks, it runs step by step instead, pausing for the lead."""
    await cancel_lead_jobs(db, lead, ("send_block", "send_offer"))
    tg = telegram(bot)
    lead.stage = "welcome"
    lead.welcome_wait = None
    blocks = _effective_welcome(flow, lead) if flow.welcome_enabled else []
    if not blocks:
        await send_offer(db, tg, bot, lead, flow)
    elif any(block.wait_for_reply for block in blocks):
        # Humanized path: send one block at a time; a "wait for reply" block pauses here
        # and the lead's next message resumes it (see ``resume_welcome``).
        await _continue_welcome(db, bot, lead, flow, 0)
    else:
        # Fast path (unchanged): pre-schedule the whole sequence by its time delays.
        run = utcnow()
        nonce = secrets.token_hex(4)
        immediate = True
        for index, block in enumerate(blocks):
            # The first block always answers /start right away; delays only space the next ones.
            delay = block.delay_seconds if index else 0
            immediate = immediate and delay == 0
            run += timedelta(seconds=delay, microseconds=index)
            if immediate:
                await send_block(db, tg, bot, lead, block)
            else:
                await schedule(db, bot, "send_block", run, f"welcome:{lead.id}:{nonce}:{index}", lead, {"index": index})
        if immediate:
            await send_offer(db, tg, bot, lead, flow)
        else:
            # Microsecond offset keeps the offer after the last block.
            run += timedelta(microseconds=len(blocks) + 1)
            await schedule(db, bot, "send_offer", run, f"offer:{lead.id}:{nonce}", lead)
    if flow.downsells_no_pix:
        await schedule_downsells(db, bot, lead, flow, "no_pix")
    await arm_followups(db, bot, lead, flow)


async def _continue_welcome(db: AsyncSession, bot: TgBot, lead: TgLead, flow: FlowDefinition, index: int) -> None:
    """Send welcome blocks from ``index`` on, stopping at the first "wait for reply" block
    (saved in ``lead.welcome_wait``) or a timed one (queued as a chained job). The end of the
    sequence sends the offer."""
    tg = telegram(bot)
    blocks = _effective_welcome(flow, lead)
    nonce = secrets.token_hex(4)
    i = index
    while 0 <= i < len(blocks):
        await send_block(db, tg, bot, lead, blocks[i])
        nxt = i + 1
        if nxt >= len(blocks):
            lead.welcome_wait = None
            await send_offer(db, tg, bot, lead, flow)
            return
        following = blocks[nxt]
        if following.wait_for_reply:
            lead.welcome_wait = {"next": nxt}
            return
        if following.delay_seconds > 0:
            lead.welcome_wait = None
            run = utcnow() + timedelta(seconds=following.delay_seconds)
            await schedule(db, bot, "send_block", run, f"welcome:{lead.id}:{nonce}:{nxt}", lead, {"index": nxt, "chain": True})
            return
        i = nxt  # no gate before it: send it right away


async def resume_welcome(db: AsyncSession, bot: TgBot, lead: TgLead, flow: FlowDefinition) -> bool:
    """A lead replied while the humanized sequence was paused: send the next block on.
    Returns True when it resumed something."""
    waiting = lead.welcome_wait
    if not waiting or not flow.welcome_enabled:
        return False
    nxt = int(waiting.get("next", -1)) if isinstance(waiting, dict) else -1
    lead.welcome_wait = None
    if 0 <= nxt < len(_effective_welcome(flow, lead)):
        await _continue_welcome(db, bot, lead, flow, nxt)
        return True
    return False


def _extra_rows(flow: FlowDefinition) -> list[list[dict]]:
    rows = [[button(item.label, url=str(item.url))] for item in flow.offer.redirect_buttons]
    if flow.support_username:
        rows.append([button("💬 Suporte", url=f"https://t.me/{flow.support_username}")])
    return rows


def plans_keyboard(flow: FlowDefinition) -> dict:
    rows = []
    for plan in flow.plans:
        label = plan.button_text or f"{plan.name} · {brl(plan.price)}"
        rows.append([button(label, plan.button_style, callback_data=f"plan:{plan.id}")])
    return {"inline_keyboard": rows}


def offer_keyboard(flow: FlowDefinition, previews: bool = True) -> dict | None:
    if flow.offer.cta_enabled and flow.plans:
        rows = [[button(flow.offer.cta_label, flow.offer.cta_style, callback_data="plans")]]
    else:
        rows = plans_keyboard(flow)["inline_keyboard"]
    if previews and flow.previews.enabled and flow.previews.media_ids:
        rows.append([button(flow.previews.label, flow.previews.style, callback_data="prev")])
    if flow.group_preview.enabled and flow.group_preview.group_chat_id:
        rows.append([button(flow.group_preview.label, flow.group_preview.style, callback_data="gprev")])
    if flow.mimo.enabled:
        rows.append([button(flow.mimo.label, flow.mimo.style, callback_data="mimo")])
    rows += _extra_rows(flow)
    return {"inline_keyboard": rows} if rows else None


async def send_offer(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition) -> None:
    """Welcome screen: up to 3 media, the message, then the buttons (or a secondary message with them)."""
    offer = flow.offer
    keyboard = offer_keyboard(flow, previews=not (flow.previews.enabled and await previews_seen(db, lead)))
    text = render(offer.text, lead, bot=bot)
    if offer.secondary_enabled:
        await send_media_then_text(db, tg, bot, lead.chat_id, offer.media_ids, offer.spoiler, text, None)
        if keyboard:
            await tg.send_message(lead.chat_id, render(offer.secondary_text, lead, bot=bot) or "👇", keyboard)
    else:
        if not text and keyboard:
            text = render(offer.plans_text, lead, bot=bot)
        await send_media_then_text(db, tg, bot, lead.chat_id, offer.media_ids, offer.spoiler, text, keyboard)
    offer_media = await _first_media(db, bot, offer.media_ids)
    log_message(db, bot, lead, "out", _log_kind(offer_media), text=text or render(offer.plans_text, lead, bot=bot),
                media_id=offer_media.id if offer_media else None)
    lead.stage = "offered"


async def send_plans(tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition) -> None:
    """Answer to the CTA button."""
    if flow.plans:
        await tg.send_message(lead.chat_id, render(flow.offer.plans_text, lead, bot=bot) or "👇", plans_keyboard(flow))


# ---------------------------------------------------------------- previews


def duration_text(seconds: int) -> str:
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return f"{hours} hora" if hours == 1 else f"{hours} horas"
    if seconds % 60 == 0:
        minutes = seconds // 60
        return f"{minutes} minuto" if minutes == 1 else f"{minutes} minutos"
    return f"{seconds} segundos"


async def previews_seen(db: AsyncSession, lead: TgLead) -> bool:
    """The previews go out once per lead: their deletion job marks them as seen."""
    return bool(await db.scalar(
        select(TgJob.id).where(
            TgJob.lead_id == lead.id, TgJob.kind == "delete_messages", TgJob.idempotency_key.like(f"prevdel:{lead.id}:%")
        ).limit(1)
    ))


def _without_previews(markup: dict | None) -> dict:
    return _drop_button(markup, "prev")


def _drop_button(markup: dict | None, data: str) -> dict:
    """The keyboard without any row that carries a button with this callback_data."""
    rows = [
        row for row in (markup or {}).get("inline_keyboard", [])
        if not any(isinstance(item, dict) and item.get("callback_data") == data for item in row)
    ]
    return {"inline_keyboard": rows}


async def group_preview_active(db: AsyncSession, lead: TgLead) -> bool:
    """True while a group-preview removal is still pending for this lead (one preview at a time)."""
    return bool(await db.scalar(
        select(TgJob.id).where(
            TgJob.lead_id == lead.id, TgJob.kind == "end_group_preview", TgJob.status == "pending"
        ).limit(1)
    ))


def parse_money(raw: str) -> Decimal | None:
    """Read a BRL amount the lead typed ("20", "19,90", "R$ 1.234,56") or None if it isn't one."""
    cleaned = re.sub(r"[^0-9,.]", "", raw or "")
    if not cleaned:
        return None
    if "," in cleaned:  # Brazilian format: "." is the thousands sep, "," the decimal
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        groups = cleaned.split(".")
        # "1.000" / "1.234.567": every part after the first is a 3-digit thousands group.
        # "19.90" / "1.5": a normal decimal point, left as is.
        if len(groups) > 1 and all(len(part) == 3 for part in groups[1:]):
            cleaned = "".join(groups)
    try:
        value = Decimal(cleaned).quantize(Decimal("0.01"), ROUND_HALF_UP)
    except (ArithmeticError, ValueError):
        return None
    return value if value > 0 else None


async def send_previews(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition) -> None:
    """Send the preview media (protected, no forwarding) and schedule their deletion."""
    previews = flow.previews
    medias = await _media_rows(db, bot, previews.media_ids)
    if not medias:
        return
    caption = render(previews.text, lead, bot=bot, extra={"{tempo}": duration_text(previews.delete_after_seconds)}) or None
    sent: list[dict] = []
    if len(medias) > 1 and all(m.kind != "audio" for m in medias):
        sent += await send_album(db, tg, bot, lead.chat_id, medias, caption if caption and len(caption) <= 1024 else None,
                                 spoiler=previews.spoiler, protect=True)
        if caption and len(caption) > 1024:
            sent.append(await tg.send_message(lead.chat_id, caption, protect=True))
    else:
        for position, media in enumerate(medias):
            text = caption if position == 0 and caption and len(caption) <= 1024 else None
            sent.append(await send_media_message(
                db, tg, bot, lead.chat_id, "voice" if media.kind == "audio" else media.kind, media, text,
                spoiler=previews.spoiler, protect=True,
            ))
    ids = [int(m["message_id"]) for m in sent if isinstance(m, dict) and m.get("message_id")]
    if ids:
        await schedule(
            db, bot, "delete_messages", utcnow() + timedelta(seconds=previews.delete_after_seconds),
            f"prevdel:{lead.id}:{secrets.token_hex(6)}", lead, {"chat_id": lead.chat_id, "message_ids": ids},
        )


# ---------------------------------------------------------------- group preview, mimo


# The join invite stays valid at least this long so the lead has time to tap and enter.
GROUP_PREVIEW_MIN_INVITE = 600


async def _start_group_preview(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition, callback_id: str) -> None:
    """Give the lead a single-use invite to the group and schedule their automatic removal."""
    gp = flow.group_preview
    if not (gp.enabled and gp.group_chat_id):
        await tg.answer_callback(callback_id, "A prévia não está disponível agora.")
        return
    if await group_preview_active(db, lead):
        await tg.answer_callback(callback_id, "Você já está na prévia, aproveite! ⏳")
        return
    await tg.answer_callback(callback_id)
    now = utcnow()
    chat_id = int(gp.group_chat_id)
    invite_until = now + timedelta(seconds=max(gp.access_seconds, GROUP_PREVIEW_MIN_INVITE))
    try:
        link = await tg.create_invite_link(chat_id, f"prev {lead.id.hex[:8]}", int(invite_until.timestamp()))
    except TelegramError as exc:
        logger.warning("Group preview invite failed for lead %s: %s", lead.id, exc)
        await tg.send_message(lead.chat_id, "Não consegui liberar a prévia agora. Tente de novo em instantes.")
        return
    tempo = duration_text(gp.access_seconds)
    grant = render(gp.grant_text, lead, bot=bot, extra={"{tempo}": tempo}) or f"Acesso liberado por {tempo}."
    await tg.send_message(lead.chat_id, grant, {"inline_keyboard": [[{"text": gp.join_label, "url": link}]]})
    log_message(db, bot, lead, "out", "text", text=grant)
    await schedule(
        db, bot, "end_group_preview", now + timedelta(seconds=gp.access_seconds),
        f"gprevend:{lead.id}:{int(now.timestamp())}", lead, {"chat_id": chat_id},
    )


async def _end_group_preview(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead | None, job: TgJob) -> None:
    """Remove the lead from the preview group and nudge them to buy the full access."""
    if lead is None:
        return
    chat_id = int(job.payload["chat_id"])
    try:
        await tg.remove_member(chat_id, lead.tg_user_id)
    except TelegramError as exc:
        logger.info("Could not remove preview member %s: %s", lead.tg_user_id, exc)
    flow = await load_flow(db, bot, lead)
    if flow is None:
        return
    _set_translate_target(flow, lead)
    text = render(flow.group_preview.expired_text, lead, bot=bot)
    keyboard = plans_keyboard(flow) if flow.plans else None
    await tg.send_message(lead.chat_id, text, keyboard)
    log_message(db, bot, lead, "out", "text", text=text)


async def handle_mimo_amount(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition, raw: str) -> None:
    """The lead typed a value for their mimo: validate it and charge a Pix for that amount."""
    mimo = flow.mimo
    amount = parse_money(raw)
    if amount is None or amount < mimo.min_amount or amount > mimo.max_amount:
        invalid = render(mimo.invalid_text, lead, bot=bot, extra={"{min}": brl(mimo.min_amount), "{max}": brl(mimo.max_amount)})
        await tg.send_message(lead.chat_id, invalid)
        log_message(db, bot, lead, "out", "text", text=invalid)
        return  # keep awaiting so the next message is read as the value too
    lead.awaiting = None
    plan = Plan(id="mimo", name="Mimo", price=amount, duration_days=None)
    await tg.send_chat_action(lead.chat_id, "upload_photo")
    await create_order(db, tg, bot, lead, flow, plan, kind="mimo", offer_id="mimo", retry="mimo")


async def send_bump_question(
    db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, plan: Plan, bump: OrderBump,
    answers: tuple[str, str] | None = None,
) -> None:
    """``answers``: callback data of the yes/no buttons (default: the flow plan's ``bump:y|n:<id>``)."""
    yes, no = answers or (f"bump:y:{plan.id}", f"bump:n:{plan.id}")
    text = render(bump.text, lead, plan.name, plan.price, bot, {"{bump}": bump.name, "{bump_valor}": brl(bump.price)})
    keyboard = {"inline_keyboard": [
        [button(f"{bump.accept_label} (+{brl(bump.price)})", "success", callback_data=yes)],
        [button(bump.decline_label, callback_data=no)],
    ]}
    await send_media_then_text(db, tg, bot, lead.chat_id, bump.media_ids, False, text, keyboard)
    bump_media = await _first_media(db, bot, bump.media_ids)
    log_message(db, bot, lead, "out", _log_kind(bump_media), text=text, media_id=bump_media.id if bump_media else None)


def discounted(price: Decimal, step: DownsellStep) -> Decimal:
    if step.discount_type == "percent":
        value = price * (Decimal("100") - step.discount_value) / Decimal("100")
    else:
        value = price - step.discount_value
    return max(value.quantize(Decimal("0.01")), Decimal("1.00"))  # SmokePay minimum


# Each downsell sequence: job kind, job key prefix, button prefix and offer id letter.
DOWNSELL = {
    "pix": ("send_downsell", "downsell", "dplan", "d"),
    "no_pix": ("send_downsell_np", "downsellnp", "nplan", "n"),
}


async def schedule_downsells(db: AsyncSession, bot: TgBot, lead: TgLead, flow: FlowDefinition, sequence: str = "pix") -> None:
    """Queue the whole sequence once per lead; each step re-checks that the lead still qualifies."""
    kind, key, _, _ = DOWNSELL[sequence]
    run = utcnow()
    for index, step in enumerate(flow.downsell_steps(sequence)):
        run += timedelta(minutes=step.delay_minutes)
        await schedule(db, bot, kind, run, f"{key}:{lead.id}:{index}", lead, {"index": index})


async def _has_paid(db: AsyncSession, lead: TgLead) -> bool:
    return bool(await db.scalar(select(TgOrder.id).where(TgOrder.lead_id == lead.id, TgOrder.status == "paid").limit(1)))


def custom_offer_plan(index: int, offer: CustomOffer) -> Plan:
    return Plan(id=f"ds{index}", name=offer.name, price=offer.price, duration_days=offer.duration_days,
                delivery=offer.delivery, approved_text=offer.approved_text)


async def send_downsell(
    db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition, index: int, sequence: str = "pix",
) -> None:
    steps = flow.downsell_steps(sequence)
    if not 0 <= index < len(steps) or await _has_paid(db, lead):
        return
    if sequence == "no_pix" and await db.scalar(select(TgOrder.id).where(TgOrder.lead_id == lead.id).limit(1)):
        return  # generated a PIX meanwhile: the "Pix gerado" sequence takes over
    prefix = DOWNSELL[sequence][2]
    step = steps[index]
    if step.custom_offer:
        offer = step.custom_offer
        rows = [[button(f"🔥 {offer.name} · {brl(offer.price)}", step.button_style, callback_data=f"{prefix}:{index}:@")]]
    else:
        plans = [p for p in flow.plans if not step.plan_ids or p.id in step.plan_ids]
        if not plans:
            return
        rows = [
            [button(f"🔥 {p.name} por {brl(discounted(p.price, step))} (antes {brl(p.price)})", step.button_style,
                    callback_data=f"{prefix}:{index}:{p.id}")]
            for p in plans
        ]
    off = f"{step.discount_value.normalize():f}%" if step.discount_type == "percent" else brl(step.discount_value)
    text = render(step.text, lead, bot=bot, extra={"{desconto}": off})
    await send_media_then_text(db, tg, bot, lead.chat_id, step.media_ids, step.spoiler, text, {"inline_keyboard": rows})
    ds_media = await _first_media(db, bot, step.media_ids)
    log_message(db, bot, lead, "out", _log_kind(ds_media), text=text, media_id=ds_media.id if ds_media else None)
    lead.stage = "downsell"


async def send_payment_recovery(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition) -> None:
    """The lead generated a Pix and did not pay within the configured window: send one recovery
    message, optionally with a button that regenerates the Pix for their last offer."""
    recovery = flow.payment_recovery
    if not recovery.enabled or await _has_paid(db, lead):
        return
    markup = None
    if recovery.new_pix_button:
        order = await db.scalar(
            select(TgOrder).where(TgOrder.lead_id == lead.id).order_by(TgOrder.created_at.desc())
        )
        retry = (order.offer_snapshot or {}).get("retry") if order else None
        retry = retry or (f"plan:{order.offer_id}" if order else None)
        if retry:
            markup = {"inline_keyboard": [[button(recovery.button_label, "success", callback_data=retry[:64])]]}
    text = render(recovery.text, lead, bot=bot)
    await send_media_then_text(db, tg, bot, lead.chat_id, recovery.media_ids, recovery.spoiler, text, markup)
    media = await _first_media(db, bot, recovery.media_ids)
    log_message(db, bot, lead, "out", _log_kind(media), text=text, media_id=media.id if media else None)


def upsell_plan(index: int, step: UpsellStep) -> Plan:
    return Plan(id=f"up{index}", name=step.name, price=step.price, duration_days=step.duration_days,
                delivery=step.delivery, approved_text=step.approved_text)


async def schedule_upsell(db: AsyncSession, bot: TgBot, lead: TgLead, flow: FlowDefinition, index: int, chain: str) -> None:
    """Upsells never wait: each step goes out right after the payment (or the "no" tap) of the
    previous one. ``chain`` (the first order of the series) keys the jobs so double taps
    never repeat a step."""
    if 0 <= index < len(flow.upsells):
        await schedule(db, bot, "send_upsell", utcnow(), f"upsell:{chain}:{index}", lead, {"index": index, "chain": chain})


async def schedule_after_purchase(db: AsyncSession, bot: TgBot, lead: TgLead, delivery: Delivery, order: TgOrder, slot: int) -> None:
    """Queue the delivery's post-purchase message drip (text/audio) for any purchase that
    used it. Each message waits its own ``delay_seconds`` (0 = right after the previous
    one). The whole block is carried in the job so it needs no flow lookup at run time;
    ``slot`` keeps the keys distinct when one order delivers twice (plan + order bump)."""
    run = utcnow()
    for position, message in enumerate(delivery.after_purchase):
        run += timedelta(seconds=message.delay_seconds, microseconds=position)
        await schedule(
            db, bot, "send_order_msg", run, f"postbuy:{order.id}:{slot}:{position}", lead,
            {"block": message.model_dump(mode="json")},
        )


async def schedule_after_pix(db: AsyncSession, bot: TgBot, lead: TgLead, plan: Plan, order: TgOrder) -> None:
    """Queue the plan's post-Pix message sequence. Each new Pix for this order gets its own
    keyed jobs so a retry (new order id) fires the sequence again independently."""
    run = utcnow()
    for position, block in enumerate(plan.after_pix):
        run += timedelta(seconds=block.delay_seconds, microseconds=position)
        await schedule(
            db, bot, "send_order_msg", run, f"pixmsg:{order.id}:{position}", lead,
            {"block": block.model_dump(mode="json")},
        )


async def send_upsell(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition, index: int, chain: str) -> None:
    if not 0 <= index < len(flow.upsells):
        return
    step = flow.upsells[index]
    text = render(step.text, lead, step.name, step.price, bot)
    rows = [[button(f"{step.accept_label} · {brl(step.price)}", step.accept_style, callback_data=f"up:{index}:{chain}")]]
    # One step per purchase: the next step only follows a payment of this one
    # (approve_order) or an explicit "no" tap. Hidden decline = wait for the payment.
    if not step.hide_decline:
        rows.append([button(step.decline_label, callback_data=f"upn:{index}:{chain}")])
    await send_media_then_text(db, tg, bot, lead.chat_id, step.media_ids, step.spoiler, text, {"inline_keyboard": rows})
    up_media = await _first_media(db, bot, step.media_ids)
    log_message(db, bot, lead, "out", _log_kind(up_media), text=text, media_id=up_media.id if up_media else None)


async def _claim(db: AsyncSession, job: TgJob) -> bool:
    result = await db.execute(
        update(TgJob).where(TgJob.id == job.id, TgJob.status == "pending").values(status="running")
    )
    await db.commit()
    return result.rowcount == 1


async def run_job(db: AsyncSession, job: TgJob) -> None:
    bot = await db.get(TgBot, job.bot_id)
    if bot is None or not bot.is_active:
        return
    lead = await db.get(TgLead, job.lead_id) if job.lead_id else None
    if lead is not None and lead.blocked_bot:
        return
    tg = telegram(bot)
    if job.kind == "send_order_msg":
        if lead is not None:
            await send_block(db, tg, bot, lead, Block.model_validate(job.payload["block"]))
    elif job.kind in ("send_block", "send_offer", "send_downsell", "send_downsell_np", "send_upsell"):
        flow = await load_flow(db, bot, lead)
        if flow is None or lead is None:
            return
        index = int(job.payload.get("index", -1))
        if job.kind == "send_block":
            if job.payload.get("chain"):
                # Humanized sequence resuming after a timed gap: keep walking the blocks.
                if 0 <= index < len(flow.welcome):
                    await _continue_welcome(db, bot, lead, flow, index)
            elif 0 <= index < len(flow.welcome):
                await send_block(db, tg, bot, lead, flow.welcome[index])
        elif job.kind == "send_offer":
            await send_offer(db, tg, bot, lead, flow)
        elif job.kind == "send_downsell":
            await send_downsell(db, tg, bot, lead, flow, index, "pix")
        elif job.kind == "send_downsell_np":
            await send_downsell(db, tg, bot, lead, flow, index, "no_pix")
        else:
            await send_upsell(db, tg, bot, lead, flow, index, str(job.payload.get("chain", "")))
    elif job.kind == "followup":
        flow = await load_flow(db, bot, lead)
        if flow is None or lead is None:
            return
        fu = flow.follow_up
        index = int(job.payload.get("index", -1))
        if not fu.enabled or not 0 <= index < len(fu.steps):
            return
        if await _has_paid(db, lead):  # bought in the meantime: stop the chain
            return
        _set_translate_target(flow, lead)
        await send_followup_step(db, tg, bot, lead, fu.steps[index])
        nxt = index + 1
        if nxt < len(fu.steps):
            nonce = str(job.payload.get("nonce") or secrets.token_hex(4))
            run_at = utcnow() + timedelta(minutes=fu.steps[nxt].delay_minutes)
            await schedule(db, bot, "followup", run_at, f"followup:{lead.id}:{nonce}:{nxt}", lead, {"index": nxt, "nonce": nonce})
    elif job.kind == "create_pix":
        flow = await load_flow(db, bot, lead)
        resolved = resolve_offer(flow, str(job.payload.get("data", ""))) if flow and lead else "gone"
        if isinstance(resolved, str):
            return
        plan, options = resolved
        await create_order(db, tg, bot, lead, flow, plan, **options)
    elif job.kind == "payment_recovery":
        flow = await load_flow(db, bot, lead)
        if flow is not None and lead is not None:
            await send_payment_recovery(db, tg, bot, lead, flow)
    elif job.kind == "expire_order":
        await expire_order(db, tg, bot, uuid.UUID(job.payload["order_id"]))
    elif job.kind == "end_subscription":
        await end_subscription(db, tg, bot, uuid.UUID(job.payload["subscription_id"]))
    elif job.kind == "warm_cache":
        await warm_cache(db, tg, bot)
    elif job.kind == "delete_messages":
        await tg.delete_messages(int(job.payload["chat_id"]), [int(i) for i in job.payload.get("message_ids") or []])
    elif job.kind == "end_group_preview":
        await _end_group_preview(db, tg, bot, lead, job)


async def run_due_jobs(db: AsyncSession, limit: int = 50, lead_id: uuid.UUID | None = None) -> int:
    query = (
        select(TgJob)
        .where(TgJob.status == "pending", TgJob.run_at <= utcnow())
        .order_by(TgJob.run_at, TgJob.created_at)
        .limit(limit)
    )
    if lead_id is not None:
        query = query.where(TgJob.lead_id == lead_id)
    jobs = list(await db.scalars(query))
    done = 0
    for job in jobs:
        if not await _claim(db, job):
            continue
        try:
            await run_job(db, job)
            job.status = "done"
            done += 1
        except TelegramError as exc:
            await _job_failed(db, job, exc)
        except Exception as exc:  # keep the worker alive; the job retries
            logger.exception("Bot job %s failed", job.kind)
            await _job_failed(db, job, exc)
        await db.commit()
    return done


PREVIEW_FOLLOW_SECONDS = 60


async def follow_lead_jobs(db: AsyncSession, lead_id: uuid.UUID, horizon_seconds: int = 120) -> None:
    """Run a lead's jobs as each comes due (welcome delays, PIX) instead of waiting
    for the worker tick; jobs further out than ``horizon_seconds`` stay with the worker."""
    import asyncio

    deadline = utcnow() + timedelta(seconds=horizon_seconds)
    while True:
        await run_due_jobs(db, lead_id=lead_id)
        next_at = await db.scalar(
            select(TgJob.run_at)
            # short preview deletions too, so the media leave at the second the owner chose
            # (longer ones are left to the worker tick, a few seconds of slack)
            .where(
                TgJob.lead_id == lead_id, TgJob.status == "pending",
                or_(TgJob.kind != "delete_messages", TgJob.run_at <= utcnow() + timedelta(seconds=PREVIEW_FOLLOW_SECONDS)),
            )
            .order_by(TgJob.run_at)
            .limit(1)
        )
        if next_at is None:
            return
        if next_at.tzinfo is None:
            next_at = next_at.replace(tzinfo=timezone.utc)
        if next_at > deadline:
            return
        await db.commit()  # release the connection while waiting
        await asyncio.sleep(max(0.0, (next_at - utcnow()).total_seconds()) + 0.05)


async def _job_failed(db: AsyncSession, job: TgJob, exc: Exception) -> None:
    job.attempts += 1
    job.last_error = str(exc)[:500]
    if isinstance(exc, TelegramError) and exc.blocked and job.lead_id:
        lead = await db.get(TgLead, job.lead_id)
        if lead:
            lead.blocked_bot = True
        job.status = "failed"
    elif job.attempts >= JOB_MAX_ATTEMPTS:
        job.status = "failed"
    else:
        job.status = "pending"
        job.run_at = utcnow() + timedelta(seconds=15 * 2 ** job.attempts)


# ---------------------------------------------------------------- updates


async def upsert_lead(db: AsyncSession, bot: TgBot, user: dict, chat_id: int) -> TgLead:
    lead = await db.scalar(select(TgLead).where(TgLead.bot_id == bot.id, TgLead.tg_user_id == user["id"]))
    created = lead is None
    if created:
        lead = TgLead(workspace_id=bot.workspace_id, bot_id=bot.id, flow_id=bot.flow_id, tg_user_id=user["id"], chat_id=chat_id)
        db.add(lead)
    before_flow = lead.flow_id
    if bot.folder_id is not None:  # a folder bot: draw (once) a funnel from the folder for this lead
        from app.bots.folders import draw_folder_flow

        await draw_folder_flow(db, bot, lead)
    elif bot.ab_test_id is not None:  # A/B test: draw (once) variant A or B, weighted
        from app.bots.ab_tests import draw_ab_flow

        await draw_ab_flow(db, bot, lead, force=created)
    if (created or lead.flow_id != before_flow) and lead.flow_id is not None:
        from app.partners.service import owner_takes_all

        flow = await db.get(TgFlow, lead.flow_id)
        lead.seller_hidden = await owner_takes_all(db, flow, bot.workspace_id) is not None
    lead.first_name = (user.get("first_name") or "")[:255] or None
    lead.username = (user.get("username") or "")[:64] or None
    lead.language_code = (user.get("language_code") or "")[:16] or None
    lead.chat_id = chat_id
    lead.blocked_bot = False
    lead.last_seen_at = utcnow()
    await db.flush()
    return lead


def _inbound_content(message: dict) -> tuple[str, str | None, str | None]:
    """(kind, telegram file_id, text) of a lead's incoming message, for the chat log."""
    caption = (message.get("caption") or "").strip() or None
    if message.get("text"):
        return "text", None, message["text"].strip() or None
    if message.get("photo"):  # list of sizes, largest last
        sizes = message["photo"]
        return "photo", (sizes[-1].get("file_id") if sizes else None), caption
    for kind in ("voice", "audio", "video", "video_note", "document", "sticker", "animation"):
        node = message.get(kind)
        if isinstance(node, dict) and node.get("file_id"):
            return (kind if kind != "animation" else "video"), node["file_id"], caption
    return "other", None, caption


_SPINTAX = re.compile(r"\{([^{}]+\|[^{}]*)\}")


def expand_spintax(text: str, _depth: int = 0) -> str:
    """Resolve ``{a|b|c}`` groups to one random option (nesting allowed) so a smart reply
    reads differently each time. A lone ``{nome}`` (no ``|``) passes through for ``render``."""
    if not text or "{" not in text or _depth > 8:
        return text or ""
    expanded = _SPINTAX.sub(lambda m: secrets.choice(m.group(1).split("|")), text)
    return expand_spintax(expanded, _depth + 1) if expanded != text else expanded


def _fold(text: str | None) -> str:
    """Lowercase and strip accents so keyword matching ignores case and acentuação."""
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in folded if not unicodedata.combining(ch)).lower()


def match_smart_reply(smart: "SmartReplies", text: str) -> "SmartReplyRule | None":
    """First keyword rule whose any keyword is contained in ``text`` (accent/case-insensitive)."""
    folded = _fold(text)
    for rule in smart.rules:
        for keyword in rule.keywords:
            if keyword and _fold(keyword) in folded:
                return rule
    return None


async def _apply_smart_then(
    db: AsyncSession, bot: TgBot, lead: TgLead, flow: "FlowDefinition", then: str
) -> None:
    """After a smart reply: optionally re-send the plans or the whole offer to keep the funnel moving."""
    tg = telegram(bot)
    if then == "plans":
        await send_plans(tg, bot, lead, flow)
    elif then == "offer":
        await send_offer(db, tg, bot, lead, flow)


async def handle_smart_reply(db: AsyncSession, bot: TgBot, lead: TgLead, flow: "FlowDefinition", body: str) -> bool:
    """A lead typed something off-script: answer with a keyword rule or the fallback, then
    optionally nudge the funnel. Returns True when it answered (so its jobs run right away)."""
    smart = flow.smart_replies
    if not smart.enabled:
        return False
    rule = match_smart_reply(smart, body)
    reply, then = (rule.reply, rule.then) if rule else (
        (smart.fallback_text, smart.fallback_then) if smart.fallback_enabled else (None, "none")
    )
    if not reply:
        return False
    tg = telegram(bot)
    await tg.send_chat_action(lead.chat_id, "typing")
    text = render(expand_spintax(reply), lead, bot=bot)
    await tg.send_message(lead.chat_id, text)
    log_message(db, bot, lead, "out", "text", text=text)
    await _apply_smart_then(db, bot, lead, flow, then)
    return True


async def handle_update(db: AsyncSession, bot: TgBot, update_data: dict) -> uuid.UUID | None:
    """Apply one Telegram update. Returns the lead whose jobs should run right away."""
    if "my_chat_member" in update_data:
        await _handle_membership(db, bot, update_data["my_chat_member"])
        return None
    if "channel_post" in update_data:
        await remember_chat(db, bot, (update_data["channel_post"] or {}).get("chat") or {})
        return None
    chat_type = ((update_data.get("message") or {}).get("chat") or {}).get("type")
    if chat_type in ("group", "supergroup"):
        await remember_chat(db, bot, update_data["message"]["chat"])
        return None
    if "message" in update_data:
        message = update_data["message"]
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        text = (message.get("text") or "").strip()
        if chat.get("type") != "private" or not sender:
            return None
        if not text.startswith("/start"):
            # Not a funnel command: capture it for the live-chat inbox. The funnel otherwise
            # only reacts to /start and button taps — except a paused humanized sequence,
            # which this reply resumes.
            lead = await upsert_lead(db, bot, sender, chat["id"])
            kind, file_id, body = _inbound_content(message)
            log_message(db, bot, lead, "in", kind, text=body, tg_file_id=file_id)
            flow = await load_flow(db, bot, lead)
            if flow is None:
                return None
            _set_translate_target(flow, lead)
            # The lead is active again: push back the retomada timer.
            await arm_followups(db, bot, lead, flow)
            if lead.awaiting == "mimo" and text:
                if flow.mimo.enabled:
                    await handle_mimo_amount(db, telegram(bot), bot, lead, flow, text)
                    return lead.id
                lead.awaiting = None  # funil mudou e não tem mais mimo: segue o fluxo normal
            if lead.welcome_wait and await resume_welcome(db, bot, lead, flow):
                return lead.id
            # Off-script free text (a question, an objection): answer with a keyword rule or the
            # fallback so the funnel keeps a coherent conversation instead of going silent.
            if body and not await _has_paid(db, lead) and await handle_smart_reply(db, bot, lead, flow, body):
                return lead.id
            return None
        lead = await upsert_lead(db, bot, sender, chat["id"])
        log_message(db, bot, lead, "in", "text", text=text, unread=False)  # the conversation begins at /start
        parts = text.split(maxsplit=1)
        if len(parts) == 2 and not lead.source:
            lead.source = parts[1][:64]
        flow = await load_flow(db, bot, lead)  # folder bots: the funnel drawn for this lead
        if flow is None:
            return None
        _set_translate_target(flow, lead)
        if flow.age_gate.enabled and lead.age_confirmed_at is None:
            await telegram(bot).send_message(
                lead.chat_id,
                render(flow.age_gate.text, lead, bot=bot),
                {"inline_keyboard": [[{"text": flow.age_gate.button, "callback_data": "age:ok"}]]},
            )
            lead.stage = "age_gate"
            return None
        await start_welcome(db, bot, lead, flow)
        return lead.id
    if "callback_query" in update_data:
        return await _handle_callback(db, bot, update_data["callback_query"])
    return None


def _tap_label(query: dict, data: str) -> str:
    """The visible text of the button the lead tapped, read from the message's own
    keyboard; falls back to a generic label by callback prefix."""
    markup = (query.get("message") or {}).get("reply_markup") or {}
    for row in markup.get("inline_keyboard") or []:
        for btn in row or []:
            if isinstance(btn, dict) and btn.get("callback_data") == data and btn.get("text"):
                return str(btn["text"])[:200]
    prefixes = {
        "plan": "Escolheu um plano", "plans": "Ver planos", "prev": "Ver prévias",
        "bump:y": "Aceitou o order bump", "bump:n": "Recusou o order bump",
        "chk": "Verificar pagamento", "age:ok": "Confirmou maioridade",
        "up": "Aceitou o upsell", "upn": "Recusou o upsell",
        "pm:pix": "Escolheu pagar no Pix", "pm:card": "Escolheu pagar no cartão",
        "dplan": "Aceitou o downsell", "nplan": "Aceitou a oferta",
    }
    for prefix, label in prefixes.items():
        if data == prefix or data.startswith(prefix + ":"):
            return label
    return "Clicou em um botão"


async def _handle_callback(db: AsyncSession, bot: TgBot, query: dict) -> uuid.UUID | None:
    tg = telegram(bot)
    data = query.get("data") or ""
    sender = query.get("from") or {}
    chat_id = ((query.get("message") or {}).get("chat") or {}).get("id") or sender.get("id")
    if not sender:
        await tg.answer_callback(query["id"])
        return None
    lead = await upsert_lead(db, bot, sender, chat_id)
    log_message(db, bot, lead, "in", "text", text=f"👆 {_tap_label(query, data)}", unread=False)  # what the lead tapped
    flow = await load_flow(db, bot, lead)  # folder bots: this lead's drawn funnel
    if flow is None:
        await tg.answer_callback(query["id"])
        return None
    _set_translate_target(flow, lead)
    # The lead tapped a button: they are active, so reset the retomada timer. When a PIX is
    # generated the chain is cancelled further down (create_order), so no overlap with downsells.
    await arm_followups(db, bot, lead, flow)
    if data == "age:ok":
        await tg.answer_callback(query["id"])
        if lead.age_confirmed_at is None:
            lead.age_confirmed_at = utcnow()
            await start_welcome(db, bot, lead, flow)
            return lead.id
        return None
    if data == "plans":
        await tg.answer_callback(query["id"])
        await send_plans(tg, bot, lead, flow)
        return None
    if data == "prev":
        message = query.get("message") or {}
        if message.get("message_id"):
            # one tap only: the button leaves the message right away
            await tg.edit_reply_markup(chat_id, int(message["message_id"]), _without_previews(message.get("reply_markup")))
        if not (flow.previews.enabled and flow.previews.media_ids):
            await tg.answer_callback(query["id"], "As prévias não estão disponíveis agora.")
            return None
        if await previews_seen(db, lead):
            await tg.answer_callback(query["id"], "Você já viu as prévias 👀")
            return None
        await tg.answer_callback(query["id"])
        await send_previews(db, tg, bot, lead, flow)
        return lead.id
    if data == "gprev":
        message = query.get("message") or {}
        if message.get("message_id"):
            await tg.edit_reply_markup(chat_id, int(message["message_id"]), _drop_button(message.get("reply_markup"), "gprev"))
        await _start_group_preview(db, tg, bot, lead, flow, query["id"])
        return lead.id
    if data == "mimo":
        await tg.answer_callback(query["id"])
        if not flow.mimo.enabled:
            await tg.send_message(lead.chat_id, "Isto não está disponível agora.")
            return None
        lead.awaiting = "mimo"
        prompt = render(flow.mimo.prompt_text, lead, bot=bot)
        await tg.send_message(lead.chat_id, prompt)
        log_message(db, bot, lead, "out", "text", text=prompt)
        return None
    if data.startswith(("rmk:", "rmkb:")):
        from app.bots.campaigns import handle_campaign_tap

        return await handle_campaign_tap(db, tg, bot, lead, flow, query["id"], data)
    if data.startswith("plan:"):
        plan = flow.plan(data[5:])
        bump = flow.bump_for(plan) if plan is not None else None
        if plan is not None and bump is not None:
            await tg.answer_callback(query["id"])
            await send_bump_question(db, tg, bot, lead, plan, bump)
            return None
    if data.startswith("upn:"):
        parts = data.split(":", 2)
        index = int(parts[1]) if len(parts) == 3 and parts[1].isdigit() else -1
        if not 0 <= index < len(flow.upsells):
            await tg.answer_callback(query["id"], "Esta oferta não está mais disponível.")
            return None
        await tg.answer_callback(query["id"])
        await schedule_upsell(db, bot, lead, flow, index + 1, parts[2])
        return lead.id
    if data.startswith("pm:"):
        # Second step of an international offer: the lead picked Pix or Cartão.
        parts = data.split(":", 2)
        resolved = resolve_offer(flow, parts[2]) if len(parts) == 3 else "Esta oferta não está mais disponível."
        if isinstance(resolved, str):
            await tg.answer_callback(query["id"], resolved)
            return None
        plan, options = resolved
        method = "card" if parts[1] == "card" else "pix"
        await tg.answer_callback(query["id"], "Gerando o pagamento no cartão…" if method == "card" else "Gerando seu Pix…")
        await create_order(db, tg, bot, lead, flow, plan, method=method, **options)
        return lead.id
    if data.startswith(("plan:", "bump:", "dplan:", "nplan:", "up:")):
        resolved = resolve_offer(flow, data)
        if isinstance(resolved, str):
            await tg.answer_callback(query["id"], resolved)
            return None
        plan, options = resolved
        # International funnel: offer Pix vs Cartão on the main plan/bump offer before charging.
        if flow.international.enabled and data.startswith(("plan:", "bump:")):
            from app.bots import gateways

            bump = options.get("bump")
            amount_brl = plan.price + (bump.price if bump else Decimal("0"))
            cur = _lead_currency(lead.language_code, flow.international.currencies)
            card_amount = international_amount(flow, plan, bump, amount_brl, cur)
            if card_amount is not None and await gateways.stripe_available(db):
                await tg.answer_callback(query["id"])
                await _send_method_choice(tg, lead, amount_brl, card_amount, cur, data)
                return lead.id
        # Telegram already got its 200 (updates run in the background), so the charge
        # is created right here: no queue round trip before the PIX goes out.
        await tg.answer_callback(query["id"], "Gerando seu Pix…")
        started = time.perf_counter()
        await create_order(db, tg, bot, lead, flow, plan, **options)
        logger.info("pix sent in %d ms", (time.perf_counter() - started) * 1000)
        return lead.id
    if data.startswith("chk:"):
        try:
            order_id = uuid.UUID(data[4:])
        except ValueError:
            await tg.answer_callback(query["id"])
            return None
        order = await db.get(TgOrder, order_id)
        if order is None or order.lead_id != lead.id:
            await tg.answer_callback(query["id"])
            return None
        if order.status == "pending":
            await check_order(db, order)
        if order.status == "paid":
            await tg.answer_callback(query["id"], "Pagamento confirmado! ✅")
        else:
            await tg.answer_callback(query["id"], flow.payment.pending_text, alert=True)
            if flow.payment.pending_media_ids:
                await send_medias(db, tg, bot, lead.chat_id, flow.payment.pending_media_ids, flow.payment.pending_spoiler, None, None)
        return None
    await tg.answer_callback(query["id"])
    return None


def resolve_offer(flow: FlowDefinition, data: str) -> tuple[Plan, dict] | str:
    """Map an offer button to the plan and ``create_order`` options, or an error text."""
    gone = "Esta oferta não está mais disponível."
    if data.startswith("plan:"):
        plan = flow.plan(data[5:])
        return (plan, {}) if plan else "Este plano não está mais disponível."
    if data.startswith("bump:"):
        _, answer, plan_id = (data.split(":", 2) + ["", ""])[:3]
        plan = flow.plan(plan_id)
        if plan is None:
            return "Este plano não está mais disponível."
        return plan, {"bump": flow.bump_for(plan) if answer == "y" else None}
    parts = data.split(":", 2)
    index = int(parts[1]) if len(parts) == 3 and parts[1].isdigit() else -1
    if data.startswith(("dplan:", "nplan:")):
        sequence = "pix" if data.startswith("dplan:") else "no_pix"
        letter = DOWNSELL[sequence][3]
        steps = flow.downsell_steps(sequence)
        if sequence == "pix" and not steps and flow.downsells_no_pix:
            # buttons sent before the split, when a "no_pix"-only sequence still used "dplan"
            sequence, letter, steps = "no_pix", DOWNSELL["no_pix"][3], flow.downsells_no_pix
        step = steps[index] if 0 <= index < len(steps) else None
        if step is None:
            return gone
        if parts[2] == "@":
            if not step.custom_offer:
                return gone
            return custom_offer_plan(index, step.custom_offer), {"kind": "downsell", "offer_id": f"{'ds' if sequence == 'pix' else 'dn'}{index}", "retry": data}
        plan = flow.plan(parts[2])
        if plan is None:
            return gone
        return (
            plan.model_copy(update={"price": discounted(plan.price, step)}),
            {"kind": "downsell", "offer_id": f"{plan.id}-{letter}{index}", "retry": data},
        )
    if data.startswith("up:") and 0 <= index < len(flow.upsells):
        return upsell_plan(index, flow.upsells[index]), {
            "kind": "upsell", "offer_id": f"up{index}", "step": index, "chain": parts[2], "retry": data,
        }
    return gone


async def remember_chat(db: AsyncSession, bot: TgBot, chat: dict, *, refresh: bool = False) -> TgGroup | None:
    """Telegram has no "chats this bot is in" call: a group or channel is only known when the
    bot is added (my_chat_member). A bot added before it was connected here is learned from any
    message posted there, or when the owner types the @/ID (``refresh``)."""
    if chat.get("type") not in ("group", "supergroup", "channel") or "id" not in chat:
        return None
    group = await db.scalar(select(TgGroup).where(TgGroup.bot_id == bot.id, TgGroup.chat_id == chat["id"]))
    if group is not None and not refresh:
        return group
    try:
        member = await telegram(bot).get_chat_member(chat["id"], bot.tg_bot_id)
    except TelegramError:
        return group
    await _handle_membership(db, bot, {"chat": chat, "new_chat_member": member})
    return await db.scalar(select(TgGroup).where(TgGroup.bot_id == bot.id, TgGroup.chat_id == chat["id"]))


async def _handle_membership(db: AsyncSession, bot: TgBot, event: dict) -> None:
    chat = event.get("chat") or {}
    if chat.get("type") not in ("group", "supergroup", "channel"):
        return
    member = event.get("new_chat_member") or {}
    status = member.get("status")
    group = await db.scalar(select(TgGroup).where(TgGroup.bot_id == bot.id, TgGroup.chat_id == chat["id"]))
    if status in ("left", "kicked"):
        if group is not None:
            await db.delete(group)
        if bot.cache_chat_id == chat["id"]:
            bot.cache_chat_id = None
        return
    if group is None:
        group = TgGroup(workspace_id=bot.workspace_id, bot_id=bot.id, chat_id=chat["id"], title="", chat_type=chat["type"])
        db.add(group)
    group.title = (chat.get("title") or str(chat["id"]))[:255]
    group.chat_type = chat["type"]
    group.can_invite = status == "creator" or (status == "administrator" and bool(member.get("can_invite_users")))


# ---------------------------------------------------------------- payments


def payment_webhook_url() -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/bots/pay/smokepay"


async def resync_webhooks(db: AsyncSession) -> int:
    """Re-point every active bot's Telegram webhook at the current PUBLIC_BASE_URL.

    Webhooks are only set when a bot is connected/activated, so after a host move (e.g. Render ->
    VPS) they still point at the old, now-dead URL and the bots go silent. Running this on startup
    makes the move self-healing. Idempotent and fault-tolerant: one failing bot never blocks the rest.
    """
    base = get_settings().public_base_url.rstrip("/")
    bots = list(await db.scalars(select(TgBot).where(TgBot.is_active.is_(True))))
    ok = 0
    for bot in bots:
        try:
            await telegram(bot).set_webhook(f"{base}/api/bots/telegram/{bot.id}", bot.webhook_secret)
            ok += 1
        except (TelegramError, Exception) as exc:  # noqa: BLE001 - never let one bot stop the sync
            logger.warning("Webhook resync failed for bot %s (@%s): %s", bot.id, bot.username, exc)
    logger.info("Telegram webhooks resynced: %d/%d active bots -> %s", ok, len(bots), base)
    return ok


def order_parts(order: TgOrder) -> tuple[Plan, OrderBump | None, dict]:
    """Phase 1 stored the bare plan; newer orders wrap it with the bump and series data."""
    snapshot = order.offer_snapshot or {}
    if "plan" in snapshot:
        bump = OrderBump.model_validate(snapshot["bump"]) if snapshot.get("bump") else None
        return Plan.model_validate(snapshot["plan"]), bump, snapshot
    return Plan.model_validate(snapshot), None, {"kind": order.kind}


def _lead_currency(language_code: str | None, currencies: list[str]) -> str:
    """Pick the best card currency for this lead given the funnel's enabled currencies."""
    if not currencies:
        return "usd"
    lc = (language_code or "").lower()
    if "GBP" in currencies and lc.startswith("en-gb"):
        return "gbp"
    EUR_PREFIXES = (
        "pt-pt", "es-es", "fr", "de", "it", "nl", "pl", "ro", "hu",
        "cs", "el", "sv", "da", "fi", "sk", "bg", "hr", "lt", "lv", "et", "sl", "ca",
    )
    if "EUR" in currencies and any(lc.startswith(p) for p in EUR_PREFIXES):
        return "eur"
    return "usd" if "USD" in currencies else currencies[0].lower()


def _effective_welcome(flow: FlowDefinition, lead: TgLead) -> list[Block]:
    """Return the welcome blocks to send this lead.

    When international is enabled and translate is OFF and there's a per-currency
    welcome configured, use that; otherwise fall back to the flow's default welcome.
    """
    if flow.international and flow.international.enabled and not flow.international.translate:
        cur = _lead_currency(lead.language_code, flow.international.currencies)
        override = flow.international.welcomes.get(cur.upper())
        if override:
            return list(override)
    return list(flow.welcome)


def international_amount(
    flow: FlowDefinition, plan: Plan, bump: "OrderBump | None", amount_brl: Decimal, currency: str = "usd",
) -> Decimal | None:
    """Card charge amount in ``currency`` for this offer, or None when the funnel can't price it.

    ``fixed``: the plan's own per-currency price (bump converted by the rate).
    ``variable``: the BRL amount converted by the rate.
    The order's BRL amount stays the accounting figure either way.
    """
    intl = flow.international
    cur = currency.upper()
    if not intl.enabled or cur not in intl.currencies:
        return None
    rate_map: dict[str, Decimal] = {"USD": intl.usd_rate, "EUR": intl.eur_rate, "GBP": intl.gbp_rate}
    price_map: dict[str, Decimal | None] = {
        "USD": plan.price_usd, "EUR": plan.price_eur, "GBP": plan.price_gbp,
    }
    rate = rate_map[cur]
    if intl.pricing == "fixed":
        fixed = price_map[cur]
        if fixed is None:
            return None
        total = fixed + (bump.price / rate if bump else Decimal("0"))
    else:
        total = amount_brl / rate
    total = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return total if total > 0 else None


def international_usd(flow: FlowDefinition, plan: Plan, bump: "OrderBump | None", amount_brl: Decimal) -> Decimal | None:
    """Backwards-compat wrapper; prefer international_amount(currency=...)."""
    return international_amount(flow, plan, bump, amount_brl, "usd")


async def create_order(
    db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition, plan: Plan,
    *, bump: OrderBump | None = None, kind: str = "plan", offer_id: str | None = None,
    step: int | None = None, chain: str | None = None, retry: str | None = None, method: str = "pix",
) -> TgOrder | None:
    from app.bots.folders import flow_id_for

    flow_id = flow_id_for(bot, lead)
    now = utcnow()
    amount = plan.price + (bump.price if bump else Decimal("0"))
    offer_id = offer_id or (f"{plan.id}+bump" if bump else plan.id)
    name = f"{plan.name} + {bump.name}" if bump else plan.name
    order = await db.scalar(
        select(TgOrder).where(
            TgOrder.lead_id == lead.id, TgOrder.offer_id == offer_id, TgOrder.amount == amount,
            TgOrder.status == "pending", TgOrder.expires_at > now,
        ).order_by(TgOrder.created_at.desc())
    )
    if order is not None and (method == "card") != (order.gateway == "stripe"):
        order = None  # the lead switched between Pix and Cartão: generate the chosen method fresh
    # Rate-limit: at most 1 new Pix per lead every 6 s. If the lead clicks again before 6 s and
    # a pending order already exists (same or different offer), reuse the most recent one to avoid
    # duplicate charges from rapid double-clicks or slow connections.
    if order is None and lead.last_pix_at and (now - aware(lead.last_pix_at)).total_seconds() < 6:
        order = await db.scalar(
            select(TgOrder).where(
                TgOrder.lead_id == lead.id, TgOrder.status == "pending", TgOrder.expires_at > now,
            ).order_by(TgOrder.created_at.desc())
        )
        if order is None:
            # Generation is in flight but not committed yet; silently skip.
            return None
    first_pix = order is None and not await db.scalar(select(TgOrder.id).where(TgOrder.lead_id == lead.id).limit(1))
    timings: dict[str, float] = {}
    mark = time.perf_counter()
    if order is None:
        # Mark the timestamp before the gateway call so concurrent clicks within 6 s are blocked.
        lead.last_pix_at = now
        await db.flush()
        await tg.send_chat_action(lead.chat_id, "upload_photo")  # the lead sees activity while the gateway answers
        route = await billing_route(db, bot.workspace_id, flow_id, kind=kind, offer_id=offer_id, lead_id=lead.id)
        if not route.allowed:  # a shared funnel that is no longer available to this bot
            await tg.send_message(lead.chat_id, "Esta oferta não está disponível no momento.")
            if route.needs_seller_snakepay:
                await notify_owners(
                    db, bot, "⚙️ Configure a SnakePay",
                    f"@{bot.username}: configure a sua SnakePay em Gateways de pagamento para vender este funil.", "bot-gateway",
                )
            else:
                await notify_owners(db, bot, "⚠️ Funil indisponível", f"@{bot.username}: o funil compartilhado não está mais liberado.", "bot-flow")
            return None
        snapshot = {
            "plan": plan.model_dump(mode="json"), "bump": bump.model_dump(mode="json") if bump else None,
            "kind": kind, "step": step, "chain": chain, "retry": retry or f"plan:{plan.id}",
        }
        order = TgOrder(
            workspace_id=bot.workspace_id, bot_id=bot.id, lead_id=lead.id, flow_id=flow_id, kind=kind,
            offer_id=offer_id[:64], offer_name=name[:120], offer_snapshot=snapshot,
            amount=amount, expires_at=now + timedelta(minutes=flow.payment.expiration_minutes),
        )
        db.add(order)
        await db.flush()
        order.origin = route.origin
        order.shop_ref = route.shop_ref
        order.split_chief_user_id = route.chief_user_id
        order.split_percent = route.percent
        order.share_id = route.share_id
        order.seller_hidden = route.owner_all
        timings["prepare"] = time.perf_counter() - mark
        mark = time.perf_counter()
        # Card sale (lead chose "Cartão"): bill in the lead's detected currency.
        if method == "card":
            card_currency = _lead_currency(lead.language_code, flow.international.currencies)
            card_usd = international_amount(flow, plan, bump, amount, card_currency)
        else:
            card_usd = None
            card_currency = "usd"
        if method == "card" and card_usd is None:
            method = "pix"  # funnel can't price this offer abroad: fall back to Pix
        try:
            qr = await _charge(
                db, bot, order, route, amount, f"{bot.name} · {name}", flow.payment.expiration_minutes,
                method=method, card_usd=card_usd, card_currency=card_currency,
            )
        except (smokepay.SmokepayError, atenaspay.AtenaspayError, stripe_gateway.StripeError) as exc:
            order.status = "failed"
            bot.last_error = f"Gateway: {exc}"[:500]
            await db.commit()
            fail_text = (
                "Não consegui gerar o pagamento no cartão agora. Tente de novo em alguns instantes."
                if method == "card"
                else "Não consegui gerar o Pix agora. Tente de novo em alguns instantes."
            )
            await tg.send_message(lead.chat_id, fail_text)
            if not route.owner_all:  # the seller never hears about the owner's 100% funnel
                await notify_owners(db, bot, "⚠️ Falha ao gerar Pix", f"@{bot.username}: {str(exc)[:120]}", "bot-gateway")
            return None
        order.transaction_fee = route.transaction_fee or None  # after a refused split dropped it
        timings["gateway"] = time.perf_counter() - mark
        mark = time.perf_counter()
        await schedule(db, bot, "expire_order", order.expires_at, f"expire:{order.id}", lead, {"order_id": str(order.id)})
        if first_pix:
            # Generated a PIX: the "Pix não gerado" sequence stops, the "Pix gerado" one starts.
            # Follow-ups stop too — the downsell sequences now own re-engaging this lead.
            await cancel_lead_jobs(db, lead, ("send_downsell_np", "followup"))
            if kind in ("plan", "downsell") and flow.downsells:
                await schedule_downsells(db, bot, lead, flow, "pix")
            # Behavioural trigger: generated a Pix but did not pay -> one recovery nudge.
            if flow.payment_recovery.enabled:
                await schedule(
                    db, bot, "payment_recovery",
                    now + timedelta(minutes=flow.payment_recovery.delay_minutes),
                    f"payrec:{lead.id}", lead,
                )
        # Per-plan message sequence sent on every new Pix generated for this plan.
        await schedule_after_pix(db, bot, lead, plan, order)
        await db.commit()
        timings["save"] = time.perf_counter() - mark
        mark = time.perf_counter()
    else:
        qr = None
    lead.stage = "pix"
    if order.gateway == "stripe":
        return await _send_stripe_checkout(db, tg, bot, lead, flow, order)
    pay = flow.payment
    caption = render(pay.pix_text, lead, order.offer_name, order.amount, bot)
    code = order.pix_copy_paste or ""
    # Record the payment message in the live-chat inbox (plan orders only; upsell/downsell are hidden).
    if order.kind == "plan":
        log_message(db, bot, lead, "out", "text",
                    text=((caption + "\n\n") if caption else "") + (f"PIX: {code}" if code else ""))

    # Optional warm-up message (media + text) sent right before the Pix itself.
    if pay.intro_enabled and (pay.intro_text or pay.intro_media_ids):
        intro_text = render(pay.intro_text, lead, order.offer_name, order.amount, bot)
        intro_ids = list(pay.intro_media_ids)
        await send_media_then_text(db, tg, bot, lead.chat_id, intro_ids, pay.intro_spoiler, intro_text, None)
        first = await _first_media(db, bot, intro_ids)
        log_message(db, bot, lead, "out", _log_kind(first), text=intro_text, media_id=first.id if first else None)

    long_code = len(code) > 256  # copy_text is limited to 256 chars; fall back to tap-to-copy text
    copy_row = [{"text": pay.copy_button, "copy_text": {"text": code[:256]}}]
    check_row = [{"text": pay.check_button, "callback_data": f"chk:{order.id}"}]
    support_rows = [[button("💬 Suporte", url=f"https://t.me/{flow.support_username}")]] if flow.support_username else []
    show_steps, show_qr = pay.show_steps(), pay.show_qr()
    try:
        # Step-by-step: instructions, then the code in a copy box. The action buttons ride on
        # this message only when the QR is not also being sent (otherwise the QR carries them).
        if show_steps:
            steps = render(pay.steps_text, lead, order.offer_name, order.amount, bot)
            if steps:
                await tg.send_message(lead.chat_id, steps)
            code_intro = html.escape(pay.code_intro)
            await tg.send_message(
                lead.chat_id, (code_intro + "\n\n" if code_intro else "") + f'<pre><code class="language-copy">{html.escape(code)}</code></pre>'
            )
            if not show_qr:
                rows = [check_row] + ([] if long_code else [copy_row]) + support_rows
                await tg.send_message(
                    lead.chat_id,
                    render(pay.after_code_text, lead, order.offer_name, order.amount, bot) or "👇",
                    {"inline_keyboard": rows},
                )
        # QR image + text + code; carries the action buttons (last message of the step).
        if show_qr:
            rows = ([] if long_code else [copy_row]) + [check_row] + support_rows
            keyboard = {"inline_keyboard": rows}
            body = (caption + "\n\n" if caption else "") + f"<code>{html.escape(code)}</code>"
            png = pix_qr_png(code, qr)
            if png:
                try:
                    if len(body) <= 1024:  # QR, text, code and buttons in one message
                        await tg.send_media("sendPhoto", "photo", lead.chat_id, InputFile("pix.png", png, "image/png"), body, keyboard)
                        return order
                    await tg.send_media("sendPhoto", "photo", lead.chat_id, InputFile("pix.png", png, "image/png"), caption)
                    body = f"<code>{html.escape(code)}</code>"
                except TelegramError:
                    pass
            await tg.send_message(lead.chat_id, body, keyboard)
        return order
    finally:
        timings["telegram"] = time.perf_counter() - mark
        logger.info("pix send: %s", " ".join(f"{k}={v * 1000:.0f}ms" for k, v in timings.items()))


async def _send_stripe_checkout(
    db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, flow: FlowDefinition, order: TgOrder
) -> TgOrder:
    """Card sale: send the Stripe Checkout link as a button (no Pix code/QR)."""
    url = order.pix_copy_paste or ""
    caption = render(flow.payment.pix_text, lead, order.offer_name, order.amount, bot)
    rows = [
        [button("💳 Pagar com cartão", url=url)],
        [{"text": flow.payment.check_button, "callback_data": f"chk:{order.id}"}],
    ]
    if flow.support_username:
        rows.append([button("💬 Suporte", url=f"https://t.me/{flow.support_username}")])
    await tg.send_message(lead.chat_id, caption or "Pague com cartão no botão abaixo 👇", {"inline_keyboard": rows})
    log_message(db, bot, lead, "out", "text", text=(caption or "Pagar com cartão") + (f"\n{url}" if url else ""))
    return order


_CURRENCY_SYMBOL = {"usd": "US$", "eur": "€", "gbp": "£"}


async def _send_method_choice(
    tg: TelegramClient, lead: TgLead, amount_brl: Decimal, card_amount: Decimal, currency: str, data: str
) -> None:
    """Ask the lead to pay in BRL via Pix or on the card in the detected currency."""
    sym = _CURRENCY_SYMBOL.get(currency.lower(), currency.upper())
    rows = [
        [button(f"🇧🇷 Pix · {brl(amount_brl)}", "primary", callback_data=f"pm:pix:{data}")],
        [button(f"💳 Cartão · {sym} {card_amount:.2f}", "success", callback_data=f"pm:card:{data}")],
    ]
    await tg.send_message(lead.chat_id, "Como você prefere pagar?", {"inline_keyboard": rows})


async def _charge(
    db: AsyncSession, bot: TgBot, order: TgOrder, route, amount: Decimal, description: str, expiration_minutes: int,
    *, method: str = "pix", card_usd: Decimal | None = None, card_currency: str = "usd",
) -> str | None:
    """Create the Pix with the operation's gateways in order (principal, then backups; see
    ``gateways.gateway_order``). Returns SmokePay's QR image, if any.

    When ``method == "card"`` the lead chose the international card option: the charge goes to
    Stripe in ``card_usd`` (the actual billed amount) with ``card_currency`` (usd/eur/gbp) and
    there is no Pix fallback. The Pix path skips Stripe entirely.
    """
    from app.bots import gateways
    from app.models import Workspace

    workspace = await db.get(Workspace, bot.workspace_id)
    flow = await db.get(TgFlow, order.flow_id) if order.flow_id else None
    if method == "card":
        if await _charge_with_stripe(db, bot, order, amount, description, flow, charge_amount=card_usd, currency=card_currency):
            return None
        raise stripe_gateway.StripeError("Não foi possível gerar o pagamento no cartão.")
    order_gateways = await gateways.gateway_order(db, workspace, flow) if workspace else ["smokepay"]
    error: RuntimeError | None = None
    for name in order_gateways:
        if name == "snakepay":
            if await _charge_with_snakepay(db, bot, order, route, amount, flow):
                return None
            continue
        if name == "atenaspay":
            if await _charge_with_atenaspay(db, bot, order, route, amount, description, expiration_minutes):
                return None
            continue
        if name == "stripe":
            continue  # Stripe is the card option (chosen explicitly), never a silent Pix fallback
        if name == "nexuspag":
            if await _charge_with_nexuspag(db, bot, order, route, amount, description, expiration_minutes):
                return None
            continue
        try:
            net_estimate = await gateways.estimated_net(db, "smokepay", amount)
            return await _charge_with_smokepay(order, route, amount, description, expiration_minutes, net_estimate)
        except smokepay.SmokepayError as exc:
            error = exc
            order.gateway_attempts = [*(order.gateway_attempts or []), "smokepay"]
            logger.warning("SmokePay charge failed (%s) for order %s; trying the next gateway, if any.", exc, order.id)
    raise error or smokepay.SmokepayError("Nenhum gateway disponível para esta venda.")


def atenaspay_webhook_url() -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/bots/pay/atenaspay"


def nexuspag_webhook_url() -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/bots/pay/nexuspag"


async def _charge_with_atenaspay(
    db: AsyncSession, bot: TgBot, order: TgOrder, route, amount: Decimal, description: str, expiration_minutes: int,
) -> bool:
    from app.bots import atenaspay, gateways

    if not atenaspay.configured():
        return False
    try:
        charge = await atenaspay.create_pix(
            amount=amount,
            external_id=f"{ORDER_PREFIX}{order.id}",
            description=description,
            webhook_url=atenaspay_webhook_url(),
            expiration_seconds=expiration_minutes * 60,
            shop_id=route.shop_ref,
            splits=route.gateway_splits(await gateways.estimated_net(db, "atenaspay", amount)),
        )
    except atenaspay.AtenaspayError as exc:
        logger.warning("Athenas Pay charge failed (%s) for order %s; trying the next gateway, if any.", exc, order.id)
        bot.last_error = f"Athenas Pay: {exc}"[:500]
        order.gateway_attempts = [*(order.gateway_attempts or []), "atenaspay"]
        return False

    order.gateway = "atenaspay"
    order.shop_ref = route.shop_ref
    order.gateway_transaction_id = charge.transaction_id[:64]
    order.gateway_fee = charge.fee
    order.net_amount = charge.net_amount
    if route.owner_all:
        order.partner_net = Decimal("0.00")
        owner_net = charge.owner_net
        if owner_net is None and charge.net_amount is not None:
            owner_net = charge.net_amount - (charge.split_total or Decimal("0.00"))
        order.split_amount = owner_net
        if charge.net_amount is not None and owner_net is not None:
            order.platform_fee = (charge.net_amount - owner_net).quantize(Decimal("0.01")) or None
    elif route.percent is not None:
        commission, partner = route.preview(charge.net_amount)
        order.split_amount = (
            charge.split_total - route.transaction_fee
            if charge.split_total is not None else commission
        )
        order.partner_net = charge.owner_net if charge.owner_net is not None else partner
        order.platform_fee = route.transaction_fee or None
    elif route.splits:
        order.platform_fee = charge.split_total if charge.split_total is not None else route.platform_fee(charge.net_amount)
        if charge.owner_net is not None:
            order.partner_net = charge.owner_net
        elif order.platform_fee is not None and charge.net_amount is not None:
            order.partner_net = charge.net_amount - order.platform_fee
    order.pix_copy_paste = charge.copy_paste
    return True


def stripe_webhook_url() -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/api/bots/pay/stripe"


def _stripe_return_url(bot: TgBot) -> str:
    """Where Stripe sends the buyer after paying/cancelling: back into the bot chat."""
    if bot.username:
        return f"https://t.me/{bot.username}"
    return get_settings().public_base_url.rstrip("/") + "/"


async def _charge_with_stripe(
    db: AsyncSession, bot: TgBot, order: TgOrder, amount: Decimal, description: str, flow: TgFlow | None,
    *, charge_amount: Decimal | None = None, currency: str = "brl",
) -> bool:
    """Card checkout. ``amount`` is always the BRL figure kept on the order (the books run on it);
    ``charge_amount``/``currency`` is what the card is actually billed (USD for international sales)."""
    from app.bots import gateways, stripe_gateway

    if not await gateways.stripe_available(db):
        return False
    return_url = _stripe_return_url(bot)
    try:
        session = await stripe_gateway.create_checkout_session(
            amount=charge_amount if charge_amount is not None else amount,
            currency=currency,
            external_id=f"{ORDER_PREFIX}{order.id}",
            description=description,
            success_url=return_url,
            cancel_url=return_url,
        )
    except stripe_gateway.StripeError as exc:
        logger.warning("Stripe charge failed (%s) for order %s; trying the next gateway, if any.", exc, order.id)
        bot.last_error = f"Stripe: {exc}"[:500]
        order.gateway_attempts = [*(order.gateway_attempts or []), "stripe"]
        return False
    order.gateway = "stripe"
    order.gateway_transaction_id = session.session_id[:64]
    # No Stripe Connect split here: the platform account collects and each seller's share is
    # settled in-app. The Stripe fee is unknown until the balance transaction, so the sale is
    # recorded at face value and the commission runs on it (approve_order).
    order.net_amount = amount
    # Reuse pix_copy_paste to carry the Checkout URL to the bot (Stripe has no Pix code).
    order.pix_copy_paste = session.url

async def _charge_with_nexuspag(
    db: AsyncSession, bot: TgBot, order: TgOrder, route, amount: Decimal, description: str, expiration_minutes: int,
) -> bool:
    from app.bots import gateways, nexuspag

    if not await gateways.nexuspag_available(db):
        return False
    try:
        charge = await nexuspag.create_pix(
            amount=amount,
            external_id=f"{ORDER_PREFIX}{order.id}",
            description=description,
            webhook_url=nexuspag_webhook_url(),
            expiration_seconds=expiration_minutes * 60,
            shop_id=route.shop_ref,
            splits=route.gateway_splits(await gateways.estimated_net(db, "nexuspag", amount)),
        )
    except nexuspag.NexuspagError as exc:
        logger.warning("NexusPag charge failed (%s) for order %s; trying the next gateway, if any.", exc, order.id)
        bot.last_error = f"NexusPag: {exc}"[:500]
        order.gateway_attempts = [*(order.gateway_attempts or []), "nexuspag"]
        return False

    order.gateway = "nexuspag"
    order.shop_ref = route.shop_ref
    order.gateway_transaction_id = charge.transaction_id[:64]
    order.gateway_fee = charge.fee
    order.net_amount = charge.net_amount
    if route.owner_all:
        order.partner_net = Decimal("0.00")
        owner_net = charge.owner_net
        if owner_net is None and charge.net_amount is not None:
            owner_net = charge.net_amount - (charge.split_total or Decimal("0.00"))
        order.split_amount = owner_net
        if charge.net_amount is not None and owner_net is not None:
            order.platform_fee = (charge.net_amount - owner_net).quantize(Decimal("0.01")) or None
    elif route.percent is not None:
        commission, partner = route.preview(charge.net_amount)
        order.split_amount = (
            charge.split_total - route.transaction_fee
            if charge.split_total is not None else commission
        )
        order.partner_net = charge.owner_net if charge.owner_net is not None else partner
        order.platform_fee = route.transaction_fee or None
    elif route.splits:
        order.platform_fee = charge.split_total if charge.split_total is not None else route.platform_fee(charge.net_amount)
        if charge.owner_net is not None:
            order.partner_net = charge.owner_net
        elif order.platform_fee is not None and charge.net_amount is not None:
            order.partner_net = charge.net_amount - order.platform_fee
    order.pix_copy_paste = charge.copy_paste
    return True


async def _charge_with_smokepay(
    order: TgOrder, route, amount: Decimal, description: str, expiration_minutes: int, net_estimate: Decimal | None = None,
) -> str | None:
    pix = dict(
        amount=amount,
        external_id=f"{ORDER_PREFIX}{order.id}",
        description=description,
        webhook_url=payment_webhook_url(),
        expiration_seconds=expiration_minutes * 60,
        shop_id=route.shop_ref,
    )
    try:
        charge = await smokepay.create_pix(**pix, splits=route.gateway_splits(net_estimate))
    except smokepay.SmokepayError as refused:
        # A refused split (400) creates no charge: never lose the sale over the
        # transaction fee; charge without it and leave a trace to look into.
        if refused.status != 400 or not route.transaction_fee:
            raise
        logger.warning("SmokePay refused the splits with the transaction fee (%s); charging without it.", refused)
        route.drop_transaction_fee()
        charge = await smokepay.create_pix(**pix, splits=route.gateway_splits(net_estimate))
    order.gateway = "smokepay"
    order.shop_ref = route.shop_ref
    order.gateway_transaction_id = charge.transaction_id or None
    order.gateway_fee = charge.fee
    order.net_amount = charge.net_amount
    if route.owner_all:  # the whole sale is the funnel owner's; the seller gets nothing
        fee = route.transaction_fee
        order.partner_net = Decimal("0.00")
        if charge.owner_net is not None:
            order.split_amount = charge.owner_net
        elif charge.net_amount is not None:
            order.split_amount = charge.net_amount - fee
        order.platform_fee = fee or None
    elif route.percent is not None:
        commission, partner = route.preview(charge.net_amount)
        # SmokePay's preview sums every split: the transaction fee is the platform's, not the chief's
        order.split_amount = (
            charge.split_total - route.transaction_fee if charge.split_total is not None else commission
        )
        order.partner_net = charge.owner_net if charge.owner_net is not None else partner
        order.platform_fee = route.transaction_fee or None
    elif route.splits:  # platform fee and/or transaction fee (the seller's own funnel)
        fee = charge.split_total if charge.split_total is not None else route.platform_fee(charge.net_amount)
        order.platform_fee = fee
        if charge.owner_net is not None:
            order.partner_net = charge.owner_net
        elif fee is not None and charge.net_amount is not None:
            order.partner_net = charge.net_amount - fee
    order.pix_copy_paste = charge.copy_paste
    return charge.qr_code_base64


# Workspaces whose SnakePay split was just refused (bad ShopID): SmokePay charges their
# sales for a while instead of paying for one more refused call on every Pix.
SNAKEPAY_PAUSE_SECONDS = 600
_snakepay_paused: dict[uuid.UUID, float] = {}


def snakepay_paused(workspace_id: uuid.UUID) -> bool:
    return _snakepay_paused.get(workspace_id, 0.0) > time.monotonic()


async def _charge_with_snakepay(
    db: AsyncSession, bot: TgBot, order: TgOrder, route, amount: Decimal, flow: TgFlow | None
) -> bool:
    """Charge with SnakePay when every share can be paid (see app/bots/gateways.py).
    False = try the next gateway, also when SnakePay refuses."""
    from app.bots import gateways, snakepay
    from app.models import Workspace

    workspace = await db.get(Workspace, bot.workspace_id)
    if workspace is None:
        return False
    try:
        plan = await gateways.snakepay_plan(db, workspace, route, amount, flow, chosen=True)
    except RuntimeError:
        logger.exception("Could not load saved SnakePay credentials for workspace %s", workspace.id)
        bot.last_error = "SnakePay: saved credentials could not be decrypted."
        return False
    if plan is None:
        return False
    paused = _snakepay_paused.get(bot.workspace_id, 0.0)
    if paused > time.monotonic():
        return False  # refused a moment ago: go straight to SmokePay instead of waiting on a new refusal
    if plan.api_key and plan.webhook_secret:
        from app.core.crypto import encrypt_value

        order.snakepay_api_key_encrypted = encrypt_value(plan.api_key)
        order.snakepay_webhook_secret_encrypted = encrypt_value(plan.webhook_secret)
    try:
        try:
            charge = await snakepay.create_charge(
                amount=amount, external_reference=f"{ORDER_PREFIX}{order.id}", split=plan.split or None,
                api_key=plan.api_key,
            )
        except snakepay.SnakepayError as first:
            # A 400 creates no charge, so one retry is safe: the API may want the ShopID in
            # the other spelling (snakepay_<hex> vs dashed UUID).
            if first.status != 400 or not plan.split:
                raise
            logger.warning("SnakePay refused the split (%s); retrying with the other ShopID format.", first)
            plan.split = [{**item, "recipient_id": snakepay.alternate_recipient(item["recipient_id"])} for item in plan.split]
            charge = await snakepay.create_charge(
                amount=amount, external_reference=f"{ORDER_PREFIX}{order.id}", split=plan.split,
                api_key=plan.api_key,
            )
            plan.seller_recipient = snakepay.alternate_recipient(plan.seller_recipient) if plan.seller_recipient else None
            plan.chief_recipient = snakepay.alternate_recipient(plan.chief_recipient) if plan.chief_recipient else None
    except snakepay.SnakepayError as exc:
        # The sale must not be lost: SmokePay charges this order instead.
        order.snakepay_api_key_encrypted = None
        order.snakepay_webhook_secret_encrypted = None
        logger.warning(
            "SnakePay charge failed (%s) for workspace %s with %d split recipient(s); falling back to SmokePay.",
            exc, bot.workspace_id, len(plan.split),
        )
        bot.last_error = f"SnakePay: {exc}"[:500]
        order.gateway_attempts = [*(order.gateway_attempts or []), "snakepay"]
        if exc.status == 400:  # bad ShopID/split: the next sales would be refused the same way
            _snakepay_paused[bot.workspace_id] = time.monotonic() + SNAKEPAY_PAUSE_SECONDS
        return False
    _snakepay_paused.pop(bot.workspace_id, None)
    gateways.apply_snake_charge(order, route, plan, charge)
    return True


def pix_qr_png(code: str, fallback_b64: str | None = None) -> bytes | None:
    """Large, sharp QR (crisp square modules, ~1000px) from the copy-paste code;
    falls back to the gateway image when the code is missing."""
    if code:
        try:
            import segno

            qr = segno.make(code, error="m", micro=False)
            width = qr.symbol_size(border=4)[0]
            out = io.BytesIO()
            qr.save(out, kind="png", scale=max(8, 1000 // width), border=4)
            return out.getvalue()
        except Exception:  # pragma: no cover - library missing or odd payload
            logger.warning("QR generation failed; using the gateway image")
    if fallback_b64:
        try:
            return base64.b64decode(fallback_b64.split(",", 1)[-1])
        except ValueError:
            return None
    return None


async def _paid_charge(order: TgOrder) -> tuple[Decimal, str | None, Decimal | None, Decimal | None] | None:
    """Ask the order's gateway whether it was paid: (amount, payer, fee, net), or None.
    Network only (no database), so many orders can be asked at once."""
    if order.gateway == "atenaspay":
        from app.bots import atenaspay

        if not order.gateway_transaction_id:
            return None
        try:
            charge = await atenaspay.get_pix(order.gateway_transaction_id)
        except atenaspay.AtenaspayError:
            return None
        if charge.status == "paid":
            return charge.amount or order.amount, charge.payer_name, charge.fee, charge.net_amount
        return None
    if order.gateway == "snakepay":
        from app.bots import snakepay

        if not order.gateway_transaction_id:
            return None
        try:
            from app.core.crypto import decrypt_value

            api_key = decrypt_value(order.snakepay_api_key_encrypted) if order.snakepay_api_key_encrypted else None
            snake = await snakepay.get_charge(order.gateway_transaction_id, api_key=api_key)
        except (RuntimeError, ValueError):
            logger.exception("Could not decrypt SnakePay API key for order %s", order.id)
            return None
        except snakepay.SnakepayError:
            return None
        if snake.status == "paid":
            net = snake.net_amount
            fee = (snake.amount - net).quantize(Decimal("0.01")) if snake.amount is not None and net is not None else None
            return snake.amount or order.amount, None, fee, net
        return None
    try:
        charge = await smokepay.get_pix(f"{ORDER_PREFIX}{order.id}")
    except smokepay.SmokepayError:
        return None
    if charge.status == "paid":
        return charge.amount, charge.payer_name, charge.fee, charge.net_amount
    return None


async def check_order(db: AsyncSession, order: TgOrder) -> None:
    """Ask the gateway directly (the "Já paguei" button and the reconciliation job)."""
    paid = await _paid_charge(order)
    if paid is not None:
        await approve_order(db, order.id, *paid)
        await db.refresh(order)


async def approve_order(
    db: AsyncSession, order_id: uuid.UUID, paid_amount: Decimal, payer_name: str | None = None,
    fee: Decimal | None = None, net: Decimal | None = None,
) -> bool:
    """Mark paid and deliver. Returns False when another call already handled it."""
    order = await db.get(TgOrder, order_id)
    if order is None:
        return False
    if abs(Decimal(paid_amount) - order.amount) > Decimal("0.01"):
        await db.execute(
            update(TgOrder).where(TgOrder.id == order_id, TgOrder.status.in_(("pending", "expired"))).values(status="review")
        )
        await db.commit()
        logger.warning("Order %s paid with a different amount; left for review.", order_id)
        return False
    result = await db.execute(
        update(TgOrder)
        .where(TgOrder.id == order_id, TgOrder.status.in_(("pending", "expired", "failed")))
        .values(status="paid", paid_at=utcnow(), payer_name=(payer_name or "")[:255] or None,
                gateway_fee=fee if fee is not None else TgOrder.gateway_fee,
                net_amount=net if net is not None else TgOrder.net_amount)
    )
    await db.commit()
    if result.rowcount != 1:
        return False
    await db.refresh(order)
    if order.split_percent is not None and order.net_amount is not None and order.partner_net is None:
        # The chief's commission is over the net after every fee (gateway and Flash fee).
        fee = order.transaction_fee or Decimal("0.00")
        base = order.net_amount - fee
        commission = (base * order.split_percent / Decimal(100)).quantize(Decimal("0.01"), ROUND_DOWN) if base > 0 else Decimal("0.00")
        order.split_amount, order.partner_net = commission, order.net_amount - commission - fee
    try:
        # A whole-bot partnership splits this sale's net on top (separate ledger); never let
        # a split error undo a paid sale or its delivery.
        from app.partners.bot_share_service import notify_partner_sales, record_sale_split

        created_splits = await record_sale_split(db, order)
        if created_splits:
            await db.commit()
            await notify_partner_sales(db, created_splits)  # in-app + push + webhook, best-effort
    except Exception:
        await db.rollback()
        logger.exception("Bot-partner split failed for order %s; the sale is unaffected.", order.id)
    bot = await db.get(TgBot, order.bot_id)
    lead = await db.get(TgLead, order.lead_id)
    if bot is None or lead is None:
        return True
    if order.kind == "mimo":
        # A mimo is a tip: no delivery, no upsell, and the lead stays wherever they were in
        # the funnel (their downsell/upsell jobs keep running). Just thank them.
        await db.execute(update(TgJob).where(TgJob.idempotency_key == f"expire:{order.id}").values(status="cancelled"))
        tg = telegram(bot)
        flow = await load_flow(db, bot, lead)
        if flow and flow.mimo.thanks_text:
            _set_translate_target(flow, lead)
            thanks = render(flow.mimo.thanks_text, lead, order.offer_name, order.amount, bot)
            await tg.send_message(lead.chat_id, thanks)
            log_message(db, bot, lead, "out", "text", text=thanks)
        order.delivered_at = utcnow()
        await db.commit()
        await notify_sale(db, bot, order)
        return True
    lead.stage = "paid"
    await db.execute(update(TgJob).where(TgJob.idempotency_key == f"expire:{order.id}").values(status="cancelled"))
    await cancel_lead_jobs(db, lead, ("send_downsell", "send_downsell_np", "followup"))
    tg = telegram(bot)
    flow = await load_flow(db, bot, lead)
    plan, bump, info = order_parts(order)
    delivery = plan.delivery or (flow.default_delivery if flow else None)
    _bump_delivery = (bump.delivery or (flow.default_delivery if flow else None)) if bump else None
    # When an upsell follows, there is no "payment approved" message: the next offer goes
    # out at once, so the buyer feels no pause.
    upsell_next = bool(flow and flow.upsells) and (
        info.get("kind") == "upsell" or delivery is None or delivery.type == "upsell" or delivery.start_upsell
        or (_bump_delivery is not None and (_bump_delivery.type == "upsell" or _bump_delivery.start_upsell))
    )
    approved = flow.payment.approved_enabled if flow else None
    # The offer (plan/upsell/downsell) can carry its own "payment approved" message;
    # otherwise the funnel's default one is used.
    approved_text = (plan.approved_text if plan and plan.approved_text else (flow.payment.approved_text if flow else None))
    send_approved = bool(flow) and bool(approved_text) and (
        approved is True or (approved is None and not upsell_next)
    )
    try:
        if send_approved:
            approved_body = render(approved_text, lead, order.offer_name, order.amount, bot)
            approved_media = (plan.approved_media_ids if plan and plan.approved_media_ids else (flow.payment.approved_media_ids if flow else []))
            approved_spoiler = (plan.approved_spoiler if plan and plan.approved_media_ids else (flow.payment.approved_spoiler if flow else False))
            if approved_media:
                # Image + text in the same message (caption); long text falls back to media then text.
                await send_media_then_text(
                    db, tg, bot, lead.chat_id, approved_media, approved_spoiler, approved_body, None,
                )
            else:
                await tg.send_message(lead.chat_id, approved_body)
        if delivery and delivery.type != "upsell":
            await deliver(db, tg, bot, lead, order, plan, delivery)
            # Any purchase (plan, upsell or downsell) fires this delivery's post-purchase drip.
            await schedule_after_purchase(db, bot, lead, delivery, order, 0)
        if bump and _bump_delivery is not None:
            # The bump's own delivery, or the funnel's default one (not sent twice when the
            # plan already delivered that same default). "upsell" type is handled via upsell_next.
            if _bump_delivery.type != "upsell" and not _bump_delivery.start_upsell and not (
                bump.delivery is None and _bump_delivery is delivery
            ):
                await deliver(db, tg, bot, lead, order, plan.model_copy(update={"name": bump.name}), _bump_delivery)
                await schedule_after_purchase(db, bot, lead, _bump_delivery, order, 1)
        order.delivered_at = utcnow()
    except TelegramError as exc:
        bot.last_error = str(exc)[:500]
        logger.warning("Delivery for order %s failed: %s", order.id, exc)
    if flow and upsell_next:
        if info.get("kind") == "upsell":
            await schedule_upsell(db, bot, lead, flow, int(info.get("step") or 0) + 1, str(info.get("chain") or order.id.hex))
        else:
            await schedule_upsell(db, bot, lead, flow, 0, order.id.hex)
    await db.commit()
    # The next step of the sequence goes out right after the payment, no tap needed.
    try:
        await run_due_jobs(db, lead_id=lead.id)
    except Exception:
        await db.rollback()
        logger.exception("Immediate post-payment send failed for order %s; the worker will retry.", order.id)
    await notify_sale(db, bot, order)
    return True


async def notify_sale(db: AsyncSession, bot: TgBot, order: TgOrder) -> None:
    """In-app notice + push for the seller, and the chief's commission when split. Best effort."""
    from app.models import User, Workspace
    from app.partners.service import notify_user

    if bot.hidden_by_admin:
        return  # hidden by the Super Admin: the operation never hears about it
    try:
        workspace = await db.get(Workspace, bot.workspace_id)
        if order.seller_hidden:  # the funnel's owner took 100%: only the owner hears about it
            if order.split_chief_user_id:
                socio = await db.get(User, workspace.owner_id) if workspace else None
                socio_name = socio.nickname if socio else "sócio"
                await notify_user(
                    db, order.split_chief_user_id, "sale", f"⚡️Nova venda - {socio_name}!", f"Venda de {brl(order.amount)} 🤑", "/carteira",
                    order_id=order.id,
                )
                await db.commit()
            return
        if workspace is not None:
            # Report the plan price, not the net payout after gateway fees and commission.
            await notify_user(
                db, workspace.owner_id, "sale", "⚡ Nova venda!",
                f"Venda de {brl(order.amount)} 🤑", "/bot",
                order_id=order.id,
            )
        if order.split_chief_user_id and order.split_amount:
            seller = await db.get(User, workspace.owner_id) if workspace else None
            first = (seller.full_name.split() or ["sócio"])[0] if seller else "sócio"
            await notify_user(
                db, order.split_chief_user_id, "commission", "💰 Comissão recebida!",
                f"Você recebeu {brl(order.split_amount)} 🤑 da venda de {first}", "/carteira",
            )
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("Sale notification failed")


async def deliver(db: AsyncSession, tg: TelegramClient, bot: TgBot, lead: TgLead, order: TgOrder, plan: Plan, delivery: Delivery) -> None:
    text = render(delivery.text, lead, plan.name, order.amount, bot)
    if delivery.type == "group":
        await _deliver_group(db, tg, bot, lead, order, plan, delivery, text)
        return
    protect = delivery.type == "pack"
    medias = await _media_rows(db, bot, delivery.media_ids)
    if text:
        await tg.send_message(lead.chat_id, text, protect=protect)
        log_message(db, bot, lead, "out", "text", text=text)
    if medias:
        log_message(db, bot, lead, "out", "voice" if medias[0].kind == "audio" else medias[0].kind,
                    text=None, media_id=medias[0].id)
    for start in range(0, len(medias), 10):
        chunk = medias[start:start + 10]
        if len(chunk) == 1:
            await send_media_message(db, tg, bot, lead.chat_id, chunk[0].kind, chunk[0], protect=protect)
        else:
            await send_album(db, tg, bot, lead.chat_id, chunk, None, protect=protect)
    if delivery.link:
        await tg.send_message(
            lead.chat_id, delivery.link.label,
            {"inline_keyboard": [[{"text": delivery.link.label, "url": str(delivery.link.url)}]]},
            protect=protect,
        )


async def _deliver_group(db, tg, bot, lead, order, plan: Plan, delivery: Delivery, text: str) -> None:
    now = utcnow()
    chat_id = int(delivery.group_chat_id)
    if bot.delivery_group_chat_id and (
        chat_id == 0 or await db.scalar(select(TgFlow.workspace_id).where(TgFlow.id == order.flow_id)) != bot.workspace_id
    ):
        chat_id = int(bot.delivery_group_chat_id)  # partner's own group for a shared funnel
    subscription = await db.scalar(
        select(TgSubscription).where(
            TgSubscription.lead_id == lead.id, TgSubscription.chat_id == chat_id, TgSubscription.status == "active"
        )
    )
    if subscription is None:
        subscription = TgSubscription(
            workspace_id=bot.workspace_id, bot_id=bot.id, lead_id=lead.id, order_id=order.id,
            chat_id=chat_id, starts_at=now, ends_at=now,
        )
        db.add(subscription)
    # Renewal before the end extends from the current end date.
    base = max(aware(subscription.ends_at) or now, now)
    subscription.ends_at = None if plan.duration_days is None else base + timedelta(days=plan.duration_days)
    subscription.order_id = order.id
    link = await tg.create_invite_link(chat_id, f"FP {order.id.hex[:8]}", int((now + INVITE_LINK_TTL).timestamp()))
    subscription.invite_link = link
    await db.flush()
    if subscription.ends_at is not None:
        await schedule(
            db, bot, "end_subscription", subscription.ends_at,
            f"end:{subscription.id}:{int(subscription.ends_at.timestamp())}", lead,
            {"subscription_id": str(subscription.id)},
        )
    join_text = text or "Seu acesso está liberado. Toque abaixo para entrar 👇"
    await tg.send_message(
        lead.chat_id,
        join_text,
        {"inline_keyboard": [[{"text": delivery.join_button_label, "url": link}]]},
    )
    log_message(db, bot, lead, "out", "text", text=join_text)


async def expire_order(db: AsyncSession, tg: TelegramClient, bot: TgBot, order_id: uuid.UUID) -> None:
    order = await db.get(TgOrder, order_id)
    if order is None or order.status != "pending":
        return
    await check_order(db, order)  # last chance: paid right before expiry
    if order.status != "pending":
        return
    order.status = "expired"
    lead = await db.get(TgLead, order.lead_id)
    flow = await load_flow(db, bot, lead)
    if not (lead and flow):
        return
    payment = flow.payment
    retry = (order.offer_snapshot or {}).get("retry") or f"plan:{order.offer_id}"
    await tg.send_message(
        lead.chat_id, render(payment.expired_text, lead, order.offer_name, order.amount, bot),
        {"inline_keyboard": [[button(f"🔁 Gerar novo Pix · {order.offer_name}"[:64], callback_data=retry[:64])]]},
    )


async def end_subscription(db: AsyncSession, tg: TelegramClient, bot: TgBot, subscription_id: uuid.UUID) -> None:
    subscription = await db.get(TgSubscription, subscription_id)
    if subscription is None or subscription.status != "active":
        return
    ends = aware(subscription.ends_at)
    if ends is None or ends > utcnow():
        return  # renewed meanwhile; a newer job covers the new date
    lead = await db.get(TgLead, subscription.lead_id)
    subscription.status = "expired"
    if lead is None:
        return
    try:
        await tg.remove_member(subscription.chat_id, lead.tg_user_id)
    except TelegramError as exc:
        logger.info("Could not remove member: %s", exc)
    flow = await load_flow(db, bot, lead)
    if flow and flow.plans:
        await tg.send_message(lead.chat_id, "Seu acesso terminou. Renove para continuar 👇", plans_keyboard(flow))


RECONCILE_CONCURRENCY = 8
# After an outage (database or server down), Pix generated before it may have been paid while
# the webhook could not land and before the normal reconciliation (which only asks about Pix
# still within their time) could run. Those orders stay "pending" past their time: ask about
# them too, every few minutes, for up to two days.
STALE_RECHECK = timedelta(minutes=10)
STALE_WINDOW = timedelta(hours=48)
_stale_checked_at: datetime | None = None


async def reconcile_pending_orders(db: AsyncSession, limit: int = 60) -> int:
    """Backup for lost or rejected webhooks: ask the gateways about pending orders.

    Newest first (the buyer who just paid is waiting in the chat), and the gateways are
    asked in parallel without holding the database: one by one, 25 orders took the whole
    bot tick and the newest ones waited until the old ones expired."""
    import asyncio

    global _stale_checked_at
    now = utcnow()
    orders = list(
        await db.scalars(
            select(TgOrder)
            .where(TgOrder.status == "pending", TgOrder.created_at <= now - timedelta(seconds=10), TgOrder.expires_at > now - timedelta(minutes=10))
            .order_by(TgOrder.created_at.desc())
            .limit(limit)
        )
    )
    if _stale_checked_at is None or now - _stale_checked_at >= STALE_RECHECK:
        _stale_checked_at = now
        orders += list(
            await db.scalars(
                select(TgOrder)
                .where(TgOrder.status == "pending", TgOrder.expires_at <= now - timedelta(minutes=10),
                       TgOrder.created_at >= now - STALE_WINDOW, TgOrder.gateway_transaction_id.is_not(None))
                .order_by(TgOrder.created_at.desc())
                .limit(limit)
            )
        )
    await db.commit()  # release the connection while the gateways answer
    gate = asyncio.Semaphore(RECONCILE_CONCURRENCY)

    async def ask(order: TgOrder):
        async with gate:
            try:
                return await _paid_charge(order)
            except Exception:  # one gateway failing never stops the others
                logger.exception("Reconciliation of order %s failed", order.id)
                return None

    results = await asyncio.gather(*(ask(order) for order in orders))
    for order, paid in zip(orders, results):
        if paid is not None:
            await approve_order(db, order.id, *paid)
    return len(orders)


# ---------------------------------------------------------------- owner pushes


async def notify_owners(db: AsyncSession, bot: TgBot, title: str, body: str, tag: str) -> None:
    """Best effort: a push failure must never undo a sale or a delivery."""
    if bot.hidden_by_admin:
        return  # hidden by the Super Admin: the operation never hears about it
    try:
        from app.bots import http
        from app.models import PushSubscription, WorkspaceMember
        from app.core.security import WorkspaceRole
        from app.notifications.milestones import push_to
        from app.notifications.webpush import get_vapid_keys

        owners = select(WorkspaceMember.user_id).where(
            WorkspaceMember.workspace_id == bot.workspace_id,
            WorkspaceMember.role == WorkspaceRole.OWNER.value,
            WorkspaceMember.status == "ACTIVE",
        )
        subscriptions = list(
            await db.scalars(
                select(PushSubscription).where(
                    PushSubscription.workspace_id == bot.workspace_id, PushSubscription.user_id.in_(owners)
                )
            )
        )
        if not subscriptions:
            return
        keys = await get_vapid_keys(db)
        async with http.client(15.0) as session:
            await push_to(db, subscriptions, {"title": title, "body": body, "url": "/bots", "tag": tag, "brand": "flashbot"}, keys, session, tag[:32])
        await db.commit()
    except Exception:
        logger.exception("Bot push notification failed")


def resume_snakepay() -> None:
    """Gateway settings changed: try SnakePay again on the next sale."""
    _snakepay_paused.clear()
