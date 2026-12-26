"""What the person wants. Rules in order: the first match wins, so the most precise ones are at the top."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app.brain import entities as E
from app.brain.text import contains, normalize, similar, words


@dataclass
class Intent:
    name: str
    data: dict = field(default_factory=dict)
    text: str = ""  # the part of the message it comes from


_VERBS = (
    r"(?:create|schedule|plan|draft|write|tell|show|give|calculate|find|optimi[sz]e|change|set|send|mark|open|add|delete|remove|"
    r"compare|apply|notify|warn|move|postpone|remember|explain|generate|undo|update|simulate)"
)
_SPLIT = re.compile(rf"\s*(?:[;.!?]\s+|,?\s+(?:and\s+then|then|and\s+finally|finally|after\s+that)\s+|,\s*(?:and\s+)?(?={_VERBS}\b)|\s+and\s+(?=(?:also\s+)?{_VERBS}\b))", re.IGNORECASE)


def split(message: str) -> list[str]:
    """"Create the intervention and write to the ship" is two requests. "Compare Libeccio and Scirocco" is one."""
    parts = [p.strip(" ,;") for p in _SPLIT.split((message or "").strip()) if p and p.strip(" ,;.!?")]
    out: list[str] = []
    for p in parts:  # a piece too short to mean anything ("Hello", "please") stays with the next one
        if out and len(words(out[-1])) < 2:
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    return out[:3] or [message or ""]


_PLAN = r"(?:create|schedule|plan|book|arrange|organi[sz]e|add|log|open|put in|set up)"
_JOB = r"(?:intervention|job|maintenance|cleaning|clean|wash|washing|replacement|replace|overhaul|inspection|inspect|check|calibration|calibrate|repair|soot ?blow(?:ing)?)"
_V = r"VESSEL"

RULES: list[tuple[str, re.Pattern]] = [(n, re.compile(p)) for n, p in [
    ("undo", r"^(?:no )?(?:undo(?: it| that| the last(?: one| action| thing)?| everything)?|revert(?: it| that)?|go back|take (?:it|that) back)\b(?!.*intervention)"),
    ("name", r"\b(?:my name is|call me)\s+\w+"),
    ("remember", r"^(?:please )?(?:remember|note that|keep in mind|memori[sz]e|do not forget)\b(?: that)?\s+\w+"),
    ("read_memories", r"\bwhat (?:do|did) you (?:remember|know about me)\b|\b(?:your|my|show|read|list)(?: the)? memories\b"),
    ("forget", r"\bforget\b|\b(?:delete|remove|erase)\b.*\bmemor"),
    ("open", r"\b(?:open|go to|take me to)\b.*\bpage\b"),
    ("off_topic", r"\b(?:weather|rain|football|soccer|recipe|joke|news|stock market|bitcoin|horoscope|song|poem|movie|film)\b"),
    # Data trust comes before glossary and measurements: "Can I trust Ponente's data?" is a diagnosis question
    ("data_trust", r"\bcan (?:i|we) trust\b|\btrust\b.*\bdata\b|\b(?:is|are)\b.*\breliable\b|\b(?:sensor|torque ?meter|torsion ?meter)\w*\b|\bdoubtful\b|\bsuspicious (?:data|reading)\w*"),
    ("glossary", r"\b(?:what is (?:a |an |the )?(?!(?:wrong|happening|the problem|going|my|our|the fleet|the status|the saving|the waste|the price|the consumption|the load|new)\b)[\w -]+$|what are (?:the )?(?:nox|emissions|piston rings|injectors)$|what does .+ mean|meaning of|explain|how does .+ work|what is .+ used for|define|definition of)"),
    ("create_vessel", r"\b(?:add|create|register|insert|new)\b(?: a| the| my| our| new| a new)* (?:vessel|ship)\b(?! .*(?:intervention|report))"),
    ("delete_vessel", r"\b(?:delete|remove)\b (?:the |a |this )?(?:vessel|ship)\b|\b(?:delete|remove)\b (?:the )?(?:vessel |ship )?VESSEL\b"),
    ("delete_intervention", r"\b(?:delete|remove|cancel|drop)\b.*\b(?:intervention|job|maintenance|cleaning|wash|replacement|overhaul|inspection)"),
    ("add_measurement", r"\b(?:add|enter|record|log|new)\b.*\b(?:measurement|reading)\b"),
    ("import", r"\b(?:import|upload|read|load|analy[sz]e)\b.*\b(?:file|attachment|excel|csv|spreadsheet)\b"),
    ("done", r"\b(?:(?:i|we|they|crew)(?: have| has)?|have been|has been|was|were) (?:just |already |now |finally )?(?:done|did|finished|completed|cleaned|washed|replaced|changed|repaired|fixed|calibrated|zeroed)\b|\bmark\b.*\b(?:as )?(?:done|completed|finished)\b|\b(?:intervention|job|cleaning|wash|replacement|overhaul) (?:is )?(?:done|completed|finished)\b"),
    ("price", r"\b(?:set|change|update|use|put|correct)\b.*\b(?:price|cost|co2|exchange rate|rate|allowance|vlsfo|hsfo|mgo|lng|gas ?oil|fuel|bunker)\b.*\d|\b(?:the )?(?:vlsfo|hsfo|mgo|lng|gas ?oil|co2|exchange rate|bunker price)(?: price)?\b.*\b(?:is|is now|now|costs|went (?:up|down) to|at)\s+(?:now )?\$?€?\d"),
    ("update_vessel", r"\b(?:change|set|update|edit)\b.*\b(?:chief engineer|sea days|days at sea|vessel name|ship name|european (?:share|voyages)|eu share|fuel (?:of|on|for))\b|\brename\b|\bchief engineer (?:of|on) .+ is (?:now )?\w+"),
    ("prices", r"\bhow much (?:is|does) (?:the |a tonne of )?(?:fuel|vlsfo|hsfo|mgo|lng|bunker|co2|gas ?oil)\b.*\bcost\b|\b(?:how much (?:is|does)|what (?:is|are)(?: the)?)\b.*\b(?:price|prices)\b|\b(?:fuel|vlsfo|hsfo|mgo|lng|co2|bunker) prices?\b|^(?:show |the )?prices?$|\bwhich prices\b|\bsettings page\b"),
    ("message", r"\b(?:write|draft|send|notify|warn|inform|ask|tell|message|e?mail)\b.*\b(?:message|mail|e-mail|email|letter|chief engineer|the chief|crew|captain|master|on board|the (?:ship|vessel)|VESSEL)\b|\b(?:message|mail|email) (?:for|to)\b"),
    ("read_reports", r"\b(?:which|list|show|where are|my|latest|recent)\b(?: the| me the)? reports\b"),
    ("report", r"\b(?:report|pdf|printable|summary document)\b"),
    ("move", r"\b(?:move|postpone|reschedule|bring forward|push back|delay|change the (?:due date|deadline)|set the (?:due date|deadline))\b|\b(?:due date|deadline)\b.*\b(?:to|by)\b"),
    ("priority", r"\b(?:set|change|raise|lower|make|mark)\w*\b.*\b(?:priority|urgent)\b|\bit is urgent\b"),
    ("dismiss", r"\bfalse alarm\b|\b(?:ignore|dismiss|disregard)\b.*\b(?:problem|diagnosis|fault|warning|alert|this|that|it)\b|\bnot a (?:real )?problem\b"),
    ("apply", r"\b(?:apply|adopt|use|implement|confirm)\b.*\b(?:setting|settings|adjustment|adjustments|recommendation|recommended values|advice)\b|^apply(?: it| them| that)?\b|\bgo ahead with the (?:setting|adjustment)"),
    ("simulate", r"\b(?:what if|what happens if|what would happen if|simulate)\b|\bif (?:i|we) (?:raise|lower|increase|decrease|reduce|advance|retard|open|close|set)\b.*\d|^(?:raise|lower|increase|decrease|reduce|advance|retard|open|close)\b.*\b(?:pmax|p max|peak|pressure|injection|valve|compression|vit)\b"),
    ("create_intervention", rf"\b{_PLAN}\b.*\b{_JOB}\b|\b(?:we |i )?(?:need|have|must)(?: to)? (?:schedule |plan )?(?:a |an |the )?{_JOB}\b|^(?:please )?(?:schedule|plan|create it|book)\b"),
    ("optimize", r"\boptimi[sz]\w*|\b(?:better|best|right|new|ideal|recommended|which|what) (?:engine )?(?:settings?|adjustments?)\b|\b(?:settings?|adjustments?)\b|\bhow (?:do|can|should) (?:i|we) (?:tune|adjust|set up)\b|\btune\b|\bburn less\b|\b(?:reduce|cut|lower) (?:the |its )?(?:fuel )?consumption\b"),
    ("compare", r"\bcompar\w+|\bdifference\b.*\bbetween\b|\bVESSEL\b.*\b(?:versus|vs|against|or|better than|worse than)\b.*\bVESSEL\b"),
    ("cylinders", r"\bcylinders?\b|\bcyl\b|\bwhich injector"),
    ("history", r"\bwhat (?:have|did) you (?:do|done|change|changed)\b|\baction history\b|\b(?:recent|latest|last) actions\b"),
    ("curve", r"\bcurves?\b|\bshop ?test\b|\bnew engine\b|\b(?:at )?(?:which|what) (?:load|speed|power)\b.*\b(?:best|consum\w+|efficient|cheapest|economical)\b"),
    ("trend", r"\btrends?\b|\bhistory\b|\bover time\b|\b(?:last|past) (?:\d+ |six |three |twelve )?(?:years?|months?)\b|\bgraph\b|\bchart of\b|\b(?:getting|got) (?:worse|better)\b|\bsince when\b|\bhow (?:has|have) .+ changed\b"),
    ("cii", r"\bcii\b|\bcarbon (?:intensity )?rating\b|\brating\b"),
    ("position", r"\b(?:where is|where are|position|route|which port|how fast is|what speed)\b"),
    ("interventions", r"\b(?:interventions?|jobs?|maintenance|due dates?|deadlines?|to ?-?do(?: list)?|work planned|planned work)\b"),
    ("savings", r"\b(?:sav\w+|how much (?:are|do|did|does|is|would|could|can)\b.*\b(?:cost|spend|spending|wast\w+|los\w+|burn\w*|save)|money|worth|dollars|how much fuel)\b"),
    ("today", r"\bwhat (?:should|do) (?:i|we) (?:look at|check|know|do|start with)\b|\bwhat is new\b|\bpriorit\w+\b|\boverview\b|\bbriefing\b|\bwhere (?:do|should) (?:i|we) start\b|\bwhat changed\b|\btoday\b"),
    ("fleet", r"\bfleet\b|\ball (?:the |my |our )?(?:vessels|ships)\b|\b(?:which|what|how many|my|our|list)(?: of)?(?: the| my| our)? (?:vessels?|ships?)\b|\branking\b|\b(?:worst|most expensive) (?:vessel|ship)\b|\bwho (?:wastes|burns|costs)\b"),
    ("diagnosis", r"\bwhy\b|\bproblems?\b|\bfaults?\b|\bdiagnos\w*|\bwast\w+\b|\bwhat is (?:wrong|happening)\b|\bwrong\b|\b(?:burn|burning|consum\w+) (?:too much|so much|more)\b|\bis .+ (?:ok|okay|healthy|all right|fine)\b|\bcauses?\b|\bwhat (?:should|can) (?:i|we) do\b|\bhow (?:do|can) (?:i|we) (?:fix|repair|solve)\b|\banomal\w*|\bdefects?\b"),
    ("open", r"\b(?:open|go to|take me to|show me the page)\b.*\b(?:page|fleet|problems|optimi[sz]\w*|interventions|data|reports?|settings|vessel|VESSEL)\b"),
    ("measurements", r"\bmeasurements?\b|\bvalues?\b|\breadings?\b|\bdata\b|\bfigures\b|\bparameters?\b"),
    ("help", r"\bwhat (?:can|do) you do\b|\bhelp\b|\bwho are you\b|\bhow do (?:i|you) (?:use|work)\b|\bwhat can (?:i|we) ask\b|\bexamples?\b"),
    ("thanks", r"^(?:ok |perfect |great |good )?(?:thanks|thank you|great|perfect|excellent|brilliant|good job|well done)(?: a lot| so much| very much| navi)?$"),
    ("greeting", r"^(?:hello|hi|hey|good morning|good afternoon|good evening)\b(?: navi| there| all)?(?: how are you)?$|^how are you$"),
]]


def recognise(text: str, vessels: list[dict]) -> Intent:
    """Named vessels become the word VESSEL, so the rules do not depend on names."""
    t = normalize(text)
    names = [normalize(v["name"]) for v in vessels]
    for n in names:
        t = re.sub(rf"\b{re.escape(n)}\b", _V, t)
    ws = t.split()
    t = " ".join(_V if w != _V and len(w) >= 5 and any(" " not in n and similar(w, n) for n in names) else w for w in ws)
    for name, rx in RULES:
        if rx.search(t):
            if name == "glossary" and (_V in t or re.search(r"\b(?:what is (?:wrong|happening)|what is the (?:problem|situation))", t)):
                continue
            if name == "today" and _V in t and E.due_date(text, date(2000, 1, 1)):
                continue
            if name == "apply" and contains(t, "simulate"):
                continue
            return Intent(name, {}, text)
    if E.quantity(text) and (_V in t or len(ws) <= 6):
        return Intent("measurements", {}, text)
    if _V in t:
        return Intent("vessel", {}, text)
    if re.search(r"\b(?:how (?:is|are) (?:it|things|we)|status|situation)\b", t):
        return Intent("situation", {}, text)
    return Intent("unknown", {}, text)


def vessels_in(part: str, vessels: list[dict]) -> list[dict]:
    t, ws = normalize(part), words(part)
    return [v for v in vessels if contains(t, normalize(v["name"])) or any(len(w) >= 5 and " " not in v["name"] and similar(w, normalize(v["name"])) for w in ws)]
