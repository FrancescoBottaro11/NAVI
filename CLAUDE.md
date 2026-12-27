# NAVI: notes for contributors

Read `docs/ARCHITECTURE.md` first. Interface, code and documents are in International Maritime English. The only Italian left on purpose:
the column names the importer recognises, the vessel names, and the upgrade of databases made by the Italian version.

## Commands

```bash
python scripts/start.py --no-browser                    # everything on: API 8100, interface 3100
cd backend && python -m pytest -q -n auto               # tests, about 15 s (requirements-dev.txt)
ruff check --config backend/pyproject.toml backend/app backend/tests scripts
cd frontend && npx tsc --noEmit && npm run build && npm run e2e
```

`BACKEND_ORIGIN` is read when a request is served (`frontend/src/app/api/v1/[...path]/route.ts`), so changing port needs no rebuild.

## Rules

- It must run on Python 3.11: no nested identical quotes in f-strings.
- The chat engine (`backend/app/agent`) comes from Toof. A new write = a tool in `writes.py`, its type in `action_types.py` with "Undo"
  or "Confirm", and a test.
- The text never says that something is done: outcomes are written by the server.
- NAVI applies nothing to a real engine, and its answers never suggest it does.
- A new technical number goes in `docs/SOURCES.md` with its source, or marked as an estimate.
- Names and data of the demo vessels are invented. Never data of real vessels or people in the repository.
- Never read or print `backend/.env`. Tests never call paid services.
- Look and words: follow `docs/DESIGN.md`. Magenta for what NAVI says, amber for "needs your ok", red for waste and faults, green only for
  verified gains, always with a label. Every number says if it is measured, estimated, simulated, proposed or verified.
