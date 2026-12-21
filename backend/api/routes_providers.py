"""Providers, encrypted credentials, models, routing preview, and chat execution routes."""

from __future__ import annotations

from datetime import UTC, datetime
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
from backend.api.routes_workspaces import _require_membership
from backend.config import Settings
from backend.core.events import EventBus
from backend.core.intelligence.classifier import classify_instruction
from backend.core.model_router.router import (
    ModelCandidate,
    ModelRouter,
    RoutingRequirements,
)
from backend.core.orchestration.agent_loop import run_agent_tool_loop
from backend.models import (
    Conversation,
    Message,
    ModelRecord,
    Provider,
    SecretCredential,
    UsageRecord,
)
from backend.providers.base import NormalizedMessage, NormalizedRequest, ProviderError
from backend.providers.factory import (
    DEFAULT_BASE_URLS,
    PROVIDER_LOCALITY,
    build_provider_adapter,
)
from backend.security.audit import write_audit_log
from backend.security.vault import SecretVault
from backend.tools.agent_tools import TOOL_SPEC_PROMPT

router = APIRouter(tags=["providers"])


class ProviderCreateRequest(BaseModel):
    workspace_id: str
    name: str = Field(min_length=2, max_length=120)
    provider_type: str = Field(
        pattern="^(openai|nvidia_nim|gemini|anthropic|deepseek|mistral|ollama|llama_cpp|vllm|custom_http)$"
    )
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=1024)
    is_enabled: bool = True


class ProviderUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    base_url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=1024)
    is_enabled: bool | None = None


class RoutePreviewRequest(BaseModel):
    workspace_id: str
    instruction: str = Field(min_length=1, max_length=10000)
    routing_mode: str | None = None
    preferred_model_key: str | None = None


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=32000)
    routing_mode: str | None = None
    preferred_model_key: str | None = None
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, ge=32, le=8192)
    enable_tools: bool = True


def _get_router(request: Request) -> ModelRouter:
    return request.app.state.model_router


def _get_event_bus(request: Request) -> EventBus:
    return request.app.state.event_bus


async def _load_provider_key(
    db: AsyncSession, provider: Provider, settings: Settings
) -> str | None:
    if not provider.credential_id:
        return None
    res = await db.execute(
        select(SecretCredential).where(
            SecretCredential.id == provider.credential_id,
            SecretCredential.workspace_id == provider.workspace_id,
        )
    )
    cred = res.scalar_one_or_none()
    if cred is None:
        return None
    vault = SecretVault(settings.ai_harvest_master_key)
    return vault.decrypt(cred.ciphertext)


async def load_workspace_candidates(
    db: AsyncSession, workspace_id: str
) -> tuple[list[ModelCandidate], dict[str, Provider]]:
    res = await db.execute(
        select(ModelRecord, Provider)
        .join(Provider, Provider.id == ModelRecord.provider_id)
        .where(
            Provider.workspace_id == workspace_id,
            Provider.is_enabled.is_(True),
        )
    )
    candidates: list[ModelCandidate] = []
    providers_by_id: dict[str, Provider] = {}
    for model, provider in res.all():
        meta = model.metadata_json or {}
        if meta.get("non_chat") is True:
            continue
        providers_by_id[provider.id] = provider
        candidates.append(
            ModelCandidate(
                provider_id=provider.id,
                provider_name=provider.name,
                provider_type=provider.provider_type,
                locality=provider.locality,
                model_id=model.id,
                model_key=model.model_key,
                display_name=model.display_name,
                privacy_tier=model.privacy_tier,
                context_window=model.context_window,
                modalities_in=list(model.modalities_in or ["text"]),
                supports_tools=model.supports_tools,
                supports_streaming=model.supports_streaming,
                is_reasoning=model.is_reasoning,
                is_coding=model.is_coding,
                cost_input_per_1m=model.cost_input_per_1m,
                cost_output_per_1m=model.cost_output_per_1m,
                estimated_ram_mib=model.estimated_ram_mib,
                health_status=provider.health_status,
                is_available=model.is_available,
            )
        )
    return candidates, providers_by_id


async def _serialize_provider(db: AsyncSession, p: Provider) -> dict[str, Any]:
    masked_hint: str | None = None
    if p.credential_id:
        cred_res = await db.execute(
            select(SecretCredential.masked_hint).where(SecretCredential.id == p.credential_id)
        )
        masked_hint = cred_res.scalar_one_or_none()
    return {
        "id": p.id,
        "workspace_id": p.workspace_id,
        "name": p.name,
        "provider_type": p.provider_type,
        "locality": p.locality,
        "base_url": p.base_url,
        "has_credential": p.credential_id is not None,
        "credential_hint": masked_hint,
        "is_enabled": p.is_enabled,
        "health_status": p.health_status,
        "last_error": p.last_error,
        "last_checked_at": p.last_checked_at.isoformat() if p.last_checked_at else None,
        "created_at": p.created_at.isoformat(),
    }


