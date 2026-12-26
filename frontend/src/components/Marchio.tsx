export function Marchio({ grande = false }: { grande?: boolean }) {
  const h = grande ? 34 : 22;
  return (
    <svg viewBox="0 0 118 30" height={h} role="img" aria-label="Navi" className="block">
      <g fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinejoin="miter" strokeLinecap="butt">
        <path d="M3 26V5.5L19 24.500V4" /><path d="M29 26 38.5 5.5 48 26" />
        <path d="M81 4 90.5 24.5 100 4" /><path d="M110 4v22" />
      </g>
      <circle cx="65" cy="15" r="9" fill="none" stroke="var(--magenta)" strokeWidth="3.2" />
      <path d="M50.5 15h29" stroke="currentColor" strokeWidth="3.2" />
    </svg>
  );
}

export type StatoMascotte = "pronta" | "pensa" | "fatto" | "allerta";

/** Il disco di Plimsoll che galleggia: gli occhi restano sempre sopra la linea d'acqua. */
export function Mascotte({ stato = "pronta", misura = 40 }: { stato?: StatoMascotte; misura?: number }) {
  const occhi = { pronta: [20, 28], pensa: [22, 30], fatto: [20, 28], allerta: [20, 28] }[stato];
  return (
    <svg viewBox="0 0 48 48" width={misura} height={misura} aria-hidden className="shrink-0 overflow-visible">
      <defs><clipPath id="oblo"><circle cx="24" cy="24" r="23" /></clipPath></defs>
      <g style={{ animation: `galleggia ${stato === "pensa" ? 1.3 : 3.6}s ease-in-out infinite`, transformOrigin: "24px 30px" }}>
        <circle cx="24" cy="23" r="14.5" fill="var(--foglio)" stroke="var(--magenta)" strokeWidth="3.6" />
        <g style={{ animation: "palpebra 5s infinite", transformOrigin: "24px 20px" }}>
          {occhi.map((x) =>
            stato === "fatto"
              ? <path key={x} d={`M${x - 2.2} 20.500q2.2 -3 4.4 0`} fill="none" stroke="var(--inchiostro)" strokeWidth="2" strokeLinecap="round" />
              : <circle key={x} cx={x} cy={stato === "pensa" ? 17.5 : 19.5} r={stato === "allerta" ? 2.6 : 2.1} fill="var(--inchiostro)" />,
          )}
        </g>
      </g>
      <g clipPath="url(#oblo)">
        <g style={{ animation: `onda ${stato === "pensa" ? 1.1 : 4}s linear infinite` }}>
          <path d="M-24 28q6 -3 12 0t12 0 12 0 12 0 12 0 12 0 12 0 12 0V50H-24z" fill="var(--acqua)" opacity="0.92" />
          <path d="M-24 28q6 -3 12 0t12 0 12 0 12 0 12 0 12 0 12 0 12 0" fill="none" stroke="var(--inchiostro)" strokeWidth="2.2" />
        </g>
      </g>
    </svg>
  );
}
