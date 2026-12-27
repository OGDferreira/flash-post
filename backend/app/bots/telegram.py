"""Minimal Telegram Bot API client for the sales bots.

Only the methods the engine uses. Errors surface as ``TelegramError`` with the
API's error code so callers can tell "the lead blocked the bot" (403) from a
transient failure (429/5xx, retried here with Telegram's ``retry_after``).
"""

import asyncio
import json
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic
from typing import Any

import httpx

from app.bots import http

logger = logging.getLogger(__name__)
API_BASE = "https://api.telegram.org"
MAX_ATTEMPTS = 3
_background: set[asyncio.Task] = set()  # keeps fire-and-forget calls alive until they finish

# --- outbound rate limit (fila automática por bot) -------------------------------------------
# A token bucket per bot token smooths bursts of outgoing messages so a funnel firing many
# downsells/follow-ups (or a remarketing broadcast) does not slam Telegram at once and risk a
# ban. ``_send_rate`` is messages/second per bot; 0 = unlimited (off, the behaviour before this).
# The live value is pushed in from the panel setting (see engine.refresh_send_rate).
_send_rate: float = 0.0
_buckets: dict[str, "_TokenBucket"] = {}
# Only methods that actually deliver a message to a chat are throttled (not getMe, webhook setup,
# getFile, chat actions, callback answers, edits).
_RATE_LIMITED = frozenset({
    "sendMessage", "sendPhoto", "sendVideo", "sendVoice", "sendAudio", "sendVideoNote",
    "sendAnimation", "sendDocument", "sendMediaGroup", "forwardMessage", "copyMessage",
})


def set_send_rate(rate: float) -> None:
    """Set the per-bot send rate (messages/second). 0 or less disables throttling."""
    global _send_rate
    try:
        _send_rate = max(0.0, float(rate))
    except (TypeError, ValueError):
        _send_rate = 0.0


def get_send_rate() -> float:
    return _send_rate


class _TokenBucket:
    """Classic token bucket: up to one second of burst, refilled at ``rate`` tokens/second.
    ``acquire`` serializes callers for the same bot (FIFO queue) and waits for a token."""

    def __init__(self) -> None:
        self._tokens = 0.0
        self._updated = monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, rate: float) -> None:
        if rate <= 0:
            return
        capacity = max(rate, 1.0)
        async with self._lock:
            while True:
                now = monotonic()
                self._tokens = min(capacity, self._tokens + (now - self._updated) * rate)
                self._updated = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                await asyncio.sleep((1.0 - self._tokens) / rate)


async def _throttle(method: str, token: str) -> None:
    rate = _send_rate
    if rate <= 0 or method not in _RATE_LIMITED:
        return
    bucket = _buckets.get(token)
    if bucket is None:
        bucket = _buckets[token] = _TokenBucket()
    await bucket.acquire(rate)

# Target language for outgoing copy while handling one lead's update (set per task by the
# engine when the funnel's auto-translation is on). None = send the owner's copy as written.
translate_target: ContextVar[str | None] = ContextVar("translate_target", default=None)


async def _translate_out(text: str | None) -> str | None:
    """Translate outgoing copy to the lead's language, if one is set for this task. A message that
    carries a Pix code or a payment link is never touched — translating it could corrupt the code."""
    target = translate_target.get()
    if not text or not target:
        return text
    if "<code" in text or "<pre" in text or "http://" in text or "https://" in text:
        return text
    from app.bots import translate

    return await translate.translate(text, target)


async def _translate_markup(markup: dict | None) -> dict | None:
    """Translate the ``text`` of every inline keyboard button that is not a URL button."""
    if not markup or not translate_target.get():
        return markup
    rows = []
    for row in markup.get("inline_keyboard", []):
        new_row = []
        for btn in row:
            if isinstance(btn, dict) and "text" in btn and "url" not in btn:
                translated = await _translate_out(btn["text"])
                new_row.append({**btn, "text": translated or btn["text"]})
            else:
                new_row.append(btn)
        rows.append(new_row)
    return {"inline_keyboard": rows}


@dataclass
class TelegramError(Exception):
    method: str
    status: int
    description: str

    def __str__(self) -> str:  # never includes the token
        return f"Telegram {self.method} failed ({self.status}): {self.description}"

    @property
    def blocked(self) -> bool:
        return self.status == 403


@dataclass
class InputFile:
    name: str
    content: bytes
    content_type: str


