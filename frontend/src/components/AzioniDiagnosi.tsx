"use client";

import Link from "next/link";
import { useState } from "react";
import { api, avvisa } from "@/lib/api";
import type { Diagnosi } from "@/lib/tipi";
import { Finestra } from "./Base";
import { Messaggio } from "./Schede";

/** Le stesse cose che si possono chiedere in chat, con un tasto. */
export function AzioniDiagnosi({ d }: { d: Diagnosi }) {
  const [errore, setErrore] = useState(""), [lavora, setLavora] = useState(false), [msg, setMsg] = useState<{ nave: string; destinatario: string; oggetto: string; testo: string } | null>(null);
  const fai = async (f: () => Promise<unknown>) => { setLavora(true); setErrore(""); try { await f(); avvisa(); } catch (e) { setErrore((e as Error).message); } finally { setLavora(false); } };
  if (d.stato === "risolta" || d.stato === "ignorata") return <button className="tasto tasto-vuoto" disabled={lavora} onClick={() => fai(() => api(`diagnosi/${d.id}`, { metodo: "PATCH", corpo: { stato: "aperta" } }))}>Riapri</button>;
  return (
    <>
      {d.interventi.length ? <Link className="tasto tasto-vuoto" href="/interventi">Vedi l&apos;intervento</Link> : <button className="tasto tasto-pieno" disabled={lavora} onClick={() => fai(() => api("interventi", { corpo: { nave_id: d.nave_id, diagnosi_id: d.id } }))}>Crea intervento</button>}
      {d.si_regola && <Link className="tasto tasto-navi" href={`/ottimizza?nave=${d.nave_id}`}>Trova la regolazione</Link>}
      <button className="tasto tasto-vuoto" disabled={lavora} onClick={() => fai(async () => setMsg(await api("messaggi", { corpo: { nave_id: d.nave_id, diagnosi_id: d.id } })))}>Scrivi a bordo</button>
      <button className="tasto tasto-nudo" disabled={lavora} onClick={() => fai(() => api(`diagnosi/${d.id}`, { metodo: "PATCH", corpo: { stato: "ignorata" } }))}>Falso allarme</button>
      {errore && <p role="alert" className="w-full font-medium text-rosso-testo">{errore}</p>}
      {msg && <Finestra titolo="Messaggio per la nave" chiudi={() => setMsg(null)}><Messaggio m={msg} /></Finestra>}
    </>
  );
}
