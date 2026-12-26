"""File delle misure, rapporti, messaggi di bordo, impostazioni, glossario."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models, tempo
from app.config import impostazioni as config
from app.dati.glossario import VOCI
from app.dati.guasti import SCHEDE
from app.db import get_db
from app.errors import errore_http
from app.motore.llm import get_llm, modalita
from app.servizi import importa, scritture as svc, viste
from app.tecnica import simulatore

router = APIRouter()


@router.get("/stato")
def stato(db: Session = Depends(get_db)):
    """Per l'interfaccia: con che cervello si parla, e se è arrivato qualche file nuovo dalla cartella."""
    try:
        modello, pronto = get_llm().nome, True
    except Exception:  # noqa: BLE001 - manca la chiave: lo si dice, senza bloccare le pagine
        modello, pronto = "", False
    f = db.query(models.FileImportato).order_by(models.FileImportato.creato_il.desc()).first()
    u = db.get(models.Utente, models.UTENTE_LOCALE)
    return {"modo": modalita(), "modello": modello, "pronto": pronto, "nome": u.nome if u else "", "ultimo_file": f.id if f else None, "cartella": str(config().in_arrivo),
            "da_confermare": db.query(models.Azione).filter_by(stato="in_attesa").count()}


# ------------------------------------------------------------------------------------------------------------------- file


def _file(db: Session, f: models.FileImportato) -> dict:
    x = f.contenuto or {}
    n = importa.nave_del_file(db, f) if x.get("misure") else None
    return {"id": f.id, "nome_file": f.nome_file, "origine": f.origine, "stato": f.stato, "esito": f.esito, "creato_il": f.creato_il.isoformat(), "misure": len(x.get("misure", [])), "colonne": x.get("colonne", []), "ignorate": x.get("ignorate", []),
            "note": x.get("note", []), "nave_id": n.id if n else None, "nave": n.nome if n else None}


@router.get("/file")
def elenco(db: Session = Depends(get_db)):
    return [_file(db, f) for f in db.query(models.FileImportato).order_by(models.FileImportato.creato_il.desc()).limit(30).all()]


@router.post("/file")
def carica(file: UploadFile = File(...), chat_id: str | None = Form(default=None), db: Session = Depends(get_db)):
    dati = file.file.read(importa.MAX_BYTE + 1)
    if len(dati) > importa.MAX_BYTE:
        raise errore_http(413, "troppo_grande", "Il file è troppo grande: al massimo 5 MB.")
    f = importa.salva_file(db, file.filename or "file", dati, origine="chat" if chat_id else "pagina", chat_id=chat_id)
    db.commit()
    return _file(db, f)


class Importa(BaseModel):
    nave_id: str
    banco: bool = False


@router.post("/file/{file_id}/importa")
def conferma(file_id: str, d: Importa, db: Session = Depends(get_db)):
    f = db.get(models.FileImportato, file_id)
    if f is None:
        raise errore_http(404, "non_trovato", "Questo file non c'è più.")
    n = svc.nave_o_404(db, d.nave_id)
    if d.banco:
        righe = importa.prova_banco(db, n, f.contenuto)
        f.stato, f.esito = "importato", f"Prova al banco della {n.nome} aggiornata: {righe} carichi"
    else:
        importa.importa(db, f, n)
    db.commit()
    return _file(db, f)


@router.delete("/file/{file_id}", status_code=204)
def scarta(file_id: str, db: Session = Depends(get_db)):
    f = db.get(models.FileImportato, file_id)
    if f is not None and f.stato != "importato":
        f.stato = "scartato"
        db.commit()


