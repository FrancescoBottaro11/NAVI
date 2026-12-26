"use client";

import Link from "next/link";
import { useEffect, useId, useState, type ReactNode } from "react";
import { num, usd } from "@/lib/format";
import type { ApiError } from "@/lib/api";
import type { Health } from "@/lib/types";
import { Icon } from "./Icons";
import { Mascot } from "./Brand";

const HEALTH: Record<Health, [string, string, string]> = {
  ok: ["In order", "check", "text-green-text"],
  warning: ["To watch", "problems", "text-ink"],
  alarm: ["High waste", "problems", "text-red-text"],
  data: ["Doubtful data", "unknown", "text-muted"],
  no_data: ["No measurements", "unknown", "text-muted"],
};
export function HealthBadge({ health }: { health: Health }) {
  const [t, i, c] = HEALTH[health] ?? HEALTH.no_data;
  return <span className={`badge ${c}`}><Icon name={i} size={16} />{t}</span>;
}
export function Severity({ level }: { level: string }) {
  const c = level === "high" ? "bg-red-tint text-red-text" : level === "medium" ? "bg-land text-ink" : "bg-water-light text-ink";
  return <span className={`badge rounded px-2 py-0.5 ${c}`}>{level === "high" ? "Serious" : level === "medium" ? "Medium" : "Minor"}</span>;
}

/** A large number with smaller decimals, like soundings on charts. */
export function BigNumber({ value, dec = 0, unit, className = "text-3xl" }: { value: number | null | undefined; dec?: number; unit?: string; className?: string }) {
  const [i, d] = num(value, dec).split(".");
  return (
    <span className={`font-semibold leading-none ${className}`}>
      {i}{d && <span className="text-[0.62em]">.{d}</span>}
      {unit && <span className="ml-1 text-[0.5em] font-medium text-muted">{unit}</span>}
    </span>
  );
}
export function Money({ value, period = "a day", className = "text-3xl" }: { value: number; period?: string; className?: string }) {
  return <span className={`whitespace-nowrap font-semibold leading-none ${className}`}>{usd(value)}<span className="ml-0.5 text-[max(0.45em,0.8125rem)] font-medium text-muted">{period === "a day" ? "/day" : period === "a year" ? "/year" : ` ${period}`}</span></span>;
}

export function PageHeader({ title, subtitle, actions, sea = false }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; sea?: boolean }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className={sea ? "sea-name text-[2.6rem] leading-[1.05] sm:text-5xl" : "text-[1.75rem] font-semibold leading-tight"}>{title}</h1>
        {subtitle && <div className="mt-1.5 max-w-[65ch] text-muted">{subtitle}</div>}
      </div>
      {actions && <div className="no-print flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}
export function Section({ title, note, actions, children, className = "" }: { title?: ReactNode; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`mb-9 ${className}`}>
      {title && <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1"><h2 className="text-xl font-semibold">{title}</h2>{actions}</div>}
      {note && <p className="-mt-1.5 mb-3 max-w-[70ch] text-[0.9375rem] text-muted">{note}</p>}
      {children}
    </section>
  );
}
export function Loading({ text = "One moment…" }: { text?: string }) {
  return <div className="flex items-center gap-3 py-16 text-muted" role="status"><Mascot state="thinking" size={36} />{text}</div>;
}
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="sheet flex flex-wrap items-center gap-4 p-6"><Mascot size={44} /><div><p className="font-semibold">{title}</p>{children && <div className="mt-0.5 max-w-[60ch] text-muted">{children}</div>}</div></div>;
}
export function ErrorBox({ error, retry }: { error: ApiError; retry?: () => void }) {
  return (
    <div className="sheet flex flex-wrap items-center gap-4 p-5" role="alert"><Mascot state="alert" size={40} />
      <p className="min-w-0 flex-1">{error.message}</p>
      {retry && <button className="btn btn-outline" onClick={retry}>Try again</button>}
      {error.status === 404 && <Link className="btn btn-outline" href="/fleet">Go to the fleet</Link>}
    </div>
  );
}
export function VesselName({ id, name, className = "text-xl" }: { id: string; name: string; className?: string }) {
  return <Link href={`/vessels/${id}`} className={`sea-name leading-tight hover:underline decoration-1 underline-offset-4 ${className}`}>{name}</Link>;
}
export function Choices<T extends string>({ items, value, onChange, label }: { items: { id: T; name: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="relative flex w-fit max-w-full gap-1 overflow-x-auto rounded-lg border border-rule bg-sheet p-1">
      {items.map((v) => <button key={v.id} ref={v.id === value ? (b) => { const p = b?.parentElement; if (b && p && (b.offsetLeft < p.scrollLeft || b.offsetLeft + b.offsetWidth > p.scrollLeft + p.clientWidth)) p.scrollLeft = b.offsetLeft - 40; } : undefined} role="radio" aria-checked={v.id === value} onClick={() => onChange(v.id)} className={`min-h-8 whitespace-nowrap rounded-md px-3 py-1 text-[0.9375rem] font-medium transition-colors ${v.id === value ? "bg-ink text-paper" : "text-muted hover:bg-water-light hover:text-ink"}`}>{v.name}</button>)}
    </div>
  );
}
export function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const id = useId(), [opener] = useState(() => (typeof document === "undefined" ? null : (document.activeElement as HTMLElement | null)));
  // Whatever opened the dialog gets the focus back
  useEffect(() => () => { setTimeout(() => { if (opener?.isConnected && !document.querySelector("dialog[open]")) opener.focus(); }); }, [opener]);
  return (
    <dialog open={false} ref={(d) => { if (d && !d.open) d.showModal(); }} onClose={close} onClick={(e) => { if (e.target === e.currentTarget) close(); }} aria-labelledby={id}
      className="m-auto w-[min(34rem,calc(100vw-2rem))] rounded-xl border border-rule-strong bg-paper p-0 text-ink shadow-[var(--lift)] backdrop:bg-black/40">
      <div className="p-5"><div className="mb-4 flex items-center justify-between gap-4"><h2 id={id} className="text-xl font-semibold">{title}</h2><button className="btn btn-quiet !min-h-9 !px-2" onClick={close} aria-label="Close"><Icon name="close" /></button></div>{children}</div>
    </dialog>
  );
}
