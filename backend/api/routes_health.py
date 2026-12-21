"""Health, readiness, and host resource telemetry routes."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, select

from backend import __version__
from backend.api.deps import get_app_settings, get_db_manager
from backend.config import Settings
from backend.db import DatabaseManager
from backend.models import Provider
from backend.monitoring.resources import collect_system_resources

router = APIRouter(tags=["system"])


@router.get("/health")
async def liveness(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
    """Lightweight liveness probe."""
    return {
        "status": "ok",
        "service": "ai-harvest-backend",
        "version": __version__,
        "profile": settings.ai_harvest_profile,
        "environment": settings.ai_harvest_env,
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/health/ready")
async def readiness(
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    """Independent readiness probe verifying DB connectivity and host resource state."""
    db_ok = await db_manager.ping()
    provider_count = 0
    if db_ok:
        try:
            async with db_manager.sessionmaker() as db:
                res = await db.execute(
                    select(func.count()).select_from(Provider).where(Provider.is_enabled.is_(True))
                )
                provider_count = int(res.scalar_one() or 0)
        except Exception:
            provider_count = 0
    resources = collect_system_resources(settings)
    ready = db_ok
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "degraded",
        "version": __version__,
        "profile": settings.ai_harvest_profile,
        "checks": {
            "database": {
                "ok": db_ok,
                "dialect": "sqlite" if settings.is_sqlite else "postgresql",
            },
            "providers": {
                "ok": True,
                "configured_count": provider_count,
                "note": (
                    f"{provider_count} enabled provider(s) configured."
                    if provider_count > 0
                    else "No providers configured yet. Add one under Models."
                ),
            },
            "memory_guard": {
                "ok": True,
                "available_mib": resources["memory"]["available_mib"],
                "can_launch_browser": resources["guards"]["can_launch_browser"],
                "can_launch_local_model": resources["guards"]["can_launch_local_model"],
            },
        },
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/system/resources")
async def system_resources(settings: Settings = Depends(get_app_settings)) -> dict[str, Any]:
    """Live host CPU, RAM, swap, disk, GPU, and tool availability."""
    return collect_system_resources(settings)
