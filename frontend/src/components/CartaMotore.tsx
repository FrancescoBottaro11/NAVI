"use client";

import { contours } from "d3-contour";
import { useMemo, useState } from "react";
import { num, segno } from "@/lib/formati";
import type { Carta, Ottimizzazione } from "@/lib/tipi";
import { Cartiglio, decimali, tacche, useLarghezza } from "./Grafici";

/* La carta del motore. Il consumo è disegnato come un fondale: più l'acqua è blu, meno si consuma. Le zone oltre i limiti sono terra. */
const FONDALI = 7;

export function CartaMotore({ o, alto: altoMax = 460 }: { o: Ottimizzazione; alto?: number }) {
  const c = o.carta;
  if (!c || !c.x?.length) return null;
  return c.y?.length ? <Carta2 o={o} c={c} altoMax={altoMax} /> : <Carta1 o={o} c={c} />;
}

function Carta2({ o, c, altoMax }: { o: Ottimizzazione; c: Carta; altoMax: number }) {
  const [ref, w] = useLarghezza(640);
  const [su, setSu] = useState<{ x: number; y: number; px: number } | null>(null);
  const alto = Math.round(Math.min(altoMax, Math.max(270, w * 0.62))), m = { s: 46, d: 10, a: 10, b: 40 };
  const nx = c.x.length, ny = c.y!.length, [ax, ay] = c.assi;
  const lx = o.regolazioni.find((r) => r.chiave === ax)!, ly = o.regolazioni.find((r) => r.chiave === ay)!;
  const x0 = c.x[0], x1 = c.x[nx - 1], y0 = c.y![0], y1 = c.y![ny - 1], W = w - m.s - m.d, H = alto - m.a - m.b;
  const X = (v: number) => m.s + ((v - x0) / (x1 - x0)) * W, Y = (v: number) => m.a + (1 - (v - y0) / (y1 - y0)) * H;
  const { bande, terra, secca } = useMemo(() => {
    const g = (c.sfoc as number[][]).flat(), s = (c.sicurezza as number[][]).flat(), ord = [...g].sort((a, b) => a - b), lo = ord[0], hi = ord[Math.floor(ord.length * 0.82)];
    const d = (cc: { coordinates: number[][][][] }) => cc.coordinates.map((p) => p.map((r) => "M" + r.map(([u, v]) => `${(m.s + ((u - 0.5) / (nx - 1)) * W).toFixed(1)} ${(m.a + (1 - (v - 0.5) / (ny - 1)) * H).toFixed(1)}`).join("L") + "Z").join("")).join("");
    const cn = contours().size([nx, ny]).smooth(true);
    // Più consumo si risparmia, più il fondale è profondo: si disegnano le bande dal largo verso il fondo
    const neg = g.map((v) => -v);
    return {
      bande: Array.from({ length: FONDALI }, (_, i) => d(cn.contour(neg, -(hi - ((hi - lo) * (i + 0.4)) / FONDALI)))),
      terra: d(cn.contour(s.map((v) => 1 - v), 0.5)), secca: d(cn.contour(s.map((v) => 1 - v), 0.1)),
    };
  }, [c, nx, ny, W, H]); // eslint-disable-line react-hooks/exhaustive-deps
  const punti = o.prove.map((p, i) => ({ ...p, i, px: X(p.x[ax]), py: Y(p.x[ay]) }));
  const rotta = punti.map((p, i) => `${i ? "L" : "M"}${p.px.toFixed(1)} ${p.py.toFixed(1)}`).join(""), lungo = punti.reduce((s, p, i) => (i ? s + Math.hypot(p.px - punti[i - 1].px, p.py - punti[i - 1].py) : 0), 0);
  const px = X(o.consigliata[ax]), py = Y(o.consigliata[ay]), partenza = punti[0];
  const leggi = (vx: number, vy: number) => { const i = Math.round(((vx - x0) / (x1 - x0)) * (nx - 1)), j = Math.round(((vy - y0) / (y1 - y0)) * (ny - 1)); return { g: (c.sfoc as number[][])[j]?.[i], s: (c.sicurezza as number[][])[j]?.[i] }; };
  const v = su && leggi(su.x, su.y), base = o.prove[0]?.sfoc;
  const mostrati = punti.filter((p, i) => !punti.slice(0, i).some((q) => Math.hypot(q.px - p.px, q.py - p.py) < 26) && Math.hypot(px - p.px, py - p.py) > 30);
  return (
    <figure>
      <div className="cornice">
        <div ref={ref} className="relative" onPointerLeave={() => setSu(null)}>
          <svg width="100%" height={alto} viewBox={`0 0 ${w} ${alto}`} role="img" aria-label={`Carta del motore ${o.nave}: consumo al variare di ${lx.nome.toLowerCase()} e ${ly.nome.toLowerCase()}`} className="block"
            onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), qx = ((e.clientX - r.left) / r.width) * w, qy = ((e.clientY - r.top) / r.height) * alto; setSu(qx < m.s || qx > w - m.d || qy < m.a || qy > alto - m.b ? null : { x: x0 + ((qx - m.s) / W) * (x1 - x0), y: y0 + (1 - (qy - m.a) / H) * (y1 - y0), px: qx }); }}>
            <defs>
              <clipPath id={`campo-${o.id}`}><rect x={m.s} y={m.a} width={W} height={H} /></clipPath>
              <pattern id={`punti-${o.id}`} width="9" height="9" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="0.9" fill="var(--terra-bordo)" /><circle cx="6.5" cy="6.5" r="0.9" fill="var(--terra-bordo)" /></pattern>
            </defs>
            <g clipPath={`url(#campo-${o.id})`}>
              <rect x={m.s} y={m.a} width={W} height={H} fill="var(--foglio)" />
              {bande.map((d, i) => <path key={i} d={d} fill="var(--blu)" fillOpacity={0.115} stroke="var(--blu)" strokeOpacity={0.45} strokeWidth="0.8" />)}
              <path d={secca} fill="var(--terra)" fillOpacity="0.45" /><path d={secca} fill={`url(#punti-${o.id})`} opacity="0.7" />
              <path d={terra} fill="var(--terra)" stroke="var(--terra-bordo)" strokeWidth="1.5" />
              <text x={w - m.d - 14} y={m.a + H * 0.22} textAnchor="end" className="nome-mare fill-ink text-[17px]" opacity="0.75">oltre i limiti</text>
              <path d={rotta} fill="none" stroke="var(--magenta)" strokeWidth="1.6" strokeDasharray={lungo} style={{ ["--lungo" as string]: lungo, animation: "rotta 1.8s ease-out both" }} opacity="0.75" />
              {mostrati.map((p) => { const [a, b] = num(p.sfoc, 1).split(","); return <text key={p.i} x={p.px + 6} y={p.py - 6} className="nome-mare fill-ink text-[14px]" stroke="var(--foglio)" strokeWidth="3" paintOrder="stroke" strokeOpacity="0.6">{a}<tspan dy="3" className="text-[10px]">{b}</tspan></text>; })}
            </g>
            {punti.map((p) => <circle key={p.i} cx={p.px} cy={p.py} r="3.2" fill={p.ok ? "var(--magenta)" : "var(--foglio)"} stroke="var(--magenta)" strokeWidth="1.4" />)}
            {partenza && <circle cx={partenza.px} cy={partenza.py} r="7" fill="none" stroke="var(--inchiostro)" strokeWidth="1.8" />}
            {o.cambia && <g style={{ animation: "approdo .4s 1.5s ease-out both", transformOrigin: `${px}px ${py}px` }}>
              <circle cx={px} cy={py} r="13" fill="var(--magenta)" stroke="var(--foglio)" strokeWidth="2" />
              <path d={`M${px} ${py - 6}v12M${px - 6} ${py + 1}a6 6 0 0 0 12 0M${px - 3} ${py - 3}h6`} stroke="var(--su-magenta)" strokeWidth="1.7" fill="none" strokeLinecap="round" />
            </g>}
            <rect x={m.s} y={m.a} width={W} height={H} fill="none" stroke="var(--inchiostro)" />
            {tacche(x0, x1, w < 460 ? 4 : 7).map((t) => <g key={t}><path d={`M${X(t)} ${alto - m.b}v5`} stroke="var(--inchiostro)" /><text x={X(t)} y={alto - m.b + 17} textAnchor="middle" className="fill-tenue font-stretta text-[13px]">{segno(t)}</text></g>)}
            {tacche(y0, y1, 5).map((t) => <g key={t}><path d={`M${m.s} ${Y(t)}h-5`} stroke="var(--inchiostro)" /><text x={m.s - 8} y={Y(t) + 4} textAnchor="end" className="fill-tenue font-stretta text-[13px]">{segno(t, decimali(tacche(y0, y1, 5)))}</text></g>)}
            <text x={m.s + W / 2} y={alto - 5} textAnchor="middle" className="fill-ink font-stretta text-[13px] font-medium">{lx.nome} ({lx.unita})</text>
            <text transform={`translate(11 ${m.a + H / 2}) rotate(-90)`} textAnchor="middle" className="fill-ink font-stretta text-[13px] font-medium">{ly.nome}{ly.unita ? ` (${ly.unita})` : ""}</text>
          </svg>
          {su && v?.g !== undefined && <Cartiglio x={su.px} w={w} titolo={`${segno(su.x, 1)} ${lx.unita} · ${segno(su.y, 1)} ${ly.unita}`} righe={[{ nome: "g/kWh rispetto a ora", valore: segno(v.g - base, 1) }, { nome: "di restare nei limiti", valore: v.s < 0.01 ? "meno dell'1%" : v.s > 0.99 ? "oltre il 99%" : `${num(v.s * 100)}%` }]} />}
        </div>
      </div>
      <Legenda />
      <Prove o={o} />
    </figure>
  );
}

