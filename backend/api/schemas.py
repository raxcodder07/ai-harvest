"""Pydantic v2 API request/response schemas and standard error helpers."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

ExecutionMode = Literal[
    "read_only",
    "approval_required",
    "developer",
    "local_only",
    "cloud_enabled",
    "auto",
    "autonomous",
]

RoutingMode = Literal[
    "auto",
    "manual",
    "cost_optimised",
    "performance_optimised",
    "privacy_first",
    "local_first",
    "multi_model_collaboration",
]

PrivacyPolicy = Literal["local_only", "cloud_allowed", "strict_no_external"]


class ErrorDetail(BaseModel):
    code: str
    message: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class RegisterRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=256)
    organization_name: str = Field(default="Personal Workspace", min_length=2, max_length=120)
    remember_me: bool = True


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    remember_me: bool = True


class UserSummary(BaseModel):
    id: str
    email: EmailStr
    display_name: str
    is_active: bool
    is_superadmin: bool
    created_at: datetime


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    execution_mode: ExecutionMode = "approval_required"
    routing_mode: RoutingMode = "auto"
    privacy_policy: PrivacyPolicy = "cloud_allowed"


class WorkspacePolicyUpdateRequest(BaseModel):
    execution_mode: ExecutionMode | None = None
    routing_mode: RoutingMode | None = None
    privacy_policy: PrivacyPolicy | None = None


class WorkspaceSummary(BaseModel):
    id: str
    organization_id: str
    name: str
    slug: str
    role: str
    execution_mode: str
    routing_mode: str
    privacy_policy: str
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserSummary
    default_workspace: WorkspaceSummary | None = None


class AuditLogSummary(BaseModel):
    id: int
    workspace_id: str | None
    actor_type: str
    actor_id: str
    action: str
    resource: str
    decision: str
    risk_level: str
    redacted_params: dict[str, Any]
    result_status: str
    created_at: datetime
