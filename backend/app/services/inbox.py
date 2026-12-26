"""The watched folder: files that land in it are read by themselves, without going through the page.

They are imported by themselves only when it is clear which vessel they belong to. Otherwise the file waits on the Data page.
"""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from app import clock, models
from app import db as database
from app.config import settings
from app.errors import http_message
from app.services import analysis, importer

logger = logging.getLogger(__name__)
EXTENSIONS = {".csv", ".xlsx", ".txt", ".tsv"}
WAIT = 4.0
_stop = threading.Event()


def _move(f: Path, where: str) -> None:
    folder = f.parent / where
    folder.mkdir(exist_ok=True)
    target = folder / f.name
    n = 1
    while target.exists():
        target = folder / f"{f.stem} ({n}){f.suffix}"
        n += 1
    shutil.move(str(f), str(target))


def read_file(f: Path) -> str:
    """One file: returns the final status. The file is always moved, so it is not read forever."""
    db = database.session_factory()()
    try:
        try:
            x = importer.save_file(db, f.name, f.read_bytes(), source="inbox")
            vessel = importer.vessel_of(db, x)
            if vessel is not None:
                importer.import_file(db, x, vessel)
            else:
                x.outcome = "I cannot tell which vessel it belongs to: choose the vessel and confirm."
            status = x.status
        except Exception as exc:  # noqa: BLE001 - a broken file does not stop the folder
            db.rollback()
            if (text := http_message(exc)) is None:
                logger.exception("File not read: %s", f.name)
            db.add(models.ImportedFile(id=analysis.new_id("file"), file_name=f.name[:200], source="inbox", fingerprint="", content={"measurements": [], "columns": [], "ignored": [], "notes": []},
                                       status="error", outcome=(text or "I cannot read this file.")[:500], created_at=clock.now_utc()))
            status = "error"
        db.commit()
    finally:
        db.close()
    _move(f, "processed" if status == "imported" else "review")
    return status


def check(folder: Path, seen: dict[Path, int]) -> None:
    """A file is read only when its size stops changing between two rounds, so it is not read half copied."""
    for f in sorted(folder.iterdir()):
        if not f.is_file() or f.suffix.lower() not in EXTENSIONS or f.name.startswith((".", "~$")):
            continue
        n = f.stat().st_size
        if n and seen.get(f) == n:
            seen.pop(f)
            read_file(f)
        else:
            seen[f] = n


def _loop(folder: Path) -> None:
    seen: dict[Path, int] = {}
    while not _stop.wait(WAIT):
        try:
            check(folder, seen)
        except Exception:  # noqa: BLE001
            logger.exception("Inbox folder")


def start() -> None:
    folder = settings().inbox
    folder.mkdir(parents=True, exist_ok=True)
    _stop.clear()
    threading.Thread(target=_loop, args=(folder,), daemon=True, name="inbox").start()


def stop() -> None:
    _stop.set()
