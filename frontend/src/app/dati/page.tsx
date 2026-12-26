"use client";

import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";
import { Attesa, Blocco, Errore, Testata, Vuoto } from "@/components/Base";
import { Icona } from "@/components/Icone";
import { api, avvisa, useDati } from "@/lib/api";
import { giorno, num } from "@/lib/formati";
import type { FileMisure, Misura, Nave, Stato } from "@/lib/tipi";

const STATI: Record<string, string> = { importato: "Letto", da_confermare: "Da confermare", in_attesa: "Da confermare", nuovo: "Da confermare", errore: "Non letto", scartato: "Scartato" };

export default function PaginaDati() {
  const q = useSearchParams(), { dati: file, errore, ricarica } = useDati<FileMisure[]>("file"), { dati: f } = useDati<{ navi: Nave[] }>("flotta"), { dati: stato } = useDati<Stato>("stato");
  const [sopra, setSopra] = useState(false), [ko, setKo] = useState(""), [lavora, setLavora] = useState(false), [nave, setNave] = useState(q.get("nave") ?? ""), scegli = useRef<HTMLInputElement>(null);
  const scelta = nave || f?.navi[0]?.id, { dati: misure } = useDati<Misura[]>(scelta ? `navi/${scelta}/misure` : null);
  if (errore && !file) return <Errore e={errore} riprova={ricarica} />;
  if (!file || !f) return <Attesa />;
  const carica = async (l: FileList | null) => { setKo(""); setLavora(true); for (const x of [...(l ?? [])]) { const m = new FormData(); m.append("file", x); try { await api("file", { modulo: m }); } catch (e) { setKo(`${x.name}: ${(e as Error).message}`); } } setLavora(false); if (scegli.current) scegli.current.value = ""; ricarica(); };
  const demo = f.navi.filter((n) => n.dimostrativa && n.ultima_misura), aperti = file.filter((x) => !["importato", "scartato"].includes(x.stato)), chiusi = file.filter((x) => ["importato", "scartato"].includes(x.stato));
  return (
    <>
      <Testata titolo="Dati" sotto="Le misure del motore, da un file CSV o Excel. Navi riconosce da sola le colonne, in italiano e in inglese, e converte le unità." />
      <div className={`mb-3 rounded-[10px] border-2 border-dashed p-7 text-center transition-colors sm:p-10 ${sopra ? "border-blu bg-acqua" : "border-riga-forte bg-acqua-chiara"}`} onDragOver={(e) => { e.preventDefault(); setSopra(true); }} onDragLeave={() => setSopra(false)} onDrop={(e) => { e.preventDefault(); setSopra(false); carica(e.dataTransfer.files); }}>
        <input ref={scegli} type="file" hidden multiple accept=".csv,.xlsx,.txt,.tsv" onChange={(e) => carica(e.target.files)} /><Icona nome="dati" misura={34} className="mx-auto mb-2" />
        <p className="text-lg font-semibold">{lavora ? "Leggo il file…" : "Trascina qui le misure"}</p><p className="mb-4 text-tenue">oppure sceglile dal computer</p><button className="tasto tasto-pieno" onClick={() => scegli.current?.click()} disabled={lavora}>Scegli un file</button></div>
      {ko && <p role="alert" className="mb-3 rounded-md bg-rosso-velo px-4 py-2.5">{ko}</p>}
      <p className="mb-9 text-[0.9375rem] text-tenue"><a className="collegamento" href="/api/v1/modello.csv">Scarica il modello da compilare</a>{demo.length > 0 && <>, oppure <a className="collegamento" href={`/api/v1/esempio.csv?nave_id=${demo.find((n) => n.id === "tramontana")?.id ?? demo[0].id}`}>un file di prova</a> da trascinare qui</>}.{stato && <> I file messi in <code className="rounded bg-acqua-chiara px-1.5 py-0.5 text-ink [overflow-wrap:anywhere]">{stato.cartella}</code> li leggo da solo.</>}</p>
      {aperti.length > 0 && <Blocco titolo="Da controllare"><ul className="space-y-3">{aperti.map((x) => <FileAperto key={x.id} x={x} navi={f.navi} />)}</ul></Blocco>}
      <Blocco titolo="Misure" azioni={<select className="campo !w-auto" aria-label="Nave" value={scelta} onChange={(e) => setNave(e.target.value)}>{f.navi.map((n) => <option key={n.id} value={n.id}>{n.nome}</option>)}</select>}>
        {misure?.length ? <div className="foglio overflow-x-auto"><table className="tabella"><thead><tr><th>Data</th><th className="num">Carico</th><th className="num">Potenza</th><th className="num">Consumo ISO</th><th>Da dove</th><th>Note</th></tr></thead><tbody>{misure.map((m) => <tr key={m.id}><td className="whitespace-nowrap">{giorno(m.presa_il, true)}</td><td className="num">{num(m.carico * 100)}%</td><td className="num">{num(m.potenza_kw)} kW</td><td className="num font-semibold">{num(m.sfoc, 1)}</td><td>{m.nome_file ?? (m.origine === "demo" ? "dimostrativa" : m.origine)}</td><td className="text-tenue">{m.affidabile ? "" : "dato dubbio"}</td></tr>)}</tbody></table></div> : misure ? <Vuoto titolo="Questa nave non ha ancora misure" /> : null}
        {scelta && !!misure?.length && <a className="collegamento mt-2 inline-block text-[0.9375rem]" href={`/api/v1/navi/${scelta}/misure.csv`}>Scarica in CSV</a>}
      </Blocco>
      {chiusi.length > 0 && <Blocco titolo="File letti"><ul className="foglio px-4">{chiusi.map((x) => <li key={x.id} className="flex flex-wrap justify-between gap-x-4 border-b border-riga py-2.5 last:border-0"><span className="min-w-0 [overflow-wrap:anywhere]"><b className="font-semibold">{x.nome_file}</b> <span className="text-tenue">{x.esito ?? STATI[x.stato]}</span></span><span className="text-tenue">{giorno(x.creato_il)}</span></li>)}</ul></Blocco>}
    </>
  );
}
function FileAperto({ x, navi }: { x: FileMisure; navi: Nave[] }) {
  const [nave, setNave] = useState(x.nave_id ?? ""), [ko, setKo] = useState(""), [lavora, setLavora] = useState(false);
  const fai = async (f: () => Promise<unknown>) => { setLavora(true); setKo(""); try { await f(); avvisa(); } catch (e) { setKo((e as Error).message); } finally { setLavora(false); } };
  return (
    <li className="foglio p-4"><div className="flex flex-wrap items-baseline justify-between gap-2"><b className="font-semibold [overflow-wrap:anywhere]">{x.nome_file}</b><span className="text-tenue">{x.misure ? `${x.misure} ${x.misure === 1 ? "misura" : "misure"}, ${x.colonne.length} colonne riconosciute` : ""}</span></div>
      {x.esito && <p className="mt-1">{x.esito}</p>}{x.note.map((n) => <p key={n} className="mt-1 text-[0.9375rem] text-tenue">{n}</p>)}{x.ignorate.length > 0 && <p className="mt-1 text-[0.9375rem] text-tenue">Colonne che non uso: {x.ignorate.join(", ")}.</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">{x.misure > 0 && <><select className="campo !w-auto" aria-label="Di quale nave è" value={nave} onChange={(e) => setNave(e.target.value)}><option value="">Scegli la nave</option>{navi.map((n) => <option key={n.id} value={n.id}>{n.nome}</option>)}</select>
        <button className="tasto tasto-pieno" disabled={!nave || lavora} onClick={() => fai(() => api(`file/${x.id}/importa`, { corpo: { nave_id: nave } }))}>{lavora ? "Analizzo…" : "Importa le misure"}</button>{x.misure >= 3 && <button className="tasto tasto-vuoto" disabled={!nave || lavora} title="I valori del motore da nuovo: uso questi come riferimento" onClick={() => fai(() => api(`file/${x.id}/importa`, { corpo: { nave_id: nave, banco: true } }))}>È la prova al banco</button>}</>}
        <button className="tasto tasto-nudo" disabled={lavora} onClick={() => fai(() => api(`file/${x.id}`, { metodo: "DELETE" }))}>Scarta</button></div>{ko && <p role="alert" className="mt-2 font-medium text-rosso-testo">{ko}</p>}</li>
  );
}
