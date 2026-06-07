from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    app_name: str = "AURORA PRISM"
    environment: str = "local"
    api_v1_prefix: str = "/api"
    database_url: str = Field(
        default="postgresql+asyncpg://aurora:aurora@postgres:5432/aurora_prism"
    )
    frontend_origin: str = "http://localhost:6173"
    storage_root: Path = Path("./storage")
    ai_provider: str = Field(default="azure_openai", validation_alias=AliasChoices("AI_PROVIDER", "OPENAI_PROVIDER"))
    ollama_base_url: str = Field(default="http://localhost:11434", validation_alias=AliasChoices("OLLAMA_BASE_URL", "OLLAMA_HOST"))
    ollama_model: str = Field(default="llama3.2", validation_alias="OLLAMA_MODEL")
    openai_api_key: str | None = None
    openai_model: str | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_api_key: str | None = None
    azure_openai_api_version: str | None = "2025-03-01-preview"
    azure_openai_chat_deployment: str | None = None
    azure_openai_transcription_deployment: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT",
            "AZURE_OPENAI_AUDIO_DEPLOYMENT",
            "AZURE_OPENAI_WHISPER_DEPLOYMENT",
        ),
    )
    azure_api_base: str | None = None
    azure_api_key: str | None = None
    azure_api_version: str | None = None
    azure_deployment: str | None = None
    langfuse_enabled: bool = False
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_environment: str | None = None
    langfuse_release: str | None = "aurora-prism-mvp"
    langfuse_capture_llm_io: bool = True
    langfuse_max_llm_io_chars: int = 250000
    transcription_provider: str = "whisperx"  # "whisper_api" | "whisperx"
    whisperx_model: str = "base"
    whisperx_device: str = "cpu"
    whisperx_compute_type: str = "int8"
    whisperx_language: str = "en"
    whisperx_batch_size: int = 4
    whisperx_diarize: bool = False
    whisperx_diarize_model: str = "pyannote/speaker-diarization-3.1"
    huggingface_token: str | None = None
    llm_analysis_parallelism: int = 4
    openai_responses_timeout_seconds: int = 180
    youtube_api_key: str | None = None
    youtube_region_code: str = "US"
    youtube_relevance_language: str = "en"
    youtube_search_days: int = 90
    youtube_request_timeout_seconds: int = 15
    log_level: str = "INFO"
    log_to_file: bool = True
    log_file: Path | None = None
    auth_enabled: bool = True
    auth_username: str = "admin"
    auth_password: str = "aurora-admin"
    auth_display_name: str = "AURORA Operator"
    auth_session_secret: str = "aurora-prism-local-session-secret"
    auth_token_ttl_minutes: int = 480

    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("ai_provider")
    @classmethod
    def normalize_ai_provider(cls, value: str) -> str:
        normalized = value.strip().lower().replace("-", "_")
        if normalized in {"azure", "azure_openai"}:
            return "azure_openai"
        if normalized == "openai":
            return "openai"
        if normalized == "ollama":
            return "ollama"
        return "azure_openai"

    @field_validator("storage_root")
    @classmethod
    def resolve_storage_root(cls, value: Path) -> Path:
        if value.is_absolute():
            return value
        return PROJECT_ROOT / value

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized in {"TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"}:
            return normalized
        return "INFO"

    @field_validator("log_file", mode="before")
    @classmethod
    def normalize_log_file(cls, value: object) -> object:
        if value is None or str(value).strip() == "":
            return None
        return value

    @field_validator("auth_session_secret")
    @classmethod
    def normalize_auth_session_secret(cls, value: str) -> str:
        normalized = value.strip()
        return normalized or "aurora-prism-local-session-secret"

    @field_validator("auth_token_ttl_minutes")
    @classmethod
    def normalize_auth_token_ttl_minutes(cls, value: int) -> int:
        return max(5, value)

    @field_validator("langfuse_max_llm_io_chars")
    @classmethod
    def normalize_langfuse_max_llm_io_chars(cls, value: int) -> int:
        return max(1000, value)

    @field_validator("llm_analysis_parallelism")
    @classmethod
    def normalize_llm_analysis_parallelism(cls, value: int) -> int:
        return max(1, min(16, value))

    @field_validator("openai_responses_timeout_seconds")
    @classmethod
    def normalize_openai_responses_timeout_seconds(cls, value: int) -> int:
        return max(30, min(600, value))

    @field_validator("youtube_region_code")
    @classmethod
    def normalize_youtube_region_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        return normalized[:2] or "US"

    @field_validator("youtube_relevance_language")
    @classmethod
    def normalize_youtube_relevance_language(cls, value: str) -> str:
        normalized = value.strip().lower()
        return normalized[:8] or "en"

    @field_validator("youtube_search_days")
    @classmethod
    def normalize_youtube_search_days(cls, value: int) -> int:
        return max(1, min(730, value))

    @field_validator("youtube_request_timeout_seconds")
    @classmethod
    def normalize_youtube_request_timeout_seconds(cls, value: int) -> int:
        return max(5, min(60, value))

    @property
    def uploads_dir(self) -> Path:
        return self.storage_root / "uploads"

    @property
    def exports_dir(self) -> Path:
        return self.storage_root / "exports"

    @property
    def ai_provider_options(self) -> list[str]:
        return ["azure_openai", "openai", "ollama"]

    @property
    def resolved_azure_openai_endpoint(self) -> str | None:
        return self.azure_openai_endpoint or self.azure_api_base

    @property
    def resolved_azure_openai_api_key(self) -> str | None:
        return self.azure_openai_api_key or self.azure_api_key

    @property
    def resolved_azure_openai_api_version(self) -> str:
        return self.azure_openai_api_version or self.azure_api_version or "2025-03-01-preview"

    @property
    def resolved_azure_openai_chat_deployment(self) -> str | None:
        return self.azure_openai_chat_deployment or self.azure_deployment

    @property
    def resolved_azure_openai_transcription_deployment(self) -> str | None:
        return self.azure_openai_transcription_deployment

    @property
    def langfuse_configured(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key and self.langfuse_base_url)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    return settings
