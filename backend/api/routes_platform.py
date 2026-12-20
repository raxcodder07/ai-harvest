"""Platform API routes: memory, knowledge, browser, desktop, projects, integrations, analytics."""

from __future__ import annotations

import base64
import hashlib
import io
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import (
    AuthenticatedPrincipal,
    get_app_settings,
    get_current_principal,
    get_db,
)
from backend.api.routes_workspaces import _require_membership
from backend.browser.engine import BrowserEngine
from backend.config import Settings
from backend.core.verification.verifier import persist_verification, verify_citations
from backend.desktop.engine import DesktopEngine
from backend.development.engine import inspect_project_dir, write_file_with_backup
from backend.knowledge.engine import fetch_and_extract_url
from backend.memory.engine import VALID_MEMORY_TYPES, search_memories
from backend.models import (
    AuditLog,
    IntegrationConnection,
    KnowledgeSource,
    MemoryRecord,
    ProjectRecord,
    SecretCredential,
    Task,
    UsageRecord,
    User,
    WorkspaceInvite,
    WorkspaceMember,
)
from backend.security.audit import write_audit_log
from backend.security.vault import SecretVault

router = APIRouter(tags=["platform"])


# --- Schemas ---


class MemoryCreateRequest(BaseModel):
    workspace_id: str
    memory_type: str = Field(default="knowledge")
    content: str = Field(min_length=1, max_length=20000)
    project_id: str | None = None
    source_type: str | None = None
    source_ref: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)


class KnowledgeIngestRequest(BaseModel):
    workspace_id: str
    url: str = Field(min_length=8, max_length=1024)
    project_id: str | None = None


class PdfIngestRequest(BaseModel):
    workspace_id: str
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=4, max_length=7_000_000)
    project_id: str | None = None


class ProjectCreateRequest(BaseModel):
    workspace_id: str
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=1000)


class ProjectFileWriteRequest(BaseModel):
    rel_path: str = Field(min_length=1, max_length=300)
    content: str = Field(max_length=200000)


class IntegrationConfigRequest(BaseModel):
    workspace_id: str
    provider: str = Field(pattern="^(github|email_smtp|google_calendar|slack|s3_storage)$")
    display_name: str = Field(min_length=2, max_length=120)
    token: str | None = Field(default=None, max_length=1024)


class InviteMemberRequest(BaseModel):
    email: EmailStr
    role: str = Field(default="member", pattern="^(admin|member|viewer)$")


class BrowserNavigateRequest(BaseModel):
    workspace_id: str
    url: str = Field(min_length=8, max_length=1024)
    take_screenshot: bool = False


class ClipboardRequest(BaseModel):
    workspace_id: str
    text: str = Field(min_length=1, max_length=20000)


