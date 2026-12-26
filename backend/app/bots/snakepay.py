"""SnakePay PIX client and webhook signature check.

API (docs shared by the platform owner, 2026-10):
* ``POST /charges`` ``{amount (reais), external_reference, payer?, split?}`` →
  ``{id, qrcode, net_amount (centavos), ...}``. Not idempotent: never retried.
* ``GET /charges/:id`` → ``{id, status, amount, net_amount, paid_at, split?, owner_amount?}``
  (amounts in centavos).
* Webhook ``POST`` with ``X-SnakePay-Signature: sha256=<hex>`` = HMAC-SHA256 of the raw
  body with the webhook secret; body ``{id, type: pix.paid|pix.expired|pix.failed,
  data: {charge_id, amount, net_amount, status, ...}}``. No automatic redelivery: the
  "Já paguei" button and the reconciliation job ask ``GET /charges/:id``.
* Split: ``[{recipient_id, percentage}]`` over the net (after 3% + R$ 0,25), up to 10
  accounts summing at most 100%; the rest stays in the key owner's account.
"""

import asyncio
import hashlib
import hmac
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_UP, Decimal

import httpx
from urllib.parse import urlsplit

from app.bots import http
from app.core.config import get_settings

# Short connect timeout so an unreachable SnakePay falls back to SmokePay quickly.
# 15 s read because PIX generation can legitimately be slow on the gateway side.
_TIMEOUT = httpx.Timeout(connect=2.0, read=15.0, write=10.0, pool=2.0)

CENT = Decimal("0.01")
FEE_PERCENT = Decimal("3")
FEE_FIXED = Decimal("0.25")


