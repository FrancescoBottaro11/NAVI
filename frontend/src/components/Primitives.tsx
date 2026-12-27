"use client";

import Link from "next/link";
import { useEffect, useId, useState, type ReactNode } from "react";
import { num, usd } from "@/lib/format";
import type { ApiError } from "@/lib/api";
import type { Health } from "@/lib/types";
import { Icon } from "./Icons";
import { NaviMark } from "./Brand";

/* State of the engine, or of the data when the engine cannot be judged. Always an icon and a word, never only a colour. */
const HEALTH: Record<Health, [string, string, string]> = {
  ok: ["In order", "check", "text-green-text"],
  warning: ["To watch", "watch", "text-ink"],
  alarm: ["High waste", "problems", "text-red-text"],
  data: ["Doubtful data", "sensor", "text-amber-text"],
  no_data: ["No measurements", "unknown", "text-muted"],
};
export function HealthBadge({ health }: { health: Health }) {
  const [t, i, c] = HEALTH[health] ?? HEALTH.no_data;
  return <span className={`badge ${c}`}><Icon name={i} size={16} />{t}</span>;
}
export function Severity({ level }: { level: string }) {
  const n = level === "high" ? 3 : level === "medium" ? 2 : 1;
  return (
    <span className={`badge ${n === 3 ? "text-red-text" : "text-ink"}`}>
      <span aria-hidden="true" className="flex items-end gap-px">{[1, 2, 3].map((i) => <span key={i} className="w-[3px] rounded-[1px]" style={{ height: 3 + i * 3, background: i <= n ? "currentColor" : "var(--rule-strong)" }} />)}</span>
      {n === 3 ? "Serious" : n === 2 ? "Medium" : "Minor"}
    </span>
  );
}

/* Where a number comes from. The same five words everywhere, so an estimate never looks like a reading. */
const ORIGIN = {
  measured: ["Measured", "Read by the instruments on board", "border-rule-strong text-ink"],
  estimate: ["Estimate", "Calculated by NAVI's model from the measurements", "border-dashed border-rule-strong text-muted"],
  simulated: ["Simulated", "Made by a simulator: it did not happen on a real engine", "border-dashed border-data text-ink"],
  proposal: ["Proposal", "Suggested by NAVI: nothing has been applied", "border-magenta text-magenta-text"],
  verified: ["Verified", "Confirmed by measurements taken afterwards", "border-green bg-green-tint text-green-text"],
} as const;
export type Origin = keyof typeof ORIGIN;
export function OriginTag({ kind }: { kind: Origin }) {
  const [t, title, c] = ORIGIN[kind];
  return <span title={title} className={`narrow inline-block whitespace-nowrap rounded border px-1.5 text-[0.75rem] font-medium leading-[1.4] ${c}`}>{t}</span>;
}

/** How well the readings match a fault. It is a score of the model, so it is drawn as one and never as a pass mark. */
export function Confidence({ match, value }: { match: string; value: number }) {
  const filled = Math.max(1, Math.min(5, Math.floor(value * 5)));
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2" title="How well the readings match this fault. It is a score of the model, not a safety rating.">
      <span aria-hidden="true" className="flex gap-0.5">{[1, 2, 3, 4, 5].map((i) => <span key={i} className={`h-2.5 w-1.5 rounded-[1px] ${i <= filled ? "bg-muted" : "bg-rule"}`} />)}</span>
      <span className="font-semibold">{match}</span><span className="text-muted">{num(value * 100)}% score</span>
    </span>
  );
}

/** A large number with smaller decimals, narrow like the draft marks on a hull. */
export function BigNumber({ value, dec = 0, unit, className = "text-3xl" }: { value: number | null | undefined; dec?: number; unit?: string; className?: string }) {
  const [i, d] = num(value, dec).split(".");
  return (
    <span className={`figure whitespace-nowrap leading-none ${className}`}>
      {i}{d && <span className="text-[0.7em]">.{d}</span>}
      {unit && <span className="ml-1 text-[max(0.45em,0.8125rem)] font-medium text-muted">{unit}</span>}
    </span>
  );
}
export function Money({ value, period = "a day", className = "text-3xl" }: { value: number; period?: string; className?: string }) {
  return <span className={`figure whitespace-nowrap leading-none ${className}`}>{usd(value)}{period && <span className="ml-1 text-[max(0.42em,0.8125rem)] font-medium text-muted">{period}</span>}</span>;
}