function Legenda({ linea = false }: { linea?: boolean }) {
  return (
    <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 font-stretta text-[0.875rem] text-tenue">
      {!linea && <span className="flex items-center gap-1.5"><span className="flex">{[0.15, 0.4, 0.7].map((a) => <span key={a} className="h-3 w-3.5" style={{ background: "var(--blu)", opacity: a }} />)}</span>Più blu, meno consumo</span>}
      <span className="flex items-center gap-1.5"><span className="h-3 w-5 border border-terra-bordo bg-terra" />Oltre i limiti del motore</span>
      <span className="flex items-center gap-1.5"><svg width="14" height="14"><circle cx="7" cy="7" r="5.5" fill="none" stroke="var(--inchiostro)" strokeWidth="1.8" /></svg>Dove sei ora</span>
      <span className="flex items-center gap-1.5"><svg width="22" height="10"><path d="M2 5h18" stroke="var(--magenta)" strokeWidth="1.6" /><circle cx="11" cy="5" r="3" fill="var(--magenta)" /></svg>Prove di Navi</span>
      <span className="flex items-center gap-1.5"><svg width="14" height="14"><circle cx="7" cy="7" r="7" fill="var(--magenta)" /></svg>Consiglio</span>
    </figcaption>
  );
}
function Prove({ o }: { o: Ottimizzazione }) {
  const k = Object.keys(o.partenza);
  return (
    <details className="mt-2 text-[0.875rem]"><summary className="w-fit cursor-pointer text-tenue hover:text-ink">Vedi le {o.prove.length} prove</summary>
      <div className="mt-1 overflow-x-auto"><table className="tabella"><thead><tr><th>Prova</th>{k.map((c) => <th key={c} className="num">{o.regolazioni.find((r) => r.chiave === c)?.nome}</th>)}<th className="num">Consumo (g/kWh)</th><th>Limiti</th></tr></thead>
        <tbody>{o.prove.map((p, i) => <tr key={i}><td>{i ? i : "Ora"}</td>{k.map((c) => <td key={c} className="num">{segno(p.x[c], 1)}</td>)}<td className="num">{num(p.sfoc, 2)}</td><td>{p.ok ? "rispettati" : "superati"}</td></tr>)}</tbody></table></div>
    </details>
  );
}

