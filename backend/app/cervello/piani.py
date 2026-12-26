"""Che cosa fare per ogni intento: quali strumenti chiamare e come raccontare i risultati.

Ogni piano è un generatore: `r = yield Chiamata(...)` chiede uno strumento e riceve il risultato, `return Risposta(...)` finisce. I numeri
vengono sempre da `r`. Le conferme delle azioni riuscite le scrive il server: qui non si ripetono.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app import tempo
from app.cervello import entita as E
from app.cervello.intenti import Intento
from app.cervello.testo import contiene, normalizza, radici


@dataclass
class Chiamata:
    nome: str
    argomenti: dict = field(default_factory=dict)


@dataclass
class Risposta:
    testo: str = ""
    seguiti: list[str] = field(default_factory=list)
    # quello che si farebbe con un «sì» al messaggio dopo: {"intento", "dati"}
    offerta: dict | None = None
    # che cosa manca per finire: {"intento", "dati", "manca"}
    attesa: dict | None = None


@dataclass
class Ctx:
    ingresso: dict
    navi: list[dict]  # nominate in questa parte del messaggio
    nave: dict | None  # quella di cui si parla: {"id", "nome"}

    @property
    def oggi(self) -> date:
        return date.fromisoformat(self.ingresso["adesso"]["data"])

    @property
    def arg(self) -> dict:
        return {"nave": self.nave["id"]} if self.nave else {}


# ------------------------------------------------------------------------------------------------------------- come si scrive


def n(v: float | None, dec: int = 0) -> str:
    if v is None:
        return "—"
    t = f"{abs(v):,.{dec}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return ("−" if v < 0 and float(f"{v:.{dec}f}") != 0 else "") + t


def segno(v: float | None, dec: int = 1) -> str:
    return ("+" if (v or 0) > 0 else "") + n(v, dec)


def usd(v: float) -> str:
    """Soldi arrotondati come li direbbe una persona."""
    a = abs(v)
    if a >= 1_000_000:
        return f"{n(v / 1e6, 1 if a < 10e6 else 0)} milioni di $"
    if a >= 20_000:
        return f"{n(round(v / 1000))} mila $"
    passo = 100 if a >= 5000 else 10 if a >= 100 else 1
    return f"{n(round(v / passo) * passo)} $"


def mi(nome: str) -> str:
    """Prima lettera minuscola dentro una frase, tranne le sigle."""
    return nome if len(nome) > 1 and nome[1].isupper() else nome[:1].lower() + nome[1:]


def elenco(voci: list[str]) -> str:
    return voci[0] if len(voci) == 1 else ", ".join(voci[:-1]) + " e " + voci[-1] if voci else ""


def sicuro(f: float) -> str:
    return "quasi certa" if f >= 0.9 else "molto probabile" if f >= 0.75 else "probabile"


def no(r: dict) -> bool:
    return isinstance(r, dict) and ("errore" in r or "mancano" in r)


def male(r: dict, i: Intento, dati: dict | None = None) -> Risposta:
    """Lo strumento ha detto di no: si riporta il motivo, o si fa la domanda che serve."""
    if "mancano" in r:
        manca = r["mancano"][0]
        return Risposta(r["domanda"], [f"{x}" for x in r.get("navi", [])[:4]], attesa={"intento": i.nome, "dati": dati or i.dati, "manca": manca, "testo": i.testo})
    t = r["errore"]
    if r.get("navi"):
        t += " Le navi sono " + elenco(r["navi"]) + "."
    return Risposta(t)


# ------------------------------------------------------------------------------------------------------------------- flotta


def p_flotta(c: Ctx, i: Intento):
    r = yield Chiamata("stato_flotta", {"mostra": True})
    navi, t = r["navi"], r["totali"]
    if not navi:
        return Risposta("Non c'è ancora nessuna nave. Dimmi «aggiungi la nave…» con il nome e la potenza del motore.")
    peggio = navi[0]
    male_ = [x for x in navi if x["problemi"]]
    if t["spreco"]["usd_giorno"] <= 0:
        return Risposta(f"Le {t['navi']} navi non stanno sprecando carburante in modo misurabile.", ["Che cosa guardo oggi?"])
    testo = f"La flotta brucia **{n(t['spreco']['t_giorno'], 1)} tonnellate al giorno** di troppo: circa **{usd(t['spreco']['usd_giorno'])} al giorno**, {usd(t['spreco']['usd_anno'])} l'anno.\n\nLa prima da guardare è la **{peggio['nome']}** ({mi(peggio['problemi'][0]['nome']) if peggio['problemi'] else 'causa da chiarire'}): da sola vale {usd(peggio['spreco']['usd_giorno'])} al giorno."
    dubbie = [x["nome"] for x in navi if x["semaforo"] == "dato"]
    if dubbie:
        testo += f" Sulla {elenco(dubbie)} la misura non è affidabile, quindi non conto il suo consumo."
    if len(male_) < len(navi):
        ok_ = [x["nome"] for x in navi if not x["problemi"]]
        testo += f" {elenco(ok_)} {'è' if len(ok_) == 1 else 'sono'} in ordine."
    return Risposta(testo, [f"Perché la {peggio['nome']} consuma troppo?", f"Che problemi ha la {navi[1]['nome']}?" if len(navi) > 1 else "", "Crea il rapporto della flotta"], offerta={"intento": "diagnosi", "dati": {"nave": peggio["id"], "nome": peggio["nome"]}})


def p_oggi(c: Ctx, i: Intento):
    r = yield Chiamata("riepilogo_oggi", {"mostra": True})
    if not r["voci"]:
        return Risposta("Oggi non c'è niente di urgente: nessun problema nuovo e nessuna scadenza.", ["Come va la flotta?"])
    v = r["voci"][0]
    prima = {"conferma": f"C'è una proposta che aspetta il tuo ok: {mi(v['testo'])}.", "scadenza": f"Parti da un lavoro in scadenza sulla {v['nave']}: {mi(v['testo'])}, {v.get('valore', '')}.", "dato": f"Parti dalla {v['nave']}: {mi(v['testo'])}. Finché non è sistemata, gli altri numeri non valgono."}.get(
        v["tipo"], f"Parti dalla **{v['nave']}**: {mi(v['testo'])}" + (f", {usd(v['usd_giorno'])} al giorno." if v.get("usd_giorno") else "."))
    quante = len(r["voci"]) + r["altre"]
    s = [x["domanda"] for x in r["voci"] if x.get("domanda")]
    return Risposta(f"{prima}\n\nIn tutto ci sono {quante} cose da guardare, dalla più importante." if quante > 1 else prima, list(dict.fromkeys(s))[:3])


def p_nave(c: Ctx, i: Intento):
    r = yield Chiamata("leggi_nave", {**c.arg, "mostra": True})
    if no(r):
        return male(r, i)
    nome = r["nome"]
    if r["semaforo"] == "senza_dati":
        return Risposta(f"Per la {nome} non c'è ancora nessuna misura. Allega qui un file con la graffetta, oppure usa la pagina Dati.", ["Apri la pagina dati"])
    if r["semaforo"] == "dato":
        return Risposta(f"Sulla **{nome}** c'è un dato di cui non mi fido: {mi(r['problemi'][0]['nome']) if r['problemi'] else 'i valori non tornano'}. Prima di giudicare il motore va controllato lo strumento.", [f"Spiegami il problema della {nome}", f"Scrivi alla {nome}"], offerta={"intento": "diagnosi", "dati": {"nave": r["id"], "nome": nome}})
    if not r["problemi"]:
        testo = f"La **{nome}** è in ordine: consuma {n(r['sfoc'], 1)} g/kWh, il motore da nuovo ne faceva {n(r['sfoc_atteso'], 1)}."
        if r["risparmi"]["voci"]:
            testo += f" Il risparmio già verificato vale {usd(r['risparmi']['usd_giorno'])} al giorno."
        return Risposta(testo + " Si può provare a farla consumare ancora meno: vuoi che cerchi regolazioni migliori?", [f"Ottimizza la {nome}", f"Andamento della {nome}"], offerta={"intento": "ottimizza", "dati": {"nave": r["id"], "nome": nome}})
    testo = f"La **{nome}** spreca circa **{usd(r['spreco']['usd_giorno'])} al giorno** ({n(r['spreco']['t_giorno'], 1)} tonnellate). " + ("Il problema è: " if len(r["problemi"]) == 1 else "I problemi sono: ") + elenco([mi(p["nome"]) for p in r["problemi"]]) + "."
    return Risposta(testo, ["Perché succede?", f"Quanto ci costa la {nome}?", f"Ottimizza la {nome}"], offerta={"intento": "diagnosi", "dati": {"nave": r["id"], "nome": nome}})


def p_posizione(c: Ctx, i: Intento):
    if not c.nave:
        return (yield from p_flotta(c, i))
    r = yield Chiamata("leggi_nave", c.arg | {"mostra": True})
    if no(r):
        return male(r, i)
    dove = f"è sulla rotta {r['rotta_nome']}" + (f", a {n(r['velocita_nodi'], 1)} nodi" if r["velocita_nodi"] else "") if r["rotta_nome"] else "non ha una rotta inserita"
    return Risposta(f"La **{r['nome']}** {dove}." + (" È una nave dimostrativa: la posizione è inventata." if r["dimostrativa"] else ""), [f"Come sta la {r['nome']}?", "Apri la flotta"])


def p_cii(c: Ctx, i: Intento):
    if not c.nave:
        r = yield Chiamata("stato_flotta", {})
        voti = sorted((x for x in r["navi"] if x["cii"]), key=lambda x: x["cii"]["voto"], reverse=True)
        if not voti:
            return Risposta("Non ho abbastanza rapporti giornalieri per stimare il voto CII.")
        return Risposta("Voti CII stimati per quest'anno: " + ", ".join(f"{x['nome']} **{x['cii']['voto']}**" for x in voti) + ".\n\nÈ il voto da A a E sulla CO₂ emessa. Una E, oppure tre D di fila, obbliga a un piano di miglioramento. È una mia stima, non il voto ufficiale.", [f"Perché la {voti[0]['nome']} consuma troppo?", "Cos'è il CII?"])
    r = yield Chiamata("leggi_nave", c.arg)
    if no(r):
        return male(r, i)
    v = r["cii"]
    if not v:
        return Risposta(f"Per la {r['nome']} non ho abbastanza rapporti giornalieri per stimare il voto CII.")
    diff = (v["rapporto"] - 1) * 100
    return Risposta(f"La **{r['nome']}** quest'anno sta sul voto **{v['voto']}** (stima): emette il {n(abs(diff), 0)}% di CO₂ {'in più' if diff > 0 else 'in meno'} del livello richiesto. Ridurre lo spreco di carburante migliora anche questo voto.", [f"Ottimizza la {r['nome']}", "Cos'è il CII?"])


# ----------------------------------------------------------------------------------------------------------------- diagnosi


def _perche(d: dict) -> str:
    segni = [f"{mi(p['nome'])} {'+' if p['scarto'] > 0 else '−'}{n(abs(p['scarto']), 0 if abs(p['scarto']) >= 10 else 1)} {p['unita']}" for p in d["prove"][:3]]
    return f" Lo dicono {elenco(segni)} rispetto {'agli altri cilindri' if d['cilindro'] else 'al normale'}." if segni else ""


def p_diagnosi(c: Ctx, i: Intento):
    if not c.nave:
        if re.search(r"\b(?:problem|guast|anomal|diagnos)", normalizza(i.testo)):
            r = yield Chiamata("diagnostica", {"tutta_la_flotta": True, "mostra": True})
            d = r["diagnosi"]
            if not d:
                return Risposta("Non ci sono problemi aperti su nessuna nave.", ["Come va la flotta?"])
            return Risposta(f"Ci sono {len(d)} problemi aperti. Il più caro è sulla **{d[0]['nave']}**: {mi(d[0]['nome'])}, circa {usd(d[0]['spesa']['usd_giorno'])} al giorno.", [f"Spiegami il problema della {x['nave']}" for x in d[:3]], offerta={"intento": "diagnosi", "dati": {"nave": d[0]["nave_id"], "nome": d[0]["nave"]}})
        r = yield Chiamata("stato_flotta", {})
        if not r["navi"]:
            return Risposta("Non c'è ancora nessuna nave da controllare.")
        c.nave = {"id": r["navi"][0]["id"], "nome": r["navi"][0]["nome"]}
    r = yield Chiamata("diagnostica", {**c.arg, "mostra": True})
    if no(r):
        return male(r, i)
    nome, d = r["nave"], r["diagnosi"]
    if not d:
        testo = f"Sulla **{nome}** non vedo problemi: consuma {n(r['consumo'], 1)} g/kWh e il motore da nuovo ne faceva {n(r['atteso'], 1)}."
        if r["avvisi"]:
            testo += " Attenzione però: " + mi(r["avvisi"][0])
        return Risposta(testo, [f"Ottimizza la {nome}", f"Andamento della {nome}"], offerta={"intento": "ottimizza", "dati": {"nave": r["nave_id"], "nome": nome}})
    p = d[0]
    base = {"nave": r["nave_id"], "nome": nome}
    if p["famiglia"] == "misura":
        testo = f"Sulla **{nome}** non mi fido della misura. {p['semplice']} La causa è {sicuro(p['fiducia'])} ({n(p['fiducia'] * 100)}%).\n\n**Che cosa fare:** {mi(p['rimedio'])} Si fa {p['dove']}, in {p['durata']}.\n\nPreparo il messaggio per la nave?"
        return Risposta(testo, [f"Scrivi alla {nome}", "Crea l'intervento", "Come va la flotta?"], offerta={"intento": "messaggio", "dati": {**base, "diagnosi_id": p["id"]}})
    if p["famiglia"] == "scafo":
        testo = f"Il motore della **{nome}** sta bene: il problema è fuori. {p['semplice']} Perde il {n(p['prove'][0]['scarto'], 1)}% di velocità a parità di potenza, e questo costa circa **{usd(p['spesa']['usd_giorno'])} al giorno**, {usd(p['spesa']['usd_anno'])} l'anno."
    else:
        inizio = f"La **{nome}** consuma **{n(r['spreco_g'], 1)} g/kWh** più del motore da nuovo: circa **{usd(r['spreco']['usd_giorno'])} al giorno**, {usd(r['spreco']['usd_anno'])} l'anno." if r["spreco_g"] else f"Il consumo della **{nome}** è ancora nella norma, ma c'è un problema."
        testo = f"{inizio}\n\nLa causa {sicuro(p['fiducia'])} ({n(p['fiducia'] * 100)}%) è: **{mi(p['nome'])}**. {p['semplice']}{_perche(p)}"
        resto = (r["spreco_g"] or 0) - (r["spiegato_g"] or 0)
        if resto >= 0.4 and len(d) == 1:
            testo += f" Questo spiega {n(r['spiegato_g'], 1)} g/kWh: gli altri {n(resto, 1)} possono essere errore di misura o un'usura normale."
    if len(d) > 1:
        testo += "\n\nC'è anche: " + elenco([mi(x["nome"]) for x in d[1:]]) + "."
    lavoro = next((x for x in p["interventi"] if x["stato"] != "fatto"), None)
    if lavoro:
        testo += f"\n\nL'intervento è già in programma: «{lavoro['titolo']}»."
        return Risposta(testo, ["Mostrami gli interventi", f"Scrivi alla {nome}", f"Andamento della {nome}"], offerta={"intento": "messaggio", "dati": {**base, "diagnosi_id": p["id"]}})
    if p["si_regola"]:
        testo += "\n\n**La buona notizia:** si corregge con una regolazione, senza smontare niente. " + ("Cerco quella migliore?" if p["guasto"] == "anticipo_basso" else "Preparo il messaggio per la nave?")
        offerta = {"intento": "ottimizza", "dati": base} if p["guasto"] == "anticipo_basso" else {"intento": "messaggio", "dati": {**base, "diagnosi_id": p["id"]}}
        return Risposta(testo, [f"Ottimizza la {nome}", f"Mostrami i cilindri della {nome}", f"Andamento della {nome}"], offerta=offerta)
    testo += f"\n\n**Che cosa fare:** {mi(p['rimedio'])} Si fa {p['dove']}, in {p['durata']}; {p['urgenza']}. Creo l'intervento?"
    return Risposta(testo, ["Crea l'intervento", f"Scrivi alla {nome}", f"Mostrami i cilindri della {nome}" if p["cilindro"] else f"Ottimizza la {nome}"], offerta={"intento": "crea_intervento", "dati": {**base, "diagnosi_id": p["id"]}})


def p_misure(c: Ctx, i: Intento):
    g = i.dati.get("grandezza") or E.grandezza(i.testo)
    if g in ("costo", "carico", "velocita", "scorrimento"):
        return (yield from (p_risparmio if g == "costo" else p_nave)(c, i)) if g != "scorrimento" else (yield from p_andamento(c, i))
    g = g if g != "t_lavaggio" else "dt_refrigerante"
    r = yield Chiamata("leggi_misure", {**c.arg, **({"grandezza": g} if g else {}), "mostra": True})
    if no(r):
        return male(r, i)
    nome, quando = r["nave"], tempo.data_estesa(tempo.datetime.fromisoformat(r["misura"]["presa_il"]))
    if g and r["grandezze"]:
        x = r["grandezze"][0]
        giudizio = "nella norma" if x["stato"] == "ok" else "un po' fuori dalla norma" if x["stato"] == "attenzione" else "molto fuori dalla norma"
        return Risposta(f"{x['nome']} della **{nome}**: **{n(x['iso'], x['decimali'])} {x['unita']}**, il motore da nuovo faceva {n(x['atteso'], x['decimali'])}. È {giudizio}.\n\n{x['spiegazione']} (Misura del {quando}, al {n(r['misura']['carico'] * 100)}% di carico, riportata alle condizioni standard.)", [f"Perché la {nome} consuma troppo?", f"Andamento della {mi(x['nome'])} della {nome}"])
    fuori = [x for x in r["grandezze"] if x["stato"] != "ok"]
    testo = f"L'ultima misura della **{nome}** è del {quando}, al {n(r['misura']['carico'] * 100)}% di carico. " + (f"Fuori dalla norma: {elenco([mi(x['nome']) for x in fuori])}." if fuori else "Tutti i valori sono nella norma.")
    return Risposta(testo, ["Perché succede?" if fuori else f"Ottimizza la {nome}", f"Mostrami i cilindri della {nome}"], offerta={"intento": "diagnosi", "dati": {"nave": r["nave_id"], "nome": nome}} if fuori else None)


def p_cilindri(c: Ctx, i: Intento):
    k = E.cilindro(i.testo)
    r = yield Chiamata("leggi_cilindri", {**c.arg, **({"cilindro": k} if k else {}), "mostra": True})
    if no(r):
        return male(r, i)
    nome = r["nave"]
    if k:
        x = next(y for y in r["cilindri"] if y["n"] == k)
        prob = next((p["nome"] for p in r["problemi"] if p["cilindro"] == k), None)
        t = f"Cilindro {k} della **{nome}**: pressione massima {n(x.get('pmax'), 1)} bar ({segno(x.get('pmax_scarto'))} dalla media), compressione {n(x.get('pcomp'), 1)} bar ({segno(x.get('pcomp_scarto'))}), gas a {n(x.get('t_scarico'))} °C ({segno(x.get('t_scarico_scarto'), 0)}). " + (f"Il problema: **{mi(prob)}**." if prob else "Non vedo problemi.")
    elif r["problemi"]:
        t = f"Sulla **{nome}** " + elenco([f"il cilindro {p['cilindro']} ha questo problema: {mi(p['nome'])}" for p in r["problemi"]]) + ". Gli altri lavorano in modo uniforme."
    else:
        fuori = [x["n"] for x in r["cilindri"] if "allarme" in (x.get("pmax_stato"), x.get("pcomp_stato"), x.get("t_scarico_stato"))]
        t = f"I {len(r['cilindri'])} cilindri della **{nome}** lavorano in modo uniforme." if not fuori else f"Sulla **{nome}** si scostano dalla media i cilindri {elenco([str(x) for x in fuori])}."
    return Risposta(t, ["Che cosa bisogna fare?" if r["problemi"] else f"Come sta la {nome}?", f"Andamento della {nome}"], offerta={"intento": "diagnosi", "dati": {"nave": r["nave_id"], "nome": nome}} if r["problemi"] else None)


def p_andamento(c: Ctx, i: Intento):
    g = i.dati.get("grandezza") or E.grandezza(i.testo) or "sfoc"
    g = "consumo_giorno" if contiene(normalizza(i.testo), "al giorno", "tonnellate") and g == "sfoc" else "dt_refrigerante" if g == "t_lavaggio" else g
    mesi = i.dati.get("mesi") or E.mesi_indietro(i.testo) or 12
    r = yield Chiamata("andamento", {**c.arg, "grandezza": g, "mesi": min(mesi, 36), "mostra": True})
    if no(r):
        return male(r, i, {**i.dati, "grandezza": g, "mesi": mesi})
    d = r["fine"] - r["inizio"]
    dec = max(r["decimali"], 0)
    soglia = {"sfoc": 0.6, "costo": 60, "scorrimento": 1.0}.get(g, 0.05 * max(abs(r["massimo"]), abs(r["minimo"]), 1))
    ultimi = "nell'ultimo anno" if mesi == 12 else f"negli ultimi {mesi} mesi"
    cosa = {"sfoc": "il consumo in più rispetto al motore da nuovo", "costo": "lo spreco", "scorrimento": "la velocità persa per la carena"}.get(g, mi(r["nome"]) + (" (scarto dal motore da nuovo)" if r["relativo"] else ""))
    if abs(d) < soglia:
        t = f"{ultimi.capitalize()} sulla **{r['nave']}** {cosa} è rimasto stabile, attorno a {n(r['fine'], dec)} {r['unita']}."
    else:
        t = f"{ultimi.capitalize()} sulla **{r['nave']}** {cosa} è **{'salito' if d > 0 else 'sceso'}** da {n(r['inizio'], dec)} a {n(r['fine'], dec)} {r['unita']}."
        if g == "scorrimento" and d > 0:
            t += " È il segno tipico della carena che si sporca."
    return Risposta(t, ["Perché succede?", f"Mostrami lo spreco della {r['nave']} in dollari" if g != "costo" else f"Ottimizza la {r['nave']}", f"Andamento della carena della {r['nave']}" if g != "scorrimento" else f"Come sta la {r['nave']}?"], offerta={"intento": "diagnosi", "dati": {"nave": r["nave_id"], "nome": r["nave"]}})


def p_curva(c: Ctx, i: Intento):
    g, k = E.grandezza(i.testo), i.dati.get("carico") or E.carico(i.testo)
    ammesse = {"sfoc", "pmax", "pcomp", "pscav", "t_scarico", "giri_turbo", "dp_refrigerante"}
    r = yield Chiamata("curva_motore", {**c.arg, "grandezza": g if g in ammesse else "sfoc", **({"carico": k} if k else {}), "mostra": True})
    if no(r):
        return male(r, i)
    t = ""
    if k and r["atteso"] is not None:
        t = f"Da nuovo, al {n(k * 100)}% di carico, il motore della **{r['nave']}** faceva {n(r['atteso'], r['decimali'])} {r['unita']}. "
    if r["migliore"]:
        t += f"Il punto in cui consuma meno è attorno al **{n(r['migliore']['carico'] * 100)}% di carico**: {n(r['migliore']['valore'], 1)} g/kWh. Andare più piano però fa consumare meno in totale, anche se il motore rende un po' peggio."
    return Risposta((t or f"Ecco {mi(r['nome'])} della **{r['nave']}** a ogni carico.") + " La linea è il motore da nuovo, i punti sono le misure fatte a bordo.", [f"Perché la {r['nave']} consuma troppo?", f"Ottimizza la {r['nave']} al 60%"])


def p_confronta(c: Ctx, i: Intento):
    nomi = [x["id"] for x in c.navi]
    if len(nomi) == 1 and c.ingresso["stato_conversazione"].get("nave_in_discussione"):
        altra = c.ingresso["stato_conversazione"]["nave_in_discussione"]["id"]
        nomi = [altra, *nomi] if altra not in nomi else nomi
    if len(nomi) < 2:
        return Risposta("Quali navi confronto? Dimmene due.", attesa={"intento": "confronta", "dati": {}, "manca": "navi", "testo": i.testo})
    r = yield Chiamata("confronta_navi", {"navi": nomi[:4], "mostra": True})
    if no(r):
        return male(r, i)
    v = sorted(r["navi"], key=lambda x: -x["spreco"]["usd_giorno"])
    a, b = v[0], v[-1]
    t = f"La **{a['nome']}** spreca di più: {usd(a['spreco']['usd_giorno'])} al giorno contro {usd(b['spreco']['usd_giorno'])} della **{b['nome']}**." if a["spreco"]["usd_giorno"] > b["spreco"]["usd_giorno"] else f"La {a['nome']} e la {b['nome']} sprecano lo stesso."
    if a["problemi"]:
        t += f" La causa: {mi(a['problemi'][0]['nome'])}."
    return Risposta(t + " I motori sono diversi, quindi conta lo scarto di ognuno dal suo motore da nuovo, non il consumo in sé.", [f"Perché la {a['nome']} consuma troppo?", f"Ottimizza la {a['nome']}"], offerta={"intento": "diagnosi", "dati": {"nave": a["id"], "nome": a["nome"]}})


def p_risparmio(c: Ctx, i: Intento):
    t = normalizza(i.testo)
    pct = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:%|per cento)", t)
    g = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:g/kwh|gramm)", t)
    if not c.nave or contiene(t, "flotta", "in tutto", "totale", "tutte le navi"):
        r = yield Chiamata("calcola_risparmio", {"tutta_la_flotta": True, "mostra": True})
        x = r["risparmi"]
        testo = f"Oggi la flotta spreca circa **{usd(r['spreco']['usd_giorno'])} al giorno**, {usd(r['spreco']['usd_anno'])} l'anno."
        if pct:
            v = r["un_percento_anno"] * float(pct[1].replace(",", "."))
            testo = f"{'L’' if pct[1] in ('1', '8', '11') or pct[1].startswith('1,') else 'Il '}{pct[1]}% del carburante di tutta la flotta vale circa **{usd(v)} l'anno**, su una spesa di {usd(r['spesa_carburante_anno'])}."
        testo += f" I risparmi già verificati valgono {usd(x['usd_giorno'])} al giorno e finora hanno fatto {usd(x['usd_finora'])}." if x["voci"] else " Non ci sono ancora risparmi verificati."
        return Risposta(testo, ["Quale nave spreca di più?", "Crea il rapporto della flotta"], offerta={"intento": "flotta", "dati": {}})
    r = yield Chiamata("calcola_risparmio", {**c.arg, **({"percento": float(pct[1].replace(",", "."))} if pct else {}), **({"g_kwh": float(g[1].replace(",", "."))} if g else {}), "mostra": True})
    if no(r):
        return male(r, i)
    if r.get("ipotesi"):
        h = r["ipotesi"]
        return Risposta(f"Sulla **{r['nave']}** {n(h['g_kwh'], 1)} g/kWh in meno valgono {n(h['t_giorno'], 2)} tonnellate al giorno: circa **{usd(h['usd_giorno'])} al giorno**, {usd(h['usd_anno'])} l'anno. Uso {usd(r['costo_tonnellata'])} a tonnellata, CO₂ compresa dove si paga.", [f"Ottimizza la {r['nave']}"])
    s = r["spreco"]
    testo = f"La **{r['nave']}** spreca circa **{usd(s['usd_giorno'])} al giorno** ({n(s['t_giorno'], 1)} tonnellate): {usd(s['usd_anno'])} e {n(s['co2_t_anno'])} tonnellate di CO₂ in un anno." if s["usd_giorno"] else f"La **{r['nave']}** non sta sprecando carburante in modo misurabile."
    if r["spreco_carena"]["usd_giorno"] and r["spreco_motore"]["usd_giorno"]:
        testo += f" Di questi, {usd(r['spreco_motore']['usd_giorno'])} vengono dal motore e {usd(r['spreco_carena']['usd_giorno'])} dalla carena."
    if r["risparmi"]["voci"]:
        testo += f" Il risparmio già verificato vale {usd(r['risparmi']['usd_giorno'])} al giorno."
    return Risposta(testo, [f"Perché la {r['nave']} consuma troppo?", f"Ottimizza la {r['nave']}", "E tutta la flotta?"], offerta={"intento": "ottimizza", "dati": {"nave": r["nave_id"], "nome": r["nave"]}})


# -------------------------------------------------------------------------------------------------------------- regolazioni


def _cambi(regolazioni: list[dict]) -> str:
    """«alzare la pressione massima di 6,5 bar e anticipare l'apertura della valvola di scarico di 0,5°»"""
    verbi = {"pmax": ("alzare la pressione massima", "abbassare la pressione massima"), "vit": ("alzare la pressione massima con la VIT", "abbassare la pressione massima con la VIT"), "iniezione": ("anticipare l'iniezione", "ritardare l'iniezione"), "compressione": ("alzare il rapporto di compressione", "abbassare il rapporto di compressione"),
             "scarico": ("ritardare l'apertura della valvola di scarico", "anticipare l'apertura della valvola di scarico"), "chiusura": ("anticipare la chiusura della valvola di scarico", "ritardare la chiusura della valvola di scarico")}
    voci = []
    for v in regolazioni:
        d = v["a"] - v["da"]
        if d:
            su, giu = verbi.get(v["chiave"], (f"aumentare {mi(v['nome'])}", f"ridurre {mi(v['nome'])}"))
            voci.append(f"**{su if d > 0 else giu} di {n(abs(d), 2 if abs(d) < 0.5 and round(abs(d), 1) != abs(d) else 1)}{'°' if v['unita'] == '°' else ' ' + v['unita'] if v['unita'] else ''}**")
    return elenco(voci)


