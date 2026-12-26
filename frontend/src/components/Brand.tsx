"use client";

import { useId } from "react";

export function Logo({ large = false }: { large?: boolean }) {
  const h = large ? 34 : 22;
  return (
    <svg viewBox="0 0 132 30" height={h} role="img" aria-label="NAVI" className="block">
      <circle cx="16" cy="15" r="9.4" fill="none" stroke="var(--magenta)" strokeWidth="3.4" />
      <path d="M0 15h32" stroke="currentColor" strokeWidth="3.4" />
      <g fill="none" stroke="currentColor" strokeWidth="3.6" strokeLinejoin="miter" strokeMiterlimit="8">
        <path d="M46 26V7l17 16V4" /><path d="M71 26 81 6l10 20" /><path d="M95 4l10 20 10-20" /><path d="M125 4v22" />
      </g>
    </svg>
  );
}

export type MascotState = "ready" | "thinking" | "done" | "alert";

/** A floating Plimsoll disc: the eyes always stay above the waterline. */
export function Mascot({ state = "ready", size = 40 }: { state?: MascotState; size?: number }) {
  const eyes = { ready: [20, 28], thinking: [22, 30], done: [20, 28], alert: [20, 28] }[state];
  // Each mascot needs its own id: a clip path inside a hidden element clips nothing
  const porthole = useId();
  return (
    <svg viewBox="0 0 48 48" width={size} height={size} aria-hidden className="shrink-0 overflow-visible">
      <defs><clipPath id={porthole}><circle cx="24" cy="24" r="23" /></clipPath></defs>
      <g style={{ animation: `float ${state === "thinking" ? 1.3 : 3.6}s ease-in-out infinite`, transformOrigin: "24px 30px" }}>
        <circle cx="24" cy="23" r="14.5" fill="var(--sheet)" stroke="var(--magenta)" strokeWidth="3.6" />
        <g style={{ animation: "blink 5s infinite", transformOrigin: "24px 20px" }}>
          {eyes.map((x) =>
            state === "done"
              ? <path key={x} d={`M${x - 2.2} 20.500q2.2 -3 4.4 0`} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinecap="round" />
              : <circle key={x} cx={x} cy={state === "thinking" ? 17.5 : 19.5} r={state === "alert" ? 2.6 : 2.1} fill="var(--ink)" />,
          )}
        </g>
      </g>
      <g clipPath={`url(#${porthole})`}>
        <g style={{ animation: `wave ${state === "thinking" ? 1.1 : 4}s linear infinite` }}>
          <path d="M-24 28q6 -3 12 0t12 0 12 0 12 0 12 0 12 0 12 0 12 0V50H-24z" fill="var(--water)" opacity="0.92" />
          <path d="M-24 28q6 -3 12 0t12 0 12 0 12 0 12 0 12 0 12 0 12 0" fill="none" stroke="var(--ink)" strokeWidth="2.2" />
        </g>
      </g>
    </svg>
  );
}