@router.post("/providers", status_code=status.HTTP_201_CREATED)
async def create_provider(
    payload: ProviderCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws, role = await _require_membership(db, payload.workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )

    existing = await db.execute(
        select(Provider.id).where(Provider.workspace_id == ws.id, Provider.name == payload.name)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail={"code": "CONFLICT", "message": "Provider name already exists in workspace."},
        )

    cred_id: str | None = None
    if payload.api_key and payload.api_key.strip():
        vault = SecretVault(settings.ai_harvest_master_key)
        ciphertext, hint = vault.encrypt(payload.api_key.strip())
        cred = SecretCredential(
            workspace_id=ws.id,
            name=f"provider:{payload.name.strip().lower().replace(' ', '-')}",
            kind="provider_api_key",
            ciphertext=ciphertext,
            masked_hint=hint,
        )
        db.add(cred)
        await db.flush()
        cred_id = cred.id

    base_url = (payload.base_url or DEFAULT_BASE_URLS.get(payload.provider_type, "")).rstrip("/")
    provider = Provider(
        workspace_id=ws.id,
        name=payload.name.strip(),
        provider_type=payload.provider_type,
        locality=PROVIDER_LOCALITY.get(payload.provider_type, "custom_remote"),
        base_url=base_url,
        credential_id=cred_id,
        is_enabled=payload.is_enabled,
        health_status="unknown",
    )
    db.add(provider)
    await db.flush()
    await write_audit_log(
        db,
        workspace_id=ws.id,
        actor_type="user",
        actor_id=principal.user.id,
        action="provider.create",
        resource=f"provider:{provider.id}",
        decision="allow",
        params={"name": provider.name, "provider_type": provider.provider_type},
        result_status="created",
    )
    await db.commit()
    await db.refresh(provider)
    return await _serialize_provider(db, provider)


@router.post("/providers/import-env")
async def import_env_providers(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Import any configured provider keys from server .env into the encrypted Vault."""
    ws, role = await _require_membership(db, workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    env_candidates = [
        ("NVIDIA NIM", "nvidia_nim", settings.nvidia_base_url, settings.nvidia_api_key),
        ("OpenAI", "openai", DEFAULT_BASE_URLS["openai"], settings.openai_api_key),
        ("Google Gemini", "gemini", DEFAULT_BASE_URLS["gemini"], settings.gemini_api_key),
        (
            "Anthropic Claude",
            "anthropic",
            DEFAULT_BASE_URLS["anthropic"],
            settings.anthropic_api_key,
        ),
        ("DeepSeek", "deepseek", DEFAULT_BASE_URLS["deepseek"], settings.deepseek_api_key),
        ("Mistral", "mistral", DEFAULT_BASE_URLS["mistral"], settings.mistral_api_key),
    ]
    vault = SecretVault(settings.ai_harvest_master_key)
    imported: list[str] = []
    skipped: list[str] = []

    for name, ptype, url, key in env_candidates:
        if not key or not key.strip():
            continue
        existing = await db.execute(
            select(Provider.id).where(Provider.workspace_id == ws.id, Provider.name == name)
        )
        if existing.scalar_one_or_none() is not None:
            skipped.append(name)
            continue
        ciphertext, hint = vault.encrypt(key.strip())
        cred = SecretCredential(
            workspace_id=ws.id,
            name=f"provider:{ptype}",
            kind="provider_api_key",
            ciphertext=ciphertext,
            masked_hint=hint,
        )
        db.add(cred)
        await db.flush()
        db.add(
            Provider(
                workspace_id=ws.id,
                name=name,
                provider_type=ptype,
                locality="cloud",
                base_url=url.rstrip("/"),
                credential_id=cred.id,
                is_enabled=True,
                health_status="unknown",
            )
        )
        imported.append(name)

    if imported:
        await write_audit_log(
            db,
            workspace_id=ws.id,
            actor_type="user",
            actor_id=principal.user.id,
            action="provider.import_env",
            resource=f"workspace:{ws.id}",
            decision="allow",
            params={"imported_providers": imported},
            result_status="imported",
        )
        await db.commit()
    return {"imported": imported, "skipped_existing": skipped}


@router.get("/providers")
async def list_providers(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(Provider)
        .where(Provider.workspace_id == workspace_id)
        .order_by(Provider.created_at.asc())
    )
    return [await _serialize_provider(db, p) for p in res.scalars().all()]


@router.patch("/providers/{provider_id}")
async def update_provider(
    provider_id: str,
    payload: ProviderUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(Provider).where(Provider.id == provider_id))
    provider = res.scalar_one_or_none()
    if provider is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Provider not found."}
        )
    _ws, role = await _require_membership(db, provider.workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    if payload.name is not None:
        provider.name = payload.name.strip()
    if payload.base_url is not None:
        provider.base_url = payload.base_url.rstrip("/")
    if payload.is_enabled is not None:
        provider.is_enabled = payload.is_enabled
    if payload.api_key and payload.api_key.strip():
        vault = SecretVault(settings.ai_harvest_master_key)
        ciphertext, hint = vault.encrypt(payload.api_key.strip())
        if provider.credential_id:
            cred_res = await db.execute(
                select(SecretCredential).where(SecretCredential.id == provider.credential_id)
            )
            cred = cred_res.scalar_one_or_none()
            if cred is not None:
                cred.ciphertext = ciphertext
                cred.masked_hint = hint
        else:
            cred = SecretCredential(
                workspace_id=provider.workspace_id,
                name=f"provider:{provider.id[:8]}",
                kind="provider_api_key",
                ciphertext=ciphertext,
                masked_hint=hint,
            )
            db.add(cred)
            await db.flush()
            provider.credential_id = cred.id
    await db.commit()
    await db.refresh(provider)
    return await _serialize_provider(db, provider)


@router.delete("/providers/{provider_id}")
async def delete_provider(
    provider_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(select(Provider).where(Provider.id == provider_id))
    provider = res.scalar_one_or_none()
    if provider is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Provider not found."}
        )
    _ws, role = await _require_membership(db, provider.workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    await db.delete(provider)
    await db.commit()
    return {"status": "deleted"}


@router.post("/providers/{provider_id}/test")
async def test_provider(
    provider_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(Provider).where(Provider.id == provider_id))
    provider = res.scalar_one_or_none()
    if provider is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Provider not found."}
        )
    await _require_membership(db, provider.workspace_id, principal.user.id)
    api_key = await _load_provider_key(db, provider, settings)
    adapter = build_provider_adapter(
        provider_type=provider.provider_type,
        base_url=provider.base_url,
        api_key=api_key,
        settings=settings,
    )
    ok, message = await adapter.test_connection()
    provider.health_status = "healthy" if ok else "unhealthy"
    provider.last_error = None if ok else message
    provider.last_checked_at = datetime.now(UTC)
    await db.commit()
    return {"ok": ok, "health_status": provider.health_status, "message": message}


@router.post("/providers/{provider_id}/discover")
async def discover_provider_models(
    provider_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(Provider).where(Provider.id == provider_id))
    provider = res.scalar_one_or_none()
    if provider is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Provider not found."}
        )
    await _require_membership(db, provider.workspace_id, principal.user.id)
    api_key = await _load_provider_key(db, provider, settings)
    adapter = build_provider_adapter(
        provider_type=provider.provider_type,
        base_url=provider.base_url,
        api_key=api_key,
        settings=settings,
    )
    try:
        discovered = await adapter.discover_models()
    except ProviderError as exc:
        provider.health_status = "unhealthy"
        provider.last_error = exc.message
        provider.last_checked_at = datetime.now(UTC)
        await db.commit()
        raise HTTPException(
            status_code=502,
            detail={"code": exc.code, "message": exc.message, "retryable": exc.retryable},
        ) from exc

    added = 0
    updated = 0
    for d in discovered:
        ex = await db.execute(
            select(ModelRecord).where(
                ModelRecord.provider_id == provider.id, ModelRecord.model_key == d.model_key
            )
        )
        row = ex.scalar_one_or_none()
        if row is None:
            db.add(
                ModelRecord(
                    provider_id=provider.id,
                    model_key=d.model_key,
                    display_name=d.display_name,
                    privacy_tier="private_local"
                    if provider.locality == "local"
                    else "cloud_standard",
                    context_window=d.context_window,
                    max_output_tokens=d.max_output_tokens,
                    modalities_in=d.modalities_in,
                    modalities_out=d.modalities_out,
                    supports_tools=d.supports_tools,
                    supports_streaming=d.supports_streaming,
                    supports_structured=d.supports_structured,
                    is_reasoning=d.is_reasoning,
                    is_coding=d.is_coding,
                    estimated_ram_mib=d.estimated_ram_mib,
                    cost_input_per_1m=d.cost_input_per_1m,
                    cost_output_per_1m=d.cost_output_per_1m,
                    is_available=True,
                    metadata_json=d.metadata,
                )
            )
            added += 1
        else:
            row.is_available = True
            updated += 1

    provider.health_status = "healthy"
    provider.last_error = None
    provider.last_checked_at = datetime.now(UTC)
    await db.commit()
    return {"discovered_count": len(discovered), "added": added, "updated": updated}


@router.get("/models")
async def list_models(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(ModelRecord, Provider)
        .join(Provider, Provider.id == ModelRecord.provider_id)
        .where(Provider.workspace_id == workspace_id)
        .order_by(Provider.name.asc(), ModelRecord.model_key.asc())
    )
    return [
        {
            "id": m.id,
            "provider_id": p.id,
            "provider_name": p.name,
            "provider_type": p.provider_type,
            "locality": p.locality,
            "health_status": p.health_status,
            "model_key": m.model_key,
            "display_name": m.display_name,
            "context_window": m.context_window,
            "modalities_in": m.modalities_in,
            "supports_tools": m.supports_tools,
            "is_reasoning": m.is_reasoning,
            "is_coding": m.is_coding,
            "estimated_ram_mib": m.estimated_ram_mib,
            "is_available": m.is_available,
        }
        for m, p in res.all()
    ]


@router.post("/models/route/preview")
async def preview_route(
    payload: RoutePreviewRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
    model_router: ModelRouter = Depends(_get_router),
) -> dict[str, Any]:
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    cls = classify_instruction(payload.instruction)
    candidates, _ = await load_workspace_candidates(db, ws.id)
    req = RoutingRequirements(
        task_class=cls.task_class,
        routing_mode=payload.routing_mode or ws.routing_mode,
        privacy_policy=ws.privacy_policy,
        required_modalities=["text", "image"] if cls.requires_vision else ["text"],
        requires_tools=False,
        requires_coding=cls.requires_coding,
        requires_reasoning=cls.requires_reasoning,
        min_context_tokens=min(cls.estimated_min_context, 8192),
        preferred_model_key=payload.preferred_model_key,
        available_ram_mib=psutil.virtual_memory().available / (1024 * 1024),
    )
    try:
        dec = model_router.select(candidates, req)
    except ProviderError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": exc.message, "retryable": False},
        ) from exc
    return {
        "classification": cls.task_class,
        "selected": {
            "provider_name": dec.selected.provider_name,
            "model_key": dec.selected.model_key,
            "locality": dec.selected.locality,
        },
        "reason": dec.reason,
        "fallback_count": len(dec.fallback_candidates),
        "rejected_sample": dec.rejected_candidates[:10],
    }


@router.post("/models/{model_id}/unload")
async def unload_local_model(
    model_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(ModelRecord, Provider)
        .join(Provider, Provider.id == ModelRecord.provider_id)
        .where(ModelRecord.id == model_id)
    )
    row = res.first()
    if row is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Model not found."}
        )
    model, provider = row
    await _require_membership(db, provider.workspace_id, principal.user.id)
    api_key = await _load_provider_key(db, provider, settings)
    adapter = build_provider_adapter(
        provider_type=provider.provider_type,
        base_url=provider.base_url,
        api_key=api_key,
        settings=settings,
    )
    unloaded = await adapter.unload_model(model.model_key)
    return {"model_key": model.model_key, "unloaded": unloaded}


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    payload: SendMessageRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
    model_router: ModelRouter = Depends(_get_router),
    event_bus: EventBus = Depends(_get_event_bus),
) -> dict[str, Any]:
    """Execute a real routed AI turn with optional policy-gated terminal & browser tools."""
    conv_res = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    conv = conv_res.scalar_one_or_none()
    if conv is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found."}
        )
    ws, _role = await _require_membership(db, conv.workspace_id, principal.user.id)

    cls = classify_instruction(payload.content)
    user_msg = Message(
        conversation_id=conv.id,
        workspace_id=ws.id,
        role="user",
        content=payload.content,
        task_class=cls.task_class,
    )
    db.add(user_msg)
    await db.flush()

    hist_res = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.desc())
        .limit(12)
    )
    history = list(reversed(hist_res.scalars().all()))
    system_prompt = (
        "You are AI HARVEST, a unified multi-model autonomous operating environment. "
        "Be accurate, concise, and never fabricate tool executions."
    )
    if payload.enable_tools:
        system_prompt = f"{system_prompt}\n\n{TOOL_SPEC_PROMPT}"
    norm_msgs = [
        NormalizedMessage(role="system", content=system_prompt),
        *[
            NormalizedMessage(
                role="assistant" if m.role == "assistant" else "user", content=m.content
            )
            for m in history
        ],
    ]

    candidates, providers_by_id = await load_workspace_candidates(db, ws.id)
    req = RoutingRequirements(
        task_class=cls.task_class,
        routing_mode=payload.routing_mode or ws.routing_mode,
        privacy_policy=ws.privacy_policy,
        required_modalities=["text", "image"] if cls.requires_vision else ["text"],
        requires_coding=cls.requires_coding,
        requires_reasoning=cls.requires_reasoning,
        min_context_tokens=4096,
        preferred_model_key=payload.preferred_model_key,
        available_ram_mib=psutil.virtual_memory().available / (1024 * 1024),
    )

    try:
        decision = model_router.select(candidates, req)
    except ProviderError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=503,
            detail={"code": exc.code, "message": exc.message, "retryable": False},
        ) from exc

    await event_bus.publish(
        db,
        workspace_id=ws.id,
        event_type="routing.decided",
        payload={
            "conversation_id": conv.id,
            "provider_name": decision.selected.provider_name,
            "model_key": decision.selected.model_key,
            "reason": decision.reason,
        },
    )

    adapters = {}
    for cand in [decision.selected, *decision.fallback_candidates[:3]]:
        if cand.provider_id in adapters:
            continue
        prov = providers_by_id.get(cand.provider_id)
        if prov is None:
            continue
        key = await _load_provider_key(db, prov, settings)
        adapters[cand.provider_id] = build_provider_adapter(
            provider_type=prov.provider_type,
            base_url=prov.base_url,
            api_key=key,
            settings=settings,
        )

    tool_trace: list[dict[str, Any]] = []
    pending_approvals: list[dict[str, Any]] = []
    try:
        if payload.enable_tools:
            resp, used, used_fallback, tool_trace, pending_approvals = await run_agent_tool_loop(
                db=db,
                workspace=ws,
                actor_id=principal.user.id,
                model_router=model_router,
                decision=decision,
                adapters=adapters,
                messages=norm_msgs,
                policy=request.app.state.policy_engine,
                event_bus=event_bus,
                terminal_engine=request.app.state.terminal_engine,
                browser_engine=request.app.state.browser_engine,
                temperature=payload.temperature,
                max_tokens=payload.max_tokens,
            )
            attempts = []
        else:
            resp, used, used_fallback, attempts = await model_router.execute_with_fallback(
                decision,
                NormalizedRequest(
                    model_key=decision.selected.model_key,
                    messages=norm_msgs,
                    temperature=payload.temperature,
                    max_tokens=payload.max_tokens,
                ),
                adapters,
            )
    except ProviderError as exc:
        db.add(
            UsageRecord(
                workspace_id=ws.id,
                provider_id=decision.selected.provider_id,
                model_key=decision.selected.model_key,
                succeeded=False,
                error_code=exc.code,
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=502,
            detail={"code": exc.code, "message": exc.message, "retryable": exc.retryable},
        ) from exc

    routing_meta = {
        "provider_name": used.provider_name,
        "provider_type": used.provider_type,
        "model_key": used.model_key,
        "locality": used.locality,
        "reason": decision.reason,
        "used_fallback": used_fallback,
        "attempts": attempts,
        "tool_trace": tool_trace,
        "pending_approvals": pending_approvals,
    }
    asst_msg = Message(
        conversation_id=conv.id,
        workspace_id=ws.id,
        role="assistant",
        content=resp.content,
        task_class=cls.task_class,
        provider_id=used.provider_id,
        model_key=used.model_key,
        routing_json=routing_meta,
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        latency_ms=resp.latency_ms,
        estimated_cost=0.0,
    )
    db.add(asst_msg)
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
    await event_bus.publish(
        db,
        workspace_id=ws.id,
        event_type="message.completed",
        payload={
            "conversation_id": conv.id,
            "model_key": used.model_key,
            "latency_ms": resp.latency_ms,
            "used_fallback": used_fallback,
        },
    )
    await db.commit()
    return {
        "user_message_id": user_msg.id,
        "assistant_message": {
            "id": asst_msg.id,
            "role": "assistant",
            "content": resp.content,
            "task_class": cls.task_class,
            "model_key": used.model_key,
            "routing": routing_meta,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "latency_ms": resp.latency_ms,
        },
    }
