"""Che cosa vuole la persona. Regole in ordine: vince la prima che corrisponde, quindi le più precise stanno in alto."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.cervello import entita as E
from app.cervello.testo import contiene, normalizza, parole, somiglia


@dataclass
class Intento:
    nome: str
    dati: dict = field(default_factory=dict)
    testo: str = ""  # la parte di messaggio da cui viene


_VERBI = (
    r"(?:crea|creami|programma|pianifica|prepara|preparami|scrivi|scrivigli|dimmi|mostra|mostrami|fai|fammi|calcola|trova|trovami|ottimizza|cambia|metti|manda|segna|apri|aggiungi|elimina|cancella|"
    r"confronta|applica|avvisa|sposta|ricordati|spiegami|genera|annulla|imposta|aggiorna|simula)"
)
_RX_DIVIDI = re.compile(rf"\s*(?:[;.!?]\s+|,?\s+(?:e\s+poi|poi|e\s+dopo|dopodiche|e\s+infine|infine)\s+|,\s*(?={_VERBI}\b)|\s+e\s+(?=(?:poi\s+)?(?:anche\s+)?{_VERBI}\b))", re.IGNORECASE)


def dividi(messaggio: str) -> list[str]:
    """«Crea l'intervento e scrivi alla nave» sono due richieste. «Confronta Libeccio e Scirocco» è una sola."""
    parti = [p.strip(" ,;") for p in _RX_DIVIDI.split((messaggio or "").strip()) if p and p.strip(" ,;.!?")]
    # Un pezzo troppo corto che non dice niente da solo («Ciao», «per favore») resta attaccato a quello dopo
    fuori: list[str] = []
    for p in parti:
        if fuori and len(parole(fuori[-1])) < 2:
            fuori[-1] = f"{fuori[-1]} {p}"
        else:
            fuori.append(p)
    return fuori[:3] or [messaggio or ""]


def _r(p: str) -> re.Pattern:
    return re.compile(p)


_VOGLIO = r"(?:crea|creami|programma|pianifica|metti in (?:agenda|programma|lista)|apri|inserisci|aggiungi|segnati|organizza|fissa|prenota|fai fare|facciamo fare)"
_LAVORO = r"(?:intervento|lavoro|manutenzione|pulizia|lavaggio|sostituzione|revisione|ispezione|controllo|taratura|pulire|lavare|sostituire|cambiare gli iniettori|controllare|ispezionare|riparazione)"