/** A strip of key figures on one sheet, separated by hairlines. */
export function Stats({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <dl className={`sheet grid grid-cols-2 gap-px overflow-hidden !bg-rule lg:grid-cols-4 ${className}`}>{children}</dl>;
}
export function Stat({ label, origin, children, note }: { label: string; origin?: Origin; children: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0 bg-sheet p-4">
      <dt className="field-label flex flex-wrap items-center gap-x-2 gap-y-1">{label}{origin && <OriginTag kind={origin} />}</dt>
      <dd className="mt-2.5">{children}{note && <div className="mt-1.5 text-[0.875rem] leading-snug text-muted">{note}</div>}</dd>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, ship = false, above }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; ship?: boolean; above?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        {above && <div className="mb-1.5">{above}</div>}
        <h1 className={ship ? "ship-name text-[1.75rem] leading-[1.1] sm:text-[2.25rem]" : "text-[1.625rem] font-semibold leading-tight sm:text-[1.875rem]"}>{title}</h1>
        {subtitle && <div className="mt-1.5 max-w-[68ch] text-muted">{subtitle}</div>}
      </div>
      {actions && <div className="no-print flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
export function Section({ title, note, actions, children, className = "", id }: { title?: ReactNode; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; id?: string }) {
  return (
    <section id={id} className={`mb-10 scroll-mt-16 ${className}`}>
      {title && <div className="mb-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-2"><div><h2 className="text-lg font-semibold leading-snug">{title}</h2>{note && <p className="mt-0.5 max-w-[72ch] text-[0.875rem] text-muted">{note}</p>}</div>{actions}</div>}
      {children}
    </section>
  );
}
export function Loading({ text = "One moment…" }: { text?: string }) {
  return <div className="flex items-center gap-3 py-16 text-muted" role="status"><NaviMark state="thinking" size={30} />{text}</div>;
}
export function Empty({ title, children, icon = "check" }: { title: string; children?: ReactNode; icon?: string }) {
  return <div className="flex items-start gap-4 rounded-lg border border-dashed border-rule-strong p-5"><span className="mt-0.5 text-muted"><Icon name={icon} size={22} /></span><div><p className="font-semibold">{title}</p>{children && <div className="mt-0.5 max-w-[60ch] text-muted">{children}</div>}</div></div>;
}
export function Problem({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-red bg-red-tint p-3.5"><Icon name="problems" className="text-red-text" /><span className="min-w-0 flex-1 basis-48">{children}</span>{action}</div>;
}
export function ErrorBox({ error, retry }: { error: ApiError; retry?: () => void }) {
  return <Problem action={<>{retry && <button className="btn btn-outline" onClick={retry}>Try again</button>}{error.status === 404 && <Link className="btn btn-outline" href="/fleet">Go to the fleet</Link>}</>}>{error.message}</Problem>;
}
/** The whole page failed to load: it still says where the person is and what to do. */
export function PageError({ error, retry }: { error: ApiError; retry?: () => void }) {
  return <><PageHeader title={error.status === 404 ? "This does not exist" : "This page could not load"} /><ErrorBox error={error} retry={retry} /></>;
}
export function VesselName({ id, name, className = "text-base" }: { id: string; name: string; className?: string }) {
  return <Link href={`/vessels/${id}`} className={`ship-name leading-tight decoration-2 underline-offset-4 hover:underline ${className}`}>{name}</Link>;
}
export function Choices<T extends string>({ items, value, onChange, label }: { items: { id: T; name: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="relative flex w-fit max-w-full gap-0.5 overflow-x-auto rounded-[7px] border border-rule-strong bg-sheet p-[3px] [scrollbar-width:none]">
      {items.map((v) => <button key={v.id} ref={v.id === value ? (b) => { const p = b?.parentElement; if (b && p && (b.offsetLeft < p.scrollLeft || b.offsetLeft + b.offsetWidth > p.scrollLeft + p.clientWidth)) p.scrollLeft = b.offsetLeft - 40; } : undefined} role="radio" aria-checked={v.id === value} onClick={() => onChange(v.id)} className={`min-h-8 whitespace-nowrap rounded px-3 py-1 text-[0.875rem] font-medium transition-colors pointer-coarse:min-h-10 ${v.id === value ? "bg-ink text-paper" : "text-muted hover:bg-tint hover:text-ink"}`}>{v.name}</button>)}
    </div>
  );
}
export function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const id = useId(), [opener] = useState(() => (typeof document === "undefined" ? null : (document.activeElement as HTMLElement | null)));
  // Whatever opened the dialog gets the focus back
  useEffect(() => () => { setTimeout(() => { if (opener?.isConnected && !document.querySelector("dialog[open]")) opener.focus(); }); }, [opener]);
  return (
    <dialog open={false} ref={(d) => { if (d && !d.open) d.showModal(); }} onClose={close} onClick={(e) => { if (e.target === e.currentTarget) close(); }} aria-labelledby={id}
      className="m-auto w-[min(36rem,calc(100vw-1.5rem))] rounded-xl border border-rule-strong bg-sheet p-0 text-ink shadow-[var(--lift)] backdrop:bg-[#071215]/55 max-sm:mb-3">
      <div className="flex items-center justify-between gap-4 border-b border-rule py-2.5 pl-5 pr-3"><h2 id={id} className="text-lg font-semibold">{title}</h2><button className="btn btn-quiet btn-icon" onClick={close} aria-label="Close"><Icon name="close" /></button></div>
      <div className="p-5">{children}</div>
    </dialog>
  );
}
