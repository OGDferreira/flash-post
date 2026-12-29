from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import DbSession, SuperAdminUser, require_csrf
from app.models import SystemSetting

router = APIRouter(tags=["landing"])

LANDING_CONFIG_KEY = "landing_page_config"

_DEFAULT_CONFIG: dict[str, Any] = {
    "bg_image": "",
    "plan_mensal_image": "",
    "plan_premium_image": "",
    "plan_vip_image": "",
    "plan_mensal_checkout": "",
    "plan_premium_checkout": "",
    "plan_vip_checkout": "",
}


async def _get_config(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(SystemSetting, LANDING_CONFIG_KEY)
    if row is None:
        return _DEFAULT_CONFIG.copy()
    return {**_DEFAULT_CONFIG, **row.value}


class LandingConfigUpdate(BaseModel):
    bg_image: str = ""
    plan_mensal_image: str = ""
    plan_premium_image: str = ""
    plan_vip_image: str = ""
    plan_mensal_checkout: str = ""
    plan_premium_checkout: str = ""
    plan_vip_checkout: str = ""


@router.get("/api/landing/config")
async def get_landing_config(db: DbSession) -> dict[str, Any]:
    return await _get_config(db)


@router.put("/api/admin/landing/config", dependencies=[Depends(require_csrf)])
async def update_landing_config(payload: LandingConfigUpdate, admin: SuperAdminUser, db: DbSession) -> dict[str, Any]:
    value = payload.model_dump()
    row = await db.get(SystemSetting, LANDING_CONFIG_KEY)
    if row is None:
        db.add(SystemSetting(key=LANDING_CONFIG_KEY, value=value, updated_by_user_id=admin.id))
    else:
        row.value = value
        row.updated_by_user_id = admin.id
    await db.commit()
    return value
