"use client";

import { useEffect, useRef, useState } from "react";
import { day, num, signed } from "@/lib/format";
import type { Curve, Cylinder, Trend } from "@/lib/types";

export function useWidth(initial = 600) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    if (!ref.current) return;
    const o = new ResizeObserver(([e]) => setW(Math.max(240, Math.round(e.contentRect.width))));
    o.observe(ref.current);
    return () => o.disconnect();
  }, []);
  return [ref, w] as const;
}

export function ticks(min: number, max: number, count = 4): number[] {
  const rough = (max - min || 1) / count, p = 10 ** Math.floor(Math.log10(rough)), r = rough / p;
  const step = (r < 1.5 ? 1 : r < 3.5 ? 2 : r < 7.5 ? 5 : 10) * p, out: number[] = [];
  for (let v = Math.ceil(min / step - 1e-9) * step; v <= max + step * 1e-6; v += step) out.push(Number(v.toFixed(6)));
  return out;
}
export const decimalsOf = (t: number[]) => (t.length > 1 ? Math.max(0, Math.min(3, -Math.floor(Math.log10(Math.abs(t[1] - t[0])) + 1e-9))) : 0);

export function Tooltip({ x, w, rows, title }: { x: number; w: number; title: string; rows: { name: string; value: string; color?: string }[] }) {
  return (
    <div className="pointer-events-none absolute top-1 z-10 rounded-md border border-rule-strong bg-sheet px-2.5 py-1.5 text-[0.875rem] shadow-[var(--lift)]" style={x > w / 2 ? { right: w - x + 12 } : { left: x + 12 }}>
      <div className="font-narrow text-muted">{title}</div>
      {rows.map((r) => <div key={r.name} className="flex items-center gap-2 whitespace-nowrap">{r.color && <span className="h-0.5 w-3 rounded" style={{ background: r.color }} />}<b className="font-semibold">{r.value}</b><span className="text-muted">{r.name}</span></div>)}
    </div>
  );
}
function NumbersTable({ headers, rows }: { headers: string[]; rows: string[][] }) {
  return (
    <details className="no-print mt-1 text-[0.875rem]"><summary className="w-fit cursor-pointer text-muted hover:text-ink">See the numbers</summary>
      <div className="mt-1 max-h-56 overflow-auto"><table className="data-table"><thead><tr>{headers.map((h, i) => <th key={h} className={i ? "num" : ""}>{h}</th>)}</tr></thead><tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? "num" : ""}>{c}</td>)}</tr>)}</tbody></table></div>
    </details>
  );
}

