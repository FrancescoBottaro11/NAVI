"use client";

import { geoGraticule, geoInterpolate, geoMercator, geoPath, geoDistance } from "d3-geo";
import type { FeatureCollection } from "geojson";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { feature } from "topojson-client";
import terre from "world-atlas/land-110m.json";
import { num, usd } from "@/lib/formati";
import type { Nave } from "@/lib/tipi";
import { useLarghezza } from "./Grafici";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const TERRE = feature(terre as any, (terre as any).objects.land) as unknown as FeatureCollection;
const MARI: [string, number, number][] = [["Oceano Atlantico", -38, 26], ["Oceano Indiano", 78, -22], ["Oceano Pacifico", 150, 21]];

function posto(rotta: [number, number][], q: number): [number, number] {
  const d = rotta.slice(1).map((p, i) => geoDistance(rotta[i], p)); let s = d.reduce((a, b) => a + b, 0) * q;
  for (let i = 0; i < d.length; i++) { if (s <= d[i]) return geoInterpolate(rotta[i], rotta[i + 1])(d[i] ? s / d[i] : 0); s -= d[i]; }
  return rotta[rotta.length - 1];
}

export function MappaFlotta({ navi }: { navi: Nave[] }) {
  const [ref, w] = useLarghezza(960), router = useRouter(), [su, setSu] = useState<string | null>(null);
  const alto = Math.round(Math.max(190, Math.min(470, w * 0.47)));
  const conRotta = useMemo(() => navi.filter((n) => (n.rotta?.length ?? 0) > 1), [navi]);
  const { fondo, griglia, rotte, P } = useMemo(() => {
    const p = geoMercator().fitExtent([[-w * 0.02, 4], [w * 1.02, alto - 4]], { type: "MultiPoint", coordinates: [[-128, 61], [172, -46]] });
    const g = geoPath(p); return { fondo: g(TERRE) ?? "", griglia: g(geoGraticule().step([20, 20])()) ?? "", rotte: conRotta.map((n) => g({ type: "LineString", coordinates: n.rotta! }) ?? ""), P: p };
  }, [w, alto, conRotta]);
  const segni = conRotta.map((n) => { const [x, y] = P(posto(n.rotta!, n.avanzamento ?? 0.5))!; return { n, x, y }; });
  // Le etichette vicine si scostano in verticale
  const eti = [...segni].sort((a, b) => a.y - b.y).reduce<{ id: string; x: number; y: number }[]>((f, s) => { let y = s.y; for (const e of f) if (Math.abs(e.x - s.x) < (w < 560 ? 62 : 100) && y - e.y < (w < 560 ? 13 : 20)) y = e.y + (w < 560 ? 13 : 20); return [...f, { id: s.n.id, x: s.x, y }]; }, []);
  const s = segni.find((q) => q.n.id === su);
  const stretto = w < 560;
  return (
    <div className="cornice"><div ref={ref} className="relative overflow-hidden" onPointerLeave={() => setSu(null)}>
      <svg width="100%" height={alto} viewBox={`0 0 ${w} ${alto}`} className="block" role="group" aria-label="Mappa delle navi">
        <rect width={w} height={alto} fill="var(--foglio)" />
        <g fill="none" stroke="var(--acqua)" strokeLinejoin="round"><path d={fondo} strokeWidth="26" opacity="0.35" /><path d={fondo} strokeWidth="13" opacity="0.6" /><path d={fondo} strokeWidth="5" /></g>
        <path d={griglia} fill="none" stroke="var(--riga)" strokeWidth="0.7" />
        <path d={fondo} fill="var(--terra)" stroke="var(--terra-bordo)" strokeWidth="0.9" />
        {!stretto && MARI.map(([t, lo, la], i) => { const q = P([lo, la])!; return <text key={i} x={q[0]} y={q[1]} textAnchor="middle" className="nome-mare fill-tenue text-[17px]" opacity="0.8">{t}</text>; })}
        {rotte.map((d, i) => <path key={i} d={d} fill="none" stroke="var(--blu)" strokeWidth={su === conRotta[i].id ? 2.2 : 1.3} strokeDasharray={su === conRotta[i].id ? undefined : "5 4"} opacity={su && su !== conRotta[i].id ? 0.25 : 0.9} />)}
        {segni.map(({ n, x, y }) => {
          const e = eti.find((q) => q.id === n.id)!, c = n.semaforo === "allarme" ? "var(--rosso)" : "var(--inchiostro)";
          return (
            <g key={n.id} role="link" tabIndex={0} aria-label={`${n.nome}, ${n.rotta_nome}`} className="cursor-pointer outline-offset-4" onPointerEnter={() => setSu(n.id)} onFocus={() => setSu(n.id)} onBlur={() => setSu(null)} onClick={() => router.push(`/navi/${n.id}`)} onKeyDown={(ev) => ev.key === "Enter" && router.push(`/navi/${n.id}`)}>
              <circle cx={x} cy={y} r="15" fill="transparent" />
              {n.semaforo === "allarme" && <circle cx={x} cy={y} r="11" fill="var(--rosso)" opacity="0.18" />}
              <circle cx={x} cy={y} r="5.5" fill={n.semaforo === "dato" ? "var(--foglio)" : c} stroke={n.semaforo === "dato" ? c : "var(--foglio)"} strokeWidth="2" />
              {n.semaforo === "attenzione" && <circle cx={x} cy={y} r="2" fill="var(--foglio)" />}
              {(!stretto || n.semaforo === "allarme") && <text x={e.x > w - 75 ? e.x - 11 : e.x + 11} textAnchor={e.x > w - 75 ? "end" : "start"} y={e.y + 5} className={`nome-mare fill-ink ${stretto ? "text-[14px]" : "text-[17px]"}`} stroke="var(--foglio)" strokeWidth="3.5" strokeOpacity="0.85" paintOrder="stroke">{n.nome}</text>}
            </g>
          );
        })}
      </svg>
      {s && <div className="pointer-events-none absolute z-10 w-56 rounded-md border border-riga-forte bg-foglio p-3 text-[0.9375rem] shadow-[var(--ombra)]" style={{ left: Math.min(Math.max(4, s.x - 112), w - 230), ...(s.y > alto / 2 ? { bottom: alto - s.y + 18 } : { top: s.y + 18 }) }}>
        <div className="nome-mare text-xl leading-tight">{s.n.nome}</div><div className="text-tenue">{s.n.rotta_nome}, {num(s.n.velocita_nodi, 1)} nodi</div>
        <div className="mt-1.5">{s.n.spreco.usd_giorno > 0 ? <><b>{usd(s.n.spreco.usd_giorno)}</b> al giorno di troppo</> : s.n.semaforo === "dato" ? "Dato da controllare" : "Nessuno spreco"}</div>
      </div>}
    </div></div>
  );
}
