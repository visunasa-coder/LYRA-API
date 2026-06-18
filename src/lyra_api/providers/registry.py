from __future__ import annotations

import asyncio
import time

from lyra_api.config import Settings
from lyra_api.providers.base import ModelProvider, ProviderRequest, ProviderResponse
from lyra_api.providers.claude import ClaudeProvider
from lyra_api.providers.echo import EchoProvider
from lyra_api.providers.gemini import GeminiTextProvider
from lyra_api.providers.openai_compatible import OpenAICompatibleProvider
from lyra_api.schemas import ModelInfo
from lyra_api.secret_store import SecretStore


class ProviderRegistry:
    def __init__(self, settings: Settings, gemini_secret_store: SecretStore):
        api_key = (
            settings.openai_compatible_api_key.get_secret_value()
            if settings.openai_compatible_api_key
            else None
        )
        providers: list[ModelProvider] = [
            EchoProvider(),
            GeminiTextProvider(
                gemini_secret_store,
                settings.gemini_text_model,
            ),
            OpenAICompatibleProvider(
                name="openai",
                base_url=settings.openai_compatible_base_url,
                api_key=api_key,
                default_model=settings.openai_compatible_model,
                timeout_seconds=settings.provider_request_timeout_seconds,
            ),
            ClaudeProvider(
                base_url=settings.claude_base_url,
                api_key=(
                    settings.claude_api_key.get_secret_value()
                    if settings.claude_api_key
                    else None
                ),
                default_model=settings.claude_model,
                timeout_seconds=settings.provider_request_timeout_seconds,
            ),
            OpenAICompatibleProvider(
                name="ollama",
                base_url=settings.ollama_base_url,
                api_key=None,
                default_model=settings.ollama_model,
                timeout_seconds=settings.provider_request_timeout_seconds,
            ),
        ]
        self.providers = {provider.name: provider for provider in providers}
        self.default_provider = settings.default_provider
        self.provider_request_timeout_seconds = settings.provider_request_timeout_seconds
        self.provider_chain = [
            item.strip().lower()
            for item in settings.provider_fallbacks.split(",")
            if item.strip()
        ]
        self.retry_attempts = max(1, settings.provider_retry_attempts + 1)
        self.retry_backoff_seconds = max(0.1, settings.provider_retry_backoff_seconds)
        self.circuit_breaker_failures = max(1, settings.provider_circuit_breaker_failures)
        self.circuit_breaker_reset_seconds = max(
            5.0, settings.provider_circuit_breaker_reset_seconds
        )
        self._provider_state: dict[str, dict[str, float | int]] = {
            name: {"failures": 0, "open_until": 0.0}
            for name in self.providers
        }

    def _candidates(self, preferred: str | None = None) -> list[str]:
        ordered: list[str] = []
        for name in [preferred, *self.provider_chain, self.default_provider]:
            if name and name not in ordered:
                ordered.append(name)
        for name in self.providers:
            if name not in ordered:
                ordered.append(name)
        return ordered

    def get(self, name: str | None = None) -> ModelProvider:
        provider_name = (name or self.default_provider).lower()
        provider = self.providers.get(provider_name)
        if provider is None:
            raise KeyError(f"Unknown provider: {provider_name}")
        if not provider.available:
            raise RuntimeError(f"Provider is unavailable: {provider_name}")
        return provider

    def _skip_provider(self, name: str) -> bool:
        state = self._provider_state[name]
        return float(state["open_until"]) > time.monotonic()

    def _record_failure(self, name: str) -> None:
        state = self._provider_state[name]
        state["failures"] = int(state["failures"]) + 1
        if int(state["failures"]) >= self.circuit_breaker_failures:
            state["open_until"] = time.monotonic() + self.circuit_breaker_reset_seconds
            state["failures"] = 0

    def _record_success(self, name: str) -> None:
        state = self._provider_state[name]
        state["failures"] = 0
        state["open_until"] = 0.0

    def _is_retryable(self, error: Exception) -> bool:
        message = str(error).lower()
        return any(
            marker in message
            for marker in (
                "timeout",
                "timed out",
                "quota",
                "rate limit",
                "busy",
                "unavailable",
                "temporarily",
                "503",
                "429",
                "502",
            )
        )

    async def complete(
        self,
        request: ProviderRequest,
        *,
        preferred: str | None = None,
        provider_order: list[str] | None = None,
    ) -> ProviderResponse:
        last_error: Exception | None = None
        attempted_errors: list[str] = []
        candidates = (
            [name.strip().lower() for name in provider_order if name.strip()]
            if provider_order is not None
            else self._candidates(preferred)
        )
        for provider_name in candidates:
            provider = self.providers.get(provider_name)
            if provider is None or not provider.available or self._skip_provider(provider_name):
                continue
            for attempt in range(self.retry_attempts):
                try:
                    response = await asyncio.wait_for(
                        provider.complete(request),
                        timeout=self.provider_request_timeout_seconds,
                    )
                    self._record_success(provider_name)
                    return response
                except Exception as error:  # noqa: BLE001
                    last_error = error
                    attempted_errors.append(f"{provider_name}: {error}")
                    self._record_failure(provider_name)
                    if attempt < self.retry_attempts - 1 and self._is_retryable(error):
                        await asyncio.sleep(
                            self.retry_backoff_seconds * (2**attempt)
                        )
                        continue
                    break
        if last_error is None:
            requested = ", ".join(candidates) or "none"
            raise RuntimeError(
                f"No requested providers are currently configured: {requested}."
            )
        raise RuntimeError(
            "All requested providers failed: " + "; ".join(attempted_errors)
        ) from last_error

    def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo(
                id=(
                    "lyra-echo"
                    if name == "echo"
                    else provider.default_model
                    if name == "gemini"
                    else getattr(provider, "default_model", None)
                    or "not-configured"
                ),
                provider=name,
                available=provider.available,
                description=(
                    "Development response provider; no external model call."
                    if name == "echo"
                    else (
                        "Gemini text reasoning provider; it does not generate "
                        "or recognize speech."
                    )
                    if name == "gemini"
                    else (
                        "Hosted OpenAI-compatible model endpoint."
                        if name == "openai"
                        else "Claude Messages API provider."
                        if name == "claude"
                        else "Local or self-hosted OpenAI-compatible endpoint."
                    )
                ),
            )
            for name, provider in self.providers.items()
        ]

    async def close(self) -> None:
        for provider in self.providers.values():
            await provider.close()