def p_ottimizza(c: Ctx, i: Intento):
    k = i.dati.get("carico") or E.carico(i.testo)
    r = yield Chiamata("ottimizza_regolazioni", {**c.arg, **({"carico": k} if k else {}), "mostra": True})
    if no(r):
        if "misura_dubbia" in str(r) or "affidabile" in r.get("errore", ""):
            return Risposta(r["errore"], [f"Scrivi alla {c.nave['nome']}" if c.nave else "", "Come va la flotta?"], offerta={"intento": "diagnosi", "dati": c.arg | {"nome": (c.nave or {}).get("nome")}})
        return male(r, i, {**i.dati, **({"carico": k} if k else {})})
    nome = r["nave"]
    if not r["cambia"]:
        return Risposta(f"Ho cercato regolazioni migliori per la **{nome}** al {n(r['carico'] * 100)}% di carico, ma quelle di adesso vanno già bene: non trovo un guadagno di cui fidarmi.", [f"Come sta la {nome}?", f"Ottimizza la {nome} al 50%"])
    prove = f"Dopo {r['numero_prove']} prove sul motore simulato" if r["modo"] == "prove" else "Dalle misure fatte finora"
    testo = f"{prove}, al {n(r['carico'] * 100)}% di carico, sulla **{nome}** conviene {_cambi(r['regolazioni'])}.\n\n"
    testo += f"Il risparmio previsto è di **{n(r['risparmio_g_kwh'], 1)} g/kWh** (±{n(r['incertezza_g_kwh'], 1)}): circa **{usd(r['risparmio']['usd_giorno'])} al giorno**, {usd(r['risparmio']['usd_anno'])} l'anno."
    stretto = min(r["vincoli"], key=lambda v: (v["limite"] - v["dopo"]) / max(abs(v["limite"]), 1)) if r["vincoli"] else None
    if stretto:
        testo += f" Tutti i limiti sono rispettati; il più vicino è {mi(stretto['nome'])}: {n(stretto['dopo'], 1)} su {n(stretto['limite'], 1)} {stretto['unita']}."
    for a in r["avvertenze"]:
        testo += f"\n\n**Attenzione:** {a}"
    if r["modo"] == "piano":
        testo += "\n\nÈ la prossima prova da fare, non ancora il punto migliore: con la misura successiva la stima diventa più precisa."
    return Risposta(testo + "\n\nLa applico?", ["Applica la regolazione", f"Scrivi alla {nome}", f"Ottimizza la {nome} al {'50' if r['carico'] > 0.6 else '75'}%"], offerta={"intento": "applica", "dati": {"nave": r["nave_id"], "nome": nome, "ottimizzazione_id": r["id"]}})


