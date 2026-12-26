"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Attesa, Blocco, Errore, Finestra, NomeNave, Numero, Segno, Soldi, Testata, Vuoto } from "@/components/Base";
import { Icona } from "@/components/Icone";
import { MappaFlotta } from "@/components/Mappa";
import { ModuloNave } from "@/components/ModuloNave";
import { ListaRisparmi } from "@/components/Schede";
import { useDati } from "@/lib/api";
import { num, usd } from "@/lib/formati";
import type { Nave, Risparmi, Totali } from "@/lib/tipi";

export default function PaginaFlotta() {
  const { dati, errore, ricarica } = useDati<{ navi: Nave[]; totali: Totali; dimostrativa: boolean; risparmi: Risparmi }>("flotta"), [nuova, setNuova] = useState(false), router = useRouter();
  if (errore && !dati) return <Errore e={errore} riprova={ricarica} />;
  if (!dati) return <Attesa testo="Cerco le navi…" />;
  const { navi, totali: t } = dati, cima = Math.max(1, ...navi.map((n) => n.spreco.usd_giorno));
  return (
    <>
      <Testata titolo="Flotta" sotto={navi.some((n) => n.dimostrativa) ? "Le navi dimostrative e i loro dati sono inventati: servono a provare Navi." : undefined} azioni={<button className="tasto tasto-pieno" onClick={() => setNuova(true)}><Icona nome="piu" misura={18} />Aggiungi nave</button>} />
      {navi.length === 0 ? <Vuoto titolo="Non c'è ancora nessuna nave">Aggiungi la prima, oppure rimetti le navi dimostrative dalle impostazioni.</Vuoto> : <>
        <dl className="mb-7 grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4">
          <div><dt className="etichetta mb-1">Carburante sprecato</dt><dd><Soldi v={t.spreco.usd_giorno} className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
          <div><dt className="etichetta mb-1">Consumo di tutta la flotta</dt><dd><Numero v={t.consumo_t_giorno} unita="t al giorno" className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
          <div><dt className="etichetta mb-1">Problemi aperti</dt><dd><Numero v={t.problemi} className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
          <div><dt className="etichetta mb-1">Risparmio verificato</dt><dd className="text-verde-testo"><Soldi v={t.risparmio_usd_giorno} className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
        </dl>
        <div className="mb-9"><MappaFlotta navi={navi} /></div>
        <Blocco titolo="Chi spreca di più">
          <div className="foglio overflow-x-auto"><table className="tabella"><thead><tr><th>Nave</th><th className="hidden sm:table-cell">Stato</th><th className="w-[30%]">Spreco al giorno</th><th className="hidden md:table-cell">Causa</th><th className="num hidden sm:table-cell">Consumo</th><th className="num hidden lg:table-cell">Voto CO₂</th></tr></thead>
            <tbody>{navi.map((n) => <tr key={n.id} className="cursor-pointer hover:bg-acqua-chiara" onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) router.push(`/navi/${n.id}`); }}><td><NomeNave id={n.id} nome={n.nome} className="text-[1.35rem]" /><div className="text-[0.875rem] text-tenue">{n.tipo}</div><div className="sm:hidden"><Segno stato={n.semaforo} /></div></td><td className="hidden sm:table-cell"><Segno stato={n.semaforo} /></td>
              <td>{n.spreco.usd_giorno > 0 ? <span className="flex items-center gap-2"><span className="hidden h-3 rounded-r sm:block" style={{ width: `${(n.spreco.usd_giorno / cima) * 62}%`, minWidth: 3, background: n.semaforo === "allarme" ? "var(--rosso)" : "var(--blu)" }} /><b className="whitespace-nowrap font-semibold">{usd(n.spreco.usd_giorno)}</b></span> : <span className="text-tenue">{n.semaforo === "dato" ? "da verificare" : n.semaforo === "vuoto" ? "–" : "nessuno"}</span>}</td>
              <td className="hidden max-w-60 text-tenue md:table-cell">{n.problemi[0]?.nome ?? "–"}</td><td className="num hidden sm:table-cell">{n.consumo_t_giorno ? `${num(n.consumo_t_giorno, 1)} t` : "–"}</td><td className="num hidden font-semibold lg:table-cell">{n.cii?.voto ?? "–"}</td></tr>)}</tbody></table></div>
        </Blocco>
        <Blocco titolo="Risparmi verificati" nota={`Contano solo quando una misura fatta dopo il lavoro li conferma. Finora: ${usd(dati.risparmi.usd_finora)}.`}><div className="foglio px-4 py-2"><ListaRisparmi r={dati.risparmi} /></div></Blocco>
      </>}
      {nuova && <Finestra titolo="Aggiungi una nave" chiudi={() => setNuova(false)}><ModuloNave fatto={(n) => router.push(`/navi/${n.id}`)} /></Finestra>}
    </>
  );
}
