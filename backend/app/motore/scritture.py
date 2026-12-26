"""Gli strumenti che cambiano qualcosa (come `toof_scritture`). La politica (subito o con conferma) sta in `tipi_azione.TIPI`."""

from __future__ import annotations

from datetime import date

from app import models, tempo
from app.costanti import LUOGHI, PRIORITA, STATI_DIAGNOSI
from app.errors import errore_http
from app.motore import azioni, ricordi, stato as stato_svc
from app.motore.registro import mancano, rifiuto
from app.motore.strumenti import MOSTRA, NAVE, ContestoAgente, Rifiutato, _p, nave_di, strumento
from app.servizi import importa, regolazioni, scritture as svc, viste
from app.tecnica import costi


def _virgola(v: float, dec: int = 1) -> str:
    return svc._n(v, dec)


def _righe(**coppie) -> list[dict]:
    return [{"nome": k.replace("_", " ").capitalize(), "valore": str(v)} for k, v in coppie.items() if v not in (None, "")]


def _fatta(c: ContestoAgente, a: dict, tipo: str, etichetta: str, rif_tipo: str, rif_id: str, *, parametri: dict | None = None, nave_id=None, dettagli=None, conferma: str = "") -> models.Azione:
    r = azioni.registra_eseguita(c.db, user_id=c.user_id, chat_id=c.chat_id, tipo=tipo, etichetta=etichetta, rif_tipo=rif_tipo, rif_id=rif_id, parametri=parametri, nave_id=nave_id, dettagli=dettagli, chiave=a.get("_chiave"), dettaglio=conferma or None)
    c.azioni.append(azioni.scheda(r))
    if conferma:
        c.conferme.append(conferma)
    return r


def _proposta(c: ContestoAgente, a: dict, tipo: str, etichetta: str, rif_tipo: str, rif_id: str, parametri: dict, *, nave_id=None, dettagli=None) -> dict:
    r, gia = azioni.proponi_o_riusa(c.db, user_id=c.user_id, chat_id=c.chat_id, tipo=tipo, etichetta=etichetta, rif_tipo=rif_tipo, rif_id=rif_id, parametri=parametri, nave_id=nave_id, dettagli=dettagli, chiave=a.get("_chiave"))
    c.azioni.append(azioni.scheda(r))
    return {"in_attesa_di_conferma": True, "azione_id": r.id, "descrizione": etichetta, "era_gia_proposta": gia}


# ------------------------------------------------------------------------------------------------------------- regolazioni


@strumento("ottimizza_regolazioni", "Cerca le regolazioni del motore che consumano meno restando nei limiti (ottimizzazione bayesiana con vincoli) e salva il risultato. Non cambia niente a bordo.", _p(nave=NAVE, carico={"type": "number", "description": "Frazione della potenza massima, 0-1. Se manca vale quello di adesso."}, mostra=MOSTRA), scrittura=True)
def _ottimizza(c, a):
    nave = nave_di(c, a)
    if a.get("carico") and not 0.35 <= a["carico"] <= 0.95:
        raise errore_http(422, "carico", "Posso cercare le regolazioni fra il 35% e il 95% del carico.")
    d = viste.ottimizzazione_dict(c.db, regolazioni.calcola(c.db, nave, a.get("carico")))
    stato_svc.aggiungi_entita(c.stato, "ottimizzazione", d["id"], f"Regolazioni della {nave.nome}")
    c.mostra("regolazione", d, a)
    c.fonte(f"Ottimizzazione · {nave.nome}", f"/ottimizza?nave={nave.id}")
    return {k: v for k, v in d.items() if k not in ("carta", "prove")} | {"numero_prove": len(d["prove"]), "modo": d["carta"]["modo"], "sicurezza": d["carta"]["sicurezza_consiglio"], "avvertenze": d["carta"]["avvertenze"], "direttore": nave.direttore}


