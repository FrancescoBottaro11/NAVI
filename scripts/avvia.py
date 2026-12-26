"""Avvia Navi su questo computer: `python scripts/avvia.py`, oppure doppio clic su avvia.cmd (Windows).

La prima volta installa quello che serve e prepara l'interfaccia (qualche minuto). Le volte dopo parte in pochi secondi.
Non cancella mai i dati. Si ferma con Ctrl+C o chiudendo la finestra. Usa solo la libreria standard di Python.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
BACKEND, FRONTEND = RADICE / "backend", RADICE / "frontend"
WINDOWS = os.name == "nt"
# Porte diverse da quelle di Toof, così i due programmi possono stare accesi insieme
PORTA_API, PORTA_APP = int(os.environ.get("NAVI_PORTA_API", 8100)), int(os.environ.get("NAVI_PORTA_APP", 3100))
API, APP = f"http://127.0.0.1:{PORTA_API}", f"http://localhost:{PORTA_APP}"


def di(t: str) -> None:
    print(t, flush=True)


def fine(t: str) -> None:
    di(f"\nERRORE: {t}")
    # Su macOS il doppio clic chiuderebbe la finestra prima di poter leggere
    if sys.platform == "darwin" and sys.stdin.isatty():
        input("Premi Invio per chiudere… ")
    sys.exit(1)


def impronta(*percorsi: Path) -> str:
    h = hashlib.sha256()
    for p in percorsi:
        for f in sorted(x for x in (p.rglob("*") if p.is_dir() else [p]) if x.is_file()):
            h.update(f.relative_to(RADICE).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def serve(timbro: Path, valore: str) -> bool:
    return not timbro.exists() or timbro.read_text(encoding="utf-8").strip() != valore


def esegui(comando: list[str], cartella: Path, errore: str, ambiente: dict | None = None) -> None:
    if subprocess.run(comando, cwd=cartella, env=ambiente).returncode:
        fine(errore)


def occupata(porta: int) -> bool:
    """Qualcuno risponde su questa porta, oppure il sistema non ce la lascia usare (Windows ne riserva alcune)."""
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", porta)) == 0:
            return True
    with socket.socket() as s:
        if not WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", porta))
        except OSError:
            return True
    return False


def porta_libera(da: int, esclusa: int = 0) -> int:
    for porta in range(da, da + 200):
        if porta != esclusa and not occupata(porta):
            return porta
    fine("non trovo una porta libera. Riavvia il computer e riprova.")


def gia_acceso() -> bool:
    """Navi risponde già? Se la porta è occupata si aspetta un po': forse un'altra finestra lo sta accendendo adesso."""
    limite = time.time() + 12
    while occupata(PORTA_APP):
        if (risponde(f"http://127.0.0.1:{PORTA_APP}/api/v1/stato") or {}).get("modo"):
            return True
        if time.time() > limite:
            break
        time.sleep(1)
    return False


def risponde(url: str) -> dict | None:
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=3) as r:
            return json.loads(r.read())
    except Exception:  # noqa: BLE001 - qualunque errore vuol dire «non ancora»
        return None


def modo() -> str:
    valore = os.environ.get("PROVIDER_MODE", "")
    env = BACKEND / ".env"
    if not valore and env.exists():
        for riga in env.read_text(encoding="utf-8-sig").splitlines():
            if riga.strip().startswith("PROVIDER_MODE="):
                valore = riga.split("=", 1)[1].strip().strip("\"'")
    return valore or "locale"


def prepara_backend() -> Path:
    ambiente = BACKEND / ".venv-locale"
    py = ambiente / ("Scripts/python.exe" if WINDOWS else "bin/python")
    if not py.exists():
        di("Preparo Python (solo la prima volta)…")
        venv.create(ambiente, with_pip=True)
    base = BACKEND / "requirements.lock"
    file = [base if base.exists() else BACKEND / "requirements.txt"] + ([BACKEND / "requirements-modelli.txt"] if modo() != "locale" else [])
    timbro, valore = ambiente / ".installato", impronta(*file)
    if serve(timbro, valore):
        di("Installo i pacchetti Python…")
        esegui([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", *[a for f in file for a in ("-r", str(f))]], BACKEND, "non riesco a installare i pacchetti Python. Controlla la connessione e riprova.")
        timbro.write_text(valore, encoding="utf-8")
    return py


def prepara_frontend(node: str, npm: str) -> dict:
    ambiente = {**os.environ, "BACKEND_ORIGIN": API, "NEXT_TELEMETRY_DISABLED": "1"}
    timbro, valore = FRONTEND / "node_modules" / ".installato", impronta(FRONTEND / "package-lock.json")
    if serve(timbro, valore):
        di("Installo i pacchetti dell'interfaccia…")
        esegui([npm, "ci", "--no-audit", "--no-fund"], FRONTEND, "npm ci non è riuscito. Controlla la connessione e riprova.")
        timbro.write_text(valore, encoding="utf-8")
    timbro, valore = FRONTEND / ".next" / ".costruito", impronta(FRONTEND / "src", FRONTEND / "package-lock.json", FRONTEND / "next.config.ts")
    if serve(timbro, valore):
        di("Preparo l'interfaccia…")
        esegui([node, "node_modules/next/dist/bin/next", "build"], FRONTEND, "la preparazione dell'interfaccia non è riuscita.", ambiente)
        timbro.write_text(valore, encoding="utf-8")
    return ambiente


def main() -> None:
    global PORTA_API, PORTA_APP, API, APP
    for uscita in (sys.stdout, sys.stderr):
        uscita.reconfigure(errors="replace")
    if not (3, 11) <= sys.version_info[:2] <= (3, 14):
        fine(f"serve Python da 3.11 a 3.14, qui c'è {sys.version.split()[0]}. Scaricalo da https://www.python.org/downloads/")
    if gia_acceso():
        di(f"Navi è già acceso: {APP}")
        if "--senza-browser" not in sys.argv:
            webbrowser.open(APP)
        return
    node, npm = shutil.which("node"), shutil.which("npm.cmd" if WINDOWS else "npm")
    if not node or not npm:
        fine("serve Node.js 20.9 o più recente. Scaricalo da https://nodejs.org/")
    versione = subprocess.run([node, "-p", "process.versions.node"], capture_output=True, text=True).stdout.strip()
    if tuple(int(x) for x in versione.split(".")[:2]) < (20, 9):
        fine(f"serve Node.js 20.9 o più recente, qui c'è {versione}. Scaricalo da https://nodejs.org/")
    py = prepara_backend()
    # Porte occupate da altri programmi: se ne prendono altre, senza toccare quei programmi
    PORTA_API = porta_libera(PORTA_API)
    PORTA_APP = porta_libera(PORTA_APP, PORTA_API)
    API, APP = f"http://127.0.0.1:{PORTA_API}", f"http://localhost:{PORTA_APP}"
    ambiente = prepara_frontend(node, npm)

    di("Accendo Navi…")
    processi = [
        subprocess.Popen([str(py), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORTA_API), "--log-level", "warning"], cwd=BACKEND),
        subprocess.Popen([node, "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", str(PORTA_APP)], cwd=FRONTEND, env=ambiente, stdout=subprocess.DEVNULL),
    ]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        limite = time.time() + 90
        while not (risponde(f"{API}/api/v1/stato") and risponde(f"http://127.0.0.1:{PORTA_APP}/api/v1/stato")):
            if any(p.poll() is not None for p in processi):
                fine("Navi non è partito: guarda i messaggi qui sopra.")
            if time.time() > limite:
                fine("Navi ci mette troppo a partire.")
            time.sleep(0.4)
        di(f"\n  Navi è pronto: {APP}\n  Per fermarlo premi Ctrl+C o chiudi questa finestra.\n")
        if "--senza-browser" not in sys.argv:
            webbrowser.open(APP)
        while all(p.poll() is None for p in processi):
            time.sleep(1)
        di("Una parte di Navi si è fermata: spengo anche l'altra.")
    except KeyboardInterrupt:
        di("\nNavi si è spento. I dati restano salvati.")
    finally:
        for p in processi:
            if p.poll() is None:
                p.terminate()
        for p in processi:
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
