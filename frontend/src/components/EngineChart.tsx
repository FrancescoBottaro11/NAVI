"use client";

import { contours } from "d3-contour";
import { useMemo, useState } from "react";
import { num, signed } from "@/lib/format";
import type { Chart, Optimization } from "@/lib/types";
import { Tooltip, decimalsOf, ticks, useWidth } from "./Charts";
import { Choices } from "./Primitives";

/* The engine chart. Consumption is drawn like a depth chart: the deeper the blue, the less fuel is burned. Hatched areas are beyond the engine limits. */
const DEPTHS = 7;

type Box = { x: number; y: number; w: number; h: number };
const overlaps = (a: Box, b: Box) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** The middle of the largest forbidden area, or nothing if it is too small to carry a label. */
function forbidden(safety: number[][], X: (i: number) => number, Y: (j: number) => number) {
  const ny = safety.length, nx = safety[0].length, seen = new Set<number>();
  let best: [number, number][] = [];
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    if (seen.has(j * nx + i) || safety[j][i] >= 0.5) continue;
    const cells: [number, number][] = [], todo: [number, number][] = [[i, j]];
    seen.add(j * nx + i);
    while (todo.length) {
      const [a, b] = todo.pop()!; cells.push([a, b]);
      for (const [u, v] of [[a + 1, b], [a - 1, b], [a, b + 1], [a, b - 1]]) if (u >= 0 && v >= 0 && u < nx && v < ny && !seen.has(v * nx + u) && safety[v][u] < 0.5) { seen.add(v * nx + u); todo.push([u, v]); }
    }
    if (cells.length > best.length) best = cells;
  }
  if (!best.length) return null;
  const xs = best.map(([i]) => X(i)), ys = best.map(([, j]) => Y(j));
  if (Math.max(...xs) - Math.min(...xs) < 90 || Math.max(...ys) - Math.min(...ys) < 30) return null;
  // The cell of the area nearest to its centre of mass, so the label stays inside even if the area is bent
  const cx = xs.reduce((a, b) => a + b, 0) / xs.length, cy = ys.reduce((a, b) => a + b, 0) / ys.length;
  let at = 0; for (let k = 1; k < best.length; k++) if (Math.hypot(xs[k] - cx, ys[k] - cy) < Math.hypot(xs[at] - cx, ys[at] - cy)) at = k;
  return { x: xs[at], y: ys[at] };
}

export function EngineChart({ o, height: maxHeight = 460 }: { o: Optimization; height?: number }) {
  const c = o.chart;
  if (!c || !c.x?.length) return null;
  return c.y?.length ? <Chart2D o={o} c={c} maxHeight={maxHeight} /> : <Chart1D o={o} c={c} />;
}

