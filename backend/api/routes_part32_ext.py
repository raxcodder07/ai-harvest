"""Routes for external CLI agent runner, Wayland desktop screenshot, and multi-agent sessions."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import os
import shutil
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
from backend.models import Conversation, Message, UsageRecord
from backend.providers.base import NormalizedMessage, ProviderError
from backend.providers.factory import build_provider_adapter
from backend.security.audit import write_audit_log
from backend.security.policy import PolicyEngine
from backend.terminal.engine import resolve_workspace_cwd
from backend.tools.agent_tools import TOOL_SPEC_PROMPT

router = APIRouter(tags=["part32-extended"])

_SCRUB_PREFIXES = (
    "AI_HARVEST_MASTER_KEY",
    "AI_HARVEST_JWT_SECRET",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "MISTRAL_API_KEY",
    "NVIDIA_API_KEY",
    "CUSTOM_MODEL_API_KEY",
)


class CliAgentRunRequest(BaseModel):
    workspace_id: str
    agent_id: str = Field(pattern="^(claude|opencode|codex|gemini|aider)$")
    prompt: str = Field(min_length=1, max_length=8000)
    timeout_s: int = Field(default=60, ge=5, le=180)
    approval_id: str | None = None


class AgentSessionCreateRequest(BaseModel):
    workspace_id: str
    name: str = Field(min_length=2, max_length=100)
    agent_role: str = Field(default="developer", max_length=48)
    model_key: str | None = Field(default=None, max_length=200)
    system_instructions: str = Field(default="", max_length=4000)


class AgentSessionRunRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=16000)
    enable_tools: bool = True
    max_tokens: int = Field(default=1024, ge=64, le=4096)


# --- 1. Native External CLI Agent Runner (policy-gated, workspace-jailed) ---


@router.post("/cli-agents/run")
async def run_external_cli_agent(
    payload: CliAgentRunRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Launch an installed external CLI agent (`claude`, `opencode`, etc.) safely."""
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    exe = shutil.which(payload.agent_id)
    if exe is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CLI_NOT_INSTALLED",
                "message": f"External CLI agent '{payload.agent_id}' is not installed on host.",
            },
        )

    policy: PolicyEngine = request.app.state.policy_engine
    dec = await policy.check_and_record(
        db,
        workspace_id=ws.id,
        actor_type="user",
        actor_id=principal.user.id,
        execution_mode=ws.execution_mode,
        privacy_policy=ws.privacy_policy,
        action="cli_agent.run",
        resource=f"{payload.agent_id}: {payload.prompt[:120]}",
        risk_level="high",
        side_effect_class="non_idempotent",
        params={"agent_id": payload.agent_id, "prompt_len": len(payload.prompt)},
    )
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
        if ap_row is not None:
            approved_override = True
            ap_row.status = "consumed"

    await db.commit()
    if not approved_override and dec.outcome == "deny":
        raise HTTPException(
            status_code=403, detail={"code": "PERMISSION_DENIED", "message": dec.reason}
        )
    if not approved_override and dec.outcome == "require_approval":
        return {
            "executed": False,
            "status": "approval_required",
            "approval_id": dec.approval_id,
            "reason": dec.reason,
        }

    # Build safe non-interactive command per CLI (no shell injection: argv list only!)
    if payload.agent_id == "claude":
        argv = [exe, "-p", payload.prompt]
    elif payload.agent_id == "opencode":
        argv = [exe, "run", payload.prompt]
    else:
        argv = [exe, payload.prompt]

    cwd = resolve_workspace_cwd(request.app.state.terminal_engine.workspace_root, ws.id)
    child_env = {k: v for k, v in os.environ.items() if not k.startswith(_SCRUB_PREFIXES)}
    start = time.monotonic()
    timed_out = False

    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        env=child_env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=payload.timeout_s)
        exit_code = int(proc.returncode or 0)
    except TimeoutError:
        timed_out = True
        exit_code = -9
        with contextlib.suppress(ProcessLookupError):
            import signal

            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        out_b, err_b = await proc.communicate()

    return {
        "executed": True,
        "agent_id": payload.agent_id,
        "exit_code": exit_code,
        "duration_ms": int((time.monotonic() - start) * 1000),
        "timed_out": timed_out,
        "stdout": out_b[:32768].decode("utf-8", errors="replace"),
        "stderr": err_b[:8192].decode("utf-8", errors="replace"),
    }


# --- 2. GNOME Wayland Desktop Screenshot (honest portal/shell attempt) ---


