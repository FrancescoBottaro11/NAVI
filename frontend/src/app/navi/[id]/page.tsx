"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Attesa, Blocco, Errore, Finestra, Numero, Scelte, Segno, Soldi, Testata, Vuoto } from "@/components/Base";
import { GraficoAndamento, GraficoCilindri, GraficoCurva } from "@/components/Grafici";
import { useChiedi } from "@/components/Guscio";
import { Icona } from "@/components/Icone";
import { AzioniDiagnosi } from "@/components/AzioniDiagnosi";
import { ModuloNave } from "@/components/ModuloNave";
import { DisegnoMotore } from "@/components/Motore";
import { ListaRisparmi, SchedaDiagnosi, TabellaGrandezze } from "@/components/Schede";
import { api, avvisa, useDati } from "@/lib/api";
import { giorno, maiuscola, num, quantoFa, segno, usd } from "@/lib/formati";
import type { Andamento, Curva, NaveDettaglio } from "@/lib/tipi";

const GRAFICI = [{ id: "sfoc", nome: "Consumo" }, { id: "costo", nome: "Spreco" }, { id: "scorrimento", nome: "Carena" }, { id: "t_scarico", nome: "Gas di scarico" }, { id: "pmax", nome: "Pressione massima" }, { id: "dp_refrigerante", nome: "Refrigerante" }, { id: "giri_turbo", nome: "Turbo" }] as const;