function Chart2D({ o, c, maxHeight }: { o: Optimization; c: Chart; maxHeight: number }) {
  const [ref, w] = useWidth(640);
  const [hover, setHover] = useState<{ x: number; y: number; px: number } | null>(null);
  const [view, setView] = useState<"sfoc" | "uncertainty">("sfoc"), [step, setStep] = useState<number | null>(null);
  const sigma = c.uncertainty as number[][] | undefined;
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
  const spread = useMemo(() => {
    if (!sigma) return [];
    const g = sigma.flat(), lo = Math.min(...g), hi = Math.max(...g), cn = contours().size([nx, ny]).smooth(true);
    return Array.from({ length: 5 }, (_, i) => cn.contour(g, lo + ((hi - lo) * (i + 0.5)) / 5).coordinates.map((p) => p.map((r) => "M" + r.map(([u, v]) => `${(m.s + ((u - 0.5) / (nx - 1)) * W).toFixed(1)} ${(m.a + (1 - (v - 0.5) / (ny - 1)) * H).toFixed(1)}`).join("L") + "Z").join("")).join(""));
  }, [sigma, nx, ny, W, H]); // eslint-disable-line react-hooks/exhaustive-deps
  const points = o.trials.map((p, i) => ({ ...p, i, px: X(p.x[ax]), py: Y(p.x[ay]) }));
  const track = points.map((p, i) => `${i ? "L" : "M"}${p.px.toFixed(1)} ${p.py.toFixed(1)}`).join(""), length = points.reduce((s, p, i) => (i ? s + Math.hypot(p.px - points[i - 1].px, p.py - points[i - 1].py) : 0), 0);
  const px = X(o.recommended[ax]), py = Y(o.recommended[ay]), start = points[0];
  const read = (vx: number, vy: number) => { const i = Math.round(((vx - x0) / (x1 - x0)) * (nx - 1)), j = Math.round(((vy - y0) / (y1 - y0)) * (ny - 1)); return { g: (c.sfoc as number[][])[j]?.[i], s: (c.confidence as number[][])[j]?.[i], u: sigma?.[j]?.[i] }; };
  const inspected = step === null ? null : points[step];
  const at = hover ?? (inspected ? { x: inspected.x[ax], y: inspected.x[ay], px: inspected.px } : null);
  const v = at && read(at.x, at.y), base = o.trials[0]?.sfoc;
  const chance = (p: number) => (p < 0.01 ? "under 1%" : p > 0.99 ? "over 99%" : `${num(p * 100)}%`);
  // Labels are placed one by one where they cover nothing already there; the others stay readable by pointing or with the keyboard
  const middle = forbidden(c.confidence as number[][], (i) => X(c.x[i]), (j) => Y(c.y![j]));
  const limit = middle && { x: Math.min(Math.max(middle.x, m.s + 45), w - m.d - 40), y: Math.min(Math.max(middle.y, m.a + 20), height - m.b - 10) };
  const taken: Box[] = [];
  if (o.changes) taken.push({ x: px - 15, y: py - 15, w: 30, h: 30 });
  if (start) taken.push({ x: start.px - 8, y: start.py - 8, w: 16, h: 16 });
  const limitShown = limit && !taken.some((t) => overlaps(t, { x: limit.x - 55, y: limit.y - 15, w: 110, h: 22 })) ? limit : null;
  if (limitShown) taken.push({ x: limitShown.x - 55, y: limitShown.y - 15, w: 110, h: 22 });
  const labels = points.flatMap((p) => {
    const spot = [[6, -24], [-52, -24], [6, 6], [-52, 6]].map(([dx, dy]) => ({ x: p.px + dx, y: p.py + dy, w: 46, h: 19 }))
      .find((q) => q.x > m.s && q.x + q.w < w - m.d && q.y > m.a && q.y + q.h < height - m.b && !taken.some((t) => overlaps(t, q)));
    if (!spot) return [];
    taken.push(spot);
    return [{ ...p, lx: spot.x + spot.w / 2, ly: spot.y + 14 }];
  });
  return (
    <figure>
      {sigma && <div className="mb-3"><Choices label="Chart layer" items={[{ id: "sfoc", name: "Consumption" }, { id: "uncertainty", name: "Uncertainty map" }]} value={view} onChange={setView} /></div>}
      <div>
        <div ref={ref} className="relative" onPointerLeave={() => setHover(null)}>
          <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} role="img" tabIndex={0} aria-label={`Engine chart of ${o.vessel}: consumption against ${lx.name.toLowerCase()} and ${ly.name.toLowerCase()}. Use the arrow keys to read the trials.`} className="engine-chart block"
            onKeyDown={(e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); setStep((k) => (k === null ? 0 : Math.min(points.length - 1, Math.max(0, k + (e.key === "ArrowLeft" ? -1 : 1))))); } }} onBlur={() => setStep(null)}
            onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), qx = ((e.clientX - r.left) / r.width) * w, qy = ((e.clientY - r.top) / r.height) * height; setHover(qx < m.s || qx > w - m.d || qy < m.a || qy > height - m.b ? null : { x: x0 + ((qx - m.s) / W) * (x1 - x0), y: y0 + (1 - (qy - m.a) / H) * (y1 - y0), px: qx }); }}>
            <defs>
              <clipPath id={`field-${o.id}`}><rect x={m.s} y={m.a} width={W} height={H} /></clipPath>
              <pattern id={`dots-${o.id}`} width="9" height="9" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="0.8" fill="var(--forbidden-line)" /><circle cx="6.5" cy="6.5" r="0.8" fill="var(--forbidden-line)" /></pattern>
              <pattern id={`hatch-${o.id}`} width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0v7" stroke="var(--forbidden-line)" strokeWidth="1.1" opacity="0.55" /></pattern>
            </defs>
            <g clipPath={`url(#field-${o.id})`}>
              <rect x={m.s} y={m.a} width={W} height={H} fill="var(--sheet)" />
              {view === "sfoc" ? bands.map((d, i) => <path key={i} d={d} fill="var(--data)" fillOpacity={0.115} stroke="var(--data)" strokeOpacity={0.45} strokeWidth="0.8" />) : spread.map((d, i) => <path key={i} d={d} fill="var(--muted)" fillOpacity={0.14} stroke="var(--muted)" strokeOpacity={0.5} strokeWidth="0.8" />)}
              <path d={shoal} fill={`url(#dots-${o.id})`} opacity="0.8" />
              <path d={land} fill="var(--forbidden)" /><path d={land} fill={`url(#hatch-${o.id})`} stroke="var(--ink)" strokeWidth="1.8" />
              {limitShown && <text x={limitShown.x} y={limitShown.y} textAnchor="middle" className="beyond-label chart-text fill-ink font-semibold" stroke="var(--forbidden)" strokeWidth="5" paintOrder="stroke">beyond limits</text>}
              <path d={track} fill="none" stroke="var(--magenta)" strokeWidth="1.6" strokeDasharray={length} style={{ ["--length" as string]: length, animation: "track 1.8s ease-out both" }} opacity="0.75" />
              {labels.map((p) => <text key={p.i} x={p.lx} y={p.ly} textAnchor="middle" className="trial-label chart-text fill-ink" stroke="var(--sheet)" strokeWidth="3" paintOrder="stroke" strokeOpacity="0.75">{num(p.sfoc, 1)}</text>)}
            </g>
            {points.map((p) => <circle key={p.i} cx={p.px} cy={p.py} r="3.2" fill={p.ok ? "var(--magenta)" : "var(--sheet)"} stroke="var(--magenta)" strokeWidth="1.4" />)}
            {start && <circle cx={start.px} cy={start.py} r="7" fill="none" stroke="var(--ink)" strokeWidth="1.8" />}
            {inspected && <circle cx={inspected.px} cy={inspected.py} r="8" fill="none" stroke="var(--magenta)" strokeWidth="2" />}
            {o.changes && <g className="anchor" style={{ animation: "land-in .4s 1.5s ease-out both", transformOrigin: `${px}px ${py}px` }}>
              <circle cx={px} cy={py} r="13" fill="var(--magenta)" stroke="var(--sheet)" strokeWidth="2" />
              <path d={`M${px} ${py - 6}v12M${px - 6} ${py + 1}a6 6 0 0 0 12 0M${px - 3} ${py - 3}h6`} stroke="var(--on-magenta)" strokeWidth="1.7" fill="none" strokeLinecap="round" />
            </g>}
            <rect x={m.s} y={m.a} width={W} height={H} fill="none" stroke="var(--ink)" />
            {ticks(x0, x1, w < 460 ? 4 : 7).map((t) => <g key={t}><path d={`M${X(t)} ${height - m.b}v5`} stroke="var(--ink)" /><text x={X(t)} y={height - m.b + 17} textAnchor="middle" className="fill-muted chart-text">{signed(t)}</text></g>)}
            {ticks(y0, y1, 5).map((t) => <g key={t}><path d={`M${m.s} ${Y(t)}h-5`} stroke="var(--ink)" /><text x={m.s - 8} y={Y(t) + 4} textAnchor="end" className="fill-muted chart-text">{signed(t, decimalsOf(ticks(y0, y1, 5)))}</text></g>)}
            <text x={m.s + W / 2} y={height - 5} textAnchor="middle" className="fill-ink chart-text font-medium">{lx.name} ({lx.unit})</text>
            <text transform={`translate(11 ${m.a + H / 2}) rotate(-90)`} textAnchor="middle" className="fill-ink chart-text font-medium">{ly.name}{ly.unit ? ` (${ly.unit})` : ""}</text>
          </svg>
          <span className="sr-only" aria-live="polite">{inspected ? `Trial ${inspected.i || "now"}: ${num(inspected.sfoc, 2)} grams per kilowatt hour, limits ${inspected.ok ? "respected" : "exceeded"}` : ""}</span>
          {at && v?.g !== undefined && <Tooltip x={at.px} w={w} title={`${signed(at.x, 1)} ${lx.unit} · ${signed(at.y, 1)} ${ly.unit}`} rows={[...(inspected && !hover ? [{ name: `trial ${inspected.i || "now"}, g/kWh`, value: num(inspected.sfoc, 2) }] : []), { name: v.u !== undefined ? `g/kWh compared with now (95% ±${num(1.96 * v.u, 1)})` : "g/kWh compared with now", value: signed(v.g - base, 1) }, ...(v.u !== undefined ? [{ name: "g/kWh, cautious end of the range", value: signed(v.g + 1.96 * v.u - base, 1) }] : []), { name: "model estimate of staying within limits", value: chance(v.s) }]} />}
        </div>
      </div>
      <Legend layer={view} />
      <Trials o={o} />
    </figure>
  );
}