@strumento("applica_regolazione", "Propone di segnare come applicata l'ultima regolazione consigliata. Serve la conferma della persona. Navi non comanda il motore: lo fa il direttore di macchina.", _p(nave=NAVE, ottimizzazione_id={"type": "string"}), scrittura=True)
def _applica(c, a):
    nave = nave_di(c, a)
    q = c.db.query(models.Ottimizzazione).filter_by(nave_id=nave.id)
    o = q.filter_by(id=a["ottimizzazione_id"]).first() if a.get("ottimizzazione_id") else q.order_by(models.Ottimizzazione.creata_il.desc()).first()
    if o is None or o.stato not in ("calcolata", "proposta"):
        raise Rifiutato(mancano("ottimizzazione", domanda=f"Per la {nave.nome} non c'è una regolazione nuova da applicare: prima la devo calcolare. Lo faccio?"))
    d = viste.ottimizzazione_dict(c.db, o)
    if not d["cambia"]:
        raise Rifiutato(rifiuto("non_valido", "Le regolazioni di adesso sono già le migliori: non c'è niente da applicare."))
    o.stato = "proposta"
    righe = [{"nome": v["nome"], "valore": f"{_virgola(v['da'])} → {_virgola(v['a'])} {v['unita']}".strip()} for v in d["regolazioni"] if v["da"] != v["a"]]
    righe += _righe(Risparmio_previsto=f"{_virgola(d['risparmio_g_kwh'])} g/kWh, circa {_virgola(round(d['risparmio']['usd_giorno'], -1), 0)} $ al giorno")
    return _proposta(c, a, "applica_regolazione", f"Nuova regolazione della {nave.nome}", "motore", nave.id, {"ottimizzazione_id": o.id, "partenza": o.partenza}, nave_id=nave.id, dettagli=righe) | {"nave": nave.nome, "simulata": nave.dimostrativa}


# -------------------------------------------------------------------------------------------------------------- interventi


def _diagnosi_da(c: ContestoAgente, nave: models.Nave, a: dict) -> models.Diagnosi | None:
    if a.get("diagnosi_id"):
        d = c.db.get(models.Diagnosi, a["diagnosi_id"])
        if d is None or d.nave_id != nave.id:
            raise Rifiutato(rifiuto("non_trovato", "Questo problema non c'è più."))
        return d
    return None


@strumento("crea_intervento", "Programma un lavoro su una nave. Se nasce da un problema trovato passa diagnosi_id: titolo, luogo e priorità si compilano da soli.", _p(
    nave=NAVE, diagnosi_id={"type": "string"}, titolo={"type": "string"}, descrizione={"type": "string"}, priorita={"type": "string", "enum": list(PRIORITA)}, dove={"type": "string", "enum": list(LUOGHI)}, scadenza={"type": "string", "description": "AAAA-MM-GG"},
), scrittura=True)
def _crea_intervento(c, a):
    nave = nave_di(c, a)
    d = _diagnosi_da(c, nave, a)
    if d is not None and (gia := c.db.query(models.Intervento).filter(models.Intervento.diagnosi_id == d.id, models.Intervento.stato != "fatto").first()):
        stato_svc.aggiungi_entita(c.stato, "intervento", gia.id, gia.titolo)
        raise Rifiutato(rifiuto("duplicato", f"C'è già un intervento aperto per questo problema: «{gia.titolo}».", intervento_id=gia.id))
    prima = d.stato if d else None
    i = svc.crea_intervento(c.db, nave, diagnosi=d, titolo=a.get("titolo", ""), descrizione=a.get("descrizione", ""), priorita=a.get("priorita"), dove=a.get("dove"), scadenza=_data(a.get("scadenza")))
    v = viste.intervento_dict(c.db, i)
    stato_svc.aggiungi_entita(c.stato, "intervento", i.id, i.titolo)
    _fatta(c, a, "crea_intervento", i.titolo, "intervento", i.id, parametri={"diagnosi_id": d.id if d else None, "stato_diagnosi": prima}, nave_id=nave.id,
           dettagli=_righe(Nave=nave.nome, Dove=i.dove, Priorità=i.priorita, Entro=tempo.data_estesa(i.scadenza) if i.scadenza else None), conferma=f"Ho creato l'intervento per la {nave.nome}: {i.titolo[0].lower() + i.titolo[1:]}.")
    return {"creato": True, "intervento": v}


def _data(t: str | None) -> date | None:
    if not t:
        return None
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        raise errore_http(422, "scadenza", "Non capisco la data: scrivila come 15 marzo oppure 15/03/2027.") from None


