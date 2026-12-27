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
    <div className="pointer-events-none absolute top-1 z-10 max-w-72 rounded-md border border-rule-strong bg-sheet px-3 py-2 text-[0.875rem] shadow-[var(--lift)]" style={x > w / 2 ? { right: w - x + 12 } : { left: x + 12 }}>
      <div className="narrow text-muted">{title}</div>
      {rows.map((r) => <div key={r.name} className="flex items-baseline gap-2">{r.color && <span className="h-0.5 w-3 shrink-0 self-center rounded" style={{ background: r.color }} />}<b className="figure whitespace-nowrap text-[0.9375rem]">{r.value}</b><span className="leading-snug text-muted">{r.name}</span></div>)}
    </div>
  );
}
function NumbersTable({ headers, rows }: { headers: string[]; rows: string[][] }) {
  return (
    <details className="no-print mt-1 text-[0.875rem]"><summary className="toggle text-muted hover:text-ink">See the numbers</summary>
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
          {ty.map((q) => <g key={q}><line x1={m.s} x2={w - m.d} y1={Y(q)} y2={Y(q)} stroke="var(--rule)" /><text x={m.s - 8} y={Y(q) + 4} textAnchor="end" className="fill-muted chart-text">{fmt(q, dy)}</text></g>)}
          {months.map((d, i) => i % skip === 0 && <text key={+d} x={m.s + ((+d - t[0]) / (t[last] - t[0])) * (w - m.s - m.d)} y={height - 6} textAnchor="middle" className="fill-muted chart-text">{new Intl.DateTimeFormat("en-US", { month: "short" }).format(d)}</text>)}
          {data.reference !== null && data.relative && <><line x1={m.s} x2={w - m.d} y1={Y(0)} y2={Y(0)} stroke="var(--muted)" strokeWidth="1.5" strokeDasharray="6 4" /><text x={w - m.d + 6} y={Y(0) + 4} className="fill-muted chart-text">new</text></>}
          {data.relative && data.reference !== null && <path d={`${p.map((_, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(v[i]).toFixed(1)}`).join("")}L${X(last)} ${Y(0)}L${X(0)} ${Y(0)}Z`} fill="var(--data)" opacity="0.1" />}
          <path d={p.map((_, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Y(v[i]).toFixed(1)}`).join("")} fill="none" stroke="var(--data)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {p.length < 20 && p.map((_, i) => <circle key={i} cx={X(i)} cy={Y(v[i])} r={3} fill={p[i].reliable === false ? "var(--sheet)" : "var(--data)"} stroke="var(--data)" />)}
          <circle cx={X(last)} cy={Y(v[last])} r="5" fill="var(--data)" stroke="var(--sheet)" strokeWidth="2" />
          {Math.abs(Y(v[last]) - Y(0)) > 15 || data.reference === null ? <text x={X(last) + 9} y={Y(v[last]) + 5} className="figure fill-ink text-[15px]">{fmt(v[last])}</text> : null}
          {hover !== null && <><line x1={X(hover)} x2={X(hover)} y1={m.a} y2={height - m.b} stroke="var(--rule-strong)" /><circle cx={X(hover)} cy={Y(v[hover])} r="5" fill="var(--data)" stroke="var(--sheet)" strokeWidth="2" /></>}
        </svg>
        {hover !== null && <Tooltip x={X(hover)} w={w} title={day(p[hover].at, true)} rows={[{ name: data.relative ? "from the new engine" : data.name.toLowerCase(), value: `${fmt(v[hover])} ${data.unit}`, color: "var(--data)" }, ...(p[hover].load ? [{ name: "load", value: `${num(p[hover].load! * 100)}%` }] : [])]} />}
      </div>
      {p.some((x) => x.reliable === false) && <p className="mt-1 flex items-center gap-1.5 text-[0.8125rem] text-muted"><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="3.5" fill="var(--sheet)" stroke="var(--data)" strokeWidth="1.5" /></svg>Doubtful reading, not used to judge the engine</p>}
      <NumbersTable headers={["Date", `${data.name} (${data.unit})`]} rows={p.map((x) => [day(x.at, true), `${fmt(x.value)}${x.reliable === false ? " (doubtful)" : ""}`])} />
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
      <div className="mb-1 flex flex-wrap gap-x-5 gap-y-1 text-[0.8125rem] text-muted">
        <span className="flex items-center gap-1.5"><svg width="18" height="8" aria-hidden="true"><path d="M0 4h18" stroke="var(--ink)" strokeWidth="2" /></svg>New engine</span>
        <span className="flex items-center gap-1.5"><svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="4" fill="var(--data)" opacity=".5" /></svg>Past measurements</span>
        <span className="flex items-center gap-1.5"><svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="4.5" fill="var(--data)" stroke="var(--ink)" strokeWidth="2" /></svg>Latest measurement</span>
      </div>
      <div ref={ref} className="relative" onPointerLeave={() => setHover(null)}>
        <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} role="img" tabIndex={0} aria-label={`${data.name} against load, ${data.vessel}. Use the arrow keys to read the measurements.`} className="block"
          onKeyDown={(e) => { const n = data.measurements.length; if (n && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.preventDefault(); setHover((h) => (h === null ? n - 1 : Math.min(n - 1, Math.max(0, h + (e.key === "ArrowLeft" ? -1 : 1))))); } }} onBlur={() => setHover(null)}
          onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * w, py = e.clientY - r.top; let k: number | null = null, d = 900; data.measurements.forEach((q, i) => { const z = (X(q.load) - px) ** 2 + (Y(q.value) - py) ** 2; if (z < d) { d = z; k = i; } }); setHover(k); }}>
          {ty.map((q) => <g key={q}><line x1={m.s} x2={w - m.d} y1={Y(q)} y2={Y(q)} stroke="var(--rule)" /><text x={m.s - 8} y={Y(q) + 4} textAnchor="end" className="fill-muted chart-text">{num(q, dy)}</text></g>)}
          {[0.25, 0.5, 0.75, 1].filter((c) => c >= c0 && c <= c1).map((c) => <text key={c} x={X(c)} y={height - 20} textAnchor={c === 1 ? "end" : "middle"} className="fill-muted chart-text">{num(c * 100)}%</text>)}
          <text x={m.s + (w - m.s - m.d) / 2} y={height - 4} textAnchor="middle" className="fill-muted chart-text">Engine load</text>
          <path d={data.line.map((p, i) => `${i ? "L" : "M"}${X(p.load).toFixed(1)} ${Y(p.value).toFixed(1)}`).join("")} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" />
          {data.measurements.map((q, i) => <circle key={i} cx={X(q.load)} cy={Y(q.value)} r={q.latest ? 6 : hover === i ? 5.5 : 4} fill="var(--data)" opacity={q.latest || hover === i ? 1 : 0.45} stroke="var(--ink)" strokeWidth={q.latest ? 2 : 0} />)}
        </svg>
        <span className="sr-only" aria-live="polite">{s ? `${day(s.at, true)}: ${num(s.value, data.decimals)} ${data.unit} at ${num(s.load * 100)}% load` : ""}</span>
        {s && <Tooltip x={X(s.load)} w={w} title={day(s.at, true)} rows={[{ name: `at ${num(s.load * 100)}% load`, value: `${num(s.value, data.decimals)} ${data.unit}` }]} />}
      </div>
      <NumbersTable headers={["Date", "Load", `${data.name} (${data.unit})`]} rows={data.measurements.map((q) => [day(q.at, true), `${num(q.load * 100)}%`, num(q.value, data.decimals)])} />
    </div>
  );
}

