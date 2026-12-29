import asyncio
import logging
import mimetypes
import traceback
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.admin.devilpost import router as admin_devilpost_router
from app.admin.impersonation import router as admin_impersonation_router
from app.admin.notifications import router as admin_notifications_router
from app.admin.router import router as admin_router
from app.admin.operations import router as admin_operations_router
from app.analytics.bots import router as bot_performance_router
from app.analytics.media import router as publication_insights_router
from app.analytics.router import router as analytics_router
from app.auth.router import router as auth_router
from app.bots.campaigns import router as bot_campaigns_router
from app.bots.router import router as bots_router
from app.core.database import dispose_engine, get_session_factory
from app.diagnostics.router import router as diagnostics_router
from app.api.health import router as health_router
from app.core.config import get_settings
from app.core.rate_limit import LoginRateLimiter
from app.core.redaction import install_app_logging, install_log_redaction, redact_secrets
from app.collaborators.invites import router as collaborator_invites_router
from app.collaborators.router import router as collaborators_router
from app.emails.router import router as emails_router
from app.finance.router import router as finance_router
from app.subscriptions.router import admin_router as subscription_admin_router, router as subscription_router
from app.global_chat.router import router as global_chat_router
from app.legal import router as legal_router
from app.models import DiagnosticsEvent
from app.instagram.router import router as instagram_router
from app.instagram.connection_links_router import router as instagram_connection_links_router
from app.instagram.folders_router import router as instagram_folders_router
from app.instagram.media_router import router as media_router
from app.instagram.webhooks import router as instagram_webhooks_router
from app.instagram.automation_router import router as instagram_automation_router
from app.publications.router import router as publications_router
from app.loops.router import router as loops_router
from app.x.router import router as x_router
from app.x.folders_router import router as x_folders_router
from app.x.loops_router import router as x_loops_router
from app.x.publications_router import router as x_publications_router
from app.x.admin_router import router as x_admin_router
from app.notifications.router import router as notifications_router
from app.shark.router import router as shark_router
from app.smokepay.router import router as smokepay_router
from app.bots.gateways_router import router as payment_gateways_router
from app.widget.router import router as widget_router
from app.affiliates.router import router as affiliates_router
from app.partners.router import router as partners_router
from app.partners.fee_routes import router as partner_fees_router
from app.partners.chief_routes import router as chief_partners_router
from app.partners.bot_share_router import router as bot_partners_router
from app.partners.forward_router import router as forward_sales_router
from app.wallet.router import admin_router as partner_wallets_router, router as wallet_router
from app.extensions.router import router as extensions_router
from app.ig_extension.router import router as ig_extension_router
from app.support.router import router as support_router
from app.ranking.router import router as ranking_router
from app.analytics.flash_funnel import router as flash_funnel_router
from app.links.router import router as links_router
from app.landing.router import router as landing_router
from app.workers.scheduler_service import create_scheduler

settings = get_settings()
logger = logging.getLogger(__name__)
install_log_redaction()
install_app_logging()


class _SensitiveAccessLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if (
            isinstance(args, tuple)
            and len(args) >= 3
            and isinstance(args[2], str)
            and (
                args[2].split("?", 1)[0] == "/api/instagram/callback"
                or args[2].split("?", 1)[0] == "/api/instagram/webhook"
                or args[2].split("?", 1)[0].startswith("/api/sharkbot/webhook/")
                or args[2].split("?", 1)[0].startswith("/api/webhooks/smokepay/")
            )
        ):
            sanitized_args = list(args)
            sanitized_args[2] = (
                "/api/instagram/callback"
                if args[2].split("?", 1)[0] == "/api/instagram/callback"
                else (
                    "/api/instagram/webhook"
                    if args[2].split("?", 1)[0] == "/api/instagram/webhook"
                    else "/api/sharkbot/webhook/[redacted]"
                    if args[2].split("?", 1)[0].startswith("/api/sharkbot/webhook/")
                    else "/api/webhooks/smokepay/[redacted]"
                )
            )
            record.args = tuple(sanitized_args)
        return True


