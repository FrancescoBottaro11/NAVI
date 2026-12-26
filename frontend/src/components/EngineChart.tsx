"use client";

import { contours } from "d3-contour";
import { useMemo, useState } from "react";
import { num, signed } from "@/lib/format";
import type { Chart, Optimization } from "@/lib/types";
import { Tooltip, decimalsOf, ticks, useWidth } from "./Charts";

/* The engine chart. Consumption is drawn like a seabed: the bluer the water, the less fuel is burned. Areas beyond the limits are land. */
const DEPTHS = 7;

export function EngineChart({ o, height: maxHeight = 460 }: { o: Optimization; height?: number }) {
  const c = o.chart;
  if (!c || !c.x?.length) return null;
  return c.y?.length ? <Chart2D o={o} c={c} maxHeight={maxHeight} /> : <Chart1D o={o} c={c} />;
}

function Chart2D({ o, c, maxHeight }: { o: Optimization; c: Chart; maxHeight: number }) {
  const [ref, w] = useWidth(640);
  const [hover, setHover] = useState<{ x: number; y: number; px: number } | null>(null);
  const height = Math.round(Math.min(maxHeight, Math.max(270, w * 0.62))), m = { s: 46, d: 10, a: 10, b: 40 };
  const nx = c.x.length, ny = c.y!.length, [ax, ay] = c.axes;
  const lx = o.adjustments.find((r) => r.key === ax)!, ly = o.adjustments.find((r) => r.key === ay)!;
  const x0 = c.x[0], x1 = c.x[nx - 1], y0 = c.y![0], y1 = c.y![ny - 1], W = w - m.s - m.d, H = height - m.a - m.b;
  const X = (v: number) => m.s + ((v - x0) / (x1 - x0)) * W, Y = (v: number) => m.a + (1 - (v - y0) / (y1 - y0)) * H;
  const { bands, land, shoal } = useMemo(() => {
    const g = (c.sfoc as number[][]).flat(), s = (c.confidence as number[][]).flat(), ord = [...g].sort((a, b) => a - b), lo = ord[0], hi = ord[Math.floor(ord.length * 0.82)];
    const d = (cc: { coordinates: number[][][][] }) => cc.coordinates.map((p) => p.map((r) => "M" + r.map(([u, v]) => `${(m.s + ((u - 0.5) / (nx - 1)) * W).toFixed(1)} ${(m.a + (1 - (v - 0.5) / (ny - 1)) * H).toFixed(1)}`).join("L") + "Z").join("")).join("");
    const cn = contours().size([nx, ny]).smooth(true);
    // The more fuel is saved, the deeper the water: bands are drawn from the shallows to the deep
    const neg = g.map((v) => -v);
    return {
      bands: Array.from({ length: DEPTHS }, (_, i) => d(cn.contour(neg, -(hi - ((hi - lo) * (i + 0.4)) / DEPTHS)))),
      land: d(cn.contour(s.map((v) => 1 - v), 0.5)), shoal: d(cn.contour(s.map((v) => 1 - v), 0.1)),
    };
  }, [c, nx, ny, W, H]); // eslint-disable-line react-hooks/exhaustive-deps
  const points = o.trials.map((p, i) => ({ ...p, i, px: X(p.x[ax]), py: Y(p.x[ay]) }));
  const track = points.map((p, i) => `${i ? "L" : "M"}${p.px.toFixed(1)} ${p.py.toFixed(1)}`).join(""), length = points.reduce((s, p, i) => (i ? s + Math.hypot(p.px - points[i - 1].px, p.py - points[i - 1].py) : 0), 0);
  const px = X(o.recommended[ax]), py = Y(o.recommended[ay]), start = points[0];
  const read = (vx: number, vy: number) => { const i = Math.round(((vx - x0) / (x1 - x0)) * (nx - 1)), j = Math.round(((vy - y0) / (y1 - y0)) * (ny - 1)); return { g: (c.sfoc as number[][])[j]?.[i], s: (c.confidence as number[][])[j]?.[i] }; };
  const v = hover && read(hover.x, hover.y), base = o.trials[0]?.sfoc;
  const labelled = points.filter((p, i) => !points.slice(0, i).some((q) => Math.hypot(q.px - p.px, q.py - p.py) < 26) && Math.hypot(px - p.px, py - p.py) > 30);
  return (
    <figure>
      <div className="chart-frame">
        <div ref={ref} className="relative" onPointerLeave={() => setHover(null)}>
          <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} role="img" aria-label={`Engine chart of ${o.vessel}: consumption against ${lx.name.toLowerCase()} and ${ly.name.toLowerCase()}`} className="block"
            onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), qx = ((e.clientX - r.left) / r.width) * w, qy = ((e.clientY - r.top) / r.height) * height; setHover(qx < m.s || qx > w - m.d || qy < m.a || qy > height - m.b ? null : { x: x0 + ((qx - m.s) / W) * (x1 - x0), y: y0 + (1 - (qy - m.a) / H) * (y1 - y0), px: qx }); }}>
            <defs>
              <clipPath id={`field-${o.id}`}><rect x={m.s} y={m.a} width={W} height={H} /></clipPath>
              <pattern id={`dots-${o.id}`} width="9" height="9" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="0.9" fill="var(--land-border)" /><circle cx="6.5" cy="6.5" r="0.9" fill="var(--land-border)" /></pattern>
            </defs>
            <g clipPath={`url(#field-${o.id})`}>
              <rect x={m.s} y={m.a} width={W} height={H} fill="var(--sheet)" />
              {bands.map((d, i) => <path key={i} d={d} fill="var(--blue)" fillOpacity={0.115} stroke="var(--blue)" strokeOpacity={0.45} strokeWidth="0.8" />)}
              <path d={shoal} fill="var(--land)" fillOpacity="0.45" /><path d={shoal} fill={`url(#dots-${o.id})`} opacity="0.7" />
              <path d={land} fill="var(--land)" stroke="var(--land-border)" strokeWidth="1.5" />
              <text x={w - m.d - 14} y={m.a + H * 0.22} textAnchor="end" className="sea-name fill-ink text-[17px]" opacity="0.75">beyond limits</text>
              <path d={track} fill="none" stroke="var(--magenta)" strokeWidth="1.6" strokeDasharray={length} style={{ ["--length" as string]: length, animation: "track 1.8s ease-out both" }} opacity="0.75" />
              {labelled.map((p) => { const [a, b] = num(p.sfoc, 1).split("."); return <text key={p.i} x={p.px + 6} y={p.py - 6} className="sea-name fill-ink text-[14px]" stroke="var(--sheet)" strokeWidth="3" paintOrder="stroke" strokeOpacity="0.6">{a}<tspan dy="3" className="text-[10px]">{b}</tspan></text>; })}
            </g>
            {points.map((p) => <circle key={p.i} cx={p.px} cy={p.py} r="3.2" fill={p.ok ? "var(--magenta)" : "var(--sheet)"} stroke="var(--magenta)" strokeWidth="1.4" />)}
            {start && <circle cx={start.px} cy={start.py} r="7" fill="none" stroke="var(--ink)" strokeWidth="1.8" />}
            {o.changes && <g style={{ animation: "land-in .4s 1.5s ease-out both", transformOrigin: `${px}px ${py}px` }}>
              <circle cx={px} cy={py} r="13" fill="var(--magenta)" stroke="var(--sheet)" strokeWidth="2" />
              <path d={`M${px} ${py - 6}v12M${px - 6} ${py + 1}a6 6 0 0 0 12 0M${px - 3} ${py - 3}h6`} stroke="var(--on-magenta)" strokeWidth="1.7" fill="none" strokeLinecap="round" />
            </g>}
            <rect x={m.s} y={m.a} width={W} height={H} fill="none" stroke="var(--ink)" />
            {ticks(x0, x1, w < 460 ? 4 : 7).map((t) => <g key={t}><path d={`M${X(t)} ${height - m.b}v5`} stroke="var(--ink)" /><text x={X(t)} y={height - m.b + 17} textAnchor="middle" className="fill-muted font-narrow text-[13px]">{signed(t)}</text></g>)}
            {ticks(y0, y1, 5).map((t) => <g key={t}><path d={`M${m.s} ${Y(t)}h-5`} stroke="var(--ink)" /><text x={m.s - 8} y={Y(t) + 4} textAnchor="end" className="fill-muted font-narrow text-[13px]">{signed(t, decimalsOf(ticks(y0, y1, 5)))}</text></g>)}
            <text x={m.s + W / 2} y={height - 5} textAnchor="middle" className="fill-ink font-narrow text-[13px] font-medium">{lx.name} ({lx.unit})</text>
            <text transform={`translate(11 ${m.a + H / 2}) rotate(-90)`} textAnchor="middle" className="fill-ink font-narrow text-[13px] font-medium">{ly.name}{ly.unit ? ` (${ly.unit})` : ""}</text>
          </svg>
          {hover && v?.g !== undefined && <Tooltip x={hover.px} w={w} title={`${signed(hover.x, 1)} ${lx.unit} · ${signed(hover.y, 1)} ${ly.unit}`} rows={[{ name: "g/kWh compared with now", value: signed(v.g - base, 1) }, { name: "model confidence of staying within limits", value: v.s < 0.01 ? "under 1%" : v.s > 0.99 ? "over 99%" : `${num(v.s * 100)}%` }]} />}
        </div>
      </div>
      <Legend />
      <Trials o={o} />
    </figure>
  );
}

