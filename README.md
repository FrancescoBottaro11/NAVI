# NAVI

NAVI reads engine data from ships, explains in plain words why an engine burns too much and proposes the settings that save fuel. It is
used from a chat: ask for something and NAVI does it. Delicate things are prepared and wait for your ok.

Everything runs on your computer, with no keys and no account. Eight invented vessels are included to try it.
NAVI is a decision support tool: it sends no command to any engine.

## Try it

You need [Python](https://www.python.org/downloads/) 3.11 to 3.14 and [Node.js](https://nodejs.org/) 20.9 or newer.

**Windows:** double click `start.cmd`. If Python or Node.js are missing, it offers to install them.

**macOS:** double click `start.command`.

**Linux:**

```bash
./start.sh
```

The first time it installs what is needed (a few minutes, with internet). Then it opens <http://localhost:3100> by itself.
Press Ctrl+C or close the window to stop it. Data stay in `backend/data/navi.db`. The old `avvia.*` launchers still work.

## Or with Docker

```bash
docker compose up
```

Then open <http://localhost:3100>. Data stay in the `navi-data` volume. There is no password, so the port is published only to this
computer. For a shared demonstration set `NAVI_DEMO_READONLY=true`: visitors can look and ask, not change anything.

## A first tour

On the first visit the chat page offers a five-step tour: fleet triage, a doubtful sensor, diagnosis to verified job, safe
optimization, and your own vessel. Settings, "Start guided tour", brings it back.

## What to ask

- "How is the fleet doing?"
- "Why is Libeccio burning too much?" and then "yes" to create the job
- "Optimize Scirocco", then "apply it" and confirm
- "What if I raise Pmax by 12 bar on Scirocco?"
- "Show me the cylinders of Ostro"
- "Can I trust Ponente's data?"
- "VLSFO is $700"
- "Undo"

You can also drop a CSV or Excel file with measurements or noon reports into the chat. The Data page has sample files to download.
To go back to day one: Settings, "Restart the demo". Vessels you added are kept.

## Using a hosted model

Without keys the local brain answers: it understands requests about engines but cannot hold a free conversation. With a key the same
chat, with the same tools and the same confirmations, uses OpenAI or Anthropic:

1. copy `backend/.env.example` to `backend/.env`
2. write `PROVIDER_MODE=openai` or `PROVIDER_MODE=anthropic`, and the key
3. restart NAVI: missing packages are installed by themselves
4. check it: Settings, "Test connection"

With `OPENAI_BASE_URL` set (Ollama, vLLM, LiteLLM) NAVI speaks Chat Completions; `OPENAI_API_STYLE` forces one of the two styles.

From then on your questions and the data needed to answer leave the computer for the chosen provider, and are billed. The connection has
only been tested with fake answers: the first try with a real key is still to be done.

## Before using it on a real ship

- NAVI commands no engine. It prepares the setting; on board the Chief Engineer decides.
- The curves of the demo engines are invented. For a real vessel, load its own shop test.
- How much each fault moves the values is largely an engineering estimate: it must be calibrated on real measurements and the maker's
  manuals. What is documented and what is estimated is in [docs/SOURCES.md](docs/SOURCES.md).
- Whoever opens the program sees everything: there is no password, and it answers only to this computer.

## Documents

- [docs/MARINE_ENGINES_101.md](docs/MARINE_ENGINES_101.md): how a marine engine works, from zero
- [docs/DATA_FORMAT.md](docs/DATA_FORMAT.md): the files NAVI can read
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how it is built and what comes from Toof
- [docs/SOURCES.md](docs/SOURCES.md): where numbers and rules come from