function Legend({ line = false, layer = "sfoc" }: { line?: boolean; layer?: "sfoc" | "uncertainty" }) {
  return (
    <figcaption className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 text-[0.8125rem] text-muted">
      {!line && <span className="flex items-center gap-1.5"><span className="flex" aria-hidden="true">{[0.15, 0.4, 0.7].map((a) => <span key={a} className="h-3 w-3.5" style={{ background: layer === "sfoc" ? "var(--data)" : "var(--muted)", opacity: a }} />)}</span>{layer === "sfoc" ? "Deeper blue means less fuel" : "Darker means less certain"}</span>}
      {line && <span className="flex items-center gap-1.5"><span aria-hidden="true" className="h-3 w-5" style={{ background: "var(--data)", opacity: 0.25 }} />95% range</span>}
      <span className="flex items-center gap-1.5"><span className="h-3 w-5 border border-ink" style={{ background: "repeating-linear-gradient(135deg, var(--forbidden-line) 0 1px, var(--forbidden) 1px 4px)" }} />Beyond the engine limits</span>
      <span className="flex items-center gap-1.5"><svg width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="5.5" fill="none" stroke="var(--ink)" strokeWidth="1.8" /></svg>Where you are now</span>
      <span className="flex items-center gap-1.5"><svg width="22" height="10" aria-hidden="true"><path d="M2 5h18" stroke="var(--magenta)" strokeWidth="1.6" /><circle cx="11" cy="5" r="3" fill="var(--magenta)" /></svg>NAVI&apos;s trials</span>
      <span className="flex items-center gap-1.5"><svg width="14" height="14" aria-hidden="true"><circle cx="7" cy="7" r="7" fill="var(--magenta)" /></svg>Advice</span>
    </figcaption>
  );
}
function Trials({ o }: { o: Optimization }) {
  const k = Object.keys(o.baseline);
  return (
    <details className="mt-2 text-[0.875rem]"><summary className="toggle text-muted hover:text-ink">See the {o.trials.length} {o.trials.length === 1 ? "trial" : "trials"}</summary>
      <div className="mt-1 overflow-x-auto"><table className="data-table"><thead><tr><th>Trial</th>{k.map((c) => <th key={c} className="num">{o.adjustments.find((r) => r.key === c)?.name}</th>)}<th className="num">SFOC (g/kWh)</th><th>Limits</th></tr></thead>
        <tbody>{o.trials.map((p, i) => <tr key={i}><td>{i ? i : "Now"}</td>{k.map((c) => <td key={c} className="num">{signed(p.x[c], 1)}</td>)}<td className="num">{num(p.sfoc, 2)}</td><td>{p.ok ? "respected" : "exceeded"}</td></tr>)}</tbody></table></div>
    </details>
  );
}