def p_applica(c: Ctx, i: Intento):
    r = yield Chiamata("applica_regolazione", {**c.arg, **({"ottimizzazione_id": i.dati["ottimizzazione_id"]} if i.dati.get("ottimizzazione_id") else {})})
    if no(r):
        if "ottimizzazione" in r.get("mancano", []):
            return Risposta(r["domanda"], ["Sì, calcolala"], offerta={"intento": "ottimizza", "dati": c.arg | {"nome": (c.nave or {}).get("nome")}})
        return male(r, i)
    return Risposta("È pronta, manca solo il tuo ok. Io non tocco il motore: a bordo la regolazione la fa il direttore di macchina, a piccoli passi." + (" Questa nave è dimostrativa, quindi dopo il sì simulo anche la misura di controllo." if r["simulata"] else ""), ["Sì", "No", f"Scrivi alla {r['nave']}"])


_LEVE = [
    ("pmax", r"pressione massima|pmax|p max|scoppio"), ("compressione", r"compressione|pcomp"), ("scarico", r"valvola di scarico|apertura|scarico"),
    ("iniezione", r"iniezione|anticip|ritard|fqs|timing"), ("chiusura", r"chiusura|chiud"), ("vit", r"\bvit\b"),
]


def p_simula(c: Ctx, i: Intento):
    t = normalizza(i.testo)
    m = re.search(r"(?:di|a|del)\s+([+-]?\d+(?:[.,]\d+)?)\s*(bar|gradi|grado|°|punti)?(?!\s*(?:%|per cento))", t) or re.search(r"([+-]?\d+(?:[.,]\d+)?)\s*(bar|gradi|grado|°)", t)
    nave = yield Chiamata("leggi_nave", c.arg)
    if no(nave):
        return male(nave, i)
    leve, gradi = {v["chiave"]: v for v in nave["regolazioni"]}, False
    k = next((k for k, rx in _LEVE if re.search(rx, t) and k in leve), None)
    if k is None and re.search(_LEVE[0][1], t):
        k = "vit" if "vit" in leve else "iniezione" if "iniezione" in leve else None
    if k is None and re.search(_LEVE[3][1], t):
        k, gradi = "pmax" if "pmax" in leve else "vit" if "vit" in leve else None, True
    k = k or (i.dati.get("leva") if i.dati.get("leva") in leve else None)
    if k is None or m is None:
        nomi = elenco([f"{mi(v['nome'])} (da {n(v['minimo'], 1)} a {n(v['massimo'], 1)}{' ' + v['unita'] if v['unita'] else ''})" for v in leve.values()])
        return Risposta(f"Sulla {nave['nome']} posso provare a cambiare {nomi}. Dimmi quale e di quanto, per esempio «e se alzo {mi(list(leve.values())[0]['nome'])} di 3?».")
    i.dati["leva"] = k
    v = float(m[1].replace(",", "."))
    giu = bool(re.search(r"\b(?:abbass|diminu|riduc|ridurre|scend|cal|togl|ritard)\w*", t))
    if gradi and (m[2] or "").startswith(("grad", "°")):
        v = round(v * 3.2 * 2) / 2  # su questi motori l'anticipo si regola in bar: un grado vale circa 3 bar
    if not m[1].startswith(("+", "-")) and giu:
        v = -v
    if k == "scarico" and v > 0:
        v = -v  # lo scarico si può solo anticipare
    nuovo = v if re.search(rf"\ba\s+\+?{re.escape(m[1])}", t) and not re.search(r"\bdi\s+\+?\d", t) else leve[k]["attuale"] + v
    r = yield Chiamata("simula_regolazione", {**c.arg, "regolazioni": {k: round(nuovo, 2)}, **({"carico": q} if (q := E.carico(i.testo)) else {}), "mostra": True})
    if no(r):
        return male(r, i)
    d = r["differenza_g_kwh"]
    cambio = _cambi([{**leve[k], "da": r["da"][k], "a": r["a"][k]}])
    if not cambio:
        return Risposta(f"La {r['nave']} è già regolata così: non cambierebbe niente.")
    cosa = f"{cambio[:2] + cambio[2].upper() + cambio[3:]} sulla **{r['nave']}**: "
    if abs(d) < 0.1:
        t2 = cosa + "il consumo resterebbe praticamente uguale."
    else:
        t2 = cosa + f"il motore consumerebbe circa **{n(abs(d), 1)} g/kWh {'in meno' if d < 0 else 'in più'}**: {usd(r['risparmio']['usd_giorno'])} al giorno {'risparmiati' if d < 0 else 'persi'}."
    rotti = [x for x in r["vincoli"] if not x["ok"]]
    if rotti:
        voci = []
        for x in rotti:
            dopo, limite = round(x["dopo"], 1), round(x["limite"], 1)
            voci.append(mi(x["nome"]) + (f" ({n(dopo, 1)} contro {n(limite, 1)} {x['unita']})" if dopo != limite else " (di pochissimo)"))
        t2 += f"\n\n**Non farlo:** si supera il limite di {elenco(voci)}."
    else:
        t2 += " I limiti del motore sarebbero rispettati."
    return Risposta(t2 + " È una stima del modello fisico, non una prova a bordo. Vuoi che cerchi la combinazione migliore?", [f"Ottimizza la {r['nave']}"], offerta={"intento": "ottimizza", "dati": {"nave": r["nave_id"], "nome": r["nave"]}})


