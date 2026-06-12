from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LYRA_",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "LYRA API"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    database_path: Path = Path("./data/lyra.db")
    gemini_secret_path: Path = Path("./data/gemini-key.dpapi")
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    gemini_text_model: str = "gemini-3-flash-preview"
    voice_url: str = "http://127.0.0.1:8001"
    voice_project_path: Path = Path("../LYRA-VOICE")
    voice_auto_start: bool = True
    voice_timeout_seconds: float = 120.0
    max_audio_bytes: int = 15 * 1024 * 1024

    bootstrap_admin_token: SecretStr | None = None
    key_hash_secret: SecretStr = SecretStr("local-development-only-change-me")

    default_provider: str = "echo"
    openai_compatible_base_url: str | None = None
    openai_compatible_api_key: SecretStr | None = None
    openai_compatible_model: str | None = None
    provider_timeout_seconds: float = 60.0

    whatsapp_tenant_name: str = "LYRA Personal"
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_access_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_graph_version: str | None = None

    rate_limit_per_minute: int = 60
    max_knowledge_results: int = 5
    max_document_characters: int = 250_000
    allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    @field_validator("environment")
    @classmethod
    def normalize_environment(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("default_provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("voice_url")
    @classmethod
    def normalize_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @field_validator("whatsapp_phone_number_id", "whatsapp_graph_version")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        clean_value = (value or "").strip()
        return clean_value or None

    def validate_runtime(self) -> None:
        if self.environment == "production":
            if self.bootstrap_admin_token is None:
                raise RuntimeError(
                    "LYRA_BOOTSTRAP_ADMIN_TOKEN is required in production."
                )
            if (
                self.key_hash_secret.get_secret_value()
                == "local-development-only-change-me"
            ):
                raise RuntimeError(
                    "LYRA_KEY_HASH_SECRET must be changed in production."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