/** Engines with a single setting (mechanical VIT): the chart becomes a profile of the seabed. */
function Chart1D({ o, c }: { o: Optimization; c: Chart }) {
  const [ref, w] = useWidth(640);
  const [step, setStep] = useState<number | null>(null);
  const height = 280, m = { s: 52, d: 14, a: 14, b: 40 }, k = c.axes[0], r = o.adjustments.find((q) => q.key === k)!, f = c.sfoc as number[], s = c.confidence as number[];
  const x0 = c.x[0], x1 = c.x[c.x.length - 1], u = (c.uncertainty as number[] | undefined) ?? [], band = u.length ? [...f.map((v, i) => v + 1.96 * u[i]), ...f.map((v, i) => v - 1.96 * u[i])] : [], all = [...f, ...band, ...o.trials.map((p) => p.sfoc)], lo = Math.min(...all) - 0.4, hi = Math.max(...all) + 0.2;
  const X = (v: number) => m.s + ((v - x0) / (x1 - x0)) * (w - m.s - m.d), Y = (v: number) => m.a + (1 - (v - lo) / (hi - lo)) * (height - m.a - m.b);
  const first = s.findIndex((v) => v < 0.5), line = f.map((v, i) => `${i ? "L" : "M"}${X(c.x[i]).toFixed(1)} ${Y(v).toFixed(1)}`).join(""), px = X(o.recommended[k]);
  const yc = Y(f[Math.round(((o.recommended[k] - x0) / (x1 - x0)) * (f.length - 1))]);
  return (
    <figure>
      <div><div ref={ref}>
        <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} role="img" tabIndex={0} aria-label={`Engine chart of ${o.vessel}: consumption against ${r.name.toLowerCase()}. Use the arrow keys to read the trials.`} className="engine-chart block"
          onKeyDown={(e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); setStep((q) => (q === null ? 0 : Math.min(o.trials.length - 1, Math.max(0, q + (e.key === "ArrowLeft" ? -1 : 1))))); } }} onBlur={() => setStep(null)}>
          <path d={`${line}L${X(x1)} ${m.a}L${X(x0)} ${m.a}Z`} fill="var(--data)" opacity="0.08" />
          {first > 0 && <rect x={X(c.x[first])} y={m.a} width={X(x1) - X(c.x[first])} height={height - m.a - m.b} fill="var(--forbidden)" stroke="var(--ink)" />}
          {u.length > 0 && <path className="ci-band" d={`${f.map((v, i) => `${i ? "L" : "M"}${X(c.x[i]).toFixed(1)} ${Y(v + 1.96 * u[i]).toFixed(1)}`).join("")}${f.map((v, i) => `L${X(c.x[i]).toFixed(1)} ${Y(v - 1.96 * u[i]).toFixed(1)}`).reverse().join("")}Z`} fill="var(--data)" fillOpacity="0.22" />}
          <path d={line} fill="none" stroke="var(--data)" strokeWidth="2" />
          {step !== null && <circle cx={X(o.trials[step].x[k])} cy={Y(o.trials[step].sfoc)} r="9" fill="none" stroke="var(--magenta)" strokeWidth="2" />}
          {o.trials.map((p, i) => <circle key={i} cx={X(p.x[k])} cy={Y(p.sfoc)} r="4" fill={p.ok ? "var(--magenta)" : "var(--sheet)"} stroke="var(--magenta)" strokeWidth="1.5" />)}
          <circle cx={X(o.baseline[k] ?? 0)} cy={Y(o.trials[0].sfoc)} r="8" fill="none" stroke="var(--ink)" strokeWidth="1.8" />
          {o.changes && <g><circle cx={px} cy={yc} r="13" fill="var(--magenta)" stroke="var(--sheet)" strokeWidth="2" /><path d={`M${px} ${yc - 6}v12M${px - 6} ${yc + 1}a6 6 0 0 0 12 0M${px - 3} ${yc - 3}h6`} stroke="var(--on-magenta)" strokeWidth="1.7" fill="none" strokeLinecap="round" /></g>}
          <rect x={m.s} y={m.a} width={w - m.s - m.d} height={height - m.a - m.b} fill="none" stroke="var(--ink)" />
          {ticks(x0, x1, 6).map((t) => <text key={t} x={X(t)} y={height - m.b + 17} textAnchor="middle" className="fill-muted chart-text">{signed(t)}</text>)}
          {ticks(lo, hi, 4).map((t) => <text key={t} x={m.s - 7} y={Y(t) + 4} textAnchor="end" className="fill-muted chart-text">{num(t, 1)}</text>)}
          <text x={m.s + (w - m.s - m.d) / 2} y={height - 5} textAnchor="middle" className="fill-ink chart-text font-medium">{r.name} ({r.unit})</text>
          <text transform={`translate(11 ${m.a + (height - m.a - m.b) / 2}) rotate(-90)`} textAnchor="middle" className="fill-ink chart-text font-medium">SFOC (g/kWh)</text>
        </svg>
        <p className="min-h-5 text-[0.875rem] text-muted" aria-live="polite">{step !== null ? `Trial ${step || "now"}: ${signed(o.trials[step].x[k], 1)} ${r.unit}, ${num(o.trials[step].sfoc, 2)} g/kWh, limits ${o.trials[step].ok ? "respected" : "exceeded"}` : ""}</p>
      </div></div>
      <Legend line /><Trials o={o} />
    </figure>
  );
}
