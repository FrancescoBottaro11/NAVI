# Files NAVI can read

CSV (comma, semicolon or tab) or Excel `.xlsx`, up to 5 MB. The template to fill in is downloaded from the **Data** page.

- **One row per measurement**, with the quantity names on top, or **one column per measurement** with the names on the left.
- Names may be in English or Italian, as written on board: `Scav. air press.`, `Pmax cyl 3`, `Exh. temp cyl 5`, `Pmax cil 3`.
- The unit goes in brackets. NAVI converts MPa, kg/cm², °F and barg. Without a unit it uses the one in the table.
- Before importing, NAVI shows what it understood and which columns it skipped, and waits for your ok.

| Quantity | Unit |
|---|---|
| Date, time, vessel | |
| Load | % |
| Power | kW |
| Engine speed | rpm |
| Consumption, or specific consumption | kg/h, g/kWh |
| Lower calorific value (LCV) | kJ/kg |
| Intake air temperature and cooling water temperature | °C |
| Ambient pressure | mbar |
| Scavenge air pressure (Pscav) | bar absolute |
| Temperature before and after the turbine | °C |
| Turbocharger speed | rpm |
| Pressure drop across cooler and filter, back pressure | mmH₂O |
| For each cylinder: Pmax, Pcomp, exhaust temperature | bar, bar, °C |

At least load or power is needed. Without consumption the waste cannot be calculated. The more values there are, the firmer the
diagnosis: with few quantities NAVI says what is missing instead of guessing.

**Shop test.** Same format, one row per load (for example 50, 75, 100%). Mark it "It is the shop test" when importing.

**Watched folder.** Files put in `backend/data/inbox` are read by themselves (an existing `backend/data/in_arrivo` from the Italian
version keeps being used). If it is clear which vessel they belong to, the measurements are imported without asking and the file moves
to `processed`. Otherwise it moves to `review` and waits for you on the Data page. This serves to connect shipboard software that
exports files at regular intervals. The folder can be changed with `INBOX_DIR`.
