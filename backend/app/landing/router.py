import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import DbSession, SuperAdminUser, require_csrf
from app.instagram.storage import SupabaseStorageError, get_storage
from app.models import SystemSetting

router = APIRouter(tags=["landing"])

PROJECTS_KEY = "landing_projects"
_ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024

_DEFAULT_PLANS: list[dict] = [
    {
        "id": "1",
        "name": "Mensal",
        "price": 49,
        "tag": "",
        "image": "",
        "checkout_url": "",
        "featured": False,
        "benefits": ["Publicações agendadas", "Loop de vídeos", "Relatórios básicos", "Suporte por chat"],
    },
    {
        "id": "2",
        "name": "Pack Premium",
        "price": 249,
        "tag": "mais vendido",
        "image": "",
        "checkout_url": "",
        "featured": True,
        "benefits": ["Tudo do Mensal", "Automações ManyChat", "Múltiplas contas", "Análises avançadas", "Suporte prioritário"],
    },
    {
        "id": "3",
        "name": "VIP Personalizado",
        "price": 299,
        "tag": "",
        "image": "",
        "checkout_url": "",
        "featured": False,
        "benefits": ["Tudo do Pack Premium", "Onboarding dedicado", "Configuração personalizada", "Gerente de conta exclusivo"],
    },
]

_DEFAULT_CONFIG: dict[str, Any] = {
    "template": "default",
    "headline": "Automatize seu Instagram",
    "headline_highlight": "no piloto automático",
    "subheadline": "Loops de vídeo, publicações agendadas e automações inteligentes para crescer sem esforço.",
    "cta_text": "Quero começar agora",
    "badge_text": "⚡ Novo — acesso limitado",
    "bg_image": "",
    "plans": _DEFAULT_PLANS,
}


def _project_key(project_id: str) -> str:
    return f"landing_project_{project_id}"


async def _get_projects(db: AsyncSession) -> list[dict]:
    row = await db.get(SystemSetting, PROJECTS_KEY)
    return row.value if row and isinstance(row.value, list) else []


async def _get_project_config(db: AsyncSession, project_id: str) -> dict[str, Any]:
    key = _project_key(project_id)
    row = await db.get(SystemSetting, key)
    if row is None:
        return dict(_DEFAULT_CONFIG)
    cfg = dict(_DEFAULT_CONFIG)
    cfg.update(row.value)
    return cfg


async def _save_projects(db: AsyncSession, projects: list, user_id: Any) -> None:
    row = await db.get(SystemSetting, PROJECTS_KEY)
    if row is None:
        db.add(SystemSetting(key=PROJECTS_KEY, value=projects, updated_by_user_id=user_id))
    else:
        row.value = projects
        row.updated_by_user_id = user_id


def _lp_html_path() -> Path:
    return Path(__file__).parent.parent / "static" / "lp.html"


async def _serve_lp(slug: str, config: dict) -> HTMLResponse:
    path = _lp_html_path()
    if not path.is_file():
        raise HTTPException(status_code=503, detail="Landing page não disponível ainda (aguardando build).")
    html = path.read_text(encoding="utf-8")
    boot = (
        "<script>window.__LP_CONFIG__="
        + json.dumps(config, ensure_ascii=False)
        + ";window.__LP_SLUG__="
        + json.dumps(slug)
        + ";</script>"
    )
    html = html.replace("<!-- __LP_BOOT__ -->", boot, 1)
    return HTMLResponse(content=html, headers={"Cache-Control": "no-cache"})


# ── Public LP routes (before static fallback) ──────────────────────────────

@router.get("/lp", include_in_schema=False)
async def serve_lp_default(db: DbSession):
    projects = await _get_projects(db)
    if not projects:
        raise HTTPException(status_code=404, detail="Nenhuma landing page criada ainda.")
    first = projects[0]
    config = await _get_project_config(db, first["id"])
    return await _serve_lp(first["slug"], config)


@router.get("/lp/{slug}", include_in_schema=False)
async def serve_lp_slug(slug: str, db: DbSession):
    projects = await _get_projects(db)
    project = next((p for p in projects if p["slug"] == slug), None)
    if not project:
        raise HTTPException(status_code=404, detail="Landing page não encontrada.")
    config = await _get_project_config(db, project["id"])
    return await _serve_lp(slug, config)


