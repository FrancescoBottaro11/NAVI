export type Spesa = { t_giorno: number; usd_giorno: number; usd_anno: number; t_anno: number; co2_t_anno: number };
export type Semaforo = "ok" | "attenzione" | "allarme" | "dato" | "vuoto";
export type Nave = {
  id: string; nome: string; tipo: string; anno: number | null; portata_dwt: number | null; rotta_nome: string; rotta?: [number, number][]; avanzamento?: number; velocita_nodi: number | null; carburante: string; carburante_nome: string;
  direttore: string; dimostrativa: boolean; motore: string; potenza_kw: number; semaforo: Semaforo; carico: number | null; sfoc: number | null; sfoc_atteso: number | null; spreco_g: number; affidabile: boolean;
  spreco: Spesa; spreco_motore: Spesa; spreco_carena: Spesa; consumo_t_giorno: number; costo_tonnellata: number; ultima_misura: string | null;
  problemi: { id: string; nome: string; gravita: string; g_kwh: number }[]; cii: { voto: string; ottenuto: number; richiesto: number; rapporto: number } | null;
};
export type Totali = { navi: number; spreco: Spesa; consumo_t_giorno: number; problemi: number; risparmio_usd_giorno: number; risparmio_usd_finora: number };
export type Prova = { chiave: string; nome: string; scarto: number; unita: string; peso: number };
export type Diagnosi = {
  id: string; nave_id: string; nave: string; guasto: string; nome: string; cilindro: number | null; famiglia: string; fiducia: number; gravita: string; stato: string; g_kwh: number; spesa: Spesa; semplice: string; perche_consuma: string;
  controllo: string; rimedio: string; dove: string; durata: string; urgenza: string; si_regola: boolean; prove: Prova[]; nota: string; aperta_il: string; chiusa_il: string | null; interventi: unknown[];
};
export type Leva = { chiave: string; nome: string; unita: string; minimo: number; massimo: number; passo: number; spiegazione: string; dove: string; attuale: number };
export type Misura = { id: string; nave_id: string; presa_il: string; origine: string; nome_file: string | null; carico: number; potenza_kw: number; sfoc: number | null; spreco_g: number; affidabile: boolean; avvisi: string[]; ambiente: { nome: string; valore: number; unita: string }[] };
export type Grandezza = { chiave: string; nome: string; unita: string; unita_scarto: string; decimali: number; letto: number; iso: number; atteso: number | null; scarto: number | null; decimali_scarto: number; stato: string; spiegazione: string };
export type Cilindro = { n: number } & Record<string, number | string | null>;
export type VoceRisparmio = { id: string; nave_id: string; nave: string; descrizione: string; origine: string; g_kwh: number; t_giorno: number; usd_giorno: number; dal: string; t_finora: number; usd_finora: number; simulato: boolean };
export type Risparmi = { voci: VoceRisparmio[]; usd_giorno: number; usd_finora: number; t_finora: number };
export type NaveDettaglio = Nave & {
  note: string; quota_ue: number; giorni_mare_anno: number;
  scheda_motore: { costruttore: string; modello: string; cilindri: number; alesaggio_mm: number | null; corsa_mm: number | null; mcr_kw: number; mcr_giri: number; controllo: string; turbo_modello: string; turbo_numero: number; ordine_scoppio: number[]; limiti: Record<string, number> };
  leve: Leva[]; misura: Misura | null; grandezze: Grandezza[]; cilindri: Cilindro[]; giri: number | null; spiegato_g: number; diagnosi: Diagnosi[]; diagnosi_chiuse: Diagnosi[]; risparmi: Risparmi; scorrimento_pct: number | null;
};
export type Andamento = { nave_id: string; nave: string; chiave: string; nome: string; unita: string; decimali: number; riferimento: number | null; relativo: boolean; punti: { quando: string; valore: number; carico?: number; affidabile?: boolean }[] };
export type Curva = { nave_id: string; nave: string; chiave: string; nome: string; unita: string; decimali: number; linea: { carico: number; valore: number }[]; misure: { carico: number; valore: number; quando: string; ultima: boolean }[] };
export type Intervento = { id: string; nave_id: string; nave: string; diagnosi_id: string | null; titolo: string; descrizione: string; priorita: string; dove: string; scadenza: string | null; scaduto: boolean; stato: "da_fare" | "in_corso" | "fatto"; risparmio_usd_giorno: number | null; creato_il: string; completato_il: string | null };
export type Vincolo = { chiave: string; nome: string; unita: string; limite: number; prima: number; dopo: number; ok?: boolean };
export type Carta = { assi: string[]; x: number[]; y?: number[]; sfoc: number[][] | number[]; sicurezza: number[][] | number[]; modo: string; sicurezza_consiglio?: number; avvertenze: string[] };
export type Ottimizzazione = {
  id: string; nave_id: string; nave: string; carico: number; stato: string; partenza: Record<string, number>; consigliata: Record<string, number>; regolazioni: (Leva & { da: number; a: number })[]; cambia: boolean;
  prove: { x: Record<string, number>; sfoc: number; ok: boolean; tipo: string; atteso: number | null }[]; vincoli: Vincolo[]; carta: Carta | null; risparmio_g_kwh: number; incertezza_g_kwh: number; risparmio: Spesa; risparmio_verificato_g_kwh: number | null;
  simulata: boolean; creata_il: string; applicata_il: string | null; verificata_il: string | null; passi?: string[]; ultima?: boolean;
};
export type Simulazione = { nave_id: string; nave: string; carico: number; da: Record<string, number>; a: Record<string, number>; differenza_g_kwh: number; vincoli: Vincolo[]; dentro_i_limiti: boolean; incertezza_g_kwh: number; spesa: Spesa };
export type VoceOggi = { tipo: string; nave_id?: string; nave?: string; testo: string; usd_giorno?: number; gravita?: string; domanda: string };
export type Oggi = { voci: VoceOggi[]; altre: number; totali: Totali };
export type Azione = { azione_id: string; tipo: string; titolo: string; etichetta: string; dettagli: { nome: string; valore: string }[]; stato: string; annullabile: boolean; esito: string | null; nave_id: string | null; rif_tipo: string | null; rif_id: string | null; aree: string[]; creata_il?: string };
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Scheda = { tipo: string; dati: any };
export type Allegato = { id: string; nome_file?: string; nome?: string; misure?: number };
export type Messaggio = { id: string; ruolo: "utente" | "navi"; testo: string; creato_il: string; fonti: { etichetta: string; href: string | null }[]; schede: Scheda[]; azioni: Azione[]; seguiti: string[]; allegati: Allegato[]; da: unknown; esiti: unknown[] };
export type ChatBreve = { id: string; titolo: string; principale: boolean; aggiornata_il: string; anteprima: string | null };
export type FileMisure = { id: string; nome_file: string; origine: string; stato: string; esito: string | null; creato_il: string; misure: number; colonne: unknown[]; ignorate: string[]; note: string[]; nave_id: string | null; nave: string | null };
export type Stato = { modo: string; modello: string; pronto: boolean; nome: string; ultimo_file: string | null; cartella: string; da_confermare: number };
export type Contesto = { pagina: string; nave_id?: string | null };
