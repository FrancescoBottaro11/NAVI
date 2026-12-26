"""The model interface: `complete_with_tools` receives prompt, input and tools and answers with the calls to make or with the
final answer. Behind it can be the local brain (no keys) or a hosted model."""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from app.config import settings
from app.errors import ModelError


class NotDone(BaseModel):
    """Something the person asked for that was not done because a detail was missing."""

    type: str
    missing: str


class Reply(BaseModel):
    """The final answer. Action outcomes and cards are added by the server from the tools, not by the model."""

    text: str
    # Short sentences the person can continue with, written as they would say them
    followups: list[str] = Field(default_factory=list)
    not_done: list[NotDone] = Field(default_factory=list)
    # Local brain only: what it must remember at the next message (the offer made, the subject). A hosted model leaves it empty.
    memory: dict | None = None


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class AgentStep:
    """One round of the model: it either asks for tools (`calls`) or gives the final answer (`reply`)."""

    calls: list[ToolCall] = field(default_factory=list)
    reply: Reply | None = None
    # raw provider items to send back on the next round (the server does not read them)
    raw: list = field(default_factory=list)


class LLM:
    name = "?"
    # True for the local brain, which writes sentences from tool results: checks for invented numbers are not needed
    writes_from_results = False

    def complete_with_tools(self, *, system: str, input_items: list, tools: list[dict], timeout: float = 40.0, answer_only: bool = False) -> AgentStep:
        """`input_items` accumulates the messages (`{"navi": "user", "text": …}`), the `raw` of earlier rounds and the tool
        results (`{"navi": "result", "id": …, "output": …}`)."""
        raise NotImplementedError

    def ping(self, timeout: float = 15.0) -> str:
        """The smallest possible request, to check key and model. Returns the model that answered."""
        return self.name


_forced: LLM | None = None


def force(llm: LLM | None) -> None:
    """For tests: a model with its answers already written."""
    global _forced
    _forced = llm


def mode() -> str:
    return settings().provider_mode


def get_llm() -> LLM:
    if _forced is not None:
        return _forced
    s, m = settings(), mode()
    if m == "openai":
        from app.agent.llm_openai import OpenAILLM

        return OpenAILLM(s.openai_api_key, s.openai_model, s.openai_base_url or None, style=s.openai_api_style)
    if m == "anthropic":
        from app.agent.llm_anthropic import AnthropicLLM

        return AnthropicLLM(s.anthropic_api_key, s.anthropic_model, use_fallback=s.anthropic_use_fallback)
    from app.brain.model import LocalBrain

    return LocalBrain()


def not_configured(cause: str) -> ModelError:
    return ModelError(503, "model_not_configured", "The chosen model has no key yet. Put it in backend/.env, or go back to PROVIDER_MODE=local.", cause)