def _csv(testo: str, nome: str) -> Response:
    return Response("\ufeff" + testo, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/modello.csv")
def modello():
    return _csv(importa.MODELLO_CSV, "modello-misura-navi.csv")


@router.get("/esempio.csv")
def esempio(nave_id: str = "tramontana", db: Session = Depends(get_db)):
    """Un file come lo manderebbe la nave, per provare l'importazione. Solo per le navi dimostrative."""
    n = svc.nave_o_404(db, nave_id)
    if not n.dimostrativa:
        raise errore_http(409, "nave_vera", "I file di prova si creano solo per le navi dimostrative.")
    ultima = viste.ultima_misura(db, n.id)
    amb = {k: ultima.valori[k] for k in ("t_aria", "t_acqua", "p_ambiente", "pci") if ultima.valori.get(k) is not None}
    ora = tempo.ora_utc()
    v, c = simulatore.misura(n.motore, ultima.carico, n.motore.regolazioni, amb, ora.minute + ora.hour * 60 + 9000)
    return _csv(importa.in_csv(n, [{"quando": max(ora - timedelta(minutes=2), ultima.presa_il), "carico": ultima.carico, "valori": v, "cilindri": c}]), f"misura-{n.id}-di-prova.csv")


# -------------------------------------------------------------------------------------------------------- rapporti e messaggi


class NuovoRapporto(BaseModel):
    nave_id: str | None = None


@router.get("/rapporti")
def rapporti(db: Session = Depends(get_db)):
    return [{"id": r.id, "titolo": r.titolo, "tipo": r.tipo, "nave_id": r.nave_id, "creato_il": r.creato_il.isoformat()} for r in db.query(models.Rapporto).order_by(models.Rapporto.creato_il.desc()).limit(100).all()]


@router.post("/rapporti")
def crea_rapporto(d: NuovoRapporto, db: Session = Depends(get_db)):
    r = svc.crea_rapporto(db, svc.nave_o_404(db, d.nave_id) if d.nave_id else None)
    db.commit()
    return {"id": r.id, "titolo": r.titolo}


@router.get("/rapporti/{rapporto_id}")
def rapporto(rapporto_id: str, db: Session = Depends(get_db)):
    r = db.get(models.Rapporto, rapporto_id)
    if r is None:
        raise errore_http(404, "non_trovato", "Questo rapporto non c'è più.")
    return {"id": r.id, "titolo": r.titolo, "tipo": r.tipo, "nave_id": r.nave_id, "creato_il": r.creato_il.isoformat(), "contenuto": r.contenuto}


@router.delete("/rapporti/{rapporto_id}", status_code=204)
def elimina_rapporto(rapporto_id: str, db: Session = Depends(get_db)):
    r = db.get(models.Rapporto, rapporto_id)
    if r is not None:
        db.delete(r)
        db.commit()


class NuovoMessaggio(BaseModel):
    nave_id: str
    diagnosi_id: str | None = None
    ottimizzazione_id: str | None = None
    testo: str = Field(default="", max_length=4000)


@router.post("/messaggi")
def messaggio(d: NuovoMessaggio, db: Session = Depends(get_db)):
    n = svc.nave_o_404(db, d.nave_id)
    dia = db.get(models.Diagnosi, d.diagnosi_id) if d.diagnosi_id else None
    ott = db.get(models.Ottimizzazione, d.ottimizzazione_id) if d.ottimizzazione_id else None
    if any(x is not None and x.nave_id != n.id for x in (dia, ott)):
        raise errore_http(409, "nave_diversa", "Il problema scelto è di un'altra nave.")
    m = svc.prepara_messaggio(db, n, diagnosi=dia, ottimizzazione=ott, testo=d.testo)
    db.commit()
    return {"id": m.id, "nave": n.nome, "destinatario": n.direttore, "oggetto": m.oggetto, "testo": m.testo}


# ------------------------------------------------------------------------------------------------------------- impostazioni


@router.get("/impostazioni")
def leggi_impostazioni(db: Session = Depends(get_db)):
    imp = viste.impostazioni(db)
    u = db.get(models.Utente, models.UTENTE_LOCALE)
    return {"voci": [{"chiave": k, "nome": n, "unita": un, "valore": imp[k], "minimo": lo, "massimo": hi} for k, (n, un, lo, hi) in svc.NOMI_IMPOSTAZIONI.items()], "data_prezzi": imp["data_prezzi"], "nome": u.nome if u else ""}


class Cambio(BaseModel):
    chiave: str
    valore: float


@router.patch("/impostazioni")
def cambia_impostazioni(d: Cambio, db: Session = Depends(get_db)):
    svc.imposta_prezzo(db, d.chiave, d.valore)
    db.commit()
    return leggi_impostazioni(db)


class Nome(BaseModel):
    nome: str = Field(max_length=80)


@router.put("/utente")
def cambia_nome(d: Nome, db: Session = Depends(get_db)):
    from app.motore import chats

    chats.utente_locale(db).nome = d.nome.strip()
    db.commit()
    return {"nome": d.nome.strip()}


@router.post("/demo/ripristina")
def ripristina(db: Session = Depends(get_db)):
    """Rimette le otto navi dimostrative come il primo giorno. Le navi vere non si toccano."""
    from app.dati import demo

    for n in db.query(models.Nave).filter_by(dimostrativa=True).all():
        svc.elimina_nave(db, n)
    db.flush()
    nomi = {n.nome.casefold() for n in db.query(models.Nave).all()}
    if any(x in nomi for x in demo.NOMI):
        raise errore_http(409, "doppione", "Una tua nave ha lo stesso nome di una dimostrativa: rinominala prima.")
    demo.carica(db)
    db.commit()
    return {"navi": db.query(models.Nave).count()}


@router.get("/glossario")
def glossario():
    return {"voci": [{k: v[k] for k in ("id", "titolo", "testo")} for v in VOCI], "guasti": [{"id": s.codice, "titolo": s.nome, "semplice": s.semplice, "perche": s.perche_consuma, "controllo": s.controllo, "rimedio": s.rimedio} for s in SCHEDE.values()]}