def _slugify(val: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", val.lower()).strip("-") or "project"


# --- Memory Engine ---


@router.post("/memory", status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _require_membership(db, payload.workspace_id, principal.user.id)
    if payload.memory_type not in VALID_MEMORY_TYPES:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_MEMORY_TYPE",
                "message": f"Allowed types: {sorted(VALID_MEMORY_TYPES)}",
            },
        )
    row = MemoryRecord(
        workspace_id=payload.workspace_id,
        project_id=payload.project_id,
        memory_type=payload.memory_type,
        content=payload.content,
        source_type=payload.source_type,
        source_ref=payload.source_ref,
        confidence=payload.confidence,
        importance=payload.importance,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "memory_type": row.memory_type,
        "content": row.content,
        "confidence": row.confidence,
        "importance": row.importance,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/memory/search")
async def query_memory(
    workspace_id: str = Query(...),
    q: str = Query(default=""),
    memory_type: str | None = Query(default=None),
    top_k: int = Query(default=8, ge=1, le=30),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    return await search_memories(
        db,
        workspace_id=workspace_id,
        query=q,
        memory_type=memory_type,
        top_k=top_k,
    )


@router.delete("/memory/{memory_id}")
async def delete_memory(
    memory_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    res = await db.execute(select(MemoryRecord).where(MemoryRecord.id == memory_id))
    row = res.scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Memory record not found."}
        )
    await _require_membership(db, row.workspace_id, principal.user.id)
    await db.delete(row)
    await db.commit()
    return {"status": "deleted"}


# --- Knowledge & Research Engine ---


@router.post("/knowledge/ingest", status_code=status.HTTP_201_CREATED)
async def ingest_knowledge_url(
    payload: KnowledgeIngestRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _require_membership(db, payload.workspace_id, principal.user.id)
    try:
        fetched = await fetch_and_extract_url(payload.url)
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail={"code": "SSRF_BLOCKED", "message": str(exc)}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail={"code": "FETCH_FAILED", "message": str(exc)}
        ) from exc

    src = KnowledgeSource(
        workspace_id=payload.workspace_id,
        project_id=payload.project_id,
        title=fetched["title"],
        source_url=fetched["url"],
        source_kind="webpage",
        content_hash=fetched["content_hash"],
        excerpt=fetched["excerpt"],
        confidence=fetched["confidence"],
        metadata_json={"status_code": fetched["status_code"]},
    )
    db.add(src)
    check = verify_citations([{"url": fetched["url"]}])
    await persist_verification(db, workspace_id=payload.workspace_id, result=check)
    await db.commit()
    await db.refresh(src)
    return {
        "id": src.id,
        "title": src.title,
        "source_url": src.source_url,
        "content_hash": src.content_hash,
        "confidence": src.confidence,
        "excerpt_preview": src.excerpt[:400],
        "citation_verified": check.passed,
    }


@router.post("/knowledge/ingest-pdf", status_code=status.HTTP_201_CREATED)
async def ingest_knowledge_pdf(
    payload: PdfIngestRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Parse an uploaded PDF (base64 JSON) with pypdf and index it in KnowledgeSources."""
    await _require_membership(db, payload.workspace_id, principal.user.id)
    try:
        raw = base64.b64decode(payload.content_base64, validate=True)
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail={"code": "INVALID_BASE64", "message": "Invalid base64 PDF."}
        ) from exc
    if not raw.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400, detail={"code": "INVALID_PDF", "message": "File is not a valid PDF."}
        )
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        pages_text = [(page.extract_text() or "").strip() for page in reader.pages[:50]]
        extracted = "\n\n".join(t for t in pages_text if t)
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail={"code": "PDF_PARSE_ERROR", "message": str(exc)}
        ) from exc

    sha256 = hashlib.sha256(raw).hexdigest()
    src = KnowledgeSource(
        workspace_id=payload.workspace_id,
        project_id=payload.project_id,
        title=Path(payload.filename).name[:280],
        source_url=None,
        source_kind="pdf",
        content_hash=sha256,
        excerpt=extracted[:4000],
        confidence=0.85 if extracted else 0.3,
        metadata_json={"pages": len(reader.pages), "chars_extracted": len(extracted)},
    )
    db.add(src)
    await db.commit()
    await db.refresh(src)
    return {
        "id": src.id,
        "title": src.title,
        "pages": len(reader.pages),
        "content_hash": src.content_hash,
        "excerpt_preview": src.excerpt[:400],
    }


@router.get("/knowledge/sources")
async def list_knowledge_sources(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(KnowledgeSource)
        .where(KnowledgeSource.workspace_id == workspace_id)
        .order_by(KnowledgeSource.indexed_at.desc())
        .limit(100)
    )
    return [
        {
            "id": s.id,
            "title": s.title,
            "source_url": s.source_url,
            "source_kind": s.source_kind,
            "content_hash": s.content_hash,
            "confidence": s.confidence,
            "excerpt_preview": s.excerpt[:300],
            "indexed_at": s.indexed_at.isoformat(),
        }
        for s in res.scalars().all()
    ]


# --- Browser & Desktop Engine Status ---


@router.get("/browser/status")
async def browser_status(
    request: Request,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    engine: BrowserEngine = request.app.state.browser_engine
    return engine.status()


@router.post("/browser/navigate")
async def browser_navigate(
    payload: BrowserNavigateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    engine: BrowserEngine = request.app.state.browser_engine
    try:
        result = await engine.navigate_and_extract(
            url=payload.url,
            workspace_id=ws.id,
            take_screenshot=payload.take_screenshot,
        )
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

    await write_audit_log(
        db,
        workspace_id=ws.id,
        actor_type="user",
        actor_id=principal.user.id,
        action="browser.navigate",
        resource=result["url"][:255],
        decision="allow",
        params={
            "status_code": result["status_code"],
            "screenshot": bool(result["screenshot_path"]),
        },
        result_status="ok",
    )
    await db.commit()
    return result


@router.get("/desktop/capabilities")
async def desktop_capabilities(
    request: Request,
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    engine: DesktopEngine = request.app.state.desktop_engine
    return engine.capabilities()


@router.post("/desktop/clipboard")
async def desktop_clipboard(
    payload: ClipboardRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws, _role = await _require_membership(db, payload.workspace_id, principal.user.id)
    if ws.execution_mode == "read_only":
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Workspace is in read_only mode."},
        )
    engine: DesktopEngine = request.app.state.desktop_engine
    ok, message = engine.copy_to_clipboard(payload.text)
    await write_audit_log(
        db,
        workspace_id=ws.id,
        actor_type="user",
        actor_id=principal.user.id,
        action="desktop.clipboard.write",
        resource="wayland-clipboard",
        decision="allow" if ok else "deny",
        result_status="ok" if ok else "failed",
    )
    await db.commit()
    return {"ok": ok, "message": message}


# --- Projects & Software Development Engine ---


@router.post("/projects", status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _require_membership(db, payload.workspace_id, principal.user.id)
    slug = f"{_slugify(payload.name)}-{secrets.token_hex(3)}"
    root = Path(settings.ai_harvest_workspace_root).resolve() / payload.workspace_id / slug
    root.mkdir(parents=True, exist_ok=True)
    proj = ProjectRecord(
        workspace_id=payload.workspace_id,
        name=payload.name.strip(),
        slug=slug,
        root_path=str(root),
        description=payload.description.strip(),
        manifest_json={"created_by": principal.user.id},
    )
    db.add(proj)
    await db.commit()
    await db.refresh(proj)
    return {
        "id": proj.id,
        "workspace_id": proj.workspace_id,
        "name": proj.name,
        "slug": proj.slug,
        "root_path": proj.root_path,
        "description": proj.description,
        "created_at": proj.created_at.isoformat(),
    }


@router.get("/projects")
async def list_projects(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(ProjectRecord)
        .where(ProjectRecord.workspace_id == workspace_id)
        .order_by(ProjectRecord.created_at.desc())
    )
    return [
        {
            "id": p.id,
            "name": p.name,
            "slug": p.slug,
            "root_path": p.root_path,
            "description": p.description,
            "created_at": p.created_at.isoformat(),
        }
        for p in res.scalars().all()
    ]


@router.get("/projects/{project_id}/inspect")
async def inspect_project(
    project_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(select(ProjectRecord).where(ProjectRecord.id == project_id))
    proj = res.scalar_one_or_none()
    if proj is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Project not found."}
        )
    await _require_membership(db, proj.workspace_id, principal.user.id)
    return inspect_project_dir(proj.root_path)


@router.get("/projects/{project_id}/files")
async def read_project_file(
    project_id: str,
    rel_path: str = Query(..., min_length=1, max_length=300),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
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
            status_code=400,
            detail={"code": "PATH_VIOLATION", "message": "Path escapes project root boundary."},
        )
    if not target.exists() or not target.is_file():
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Project file not found."}
        )
    data = target.read_bytes()[:200000]
    return {
        "rel_path": rel_path,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "content": data.decode("utf-8", errors="replace"),
    }


@router.post("/projects/{project_id}/files")
async def write_project_file(
    project_id: str,
    payload: ProjectFileWriteRequest,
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
    ws, _role = await _require_membership(db, proj.workspace_id, principal.user.id)
    if ws.execution_mode == "read_only":
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Workspace is in read_only mode."},
        )
    backup_dir = Path(settings.ai_harvest_workspace_root).resolve() / proj.workspace_id / ".backups"
    try:
        info = write_file_with_backup(
            proj.root_path, payload.rel_path, payload.content, backup_dir=backup_dir
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail={"code": "PATH_VIOLATION", "message": str(exc)}
        ) from exc
    await write_audit_log(
        db,
        workspace_id=proj.workspace_id,
        actor_type="user",
        actor_id=principal.user.id,
        action="project.file.write",
        resource=f"{proj.slug}/{payload.rel_path}",
        decision="allow",
        params={"sha256": info["sha256"], "size_bytes": info["size_bytes"]},
        result_status="written",
    )
    await db.commit()
    return info


# --- Integrations (real checks only; never simulates connected state) ---


@router.post("/integrations", status_code=status.HTTP_201_CREATED)
async def upsert_integration(
    payload: IntegrationConfigRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _ws, role = await _require_membership(db, payload.workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    cred_id: str | None = None
    if payload.token and payload.token.strip():
        vault = SecretVault(settings.ai_harvest_master_key)
        ciphertext, hint = vault.encrypt(payload.token.strip())
        cred_name = f"integration:{payload.provider}"
        ex_c = await db.execute(
            select(SecretCredential).where(
                SecretCredential.workspace_id == payload.workspace_id,
                SecretCredential.name == cred_name,
            )
        )
        cred = ex_c.scalar_one_or_none()
        if cred is None:
            cred = SecretCredential(
                workspace_id=payload.workspace_id,
                name=cred_name,
                kind="integration_token",
                ciphertext=ciphertext,
                masked_hint=hint,
            )
            db.add(cred)
            await db.flush()
        else:
            cred.ciphertext = ciphertext
            cred.masked_hint = hint
        cred_id = cred.id

    ex = await db.execute(
        select(IntegrationConnection).where(
            IntegrationConnection.workspace_id == payload.workspace_id,
            IntegrationConnection.provider == payload.provider,
        )
    )
    conn = ex.scalar_one_or_none()
    if conn is None:
        conn = IntegrationConnection(
            workspace_id=payload.workspace_id,
            provider=payload.provider,
            display_name=payload.display_name.strip(),
            credential_id=cred_id,
            status="configured_unverified" if cred_id else "not_configured",
        )
        db.add(conn)
    else:
        conn.display_name = payload.display_name.strip()
        if cred_id:
            conn.credential_id = cred_id
            conn.status = "configured_unverified"
    await db.commit()
    await db.refresh(conn)
    return {
        "id": conn.id,
        "provider": conn.provider,
        "display_name": conn.display_name,
        "status": conn.status,
        "has_credential": conn.credential_id is not None,
    }


@router.get("/integrations")
async def list_integrations(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(IntegrationConnection).where(IntegrationConnection.workspace_id == workspace_id)
    )
    return [
        {
            "id": c.id,
            "provider": c.provider,
            "display_name": c.display_name,
            "status": c.status,
            "has_credential": c.credential_id is not None,
            "last_checked_at": c.last_checked_at.isoformat() if c.last_checked_at else None,
        }
        for c in res.scalars().all()
    ]


@router.post("/integrations/{integration_id}/test")
async def test_integration(
    integration_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    res = await db.execute(
        select(IntegrationConnection).where(IntegrationConnection.id == integration_id)
    )
    conn = res.scalar_one_or_none()
    if conn is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Integration not found."}
        )
    await _require_membership(db, conn.workspace_id, principal.user.id)
    if not conn.credential_id:
        return {"ok": False, "status": "not_configured", "message": "No credentials configured."}
    cred_res = await db.execute(
        select(SecretCredential).where(SecretCredential.id == conn.credential_id)
    )
    cred = cred_res.scalar_one_or_none()
    if cred is None:
        return {"ok": False, "status": "not_configured", "message": "Credential record missing."}
    token = SecretVault(settings.ai_harvest_master_key).decrypt(cred.ciphertext)

    if conn.provider == "github":
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://api.github.com/user",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/vnd.github+json",
                    },
                )
            ok = resp.status_code == 200
            msg = (
                f"Authenticated as {resp.json().get('login')}"
                if ok
                else f"GitHub HTTP {resp.status_code}"
            )
        except Exception as exc:
            ok, msg = False, str(exc)
    else:
        ok, msg = False, f"Live health probe for '{conn.provider}' not yet implemented."

    conn.status = "connected" if ok else "error"
    conn.last_checked_at = datetime.now(UTC)
    await db.commit()
    return {"ok": ok, "status": conn.status, "message": msg}


# --- Business Workspace Members & Invites ---


@router.get("/workspaces/{workspace_id}/members")
async def list_members(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await _require_membership(db, workspace_id, principal.user.id)
    res = await db.execute(
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
    )
    return [
        {
            "user_id": u.id,
            "email": u.email,
            "display_name": u.display_name,
            "role": m.role,
            "joined_at": m.created_at.isoformat(),
        }
        for m, u in res.all()
    ]


@router.post("/workspaces/{workspace_id}/invites", status_code=status.HTTP_201_CREATED)
async def invite_member(
    workspace_id: str,
    payload: InviteMemberRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _ws, role = await _require_membership(db, workspace_id, principal.user.id)
    if role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail={"code": "PERMISSION_DENIED", "message": "Owner or admin role required."},
        )
    raw_token = secrets.token_urlsafe(24)
    inv = WorkspaceInvite(
        workspace_id=workspace_id,
        email=str(payload.email).lower().strip(),
        role=payload.role,
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        invited_by=principal.user.id,
    )
    db.add(inv)
    await db.commit()
    return {
        "id": inv.id,
        "email": inv.email,
        "role": inv.role,
        "status": inv.status,
        "invite_token_once": raw_token,
    }


# --- Real SQL-Aggregated Analytics ---


@router.get("/analytics/summary")
async def analytics_summary(
    workspace_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await _require_membership(db, workspace_id, principal.user.id)
    usage_res = await db.execute(
        select(
            func.count(UsageRecord.id),
            func.coalesce(func.sum(UsageRecord.input_tokens), 0),
            func.coalesce(func.sum(UsageRecord.output_tokens), 0),
            func.coalesce(func.avg(UsageRecord.latency_ms), 0.0),
            func.coalesce(func.sum(UsageRecord.estimated_cost), 0.0),
        ).where(UsageRecord.workspace_id == workspace_id)
    )
    u_count, in_tok, out_tok, avg_lat, total_cost = usage_res.one()

    task_res = await db.execute(
        select(Task.state, func.count(Task.id))
        .where(Task.workspace_id == workspace_id)
        .group_by(Task.state)
    )
    tasks_by_state = {row[0]: int(row[1]) for row in task_res.all()}

    audit_count = (
        await db.execute(
            select(func.count(AuditLog.id)).where(AuditLog.workspace_id == workspace_id)
        )
    ).scalar_one()

    return {
        "workspace_id": workspace_id,
        "llm_calls_total": int(u_count or 0),
        "input_tokens_total": int(in_tok or 0),
        "output_tokens_total": int(out_tok or 0),
        "avg_latency_ms": round(float(avg_lat or 0.0), 1),
        "estimated_cost_usd": round(float(total_cost or 0.0), 6),
        "tasks_by_state": tasks_by_state,
        "audit_events_total": int(audit_count or 0),
    }
