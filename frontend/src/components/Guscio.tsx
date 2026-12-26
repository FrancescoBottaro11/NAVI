"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { createContext, Suspense, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, avvisa, useDati } from "@/lib/api";
import type { ChatBreve, Contesto, Stato } from "@/lib/tipi";
import { Conversazione } from "./Conversazione";
import { Icona } from "./Icone";
import { Marchio, Mascotte } from "./Marchio";

const VOCI = [["/", "Chat", "chat"], ["/flotta", "Flotta", "flotta"], ["/diagnosi", "Problemi", "problemi"], ["/ottimizza", "Ottimizza", "ottimizza"], ["/interventi", "Interventi", "interventi"], ["/dati", "Dati", "dati"], ["/rapporti", "Rapporti", "rapporti"], ["/capire", "Capire le navi", "capire"], ["/impostazioni", "Impostazioni", "impostazioni"]] as const;
const attiva = (p: string, v: string) => (v === "/" ? p === "/" : p.startsWith(v) || (v === "/flotta" && p.startsWith("/navi")));

const Assistente = createContext<(t?: string) => void>(() => {});
/** Da ogni pagina: apre Navi, se serve già con una domanda. */
export const useChiedi = () => useContext(Assistente);

function useTema() {
  const [tema, setTema] = useState<string>("giorno");
  useEffect(() => setTema(document.documentElement.dataset.tema ?? "giorno"), []);
  return [tema, () => { const t = tema === "notte" ? "giorno" : "notte"; document.documentElement.dataset.tema = t; try { localStorage.setItem("navi-tema", t); } catch {} setTema(t); }] as const;
}
function Tema({ compatto = false }: { compatto?: boolean }) {
  const [t, cambia] = useTema();
  return <button className={`tasto tasto-nudo ${compatto ? "!px-2" : "w-full !justify-start !px-3 !font-medium"}`} onClick={cambia} aria-label={t === "notte" ? "Passa ai colori del giorno" : "Passa ai colori della notte"}><Icona nome={t === "notte" ? "sole" : "luna"} />{!compatto && (t === "notte" ? "Giorno" : "Notte")}</button>;
}

export function Guscio({ children }: { children: ReactNode }) {
  return <Suspense><Interno>{children}</Interno></Suspense>;
}
function Interno({ children }: { children: ReactNode }) {
  const p = usePathname(), q = useSearchParams(), [menu, setMenu] = useState(false), [aperto, setAperto] = useState(false), [domanda, setDomanda] = useState<{ t: string; n: number } | null>(null);
  const { dati: stato } = useDati<Stato>("stato"), ultimo = useRef<string | null | undefined>(undefined);
  useEffect(() => { setMenu(false); }, [p, q]);
  // I file che arrivano nella cartella cambiano le pagine da soli
  useEffect(() => {
    const t = setInterval(async () => { if (document.hidden) return; try { const s = await api<Stato>("stato"); if (ultimo.current !== undefined && s.ultimo_file !== ultimo.current) avvisa(); ultimo.current = s.ultimo_file; } catch {} }, 8000);
    return () => clearInterval(t);
  }, []);
  const contesto = useMemo<Contesto>(() => {
    const base = p === "/" ? "chat" : p.split("/")[1], nave = p.startsWith("/navi/") ? decodeURIComponent(p.split("/")[2]) : q.get("nave");
    return { pagina: base === "navi" ? "nave" : ["flotta", "diagnosi", "ottimizza", "interventi", "dati", "rapporti", "impostazioni"].includes(base) ? base : base === "capire" ? "impostazioni" : "chat", nave_id: nave };
  }, [p, q]);
  const chiedi = (t?: string) => { setAperto(true); if (t) setDomanda({ t, n: Date.now() }); };
  const nav = (dentro: string) => VOCI.map(([h, n, i]) => <Link key={h} href={h} aria-current={attiva(p, h) ? "page" : undefined} className={`flex items-center gap-3 rounded-lg px-3 py-2 font-medium transition-colors ${dentro} ${attiva(p, h) ? "bg-acqua text-ink" : "text-tenue hover:bg-acqua-chiara hover:text-ink"}`}><Icona nome={i} />{n}</Link>);
  return (
    <Assistente.Provider value={chiedi}>
      <div className="schermo flex flex-col lg:flex-row">
        <aside className="non-stampare hidden w-56 shrink-0 flex-col border-r border-riga px-3 py-5 lg:flex">
          <Link href="/" className="mb-6 px-3"><Marchio /></Link><nav aria-label="Pagine" className="space-y-0.5">{nav("")}</nav>
          <div className="mt-auto space-y-1"><Tema />{stato && <Link href="/impostazioni" className="block px-3 font-stretta text-[0.875rem] text-tenue hover:text-ink">{stato.modo === "locale" ? "Risponde il cervello locale" : stato.pronto ? `Risponde ${stato.modello}` : "Manca la chiave del modello"}</Link>}</div>
        </aside>
        <header className="non-stampare flex shrink-0 items-center justify-between border-b border-riga px-3 py-2 lg:hidden"><button className="tasto tasto-nudo !px-2" aria-label="Menu" aria-expanded={menu} onClick={() => setMenu(!menu)}><Icona nome={menu ? "chiudi" : "menu"} misura={24} /></button><Link href="/"><Marchio /></Link><Tema compatto /></header>
        {menu && <nav aria-label="Pagine" className="absolute inset-x-0 top-[57px] z-30 grid grid-cols-2 gap-1 border-b border-riga bg-carta p-3 shadow-[var(--ombra)] lg:hidden">{nav("")}</nav>}
        <main className={`min-h-0 min-w-0 flex-1 ${p === "/" ? "" : "scorre overflow-y-auto"}`}>{p === "/" ? children : <div className="mx-auto max-w-[72rem] px-4 pb-28 pt-6 sm:px-8 sm:pt-9">{children}</div>}</main>
        {p !== "/" && <Pannello aperto={aperto} chiudi={() => setAperto(false)} apri={() => chiedi()} contesto={contesto} domanda={domanda} />}
      </div>
    </Assistente.Provider>
  );
}

