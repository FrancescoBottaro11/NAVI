"use client";

import { useState } from "react";
import { Attesa, Blocco, Errore, Testata } from "@/components/Base";
import { useChiedi } from "@/components/Guscio";
import { DisegnoMotore } from "@/components/Motore";
import { Testo } from "@/components/Conversazione";
import { useDati } from "@/lib/api";

const ORDINE = [1, 5, 3, 4, 2, 6];
export default function PaginaCapire() {
  const { dati, errore } = useDati<{ voci: { id: string; titolo: string; testo: string }[]; guasti: { id: string; titolo: string; semplice: string; perche: string; controllo: string; rimedio: string }[] }>("glossario"), [q, setQ] = useState(""), chiedi = useChiedi();
  if (errore) return <Errore e={errore} />;
  if (!dati) return <Attesa />;
  const ok = (t: string) => t.toLowerCase().includes(q.trim().toLowerCase()), voci = dati.voci.filter((v) => ok(v.titolo + v.testo)), guasti = dati.guasti.filter((g) => ok(g.titolo + g.semplice + g.rimedio));
  return (
    <>
      <Testata titolo="Capire le navi" sotto="Come funziona un motore navale, detto semplice. Per tutto il resto, chiedi a Navi." />
      <div className="foglio mb-4 p-4 sm:p-6"><DisegnoMotore cilindri={6} ordine={ORDINE} giri={75} guasti={[]} /></div>
      <div className="mb-9 grid gap-x-8 gap-y-3 sm:grid-cols-3">{[["L'aria entra", "La turbosoffiante la spinge dentro, il refrigerante la raffredda: più è fredda, più ossigeno porta."], ["Il carburante brucia", "Nel cilindro la pressione spinge il pistone. Se brucia al momento giusto, la spinta è più forte."], ["I gas escono", "Fanno girare la turbina, che spinge dentro altra aria. Poi vanno al fumaiolo."]].map(([t, d]) => <div key={t}><h2 className="font-semibold">{t}</h2><p className="text-tenue">{d}</p></div>)}</div>
      <input className="campo mb-8 max-w-md" type="search" placeholder="Cerca una parola" aria-label="Cerca una parola" value={q} onChange={(e) => setQ(e.target.value)} />
      {voci.length + guasti.length === 0 && <p>Qui non c&apos;è. <button className="collegamento" onClick={() => chiedi(q)}>Chiedilo a Navi</button>.</p>}
      {voci.length > 0 && <Blocco titolo="Le parole"><dl className="grid gap-x-10 md:grid-cols-2">{voci.map((v) => <div key={v.id} className="border-t border-riga py-4"><dt className="font-semibold">{v.titolo}</dt><dd className="mt-0.5 text-tenue"><Testo t={v.testo} /></dd></div>)}</dl></Blocco>}
      {guasti.length > 0 && <Blocco titolo="I guasti che Navi riconosce">{guasti.map((g) => <details key={g.id} className="border-t border-riga py-3"><summary className="cursor-pointer font-semibold">{g.titolo}</summary><div className="max-w-[70ch] space-y-1.5 pt-2"><p>{g.semplice}</p><p className="text-tenue">{g.perche}</p><p><b className="font-semibold">Controllo:</b> {g.controllo}</p><p><b className="font-semibold">Rimedio:</b> {g.rimedio}</p></div></details>)}</Blocco>}
    </>
  );
}
