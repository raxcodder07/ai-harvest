"""Part 32 API: shared tools, CLI backends, multi-model collab, visual browser, file diff."""

from __future__ import annotations

import asyncio
import difflib
import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import (
    AuthenticatedPrincipal,
    get_app_settings,
    get_current_principal,
    get_db,
)
from backend.api.routes_providers import _load_provider_key
from backend.api.routes_workspaces import _require_membership
from backend.browser.engine import BrowserEngine
from backend.config import Settings
from backend.models import ModelRecord, ProjectRecord, Provider, UsageRecord
from backend.providers.base import NormalizedMessage, NormalizedRequest, ProviderError
from backend.providers.factory import build_provider_adapter
from backend.tools.registry import export_tool_catalog

router = APIRouter(tags=["part32"])


class CollabCompareRequest(BaseModel):
    workspace_id: str
    prompt: str = Field(min_length=2, max_length=8000)
    model_keys: list[str] = Field(min_length=1, max_length=4)
    mode: str = Field(default="parallel", pattern="^(parallel|sequential_review)$")
    synthesize: bool = True
    max_tokens: int = Field(default=1536, ge=64, le=4096)


class VisualBrowserOpenRequest(BaseModel):
    workspace_id: str
    url: str = Field(min_length=3, max_length=1024)


class VisualBrowserActionRequest(BaseModel):
    workspace_id: str
    action: str = Field(pattern="^(goto|click|fill|press_enter|scroll|back|reload|screenshot)$")
    url: str = ""
    selector: str = ""
    value: str = ""


@router.get("/tools")
async def list_shared_tools(
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict[str, Any]]:
    """Return the canonical shared tool registry available to compatible agents."""
    return export_tool_catalog()


@router.get("/cli-agents")
async def detect_external_cli_agents(
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict[str, Any]]:
    """Safely detect optional native external CLI agent backends (read-only, zero auto-start)."""
    candidates = [
        ("claude", "Claude Code CLI", "Anthropic coding agent CLI"),
        ("opencode", "OpenCode CLI", "Open-source terminal coding agent"),
        ("codex", "OpenAI Codex CLI", "OpenAI coding agent CLI"),
        ("gemini", "Gemini CLI", "Google Gemini terminal agent"),
        ("aider", "Aider", "Git-aware AI pair programmer"),
    ]
    out: list[dict[str, Any]] = []
    for bin_name, display_name, desc in candidates:
        path = shutil.which(bin_name)
        out.append(
            {
                "id": bin_name,
                "display_name": display_name,
                "description": desc,
                "installed": path is not None,
                "executable_path": path,
                "status": "available" if path else "not_installed",
            }
        )
    return out