# --------------------------------------------------------------------------------------------------------------- interventi

_GENERICHE = set(radici("crea creami programma pianifica intervento interventi lavoro manutenzione fare fatto sulla nave entro prima organizza fissa priorita urgente alta media bassa porto mare bacino segna completato ho abbiamo metti agenda aggiungi quello finito sposta rimanda"))


def _chiave_lavoro(testo: str, c: Ctx) -> set[str]:
    fuori = _GENERICHE | {x for nv in c.navi + ([c.nave] if c.nave else []) for x in radici(nv["nome"])}
    mesi = {x for m in tempo.MESI for x in radici(m)}
    return {x for x in radici(testo) if x not in fuori | mesi and not x[0].isdigit()}


def _punti(parole_: set[str], *testi: str) -> int:
    r = set(radici(" ".join(testi)))
    return sum(1 for p in parole_ if p in r or any(len(p) >= 5 and (x.startswith(p[:5])) for x in r))


def _titolo(testo: str, c: Ctx) -> str:
    """«programma la pulizia dei filtri sulla Libeccio entro marzo» → «Pulizia dei filtri»"""
    t = re.sub(r"^\W*(?:per favore\s+)?(?:crea(?:mi)?|programma|pianifica|organizza|fissa|prenota|aggiungi|inserisci|metti in (?:agenda|programma|lista)|bisogna|dobbiamo|fai fare|facciamo fare)\s+", "", testo.strip(), flags=re.I)
    t = re.sub(r"^(?:un |il |l')?(?:intervento|lavoro)\s+(?:per |di |su )?(?=\w)(?!sulla|sul |entro)", "", t, flags=re.I)
    t = re.sub(r"\s*\b(?:sulla|sul|alla|della|per la|nella)\s+(?:nave\s+)?(?:" + "|".join(re.escape(nv["nome"]) for nv in c.navi) + r")\b", "", t, flags=re.I) if c.navi else t
    t = re.sub(r"\s*,?\s*\b(?:entro|tra|fra|per il|per la|prima di|domani|dopodomani|urgente|con priorit|la (?:prossima )?settimana|il mese|a (?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)|in (?:porto|bacino|mare)|il \d|al \d)\b.*$", "", t, flags=re.I)
    t = re.sub(r"^(?:il|lo|la|i|gli|le|un|una|l')\s*", "", t.strip(" .,!?"), flags=re.I)
    return "" if normalizza(t) in ("", "intervento", "lavoro", "lo", "manutenzione") else t


