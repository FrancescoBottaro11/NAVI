# NAVI: design

The direction is called **Load line**. NAVI looks for savings up to a limit and never past it. Ships have carried that idea on their
side for 150 years: the Plimsoll mark, a disc crossed by a line. The look comes from there and from the engine control room, not from
antique charts: dark petrol hull, white name on the bow, narrow draft marks, plain instrument panels.

Tokens and component classes are in `frontend/src/app/globals.css`, shared pieces in `components/Primitives.tsx`.

## Colour: one meaning each

| Colour | Means | Never used for |
|---|---|---|
| Petrol hull | the frame: navigation | content |
| Magenta | NAVI speaking, suggesting, or a search it can run | ordinary buttons |
| Amber | a person must look: approval, doubtful data, close to a limit | decoration |
| Red | waste, fault, limit exceeded, irreversible action | the latest reading, or anything that is merely new |
| Green | a verified gain, an engine in order | an expected saving |
| Blue | data in charts | states |
| Hatching | beyond the engine limits | anything else |

A state is always an icon and a word as well as a colour. Text reaches 4.5:1 in both themes. Data blue, red and magenta were checked for
colour-blind separation in both themes. Night is its own palette: magenta turns light, with dark text on it.

## Type: one family, three widths

Archivo, variable width. **Wide** capitals only for vessel names (`.ship-name`), as painted on the bow. **Narrow** for figures, with
tabular digits (`.figure`), like draft marks. **Normal** for reading. No second typeface.

## Where a number comes from

`OriginTag` uses the same five words everywhere: **Measured**, **Estimate**, **Simulated**, **Proposal**, **Verified**. A saving that rests
on one reading is **Provisional**. An expected saving is not green, because it has not happened.

Model confidence is shown as a match and a score ("High match, 90% score") with five marks rounded down, so 90% never looks full. It is a
score of the model, not a safety rating, and the words around it must not promise more ("most likely", not "almost certainly").

## Pages

- One main action per screen or card: solid ink, or magenta when NAVI does the work. Everything else is outlined or quiet.
- What matters comes first: the Chat page opens with the waste of the fleet and where it is, Fleet with the ranking, a vessel with its
  figures and the part at fault.
- **Problems** is a list and one open problem: beside the list on wide screens, under its row on small ones.
- Cylinders are rows and readings are columns: a sick cylinder is a red row, a drifting sensor a single red cell.
- Limits are bars with the load line across them. The hatched part is beyond it.
- Wide screens have a side bar, tablets a narrow one with names under the icons, phones four pages under the thumb and "More".
- NAVI opens beside the page when there is room and over it when there is not.

## Mark and movement

The mark stands wherever NAVI speaks. Its line rolls while NAVI works and an amber dot appears when it waits for a person. There is no
mascot. Other movement is limited to the engine drawing, the track of the trials and short transitions, all off with reduced motion.
