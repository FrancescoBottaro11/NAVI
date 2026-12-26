"use client";

import { useEffect, useRef, useState } from "react";
import { giorno, num, segno } from "@/lib/formati";
import type { Andamento, Cilindro, Curva } from "@/lib/tipi";

export function useLarghezza(iniziale = 600) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(iniziale);
  useEffect(() => {
    if (!ref.current) return;
    const o = new ResizeObserver(([e]) => setW(Math.max(240, Math.round(e.contentRect.width))));
    o.observe(ref.current);
    return () => o.disconnect();
  }, []);
  return [ref, w] as const;
}

export function tacche(min: number, max: number, quante = 4): number[] {
  const grezzo = (max - min || 1) / quante, p = 10 ** Math.floor(Math.log10(grezzo)), r = grezzo / p;
  const passo = (r < 1.5 ? 1 : r < 3.5 ? 2 : r < 7.5 ? 5 : 10) * p, out: number[] = [];
  for (let v = Math.ceil(min / passo - 1e-9) * passo; v <= max + passo * 1e-6; v += passo) out.push(Number(v.toFixed(6)));
  return out;
}
export const decimali = (t: number[]) => (t.length > 1 ? Math.max(0, Math.min(3, -Math.floor(Math.log10(Math.abs(t[1] - t[0])) + 1e-9))) : 0);

export function Cartiglio({ x, w, righe, titolo }: { x: number; w: number; titolo: string; righe: { nome: string; valore: string; colore?: string }[] }) {
  return (
    <div className="pointer-events-none absolute top-1 z-10 rounded-md border border-riga-forte bg-foglio px-2.5 py-1.5 text-[0.875rem] shadow-[var(--ombra)]" style={x > w / 2 ? { right: w - x + 12 } : { left: x + 12 }}>
      <div className="font-stretta text-tenue">{titolo}</div>
      {righe.map((r) => <div key={r.nome} className="flex items-center gap-2 whitespace-nowrap">{r.colore && <span className="h-0.5 w-3 rounded" style={{ background: r.colore }} />}<b className="font-semibold">{r.valore}</b><span className="text-tenue">{r.nome}</span></div>)}
    </div>
  );
}
function Tabella({ intestazioni, righe }: { intestazioni: string[]; righe: string[][] }) {
  return (
    <details className="non-stampare mt-1 text-[0.875rem]"><summary className="w-fit cursor-pointer text-tenue hover:text-ink">Vedi i numeri</summary>
      <div className="mt-1 max-h-56 overflow-auto"><table className="tabella"><thead><tr>{intestazioni.map((h, i) => <th key={h} className={i ? "num" : ""}>{h}</th>)}</tr></thead><tbody>{righe.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? "num" : ""}>{c}</td>)}</tr>)}</tbody></table></div>
    </details>
  );
}

