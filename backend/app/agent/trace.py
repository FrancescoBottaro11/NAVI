"""Collects a turn's metadata: model calls, tokens, tools used. Never the texts."""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass, field


@dataclass
class Trace:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tools: list[dict] = field(default_factory=list)
    model: str = ""  # the model that actually answered


_current: ContextVar[Trace | None] = ContextVar("navi_trace", default=None)


def open_trace() -> tuple[Trace, Token]:
    t = Trace()
    return t, _current.set(t)


def close_trace(token: Token) -> None:
    _current.reset(token)


def record_usage(input_tokens: int = 0, output_tokens: int = 0) -> None:
    t = _current.get()
    if t is not None:
        t.calls += 1
        t.input_tokens += int(input_tokens or 0)
        t.output_tokens += int(output_tokens or 0)


def record_model(model: str) -> None:
    t = _current.get()
    if t is not None and model:
        t.model = model[:80]


def record_tool(name: str, duration_ms: int, outcome: str, error: str | None = None) -> None:
    t = _current.get()
    if t is None:
        return
    entry = {"name": name, "duration_ms": int(duration_ms), "outcome": outcome}
    if error:
        entry["error"] = error[:120]
    t.tools.append(entry)
