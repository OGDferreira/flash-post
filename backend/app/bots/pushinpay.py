"""PushinPay PIX client and webhook signature check.

API (docs: https://app.theneo.io/pushinpay/pix):
* ``POST /pix/cashIn``  ``{value (centavos), webhook_url?, split_rules?}``
  → ``{id, qr_code, qr_code_base64, status, value, webhook_url}``
* ``GET  /transactions/{id}`` → ``{id, status, value, pix_details: {emv}}``
* ``POST /pix/cashOut`` ``{value, pix_key, pix_key_type, receiver_national_registration,
  expires_at, webhook_url?}`` → withdrawal response
* Webhook body has ``status``: ``created | paid | canceled``.
  PushinPay sends a custom header configured in the dashboard; we verify via
  HMAC-SHA256 of raw body with PUSHINPAY_WEBHOOK_SECRET when set.
"""

import asyncio
import hashlib
import hmac
from dataclasses import dataclass
from decimal import Decimal

import httpx

from app.bots import http
from app.core.config import get_settings

CENT = Decimal("0.01")
_BASE = "https://api.pushinpay.com.br/api"


class PushinpayError(RuntimeError):
    def __init__(self, message: str, status: int = 0, detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


class PushinpayNotConfigured(PushinpayError):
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
    key = getattr(s, "pushinpay_api_key", None)
    return bool(key and key.get_secret_value().strip())


def _api_key() -> str:
    key = getattr(get_settings(), "pushinpay_api_key", None)
    if not key or not key.get_secret_value().strip():
        raise PushinpayNotConfigured("PUSHINPAY_API_KEY is not configured.")
    return key.get_secret_value().strip()


def _centavos(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return (Decimal(str(value)) / 100).quantize(CENT)
    except Exception:
        return None


async def _request(method: str, path: str, json_body: dict | None = None, *, attempts: int = 3) -> dict:
    url = f"{_BASE}{path}"
    headers = {
        "Authorization": f"Bearer {_api_key()}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    last: PushinpayError | None = None
    for attempt in range(attempts):
        if attempt:
            await asyncio.sleep(2 ** attempt)
        try:
            async with http.client(20.0) as session:
                response = await session.request(method, url, headers=headers, json=json_body)
        except httpx.HTTPError as exc:
            last = PushinpayError(f"PushinPay unreachable ({type(exc).__name__}).")
            continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
            last = PushinpayError(f"PushinPay HTTP {response.status_code}.", response.status_code)
            continue
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.is_error:
            detail = str(body.get("message") or body.get("error") or "")[:200]
            raise PushinpayError(f"PushinPay HTTP {response.status_code}: {detail}", response.status_code, detail)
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
) -> PixCharge:
    """Create a PIX charge. ``amount`` in BRL; ``expiration`` ignored (PushinPay manages it).
    ``splits`` = [{"value": <centavos>, "account_id": "<id>"}]."""
    value_centavos = int((amount * 100).to_integral_value())
    payload: dict = {"value": value_centavos, "webhook_url": webhook_url}
    if splits:
        payload["split_rules"] = splits
    body = await _request("POST", "/pix/cashIn", payload, attempts=1)
    charge_id = str(body.get("id") or "")
    if not charge_id:
        raise PushinpayError("PushinPay returned no charge ID.")
    copy_paste = body.get("qr_code")
    if not copy_paste:
        raise PushinpayError("PushinPay returned no PIX code.")
    return PixCharge(
        charge_id=charge_id,
        status=str(body.get("status") or "created"),
        copy_paste=copy_paste,
        qr_code_base64=body.get("qr_code_base64"),
        amount=_centavos(body.get("value")),
    )


async def get_pix(charge_id: str) -> PixCharge:
    """Fetch the status of an existing charge."""
    body = await _request("GET", f"/transactions/{charge_id}")
    emv = None
    pix_details = body.get("pix_details")
    if isinstance(pix_details, dict):
        emv = pix_details.get("emv")
    return PixCharge(
        charge_id=str(body.get("id") or charge_id),
        status=str(body.get("status") or "created"),
        copy_paste=emv or body.get("qr_code"),
        qr_code_base64=None,
        amount=_centavos(body.get("value")),
    )


async def account_balance() -> Decimal:
    """Return the account's available balance in BRL."""
    body = await _request("GET", "/account/balance")
    value = body.get("balance") or body.get("available") or body.get("saldo") or 0
    try:
        return max(Decimal("0.00"), Decimal(str(value)).quantize(CENT))
    except Exception:
        return Decimal("0.00")


async def withdraw(
    amount: Decimal,
    pix_key: str,
    pix_key_type: str,
    receiver_cpf: str,
    webhook_url: str | None = None,
) -> dict:
    """Send a withdrawal (cashOut) from the PushinPay account.

    ``pix_key_type``: ``cpf``, ``cnpj``, ``phone``, ``email``, ``evp``, ``national_registration``.
    """
    value_centavos = int((amount * 100).to_integral_value())
    payload: dict = {
        "value": value_centavos,
        "receiver_national_registration": receiver_cpf,
        "pix_key_type": pix_key_type,
        "pix_key": pix_key,
    }
    if webhook_url:
        payload["webhook_url"] = webhook_url
    return await _request("POST", "/pix/cashOut", payload)


def verify_signature(raw_body: bytes, header: str | None) -> bool:
    """HMAC-SHA256 of raw body with PUSHINPAY_WEBHOOK_SECRET.

    PushinPay can send a custom header with each webhook. When PUSHINPAY_WEBHOOK_SECRET
    is not set, we skip verification (the charge was matched by its ID in the DB).
    """
    secret_field = getattr(get_settings(), "pushinpay_webhook_secret", None)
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
