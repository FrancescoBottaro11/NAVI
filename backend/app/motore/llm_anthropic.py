"""Claude dietro all'interfaccia di Navi. Il ciclo degli strumenti resta in `agente.py`, perché lì stanno conferme e registro."""

from __future__ import annotations

import json

import anthropic

from app.motore import traccia
from app.motore.llm import LLM, ChiamataStrumento, PassoAgente, non_configurato
from app.motore.llm_comune import SCHEMA_RISPOSTA, errore, leggi_risposta

# Se un controllo di sicurezza ferma la richiesta, il server la ripassa da solo a un altro modello Claude
BETA_RISERVA = "server-side-fallback-2026-07-01"


def _messaggi(items: list) -> list[dict]:
    fuori: list[dict] = []
    for x in items:
        if "tipo" not in x:  # il `grezzo` di un giro prima: si rimanda identico, ragionamento compreso
            fuori.append(x)
        elif x["tipo"] == "risultato":
            blocco = {"type": "tool_result", "tool_use_id": x["id"], "content": x["output"]}
            if fuori and fuori[-1]["role"] == "user" and isinstance(fuori[-1]["content"], list):
                fuori[-1]["content"].append(blocco)  # tutti i risultati di un giro in un messaggio solo
            else:
                fuori.append({"role": "user", "content": [blocco]})
        elif x["tipo"] == "modello":
            fuori.append({"role": "assistant", "content": x["testo"]})
        elif fuori and fuori[-1]["role"] == "user" and isinstance(fuori[-1]["content"], list):
            fuori[-1]["content"].append({"type": "text", "text": x["testo"]})
        else:
            fuori.append({"role": "user", "content": x["testo"]})
    return fuori


class AnthropicLLM(LLM):
    def __init__(self, chiave: str, modello: str, http_client=None) -> None:
        if not chiave:
            raise non_configurato("ANTHROPIC_API_KEY mancante")
        self.nome = modello
        # I nuovi tentativi li fa `agente.py`, che conosce il tempo rimasto del turno
        self._client = anthropic.Anthropic(api_key=chiave, max_retries=0, **({"http_client": http_client} if http_client else {}))

    def complete_with_tools(self, *, system: str, input_items: list, strumenti: list[dict], timeout: float = 40.0, solo_risposta: bool = False) -> PassoAgente:
        riserva = {} if "haiku" in self.nome else {"betas": [BETA_RISERVA], "fallbacks": "default"}
        try:
            r = self._client.beta.messages.create(
                model=self.nome, max_tokens=8000, timeout=timeout,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                tools=[{"name": s["name"], "description": s["description"], "input_schema": s["parameters"]} for s in strumenti],
                tool_choice={"type": "none" if solo_risposta else "auto"},
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA_RISPOSTA}},
                messages=_messaggi(input_items), **riserva,
            )
        except anthropic.APITimeoutError as exc:
            raise errore("tempo_scaduto", type(exc).__name__) from None
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise errore("chiave_non_valida", type(exc).__name__) from None
        except anthropic.NotFoundError as exc:
            raise errore("modello_non_trovato", type(exc).__name__) from None
        except anthropic.RateLimitError as exc:
            raise errore("limite_richieste", type(exc).__name__) from None
        except anthropic.APIStatusError as exc:
            raise errore("sovraccarico" if exc.status_code >= 500 else "richiesta_rifiutata", f"HTTP {exc.status_code}") from None
        except anthropic.APIConnectionError as exc:
            raise errore("rete", type(exc).__name__) from None
        traccia.registra_uso(r.usage.input_tokens, r.usage.output_tokens)
        if r.stop_reason == "refusal":
            raise errore("rifiuto", "refusal")
        grezzo = [{"role": "assistant", "content": [b.model_dump(mode="json", exclude_none=True) for b in r.content]}]
        if r.stop_reason == "tool_use":
            chiamate = [ChiamataStrumento(b.id, b.name, b.input if isinstance(b.input, dict) else json.loads(b.input)) for b in r.content if b.type == "tool_use"]
            return PassoAgente(chiamate=chiamate, grezzo=grezzo)
        testo = "".join(b.text for b in r.content if b.type == "text")
        return PassoAgente(risposta=leggi_risposta(testo), grezzo=grezzo)
