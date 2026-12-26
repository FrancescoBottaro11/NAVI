"""La cartella osservata: i file che ci finiscono dentro si leggono da soli, senza passare dalla pagina.

Si importa da soli solo se è chiaro di quale nave sono. Altrimenti il file resta «da controllare» nella pagina Dati.
"""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from app import db as base, models, tempo
from app.config import impostazioni
from app.servizi import analisi, importa

logger = logging.getLogger(__name__)
ESTENSIONI = {".csv", ".xlsx", ".txt", ".tsv"}
ATTESA = 4.0
_ferma = threading.Event()


def _sposta(f: Path, dove: str) -> None:
    cartella = f.parent / dove
    cartella.mkdir(exist_ok=True)
    meta = cartella / f.name
    n = 1
    while meta.exists():
        meta = cartella / f"{f.stem} ({n}){f.suffix}"
        n += 1
    shutil.move(str(f), str(meta))


def leggi_file(f: Path) -> str:
    """Un file: restituisce lo stato finale. Il file si sposta sempre, così non si rilegge all'infinito."""
    db = base.fabbrica_sessioni()()
    try:
        try:
            dati = f.read_bytes()
            x = importa.salva_file(db, f.name, dati, origine="cartella")
            nave = importa.nave_del_file(db, x)
            if nave is not None:
                importa.importa(db, x, nave)
            else:
                x.esito = "Non capisco di quale nave è: scegli la nave e conferma."
            stato = x.stato
        except Exception as exc:  # noqa: BLE001 - un file rotto non ferma la cartella
            db.rollback()
            from app.errors import messaggio_http

            if (testo := messaggio_http(exc)) is None:
                logger.exception("File non letto: %s", f.name)
            db.add(models.FileImportato(id=analisi.nuovo_id("file"), nome_file=f.name[:200], origine="cartella", impronta="", contenuto={"misure": [], "colonne": [], "ignorate": [], "note": []}, stato="errore", esito=(testo or "Non riesco a leggere questo file.")[:500], creato_il=tempo.ora_utc()))
            stato = "errore"
        db.commit()
    finally:
        db.close()
    _sposta(f, "letti" if stato == "importato" else "da_controllare")
    return stato


def controlla(cartella: Path, viste: dict[Path, int]) -> None:
    """Un file si legge solo quando la dimensione non cambia più fra due giri: così non si legge a metà copia."""
    for f in sorted(cartella.iterdir()):
        if not f.is_file() or f.suffix.lower() not in ESTENSIONI or f.name.startswith((".", "~$")):
            continue
        n = f.stat().st_size
        if n and viste.get(f) == n:
            viste.pop(f)
            leggi_file(f)
        else:
            viste[f] = n


def _giro(cartella: Path) -> None:
    viste: dict[Path, int] = {}
    while not _ferma.wait(ATTESA):
        try:
            controlla(cartella, viste)
        except Exception:  # noqa: BLE001
            logger.exception("Cartella in arrivo")


def avvia() -> None:
    cartella = impostazioni().in_arrivo
    cartella.mkdir(parents=True, exist_ok=True)
    _ferma.clear()
    threading.Thread(target=_giro, args=(cartella,), daemon=True, name="cartella-in-arrivo").start()


def ferma() -> None:
    _ferma.set()