export default function PaginaNave() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), chiedi = useChiedi();
  const { dati: n, errore, ricarica } = useDati<NaveDettaglio>(`navi/${id}`);
  const [g, setG] = useState<(typeof GRAFICI)[number]["id"]>("sfoc"), [modifica, setModifica] = useState(false), [elimina, setElimina] = useState(false), [ko, setKo] = useState("");
  const { dati: andamento } = useDati<Andamento>(n?.misura ? `navi/${id}/andamento?grandezza=${g}` : null), { dati: curva } = useDati<Curva>(n ? `navi/${id}/curva` : null);
  if (errore && !n) return <Errore e={errore} riprova={ricarica} />;
  if (!n) return <Attesa testo="Scendo in sala macchine…" />;
  const m = n.misura, s = n.scheda_motore, resto = n.spreco_g - n.spiegato_g;
  return (
    <>
      <Testata mare titolo={n.nome} sotto={<>{maiuscola(n.tipo)}{n.anno ? ` del ${n.anno}` : ""}, motore {n.motore}, {num(s.mcr_kw)} kW{n.rotta_nome && <>. {n.rotta_nome}</>}{n.dimostrativa && ". Nave dimostrativa, dati inventati"}.</>}
        azioni={<><button className="tasto tasto-vuoto" onClick={() => setModifica(true)}><Icona nome="matita" misura={18} />Modifica</button><Link className="tasto tasto-navi" href={`/ottimizza?nave=${n.id}`}><Icona nome="ottimizza" misura={18} />Ottimizza</Link></>} />
      {n.note && <p className="mb-6 rounded-md bg-terra px-4 py-2.5">{n.note}</p>}
      <div className="foglio mb-7 p-4 sm:p-6"><DisegnoMotore cilindri={s.cilindri} ordine={s.ordine_scoppio} giri={n.giri} guasti={n.diagnosi} />
        <p className="mt-2 text-center text-[0.9375rem] text-tenue">{n.diagnosi.length ? `In rosso: ${n.diagnosi.map((d) => d.nome.toLowerCase() + (d.cilindro ? ` (cilindro ${d.cilindro})` : "")).join(", ")}.` : m ? "Nessun pezzo dà problemi." : "Il motore è fermo finché non arriva una misura."}</p></div>
      {!m ? <Vuoto titolo="Ancora nessuna misura">Carica un file dalla pagina <Link href={`/dati?nave=${n.id}`} className="collegamento">Dati</Link>, oppure detta i valori a Navi in chat.</Vuoto> : <>
        <dl className="mb-9 grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4">
          <div><dt className="etichetta mb-1">Spreco</dt><dd>{n.affidabile ? <Soldi v={n.spreco.usd_giorno} className="text-[2rem]" /> : <Segno stato="dato" />}{n.affidabile && n.spreco.usd_anno > 0 && <div className="mt-1 text-[0.9375rem] text-tenue">{usd(n.spreco.usd_anno)} l&apos;anno</div>}</dd></div>
          <div><dt className="etichetta mb-1">Consumo del motore</dt><dd><Numero v={n.sfoc} dec={1} unita="g/kWh" className="text-[2rem]" /><div className="mt-1 text-[0.9375rem] text-tenue">da nuovo {num(n.sfoc_atteso, 1)} ({segno((n.sfoc ?? 0) - (n.sfoc_atteso ?? 0), 1)})</div></dd></div>
          <div><dt className="etichetta mb-1">Carburante bruciato</dt><dd><Numero v={n.consumo_t_giorno} dec={1} unita="t al giorno" className="text-[2rem]" /><div className="mt-1 text-[0.9375rem] text-tenue">al {num((n.carico ?? 0) * 100)}% di carico</div></dd></div>
          <div><dt className="etichetta mb-1">Voto CO₂ dell&apos;anno (stima)</dt><dd><span className="text-[2rem] font-semibold leading-none">{n.cii?.voto ?? "–"}</span>{n.cii && <div className="mt-1 text-[0.9375rem] text-tenue">{n.cii.rapporto > 1 ? `${num((n.cii.rapporto - 1) * 100)}% sopra il richiesto` : `${num((1 - n.cii.rapporto) * 100)}% sotto il richiesto`}</div>}</dd></div>
        </dl>
        <Blocco titolo={n.diagnosi.length ? "Che cosa non va" : "Problemi"} nota={n.spreco_g > 0 && resto > 0.25 ? `Questi problemi spiegano ${num(n.spiegato_g, 1)} dei ${num(n.spreco_g, 1)} g/kWh in più. Il resto (${num(resto, 1)}) per ora non ha una causa chiara.` : undefined}>
          {n.diagnosi.length ? <div className="space-y-4">{n.diagnosi.map((d) => <div key={d.id} className="foglio p-4 sm:p-5"><SchedaDiagnosi d={d}><div className="mt-4 flex flex-wrap gap-2"><AzioniDiagnosi d={d} /></div></SchedaDiagnosi></div>)}</div> : <Vuoto titolo="Nessun problema trovato">Si può provare a consumare ancora meno: <Link className="collegamento" href={`/ottimizza?nave=${n.id}`}>cerca regolazioni migliori</Link>.</Vuoto>}
        </Blocco>
        <Blocco titolo="Nel tempo"><div className="mb-3"><Scelte nome="Grandezza" voci={[...GRAFICI]} scelta={g} cambia={setG} /></div><div className="foglio p-4">{andamento ? <><p className="mb-2 text-[0.9375rem] text-tenue">{andamento.nome} ({andamento.unita}{andamento.relativo ? " in più o in meno del motore da nuovo, a parità di carico e clima" : ""})</p><GraficoAndamento dati={andamento} /></> : <div className="h-60" />}</div></Blocco>
        <Blocco titolo="Cilindro per cilindro" nota="Ogni barra è la distanza dalla media degli altri. I cilindri devono lavorare tutti allo stesso modo."><div className="foglio p-4 sm:p-5"><GraficoCilindri cilindri={n.cilindri} problemi={n.diagnosi} /></div></Blocco>
        {curva && <Blocco titolo="Consumo e carico" nota="Il motore rende al meglio attorno ai tre quarti della potenza. Andare più piano fa comunque bruciare meno carburante in totale."><div className="foglio p-4"><GraficoCurva dati={curva} /></div></Blocco>}
        <Blocco titolo="Ultima misura" nota={`${giorno(m.presa_il, true)} (${quantoFa(m.presa_il)}). La correzione ISO toglie l'effetto del caldo, del mare e del tipo di carburante, così i numeri si possono confrontare.`} azioni={<a className="collegamento" href={`/api/v1/navi/${n.id}/misure.csv`}>Scarica tutte le misure</a>}>
          {m.avvisi.map((a) => <p key={a} className="mb-3 rounded-md bg-terra px-4 py-2">{a}</p>)}<div className="foglio"><TabellaGrandezze voci={n.grandezze} /></div></Blocco>
        {n.risparmi.voci.length > 0 && <Blocco titolo="Risparmi verificati"><div className="foglio px-4 py-2"><ListaRisparmi r={n.risparmi} /></div></Blocco>}
      </>}
      <div className="non-stampare flex flex-wrap items-center gap-2 border-t border-riga pt-5"><button className="tasto tasto-nudo" onClick={() => chiedi("Crea il rapporto di questa nave")}>Crea il rapporto</button><button className="tasto tasto-nudo" onClick={() => setElimina(true)}>Elimina la nave</button></div>
      {modifica && <Finestra titolo="Modifica nave" chiudi={() => setModifica(false)}><ModuloNave nave={n} fatto={() => setModifica(false)} /></Finestra>}
      {elimina && <Finestra titolo={`Eliminare la ${n.nome}?`} chiudi={() => setElimina(false)}><p>Si perdono misure, problemi, interventi e regolazioni di questa nave. Non si può tornare indietro.</p>{ko && <p role="alert" className="mt-2 text-rosso-testo">{ko}</p>}<div className="mt-5 flex gap-2"><button className="tasto tasto-pieno" onClick={async () => { try { await api(`navi/${n.id}`, { metodo: "DELETE" }); router.push("/flotta"); avvisa(); } catch (e) { setKo((e as Error).message); } }}>Elimina la nave</button><button className="tasto tasto-vuoto" onClick={() => setElimina(false)}>Tienila</button></div></Finestra>}
    </>
  );
}