@router.post("/desktop/screenshot")
async def desktop_screenshot(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Attempt real GNOME desktop screenshot; report Wayland permission denials honestly."""
    ws, _role = await _require_membership(db, workspace_id, principal.user.id)
    if not os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("DISPLAY"):
        return {
            "ok": False,
            "error_code": "NO_DISPLAY",
            "message": "No active Wayland or X11 display session detected.",
        }

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        if shutil.which("gdbus"):
            proc = subprocess.run(
                [
                    "gdbus",
                    "call",
                    "--session",
                    "--dest",
                    "org.gnome.Shell.Screenshot",
                    "--object-path",
                    "/org/gnome/Shell/Screenshot",
                    "--method",
                    "org.gnome.Shell.Screenshot.Screenshot",
                    "false",
                    "false",
                    str(tmp_path),
                ],
                capture_output=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 100:
                b64 = base64.b64encode(tmp_path.read_bytes()).decode("ascii")
                await write_audit_log(
                    db,
                    workspace_id=ws.id,
                    actor_type="user",
                    actor_id=principal.user.id,
                    action="desktop.screenshot",
                    resource="gnome-shell",
                    decision="allow",
                    result_status="ok",
                )
                await db.commit()
                return {
                    "ok": True,
                    "method": "org.gnome.Shell.Screenshot",
                    "screenshot_data_url": f"data:image/png;base64,{b64}",
                }
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            await write_audit_log(
                db,
                workspace_id=ws.id,
                actor_type="user",
                actor_id=principal.user.id,
                action="desktop.screenshot",
                resource="gnome-shell",
                decision="deny",
                result_status="permission_denied",
            )
            await db.commit()
            return {
                "ok": False,
                "error_code": "DESKTOP_PERMISSION_DENIED",
                "message": (
                    "GNOME Wayland denied silent screenshot capture. "
                    "Use interactive xdg-desktop-portal ScreenCast consent."
                ),
                "details": stderr[:300],
            }
        return {
            "ok": False,
            "error_code": "TOOL_MISSING",
            "message": "gdbus is not available on this host.",
        }
    finally:
        with contextlib.suppress(OSError):
            tmp_path.unlink()


# --- 3. Multi-Agent Independent Persistent Sessions ---


def _encode_session_title(name: str, role: str, model_key: str | None) -> str:
    return f"__agent__|{role}|{model_key or 'auto'}|{name}"


def _parse_session_title(title: str) -> dict[str, str] | None:
    if not title.startswith("__agent__|"):
        return None
    parts = title.split("|", 3)
    if len(parts) < 4:
        return None
    return {"role": parts[1], "model_key": parts[2], "name": parts[3]}


@router.post("/agent-sessions", status_code=status.HTTP_201_CREATED)
async def create_agent_session(
    payload: AgentSessionCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _require_membership(db, payload.workspace_id, principal.user.id)
    conv = Conversation(
        workspace_id=payload.workspace_id,
        created_by=principal.user.id,
        title=_encode_session_title(payload.name.strip(), payload.agent_role, payload.model_key),
    )
    db.add(conv)
    await db.flush()
    if payload.system_instructions.strip():
        db.add(
            Message(
                conversation_id=conv.id,
                workspace_id=payload.workspace_id,
                role="system",
                content=payload.system_instructions.strip(),
            )
        )
    await db.commit()
    return {
        "id": conv.id,
        "workspace_id": conv.workspace_id,
        "name": payload.name.strip(),
        "agent_role": payload.agent_role,
        "model_key": payload.model_key or "auto",
        "system_instructions": payload.system_instructions.strip(),
        "created_at": conv.created_at.isoformat(),
    }


@router.get("/agent-sessions")
async def list_agent_sessions(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(Conversation)
        .where(
            Conversation.workspace_id == workspace_id,
            Conversation.title.startswith("__agent__|"),
        )
        .order_by(Conversation.updated_at.desc())
    )
    out: list[dict[str, Any]] = []
    for c in res.scalars().all():
        meta = _parse_session_title(c.title)
        if not meta:
            continue
        m_res = await db.execute(
            select(Message)
            .where(Message.conversation_id == c.id)
            .order_by(Message.created_at.asc())
        )
        msgs = m_res.scalars().all()
        out.append(
            {
                "id": c.id,
                "name": meta["name"],
                "agent_role": meta["role"],
                "model_key": meta["model_key"],
                "message_count": len([m for m in msgs if m.role != "system"]),
                "messages": [
                    {
                        "id": m.id,
                        "role": m.role,
                        "content": m.content,
                        "model_key": m.model_key,
                        "routing": m.routing_json,
                        "latency_ms": m.latency_ms,
                    }
                    for m in msgs
                    if m.role != "system"
                ],
                "updated_at": c.updated_at.isoformat(),
            }
        )
    return out


@router.post("/agent-sessions/{session_id}/run")
async def run_agent_session_turn(
    session_id: str,
    payload: AgentSessionRunRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(Conversation).where(Conversation.id == session_id))
    conv = res.scalar_one_or_none()
    if conv is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Agent session not found."}
        )
    meta = _parse_session_title(conv.title)
    if meta is None:
        raise HTTPException(
            status_code=400, detail={"code": "INVALID_SESSION", "message": "Not an agent session."}
        )
    ws, _role = await _require_membership(db, conv.workspace_id, principal.user.id)

    db.add(
        Message(
            conversation_id=conv.id,
            workspace_id=ws.id,
            role="user",
            content=payload.prompt,
        )
    )
    await db.flush()

    hist_res = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
        .limit(20)
    )
    history = hist_res.scalars().all()
    sys_parts = [f"You are AI HARVEST Agent '{meta['name']}' (role: {meta['role']})."]
    for m in history:
        if m.role == "system":
            sys_parts.append(m.content)
    if payload.enable_tools:
        sys_parts.append(TOOL_SPEC_PROMPT)

    norm_msgs = [
        NormalizedMessage(role="system", content="\n\n".join(sys_parts)),
        *[
            NormalizedMessage(
                role="assistant" if m.role == "assistant" else "user", content=m.content
            )
            for m in history
            if m.role != "system"
        ],
    ]

    model_router: ModelRouter = request.app.state.model_router
    candidates, providers_by_id = await load_workspace_candidates(db, ws.id)
    preferred = None if meta["model_key"] == "auto" else meta["model_key"]
    req = RoutingRequirements(
        routing_mode="manual" if preferred else ws.routing_mode,
        privacy_policy=ws.privacy_policy,
        preferred_model_key=preferred,
        available_ram_mib=psutil.virtual_memory().available / (1024 * 1024),
    )
    try:
        decision = model_router.select(candidates, req)
    except ProviderError as exc:
        await db.commit()
        raise HTTPException(
            status_code=503, detail={"code": exc.code, "message": exc.message}
        ) from exc

    prov = providers_by_id[decision.selected.provider_id]
    key = await _load_provider_key(db, prov, settings)
    adapter = build_provider_adapter(
        provider_type=prov.provider_type,
        base_url=prov.base_url,
        api_key=key,
        settings=settings,
    )
    resp, used, used_fb, tool_trace, pending = await run_agent_tool_loop(
        db=db,
        workspace=ws,
        actor_id=meta["role"],
        model_router=model_router,
        decision=decision,
        adapters={prov.id: adapter},
        messages=norm_msgs,
        policy=request.app.state.policy_engine,
        event_bus=request.app.state.event_bus,
        terminal_engine=request.app.state.terminal_engine,
        browser_engine=request.app.state.browser_engine,
        max_tokens=payload.max_tokens,
    )
    asst = Message(
        conversation_id=conv.id,
        workspace_id=ws.id,
        role="assistant",
        content=resp.content,
        provider_id=used.provider_id,
        model_key=used.model_key,
        routing_json={"tool_trace": tool_trace, "pending_approvals": pending, "fb": used_fb},
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        latency_ms=resp.latency_ms,
    )
    db.add(asst)
    db.add(
        UsageRecord(
            workspace_id=ws.id,
            provider_id=used.provider_id,
            model_key=used.model_key,
            input_tokens=resp.input_tokens,
            output_tokens=resp.output_tokens,
            latency_ms=resp.latency_ms,
            estimated_cost=0.0,
            succeeded=True,
        )
    )
    conv.updated_at = datetime.now(UTC)
    await db.commit()
    return {
        "session_id": conv.id,
        "model_key": used.model_key,
        "latency_ms": resp.latency_ms,
        "content": resp.content,
        "tool_trace": tool_trace,
        "pending_approvals": pending,
    }


@router.delete("/agent-sessions/{session_id}")
async def delete_agent_session(
    session_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(select(Conversation).where(Conversation.id == session_id))
    conv = res.scalar_one_or_none()
    if conv is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Agent session not found."}
        )
    await _require_membership(db, conv.workspace_id, principal.user.id)
    await db.delete(conv)
    await db.commit()
    return {"status": "deleted"}
