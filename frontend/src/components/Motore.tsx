"use client";

import { useEffect, useRef } from "react";

/* Dove si trova ogni guasto sul disegno */
const ZONE: Record<string, string> = {
  filtro_aria: "filtro", compressore_sporco: "turbo", turbina_sporca: "turbo", refrigerante_aria: "refrigerante", refrigerante_acqua: "refrigerante", contropressione_alta: "scarico",
  anticipo_basso: "tutti", iniettori_consumati: "tutti", potere_calorifico: "combustibile", sensore_potenza: "asse", carena_sporca: "elica",
};

/** Il motore in sezione: N cilindri che si muovono davvero, nell'ordine di scoppio. I pezzi con un problema sono in rosso. */
export function DisegnoMotore({ cilindri, ordine, giri, guasti }: { cilindri: number; ordine: number[]; giri: number | null; guasti: { guasto: string; cilindro: number | null }[] }) {
  const pistoni = useRef<(SVGGElement | null)[]>([]), bielle = useRef<(SVGLineElement | null)[]>([]), manovelle = useRef<(SVGLineElement | null)[]>([]), fiamme = useRef<(SVGRectElement | null)[]>([]), eliche = useRef<SVGGElement>(null), ventola = useRef<SVGGElement>(null);
  const passo = 62, x0 = 190, N = cilindri, larg = x0 + N * passo + 130, zone = new Set(guasti.map((g) => (g.cilindro ? `c${g.cilindro}` : ZONE[g.guasto])));
  const r = 17, asse = 226, corsa0 = 92;
  useEffect(() => {
    const fermo = matchMedia("(prefers-reduced-motion: reduce)").matches, posto = Array.from({ length: N }, (_, i) => Math.max(0, (ordine.length === N ? ordine : [...Array(N)].map((_, j) => j + 1)).indexOf(i + 1)));
    let id = 0; const t0 = performance.now();
    const giro = (t: number) => {
      const ang = ((t - t0) / 1000) * (((giri ?? 70) * 0.45) / 60) * 2 * Math.PI;
      for (let i = 0; i < N; i++) {
        const a = ang - (posto[i] / N) * 2 * Math.PI, y = r * (1 - Math.cos(a)), mx = r * Math.sin(a), my = -r * Math.cos(a), fase = ((a % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI);
        pistoni.current[i]?.setAttribute("transform", `translate(0 ${y.toFixed(2)})`);
        const b = bielle.current[i]; b?.setAttribute("y1", String(corsa0 + 72 + y)); b?.setAttribute("x2", String(mx)); b?.setAttribute("y2", String(asse + my));
        const m = manovelle.current[i]; m?.setAttribute("x2", String(mx)); m?.setAttribute("y2", String(asse + my));
        const f = fiamme.current[i]; f?.setAttribute("height", String(6 + y)); f?.setAttribute("opacity", String(giri === null ? 0 : Math.max(0, 0.85 * Math.exp(-fase * 1.3))));
      }
      eliche.current?.setAttribute("transform", `translate(${larg - 42} ${asse}) scale(${Math.cos(ang).toFixed(3)} 1)`);
      ventola.current?.setAttribute("transform", `translate(62 96) rotate(${((ang * 700) / Math.PI).toFixed(0)})`);
      if (!fermo && giri) id = requestAnimationFrame(giro);
    };
    giro(t0); if (!fermo && giri) id = requestAnimationFrame(giro);
    return () => cancelAnimationFrame(id);
  }, [N, ordine, giri, larg]);
  const col = (z: string) => (zone.has(z) ? "var(--rosso)" : "var(--inchiostro)"), sp = (z: string) => (zone.has(z) ? 2.6 : 1.5), velo = (z: string, di = "var(--foglio)") => (zone.has(z) ? "var(--rosso-velo)" : di);
  const eti = "fill-tenue font-stretta text-[13px]", male = (z: string) => (zone.has(z) ? "fill-rosso-testo font-stretta text-[13px] font-semibold" : eti);
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${larg} 268`} role="img" aria-label={`Motore a ${N} cilindri in sezione`} className="mx-auto block h-auto w-full" style={{ maxWidth: larg * 1.35, minWidth: Math.min(larg, 560) }}>
        <g fill="none" strokeLinejoin="round">
          {/* Gas di scarico: dai cilindri alla turbina */}
          <path d={`M${x0 - 6} 26H${x0 + N * passo - 14}V46H${x0 - 6}q-14 0 -14 12v16H104V54q0 -28 30 -28z`} fill={velo("scarico", "var(--terra)")} stroke={col("scarico")} strokeWidth={sp("scarico")} />
          <path d="M62 60V14M42 60V14" stroke={col("scarico")} strokeWidth={sp("scarico")} />
          {/* Turbosoffiante */}
          <circle cx="62" cy="96" r="36" fill={velo("turbo")} stroke={col("turbo")} strokeWidth={sp("turbo")} />
          <g ref={ventola} transform="translate(62 96)" stroke={col("turbo")} strokeWidth="1.5">{[0, 60, 120, 180, 240, 300].map((a) => <path key={a} d="M0 -6q9 -9 5 -22" transform={`rotate(${a})`} />)}<circle r="6" fill="var(--foglio)" /></g>
          <path d="M26 82H8v28h18M13 84v24M19 84v24" stroke={col("filtro")} strokeWidth={sp("filtro")} />
          {/* Refrigerante e collettore dell'aria */}
          <path d="M62 132v18" stroke="var(--inchiostro)" strokeWidth="1.5" />
          <rect x="32" y="150" width="60" height="40" rx="3" fill={velo("refrigerante", "var(--acqua)")} stroke={col("refrigerante")} strokeWidth={sp("refrigerante")} />
          {[42, 52, 62, 72, 82].map((x) => <path key={x} d={`M${x} 156v28`} stroke={col("refrigerante")} strokeWidth="1.2" />)}
          <path d={`M92 162H${x0 + N * passo - 14}V178H92z`} fill="var(--acqua)" stroke="var(--inchiostro)" strokeWidth="1.5" />
          {/* Asse ed elica */}
          <path d={`M${x0 - 18} ${asse}H${larg - 42}`} stroke={col("asse")} strokeWidth={zone.has("asse") ? 6 : 4} />
          <g ref={eliche} transform={`translate(${larg - 42} ${asse})`} stroke={col("elica")} strokeWidth={sp("elica")} fill={velo("elica")}><path d="M0 0C-9 -14 -9 -30 0 -36 9 -30 9 -14 0 0ZM0 0C-9 14 -9 30 0 36 9 30 9 14 0 0Z" /><circle r="5" /></g>
        </g>
        {Array.from({ length: N }, (_, i) => {
          const z = zone.has("tutti") ? "tutti" : `c${i + 1}`, x = x0 + i * passo + passo / 2 - 12;
          return (
            <g key={i} transform={`translate(${x} 0)`}>
              <rect x="-20" y="60" width="40" height="112" rx="3" fill={velo(z)} stroke={col(z)} strokeWidth={sp(z)} />
              <path d="M-20 72h40" stroke={col(z)} strokeWidth="1" /><path d="M0 46v16M-6 66h12" stroke={col(z)} strokeWidth="2" fill="none" />
              <rect ref={(e) => { fiamme.current[i] = e; }} x="-15" y="75" width="30" height="8" fill="var(--rosso)" opacity="0" />
              <g ref={(e) => { pistoni.current[i] = e; }}><rect x="-15" y="82" width="30" height="16" rx="2" fill="var(--inchiostro)" /><path d="M-15 87h30M-15 91h30" stroke="var(--foglio)" strokeWidth="1" /><path d="M0 98v66" stroke="var(--inchiostro)" strokeWidth="3.5" /></g>
              <line ref={(e) => { bielle.current[i] = e; }} x1="0" y1={corsa0 + 72} x2="0" y2={asse - r} stroke="var(--inchiostro)" strokeWidth="2.5" />
              <circle cx="0" cy={asse} r={r + 5} fill="none" stroke="var(--riga-forte)" strokeWidth="1" />
              <line ref={(e) => { manovelle.current[i] = e; }} x1="0" y1={asse} x2="0" y2={asse - r} stroke="var(--inchiostro)" strokeWidth="5" strokeLinecap="round" />
              <text y="264" textAnchor="middle" className={male(z)}>{i + 1}</text>
            </g>
          );
        })}
        <text x="2" y="76" className={male("filtro")}>filtro</text><text x="104" y="118" className={male("turbo")}>turbo</text><text x="32" y="206" className={male("refrigerante")}>refrigerante</text>
        <text x={larg - 42} y="264" textAnchor="middle" className={male("elica")}>elica</text><text x="112" y="44" className={male("scarico")}>scarico</text>
      </svg>
    </div>
  );
}