def _intervento_da(c: ContestoAgente, a: dict) -> models.Intervento:
    if a.get("intervento_id"):
        return svc.intervento_o_404(c.db, a["intervento_id"])
    aperti = viste.interventi(c.db, (c.stato.get("nave") or {}).get("id"), aperti=True)
    if len(aperti) == 1:
        return svc.intervento_o_404(c.db, aperti[0]["id"])
    raise Rifiutato(mancano("intervento", domanda="Quale intervento?" if aperti else "Non ci sono interventi aperti.", interventi=[{"id": i["id"], "titolo": i["titolo"], "nave": i["nave"]} for i in aperti[:8]]))


@strumento("aggiorna_intervento", "Cambia un intervento: stato (da_fare, in_corso, fatto), scadenza, priorità, luogo, titolo.", _p(
    intervento_id={"type": "string"}, stato={"type": "string", "enum": ["da_fare", "in_corso", "fatto"]}, scadenza={"type": "string"}, priorita={"type": "string", "enum": list(PRIORITA)}, dove={"type": "string", "enum": list(LUOGHI)}, titolo={"type": "string"},
), scrittura=True)
def _aggiorna_intervento(c, a):
    i = _intervento_da(c, a)
    cambi = {k: a[k] for k in ("stato", "scadenza", "priorita", "dove", "titolo") if k in a}
    if not cambi:
        raise Rifiutato(mancano("cambio", domanda="Che cosa cambio dell'intervento: scadenza, priorità, luogo o stato?"))
    if "scadenza" in cambi:
        cambi["scadenza"] = _data(cambi["scadenza"])
    if all(getattr(i, k) == v for k, v in cambi.items()):
        raise Rifiutato(rifiuto("duplicato", "È già così: non c'era niente da cambiare."))
    nave = c.db.get(models.Nave, i.nave_id)
    stato_svc.imposta_nave(c.stato, nave.id, nave.nome)
    stato_svc.aggiungi_entita(c.stato, "intervento", i.id, i.titolo)
    prima = {k: (v.isoformat() if isinstance(v := getattr(i, k), date) else v) for k in svc.CAMPI_INTERVENTO}
    foto = svc.fotografia(c.db, nave) if cambi.get("stato") == "fatto" else None
    esito = svc.aggiorna_intervento(c.db, i, cambi)
    frasi = {"stato": {"fatto": f"Ho segnato come fatto: {i.titolo}.", "in_corso": f"Ho segnato in corso: {i.titolo}.", "da_fare": f"Ho rimesso fra le cose da fare: {i.titolo}."}.get(i.stato), "scadenza": f"Ho spostato la scadenza di «{i.titolo}» al {tempo.data_estesa(i.scadenza)}." if i.scadenza else "Ho tolto la scadenza.",
             "priorita": f"Ora «{i.titolo}» ha priorità {i.priorita}.", "dove": f"«{i.titolo}» si farà {i.dove}.", "titolo": f"L'intervento ora si chiama «{i.titolo}»."}
    testo = " ".join(filter(None, [*(frasi[k] for k in cambi), esito]))
    _fatta(c, a, "aggiorna_intervento", i.titolo, "intervento", i.id, parametri={"prima": prima, "foto": foto}, nave_id=nave.id, dettagli=_righe(Nave=nave.nome, Stato=i.stato.replace("_", " "), Entro=tempo.data_estesa(i.scadenza) if i.scadenza else None, Priorità=i.priorita), conferma=testo)
    r = viste.riassunto(c.db, nave)
    return {"aggiornato": True, "intervento": viste.intervento_dict(c.db, i), "esito": esito, "consumo_su_g": viste.ultima_misura(c.db, nave.id).analisi.get("consumo_su") if viste.ultima_misura(c.db, nave.id) else None, "problemi_rimasti": [p["nome"] for p in r["problemi"]], "nave": nave.nome}


