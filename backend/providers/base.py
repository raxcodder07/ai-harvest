"""Normalized Multi-Model Engine contracts (provider-independent interface)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

Locality = Literal["cloud", "local", "custom_remote"]


class ProviderError(Exception):
    """Structured normalized provider failure."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.status_code = status_code


@dataclass(frozen=True)
class ModelDescriptor:
    model_key: str
    display_name: str
    context_window: int = 8192
    max_output_tokens: int = 2048
    modalities_in: list[str] = field(default_factory=lambda: ["text"])
    modalities_out: list[str] = field(default_factory=lambda: ["text"])
    supports_tools: bool = False
    supports_streaming: bool = True
    supports_structured: bool = False
    is_reasoning: bool = False
    is_coding: bool = False
    estimated_ram_mib: int | None = None
    cost_input_per_1m: float = 0.0
    cost_output_per_1m: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class NormalizedMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str


@dataclass(frozen=True)
class NormalizedRequest:
    model_key: str
    messages: list[NormalizedMessage]
    temperature: float = 0.2
    max_tokens: int = 1024
    tools: list[dict[str, Any]] | None = None
    response_format_json: bool = False


@dataclass(frozen=True)
class NormalizedResponse:
    content: str
    model_key: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    finish_reason: str = "stop"
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw_meta: dict[str, Any] = field(default_factory=dict)


class ModelProvider(ABC):
    """Common interface implemented by every cloud, local, and custom provider adapter."""

    def __init__(
        self,
        *,
        provider_type: str,
        base_url: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        self.provider_type = provider_type
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_s = timeout_s

    @abstractmethod
    async def test_connection(self) -> tuple[bool, str]:
        """Run a real live connectivity check; never simulate success."""

    @abstractmethod
    async def discover_models(self) -> list[ModelDescriptor]:
        """Discover models supported by this endpoint."""

    @abstractmethod
    async def generate(self, request: NormalizedRequest) -> NormalizedResponse:
        """Execute a single normalized chat completion request."""

    async def stream(self, request: NormalizedRequest) -> AsyncIterator[str]:
        """Default streaming fallback yields the full normalized response once."""
        resp = await self.generate(request)
        if resp.content:
            yield resp.content

    async def unload_model(self, model_key: str) -> bool:
        """Optional hook for local engines supporting explicit memory unloading."""
        return False