function Legend({ line = false }: { line?: boolean }) {
  return (
    <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 font-narrow text-[0.875rem] text-muted">
      {!line && <span className="flex items-center gap-1.5"><span className="flex">{[0.15, 0.4, 0.7].map((a) => <span key={a} className="h-3 w-3.5" style={{ background: "var(--blue)", opacity: a }} />)}</span>Bluer means less fuel</span>}
      <span className="flex items-center gap-1.5"><span className="h-3 w-5 border border-land-border bg-land" />Beyond the engine limits</span>
      <span className="flex items-center gap-1.5"><svg width="14" height="14"><circle cx="7" cy="7" r="5.5" fill="none" stroke="var(--ink)" strokeWidth="1.8" /></svg>Where you are now</span>
      <span className="flex items-center gap-1.5"><svg width="22" height="10"><path d="M2 5h18" stroke="var(--magenta)" strokeWidth="1.6" /><circle cx="11" cy="5" r="3" fill="var(--magenta)" /></svg>NAVI&apos;s trials</span>
      <span className="flex items-center gap-1.5"><svg width="14" height="14"><circle cx="7" cy="7" r="7" fill="var(--magenta)" /></svg>Advice</span>
    </figcaption>
  );
}
function Trials({ o }: { o: Optimization }) {
  const k = Object.keys(o.baseline);
  return (
    <details className="mt-2 text-[0.875rem]"><summary className="w-fit cursor-pointer text-muted hover:text-ink">See the {o.trials.length} {o.trials.length === 1 ? "trial" : "trials"}</summary>
      <div className="mt-1 overflow-x-auto"><table className="data-table"><thead><tr><th>Trial</th>{k.map((c) => <th key={c} className="num">{o.adjustments.find((r) => r.key === c)?.name}</th>)}<th className="num">SFOC (g/kWh)</th><th>Limits</th></tr></thead>
        <tbody>{o.trials.map((p, i) => <tr key={i}><td>{i ? i : "Now"}</td>{k.map((c) => <td key={c} className="num">{signed(p.x[c], 1)}</td>)}<td className="num">{num(p.sfoc, 2)}</td><td>{p.ok ? "respected" : "exceeded"}</td></tr>)}</tbody></table></div>
    </details>
  );
}

