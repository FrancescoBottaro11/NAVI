"""L'interfaccia del modello, uguale a quella di Toof: `complete_with_tools` riceve prompt, ingresso e strumenti e risponde con le chiamate
da fare oppure con la risposta finale. Dietro può esserci il cervello locale (senza chiavi) o un modello vero."""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from app.config import MODI, impostazioni
from app.errors import ErroreModello


class OperazioneNonEseguita(BaseModel):
    """Qualcosa che la persona ha chiesto e che non è stato fatto perché mancava un dato."""

    tipo: str
    manca: str


class RispostaNavi(BaseModel):
    """La risposta finale. Gli esiti delle azioni e le schede li aggiunge il server dagli strumenti, non il modello."""

    testo: str
    # Frasi brevi con cui la persona può continuare, scritte come le direbbe lei
    seguiti: list[str] = Field(default_factory=list)
    operazioni_non_eseguite: list[OperazioneNonEseguita] = Field(default_factory=list)
    # Solo per il cervello locale: ciò che deve ricordare al messaggio dopo (l'offerta fatta, l'argomento). Un modello vero lo lascia vuoto.
    memoria: dict | None = None


@dataclass
class ChiamataStrumento:
    id: str
    nome: str
    argomenti: dict


@dataclass
class PassoAgente:
    """Un giro del modello: o chiede strumenti (`chiamate`) o dà la risposta finale (`risposta`)."""

    chiamate: list[ChiamataStrumento] = field(default_factory=list)
    risposta: RispostaNavi | None = None
    # elementi grezzi del fornitore da rimandare nel giro dopo (il server non li interpreta)
    grezzo: list = field(default_factory=list)


class LLM:
    nome = "?"
    # Vero per il cervello locale, che compone le frasi dai risultati degli strumenti: i controlli sui numeri inventati non servono
    scrive_dai_risultati = False

    def complete_with_tools(
        self, *, system: str, input_items: list, strumenti: list[dict], timeout: float = 40.0, solo_risposta: bool = False
    ) -> PassoAgente:
        """`input_items` accumula il messaggio (`{"tipo": "utente", "testo": …}`), il `grezzo` dei giri precedenti e i risultati
        degli strumenti (`{"tipo": "risultato", "id": …, "output": …}`)."""
        raise NotImplementedError


_forzato: LLM | None = None


def forza(llm: LLM | None) -> None:
    """Per i test: un modello con le risposte già scritte."""
    global _forzato
    _forzato = llm


def modalita() -> str:
    m = (impostazioni().provider_mode or "locale").strip().lower()
    return m if m in MODI else "locale"


def get_llm() -> LLM:
    if _forzato is not None:
        return _forzato
    imp, m = impostazioni(), modalita()
    if m == "openai":
        from app.motore.llm_openai import OpenAILLM

        return OpenAILLM(imp.openai_api_key, imp.openai_model, imp.openai_base_url or None)
    if m == "anthropic":
        from app.motore.llm_anthropic import AnthropicLLM

        return AnthropicLLM(imp.anthropic_api_key, imp.anthropic_model)
    from app.cervello.modello import CervelloLocale

    return CervelloLocale()


def non_configurato(causa: str) -> ErroreModello:
    return ErroreModello(503, "modello_non_configurato",
                         "Il modello scelto non ha ancora la sua chiave. Mettila in backend/.env, oppure torna a PROVIDER_MODE=locale.", causa)
