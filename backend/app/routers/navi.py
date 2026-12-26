"""Flotta, navi, diagnosi, regolazioni e interventi. Le pagine usano gli stessi servizi della chat."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models
from app.db import get_db
from app.errors import errore_http
from app.servizi import importa, regolazioni, scritture as svc, viste

router = APIRouter()


@router.get("/flotta")
def flotta(db: Session = Depends(get_db)):
    return {**viste.flotta(db), "risparmi": viste.risparmi(db)}


class NuovaNave(BaseModel):
    nome: str = Field(max_length=80)
    potenza_kw: float
    giri: float | None = None
    cilindri: int | None = None
    tipo: str | None = Field(default=None, max_length=40)
    anno: int | None = None
    portata_dwt: int | None = None
    costruttore: str | None = Field(default=None, max_length=60)
    modello: str | None = Field(default=None, max_length=60)
    controllo: Literal["elettronico", "camme"] = "elettronico"
    carburante: str = "VLSFO"
    sfoc: float | None = Field(default=None, ge=120, le=260)
    pmax: float | None = Field(default=None, ge=60, le=260)
    giri_turbo: float | None = Field(default=None, ge=3000, le=60000)
    giorni_mare_anno: int | None = None
    quota_ue: float | None = None
    direttore: str | None = Field(default=None, max_length=80)


@router.post("/navi")
def crea_nave(d: NuovaNave, db: Session = Depends(get_db)):
    n = svc.crea_nave(db, d.model_dump(exclude_none=True))
    db.commit()
    return viste.dettaglio(db, n)


@router.get("/navi/{nave_id}")
def nave(nave_id: str, db: Session = Depends(get_db)):
    return viste.dettaglio(db, svc.nave_o_404(db, nave_id))


@router.patch("/navi/{nave_id}")
def modifica(nave_id: str, d: dict, db: Session = Depends(get_db)):
    n = svc.nave_o_404(db, nave_id)
    svc.modifica_nave(db, n, d)
    db.commit()
    return viste.dettaglio(db, n)


@router.delete("/navi/{nave_id}", status_code=204)
def elimina(nave_id: str, db: Session = Depends(get_db)):
    svc.elimina_nave(db, svc.nave_o_404(db, nave_id))
    db.commit()


@router.get("/navi/{nave_id}/andamento")
def andamento(nave_id: str, grandezza: str = "sfoc", mesi: int = Query(12, ge=1, le=36), db: Session = Depends(get_db)):
    if grandezza not in viste.ANDAMENTI:
        raise errore_http(422, "grandezza", "Questa grandezza non esiste.")
    return viste.andamento(db, svc.nave_o_404(db, nave_id), grandezza, mesi)


@router.get("/navi/{nave_id}/curva")
def curva(nave_id: str, grandezza: str = "sfoc", db: Session = Depends(get_db)):
    if grandezza not in viste.GRANDEZZE:
        raise errore_http(422, "grandezza", "Questa grandezza non esiste.")
    return viste.curva(db, svc.nave_o_404(db, nave_id), grandezza)


@router.get("/navi/{nave_id}/misure")
def misure(nave_id: str, db: Session = Depends(get_db)):
    n = svc.nave_o_404(db, nave_id)
    return [viste.misura_dict(m) for m in db.query(models.Misura).filter_by(nave_id=n.id).order_by(models.Misura.presa_il.desc()).limit(100).all()]


@router.get("/navi/{nave_id}/misure.csv")
def misure_csv(nave_id: str, db: Session = Depends(get_db)):
    n = svc.nave_o_404(db, nave_id)
    righe = db.query(models.Misura).filter_by(nave_id=n.id).order_by(models.Misura.presa_il).all()
    testo = importa.in_csv(n, [{"quando": m.presa_il, "carico": m.carico, "valori": m.valori, "cilindri": m.cilindri} for m in righe])
    nome = "".join(c if c.isascii() and c.isalnum() else "-" for c in n.nome.lower())
    return Response("\ufeff" + testo, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="misure-{nome}.csv"'})


# ---------------------------------------------------------------------------------------------------------------- diagnosi


@router.get("/diagnosi")
def diagnosi(chiuse: bool = False, db: Session = Depends(get_db)):
    stati = ("risolta", "ignorata") if chiuse else viste.APERTE
    righe = [viste.diagnosi_dict(db, d) for d in db.query(models.Diagnosi).filter(models.Diagnosi.stato.in_(stati)).all()]
    return sorted(righe, key=lambda d: d["chiusa_il"] or "", reverse=True)[:30] if chiuse else sorted(righe, key=lambda d: (d["famiglia"] != "misura", -d["spesa"]["usd_giorno"]))


class StatoDiagnosi(BaseModel):
    stato: str
    nota: str = Field(default="", max_length=500)


@router.patch("/diagnosi/{diagnosi_id}")
def segna(diagnosi_id: str, d: StatoDiagnosi, db: Session = Depends(get_db)):
    x = db.get(models.Diagnosi, diagnosi_id)
    if x is None:
        raise errore_http(404, "non_trovata", "Questo problema non c'è più.")
    svc.segna_diagnosi(db, x, d.stato, d.nota)
    db.commit()
    return viste.diagnosi_dict(db, x)


# ------------------------------------------------------------------------------------------------------------- regolazioni


class Carico(BaseModel):
    carico: float | None = Field(default=None, ge=0.35, le=0.95)


class Simula(Carico):
    regolazioni: dict[str, float]


def _ottimizzazione(db: Session, o: models.Ottimizzazione) -> dict:
    d = viste.ottimizzazione_dict(db, o)
    ultima = db.query(models.Ottimizzazione.id).filter_by(nave_id=o.nave_id).order_by(models.Ottimizzazione.creata_il.desc()).first()
    return {**d, "passi": regolazioni.scheda_direttore(d) if d["cambia"] else [], "ultima": ultima[0] == o.id}


@router.get("/ottimizzazioni")
def ottimizzazioni(nave_id: str | None = None, db: Session = Depends(get_db)):
    q = db.query(models.Ottimizzazione)
    righe = (q.filter_by(nave_id=nave_id) if nave_id else q).order_by(models.Ottimizzazione.creata_il.desc()).limit(20).all()
    return [_ottimizzazione(db, o) for o in righe]


@router.post("/navi/{nave_id}/ottimizza")
def ottimizza(nave_id: str, d: Carico, db: Session = Depends(get_db)):
    o = regolazioni.calcola(db, svc.nave_o_404(db, nave_id), d.carico)
    db.commit()
    return _ottimizzazione(db, o)


@router.post("/navi/{nave_id}/simula")
def simula(nave_id: str, d: Simula, db: Session = Depends(get_db)):
    from app.tecnica import costi

    n = svc.nave_o_404(db, nave_id)
    r = regolazioni.simula(db, n, d.regolazioni, d.carico)
    spesa = costi.spesa(r["differenza_g_kwh"], n.motore.mcr_kw * r["carico"], n.carburante, n.quota_ue, n.giorni_mare_anno, viste.impostazioni(db))
    return {**r, "spesa": {k: round(v, 2 if k == "t_giorno" else 0) for k, v in spesa.items()}}


@router.post("/ottimizzazioni/{ott_id}/applica")
def applica(ott_id: str, db: Session = Depends(get_db)):
    from app.motore.tipi_azione import _pre_applica

    o = db.get(models.Ottimizzazione, ott_id)
    if o is None:
        raise errore_http(404, "non_trovata", "Questa ottimizzazione non c'è più.")
    finta = models.Azione(parametri={"ottimizzazione_id": o.id, "partenza": o.partenza}, nave_id=o.nave_id)
    if (v := _pre_applica(db, finta)) is not None:
        raise errore_http(409, v.codice, v.messaggio)
    regolazioni.applica(db, o)
    db.commit()
    return _ottimizzazione(db, o)


# -------------------------------------------------------------------------------------------------------------- interventi


class NuovoIntervento(BaseModel):
    nave_id: str
    diagnosi_id: str | None = None
    titolo: str = Field(default="", max_length=200)
    descrizione: str = Field(default="", max_length=2000)
    priorita: str | None = None
    dove: str | None = None
    scadenza: date | None = None


class CambiaIntervento(BaseModel):
    titolo: str | None = Field(default=None, min_length=1, max_length=200)
    descrizione: str | None = Field(default=None, max_length=2000)
    stato: str | None = None
    priorita: str | None = None
    dove: str | None = None
    scadenza: date | None = None


@router.get("/interventi")
def interventi(nave_id: str | None = None, db: Session = Depends(get_db)):
    return viste.interventi(db, nave_id)


@router.post("/interventi")
def crea_intervento(d: NuovoIntervento, db: Session = Depends(get_db)):
    n = svc.nave_o_404(db, d.nave_id)
    dia = db.get(models.Diagnosi, d.diagnosi_id) if d.diagnosi_id else None
    if d.diagnosi_id and (dia is None or dia.nave_id != n.id):
        raise errore_http(404, "non_trovata", "Questo problema non c'è più.")
    if dia is not None and db.query(models.Intervento).filter(models.Intervento.diagnosi_id == dia.id, models.Intervento.stato != "fatto").first():
        raise errore_http(409, "doppione", "C'è già un intervento aperto per questo problema.")
    i = svc.crea_intervento(db, n, diagnosi=dia, titolo=d.titolo, descrizione=d.descrizione, priorita=d.priorita, dove=d.dove, scadenza=d.scadenza)
    db.commit()
    return viste.intervento_dict(db, i)


@router.patch("/interventi/{intervento_id}")
def cambia_intervento(intervento_id: str, d: CambiaIntervento, db: Session = Depends(get_db)):
    i = svc.intervento_o_404(db, intervento_id)
    esito = svc.aggiorna_intervento(db, i, d.model_dump(exclude_unset=True))
    db.commit()
    return {**viste.intervento_dict(db, i), "esito": esito}


@router.delete("/interventi/{intervento_id}", status_code=204)
def elimina_intervento(intervento_id: str, db: Session = Depends(get_db)):
    i = svc.intervento_o_404(db, intervento_id)
    d = db.get(models.Diagnosi, i.diagnosi_id or "")
    if d is not None and d.stato == "in_lavorazione":
        d.stato = "aperta"
    db.delete(i)
    db.commit()
