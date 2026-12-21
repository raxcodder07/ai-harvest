"""Intelligent Model Router with 7 modes, privacy firewall, circuit breakers, and fallback."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from backend.providers.base import (
    ModelProvider,
    NormalizedRequest,
    NormalizedResponse,
    ProviderError,
)


@dataclass
class CircuitState:
    failures: int = 0
    opened_at: float | None = None


class CircuitBreaker:
    """Per-provider circuit breaker preventing cascading timeouts."""

    def __init__(self, *, failure_threshold: int = 3, recovery_seconds: float = 60.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._states: dict[str, CircuitState] = {}

    def is_open(self, provider_id: str) -> bool:
        st = self._states.get(provider_id)
        if st is None or st.opened_at is None:
            return False
        return (time.monotonic() - st.opened_at) < self.recovery_seconds

    def record_success(self, provider_id: str) -> None:
        self._states.pop(provider_id, None)

    def record_failure(self, provider_id: str) -> None:
        st = self._states.setdefault(provider_id, CircuitState())
        st.failures += 1
        if st.failures >= self.failure_threshold:
            st.opened_at = time.monotonic()

    def status_map(self) -> dict[str, dict[str, Any]]:
        return {
            pid: {"failures": st.failures, "open": self.is_open(pid)}
            for pid, st in self._states.items()
        }


@dataclass(frozen=True)
class ModelCandidate:
    provider_id: str
    provider_name: str
    provider_type: str
    locality: str  # cloud | local | custom_remote
    model_id: str
    model_key: str
    display_name: str
    privacy_tier: str
    context_window: int
    modalities_in: list[str]
    supports_tools: bool
    supports_streaming: bool
    is_reasoning: bool
    is_coding: bool
    cost_input_per_1m: float
    cost_output_per_1m: float
    estimated_ram_mib: int | None
    health_status: str
    is_available: bool = True


@dataclass(frozen=True)
class RoutingRequirements:
    task_class: str = "A"
    routing_mode: str = "auto"
    privacy_policy: str = "cloud_allowed"
    required_modalities: list[str] = field(default_factory=lambda: ["text"])
    requires_tools: bool = False
    requires_coding: bool = False
    requires_reasoning: bool = False
    min_context_tokens: int = 4096
    preferred_model_key: str | None = None
    available_ram_mib: float | None = None


@dataclass(frozen=True)
class RoutingDecision:
    selected: ModelCandidate
    fallback_candidates: list[ModelCandidate]
    rejected_candidates: list[dict[str, str]]
    reason: str
    routing_mode: str


class ModelRouter:
    """Selects optimal capability-compatible models and executes with resilient fallback."""

    def __init__(self, circuit_breaker: CircuitBreaker | None = None) -> None:
        self.breaker = circuit_breaker or CircuitBreaker()
        self._model_cooldowns: dict[str, float] = {}

    def mark_model_unavailable(
        self, provider_id: str, model_key: str, *, ttl_seconds: float = 600.0
    ) -> None:
        self._model_cooldowns[f"{provider_id}:{model_key}"] = time.monotonic() + ttl_seconds

    def is_model_cooled_down(self, provider_id: str, model_key: str) -> bool:
        key = f"{provider_id}:{model_key}"
        until = self._model_cooldowns.get(key)
        if until is None:
            return False
        if time.monotonic() >= until:
            self._model_cooldowns.pop(key, None)
            return False
        return True

    def select(
        self,
        candidates: list[ModelCandidate],
        req: RoutingRequirements,
    ) -> RoutingDecision:
        eligible: list[tuple[float, ModelCandidate, str]] = []
        rejected: list[dict[str, str]] = []

        for c in candidates:
            if not c.is_available:
                rejected.append({"model_key": c.model_key, "reason": "Model marked unavailable"})
                continue
            if self.breaker.is_open(c.provider_id):
                rejected.append({"model_key": c.model_key, "reason": "Circuit breaker open"})
                continue
            if self.is_model_cooled_down(c.provider_id, c.model_key):
                rejected.append(
                    {"model_key": c.model_key, "reason": "Model returned 404/unavailable recently"}
                )
                continue
            # Hard privacy firewall (NEVER fall back to cloud under local_only/strict)
            if (
                req.privacy_policy in {"local_only", "strict_no_external"}
                or req.routing_mode == "privacy_first"
            ) and c.locality != "local":
                rejected.append(
                    {
                        "model_key": c.model_key,
                        "reason": f"Blocked by privacy policy ({c.locality})",
                    }
                )
                continue
            if c.context_window < req.min_context_tokens:
                rejected.append(
                    {
                        "model_key": c.model_key,
                        "reason": f"Context {c.context_window} < required {req.min_context_tokens}",
                    }
                )
                continue
            if req.requires_tools and not c.supports_tools:
                rejected.append(
                    {"model_key": c.model_key, "reason": "Missing tool-calling support"}
                )
                continue
            if any(mod not in c.modalities_in for mod in req.required_modalities):
                rejected.append(
                    {
                        "model_key": c.model_key,
                        "reason": f"Missing required modality ({req.required_modalities})",
                    }
                )
                continue
            if (
                c.locality == "local"
                and req.available_ram_mib is not None
                and c.estimated_ram_mib
                and req.available_ram_mib < c.estimated_ram_mib
            ):
                rejected.append(
                    {
                        "model_key": c.model_key,
                        "reason": (
                            f"Insufficient RAM ({req.available_ram_mib:.0f} MiB < "
                            f"{c.estimated_ram_mib} MiB est.)"
                        ),
                    }
                )
                continue

            # Score eligible candidate based on routing mode & task capability
            score = 0.0
            reasons: list[str] = []
            if req.routing_mode == "manual" and req.preferred_model_key == c.model_key:
                score += 1000.0
                reasons.append("explicit manual selection")
            if req.requires_coding and c.is_coding:
                score += 25.0
                reasons.append("coding capability")
            if req.requires_reasoning and c.is_reasoning:
                score += 25.0
                reasons.append("reasoning capability")
            if c.health_status == "healthy":
                score += 20.0
            if req.routing_mode == "local_first" and c.locality == "local":
                score += 50.0
                reasons.append("local_first preference")
            elif req.routing_mode == "cost_optimised":
                cost = c.cost_input_per_1m + c.cost_output_per_1m
                score += max(0.0, 40.0 - cost)
                reasons.append("cost_optimised")
            elif req.routing_mode == "performance_optimised":
                if c.locality != "local":
                    score += 30.0
                if c.is_reasoning:
                    score += 15.0
                reasons.append("performance_optimised")
            elif req.routing_mode == "multi_model_collaboration":
                if c.is_reasoning or c.is_coding:
                    score += 20.0
                reasons.append("collab candidate")
            else:
                if c.locality == "cloud":
                    score += 10.0  # cloud-first default on 6.2 GiB RAM CPU-only laptop
                reasons.append("balanced auto match")

            score += min(10.0, c.context_window / 16384.0)
            eligible.append((score, c, ", ".join(reasons)))

        if not eligible:
            raise ProviderError(
                "CAPABILITY_MISMATCH",
                (
                    f"No available model satisfies task_class={req.task_class}, "
                    f"mode={req.routing_mode}, privacy={req.privacy_policy}, "
                    f"modalities={req.required_modalities}, tools={req.requires_tools}."
                ),
                retryable=False,
            )

        eligible.sort(key=lambda item: item[0], reverse=True)
        best_score, best_cand, best_reason = eligible[0]
        fallbacks = [item[1] for item in eligible[1:]]
        return RoutingDecision(
            selected=best_cand,
            fallback_candidates=fallbacks,
            rejected_candidates=rejected,
            reason=(
                f"Selected {best_cand.provider_name}/{best_cand.model_key} "
                f"(score={best_score:.1f}: {best_reason})."
            ),
            routing_mode=req.routing_mode,
        )

    async def execute_with_fallback(
        self,
        decision: RoutingDecision,
        request: NormalizedRequest,
        adapter_lookup: dict[str, ModelProvider],
        *,
        max_retries_per_candidate: int = 1,
    ) -> tuple[NormalizedResponse, ModelCandidate, bool, list[dict[str, str]]]:
        """Try selected model then capability-verified fallbacks with exponential backoff."""
        attempts_log: list[dict[str, str]] = []
        ordered = [decision.selected, *decision.fallback_candidates]

        for idx, candidate in enumerate(ordered):
            adapter = adapter_lookup.get(candidate.provider_id)
            if adapter is None:
                continue
            cand_req = NormalizedRequest(
                model_key=candidate.model_key,
                messages=request.messages,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                tools=request.tools,
                response_format_json=request.response_format_json,
            )
            for attempt in range(max_retries_per_candidate + 1):
                try:
                    resp = await adapter.generate(cand_req)
                    self.breaker.record_success(candidate.provider_id)
                    return resp, candidate, idx > 0, attempts_log
                except ProviderError as exc:
                    attempts_log.append(
                        {
                            "provider_id": candidate.provider_id,
                            "model_key": candidate.model_key,
                            "code": exc.code,
                            "message": exc.message[:200],
                        }
                    )
                    if exc.status_code == 404:
                        self.mark_model_unavailable(candidate.provider_id, candidate.model_key)
                    if exc.retryable:
                        self.breaker.record_failure(candidate.provider_id)
                        if attempt < max_retries_per_candidate:
                            await asyncio.sleep(0.5 * (2**attempt))
                            continue
                    break

        last_err = attempts_log[-1]["message"] if attempts_log else "No adapters available."
        raise ProviderError("PROVIDER_UNAVAILABLE", f"All eligible models failed: {last_err}")
