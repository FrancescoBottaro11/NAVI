# Where the numbers come from

**How to read it.** The research dates from December 2026. Most documents were read as **excerpts returned by search engines, without
opening the whole document**, and several manuals are unofficial copies. Before a trial on a real engine every value must be checked
against that engine's manual.

- **Found**: the value appears in an excerpt attributed to the source shown.
- **Estimate**: engineering reasoning, no source. To be calibrated on real measurements.

## ISO correction (`physics/iso.py`)

| What | Value | Status |
|---|---|---|
| Reference | air 25 °C, water 25 °C, 1000 mbar, 42,700 kJ/kg | Found, [MAN S60MC-C8 guide](https://engine.od.ua/ufiles/MAN-S60mc-c8.pdf) |
| Pmax, Pcomp, Pscav, gas after the valves | coefficients per °C of air and water | Found, [Mitsui MAN B&W manual](https://www.scribd.com/document/951898228/MITSUI-MAN-B-W-Main-Engine-Operation-and-Data-VOL-1-M1-1), [6S60MC 706](https://www.scribd.com/document/369705582/MAN-B-W-6S60MC-706) |
| Consumption | +0.71% per +10 °C of air, +0.41% per +10 °C of water, −0.05% per +10 mbar | Found, [MAN S60MC-C8 guide](https://engine.od.ua/ufiles/MAN-S60mc-c8.pdf) |
| Gas after the turbine | 1.6 °C per °C of air, 0.1 per °C of water | Found, same guide |
| Gas before the turbine, WinGD engines | same coefficients as gas after the valves, same as MAN | Estimate |

Two consumption corrections are used, chosen per engine (`iso_pmax_mode`; default: adjusted for electronic engines, unadjusted for camshaft engines).

| What | Value | Status |
|---|---|---|
| Unadjusted Pmax | +0.71% per +10 °C air, +0.41% per +10 °C cooling water, −0.05% per +10 mbar | Found, MAN project guide |
| Adjusted Pmax | +0.20% per +10 °C air, +0.60% per +10 °C cooling water, −0.05% per +10 mbar | Found, MAN project guide |
| Pressures (Pscav, Pcomp, Pmax) and barometric pressure | scaled by 1000 / ambient mbar | Estimate: first-order, more ambient pressure means proportionally more trapped air |
| Installed back pressure above 300 mmH₂O (scrubber, SCR) | +0.5 g/kWh per +300 mmH₂O, only for a declared structural value | Found, MAN project guide; live fouling is never removed |
| Air cooler ΔT | scavenge air temperature − cooling water inlet, accepted from 0 to 45 °C | Definition; the 45 °C limit is an estimate |

## Diagnosis (`data/faults.py`)

| What | Value | Status |
|---|---|---|
| 1 bar less of peak pressure | +0.20 to 0.25 g/kWh | Found, [MAN PMI](https://man-es.com/docs/default-source/document-sync/what-is-pmi-vit-pmi-autotuning-eng.pdf), [ABS](https://ww2.eagle.org/content/dam/eagle/advisories-and-debriefs/ABS_Energy_Efficiency_Advisory.pdf) |
| Turbocharger efficiency from 67 to 64% | +2 g/kWh | Found, [S60MC6 guide](https://engine.od.ua/ufiles/MAN-S60mc6.pdf) |
| Cooling water +10 °C | +1.0 g/kWh | Found, [MAN 5510-0074](https://www.man-es.com/docs/default-source/marine/tools/5510-0074-03.pdf) |
| Balanced cylinders | Pmax and Pcomp within ±3 bar of the average | Found, [queseas](https://www.queseas.com/t/rules-for-the-proper-evaluation-of-m-e-performance-two-stroke-man-es/663) |
| Unknown-anomaly hypothesis | prior 0.03, 4 sigma wide on every reading | **Estimate** |
| Signature error and confidence cap | 25% of the signature; at most 90% (95% for engines tagged with calibrated signatures) | **Estimate** |
| Cost range | ±1.64 × 1.0 g/kWh of consumption noise (90%); hull: interquartile range of the calm-sea speed loss | **Estimate** |
| NOx limit of demo and new vessels (n < 130 rpm) | 14.4 g/kWh Tier II, 17.0 g/kWh Tier I | MARPOL Annex VI, Regulation 13 |
| Range without a Technical File | Pmax and VIT offset at most +4 bar, injection advance at most +1.2° | **Estimate**, cautious |
| Measurements used by the search | within ±10% load; the nearest up to ±25% with doubled uncertainty | Design choice |
| Optimiser safety | Bonferroni bound at least 97.5% to try and to advise; permanent real-vessel setting needs 0.15 g/kWh proven at 95% | **Estimate** |
| Uncertainty floor | 25% of the expected drift while there are fewer than 2d+3 points | **Estimate** |
| Speed loss when the noon report gives none | cube law around the service speed, taken at 75% load | ISO 19030-3 style approximation; reference load an **estimate** |
| Days used for the hull | last 30 days, 12 h under way, Beaufort ≤ 4 (≤ 5 if fewer than 7), draught within 15% of the median; at least 7 | **Estimate** |
| Hull cleaning confirmed | at least 2 points of speed won back | **Estimate** |
| Verified saving | up to 3 readings before and after within ±10% load; 95% range ±1.96 σ √(1/n₁+1/n₂); confirmed when the lower 90% bound passes 0.2 g/kWh, or two or more readings average 0.4 g/kWh | **Estimate** |
| **How much each fault moves each value** | the whole signature table | **Estimate** |
| **Measurement uncertainty, fault frequency, job duration** | | **Estimate** |

The confidence percentage holds inside this model only. The tests of the program use a simulator built with the same signatures: they
show that the calculation is right, not how good it is on real engines.

## Settings and limits (`physics/twin.py`)

| What | Value | Status |
|---|---|---|
| Panel range for peak pressure | ±20 bar (NAVI stops at −6 / +12) | Found, [MOP Description](https://www.scribd.com/document/749352579/MOP-Description-1008) |
| Pmax − Pcomp | 40 bar, 50 on ME-C10.6 engines | Found, [Hitachi circular](https://hzme.hitachizosen.co.jp/sitekanri/media/2023/09/HSD-B17101-R1J.pdf) |
| Turbocharger speed | alarm at 0.97 of the maximum | Found, [WinGD X92](https://www.wingd.com/en/documents/x92/usual-values-and-safeguard-settings/) |
| NOx limits | Tier I 17.0, Tier II 14.4, Tier III 3.4 g/kWh below 130 rpm | Found, [DieselNet](https://dieselnet.com/standards/inter/imo.php) |
| NOx, temperature, compression, exhaust valve timing per unit of adjustment | | **Estimate** |

**Important.** On board the engine's **NOx Technical File** rules: a setting may be possible on the panel and not allowed by the
certificate. Every change is written in the engine's record book of parameters ([NOx Technical Code](https://www.liscr.com/marketing/liscr/media/liscr/online%20library/maritime/nox-technical-code-2008,-as-amended.pdf)).
NAVI does not know that document until someone enters its limits.

## Constrained Bayesian optimisation (`physics/optimizer.py`)

Method: Gaussian processes for consumption and limits, expected improvement weighted by the probability of respecting the constraints,
trials only near points already known to be safe. Related work:
[Vlaswinkel, Antunes, Willems](https://arxiv.org/abs/2503.20493), engine calibration with pressure limits, in simulation;
[safe optimisation with bounded steps on the PSI accelerators](https://arxiv.org/html/2203.13968), on real machines.

A research work at CNRS mentioned to the authors was not found, so it is **neither used nor cited** here. To ask for: DOI or PDF, kernel
of the Gaussian process, acquisition function, treatment of constraints. Those are the three points to replace in `optimizer.py` and `gp.py`.

## Money and rules (`physics/costs.py`)

| What | Value | Status |
|---|---|---|
| Fuels, Rotterdam, 24 December 2026 | VLSFO 641.5, HSFO 562.5, MGO 987.5 $/t | Found, [Ship & Bunker](https://shipandbunker.com/prices) |
| LNG, Rotterdam, 18 December 2026 | 1279 $/t | Found, [Engine](https://www.engine.online/news/recap-2026-gulf-war-nearly-triples-lng-bunker-prices-before-late-year-retreat-85af) |
| EU CO₂ | 89.75 €/t | Found, [ICE](https://www.ice.com/products/197/EUA-Futures/data) |
| Exchange rate | 1.0695 $ per € | Found, [ECB](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) |
| Ships and the EU carbon market | 100% between EU ports, 50% to or from the EU | Found, [European Commission](https://climate.ec.europa.eu/areas-action/transport-decarbonisation/reducing-emissions-shipping-sector/faq-maritime-transport-eu-emissions-trading-system-ets_en) |
| CII rating | formula and thresholds | Found, [MEPC.353(78)](https://wwwcdn.imo.org/localresources/en/KnowledgeCentre/IndexofIMOResolutions/MEPCDocuments/MEPC.353(78).pdf) |
| CII lines and boundaries, all vessel types including LNG carriers | per type, capacity cap 279,000 DWT for bulk carriers, 65,000 DWT floor for small LNG carriers | Found, MEPC.353(78) and MEPC.354(78) |
| CII reduction factors 2023 to 2030 | 5 to 21.5% | Found, MEPC.400(83) |
| Auxiliary engines and boilers | 8% of main engine fuel when noon reports give no total | **Estimate**, editable per vessel |
| FuelEU Maritime well-to-wake intensities | HSFO 91.70, VLSFO 92.99, MGO 92.70, LNG diesel cycle 76.40, LNG Otto cycle 82.40 gCO₂e/MJ (four-stroke Otto uses the two-stroke value: simplification) | From FuelEU Regulation (EU) 2023/1805 Annex II, to be re-checked on the official text |
| FuelEU limit | 91.16 gCO₂e/MJ less 2% from 2025, 6% from 2030 | Found, Regulation (EU) 2023/1805 |
| FuelEU surplus price | 100 €/tCO₂e | **Estimate** of pooled surplus, editable in Settings |
| LNG methane slip | diesel cycle 0.2%, two-stroke Otto 1.7%, four-stroke Otto 3.1% of fuel mass; GWP100 CH₄ 28, N₂O 265 (AR5) | Found, EU MRV default factors |
| IMO global levy | not adopted: cost zero | Found, [DNV](https://www.dnv.com/news/2026/imo-mepc-85-outline-for-an-adjusted-ghg-framework/) |

Prices do not update by themselves: change them in Settings or in chat.

## Pitch claims

| Claim | What can be said |
|---|---|
| "Record $220B on fuel this year" | It is a Clarksons **projection** ([Ship & Bunker](https://shipandbunker.com/news/am/146068-ibia-2026-clarksons-research-sees-record-220-billion-bunker-bill-in-2026-as-ton-miles-rise)) |
| "12,000 engines on 3,000 ships" | **Accelleron** states it itself ([page](https://accelleron.com/digital-solutions/tekomar-xpert-engine)). It is total use, not the number of paying customers |
| How much is saved | **1 to 3%** of fuel ([IMO GreenVoyage2050](https://greenvoyage2050.imo.org/technology/engine-performance-optimization-automatic/)); 1 to 4 g/kWh from settings alone |
| Not to be used | averages of 3 to 4% and GESCO's "$45,000": Accelleron's pages contradict each other |

Closest competitor for the chat: [EngineMaster](https://github.com/enginemasterai-ux/marine-two-stroke-diagnostics). The large players (Accelleron, MAN, WinGD, Propulsion
Analytics) have the data and the trust of shipowners; no public Bayesian optimiser for tuning engines on board was found.

## Diagnostic benchmark (`backend/tests/benchmarks/`)

**This is misspecified simulation validation, not validation on real vessels.** A separate quasi-steady engine model (turbocharger balance,
cooler, simple cylinder cycle) that does not use NAVI's fault cards generates readings with field noise. 296 cases.

| Measure | Result | Gate |
|---|---|---|
| Recall, one fault | 96% | at least 80% |
| Recall, two faults | 81% | at least 70% |
| Recall, noon-sheet subset | 84% | reported only |
| False alarms on healthy engines | 1.7% | at most 5% |
| Confident (80% or more) wrong fault on unmodelled faults | 10% | at most 10% |
| Expected calibration error / Brier score | 0.047 / 0.099 | ECE at most 0.15 |

How much to trust it. The first run gave 74% recall and 25% overconfidence. Then, before the figures above:
- the benchmark model was corrected where it was physically incomplete (compressor fouling needs more speed; a leaking exhaust valve sends
  hot gas up the exhaust; coarse spray burns late), and one "unmodelled" case that was really a fouled turbine was replaced by a scavenge
  receiver leak;
- NAVI was changed: instrument errors are recognised in either direction, and a poor fit (chi-square, p < 0.01) caps the confidence at 75%.

The model's author also wrote the diagnosis, and the last gate is met with no margin. Real accuracy can only be measured on real,
labelled engine data.

## Settings-search benchmark (`backend/tests/benchmarks/test_bo_benchmark.py`)

**Misspecified simulation, not real-engine validation.** Four regimes, 20 seeds each, three settings of which one does nothing.

| Regime | Median regret g/kWh | Advice over a limit | Trials over a limit | 95% / 90% coverage of the saving | Idle setting left alone |
|---|---|---|---|---|---|
| Steeper pressure response | 0.09 | 0% | 5.2% | 90% / 90% | 100% |
| Shifted, asymmetric consumption valley | 0.23 | 0% | 0% | 100% / 100% | 100% |
| Twice the measurement noise | 0.09 | 0% | 0% | 100% / 95% | 100% |
| 1.5 bar from the Pmax limit at the start | 0.12 | 0% | 0.8% | 100% / 100% | 90% |

Gates: advice over a limit at most 5%, trials at most 8%, 95% coverage 85-100%, idle setting left alone at least 85%, median regret at most
0.25 (not applied to the tight-margin regime). The safety threshold (97.5%), the step (0.21 of each range) and the cost of moving a setting
(1 g/kWh per full range) were **tuned on this benchmark**, so these figures are optimistic for a new kind of engine.