@strumento("elimina_intervento", "Propone di eliminare un intervento. Serve la conferma.", _p(intervento_id={"type": "string"}), scrittura=True)
def _elimina_intervento(c, a):
    i = _intervento_da(c, a)
    nave = c.db.get(models.Nave, i.nave_id)
    return _proposta(c, a, "elimina_intervento", f"Eliminare «{i.titolo}»", "intervento", i.id, {"versione": i.versione}, nave_id=nave.id, dettagli=_righe(Nave=nave.nome, Stato=i.stato.replace("_", " ")))


@strumento("segna_diagnosi", "Cambia lo stato di un problema: aperta, in_lavorazione, risolta, ignorata (falso allarme).", _p(("diagnosi_id", "stato"), diagnosi_id={"type": "string"}, stato={"type": "string", "enum": list(STATI_DIAGNOSI)}, nota={"type": "string"}), scrittura=True)
def _segna(c, a):
    d = c.db.get(models.Diagnosi, a["diagnosi_id"])
    if d is None:
        raise Rifiutato(rifiuto("non_trovato", "Questo problema non c'è più."))
    if d.stato == a["stato"]:
        raise Rifiutato(rifiuto("duplicato", "È già così."))
    nave, prima = c.db.get(models.Nave, d.nave_id), {"stato": d.stato, "nota": d.nota}
    svc.segna_diagnosi(c.db, d, a["stato"], a.get("nota", ""))
    nome = viste.nome_guasto(d)
    cosa = {"ignorata": "Ho messo da parte il problema", "risolta": "Ho segnato come risolto", "in_lavorazione": "Ho segnato in lavorazione", "aperta": "Ho riaperto"}[a["stato"]]
    _fatta(c, a, "segna_diagnosi", nome, "diagnosi", d.id, parametri={"prima": prima}, nave_id=nave.id, dettagli=_righe(Nave=nave.nome, Stato=a["stato"].replace("_", " ")), conferma=f"{cosa}: {nome[0].lower() + nome[1:]}, {nave.nome}.")
    return {"aggiornata": True, "stato": d.stato}


# ------------------------------------------------------------------------------------------------- prezzi, rapporti, messaggi


@strumento("imposta_prezzo", "Cambia un prezzo usato nei conti: carburante ($/t), CO₂ europea (€/t) o cambio.", _p(("voce", "valore"), voce={"type": "string", "enum": list(svc.NOMI_IMPOSTAZIONI)}, valore={"type": "number"}), scrittura=True)
def _prezzo(c, a):
    nome, unita, *_ = svc.NOMI_IMPOSTAZIONI[a["voce"]]
    data = viste.impostazioni(c.db)["data_prezzi"]
    prima = svc.imposta_prezzo(c.db, a["voce"], a["valore"])
    dec = 2 if a["voce"] == "cambio_eur_usd" else 0 if float(a["valore"]).is_integer() else 1
    _fatta(c, a, "imposta_prezzo", nome, "impostazione", a["voce"], parametri={"prima": prima, "data": data}, dettagli=_righe(Prima=f"{_virgola(prima, dec)} {unita}", Adesso=f"{_virgola(a['valore'], dec)} {unita}"), conferma=f"Ho aggiornato i conti. {nome}: {_virgola(a['valore'], dec)} {unita} (prima {_virgola(prima, 2 if dec == 2 else 0 if float(prima).is_integer() else 1)}).")
    return {"aggiornato": True, "prima": prima, "adesso": a["valore"], "spreco_flotta": viste.flotta(c.db)["totali"]["spreco"]}


@strumento("crea_rapporto", "Crea un rapporto da stampare o condividere, di una nave o di tutta la flotta.", _p(nave=NAVE, tutta_la_flotta={"type": "boolean"}), scrittura=True)
def _rapporto(c, a):
    nave = None if a.get("tutta_la_flotta") else nave_di(c, a)
    r = svc.crea_rapporto(c.db, nave)
    c.schede.append({"tipo": "rapporto", "dati": {"id": r.id, "titolo": r.titolo, "tipo": r.tipo, "nave": nave.nome if nave else None}})
    _fatta(c, a, "crea_rapporto", r.titolo, "rapporto", r.id, nave_id=nave.id if nave else None, conferma="Ho creato il rapporto: puoi aprirlo, stamparlo o salvarlo in PDF.")
    return {"creato": True, "rapporto_id": r.id, "titolo": r.titolo}


