"""Google Gemini native REST adapter."""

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


class GeminiProvider(ModelProvider):
    """Calls Google Generative Language API directly via httpx."""

    async def test_connection(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "Missing GEMINI_API_KEY credential."
        url = f"{self.base_url}/models?key={self.api_key}"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url)
            if resp.status_code == 200:
                models = resp.json().get("models", [])
                return True, f"Connected ({len(models)} models listed)."
            return False, f"Gemini error ({resp.status_code}): {resp.text[:300]}"
        except Exception as exc:
            return False, f"Connection failed: {exc}"

    async def discover_models(self) -> list[ModelDescriptor]:
        if not self.api_key:
            raise ProviderError("PROVIDER_AUTH_FAILED", "Missing GEMINI_API_KEY credential.")
        url = f"{self.base_url}/models?key={self.api_key}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            raise ProviderError(
                "PROVIDER_AUTH_FAILED" if resp.status_code in (401, 403) else "PROVIDER_ERROR",
                resp.text[:300],
                retryable=resp.status_code >= 500 or resp.status_code == 429,
                status_code=resp.status_code,
            )
        out: list[ModelDescriptor] = []
        for m in resp.json().get("models", []):
            name = str(m.get("name", "")).removeprefix("models/")
            if not name or "generateContent" not in m.get("supportedGenerationMethods", []):
                continue
            out.append(
                ModelDescriptor(
                    model_key=name,
                    display_name=str(m.get("displayName") or name),
                    context_window=int(m.get("inputTokenLimit") or 32768),
                    max_output_tokens=int(m.get("outputTokenLimit") or 8192),
                    modalities_in=["text", "image"],
                    supports_tools=True,
                    supports_streaming=True,
                    supports_structured=True,
                    is_reasoning="pro" in name or "thinking" in name,
                    is_coding=True,
                )
            )
        return out

    async def generate(self, request: NormalizedRequest) -> NormalizedResponse:
        if not self.api_key:
            raise ProviderError("PROVIDER_AUTH_FAILED", "Missing GEMINI_API_KEY credential.")
        contents = []
        system_parts = []
        for m in request.messages:
            if m.role == "system":
                system_parts.append({"text": m.content})
            else:
                role = "model" if m.role == "assistant" else "user"
                contents.append({"role": role, "parts": [{"text": m.content}]})
        body: dict[str, object] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        if system_parts:
            body["systemInstruction"] = {"parts": system_parts}
        url = f"{self.base_url}/models/{request.model_key}:generateContent?key={self.api_key}"
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                resp = await client.post(url, json=body)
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
        candidates = data.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(str(p.get("text", "")) for p in parts)
        usage = data.get("usageMetadata") or {}
        return NormalizedResponse(
            content=text,
            model_key=request.model_key,
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int(usage.get("candidatesTokenCount") or 0),
            latency_ms=latency_ms,
            raw_meta={"provider_type": "gemini"},
        )
