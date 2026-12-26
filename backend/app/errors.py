"""Errori: sempre lo stesso formato, con un messaggio in italiano che si può mostrare a chi usa Navi."""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class ErroreModello(Exception):
    """Il modello linguistico non ha risposto come serve. Il testo è in italiano e non contiene mai la richiesta né la chiave:
    la causa tecnica resta in `causa`, solo per i registri."""

    def __init__(self, stato: int, codice: str, messaggio: str, causa: str = "") -> None:
        super().__init__(messaggio)
        self.stato, self.codice, self.messaggio, self.causa = stato, codice, messaggio, causa


class RispostaMalformata(ErroreModello):
    """Il modello ha risposto con qualcosa che non si può usare: vale un nuovo tentativo."""


TEMPORANEI = {"limite_richieste", "sovraccarico", "tempo_scaduto", "rete"}


def e_temporaneo(exc: ErroreModello) -> bool:
    return exc.codice in TEMPORANEI


def errore_http(stato: int, codice: str, messaggio: str) -> HTTPException:
    return HTTPException(status_code=stato, detail={"error": {"code": codice, "message": messaggio}})


def messaggio_http(exc: Exception) -> str | None:
    """Il testo scritto dal server per un errore dei suoi servizi, oppure nulla."""
    d = getattr(exc, "detail", None)
    if isinstance(d, dict) and isinstance(d.get("error"), dict):
        m = d["error"].get("message")
        return m if isinstance(m, str) else None
    return None


def registra_gestori(app) -> None:
    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException):
        corpo = exc.detail if isinstance(exc.detail, dict) and "error" in exc.detail else {"error": {"code": "errore", "message": str(exc.detail)}}
        return JSONResponse(status_code=exc.status_code, content=corpo)

    @app.exception_handler(ErroreModello)
    async def _modello(_: Request, exc: ErroreModello):
        logger.warning("Modello: %s (%s)", exc.codice, exc.causa)
        return JSONResponse(status_code=exc.stato, content={"error": {"code": exc.codice, "message": exc.messaggio}})

    @app.exception_handler(RequestValidationError)
    async def _dati(_: Request, exc: RequestValidationError):
        campi = [".".join(str(p) for p in e.get("loc", []) if p != "body") for e in exc.errors()]
        testo = "Alcuni dati non vanno bene: " + ", ".join(c for c in campi if c) + "." if any(campi) else "Dati non validi."
        return JSONResponse(status_code=422, content={"error": {"code": "dati_non_validi", "message": testo}})

    @app.exception_handler(Exception)
    async def _imprevisto(_: Request, exc: Exception):
        logger.exception("Errore imprevisto", exc_info=exc)
        return JSONResponse(status_code=500, content={"error": {"code": "errore", "message": "Qualcosa è andato storto. Riprova tra un momento."}})
