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
    healthos_database_url: str | None = None
    healthos_jwt_secret: SecretStr | None = None
    healthos_access_token_minutes: int = 480
    healthos_encryption_key: SecretStr | None = None
    log_file: Path = Path("./data/lyra-api.log")
    gemini_secret_path: Path = Path("./data/gemini-key.dpapi")
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    gemini_text_model: str = "gemini-3-flash-preview"
    openai_base_url: str | None = None
    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    claude_base_url: str = "https://api.anthropic.com/v1"
    claude_api_key: SecretStr | None = None
    claude_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    provider_fallbacks: str = "gemini,openai,claude,ollama,echo"
    provider_request_timeout_seconds: float = 30.0
    provider_retry_attempts: int = 2
    provider_retry_backoff_seconds: float = 0.5
    provider_circuit_breaker_failures: int = 3
    provider_circuit_breaker_reset_seconds: float = 30.0
    voice_url: str = "http://127.0.0.1:8001"
    voice_project_path: Path = Path("../LYRA-VOICE")
    voice_auto_start: bool = True
    voice_timeout_seconds: float = 120.0
    max_audio_bytes: int = 15 * 1024 * 1024
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"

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
    rate_limit_per_session_per_minute: int = 30
    max_knowledge_results: int = 5
    max_document_characters: int = 250_000
    data_retention_days: int = 30
    privacy_mode: bool = False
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

    @field_validator("provider_fallbacks")
    @classmethod
    def normalize_provider_fallbacks(cls, value: str) -> str:
        return ",".join(
            item.strip().lower()
            for item in str(value).split(",")
            if item.strip()
        )

    @field_validator("voice_url")
    @classmethod
    def normalize_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @field_validator("whatsapp_phone_number_id", "whatsapp_graph_version")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        clean_value = (value or "").strip()
        return clean_value or None

    @field_validator("healthos_database_url")
    @classmethod
    def normalize_optional_database_url(cls, value: str | None) -> str | None:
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
            if self.privacy_mode and self.provider_fallbacks == "echo":
                raise RuntimeError(
                    "Privacy mode requires a local or external provider configuration."
                )
            if self.healthos_jwt_secret is None:
                raise RuntimeError(
                    "LYRA_HEALTHOS_JWT_SECRET is required in production."
                )
            if self.healthos_encryption_key is None:
                raise RuntimeError(
                    "LYRA_HEALTHOS_ENCRYPTION_KEY is required in production."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
