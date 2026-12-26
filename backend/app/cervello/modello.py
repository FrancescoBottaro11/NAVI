"""Il cervello locale dietro all'interfaccia di un modello vero. Non tiene memoria propria: a ogni chiamata rilegge il messaggio, rifà il
piano con i risultati già arrivati e dice il passo dopo. Quello che serve al messaggio successivo viaggia in `memoria`."""

from __future__ import annotations

import json
import re
import uuid

from app.cervello import entita as E
from app.cervello.intenti import Intento, dividi, navi_nella_parte, riconosci
from app.cervello.piani import PIANI, Chiamata, Ctx, Risposta
from app.cervello.testo import contiene, normalizza, parole
from app.motore import traccia
from app.motore.azioni import e_conferma, e_rifiuto
from app.motore.llm import LLM, ChiamataStrumento, PassoAgente, RispostaNavi

# Intenti che hanno senso ripetuti su un'altra nave («e la Scirocco?») o a un altro carico («e al 50%?»)
RIPETIBILI = {"nave", "situazione", "diagnosi", "misure", "cilindri", "andamento", "curva", "risparmio", "ottimizza", "cii", "posizione", "messaggio", "rapporto", "interventi", "simula"}
# Senza una nave detta, questi parlano di tutta la flotta e non di quella di prima
DI_FLOTTA = {"flotta", "oggi", "prezzi", "prezzo", "glossario", "aiuto", "crea_nave", "ricorda"}


def _con(nome: str, dati: dict, testo: str = "") -> Intento:
    return Intento(nome, {k: v for k, v in (dati or {}).items() if v is not None}, testo)


def _completa_attesa(testo: str, attesa: dict, intento: Intento, navi: list[dict]) -> Intento | None:
    """La persona ha risposto alla domanda di prima: si riprende da lì."""
    manca, dati, corto = attesa["manca"], dict(attesa.get("dati") or {}), len(parole(testo)) <= 8
    riprendi = lambda d, t="": _con(attesa["intento"], d, " ".join(filter(None, [attesa.get("testo", ""), t])))
    if manca == "nave" and navi and corto:
        return riprendi({**dati, "nave": navi[0]["id"], "nome": navi[0]["nome"]}, testo)
    if manca == "navi" and navi:
        return riprendi(dati, testo)
    if manca == "scadenza" and corto and E.data(testo, E.date.today()):
        return riprendi(dati, testo)
    if manca in ("valore", "potenza_kw", "carico", "valori") and re.search(r"\d", testo) and (corto or manca == "valori"):
        t = normalizza(testo)
        if manca == "valore":
            v = E.prezzo(testo) or E.numero(re.search(r"\d+(?:[.,]\d+)*", t)[0])
            return riprendi({**dati, "valore": v})
        if manca == "carico" and (k := E.carico(testo) or E.carico(f"al {testo}%")):
            return riprendi({**dati, "carico": k})
        return riprendi({**dati, "_manca": manca} if manca == "potenza_kw" else dati, testo)
    if manca == "voce" and corto and (E.carburante(testo) or contiene(normalizza(testo), "co2", "cambio")):
        return riprendi(dati, testo)
    if manca == "nome" and corto and intento.nome in ("sconosciuto", "nave"):
        return riprendi({**dati, "nome": testo.strip(" .!").title()})
    if manca in ("intervento", "titolo") and intento.nome in ("sconosciuto", "misure", "glossario", "interventi", "nave", "crea_intervento", "curva") and len(parole(testo)) <= 14:
        return riprendi(dati, testo)
    return None


