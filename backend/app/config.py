"""Server settings, read from the environment and from `backend/.env` (never committed).

The Italian names used before the English migration are still accepted, so existing `.env` files keep working."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_ROOT / "data"

MODES = ("local", "openai", "anthropic")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True, populate_by_name=True)

    # `local` = NAVI's own brain, no keys; `openai` and `anthropic` use a hosted model with its key
    provider_mode: str = "local"
    openai_api_key: str = ""
    openai_model: str = "gpt-5.1"
    openai_base_url: str = ""
    # auto = Responses API on OpenAI, Chat Completions on a custom address (Ollama, vLLM, LiteLLM)
    openai_api_style: str = "auto"
    # Empty = on, except for Haiku models
    anthropic_use_fallback: bool | None = None
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-6"

    # For a shared demonstration: visitors can look and ask, not change anything
    demo_readonly: bool = Field(default=False, validation_alias=AliasChoices("navi_demo_readonly", "demo_readonly"))
    database_url: str = ""
    inbox_dir: str = Field(default="", validation_alias=AliasChoices("inbox_dir", "cartella_in_arrivo"))
    watch_inbox: bool = Field(default=True, validation_alias=AliasChoices("watch_inbox", "osserva_cartella"))
    timezone: str = Field(default="UTC", validation_alias=AliasChoices("timezone", "fuso"))
    # Demo data on first start, when the database is empty
    load_demo: bool = Field(default=True, validation_alias=AliasChoices("load_demo", "carica_demo"))

    @field_validator("provider_mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        v = (v or "local").strip().lower()
        v = "local" if v == "locale" else v
        return v if v in MODES else "local"

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(DATA_DIR / 'navi.db').as_posix()}"

    @property
    def inbox(self) -> Path:
        if self.inbox_dir:
            return Path(self.inbox_dir)
        legacy = DATA_DIR / "in_arrivo"
        return legacy if legacy.is_dir() else DATA_DIR / "inbox"


@lru_cache
def settings() -> Settings:
    return Settings()
