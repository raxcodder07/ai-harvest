"""FastAPI application factory for AI HARVEST."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend import __version__
from backend.api import (
    routes_agents_terminal,
    routes_auth,
    routes_health,
    routes_part32,
    routes_part32_ext,
    routes_platform,
    routes_providers,
    routes_pty,
    routes_tasks,
    routes_workspaces,
    routes_ws,
)
from backend.browser.engine import BrowserEngine
from backend.config import Settings, get_settings
from backend.core.events import EventBus
from backend.core.model_router.router import ModelRouter
from backend.core.orchestration.orchestrator import Orchestrator
from backend.core.task_manager.state_machine import TaskManager
from backend.db import DatabaseManager
from backend.desktop.engine import DesktopEngine
from backend.monitoring.logging import configure_logging
from backend.security.policy import PolicyEngine
from backend.security.rate_limit import SlidingWindowRateLimiter
from backend.terminal.engine import TerminalEngine

logger = logging.getLogger("ai_harvest.api")
_SAFE_REQ_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


def create_app(settings: Settings | None = None, *, init_db_on_startup: bool = True) -> FastAPI:
    """Build and configure an independent AI HARVEST FastAPI application instance."""
    resolved = settings or get_settings()
    resolved.resolve_secrets()
    configure_logging(resolved.ai_harvest_log_level)

    db_manager = DatabaseManager(resolved)
    event_bus = EventBus()
    task_manager = TaskManager(event_bus)
    policy_engine = PolicyEngine()
    model_router = ModelRouter()
    orchestrator = Orchestrator(
        task_manager=task_manager,
        event_bus=event_bus,
        max_concurrency=resolved.max_concurrent_subtasks,
    )
    terminal_engine = TerminalEngine(resolved.ai_harvest_workspace_root)
    browser_engine = BrowserEngine(resolved)
    desktop_engine = DesktopEngine()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        app.state.settings = resolved
        app.state.db_manager = db_manager
        app.state.event_bus = event_bus
        app.state.task_manager = task_manager
        app.state.policy_engine = policy_engine
        app.state.model_router = model_router
        app.state.orchestrator = orchestrator
        app.state.terminal_engine = terminal_engine
        app.state.browser_engine = browser_engine
        app.state.desktop_engine = desktop_engine
        if init_db_on_startup and resolved.is_sqlite:
            await db_manager.init_schema()
        async with db_manager.sessionmaker() as db:
            recovered = await task_manager.recover_interrupted_on_startup(db)
            if recovered:
                await db.commit()
                logger.warning(
                    "Recovered interrupted tasks after restart",
                    extra={"extra_data": {"task_ids": recovered}},
                )
        logger.info(
            "AI HARVEST backend started",
            extra={
                "extra_data": {
                    "version": __version__,
                    "profile": resolved.ai_harvest_profile,
                    "env": resolved.ai_harvest_env,
                }
            },
        )
        try:
            yield
        finally:
            await browser_engine.close_visual_session()
            await db_manager.dispose()
            logger.info("AI HARVEST backend stopped")

    is_prod = resolved.ai_harvest_env == "production"
    app = FastAPI(
        title="AI HARVEST API",
        version=__version__,
        description="Unified Multi-Model Autonomous AI Operating Environment",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )
    app.state.settings = resolved
    app.state.db_manager = db_manager
    app.state.event_bus = event_bus
    app.state.task_manager = task_manager
    app.state.policy_engine = policy_engine
    app.state.auth_rate_limiter = SlidingWindowRateLimiter(max_requests=15, window_seconds=60.0)
    app.state.model_router = model_router
    app.state.orchestrator = orchestrator
    app.state.terminal_engine = terminal_engine
    app.state.browser_engine = browser_engine
    app.state.desktop_engine = desktop_engine

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_id_and_security_headers_middleware(request: Request, call_next):
        raw_req_id = request.headers.get("X-Request-ID", "")
        req_id = (
            raw_req_id
            if raw_req_id and _SAFE_REQ_ID_RE.match(raw_req_id)
            else f"req_{uuid.uuid4().hex[:16]}"
        )
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        if request.url.path.startswith("/api/v1/auth/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "unknown")
        if isinstance(exc.detail, dict):
            code = str(exc.detail.get("code", "HTTP_ERROR"))
            message = str(exc.detail.get("message", "Request failed."))
            details = dict(exc.detail.get("details", {}))
            retryable = bool(exc.detail.get("retryable", False))
        else:
            code = "HTTP_ERROR"
            message = str(exc.detail)
            details = {}
            retryable = False
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "retryable": retryable,
                    "details": details,
                    "request_id": req_id,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "unknown")
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "retryable": False,
                    "details": {"issues": exc.errors()},
                    "request_id": req_id,
                }
            },
        )

    app.include_router(routes_health.router, prefix="/api/v1")
    app.include_router(routes_auth.router, prefix="/api/v1")
    app.include_router(routes_workspaces.router, prefix="/api/v1")
    app.include_router(routes_tasks.router, prefix="/api/v1")
    app.include_router(routes_providers.router, prefix="/api/v1")
    app.include_router(routes_agents_terminal.router, prefix="/api/v1")
    app.include_router(routes_platform.router, prefix="/api/v1")
    app.include_router(routes_part32.router, prefix="/api/v1")
    app.include_router(routes_part32_ext.router, prefix="/api/v1")
    app.include_router(routes_ws.router)
    app.include_router(routes_pty.router)
    return app


app = create_app()
