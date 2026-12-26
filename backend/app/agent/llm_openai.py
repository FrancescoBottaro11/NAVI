"""OpenAI (Responses API) behind NAVI's interface, as in Toof."""

from __future__ import annotations

import json
import re
from contextlib import contextmanager

import openai

from app.agent import trace
from app.agent.llm import LLM, AgentStep, ToolCall, not_configured
from app.agent.llm_common import REPLY_SCHEMA, error, read_reply

# Only reasoning models accept their encrypted reasoning back
REASONING = re.compile(r"^(gpt-5|o1|o3|o4)")
JSON_NOTE = "Answer with one JSON object only, with the fields text (string), followups (array of strings) and not_done (array)."


@contextmanager
def _errors():
    try:
        yield
    except openai.APITimeoutError as exc:
        raise error("timeout", type(exc).__name__) from None
    except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
        raise error("invalid_key", type(exc).__name__) from None
    except openai.NotFoundError as exc:
        raise error("model_not_found", type(exc).__name__) from None
    except openai.RateLimitError as exc:
        raise error("rate_limited", type(exc).__name__) from None
    except openai.APIStatusError as exc:
        raise error("overloaded" if exc.status_code >= 500 else "request_rejected", f"HTTP {exc.status_code}") from None
    except openai.APIConnectionError as exc:
        raise error("network", type(exc).__name__) from None


def _arguments(text: str | None) -> dict | None:
    try:
        return json.loads(text or "{}")
    except json.JSONDecodeError:
        return None  # the tool rejects it and the model corrects itself


def _chat_messages(system: str, items: list) -> list[dict]:
    out = [{"role": "system", "content": system}]
    for x in items:
        if "navi" not in x:
            out.append(x)
        elif x["navi"] == "result":
            out.append({"role": "tool", "tool_call_id": x["id"], "content": x["output"]})
        else:
            out.append({"role": "assistant" if x["navi"] == "model" else "user", "content": x["text"]})
    return out


def _input(items: list) -> list[dict]:
    out = []
    for x in items:
        if "navi" not in x:
            out.append(x)
        elif x["navi"] == "result":
            out.append({"type": "function_call_output", "call_id": x["id"], "output": x["output"]})
        else:
            out.append({"role": "assistant" if x["navi"] == "model" else "user", "content": x["text"]})
    return out


class OpenAILLM(LLM):
    def __init__(self, key: str, model: str, base_url: str | None = None, http_client=None, style: str = "auto") -> None:
        if not key:
            raise not_configured("OPENAI_API_KEY missing")
        self.name = model
        self.style = style if style in ("responses", "chat_completions") else ("chat_completions" if base_url else "responses")
        self._schema = True  # turned off if a local model refuses a strict schema
        self._client = openai.OpenAI(api_key=key, base_url=base_url, max_retries=0, http_client=http_client)

    def complete_with_tools(self, *, system: str, input_items: list, tools: list[dict], timeout: float = 40.0, answer_only: bool = False) -> AgentStep:
        call = self._chat if self.style == "chat_completions" else self._responses
        return call(system, input_items, tools, timeout, answer_only)

    def ping(self, timeout: float = 15.0) -> str:
        with _errors():
            if self.style == "chat_completions":
                r = self._client.chat.completions.create(model=self.name, messages=[{"role": "user", "content": "Reply OK."}], timeout=timeout)
            else:
                r = self._client.responses.create(model=self.name, input="Reply OK.", max_output_tokens=16, store=False, timeout=timeout)
        return r.model or self.name

    def _responses(self, system: str, input_items: list, tools: list[dict], timeout: float, answer_only: bool) -> AgentStep:
        extra = {"include": ["reasoning.encrypted_content"]} if REASONING.match(self.name) else {}
        with _errors():
            r = self._client.responses.create(
                model=self.name, instructions=system, input=_input(input_items), timeout=timeout, store=False,
                tools=[{"type": "function", "name": s["name"], "description": s["description"], "parameters": s["parameters"], "strict": False} for s in tools],
                tool_choice="none" if answer_only else "auto",
                text={"format": {"type": "json_schema", "name": "navi_reply", "schema": REPLY_SCHEMA, "strict": True}}, **extra,
            )
        if r.usage:
            trace.record_usage(r.usage.input_tokens, r.usage.output_tokens)
        trace.record_model(r.model)
        raw = [x.model_dump(mode="json", exclude_none=True) for x in r.output]
        calls = [ToolCall(x.call_id, x.name, _arguments(x.arguments)) for x in r.output if x.type == "function_call"]
        if calls:
            return AgentStep(calls=calls, raw=raw)
        return AgentStep(reply=read_reply(r.output_text), raw=raw)

    def _chat(self, system: str, input_items: list, tools: list[dict], timeout: float, answer_only: bool) -> AgentStep:
        request = {
            "model": self.name, "timeout": timeout,
            "tools": [{"type": "function", "function": {"name": s["name"], "description": s["description"], "parameters": s["parameters"]}} for s in tools],
            "tool_choice": "none" if answer_only else "auto",
        }

        def send():
            if self._schema:
                fmt = {"type": "json_schema", "json_schema": {"name": "navi_reply", "schema": REPLY_SCHEMA, "strict": True}}
                return self._client.chat.completions.create(messages=_chat_messages(system, input_items), response_format=fmt, **request)
            return self._client.chat.completions.create(messages=_chat_messages(f"{system}\n\n{JSON_NOTE}", input_items), response_format={"type": "json_object"}, **request)

        with _errors():
            try:
                r = send()
            except openai.BadRequestError:
                if not self._schema:
                    raise
                self._schema = False
                r = send()
        if r.usage:
            trace.record_usage(r.usage.prompt_tokens, r.usage.completion_tokens)
        trace.record_model(r.model)
        m = r.choices[0].message
        raw = [{"role": "assistant", "content": m.content, **({"tool_calls": [t.model_dump(mode="json", exclude_none=True) for t in m.tool_calls]} if m.tool_calls else {})}]
        if m.tool_calls:
            return AgentStep(calls=[ToolCall(t.id, t.function.name, _arguments(t.function.arguments)) for t in m.tool_calls], raw=raw)
        return AgentStep(reply=read_reply(m.content or ""), raw=raw)