class TelegramClient:
    def __init__(self, token: str) -> None:
        self._token = token

    async def call(self, method: str, params: dict[str, Any] | None = None, files: dict[str, InputFile] | None = None) -> Any:
        url = f"{API_BASE}/bot{self._token}/{method}"
        params = {k: v for k, v in (params or {}).items() if v is not None}
        await _throttle(method, self._token)  # fila/rate limit: wait for a send token for this bot
        last: TelegramError | None = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                async with http.client(60.0 if files else 20.0) as session:
                    if files:
                        data = {k: (json.dumps(v) if isinstance(v, (dict, list, bool)) else str(v)) for k, v in params.items()}
                        response = await session.post(
                            url,
                            data=data,
                            files={k: (f.name, f.content, f.content_type) for k, f in files.items()},
                        )
                    else:
                        response = await session.post(url, json=params)
            except httpx.HTTPError as exc:
                last = TelegramError(method, 0, type(exc).__name__)
                await asyncio.sleep(1 + attempt)
                continue
            try:
                body = response.json()
            except ValueError:
                body = {"ok": False, "description": f"HTTP {response.status_code}"}
            if body.get("ok"):
                return body.get("result")
            status = int(body.get("error_code") or response.status_code)
            last = TelegramError(method, status, str(body.get("description") or "")[:300])
            if status == 429 or status >= 500:
                retry = (body.get("parameters") or {}).get("retry_after") or (1 + attempt)
                await asyncio.sleep(min(float(retry), 10.0))
                continue
            raise last
        assert last is not None
        raise last

    # --- bot setup ---
    async def get_me(self) -> dict:
        return await self.call("getMe")

    async def set_webhook(self, url: str, secret_token: str) -> None:
        await self.call(
            "setWebhook",
            {
                "url": url,
                "secret_token": secret_token,
                "allowed_updates": ["message", "callback_query", "my_chat_member", "channel_post"],
                "drop_pending_updates": False,
            },
        )

    async def delete_webhook(self) -> None:
        await self.call("deleteWebhook")

    # --- messages ---
    async def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None, protect: bool = False) -> dict:
        text = await _translate_out(text) or text
        reply_markup = await _translate_markup(reply_markup)
        return await self.call(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "reply_markup": reply_markup,
                "protect_content": protect or None,
                "link_preview_options": {"is_disabled": True},
            },
        )

    async def send_media(
        self,
        method: str,
        field: str,
        chat_id: int,
        media: str | InputFile,
        caption: str | None = None,
        reply_markup: dict | None = None,
        spoiler: bool = False,
        protect: bool = False,
        silent: bool = False,
    ) -> dict:
        caption = await _translate_out(caption)
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "disable_notification": silent or None,
            "caption": caption or None,
            "parse_mode": "HTML" if caption else None,
            "reply_markup": reply_markup,
            "has_spoiler": spoiler or None,
            "protect_content": protect or None,
        }
        if isinstance(media, InputFile):
            return await self.call(method, params, files={field: media})
        params[field] = media
        return await self.call(method, params)

    async def send_media_group(self, chat_id: int, media: list[dict], files: dict[str, InputFile], protect: bool = False) -> list:
        params = {"chat_id": chat_id, "media": media, "protect_content": protect or None}
        return await self.call("sendMediaGroup", params, files=files or None)

    async def delete_messages(self, chat_id: int, message_ids: list[int]) -> None:
        """Best effort: messages already deleted by the lead (or older than 48h) are skipped."""
        if not message_ids:
            return
        try:
            await self.call("deleteMessages", {"chat_id": chat_id, "message_ids": message_ids[:100]})
        except TelegramError as exc:
            if exc.status != 400:
                raise
            logger.warning("Telegram did not delete messages in chat %s: %s", chat_id, exc.description)

    async def edit_reply_markup(self, chat_id: int, message_id: int, reply_markup: dict) -> None:
        """Best effort: the message may be gone or already have these buttons."""
        try:
            await self.call("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": message_id, "reply_markup": reply_markup})
        except TelegramError as exc:
            if exc.status != 400:
                raise

    async def send_chat_action(self, chat_id: int, action: str) -> None:
        """Fire and forget: "digitando…" must not delay the message that follows it."""
        async def run() -> None:
            try:
                await self.call("sendChatAction", {"chat_id": chat_id, "action": action})
            except TelegramError:
                pass

        task = asyncio.create_task(run())
        _background.add(task)
        task.add_done_callback(_background.discard)

    async def answer_callback(self, callback_id: str, text: str | None = None, alert: bool = False) -> None:
        try:
            await self.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text, "show_alert": alert or None})
        except TelegramError:
            pass

    # --- files (inbound media preview for the live chat) ---
    async def get_file(self, file_id: str) -> dict:
        return await self.call("getFile", {"file_id": file_id})

    async def download_file(self, file_path: str) -> bytes:
        """Fetch the bytes of a file already resolved by ``get_file``. The URL carries the
        bot token, so it is built here and never logged."""
        url = f"{API_BASE}/file/bot{self._token}/{file_path}"
        async with http.client(60.0) as session:
            response = await session.get(url)
        if response.status_code != 200:
            raise TelegramError("download_file", response.status_code, "download failed")
        return response.content

    # --- groups ---
    async def get_chat(self, chat_id: int | str) -> dict:
        return await self.call("getChat", {"chat_id": chat_id})

    async def get_chat_member(self, chat_id: int, user_id: int) -> dict:
        return await self.call("getChatMember", {"chat_id": chat_id, "user_id": user_id})


    async def create_invite_link(self, chat_id: int, name: str, expire_date: int) -> str:
        result = await self.call(
            "createChatInviteLink",
            {"chat_id": chat_id, "name": name[:32], "member_limit": 1, "expire_date": expire_date},
        )
        return result["invite_link"]

    async def remove_member(self, chat_id: int, user_id: int) -> None:
        """Kick without a permanent ban, so the lead can buy again later."""
        await self.call("banChatMember", {"chat_id": chat_id, "user_id": user_id})
        await self.call("unbanChatMember", {"chat_id": chat_id, "user_id": user_id, "only_if_banned": True})