/** Engines with a single setting (mechanical VIT): the chart becomes a profile of the seabed. */
function Chart1D({ o, c }: { o: Optimization; c: Chart }) {
  const [ref, w] = useWidth(640);
  const height = 280, m = { s: 52, d: 14, a: 14, b: 40 }, k = c.axes[0], r = o.adjustments.find((q) => q.key === k)!, f = c.sfoc as number[], s = c.confidence as number[];
  const x0 = c.x[0], x1 = c.x[c.x.length - 1], all = [...f, ...o.trials.map((p) => p.sfoc)], lo = Math.min(...all) - 0.4, hi = Math.max(...all) + 0.2;
  const X = (v: number) => m.s + ((v - x0) / (x1 - x0)) * (w - m.s - m.d), Y = (v: number) => m.a + (1 - (v - lo) / (hi - lo)) * (height - m.a - m.b);
  const first = s.findIndex((v) => v < 0.5), line = f.map((v, i) => `${i ? "L" : "M"}${X(c.x[i]).toFixed(1)} ${Y(v).toFixed(1)}`).join(""), px = X(o.recommended[k]);
  const yc = Y(f[Math.round(((o.recommended[k] - x0) / (x1 - x0)) * (f.length - 1))]);
  return (
    <figure>
      <div className="chart-frame"><div ref={ref}>
        <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} role="img" aria-label={`Engine chart of ${o.vessel}: consumption against ${r.name.toLowerCase()}`} className="block">
          <path d={`${line}L${X(x1)} ${m.a}L${X(x0)} ${m.a}Z`} fill="var(--water)" opacity="0.7" />
          {first > 0 && <rect x={X(c.x[first])} y={m.a} width={X(x1) - X(c.x[first])} height={height - m.a - m.b} fill="var(--land)" stroke="var(--land-border)" />}
          <path d={line} fill="none" stroke="var(--blue)" strokeWidth="2" />
          {o.trials.map((p, i) => <circle key={i} cx={X(p.x[k])} cy={Y(p.sfoc)} r="4" fill={p.ok ? "var(--magenta)" : "var(--sheet)"} stroke="var(--magenta)" strokeWidth="1.5" />)}
          <circle cx={X(o.baseline[k] ?? 0)} cy={Y(o.trials[0].sfoc)} r="8" fill="none" stroke="var(--ink)" strokeWidth="1.8" />
          {o.changes && <g><circle cx={px} cy={yc} r="13" fill="var(--magenta)" stroke="var(--sheet)" strokeWidth="2" /><path d={`M${px} ${yc - 6}v12M${px - 6} ${yc + 1}a6 6 0 0 0 12 0M${px - 3} ${yc - 3}h6`} stroke="var(--on-magenta)" strokeWidth="1.7" fill="none" strokeLinecap="round" /></g>}
          <rect x={m.s} y={m.a} width={w - m.s - m.d} height={height - m.a - m.b} fill="none" stroke="var(--ink)" />
          {ticks(x0, x1, 6).map((t) => <text key={t} x={X(t)} y={height - m.b + 17} textAnchor="middle" className="fill-muted font-narrow text-[13px]">{signed(t)}</text>)}
          {ticks(lo, hi, 4).map((t) => <text key={t} x={m.s - 7} y={Y(t) + 4} textAnchor="end" className="fill-muted font-narrow text-[13px]">{num(t, 1)}</text>)}
          <text x={m.s + (w - m.s - m.d) / 2} y={height - 5} textAnchor="middle" className="fill-ink font-narrow text-[13px] font-medium">{r.name} ({r.unit})</text>
          <text transform={`translate(11 ${m.a + (height - m.a - m.b) / 2}) rotate(-90)`} textAnchor="middle" className="fill-ink font-narrow text-[13px] font-medium">SFOC (g/kWh)</text>
        </svg></div></div>
      <Legend line /><Trials o={o} />
    </figure>
  );
}
