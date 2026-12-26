"use client";

import { useEffect, useRef } from "react";

/* Where each fault sits on the drawing */
const ZONES: Record<string, string> = {
  air_filter: "filter", fouled_compressor: "turbo", fouled_turbine: "turbo", fouled_air_cooler: "cooler", low_cooling_water: "cooler", high_backpressure: "exhaust",
  retarded_injection: "all", worn_injectors: "all", wrong_lcv: "fuel", power_sensor_fault: "shaft", fouled_hull: "propeller",
};

/** The engine in section: N cylinders that really move, in firing order. Parts with a problem are red. */
export function EngineSchematic({ cylinders, order, rpm, faults }: { cylinders: number; order: number[]; rpm: number | null; faults: { fault: string; cylinder: number | null }[] }) {
  const pistons = useRef<(SVGGElement | null)[]>([]), rods = useRef<(SVGLineElement | null)[]>([]), cranks = useRef<(SVGLineElement | null)[]>([]), flames = useRef<(SVGRectElement | null)[]>([]), propeller = useRef<SVGGElement>(null), fan = useRef<SVGGElement>(null);
  const pitch = 62, x0 = 190, N = cylinders, width = x0 + N * pitch + 130, zone = new Set(faults.map((g) => (g.cylinder ? `c${g.cylinder}` : ZONES[g.fault])));
  const r = 17, axis = 226, top = 92;
  useEffect(() => {
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches, slot = Array.from({ length: N }, (_, i) => Math.max(0, (order.length === N ? order : [...Array(N)].map((_, j) => j + 1)).indexOf(i + 1)));
    let id = 0; const t0 = performance.now();
    const frame = (t: number) => {
      const ang = ((t - t0) / 1000) * (((rpm ?? 70) * 0.45) / 60) * 2 * Math.PI;
      for (let i = 0; i < N; i++) {
        const a = ang - (slot[i] / N) * 2 * Math.PI, y = r * (1 - Math.cos(a)), mx = r * Math.sin(a), my = -r * Math.cos(a), phase = ((a % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI);
        pistons.current[i]?.setAttribute("transform", `translate(0 ${y.toFixed(2)})`);
        const b = rods.current[i]; b?.setAttribute("y1", String(top + 72 + y)); b?.setAttribute("x2", String(mx)); b?.setAttribute("y2", String(axis + my));
        const m = cranks.current[i]; m?.setAttribute("x2", String(mx)); m?.setAttribute("y2", String(axis + my));
        const f = flames.current[i]; f?.setAttribute("height", String(6 + y)); f?.setAttribute("opacity", String(rpm === null ? 0 : Math.max(0, 0.85 * Math.exp(-phase * 1.3))));
      }
      propeller.current?.setAttribute("transform", `translate(${width - 42} ${axis}) scale(${Math.cos(ang).toFixed(3)} 1)`);
      fan.current?.setAttribute("transform", `translate(62 96) rotate(${((ang * 700) / Math.PI).toFixed(0)})`);
      if (!still && rpm) id = requestAnimationFrame(frame);
    };
    frame(t0); if (!still && rpm) id = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(id);
  }, [N, order, rpm, width]);
  const col = (z: string) => (zone.has(z) ? "var(--red)" : "var(--ink)"), sw = (z: string) => (zone.has(z) ? 2.6 : 1.5), tint = (z: string, other = "var(--sheet)") => (zone.has(z) ? "var(--red-tint)" : other);
  const plain = "fill-muted font-narrow text-[13px]", label = (z: string) => (zone.has(z) ? "fill-red-text font-narrow text-[13px] font-semibold" : plain);
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${width} 284`} role="img" aria-label={`Section of a ${N}-cylinder engine`} className="mx-auto block h-auto w-full" style={{ maxWidth: width * 1.35, minWidth: Math.min(width, 560) }}>
        <g fill="none" strokeLinejoin="round">
          {/* Exhaust gas: from the cylinders to the turbine */}
          <path d={`M104 26H${x0 + N * pitch - 14}V46H114q-12 0 -12 12V96H78V52q0 -26 26 -26z`} fill={tint("exhaust", "var(--land)")} stroke={col("exhaust")} strokeWidth={sw("exhaust")} />
          <path d="M62 60V14M42 60V14" stroke={col("exhaust")} strokeWidth={sw("exhaust")} />
          {/* Turbocharger */}
          <circle cx="62" cy="96" r="36" fill={tint("turbo")} stroke={col("turbo")} strokeWidth={sw("turbo")} />
          <g ref={fan} transform="translate(62 96)" stroke={col("turbo")} strokeWidth="1.5">{[0, 60, 120, 180, 240, 300].map((a) => <path key={a} d="M0 -6q9 -9 5 -22" transform={`rotate(${a})`} />)}<circle r="6" fill="var(--sheet)" /></g>
          <path d="M26 82H8v28h18M13 84v24M19 84v24" stroke={col("filter")} strokeWidth={sw("filter")} />
          {/* Air cooler and scavenge air receiver */}
          <path d="M62 132v18" stroke="var(--ink)" strokeWidth="1.5" />
          <rect x="32" y="150" width="60" height="40" rx="3" fill={tint("cooler", "var(--water)")} stroke={col("cooler")} strokeWidth={sw("cooler")} />
          {[42, 52, 62, 72, 82].map((x) => <path key={x} d={`M${x} 156v28`} stroke={col("cooler")} strokeWidth="1.2" />)}
          <path d={`M92 162H${x0 + N * pitch - 14}V178H92z`} fill="var(--water)" stroke="var(--ink)" strokeWidth="1.5" />
          {/* Shaft and propeller */}
          <path d={`M${x0 - 18} ${axis}H${width - 42}`} stroke={col("shaft")} strokeWidth={zone.has("shaft") ? 6 : 4} />
          <g ref={propeller} transform={`translate(${width - 42} ${axis})`} stroke={col("propeller")} strokeWidth={sw("propeller")} fill={tint("propeller")}><path d="M0 0C-9 -14 -9 -30 0 -36 9 -30 9 -14 0 0ZM0 0C-9 14 -9 30 0 36 9 30 9 14 0 0Z" /><circle r="5" /></g>
        </g>
        {Array.from({ length: N }, (_, i) => {
          const z = zone.has("all") ? "all" : `c${i + 1}`, x = x0 + i * pitch + pitch / 2 - 12;
          return (
            <g key={i} transform={`translate(${x} 0)`}>
              <rect x="-20" y="60" width="40" height="112" rx="3" fill={tint(z)} stroke={col(z)} strokeWidth={sw(z)} />
              <path d="M-20 72h40" stroke={col(z)} strokeWidth="1" /><path d="M0 46v16M-6 66h12" stroke={col(z)} strokeWidth="2" fill="none" />
              <rect ref={(e) => { flames.current[i] = e; }} x="-15" y="75" width="30" height="8" fill="var(--red)" opacity="0" />
              <g ref={(e) => { pistons.current[i] = e; }}><rect x="-15" y="82" width="30" height="16" rx="2" fill="var(--ink)" /><path d="M-15 87h30M-15 91h30" stroke="var(--sheet)" strokeWidth="1" /><path d="M0 98v66" stroke="var(--ink)" strokeWidth="3.5" /></g>
              <line ref={(e) => { rods.current[i] = e; }} x1="0" y1={top + 72} x2="0" y2={axis - r} stroke="var(--ink)" strokeWidth="2.5" />
              <circle cx="0" cy={axis} r={r + 5} fill="none" stroke="var(--rule-strong)" strokeWidth="1" />
              <line ref={(e) => { cranks.current[i] = e; }} x1="0" y1={axis} x2="0" y2={axis - r} stroke="var(--ink)" strokeWidth="5" strokeLinecap="round" />
              <text y="264" data-cylinder textAnchor="middle" className={label(z)}>{i + 1}</text>
            </g>
          );
        })}
        <text x="2" y="76" className={label("filter")}>filter</text><text x="104" y="118" className={label("turbo")}>turbo</text><text x="32" y="206" className={label("cooler")}>cooler</text>
        <text x={width - 42} y="182" textAnchor="middle" className={label("propeller")}>propeller</text><text x="128" y="41" className={label("exhaust")}>exhaust</text>
      </svg>
    </div>
  );
}
