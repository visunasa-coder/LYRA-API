from lyra_api.config import Settings
from lyra_api.providers.base import ModelProvider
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
                base_url=settings.openai_compatible_base_url,
                api_key=api_key,
                default_model=settings.openai_compatible_model,
                timeout_seconds=settings.provider_timeout_seconds,
            ),
        ]
        self.providers = {provider.name: provider for provider in providers}
        self.default_provider = settings.default_provider

    def get(self, name: str | None = None) -> ModelProvider:
        provider_name = (name or self.default_provider).lower()
        provider = self.providers.get(provider_name)
        if provider is None:
            raise KeyError(f"Unknown provider: {provider_name}")
        if not provider.available:
            raise RuntimeError(f"Provider is unavailable: {provider_name}")
        return provider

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
                    else "Hosted or local OpenAI-compatible model endpoint."
                ),
            )
            for name, provider in self.providers.items()
        ]

    async def close(self) -> None:
        for provider in self.providers.values():
            await provider.close()
