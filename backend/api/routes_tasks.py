"""Tasks, conversations, approvals, and verification API routes."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.api.deps import AuthenticatedPrincipal, get_current_principal, get_db
from backend.api.routes_workspaces import _require_membership
from backend.core.events import EventBus
from backend.core.intelligence.classifier import classify_instruction
from backend.core.task_manager.state_machine import TaskManager
from backend.models import ApprovalRequest, Conversation, Message, Task, VerificationRecord
from backend.security.audit import write_audit_log

router = APIRouter(tags=["tasks"])


class TaskCreateRequest(BaseModel):
    workspace_id: str
    objective: str = Field(min_length=2, max_length=10000)
    title: str | None = Field(default=None, max_length=200)
    routing_mode: str | None = None
    execution_mode: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)
    conversation_id: str | None = None


class ClassifyPreviewRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=10000)


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approve_once|deny)$")
    note: str = Field(default="", max_length=500)


class ConversationCreateRequest(BaseModel):
    workspace_id: str
    title: str = Field(default="New Conversation", min_length=1, max_length=200)


def _get_task_manager(request: Request) -> TaskManager:
    return request.app.state.task_manager


def _get_event_bus(request: Request) -> EventBus:
    return request.app.state.event_bus


def _serialize_task(task: Task, include_steps: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": task.id,
        "workspace_id": task.workspace_id,
        "conversation_id": task.conversation_id,
        "title": task.title,
        "objective": task.objective,
        "task_class": task.task_class,
        "state": task.state,
        "routing_mode": task.routing_mode,
        "execution_mode": task.execution_mode,
        "plan": task.plan_json,
        "result": task.result_json,
        "error": task.error_json,
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat(),
    }
    if include_steps:
        out["steps"] = [
            {
                "id": s.id,
                "step_order": s.step_order,
                "agent_role": s.agent_role,
                "title": s.title,
                "state": s.state,
                "side_effect_class": s.side_effect_class,
                "depends_on": s.depends_on_json,
                "attempt": s.attempt,
                "checkpoint_seq": s.checkpoint_seq,
                "output_snapshot": s.output_snapshot,
                "error": s.error_json,
            }
            for s in sorted(task.steps, key=lambda item: item.step_order)
        ]
    return out


@router.post("/intelligence/classify")
async def preview_classification(
    payload: ClassifyPreviewRequest,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Preview Intelligence Engine task classification (A-H) and generated plan."""
    c = classify_instruction(payload.instruction)
    return {
        "task_class": c.task_class,
        "complexity": c.complexity,
        "needs_tools": c.needs_tools,
        "requires_coding": c.requires_coding,
        "requires_reasoning": c.requires_reasoning,
        "requires_vision": c.requires_vision,
        "requires_research": c.requires_research,
        "estimated_min_context": c.estimated_min_context,
        "reason": c.reason,
        "plan": [
            {
                "step_order": s.step_order,
                "agent_role": s.agent_role,
                "title": s.title,
                "side_effect_class": s.side_effect_class,
                "depends_on": s.depends_on,
            }
            for s in c.plan
        ],
    }


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _require_membership(db, payload.workspace_id, principal.user.id)
    conv = Conversation(
        workspace_id=payload.workspace_id,
        created_by=principal.user.id,
        title=payload.title.strip(),
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return {
        "id": conv.id,
        "workspace_id": conv.workspace_id,
        "title": conv.title,
        "created_at": conv.created_at.isoformat(),
    }


@router.get("/conversations")
async def list_conversations(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(Conversation)
        .where(Conversation.workspace_id == workspace_id)
        .order_by(Conversation.updated_at.desc())
        .limit(50)
    )
    return [
        {
            "id": c.id,
            "workspace_id": c.workspace_id,
            "title": c.title,
            "created_at": c.created_at.isoformat(),
            "updated_at": c.updated_at.isoformat(),
        }
        for c in res.scalars().all()
    ]


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    conv_res = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = conv_res.scalar_one_or_none()
    if conv is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found."}
        )
    await _require_membership(db, conv.workspace_id, principal.user.id)
    await db.delete(conv)
    await db.commit()
    return {"status": "deleted"}


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(
    conversation_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    conv_res = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = conv_res.scalar_one_or_none()
    if conv is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found."}
        )
    await _require_membership(db, conv.workspace_id, principal.user.id)
    res = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .limit(200)
    )
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "task_class": m.task_class,
            "model_key": m.model_key,
            "routing": m.routing_json,
            "input_tokens": m.input_tokens,
            "output_tokens": m.output_tokens,
            "latency_ms": m.latency_ms,
            "estimated_cost": m.estimated_cost,
            "created_at": m.created_at.isoformat(),
        }
        for m in res.scalars().all()
    ]


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
    task_manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    classification = classify_instruction(payload.objective)
    task = await task_manager.create_task_from_classification(
        db,
        workspace_id=ws.id,
        user_id=principal.user.id,
        objective=payload.objective,
        classification=classification,
        conversation_id=payload.conversation_id,
        routing_mode=payload.routing_mode or ws.routing_mode,
        execution_mode=payload.execution_mode or ws.execution_mode,
        title=payload.title,
        idempotency_key=payload.idempotency_key,
    )
    await db.commit()
    res = await db.execute(select(Task).options(selectinload(Task.steps)).where(Task.id == task.id))
    return _serialize_task(res.scalar_one())


