"""Errors: always the same envelope, with a plain English message that can be shown to the person using NAVI."""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class ModelError(Exception):
    """The language model did not answer as needed. The message never contains the request or the key:
    the technical cause stays in `cause`, for the logs only."""

    def __init__(self, status: int, code: str, message: str, cause: str = "") -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.cause = status, code, message, cause


class MalformedResponse(ModelError):
    """The model answered with something unusable: worth one more attempt."""


TEMPORARY = {"rate_limited", "overloaded", "timeout", "network"}


def is_temporary(exc: ModelError) -> bool:
    return exc.code in TEMPORARY


def http_error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": {"code": code, "message": message}})


def http_message(exc: Exception) -> str | None:
    """The text the server wrote for an error raised by its services, or nothing."""
    d = getattr(exc, "detail", None)
    if isinstance(d, dict) and isinstance(d.get("error"), dict):
        m = d["error"].get("message")
        return m if isinstance(m, str) else None
    return None


def register_handlers(app) -> None:
    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException):
        body = exc.detail if isinstance(exc.detail, dict) and "error" in exc.detail else {"error": {"code": "error", "message": str(exc.detail)}}
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(ModelError)
    async def _model(_: Request, exc: ModelError):
        logger.warning("Model: %s (%s)", exc.code, exc.cause)
        return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})

    @app.exception_handler(RequestValidationError)
    async def _data(_: Request, exc: RequestValidationError):
        fields = [".".join(str(p) for p in e.get("loc", []) if p != "body") for e in exc.errors()]
        text = "Some of the data is not valid: " + ", ".join(c for c in fields if c) + "." if any(fields) else "Invalid data."
        return JSONResponse(status_code=422, content={"error": {"code": "invalid_data", "message": text}})

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        logger.exception("Unexpected error", exc_info=exc)
        return JSONResponse(status_code=500, content={"error": {"code": "error", "message": "Something went wrong. Please try again in a moment."}})
