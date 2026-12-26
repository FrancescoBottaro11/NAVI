"""La pagina aperta quando si scrive a Navi (come `toof_contesto`). L'interfaccia manda solo identificativi; il server li controlla e
ne ricava la descrizione. È un suggerimento per capire «questa nave», mai una fonte."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models

PAGINE = {
    "chat": "Chat", "flotta": "Flotta", "nave": "Nave", "diagnosi": "Diagnosi", "ottimizza": "Ottimizza", "interventi": "Interventi",
    "dati": "Dati", "rapporti": "Rapporti", "impostazioni": "Impostazioni",
}


class ContestoPagina(BaseModel):
    pagina: str = Field(max_length=32)
    nave_id: str | None = Field(default=None, max_length=64)
    # Che cosa è selezionato nella pagina: un cilindro, una diagnosi, un intervento…
    oggetto_tipo: str | None = Field(default=None, max_length=32)
    oggetto_id: str | None = Field(default=None, max_length=64)


@dataclass
class ContestoValido:
    pagina: str
    etichetta: str
    nave: models.Nave | None = None
    oggetto: dict | None = None

    def per_il_modello(self) -> dict:
        return {
            "pagina": self.pagina, "descrizione": self.etichetta,
            "nave": {"id": self.nave.id, "nome": self.nave.nome} if self.nave else None, "oggetto": self.oggetto,
            "nota": "È quello che la persona ha davanti. «Questa nave», «qui», «questo problema» si riferiscono a questo.",
        }


def valida(db: Session, contesto: ContestoPagina | None) -> ContestoValido | None:
    if contesto is None or contesto.pagina not in PAGINE or contesto.pagina == "chat":
        return None
    nave = db.get(models.Nave, contesto.nave_id) if contesto.nave_id else None
    oggetto = None
    if contesto.oggetto_tipo == "diagnosi" and contesto.oggetto_id:
        d = db.get(models.Diagnosi, contesto.oggetto_id)
        if d is not None:
            nave = nave or db.get(models.Nave, d.nave_id)
            oggetto = {"tipo": "diagnosi", "id": d.id, "guasto": d.guasto, "cilindro": d.cilindro}
    elif contesto.oggetto_tipo == "intervento" and contesto.oggetto_id:
        i = db.get(models.Intervento, contesto.oggetto_id)
        if i is not None:
            nave = nave or db.get(models.Nave, i.nave_id)
            oggetto = {"tipo": "intervento", "id": i.id, "titolo": i.titolo}
    elif contesto.oggetto_tipo == "cilindro" and contesto.oggetto_id and contesto.oggetto_id.isdigit():
        oggetto = {"tipo": "cilindro", "id": contesto.oggetto_id}
    etichetta = PAGINE[contesto.pagina]
    if nave is not None:
        etichetta = nave.nome if contesto.pagina == "nave" else f"{etichetta} · {nave.nome}"
    if oggetto and oggetto["tipo"] == "cilindro":
        etichetta += f" · cilindro {oggetto['id']}"
    return ContestoValido(contesto.pagina, etichetta, nave, oggetto)
