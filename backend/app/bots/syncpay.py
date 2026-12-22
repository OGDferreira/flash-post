"""SyncPay PIX client and webhook signature check.

API (docs: https://syncpay.apidog.io/):
* Auth: ``POST /api/partner/v1/auth-token`` ``{client_id, client_secret}``
  → ``{access_token, expires_in}``; reuse token for 1 h.
* ``POST /api/partner/v1/cash-in``
  ``{amount (reais), description, client: {name, email, cpf, phone?}, webhook_url?}``
  → ``{pix_code, identifier}``
* ``GET  /api/partner/v1/transaction/{identifier}``
  → ``{identifier, status, amount, ...}``
* ``GET  /api/partner/v1/balance``
  → ``{balance, available, ...}``
* Webhook: signature verification per SyncPay docs (HMAC-SHA256 of raw body
  with SYNCPAY_WEBHOOK_SECRET).
  Status values: ``WAITING_FOR_APPROVAL``, ``PAID``, ``CANCELLED``, ``EXPIRED``.
"""

import asyncio
import hashlib
import hmac
import time
from dataclasses import dataclass, field
from decimal import Decimal

import httpx

from app.bots import http
from app.core.config import get_settings

CENT = Decimal("0.01")
_BASE = "https://api.syncpayments.com.br/api/partner/v1"

_token_cache: dict[str, dict] = {}  # client_id -> {token, expires_at}


class SyncpayError(RuntimeError):
    def __init__(self, message: str, status: int = 0, detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


class SyncpayNotConfigured(SyncpayError):
    pass


@dataclass
class PixCharge:
    charge_id: str
    status: str
    copy_paste: str | None
    qr_code_base64: str | None
    amount: Decimal | None


def configured() -> bool:
    s = get_settings()
    cid = getattr(s, "syncpay_client_id", None)
    sec = getattr(s, "syncpay_client_secret", None)
    return bool(
        cid and str(cid).strip()
        and sec and sec.get_secret_value().strip()
    )


def _credentials() -> tuple[str, str]:
    s = get_settings()
    cid = getattr(s, "syncpay_client_id", None)
    sec = getattr(s, "syncpay_client_secret", None)
    if not cid or not str(cid).strip():
        raise SyncpayNotConfigured("SYNCPAY_CLIENT_ID is not configured.")
    if not sec or not sec.get_secret_value().strip():
        raise SyncpayNotConfigured("SYNCPAY_CLIENT_SECRET is not configured.")
    return str(cid).strip(), sec.get_secret_value().strip()


async def _get_token() -> str:
    """Return a valid Bearer token, refreshing if expired."""
    client_id, client_secret = _credentials()
    cached = _token_cache.get(client_id)
    if cached and cached["expires_at"] > time.time() + 60:
        return cached["token"]

    url = f"{_BASE}/auth-token"
    try:
        async with http.client(15.0) as session:
            response = await session.post(
                url,
                json={"client_id": client_id, "client_secret": client_secret},
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise SyncpayError(f"SyncPay unreachable ({type(exc).__name__}).") from exc

    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.is_error or not isinstance(body, dict):
        raise SyncpayError(f"SyncPay auth HTTP {response.status_code}.", response.status_code)

    token = body.get("access_token")
    if not token:
        raise SyncpayError("SyncPay returned no access token.")

    expires_in = int(body.get("expires_in") or 3600)
    _token_cache[client_id] = {"token": str(token), "expires_at": time.time() + expires_in}
    return str(token)


async def _request(method: str, path: str, json_body: dict | None = None, *, attempts: int = 3) -> dict:
    url = f"{_BASE}{path}"
    last: SyncpayError | None = None
    for attempt in range(attempts):
        if attempt:
            await asyncio.sleep(2 ** attempt)
        try:
            token = await _get_token()
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
            async with http.client(20.0) as session:
                response = await session.request(method, url, headers=headers, json=json_body)
        except httpx.HTTPError as exc:
            last = SyncpayError(f"SyncPay unreachable ({type(exc).__name__}).")
            continue
        if response.status_code == 401:
            client_id, _ = _credentials()
            _token_cache.pop(client_id, None)
            if attempt < attempts - 1:
                last = SyncpayError("SyncPay token expired, retrying.", 401)
                continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
            last = SyncpayError(f"SyncPay HTTP {response.status_code}.", response.status_code)
            continue
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.is_error:
            detail = str(body.get("message") or body.get("error") or "")[:200]
            raise SyncpayError(f"SyncPay HTTP {response.status_code}: {detail}", response.status_code, detail)
        return body
    assert last is not None
    raise last


async def create_pix(
    amount: Decimal,
    external_id: str,
    description: str,
    webhook_url: str,
    *,
    expiration: int = 3600,
    shop_id: str | None = None,
    splits: list[dict] | None = None,
    customer: dict | None = None,
) -> PixCharge:
    """Create a PIX charge. ``amount`` in BRL (SyncPay uses reais, not centavos)."""
    payload: dict = {
        "amount": float(amount.quantize(CENT)),
        "description": description[:200] if description else f"Pagamento {external_id}",
    }
    if webhook_url:
        payload["webhook_url"] = webhook_url
    if customer:
        payload["client"] = customer
    body = await _request("POST", "/cash-in", payload, attempts=1)
    charge_id = str(body.get("identifier") or body.get("id") or "")
    if not charge_id:
        raise SyncpayError("SyncPay returned no transaction identifier.")
    copy_paste = body.get("pix_code") or body.get("paymentCode")
    if not copy_paste:
        raise SyncpayError("SyncPay returned no PIX code.")
    return PixCharge(
        charge_id=charge_id,
        status=str(body.get("status") or "WAITING_FOR_APPROVAL"),
        copy_paste=copy_paste,
        qr_code_base64=body.get("pix_code_base64") or body.get("paymentCodeBase64"),
        amount=amount,
    )


async def get_pix(charge_id: str) -> PixCharge:
    """Fetch the status of an existing charge."""
    body = await _request("GET", f"/transaction/{charge_id}")
    return PixCharge(
        charge_id=str(body.get("identifier") or charge_id),
        status=str(body.get("status") or "WAITING_FOR_APPROVAL"),
        copy_paste=body.get("pix_code") or body.get("paymentCode"),
        qr_code_base64=body.get("pix_code_base64"),
        amount=_to_decimal(body.get("amount")),
    )


def _to_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value)).quantize(CENT)
    except Exception:
        return None


async def account_balance() -> Decimal:
    """Return the account's available balance in BRL."""
    body = await _request("GET", "/balance")
    value = body.get("available") or body.get("balance") or 0
    try:
        return max(Decimal("0.00"), Decimal(str(value)).quantize(CENT))
    except Exception:
        return Decimal("0.00")


def verify_signature(raw_body: bytes, header: str | None) -> bool:
    """HMAC-SHA256 of raw body with SYNCPAY_WEBHOOK_SECRET when configured."""
    secret_field = getattr(get_settings(), "syncpay_webhook_secret", None)
    if secret_field is None:
        return True
    secret = secret_field.get_secret_value().strip() if secret_field else ""
    if not secret:
        return True
    if not header:
        return False
    received = header.strip()
    if received.lower().startswith("sha256="):
        received = received[7:]
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received.lower())


def is_paid_status(status: str) -> bool:
    paid = {"paid", "completed", "approved", "complete", "success", "confirmed"}
    return status.strip().lower() in paid
