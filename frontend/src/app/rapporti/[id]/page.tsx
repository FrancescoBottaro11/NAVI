"use client";

import { useParams } from "next/navigation";
import { Attesa, Blocco, Errore, Numero, Soldi, Testata } from "@/components/Base";
import { GraficoAndamento, GraficoCilindri } from "@/components/Grafici";
import { Icona } from "@/components/Icone";
import { Classifica, ListaRisparmi, Regolazioni, SchedaDiagnosi, TabellaGrandezze } from "@/components/Schede";
import { useDati } from "@/lib/api";
import { giorno, num, usd } from "@/lib/formati";
import type { Andamento, Diagnosi, Intervento, Nave, NaveDettaglio, Ottimizzazione, Risparmi, Totali } from "@/lib/tipi";

type Contenuto = { prezzi: Record<string, number | string>; nave?: NaveDettaglio; andamento?: Andamento; ottimizzazione?: Ottimizzazione | null; interventi: Intervento[]; flotta?: { navi: Nave[]; totali: Totali }; diagnosi?: Diagnosi[]; risparmi?: Risparmi };

export default function PaginaRapporto() {
  const { id } = useParams<{ id: string }>(), { dati, errore } = useDati<{ titolo: string; creato_il: string; contenuto: Contenuto }>(`rapporti/${id}`);
  if (errore) return <Errore e={errore} />;
  if (!dati) return <Attesa />;
  const { nave: n, flotta: f, ...c } = dati.contenuto, diagnosi = n?.diagnosi ?? c.diagnosi ?? [], spreco = n?.spreco ?? f!.totali.spreco, daFare = c.interventi.filter((i) => i.stato !== "fatto");
  return (
    <article className="mx-auto max-w-[52rem]">
      <Testata titolo={dati.titolo} sotto={n ? `${n.motore}, ${num(n.potenza_kw)} kW. Misura del ${giorno(n.ultima_misura, true)}.` : `${f!.totali.navi} navi, ${f!.totali.problemi} problemi aperti.`} azioni={<button className="tasto tasto-pieno" onClick={() => print()}><Icona nome="stampa" misura={18} />Stampa o salva in PDF</button>} />
      <dl className="mb-8 grid grid-cols-2 gap-6 border-y border-ink py-5 sm:grid-cols-3"><div><dt className="etichetta mb-1">Spreco</dt><dd><Soldi v={spreco.usd_giorno} className="text-3xl" /></dd></div><div><dt className="etichetta mb-1">In un anno</dt><dd><Soldi v={spreco.usd_anno} periodo="" className="text-3xl" /></dd></div><div><dt className="etichetta mb-1">CO₂ in più</dt><dd><Numero v={spreco.co2_t_anno} unita="t l'anno" className="text-3xl" /></dd></div></dl>
      {f && <Blocco titolo="Le navi"><div className="foglio px-4 py-1"><Classifica navi={f.navi} /></div></Blocco>}
      {c.andamento && <Blocco titolo="Consumo nell'ultimo anno" nota="g/kWh in più o in meno del motore da nuovo"><div className="foglio p-4"><GraficoAndamento dati={c.andamento} /></div></Blocco>}
      <Blocco titolo="Problemi">{diagnosi.length ? <div className="space-y-4">{diagnosi.map((d) => <div key={d.id} className="foglio p-4"><SchedaDiagnosi d={d} compatta={!n} senzaNave={!!n} /></div>)}</div> : <p className="text-tenue">Nessun problema aperto.</p>}</Blocco>
      {c.ottimizzazione?.cambia && <Blocco titolo="Regolazioni consigliate" nota={`${num(c.ottimizzazione.risparmio_g_kwh, 1)} g/kWh in meno al ${num(c.ottimizzazione.carico * 100)}% di carico, ${usd(c.ottimizzazione.risparmio.usd_giorno)} al giorno.`}><div className="foglio"><Regolazioni voci={c.ottimizzazione.regolazioni} /></div></Blocco>}
      {daFare.length > 0 && <Blocco titolo="Lavori in programma"><ul className="foglio px-4">{daFare.map((i) => <li key={i.id} className="border-b border-riga py-2 last:border-0">{!n && <><span className="nome-mare text-lg">{i.nave}</span> </>}{i.titolo}{i.scadenza ? `, entro il ${giorno(i.scadenza, true)}` : ""}</li>)}</ul></Blocco>}
      {n?.misura && <><Blocco titolo="Cilindri"><div className="foglio p-4"><GraficoCilindri cilindri={n.cilindri} /></div></Blocco><Blocco titolo="Tutti i valori"><div className="foglio"><TabellaGrandezze voci={n.grandezze} /></div></Blocco></>}
      <Blocco titolo="Risparmi verificati"><ListaRisparmi r={n?.risparmi ?? c.risparmi!} /></Blocco>
      <p className="border-t border-riga pt-4 text-[0.9375rem] text-tenue">Prezzi usati: VLSFO {num(Number(c.prezzi.prezzo_vlsfo))} $/t, HSFO {num(Number(c.prezzi.prezzo_hsfo))} $/t, CO₂ europea {num(Number(c.prezzi.co2_ue_eur))} €/t. Consumi corretti alle condizioni ISO. Diagnosi e risparmi sono stime: vanno verificati a bordo prima di intervenire.{(n?.dimostrativa || f?.navi.some((x) => x.dimostrativa)) && " Le navi dimostrative e i loro dati sono inventati."}</p>
    </article>
  );
}
