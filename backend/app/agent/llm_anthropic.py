"""Claude behind NAVI's interface. The tool loop stays in `loop.py`, because confirmations and ledger live there."""

from __future__ import annotations

import json
from contextlib import contextmanager

import anthropic

from app.agent import trace
from app.agent.llm import LLM, AgentStep, ToolCall, not_configured
from app.agent.llm_common import REPLY_SCHEMA, error, read_reply

# If a safety check stops the request, the server passes it by itself to another Claude model
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _messages(items: list) -> list[dict]:
    out: list[dict] = []
    for x in items:
        if "navi" not in x:  # the `raw` of an earlier round: sent back identical, reasoning included
            out.append(x)
        elif x["navi"] == "result":
            block = {"type": "tool_result", "tool_use_id": x["id"], "content": x["output"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)  # all the results of a round in one message
            else:
                out.append({"role": "user", "content": [block]})
        elif x["navi"] == "model":
            out.append({"role": "assistant", "content": x["text"]})
        elif out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
            out[-1]["content"].append({"type": "text", "text": x["text"]})
        else:
            out.append({"role": "user", "content": x["text"]})
    return out


@contextmanager
def _errors():
    try:
        yield
    except anthropic.APITimeoutError as exc:
        raise error("timeout", type(exc).__name__) from None
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise error("invalid_key", type(exc).__name__) from None
    except anthropic.NotFoundError as exc:
        raise error("model_not_found", type(exc).__name__) from None
    except anthropic.RateLimitError as exc:
        raise error("rate_limited", type(exc).__name__) from None
    except anthropic.APIStatusError as exc:
        raise error("overloaded" if exc.status_code >= 500 else "request_rejected", f"HTTP {exc.status_code}") from None
    except anthropic.APIConnectionError as exc:
        raise error("network", type(exc).__name__) from None


class AnthropicLLM(LLM):
    def __init__(self, key: str, model: str, http_client=None, use_fallback: bool | None = None) -> None:
        if not key:
            raise not_configured("ANTHROPIC_API_KEY missing")
        self.name = model
        self._use_fallback = "haiku" not in model if use_fallback is None else use_fallback
        # Retries are done by `loop.py`, which knows the time left in the turn
        self._client = anthropic.Anthropic(api_key=key, max_retries=0, **({"http_client": http_client} if http_client else {}))

    def ping(self, timeout: float = 15.0) -> str:
        with _errors():
            r = self._client.messages.create(model=self.name, max_tokens=1, timeout=timeout, messages=[{"role": "user", "content": "Reply OK."}])
        return r.model or self.name

    def complete_with_tools(self, *, system: str, input_items: list, tools: list[dict], timeout: float = 40.0, answer_only: bool = False) -> AgentStep:
        fallback = {"betas": [FALLBACK_BETA], "fallbacks": "default"} if self._use_fallback else {}
        with _errors():
            r = self._client.beta.messages.create(
                model=self.name, max_tokens=8000, timeout=timeout,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                tools=[{"name": s["name"], "description": s["description"], "input_schema": s["parameters"]} for s in tools],
                tool_choice={"type": "none" if answer_only else "auto"},
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": REPLY_SCHEMA}},
                messages=_messages(input_items), **fallback,
            )
        trace.record_usage(r.usage.input_tokens, r.usage.output_tokens)
        trace.record_model(r.model)
        if r.model != self.name:
            trace.record_tool("model_fallback", 0, "ok", r.model)
        if r.stop_reason == "refusal":
            raise error("refused", "refusal")
        raw = [{"role": "assistant", "content": [b.model_dump(mode="json", exclude_none=True) for b in r.content]}]
        if r.stop_reason == "tool_use":
            calls = [ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else json.loads(b.input)) for b in r.content if b.type == "tool_use"]
            return AgentStep(calls=calls, raw=raw)
        text = "".join(b.text for b in r.content if b.type == "text")
        return AgentStep(reply=read_reply(text), raw=raw)