/** I motori con una sola regolazione (VIT meccanica): la carta diventa un profilo del fondale. */
function Carta1({ o, c }: { o: Ottimizzazione; c: Carta }) {
  const [ref, w] = useLarghezza(640);
  const alto = 280, m = { s: 52, d: 14, a: 14, b: 40 }, k = c.assi[0], r = o.regolazioni.find((q) => q.chiave === k)!, f = c.sfoc as number[], s = c.sicurezza as number[];
  const x0 = c.x[0], x1 = c.x[c.x.length - 1], tutti = [...f, ...o.prove.map((p) => p.sfoc)], lo = Math.min(...tutti) - 0.4, hi = Math.max(...tutti) + 0.2;
  const X = (v: number) => m.s + ((v - x0) / (x1 - x0)) * (w - m.s - m.d), Y = (v: number) => m.a + (1 - (v - lo) / (hi - lo)) * (alto - m.a - m.b);
  const primo = s.findIndex((v) => v < 0.5), linea = f.map((v, i) => `${i ? "L" : "M"}${X(c.x[i]).toFixed(1)} ${Y(v).toFixed(1)}`).join(""), px = X(o.consigliata[k]);
  const yc = Y(f[Math.round(((o.consigliata[k] - x0) / (x1 - x0)) * (f.length - 1))]);
  return (
    <figure>
      <div className="cornice"><div ref={ref}>
        <svg width="100%" height={alto} viewBox={`0 0 ${w} ${alto}`} role="img" aria-label={`Carta del motore ${o.nave}: consumo al variare di ${r.nome.toLowerCase()}`} className="block">
          <path d={`${linea}L${X(x1)} ${m.a}L${X(x0)} ${m.a}Z`} fill="var(--acqua)" opacity="0.7" />
          {primo > 0 && <rect x={X(c.x[primo])} y={m.a} width={X(x1) - X(c.x[primo])} height={alto - m.a - m.b} fill="var(--terra)" stroke="var(--terra-bordo)" />}
          <path d={linea} fill="none" stroke="var(--blu)" strokeWidth="2" />
          {o.prove.map((p, i) => <circle key={i} cx={X(p.x[k])} cy={Y(p.sfoc)} r="4" fill={p.ok ? "var(--magenta)" : "var(--foglio)"} stroke="var(--magenta)" strokeWidth="1.5" />)}
          <circle cx={X(o.partenza[k] ?? 0)} cy={Y(o.prove[0].sfoc)} r="8" fill="none" stroke="var(--inchiostro)" strokeWidth="1.8" />
          {o.cambia && <g><circle cx={px} cy={yc} r="13" fill="var(--magenta)" stroke="var(--foglio)" strokeWidth="2" /><path d={`M${px} ${yc - 6}v12M${px - 6} ${yc + 1}a6 6 0 0 0 12 0M${px - 3} ${yc - 3}h6`} stroke="var(--su-magenta)" strokeWidth="1.7" fill="none" strokeLinecap="round" /></g>}
          <rect x={m.s} y={m.a} width={w - m.s - m.d} height={alto - m.a - m.b} fill="none" stroke="var(--inchiostro)" />
          {tacche(x0, x1, 6).map((t) => <text key={t} x={X(t)} y={alto - m.b + 17} textAnchor="middle" className="fill-tenue font-stretta text-[13px]">{segno(t)}</text>)}
          {tacche(lo, hi, 4).map((t) => <text key={t} x={m.s - 7} y={Y(t) + 4} textAnchor="end" className="fill-tenue font-stretta text-[13px]">{num(t, 1)}</text>)}
          <text x={m.s + (w - m.s - m.d) / 2} y={alto - 5} textAnchor="middle" className="fill-ink font-stretta text-[13px] font-medium">{r.nome} ({r.unita})</text>
          <text transform={`translate(11 ${m.a + (alto - m.a - m.b) / 2}) rotate(-90)`} textAnchor="middle" className="fill-ink font-stretta text-[13px] font-medium">Consumo (g/kWh)</text>
        </svg></div></div>
      <Legenda linea /><Prove o={o} />
    </figure>
  );
}
