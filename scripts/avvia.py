"""Deprecated name, kept so old instructions still work: use `python scripts/start.py`."""
import pathlib
import runpy

print("Note: scripts/avvia.py is deprecated, use scripts/start.py.")
runpy.run_path(str(pathlib.Path(__file__).with_name("start.py")), run_name="__main__")