logging.getLogger("uvicorn.access").addFilter(_SensitiveAccessLogFilter())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_runtime()
    scheduler = create_scheduler()
    scheduler.start()
    _app.state.background_scheduler = scheduler
    logger.info("FlashPost background scheduler started.")

    async def _resync_bot_webhooks() -> None:
        # Re-point every active bot's Telegram webhook at this host (self-heals after a host move).
        try:
            from app.bots.engine import resync_webhooks

            async with get_session_factory()() as db:
                await resync_webhooks(db)
        except Exception:  # noqa: BLE001 - startup must never fail on this
            logger.exception("Telegram webhook resync on startup failed.")

    _app.state.webhook_resync_task = asyncio.create_task(_resync_bot_webhooks())
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
        logger.info("FlashPost background scheduler stopped.")
        await dispose_engine()


async def check_database_readiness() -> bool:
    try:
        async with get_session_factory()() as db:
            await db.execute(text("SELECT 1"))
    except (SQLAlchemyError, RuntimeError) as exc:
        logger.error("Readiness database check failed (%s).", type(exc).__name__)
        return False
    return True


def create_app(static_assets_dir: Path | None = None) -> FastAPI:
    application = FastAPI(
        title="FlashPost",
        summary="Operations platform for Instagram publishing and analytics.",
        version="0.14.2",
        lifespan=lifespan,
    )
    application.state.login_rate_limiter = LoginRateLimiter(
        get_settings().login_max_attempts,
        get_settings().login_window_seconds,
    )
    application.state.registration_rate_limiter = LoginRateLimiter(
        get_settings().registration_max_attempts,
        get_settings().registration_window_seconds,
    )
    application.state.nickname_check_rate_limiter = LoginRateLimiter(
        get_settings().nickname_check_max_attempts,
        get_settings().nickname_check_window_seconds,
    )
    application.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_signing_key,
        session_cookie="flashpost_session",
        max_age=settings.session_max_age_seconds,
        same_site="lax",
        https_only=settings.is_production or settings.public_base_url.startswith("https://"),
    )
    # Compress JSON/JS/CSS (large account lists and the bundle) over the wire.
    application.add_middleware(GZipMiddleware, minimum_size=1024)
    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.trusted_hosts,
    )
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(bot_campaigns_router)  # before /api/bots/{bot_id}
    application.include_router(bots_router)
    application.include_router(admin_notifications_router)
    application.include_router(admin_router)
    application.include_router(admin_impersonation_router)
    application.include_router(admin_operations_router)
    application.include_router(admin_devilpost_router)
    application.include_router(analytics_router)
    application.include_router(bot_performance_router)
    application.include_router(publication_insights_router)
    application.include_router(collaborator_invites_router)
    application.include_router(collaborators_router)
    application.include_router(emails_router)
    application.include_router(finance_router)
    application.include_router(subscription_router)
    application.include_router(subscription_admin_router)
    application.include_router(instagram_router)
    application.include_router(instagram_connection_links_router)
    application.include_router(instagram_automation_router)
    application.include_router(publications_router)
    application.include_router(instagram_webhooks_router)
    application.include_router(instagram_folders_router)
    application.include_router(media_router)
    application.include_router(loops_router)
    application.include_router(diagnostics_router)
    application.include_router(shark_router)
    application.include_router(smokepay_router)
    application.include_router(payment_gateways_router)
    application.include_router(widget_router)
    application.include_router(legal_router)
    application.include_router(notifications_router)
    application.include_router(affiliates_router)
    application.include_router(partners_router)
    application.include_router(bot_partners_router)
    application.include_router(partner_fees_router)
    application.include_router(chief_partners_router)
    application.include_router(forward_sales_router)
    application.include_router(wallet_router)
    application.include_router(partner_wallets_router)
    application.include_router(extensions_router)
    application.include_router(ig_extension_router)
    application.include_router(support_router)
    application.include_router(global_chat_router)
    application.include_router(ranking_router)
    application.include_router(flash_funnel_router)
    application.include_router(links_router)
    # X (Twitter) module
    application.include_router(x_router)
    application.include_router(x_folders_router)
    application.include_router(x_loops_router)
    application.include_router(x_publications_router)
    application.include_router(x_admin_router)
    application.include_router(landing_router)

    @application.get("/readiness", tags=["health"])
    async def readiness(
        database_ready: bool = Depends(check_database_readiness),
    ) -> JSONResponse:
        if not database_ready:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": "unavailable"},
            )
        return JSONResponse(content={"status": "ready", "database": "ok"})

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": "Request validation failed."},
        )

    @application.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled request error.")
        request.state.server_error_message = redact_secrets(
            f"{type(exc).__name__}: {str(exc)[:1500]}"
        )
        request.state.server_error_stack = redact_secrets(
            "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        )[-8000:]
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected error occurred."},
        )

    @application.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        if response.status_code >= 500 and request.url.path != "/api/diagnostics/events":
            workspace_value = request.session.get("workspace_id")
            if isinstance(workspace_value, str):
                try:
                    workspace_id = uuid.UUID(workspace_value)
                    user_value = request.session.get("user_id")
                    user_id = (
                        uuid.UUID(user_value)
                        if isinstance(user_value, str)
                        else None
                    )
                    async with get_session_factory()() as db:
                        db.add(
                            DiagnosticsEvent(
                                workspace_id=workspace_id,
                                user_id=user_id,
                                source="server",
                                level="error",
                                message=getattr(
                                    request.state,
                                    "server_error_message",
                                    f"HTTP {response.status_code} response",
                                )[:2000],
                                stack=getattr(
                                    request.state, "server_error_stack", None
                                ),
                                path=request.url.path[:500],
                            )
                        )
                        await db.commit()
                except (ValueError, SQLAlchemyError, RuntimeError):
                    logger.exception("Could not persist server error diagnostics.")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if settings.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    @application.head("/", include_in_schema=False)
    async def root_health_probe() -> Response:
        return Response(status_code=200, headers={"Cache-Control": "no-store"})

    frontend_dir = static_assets_dir or Path(__file__).parent / "static"
    index_file = frontend_dir / "index.html"
    landing_file = frontend_dir / "landing.html"
    _landing_csp = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )

    @application.get("/", include_in_schema=False)
    async def root(request: Request) -> Response:
        # Session cookie check: skip landing and go straight to the panel.
        if request.session.get("user_id"):
            return RedirectResponse("/dashboard", status_code=302, headers={"Cache-Control": "no-store"})
        if landing_file.is_file():
            return FileResponse(
                landing_file,
                headers={"Cache-Control": "no-cache", "Content-Security-Policy": _landing_csp},
            )
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    if index_file.is_file():
        resolved_frontend_dir = frontend_dir.resolve()

        @application.get("/{asset_path:path}", include_in_schema=False)
        async def frontend_fallback(asset_path: str, request: Request) -> Response:
            if asset_path == "api" or asset_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found.")
            # App icon via ?icon=dark|purple: the shell must carry the apple-touch-icon in the
            # static markup — iOS reads it at parse time for "Adicionar à Tela de Início" and
            # ignores the one JavaScript swaps in. Inject it server-side so the chosen icon sticks.
            icon = request.query_params.get("icon")
            if icon in {"dark", "purple"} and asset_path in {"", "index.html"}:
                html = (
                    index_file.read_text(encoding="utf-8")
                    .replace('href="/brand/apple-touch-icon.png"', f'href="/brand/flash-icon-{icon}-180.png"')
                    .replace('href="/manifest.webmanifest"', f'href="/manifest-{icon}.webmanifest"')
                )
                return Response(content=html, media_type="text/html", headers={"Cache-Control": "no-cache"})
            candidate = (frontend_dir / asset_path).resolve()
            if not candidate.is_relative_to(resolved_frontend_dir):
                raise HTTPException(status_code=404, detail="Not found.")
            if candidate.is_file():
                # Vite hashes everything under /assets, so it can be cached for good;
                # the shell, service worker and manifest must always be revalidated.
                cache = (
                    "public, max-age=31536000, immutable"
                    if asset_path.startswith("assets/")
                    else "no-cache"
                )
                media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                accept_enc = request.headers.get("accept-encoding", "")
                # Prefer Brotli (.br, ~20 % smaller than gzip) then fall back to gzip.
                br_file = candidate.with_name(candidate.name + ".br")
                if "br" in accept_enc and br_file.is_file():
                    return FileResponse(
                        br_file,
                        media_type=media_type,
                        headers={"Cache-Control": cache, "Content-Encoding": "br", "Vary": "Accept-Encoding"},
                    )
                gz_file = candidate.with_name(candidate.name + ".gz")
                if "gzip" in accept_enc and gz_file.is_file():
                    return FileResponse(
                        gz_file,
                        media_type=media_type,
                        headers={"Cache-Control": cache, "Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
                    )
                return FileResponse(candidate, headers={"Cache-Control": cache})
            if Path(asset_path).suffix:
                raise HTTPException(status_code=404, detail="Not found.")
            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    return application


app = create_app()
