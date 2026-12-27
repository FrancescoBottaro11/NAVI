/** The Plimsoll mark painted on a ship's side: how deep she may be safely loaded. NAVI looks for savings up to that line, never past it. */
export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <svg viewBox={compact ? "0 0 32 30" : "0 0 132 30"} height={compact ? 28 : 22} role="img" aria-label="NAVI" className="block">
      <circle cx="16" cy="15" r="9.4" fill="none" stroke="var(--hull-magenta)" strokeWidth="3.4" />
      <path d="M0 15h32" stroke="currentColor" strokeWidth="3.4" />
      {!compact && <g fill="none" stroke="currentColor" strokeWidth="3.6" strokeLinejoin="miter" strokeMiterlimit="8">
        <path d="M46 26V7l17 16V4" /><path d="M71 26 81 6l10 20" /><path d="M95 4l10 20 10-20" /><path d="M125 4v22" />
      </g>}
    </svg>
  );
}

export type MarkState = "ready" | "thinking" | "alert";

/** NAVI's own sign, wherever NAVI speaks. The load line rolls with the sea while it works; an amber dot means it waits for a person. */
export function NaviMark({ state = "ready", size = 28 }: { state?: MarkState; size?: number }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden className="shrink-0 overflow-visible">
      <circle cx="16" cy="16" r="10" fill="none" stroke="var(--mark-disc, var(--magenta))" strokeWidth="3.6" />
      <path d="M1 16h30" stroke="currentColor" strokeWidth="3.6" style={state === "thinking" ? { animation: "roll 1.5s ease-in-out infinite", transformOrigin: "16px 16px" } : undefined} />
      {state === "alert" && <circle cx="26" cy="6" r="5" fill="var(--amber)" stroke="var(--paper)" strokeWidth="2" />}
    </svg>
  );
}
