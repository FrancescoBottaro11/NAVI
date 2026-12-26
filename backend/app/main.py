"""NAVI: the server. Locally it only listens on this computer."""

from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import db as database
from app import models
from app.agent import chats
from app.config import settings
from app.errors import register_handlers
from app.routers import chat, data, vessels
from app.services import inbox

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


@asynccontextmanager
async def _lifespan(_: FastAPI):
    database.init_db()
    with database.session_factory()() as db:
        from app.data import demo

        chats.local_user(db)
        demo.set_defaults(db)
        if settings().load_demo and db.query(models.Vessel).count() == 0:
            demo.load(db)
        db.commit()
    if settings().watch_inbox:
        inbox.start()
    yield
    inbox.stop()


app = FastAPI(title="NAVI", lifespan=_lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def _local_only(request: Request, call_next):
    """There is no password: a website open in the browser must not be able to write here."""
    origin = request.headers.get("origin")
    if origin and request.method not in ("GET", "HEAD", "OPTIONS") and (urlsplit(origin).hostname or "") not in LOCAL_HOSTS:
        return JSONResponse(status_code=403, content={"error": {"code": "origin", "message": "Requests from another website are not allowed."}})
    return await call_next(request)


# In a read-only demonstration only these requests may be sent: asking, and calculations that change no engine or record
READONLY_ALLOWED = re.compile(r"^/api/v1/(chats(/[^/]+/(messages(/stream)?|clear))?|vessels/[^/]+/(simulate|optimize))/?$")
READONLY = "This is a read-only demonstration: you can look and ask, but not change anything."


@app.middleware("http")
async def _read_only(request: Request, call_next):
    if settings().demo_readonly and request.method not in ("GET", "HEAD", "OPTIONS") and not (request.method == "POST" and READONLY_ALLOWED.match(request.url.path)):
        return JSONResponse(status_code=403, content={"error": {"code": "read_only", "message": READONLY}})
    return await call_next(request)


register_handlers(app)
for r in (chat.router, vessels.router, data.router):
    app.include_router(r, prefix="/api/v1")