@strumento("prepara_messaggio", "Prepara un messaggio per il direttore di macchina, su un problema, su una regolazione, o con un testo libero. Navi non lo spedisce: la persona lo copia o lo apre nella posta.", _p(
    nave=NAVE, diagnosi_id={"type": "string"}, ottimizzazione_id={"type": "string"}, testo={"type": "string"},
), scrittura=True)
def _messaggio(c, a):
    nave = nave_di(c, a)
    o = c.db.get(models.Ottimizzazione, a["ottimizzazione_id"]) if a.get("ottimizzazione_id") else None
    m = svc.prepara_messaggio(c.db, nave, diagnosi=_diagnosi_da(c, nave, a), ottimizzazione=o if o and o.nave_id == nave.id else None, testo=a.get("testo", ""))
    c.schede.append({"tipo": "messaggio", "dati": {"id": m.id, "nave": nave.nome, "destinatario": nave.direttore, "oggetto": m.oggetto, "testo": m.testo}})
    _fatta(c, a, "prepara_messaggio", m.oggetto, "messaggio", m.id, nave_id=nave.id, conferma=f"Ho preparato il messaggio per la {nave.nome}. Non l'ho spedito: puoi copiarlo o aprirlo nella tua posta.")
    return {"preparato": True, "oggetto": m.oggetto, "spedito": False}


# --------------------------------------------------------------------------------------------------------- misure, file, navi


@strumento("aggiungi_misura", "Propone di aggiungere una misura dettata a voce o scritta. Serve la conferma. Valori: sfoc, pmax, pcomp, pscav (bar assoluti), t_scarico, t_prima_turbina, t_dopo_turbina, giri_turbo, dp_refrigerante, dp_filtro, contropressione, t_aria, t_acqua, pci.", _p(
    ("carico", "valori"), nave=NAVE, carico={"type": "number", "description": "Frazione della potenza massima, 0-1"}, valori={"type": "object", "additionalProperties": {"type": "number"}},
), scrittura=True, senza_doppioni=True)
def _aggiungi_misura(c, a):
    nave = nave_di(c, a)
    noti = {k: v for k, v in a["valori"].items() if k in viste.GRANDEZZE or k in viste.AMBIENTE}
    if len(noti) < 2:
        raise Rifiutato(mancano("valori", domanda="Mi servono almeno due valori, per esempio consumo e pressione massima."))
    if not 0.1 <= a["carico"] <= 1.15:
        raise Rifiutato(rifiuto("non_valido", "Il carico deve stare fra il 10% e il 115%."))
    righe = _righe(Nave=nave.nome, Carico=f"{a['carico'] * 100:.0f}%") + [{"nome": viste.GRANDEZZE[k].nome if k in viste.GRANDEZZE else viste.AMBIENTE[k][0], "valore": _virgola(v)} for k, v in noti.items()]
    return _proposta(c, a, "aggiungi_misura", f"Nuova misura della {nave.nome}", "misura", nave.id, {"nave_id": nave.id, "carico": a["carico"], "valori": noti}, nave_id=nave.id, dettagli=righe)


@strumento("importa_file", "Propone di importare le misure di un file allegato alla chat. Serve la conferma.", _p(file_id={"type": "string"}, nave=NAVE), scrittura=True, senza_doppioni=True)
def _importa(c, a):
    ids = [x["id"] for x in c.allegati]
    f = c.db.get(models.FileImportato, a.get("file_id") or (ids[-1] if ids else ""))
    if f is None and not a.get("file_id"):
        f = c.db.query(models.FileImportato).filter_by(chat_id=c.chat_id, stato="letto").order_by(models.FileImportato.creato_il.desc()).first()
    if f is None or f.chat_id != c.chat_id:
        raise Rifiutato(mancano("file", domanda="Allega il file con la graffetta: leggo CSV ed Excel."))
    if a.get("nave"):
        nave = nave_di(c, a)
    else:
        nave = importa.nave_del_file(c.db, f)
        if nave is None:
            nave = nave_di(c, a)
    stato_svc.imposta_nave(c.stato, nave.id, nave.nome)
    x = f.contenuto
    righe = _righe(File=f.nome_file, Nave=nave.nome, Misure=len(x["misure"]), Colonne_riconosciute=len(x["colonne"]), Colonne_ignorate=", ".join(x["ignorate"][:6]) or "nessuna", Conversioni=", ".join(x["note"]))
    return _proposta(c, a, "importa_file", f"Importare {f.nome_file} nella {nave.nome}", "file", f.id, {"file_id": f.id, "nave_id": nave.id}, nave_id=nave.id, dettagli=righe) | {"nave": nave.nome, "misure": len(x["misure"]), "colonne": len(x["colonne"]), "ignorate": x["ignorate"], "conversioni": x["note"]}


