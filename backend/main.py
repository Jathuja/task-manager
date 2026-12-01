from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import PyMongoError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from core.config import Settings, get_settings
from core.database import DatabaseManager
from core.exceptions import register_exception_handlers
from core.logging import RequestCorrelationMiddleware, configure_logging
from core.rate_limit import InMemoryRateLimiter
from routers.activity import router as activity_router
from routers.alerts import router as alerts_router
from routers.analytics import router as analytics_router
from routers.auth import router as auth_router
from routers.health import router as health_router
from routers.milestones import router as milestones_router
from routers.projects import router as projects_router
from routers.tasks import router as tasks_router
from routers.users import router as users_router
from routers.ws import router as ws_router
from services.alert_service import deadline_scheduler_loop
from services.email_service import SmtpEmailService
from services.storage_service import ProfileStorageService
from services.websocket_manager import ConnectionManager

logger = logging.getLogger(__name__)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline defensive HTTP security headers to responses."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


def create_app(
    settings: Optional[Settings] = None,
    *,
    db_manager: Optional[DatabaseManager] = None,
    email_service: Optional[object] = None,
    storage_service: Optional[ProfileStorageService] = None,
) -> FastAPI:
    """Create and configure the PlanNex FastAPI application."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    if app_settings.ephemeral_secret_generated:
        logger.warning(
            "JWT_SECRET_KEY is not set; using an ephemeral random key for %s mode.",
            app_settings.app_env,
        )

    manager_db = db_manager or DatabaseManager(app_settings)
    ws_manager = ConnectionManager(max_connections_per_user=app_settings.ws_max_connections_per_user)
    mail_svc = email_service or SmtpEmailService(app_settings)
    store_svc = storage_service or ProfileStorageService(app_settings)

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        app_settings.upload_dir.mkdir(parents=True, exist_ok=True)
        if manager_db._client is None and app_settings.database_url:
            manager_db.connect()

        if app_settings.database_url or manager_db._client is not None:
            try:
                await manager_db.ensure_indexes()
                logger.info("MongoDB indexes verified successfully.")
            except PyMongoError as exc:
                logger.error("MongoDB startup index verification failed: %s", type(exc).__name__)
                if app_settings.app_env == "production":
                    raise

        stop_event = asyncio.Event()
        scheduler_task: Optional[asyncio.Task] = None
        if app_settings.alert_scheduler_enabled and (
            app_settings.database_url or manager_db._client is not None
        ):
            scheduler_task = asyncio.create_task(
                deadline_scheduler_loop(manager_db, app_settings, stop_event)
            )
            logger.info("Started deadline alert scheduler.")

        logger.info("PlanNex API started in env=%s", app_settings.app_env)
        try:
            yield
        finally:
            stop_event.set()
            if scheduler_task is not None:
                scheduler_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await scheduler_task
            await ws_manager.close_all()
            await manager_db.close()
            logger.info("PlanNex API shutdown completed cleanly.")

    fastapi_app = FastAPI(
        title=app_settings.app_name,
        version="2.0.0",
        description=(
            "PlanNex cross-platform task and project management backend API "
            "supporting JWT sessions with refresh rotation, Google OAuth, email verification, "
            "password recovery, tasks, projects, milestones, activity logs, persistent alerts, and WebSockets."
        ),
        lifespan=lifespan,
    )

    fastapi_app.state.settings = app_settings
    fastapi_app.state.db_manager = manager_db
    fastapi_app.state.ws_manager = ws_manager
    fastapi_app.state.email_service = mail_svc
    fastapi_app.state.storage_service = store_svc
    fastapi_app.state.rate_limiter = InMemoryRateLimiter()

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Auth-Transport",
            "X-Request-ID",
            "X-Requested-With",
        ],
    )
    fastapi_app.add_middleware(SecurityHeadersMiddleware)
    fastapi_app.add_middleware(RequestCorrelationMiddleware)

    register_exception_handlers(fastapi_app)

    fastapi_app.include_router(health_router)
    fastapi_app.include_router(auth_router)
    fastapi_app.include_router(users_router)
    fastapi_app.include_router(analytics_router)
    fastapi_app.include_router(projects_router)
    fastapi_app.include_router(tasks_router)
    fastapi_app.include_router(milestones_router)
    fastapi_app.include_router(activity_router)
    fastapi_app.include_router(alerts_router)
    fastapi_app.include_router(ws_router)

    return fastapi_app


app = create_app()
