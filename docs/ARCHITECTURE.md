# NAVI: architecture

NAVI reads engine data from ships, explains in plain words why an engine burns too much, and advises the settings that save fuel.
It is used from a chat: ask for something and NAVI does it, with the same agent engine as Toof.

This file records the decisions. Formulas and numbers with their sources are in [SOURCES.md](SOURCES.md), the explanation for people
new to shipping is in [MARINE_ENGINES_101.md](MARINE_ENGINES_101.md) (and on the Learn page), the importable file format is in
[DATA_FORMAT.md](DATA_FORMAT.md).

## 1. The full loop

1. **A measurement arrives** (file from the ship, typed in, watched folder): load, rpm, pressures, temperatures, consumption.
2. **It is corrected to ISO conditions**: the effect of hot air, warm water and a different fuel is removed.
3. **It is compared with the shop test**, that is, the same engine when new at the same load.
4. **Diagnosis**: the deviations are read together and the cause (or causes) that best explains them is searched, with its model confidence.
5. **Cost**: extra g/kWh → tonnes → US dollars a day, plus the cost of CO₂.
6. **Remedy**: a job to schedule, or a setting found by the Bayesian optimiser within the engine limits.
7. **Approval** by a person. NAVI never touches an engine: it prepares the setting sheet for the Chief Engineer.
8. **Verification**: the next measurement shows whether the promised saving arrived, and it goes into the savings account.

## 2. What comes from Toof

| Toof piece | In NAVI | What it does |
|---|---|---|
| `toof_agente` | `agent/loop.py` | the loop: at most 8 rounds, 90 s, checks after the answer |
| `toof_strumenti`, `toof_scritture` | `agent/tools.py`, `agent/writes.py` | tool catalogue, execution inside a savepoint |
| `toof_azioni.POLITICA` | `agent/actions.py` | one table: immediately with "Undo", or "Confirm" first |
| `toof_registro` | `agent/ledger.py` | one row per write, a key against duplicates |
| `toof_precondizioni` | inside `agent/actions.py` and `action_types.py` | on confirmation, nothing must have changed |
| `toof_risposta` | `agent/response.py` | two channels: the server writes outcomes, the model writes text |
| `toof_stato`, `toof_ricordi`, `toof_contesto`, `toof_capacita`, `toof_traccia`, `turno` | `agent/state.py`, `memories.py`, `context.py`, `capabilities.py`, `trace.py`, `turn.py` | vessel under discussion, memory, open page, permissions, trace, single transaction |
| `llm.get_llm()` | `agent/llm.py` | picks the model: `local` (no keys), `openai`, `anthropic` |

The difference: without keys Toof answers "not found" to almost everything. NAVI has a **local brain** (`brain/`) behind the same
interface as a model, `complete_with_tools`. It reads the same input, calls the same tools and writes the answer from the results. With
keys, one line in `.env` changes and the rest stays.

## 3. Layout

```
backend/app/
  agent/      the Toof engine ported to NAVI
  brain/      the local brain, no keys
  physics/    ISO, curves, diagnosis, costs, simulator, Bayesian optimiser
  services/   file import, watched folder, settings optimisation, views
  data/       demo fleet, glossary, fault cards
  routers/    API under /api/v1
frontend/src/ Next.js, React, Tailwind
scripts/      one-command local start (Windows, macOS, Linux)
```

## 4. Data

`Vessel` 1—1 `Engine` (shop test, limits, current settings) 1—N `Measurement` (values, cylinders, turbocharger, ambient) 1—N `Diagnosis`.
`NoonReport` (speed, miles, tonnes), `Intervention`, `Optimization` (trials, recommendation, constraints), `Report`,
`VesselMessage`, `Setting` (prices, CO₂). From the Toof engine: `Chat`, `Message`, `Turn`, `Action`, `Memory`, `Preference`.

Internal units: kW, rpm, bar absolute, °C, g/kWh, t/day, USD. MPa, kg/cm², °F and barg are accepted on input.

Databases created by the Italian version are upgraded in place on first start (`migrations.py`), in one transaction: if anything fails,
the database is left as it was.

## 5. Chat tools

Reading: `fleet_status`, `get_vessel`, `diagnose`, `get_cylinders`, `get_trend`, `engine_curve`, `compare_vessels`,
`calculate_savings`, `simulate_adjustment`, `get_measurements`, `get_interventions`, `get_optimizations`, `get_settings`,
`search_knowledge`, `get_memories`, `get_reports`, `action_history`, `today_summary`, `open_page`.

Writing:

| Tool | Policy |
|---|---|
| `optimize_adjustments` | immediately: it is only a saved calculation |
| `create_intervention`, `update_intervention`, `update_diagnosis`, `set_price`, `create_report`, `draft_message`, `remember` | immediately, with "Undo" for 24 hours |
| `apply_adjustment`, `add_measurement`, `import_file`, `create_vessel`, `update_vessel`, `delete_vessel`, `delete_intervention`, `forget` | "Confirm" first |
| `decide_proposal`, `undo_action` | decide actions already shown |

## 6. Demo fleet

Eight vessels named after the winds of the Mediterranean compass rose. Vessels and data are invented, engine types are realistic.
Each one shows a capability:

| Vessel | Story |
|---|---|
| Libeccio | fouled air cooler: the engine that wastes the most |
| Scirocco | late injection on all cylinders: fixed with a setting |
| Maestrale | a worn injector on cylinder 4 |
| Tramontana | fouled turbocharger turbine |
| Grecale | the engine is fine, the hull is fouled: it costs more than all the faults together |
| Levante | in order, with a saving already verified |
| Ostro | older engine, worn piston rings on two cylinders |
| Ponente | a faulty sensor: here NAVI says not to trust the data |

## 7. Look: the nautical chart

Colours and marks come from real nautical charts: sand-coloured land, light blue water, black ink, and **magenta**, the colour of
annotations on charts. Rule: **what NAVI writes or suggests is magenta**. The dark theme is the night palette of electronic charts.

- Mark: the Plimsoll disc, painted on a ship's side to show how deep she may be safely loaded. The safe limit is also the idea of the
  optimiser. The mascot is the disc afloat, with eyes above the waterline.
- Visual signature: the **engine chart**. Consumption against the settings is drawn like a seabed, areas beyond the limits are land,
  the trials are the track, the advice is the harbour.
- Red-orange only for waste and faults, green for savings, sand for "needs your ok", always with a label.
