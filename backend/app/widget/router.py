"""iPhone home-screen widget (Scriptable): today's Flash numbers for one operation.

The script carries a read-only token made in Configurações; only its SHA-256 is stored, and
making a new one (copying the script again) turns the old one off. The token reads these
numbers and nothing else.
"""

import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, func, select

from app.auth.dependencies import AuthenticatedUser, DbSession, require_csrf
from app.core.time import day_bounds_utc, local_date
from app.analytics.periods import user_time_zone
from app.models import InstagramAccountDailyViews, TgOrder, User
from app.models.sharkbot import SharkTransaction
from app.partners.service import owner_workspace

router = APIRouter(prefix="/api/widget", tags=["widget"])
CENT = Decimal("0.01")
WidgetTheme = Literal["claro", "escuro", "pb", "roxo", "galaxia", "rosa", "flores"]
WidgetPeriod = Literal["today", "yesterday", "7d", "30d", "this_month"]

_MONTH_ABBR_PT = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def _widget_bounds(
    period: str,
    today_date: date,
    zone,
) -> tuple[datetime, datetime, date, date]:
    """(start_utc, end_utc, start_date, end_date) for the requested period."""
    if period == "yesterday":
        yesterday = today_date - timedelta(days=1)
        s, e = day_bounds_utc(yesterday, zone)
        return s, e, yesterday, yesterday
    if period == "7d":
        start = today_date - timedelta(days=6)
        return day_bounds_utc(start, zone)[0], day_bounds_utc(today_date, zone)[1], start, today_date
    if period == "30d":
        start = today_date - timedelta(days=29)
        return day_bounds_utc(start, zone)[0], day_bounds_utc(today_date, zone)[1], start, today_date
    if period == "this_month":
        start = today_date.replace(day=1)
        return day_bounds_utc(start, zone)[0], day_bounds_utc(today_date, zone)[1], start, today_date
    # default: today
    s, e = day_bounds_utc(today_date, zone)
    return s, e, today_date, today_date


def _period_label(period: str, start_date: date) -> str:
    if period == "yesterday":
        return "Ontem"
    if period == "7d":
        return "7 dias"
    if period == "30d":
        return "30 dias"
    if period == "this_month":
        return f"{_MONTH_ABBR_PT[start_date.month - 1]} {start_date.year}"
    return "Hoje"


class ThemeChoice(BaseModel):
    theme: WidgetTheme


class PeriodChoice(BaseModel):
    period: WidgetPeriod


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@router.post("/token", dependencies=[Depends(require_csrf)])
async def new_token(user: AuthenticatedUser, db: DbSession) -> dict:
    if await owner_workspace(db, user.id) is None:
        raise HTTPException(status_code=403, detail="O widget mostra a operação do dono da conta.")
    token = "fpw_" + secrets.token_urlsafe(32)
    user.widget_token_hash = _digest(token)
    await db.commit()
    return {"token": token}


async def _token_user(db, authorization: str | None, token: str | None) -> User:
    raw = (authorization or "").removeprefix("Bearer ").strip() or (token or "").strip()
    user = await db.scalar(select(User).where(User.widget_token_hash == _digest(raw))) if raw.startswith("fpw_") else None
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Widget desconectado: copie o script de novo em Configurações.")
    return user


@router.get("/theme")
async def get_theme(user: AuthenticatedUser) -> dict:
    return {"theme": user.widget_theme}


@router.put("/theme", dependencies=[Depends(require_csrf)])
async def set_theme(payload: ThemeChoice, user: AuthenticatedUser, db: DbSession) -> dict:
    """Picked with a tap in Configurações: the widget takes it on its next refresh."""
    user.widget_theme = payload.theme
    await db.commit()
    return {"theme": user.widget_theme}


