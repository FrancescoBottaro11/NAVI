"use client";

import { useState } from "react";
import { AzioniDiagnosi } from "@/components/AzioniDiagnosi";
import { Attesa, Errore, NomeNave, Scelte, Testata, Vuoto } from "@/components/Base";
import { SchedaDiagnosi } from "@/components/Schede";
import { useDati } from "@/lib/api";
import { giorno, usd } from "@/lib/formati";
import type { Diagnosi } from "@/lib/tipi";

export default function PaginaDiagnosi() {
  const [quali, setQuali] = useState<"aperti" | "chiusi">("aperti"), { dati, errore, ricarica, carica } = useDati<Diagnosi[]>(quali === "aperti" ? "diagnosi" : "diagnosi?chiuse=true");
  const giuste = dati?.every((d) => (d.stato === "risolta" || d.stato === "ignorata") === (quali === "chiusi")) ? dati : null;
  const tot = quali === "aperti" ? (giuste ?? []).reduce((s, d) => s + d.spesa.usd_giorno, 0) : 0;
  return (
    <>
      <Testata titolo="Problemi" sotto={quali === "aperti" && giuste?.length ? `${giuste.length} aperti, costano insieme ${usd(tot)} al giorno. Prima i dati dubbi, poi i più cari.` : undefined} azioni={<Scelte nome="Quali problemi" voci={[{ id: "aperti", nome: "Aperti" }, { id: "chiusi", nome: "Chiusi" }]} scelta={quali} cambia={setQuali} />} />
      {errore ? <Errore e={errore} riprova={ricarica} /> : !giuste ? carica ? <Attesa /> : null : giuste.length === 0 ? <Vuoto titolo={quali === "aperti" ? "Nessun problema aperto" : "Ancora nessun problema chiuso"} /> : quali === "aperti"
        ? <div className="space-y-4">{giuste.map((d) => <div key={d.id} className="foglio p-4 sm:p-5"><SchedaDiagnosi d={d}><div className="mt-4 flex flex-wrap gap-2"><AzioniDiagnosi d={d} /></div></SchedaDiagnosi></div>)}</div>
        : <ul className="foglio px-4">{giuste.map((d) => <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-riga py-3 last:border-0"><span><NomeNave id={d.nave_id} nome={d.nave} /><span className="block">{d.nome}{d.cilindro ? `, cilindro ${d.cilindro}` : ""}</span><span className="text-[0.9375rem] text-tenue">{d.stato === "ignorata" ? "Falso allarme" : "Risolto"}{d.chiusa_il ? ` il ${giorno(d.chiusa_il, true)}` : ""}</span></span><AzioniDiagnosi d={d} /></li>)}</ul>}
    </>
  );
}
