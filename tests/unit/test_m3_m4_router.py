"""Unit tests for ModelRouter, circuit breakers, privacy firewall, and fallback."""

from __future__ import annotations

import pytest

from backend.core.model_router.router import (
    CircuitBreaker,
    ModelCandidate,
    ModelRouter,
    RoutingRequirements,
)
from backend.providers.base import (
    ModelDescriptor,
    ModelProvider,
    NormalizedMessage,
    NormalizedRequest,
    NormalizedResponse,
    ProviderError,
)


def _cand(
    *,
    provider_id: str,
    model_key: str,
    locality: str = "cloud",
    modalities: list[str] | None = None,
    tools: bool = True,
    coding: bool = False,
    reasoning: bool = False,
    cost: float = 1.0,
    ram_mib: int | None = None,
    ctx: int = 32768,
) -> ModelCandidate:
    return ModelCandidate(
        provider_id=provider_id,
        provider_name=provider_id,
        provider_type="custom_http" if locality != "local" else "ollama",
        locality=locality,
        model_id=model_key,
        model_key=model_key,
        display_name=model_key,
        privacy_tier="private_local" if locality == "local" else "cloud_standard",
        context_window=ctx,
        modalities_in=modalities or ["text"],
        supports_tools=tools,
        supports_streaming=True,
        is_reasoning=reasoning,
        is_coding=coding,
        cost_input_per_1m=cost,
        cost_output_per_1m=cost,
        estimated_ram_mib=ram_mib,
        health_status="healthy",
    )


class _StubAdapter(ModelProvider):
    def __init__(self, *, fail_code: str | None = None, text: str = "ok") -> None:
        super().__init__(provider_type="stub", base_url="http://stub")
        self.fail_code = fail_code
        self.text = text

    async def test_connection(self) -> tuple[bool, str]:
        return self.fail_code is None, "stub"

    async def discover_models(self) -> list[ModelDescriptor]:
        return []

    async def generate(self, request: NormalizedRequest) -> NormalizedResponse:
        if self.fail_code:
            raise ProviderError(self.fail_code, "simulated failure", retryable=True)
        return NormalizedResponse(content=self.text, model_key=request.model_key, latency_ms=10)


def test_privacy_firewall_never_falls_back_to_cloud() -> None:
    router = ModelRouter()
    cloud_only = [_cand(provider_id="p_cloud", model_key="gpt-x", locality="cloud")]
    with pytest.raises(ProviderError) as exc_info:
        router.select(
            cloud_only,
            RoutingRequirements(privacy_policy="local_only", routing_mode="auto"),
        )
    assert exc_info.value.code == "CAPABILITY_MISMATCH"


def test_vision_requirement_rejects_text_only() -> None:
    router = ModelRouter()
    cands = [_cand(provider_id="p1", model_key="text-only", modalities=["text"])]
    with pytest.raises(ProviderError) as exc_info:
        router.select(cands, RoutingRequirements(required_modalities=["text", "image"]))
    assert exc_info.value.code == "CAPABILITY_MISMATCH"


def test_ram_guard_skips_heavy_local_model() -> None:
    router = ModelRouter()
    cands = [
        _cand(provider_id="p_local", model_key="big-7b", locality="local", ram_mib=5000),
        _cand(provider_id="p_cloud", model_key="cloud-fast", locality="cloud"),
    ]
    dec = router.select(
        cands,
        RoutingRequirements(routing_mode="local_first", available_ram_mib=1800),
    )
    assert dec.selected.model_key == "cloud-fast"
    assert any("Insufficient RAM" in r["reason"] for r in dec.rejected_candidates)


def test_routing_modes_select_appropriate_models() -> None:
    router = ModelRouter()
    cands = [
        _cand(provider_id="p_cheap", model_key="cheap", cost=0.1, coding=False),
        _cand(provider_id="p_code", model_key="coder", cost=2.0, coding=True, reasoning=True),
        _cand(
            provider_id="p_local", model_key="local-qwen", locality="local", cost=0.0, ram_mib=900
        ),
    ]
    assert (
        router.select(cands, RoutingRequirements(routing_mode="cost_optimised")).selected.model_key
        == "local-qwen"
    )
    assert (
        router.select(
            cands, RoutingRequirements(routing_mode="local_first", available_ram_mib=2000)
        ).selected.model_key
        == "local-qwen"
    )
    assert (
        router.select(
            cands,
            RoutingRequirements(routing_mode="auto", requires_coding=True, requires_reasoning=True),
        ).selected.model_key
        == "coder"
    )


async def test_circuit_breaker_and_fallback_execution() -> None:
    cb = CircuitBreaker(failure_threshold=2, recovery_seconds=60.0)
    router = ModelRouter(circuit_breaker=cb)
    cands = [
        _cand(provider_id="p1", model_key="primary", reasoning=True),
        _cand(provider_id="p2", model_key="backup", reasoning=False),
    ]
    dec = router.select(cands, RoutingRequirements(requires_reasoning=True))
    assert dec.selected.provider_id == "p1"

    resp, used, used_fb, attempts = await router.execute_with_fallback(
        dec,
        NormalizedRequest(
            model_key="primary", messages=[NormalizedMessage(role="user", content="hi")]
        ),
        {
            "p1": _StubAdapter(fail_code="PROVIDER_UNAVAILABLE"),
            "p2": _StubAdapter(text="from backup"),
        },
        max_retries_per_candidate=1,
    )
    assert resp.content == "from backup"
    assert used.provider_id == "p2"
    assert used_fb is True
    assert len(attempts) == 2
    assert cb.is_open("p1") is True


def test_model_404_cooldown_skips_dead_model() -> None:
    router = ModelRouter()
    cands = [
        _cand(provider_id="p1", model_key="dead-model", reasoning=True),
        _cand(provider_id="p1", model_key="good-model", reasoning=False),
    ]
    router.mark_model_unavailable("p1", "dead-model")
    dec = router.select(cands, RoutingRequirements(requires_reasoning=True))
    assert dec.selected.model_key == "good-model"
    assert any("404" in r["reason"] for r in dec.rejected_candidates)