@router.post("/theme/phone")
async def set_theme_from_phone(
    payload: ThemeChoice, db: DbSession, authorization: str | None = Header(default=None)
) -> dict:
    """Picked with a tap on the phone (the widget's own view). The widget token may change
    only this look, nothing else."""
    user = await _token_user(db, authorization, None)
    user.widget_theme = payload.theme
    await db.commit()
    return {"theme": user.widget_theme}


@router.get("/period")
async def get_period(user: AuthenticatedUser) -> dict:
    return {"period": user.widget_period or "today"}


@router.put("/period", dependencies=[Depends(require_csrf)])
async def set_period(payload: PeriodChoice, user: AuthenticatedUser, db: DbSession) -> dict:
    user.widget_period = payload.period
    await db.commit()
    return {"period": user.widget_period}


@router.post("/update", dependencies=[Depends(require_csrf)])
async def request_update(user: AuthenticatedUser, db: DbSession) -> dict:
    """The "Atualizar widget" button: the installed widget downloads the newest script (and
    the chosen theme) on its next refresh, or at once when tapped."""
    from app.core.time import utc_now

    user.widget_update_requested_at = utc_now()
    await db.commit()
    return {"requested": True}


@router.post("/updated")
async def update_done(db: DbSession, authorization: str | None = Header(default=None)) -> dict:
    """The widget confirms it ran the update the site asked for."""
    user = await _token_user(db, authorization, None)
    user.widget_update_requested_at = None
    await db.commit()
    return {"requested": False}


