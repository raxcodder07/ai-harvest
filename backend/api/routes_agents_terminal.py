"""Agents registry, DAG task execution, and sandboxed terminal API routes."""

from __future__ import annotations

from typing import Any

import psutil
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents.registry import AGENT_DEFINITIONS
from backend.api.deps import (
    AuthenticatedPrincipal,
    get_app_settings,
    get_current_principal,
    get_db,
)
from backend.api.routes_providers import _load_provider_key, load_workspace_candidates
from backend.api.routes_workspaces import _require_membership
from backend.config import Settings
from backend.core.model_router.router import ModelRouter, RoutingRequirements
from backend.core.orchestration.agent_loop import run_agent_tool_loop
from backend.core.orchestration.orchestrator import Orchestrator
from backend.core.verification.verifier import persist_verification, verify_exit_zero
from backend.models import AgentConfig, Task, TaskStep
from backend.providers.base import NormalizedMessage, NormalizedRequest, ProviderError
from backend.providers.factory import build_provider_adapter
from backend.security.policy import PolicyEngine
from backend.terminal.engine import TerminalEngine, classify_command_risk
from backend.tools.agent_tools import TOOL_SPEC_PROMPT

router = APIRouter(tags=["agents-terminal"])


class AgentConfigUpdateRequest(BaseModel):
    preferred_model_key: str | None = Field(default=None, max_length=200)
    is_enabled: bool | None = None


class TerminalExecRequest(BaseModel):
    workspace_id: str
    command: str = Field(min_length=1, max_length=4000)
    subdir: str = Field(default="", max_length=200)
    timeout_s: int = Field(default=60, ge=1, le=600)
    approval_id: str | None = None


