"""What the two providers share: the shape of the final answer and how it is read."""

from __future__ import annotations

from pydantic import ValidationError

from app.agent.llm import Reply
from app.errors import MalformedResponse, ModelError

REPLY_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["text", "followups", "not_done"],
    "properties": {
        "text": {"type": "string", "description": "The answer for the person, in simple Markdown."},
        "followups": {"type": "array", "items": {"type": "string"}, "description": "Zero to three short sentences the person might say next."},
        "not_done": {
            "type": "array", "description": "What was asked and not done because a detail was missing.",
            "items": {"type": "object", "additionalProperties": False, "required": ["type", "missing"], "properties": {"type": {"type": "string"}, "missing": {"type": "string"}}},
        },
    },
}


def read_reply(text: str) -> Reply:
    try:
        r = Reply.model_validate_json(text)
    except ValidationError as exc:
        raise MalformedResponse(502, "invalid_reply", "The model answered in a way I cannot read. Please try again.", type(exc).__name__) from None
    r.memory = None
    return r


_ERRORS = {
    "invalid_key": (503, "The model key is not valid. Check it in backend/.env."),
    "model_not_found": (503, "The chosen model does not exist or your key cannot use it. Check backend/.env."),
    "rate_limited": (503, "The model has received too many requests. Please try again shortly."),
    "overloaded": (503, "The model is not answering at the moment. Please try again shortly."),
    "timeout": (504, "The model took too long. Please try again."),
    "network": (503, "I cannot reach the model. Check the connection."),
    "request_rejected": (502, "The model did not accept the request."),
    "refused": (422, "The model preferred not to answer this request. Try rephrasing it."),
}


def error(code: str, cause: str) -> ModelError:
    status, text = _ERRORS[code]
    return ModelError(status, code, text, cause)