@router.get("/today")
async def today(
    db: DbSession,
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None, max_length=120),
) -> dict:
    user = await _token_user(db, authorization, token)
    workspace = await owner_workspace(db, user.id)
    if workspace is None:
        raise HTTPException(status_code=403, detail="Sem operação.")
    zone = await user_time_zone(db, workspace.id, user.id)
    now = datetime.now(zone)
    today_date = local_date(now, zone)
    period = user.widget_period or "today"
    midnight, tomorrow, start_date, end_date = _widget_bounds(period, today_date, zone)
    label = _period_label(period, start_date)
    is_today = period == "today"
    from app.bots.hidden import not_hidden_bot

    own = and_(TgOrder.workspace_id == workspace.id, not_hidden_bot(TgOrder.bot_id))
    generated = await db.scalar(
        select(func.count(TgOrder.id)).where(own, TgOrder.created_at >= midnight, TgOrder.created_at < tomorrow,
            TgOrder.gateway_transaction_id.is_not(None), TgOrder.gateway_transaction_id != "")
    ) or 0
    paid_rows = (await db.execute(
        select(TgOrder.paid_at, TgOrder.amount, func.coalesce(TgOrder.partner_net, TgOrder.net_amount, TgOrder.amount))
        .where(own, TgOrder.status == "paid", TgOrder.paid_at >= midnight, TgOrder.paid_at < tomorrow,
            TgOrder.gateway_transaction_id.is_not(None), TgOrder.gateway_transaction_id != "")
    )).all()
    commission_rows = (await db.execute(
        select(TgOrder.paid_at, TgOrder.split_amount).where(
            TgOrder.split_chief_user_id == user.id, TgOrder.status == "paid",
            TgOrder.paid_at >= midnight, TgOrder.paid_at < tomorrow, TgOrder.split_amount.is_not(None),
        )
    )).all()
    shark_rows = (await db.execute(
        select(SharkTransaction.paid_at, SharkTransaction.amount).where(
            SharkTransaction.workspace_id == workspace.id, SharkTransaction.status == "paid",
            SharkTransaction.paid_at >= midnight, SharkTransaction.paid_at < tomorrow,
        )
    )).all()
    shark_generated = await db.scalar(
        select(func.count(SharkTransaction.id)).where(
            SharkTransaction.workspace_id == workspace.id,
            SharkTransaction.created_at_source >= midnight, SharkTransaction.created_at_source < tomorrow,
        )
    ) or 0
    views = int(await db.scalar(
        select(func.coalesce(func.sum(InstagramAccountDailyViews.views), 0)).where(
            InstagramAccountDailyViews.workspace_id == workspace.id,
            InstagramAccountDailyViews.day >= start_date,
            InstagramAccountDailyViews.day <= end_date,
        )
    ) or 0)

    revenue = profit = commissions = Decimal("0")
    shark = Decimal("0")

    if is_today:
        # Hourly cumulative series (existing behaviour).
        hours: list[Decimal] = [Decimal("0")] * 24
        commission_hours: list[Decimal] = [Decimal("0")] * 24
        for paid_at, amount, kept in paid_rows:
            moment = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
            hours[moment.astimezone(zone).hour] += Decimal(amount)
            revenue += Decimal(amount)
            profit += Decimal(kept)
        for paid_at, amount in shark_rows:
            moment = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
            hours[moment.astimezone(zone).hour] += Decimal(amount or 0)
            shark += Decimal(amount or 0)
        for paid_at, amount in commission_rows:
            moment = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
            commission_hours[moment.astimezone(zone).hour] += Decimal(amount)
            commissions += Decimal(amount)
        profit += commissions
        running = crunning = Decimal("0")
        series: list[float] = []
        commission_series: list[float] = []
        for hour in range(now.hour + 1):
            running += hours[hour]
            crunning += commission_hours[hour]
            series.append(float(running.quantize(CENT)))
            commission_series.append(float(crunning.quantize(CENT)))
    else:
        # Daily totals series for multi-day periods.
        days_count = (end_date - start_date).days + 1
        daily: dict[date, Decimal] = {start_date + timedelta(days=i): Decimal("0") for i in range(days_count)}
        for paid_at, amount, kept in paid_rows:
            moment = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
            d = moment.astimezone(zone).date()
            if d in daily:
                daily[d] += Decimal(amount)
            revenue += Decimal(amount)
            profit += Decimal(kept)
        for paid_at, amount in shark_rows:
            moment = paid_at if paid_at.tzinfo else paid_at.replace(tzinfo=timezone.utc)
            d = moment.astimezone(zone).date()
            if d in daily:
                daily[d] += Decimal(amount or 0)
            shark += Decimal(amount or 0)
        for _, amount in commission_rows:
            commissions += Decimal(amount)
        profit += commissions
        series = [float(daily[start_date + timedelta(days=i)].quantize(CENT)) for i in range(days_count)]
        commission_series = []

    is_admin = user.platform_role == "SUPER_ADMIN"
    fees = Decimal("0")
    if is_admin:
        fees = Decimal(await db.scalar(
            select(func.coalesce(func.sum(TgOrder.transaction_fee), 0)).where(
                TgOrder.status == "paid", TgOrder.paid_at >= midnight, TgOrder.paid_at < tomorrow,
            )
        ) or 0)
    sales = revenue + shark
    total = sales + commissions + fees if is_admin else sales
    return {
        "name": "Flash",
        "theme": user.widget_theme,
        "period": period,
        "period_label": label,
        "update_requested": user.widget_update_requested_at is not None,
        "sales": float(sales.quantize(CENT)),
        "sales_count": len(paid_rows) + len(shark_rows),
        "shark_revenue": float(shark.quantize(CENT)),
        "shark_sales": len(shark_rows),
        "views": views,
        "pix_generated": generated + shark_generated,
        "pix_paid": len(paid_rows) + len(shark_rows),
        "flash_pix_generated": generated,
        "flash_pix_paid": len(paid_rows),
        "shark_pix_generated": shark_generated,
        "shark_pix_paid": len(shark_rows),
        "revenue": float(revenue.quantize(CENT)),
        "profit": float(profit.quantize(CENT)),
        "commissions": float(commissions.quantize(CENT)),
        "series": series,
        "commission_series": commission_series,
        "fees": float(fees.quantize(CENT)),
        "total": float(total.quantize(CENT)),
        "is_admin": is_admin,
        "updated_at": now.strftime("%H:%M") if is_today else label,
    }
