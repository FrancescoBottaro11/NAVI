"use client";

import Link from "next/link";
import { useState } from "react";
import { api, avvisa } from "@/lib/api";
import { giorno, num, segno, usd } from "@/lib/formati";
import type { Azione, Diagnosi, Grandezza, Intervento, Leva, Misura, Nave, Oggi, Ottimizzazione, Risparmi, Scheda, Simulazione, Vincolo } from "@/lib/tipi";
import { Gravita, NomeNave, Segno } from "./Base";
import { CartaMotore } from "./CartaMotore";
import { GraficoAndamento, GraficoCilindri, GraficoCurva } from "./Grafici";
import { Icona } from "./Icone";

export function Classifica({ navi, max }: { navi: Nave[]; max?: number }) {
  const cima = Math.max(1, ...navi.map((n) => n.spreco.usd_giorno));
  return (
    <ul>
      {navi.slice(0, max).map((n) => (
        <li key={n.id} className="grid grid-cols-[7rem_1fr_auto] items-center gap-3 border-b border-riga py-2 last:border-0 sm:grid-cols-[8rem_1fr_auto]">
          <NomeNave id={n.id} nome={n.nome} />
          <span className="min-w-0">
            {n.spreco.usd_giorno > 0 ? <span className="block h-3 rounded-r" style={{ width: `${Math.max(1.5, (n.spreco.usd_giorno / cima) * 100)}%`, background: n.semaforo === "allarme" ? "var(--rosso)" : "var(--blu)" }} /> : null}
            <span className="block truncate text-[0.875rem] text-tenue">{n.problemi[0]?.nome ?? (n.semaforo === "vuoto" ? "Nessuna misura" : "In ordine")}</span>
          </span>
          <span className="text-right font-semibold tabular-nums">{n.semaforo === "dato" ? <Segno stato="dato" /> : n.semaforo === "vuoto" ? "–" : n.spreco.usd_giorno ? usd(n.spreco.usd_giorno) : <Segno stato="ok" />}</span>
        </li>
      ))}
    </ul>
  );
}

export function SchedaDiagnosi({ d, compatta = false, senzaNave = false, children }: { d: Diagnosi; compatta?: boolean; senzaNave?: boolean; children?: React.ReactNode }) {
  const cima = Math.max(...d.prove.map((p) => p.peso), 1);
  return (
    <article className="@container">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div className="min-w-0">{!senzaNave && <NomeNave id={d.nave_id} nome={d.nave} className="text-lg" />}
          <h3 className="text-lg font-semibold leading-snug">{d.nome}</h3></div>
        <div className="flex items-center gap-2 pt-1"><Gravita livello={d.gravita} />{d.stato === "in_lavorazione" && <span className="segno text-tenue">In lavorazione</span>}</div>
      </div>
      <p className="mt-1.5 max-w-[65ch]">{d.semplice}</p>
      <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2">
        {d.famiglia !== "misura" && <div><dt className="etichetta">Costa</dt><dd className="font-semibold">{d.spesa.usd_giorno ? `${usd(d.spesa.usd_giorno)} al giorno` : "poco, per ora"}</dd></div>}
        <div><dt className="etichetta">Sicurezza</dt><dd className="font-semibold">{num(Math.min(d.fiducia, 0.99) * 100)}%</dd></div>
        <div><dt className="etichetta">Dove</dt><dd className="font-semibold">{d.dove}</dd></div>
        <div><dt className="etichetta">Tempo</dt><dd className="font-semibold">{d.durata}</dd></div>
      </dl>
      <div className="mt-3 grid gap-x-8 gap-y-3 @md:grid-cols-2">
        <div><div className="etichetta">Che cosa fare</div><p>{d.rimedio}</p>{!compatta && <><div className="etichetta mt-2">Prima controllare</div><p>{d.controllo}</p></>}</div>
        {d.prove.length > 0 && <div><div className="etichetta mb-1">Da cosa si capisce</div>
          {d.prove.slice(0, compatta ? 3 : 5).map((p) => <div key={p.chiave} className="mb-1.5"><div className="flex justify-between gap-3 text-[0.9375rem]"><span className="min-w-0">{p.nome}</span><b className="whitespace-nowrap font-semibold tabular-nums">{segno(p.scarto, Number.isInteger(p.scarto) ? 0 : Math.abs(p.scarto) < 1 ? 2 : 1)} {p.unita}</b></div><div className="h-1 rounded bg-riga"><div className="h-1 rounded bg-blu" style={{ width: `${Math.min(100, (p.peso / cima) * 100)}%` }} /></div></div>)}</div>}
      </div>
      {children}
    </article>
  );
}

