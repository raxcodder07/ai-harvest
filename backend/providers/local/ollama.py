"""Local Ollama adapter with hardware RAM guard and explicit model unload."""

from __future__ import annotations

import time

import httpx
import psutil

from backend.providers.base import (
    ModelDescriptor,
    ModelProvider,
    NormalizedRequest,
    NormalizedResponse,
    ProviderError,
)


class OllamaProvider(ModelProvider):
    """Connects to a local or remote Ollama HTTP daemon with lazy RAM checks."""

    def __init__(
        self,
        *,
        provider_type: str = "ollama",
        base_url: str = "http://127.0.0.1:11434",
        api_key: str | None = None,
        timeout_s: float = 120.0,
        min_free_ram_mib: int = 900,
    ) -> None:
        super().__init__(
            provider_type=provider_type,
            base_url=base_url,
            api_key=api_key,
            timeout_s=timeout_s,
        )
        self.min_free_ram_mib = min_free_ram_mib

    async def test_connection(self) -> tuple[bool, str]:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
            if resp.status_code == 200:
                models = resp.json().get("models", [])
                return True, f"Ollama online ({len(models)} local models)."
            return False, f"Ollama HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            return False, f"Ollama daemon unreachable at {self.base_url}: {exc}"

    async def discover_models(self) -> list[ModelDescriptor]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
        except Exception as exc:
            raise ProviderError(
                "PROVIDER_UNAVAILABLE", f"Ollama offline: {exc}", retryable=True
            ) from exc
        if resp.status_code != 200:
            raise ProviderError("PROVIDER_ERROR", resp.text[:200])
        out: list[ModelDescriptor] = []
        for m in resp.json().get("models", []):
            name = str(m.get("name", ""))
            size_bytes = int(m.get("size") or 0)
            est_ram_mib = max(256, int(size_bytes / (1024 * 1024) * 1.25)) if size_bytes else 1100
            out.append(
                ModelDescriptor(
                    model_key=name,
                    display_name=name,
                    context_window=8192,
                    modalities_in=["text"],
                    supports_tools="qwen" in name.lower() or "llama" in name.lower(),
                    supports_streaming=True,
                    is_coding="code" in name.lower() or "qwen" in name.lower(),
                    estimated_ram_mib=est_ram_mib,
                    metadata={"size_bytes": size_bytes, "details": m.get("details", {})},
                )
            )
        return out

    async def generate(self, request: NormalizedRequest) -> NormalizedResponse:
        avail_mib = psutil.virtual_memory().available / (1024 * 1024)
        if avail_mib < self.min_free_ram_mib:
            raise ProviderError(
                "RESOURCE_EXHAUSTED",
                (
                    f"Only {avail_mib:.0f} MiB RAM available; "
                    f"need >= {self.min_free_ram_mib} MiB to run local model safely."
                ),
                retryable=False,
            )
        body = {
            "model": request.model_key,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
            "options": {"temperature": request.temperature, "num_predict": request.max_tokens},
            "keep_alive": "60s",
        }
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError("TIMEOUT", str(exc), retryable=True) from exc
        except Exception as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", str(exc), retryable=True) from exc
        latency_ms = int((time.monotonic() - start) * 1000)
        if resp.status_code != 200:
            raise ProviderError("PROVIDER_ERROR", resp.text[:300], status_code=resp.status_code)
        data = resp.json()
        msg = data.get("message") or {}
        return NormalizedResponse(
            content=str(msg.get("content") or ""),
            model_key=str(data.get("model") or request.model_key),
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
            latency_ms=latency_ms,
            raw_meta={"provider_type": "ollama"},
        )

    async def unload_model(self, model_key: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{self.base_url}/api/generate",
                    json={"model": model_key, "keep_alive": 0, "prompt": ""},
                )
            return resp.status_code == 200
        except Exception:
            return False
