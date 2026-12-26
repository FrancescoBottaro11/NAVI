"""Navi: il server. In locale ascolta solo su questo computer."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import db as base, models
from app.config import impostazioni
from app.errors import registra_gestori
from app.motore import chats
from app.routers import chat, dati, navi
from app.servizi import cartella

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOCALI = {"localhost", "127.0.0.1", "[::1]", "::1"}


@asynccontextmanager
async def _vita(_: FastAPI):
    base.crea_tabelle()
    with base.fabbrica_sessioni()() as db:
        from app.dati import demo

        chats.utente_locale(db)
        demo.imposta_predefinite(db)
        if impostazioni().carica_demo and db.query(models.Nave).count() == 0:
            demo.carica(db)
        db.commit()
    if impostazioni().osserva_cartella:
        cartella.avvia()
    yield
    cartella.ferma()


app = FastAPI(title="Navi", lifespan=_vita, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def _solo_da_qui(request: Request, avanti):
    """Non c'è una password: un sito aperto nel browser non deve poter scrivere qui."""
    origine = request.headers.get("origin")
    if origine and request.method not in ("GET", "HEAD", "OPTIONS") and (urlsplit(origine).hostname or "") not in LOCALI:
        return JSONResponse(status_code=403, content={"error": {"code": "origine", "message": "Richiesta non permessa da un altro sito."}})
    return await avanti(request)


registra_gestori(app)
for r in (chat.router, navi.router, dati.router):
    app.include_router(r, prefix="/api/v1")