@router.post("/collab/compare")
async def collab_compare_models(
    payload: CollabCompareRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Run multiple models in parallel or sequential review mode and compare real outputs."""
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    if ws.privacy_policy in {"local_only", "strict_no_external"}:
        allowed_localities = {"local"}
    else:
        allowed_localities = {"local", "cloud", "custom_remote"}

    res = await db.execute(
        select(ModelRecord, Provider)
        .join(Provider, Provider.id == ModelRecord.provider_id)
        .where(
            Provider.workspace_id == ws.id,
            Provider.is_enabled.is_(True),
            ModelRecord.model_key.in_(payload.model_keys),
        )
    )
    rows = [(m, p) for m, p in res.all() if p.locality in allowed_localities]
    if not rows:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "CAPABILITY_MISMATCH",
                "message": "No requested models are available under current workspace policy.",
            },
        )

    # Pre-decrypt keys once
    prepared = []
    for m, p in rows:
        key = await _load_provider_key(db, p, settings)
        adapter = build_provider_adapter(
            provider_type=p.provider_type,
            base_url=p.base_url,
            api_key=key,
            settings=settings,
        )
        prepared.append((m, p, adapter))

    async def _run_single(
        m: ModelRecord, p: Provider, adapter: Any, prompt_txt: str
    ) -> dict[str, Any]:
        try:
            r = await adapter.generate(
                NormalizedRequest(
                    model_key=m.model_key,
                    messages=[NormalizedMessage(role="user", content=prompt_txt)],
                    temperature=0.2,
                    max_tokens=payload.max_tokens,
                )
            )
            return {
                "provider_id": p.id,
                "provider_name": p.name,
                "model_key": m.model_key,
                "ok": True,
                "content": r.content,
                "latency_ms": r.latency_ms,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
            }
        except ProviderError as exc:
            return {
                "provider_id": p.id,
                "provider_name": p.name,
                "model_key": m.model_key,
                "ok": False,
                "error": exc.message,
                "latency_ms": 0,
                "input_tokens": 0,
                "output_tokens": 0,
            }

    results: list[dict[str, Any]] = []
    if payload.mode == "parallel":
        results = list(
            await asyncio.gather(*(_run_single(m, p, ad, payload.prompt) for m, p, ad in prepared))
        )
    else:
        primary_m, primary_p, primary_ad = prepared[0]
        first = await _run_single(primary_m, primary_p, primary_ad, payload.prompt)
        first["role"] = "primary"
        results.append(first)
        if first["ok"] and len(prepared) > 1:
            for rev_m, rev_p, rev_ad in prepared[1:]:
                review_prompt = (
                    f"Original prompt:\n{payload.prompt}\n\n"
                    f"Model A ({first['model_key']}) response:\n{first['content']}\n\n"
                    "Independently review accuracy, flaws, missing steps, "
                    "and give an improved verdict."
                )
                rev = await _run_single(rev_m, rev_p, rev_ad, review_prompt)
                rev["role"] = "reviewer"
                results.append(rev)

    synthesis: dict[str, Any] | None = None
    successful = [item for item in results if item["ok"] and item.get("content")]
    if payload.synthesize and len(successful) >= 2:
        syn_m, syn_p, syn_ad = prepared[0]
        joined = "\n\n".join(
            f"--- Agent {i + 1} ({item['model_key']}) ---\n{item['content']}"
            for i, item in enumerate(successful)
        )
        syn_prompt = (
            f"Original user request:\n{payload.prompt}\n\n"
            f"Responses from {len(successful)} independent AI models:\n{joined}\n\n"
            "Synthesize ONE accurate, concise, final answer combining the strongest points. "
            "Explicitly flag any factual conflict between models. Do not fabricate anything."
        )
        syn_res = await _run_single(syn_m, syn_p, syn_ad, syn_prompt)
        syn_res["role"] = "synthesizer"
        synthesis = syn_res
        results.append(syn_res)

    for item in results:
        db.add(
            UsageRecord(
                workspace_id=ws.id,
                provider_id=item["provider_id"],
                model_key=item["model_key"],
                input_tokens=item["input_tokens"],
                output_tokens=item["output_tokens"],
                latency_ms=item["latency_ms"],
                succeeded=item["ok"],
                error_code=None if item["ok"] else "COLLAB_ERROR",
            )
        )
    await db.commit()
    return {
        "mode": payload.mode,
        "responses": [r for r in results if r.get("role") != "synthesizer"],
        "synthesis": synthesis,
    }


@router.post("/browser/session/open")
async def browser_session_open(
    payload: VisualBrowserOpenRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    eng: BrowserEngine = request.app.state.browser_engine
    try:
        return await eng.open_visual_session(workspace_id=ws.id, url=payload.url)
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail={"code": "SSRF_BLOCKED", "message": str(exc)}
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503, detail={"code": "RESOURCE_EXHAUSTED", "message": str(exc)}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail={"code": "BROWSER_ERROR", "message": str(exc)}
        ) from exc


@router.post("/browser/session/action")
async def browser_session_action(
    payload: VisualBrowserActionRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    eng: BrowserEngine = request.app.state.browser_engine
    try:
        return await eng.perform_visual_action(
            workspace_id=ws.id,
            action=payload.action,
            url=payload.url,
            selector=payload.selector,
            value=payload.value,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail={"code": "INVALID_ACTION", "message": str(exc)}
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=409, detail={"code": "SESSION_ERROR", "message": str(exc)}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail={"code": "BROWSER_ERROR", "message": str(exc)}
        ) from exc


@router.post("/browser/session/close")
async def browser_session_close(
    request: Request,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, str]:
    eng: BrowserEngine = request.app.state.browser_engine
    await eng.close_visual_session()
    return {"status": "closed"}


@router.get("/projects/{project_id}/diff")
async def project_file_diff(
    project_id: str,
    rel_path: str = Query(..., min_length=1, max_length=300),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(ProjectRecord).where(ProjectRecord.id == project_id))
    proj = res.scalar_one_or_none()
    if proj is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Project not found."}
        )
    await _require_membership(db, proj.workspace_id, principal.user.id)
    root = Path(proj.root_path).resolve()
    target = (root / rel_path).resolve()
    if target != root and root not in target.parents:
        raise HTTPException(
            status_code=400, detail={"code": "PATH_VIOLATION", "message": "Path escapes root."}
        )
    if not target.exists():
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "File not found."}
        )

    backup_dir = Path(settings.ai_harvest_workspace_root).resolve() / proj.workspace_id / ".backups"
    backups = (
        sorted(backup_dir.glob(f"{target.name}.*.bak"), reverse=True) if backup_dir.exists() else []
    )
    if not backups:
        return {"has_backup": False, "backup_name": None, "diff": ""}

    old_lines = backups[0].read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    new_lines = target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    diff_text = "".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"backup/{backups[0].name}",
            tofile=f"current/{rel_path}",
        )
    )
    return {"has_backup": True, "backup_name": backups[0].name, "diff": diff_text}
