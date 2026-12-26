"""Tabelle. La prima parte è il dominio (navi, motori, misure…), la seconda è il motore di Toof (chat, azioni, ricordi, traccia)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, DataOraUTC

UTENTE_LOCALE = "utente_locale"

# ---------------------------------------------------------------------------------------------------------------- dominio


class Nave(Base):
    __tablename__ = "navi"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nome: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    tipo: Mapped[str] = mapped_column(String(32), nullable=False)  # portacontainer | rinfusiera | petroliera | chimichiera | gasiera…
    anno: Mapped[int | None] = mapped_column(Integer, nullable=True)
    portata_dwt: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Rotta e posizione per la carta: [[lon, lat], …]; `avanzamento` 0-1 lungo la rotta
    rotta_nome: Mapped[str | None] = mapped_column(String(120), nullable=True)
    rotta: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    avanzamento: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    velocita_nodi: Mapped[float | None] = mapped_column(Float, nullable=True)
    stato: Mapped[str] = mapped_column(String(24), nullable=False, default="in navigazione")
    carburante: Mapped[str] = mapped_column(String(16), nullable=False, default="VLSFO")
    giorni_mare_anno: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    # Parte delle emissioni che paga la CO2 europea (0-1)
    quota_ue: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    direttore: Mapped[str | None] = mapped_column(String(80), nullable=True)
    dimostrativa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    creata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)

    motore: Mapped[Motore | None] = relationship(back_populates="nave", uselist=False, cascade="all, delete-orphan")


class Motore(Base):
    """Il motore principale della nave, con la prova al banco (il motore da nuovo) e i suoi limiti."""

    __tablename__ = "motori"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False, unique=True)
    costruttore: Mapped[str] = mapped_column(String(48), nullable=False)
    modello: Mapped[str] = mapped_column(String(64), nullable=False)
    cilindri: Mapped[int] = mapped_column(Integer, nullable=False)
    alesaggio_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    corsa_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    mcr_kw: Mapped[float] = mapped_column(Float, nullable=False)
    mcr_giri: Mapped[float] = mapped_column(Float, nullable=False)
    controllo: Mapped[str] = mapped_column(String(16), nullable=False, default="elettronico")  # elettronico | camme
    turbo_modello: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    turbo_numero: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ordine_scoppio: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # [{carico, potenza_kw, giri, sfoc, pmax, pcomp, pscav, t_scarico_valvola, …}] alle condizioni ISO
    prova_banco: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    limiti: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Regolazioni in uso adesso, come scarto da quelle della prova al banco
    regolazioni: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Solo per i motori dimostrativi: com'è fatto davvero il motore simulato (guasti, gemello). Mai mostrato né dato al modello.
    simulazione: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    nave: Mapped[Nave] = relationship(back_populates="motore")


class Misura(Base):
    """Un controllo di prestazione: i valori letti a bordo in un momento, a carico stabile."""

    __tablename__ = "misure"
    __table_args__ = (Index("ix_misure_nave_presa", "nave_id", "presa_il"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False)
    presa_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    origine: Mapped[str] = mapped_column(String(16), nullable=False, default="file")  # file | mano | demo | prova
    nome_file: Mapped[str | None] = mapped_column(String(200), nullable=True)
    carico: Mapped[float] = mapped_column(Float, nullable=False)  # frazione della potenza massima
    valori: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cilindri: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # Risultati dell'analisi: valori corretti ISO, attesi, scostamenti, qualità, costo
    analisi: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    regolazioni: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # quelle in uso al momento della misura
    impronta: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # contro le importazioni doppie
    creata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)


class RapportoGiornaliero(Base):
    """Il «noon report»: ogni giorno a mezzogiorno la nave dice quanta strada ha fatto e quanto ha consumato."""

    __tablename__ = "rapporti_giornalieri"
    __table_args__ = (Index("ux_giornalieri_nave_giorno", "nave_id", "giorno", unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False)
    giorno: Mapped[date] = mapped_column(Date, nullable=False)
    ore_mare: Mapped[float] = mapped_column(Float, nullable=False, default=24.0)
    miglia: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    velocita: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    carico: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    consumo_t: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    spreco_t: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # tonnellate in più rispetto al motore da nuovo
    vento_beaufort: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scorrimento_pct: Mapped[float | None] = mapped_column(Float, nullable=True)  # perdita di velocità della carena, in %


class Diagnosi(Base):
    """Una causa trovata: che cosa, quanto è sicura, quanto costa, che cosa fare."""

    __tablename__ = "diagnosi"
    __table_args__ = (Index("ix_diagnosi_nave_stato", "nave_id", "stato"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False)
    misura_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    guasto: Mapped[str] = mapped_column(String(48), nullable=False)  # codice della scheda in dati/guasti.py
    cilindro: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fiducia: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)  # 0-1
    gravita: Mapped[str] = mapped_column(String(16), nullable=False, default="media")  # alta | media | bassa
    costo_g_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    intensita: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    prove: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # che cosa l'ha fatta pensare
    stato: Mapped[str] = mapped_column(String(16), nullable=False, default="aperta")  # aperta | in_lavorazione | risolta | ignorata
    nota: Mapped[str] = mapped_column(Text, nullable=False, default="")
    aperta_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    aggiornata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    chiusa_il: Mapped[datetime | None] = mapped_column(DataOraUTC, nullable=True)


class Intervento(Base):
    __tablename__ = "interventi"
    __table_args__ = (Index("ix_interventi_nave_stato", "nave_id", "stato"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False)
    diagnosi_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    titolo: Mapped[str] = mapped_column(String(200), nullable=False)
    descrizione: Mapped[str] = mapped_column(Text, nullable=False, default="")
    priorita: Mapped[str] = mapped_column(String(8), nullable=False, default="media")  # alta | media | bassa
    dove: Mapped[str] = mapped_column(String(24), nullable=False, default="in mare")  # in mare | in porto | in bacino
    scadenza: Mapped[date | None] = mapped_column(Date, nullable=True)
    stato: Mapped[str] = mapped_column(String(16), nullable=False, default="da_fare")  # da_fare | in_corso | fatto
    risparmio_usd_giorno: Mapped[float | None] = mapped_column(Float, nullable=True)
    versione: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    creato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    completato_il: Mapped[datetime | None] = mapped_column(DataOraUTC, nullable=True)


class Ottimizzazione(Base):
    """Una ricerca delle regolazioni migliori, con tutte le sue prove, i vincoli e il consiglio finale."""

    __tablename__ = "ottimizzazioni"
    __table_args__ = (Index("ix_ottimizzazioni_nave", "nave_id", "creata_il"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False)
    misura_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    carico: Mapped[float] = mapped_column(Float, nullable=False)
    partenza: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    consigliata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    prove: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    vincoli: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    carta: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # la griglia per disegnare la «carta del motore»
    risparmio_g_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    incertezza_g_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    # calcolata | proposta | applicata | verificata | scartata
    stato: Mapped[str] = mapped_column(String(16), nullable=False, default="calcolata")
    misura_verifica_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    risparmio_verificato_g_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    creata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    applicata_il: Mapped[datetime | None] = mapped_column(DataOraUTC, nullable=True)
    verificata_il: Mapped[datetime | None] = mapped_column(DataOraUTC, nullable=True)


class Risparmio(Base):
    """Il conto dei risparmi verificati: entra qui solo quello che una misura successiva ha confermato."""

    __tablename__ = "risparmi"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False, index=True)
    origine: Mapped[str] = mapped_column(String(16), nullable=False)  # regolazione | intervento
    origine_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    descrizione: Mapped[str] = mapped_column(String(200), nullable=False)
    g_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    t_giorno: Mapped[float] = mapped_column(Float, nullable=False)
    dal: Mapped[date] = mapped_column(Date, nullable=False)


class Rapporto(Base):
    __tablename__ = "rapporti"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=True, index=True)
    titolo: Mapped[str] = mapped_column(String(200), nullable=False)
    tipo: Mapped[str] = mapped_column(String(24), nullable=False)  # nave | flotta
    contenuto: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    creato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)


class MessaggioBordo(Base):
    """Un messaggio pronto per la nave. Navi non spedisce nulla: si copia o si apre nella propria posta."""

    __tablename__ = "messaggi_bordo"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nave_id: Mapped[str] = mapped_column(String(64), ForeignKey("navi.id", ondelete="CASCADE"), nullable=False, index=True)
    oggetto: Mapped[str] = mapped_column(String(200), nullable=False)
    testo: Mapped[str] = mapped_column(Text, nullable=False)
    stato: Mapped[str] = mapped_column(String(16), nullable=False, default="bozza")  # bozza | consegnato
    creato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)


class Impostazione(Base):
    """Prezzi, costo della CO2 e altre impostazioni di Navi (chiave, valore)."""

    __tablename__ = "impostazioni"

    chiave: Mapped[str] = mapped_column(String(64), primary_key=True)
    valore: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # {"v": …}
    aggiornata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)


class FileImportato(Base):
    """Ogni file letto, con com'è andata: così la stessa misura non entra due volte e si vede che cosa è arrivato."""

    __tablename__ = "file_importati"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nome_file: Mapped[str] = mapped_column(String(200), nullable=False)
    origine: Mapped[str] = mapped_column(String(16), nullable=False, default="pagina")  # pagina | chat | cartella
    impronta: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contenuto: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # righe lette e colonne riconosciute
    # letto | importato | errore | scartato
    stato: Mapped[str] = mapped_column(String(16), nullable=False, default="letto")
    esito: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    misure: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # id delle misure create
    chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    creato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)