REGOLE: list[tuple[str, re.Pattern]] = [(n, _r(p)) for n, p in [
    ("annulla", r"^(?:no )?(?:annulla(?:lo|la|re)?(?: tutto| l' ultima(?: cosa| azione)?)?|torna(?:re)? indietro|come non detto|rimetti com' era|disfa|undo)\b(?!.*intervent)"),
    ("nome", r"\b(?:mi chiamo|chiamami|il mio nome e)\s+\w+"),
    ("apri", r"\b(?:apri|portami|vai|mostra\w*|vedere)\b.*\bpagin\w*"),
    ("ricorda", r"^(?:ricordati|ricorda|tieni a mente|memorizza|segnati|non dimenticare)\b(?: che| di)?\s+\w+"),
    ("leggi_ricordi", r"\b(?:cosa|che cosa|quali cose|che) (?:ti ricordi|ricordi|sai di me)\b|\b(?:i tuoi|leggi i|mostra i|quali) ricordi\b"),
    ("dimentica", r"\bdimentica(?:ti)?\b|\b(?:cancella|elimina|togli)\b.*\bricord"),
    ("glossario", r"\b(?:cos' e|cosa e'?|cosa sono|che cosa sono|cosa vuol dire|cosa significa|che vuol dire|che significa|che cos' e|cosa si intende|spiegami (?:cos|che cos|cosa|come funzion|il|la|lo|l'|le|i|gli)|come funzion|a cosa serv\w+|cosa fa (?:il|la|un|una|l')|definizione)\b"),
    ("crea_nave", r"\b(?:aggiungi|crea|inserisci|registra|nuova)\b(?: un[ao]?| la| mia| nuova| una nuova| la mia)* nave\b(?! .*(?:intervent|rapport))"),
    ("elimina_nave", r"\b(?:elimina|cancella|togli|rimuovi)\b (?:la |dalla flotta la )?(?:nave )?NAVE\b|\b(?:elimina|cancella|togli|rimuovi)\b (?:la |una |questa )nave\b"),
    ("elimina_intervento", r"\b(?:elimina|cancella|togli|rimuovi|annulla)\b.*\b(?:intervent|lavor|manutenzion|pulizi|lavaggi|sostituzion)"),
    ("aggiungi_misura", r"\b(?:aggiungi|inserisci|registra|nuova|segna)\b.*\b(?:misura|misurazione|lettura|rilevazione)\b"),
    ("importa", r"\b(?:importa|carica|leggi|analizza)\b.*\b(?:file|allegato|excel|csv|foglio)\b"),
    ("fatto", r"\b(?:(?:ho|abbiamo|hanno|e' stat[oa]|e stat[oa]) (?:gia |appena |finalmente )?(?:fatto|finito|completato|pulit|lavat|sostituit|cambiat|riparat|sistemat|tarat|azzerat|pulito)\w*|segna(?:lo|la)?\b.*\b(?:fatt|complet|conclus|finit)\w*|(?:intervento|lavoro|pulizia|lavaggio|sostituzione)\b.*\b(?:e' |e )?(?:fatt|complet|conclus|finit)[oa]\b)"),
    ("prezzo", r"\b(?:metti|imposta|cambia|aggiorna|usa|porta|modifica|correggi)\b.*\b(?:prezzo|costo|co2|cambio|quot[ae]|vlsfo|hsfo|mgo|gnl|gasolio|carburante|bunker)\b.*\d|\b(?:il |l' )?(?:prezzo|vlsfo|hsfo|mgo|gnl|gasolio|co2|cambio)\b.*\b(?:e|e'|ora e|adesso e|costa|vale|sta a|e' a|a)\s+(?:a |salito a |sceso a |di )?\$?€?\d"),
    ("modifica_nave", r"\b(?:cambia|modifica|imposta|metti|aggiorna|rinomina)\b.*\b(?:direttore|capo macchinista|giorni di mare|giorni in mare|nome della|rinomina|quota europea|viaggi europei|a gasolio|carburante della|carburante di)\b|\b(?:il |la )?direttor\w+ (?:di macchina )?della .*\b(?:si chiama|e'?)\b\s+\w+|\brinomina\b"),
    ("prezzi", r"\b(?:quanto (?:costa|vale)|a quanto (?:e|sta)|che prezz\w+|quali prezz\w+|prezz\w+ (?:usi|dei|del|di|attual))\b.*\b(?:carburant\w*|vlsfo|hsfo|mgo|gnl|gasolio|bunker|co2|tonnellata|usi)\b|^(?:i |mostrami i |leggi i )?prezz\w+$|\bimpostazion"),
    ("messaggio", r"\b(?:scrivi|scrivere|prepara|manda|invia|spedisci|avvisa|avverti|comunica|mandare|informa|chiedi)\w*\b.*\b(?:messaggio|mail|e-mail|email|lettera|direttore|bordo|comandante|equipaggio|alla (?:nave|NAVE)|a NAVE)\b|^(?:scrivi|avvisa|avverti|informa)\b.*\bNAVE\b|\b(?:messaggio|mail|email) (?:per|alla|al)\b"),
    ("leggi_rapporti", r"\b(?:quali|elenc\w+|mostra\w*|vedi|dove sono|i miei|ultimi) (?:i |gli )?(?:ultimi )?(?:rapporti|report)\b"),
    ("rapporto", r"\b(?:rapporto|report|pdf|relazione|documento da stampare|resoconto)\b"),
    ("sposta", r"\b(?:sposta|rimanda|posticipa|anticipa|rinvia|cambia la scadenza|metti la scadenza|scadenza)\w*\b.*\b(?:a|al|entro|tra|fra|di|per|domani)\b"),
    ("priorita", r"\b(?:metti|cambia|imposta|segna|alza|abbassa)\w*\b.*\bpriorita\b|\b(?:e|e'|diventa|segnalo come) urgente\b"),
    ("ignora", r"\bfalso allarme\b|\b(?:ignora|metti da parte|lascia perdere)\b.*\b(?:problem|diagnos|guast|avvis|quest)\w*|\bnon e un (?:vero )?problema\b"),
    ("applica", r"\b(?:applica|usa|adotta|conferma|metti in pratica|attua|imposta)\w*\b.*\b(?:regolazion|consigli|impostazion|settaggi|valori consigliat)\w*|^applica(?:la|le|lo|li)?\b|\bprocedi con (?:la|le) regolazion"),
    ("simula", r"\b(?:e )?(?:se|cosa succede se|che succede se|cosa cambia se|simula)\b.*\b(?:alz|aument|abbass|diminu|riduc|port|mett|anticip|ritard|sal|scend|cambi|apr|chiud|di \+?-?\d)\w*.*\d|\bsimula\b"),
    ("crea_intervento", rf"\b{_VOGLIO}\b.*\b{_LAVORO}\w*\b|\b(?:bisogna|dobbiamo|devono|devo|occorre) (?:far )?(?:fare |programmare |pianificare )?(?:la |il |un |una )?{_LAVORO}\w*\b|\bcrea(?:lo|la)\b"),
    ("ottimizza", r"\bottimizz\w*|\b(?:miglior\w*|giust\w*|nuov\w*|ideal\w*|cambi\w*|quali|che) (?:le )?(?:regolazion|impostazion|settagg)\w*|\bregolazion\w*|\bsettagg\w*|\bcome (?:la |lo )?(?:regolo|regolare|posso regolare)|\bregola(?:re|mi)?\b|\b(?:fare|farla|farlo|far) consumare (?:di )?meno\b|\bconsumare (?:di )?meno\b|\bridurre (?:i |il )?consum"),
    ("confronta", r"\b(?:confront|paragon|metti a confronto)\w*|\bdifferenz\w+\b.*\b(?:tra|fra)\b.*\bNAVE\b|\b(?:meglio|peggio)\b.*\bNAVE\b.*\bNAVE\b|\bNAVE\b.*\b(?:contro|vs|rispetto a)\b.*\bNAVE\b"),
    ("cilindri", r"\bcilindr\w*|\bcyl\b|\biniettori? .*\b(?:qual|come)\b"),
    ("fatto_da_navi", r"\b(?:cosa|che cosa|quali azioni) (?:hai|avevi) (?:fatto|cambiato|modificato|combinato)\b|\bstorico\b.*\bazion|\bultime (?:azioni|cose fatte)\b"),
    ("curva", r"\bcurv\w+\b|\bprova al banco\b|\bbanco\b|\bmotore (?:da )?nuovo\b|\b(?:a che|a quale|che|qual e il) (?:carico|velocita|potenza)\b.*\b(?:convien|consum|miglior|ideal|ottimal)\w*"),
    ("andamento", r"\bandament\w*|\btrend\b|\bstoria\b|\bstorico\b|\bnel tempo\b|\b(?:nell' |negli |ultim[oi] |quest' )(?:ultim[oi] )?(?:ann[oi]|mes[ei]|\d+ mesi|sei mesi|tre mesi)\b|\bgrafic\w*|\b(?:sta |e |e' )?(?:peggiora\w*|migliora(?:ndo|t[oa])?)\b|\bda quando\b|\bcome (?:e|sta) (?:cambiat|andat)\w*"),
    ("cii", r"\bcii\b|\bvoto\b|\bclasse energetica\b|\brating\b"),
    ("posizione", r"\b(?:dov' e|dove (?:si trova|sta|e|sono|va|naviga)|posizione|rotta|in che porto|a che velocita)\b"),
    ("interventi", r"\b(?:intervent\w*|lavori|manutenzion\w*|scadenz\w*|cose da fare|da fare)\b"),
    ("risparmio", r"\b(?:risparm\w*|quanto (?:ci |mi |le |vi |ti |stiamo |sta |stanno )*(?:cost|spend|sprec|perd|butt)\w*|soldi|quanto vale|dollari|quanto carburante)\b"),
    ("oggi", r"\b(?:cosa|che cosa|cose) (?:devo|c' e da|dovrei|bisogna) (?:guardare|sapere|vedere|controllare|fare)\b|\bnovita\b|\bpriorita\b|\briepilogo\b|\b(?:situazione|punto) (?:di )?oggi\b|\bcos' e (?:successo|cambiato)\b|\bda dove (?:comincio|inizio|parto)\b|\bfai il punto\b|\boggi\b"),
    ("flotta", r"\bflott\w*|\btutte (?:le )?(?:navi|le)?\b|\b(?:quale|quali|che|qual e la|quante|le mie|elenc\w+|le) navi?\b|\bclassific\w*|\b(?:peggior\w*|nave che (?:spreca|consuma|costa)|chi (?:spreca|consuma|sta))\b"),
    ("diagnosi", r"\bperch\w*|\bproblem\w*|\bguast\w*|\bdiagnos\w*|\bspre\w+\b|\b(?:cosa|che cosa|che|cos') (?:ha|c' ha|non va|c' e che non)\b|\bnon va\b|\b(?:consum\w+) (?:troppo|tanto|di piu|cosi tanto)\b|\bsta bene\b|\bin ordine\b|\bcaus\w+\b|\bcosa (?:posso|devo|possiamo) fare\b|\bcome (?:la |lo )?(?:risolv|sistem|ripar)\w*|\banomali\w*|\bavari\w*"),
    ("apri", r"\b(?:apri|portami|vai|andiamo|fammi vedere la pagina|mostra la pagina)\b.*\b(?:pagin\w*|flott\w*|diagnos\w*|ottimizz\w*|intervent\w*|dati|rapport\w*|impostazion\w*|scheda|NAVE)\b"),
    ("misure", r"\bmisur\w*|\bvalor\w*|\blettur\w*|\bdati\b|\bnumeri\b|\bparametr\w*"),
    ("aiuto", r"\b(?:cosa|che cosa|che) (?:sai|puoi|riesci a|potresti) fare\b|\baiut\w*|\bchi sei\b|\bcome (?:ti uso|si usa|funzioni)\b|\bcosa posso chieder\w*|\besempi\w*"),
    ("grazie", r"^(?:ok |perfetto |ottimo |bene )?(?:grazie|grande|ottimo|perfetto|bravo|bravissimo|fantastico|benissimo)(?: mille| navi| davvero| tante)?$"),
    ("saluto", r"^(?:ciao|buongiorno|buonasera|buon pomeriggio|salve|ehi|hey|hello|buonanotte)\b(?: navi| a tutti)?(?: come (?:stai|va))?$|^come stai$"),
    ("fuori", r"\b(?:meteo|tempo fa|che tempo|piove|calcio|partita|ricetta|barzelletta|notizie|borsa|bitcoin|oroscopo|canzone|poesia|film)\b"),
]]


