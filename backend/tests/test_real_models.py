"""The OpenAI and Claude adapters, with a fake server: no real call, no key."""

import json

import httpx
import pytest

from app.errors import ModelError
from app import models
from app.agent import llm
from app.agent.chats import create, send_message

FINAL = json.dumps({"text": "Libeccio has a fouled air cooler.", "followups": ["And Scirocco?"], "not_done": []})


def _claude(replies, seen):
    import httpx2
    from app.agent.llm_anthropic import AnthropicLLM

    def f(req):
        seen.append(json.loads(req.content))
        status, content, reason = replies.pop(0)
        if status != 200:
            return httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": "x"}})
        return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": content, "stop_reason": reason, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 5}})

    return AnthropicLLM("fake", "claude-opus-5-6", httpx2.Client(transport=httpx2.MockTransport(f)))


def test_claude_uses_tools(db):
    seen = []
    thinking = {"type": "thinking", "thinking": "", "signature": "signed"}
    llm.force(_claude([(200, [thinking, {"type": "tool_use", "id": "t1", "name": "diagnose", "input": {"vessel": "libeccio", "show": True}}], "tool_use"), (200, [{"type": "text", "text": FINAL}], "end_turn")], seen))
    r = send_message(db, "utente_locale", create(db, "utente_locale")["id"], "why does Libeccio burn so much?")
    assert r["text"].startswith("Libeccio has") and [s["type"] for s in r["cards"]] == ["diagnosis"] and r["followups"] == ["And Scirocco?"]
    m = seen[1]["messages"]
    assert m[1]["content"][0]["signature"] == "signed" and m[2]["content"][0]["tool_use_id"] == "t1"


def test_claude_wrong_key(db):
    llm.force(_claude([(401, None, None)], []))
    with pytest.raises(ModelError) as e:
        send_message(db, "utente_locale", create(db, "utente_locale")["id"], "hello")
    assert e.value.code == "invalid_key" and "fake" not in str(e.value)


def test_openai_uses_tools(db):
    from app.agent.llm_openai import OpenAILLM

    seen = []
    outputs = [[{"type": "function_call", "id": "f1", "call_id": "c1", "name": "set_price", "arguments": '{"item": "price_mgo", "value": 900}', "status": "completed"}],
              [{"type": "message", "id": "m1", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": FINAL, "annotations": []}]}]]

    def f(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"id": "r", "object": "response", "created_at": 1, "model": "x", "status": "completed", "output": outputs.pop(0), "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "error": None,
                                         "incomplete_details": None, "instructions": None, "metadata": {}, "temperature": 1, "top_p": 1, "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2, "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}})

    llm.force(OpenAILLM("fake", "x", http_client=httpx.Client(transport=httpx.MockTransport(f))))
    r = send_message(db, "utente_locale", create(db, "utente_locale")["id"], "set the gas oil price to 900")
    assert r["actions"][0]["status"] == "executed" and "900" in r["text"]
    assert seen[1]["input"][-1] == {"type": "function_call_output", "call_id": "c1", "output": seen[1]["input"][-1]["output"]}


def _openai(handler, model="gpt-5.1", **kw):
    from app.agent.llm_openai import OpenAILLM

    return OpenAILLM("secret-key", model, http_client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def _completion(message):
    return httpx.Response(200, json={"id": "c", "object": "chat.completion", "created": 1, "model": "llama3", "choices": [{"index": 0, "finish_reason": "stop", "message": message}], "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}})


def test_compatible_server_uses_chat_completions(db):
    seen = []
    call = {"role": "assistant", "content": None, "tool_calls": [{"id": "t1", "type": "function", "function": {"name": "diagnose", "arguments": '{"vessel": "libeccio"}'}}]}
    replies = [httpx.Response(400, json={"error": {"message": "json_schema not supported"}}), _completion(call), _completion({"role": "assistant", "content": FINAL})]

    def f(req):
        seen.append((req.url.path, json.loads(req.content)))
        return replies.pop(0)

    llm.force(_openai(f, "llama3", base_url="http://localhost:11434/v1"))
    r = send_message(db, "utente_locale", create(db, "utente_locale")["id"], "why does Libeccio burn so much?")
    assert r["text"].startswith("Libeccio has")
    assert all(p.endswith("/chat/completions") for p, _ in seen)
    assert seen[1][1]["response_format"] == {"type": "json_object"} and seen[2][1]["messages"][-1]["role"] == "tool"


@pytest.mark.parametrize(("model", "reasoning"), [("gpt-5.1", True), ("gpt-4.1", False)])
def test_reasoning_is_asked_only_of_reasoning_models(model, reasoning):
    seen = []

    def f(req):
        seen.append(json.loads(req.content))
        return httpx.Response(401, json={"error": {"message": "no"}})

    with pytest.raises(ModelError):
        _openai(f, model).complete_with_tools(system="s", input_items=[{"navi": "user", "text": "hi"}], tools=[])
    assert ("include" in seen[0]) == reasoning


def test_fallback_model_is_recorded(db):
    seen = []
    claude = _claude([(200, [{"type": "text", "text": FINAL}], "end_turn")], seen)
    claude.name = "claude-fable-5-2"
    llm.force(claude)
    send_message(db, "utente_locale", create(db, "utente_locale")["id"], "hello")
    assert db.query(models.Turn).order_by(models.Turn.started_at.desc()).first().model == "claude-opus-5-6"


@pytest.mark.parametrize(("status", "ok", "code"), [(200, True, None), (401, False, "invalid_key"), (404, False, "model_not_found"), (None, False, "timeout")])
def test_connection_test(db, monkeypatch, status, ok, code):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.routers import data

    def f(req):
        if status is None:
            raise httpx.ReadTimeout("slow")
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "secret-key is wrong"}})
        return _completion({"role": "assistant", "content": "OK"})

    monkeypatch.setattr(data, "mode", lambda: "openai")
    llm.force(_openai(f, "llama3", base_url="http://x/v1"))
    r = TestClient(app).post("/api/v1/settings/test-llm")
    assert r.json()["ok"] is ok and r.json()["error_code"] == code and "secret-key" not in r.text
