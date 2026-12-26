"""Start NAVI on this computer: `python scripts/start.py`, or double click start.cmd (Windows).

The first time it installs what is needed and builds the interface (a few minutes). After that it starts in seconds.
It never deletes data. Stop it with Ctrl+C or by closing the window. Uses only the Python standard library.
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

ROOT = Path(__file__).resolve().parent.parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
WINDOWS = os.name == "nt"
# Ports different from Toof's, so both programs can run together. The Italian variable names still work.
API_PORT = int(os.environ.get("NAVI_API_PORT") or os.environ.get("NAVI_PORTA_API") or 8100)
APP_PORT = int(os.environ.get("NAVI_APP_PORT") or os.environ.get("NAVI_PORTA_APP") or 3100)
API, APP = f"http://127.0.0.1:{API_PORT}", f"http://localhost:{APP_PORT}"


def say(t: str) -> None:
    print(t, flush=True)


def fail(t: str) -> None:
    say(f"\nERROR: {t}")
    # On macOS a double click would close the window before it can be read
    if sys.platform == "darwin" and sys.stdin.isatty():
        input("Press Enter to close… ")
    sys.exit(1)


def fingerprint(*paths: Path) -> str:
    h = hashlib.sha256()
    for p in paths:
        for f in sorted(x for x in (p.rglob("*") if p.is_dir() else [p]) if x.is_file()):
            h.update(f.relative_to(ROOT).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def outdated(stamp: Path, value: str) -> bool:
    return not stamp.exists() or stamp.read_text(encoding="utf-8").strip() != value


def run(command: list[str], folder: Path, error: str, environment: dict | None = None) -> None:
    if subprocess.run(command, cwd=folder, env=environment).returncode:
        fail(error)


def busy(port: int) -> bool:
    """Something answers on this port, or the system will not let us use it (Windows reserves some)."""
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            return True
    with socket.socket() as s:
        if not WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def free_port(start: int, excluded: int = 0) -> int:
    for port in range(start, start + 200):
        if port != excluded and not busy(port):
            return port
    fail("no free port found. Restart the computer and try again.")


def already_running() -> bool:
    """Is NAVI answering already? If the port is busy, wait a little: another window may be starting it right now."""
    deadline = time.time() + 12
    while busy(APP_PORT):
        if (answer(f"http://127.0.0.1:{APP_PORT}/api/v1/status") or {}).get("mode"):
            return True
        if time.time() > deadline:
            break
        time.sleep(1)
    return False


def answer(url: str) -> dict | None:
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=3) as r:
            return json.loads(r.read())
    except Exception:  # noqa: BLE001 - any error means "not yet"
        return None


def mode() -> str:
    value = os.environ.get("PROVIDER_MODE", "")
    env = BACKEND / ".env"
    if not value and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("PROVIDER_MODE="):
                value = line.split("=", 1)[1].strip().strip("\"'")
    return "local" if value in ("", "locale") else value


def prepare_backend() -> Path:
    env_dir = BACKEND / ".venv-local"
    py = env_dir / ("Scripts/python.exe" if WINDOWS else "bin/python")
    if not py.exists():
        say("Preparing Python (first time only)…")
        venv.create(env_dir, with_pip=True)
    base = BACKEND / "requirements.lock"
    files = [base if base.exists() else BACKEND / "requirements.txt"] + ([BACKEND / "requirements-models.txt"] if mode() != "local" else [])
    stamp, value = env_dir / ".installed", fingerprint(*files)
    if outdated(stamp, value):
        say("Installing the Python packages…")
        run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", *[a for f in files for a in ("-r", str(f))]], BACKEND, "could not install the Python packages. Check the connection and try again.")
        stamp.write_text(value, encoding="utf-8")
    return py


def prepare_frontend(node: str, npm: str) -> dict:
    environment = {**os.environ, "BACKEND_ORIGIN": API, "NEXT_TELEMETRY_DISABLED": "1"}
    stamp, value = FRONTEND / "node_modules" / ".installed", fingerprint(FRONTEND / "package-lock.json")
    if outdated(stamp, value):
        say("Installing the interface packages…")
        run([npm, "ci", "--no-audit", "--no-fund"], FRONTEND, "npm ci failed. Check the connection and try again.")
        stamp.write_text(value, encoding="utf-8")
    stamp, value = FRONTEND / ".next" / ".built", fingerprint(FRONTEND / "src", FRONTEND / "package-lock.json", FRONTEND / "next.config.ts")
    if outdated(stamp, value):
        say("Building the interface…")
        run([node, "node_modules/next/dist/bin/next", "build"], FRONTEND, "building the interface failed.", environment)
        stamp.write_text(value, encoding="utf-8")
    return environment


def main() -> None:
    global API_PORT, APP_PORT, API, APP
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    if not (3, 11) <= sys.version_info[:2] <= (3, 14):
        fail(f"Python 3.11 to 3.14 is needed, this is {sys.version.split()[0]}. Download it from https://www.python.org/downloads/")
    if already_running():
        say(f"NAVI is already running: {APP}")
        if not quiet():
            webbrowser.open(APP)
        return
    node, npm = shutil.which("node"), shutil.which("npm.cmd" if WINDOWS else "npm")
    if not node or not npm:
        fail("Node.js 20.9 or newer is needed. Download it from https://nodejs.org/")
    version = subprocess.run([node, "-p", "process.versions.node"], capture_output=True, text=True).stdout.strip()
    if tuple(int(x) for x in version.split(".")[:2]) < (20, 9):
        fail(f"Node.js 20.9 or newer is needed, this is {version}. Download it from https://nodejs.org/")
    py = prepare_backend()
    # Ports taken by other programs: pick other ones, without touching those programs
    API_PORT = free_port(API_PORT)
    APP_PORT = free_port(APP_PORT, API_PORT)
    API, APP = f"http://127.0.0.1:{API_PORT}", f"http://localhost:{APP_PORT}"
    environment = prepare_frontend(node, npm)

    say("Starting NAVI…")
    processes = [
        subprocess.Popen([str(py), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(API_PORT), "--log-level", "warning"], cwd=BACKEND),
        subprocess.Popen([node, "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", str(APP_PORT)], cwd=FRONTEND, env=environment, stdout=subprocess.DEVNULL),
    ]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        deadline = time.time() + 90
        while not (answer(f"{API}/api/v1/status") and answer(f"http://127.0.0.1:{APP_PORT}/api/v1/status")):
            if any(p.poll() is not None for p in processes):
                fail("NAVI did not start: see the messages above.")
            if time.time() > deadline:
                fail("NAVI is taking too long to start.")
            time.sleep(0.4)
        say(f"\n  NAVI is ready: {APP}\n  To stop it press Ctrl+C or close this window.\n")
        if not quiet():
            webbrowser.open(APP)
        while all(p.poll() is None for p in processes):
            time.sleep(1)
        say("A part of NAVI stopped: shutting down the other one too.")
    except KeyboardInterrupt:
        say("\nNAVI is off. Your data stay saved.")
    finally:
        for p in processes:
            if p.poll() is None:
                p.terminate()
        for p in processes:
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()


def quiet() -> bool:
    return "--no-browser" in sys.argv or "--senza-browser" in sys.argv


if __name__ == "__main__":
    main()