@router.get("/tasks")
async def list_tasks(
    workspace_id: str = Query(...),
    state: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    stmt = (
        select(Task)
        .options(selectinload(Task.steps))
        .where(Task.workspace_id == workspace_id)
        .order_by(Task.created_at.desc())
        .limit(100)
    )
    if state:
        stmt = stmt.where(Task.state == state)
    res = await db.execute(stmt)
    return [_serialize_task(t) for t in res.scalars().all()]


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(Task).options(selectinload(Task.steps)).where(Task.id == task_id))
    task = res.scalar_one_or_none()
    if task is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Task not found."}
        )
    await _require_membership(db, task.workspace_id, principal.user.id)
    ver_res = await db.execute(
        select(VerificationRecord)
        .where(VerificationRecord.task_id == task_id)
        .order_by(VerificationRecord.verified_at.desc())
    )
    data = _serialize_task(task)
    data["verifications"] = [
        {
            "id": v.id,
            "check_type": v.check_type,
            "target": v.target,
            "passed": v.passed,
            "evidence": v.evidence_json,
            "failure_reason": v.failure_reason,
            "verified_at": v.verified_at.isoformat(),
        }
        for v in ver_res.scalars().all()
    ]
    return data


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
    task_manager: TaskManager = Depends(_get_task_manager),
) -> dict[str, Any]:
    res = await db.execute(select(Task).options(selectinload(Task.steps)).where(Task.id == task_id))
    task = res.scalar_one_or_none()
    if task is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Task not found."}
        )
    await _require_membership(db, task.workspace_id, principal.user.id)
    task_manager.cancellations.cancel(task.id)
    if task.state not in {"COMPLETED", "PARTIAL", "CANCELLED", "FAILED"}:
        await task_manager.transition(db, task, "CANCELLED")
        await write_audit_log(
            db,
            workspace_id=task.workspace_id,
            actor_type="user",
            actor_id=principal.user.id,
            action="task.cancel",
            resource=f"task:{task.id}",
            decision="allow",
            result_status="cancelled",
        )
        await db.commit()
    return _serialize_task(task)


@router.get("/approvals")
async def list_approvals(
    workspace_id: str = Query(...),
    status_filter: str | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    stmt = (
        select(ApprovalRequest)
        .where(ApprovalRequest.workspace_id == workspace_id)
        .order_by(ApprovalRequest.created_at.desc())
        .limit(100)
    )
    if status_filter:
        stmt = stmt.where(ApprovalRequest.status == status_filter)
    res = await db.execute(stmt)
    return [
        {
            "id": a.id,
            "workspace_id": a.workspace_id,
            "task_id": a.task_id,
            "step_id": a.step_id,
            "requested_by": a.requested_by,
            "action": a.action,
            "resource": a.resource,
            "risk_level": a.risk_level,
            "redacted_params": a.redacted_params,
            "status": a.status,
            "decision_note": a.decision_note,
            "created_at": a.created_at.isoformat(),
            "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        }
        for a in res.scalars().all()
    ]


@router.post("/approvals/{approval_id}/decision")
async def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
    event_bus: EventBus = Depends(_get_event_bus),
) -> dict[str, Any]:
    res = await db.execute(select(ApprovalRequest).where(ApprovalRequest.id == approval_id))
    req = res.scalar_one_or_none()
    if req is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Approval request not found."}
        )
    _ws, role = await _require_membership(db, req.workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    if req.status != "pending":
        raise HTTPException(
            status_code=409,
            detail={"code": "ALREADY_DECIDED", "message": f"Approval already {req.status}."},
        )
    req.status = "approved" if payload.decision == "approve_once" else "denied"
    req.decided_by = principal.user.id
    req.decision_note = payload.note.strip()
    req.decided_at = datetime.now(UTC)

    await write_audit_log(
        db,
        workspace_id=req.workspace_id,
        actor_type="user",
        actor_id=principal.user.id,
        action=f"approval.{req.status}",
        resource=f"approval:{req.id}",
        decision=req.status,
        risk_level=req.risk_level,
        params={"action": req.action, "resource": req.resource},
        result_status="resolved",
    )
    await event_bus.publish(
        db,
        workspace_id=req.workspace_id,
        task_id=req.task_id,
        event_type="approval.resolved",
        payload={"approval_id": req.id, "status": req.status, "action": req.action},
    )
    await db.commit()
    return {"id": req.id, "status": req.status, "decided_at": req.decided_at.isoformat()}
