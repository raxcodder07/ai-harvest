"""Authentication routes (register, login, logout with token revocation, me)."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import AuthenticatedPrincipal, get_app_settings, get_current_principal, get_db
from backend.api.schemas import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UserSummary,
    WorkspaceSummary,
)
from backend.config import Settings
from backend.models import Organization, RevokedToken, User, Workspace, WorkspaceMember
from backend.security.audit import write_audit_log
from backend.security.auth import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "workspace"


def _to_user_summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        is_superadmin=user.is_superadmin,
        created_at=user.created_at,
    )


def _enforce_auth_rate_limit(request: Request, action: str, identifier: str = "") -> None:
    limiter = getattr(request.app.state, "auth_rate_limiter", None)
    if limiter is None:
        return
    client_ip = request.client.host if request.client else "unknown"
    key = f"{action}:{client_ip}:{identifier}" if identifier else f"{action}:{client_ip}"
    allowed, retry_after = limiter.allow(key)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "RATE_LIMITED",
                "message": "Too many authentication attempts. Please try again shortly.",
                "retryable": True,
            },
            headers={"Retry-After": str(retry_after)},
        )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """Register a user and bootstrap their default organization and isolated workspace."""
    _enforce_auth_rate_limit(request, "register")
    normalized_email = str(payload.email).lower().strip()
    existing = await db.execute(select(User.id).where(User.email == normalized_email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "CONFLICT", "message": "An account with this email already exists."},
        )

    user_count_res = await db.execute(select(func.count()).select_from(User))
    is_first_user = (user_count_res.scalar_one() or 0) == 0

    user = User(
        email=normalized_email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        is_active=True,
        is_superadmin=is_first_user,
    )
    db.add(user)
    await db.flush()

    base_slug = _slugify(payload.organization_name)
    org_slug = f"{base_slug}-{user.id[:8]}"
    org = Organization(name=payload.organization_name.strip(), slug=org_slug, plan_tier="personal")
    db.add(org)
    await db.flush()

    ws = Workspace(
        organization_id=org.id,
        name="Default Workspace",
        slug="default",
        execution_mode=settings.default_execution_mode,
        routing_mode=settings.default_routing_mode,
        privacy_policy="cloud_allowed",
    )
    db.add(ws)
    await db.flush()

    membership = WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner")
    db.add(membership)

    await write_audit_log(
        db,
        workspace_id=ws.id,
        actor_type="user",
        actor_id=user.id,
        action="auth.register",
        resource=f"user:{user.id}",
        decision="allow",
        params={"email": normalized_email, "first_user": is_first_user},
        result_status="created",
    )
    await db.commit()
    await db.refresh(user)
    await db.refresh(ws)

    ttl = (
        settings.ai_harvest_jwt_expire_minutes
        if payload.remember_me
        else min(settings.ai_harvest_jwt_expire_minutes, 60)
    )
    token, _jti, expires_at = create_access_token(
        user_id=user.id, email=user.email, settings=settings, expire_minutes=ttl
    )
    return AuthResponse(
        access_token=token,
        expires_at=expires_at,
        user=_to_user_summary(user),
        default_workspace=WorkspaceSummary(
            id=ws.id,
            organization_id=ws.organization_id,
            name=ws.name,
            slug=ws.slug,
            role="owner",
            execution_mode=ws.execution_mode,
            routing_mode=ws.routing_mode,
            privacy_policy=ws.privacy_policy,
            created_at=ws.created_at,
        ),
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """Verify credentials and issue a signed JWT access token."""
    normalized_email = str(payload.email).lower().strip()
    _enforce_auth_rate_limit(request, "login", normalized_email)
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        await write_audit_log(
            db,
            workspace_id=None,
            actor_type="system",
            actor_id="auth",
            action="auth.login",
            resource=f"email:{normalized_email}",
            decision="deny",
            risk_level="medium",
            result_status="invalid_credentials",
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "Invalid email or password."},
        )

    ws_res = await db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at.asc())
        .limit(1)
    )
    row = ws_res.first()
    default_ws = None
    if row is not None:
        ws, role = row
        default_ws = WorkspaceSummary(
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

    await write_audit_log(
        db,
        workspace_id=default_ws.id if default_ws else None,
        actor_type="user",
        actor_id=user.id,
        action="auth.login",
        resource=f"user:{user.id}",
        decision="allow",
        result_status="ok",
    )
    await db.commit()

    ttl = (
        settings.ai_harvest_jwt_expire_minutes
        if payload.remember_me
        else min(settings.ai_harvest_jwt_expire_minutes, 60)
    )
    token, _jti, expires_at = create_access_token(
        user_id=user.id, email=user.email, settings=settings, expire_minutes=ttl
    )
    return AuthResponse(
        access_token=token,
        expires_at=expires_at,
        user=_to_user_summary(user),
        default_workspace=default_ws,
    )


@router.post("/logout")
async def logout(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Revoke the current JWT immediately."""
    existing = await db.execute(select(RevokedToken.jti).where(RevokedToken.jti == principal.jti))
    if existing.scalar_one_or_none() is None:
        from datetime import timedelta

        db.add(
            RevokedToken(
                jti=principal.jti,
                user_id=principal.user.id,
                expires_at=datetime.now(UTC)
                + timedelta(minutes=settings.ai_harvest_jwt_expire_minutes),
            )
        )
        await write_audit_log(
            db,
            workspace_id=None,
            actor_type="user",
            actor_id=principal.user.id,
            action="auth.logout",
            resource=f"token:{principal.jti}",
            decision="allow",
            result_status="revoked",
        )
        await db.commit()
    return {"status": "logged_out"}


@router.post("/refresh", response_model=AuthResponse)
async def refresh_session(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """Slide an active authenticated session forward with a fresh JWT."""
    ws_res = await db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == principal.user.id)
        .order_by(Workspace.created_at.asc())
        .limit(1)
    )
    row = ws_res.first()
    default_ws = None
    if row is not None:
        ws, role = row
        default_ws = WorkspaceSummary(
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
    token, _jti, expires_at = create_access_token(
        user_id=principal.user.id,
        email=principal.user.email,
        settings=settings,
    )
    return AuthResponse(
        access_token=token,
        expires_at=expires_at,
        user=_to_user_summary(principal.user),
        default_workspace=default_ws,
    )


@router.get("/me", response_model=UserSummary)
async def me(principal: AuthenticatedPrincipal = Depends(get_current_principal)) -> UserSummary:
    """Return the authenticated user's profile."""
    return _to_user_summary(principal.user)
