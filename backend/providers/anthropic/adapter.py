"""Anthropic Claude Messages API native REST adapter."""

from __future__ import annotations

import time

import httpx

from backend.providers.base import (
    ModelDescriptor,
    ModelProvider,
    NormalizedRequest,
    NormalizedResponse,
    ProviderError,
)


class AnthropicProvider(ModelProvider):
    """Calls Anthropic Messages REST API via httpx."""

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-api-key": self.api_key or "",
            "anthropic-version": "2023-06-01",
        }

    async def test_connection(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "Missing ANTHROPIC_API_KEY credential."
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
            if resp.status_code == 200:
                count = len(resp.json().get("data", []))
                return True, f"Connected ({count} models listed)."
            return False, f"Anthropic error ({resp.status_code}): {resp.text[:300]}"
        except Exception as exc:
            return False, f"Connection failed: {exc}"

    async def discover_models(self) -> list[ModelDescriptor]:
        if not self.api_key:
            raise ProviderError("PROVIDER_AUTH_FAILED", "Missing ANTHROPIC_API_KEY credential.")
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(f"{self.base_url}/models", headers=self._headers())
        if resp.status_code != 200:
            raise ProviderError(
                "PROVIDER_AUTH_FAILED" if resp.status_code in (401, 403) else "PROVIDER_ERROR",
                resp.text[:300],
                retryable=resp.status_code >= 500 or resp.status_code == 429,
                status_code=resp.status_code,
            )
        return [
            ModelDescriptor(
                model_key=str(m["id"]),
                display_name=str(m.get("display_name") or m["id"]),
                context_window=200000,
                max_output_tokens=8192,
                modalities_in=["text", "image"],
                supports_tools=True,
                supports_streaming=True,
                is_reasoning=True,
                is_coding=True,
            )
            for m in resp.json().get("data", [])
            if m.get("id")
        ]

    async def generate(self, request: NormalizedRequest) -> NormalizedResponse:
        if not self.api_key:
            raise ProviderError("PROVIDER_AUTH_FAILED", "Missing ANTHROPIC_API_KEY credential.")
        system_txt = "\n".join(m.content for m in request.messages if m.role == "system")
        msgs = [
            {"role": "assistant" if m.role == "assistant" else "user", "content": m.content}
            for m in request.messages
            if m.role != "system"
        ]
        body: dict[str, object] = {
            "model": request.model_key,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "messages": msgs,
        }
        if system_txt:
            body["system"] = system_txt
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                resp = await client.post(
                    f"{self.base_url}/messages", headers=self._headers(), json=body
                )
        except httpx.TimeoutException as exc:
            raise ProviderError("TIMEOUT", str(exc), retryable=True) from exc
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", str(exc), retryable=True) from exc
        latency_ms = int((time.monotonic() - start) * 1000)
        if resp.status_code != 200:
            raise ProviderError(
                "PROVIDER_RATE_LIMITED"
                if resp.status_code == 429
                else (
                    "PROVIDER_AUTH_FAILED" if resp.status_code in (401, 403) else "PROVIDER_ERROR"
                ),
                resp.text[:300],
                retryable=resp.status_code == 429 or resp.status_code >= 500,
                status_code=resp.status_code,
            )
        data = resp.json()
        content = "".join(
            str(b.get("text", "")) for b in data.get("content", []) if b.get("type") == "text"
        )
        usage = data.get("usage") or {}
        return NormalizedResponse(
            content=content,
            model_key=str(data.get("model") or request.model_key),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            latency_ms=latency_ms,
            raw_meta={"provider_type": "anthropic"},
        )
