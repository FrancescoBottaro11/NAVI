"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { num, usd } from "@/lib/formati";
import type { ErroreApi } from "@/lib/api";
import type { Semaforo } from "@/lib/tipi";
import { Icona } from "./Icone";
import { Mascotte } from "./Marchio";

const SEMAFORI: Record<Semaforo, [string, string, string]> = {
  ok: ["In ordine", "spunta", "text-verde-testo"],
  attenzione: ["Da guardare", "problemi", "text-ink"],
  allarme: ["Spreca molto", "problemi", "text-rosso-testo"],
  dato: ["Dato dubbio", "dato", "text-tenue"],
  vuoto: ["Senza misure", "dato", "text-tenue"],
};
export function Segno({ stato }: { stato: Semaforo }) {
  const [t, i, c] = SEMAFORI[stato] ?? SEMAFORI.vuoto;
  return <span className={`segno ${c}`}><Icona nome={i} misura={16} />{t}</span>;
}
export function Gravita({ livello }: { livello: string }) {
  const c = livello === "alta" ? "bg-rosso-velo text-rosso-testo" : livello === "media" ? "bg-terra text-ink" : "bg-acqua-chiara text-ink";
  return <span className={`segno rounded px-2 py-0.5 ${c}`}>{livello === "alta" ? "Grave" : livello === "media" ? "Medio" : "Lieve"}</span>;
}

/** Un numero grande con i decimali più piccoli, come i fondali sulle carte. */
export function Numero({ v, dec = 0, unita, className = "text-3xl", più = false }: { v: number | null | undefined; dec?: number; unita?: string; className?: string; più?: boolean }) {
  const [i, d] = num(v, dec).split(",");
  return (
    <span className={`font-semibold leading-none ${className}`}>
      {più && (v ?? 0) > 0 ? "+" : ""}{i}{d && <span className="text-[0.62em]">,{d}</span>}
      {unita && <span className="ml-1 text-[0.5em] font-medium text-tenue">{unita}</span>}
    </span>
  );
}
export function Soldi({ v, periodo = "al giorno", className = "text-3xl" }: { v: number; periodo?: string; className?: string }) {
  return <span className={`font-semibold leading-none ${className}`}>{usd(v)}<span className="ml-1 inline-block text-[0.5em] font-medium text-tenue">{periodo}</span></span>;
}

export function Testata({ titolo, sotto, azioni, mare = false }: { titolo: ReactNode; sotto?: ReactNode; azioni?: ReactNode; mare?: boolean }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className={mare ? "nome-mare text-[2.6rem] leading-[1.05] sm:text-5xl" : "text-[1.75rem] font-semibold leading-tight"}>{titolo}</h1>
        {sotto && <div className="mt-1.5 max-w-[65ch] text-tenue">{sotto}</div>}
      </div>
      {azioni && <div className="non-stampare flex flex-wrap gap-2">{azioni}</div>}
    </header>
  );
}
export function Blocco({ titolo, nota, azioni, children, className = "" }: { titolo?: ReactNode; nota?: ReactNode; azioni?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`mb-9 ${className}`}>
      {titolo && <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1"><h2 className="text-xl font-semibold">{titolo}</h2>{azioni}</div>}
      {nota && <p className="-mt-1.5 mb-3 max-w-[70ch] text-[0.9375rem] text-tenue">{nota}</p>}
      {children}
    </section>
  );
}
export function Attesa({ testo = "Un attimo…" }: { testo?: string }) {
  return <div className="flex items-center gap-3 py-16 text-tenue" role="status"><Mascotte stato="pensa" misura={36} />{testo}</div>;
}
export function Vuoto({ titolo, children }: { titolo: string; children?: ReactNode }) {
  return <div className="foglio flex flex-wrap items-center gap-4 p-6"><Mascotte misura={44} /><div><p className="font-semibold">{titolo}</p>{children && <div className="mt-0.5 max-w-[60ch] text-tenue">{children}</div>}</div></div>;
}
export function Errore({ e, riprova }: { e: ErroreApi; riprova?: () => void }) {
  return (
    <div className="foglio flex flex-wrap items-center gap-4 p-5" role="alert"><Mascotte stato="allerta" misura={40} />
      <p className="min-w-0 flex-1">{e.message}</p>
      {riprova && <button className="tasto tasto-vuoto" onClick={riprova}>Riprova</button>}
      {e.stato === 404 && <Link className="tasto tasto-vuoto" href="/flotta">Vai alla flotta</Link>}
    </div>
  );
}
export function NomeNave({ id, nome, className = "text-xl" }: { id: string; nome: string; className?: string }) {
  return <Link href={`/navi/${id}`} className={`nome-mare leading-tight hover:underline decoration-1 underline-offset-4 ${className}`}>{nome}</Link>;
}
export function Scelte<T extends string>({ voci, scelta, cambia, nome }: { voci: { id: T; nome: string }[]; scelta: T; cambia: (v: T) => void; nome: string }) {
  return (
    <div role="radiogroup" aria-label={nome} className="relative flex w-fit max-w-full gap-1 overflow-x-auto rounded-lg border border-riga bg-foglio p-1">
      {voci.map((v) => <button key={v.id} ref={v.id === scelta ? (b) => { const p = b?.parentElement; if (b && p && (b.offsetLeft < p.scrollLeft || b.offsetLeft + b.offsetWidth > p.scrollLeft + p.clientWidth)) p.scrollLeft = b.offsetLeft - 40; } : undefined} role="radio" aria-checked={v.id === scelta} onClick={() => cambia(v.id)} className={`min-h-8 whitespace-nowrap rounded-md px-3 py-1 text-[0.9375rem] font-medium transition-colors ${v.id === scelta ? "bg-ink text-carta" : "text-tenue hover:bg-acqua-chiara hover:text-ink"}`}>{v.nome}</button>)}
    </div>
  );
}
export function Finestra({ titolo, chiudi, children }: { titolo: string; chiudi: () => void; children: ReactNode }) {
  return (
    <dialog open={false} ref={(d) => { if (d && !d.open) d.showModal(); }} onClose={chiudi} onClick={(e) => { if (e.target === e.currentTarget) chiudi(); }} aria-label={titolo}
      className="m-auto w-[min(34rem,calc(100vw-2rem))] rounded-xl border border-riga-forte bg-carta p-0 text-ink shadow-[var(--ombra)] backdrop:bg-black/40">
      <div className="p-5"><div className="mb-4 flex items-center justify-between gap-4"><h2 className="text-xl font-semibold">{titolo}</h2><button className="tasto tasto-nudo !min-h-9 !px-2" onClick={chiudi} aria-label="Chiudi"><Icona nome="chiudi" /></button></div>{children}</div>
    </dialog>
  );
}
