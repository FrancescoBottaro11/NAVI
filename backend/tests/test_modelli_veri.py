"""Gli adattatori per OpenAI e Claude, con un server finto: nessuna chiamata vera, nessuna chiave."""

import json

import httpx
import pytest

from app.errors import ErroreModello
from app.motore import llm
from app.motore.chats import crea, manda_messaggio

FINALE = json.dumps({"testo": "La Libeccio ha il refrigerante sporco.", "seguiti": ["E la Scirocco?"], "operazioni_non_eseguite": []})


def _claude(risposte, viste):
    import httpx2
    from app.motore.llm_anthropic import AnthropicLLM

    def f(req):
        viste.append(json.loads(req.content))
        stato, contenuto, motivo = risposte.pop(0)
        if stato != 200:
            return httpx2.Response(stato, json={"type": "error", "error": {"type": "x", "message": "x"}})
        return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": contenuto, "stop_reason": motivo, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 5}})

    return AnthropicLLM("finta", "claude-opus-5-6", httpx2.Client(transport=httpx2.MockTransport(f)))


def test_claude_usa_gli_strumenti(db):
    viste = []
    pensiero = {"type": "thinking", "thinking": "", "signature": "firma"}
    llm.forza(_claude([(200, [pensiero, {"type": "tool_use", "id": "t1", "name": "diagnostica", "input": {"nave": "libeccio", "mostra": True}}], "tool_use"), (200, [{"type": "text", "text": FINALE}], "end_turn")], viste))
    r = manda_messaggio(db, "utente_locale", crea(db, "utente_locale")["id"], "perché la Libeccio consuma?")
    assert r["testo"].startswith("La Libeccio") and [s["tipo"] for s in r["schede"]] == ["diagnosi"] and r["seguiti"] == ["E la Scirocco?"]
    m = viste[1]["messages"]
    assert m[1]["content"][0]["signature"] == "firma" and m[2]["content"][0]["tool_use_id"] == "t1"


def test_claude_chiave_sbagliata(db):
    llm.forza(_claude([(401, None, None)], []))
    with pytest.raises(ErroreModello) as e:
        manda_messaggio(db, "utente_locale", crea(db, "utente_locale")["id"], "ciao")
    assert e.value.codice == "chiave_non_valida" and "finta" not in str(e.value)


def test_openai_usa_gli_strumenti(db):
    from app.motore.llm_openai import OpenAILLM

    viste = []
    uscite = [[{"type": "function_call", "id": "f1", "call_id": "c1", "name": "imposta_prezzo", "arguments": '{"voce": "prezzo_mgo", "valore": 900}', "status": "completed"}],
              [{"type": "message", "id": "m1", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": FINALE, "annotations": []}]}]]

    def f(req):
        viste.append(json.loads(req.content))
        return httpx.Response(200, json={"id": "r", "object": "response", "created_at": 1, "model": "x", "status": "completed", "output": uscite.pop(0), "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "error": None,
                                         "incomplete_details": None, "instructions": None, "metadata": {}, "temperature": 1, "top_p": 1, "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2, "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}})

    llm.forza(OpenAILLM("finta", "x", http_client=httpx.Client(transport=httpx.MockTransport(f))))
    r = manda_messaggio(db, "utente_locale", crea(db, "utente_locale")["id"], "metti il gasolio a 900")
    assert r["azioni"][0]["stato"] == "eseguita" and "900" in r["testo"]
    assert viste[1]["input"][-1] == {"type": "function_call_output", "call_id": "c1", "output": viste[1]["input"][-1]["output"]}