def p_crea_intervento(c: Ctx, i: Intento):
    quando = E.data(i.testo, c.oggi)
    extra = {k: v for k, v in {"priorita": E.priorita(i.testo), "dove": E.luogo(i.testo), "scadenza": quando.isoformat() if quando else None}.items() if v}
    dia, _nome = i.dati.get("diagnosi_id"), None
    titolo = "" if dia else _titolo(i.testo, c)
    if not dia:
        r = yield Chiamata("diagnostica", c.arg)
        if "mancano" in r:
            return male(r, i)
        chiave = _chiave_lavoro(i.testo, c)
        aperte = r.get("diagnosi", [])
        punti = [(_punti(chiave, d["nome"], d["rimedio"]), d) for d in aperte]
        meglio = max(punti, key=lambda x: x[0], default=(0, None))
        if meglio[0] >= 1:
            dia, _nome = meglio[1]["id"], r["nave"]
        elif not chiave and aperte:
            dia, _nome = aperte[0]["id"], r["nave"]
        elif not chiave or not titolo:
            return Risposta(f"Sulla {r.get('nave', 'nave')} non ci sono problemi aperti. Che lavoro devo programmare?", attesa={"intento": "crea_intervento", "dati": i.dati, "manca": "titolo", "testo": i.testo})
    r = yield Chiamata("crea_intervento", {**c.arg, **({"diagnosi_id": dia} if dia else {"titolo": titolo}), **extra})
    if no(r):
        return Risposta(r["errore"] + " Vuoi cambiarne la scadenza?" if r.get("intervento_id") else male(r, i).testo, ["Mostrami gli interventi"])
    v = r["intervento"]
    testo = "" if v["scadenza"] else "Non ha ancora una scadenza: dimmi tu, per esempio «entro fine mese»."
    return Risposta(testo, [f"Scrivi alla {v['nave']}", "Entro fine mese" if not v["scadenza"] else "Mostrami gli interventi", "Annulla"], offerta={"intento": "messaggio", "dati": {"nave": v["nave_id"], "nome": v["nave"], **({"diagnosi_id": v["diagnosi_id"]} if v["diagnosi_id"] else {})}} if v["scadenza"] else None,
                    attesa=None if v["scadenza"] else {"intento": "sposta", "dati": {"intervento_id": v["id"], "nave": v["nave_id"], "nome": v["nave"]}, "manca": "scadenza", "testo": ""})


def _scegli_intervento(c: Ctx, i: Intento):
    """Quale intervento intende: quello detto, quello appena nominato, o l'unico aperto. Restituisce (id, risposta se non si capisce)."""
    if i.dati.get("intervento_id"):
        return i.dati["intervento_id"], None
    r = yield Chiamata("leggi_interventi", {**({"nave": c.navi[0]["id"]} if c.navi else {"tutta_la_flotta": True}), "solo_aperti": True})
    voci = r.get("interventi", [])
    if not voci:
        return None, Risposta("Non ci sono interventi aperti" + (f" sulla {c.navi[0]['nome']}" if c.navi else "") + ".", ["Quali problemi ci sono?"])
    chiave = _chiave_lavoro(i.testo, c)
    punti = sorted(((_punti(chiave, v["titolo"], v["descrizione"]), v) for v in voci), key=lambda x: -x[0])
    if punti[0][0] and (len(punti) == 1 or punti[0][0] > punti[1][0]):
        return punti[0][1]["id"], None
    recente = next((e["id"] for e in reversed(c.ingresso["stato_conversazione"]["cose_recenti"]) if e["tipo"] == "intervento" and any(v["id"] == e["id"] for v in voci)), None)
    if len(voci) == 1 or (recente and not c.navi):
        return voci[0]["id"] if len(voci) == 1 else recente, None
    di_nave = [v for v in voci if c.nave and v["nave_id"] == c.nave["id"]]
    if len(di_nave) == 1:
        return di_nave[0]["id"], None
    return None, Risposta("Quale intervento? " + "; ".join(f"«{v['titolo']}» ({v['nave']})" for v in voci[:5]) + ".", [v["titolo"] for v in voci[:3]], attesa={"intento": i.nome, "dati": i.dati, "manca": "intervento", "testo": i.testo})


def p_fatto(c: Ctx, i: Intento):
    scelto, r0 = yield from _scegli_intervento(c, i)
    if scelto is None and c.nave and r0 and "Non ci sono" in r0.testo:
        d = yield Chiamata("diagnostica", c.arg)  # il lavoro non era in programma: si crea e si chiude
        chiave = _chiave_lavoro(i.testo, c)
        meglio = max(((_punti(chiave, x["nome"], x["rimedio"], x["semplice"]), x) for x in d.get("diagnosi", [])), key=lambda x: x[0], default=(0, None))
        if meglio[0]:
            r = yield Chiamata("crea_intervento", {**c.arg, "diagnosi_id": meglio[1]["id"]})
            scelto = r.get("intervento", {}).get("id") or r.get("intervento_id")
    if scelto is None:
        return r0
    r = yield Chiamata("aggiorna_intervento", {"intervento_id": scelto, "stato": "fatto"})
    if no(r):
        return male(r, i)
    rimasti = r["problemi_rimasti"]
    testo = f"Sulla {r['nave']} resta: {elenco([mi(x) for x in rimasti])}." if rimasti else f"La {r['nave']} non ha altri problemi aperti."
    return Risposta(testo, ["Quanto abbiamo risparmiato?", f"Ottimizza la {r['nave']}", "Annulla"])


