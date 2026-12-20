"""Provider adapter factory mapping provider_type -> normalized ModelProvider instance."""

from __future__ import annotations

from backend.config import Settings
from backend.providers.anthropic.adapter import AnthropicProvider
from backend.providers.base import ModelProvider
from backend.providers.gemini.adapter import GeminiProvider
from backend.providers.local.ollama import OllamaProvider
from backend.providers.openai_compat import OpenAICompatibleProvider

DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "nvidia_nim": "https://integrate.api.nvidia.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "anthropic": "https://api.anthropic.com/v1",
    "ollama": "http://127.0.0.1:11434",
    "llama_cpp": "http://127.0.0.1:8080/v1",
    "vllm": "http://127.0.0.1:8001/v1",
    "custom_http": "http://127.0.0.1:8080/v1",
}

PROVIDER_LOCALITY: dict[str, str] = {
    "openai": "cloud",
    "nvidia_nim": "cloud",
    "deepseek": "cloud",
    "mistral": "cloud",
    "gemini": "cloud",
    "anthropic": "cloud",
    "ollama": "local",
    "llama_cpp": "local",
    "vllm": "custom_remote",
    "custom_http": "custom_remote",
}


def build_provider_adapter(
    *,
    provider_type: str,
    base_url: str | None,
    api_key: str | None,
    settings: Settings,
) -> ModelProvider:
    resolved_url = (base_url or DEFAULT_BASE_URLS.get(provider_type, "")).rstrip("/")
    if not resolved_url:
        raise ValueError(f"Base URL required for provider_type '{provider_type}'.")

    if provider_type == "gemini":
        return GeminiProvider(provider_type="gemini", base_url=resolved_url, api_key=api_key)
    if provider_type == "anthropic":
        return AnthropicProvider(provider_type="anthropic", base_url=resolved_url, api_key=api_key)
    if provider_type == "ollama":
        return OllamaProvider(
            provider_type="ollama",
            base_url=resolved_url,
            api_key=api_key,
            min_free_ram_mib=settings.min_free_ram_mib_for_local_model,
        )
    return OpenAICompatibleProvider(
        provider_type=provider_type,
        base_url=resolved_url,
        api_key=api_key,
    )