@strumento("crea_nave", "Propone di aggiungere una nave. Bastano nome e potenza massima del motore; il resto si completa dopo. Serve la conferma.", _p(
    ("nome",), nome={"type": "string"}, potenza_kw={"type": "number"}, giri={"type": "number"}, cilindri={"type": "integer"}, tipo={"type": "string"}, costruttore={"type": "string"}, modello={"type": "string"}, controllo={"type": "string", "enum": ["elettronico", "camme"]}, carburante={"type": "string", "enum": list(costi.CO2)}, sfoc={"type": "number"},
), scrittura=True, senza_doppioni=True)
def _crea_nave(c, a):
    if not a.get("potenza_kw"):
        raise Rifiutato(mancano("potenza_kw", domanda=f"Qual è la potenza massima del motore della {a['nome']}, in kW?"))
    dati = {k: v for k, v in a.items() if k != "_chiave"}
    if any(n.nome.casefold() == a["nome"].strip().casefold() for n in c.db.query(models.Nave).all()):
        raise Rifiutato(rifiuto("duplicato", f"C'è già una nave che si chiama {a['nome']}."))
    righe = _righe(Nome=a["nome"], Potenza=f"{_virgola(a['potenza_kw'], 0)} kW", Giri=a.get("giri"), Cilindri=a.get("cilindri") or 6, Motore=" ".join(filter(None, [a.get("costruttore"), a.get("modello")])), Carburante=a.get("carburante") or "VLSFO", Prova_al_banco="curva tipica, da sostituire con quella vera")
    return _proposta(c, a, "crea_nave", f"Aggiungere la nave {a['nome']}", "nave", a["nome"], {"dati": dati}, dettagli=righe)


@strumento("modifica_nave", "Propone di cambiare i dati di una nave (nome, carburante, giorni di mare all'anno, quota di viaggi europei 0-1, direttore di macchina, note). Serve la conferma.", _p(("cambi",), nave=NAVE, cambi={"type": "object"}), scrittura=True)
def _modifica_nave(c, a):
    nave = nave_di(c, a)
    cambi = {k: v for k, v in a["cambi"].items() if k in svc.CAMPI_NAVE}
    if not cambi:
        raise Rifiutato(mancano("cambi", domanda=f"Che cosa cambio della {nave.nome}?"))
    prima = {k: getattr(nave, k) for k in cambi}
    nomi = {"quota_ue": "Quota di viaggi europei", "giorni_mare_anno": "Giorni di mare all'anno", "direttore": "Direttore di macchina"}
    righe = [{"nome": nomi.get(k, k.replace("_", " ").capitalize()), "valore": f"{prima[k] if prima[k] not in (None, '') else '—'} → {v}"} for k, v in cambi.items()]
    return _proposta(c, a, "modifica_nave", f"Modificare la {nave.nome}", "nave", nave.id, {"cambi": cambi, "prima": prima}, nave_id=nave.id, dettagli=righe)


@strumento("elimina_nave", "Propone di eliminare una nave con tutti i suoi dati. Serve la conferma, e non si può annullare.", _p(("nave",), nave=NAVE), scrittura=True)
def _elimina_nave(c, a):
    nave = nave_di(c, a)
    n = c.db.query(models.Misura).filter_by(nave_id=nave.id).count()
    return _proposta(c, a, "elimina_nave", f"Eliminare la {nave.nome}", "nave", nave.id, {}, nave_id=nave.id, dettagli=_righe(Nave=nave.nome, Si_perdono=f"{n} misure, diagnosi, interventi e rapporti", Attenzione="non si può annullare"))


