"""Raccolta dei metadati di un turno: chiamate al modello, token, strumenti usati. Mai i testi."""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass, field


@dataclass
class Traccia:
    chiamate: int = 0
    token_input: int = 0
    token_output: int = 0
    strumenti: list[dict] = field(default_factory=list)


_corrente: ContextVar[Traccia | None] = ContextVar("navi_traccia", default=None)


def apri() -> tuple[Traccia, Token]:
    t = Traccia()
    return t, _corrente.set(t)


def chiudi(token: Token) -> None:
    _corrente.reset(token)


def registra_uso(token_input: int = 0, token_output: int = 0) -> None:
    t = _corrente.get()
    if t is not None:
        t.chiamate += 1
        t.token_input += int(token_input or 0)
        t.token_output += int(token_output or 0)


def registra_strumento(nome: str, durata_ms: int, esito: str, errore: str | None = None) -> None:
    t = _corrente.get()
    if t is None:
        return
    voce = {"nome": nome, "durata_ms": int(durata_ms), "esito": esito}
    if errore:
        voce["errore"] = errore[:120]
    t.strumenti.append(voce)