class SnakepayError(RuntimeError):
    def __init__(self, message: str, status: int = 0, detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


class SnakepayNotConfigured(SnakepayError):
    pass


@dataclass
class SnakeCharge:
    charge_id: str
    status: str
    amount: Decimal | None
    net_amount: Decimal | None
    copy_paste: str | None
    owner_amount: Decimal | None = None
    split_amounts: dict[str, Decimal] | None = None  # recipient_id -> amount


def configured() -> bool:
    settings = get_settings()
    return bool(
        settings.snakepay_api_key and settings.snakepay_api_key.get_secret_value().strip()
        and settings.snakepay_webhook_secret and settings.snakepay_webhook_secret.get_secret_value().strip()
    )


def _api_key(api_key: str | None = None) -> str:
    if api_key is not None and api_key.strip():
        return api_key.strip()
    key = get_settings().snakepay_api_key
    if key is None or not key.get_secret_value().strip():
        raise SnakepayNotConfigured("SNAKEPAY_API_KEY is not configured.")
    return key.get_secret_value().strip()


def _cents(value: object) -> Decimal | None:
    """SnakePay returns money in centavos."""
    if value is None or value == "":
        return None
    try:
        return (Decimal(str(value)) / 100).quantize(CENT)
    except Exception:
        return None


def expected_net(amount: Decimal) -> Decimal:
    """Net after SnakePay's fee (3% + R$ 0,25), used before the charge answers."""
    return (amount - (amount * FEE_PERCENT / 100).quantize(CENT, ROUND_UP) - FEE_FIXED).quantize(CENT)


def share(net: Decimal, percentage: Decimal) -> Decimal:
    """A split payout: SnakePay rounds each one down to the centavo."""
    return (net * percentage / 100).quantize(CENT, ROUND_DOWN)


def _charge(data: dict) -> SnakeCharge:
    splits = data.get("split") if isinstance(data.get("split"), list) else []
    amounts = {
        str(item.get("recipient_id")): _cents(item.get("amount"))
        for item in splits
        if isinstance(item, dict) and item.get("recipient_id") and item.get("amount") is not None
    }
    return SnakeCharge(
        charge_id=str(data.get("id") or data.get("charge_id") or ""),
        status=str(data.get("status") or "pending"),
        amount=_cents(data.get("amount")),
        net_amount=_cents(data.get("net_amount")),
        copy_paste=data.get("qrcode") or data.get("pix_copia_cola") or data.get("copy_paste"),
        owner_amount=_cents(data.get("owner_amount")),
        split_amounts={k: v for k, v in amounts.items() if v is not None} or None,
    )


async def _request(
    method: str, path: str, json_body: dict | None = None, *, api_key: str | None = None, attempts: int = 3
) -> dict:
    url = f"{get_settings().snakepay_base_url.rstrip('/')}{path}"
    key = _api_key(api_key)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    last: SnakepayError | None = None
    for attempt in range(attempts):
        if attempt:
            await asyncio.sleep(2 ** attempt)
        try:
            async with http.client() as session:
                response = await session.request(method, url, headers=headers, json=json_body,
                                                 timeout=_TIMEOUT)
        except httpx.HTTPError as exc:
            last = SnakepayError(f"SnakePay unreachable ({type(exc).__name__}).")
            continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
            last = SnakepayError(f"SnakePay HTTP {response.status_code}.", response.status_code)
            continue
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.is_error:
            raw = body.get("error") or body.get("message") or ""
            detail = str(raw.get("message") if isinstance(raw, dict) else raw)[:200]
            raise SnakepayError(f"SnakePay HTTP {response.status_code}: {detail}", response.status_code, detail)
        return body
    assert last is not None
    raise last


async def create_charge(
    *,
    amount: Decimal,
    external_reference: str,
    split: list[dict] | None = None,
    api_key: str | None = None,
) -> SnakeCharge:
    """No HTTP retry: the endpoint has no idempotency key, so a second POST could create a
    duplicate charge. Pure connection errors (request never reached the server) are safe to
    retry once: ConnectError/ConnectTimeout happen before the TCP stream is opened.
    ``split`` = ``[{"recipient_id": ..., "percentage": 12.5}]``."""
    payload: dict = {"amount": float(amount.quantize(CENT)), "external_reference": external_reference[:64]}
    if split:
        payload["split"] = split
    url = f"{get_settings().snakepay_base_url.rstrip('/')}/charges"
    headers = {"Authorization": "Bearer " + _api_key(api_key), "Content-Type": "application/json"}
    last_connect_exc: SnakepayError | None = None
    for attempt in range(2):
        if attempt and last_connect_exc:
            await asyncio.sleep(1)
        try:
            async with http.client(20.0) as session:
                response = await session.request("POST", url, headers=headers, json=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # Safe to retry: request was never sent to the server.
            last_connect_exc = SnakepayError(f"SnakePay unreachable ({type(exc).__name__}).")
            continue
        except httpx.HTTPError as exc:
            raise SnakepayError(f"SnakePay unreachable ({type(exc).__name__}).") from exc
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.is_error:
            raw = body.get("error") or body.get("message") or ""
            detail = str(raw.get("message") if isinstance(raw, dict) else raw)[:200]
            raise SnakepayError(f"SnakePay HTTP {response.status_code}: {detail}", response.status_code, detail)
        charge = _charge(body.get("charge") if isinstance(body.get("charge"), dict) else body)
        if not charge.charge_id or not charge.copy_paste:
            raise SnakepayError("SnakePay answered without the Pix code.")
        return charge
    assert last_connect_exc is not None
    raise last_connect_exc


async def wallet_balance(api_key: str) -> Decimal:
    """The account's real available balance (``GET /api/wallet``, reais): what can be withdrawn.

    Answer ``{balance, available, blocked, pending, month: {...}}``; ``available`` is the
    balance free to withdraw. One quick attempt: the wallet falls back to its estimate.

    Uses the shared pool (same TLS session already open for /charges) so the VPS does not
    have to open a second TCP connection; a fresh client triggers ConnectTimeout there."""
    parts = urlsplit(get_settings().snakepay_base_url)
    url = f"{parts.scheme}://{parts.netloc}/api/wallet"
    headers = {"Authorization": f"Bearer {api_key.strip()}", "Accept": "application/json"}
    try:
        async with http.client(10.0) as session:
            response = await session.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise SnakepayError(f"SnakePay wallet unreachable ({type(exc).__name__}): {exc}") from exc
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.is_error or not isinstance(body, dict):
        raw = body.get("error") or body.get("message") or "" if isinstance(body, dict) else ""
        raise SnakepayError(f"SnakePay wallet HTTP {response.status_code}: {raw}", response.status_code)
    data = body.get("wallet") if isinstance(body.get("wallet"), dict) else body
    value = data.get("available", data.get("balance"))
    try:
        return max(Decimal("0.00"), Decimal(str(value)).quantize(CENT))
    except (ArithmeticError, ValueError, TypeError):
        raise SnakepayError("SnakePay wallet answered without a balance.") from None


async def get_charge(charge_id: str, *, api_key: str | None = None) -> SnakeCharge:
    body = await _request("GET", f"/charges/{charge_id}", api_key=api_key, attempts=2)
    return _charge(body.get("charge") if isinstance(body.get("charge"), dict) else body)


def alternate_recipient(value: str) -> str:
    """The other spelling of a ShopID: ``snakepay_<32 hex>`` <-> dashed UUID."""
    value = value.strip()
    if value.lower().startswith("snakepay_"):
        h = value[9:].lower()
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}" if len(h) == 32 else value
    bare = value.replace("-", "").lower()
    return f"snakepay_{bare}" if len(bare) == 32 else value


def verify_signature(raw_body: bytes, header: str | None, *, secret: str | None = None) -> bool:
    """``X-SnakePay-Signature: sha256=<hex HMAC-SHA256(raw body, webhook secret)>``."""
    if secret is None:
        configured_secret = get_settings().snakepay_webhook_secret
        secret = configured_secret.get_secret_value() if configured_secret else None
    if secret is None or not secret.strip() or not header:
        return False
    received = header.strip()
    if received.lower().startswith("sha256="):
        received = received[7:]
    expected = hmac.new(secret.strip().encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received.strip().lower())