def p_sposta(c: Ctx, i: Intento):
    quando = E.data(i.testo, c.oggi)
    scelto, r0 = yield from _scegli_intervento(c, i)
    if scelto is None:
        return r0
    if quando is None:
        return Risposta("A quando lo sposto?", ["A fine mese", "Tra due settimane"], attesa={"intento": "sposta", "dati": {**i.dati, "intervento_id": scelto}, "manca": "scadenza", "testo": i.testo})
    r = yield Chiamata("aggiorna_intervento", {"intervento_id": scelto, "scadenza": quando.isoformat()})
    return male(r, i) if no(r) else Risposta("", ["Mostrami gli interventi", f"Scrivi alla {r['nave']}", "Annulla"])


def p_priorita(c: Ctx, i: Intento):
    p = E.priorita(i.testo) or ("alta" if contiene(normalizza(i.testo), "alza", "alta") else "bassa" if contiene(normalizza(i.testo), "abbassa", "bassa") else None)
    scelto, r0 = yield from _scegli_intervento(c, i)
    if scelto is None:
        return r0
    if p is None:
        return Risposta("Che priorità metto: alta, media o bassa?", ["Alta", "Bassa"])
    r = yield Chiamata("aggiorna_intervento", {"intervento_id": scelto, "priorita": p})
    return male(r, i) if no(r) else Risposta("", ["Mostrami gli interventi", "Annulla"])


def p_elimina_intervento(c: Ctx, i: Intento):
    scelto, r0 = yield from _scegli_intervento(c, i)
    if scelto is None:
        return r0
    r = yield Chiamata("elimina_intervento", {"intervento_id": scelto})
    return male(r, i) if no(r) else Risposta("Lo elimino? Serve la tua conferma.", ["Sì", "No"])


def p_interventi(c: Ctx, i: Intento):
    r = yield Chiamata("leggi_interventi", {**({"nave": c.nave["id"]} if c.nave else {"tutta_la_flotta": True}), "solo_aperti": not contiene(normalizza(i.testo), "fatti", "completati", "passati", "tutti", "finiti"), "mostra": True})
    if no(r):
        return male(r, i)
    v, dove = r["interventi"], f" sulla {r['nave']}" if r["nave"] else ""
    if not v:
        return Risposta(f"Non ci sono lavori in programma{dove}.", ["Quali problemi ci sono?", "E su tutta la flotta?"], offerta={"intento": "diagnosi", "dati": c.arg | {"nome": (c.nave or {}).get("nome")}})
    primo = v[0]
    testo = f"{'C’è un lavoro' if len(v) == 1 else f'Ci sono {len(v)} lavori'}{dove}. " + (f"Il primo è «{primo['titolo']}»" + (f" sulla {primo['nave']}" if not r["nave"] else "") + (f", {'era previsto per il' if primo['scaduto'] else 'entro il'} {tempo.data_estesa(date.fromisoformat(primo['scadenza']))}." if primo["scadenza"] else ", senza scadenza."))
    return Risposta(testo, ["Segna il primo come fatto" if len(v) > 1 else "Segnalo come fatto", f"Scrivi alla {primo['nave']}"])


def p_ignora(c: Ctx, i: Intento):
    r = yield Chiamata("diagnostica", c.arg)
    if no(r):
        return male(r, i)
    if not r["diagnosi"]:
        return Risposta(f"Sulla {r['nave']} non ci sono problemi aperti.")
    if len(r["diagnosi"]) > 1:
        punti = sorted(((_punti(_chiave_lavoro(i.testo, c), d["nome"]), d) for d in r["diagnosi"]), key=lambda x: -x[0])
        if punti[0][0] == punti[1][0]:
            return Risposta("Quale dei due? " + "; ".join(d["nome"] for d in r["diagnosi"]) + ".", [f"Ignora: {mi(d['nome'])}" for d in r["diagnosi"][:3]])
        d = punti[0][1]
    else:
        d = r["diagnosi"][0]
    r = yield Chiamata("segna_diagnosi", {"diagnosi_id": d["id"], "stato": "ignorata", "nota": "Segnato come falso allarme dalla chat"})
    return male(r, i) if no(r) else Risposta("Non lo segnalerò più finché non lo riapri.", ["Annulla", "Come va la flotta?"])


# ------------------------------------------------------------------------------------------------- messaggi, rapporti, prezzi


def p_messaggio(c: Ctx, i: Intento):
    t = normalizza(i.testo)
    libero = re.search(r"\b(?:dicendo(?:gli|le)?|per dir(?:gli|e)|dille|digli|scrivi(?:gli|le)? che|che dica)\b\s*(?:che\s+)?[:,]?\s*(.+)$|:\s*(.{8,})$", i.testo, re.I)
    if libero:
        frase = (libero[1] or libero[2]).strip()
        r = yield Chiamata("prepara_messaggio", {**c.arg, "testo": frase[0].lower() + frase[1:] + ("" if frase.endswith((".", "!", "?")) else ".")})
        return male(r, i) if no(r) else Risposta("", ["Annulla"])
    arg = {**c.arg, **{k: i.dati[k] for k in ("diagnosi_id", "ottimizzazione_id") if i.dati.get(k)}}
    if len(arg) <= 1 and not contiene(t, "misura", "situazione"):
        recente = next((e for e in reversed(c.ingresso["stato_conversazione"]["cose_recenti"]) if e["tipo"] == "ottimizzazione"), None)
        if (recente and (not c.nave or c.nave["nome"] in recente["etichetta"])) and (contiene(t, "regolazione", "regolazioni") or (c.ingresso["stato_conversazione"].get("cervello") or {}).get("ultimo", {}).get("intento") in ("ottimizza", "applica")):
            arg["ottimizzazione_id"] = recente["id"]
        else:
            r = yield Chiamata("diagnostica", c.arg)
            if "mancano" in r:
                return male(r, i)
            if r.get("diagnosi"):
                arg |= {"nave": r["nave_id"], "diagnosi_id": r["diagnosi"][0]["id"]}
    r = yield Chiamata("prepara_messaggio", arg)
    return male(r, i) if no(r) else Risposta("", ["Annulla", "Mostrami gli interventi"])


def p_rapporto(c: Ctx, i: Intento):
    t = normalizza(i.testo)
    flotta = contiene(t, "flotta", "tutte le navi", "generale", "completo") or not c.nave
    r = yield Chiamata("crea_rapporto", {"tutta_la_flotta": True} if flotta else c.arg)
    return male(r, i) if no(r) else Risposta("", ["Annulla", "Come va la flotta?"])


def p_leggi_rapporti(c: Ctx, i: Intento):
    r = yield Chiamata("leggi_rapporti", {"mostra": True})
    v = r["rapporti"]
    return Risposta(f"Ci sono {len(v)} rapporti. L'ultimo è «{v[0]['titolo']}»." if v else "Non c'è ancora nessun rapporto. Ne creo uno della flotta?", [] if v else ["Crea il rapporto della flotta"], offerta=None if v else {"intento": "rapporto", "dati": {}})


def _voce_prezzo(testo: str) -> str | None:
    t = normalizza(testo)
    if contiene(t, "co2", "ets", "quota", "quote", "emissioni"):
        return "co2_ue_eur"
    if contiene(t, "cambio", "euro dollaro", "eur usd"):
        return "cambio_eur_usd"
    f = E.carburante(testo)
    return f"prezzo_{f.lower()}" if f else None


def p_prezzo(c: Ctx, i: Intento):
    voce = i.dati.get("voce") or _voce_prezzo(i.testo)
    v = i.dati.get("valore") or E.prezzo(i.testo)
    if v is None and (m := re.search(r"(\d+(?:[.,]\d+)*)", normalizza(i.testo).replace("co2", ""))):
        v = E.numero(m[1])
    if voce is None:
        return Risposta("Quale prezzo cambio? VLSFO, HSFO, MGO, GNL o la CO₂ europea?", ["VLSFO", "MGO", "HSFO"], attesa={"intento": "prezzo", "dati": {"valore": v} if v else {}, "manca": "voce", "testo": ""})
    if v is None:
        return Risposta("A quanto lo metto?", attesa={"intento": "prezzo", "dati": {"voce": voce}, "manca": "valore", "testo": ""})
    if voce.startswith("prezzo") and E.valuta(i.testo) == "EUR":
        imp = yield Chiamata("leggi_impostazioni", {})
        v = round(v * next(x["valore"] for x in imp["voci"] if x["chiave"] == "cambio_eur_usd"), 1)
    r = yield Chiamata("imposta_prezzo", {"voce": voce, "valore": v})
    if no(r):
        return male(r, i)
    s = r["spreco_flotta"]
    return Risposta(f"Con questo prezzo lo spreco della flotta vale {usd(s['usd_giorno'])} al giorno.", ["Annulla", "Come va la flotta?"])