# ── Admin endpoints ─────────────────────────────────────────────────────────

@router.get("/api/admin/landing/projects")
async def list_projects(_admin: SuperAdminUser, db: DbSession) -> list[dict]:
    return await _get_projects(db)


class CreateProjectPayload(BaseModel):
    name: str
    slug: str


@router.post("/api/admin/landing/projects", dependencies=[Depends(require_csrf)])
async def create_project(payload: CreateProjectPayload, admin: SuperAdminUser, db: DbSession) -> dict:
    if not payload.slug or not payload.slug.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=422, detail="Slug deve conter apenas letras, números, hífens e underscores.")
    projects = await _get_projects(db)
    if any(p["slug"] == payload.slug for p in projects):
        raise HTTPException(status_code=409, detail="Slug já em uso.")
    new_project: dict = {
        "id": uuid.uuid4().hex,
        "name": payload.name,
        "slug": payload.slug,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    projects.append(new_project)
    await _save_projects(db, projects, admin.id)
    key = _project_key(new_project["id"])
    db.add(SystemSetting(key=key, value=dict(_DEFAULT_CONFIG), updated_by_user_id=admin.id))
    await db.commit()
    return new_project


@router.delete("/api/admin/landing/projects/{project_id}", dependencies=[Depends(require_csrf)])
async def delete_project(project_id: str, admin: SuperAdminUser, db: DbSession) -> dict:
    projects = await _get_projects(db)
    projects = [p for p in projects if p["id"] != project_id]
    await _save_projects(db, projects, admin.id)
    key = _project_key(project_id)
    row = await db.get(SystemSetting, key)
    if row:
        await db.delete(row)
    await db.commit()
    return {"ok": True}


@router.get("/api/admin/landing/projects/{project_id}/config")
async def get_project_config(project_id: str, _admin: SuperAdminUser, db: DbSession) -> dict:
    return await _get_project_config(db, project_id)


class PlanPayload(BaseModel):
    id: str = ""
    name: str = ""
    price: float = 0
    tag: str = ""
    image: str = ""
    checkout_url: str = ""
    featured: bool = False
    benefits: list[str] = []


class ProjectConfigUpdate(BaseModel):
    template: str = "default"
    headline: str = ""
    headline_highlight: str = ""
    subheadline: str = ""
    cta_text: str = ""
    badge_text: str = ""
    bg_image: str = ""
    plans: list[PlanPayload] = []


@router.put("/api/admin/landing/projects/{project_id}/config", dependencies=[Depends(require_csrf)])
async def update_project_config(
    project_id: str, payload: ProjectConfigUpdate, admin: SuperAdminUser, db: DbSession
) -> dict:
    projects = await _get_projects(db)
    if not any(p["id"] == project_id for p in projects):
        raise HTTPException(status_code=404, detail="Projeto não encontrado.")
    value = payload.model_dump()
    key = _project_key(project_id)
    row = await db.get(SystemSetting, key)
    if row is None:
        db.add(SystemSetting(key=key, value=value, updated_by_user_id=admin.id))
    else:
        row.value = value
        row.updated_by_user_id = admin.id
    await db.commit()
    return value


@router.post("/api/admin/landing/upload-image", dependencies=[Depends(require_csrf)])
async def upload_landing_image(_admin: SuperAdminUser, file: UploadFile) -> dict[str, str]:
    content_type = file.content_type or ""
    if content_type not in _ALLOWED_IMAGE_TYPES:
        raise HTTPException(status_code=415, detail="Tipo de arquivo não suportado. Use JPEG, PNG, WebP ou GIF.")
    data = await file.read(_MAX_IMAGE_BYTES + 1)
    if len(data) > _MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Imagem muito grande. Máximo 10 MB.")
    ext = content_type.split("/")[-1].replace("jpeg", "jpg")
    storage_path = f"landing/{uuid.uuid4().hex}.{ext}"
    try:
        storage = get_storage()
        await storage.upload(storage_path, data, content_type, upsert=True)
        url = await storage.create_signed_url(storage_path)
    except SupabaseStorageError as exc:
        raise HTTPException(status_code=502, detail=f"Falha no upload: {exc}") from exc
    return {"url": url}