const ITEMS = [{ id: "pmax", name: "Peak pressure", short: "Pmax", unit: "bar", dec: 1, tol: 3 }, { id: "pcomp", name: "Compression", short: "Pcomp", unit: "bar", dec: 1, tol: 3 }, { id: "t_exh", name: "Exhaust temp.", short: "Exhaust", unit: "°C", dec: 0, tol: 20 }] as const;
/** One row per cylinder, each value as its difference from the average: a sick cylinder reads as a red row, a drifting sensor as a single red cell. */
export function CylinderChart({ cylinders, problems = [] }: { cylinders: Cylinder[]; problems?: { cylinder: number | null; name: string }[] }) {
  if (!cylinders.length) return <p className="py-4 text-muted">This measurement does not report single-cylinder values.</p>;
  const tops = ITEMS.map((v) => Math.max(v.tol * 1.6, ...cylinders.map((c) => Math.abs((c[`${v.id}_delta`] as number | null) ?? 0))));
  return (
    <table className="w-full table-fixed border-collapse">
      <thead><tr className="text-left align-bottom text-[0.8125rem]"><th className="w-9 pb-2 font-medium text-muted sm:w-16"><span className="max-sm:hidden">Cylinder</span><span className="sm:hidden">Cyl.</span></th>
        {ITEMS.map((v) => <th key={v.id} className="pb-2 pl-2 font-medium max-sm:text-center sm:pl-5"><span className="max-sm:hidden">{v.name}{v.short !== "Exhaust" && ` (${v.short})`}</span><span className="sm:hidden">{v.short}</span> <span className="block font-normal text-muted">{v.unit} from average</span></th>)}</tr></thead>
      <tbody>{cylinders.map((c) => { const mine = problems.filter((p) => p.cylinder === c.n), sick = mine.length > 0; return (
        <tr key={c.n} className={`border-t border-rule ${sick ? "bg-red-tint" : ""}`}>
          <th scope="row" className={`figure py-1.5 pl-1.5 text-left text-[0.9375rem] ${sick ? "text-red-text" : ""}`}>{c.n}{sick && <span className="sr-only">, {mine.map((p) => p.name).join(", ")}</span>}</th>
          {ITEMS.map((v, k) => { const raw = c[v.id] as number | null, d = c[`${v.id}_delta`] as number | null, bad = (c[`${v.id}_status`] ?? "ok") !== "ok", q = d === null || d === undefined ? 0 : Math.min(50, (Math.abs(d) / tops[k]) * 50); return (
            <td key={v.id} className="py-1.5 pl-2 pr-1 sm:pl-5" title={raw === null || raw === undefined ? "Not measured" : `Cylinder ${c.n}: ${num(raw, v.dec)} ${v.unit}${mine.map((p) => `, ${p.name.toLowerCase()}`).join("")}`}>
              <span className="flex flex-col items-stretch gap-0.5 sm:flex-row-reverse sm:items-center sm:gap-3">
                <span className={`narrow shrink-0 text-center text-[0.875rem] tabular-nums sm:w-11 sm:text-right ${bad ? "font-semibold text-red-text" : ""}`}>{d === null || d === undefined ? <span className="text-muted">–</span> : signed(d, v.dec)}</span>
                <span aria-hidden="true" className="relative h-2.5 flex-1 max-sm:h-1.5 max-sm:flex-none"><span className="absolute -inset-y-0.5 left-1/2 w-px bg-rule-strong" />{q > 0 && <span className="absolute inset-y-0" style={{ width: `${q}%`, minWidth: 1, [d! < 0 ? "right" : "left"]: "50%", background: bad ? "var(--red)" : "var(--data)", borderRadius: d! < 0 ? "2px 0 0 2px" : "0 2px 2px 0" }} />}</span>
              </span>
            </td>); })}
        </tr>); })}</tbody>
    </table>
  );
}