def p_prezzi(c: Ctx, i: Intento):
    r = yield Chiamata("leggi_impostazioni", {"mostra": True})
    voce = _voce_prezzo(i.testo)
    x = next((y for y in r["voci"] if y["chiave"] == voce), None)
    data = tempo.data_estesa(date.fromisoformat(r["data_prezzi"]), con_anno=True)
    testo = f"{x['nome']}: **{n(x['valore'], 2 if x['chiave'] == 'cambio_eur_usd' else 0)} {x['unita']}**." if x else "Nei conti uso " + elenco([f"{y['nome'].replace('Prezzo ', '')} a {n(y['valore'])} $" for y in r["voci"] if y["chiave"].startswith("prezzo")]) + " a tonnellata, più la CO₂ europea dove si paga."
    return Risposta(f"{testo} I prezzi dei carburanti sono del {data}, non in diretta: se cambiano, dimmelo e li aggiorno.", ["Metti il VLSFO a 650", "Cos'è la CO₂ europea?"])


# ------------------------------------------------------------------------------------------------------------ misure e navi

_ALIAS_MISURA = {
    "sfoc": r"consumo(?: specifico)?|sfoc", "pmax": r"pmax|p max|pressione massima", "pcomp": r"pcomp|p comp|(?:pressione di )?compressione", "pscav": r"pscav|p scav|(?:pressione )?(?:aria di )?lavaggio",
    "t_scarico": r"scarico|temperatura (?:di |dei gas di )?scarico|gas", "t_prima_turbina": r"prima (?:della )?turbina", "t_dopo_turbina": r"dopo (?:la |della )?turbina", "giri_turbo": r"giri (?:del )?turbo\w*",
    "dp_refrigerante": r"dp refrigerante|refrigerante", "dp_filtro": r"dp filtro|filtro", "contropressione": r"contropressione", "t_aria": r"aria aspirata|temperatura aria", "t_acqua": r"acqua",
}


def p_aggiungi_misura(c: Ctx, i: Intento):
    t = normalizza(i.testo)
    v = {k: E.numero(m[1]) for k, rx in _ALIAS_MISURA.items() if (m := re.search(rf"\b(?:{rx})\b\s*(?:a|di|e|e'|:|=)?\s*(\d+(?:[.,]\d+)?)", t))}
    v = {**i.dati.get("valori", {}), **v}
    k = i.dati.get("carico") or E.carico(i.testo)
    dati = {**i.dati, "valori": v, **({"carico": k} if k else {})}
    if len(v) < 2:
        return Risposta("Dettami i valori, per esempio: «carico 70%, consumo 171, pressione massima 160, compressione 135». Se hai un file, allegalo con la graffetta: è più preciso.", attesa={"intento": "aggiungi_misura", "dati": dati, "manca": "valori", "testo": ""})
    if not k:
        return Risposta("A che carico era il motore?", ["75%", "50%"], attesa={"intento": "aggiungi_misura", "dati": dati, "manca": "carico", "testo": ""})
    r = yield Chiamata("aggiungi_misura", {**c.arg, "carico": k, "valori": v})
    return male(r, i, dati) if no(r) else Risposta("Controlla i valori: li aggiungo solo dopo il tuo sì. Con così pochi dati la diagnosi sarà meno sicura.", ["Sì", "No"])


def p_importa(c: Ctx, i: Intento):
    r = yield Chiamata("importa_file", {"nave": c.navi[0]["id"]} if c.navi else ({"nave": i.dati["nave"]} if i.dati.get("nave") else {}))
    if no(r):
        return male(r, i)
    t = f"Ho letto il file: {'una misura' if r['misure'] == 1 else str(r['misure']) + ' misure'}, {r['colonne']} colonne riconosciute."
    if r["conversioni"]:
        t += " Ho fatto queste conversioni: " + ", ".join(r["conversioni"]) + "."
    if r["ignorate"]:
        t += " Non ho capito: " + ", ".join(r["ignorate"][:5]) + "."
    return Risposta(t + f" Le aggiungo alla {r['nave']}?", ["Sì", "No"])


def p_crea_nave(c: Ctx, i: Intento):
    t, d = normalizza(i.testo), dict(i.dati)
    m = re.search(r"nave\s+(?:chiamata\s+|di nome\s+|che si chiama\s+)?[«\"']?([A-ZÀ-Ú][\w'À-ú]*(?:\s+[A-ZÀ-Ú][\w'À-ú]*)*)", i.testo) or re.search(r"(?:chiamata|di nome|si chiama|nave)\s+([a-zà-ú]{3,})", i.testo, re.I)
    if m and "nome" not in d and normalizza(m[1]) not in ("con", "nuova", "alla", "che"):
        d["nome"] = m[1][0].upper() + m[1][1:]
    if m := re.search(r"(\d+(?:[.,]\d+)*)\s*(kw|mw|megawatt|kilowatt)", t):
        v = E.numero(m[1])
        d["potenza_kw"] = v * 1000 if m[2].startswith("m") else v
    elif i.dati.get("_manca") == "potenza_kw" and (m := re.search(r"(\d+(?:[.,]\d+)*)", t)):
        d["potenza_kw"] = E.numero(m[1])
    if m := re.search(r"(\d+)\s*(?:giri|rpm)", t):
        d["giri"] = float(m[1])
    if m := re.search(r"(\d+)\s*cilindri", t):
        d["cilindri"] = int(m[1])
    if f := E.carburante(i.testo):
        d["carburante"] = f
    if contiene(t, "camme"):
        d["controllo"] = "camme"
    d.pop("_manca", None)
    if not d.get("nome"):
        return Risposta("Come si chiama la nave?", attesa={"intento": "crea_nave", "dati": d, "manca": "nome", "testo": ""})
    r = yield Chiamata("crea_nave", {k: v for k, v in d.items() if k not in ("nave",)})
    if "mancano" in r:
        return Risposta(r["domanda"], attesa={"intento": "crea_nave", "dati": d, "manca": "potenza_kw", "testo": ""})
    if no(r):
        return male(r, i)
    return Risposta("Controlla i dati e dammi il tuo ok. All'inizio userò una curva tipica: per diagnosi affidabili poi servirà la prova al banco vera.", ["Sì", "No"])


def p_modifica_nave(c: Ctx, i: Intento):
    t, cambi = normalizza(i.testo), {}
    if contiene(t, "carburante", "a gasolio", "gasolio") and (f := E.carburante(re.sub(r"(?i)carburante", " ", i.testo))):
        cambi["carburante"] = f
    if m := re.search(r"(?:direttor\w+|capo macchinista).*?(?:si chiama|è|e'|in|con)\s+([A-ZÀ-Ú][\w'À-ú]+(?:\s+[A-ZÀ-Ú][\w'À-ú]+)*)\s*$", i.testo.strip(" .!")):
        cambi["direttore"] = m[1]
    if m := re.search(r"(\d{2,3})\s*giorni|giorni (?:di|in) mare.*?(\d{2,3})", t):
        cambi["giorni_mare_anno"] = int(m[1] or m[2])
    if m := re.search(r"(\d{1,3})\s*%?.*viaggi europei|(?:quota europea|viaggi europei).*?(\d{1,3})", t):
        cambi["quota_ue"] = int(m[1] or m[2]) / 100
    if m := re.search(r"(?i)\brinomina\b.*?\bin\s+(.+)$", i.testo.strip(" .!")):
        cambi["nome"] = m[1].strip()
    if not cambi:
        return Risposta("Posso cambiare carburante, direttore di macchina, giorni di mare all'anno, quota di viaggi europei e nome. Dimmi che cosa e il valore nuovo.")
    r = yield Chiamata("modifica_nave", {**c.arg, "cambi": cambi})
    return male(r, i, i.dati) if no(r) else Risposta("Confermi la modifica?", ["Sì", "No"])


def p_elimina_nave(c: Ctx, i: Intento):
    if not c.navi:
        return Risposta("Quale nave devo eliminare? Scrivimi il nome.", attesa={"intento": "elimina_nave", "dati": {}, "manca": "nave", "testo": i.testo})
    r = yield Chiamata("elimina_nave", {"nave": c.navi[0]["id"]})
    return male(r, i) if no(r) else Risposta("Attenzione: si perdono tutti i suoi dati e non si può tornare indietro. Confermi?", ["No", "Sì"])


# ------------------------------------------------------------------------------------------------- memoria, aiuto, conversazione


def p_nome(c: Ctx, i: Intento):
    m = re.search(r"(?i)(?:mi chiamo|chiamami|il mio nome è|il mio nome e')\s+([\wÀ-ú']+(?:\s+[A-ZÀ-Ú][\wÀ-ú']+)?)", i.testo)
    r = yield Chiamata("ricorda", {"testo": m[1][0].upper() + m[1][1:], "nome": True}) if m else Chiamata("leggi_ricordi", {})
    return male(r, i) if no(r) else Risposta("", ["Come va la flotta?", "Che cosa guardo oggi?"])


def p_ricorda(c: Ctx, i: Intento):
    t = re.sub(r"(?i)^\W*(?:ricordati|ricorda|tieni a mente|memorizza|segnati|non dimenticare)\b(?:\s+che|\s+di|\s*[:,])?\s*", "", i.testo).strip()
    if not t:
        return Risposta("Che cosa devo ricordare?")
    r = yield Chiamata("ricorda", {"testo": t[0].upper() + t[1:], **({"nave": c.navi[0]["id"]} if c.navi else {})})
    return male(r, i) if no(r) else Risposta("", ["Che cosa ti ricordi?", "Annulla"])


