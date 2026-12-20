"""Append-only audit log helper with automatic parameter redaction."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import AuditLog
from backend.monitoring.logging import redact_data


async def write_audit_log(
    db: AsyncSession,
    *,
    workspace_id: str | None,
    actor_type: str,
    actor_id: str,
    action: str,
    resource: str,
    decision: str,
    risk_level: str = "low",
    params: dict[str, Any] | None = None,
    result_status: str = "ok",
) -> AuditLog:
    """Persist an immutable audit event with redacted parameters."""
    entry = AuditLog(
        workspace_id=workspace_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource=resource,
        decision=decision,
        risk_level=risk_level,
        redacted_params=redact_data(params or {}),
        result_status=result_status,
    )
    db.add(entry)
    return entry
