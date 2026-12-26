"""OpenAI (Responses API) behind NAVI's interface, as in Toof."""

from __future__ import annotations

import json

import openai

from app.agent import trace
from app.agent.llm import LLM, AgentStep, ToolCall, not_configured
from app.agent.llm_common import REPLY_SCHEMA, error, read_reply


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
    def __init__(self, key: str, model: str, base_url: str | None = None, http_client=None) -> None:
        if not key:
            raise not_configured("OPENAI_API_KEY missing")
        self.name = model
        self._client = openai.OpenAI(api_key=key, base_url=base_url, max_retries=0, http_client=http_client)

    def complete_with_tools(self, *, system: str, input_items: list, tools: list[dict], timeout: float = 40.0, answer_only: bool = False) -> AgentStep:
        try:
            r = self._client.responses.create(
                model=self.name, instructions=system, input=_input(input_items), timeout=timeout, store=False, include=["reasoning.encrypted_content"],
                tools=[{"type": "function", "name": s["name"], "description": s["description"], "parameters": s["parameters"], "strict": False} for s in tools],
                tool_choice="none" if answer_only else "auto",
                text={"format": {"type": "json_schema", "name": "navi_reply", "schema": REPLY_SCHEMA, "strict": True}},
            )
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
        if r.usage:
            trace.record_usage(r.usage.input_tokens, r.usage.output_tokens)
        raw = [x.model_dump(mode="json", exclude_none=True) for x in r.output]
        calls = []
        for x in r.output:
            if x.type == "function_call":
                try:
                    arguments = json.loads(x.arguments or "{}")
                except json.JSONDecodeError:
                    arguments = None  # the tool rejects it and the model corrects itself
                calls.append(ToolCall(x.call_id, x.name, arguments))
        if calls:
            return AgentStep(calls=calls, raw=raw)
        return AgentStep(reply=read_reply(r.output_text), raw=raw)
