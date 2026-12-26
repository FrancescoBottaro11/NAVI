# Marine engines 101

## The engine

A large ship has a two-stroke diesel engine as tall as a small building, with 5 to 12 cylinders, turning slowly (about 80 to 130
revolutions a minute) and coupled straight to the propeller. It runs for weeks on end.

The air goes round like this: **filter → turbocharger → cooler → cylinders → exhaust → turbine**. The turbocharger uses the exhaust gas
to push more air into the engine. The cooler cools it, because cold air carries more oxygen.

## How much it drinks

The number that matters is **specific fuel consumption** (SFOC), in grams of fuel per kilowatt-hour: the ship's litres per 100 km.
A 10,000 kW engine at 170 g/kWh burns about 41 tonnes a day. A single extra gram is 0.24 tonnes a day, about 150 dollars with fuel at
$640 a tonne.

## Why reading the consumption is not enough

An engine in the tropics burns more than in the North Sea even when it is perfectly healthy. So two things are done:

1. it is **corrected to ISO conditions**: how much it would have burned with air and water at 25 °C;
2. it is compared with the **shop test**, the readings taken at the factory with the engine new, at the same load.

The difference is the waste.

## Where the waste comes from

| What happens | How it shows |
|---|---|
| Fouled air cooler | the air gets through with difficulty and stays hot |
| Fouled turbine or compressor | the turbocharger delivers less air |
| Worn injector | one cylinder alone has hotter exhaust gas |
| Worn piston rings | one cylinder alone compresses less |
| Late injection | low peak pressure on every cylinder |
| Fouled hull | the engine is fine but the ship goes slower |
| Faulty sensor | consumption looks absurd and everything else is normal |

Today an engineer exports these numbers into a spreadsheet and looks for the cause by hand. NAVI looks at all of them together.

## The settings

- **Peak firing pressure (Pmax).** The higher it is, the less fuel is burned: about 0.20 to 0.25 g/kWh for every bar. Beyond the limit
  the engine is damaged.
- **Compression ratio** and **exhaust valve timing**, on electronically controlled engines. Smaller effects.

Raising the pressure also raises **NOx**, the smog-forming gases, and those have a legal limit. So the right question is: what is the
lowest consumption **without exceeding any limit?**

## Constrained Bayesian optimisation

Every trial on an engine costs time and carries a risk, so few are made. The program:

1. starts from today's settings, which are safe;
2. builds an estimate of consumption and limits, knowing how uncertain it is;
3. picks the trial that teaches the most, but only where it is almost sure to stay within the limits;
4. updates the estimate and repeats, until another trial is not worth it.

In NAVI the trials are made on a simulated engine. The next step, with real data, is to make them on board.

## How much is really saved

The IMO, the UN agency for shipping, indicates **1 to 3%** of fuel for engine tuning. Settings alone are usually worth 1 to 4 g/kWh.
Promising more, without measurements, does not stand up in front of a shipowner.

## Words of the trade

VLSFO, HSFO, MGO: fuels, from the most used to the cleanest and dearest. **ETS**: ships calling at European ports pay for CO₂. **ECA**:
sea areas with stricter sulphur limits, including the Mediterranean since 2025. **CII**: the A to E rating each ship gets for CO₂.
**Chief Engineer**: the officer in charge of the engine room. The others are on the Learn page.