@router.get("/agents")
async def list_agents(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(select(AgentConfig).where(AgentConfig.workspace_id == workspace_id))
    overrides = {row.role: row for row in res.scalars().all()}
    out: list[dict[str, Any]] = []
    for role, defn in AGENT_DEFINITIONS.items():
        ov = overrides.get(role)
        out.append(
            {
                "role": defn.role,
                "display_name": defn.display_name,
                "responsibility": defn.responsibility,
                "capabilities": defn.capabilities,
                "allowed_tools": defn.allowed_tools,
                "default_max_risk": defn.default_max_risk,
                "completion_criteria": defn.completion_criteria,
                "is_enabled": ov.is_enabled if ov else True,
                "preferred_model_key": ov.preferred_model_key if ov else None,
            }
        )
    return out


@router.patch("/agents/{role}")
async def update_agent_config(
    role: str,
    payload: AgentConfigUpdateRequest,
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if role not in AGENT_DEFINITIONS:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Unknown agent role."}
        )
    _ws, member_role = await _require_membership(db, workspace_id, principal.user.id)
    if member_role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    res = await db.execute(
        select(AgentConfig).where(
            AgentConfig.workspace_id == workspace_id, AgentConfig.role == role
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        row = AgentConfig(workspace_id=workspace_id, role=role)
        db.add(row)
    if payload.preferred_model_key is not None:
        row.preferred_model_key = payload.preferred_model_key.strip() or None
    if payload.is_enabled is not None:
        row.is_enabled = payload.is_enabled
    await db.commit()
    return {
        "role": row.role,
        "is_enabled": row.is_enabled,
        "preferred_model_key": row.preferred_model_key,
    }


@router.post("/tasks/{task_id}/execute")
async def execute_task(
    task_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Execute a persisted task DAG using configured agents & routed models."""
    res = await db.execute(select(Task).where(Task.id == task_id))
    task = res.scalar_one_or_none()
    if task is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Task not found."}
        )
    ws, _role = await _require_membership(db, task.workspace_id, principal.user.id)

    orchestrator: Orchestrator = request.app.state.orchestrator
    model_router: ModelRouter = request.app.state.model_router
    candidates, providers_by_id = await load_workspace_candidates(db, ws.id)

    async def _step_executor(
        cur_task: Task, step: TaskStep, dep_outputs: dict[int, dict[str, Any]]
    ) -> dict[str, Any]:
        defn = AGENT_DEFINITIONS.get(step.agent_role)
        if not candidates:
            return {
                "agent_role": step.agent_role,
                "status": "no_provider_configured",
                "summary": (
                    f"Planned step '{step.title}' recorded; "
                    "no live AI provider is configured in this workspace yet."
                ),
                "upstream_steps": sorted(dep_outputs.keys()),
            }
        req = RoutingRequirements(
            task_class=cur_task.task_class,
            routing_mode=cur_task.routing_mode,
            privacy_policy=ws.privacy_policy,
            requires_coding=defn.requires_coding if defn else False,
            requires_reasoning=defn.requires_reasoning if defn else False,
            min_context_tokens=4096,
            available_ram_mib=psutil.virtual_memory().available / (1024 * 1024),
        )
        decision = model_router.select(candidates, req)
        prov = providers_by_id.get(decision.selected.provider_id)
        if prov is None:
            raise ProviderError("PROVIDER_UNAVAILABLE", "Selected provider missing.")
        async with request.app.state.db_manager.sessionmaker() as sub_db:
            key = await _load_provider_key(sub_db, prov, settings)
        adapter = build_provider_adapter(
            provider_type=prov.provider_type,
            base_url=prov.base_url,
            api_key=key,
            settings=settings,
        )
        prompt = (
            f"Objective: {cur_task.objective}\n"
            f"Your role: {defn.display_name if defn else step.agent_role}\n"
            f"Step: {step.title}\n"
            f"Upstream step outputs: {dep_outputs}\n"
            "Produce a concise, factual structured handoff note. Never claim unexecuted actions."
        )
        if step.agent_role in {"terminal", "browser", "research", "testing", "developer"}:
            async with request.app.state.db_manager.sessionmaker() as tool_db:
                resp, used, used_fb, tool_trace, pending_approvals = await run_agent_tool_loop(
                    db=tool_db,
                    workspace=ws,
                    actor_id=step.agent_role,
                    model_router=model_router,
                    decision=decision,
                    adapters={prov.id: adapter},
                    messages=[
                        NormalizedMessage(role="system", content=TOOL_SPEC_PROMPT),
                        NormalizedMessage(role="user", content=prompt),
                    ],
                    policy=request.app.state.policy_engine,
                    event_bus=request.app.state.event_bus,
                    terminal_engine=request.app.state.terminal_engine,
                    browser_engine=request.app.state.browser_engine,
                    temperature=0.1,
                    max_tokens=512,
                    max_steps=3,
                    task_id=cur_task.id,
                    step_id=step.id,
                )
                await tool_db.commit()
            return {
                "agent_role": step.agent_role,
                "model_key": used.model_key,
                "used_fallback": used_fb,
                "latency_ms": resp.latency_ms,
                "tool_trace": tool_trace,
                "pending_approvals": pending_approvals,
                "output": resp.content,
            }

        resp, used, used_fb, _ = await model_router.execute_with_fallback(
            decision,
            NormalizedRequest(
                model_key=decision.selected.model_key,
                messages=[NormalizedMessage(role="user", content=prompt)],
                temperature=0.2,
                max_tokens=512,
            ),
            {prov.id: adapter},
        )
        return {
            "agent_role": step.agent_role,
            "model_key": used.model_key,
            "used_fallback": used_fb,
            "latency_ms": resp.latency_ms,
            "output": resp.content,
        }

    done_task = await orchestrator.execute_task_dag(db, task.id, _step_executor)
    return {
        "task_id": done_task.id,
        "state": done_task.state,
        "result": done_task.result_json,
        "error": done_task.error_json,
    }


@router.post("/terminal/exec")
async def exec_terminal(
    payload: TerminalExecRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Execute a policy-checked command inside the isolated workspace directory."""
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    risk = classify_command_risk(payload.command)
    policy: PolicyEngine = request.app.state.policy_engine

    # Check if caller supplied an already-approved one-time approval_id
    approved_override = False
    if payload.approval_id:
        from backend.models import ApprovalRequest

        ap_res = await db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.id == payload.approval_id,
                ApprovalRequest.workspace_id == ws.id,
                ApprovalRequest.status == "approved",
            )
        )
        ap_row = ap_res.scalar_one_or_none()
        if ap_row is not None and ap_row.resource == payload.command:
            approved_override = True
            ap_row.status = "consumed"
            await db.commit()

    if not approved_override:
        dec = await policy.check_and_record(
            db,
            workspace_id=ws.id,
            actor_type="user",
            actor_id=principal.user.id,
            execution_mode=ws.execution_mode,
            privacy_policy=ws.privacy_policy,
            action="fs.destructive_delete" if risk.level == "critical" else "terminal.exec",
            resource=payload.command,
            risk_level=risk.level,
            side_effect_class=risk.side_effect_class,
            params={"command": payload.command, "subdir": payload.subdir},
        )
        await db.commit()
        if dec.outcome == "deny":
            raise HTTPException(
                status_code=403,
                detail={"code": "PERMISSION_DENIED", "message": dec.reason},
            )
        if dec.outcome == "require_approval":
            return {
                "executed": False,
                "status": "approval_required",
                "approval_id": dec.approval_id,
                "risk_level": dec.risk_level,
                "reason": dec.reason,
            }

    term: TerminalEngine = request.app.state.terminal_engine
    try:
        res = await term.execute(
            workspace_id=ws.id,
            command=payload.command,
            subdir=payload.subdir,
            timeout_s=payload.timeout_s,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail={"code": "PATH_VIOLATION", "message": str(exc)}
        ) from exc

    check = verify_exit_zero(payload.command, res.exit_code, res.stdout)
    await persist_verification(db, workspace_id=ws.id, result=check)
    await db.commit()

    return {
        "executed": True,
        "status": "ok" if res.exit_code == 0 else "failed",
        "risk_level": risk.level,
        "cwd": res.cwd,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "exit_code": res.exit_code,
        "duration_ms": res.duration_ms,
        "timed_out": res.timed_out,
        "verified_exit_zero": check.passed,
    }


@router.get("/terminal/processes")
async def list_terminal_processes(
    request: Request,
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    term: TerminalEngine = request.app.state.terminal_engine
    return term.list_processes(workspace_id)


@router.post("/terminal/processes/{pid}/stop")
async def stop_terminal_process(
    pid: int,
    request: Request,
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _require_membership(db, workspace_id, principal.user.id)
    term: TerminalEngine = request.app.state.terminal_engine
    stopped = await term.stop_process(workspace_id, pid)
    return {"pid": pid, "stopped": stopped}