# ------------------------------------------------------------------------------------------------ motore di Toof: conversazione


class Utente(Base):
    __tablename__ = "utenti"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nome: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    creato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)


class Chat(Base):
    __tablename__ = "chat"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    titolo: Mapped[str] = mapped_column(String(256), nullable=False)
    principale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    user_id: Mapped[str] = mapped_column(String(64), ForeignKey("utenti.id"), nullable=False, index=True)
    aggiornata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    # Stato della conversazione, scritto SOLO dal server (nave in discussione, entità recenti, offerta aperta)
    stato: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    stato_versione: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # «Pulisci chat» la aumenta: un turno che finisce con un valore diverso da quello letto all'inizio non salva nulla
    epoca_pulizia: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    messaggi: Mapped[list[Messaggio]] = relationship(
        back_populates="chat", cascade="all, delete-orphan", order_by="(Messaggio.creato_il, Messaggio.posizione)"
    )


class Messaggio(Base):
    __tablename__ = "messaggi"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), ForeignKey("chat.id", ondelete="CASCADE"), nullable=False, index=True)
    posizione: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ruolo: Mapped[str] = mapped_column(String(16), nullable=False)  # utente | navi
    testo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    creato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    fonti: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # da dove vengono i dati della risposta
    schede: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # grafici e tabelle, preparati dal server
    azioni: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    seguiti: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # frasi pronte per continuare
    allegati: Mapped[list | None] = mapped_column(JSON, nullable=True)
    da: Mapped[str | None] = mapped_column(String(160), nullable=True)  # la pagina da cui è partito il messaggio

    chat: Mapped[Chat] = relationship(back_populates="messaggi")


