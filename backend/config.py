"""Centralized environment-driven configuration for AI HARVEST."""

from __future__ import annotations

import base64
import logging
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("ai_harvest.config")

_PLACEHOLDER_PREFIXES = ("CHANGE_ME", "")


class Settings(BaseSettings):
    """Typed application settings supporting `lite` (laptop) and `full` (production) profiles."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Profile & environment
    ai_harvest_profile: Literal["lite", "full"] = "lite"
    ai_harvest_env: Literal["development", "testing", "production"] = "development"
    ai_harvest_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Server
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    frontend_origin: str = "http://127.0.0.1:3000"
    extra_cors_origins: str = "http://localhost:3000"

    # Security
    ai_harvest_master_key: str = ""
    ai_harvest_jwt_secret: str = ""
    ai_harvest_jwt_expire_minutes: int = Field(default=10080, ge=5, le=43200)
    ai_harvest_jwt_algorithm: str = "HS256"

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/ai_harvest.db"
    redis_url: str = ""

    # Resource guards (tuned for 6.2 GiB RAM laptop default)
    max_concurrent_subtasks: int = Field(default=2, ge=1, le=32)
    max_browser_contexts: int = Field(default=1, ge=1, le=16)
    browser_idle_ttl_seconds: int = Field(default=120, ge=10, le=3600)
    local_model_idle_ttl_seconds: int = Field(default=60, ge=10, le=3600)
    min_free_ram_mib_for_browser: int = Field(default=450, ge=128)
    min_free_ram_mib_for_local_model: int = Field(default=900, ge=256)

    # Execution defaults
    ai_harvest_workspace_root: str = "./data/workspaces"
    default_execution_mode: str = "approval_required"
    default_routing_mode: str = "auto"
    terminal_default_timeout_seconds: int = Field(default=60, ge=5, le=1800)

    # Optional provider base URLs & env-imported keys (never logged or returned to UI)
    ollama_base_url: str = "http://127.0.0.1:11434"
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_api_key: str = ""
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    deepseek_api_key: str = ""
    mistral_api_key: str = ""
    llama_cpp_base_url: str = ""
    vllm_base_url: str = ""
    custom_model_base_url: str = ""
    custom_model_api_key: str = ""

    @field_validator("ai_harvest_master_key", mode="before")
    @classmethod
    def _normalize_master_key(cls, v: str | None) -> str:
        return (v or "").strip()

    @field_validator("ai_harvest_jwt_secret", mode="before")
    @classmethod
    def _normalize_jwt_secret(cls, v: str | None) -> str:
        return (v or "").strip()

    @property
    def cors_origins(self) -> list[str]:
        origins = [self.frontend_origin.strip()]
        if self.extra_cors_origins:
            origins.extend(o.strip() for o in self.extra_cors_origins.split(",") if o.strip())
        return list(dict.fromkeys(o for o in origins if o))

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def sqlite_file_path(self) -> Path | None:
        if not self.is_sqlite:
            return None
        prefix = "sqlite+aiosqlite:///"
        if not self.database_url.startswith(prefix):
            return None
        raw = self.database_url[len(prefix) :]
        if raw == ":memory:" or not raw:
            return None
        return Path(raw)

    def resolve_secrets(self) -> None:
        """Ensure cryptographic keys are present; fail hard in production if missing."""
        missing_master = not self.ai_harvest_master_key or self.ai_harvest_master_key.startswith(
            "CHANGE_ME"
        )
        missing_jwt = not self.ai_harvest_jwt_secret or self.ai_harvest_jwt_secret.startswith(
            "CHANGE_ME"
        )

        if self.ai_harvest_env == "production" and (missing_master or missing_jwt):
            raise RuntimeError(
                "Production mode requires explicit AI_HARVEST_MASTER_KEY and AI_HARVEST_JWT_SECRET."
            )

        if missing_master:
            self.ai_harvest_master_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            if self.ai_harvest_env == "development":
                logger.warning(
                    "Generated ephemeral AI_HARVEST_MASTER_KEY for development session. "
                    "Set AI_HARVEST_MASTER_KEY in .env so vaulted secrets survive restarts."
                )

        if missing_jwt:
            self.ai_harvest_jwt_secret = secrets.token_urlsafe(48)
            if self.ai_harvest_env == "development":
                logger.warning(
                    "Generated ephemeral AI_HARVEST_JWT_SECRET for development session. "
                    "Set AI_HARVEST_JWT_SECRET in .env so sessions survive restarts."
                )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance with resolved runtime secrets."""
    settings = Settings()
    settings.resolve_secrets()
    return settings
