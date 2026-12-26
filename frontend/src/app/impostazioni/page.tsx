"use client";

import { useState } from "react";
import { Attesa, Blocco, Errore, Finestra, Testata } from "@/components/Base";
import { Icona } from "@/components/Icone";
import { api, avvisa, useDati } from "@/lib/api";
import { giorno, num } from "@/lib/formati";
import type { Stato } from "@/lib/tipi";

type Voce = { chiave: string; nome: string; unita: string; valore: number; minimo: number; massimo: number };
export default function PaginaImpostazioni() {
  const { dati, errore, ricarica } = useDati<{ voci: Voce[]; data_prezzi: string; nome: string }>("impostazioni"), { dati: ricordi } = useDati<{ id: string; testo: string }[]>("ricordi"), { dati: stato } = useDati<Stato>("stato"), [reset, setReset] = useState(false), [msg, setMsg] = useState("");
  if (errore && !dati) return <Errore e={errore} riprova={ricarica} />;
  if (!dati) return <Attesa />;
  return (
    <div className="max-w-[46rem]">
      <Testata titolo="Impostazioni" />
      <Blocco titolo="Come ti chiami"><Valore etichetta="Nome" iniziale={dati.nome} salva={(v) => api("utente", { metodo: "PUT", corpo: { nome: v } })} /></Blocco>
      <Blocco titolo="Prezzi" nota={`Servono a trasformare i grammi in soldi. Prezzi del ${giorno(dati.data_prezzi, true)}: aggiornali quando cambiano, qui o in chat.`}><div className="foglio px-4">{dati.voci.map((v) => <div key={v.chiave} className="flex flex-wrap items-center justify-between gap-3 border-b border-riga py-2.5 last:border-0"><span>{v.nome} <span className="text-tenue">{v.unita}</span></span><Valore etichetta={v.nome} numero iniziale={num(v.valore, v.valore < 10 ? 4 : v.valore % 1 ? 2 : 0).replace(".", "")} salva={(t) => api("impostazioni", { metodo: "PATCH", corpo: { chiave: v.chiave, valore: Number(t.replace(/\./g, "").replace(",", ".")) } })} /></div>)}</div></Blocco>
      <Blocco titolo="Chi risponde in chat"><div className="foglio p-4">{stato?.modo === "locale" ? <><p className="font-semibold">Il cervello locale</p><p className="mt-1 text-tenue">Funziona senza chiavi e senza internet, e i dati restano su questo computer. Capisce le richieste sui motori, ma non regge una conversazione libera. Per usare un modello vero metti la chiave nel file <code className="text-ink">backend/.env</code>, come spiega il README.</p></> : <><p className="font-semibold">{stato?.modello || "Nessun modello"}</p><p className="mt-1 text-tenue">{stato?.pronto ? "I messaggi della chat e i dati che servono a rispondere vengono mandati a questo fornitore." : "Manca la chiave: controlla il file backend/.env."}</p></>}</div></Blocco>
      <Blocco titolo="Che cosa ricorda di te" nota="In chat puoi dire «ricordati che…».">{ricordi?.length ? <ul className="foglio px-4">{ricordi.map((r) => <li key={r.id} className="flex items-center justify-between gap-3 border-b border-riga py-2 last:border-0"><span>{r.testo}</span><button className="tasto tasto-nudo !px-2" aria-label={`Dimentica: ${r.testo}`} onClick={async () => { await api(`ricordi/${r.id}`, { metodo: "DELETE" }); avvisa(); }}><Icona nome="cestino" misura={18} /></button></li>)}</ul> : <p className="text-tenue">Ancora niente.</p>}</Blocco>
      <Blocco titolo="Navi dimostrative" nota="Rimette le otto navi inventate come il primo giorno. Le tue navi non si toccano."><button className="tasto tasto-vuoto" onClick={() => setReset(true)}>Ricomincia la prova</button>{msg && <p role="status" className="mt-2">{msg}</p>}</Blocco>
      {reset && <Finestra titolo="Ricominciare la prova?" chiudi={() => setReset(false)}><p>Le modifiche fatte alle navi dimostrative si perdono: interventi, regolazioni, misure e risparmi.</p><div className="mt-5 flex gap-2"><button className="tasto tasto-pieno" onClick={async () => { setReset(false); setMsg("Un attimo…"); try { await api("demo/ripristina", { metodo: "POST" }); setMsg("Fatto: le navi dimostrative sono come nuove."); avvisa(); } catch (e) { setMsg((e as Error).message); } }}>Ricomincia</button><button className="tasto tasto-vuoto" onClick={() => setReset(false)}>Lascia così</button></div></Finestra>}
    </div>
  );
}
function Valore({ etichetta, iniziale, salva, numero = false }: { etichetta: string; iniziale: string; salva: (v: string) => Promise<unknown>; numero?: boolean }) {
  const [v, setV] = useState<string | null>(null), [ko, setKo] = useState(""), [ok, setOk] = useState(false), cambiato = v !== null && v !== iniziale;
  return <form className="flex flex-wrap items-center gap-2" onSubmit={async (e) => { e.preventDefault(); if (!cambiato) return; setKo(""); try { await salva(v!); avvisa(); setOk(true); setTimeout(() => { setOk(false); setV(null); }, 1200); } catch (x) { setKo((x as Error).message); } }}><input className={`campo ${numero ? "!w-28 text-right tabular-nums" : "!w-64"}`} aria-label={etichetta} inputMode={numero ? "decimal" : undefined} value={v ?? iniziale} onChange={(e) => setV(e.target.value)} />{(cambiato || ok) && <button className="tasto tasto-pieno">{ok ? "Salvato" : "Salva"}</button>}{ko && <span role="alert" className="w-full text-rosso-testo">{ko}</span>}</form>;
}