def capisci(ingresso: dict) -> list[tuple[Intento, Ctx]]:
    """Messaggio → una o più cose da fare, ognuna con la sua nave."""
    testo = ingresso["messaggio"]
    nominate, stato = ingresso["navi_nominate"], ingresso["stato_conversazione"]
    memoria = stato.get("cervello") or {}
    discussa = stato.get("nave_in_discussione")
    ctx = lambda navi, nave: Ctx(ingresso, navi, nave)
    if ingresso["allegati"] and not re.search(r"\b(?:scrivi|rapporto|programma)\b", normalizza(testo)):
        return [(_con("importa", {}, testo), ctx(nominate, nominate[0] if nominate else None))]
    if e_conferma(testo) or e_rifiuto(testo):
        si = e_conferma(testo)
        if ingresso["proposte_attive"]:
            return [(_con("si" if si else "no", {}, testo), ctx([], discussa))]
        if si and (o := memoria.get("offerta")):
            nave = {"id": o["dati"]["nave"], "nome": o["dati"].get("nome") or (discussa or {}).get("nome", "")} if o["dati"].get("nave") else discussa
            return [(_con(o["intento"], o["dati"], ""), ctx([], nave))]
        if si:
            return [(_con("si_vuoto", {}, testo), ctx([], discussa))]
        if not re.match(r"(?i)\s*annulla", testo):
            return [(_con("no", {}, testo), ctx([], discussa))]
    fuori, corrente = [], nominate[0] if nominate else discussa
    parti = dividi(testo)
    for n_parte, parte in enumerate(parti):
        navi = navi_nella_parte(parte, nominate)
        i = riconosci(parte, nominate)
        if n_parte == 0 and (a := memoria.get("attesa")) and (ripreso := _completa_attesa(testo, a, i, nominate)) is not None:
            nave = navi[0] if navi else ({"id": ripreso.dati["nave"], "nome": ripreso.dati.get("nome", "")} if ripreso.dati.get("nave") else corrente)
            return [(ripreso, ctx(nominate, nave))]
        ultimo = memoria.get("ultimo") or {}
        t = normalizza(parte)
        breve = len(parole(parte)) <= 5
        if ultimo.get("intento") in RIPETIBILI and breve:
            carico = E.carico(parte) or E.carico(re.sub(r"^e\s+", "", t))
            if navi and i.nome == "nave" and re.match(r"^(?:e|invece|anche)\b|^(?:la |il )?\w+$", t):
                i = _con(ultimo["intento"], ultimo.get("dati", {}), "")
            elif carico and i.nome in ("sconosciuto", "misure", "nave", "situazione") and ultimo["intento"] in ("ottimizza", "curva", "simula"):
                i = _con(ultimo["intento"], {**ultimo.get("dati", {}), "carico": carico}, "")
            elif re.match(r"^e (?:per |su |di )?(?:tutta )?(?:la )?flotta$|^e (?:tutte|in tutto|su tutta la flotta)", t):
                i = _con("risparmio" if ultimo["intento"] == "risparmio" else ultimo["intento"] if ultimo["intento"] in ("rapporto", "interventi", "cii", "diagnosi") else "flotta", {}, "flotta problemi")
                fuori.append((i, ctx([], None)))
                continue
        if i.nome == "simula" and ultimo.get("intento") == "simula" and "leva" not in i.dati and ultimo.get("dati", {}).get("leva"):
            i.dati["leva"] = ultimo["dati"]["leva"]
        nave = navi[0] if navi else corrente
        pagina = (ingresso.get("contesto_pagina") or {}).get("nave")
        generale = contiene(t, "flotta", "tutte le navi", "quale nave", "quali navi", "le navi", "tutte")
        if i.nome in DI_FLOTTA or (generale and not navi):
            nave = None if i.nome != "prezzo" else nave
        elif not navi and i.nome in ("diagnosi", "risparmio", "interventi", "cii", "rapporto") and not pagina and len(parole(parte)) >= 3:
            # «che problemi ci sono?», «quanto stiamo sprecando?»: domande sulla flotta, a meno che la frase indichi una nave precisa
            if re.search(r"\b(?:ci sono|abbiamo|stiamo|sprechiamo|ci costa|risparmiamo|risparmiato|in programma|aperti|piu (?:grave|gravi|caro|costoso|urgente|importante))\b", t) and not re.search(r"\b(?:questa|lei|sua|suo|qui)\b", t):
                nave = None
        fuori.append((i, ctx(navi, nave)))
        corrente = nave or corrente
    return fuori


class CervelloLocale(LLM):
    nome = "cervello locale"
    scrive_dai_risultati = True

    def complete_with_tools(self, *, system: str, input_items: list, strumenti: list[dict], timeout: float = 40.0, solo_risposta: bool = False) -> PassoAgente:
        traccia.registra_uso()
        ingresso = json.loads(input_items[0]["testo"])
        risultati = [json.loads(x["output"]) for x in input_items if x.get("tipo") == "risultato"]
        gen = self._piano(ingresso)
        try:
            passo = next(gen)
            for r in risultati:
                passo = gen.send(r)
        except StopIteration as fine:
            return PassoAgente(risposta=fine.value)
        if solo_risposta:
            return PassoAgente(risposta=RispostaNavi(testo="Mi fermo qui: era una richiesta lunga e non ho finito tutto. Chiedimi il resto in un altro messaggio."))
        ch = ChiamataStrumento(id=f"c_{uuid.uuid4().hex[:8]}", nome=passo.nome, argomenti=passo.argomenti)
        return PassoAgente(chiamate=[ch], grezzo=[])

    @staticmethod
    def _piano(ingresso: dict):
        cose = capisci(ingresso)
        testi, seguiti, offerta, attesa, ultimo = [], [], None, None, None
        nave_dopo: dict | None = None
        for i, c in cose:
            if c.nave is None and nave_dopo and i.nome not in DI_FLOTTA and len(cose) > 1 and i.nome != "flotta":
                c.nave = nave_dopo
            r: Risposta = yield from PIANI[i.nome](c, i)
            if r.testo:
                testi.append(r.testo)
            seguiti, offerta, attesa = r.seguiti, r.offerta, r.attesa
            if attesa and c.nave and attesa["manca"] not in ("nave", "navi") and i.nome != "crea_nave":
                attesa["dati"] = {"nave": c.nave["id"], "nome": c.nave.get("nome", ""), **attesa["dati"]}
            nave_dopo = c.nave or ({"id": r.offerta["dati"]["nave"], "nome": r.offerta["dati"].get("nome", "")} if r.offerta and r.offerta["dati"].get("nave") else None)
            if i.nome in RIPETIBILI:
                g = E.grandezza(i.testo) if i.nome in ("andamento", "misure") else None
                ultimo = {"intento": i.nome, "dati": {k: v for k, v in {**i.dati, "grandezza": i.dati.get("grandezza") or g, "mesi": i.dati.get("mesi")}.items() if v is not None and k not in ("nave", "nome", "diagnosi_id", "ottimizzazione_id")}}
            if attesa:  # manca un dato: il resto aspetta la risposta
                break
        if ultimo is None and cose[-1][0].nome in ("si", "no", "applica", "grazie", "annulla", "glossario"):
            ultimo = (ingresso["stato_conversazione"].get("cervello") or {}).get("ultimo")  # l'argomento resta quello di prima
        memoria = {k: v for k, v in {"offerta": offerta, "attesa": attesa, "ultimo": ultimo}.items() if v}
        return RispostaNavi(testo="\n\n".join(testi), seguiti=[s for s in seguiti if s], memoria=memoria or None)


__all__ = ["CervelloLocale", "Chiamata"]