function Pannello({ aperto, chiudi, apri, contesto, domanda }: { aperto: boolean; chiudi: () => void; apri: () => void; contesto: Contesto; domanda: { t: string; n: number } | null }) {
  const { dati: chat } = useDati<ChatBreve[]>(aperto ? "chat" : null), id = chat?.find((c) => c.principale)?.id;
  useEffect(() => { if (!aperto) return; const f = (e: KeyboardEvent) => e.key === "Escape" && !document.querySelector("dialog[open]") && chiudi(); addEventListener("keydown", f); return () => removeEventListener("keydown", f); }, [aperto, chiudi]);
  if (!aperto) return <button onClick={apri} className="non-stampare fixed bottom-5 right-5 z-20 flex items-center gap-2.5 rounded-full border border-riga-forte bg-foglio py-1.5 pl-2 pr-4 font-semibold shadow-[var(--ombra)] transition-transform hover:-translate-y-0.5"><Mascotte misura={38} />Chiedi a Navi</button>;
  return (
    <section aria-label="Navi" className="non-stampare arriva fixed inset-x-0 bottom-0 z-40 flex h-[88dvh] flex-col rounded-t-2xl border border-riga-forte bg-carta shadow-[var(--ombra)] sm:inset-x-auto sm:bottom-5 sm:right-5 sm:h-[min(44rem,calc(100dvh-2.5rem))] sm:w-[27rem] sm:rounded-2xl">
      <div className="flex items-center justify-between border-b border-riga py-2 pl-4 pr-2"><span className="flex items-center gap-2 font-semibold"><Mascotte misura={28} />Navi</span><span><Link href="/" className="tasto tasto-nudo !min-h-9 !font-medium">Apri la chat</Link><button className="tasto tasto-nudo !min-h-9 !px-2" onClick={chiudi} aria-label="Chiudi Navi"><Icona nome="chiudi" /></button></span></div>
      <div className="min-h-0 flex-1">{id && <Conversazione key={`${id}-${domanda?.n ?? 0}`} chatId={id} contesto={contesto} iniziale={domanda?.t} stretta vuota={(m) => <div className="space-y-3"><p>Chiedimi quello che vuoi su questa pagina.</p><div className="flex flex-wrap gap-2">{(contesto.nave_id ? ["Perché consuma troppo?", "Come si può migliorare?", "Mostrami l'andamento"] : ["Che cosa guardo oggi?", "Quanto stiamo sprecando?", "Come va la flotta?"]).map((t) => <button key={t} className="suggerito" onClick={() => m(t)}>{t}</button>)}</div></div>} />}</div>
    </section>
  );
}
