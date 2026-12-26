"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, avvisa, ErroreApi } from "@/lib/api";
import type { Azione, Contesto, FileMisure, Messaggio } from "@/lib/tipi";
import { Icona } from "./Icone";
import { Mascotte } from "./Marchio";
import { SchedaAzione, VistaScheda } from "./Schede";

/** Il poco Markdown che Navi usa: grassetto, collegamenti interni, elenchi. Niente HTML. */
function inLinea(t: string): ReactNode[] {
  return t.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\((?:\/|https:\/\/)[^)\s]+\))/g).map((p, i) => {
    if (p.startsWith("**")) return <strong key={i} className="font-semibold">{p.slice(2, -2)}</strong>;
    const l = p.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    return l ? <Link key={i} href={l[2]} className="collegamento">{l[1]}</Link> : <Fragment key={i}>{p}</Fragment>;
  });
}
export function Testo({ t }: { t: string }) {
  return <div className="space-y-2.5">{t.trim().split(/\n{2,}/).map((b, i) => {
    const r = b.split("\n");
    if (r.every((x) => /^\s*[-*] /.test(x))) return <ul key={i} className="list-disc space-y-1 pl-5 marker:text-magenta">{r.map((x, j) => <li key={j}>{inLinea(x.replace(/^\s*[-*] /, ""))}</li>)}</ul>;
    if (r.every((x) => /^\s*\d+[.)] /.test(x))) return <ol key={i} className="list-decimal space-y-1 pl-5">{r.map((x, j) => <li key={j}>{inLinea(x.replace(/^\s*\d+[.)] /, ""))}</li>)}</ol>;
    return <p key={i}>{r.map((x, j) => <Fragment key={j}>{j > 0 && <br />}{inLinea(x.replace(/^#+ /, ""))}</Fragment>)}</p>;
  })}</div>;
}

const ATTESE = ["Leggo i dati…", "Faccio i conti…", "Controllo i limiti…", "Ci sono quasi…"];
function Pensa() {
  const [i, setI] = useState(0);
  useEffect(() => { const t = setInterval(() => setI((x) => Math.min(x + 1, ATTESE.length - 1)), 2600); return () => clearInterval(t); }, []);
  return <div className="flex items-center gap-3 text-tenue" role="status"><Mascotte stato="pensa" misura={34} />{ATTESE[i]}</div>;
}

export function Conversazione({ chatId, contesto, vuota, iniziale, stretta = false }: { chatId: string; contesto?: Contesto; vuota: (chiedi: (t: string) => void) => ReactNode; iniziale?: string | null; stretta?: boolean }) {
  const [messaggi, setMessaggi] = useState<Messaggio[] | null>(null), [testo, setTesto] = useState(""), [lavora, setLavora] = useState(false), [errore, setErrore] = useState<{ testo: string; riprova?: () => void } | null>(null);
  const [file, setFile] = useState<FileMisure[]>([]), [sopra, setSopra] = useState(false), [appena, setAppena] = useState<string | null>(null);
  const fondo = useRef<HTMLDivElement>(null), area = useRef<HTMLTextAreaElement>(null), scegli = useRef<HTMLInputElement>(null), partito = useRef<string | null>(null), occupata = useRef(false);

  const manda = useCallback(async (t: string, allegati: FileMisure[] = [], chiave = crypto.randomUUID()) => {
    const pulito = t.trim();
    if ((!pulito && !allegati.length) || occupata.current) return;
    occupata.current = true; setLavora(true); setErrore(null); setTesto(""); setFile([]);
    const mio = { id: `mio-${chiave}`, ruolo: "utente", testo: pulito, creato_il: new Date().toISOString(), fonti: [], schede: [], azioni: [], seguiti: [], allegati: allegati.map((f) => ({ id: f.id, nome_file: f.nome_file })), da: null, esiti: [] } as Messaggio;
    setMessaggi((m) => [...(m ?? []).filter((x) => x.id !== mio.id), mio]);
    try {
      const r = await api<{ messaggio: Messaggio; azioni_aggiornate: Azione[] }>(`chat/${chatId}/messaggi`, { corpo: { testo: pulito, allegati: allegati.map((f) => f.id), chiave, contesto: contesto ?? { pagina: "chat" } } });
      const nuove = new Map(r.azioni_aggiornate.map((a) => [a.azione_id, a]));
      setMessaggi((m) => [...(m ?? []).map((x) => (x.azioni.some((a) => nuove.has(a.azione_id)) ? { ...x, azioni: x.azioni.map((a) => nuove.get(a.azione_id) ?? a) } : x)), { ...r.messaggio, azioni: r.messaggio.azioni.map((a) => nuove.get(a.azione_id) ?? a) }]);
      setAppena(r.messaggio.id);
      avvisa();
    } catch (e) {
      setErrore({ testo: (e as ErroreApi).message, riprova: () => manda(pulito, allegati, chiave) });
    } finally { occupata.current = false; setLavora(false); if (matchMedia("(pointer: fine)").matches) area.current?.focus(); }
  }, [chatId, contesto]);

  useEffect(() => {
    let vivo = true; setMessaggi(null); setErrore(null);
    api<{ messaggi: Messaggio[] }>(`chat/${chatId}`).then((d) => {
      if (!vivo) return; setMessaggi(d.messaggi);
      if (iniziale && partito.current !== iniziale) { partito.current = iniziale; manda(iniziale); }
    }).catch((e) => vivo && setErrore({ testo: e.message }));
    return () => { vivo = false; };
  }, [chatId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { fondo.current?.scrollIntoView({ block: "end", behavior: appena ? "smooth" : "auto" }); }, [messaggi, lavora, errore, appena]);
  useEffect(() => { const a = area.current; if (a) { a.style.height = "auto"; a.style.height = `${Math.min(a.scrollHeight, 180)}px`; } }, [testo]);

  const carica = async (lista: FileList | null) => {
    for (const f of [...(lista ?? [])].slice(0, 5)) {
      const m = new FormData(); m.append("file", f); m.append("chat_id", chatId);
      try { const x = await api<FileMisure>("file", { modulo: m }); setFile((q) => [...q, x]); setErrore(null); } catch (e) { setErrore({ testo: `${f.name}: ${(e as Error).message}` }); }
    }
    if (scegli.current) scegli.current.value = "";
  };
  const ultimo = messaggi?.[messaggi.length - 1], bordo = stretta ? "px-4" : "px-4 sm:px-6";
  return (
    <div className="flex h-full min-h-0 flex-col" onDragOver={(e) => { e.preventDefault(); setSopra(true); }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setSopra(false); }} onDrop={(e) => { e.preventDefault(); setSopra(false); carica(e.dataTransfer.files); }}>
      <div className={`scorre min-h-0 flex-1 overflow-y-auto ${sopra ? "bg-acqua-chiara" : ""}`}>
        <div className={`mx-auto max-w-[46rem] pb-6 pt-6 ${bordo}`} aria-live="polite">
          {messaggi?.length === 0 && !lavora && vuota(manda)}
          <div className="space-y-7">
            {messaggi?.map((m) => m.ruolo === "utente" ? (
              <div key={m.id} className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-acqua px-4 py-2.5">
                {m.allegati.map((f) => <div key={f.id} className="flex items-center gap-1.5 font-medium"><Icona nome="graffetta" misura={16} />{f.nome_file ?? f.nome}</div>)}
                <span className="whitespace-pre-wrap break-words">{m.testo}</span></div>
            ) : (
              <div key={m.id} className={`flex gap-3 ${m.id === appena ? "arriva" : ""}`}>
                {!stretta && <Mascotte misura={34} stato={m.azioni.some((a) => a.stato === "in_attesa") ? "allerta" : m.azioni.length ? "fatto" : "pronta"} />}
                <div className="min-w-0 flex-1 space-y-3.5 pt-1">
                  <Testo t={m.testo} />
                  {m.schede.map((s, i) => <VistaScheda key={i} s={s} chiedi={manda} />)}
                  {m.azioni.map((a) => <SchedaAzione key={a.azione_id} a={a} aggiorna={(n) => setMessaggi((q) => (q ?? []).map((x) => ({ ...x, azioni: x.azioni.map((y) => (y.azione_id === n.azione_id ? n : y)) })))} />)}
                  {m.fonti.length > 0 && <div className="font-stretta text-[0.875rem] text-tenue">Da: {m.fonti.map((f, i) => <Fragment key={i}>{i > 0 && ", "}{f.href ? <Link href={f.href} className="collegamento">{f.etichetta}</Link> : f.etichetta}</Fragment>)}</div>}
                  {m.id === ultimo?.id && !lavora && m.seguiti.length > 0 && <div className="flex flex-wrap gap-2">{m.seguiti.filter((s) => !(m.azioni.length > 0 && /^(Sì|No)$/.test(s)) && !(s === "Annulla" && m.azioni.some((a) => a.annullabile))).map((s) => <button key={s} className="suggerito" onClick={() => manda(s)}>{s}</button>)}</div>}
                </div>
              </div>
            ))}
            {lavora && <Pensa />}
            {errore && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[10px] border border-rosso bg-rosso-velo p-3"><span className="min-w-0 flex-1">{errore.testo}</span>{errore.riprova && <button className="tasto tasto-vuoto" onClick={errore.riprova}>Riprova</button>}</div>}
          </div>
          <div ref={fondo} className="h-1" />
        </div>
      </div>
      <form className={`non-stampare mx-auto w-full max-w-[46rem] pb-4 ${bordo}`} onSubmit={(e) => { e.preventDefault(); manda(testo, file); }}>
        {file.length > 0 && <div className="mb-2 flex flex-wrap gap-2">{file.map((f) => <span key={f.id} className="flex items-center gap-2 rounded-md bg-acqua px-2.5 py-1 text-[0.9375rem]"><Icona nome="graffetta" misura={16} />{f.nome_file}<button type="button" aria-label={`Togli ${f.nome_file}`} onClick={() => setFile((q) => q.filter((x) => x.id !== f.id))}><Icona nome="chiudi" misura={16} /></button></span>)}</div>}
        <div className="flex items-end gap-1 rounded-2xl border border-riga-forte bg-foglio p-1.5 shadow-[var(--ombra)] focus-within:border-ink">
          <input ref={scegli} type="file" accept=".csv,.xlsx,.txt,.tsv" multiple hidden onChange={(e) => carica(e.target.files)} />
          <button type="button" className="tasto tasto-nudo !px-2" aria-label="Allega un file di misure" title="Allega un file di misure (CSV o Excel)" onClick={() => scegli.current?.click()}><Icona nome="graffetta" misura={22} /></button>
          <textarea ref={area} rows={1} value={testo} maxLength={4000} aria-label="Scrivi a Navi" placeholder={stretta ? "Chiedi o fai fare" : "Chiedi qualcosa, o di' che cosa fare"} className="min-h-10 flex-1 resize-none bg-transparent px-1 py-2 outline-none placeholder:text-tenue"
            onChange={(e) => setTesto(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); manda(testo, file); } }} />
          <button type="submit" className="tasto tasto-navi !min-w-10 !rounded-xl !px-2" disabled={lavora || (!testo.trim() && !file.length)} aria-label="Invia"><Icona nome="invia" misura={22} /></button>
        </div>
      </form>
    </div>
  );
}
