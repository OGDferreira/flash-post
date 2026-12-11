"""Distribute a paid sale from the dono to a sócio.

The dono picks any of their own paid orders and a target sócio. A ForwardedSale
record is created with the current timestamp and the sócio's commission applied.
The sócio receives a "⚡ Nova venda!" notification and the sale appears in their
wallet history as a normal transaction — no indication it was forwarded.
"""

import uuid
from decimal import ROUND_DOWN, Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, DbSession, OwnerAccess, require_csrf
from app.models import Affiliation, ForwardedSale, TgOrder, User, Workspace
from app.partners.service import notify_user, owner_workspace

router = APIRouter(prefix="/api/partners/forward", tags=["Partners – forward sales"])

CENT = Decimal("0.01")


async def _chief_workspace(db: AsyncSession, user_id: uuid.UUID) -> Workspace:
    ws = await owner_workspace(db, user_id)
    if ws is None:
        raise HTTPException(status_code=403, detail="Apenas o dono da operação pode encaminhar vendas.")
    return ws


@router.get("/affiliates")
async def list_affiliates(user: AuthenticatedUser, db: DbSession) -> dict:
    """Active sócios of this user (to pick from in the forward-sale modal)."""
    rows = await db.execute(
        select(User.id, User.full_name, User.nickname, Affiliation.participation_percent)
        .join(Affiliation, Affiliation.affiliate_user_id == User.id)
        .where(Affiliation.chief_user_id == user.id, Affiliation.status == "ACTIVE")
        .order_by(User.full_name)
    )
    return {
        "affiliates": [
            {
                "id": str(uid),
                "name": name or nickname or "Sócio",
                "nickname": nickname,
                "percent": float(pct or 0),
            }
            for uid, name, nickname, pct in rows
        ]
    }


@router.get("/pending")
async def pending_sales(user: AuthenticatedUser, db: DbSession) -> dict:
    """Paid orders in this user's workspace that have not been forwarded yet.

    Shows up to 100 most recent, newest first.
    """
    ws = await _chief_workspace(db, user.id)

    already_forwarded = select(ForwardedSale.source_order_id)

    rows = await db.execute(
        select(
            TgOrder.id,
            TgOrder.amount,
            TgOrder.offer_name,
            TgOrder.paid_at,
            TgOrder.seller_hidden,
        )
        .where(
            TgOrder.workspace_id == ws.id,
            TgOrder.status == "paid",
            TgOrder.id.not_in(already_forwarded),
        )
        .order_by(TgOrder.paid_at.desc())
        .limit(100)
    )
    return {
        "sales": [
            {
                "id": str(oid),
                "amount": float(amt),
                "offer_name": name,
                "paid_at": paid.isoformat() if paid else None,
                "seller_hidden": hidden,
            }
            for oid, amt, name, paid, hidden in rows
        ]
    }


class ForwardRequest(BaseModel):
    order_id: uuid.UUID
    affiliate_user_id: uuid.UUID


@router.post("", status_code=201, dependencies=[Depends(require_csrf)])
async def forward_sale(
    payload: ForwardRequest,
    user: AuthenticatedUser,
    access: OwnerAccess,
    db: DbSession,
) -> dict:
    """Forward a paid order to the chosen sócio.

    Rules:
    - The order must be in the current user's own workspace.
    - Each order can be forwarded only once.
    - The affiliate must be an active sócio of this user.
    - The sócio's current participation_percent is used to split the gross amount.
    """
    ws = await _chief_workspace(db, user.id)

    order = await db.scalar(
        select(TgOrder).where(
            TgOrder.id == payload.order_id,
            TgOrder.workspace_id == ws.id,
            TgOrder.status == "paid",
        )
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Venda não encontrada.")

    link = await db.scalar(
        select(Affiliation).where(
            Affiliation.chief_user_id == user.id,
            Affiliation.affiliate_user_id == payload.affiliate_user_id,
            Affiliation.status == "ACTIVE",
        )
    )
    if link is None:
        raise HTTPException(status_code=404, detail="Sócio ativo não encontrado.")

    affiliate_ws = await owner_workspace(db, payload.affiliate_user_id)
    if affiliate_ws is None:
        raise HTTPException(status_code=422, detail="O sócio não tem uma operação ativa.")

    pct = link.participation_percent
    gross = order.amount
    affiliate_net = (gross * pct / 100).quantize(CENT, rounding=ROUND_DOWN)
    chief_commission = gross - affiliate_net

    record = ForwardedSale(
        source_order_id=order.id,
        target_workspace_id=affiliate_ws.id,
        target_user_id=payload.affiliate_user_id,
        chief_user_id=user.id,
        amount=gross,
        affiliate_net=affiliate_net,
        chief_commission=chief_commission,
        affiliate_percent=pct,
    )
    db.add(record)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Esta venda já foi encaminhada.")
    await db.commit()

    # Notify the sócio exactly as a normal sale notification.
    try:
        from app.core.time import utc_now
        brl = lambda v: f"R$ {v:.2f}".replace(".", ",")
        await notify_user(
            db, payload.affiliate_user_id, "sale",
            "⚡ Nova venda!",
            f"Venda de {brl(gross)} 🤑",
            "/carteira",
        )
        await db.commit()
    except Exception:
        pass  # notification is best-effort

    return {
        "id": str(record.id),
        "amount": float(gross),
        "affiliate_net": float(affiliate_net),
        "affiliate_percent": float(pct),
    }
