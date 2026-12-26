"use client";

import { useEffect, useState } from "react";
import { Conversazione } from "@/components/Conversazione";
import { Attesa, Errore, Soldi } from "@/components/Base";
import { Icona } from "@/components/Icone";
import { Mascotte } from "@/components/Marchio";
import { ListaOggi } from "@/components/Schede";
import { api, useDati } from "@/lib/api";
import type { ChatBreve, Oggi, Stato } from "@/lib/tipi";

const saluto = () => { const h = new Date().getHours(); return h < 5 ? "Buonanotte" : h < 13 ? "Buongiorno" : h < 18 ? "Buon pomeriggio" : "Buonasera"; };

export default function PaginaChat() {
  const { dati: chat, errore, ricarica } = useDati<ChatBreve[]>("chat"), { dati: oggi } = useDati<Oggi>("oggi"), { dati: stato } = useDati<Stato>("stato");
  const [scelta, setScelta] = useState<string | null>(null), [elenco, setElenco] = useState(false), [domanda, setDomanda] = useState<{ t: string; n: number } | null>(null), [chiede, setChiede] = useState<string | null>(null);
  const corrente = chat?.find((c) => c.id === scelta) ?? chat?.find((c) => c.principale);
  useEffect(() => { const c = new URLSearchParams(location.search).get("chat"); if (c) setScelta(c); }, []);
  if (errore && !chat) return <div className="p-6"><Errore e={errore} riprova={ricarica} /></div>;
  if (!chat || !corrente) return <div className="px-6"><Attesa testo="Apro la chat…" /></div>;
  const apri = (id: string) => { setScelta(id); setDomanda(null); setElenco(false); setChiede(null); };
  const nuova = async () => { const c = await api<ChatBreve>("chat", { corpo: {} }); await ricarica(); apri(c.id); };
  return (
    <div className="flex h-full min-h-0">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="relative flex shrink-0 items-center justify-between gap-2 border-b border-riga px-3 py-2">
          <button className="tasto tasto-nudo min-w-0 !text-ink" aria-expanded={elenco} onClick={() => setElenco(!elenco)}><Icona nome="menu" /><span className="truncate">{corrente.titolo === "Navi" ? "Chat principale" : corrente.titolo}</span></button>
          <button className="tasto tasto-nudo" onClick={nuova}><Icona nome="piu" />Nuova chat</button>
          {elenco && <><div className="fixed inset-0 z-10" onClick={() => setElenco(false)} /><ul className="foglio absolute left-3 top-full z-20 mt-1 max-h-[60dvh] w-80 max-w-[calc(100vw-1.5rem)] overflow-y-auto p-1.5 shadow-[var(--ombra)]">
            {chat.map((c) => <li key={c.id} className="group flex items-center rounded-md hover:bg-acqua-chiara"><button className={`min-w-0 flex-1 px-3 py-2 text-left ${c.id === corrente.id ? "font-semibold" : ""}`} onClick={() => apri(c.id)}><span className="block truncate">{c.titolo === "Navi" ? "Chat principale" : c.titolo}</span>{c.anteprima && <span className="block truncate text-[0.875rem] font-normal text-tenue">{c.anteprima}</span>}</button>
              {chiede === c.id ? <button className="tasto !min-h-8 mr-1 text-rosso-testo" onClick={async () => { await api(c.principale ? `chat/${c.id}/svuota` : `chat/${c.id}`, { metodo: c.principale ? "POST" : "DELETE" }); await ricarica(); setScelta(null); setElenco(false); setChiede(null); setDomanda({ t: "", n: Date.now() }); }}>{c.principale ? "Svuota?" : "Elimina?"}</button>
                : <button className="tasto tasto-nudo !px-2" aria-label={c.principale ? "Svuota la chat principale" : `Elimina ${c.titolo}`} onClick={() => setChiede(c.id)}><Icona nome="cestino" misura={18} /></button>}</li>)}</ul></>}
        </div>
        <div className="min-h-0 flex-1">
          <Conversazione key={`${corrente.id}-${domanda?.n ?? 0}`} chatId={corrente.id} iniziale={domanda?.t} vuota={(m) => (
            <div className="pb-4 pt-[8vh]">
              <Mascotte misura={76} />
              <h1 className="mt-5 text-3xl font-semibold leading-tight sm:text-4xl">{saluto()}{stato?.nome ? `, ${stato.nome}` : ""}.</h1>
              <p className="mt-2 max-w-[52ch] text-lg text-tenue">Leggo i dati dei motori, ti dico dove si spreca carburante e che cosa regolare. Chiedi pure con parole tue.</p>
              <div className="mt-6 flex flex-wrap gap-2">{[oggi?.voci[0]?.domanda, "Ottimizza la Scirocco", "Quanto stiamo sprecando?", "Cos'è la turbosoffiante?"].filter((x): x is string => !!x).map((t) => <button key={t} className="suggerito" onClick={() => m(t)}>{t}</button>)}</div>
            </div>)} />
        </div>
      </div>
      <aside className="hidden w-80 shrink-0 overflow-y-auto border-l border-riga px-5 py-6 xl:block" aria-label="Oggi">
        <h2 className="text-xl font-semibold">Oggi</h2>
        {oggi ? <><div className="mt-4"><div className="etichetta">Carburante sprecato</div><Soldi v={oggi.totali.spreco.usd_giorno} className="text-[2.1rem]" /></div>
          <div className="mt-4 border-b border-riga-forte pb-4"><div className="etichetta">Già risparmiato, verificato</div><Soldi v={oggi.totali.risparmio_usd_giorno} className="text-2xl text-verde-testo" /></div>
          <div className="mt-1"><ListaOggi o={oggi} chiedi={(t) => setDomanda({ t, n: Date.now() })} /></div></> : null}
      </aside>
    </div>
  );
}