# ---------------------------------------------------------------------------------------------------------------- memoria


@strumento("ricorda", "Salva una cosa che la persona chiede esplicitamente di ricordare. `nome` vero se sta dicendo come vuole essere chiamata.", _p(("testo",), testo={"type": "string"}, nave=NAVE, nome={"type": "boolean"}), scrittura=True, senza_doppioni=True)
def _ricorda(c, a):
    nave = nave_di(c, a) if a.get("nave") else None
    testo = a["testo"].strip()
    prima = None
    if a.get("nome"):
        u = c.db.get(models.Utente, c.user_id)
        prima, u.nome = u.nome, testo[:80]
        r, nuovo = ricordi.crea(c.db, c.user_id, f"Si chiama {testo}", chiave=ricordi.CHIAVE_NOME)
    else:
        r, nuovo = ricordi.crea(c.db, c.user_id, testo, nave_id=nave.id if nave else None)
    if not nuovo:
        raise Rifiutato(rifiuto("duplicato", "Me lo ricordavo già."))
    _fatta(c, a, "ricorda", r.testo, "ricordo", r.id, parametri={"nome_prima": prima}, conferma=f"Piacere, {testo}! Me lo ricordo." if a.get("nome") else "Va bene, me lo ricordo.")
    return {"salvato": True, "ricordo_id": r.id}


@strumento("dimentica", "Propone di cancellare un ricordo. Serve la conferma.", _p(ricordo_id={"type": "string"}), scrittura=True)
def _dimentica(c, a):
    r = c.db.get(models.Ricordo, a.get("ricordo_id") or "")
    if r is None or r.user_id != c.user_id:
        tutti = ricordi.per_il_contesto(c.db, c.user_id)
        raise Rifiutato(mancano("ricordo", domanda="Quale ricordo cancello?" if tutti else "Non ho ricordi salvati.", ricordi=tutti))
    return _proposta(c, a, "dimentica", f"Dimenticare: {r.testo}", "ricordo", r.id, {})


# --------------------------------------------------------------------------------------------------------- decidere e annullare


@strumento("decidi_proposta", "Conferma o rifiuta una proposta mostrata nell'ultimo messaggio, quando la persona risponde a parole. Solo se la persona ha detto chiaramente sì o no.", _p(("azione_id", "decisione"), azione_id={"type": "string"}, decisione={"type": "string", "enum": ["conferma", "rifiuta"]}), scrittura=True)
def _decidi(c, a):
    attive = {r.id for r in azioni.proposte_attive(c.db, c.chat_id, c.user_id)}
    if a["azione_id"] not in attive:
        raise Rifiutato(rifiuto("non_disponibile", "Questa proposta non è fra quelle appena mostrate: usa il suo pulsante."))
    if a["decisione"] == "conferma" and azioni.e_rifiuto(c.messaggio):
        raise Rifiutato(rifiuto("non_valido", "La persona ha detto di no."))
    f = azioni.conferma if a["decisione"] == "conferma" else azioni.rifiuta
    r = f(c.db, a["azione_id"], c.user_id, azioni.TESTO)
    c.azioni.append(azioni.scheda(r))
    c.conferme.append(r.esito_dettaglio or "")
    return {"stato": r.stato, "tipo": r.tipo, "nave_id": r.nave_id, "esito": r.esito_dettaglio}


@strumento("annulla_azione", "Annulla un'azione appena fatta (entro 24 ore). Senza id annulla l'ultima annullabile.", _p(azione_id={"type": "string"}), scrittura=True)
def _annulla(c, a):
    i = a.get("azione_id")
    if not i:
        ultima = next((x for x in azioni.recenti_della_chat(c.db, c.chat_id, c.user_id, 12) if x["annullabile"]), None)
        if ultima is None:
            raise Rifiutato(rifiuto("non_disponibile", "Non c'è niente da annullare."))
        i = ultima["azione_id"]
    r = azioni.annulla(c.db, i, c.user_id, azioni.TESTO)
    c.azioni.append(azioni.scheda(r))
    c.conferme.append(f"{r.etichetta}: annullato, è tutto come prima.")
    return {"annullata": True, "descrizione": r.etichetta}
