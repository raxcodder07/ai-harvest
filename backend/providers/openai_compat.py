"""OpenAI-compatible HTTP adapter (OpenAI, NVIDIA NIM, DeepSeek, Mistral, llama.cpp, vLLM)."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from backend.providers.base import (
    ModelDescriptor,
    ModelProvider,
    NormalizedRequest,
    NormalizedResponse,
    ProviderError,
)


def _infer_capabilities(model_id: str) -> dict[str, Any]:
    lower = model_id.lower()
    is_non_chat = any(
        t in lower
        for t in (
            "embed",
            "rerank",
            "nvclip",
            "detector",
            "gliner",
            "pii",
            "guard",
            "tts",
            "whisper",
            "calibration",
            "starcoder2-",
        )
    )
    is_reasoning = not is_non_chat and any(
        tok in lower for tok in ("r1", "reason", "thinking", "o1", "o3", "o4", "nemotron", "kimi")
    )
    is_coding = not is_non_chat and any(
        tok in lower for tok in ("code", "coder", "codestral", "qwen", "devstral", "laguna")
    )
    is_vision = any(tok in lower for tok in ("vision", "-vl", "gpt-4o", "pixtral", "vlm", "omni"))
    ctx = (
        131072
        if any(t in lower for t in ("llama-3.1", "llama-3.3", "qwen", "deepseek", "nemotron"))
        else 32768
    )
    return {
        "context_window": ctx,
        "modalities_in": ["text", "image"] if is_vision else ["text"],
        "supports_tools": not is_non_chat,
        "is_reasoning": is_reasoning,
        "is_coding": is_coding,
        "is_non_chat": is_non_chat,
    }


def _map_http_error(status_code: int, text: str) -> ProviderError:
    msg = text[:400]
    if status_code in (401, 403):
        return ProviderError(
            "PROVIDER_AUTH_FAILED",
            f"Authentication failed ({status_code}): {msg}",
            retryable=False,
            status_code=status_code,
        )
    if status_code == 429:
        return ProviderError(
            "PROVIDER_RATE_LIMITED",
            f"Rate limit exceeded (429): {msg}",
            retryable=True,
            status_code=429,
        )
    if status_code >= 500:
        return ProviderError(
            "PROVIDER_UNAVAILABLE",
            f"Provider server error ({status_code}): {msg}",
            retryable=True,
            status_code=status_code,
        )
    return ProviderError(
        "PROVIDER_ERROR",
        f"Provider rejected request ({status_code}): {msg}",
        retryable=False,
        status_code=status_code,
    )


class OpenAICompatibleProvider(ModelProvider):
    """Unified adapter for any OpenAI `/v1/chat/completions` compatible service."""

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def test_connection(self) -> tuple[bool, str]:
        url = f"{self.base_url}/models"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=self._headers())
            if resp.status_code == 200:
                data = resp.json()
                count = len(data.get("data", [])) if isinstance(data, dict) else 0
                return True, f"Connected ({count} models discovered)."
            err = _map_http_error(resp.status_code, resp.text)
            return False, err.message
        except Exception as exc:
            return False, f"Connection failed: {exc}"

    async def discover_models(self) -> list[ModelDescriptor]:
        url = f"{self.base_url}/models"
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(url, headers=self._headers())
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", str(exc), retryable=True) from exc

        if resp.status_code != 200:
            raise _map_http_error(resp.status_code, resp.text)

        payload = resp.json()
        items = payload.get("data", []) if isinstance(payload, dict) else []
        descriptors: list[ModelDescriptor] = []
        for item in items:
            model_id = str(item.get("id", "")).strip()
            if not model_id:
                continue
            caps = _infer_capabilities(model_id)
            descriptors.append(
                ModelDescriptor(
                    model_key=model_id,
                    display_name=model_id,
                    context_window=caps["context_window"],
                    modalities_in=caps["modalities_in"],
                    supports_tools=caps["supports_tools"],
                    supports_streaming=True,
                    supports_structured=True,
                    is_reasoning=caps["is_reasoning"],
                    is_coding=caps["is_coding"],
                    metadata={"non_chat": caps["is_non_chat"]},
                )
            )
        return descriptors

    def _build_body(self, request: NormalizedRequest, *, stream: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model_key,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "stream": stream,
        }
        if request.tools:
            body["tools"] = request.tools
        if request.response_format_json:
            body["response_format"] = {"type": "json_object"}
        return body

    async def generate(self, request: NormalizedRequest) -> NormalizedResponse:
        url = f"{self.base_url}/chat/completions"
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                resp = await client.post(
                    url, headers=self._headers(), json=self._build_body(request, stream=False)
                )
        except httpx.TimeoutException as exc:
            raise ProviderError("TIMEOUT", f"Request timed out: {exc}", retryable=True) from exc
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", str(exc), retryable=True) from exc

        latency_ms = int((time.monotonic() - start) * 1000)
        if resp.status_code != 200:
            raise _map_http_error(resp.status_code, resp.text)

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError("PROVIDER_ERROR", "Empty choices returned by provider.")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        if not content and msg.get("reasoning_content"):
            content = str(msg["reasoning_content"])
        usage = data.get("usage") or {}
        return NormalizedResponse(
            content=str(content),
            model_key=str(data.get("model") or request.model_key),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=latency_ms,
            finish_reason=str(choices[0].get("finish_reason") or "stop"),
            tool_calls=list(msg.get("tool_calls") or []),
            raw_meta={"provider_type": self.provider_type},
        )

    async def stream(self, request: NormalizedRequest) -> AsyncIterator[str]:
        url = f"{self.base_url}/chat/completions"
        try:
            async with (
                httpx.AsyncClient(timeout=self.timeout_s) as client,
                client.stream(
                    "POST",
                    url,
                    headers=self._headers(),
                    json=self._build_body(request, stream=True),
                ) as resp,
            ):
                if resp.status_code != 200:
                    text = (await resp.aread()).decode("utf-8", errors="replace")
                    raise _map_http_error(resp.status_code, text)
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    try:
                        chunk = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if choices:
                        delta = choices[0].get("delta") or {}
                        token = delta.get("content")
                        if token:
                            yield str(token)
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderError("TIMEOUT", str(exc), retryable=True) from exc
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", str(exc), retryable=True) from exc