export function GraficoAndamento({ dati, alto = 220 }: { dati: Andamento; alto?: number }) {
  const [ref, w] = useLarghezza();
  const [su, setSu] = useState<number | null>(null);
  const p = dati.punti;
  if (p.length < 2) return <p className="py-6 text-tenue">Servono almeno due misure per vedere un andamento.</p>;
  const m = { s: 46, d: 58, a: 12, b: 26 }, t = p.map((x) => new Date(x.quando).getTime()), v = p.map((x) => x.valore);
  let lo = Math.min(...v, dati.riferimento ?? Infinity), hi = Math.max(...v, dati.riferimento ?? -Infinity);
  const aria = (hi - lo || 1) * 0.12; lo = lo === 0 ? 0 : lo - aria; hi += aria;
  const X = (i: number) => m.s + ((t[i] - t[0]) / (t[t.length - 1] - t[0] || 1)) * (w - m.s - m.d), Y = (q: number) => m.a + (1 - (q - lo) / (hi - lo)) * (alto - m.a - m.b);
  const ty = tacche(lo, hi), dy = decimali(ty), fmt = (q: number, d = dati.decimali) => (dati.relativo ? segno(q, d) : num(q, d));
  const nx = Math.max(2, Math.floor((w - m.s - m.d) / 90)), mesi: Date[] = [];
  const c = new Date(t[0]); c.setDate(1); c.setMonth(c.getMonth() + 1);
  while (c.getTime() <= t[t.length - 1]) { mesi.push(new Date(c)); c.setMonth(c.getMonth() + 1); }
  const salta = Math.ceil(mesi.length / nx) || 1, ult = p.length - 1;
  const vicino = (px: number) => { let k = 0; for (let i = 1; i < p.length; i++) if (Math.abs(X(i) - px) < Math.abs(X(k) - px)) k = i; setSu(k); };
  return (
    <div>
      <div ref={ref} className="relative">
        <svg width="100%" height={alto} viewBox={`0 0 ${w} ${alto}`} tabIndex={0} role="img" aria-label={`${dati.nome}, ${dati.nave}: da ${fmt(v[0])} a ${fmt(v[ult])} ${dati.unita}`} className="block touch-pan-y"
          onPointerMove={(e) => vicino(((e.clientX - e.currentTarget.getBoundingClientRect().left) / e.currentTarget.getBoundingClientRect().width) * w)} onPointerLeave={() => setSu(null)}
          onKeyDown={(e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); setSu((s) => Math.min(ult, Math.max(0, (s ?? ult) + (e.key === "ArrowLeft" ? -1 : 1)))); } }} onBlur={() => setSu(null)}>
          {ty.map((q) => <g key={q}><line x1={m.s} x2={w - m.d} y1={Y(q)} y2={Y(q)} stroke="var(--riga)" /><text x={m.s - 8} y={Y(q) + 4} textAnchor="end" className="fill-tenue font-stretta text-[13px] tabular-nums">{fmt(q, dy)}</text></g>)}
          {mesi.map((d, i) => i % salta === 0 && <text key={+d} x={m.s + ((+d - t[0]) / (t[ult] - t[0])) * (w - m.s - m.d)} y={alto - 6} textAnchor="middle" className="fill-tenue font-stretta text-[13px]">{new Intl.DateTimeFormat("it-IT", { month: "short" }).format(d)}</text>)}
          {dati.riferimento !== null && dati.relativo && <><line x1={m.s} x2={w - m.d} y1={Y(0)} y2={Y(0)} stroke="var(--tenue)" strokeWidth="1.5" strokeDasharray="6 4" /><text x={w - m.d + 6} y={Y(0) + 4} className="fill-tenue font-stretta text-[13px]">da nuovo</text></>}
          <path d={p.map((_, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(v[i]).toFixed(1)}`).join("")} fill="none" stroke="var(--blu)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {p.length < 20 && p.map((_, i) => <circle key={i} cx={X(i)} cy={Y(v[i])} r={3} fill={p[i].affidabile === false ? "var(--foglio)" : "var(--blu)"} stroke="var(--blu)" />)}
          <circle cx={X(ult)} cy={Y(v[ult])} r="5" fill="var(--blu)" stroke="var(--foglio)" strokeWidth="2" />
          {Math.abs(Y(v[ult]) - Y(0)) > 15 || dati.riferimento === null ? <text x={X(ult) + 9} y={Y(v[ult]) + 5} className="fill-ink text-[14px] font-semibold">{fmt(v[ult])}</text> : null}
          {su !== null && <><line x1={X(su)} x2={X(su)} y1={m.a} y2={alto - m.b} stroke="var(--riga-forte)" /><circle cx={X(su)} cy={Y(v[su])} r="5" fill="var(--blu)" stroke="var(--foglio)" strokeWidth="2" /></>}
        </svg>
        {su !== null && <Cartiglio x={X(su)} w={w} titolo={giorno(p[su].quando, true)} righe={[{ nome: dati.relativo ? "dal motore nuovo" : dati.nome.toLowerCase(), valore: `${fmt(v[su])} ${dati.unita}`, colore: "var(--blu)" }, ...(p[su].carico ? [{ nome: "di carico", valore: `${num(p[su].carico! * 100)}%` }] : [])]} />}
      </div>
      <Tabella intestazioni={["Data", `${dati.nome} (${dati.unita})`]} righe={p.map((x) => [giorno(x.quando, true), fmt(x.valore)])} />
    </div>
  );
}

export function GraficoCurva({ dati, alto = 240 }: { dati: Curva; alto?: number }) {
  const [ref, w] = useLarghezza();
  const [su, setSu] = useState<number | null>(null);
  const m = { s: 46, d: 16, a: 12, b: 38 }, tutti = [...dati.linea.map((p) => p.valore), ...dati.misure.map((p) => p.valore)];
  let lo = Math.min(...tutti), hi = Math.max(...tutti); const aria = (hi - lo || 1) * 0.08; lo -= aria; hi += aria;
  const c0 = dati.linea[0].carico, c1 = dati.linea[dati.linea.length - 1].carico;
  const X = (c: number) => m.s + ((c - c0) / (c1 - c0)) * (w - m.s - m.d), Y = (q: number) => m.a + (1 - (q - lo) / (hi - lo)) * (alto - m.a - m.b), ty = tacche(lo, hi), dy = decimali(ty);
  const s = su === null ? null : dati.misure[su];
  return (
    <div>
      <div className="mb-1 flex flex-wrap gap-x-5 gap-y-1 font-stretta text-[0.875rem] text-tenue">
        <span className="flex items-center gap-1.5"><svg width="18" height="8"><path d="M0 4h18" stroke="var(--inchiostro)" strokeWidth="2" /></svg>Motore da nuovo</span>
        <span className="flex items-center gap-1.5"><svg width="10" height="10"><circle cx="5" cy="5" r="4" fill="var(--blu)" opacity=".5" /></svg>Misure passate</span>
        <span className="flex items-center gap-1.5"><svg width="12" height="12"><circle cx="6" cy="6" r="5" fill="var(--rosso)" /></svg>Ultima misura</span>
      </div>
      <div ref={ref} className="relative" onPointerLeave={() => setSu(null)}>
        <svg width="100%" height={alto} viewBox={`0 0 ${w} ${alto}`} role="img" aria-label={`${dati.nome} al variare del carico, ${dati.nave}`} className="block"
          onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * w, py = e.clientY - r.top; let k: number | null = null, d = 900; dati.misure.forEach((q, i) => { const z = (X(q.carico) - px) ** 2 + (Y(q.valore) - py) ** 2; if (z < d) { d = z; k = i; } }); setSu(k); }}>
          {ty.map((q) => <g key={q}><line x1={m.s} x2={w - m.d} y1={Y(q)} y2={Y(q)} stroke="var(--riga)" /><text x={m.s - 8} y={Y(q) + 4} textAnchor="end" className="fill-tenue font-stretta text-[13px] tabular-nums">{num(q, dy)}</text></g>)}
          {[0.25, 0.5, 0.75, 1].filter((c) => c >= c0 && c <= c1).map((c) => <text key={c} x={X(c)} y={alto - 20} textAnchor={c === 1 ? "end" : "middle"} className="fill-tenue font-stretta text-[13px]">{num(c * 100)}%</text>)}
          <text x={m.s + (w - m.s - m.d) / 2} y={alto - 4} textAnchor="middle" className="fill-tenue font-stretta text-[13px]">Carico del motore</text>
          <path d={dati.linea.map((p, i) => `${i ? "L" : "M"}${X(p.carico).toFixed(1)} ${Y(p.valore).toFixed(1)}`).join("")} fill="none" stroke="var(--inchiostro)" strokeWidth="2" strokeLinejoin="round" />
          {dati.misure.map((q, i) => <circle key={i} cx={X(q.carico)} cy={Y(q.valore)} r={q.ultima ? 6 : su === i ? 5.5 : 4} fill={q.ultima ? "var(--rosso)" : "var(--blu)"} opacity={q.ultima || su === i ? 1 : 0.5} stroke="var(--foglio)" strokeWidth={q.ultima ? 2 : 0} />)}
        </svg>
        {s && <Cartiglio x={X(s.carico)} w={w} titolo={giorno(s.quando, true)} righe={[{ nome: `al ${num(s.carico * 100)}% di carico`, valore: `${num(s.valore, dati.decimali)} ${dati.unita}` }]} />}
      </div>
      <Tabella intestazioni={["Data", "Carico", `${dati.nome} (${dati.unita})`]} righe={dati.misure.map((q) => [giorno(q.quando, true), `${num(q.carico * 100)}%`, num(q.valore, dati.decimali)])} />
    </div>
  );
}

const VOCI = [{ id: "pmax", nome: "Pressione massima", unita: "bar", dec: 1, tol: 3 }, { id: "pcomp", nome: "Compressione", unita: "bar", dec: 1, tol: 3 }, { id: "t_scarico", nome: "Temperatura gas", unita: "°C", dec: 0, tol: 20 }] as const;
/** Ogni cilindro come scarto dalla media: quello diverso dagli altri si vede subito. */
export function GraficoCilindri({ cilindri, problemi = [] }: { cilindri: Cilindro[]; problemi?: { cilindro: number | null; nome: string }[] }) {
  const [su, setSu] = useState<string | null>(null);
  if (!cilindri.length) return <p className="py-6 text-tenue">Questa misura non riporta i valori dei singoli cilindri.</p>;
  return (
    <div className="grid gap-x-8 gap-y-5 sm:grid-cols-3">
      {VOCI.map((v) => {
        const s = cilindri.map((c) => (c[`${v.id}_scarto`] as number | null) ?? 0), cima = Math.max(v.tol * 1.6, ...s.map(Math.abs));
        return (
          <div key={v.id}>
            <div className="mb-1 font-stretta text-[0.9375rem] font-medium">{v.nome} <span className="font-normal text-tenue">({v.unita} dalla media)</span></div>
            {cilindri.map((c, i) => {
              const k = v.id + c.n, male = c[`${v.id}_stato`] !== "ok", q = Math.min(50, (Math.abs(s[i]) / cima) * 50);
              return (
                <div key={c.n} className="relative flex h-6 items-center gap-2" onPointerEnter={() => setSu(k)} onPointerLeave={() => setSu(null)}>
                  <span className="w-4 text-right font-stretta text-[0.875rem] tabular-nums text-tenue">{c.n}</span>
                  <span className="relative h-full flex-1"><span className="absolute inset-y-0 left-1/2 w-px bg-riga-forte" />
                    <span className="absolute top-1/2 h-3 -translate-y-1/2" style={{ width: `${q}%`, minWidth: 1, [s[i] < 0 ? "right" : "left"]: "50%", background: male ? "var(--rosso)" : "var(--blu)", opacity: su === k ? 0.75 : 1, borderRadius: s[i] < 0 ? "3px 0 0 3px" : "0 3px 3px 0" }} /></span>
                  <span className={`w-12 text-right font-stretta text-[0.875rem] tabular-nums ${male ? "font-semibold text-rosso-testo" : "text-tenue"}`}>{segno(s[i], v.dec)}</span>
                  {su === k && <span className="pointer-events-none absolute right-14 top-full z-10 whitespace-nowrap rounded-md border border-riga-forte bg-foglio px-2 py-1 text-[0.875rem] shadow-[var(--ombra)]"><b>{num(c[v.id] as number, v.dec)} {v.unita}</b> cilindro {c.n}{problemi.filter((p) => p.cilindro === c.n).map((p) => <span key={p.nome} className="text-tenue">, {p.nome.toLowerCase()}</span>)}</span>}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
