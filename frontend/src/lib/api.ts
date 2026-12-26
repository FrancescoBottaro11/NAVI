"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export class ErroreApi extends Error {
  constructor(public stato: number, public codice: string, messaggio: string) { super(messaggio); }
}

export async function api<T>(percorso: string, opzioni: { metodo?: string; corpo?: unknown; modulo?: FormData } = {}): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api/v1/${percorso}`, {
      method: opzioni.metodo ?? (opzioni.corpo !== undefined || opzioni.modulo ? "POST" : "GET"),
      headers: opzioni.corpo !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: opzioni.modulo ?? (opzioni.corpo !== undefined ? JSON.stringify(opzioni.corpo) : undefined),
    });
  } catch {
    throw new ErroreApi(0, "rete", "Navi non risponde. Controlla che il programma sia ancora acceso.");
  }
  if (r.status === 204) return undefined as T;
  const testo = await r.text();
  let dati: unknown;
  try { dati = JSON.parse(testo); } catch { dati = null; }
  if (!r.ok) {
    const e = (dati as { error?: { code: string; message: string } } | null)?.error;
    throw new ErroreApi(r.status, e?.code ?? "errore", e?.message ?? "Navi non risponde. Controlla che il programma sia ancora acceso.");
  }
  return dati as T;
}

/* Quando la chat cambia qualcosa, le pagine aperte si aggiornano da sole. */
const ascoltatori = new Set<() => void>();
export const avvisa = () => ascoltatori.forEach((f) => f());

export function useDati<T>(percorso: string | null) {
  const [dati, setDati] = useState<T | null>(null);
  const [errore, setErrore] = useState<ErroreApi | null>(null);
  const [carica, setCarica] = useState(false);
  const giro = useRef(0);
  const ricarica = useCallback(async () => {
    if (!percorso) return;
    const mio = ++giro.current;
    setCarica(true);
    try {
      const d = await api<T>(percorso);
      if (mio === giro.current) { setDati(d); setErrore(null); }
    } catch (e) {
      if (mio === giro.current) setErrore(e as ErroreApi);
    } finally {
      if (mio === giro.current) setCarica(false);
    }
  }, [percorso]);
  useEffect(() => {
    ricarica();
    ascoltatori.add(ricarica);
    return () => { ascoltatori.delete(ricarica); };
  }, [ricarica]);
  return { dati, errore, carica, ricarica, setDati };
}
