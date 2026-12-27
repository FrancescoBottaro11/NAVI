"use client";

import { geoGraticule, geoInterpolate, geoMercator, geoPath, geoDistance } from "d3-geo";
import type { FeatureCollection } from "geojson";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { feature } from "topojson-client";
import land from "world-atlas/land-110m.json";
import { num, usd } from "@/lib/format";
import type { Vessel } from "@/lib/types";
import { useWidth } from "./Charts";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const LAND = feature(land as any, (land as any).objects.land) as unknown as FeatureCollection;
const OCEANS: [string, number, number][] = [["Atlantic Ocean", -38, 26], ["Indian Ocean", 62, -28], ["Pacific Ocean", 150, 21]];

function position(route: [number, number][], q: number): [number, number] {
  const d = route.slice(1).map((p, i) => geoDistance(route[i], p)); let s = d.reduce((a, b) => a + b, 0) * q;
  for (let i = 0; i < d.length; i++) { if (s <= d[i]) return geoInterpolate(route[i], route[i + 1])(d[i] ? s / d[i] : 0); s -= d[i]; }
  return route[route.length - 1];
}

export function FleetMap({ vessels }: { vessels: Vessel[] }) {
  const [ref, w] = useWidth(960), router = useRouter(), [hover, setHover] = useState<string | null>(null);
  const height = Math.round(Math.max(190, Math.min(470, w * 0.44)));
  const routed = useMemo(() => vessels.filter((n) => (n.route?.length ?? 0) > 1), [vessels]);
  const { sea, grid, routes, P } = useMemo(() => {
    const p = geoMercator().fitExtent([[-w * 0.02, 4], [w * 1.02, height - 4]], { type: "MultiPoint", coordinates: [[-128, 61], [172, -46]] });
    const g = geoPath(p); return { sea: g(LAND) ?? "", grid: g(geoGraticule().step([20, 20])()) ?? "", routes: routed.map((n) => g({ type: "LineString", coordinates: n.route! }) ?? ""), P: p };
  }, [w, height, routed]);
  const marks = routed.map((n) => { const [x, y] = P(position(n.route!, n.progress ?? 0.5))!; return { n, x, y }; });
  // Labels that are close move apart vertically
  const labels = [...marks].sort((a, b) => a.y - b.y).reduce<{ id: string; x: number; y: number }[]>((f, s) => { let y = s.y; for (const e of f) if (Math.abs(e.x - s.x) < (w < 560 ? 80 : 125) && y - e.y < (w < 560 ? 13 : 20)) y = e.y + (w < 560 ? 13 : 20); return [...f, { id: s.n.id, x: s.x, y }]; }, []);
  const s = marks.find((q) => q.n.id === hover);
  const compact = w < 560;
  return (
    <div className="sheet overflow-hidden"><div ref={ref} className="relative overflow-hidden" onPointerLeave={() => setHover(null)}>
      <svg width="100%" height={height} viewBox={`0 0 ${w} ${height}`} className="block" role="group" aria-label="Map of the vessels">
        <rect width={w} height={height} fill="var(--sheet)" />
        <g fill="none" stroke="var(--tint)" strokeLinejoin="round"><path d={sea} strokeWidth="26" opacity="0.35" /><path d={sea} strokeWidth="13" opacity="0.6" /><path d={sea} strokeWidth="5" /></g>
        <path d={grid} fill="none" stroke="var(--rule)" strokeWidth="0.7" />
        <path d={sea} fill="var(--landmass)" stroke="var(--landmass-line)" strokeWidth="0.9" />
        {!compact && OCEANS.map(([t, lo, la], i) => { const q = P([lo, la])!; return <text key={i} x={q[0]} y={q[1]} textAnchor="middle" className="ocean chart-text fill-muted" letterSpacing="0.06em" opacity="0.85">{t}</text>; })}
        {routes.map((d, i) => <path key={i} d={d} fill="none" stroke="var(--data)" strokeWidth={hover === routed[i].id ? 2.2 : 1.3} strokeDasharray={hover === routed[i].id ? undefined : "5 4"} opacity={hover && hover !== routed[i].id ? 0.25 : 0.9} />)}
        {marks.map(({ n, x, y }) => {
          const e = labels.find((q) => q.id === n.id)!, c = n.health === "alarm" ? "var(--red)" : "var(--ink)";
          return (
            <g key={n.id} role="link" tabIndex={0} aria-label={`${n.name}, ${n.route_name}`} className="cursor-pointer outline-offset-4" onPointerEnter={() => setHover(n.id)} onFocus={() => setHover(n.id)} onBlur={() => setHover(null)} onClick={() => router.push(`/vessels/${n.id}`)} onKeyDown={(ev) => ev.key === "Enter" && router.push(`/vessels/${n.id}`)}>
              <circle cx={x} cy={y} r="15" fill="transparent" />
              {n.health === "alarm" && <circle cx={x} cy={y} r="11" fill="var(--red)" opacity="0.18" />}
              <circle cx={x} cy={y} r="5.5" fill={n.health === "data" ? "var(--sheet)" : c} stroke={n.health === "data" ? c : "var(--sheet)"} strokeWidth="2" />
              {n.health === "warning" && <circle cx={x} cy={y} r="2" fill="var(--sheet)" />}
              {(!compact || n.health === "alarm") && <text x={e.x > w - 110 ? e.x - 11 : e.x + 11} textAnchor={e.x > w - 110 ? "end" : "start"} y={e.y + 4} className={`ship-name fill-ink ${compact ? "text-[10px]" : "text-[11.5px]"}`} stroke="var(--sheet)" strokeWidth="3.5" strokeOpacity="0.85" paintOrder="stroke">{n.name}</text>}
            </g>
          );
        })}
      </svg>
      {s && <div className="pointer-events-none absolute z-10 w-56 rounded-md border border-rule-strong bg-sheet p-3 text-[0.9375rem] shadow-[var(--lift)]" style={{ left: Math.min(Math.max(4, s.x - 112), w - 230), ...(s.y > height / 2 ? { bottom: height - s.y + 18 } : { top: s.y + 18 }) }}>
        <div className="ship-name leading-tight">{s.n.name}</div><div className="text-muted">{s.n.route_name}, {num(s.n.speed_knots, 1)} knots</div>
        <div className="mt-1.5">{s.n.waste.usd_day > 0 ? <><b>{usd(s.n.waste.usd_day)}</b> a day of waste</> : s.n.health === "data" ? "Data to check" : "No waste"}</div>
      </div>}
    </div></div>
  );
}