class Turno(Base):
    """Una riga per ogni turno: solo metadati (mai testi), per capire perché un turno è andato male."""

    __tablename__ = "turni"
    __table_args__ = (Index("ux_turni_chat_chiave", "chat_id", "chiave_idempotenza", unique=True),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    messaggio_utente_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    messaggio_navi_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    iniziato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False, index=True)
    durata_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    modello: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    chiamate_modello: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_input: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    token_output: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    strumenti: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # [{nome, durata_ms, esito, errore}]
    azioni: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    esito: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")  # ok | fornitore | strumento_fallito | errore
    errore: Mapped[str | None] = mapped_column(String(200), nullable=True)
    chiave_idempotenza: Mapped[str | None] = mapped_column(String(128), nullable=True)


class Azione(Base):
    """Registro delle azioni: una riga per ogni azione eseguita (con «Annulla») o in attesa di conferma, e per ogni tentativo fallito."""

    __tablename__ = "azioni"
    __table_args__ = (Index("ix_azioni_chat_stato", "chat_id", "stato"), Index("ix_azioni_chat_chiave", "chat_id", "chiave_operazione"))

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    turno_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    messaggio_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tipo: Mapped[str] = mapped_column(String(48), nullable=False)
    parametri: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # solo ciò che serve a eseguirla o annullarla
    stato: Mapped[str] = mapped_column(String(16), nullable=False)  # valori in costanti.STATI
    rif_tipo: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rif_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    nave_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    etichetta: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    dettagli: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # righe mostrate sulla scheda: [{nome, valore}]
    creata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
    scade_il: Mapped[datetime | None] = mapped_column(DataOraUTC, nullable=True)  # fine di «Annulla» o della conferma
    decisa_il: Mapped[datetime | None] = mapped_column(DataOraUTC, nullable=True)
    origine_decisione: Mapped[str | None] = mapped_column(String(16), nullable=True)  # pulsante | testo | sistema
    esito_codice: Mapped[str | None] = mapped_column(String(24), nullable=True)  # valori in costanti.ESITI
    esito_dettaglio: Mapped[str | None] = mapped_column(String(500), nullable=True)
    chiave_operazione: Mapped[str | None] = mapped_column(String(64), nullable=True)
    superata_da: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Ricordo(Base):
    """Memoria duratura: nasce solo da una richiesta esplicita («ricordati che…»)."""

    __tablename__ = "ricordi"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    nave_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    chiave: Mapped[str | None] = mapped_column(String(64), nullable=True)
    testo: Mapped[str] = mapped_column(Text, nullable=False)
    creato_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)


class Preferenza(Base):
    __tablename__ = "preferenze"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    chiave: Mapped[str] = mapped_column(String(48), primary_key=True)
    valore: Mapped[str] = mapped_column(String(200), nullable=False)
    aggiornata_il: Mapped[datetime] = mapped_column(DataOraUTC, nullable=False)
