"""Impostazioni del server. Si leggono dall'ambiente e da `backend/.env` (che non va mai in git)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

RADICE_BACKEND = Path(__file__).resolve().parent.parent
CARTELLA_DATI = RADICE_BACKEND / "data"

MODI = ("locale", "openai", "anthropic")


class Impostazioni(BaseSettings):
    model_config = SettingsConfigDict(env_file=RADICE_BACKEND / ".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    # `locale` = il cervello di Navi senza chiavi; `openai` e `anthropic` usano un modello vero con la sua chiave
    provider_mode: str = "locale"
    openai_api_key: str = ""
    openai_model: str = "gpt-5.1"
    openai_base_url: str = ""
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-6"

    database_url: str = ""
    cartella_in_arrivo: str = ""
    osserva_cartella: bool = True
    fuso: str = "Europe/Rome"
    # Dati dimostrativi al primo avvio, se il database è vuoto
    carica_demo: bool = True

    @property
    def url_database(self) -> str:
        return self.database_url or f"sqlite:///{(CARTELLA_DATI / 'navi.db').as_posix()}"

    @property
    def in_arrivo(self) -> Path:
        return Path(self.cartella_in_arrivo) if self.cartella_in_arrivo else CARTELLA_DATI / "in_arrivo"


@lru_cache
def impostazioni() -> Impostazioni:
    return Impostazioni()