export function Limiti({ vincoli }: { vincoli: Vincolo[] }) {
  return (
    <ul className="space-y-3">
      {vincoli.map((v) => {
        const q = Math.min(1, v.dopo / v.limite), base = 0, l = (x: number) => `${Math.max(0, Math.min(100, ((x / v.limite - base) / (1.08 - base)) * 100))}%`, rotto = v.dopo > v.limite;
        const dec = v.unita === "°C" ? 0 : 1;
        return (
          <li key={v.chiave}>
            <div className="flex flex-wrap justify-between gap-x-3 text-[0.9375rem]"><span>{v.nome}</span><span className={`tabular-nums ${rotto ? "font-semibold text-rosso-testo" : ""}`}><b className="font-semibold">{num(v.dopo, dec)}</b> <span className="text-tenue">su {num(v.limite, dec)} {v.unita}{rotto ? ", superato" : ""}</span></span></div>
            <div className="relative mt-1 h-2.5 rounded-sm bg-acqua-chiara" title={`Prima ${num(v.prima, dec)}, dopo ${num(v.dopo, dec)} ${v.unita}`}>
              <div className="absolute inset-y-0 right-0 rounded-r-sm bg-terra" style={{ left: l(v.limite) }} />
              <div className="absolute inset-y-0 left-0 rounded-sm" style={{ width: l(v.dopo), background: rotto ? "var(--rosso)" : q > 0.985 ? "var(--inchiostro)" : "var(--blu)" }} />
              <div className="absolute -inset-y-0.5 w-0.5 bg-ink" style={{ left: l(v.limite) }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
export function Regolazioni({ voci }: { voci: (Leva & { da: number; a: number })[] }) {
  return (
    <table className="tabella"><thead><tr><th>Regolazione</th><th className="num">Ora</th><th className="num">Consigliata</th></tr></thead>
      <tbody>{voci.map((v) => { const d = v.passo < 0.1 ? 2 : 1; return <tr key={v.chiave}><td>{v.nome}</td><td className="num text-tenue">{segno(v.da, d)}</td><td className={`num ${v.a !== v.da ? "font-semibold text-magenta-testo" : ""}`}>{v.a === v.da ? "invariata" : `${segno(v.a, d)} ${v.unita}`}</td></tr>; })}</tbody></table>
  );
}
export function TabellaGrandezze({ voci }: { voci: Grandezza[] }) {
  return (
    <div className="overflow-x-auto"><table className="tabella"><thead><tr><th>Grandezza</th><th className="num">Letto</th><th className="num">Corretto ISO</th><th className="num">Da nuovo</th><th className="num">Differenza</th></tr></thead>
      <tbody>{voci.map((g) => <tr key={g.chiave}><td title={g.spiegazione}>{g.nome} <span className="text-tenue">{g.unita}</span></td><td className="num text-tenue">{num(g.letto, g.decimali)}</td><td className="num">{num(g.iso, g.decimali)}</td><td className="num text-tenue">{num(g.atteso, g.decimali)}</td>
        <td className={`num font-semibold ${g.stato === "allarme" ? "text-rosso-testo" : ""}`}>{g.stato !== "ok" && g.scarto !== null && <Icona nome="problemi" misura={14} className="mr-1 inline align-[-2px]" />}{segno(g.scarto, g.decimali_scarto)}{g.unita_scarto !== g.unita ? ` ${g.unita_scarto}` : ""}</td></tr>)}</tbody></table></div>
  );
}
export function ListaRisparmi({ r }: { r: Risparmi }) {
  if (!r.voci.length) return <p className="text-tenue">Ancora nessun risparmio verificato.</p>;
  return <ul>{r.voci.map((v) => <li key={v.id} className="flex items-baseline justify-between gap-4 border-b border-riga py-2 last:border-0"><span className="min-w-0"><NomeNave id={v.nave_id} nome={v.nave} className="text-lg" /> <span className="text-tenue">{v.descrizione}{v.simulato ? " (simulato)" : ""}</span></span><span className="whitespace-nowrap font-semibold text-verde-testo">{usd(v.usd_giorno)} al giorno</span></li>)}</ul>;
}
export function Messaggio({ m }: { m: { nave: string; destinatario: string; oggetto: string; testo: string } }) {
  const [fatto, setFatto] = useState(false);
  return (
    <div><div className="etichetta">A {m.destinatario || "direttore di macchina"}, {m.nave}</div><div className="font-semibold">{m.oggetto}</div>
      <p className="my-2 max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-acqua-chiara p-3 text-[0.9375rem]">{m.testo}</p>
      <div className="flex flex-wrap gap-2"><button className="tasto tasto-vuoto" onClick={async () => { await navigator.clipboard.writeText(`${m.oggetto}\n\n${m.testo}`); setFatto(true); setTimeout(() => setFatto(false), 1800); }}><Icona nome={fatto ? "spunta" : "copia"} misura={18} />{fatto ? "Copiato" : "Copia"}</button>
        <a className="tasto tasto-vuoto" href={`mailto:?subject=${encodeURIComponent(m.oggetto)}&body=${encodeURIComponent(m.testo)}`}><Icona nome="posta" misura={18} />Apri nella posta</a></div></div>
  );
}

export function VistaScheda({ s, chiedi }: { s: Scheda; chiedi?: (t: string) => void }) {
  const c = "foglio p-4";
  switch (s.tipo) {
    case "classifica": return <div className={c}><Classifica navi={s.dati.navi} /></div>;
    case "nave": { const n = s.dati as Nave; return (
      <Link href={`/navi/${n.id}`} className={`${c} block transition-colors hover:border-riga-forte`}><div className="flex flex-wrap items-baseline justify-between gap-2"><span className="nome-mare text-2xl leading-tight">{n.nome}</span><Segno stato={n.semaforo} /></div>
        <div className="text-tenue">{n.motore}, {n.rotta_nome || n.tipo}</div>
        <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2"><div><dt className="etichetta">Consuma</dt><dd className="font-semibold">{num(n.sfoc, 1)} g/kWh</dd></div><div><dt className="etichetta">Da nuovo</dt><dd className="font-semibold">{num(n.sfoc_atteso, 1)} g/kWh</dd></div><div><dt className="etichetta">Di troppo</dt><dd className="font-semibold">{n.affidabile ? `${usd(n.spreco.usd_giorno)} al giorno` : "da verificare"}</dd></div>{n.carico && <div><dt className="etichetta">Carico</dt><dd className="font-semibold">{num(n.carico * 100)}%</dd></div>}</dl></Link>); }
    case "diagnosi": return <div className="space-y-3">{(s.dati as Diagnosi[]).slice(0, 3).map((d) => <div key={d.id} className={c}><SchedaDiagnosi d={d} compatta /></div>)}
      {s.dati.length > 3 && <div className={c}><ul>{(s.dati as Diagnosi[]).slice(3).map((d) => <li key={d.id} className="flex justify-between gap-3 border-b border-riga py-1.5 last:border-0"><span><NomeNave id={d.nave_id} nome={d.nave} className="text-lg" /> <span className="text-tenue">{d.nome}</span></span><b className="whitespace-nowrap font-semibold">{d.famiglia === "misura" ? "" : usd(d.spesa.usd_giorno)}</b></li>)}</ul></div>}</div>;
    case "misura": { const m = s.dati.misura as Misura; return <div className={c}><div className="mb-2 flex flex-wrap items-baseline justify-between gap-2"><NomeNave id={s.dati.nave_id} nome={s.dati.nave} /><span className="text-tenue">{giorno(m.presa_il, true)}, {num(m.carico * 100)}% di carico</span></div><TabellaGrandezze voci={s.dati.grandezze} /></div>; }
    case "cilindri": return <div className={c}><div className="mb-3"><NomeNave id={s.dati.nave_id} nome={s.dati.nave} /></div><GraficoCilindri cilindri={s.dati.cilindri} problemi={s.dati.problemi} /></div>;
    case "grafico": return <div className={c}><Intesta id={s.dati.nave_id} nome={s.dati.nave} cosa={`${s.dati.nome} (${s.dati.unita}${s.dati.relativo ? " in più o in meno del motore da nuovo" : ""})`} /><GraficoAndamento dati={s.dati} /></div>;
    case "curva": return <div className={c}><Intesta id={s.dati.nave_id} nome={s.dati.nave} cosa={`${s.dati.nome} (${s.dati.unita})`} /><GraficoCurva dati={s.dati} /></div>;
    case "confronto": return <div className={`${c} overflow-x-auto`}><Confronto navi={s.dati} /></div>;
    case "risparmio": return <div className={c}><ListaRisparmi r={s.dati} /></div>;
    case "simulazione": { const x = s.dati as Simulazione; return <div className={c}><div className="mb-3 flex flex-wrap items-baseline justify-between gap-2"><NomeNave id={x.nave_id} nome={x.nave} /><b className="text-lg font-semibold">{segno(x.differenza_g_kwh, 1)} g/kWh</b></div><Limiti vincoli={x.vincoli} /></div>; }
    case "interventi": return <div className={c}><ul>{(s.dati as Intervento[]).slice(0, 8).map((i) => <li key={i.id} className="flex items-baseline justify-between gap-3 border-b border-riga py-2 last:border-0"><span className="min-w-0"><NomeNave id={i.nave_id} nome={i.nave} className="text-lg" /> {i.titolo}</span><span className={`whitespace-nowrap text-[0.9375rem] ${i.scaduto ? "font-semibold text-rosso-testo" : "text-tenue"}`}>{i.stato === "fatto" ? "fatto" : i.scadenza ? `${i.scaduto ? "scaduto il" : "entro il"} ${giorno(i.scadenza)}` : i.dove}</span></li>)}</ul></div>;
    case "regolazione": { const o = s.dati as Ottimizzazione; return <div className={`${c} space-y-4`}><div className="flex flex-wrap items-baseline justify-between gap-2"><NomeNave id={o.nave_id} nome={o.nave} />{o.cambia && <span className="font-semibold text-verde-testo">{num(o.risparmio_g_kwh, 1)} g/kWh in meno, {usd(o.risparmio.usd_giorno)} al giorno</span>}</div>
      <CartaMotore o={o} alto={360} />{o.cambia && <Regolazioni voci={o.regolazioni} />}<Link href={`/ottimizza?nave=${o.nave_id}`} className="collegamento inline-flex items-center gap-1.5 font-medium">Apri con limiti e passaggi <Icona nome="freccia" misura={16} /></Link></div>; }
    case "prezzi": return <div className={c}><table className="tabella"><tbody>{s.dati.voci.map((v: { chiave: string; nome: string; valore: number; unita: string }) => <tr key={v.chiave}><td>{v.nome}</td><td className="num font-semibold">{num(v.valore, v.valore < 10 ? 3 : v.valore % 1 ? 1 : 0)} {v.unita}</td></tr>)}</tbody></table></div>;
    case "rapporti": return <div className={c}><ul>{s.dati.map((r: { id: string; titolo: string }) => <li key={r.id} className="border-b border-riga py-2 last:border-0"><Link className="collegamento" href={`/rapporti/${r.id}`}>{r.titolo}</Link></li>)}</ul></div>;
    case "oggi": return <div className={c}><ListaOggi o={s.dati} chiedi={chiedi} /></div>;
    case "navigazione": return <Link href={s.dati.href} className="tasto tasto-navi">Apri {s.dati.nome}<Icona nome="freccia" misura={18} /></Link>;
    case "rapporto": return <Link href={`/rapporti/${s.dati.id}`} className={`${c} flex items-center gap-3 hover:border-riga-forte`}><Icona nome="rapporti" misura={26} className="text-magenta-testo" /><span className="font-semibold">{s.dati.titolo}</span><Icona nome="freccia" className="ml-auto" /></Link>;
    case "messaggio": return <div className={c}><Messaggio m={s.dati} /></div>;
    default: return null;
  }
}
function Intesta({ id, nome, cosa }: { id: string; nome: string; cosa: string }) {
  return <div className="mb-2"><NomeNave id={id} nome={nome} /><div className="text-[0.9375rem] text-tenue">{cosa}</div></div>;
}
function Confronto({ navi }: { navi: Nave[] }) {
  const righe: [string, (n: Nave) => React.ReactNode][] = [["Spreco al giorno", (n) => (n.affidabile ? usd(n.spreco.usd_giorno) : "da verificare")], ["Consumo (g/kWh)", (n) => num(n.sfoc, 1)], ["Da nuovo (g/kWh)", (n) => num(n.sfoc_atteso, 1)], ["Carburante al giorno", (n) => `${num(n.consumo_t_giorno, 1)} t`], ["Carico", (n) => (n.carico ? `${num(n.carico * 100)}%` : "–")], ["Voto CO₂ (stima)", (n) => n.cii?.voto ?? "–"], ["Problema", (n) => n.problemi[0]?.nome ?? "nessuno"]];
  return <table className="tabella max-sm:text-[0.875rem] max-sm:[&_td]:px-1.5 max-sm:[&_th]:px-1.5"><thead><tr><th />{navi.map((n) => <th key={n.id}><NomeNave id={n.id} nome={n.nome} className="text-lg text-ink" /></th>)}</tr></thead><tbody>{righe.map(([t, f]) => <tr key={t}><td className="text-tenue">{t}</td>{navi.map((n) => <td key={n.id} className="font-medium">{f(n)}</td>)}</tr>)}</tbody></table>;
}

export function ListaOggi({ o, chiedi }: { o: Oggi; chiedi?: (t: string) => void }) {
  if (!o.voci.length) return <p className="text-tenue">Niente di urgente: tutte le navi sono in ordine.</p>;
  return (
    <ul>{o.voci.map((v, i) => (
      <li key={i} className="border-b border-riga last:border-0"><button disabled={!chiedi} onClick={() => chiedi?.(v.domanda)} className="group flex w-full items-baseline justify-between gap-3 py-2.5 text-left">
        <span className="min-w-0">{v.nave && <span className="nome-mare block text-lg leading-tight group-hover:underline group-disabled:no-underline">{v.nave}</span>}<span className="text-[0.9375rem] text-tenue">{v.testo}</span></span>
        {v.usd_giorno ? <span className={`whitespace-nowrap font-semibold ${v.gravita === "alta" ? "text-rosso-testo" : ""}`}>{usd(v.usd_giorno)}</span> : null}</button></li>))}</ul>
  );
}

const FINITE: Record<string, [string, string]> = { eseguita: ["Fatto", "spunta"], confermata: ["Fatto", "spunta"], annullata: ["Annullato", "chiudi"], rifiutata: ["Non fatto", "chiudi"], scaduta: ["Scaduta", "chiudi"], superata: ["Sostituita da una più nuova", "chiudi"], errore: ["Non riuscito", "problemi"], in_esecuzione: ["In corso", "dato"] };
export function SchedaAzione({ a, aggiorna }: { a: Azione; aggiorna: (a: Azione) => void }) {
  const [lavora, setLavora] = useState(false), [errore, setErrore] = useState("");
  const manda = async (cosa: string) => {
    setLavora(true); setErrore("");
    try { aggiorna(await api<Azione>(`azioni/${a.azione_id}/${cosa}`, { metodo: "POST" })); avvisa(); } catch (e) { setErrore((e as Error).message); } finally { setLavora(false); }
  };
  if (a.stato === "in_attesa") return (
    <div className="rounded-[10px] border border-terra-bordo bg-terra p-4">
      <div className="font-stretta text-[0.9375rem] font-medium">Serve il tuo ok</div><div className="text-lg font-semibold leading-snug">{a.etichetta || a.titolo}</div>
      {a.dettagli.length > 0 && <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-5 gap-y-1 text-[0.9375rem]">{a.dettagli.map((d, i) => <div key={i} className="contents"><dt className="opacity-80">{d.nome}</dt><dd className="font-medium">{d.valore}</dd></div>)}</dl>}
      <div className="mt-3 flex gap-2"><button className="tasto tasto-pieno" disabled={lavora} onClick={() => manda("conferma")}>{lavora ? "Un attimo…" : "Sì, procedi"}</button><button className="tasto tasto-vuoto !border-ink/40 hover:!bg-black/5" disabled={lavora} onClick={() => manda("rifiuta")}>No</button></div>
      {errore && <p role="alert" className="mt-2 font-medium text-rosso-testo">{errore}</p>}
    </div>
  );
  const [t, i] = FINITE[a.stato] ?? [a.stato, "dato"], ok = a.stato === "eseguita" || a.stato === "confermata";
  return (
    <div className="foglio flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5"><span className={`segno ${ok ? "text-verde-testo" : "text-tenue"}`}><Icona nome={i} misura={18} />{t}</span><span className={`min-w-0 flex-1 basis-40 ${ok ? "" : "text-tenue"}`}>{a.etichetta || a.titolo}</span>
      {a.annullabile && <button className="tasto tasto-nudo !min-h-8" disabled={lavora} onClick={() => manda("annulla")}>Annulla</button>}{errore && <p role="alert" className="w-full text-rosso-testo">{errore}</p>}</div>
  );
}