def riconosci(testo: str, navi: list[dict]) -> Intento:
    """Le navi nominate diventano la parola NAVE, così le regole non dipendono dai nomi."""
    t = normalizza(testo)
    nomi = [normalizza(n["nome"]) for n in navi]
    for n in nomi:
        t = re.sub(rf"\b{re.escape(n)}\b", "NAVE", t)
    ps = t.split()
    t = " ".join("NAVE" if p != "NAVE" and len(p) >= 5 and any(" " not in n and somiglia(p, n) for n in nomi) else p for p in ps)
    for nome, rx in REGOLE:
        if rx.search(t):
            if nome == "glossario" and ("NAVE" in t or re.search(r"\bcosa e (?:successo|cambiato)", t)):
                continue
            if nome == "oggi" and E.data(testo, E.date(2000, 1, 1)) and "NAVE" in t:
                continue
            if nome == "applica" and contiene(t, "simula"):
                continue
            return Intento(nome, {}, testo)
    if E.grandezza(testo) and ("NAVE" in t or len(ps) <= 6):
        return Intento("misure", {}, testo)
    if "NAVE" in t:
        return Intento("nave", {}, testo)
    if re.search(r"\b(?:come (?:va|vanno|stanno|sta|siamo messi)|stato|situazione)\b", t):
        return Intento("situazione", {}, testo)
    return Intento("sconosciuto", {}, testo)


def navi_nella_parte(parte: str, navi: list[dict]) -> list[dict]:
    t, ps = normalizza(parte), parole(parte)
    return [n for n in navi if contiene(t, normalizza(n["nome"])) or any(len(p) >= 5 and " " not in n["nome"] and somiglia(p, normalizza(n["nome"])) for p in ps)]
