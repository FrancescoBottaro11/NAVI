"""What to do for each intent: which tools to call and how to tell the results.

Each plan is a generator: `r = yield Call(...)` asks for a tool and receives the result, `return Answer(...)` finishes. Numbers
always come from `r`. The server writes the confirmations of successful actions: they are not repeated here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from app import clock
from app.brain import entities as E
from app.brain.intents import Intent
from app.brain.text import contains, normalize, stems
from app.constants import LOCATION_TEXT


@dataclass
class Call:
    name: str
    arguments: dict = field(default_factory=dict)


@dataclass
class Answer:
    text: str = ""
    followups: list[str] = field(default_factory=list)
    # what would be done with a "yes" at the next message: {"intent", "data"}
    offer: dict | None = None
    # what is missing to finish: {"intent", "data", "needs"}
    pending: dict | None = None


@dataclass
class Ctx:
    payload: dict
    vessels: list[dict]  # named in this part of the message
    vessel: dict | None  # the one being discussed: {"id", "name"}

    @property
    def today(self) -> date:
        return date.fromisoformat(self.payload["now"]["date"])

    @property
    def arg(self) -> dict:
        return {"vessel": self.vessel["id"]} if self.vessel else {}

    @property
    def target(self) -> dict:
        return {"vessel": self.vessel["id"], "vessel_name": self.vessel.get("name", "")} if self.vessel else {}


# ------------------------------------------------------------------------------------------------------------- how to write


def n(v: float | None, dec: int = 0) -> str:
    if v is None:
        return "—"
    return ("−" if v < 0 and float(f"{v:.{dec}f}") != 0 else "") + f"{abs(v):,.{dec}f}"


def signed(v: float | None, dec: int = 1) -> str:
    return ("+" if (v or 0) > 0 else "") + n(v, dec)


def usd(v: float) -> str:
    """Money rounded the way a person would say it."""
    a = abs(v)
    if a >= 1_000_000:
        return f"${n(v / 1e6, 1 if a < 10e6 else 0)} million"
    step = 1000 if a >= 20_000 else 100 if a >= 5000 else 10 if a >= 100 else 1
    r = int(a / step + 0.5) * step  # half up, like the interface
    return f"${n(-r if v < 0 else r)}"


def low(name: str) -> str:
    """Lowercase first letter inside a sentence, except acronyms."""
    return name if len(name) > 1 and name[1].isupper() else name[:1].lower() + name[1:]


def listing(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def sure(f: float) -> str:
    # The score says how well the readings match, not that the fault is certain
    return "most likely" if f >= 0.75 else "possibly"


def no(r: dict) -> bool:
    return isinstance(r, dict) and ("error" in r or "missing" in r)


def failed(r: dict, i: Intent, data: dict | None = None) -> Answer:
    """The tool said no: report the reason, or ask the question that is needed."""
    if "missing" in r:
        return Answer(r["question"], [str(x) for x in r.get("vessels", [])[:4]], pending={"intent": i.name, "data": data or i.data, "needs": r["missing"][0], "text": i.text})
    t = r["error"]
    if r.get("vessels"):
        t += " The vessels are " + listing(r["vessels"]) + "."
    return Answer(t)


def offer(intent: str, **data) -> dict:
    return {"intent": intent, "data": data}


# ------------------------------------------------------------------------------------------------------------------- fleet


def p_fleet(c: Ctx, i: Intent):
    r = yield Call("fleet_status", {"show": True})
    vessels, t = r["vessels"], r["totals"]
    if not vessels:
        return Answer("There is no vessel yet. Say “add the vessel…” with its name and engine power.")
    worst = vessels[0]
    if t["waste"]["usd_day"] <= 0:
        return Answer(f"The {t['vessels']} vessels are not wasting a measurable amount of fuel.", ["What should I look at today?"])
    text = (f"The fleet burns **{n(t['waste']['t_day'], 1)} tonnes a day** too much: about **{usd(t['waste']['usd_day'])} a day**, {usd(t['waste']['usd_year'])} a year.\n\n"
            f"The first one to look at is **{worst['name']}** ({low(worst['problems'][0]['name']) if worst['problems'] else 'cause to be found'}): it alone is worth {usd(worst['waste']['usd_day'])} a day.")
    doubtful = [v["name"] for v in vessels if v["health"] == "data"]
    if doubtful:
        text += f" On {listing(doubtful)} the measurement is not reliable, so I do not count its consumption."
    fine = [v["name"] for v in vessels if not v["problems"]]
    if fine and len(fine) < len(vessels):
        text += f" {listing(fine)} {'is' if len(fine) == 1 else 'are'} in good order."
    return Answer(text, [f"Why is {worst['name']} burning so much?", f"What problems does {vessels[1]['name']} have?" if len(vessels) > 1 else "", "Create the fleet report"],
                  offer=offer("diagnosis", vessel=worst["id"], vessel_name=worst["name"]))


def p_today(c: Ctx, i: Intent):
    r = yield Call("today_summary", {"show": True})
    if not r["items"]:
        return Answer("Nothing urgent today: no new problem and no due date.", ["How is the fleet?"])
    v = r["items"][0]
    if v["type"] == "confirmation":
        first = f"A proposal is waiting for your ok: {low(v['text'])}."
    elif v["type"] == "due":
        first = f"Start with a job due on {v['vessel']}: {low(v['text'])}, {v.get('value', '')}."
    elif v["type"] == "data":
        first = f"Start with {v['vessel']}: {low(v['text'])}. Until this is fixed, its other numbers cannot be used."
    else:
        first = f"Start with **{v['vessel']}**: {low(v['text'])}" + (f", {usd(v['usd_day'])} a day." if v.get("usd_day") else ".")
    total = len(r["items"]) + r["more"]
    questions = [x["question"] for x in r["items"] if x.get("question")]
    return Answer(f"{first}\n\nThere are {total} things to look at in all, most important first." if total > 1 else first, list(dict.fromkeys(questions))[:3])


def p_vessel(c: Ctx, i: Intent):
    r = yield Call("get_vessel", {**c.arg, "show": True})
    if no(r):
        return failed(r, i)
    name = r["name"]
    target = {"vessel": r["id"], "vessel_name": name}
    if r["health"] == "no_data":
        return Answer(f"There is no measurement of {name} yet. Attach a file here with the paperclip, or use the Data page.", ["Open the data page"])
    if r["health"] == "data":
        return Answer(f"On **{name}** there is a figure I do not trust: {low(r['problems'][0]['name']) if r['problems'] else 'the values do not add up'}. The instrument must be checked before judging the engine.",
                      [f"Explain the problem on {name}", f"Write to {name}"], offer=offer("diagnosis", **target))
    if not r["problems"]:
        text = f"**{name}** is in good order: it burns {n(r['sfoc'], 1)} g/kWh, the new engine burned {n(r['sfoc_expected'], 1)}."
        if r["savings"]["items"]:
            text += saved(r["savings"])
        return Answer(text + " We can try to make it burn even less: shall I look for better settings?", [f"Optimize {name}", f"Trend of {name}"], offer=offer("optimize", **target))
    text = (f"**{name}** wastes about **{usd(r['waste']['usd_day'])} a day** ({n(r['waste']['t_day'], 1)} tonnes). " +
            ("The problem is: " if len(r["problems"]) == 1 else "The problems are: ") + listing([low(p["name"]) for p in r["problems"]]) + ".")
    return Answer(text, ["Why does it happen?", f"How much does {name} cost us?", f"Optimize {name}"], offer=offer("diagnosis", **target))


def p_position(c: Ctx, i: Intent):
    if not c.vessel:
        return (yield from p_fleet(c, i))
    r = yield Call("get_vessel", c.arg | {"show": True})
    if no(r):
        return failed(r, i)
    where = (f"is on the route {r['route_name']}" + (f", at {n(r['speed_knots'], 1)} knots" if r["speed_knots"] else "")) if r["route_name"] else "has no route entered"
    return Answer(f"**{r['name']}** {where}." + (" It is a demo vessel: the position is made up." if r["is_demo"] else ""), [f"How is {r['name']}?", "Open the fleet"])


def p_cii(c: Ctx, i: Intent):
    if not c.vessel:
        r = yield Call("fleet_status", {})
        rated = sorted((v for v in r["vessels"] if v["cii"]), key=lambda v: v["cii"]["rating"], reverse=True)
        if not rated:
            return Answer("I do not have enough noon reports to estimate the CII rating.")
        return Answer("Estimated CII ratings for this year: " + ", ".join(f"{v['name']} **{v['cii']['rating']}**" for v in rated) +
                      ".\n\nIt is the A to E rating on CO₂ emitted. One E, or three D in a row, requires an improvement plan. This is my estimate, not the official rating.",
                      [f"Why is {rated[0]['name']} burning so much?", "What is the CII?"])
    r = yield Call("get_vessel", c.arg)
    if no(r):
        return failed(r, i)
    v = r["cii"]
    if not v:
        return Answer(f"I do not have enough noon reports of {r['name']} to estimate the CII rating.")
    diff = (v["ratio"] - 1) * 100
    return Answer(f"**{r['name']}** is at rating **{v['rating']}** this year (estimate): it emits {n(abs(diff), 0)}% {'more' if diff > 0 else 'less'} CO₂ than the required level. Cutting fuel waste improves this rating too.",
                  [f"Optimize {r['name']}", "What is the CII?"])


# --------------------------------------------------------------------------------------------------------------- diagnosis


def _why(d: dict) -> str:
    signs = [f"{low(p['name'])} {'+' if p['delta'] > 0 else '−'}{n(abs(p['delta']), 0 if abs(p['delta']) >= 10 else 1)} {p['unit']}".rstrip() for p in d["evidence"][:3]]
    return f" The evidence is {listing(signs)} compared with {'the other cylinders' if d['cylinder'] else 'normal'}." if signs else ""


def _place(code: str) -> str:
    return LOCATION_TEXT.get(code, code)


def _unreliable(r: dict, d: list[dict]) -> str:
    """The warning that goes first whenever the latest measurement cannot be trusted."""
    cause = next((x for x in d if x["family"] == "measurement"), None)
    if cause:
        about = f"the likely cause is **{low(cause['name'])}** ({n(cause['confidence'] * 100)}% model confidence). {cause['plain']} To be sure: {low(cause['check'])}"
    else:
        about = r["warnings"][0] if r.get("warnings") else "the values do not add up with each other."
    return f"**Warning: do not trust this measurement of {r['vessel']}.** It is flagged as unreliable: {about}"


def p_diagnosis(c: Ctx, i: Intent):
    if not c.vessel:
        if re.search(r"\b(?:problem|fault|anomal|diagnos|defect)", normalize(i.text)):
            r = yield Call("diagnose", {"whole_fleet": True, "show": True})
            d = r["diagnoses"]
            if not d:
                return Answer("There are no open problems on any vessel.", ["How is the fleet?"])
            return Answer(f"There are {len(d)} open problems. The most expensive is on **{d[0]['vessel']}**: {low(d[0]['name'])}, about {usd(d[0]['cost']['usd_day'])} a day.",
                          [f"Explain the problem on {x['vessel']}" for x in d[:3]], offer=offer("diagnosis", vessel=d[0]["vessel_id"], vessel_name=d[0]["vessel"]))
        r = yield Call("fleet_status", {})
        if not r["vessels"]:
            return Answer("There is no vessel to check yet.")
        c.vessel = {"id": r["vessels"][0]["id"], "name": r["vessels"][0]["name"]}
    r = yield Call("diagnose", {**c.arg, "show": True})
    if no(r):
        return failed(r, i)
    name, d = r["vessel"], r["diagnoses"]
    target = {"vessel": r["vessel_id"], "vessel_name": name}
    if r["reliable"] is False:
        cause = next((x for x in d if x["family"] == "measurement"), None)
        text = _unreliable(r, d)
        if cause:
            text += f"\n\n**What to do:** {low(cause['remedy'])} It is done {_place(cause['location'])}, in {cause['duration']}."
        extra = {"diagnosis_id": cause["id"]} if cause else {}
        return Answer(text + "\n\nShall I draft a message to the vessel?", [f"Write to {name}", "Create the intervention", "How is the fleet?"], offer=offer("message", **target, **extra))
    if not d:
        text = f"On **{name}** I see no problem: it burns {n(r['sfoc'], 1)} g/kWh and the new engine burned {n(r['expected'], 1)}."
        if i.name == "data_trust":
            text = f"Yes: the latest measurement of **{name}** passes the reliability checks. " + text
        if r["warnings"]:
            text += " Note: " + low(r["warnings"][0])
        return Answer(text, [f"Optimize {name}", f"Trend of {name}"], offer=offer("optimize", **target))
    p = d[0]
    trusted = f"Yes, I have no reason to distrust the latest measurement of **{name}**. " if i.name == "data_trust" else ""
    if p["family"] == "hull":
        text = (f"The engine of **{name}** is fine: the problem is outside. {p['plain']} It loses {n(p['evidence'][0]['delta'], 1)}% of speed at the same power, "
                f"which costs about **{usd(p['cost']['usd_day'])} a day**, {usd(p['cost']['usd_year'])} a year.")
    elif p["fault"] == "unknown_anomaly":
        signs = listing([f"{low(e['name'])} {'+' if e['delta'] > 0 else ''}{n(e['delta'], 1)} {e['unit']}" for e in p["evidence"][:4]])
        text = f"On **{name}** the readings do not match any fault I know: {signs}. {p['why_fuel']} {p['check']}"
    else:
        start = (f"**{name}** burns **{n(r['excess_g'], 1)} g/kWh** more than the new engine: about **{usd(r['waste']['usd_day'])} a day**, {usd(r['waste']['usd_year'])} a year."
                 if r["excess_g"] else f"The consumption of **{name}** is still normal, but there is a problem.")
        text = f"{start}\n\nThe cause is {sure(p['confidence'])} ({n(p['confidence'] * 100)}% model confidence): **{low(p['name'])}**. {p['plain']}{_why(p)}"
        rest = (r["excess_g"] or 0) - (r["explained_g"] or 0)
        if rest >= 0.4 and len(d) == 1:
            text += f" This explains {n(r['explained_g'], 1)} g/kWh: the other {n(rest, 1)} may be measurement error or normal wear."
    text = trusted + text
    if len(d) > 1:
        text += "\n\nThere is also: " + listing([low(x["name"]) for x in d[1:]]) + "."
    job = next((x for x in p["interventions"] if x["status"] != "done"), None)
    if job:
        text += f"\n\nThe intervention is already planned: “{job['title']}”."
        return Answer(text, ["Show me the interventions", f"Write to {name}", f"Trend of {name}"], offer=offer("message", **target, diagnosis_id=p["id"]))
    if p["adjustable"]:
        retarded = p["fault"] == "retarded_injection"
        text += "\n\n**The good news:** it can be corrected with a setting, without dismantling anything. " + ("Shall I look for the best one?" if retarded else "Shall I draft the message to the vessel?")
        return Answer(text, [f"Optimize {name}", f"Show me the cylinders of {name}", f"Trend of {name}"],
                      offer=offer("optimize", **target) if retarded else offer("message", **target, diagnosis_id=p["id"]))
    text += f"\n\n**What to do:** {low(p['remedy'])} It is done {_place(p['location'])}, in {p['duration']}; {p['urgency']}. Shall I create the intervention?"
    return Answer(text, ["Create the intervention", f"Write to {name}", f"Show me the cylinders of {name}" if p["cylinder"] else f"Optimize {name}"],
                  offer=offer("create_intervention", **target, diagnosis_id=p["id"]))


# Question words a quantity may map to; "cooler_temp" is the scavenge air temperature rise across the cooler
_READABLE = {"cooler_temp": "dt_cooler"}


def p_measurements(c: Ctx, i: Intent):
    q = i.data.get("quantity") or E.quantity(i.text)
    if q == "cost":
        return (yield from p_savings(c, i))
    if q in ("load", "speed"):
        return (yield from p_vessel(c, i))
    if q == "slip":
        return (yield from p_trend(c, i))
    q = _READABLE.get(q, q)
    r = yield Call("get_measurements", {**c.arg, **({"quantity": q} if q else {}), "show": True})
    if no(r):
        return failed(r, i)
    name, m = r["vessel"], r["measurement"]
    when = clock.long_date(datetime.fromisoformat(m["taken_at"]))
    target = {"vessel": r["vessel_id"], "vessel_name": name}
    warning = ""
    if m["reliable"] is False:
        d = yield Call("diagnose", c.arg or {"vessel": r["vessel_id"]})
        warning = _unreliable({"vessel": name, "warnings": m["warnings"]}, d.get("diagnoses", [])) + " Shall I draft a message to the vessel?\n\n"
    offered = offer("message", **target) if warning else None
    if q and r["quantities"]:
        x = r["quantities"][0]
        verdict = "within the normal range" if x["status"] == "ok" else "a little outside the normal range" if x["status"] == "warning" else "far outside the normal range"
        return Answer(f"{warning}{x['name']} of **{name}**: **{n(x['iso'], x['decimals'])} {x['unit']}**, the new engine had {n(x['expected'], x['decimals'])}. It is {verdict}.\n\n"
                      f"{x['explanation']} (Measurement of {when}, at {n(m['load'] * 100)}% load, corrected to standard conditions.)",
                      [f"Write to {name}" if warning else f"Why is {name} burning so much?", f"Trend of the {low(x['name'])} of {name}"], offer=offered)
    out = [x for x in r["quantities"] if x["status"] != "ok"]
    text = (f"The latest measurement of **{name}** is of {when}, at {n(m['load'] * 100)}% load. " +
            (f"Outside the normal range: {listing([low(x['name']) for x in out])}." if out else "All values are within the normal range."))
    if out and not warning:
        offered = offer("diagnosis", **target)
    return Answer(warning + text, [f"Write to {name}" if warning else "Why does it happen?" if out else f"Optimize {name}", f"Show me the cylinders of {name}"], offer=offered)


def p_cylinders(c: Ctx, i: Intent):
    k = E.cylinder(i.text)
    r = yield Call("get_cylinders", {**c.arg, **({"cylinder": k} if k else {}), "show": True})
    if no(r):
        return failed(r, i)
    name = r["vessel"]
    if k:
        x = next(y for y in r["cylinders"] if y["n"] == k)
        problem = next((p["name"] for p in r["problems"] if p["cylinder"] == k), None)
        t = (f"Cylinder {k} of **{name}**: peak pressure {n(x.get('pmax'), 1)} bar ({signed(x.get('pmax_delta'))} from the average), compression {n(x.get('pcomp'), 1)} bar "
             f"({signed(x.get('pcomp_delta'))}), exhaust at {n(x.get('t_exh'))} °C ({signed(x.get('t_exh_delta'), 0)}). " + (f"The problem: **{low(problem)}**." if problem else "I see no problem."))
    elif r["problems"]:
        t = f"On **{name}** " + listing([f"cylinder {p['cylinder']} has this problem: {low(p['name'])}" for p in r["problems"]]) + ". The others work evenly."
    else:
        out = [x["n"] for x in r["cylinders"] if "alarm" in (x.get("pmax_status"), x.get("pcomp_status"), x.get("t_exh_status"))]
        t = f"The {len(r['cylinders'])} cylinders of **{name}** work evenly." if not out else f"On **{name}** these cylinders stray from the average: {listing([str(x) for x in out])}."
    return Answer(t, ["What should we do?" if r["problems"] else f"How is {name}?", f"Trend of {name}"],
                  offer=offer("diagnosis", vessel=r["vessel_id"], vessel_name=name) if r["problems"] else None)


_TREND_KEYS = {"cooler_temp": "dt_cooler"}


def p_trend(c: Ctx, i: Intent):
    q = i.data.get("quantity") or E.quantity(i.text) or "sfoc"
    q = "daily_fuel" if contains(normalize(i.text), "a day", "per day", "daily", "tonnes") and q == "sfoc" else _TREND_KEYS.get(q, q)
    months = i.data.get("months") or E.months_back(i.text) or 12
    r = yield Call("get_trend", {**c.arg, "quantity": q, "months": min(months, 36), "show": True})
    if no(r):
        return failed(r, i, {**i.data, "quantity": q, "months": months})
    d = r["end"] - r["start"]
    dec = max(r["decimals"], 0)
    threshold = {"sfoc": 0.6, "cost": 60, "slip": 1.0}.get(q, 0.05 * max(abs(r["max"]), abs(r["min"]), 1))
    period = "Over the last year" if months == 12 else f"Over the last {months} months"
    what = {"sfoc": "the extra consumption over the new engine", "cost": "the waste", "slip": "the speed lost to the hull"}.get(q, low(r["name"]) + (" (difference from the new engine)" if r["relative"] else ""))
    if abs(d) < threshold:
        t = f"{period} on **{r['vessel']}** {what} stayed stable, around {n(r['end'], dec)} {r['unit']}."
    else:
        t = f"{period} on **{r['vessel']}** {what} **{'rose' if d > 0 else 'fell'}** from {n(r['start'], dec)} to {n(r['end'], dec)} {r['unit']}."
        if q == "slip" and d > 0:
            t += " This is the typical sign of a fouling hull."
    name = r["vessel"]
    return Answer(t, ["Why does it happen?", f"Show me the waste of {name} in dollars" if q != "cost" else f"Optimize {name}", f"Trend of the hull of {name}" if q != "slip" else f"How is {name}?"],
                  offer=offer("diagnosis", vessel=r["vessel_id"], vessel_name=name))


def p_curve(c: Ctx, i: Intent):
    q, k = E.quantity(i.text), i.data.get("load") or E.load(i.text)
    allowed = {"sfoc", "pmax", "pcomp", "pscav", "t_exh", "tc_speed", "dp_cooler"}
    r = yield Call("engine_curve", {**c.arg, "quantity": q if q in allowed else "sfoc", **({"load": k} if k else {}), "show": True})
    if no(r):
        return failed(r, i)
    t = ""
    if k and r["expected"] is not None:
        t = f"When new, at {n(k * 100)}% load, the engine of **{r['vessel']}** had {n(r['expected'], r['decimals'])} {r['unit']}. "
    if r["best"]:
        t += (f"The point where it burns least per kWh is around **{n(r['best']['load'] * 100)}% load**: {n(r['best']['value'], 1)} g/kWh. "
              "Going slower still burns less in total, even if the engine works a little worse.")
    return Answer((t or f"Here is the {low(r['name'])} of **{r['vessel']}** at every load.") + " The line is the new engine, the dots are the measurements taken on board.",
                  [f"Why is {r['vessel']} burning so much?", f"Optimize {r['vessel']} at 60%"])


def p_compare(c: Ctx, i: Intent):
    ids = [v["id"] for v in c.vessels]
    discussed = c.payload["conversation_state"].get("vessel_in_discussion")
    if len(ids) == 1 and discussed:
        ids = [discussed["id"], *ids] if discussed["id"] not in ids else ids
    if len(ids) < 2:
        return Answer("Which vessels should I compare? Name two.", pending={"intent": "compare", "data": {}, "needs": "vessels", "text": i.text})
    r = yield Call("compare_vessels", {"vessels": ids[:4], "show": True})
    if no(r):
        return failed(r, i)
    v = sorted(r["vessels"], key=lambda x: -x["waste"]["usd_day"])
    a, b = v[0], v[-1]
    t = (f"**{a['name']}** wastes more: {usd(a['waste']['usd_day'])} a day against {usd(b['waste']['usd_day'])} for **{b['name']}**."
         if a["waste"]["usd_day"] > b["waste"]["usd_day"] else f"{a['name']} and {b['name']} waste the same.")
    if a["problems"]:
        t += f" The cause: {low(a['problems'][0]['name'])}."
    return Answer(t + " The engines differ, so what counts is how far each one is from its own new engine, not the consumption itself.",
                  [f"Why is {a['name']} burning so much?", f"Optimize {a['name']}"], offer=offer("diagnosis", vessel=a["id"], vessel_name=a["name"]))


def saved(s: dict) -> str:
    """The savings in words: verified and provisional are never added together."""
    provisional = s["provisional_usd_day"]
    verified = s["usd_day"] - provisional
    text = f" The savings already verified are worth {usd(verified)} a day." if verified else " There are no verified savings yet."
    return text + (f" Another {usd(provisional)} a day is provisional: a second measurement must confirm it." if provisional else "")


def p_savings(c: Ctx, i: Intent):
    t = normalize(i.text)
    pct = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", t)
    g = re.search(r"(\d+(?:\.\d+)?)\s*(?:g/kwh|grams?)", t)
    if not c.vessel or contains(t, "fleet", "in total", "total", "all vessels", "all ships"):
        r = yield Call("calculate_savings", {"whole_fleet": True, "show": True})
        x = r["savings"]
        text = f"Today the fleet wastes about **{usd(r['waste']['usd_day'])} a day**, {usd(r['waste']['usd_year'])} a year."
        if pct:
            text = f"{pct[1]}% of the whole fleet's fuel is worth about **{usd(r['one_percent_year'] * float(pct[1]))} a year**, on a fuel bill of {usd(r['fuel_bill_year'])}."
        text += saved(x) + (f" Together they have earned {usd(x['usd_so_far'])} so far." if x["usd_so_far"] else "")
        return Answer(text, ["Which vessel wastes most?", "Create the fleet report"], offer=offer("fleet"))
    r = yield Call("calculate_savings", {**c.arg, **({"percent": float(pct[1])} if pct else {}), **({"g_kwh": float(g[1])} if g else {}), "show": True})
    if no(r):
        return failed(r, i)
    name = r["vessel"]
    if r.get("scenario"):
        h = r["scenario"]
        return Answer(f"On **{name}**, {n(h['g_kwh'], 1)} g/kWh less is worth {n(h['t_day'], 2)} tonnes a day: about **{usd(h['usd_day'])} a day**, {usd(h['usd_year'])} a year. "
                      f"I use {usd(r['cost_per_tonne'])} a tonne, CO₂ included where it is paid.", [f"Optimize {name}"])
    s = r["waste"]
    text = (f"**{name}** wastes about **{usd(s['usd_day'])} a day** ({n(s['t_day'], 1)} tonnes): {usd(s['usd_year'])} and {n(s['co2_t_year'])} tonnes of CO₂ in a year."
            if s["usd_day"] else f"**{name}** is not wasting a measurable amount of fuel.")
    if r["waste_hull"]["usd_day"] and r["waste_engine"]["usd_day"]:
        text += f" Of this, {usd(r['waste_engine']['usd_day'])} comes from the engine and {usd(r['waste_hull']['usd_day'])} from the hull."
    if r["savings"]["items"]:
        text += saved(r["savings"])
    return Answer(text, [f"Why is {name} burning so much?", f"Optimize {name}", "And the whole fleet?"], offer=offer("optimize", vessel=r["vessel_id"], vessel_name=name))


# ------------------------------------------------------------------------------------------------------------- adjustments

_MOVES = {
    "pmax": ("raise peak pressure", "lower peak pressure"), "vit": ("raise peak pressure with the VIT", "lower peak pressure with the VIT"),
    "injection_timing": ("advance injection", "retard injection"), "compression_ratio": ("raise the compression ratio", "lower the compression ratio"),
    "exhaust_open": ("open the exhaust valve later", "open the exhaust valve earlier"), "exhaust_close": ("close the exhaust valve later", "close the exhaust valve earlier"),
}


def _changes(adjustments: list[dict]) -> str:
    """"raise peak pressure by 6.5 bar and open the exhaust valve earlier by 0.5°"."""
    items = []
    for v in adjustments:
        d = v["to"] - v["from"]
        if d:
            up, down = _MOVES.get(v["key"], (f"increase {low(v['name'])}", f"reduce {low(v['name'])}"))
            unit = "°" if v["unit"] == "°" else f" {v['unit']}" if v["unit"] else ""
            items.append(f"**{up if d > 0 else down} by {n(abs(d), 2 if abs(d) < 0.5 and round(abs(d), 1) != abs(d) else 1)}{unit}**")
    return listing(items)


def p_optimize(c: Ctx, i: Intent):
    k = i.data.get("load") or E.load(i.text)
    r = yield Call("optimize_adjustments", {**c.arg, **({"load": k} if k else {}), "show": True})
    if no(r):
        if "not reliable" in r.get("error", ""):
            return Answer(r["error"], [f"Write to {c.vessel['name']}" if c.vessel else "", "How is the fleet?"], offer=offer("diagnosis", **c.target))
        return failed(r, i, {**i.data, **({"load": k} if k else {})})
    name = r["vessel"]
    trial = r.get("next_trial")
    if not r["changes"] and r["mode"] == "trial_campaign":
        text = f"On **{name}** there are not enough onboard trials yet to recommend a permanent setting at {n(r['load'] * 100)}% load."
        if trial:
            text += f"\n\nThe suggested safe trial number {trial['number']} is to {_changes(trial['moves'])}, then take a full measurement and import it."
        for w in r["warnings"]:
            text += f"\n\n**Note:** {w}"
        return Answer(text, [f"How is {name}?", "How is the fleet?"])
    if not r["changes"]:
        return Answer(f"I looked for better settings for **{name}** at {n(r['load'] * 100)}% load, but today's are already fine: I find no gain I would trust.", [f"How is {name}?", f"Optimize {name} at 50%"])
    start = f"After {r['trial_count']} trials on the simulated engine" if r["mode"] == "simulated_demo" else "From the measurements taken so far"
    text = f"{start}, at {n(r['load'] * 100)}% load, on **{name}** it pays to {_changes(r['adjustments'])}.\n\n"
    text += f"The expected saving is **{n(r['saving_g_kwh'], 1)} g/kWh** (±{n(r['uncertainty_g_kwh'], 1)}): about **{usd(r['saving']['usd_day'])} a day**, {usd(r['saving']['usd_year'])} a year."
    tight = min(r["constraints"], key=lambda v: (v["limit"] - v["after"]) / max(abs(v["limit"]), 1)) if r["constraints"] else None
    if tight:
        text += f" All limits are respected; the closest is {low(tight['name'])}: {n(tight['after'], 1)} of {n(tight['limit'], 1)} {tight['unit']}."
    for w in r["warnings"]:
        text += f"\n\n**Note:** {w}"
    return Answer(text + "\n\nShall I apply it?", ["Apply the setting", f"Write to {name}", f"Optimize {name} at {'50' if r['load'] > 0.6 else '75'}%"],
                  offer=offer("apply", vessel=r["vessel_id"], vessel_name=name, optimization_id=r["id"]))


def p_apply(c: Ctx, i: Intent):
    r = yield Call("apply_adjustment", {**c.arg, **({"optimization_id": i.data["optimization_id"]} if i.data.get("optimization_id") else {})})
    if no(r):
        if "optimization" in r.get("missing", []):
            return Answer(r["question"], ["Yes, calculate it"], offer=offer("optimize", **c.target))
        return failed(r, i)
    return Answer("It is ready, only your ok is missing. I do not touch the engine: on board the Chief Engineer makes the change, in small steps." +
                  (" This is a demo vessel, so after your yes I also simulate the check measurement." if r["simulated"] else ""), ["Yes", "No", f"Write to {r['vessel']}"])


_LEVERS = [
    ("pmax", r"peak (?:firing )?pressure|pmax|p max|maximum pressure"), ("compression_ratio", r"compression|pcomp"), ("exhaust_open", r"exhaust (?:valve )?open\w*|open\w* (?:the )?exhaust"),
    ("exhaust_close", r"exhaust (?:valve )?clos\w*|clos\w* (?:the )?exhaust"), ("injection_timing", r"injection|fqs|timing"), ("vit", r"\bvit\b"),
]


def p_simulate(c: Ctx, i: Intent):
    t = normalize(i.text)
    unit = r"(bar|degrees?|deg|°|points?)"
    m = re.search(rf"(?:by|to|of)\s+([+-]?\d+(?:\.\d+)?)\s*{unit}?(?!\s*(?:%|percent))", t) or re.search(rf"([+-]?\d+(?:\.\d+)?)\s*{unit}", t)
    vessel = yield Call("get_vessel", c.arg)
    if no(vessel):
        return failed(vessel, i)
    levers = {v["key"]: v for v in vessel["settings"]}
    degrees = False
    k = next((k for k, rx in _LEVERS if re.search(rx, t) and k in levers), None)
    if k is None and re.search(_LEVERS[0][1], t):
        k = "vit" if "vit" in levers else "injection_timing" if "injection_timing" in levers else None
    if k is None and re.search(_LEVERS[4][1], t):
        k, degrees = "pmax" if "pmax" in levers else "vit" if "vit" in levers else None, True
    k = k or (i.data.get("lever") if i.data.get("lever") in levers else None)
    if k is None or m is None:
        names = listing([f"{low(v['name'])} (from {n(v['min'], 1)} to {n(v['max'], 1)}{' ' + v['unit'] if v['unit'] else ''})" for v in levers.values()])
        return Answer(f"On {vessel['name']} I can try changing {names}. Tell me which one and by how much, for example “what if I raise {low(next(iter(levers.values()))['name'])} by 3?”.")
    i.data["lever"] = k
    v = float(m[1])
    down = bool(re.search(r"\b(?:lower|decrease|reduce|drop|cut|retard)\w*", t))
    if degrees and (m[2] or "").startswith(("deg", "°")):
        v = round(v * 3.2 * 2) / 2  # on these engines timing is adjusted in bar: one degree is worth about 3 bar
    if not m[1].startswith(("+", "-")) and down:
        v = -v
    if k == "exhaust_open":  # the valve can only open earlier, which is a negative offset
        v = -abs(v)
    absolute = re.search(rf"\bto\s+\+?{re.escape(m[1])}", t) and not re.search(r"\bby\s+\+?\d", t)
    new = v if absolute else levers[k]["current"] + v
    r = yield Call("simulate_adjustment", {**c.arg, "adjustments": {k: round(new, 2)}, **({"load": q} if (q := E.load(i.text)) else {}), "show": True})
    if no(r):
        return failed(r, i)
    d, name = r["delta_g_kwh"], r["vessel"]
    change = _changes([{**levers[k], "from": r["from"][k], "to": r["to"][k]}])
    if not change:
        return Answer(f"{name} is already set like that: nothing would change.")
    start = f"{change[:2] + change[2].upper() + change[3:]} on **{name}**: "
    if abs(d) < 0.1:
        text = start + "consumption would stay practically the same."
    else:
        text = start + f"the engine would burn about **{n(abs(d), 1)} g/kWh {'less' if d < 0 else 'more'}**: {usd(r['saving']['usd_day'])} a day {'saved' if d < 0 else 'lost'}."
    broken = [x for x in r["constraints"] if not x["ok"]]
    if broken:
        items = []
        for x in broken:
            after, limit = round(x["after"], 1), round(x["limit"], 1)
            items.append(low(x["name"]) + (f" ({n(after, 1)} against {n(limit, 1)} {x['unit']})" if after != limit else " (by very little)"))
        text += f"\n\n**Do not do it:** it exceeds the limit of {listing(items)}."
    else:
        text += " The engine limits would be respected."
    return Answer(text + " This is an estimate from the physical model, not a trial on board. Shall I look for the best combination?", [f"Optimize {name}"],
                  offer=offer("optimize", vessel=r["vessel_id"], vessel_name=name))


# ----------------------------------------------------------------------------------------------------------- interventions

_GENERIC = set(stems("create schedule plan book arrange intervention interventions job maintenance do done on the vessel ship by before organise priority urgent high medium low port sea dock mark completed we have put add that one finished move postpone delete cancel"))


def _job_key(text: str, c: Ctx) -> set[str]:
    out = _GENERIC | {x for v in c.vessels + ([c.vessel] if c.vessel else []) for x in stems(v["name"])}
    months = {x for m in clock.MONTHS for x in stems(m)}
    return {x for x in stems(text) if x not in out | months and not x[0].isdigit()}


def _score(key: set[str], *texts: str) -> int:
    r = set(stems(" ".join(texts)))
    return sum(1 for w in key if w in r or any(len(w) >= 5 and x.startswith(w[:5]) for x in r))


_WHEN = (r"by|before|within|for next|next week|next month|this week|tomorrow|today|in \d|in (?:port|dry ?dock)|at sea|urgent\w*|asap|with (?:high|low|medium) priority|"
         r"in (?:january|february|march|april|may|june|july|august|september|october|november|december)|on (?:monday|tuesday|wednesday|thursday|friday|\d)")


def _title(text: str, c: Ctx) -> str:
    """"schedule hull cleaning on Grecale by March" → "Hull cleaning"."""
    t = re.sub(r"^\W*(?:please\s+)?(?:create|schedule|plan|book|arrange|organi[sz]e|add|log|put in|set up|we need to|we have to|we must|i need to)\s+(?:me\s+)?", "", text.strip(), flags=re.I)
    t = re.sub(r"^(?:an? |the )?(?:intervention|job)\s+(?:for |to |on )?(?=\w)(?!by\b|on \w+ by)", "", t, flags=re.I)
    if c.vessels:
        t = re.sub(r"\s*\b(?:on|for|at|of|aboard)\s+(?:the\s+)?(?:vessel\s+|ship\s+)?(?:" + "|".join(re.escape(v["name"]) for v in c.vessels) + r")\b", "", t, flags=re.I)
    t = re.sub(rf"\s*,?\s*\b(?:{_WHEN})\b.*$", "", t, flags=re.I)
    t = re.sub(r"^(?:an?|the)\s+", "", t.strip(" .,!?"), flags=re.I)
    if normalize(t) in ("", "intervention", "job", "it", "maintenance", "the intervention"):
        return ""
    return t[:1].upper() + t[1:]


def p_create_intervention(c: Ctx, i: Intent):
    when = E.due_date(i.text, c.today)
    extra = {k: v for k, v in {"priority": E.priority(i.text), "location": E.location(i.text), "due_date": when.isoformat() if when else None}.items() if v}
    diagnosis = i.data.get("diagnosis_id")
    title = "" if diagnosis else _title(i.text, c)
    if not diagnosis:
        r = yield Call("diagnose", c.arg)
        if "missing" in r:
            return failed(r, i)
        key = _job_key(i.text, c)
        open_ = r.get("diagnoses", [])
        best = max(((_score(key, d["name"], d["remedy"]), d) for d in open_), key=lambda x: x[0], default=(0, None))
        if best[0] >= 1:
            diagnosis = best[1]["id"]
        elif not key and open_:
            diagnosis = open_[0]["id"]
        elif not key or not title:
            return Answer(f"There are no open problems on {r.get('vessel', 'the vessel')}. Which job should I schedule?", pending={"intent": "create_intervention", "data": i.data, "needs": "title", "text": i.text})
    r = yield Call("create_intervention", {**c.arg, **({"diagnosis_id": diagnosis} if diagnosis else {"title": title}), **extra})
    if no(r):
        return Answer(r["error"] + " Do you want to change its due date?" if r.get("intervention_id") else failed(r, i).text, ["Show me the interventions"])
    v = r["intervention"]
    target = {"vessel": v["vessel_id"], "vessel_name": v["vessel"]}
    if v["due_date"]:
        return Answer("", [f"Write to {v['vessel']}", "Show me the interventions", "Undo"], offer=offer("message", **target, **({"diagnosis_id": v["diagnosis_id"]} if v["diagnosis_id"] else {})))
    return Answer("It has no due date yet: give me one, for example “by the end of the month”.", [f"Write to {v['vessel']}", "By the end of the month", "Undo"],
                  pending={"intent": "move", "data": {"intervention_id": v["id"], **target}, "needs": "due_date", "text": ""})


def _pick_intervention(c: Ctx, i: Intent):
    """Which intervention is meant: the one said, the one just mentioned, or the only open one. Returns (id, answer if unclear)."""
    if i.data.get("intervention_id"):
        return i.data["intervention_id"], None
    r = yield Call("get_interventions", {**({"vessel": c.vessels[0]["id"]} if c.vessels else {"whole_fleet": True}), "open_only": True})
    items = r.get("interventions", [])
    if not items:
        return None, Answer("There are no open interventions" + (f" on {c.vessels[0]['name']}" if c.vessels else "") + ".", ["What problems are there?"])
    key = _job_key(i.text, c)
    scores = sorted(((_score(key, v["title"], v["description"]), v) for v in items), key=lambda x: -x[0])
    if scores[0][0] and (len(scores) == 1 or scores[0][0] > scores[1][0]):
        return scores[0][1]["id"], None
    recent = next((e["id"] for e in reversed(c.payload["conversation_state"]["recent_things"]) if e["type"] == "intervention" and any(v["id"] == e["id"] for v in items)), None)
    if len(items) == 1:
        return items[0]["id"], None
    if recent and not c.vessels:
        return recent, None
    of_vessel = [v for v in items if c.vessel and v["vessel_id"] == c.vessel["id"]]
    if len(of_vessel) == 1:
        return of_vessel[0]["id"], None
    return None, Answer("Which intervention? " + "; ".join(f"“{v['title']}” ({v['vessel']})" for v in items[:5]) + ".", [v["title"] for v in items[:3]],
                        pending={"intent": i.name, "data": i.data, "needs": "intervention", "text": i.text})


def p_done(c: Ctx, i: Intent):
    chosen, early = yield from _pick_intervention(c, i)
    if chosen is None and c.vessel and early and "no open interventions" in early.text:
        d = yield Call("diagnose", c.arg)  # the job was not planned: create it and close it
        key = _job_key(i.text, c)
        best = max(((_score(key, x["name"], x["remedy"], x["plain"]), x) for x in d.get("diagnoses", [])), key=lambda x: x[0], default=(0, None))
        if best[0]:
            r = yield Call("create_intervention", {**c.arg, "diagnosis_id": best[1]["id"]})
            chosen = r.get("intervention", {}).get("id") or r.get("intervention_id")
    if chosen is None:
        return early
    r = yield Call("update_intervention", {"intervention_id": chosen, "status": "done"})
    if no(r):
        return failed(r, i)
    left = r["remaining_problems"]
    text = f"Still open on {r['vessel']}: {listing([low(x) for x in left])}." if left else f"{r['vessel']} has no other open problems."
    return Answer(text, ["How much have we saved?", f"Optimize {r['vessel']}", "Undo"])


def p_move(c: Ctx, i: Intent):
    when = E.due_date(i.text, c.today)
    chosen, early = yield from _pick_intervention(c, i)
    if chosen is None:
        return early
    if when is None:
        return Answer("To when should I move it?", ["By the end of the month", "In two weeks"], pending={"intent": "move", "data": {**i.data, "intervention_id": chosen}, "needs": "due_date", "text": i.text})
    r = yield Call("update_intervention", {"intervention_id": chosen, "due_date": when.isoformat()})
    return failed(r, i) if no(r) else Answer("", ["Show me the interventions", f"Write to {r['vessel']}", "Undo"])


def p_priority(c: Ctx, i: Intent):
    t = normalize(i.text)
    p = E.priority(i.text) or ("high" if contains(t, "raise", "high") else "low" if contains(t, "lower", "low") else None)
    chosen, early = yield from _pick_intervention(c, i)
    if chosen is None:
        return early
    if p is None:
        return Answer("Which priority: high, medium or low?", ["Set high priority", "Set low priority"])
    r = yield Call("update_intervention", {"intervention_id": chosen, "priority": p})
    return failed(r, i) if no(r) else Answer("", ["Show me the interventions", "Undo"])


def p_delete_intervention(c: Ctx, i: Intent):
    chosen, early = yield from _pick_intervention(c, i)
    if chosen is None:
        return early
    r = yield Call("delete_intervention", {"intervention_id": chosen})
    return failed(r, i) if no(r) else Answer("Shall I delete it? I need your confirmation.", ["Yes", "No"])


def p_interventions(c: Ctx, i: Intent):
    everything = contains(normalize(i.text), "done", "completed", "past", "all interventions", "finished")
    r = yield Call("get_interventions", {**({"vessel": c.vessel["id"]} if c.vessel else {"whole_fleet": True}), "open_only": not everything, "show": True})
    if no(r):
        return failed(r, i)
    v, where = r["interventions"], f" on {r['vessel']}" if r["vessel"] else ""
    if not v:
        return Answer(f"There is no work planned{where}.", ["What problems are there?", "And the whole fleet?"], offer=offer("diagnosis", **c.target))
    first = v[0]
    text = f"{'There is one job' if len(v) == 1 else f'There are {len(v)} jobs'}{where}. The first is “{first['title']}”" + (f" on {first['vessel']}" if not r["vessel"] else "")
    text += f", {'it was due on' if first['overdue'] else 'due by'} {clock.long_date(date.fromisoformat(first['due_date']))}." if first["due_date"] else ", with no due date."
    return Answer(text, ["Mark the first one as done" if len(v) > 1 else "Mark it as done", f"Write to {first['vessel']}"])


def p_dismiss(c: Ctx, i: Intent):
    r = yield Call("diagnose", c.arg)
    if no(r):
        return failed(r, i)
    d = r["diagnoses"]
    if not d:
        return Answer(f"There are no open problems on {r['vessel']}.")
    if len(d) > 1:
        scores = sorted(((_score(_job_key(i.text, c), x["name"]), x) for x in d), key=lambda x: -x[0])
        if scores[0][0] == scores[1][0]:
            return Answer("Which one? " + "; ".join(x["name"] for x in d) + ".", [f"Dismiss the problem: {low(x['name'])}" for x in d[:3]])
        chosen = scores[0][1]
    else:
        chosen = d[0]
    r = yield Call("update_diagnosis", {"diagnosis_id": chosen["id"], "status": "dismissed", "note": "Marked as a false alarm from the chat"})
    return failed(r, i) if no(r) else Answer("I will not report it again until you reopen it.", ["Undo", "How is the fleet?"])


# ------------------------------------------------------------------------------------------------- messages, reports, prices


def p_message(c: Ctx, i: Intent):
    t = normalize(i.text)
    free = re.search(r"\b(?:saying|to say|telling (?:them|the chief)|tell (?:them|the chief) that|that says)\b\s*(?:that\s+)?[:,]?\s*(.+)$|:\s*(.{8,})$", i.text, re.I)
    if free:
        sentence = (free[1] or free[2]).strip()
        r = yield Call("draft_message", {**c.arg, "text": sentence[0].upper() + sentence[1:] + ("" if sentence.endswith((".", "!", "?")) else ".")})
        return failed(r, i) if no(r) else Answer("", ["Undo"])
    arg = {**c.arg, **{k: i.data[k] for k in ("diagnosis_id", "optimization_id") if i.data.get(k)}}
    if len(arg) <= 1 and not contains(t, "measurement", "situation"):
        state = c.payload["conversation_state"]
        recent = next((e for e in reversed(state["recent_things"]) if e["type"] == "optimization"), None)
        about_settings = contains(t, "setting", "settings", "adjustment") or (state.get("brain") or {}).get("last", {}).get("intent") in ("optimize", "apply")
        if recent and (not c.vessel or c.vessel["name"] in recent["label"]) and about_settings:
            arg["optimization_id"] = recent["id"]
        else:
            r = yield Call("diagnose", c.arg)
            if "missing" in r:
                return failed(r, i)
            if r.get("diagnoses"):
                arg |= {"vessel": r["vessel_id"], "diagnosis_id": r["diagnoses"][0]["id"]}
    r = yield Call("draft_message", arg)
    return failed(r, i) if no(r) else Answer("", ["Undo", "Show me the interventions"])


def p_report(c: Ctx, i: Intent):
    fleet = contains(normalize(i.text), "fleet", "all vessels", "all ships", "overall", "complete") or not c.vessel
    r = yield Call("create_report", {"whole_fleet": True} if fleet else c.arg)
    return failed(r, i) if no(r) else Answer("", ["Undo", "How is the fleet?"])


def p_read_reports(c: Ctx, i: Intent):
    r = yield Call("get_reports", {"show": True})
    v = r["reports"]
    if v:
        return Answer(f"There {'is 1 report' if len(v) == 1 else f'are {len(v)} reports'}. The latest is “{v[0]['title']}”.")
    return Answer("There is no report yet. Shall I create one for the fleet?", ["Create the fleet report"], offer=offer("report"))


def _price_item(text: str) -> str | None:
    t = normalize(text)
    if contains(t, "co2", "ets", "allowance", "allowances", "emissions"):
        return "eu_co2_eur"
    if contains(t, "exchange rate", "euro dollar", "eur usd"):
        return "eur_usd_rate"
    f = E.fuel(text)
    return f"price_{f.lower()}" if f else None


def p_price(c: Ctx, i: Intent):
    item = i.data.get("item") or _price_item(i.text)
    v = i.data.get("value") or E.price(i.text)
    if v is None and (m := re.search(r"(\d+(?:[.,]\d+)*)", normalize(i.text).replace("co2", ""))):
        v = E.number(m[1])
    if item is None:
        return Answer("Which price should I change? VLSFO, HSFO, MGO, LNG or European CO₂?", ["VLSFO", "MGO", "HSFO"], pending={"intent": "price", "data": {"value": v} if v else {}, "needs": "item", "text": ""})
    if v is None:
        return Answer("What value should I set?", pending={"intent": "price", "data": {"item": item}, "needs": "value", "text": ""})
    if item.startswith("price") and E.currency(i.text) == "EUR":
        s = yield Call("get_settings", {})
        v = round(v * next(x["value"] for x in s["items"] if x["key"] == "eur_usd_rate"), 1)
    r = yield Call("set_price", {"item": item, "value": v})
    if no(r):
        return failed(r, i)
    return Answer(f"At this price the fleet's waste is worth {usd(r['fleet_waste']['usd_day'])} a day.", ["Undo", "How is the fleet?"])


def p_prices(c: Ctx, i: Intent):
    r = yield Call("get_settings", {"show": True})
    item = _price_item(i.text)
    x = next((y for y in r["items"] if y["key"] == item), None)
    when = clock.long_date(date.fromisoformat(r["price_date"]), with_year=True)
    if x:
        text = f"{x['name']}: **{n(x['value'], 2 if x['key'] == 'eur_usd_rate' else 0)} {x['unit']}**."
    else:
        text = "The calculations use " + listing([f"{y['name'].replace(' price', '')} at ${n(y['value'])}" for y in r["items"] if y["key"].startswith("price_")]) + " a tonne, plus European CO₂ where it is paid."
    return Answer(f"{text} Fuel prices are as of {when}, not live: if they change, tell me and I will update them.", ["Set VLSFO to 650", "What is European CO₂?"])


# ------------------------------------------------------------------------------------------------------ measurements, vessels

_MEASUREMENT_WORDS = {
    "sfoc": r"(?:specific )?(?:fuel )?consumption|sfoc", "pmax": r"pmax|p max|peak pressure", "pcomp": r"pcomp|p comp|compression(?: pressure)?",
    "pscav": r"pscav|p scav|scavenge(?: air)?(?: pressure)?", "t_exh": r"exhaust(?: temperature| temp)?", "t_before_tc": r"before (?:the )?turbine", "t_after_tc": r"after (?:the )?turbine",
    "tc_speed": r"(?:turbo|tc|turbocharger) (?:speed|rpm)", "dp_cooler": r"cooler (?:dp|pressure drop)", "dp_filter": r"filter (?:dp|pressure drop)", "backpressure": r"back ?pressure",
    "t_air": r"(?:intake )?air temperature", "t_water": r"(?:sea )?water(?: temperature)?",
}


def p_add_measurement(c: Ctx, i: Intent):
    t = normalize(i.text)
    values = {k: E.number(m[1]) for k, rx in _MEASUREMENT_WORDS.items() if (m := re.search(rf"\b(?:{rx})\b\s*(?:of|at|is|:|=)?\s*(\d+(?:[.,]\d+)?)", t))}
    values = {**i.data.get("values", {}), **values}
    k = i.data.get("load") or E.load(i.text)
    data = {**i.data, "values": values, **({"load": k} if k else {})}
    if len(values) < 2:
        return Answer("Give me the values, for example: “load 70%, consumption 171, peak pressure 160, compression 135”. If you have a file, attach it with the paperclip: it is more precise.",
                      pending={"intent": "add_measurement", "data": data, "needs": "values", "text": ""})
    if not k:
        return Answer("At what load was the engine running?", ["75%", "50%"], pending={"intent": "add_measurement", "data": data, "needs": "load", "text": ""})
    r = yield Call("add_measurement", {**c.arg, "load": k, "values": values})
    return failed(r, i, data) if no(r) else Answer("Check the values: I add them only after your yes. With so little data the diagnosis will be less certain.", ["Yes", "No"])


def p_import(c: Ctx, i: Intent):
    r = yield Call("import_file", {"vessel": c.vessels[0]["id"]} if c.vessels else ({"vessel": i.data["vessel"]} if i.data.get("vessel") else {}))
    if no(r):
        return failed(r, i)
    t = f"I read the file: {'one measurement' if r['measurements'] == 1 else str(r['measurements']) + ' measurements'}, {r['columns']} columns recognised."
    if r["conversions"]:
        t += " I made these conversions: " + ", ".join(r["conversions"]) + "."
    if r["ignored"]:
        t += " I did not understand: " + ", ".join(r["ignored"][:5]) + "."
    return Answer(t + f" Shall I add them to {r['vessel']}?", ["Yes", "No"])


def p_create_vessel(c: Ctx, i: Intent):
    t, d = normalize(i.text), dict(i.data)
    m = (re.search(r"(?:[Vv]essel|[Ss]hip)\s+(?:called\s+|named\s+)?[“\"']?([A-ZÀ-Ú][\w'À-ú]*(?:\s+[A-ZÀ-Ú][\w'À-ú]*)*)", i.text)
         or re.search(r"(?:called|named)\s+([a-zà-ú]{3,})", i.text, re.I))
    if m and "name" not in d and normalize(m[1]) not in ("with", "new", "the", "and"):
        d["name"] = m[1][0].upper() + m[1][1:]
    if m := re.search(r"(\d+(?:[.,]\d+)*)\s*(kw|mw|megawatts?|kilowatts?)", t):
        v = E.number(m[1])
        d["power_kw"] = v * 1000 if m[2].startswith("m") else v
    elif i.data.get("_needs") == "power_kw" and (m := re.search(r"(\d+(?:[.,]\d+)*)", t)):
        d["power_kw"] = E.number(m[1])
    if m := re.search(r"(\d+)\s*rpm", t):
        d["rpm"] = float(m[1])
    if m := re.search(r"(\d+)\s*cylinders?", t):
        d["cylinders"] = int(m[1])
    if f := E.fuel(i.text):
        d["fuel"] = f
    if contains(t, "camshaft"):
        d["control"] = "camshaft"
    d.pop("_needs", None)
    if not d.get("name"):
        return Answer("What is the vessel's name?", pending={"intent": "create_vessel", "data": d, "needs": "name", "text": ""})
    r = yield Call("create_vessel", {k: v for k, v in d.items() if k not in ("vessel", "vessel_name")})
    if "missing" in r:
        return Answer(r["question"], pending={"intent": "create_vessel", "data": d, "needs": "power_kw", "text": ""})
    if no(r):
        return failed(r, i)
    return Answer("Check the data and give me your ok. At first I will use a typical curve: reliable diagnosis needs the real shop test.", ["Yes", "No"])


def p_update_vessel(c: Ctx, i: Intent):
    t, changes = normalize(i.text), {}
    if contains(t, "fuel", "gas oil") or re.search(r"\b(?:to|use) (?:mgo|vlsfo|hsfo|lng)\b", t):
        if f := E.fuel(i.text):
            changes["fuel"] = f
    if m := re.search(r"[Cc]hief [Ee]ngineer.*?\b(?:is now|is|to)\s+([A-ZÀ-Ú][\w'À-ú]+(?:\s+[A-ZÀ-Ú][\w'À-ú]+)*)\s*$", i.text.strip(" .!")):
        changes["chief_engineer"] = m[1]
    if m := re.search(r"(\d{2,3})\s*(?:sea days|days at sea)|(?:sea days|days at sea).*?(\d{2,3})", t):
        changes["sea_days_per_year"] = int(m[1] or m[2])
    if m := re.search(r"(\d{1,3})\s*%?.*european voyages|(?:eu share|european (?:share|voyages)).*?(\d{1,3})", t):
        changes["eu_share"] = int(m[1] or m[2]) / 100
    if m := re.search(r"(?i)\brename\b.*?\bto\s+(.+)$", i.text.strip(" .!")):
        changes["name"] = m[1].strip()
    if not changes:
        return Answer("I can change fuel, Chief Engineer, sea days per year, share of European voyages and name. Tell me which one and the new value.")
    r = yield Call("update_vessel", {**c.arg, "changes": changes})
    return failed(r, i, i.data) if no(r) else Answer("Do you confirm the change?", ["Yes", "No"])


def p_delete_vessel(c: Ctx, i: Intent):
    if not c.vessels:
        return Answer("Which vessel should I delete? Write its name.", pending={"intent": "delete_vessel", "data": {}, "needs": "vessel", "text": i.text})
    r = yield Call("delete_vessel", {"vessel": c.vessels[0]["id"]})
    return failed(r, i) if no(r) else Answer("Warning: all its data will be lost and this cannot be undone. Do you confirm?", ["No", "Yes"])


# --------------------------------------------------------------------------------------------- memory, help, conversation


def p_name(c: Ctx, i: Intent):
    m = re.search(r"(?i)(?:my name is|call me)\s+([\wÀ-ú'-]+(?:\s+(?-i:[A-ZÀ-Ú])[\wÀ-ú'-]+)?)", i.text)
    r = yield Call("remember", {"text": m[1][0].upper() + m[1][1:], "is_name": True}) if m else Call("get_memories", {})
    return failed(r, i) if no(r) else Answer("", ["How is the fleet?", "What should I look at today?"])


def p_remember(c: Ctx, i: Intent):
    t = re.sub(r"(?i)^\W*(?:please\s+)?(?:remember|note|keep in mind|memori[sz]e|do not forget|don't forget)\b(?:\s+that|\s*[:,])?\s*", "", i.text).strip()
    if not t:
        return Answer("What should I remember?")
    r = yield Call("remember", {"text": t[0].upper() + t[1:], **({"vessel": c.vessels[0]["id"]} if c.vessels else {})})
    return failed(r, i) if no(r) else Answer("", ["What do you remember?", "Undo"])


def p_read_memories(c: Ctx, i: Intent):
    r = yield Call("get_memories", {})
    v = r["memories"]
    return Answer("You asked me to remember:\n\n" + "\n".join(f"- {x['text']}" for x in v) if v else "You have not asked me to remember anything yet. Try “remember that Libeccio goes into dry dock in March”.")


def p_forget(c: Ctx, i: Intent):
    v = c.payload["memories"]
    if not v:
        return Answer("I have no saved memories.")
    key = set(stems(re.sub(r"(?i)forget|delete|remove|erase|memor\w+|that", "", i.text)))
    scores = sorted(((len(key & set(stems(x["text"]))), x) for x in v), key=lambda x: -x[0])
    if len(v) > 1 and (not scores[0][0] or scores[0][0] == scores[1][0]):
        return Answer("Which memory should I delete?\n\n" + "\n".join(f"- {x['text']}" for x in v), [f"Forget that {low(x['text'])}" for x in v[:3]])
    r = yield Call("forget", {"memory_id": scores[0][1]["id"]})
    return failed(r, i) if no(r) else Answer("Shall I delete it?", ["Yes", "No"])


def p_glossary(c: Ctx, i: Intent):
    r = yield Call("search_knowledge", {"question": i.text})
    if not r["entries"]:
        return Answer("I cannot explain that one. I know the words about engines and fuel: for example SFOC, turbocharger, NOx, CII, hull.", ["What is SFOC?", "What is a turbocharger?", "How is the fleet?"])
    v = r["entries"][0]
    return Answer(f"**{v['title']}.** {v['text']}", [f"Explain: {low(x['title'])}" for x in r["entries"][1:3]] + ["How is the fleet?"])


def p_history(c: Ctx, i: Intent):
    r = yield Call("action_history", {})
    v = r["actions"][:6]
    states = {"executed": "done", "confirmed": "confirmed", "undone": "undone", "rejected": "rejected", "expired": "expired", "superseded": "replaced", "error": "failed"}
    text = "In this chat, latest first:\n\n" + "\n".join(f"- {x['description']} ({states.get(x['status'], x['status'])})" for x in v) if v else "I have not changed anything in this chat yet."
    return Answer(text, ["Undo the last one"] if any(x["undoable"] for x in v) else [])


def p_open(c: Ctx, i: Intent):
    t = normalize(i.text)
    pages = [("problems", "problem|diagnos"), ("optimize", "optimi[sz]|setting"), ("interventions", "intervention|job"), ("data", r"\bdata\b|import"), ("reports", "report"),
             ("settings", "settings page|setting|price"), ("fleet", "fleet|map|chart")]
    page = next((p for p, rx in pages if re.search(rx, t)), "vessel" if c.vessel else "fleet")
    if contains(t, "settings"):
        page = "settings"
    r = yield Call("open_page", {"page": page, **(c.arg if page in ("vessel", "optimize") else {})})
    return failed(r, i) if no(r) else Answer(f"Here is the {r['opened']} page." if page != "vessel" else f"Here is {r['opened']}.")


def p_undo(c: Ctx, i: Intent):
    if c.payload["open_proposals"]:
        return (yield from p_no(c, i))
    r = yield Call("undo_action", {})
    return failed(r, i) if no(r) else Answer("", [])


def p_yes(c: Ctx, i: Intent):
    p = c.payload["open_proposals"]
    if len(p) > 1:
        return Answer("There are several proposals: use the button of the one you want to confirm, so I do not get it wrong.")
    r = yield Call("decide_proposal", {"action_id": p[0]["action_id"], "decision": "confirm"})
    if no(r):
        return failed(r, i)
    after = {"apply_adjustment": ["How much have we saved?", "How is the fleet?"], "import_file": ["What does the measurement say?"], "add_measurement": ["What does the measurement say?"],
             "create_vessel": ["Open the data page"]}.get(r["kind"], ["How is the fleet?"])
    return Answer("", after, offer=offer("diagnosis", vessel=r["vessel_id"]) if r["kind"] in ("import_file", "add_measurement") else None)


def p_no(c: Ctx, i: Intent):
    for p in c.payload["open_proposals"]:
        r = yield Call("decide_proposal", {"action_id": p["action_id"], "decision": "reject"})
        if no(r):
            return failed(r, i)
    return Answer("" if c.payload["open_proposals"] else "All right, I will leave it.", ["How is the fleet?", "What should I look at today?"])


def _fixed(text: str, followups: list[str] | None = None, offered: dict | None = None):
    def f(c: Ctx, i: Intent):
        return Answer(text.replace("{name}", f" {c.payload['person_name']}" if c.payload.get("person_name") else ""), followups or [], offered)
        yield  # noqa: RET503 - makes the function a generator

    return f


EXAMPLES = ["How is the fleet?", "Why is Libeccio burning so much?", "Optimize Scirocco", "How much are we wasting?"]
p_help = _fixed(
    "I read the engine data of your vessels and help you burn less fuel. You can ask me to:\n\n- **understand**: how the fleet is doing, why a vessel burns too much, how it changed over time\n"
    "- **save**: look for better settings, try a “what if”, work out what it is worth\n- **act**: schedule and close interventions, write to the Chief Engineer, create reports, change prices, add measurements and vessels\n"
    "- **explain**: any word you do not know\n\nImportant things happen only after your yes. The others can be undone.", EXAMPLES)
p_greeting = _fixed("Hello{name}! Shall I tell you how the fleet is doing?", ["How is the fleet?", "What should I look at today?", "What can you do?"], {"intent": "fleet", "data": {}})
p_thanks = _fixed("You are welcome{name}.", ["What should I look at today?"])
p_yes_to_nothing = _fixed("All right. What would you like me to do?", ["How is the fleet?", "What should I look at today?"])
p_off_topic = _fixed("That is not my job: I look at vessel engines and the fuel they burn.", ["How is the fleet?", "What can you do?"])


def p_situation(c: Ctx, i: Intent):
    return (yield from (p_vessel if c.vessel else p_fleet)(c, i))


def p_unknown(c: Ctx, i: Intent):
    r = yield Call("search_knowledge", {"question": i.text})
    if r["entries"]:
        v = r["entries"][0]
        return Answer(f"**{v['title']}.** {v['text']}", ["How is the fleet?", "What can you do?"])
    return Answer("I am not sure what you need. Try other words, ideally with the vessel's name: for example “why is Libeccio burning so much?”.", EXAMPLES)


PLANS = {
    "fleet": p_fleet, "today": p_today, "vessel": p_vessel, "situation": p_situation, "position": p_position, "cii": p_cii, "diagnosis": p_diagnosis, "data_trust": p_diagnosis,
    "measurements": p_measurements, "cylinders": p_cylinders, "trend": p_trend, "curve": p_curve, "compare": p_compare, "savings": p_savings, "optimize": p_optimize, "apply": p_apply,
    "simulate": p_simulate, "create_intervention": p_create_intervention, "done": p_done, "move": p_move, "priority": p_priority, "delete_intervention": p_delete_intervention,
    "interventions": p_interventions, "dismiss": p_dismiss, "message": p_message, "report": p_report, "read_reports": p_read_reports, "price": p_price, "prices": p_prices,
    "add_measurement": p_add_measurement, "import": p_import, "create_vessel": p_create_vessel, "update_vessel": p_update_vessel, "delete_vessel": p_delete_vessel, "name": p_name,
    "remember": p_remember, "read_memories": p_read_memories, "forget": p_forget, "glossary": p_glossary, "history": p_history, "open": p_open, "undo": p_undo, "yes": p_yes,
    "yes_to_nothing": p_yes_to_nothing, "no": p_no, "help": p_help, "greeting": p_greeting, "thanks": p_thanks, "off_topic": p_off_topic, "unknown": p_unknown,
}
