"""OmegaPay PIX client and webhook signature check.

API (reverse-engineered from integration projects; verify against official docs):
* Auth: ``x-public-key`` and ``x-secret-key`` headers on every request.
* ``POST /api/v1/gateway/pix/receive``
  ``{amount (reais), customer: {name, email, cpf, phone?}, webhook_url?, external_ref?}``
  → ``{idTransaction, paymentCode (PIX copia-cola), paymentCodeBase64, status_transaction}``
* ``GET  /api/v1/gateway/transactions/{id}``
  → ``{idTransaction, status_transaction, amount}``
* ``GET  /gateway/producer/balance``
  → ``{balance?, available?}``
* Webhook body fields include ``idTransaction`` and ``status_transaction``.
  Signature: HMAC-SHA256 of raw body with OMEGAPAY_WEBHOOK_SECRET when configured.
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
_BASE = "https://app.omegapayments.com.br"


class OmegapayError(RuntimeError):
    def __init__(self, message: str, status: int = 0, detail: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


class OmegapayNotConfigured(OmegapayError):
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
    pub = getattr(s, "omegapay_public_key", None)
    sec = getattr(s, "omegapay_secret_key", None)
    return bool(
        pub and pub.get_secret_value().strip()
        and sec and sec.get_secret_value().strip()
    )


def _keys() -> tuple[str, str]:
    s = get_settings()
    pub = getattr(s, "omegapay_public_key", None)
    sec = getattr(s, "omegapay_secret_key", None)
    if not pub or not pub.get_secret_value().strip():
        raise OmegapayNotConfigured("OMEGAPAY_PUBLIC_KEY is not configured.")
    if not sec or not sec.get_secret_value().strip():
        raise OmegapayNotConfigured("OMEGAPAY_SECRET_KEY is not configured.")
    return pub.get_secret_value().strip(), sec.get_secret_value().strip()


def _headers() -> dict:
    pub, sec = _keys()
    return {
        "x-public-key": pub,
        "x-secret-key": sec,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


async def _request(method: str, path: str, json_body: dict | None = None, *, attempts: int = 3) -> dict:
    url = f"{_BASE}{path}"
    last: OmegapayError | None = None
    for attempt in range(attempts):
        if attempt:
            await asyncio.sleep(2 ** attempt)
        try:
            async with http.client(20.0) as session:
                response = await session.request(method, url, headers=_headers(), json=json_body)
        except httpx.HTTPError as exc:
            last = OmegapayError(f"OmegaPay unreachable ({type(exc).__name__}).")
            continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
            last = OmegapayError(f"OmegaPay HTTP {response.status_code}.", response.status_code)
            continue
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.is_error:
            detail = str(body.get("message") or body.get("error") or "")[:200]
            raise OmegapayError(f"OmegaPay HTTP {response.status_code}: {detail}", response.status_code, detail)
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
    """Create a PIX charge. ``amount`` in BRL."""
    payload: dict = {
        "amount": float(amount.quantize(CENT)),
        "external_ref": external_id[:64],
    }
    if webhook_url:
        payload["webhook_url"] = webhook_url
    if customer:
        payload["customer"] = customer
    body = await _request("POST", "/api/v1/gateway/pix/receive", payload, attempts=1)
    charge_id = str(body.get("idTransaction") or body.get("id") or "")
    if not charge_id:
        raise OmegapayError("OmegaPay returned no transaction ID.")
    copy_paste = body.get("paymentCode") or body.get("pix_code")
    if not copy_paste:
        raise OmegapayError("OmegaPay returned no PIX code.")
    return PixCharge(
        charge_id=charge_id,
        status=str(body.get("status_transaction") or body.get("status") or "WAITING_FOR_APPROVAL"),
        copy_paste=copy_paste,
        qr_code_base64=body.get("paymentCodeBase64"),
        amount=amount,
    )


async def get_pix(charge_id: str) -> PixCharge:
    """Fetch the status of an existing charge."""
    body = await _request("GET", f"/api/v1/gateway/transactions/{charge_id}")
    return PixCharge(
        charge_id=str(body.get("idTransaction") or charge_id),
        status=str(body.get("status_transaction") or body.get("status") or "WAITING_FOR_APPROVAL"),
        copy_paste=body.get("paymentCode") or body.get("pix_code"),
        qr_code_base64=body.get("paymentCodeBase64"),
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
    body = await _request("GET", "/gateway/producer/balance")
    value = body.get("available") or body.get("balance") or 0
    try:
        return max(Decimal("0.00"), Decimal(str(value)).quantize(CENT))
    except Exception:
        return Decimal("0.00")


def verify_signature(raw_body: bytes, header: str | None) -> bool:
    """HMAC-SHA256 of raw body with OMEGAPAY_WEBHOOK_SECRET when configured."""
    secret_field = getattr(get_settings(), "omegapay_webhook_secret", None)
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
    paid = {"paid", "completed", "approved", "complete", "success"}
    return status.strip().lower() in paid
