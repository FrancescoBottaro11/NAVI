"""OpenAI (Responses API) dietro all'interfaccia di Navi, come in Toof."""

from __future__ import annotations

import json

import openai

from app.motore import traccia
from app.motore.llm import LLM, ChiamataStrumento, PassoAgente, non_configurato
from app.motore.llm_comune import SCHEMA_RISPOSTA, errore, leggi_risposta


def _ingresso(items: list) -> list[dict]:
    fuori = []
    for x in items:
        if "tipo" not in x:
            fuori.append(x)
        elif x["tipo"] == "risultato":
            fuori.append({"type": "function_call_output", "call_id": x["id"], "output": x["output"]})
        else:
            fuori.append({"role": "assistant" if x["tipo"] == "modello" else "user", "content": x["testo"]})
    return fuori


class OpenAILLM(LLM):
    def __init__(self, chiave: str, modello: str, base_url: str | None = None, http_client=None) -> None:
        if not chiave:
            raise non_configurato("OPENAI_API_KEY mancante")
        self.nome = modello
        self._client = openai.OpenAI(api_key=chiave, base_url=base_url, max_retries=0, http_client=http_client)

    def complete_with_tools(self, *, system: str, input_items: list, strumenti: list[dict], timeout: float = 40.0, solo_risposta: bool = False) -> PassoAgente:
        try:
            r = self._client.responses.create(
                model=self.nome, instructions=system, input=_ingresso(input_items), timeout=timeout, store=False, include=["reasoning.encrypted_content"],
                tools=[{"type": "function", "name": s["name"], "description": s["description"], "parameters": s["parameters"], "strict": False} for s in strumenti],
                tool_choice="none" if solo_risposta else "auto",
                text={"format": {"type": "json_schema", "name": "risposta_navi", "schema": SCHEMA_RISPOSTA, "strict": True}},
            )
        except openai.APITimeoutError as exc:
            raise errore("tempo_scaduto", type(exc).__name__) from None
        except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
            raise errore("chiave_non_valida", type(exc).__name__) from None
        except openai.NotFoundError as exc:
            raise errore("modello_non_trovato", type(exc).__name__) from None
        except openai.RateLimitError as exc:
            raise errore("limite_richieste", type(exc).__name__) from None
        except openai.APIStatusError as exc:
            raise errore("sovraccarico" if exc.status_code >= 500 else "richiesta_rifiutata", f"HTTP {exc.status_code}") from None
        except openai.APIConnectionError as exc:
            raise errore("rete", type(exc).__name__) from None
        if r.usage:
            traccia.registra_uso(r.usage.input_tokens, r.usage.output_tokens)
        grezzo = [x.model_dump(mode="json", exclude_none=True) for x in r.output]
        chiamate = []
        for x in r.output:
            if x.type == "function_call":
                try:
                    argomenti = json.loads(x.arguments or "{}")
                except json.JSONDecodeError:
                    argomenti = None  # lo strumento lo rifiuta e il modello si corregge
                chiamate.append(ChiamataStrumento(x.call_id, x.name, argomenti))
        if chiamate:
            return PassoAgente(chiamate=chiamate, grezzo=grezzo)
        return PassoAgente(risposta=leggi_risposta(r.output_text), grezzo=grezzo)
