"""Workspace and policy management routes with strict membership scoping."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import AuthenticatedPrincipal, get_current_principal, get_db
from backend.api.schemas import (
    AuditLogSummary,
    WorkspaceCreateRequest,
    WorkspacePolicyUpdateRequest,
    WorkspaceSummary,
)
from backend.models import AuditLog, Workspace, WorkspaceMember
from backend.security.audit import write_audit_log

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "workspace"


async def _require_membership(
    db: AsyncSession, workspace_id: str, user_id: str
) -> tuple[Workspace, str]:
    res = await db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user_id)
    )
    row = res.first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "NOT_FOUND", "message": "Workspace not found or access denied."},
        )
    return row[0], row[1]


def _to_summary(ws: Workspace, role: str) -> WorkspaceSummary:
    return WorkspaceSummary(
        id=ws.id,
        organization_id=ws.organization_id,
        name=ws.name,
        slug=ws.slug,
        role=role,
        execution_mode=ws.execution_mode,
        routing_mode=ws.routing_mode,
        privacy_policy=ws.privacy_policy,
        created_at=ws.created_at,
    )


@router.get("", response_model=list[WorkspaceSummary])
async def list_workspaces(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceSummary]:
    """List only workspaces the authenticated user belongs to."""
    res = await db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == principal.user.id)
        .order_by(Workspace.created_at.asc())
    )
    return [_to_summary(ws, role) for ws, role in res.all()]


@router.post("", response_model=WorkspaceSummary, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceSummary:
    """Create a new isolated workspace under the user's primary organization."""
    org_res = await db.execute(
        select(Workspace.organization_id)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == principal.user.id)
        .order_by(Workspace.created_at.asc())
        .limit(1)
    )
    org_id = org_res.scalar_one_or_none()
    if org_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "ORG_NOT_FOUND", "message": "User has no associated organization."},
        )

    slug = f"{_slugify(payload.name)}-{str(uuid.uuid4())[:6]}"
    ws = Workspace(
        organization_id=org_id,
        name=payload.name.strip(),
        slug=slug,
        execution_mode=payload.execution_mode,
        routing_mode=payload.routing_mode,
        privacy_policy=payload.privacy_policy,
    )
    db.add(ws)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=principal.user.id, role="owner"))

    await write_audit_log(
        db,
        workspace_id=ws.id,
        actor_type="user",
        actor_id=principal.user.id,
        action="workspace.create",
        resource=f"workspace:{ws.id}",
        decision="allow",
        params={"name": ws.name, "privacy_policy": ws.privacy_policy},
        result_status="created",
    )
    await db.commit()
    await db.refresh(ws)
    return _to_summary(ws, "owner")


@router.get("/{workspace_id}", response_model=WorkspaceSummary)
async def get_workspace(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceSummary:
    ws, role = await _require_membership(db, workspace_id, principal.user.id)
    return _to_summary(ws, role)


@router.patch("/{workspace_id}/policy", response_model=WorkspaceSummary)
async def update_workspace_policy(
    workspace_id: str,
    payload: WorkspacePolicyUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceSummary:
    """Update workspace execution, routing, or privacy policy (owner/admin only)."""
    ws, role = await _require_membership(db, workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )

    changes: dict[str, str] = {}
    if payload.execution_mode is not None:
        ws.execution_mode = payload.execution_mode
        changes["execution_mode"] = payload.execution_mode
    if payload.routing_mode is not None:
        ws.routing_mode = payload.routing_mode
        changes["routing_mode"] = payload.routing_mode
    if payload.privacy_policy is not None:
        ws.privacy_policy = payload.privacy_policy
        changes["privacy_policy"] = payload.privacy_policy

    await write_audit_log(
        db,
        workspace_id=ws.id,
        actor_type="user",
        actor_id=principal.user.id,
        action="workspace.policy.update",
        resource=f"workspace:{ws.id}",
        decision="allow",
        risk_level="medium",
        params=changes,
        result_status="updated",
    )
    await db.commit()
    await db.refresh(ws)
    return _to_summary(ws, role)


@router.get("/{workspace_id}/audit-logs", response_model=list[AuditLogSummary])
async def list_workspace_audit_logs(
    workspace_id: str,
    limit: int = 50,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogSummary]:
    """Read immutable audit events scoped strictly to the authorized workspace."""
    _ws, role = await _require_membership(db, workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    safe_limit = max(1, min(limit, 200))
    res = await db.execute(
        select(AuditLog)
        .where(AuditLog.workspace_id == workspace_id)
        .order_by(AuditLog.id.desc())
        .limit(safe_limit)
    )
    return [
        AuditLogSummary(
            id=row.id,
            workspace_id=row.workspace_id,
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            action=row.action,
            resource=row.resource,
            decision=row.decision,
            risk_level=row.risk_level,
            redacted_params=row.redacted_params,
            result_status=row.result_status,
            created_at=row.created_at,
        )
        for row in res.scalars().all()
    ]