def p_leggi_ricordi(c: Ctx, i: Intento):
    r = yield Chiamata("leggi_ricordi", {})
    v = r["ricordi"]
    return Risposta("Mi hai chiesto di ricordare:\n\n" + "\n".join(f"- {x['testo']}" for x in v) if v else "Non mi hai ancora chiesto di ricordare niente. Prova con «ricordati che la Libeccio va in bacino a marzo».")


def p_dimentica(c: Ctx, i: Intento):
    v = c.ingresso["ricordi"]
    if not v:
        return Risposta("Non ho ricordi salvati.")
    chiave = set(radici(re.sub(r"(?i)dimentica(?:ti)?|cancella|elimina|togli|ricord\w+|che", "", i.testo)))
    punti = sorted(((len(chiave & set(radici(x["testo"]))), x) for x in v), key=lambda x: -x[0])
    if len(v) > 1 and (not punti[0][0] or punti[0][0] == punti[1][0]):
        return Risposta("Quale ricordo cancello?\n\n" + "\n".join(f"- {x['testo']}" for x in v), [f"Dimentica che {mi(x['testo'])}" for x in v[:3]])
    r = yield Chiamata("dimentica", {"ricordo_id": punti[0][1]["id"]})
    return male(r, i) if no(r) else Risposta("Lo cancello?", ["Sì", "No"])


def p_glossario(c: Ctx, i: Intento):
    r = yield Chiamata("cerca_conoscenza", {"domanda": i.testo})
    if not r["voci"]:
        return Risposta("Questa non la so spiegare. Conosco le parole del motore e dei consumi: per esempio SFOC, turbosoffiante, NOx, CII, carena.", ["Cos'è lo SFOC?", "Cos'è la turbosoffiante?", "Come trovi le regolazioni?"])
    v = r["voci"][0]
    return Risposta(f"**{v['titolo']}.** {v['testo']}", [f"Cos'è: {mi(x['titolo'])}?" for x in r["voci"][1:3]] + ["Come va la flotta?"])


def p_storico(c: Ctx, i: Intento):
    r = yield Chiamata("storico_azioni", {})
    v = r["azioni"][:6]
    stati = {"eseguita": "fatto", "confermata": "confermato", "annullata": "annullato", "rifiutata": "rifiutato", "scaduta": "scaduto", "superata": "sostituito", "errore": "non riuscito"}
    return Risposta("In questa chat, dall'ultima:\n\n" + "\n".join(f"- {x['descrizione']} ({stati.get(x['stato'], x['stato'])})" for x in v) if v else "In questa chat non ho ancora cambiato niente.", ["Annulla l'ultima"] if any(x["annullabile"] for x in v) else [])


def p_apri(c: Ctx, i: Intento):
    t = normalizza(i.testo)
    pagina = next((p for p, rx in [("diagnosi", "diagnos|problem"), ("ottimizza", "ottimizz|regolazion"), ("interventi", "intervent|lavor"), ("dati", r"\bdati\b|import"), ("rapporti", "rapport|report"), ("impostazioni", "impostazion|prezz"), ("flotta", "flott|mappa|carta")] if re.search(rx, t)), "nave" if c.nave else "flotta")
    r = yield Chiamata("apri_pagina", {"pagina": pagina, **(c.arg if pagina in ("nave", "ottimizza") else {})})
    return male(r, i) if no(r) else Risposta(f"Ecco la pagina {r['aperta']}." if pagina != "nave" else f"Ecco la {r['aperta']}.")


def p_annulla(c: Ctx, i: Intento):
    if c.ingresso["proposte_attive"]:
        return (yield from p_no(c, i))
    r = yield Chiamata("annulla_azione", {})
    return male(r, i) if no(r) else Risposta("", [])


def p_si(c: Ctx, i: Intento):
    p = c.ingresso["proposte_attive"]
    if len(p) > 1:
        return Risposta("Ci sono più proposte: usa il pulsante di quella che vuoi confermare, così non sbaglio.")
    r = yield Chiamata("decidi_proposta", {"azione_id": p[0]["azione_id"], "decisione": "conferma"})
    if no(r):
        return male(r, i)
    s = {"applica_regolazione": ["Quanto abbiamo risparmiato?", "Come va la flotta?"], "importa_file": ["Che cosa dice la misura?"], "aggiungi_misura": ["Che cosa dice la misura?"], "crea_nave": ["Apri la pagina dati"]}.get(r["tipo"], ["Come va la flotta?"])
    return Risposta("", s, offerta={"intento": "diagnosi", "dati": {"nave": r["nave_id"]}} if r["tipo"] in ("importa_file", "aggiungi_misura") else None)


def p_no(c: Ctx, i: Intento):
    for p in c.ingresso["proposte_attive"]:
        r = yield Chiamata("decidi_proposta", {"azione_id": p["azione_id"], "decisione": "rifiuta"})
        if no(r):
            return male(r, i)
    return Risposta("" if c.ingresso["proposte_attive"] else "Va bene, lascio stare.", ["Come va la flotta?", "Che cosa guardo oggi?"])


def _fissa(testo: str, seguiti: list[str] | None = None, offerta: dict | None = None):
    def f(c: Ctx, i: Intento):
        return Risposta(testo.replace("{nome}", f" {c.ingresso['nome_persona']}" if c.ingresso.get("nome_persona") else ""), seguiti or [], offerta)
        yield  # noqa: RET503 - rende la funzione un generatore

    return f


ESEMPI = ["Come va la flotta?", "Perché la Libeccio consuma troppo?", "Ottimizza la Scirocco", "Quanto stiamo sprecando?"]
p_aiuto = _fissa(
    "Leggo i dati dei motori delle tue navi e ti aiuto a consumare meno carburante. Puoi chiedermi di:\n\n- **capire**: come va la flotta, perché una nave consuma troppo, com'è cambiata nel tempo\n- **risparmiare**: cercare le regolazioni migliori, provare un «e se…», calcolare quanto vale\n"
    "- **fare**: programmare e chiudere gli interventi, scrivere al direttore di macchina, creare rapporti, cambiare i prezzi, aggiungere misure e navi\n- **spiegare**: qualsiasi parola che non conosci\n\nLe cose importanti le faccio solo dopo il tuo sì. Le altre si possono annullare.", ESEMPI)
p_saluto = _fissa("Ciao{nome}! Vuoi che ti dica come va la flotta?", ["Come va la flotta?", "Che cosa guardo oggi?", "Che cosa sai fare?"], {"intento": "flotta", "dati": {}})
p_grazie = _fissa("Di niente{nome}.", ["Che cosa guardo oggi?"])
p_si_vuoto = _fissa("Va bene. Che cosa vuoi che faccia?", ["Come va la flotta?", "Che cosa guardo oggi?"])
p_fuori = _fissa("Di questo non mi occupo: guardo i motori delle navi e il carburante che consumano.", ["Come va la flotta?", "Che cosa sai fare?"])


def p_situazione(c: Ctx, i: Intento):
    return (yield from (p_nave if c.nave else p_flotta)(c, i))


def p_sconosciuto(c: Ctx, i: Intento):
    r = yield Chiamata("cerca_conoscenza", {"domanda": i.testo})
    if r["voci"]:
        v = r["voci"][0]
        return Risposta(f"**{v['titolo']}.** {v['testo']}", ["Come va la flotta?", "Che cosa sai fare?"])
    return Risposta("Non ho capito bene che cosa ti serve. Prova a dirlo con altre parole, magari con il nome della nave: per esempio «perché la Libeccio consuma troppo?».", ESEMPI)


PIANI = {
    "flotta": p_flotta, "oggi": p_oggi, "nave": p_nave, "situazione": p_situazione, "posizione": p_posizione, "cii": p_cii, "diagnosi": p_diagnosi, "misure": p_misure, "cilindri": p_cilindri, "andamento": p_andamento, "curva": p_curva,
    "confronta": p_confronta, "risparmio": p_risparmio, "ottimizza": p_ottimizza, "applica": p_applica, "simula": p_simula, "crea_intervento": p_crea_intervento, "fatto": p_fatto, "sposta": p_sposta, "priorita": p_priorita,
    "elimina_intervento": p_elimina_intervento, "interventi": p_interventi, "ignora": p_ignora, "messaggio": p_messaggio, "rapporto": p_rapporto, "leggi_rapporti": p_leggi_rapporti, "prezzo": p_prezzo, "prezzi": p_prezzi,
    "aggiungi_misura": p_aggiungi_misura, "importa": p_importa, "crea_nave": p_crea_nave, "modifica_nave": p_modifica_nave, "elimina_nave": p_elimina_nave, "nome": p_nome, "ricorda": p_ricorda, "leggi_ricordi": p_leggi_ricordi,
    "dimentica": p_dimentica, "glossario": p_glossario, "fatto_da_navi": p_storico, "apri": p_apri, "annulla": p_annulla, "si": p_si, "si_vuoto": p_si_vuoto, "no": p_no, "aiuto": p_aiuto, "saluto": p_saluto, "grazie": p_grazie, "fuori": p_fuori, "sconosciuto": p_sconosciuto,
}