export function TrendChart({ data, height = 220 }: { data: Trend; height?: number }) {
  const [ref, w] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const p = data.points;
  if (p.length < 2) return <p className="py-6 text-muted">At least two measurements are needed to see a trend.</p>;
  const m = { s: 46, d: 58, a: 12, b: 26 }, t = p.map((x) => new Date(x.at).getTime()), v = p.map((x) => x.value);
  let lo = Math.min(...v, data.reference ?? Infinity), hi = Math.max(...v, data.reference ?? -Infinity);
  const aria = (hi - lo || 1) * 0.12; lo = lo === 0 ? 0 : lo - aria; hi += aria;
  const X = (i: number) => m.s + ((t[i] - t[0]) / (t[t.length - 1] - t[0] || 1)) * (w - m.s - m.d), Y = (q: number) => m.a + (1 - (q - lo) / (hi - lo)) * (height - m.a - m.b);
  const ty = ticks(lo, hi), dy = decimalsOf(ty), fmt = (q: number, d = data.decimals) => (data.relative ? signed(q, d) : num(q, d));
  const nx = Math.max(2, Math.floor((w - m.s - m.d) / 90)), months: Date[] = [];
  const c = new Date(t[0]); c.setDate(1); c.setMonth(c.getMonth() + 1);
  while (c.getTime() <= t[t.length - 1]) { months.push(new Date(c)); c.setMonth(c.getMonth() + 1); }
  const skip = Math.ceil(months.length / nx) || 1, last = p.length - 1;
  const nearest = (px: number) => { let k = 0; for (let i = 1; i < p.length; i++) if (Math.abs(X(i) - px) < Math.abs(X(k) - px)) k = i; setHover(k); };
  return (
    <div>
      <div ref={ref} className="relative">
        <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} tabIndex={0} role="img" aria-label={`${data.name}, ${data.vessel}: from ${fmt(v[0])} to ${fmt(v[last])} ${data.unit}`} className="block touch-pan-y"
          onPointerMove={(e) => nearest(((e.clientX - e.currentTarget.getBoundingClientRect().left) / e.currentTarget.getBoundingClientRect().width) * w)} onPointerLeave={() => setHover(null)}
          onKeyDown={(e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); setHover((s) => Math.min(last, Math.max(0, (s ?? last) + (e.key === "ArrowLeft" ? -1 : 1)))); } }} onBlur={() => setHover(null)}>
          {ty.map((q) => <g key={q}><line x1={m.s} x2={w - m.d} y1={Y(q)} y2={Y(q)} stroke="var(--rule)" /><text x={m.s - 8} y={Y(q) + 4} textAnchor="end" className="fill-muted font-narrow text-[13px] tabular-nums">{fmt(q, dy)}</text></g>)}
          {months.map((d, i) => i % skip === 0 && <text key={+d} x={m.s + ((+d - t[0]) / (t[last] - t[0])) * (w - m.s - m.d)} y={height - 6} textAnchor="middle" className="fill-muted font-narrow text-[13px]">{new Intl.DateTimeFormat("en-US", { month: "short" }).format(d)}</text>)}
          {data.reference !== null && data.relative && <><line x1={m.s} x2={w - m.d} y1={Y(0)} y2={Y(0)} stroke="var(--muted)" strokeWidth="1.5" strokeDasharray="6 4" /><text x={w - m.d + 6} y={Y(0) + 4} className="fill-muted font-narrow text-[13px]">new</text></>}
          <path d={p.map((_, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(v[i]).toFixed(1)}`).join("")} fill="none" stroke="var(--blue)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {p.length < 20 && p.map((_, i) => <circle key={i} cx={X(i)} cy={Y(v[i])} r={3} fill={p[i].reliable === false ? "var(--sheet)" : "var(--blue)"} stroke="var(--blue)" />)}
          <circle cx={X(last)} cy={Y(v[last])} r="5" fill="var(--blue)" stroke="var(--sheet)" strokeWidth="2" />
          {Math.abs(Y(v[last]) - Y(0)) > 15 || data.reference === null ? <text x={X(last) + 9} y={Y(v[last]) + 5} className="fill-ink text-[14px] font-semibold">{fmt(v[last])}</text> : null}
          {hover !== null && <><line x1={X(hover)} x2={X(hover)} y1={m.a} y2={height - m.b} stroke="var(--rule-strong)" /><circle cx={X(hover)} cy={Y(v[hover])} r="5" fill="var(--blue)" stroke="var(--sheet)" strokeWidth="2" /></>}
        </svg>
        {hover !== null && <Tooltip x={X(hover)} w={w} title={day(p[hover].at, true)} rows={[{ name: data.relative ? "from the new engine" : data.name.toLowerCase(), value: `${fmt(v[hover])} ${data.unit}`, color: "var(--blue)" }, ...(p[hover].load ? [{ name: "load", value: `${num(p[hover].load! * 100)}%` }] : [])]} />}
      </div>
      <NumbersTable headers={["Date", `${data.name} (${data.unit})`]} rows={p.map((x) => [day(x.at, true), fmt(x.value)])} />
    </div>
  );
}

export function CurveChart({ data, height = 240 }: { data: Curve; height?: number }) {
  const [ref, w] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const m = { s: 46, d: 16, a: 12, b: 38 }, all = [...data.line.map((p) => p.value), ...data.measurements.map((p) => p.value)];
  if (!data.line.length) return <p className="py-6 text-muted">The shop test does not have this quantity.</p>;
  let lo = Math.min(...all), hi = Math.max(...all); const margin = (hi - lo || 1) * 0.08; lo -= margin; hi += margin;
  const c0 = data.line[0].load, c1 = data.line[data.line.length - 1].load;
  const X = (c: number) => m.s + ((c - c0) / (c1 - c0)) * (w - m.s - m.d), Y = (q: number) => m.a + (1 - (q - lo) / (hi - lo)) * (height - m.a - m.b), ty = ticks(lo, hi), dy = decimalsOf(ty);
  const s = hover === null ? null : data.measurements[hover];
  return (
    <div>
      <div className="mb-1 flex flex-wrap gap-x-5 gap-y-1 font-narrow text-[0.875rem] text-muted">
        <span className="flex items-center gap-1.5"><svg width="18" height="8" aria-hidden="true"><path d="M0 4h18" stroke="var(--ink)" strokeWidth="2" /></svg>New engine</span>
        <span className="flex items-center gap-1.5"><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="4" fill="var(--blue)" opacity=".5" /></svg>Past measurements</span>
        <span className="flex items-center gap-1.5"><svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="5" fill="var(--red)" /></svg>Latest measurement</span>
      </div>
      <div ref={ref} className="relative" onPointerLeave={() => setHover(null)}>
        <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} role="img" tabIndex={0} aria-label={`${data.name} against load, ${data.vessel}. Use the arrow keys to read the measurements.`} className="block"
          onKeyDown={(e) => { const n = data.measurements.length; if (n && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.preventDefault(); setHover((h) => (h === null ? n - 1 : Math.min(n - 1, Math.max(0, h + (e.key === "ArrowLeft" ? -1 : 1))))); } }} onBlur={() => setHover(null)}
          onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * w, py = e.clientY - r.top; let k: number | null = null, d = 900; data.measurements.forEach((q, i) => { const z = (X(q.load) - px) ** 2 + (Y(q.value) - py) ** 2; if (z < d) { d = z; k = i; } }); setHover(k); }}>
          {ty.map((q) => <g key={q}><line x1={m.s} x2={w - m.d} y1={Y(q)} y2={Y(q)} stroke="var(--rule)" /><text x={m.s - 8} y={Y(q) + 4} textAnchor="end" className="fill-muted font-narrow text-[13px] tabular-nums">{num(q, dy)}</text></g>)}
          {[0.25, 0.5, 0.75, 1].filter((c) => c >= c0 && c <= c1).map((c) => <text key={c} x={X(c)} y={height - 20} textAnchor={c === 1 ? "end" : "middle"} className="fill-muted font-narrow text-[13px]">{num(c * 100)}%</text>)}
          <text x={m.s + (w - m.s - m.d) / 2} y={height - 4} textAnchor="middle" className="fill-muted font-narrow text-[13px]">Engine load</text>
          <path d={data.line.map((p, i) => `${i ? "L" : "M"}${X(p.load).toFixed(1)} ${Y(p.value).toFixed(1)}`).join("")} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" />
          {data.measurements.map((q, i) => <circle key={i} cx={X(q.load)} cy={Y(q.value)} r={q.latest ? 6 : hover === i ? 5.5 : 4} fill={q.latest ? "var(--red)" : "var(--blue)"} opacity={q.latest || hover === i ? 1 : 0.5} stroke="var(--sheet)" strokeWidth={q.latest ? 2 : 0} />)}
        </svg>
        <span className="sr-only" aria-live="polite">{s ? `${day(s.at, true)}: ${num(s.value, data.decimals)} ${data.unit} at ${num(s.load * 100)}% load` : ""}</span>
        {s && <Tooltip x={X(s.load)} w={w} title={day(s.at, true)} rows={[{ name: `at ${num(s.load * 100)}% load`, value: `${num(s.value, data.decimals)} ${data.unit}` }]} />}
      </div>
      <NumbersTable headers={["Date", "Load", `${data.name} (${data.unit})`]} rows={data.measurements.map((q) => [day(q.at, true), `${num(q.load * 100)}%`, num(q.value, data.decimals)])} />
    </div>
  );
}

const ITEMS = [{ id: "pmax", name: "Peak pressure (Pmax)", unit: "bar", dec: 1, tol: 3 }, { id: "pcomp", name: "Compression (Pcomp)", unit: "bar", dec: 1, tol: 3 }, { id: "t_exh", name: "Exhaust temp.", unit: "°C", dec: 0, tol: 20 }] as const;
/** Each cylinder as its difference from the average: the one unlike the others shows at once. */
export function CylinderChart({ cylinders, problems = [] }: { cylinders: Cylinder[]; problems?: { cylinder: number | null; name: string }[] }) {
  const [hover, setHover] = useState<string | null>(null);
  if (!cylinders.length) return <p className="py-6 text-muted">This measurement does not report single-cylinder values.</p>;
  return (
    <div className="grid gap-x-8 gap-y-5 sm:grid-cols-3">
      {ITEMS.map((v) => {
        const s = cylinders.map((c) => (c[`${v.id}_delta`] as number | null) ?? 0), top = Math.max(v.tol * 1.6, ...s.map(Math.abs));
        return (
          <div key={v.id}>
            <div className="mb-1 font-narrow text-[0.9375rem] font-medium">{v.name} <span className="font-normal text-muted">({v.unit} from average)</span></div>
            {cylinders.map((c, i) => {
              const k = v.id + c.n, bad = (c[`${v.id}_status`] ?? "ok") !== "ok", q = Math.min(50, (Math.abs(s[i]) / top) * 50);
              return (
                <div key={c.n} className="relative flex h-6 items-center gap-2" onPointerEnter={() => setHover(k)} onPointerLeave={() => setHover(null)}>
                  <span className="w-4 text-right font-narrow text-[0.875rem] tabular-nums text-muted">{c.n}</span>
                  <span className="relative h-full flex-1"><span className="absolute inset-y-0 left-1/2 w-px bg-rule-strong" />
                    <span className="absolute top-1/2 h-3 -translate-y-1/2" style={{ width: `${q}%`, minWidth: 1, [s[i] < 0 ? "right" : "left"]: "50%", background: bad ? "var(--red)" : "var(--blue)", opacity: hover === k ? 0.75 : 1, borderRadius: s[i] < 0 ? "3px 0 0 3px" : "0 3px 3px 0" }} /></span>
                  <span className={`w-12 text-right font-narrow text-[0.875rem] tabular-nums ${bad ? "font-semibold text-red-text" : "text-muted"}`}>{signed(s[i], v.dec)}</span>
                  {hover === k && <span className="pointer-events-none absolute right-14 top-full z-10 whitespace-nowrap rounded-md border border-rule-strong bg-sheet px-2 py-1 text-[0.875rem] shadow-[var(--lift)]"><b>{num(c[v.id] as number, v.dec)} {v.unit}</b> cylinder {c.n}{problems.filter((p) => p.cylinder === c.n).map((p) => <span key={p.name} className="text-muted">, {p.name.toLowerCase()}</span>)}</span>}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
