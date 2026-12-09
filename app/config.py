from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _default_data_dir() -> Path:
    if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return Path("/tmp/sentinel-data")
    return _PROJECT_ROOT / "data"


def _default_max_file_mb() -> int:
    if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return 4
    return 20


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="RAG_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Sentinel RAG"
    data_dir: Path = Field(default_factory=_default_data_dir)
    labs_dir: Path = Field(default_factory=lambda: _PROJECT_ROOT / "labs")
    enable_labs: bool = True

    # Storage backend: auto | sqlite | supabase
    storage_backend: str = "auto"
    supabase_url: str = ""
    supabase_key: str = ""

    # LLM provider: auto, groq, gemini, openai, ollama, or none
    llm_provider: str = "auto"
    cloud_model: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"

    ollama_url: str = "http://127.0.0.1:11434"
    chat_model: str = "qwen2.5:7b"
    embed_model: str = "nomic-embed-text"
    embedding_provider: str = "ollama"
    chunk_size: int = Field(default=1400, ge=500, le=5000)
    chunk_overlap: int = Field(default=220, ge=0, le=1000)
    max_file_mb: int = Field(default_factory=_default_max_file_mb, ge=1, le=200)
    default_top_k: int = Field(default=5, ge=1, le=10)
    max_top_k: int = Field(default=10, ge=1, le=20)
    temperature: float = Field(default=0.15, ge=0, le=1)
    request_timeout: float = Field(default=90, ge=5, le=600)

    @field_validator("storage_backend")
    @classmethod
    def validate_storage_backend(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in {"auto", "sqlite", "supabase"}:
            raise ValueError("storage_backend must be auto, sqlite, or supabase")
        return value

    @field_validator("llm_provider")
    @classmethod
    def validate_llm_provider(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in {"auto", "groq", "gemini", "openai", "ollama", "none"}:
            raise ValueError("llm_provider must be auto, groq, gemini, openai, ollama, or none")
        return value

    @field_validator("embedding_provider")
    @classmethod
    def validate_provider(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in {"ollama", "tfidf"}:
            raise ValueError("embedding_provider must be 'ollama' or 'tfidf'")
        return value

    @field_validator("ollama_url", "openai_base_url")
    @classmethod
    def clean_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("URL must use http or https")
        return value.rstrip("/")

    def model_post_init(self, __context: object) -> None:
        # Allow standard non-prefixed env vars as convenient fallbacks on cloud hosts.
        if not self.supabase_url:
            self.supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
        if not self.supabase_key:
            self.supabase_key = (
                os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
                or os.environ.get("SUPABASE_KEY", "").strip()
                or os.environ.get("SUPABASE_ANON_KEY", "").strip()
            )
        if not self.groq_api_key:
            self.groq_api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not self.gemini_api_key:
            self.gemini_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not self.openai_api_key:
            self.openai_api_key = os.environ.get("OPENAI_API_KEY", "").strip()

    @property
    def resolved_storage_backend(self) -> str:
        if self.storage_backend != "auto":
            return self.storage_backend
        if self.supabase_url and self.supabase_key:
            return "supabase"
        return "sqlite"

    @property
    def resolved_llm_provider(self) -> str:
        if self.llm_provider != "auto":
            return self.llm_provider
        if self.groq_api_key:
            return "groq"
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        if os.environ.get("VERCEL"):
            return "none"
        return "ollama"

    @property
    def active_chat_model(self) -> str:
        provider = self.resolved_llm_provider
        if provider == "groq":
            return self.cloud_model or "llama-3.3-70b-versatile"
        if provider == "gemini":
            return self.cloud_model or "gemini-2.5-flash"
        if provider == "openai":
            return self.cloud_model or "gpt-4o-mini"
        if provider == "ollama":
            return self.chat_model
        return "retrieval-only"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "sentinel.db"

    def ensure_directories(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            # Fallback to /tmp on read-only serverless filesystems.
            self.data_dir = Path("/tmp/sentinel-data")
            self.data_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
