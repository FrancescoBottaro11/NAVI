"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, notify } from "@/lib/api";
import { day, num, place, signed, usd, vesselType } from "@/lib/format";
import type { Action, Card, Constraint, Diagnosis, Intervention, Lever, Measurement, Optimization, Quantity, Savings, Simulation, Today, Vessel, VesselMessage } from "@/lib/types";
import { HealthBadge, Severity, VesselName } from "./Primitives";
import { EngineChart } from "./EngineChart";
import { CurveChart, CylinderChart, TrendChart } from "./Charts";
import { Icon } from "./Icons";

export function Ranking({ vessels, max }: { vessels: Vessel[]; max?: number }) {
  const top = Math.max(1, ...vessels.map((n) => n.waste.usd_day));
  return (
    <ul>
      {vessels.slice(0, max).map((n) => (
        <li key={n.id} className="grid grid-cols-[7rem_1fr_auto] items-center gap-3 border-b border-rule py-2 last:border-0 sm:grid-cols-[8rem_1fr_auto]">
          <VesselName id={n.id} name={n.name} />
          <span className="min-w-0">
            {n.waste.usd_day > 0 ? <span className="block h-3 rounded-r" style={{ width: `${Math.max(1.5, (n.waste.usd_day / top) * 100)}%`, background: n.health === "alarm" ? "var(--red)" : "var(--blue)" }} /> : null}
            <span className="block truncate text-[0.875rem] text-muted">{n.problems[0]?.name ?? (n.health === "no_data" ? "No measurements" : "In order")}</span>
          </span>
          <span className="text-right font-semibold tabular-nums">{n.health === "data" ? <HealthBadge health="data" /> : n.health === "no_data" ? "–" : n.waste.usd_day ? usd(n.waste.usd_day) : <HealthBadge health="ok" />}</span>
        </li>
      ))}
    </ul>
  );
}

export function Range({ cost }: { cost: { usd_day_low?: number; usd_day_high?: number } }) {
  if (cost.usd_day_high === undefined || cost.usd_day_high === cost.usd_day_low) return null;
  return <span className="block text-[0.8125rem] font-normal text-muted">likely {usd(cost.usd_day_low ?? 0)} to {usd(cost.usd_day_high)}</span>;
}

export function DiagnosisCard({ d, compact = false, hideVessel = false, children }: { d: Diagnosis; compact?: boolean; hideVessel?: boolean; children?: React.ReactNode }) {
  const top = Math.max(...d.evidence.map((p) => p.weight), 1);
  return (
    <article className={`@container ${d.fault === "unknown_anomaly" ? "-m-1 rounded-md border border-land-border bg-land/40 p-3" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
        <div className="min-w-0">{!hideVessel && <VesselName id={d.vessel_id} name={d.vessel} className="text-lg" />}
          <h3 className="text-lg font-semibold leading-snug">{d.name}</h3></div>
        <div className="flex items-center gap-2 pt-1"><Severity level={d.severity} />{d.status === "in_progress" && <span className="badge text-muted">In progress</span>}</div>
      </div>
      <p className="mt-1.5 max-w-[65ch]">{d.plain}</p>
      <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2">
        {d.family !== "measurement" && <div><dt className="field-label">Costs</dt><dd className="font-semibold">{d.cost.usd_day ? `${usd(d.cost.usd_day)} a day` : "little, for now"}{d.cost.usd_day ? <Range cost={d.cost} /> : null}</dd></div>}
        <div><dt className="field-label">Model confidence</dt><dd className="font-semibold">{d.match}, {num(d.confidence * 100)}%</dd></div>
        <div><dt className="field-label">Where</dt><dd className="font-semibold">{place(d.location)}</dd></div>
        <div><dt className="field-label">Time</dt><dd className="font-semibold">{d.duration}</dd></div>
      </dl>
      <div className="mt-3 grid gap-x-8 gap-y-3 @md:grid-cols-2">
        <div><div className="field-label">What to do</div><p>{d.remedy}</p>{!compact && <><div className="field-label mt-2">Check first</div><p>{d.check}</p></>}</div>
        {d.evidence.length > 0 && <div><div className="field-label mb-1">What shows it</div>
          {d.evidence.slice(0, compact ? 3 : 5).map((p) => <div key={p.key} className="mb-1.5"><div className="flex justify-between gap-3 text-[0.9375rem]"><span className="min-w-0">{p.name}</span><b className="whitespace-nowrap font-semibold tabular-nums">{signed(p.delta, Number.isInteger(p.delta) ? 0 : Math.abs(p.delta) < 1 ? 2 : 1)} {p.unit}</b></div><div className="h-1 rounded bg-rule"><div className="h-1 rounded bg-blue" style={{ width: `${Math.min(100, (p.weight / top) * 100)}%` }} /></div></div>)}</div>}
      </div>
      {d.family !== "measurement" && d.fault !== "fouled_hull" && <p className="mt-2 text-[0.8125rem] text-muted">Based on generic engine fault signatures; verify on board before opening machinery.</p>}
      {children}
    </article>
  );
}

const SOURCE: Record<string, string> = { measured_gp: "Learned from measurements", simulated_sensor: "Simulated test-bed sensor", technical_file: "Technical File limit", analytical_unmeasured: "Estimate, not measured: verify against the Technical File", twin: "Estimate from the engine model" };
export function Limits({ constraints }: { constraints: Constraint[] }) {
  return (
    <ul className="space-y-3">
      {constraints.map((v) => {
        const q = Math.min(1, v.after / v.limit), at = (x: number) => `${Math.max(0, Math.min(100, (x / v.limit / 1.08) * 100))}%`, broken = v.after > v.limit;
        const dec = v.unit === "°C" ? 0 : 1;
        return (
          <li key={v.key}>
            <div className="flex flex-wrap justify-between gap-x-3 text-[0.9375rem]"><span>{v.name}</span><span className={`tabular-nums ${broken ? "font-semibold text-red-text" : ""}`}><b className="font-semibold">{num(v.after, dec)}</b> <span className="text-muted">of {num(v.limit, dec)} {v.unit}{broken ? ", exceeded" : ""}</span></span></div>
            {v.source && SOURCE[v.source] && <div className="text-[0.8125rem] text-muted">{SOURCE[v.source]}{v.ci_high !== undefined && `, 95% range ${num(v.ci_low ?? v.after, dec)} to ${num(v.ci_high, dec)}`}</div>}
            <div className="relative mt-1 h-2.5 rounded-sm bg-water-light" title={`Before ${num(v.before, dec)}, after ${num(v.after, dec)} ${v.unit}`}>
              <div className="absolute inset-y-0 right-0 rounded-r-sm bg-land" style={{ left: at(v.limit) }} />
              <div className="absolute inset-y-0 left-0 rounded-sm" style={{ width: at(v.after), background: broken ? "var(--red)" : q > 0.985 ? "var(--ink)" : "var(--blue)" }} />
              <div className="absolute -inset-y-0.5 w-0.5 bg-ink" style={{ left: at(v.limit) }} />
              {v.ci_high !== undefined && v.ci_low !== undefined && <div className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-magenta-text" style={{ left: at(v.ci_low), width: `calc(${at(v.ci_high)} - ${at(v.ci_low)})` }} />}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
export function Settings({ items, to = "Recommended" }: { items: (Lever & { from: number; to: number })[]; to?: string }) {
  return (
    <table className="data-table"><thead><tr><th>Setting</th><th className="num">Now</th><th className="num">{to}</th></tr></thead>
      <tbody>{items.map((v) => { const d = v.step < 0.1 ? 2 : 1; return <tr key={v.key}><td>{v.name}</td><td className="num text-muted">{signed(v.from, d)}</td><td className={`num ${v.to !== v.from ? "font-semibold text-magenta-text" : ""}`}>{v.to === v.from ? "unchanged" : `${signed(v.to, d)} ${v.unit}`}</td></tr>; })}</tbody></table>
  );
}
export function QuantityTable({ items }: { items: Quantity[] }) {
  return (
    <div className="overflow-x-auto"><table className="data-table"><thead><tr><th>Quantity</th><th className="num">Read</th><th className="num">ISO corrected</th><th className="num">New engine</th><th className="num">Deviation</th></tr></thead>
      <tbody>{items.map((g) => <tr key={g.key}><td title={g.explanation}>{g.name} <span className="text-muted">{g.unit}</span></td><td className="num text-muted">{num(g.raw, g.decimals)}</td><td className="num">{num(g.iso, g.decimals)}</td><td className="num text-muted">{num(g.expected, g.decimals)}</td>
        <td className={`num font-semibold ${g.status === "alarm" ? "text-red-text" : ""}`}>{g.status !== "ok" && g.delta !== null && <Icon name="problems" size={14} className="mr-1 inline align-[-2px]" />}{signed(g.delta, g.delta_decimals)}{g.delta_unit !== g.unit ? ` ${g.delta_unit}` : ""}</td></tr>)}</tbody></table></div>
  );
}
export function SavingsList({ savings }: { savings: Savings }) {
  if (!savings.items.length) return <p className="text-muted">No verified savings yet.</p>;
  return <ul>{savings.items.map((v) => <li key={v.id} className="flex items-baseline justify-between gap-4 border-b border-rule py-2 last:border-0"><span className="min-w-0"><VesselName id={v.vessel_id} name={v.vessel} className="text-lg" /> <span className="text-muted">{v.description}{v.simulated ? " (simulated)" : ""}</span></span><span className="whitespace-nowrap font-semibold text-green-text">{usd(v.usd_day)} a day{v.status === "provisional" && <span className="block text-right text-[0.8125rem] font-normal text-muted">Provisional: {num(v.g_kwh, 1)} ± {num(v.ci_95 ?? 0, 1)} g/kWh, 1 reading. Confirm with a second.</span>}</span></li>)}</ul>;
}
export function DraftMessage({ m }: { m: VesselMessage }) {
  const [copied, setCopied] = useState(false);
  return (
    <div><div className="field-label">To {m.recipient || "the Chief Engineer"}, {m.vessel}</div><div className="font-semibold">{m.subject}</div>
      <p className="my-2 max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-water-light p-3 text-[0.9375rem]">{m.text}</p>
      <div className="flex flex-wrap gap-2"><button className="btn btn-outline" onClick={async () => { await navigator.clipboard.writeText(`${m.subject}\n\n${m.text}`); setCopied(true); setTimeout(() => setCopied(false), 1800); }}><Icon name={copied ? "check" : "copy"} size={18} />{copied ? "Copied" : "Copy"}</button>
        <a className="btn btn-outline" href={`mailto:?subject=${encodeURIComponent(m.subject)}&body=${encodeURIComponent(m.text)}`}><Icon name="mail" size={18} />Open in email</a></div></div>
  );
}

export function CardView({ card, ask }: { card: Card; ask?: (t: string) => void }) {
  const c = "sheet p-4", d = card.data;
  switch (card.type) {
    case "ranking": return <div className={c}><Ranking vessels={d.vessels} /></div>;
    case "vessel": { const n = d as Vessel; return (
      <Link href={`/vessels/${n.id}`} className={`${c} block transition-colors hover:border-rule-strong`}><div className="flex flex-wrap items-baseline justify-between gap-2"><span className="sea-name text-2xl leading-tight">{n.name}</span><HealthBadge health={n.health} /></div>
        <div className="text-muted">{n.engine}, {n.route_name || vesselType(n.type)}</div>
        <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2"><div><dt className="field-label">SFOC</dt><dd className="font-semibold">{num(n.sfoc, 1)} g/kWh</dd></div><div><dt className="field-label">New engine</dt><dd className="font-semibold">{num(n.sfoc_expected, 1)} g/kWh</dd></div><div><dt className="field-label">Excess cost</dt><dd className="font-semibold">{n.reliable ? `${usd(n.waste.usd_day)} a day` : "to be checked"}</dd></div>{n.load ? <div><dt className="field-label">Load</dt><dd className="font-semibold">{num(n.load * 100)}%</dd></div> : null}</dl></Link>); }
    case "diagnosis": { const list = d as Diagnosis[]; return <div className="space-y-3">{list.slice(0, 3).map((x) => <div key={x.id} className={c}><DiagnosisCard d={x} compact /></div>)}
      {list.length > 3 && <div className={c}><ul>{list.slice(3).map((x) => <li key={x.id} className="flex justify-between gap-3 border-b border-rule py-1.5 last:border-0"><span><VesselName id={x.vessel_id} name={x.vessel} className="text-lg" /> <span className="text-muted">{x.name}</span></span><b className="whitespace-nowrap font-semibold">{x.family === "measurement" ? "" : usd(x.cost.usd_day)}</b></li>)}</ul></div>}</div>; }
    case "measurement": { const m = d.measurement as Measurement; return <div className={c}><div className="mb-2 flex flex-wrap items-baseline justify-between gap-2"><VesselName id={d.vessel_id} name={d.vessel} /><span className="text-muted">{day(m.taken_at, true)}, {num(m.load * 100)}% load</span></div><QuantityTable items={d.quantities} /></div>; }
    case "cylinders": return <div className={c}><div className="mb-3"><VesselName id={d.vessel_id} name={d.vessel} /></div><CylinderChart cylinders={d.cylinders} problems={d.problems} /></div>;
    case "trend": return <div className={c}><Heading id={d.vessel_id} name={d.vessel} what={`${d.name} (${d.unit}${d.relative ? " above or below the new engine" : ""})`} /><TrendChart data={d} /></div>;
    case "curve": return <div className={c}><Heading id={d.vessel_id} name={d.vessel} what={`${d.name} (${d.unit})`} /><CurveChart data={d} /></div>;
    case "comparison": return <div className={`${c} overflow-x-auto`}><Comparison vessels={d} /></div>;
    case "savings": return <div className={c}><SavingsList savings={d} /></div>;
    case "simulation": { const x = d as Simulation; return <div className={c}><div className="mb-3 flex flex-wrap items-baseline justify-between gap-2"><VesselName id={x.vessel_id} name={x.vessel} /><b className="text-lg font-semibold">{signed(x.delta_g_kwh, 1)} g/kWh</b></div><Limits constraints={x.constraints} /></div>; }
    case "interventions": return <div className={c}><ul>{(d as Intervention[]).slice(0, 8).map((i) => <li key={i.id} className="flex items-baseline justify-between gap-3 border-b border-rule py-2 last:border-0"><span className="min-w-0"><VesselName id={i.vessel_id} name={i.vessel} className="text-lg" /> {i.title}</span><span className={`whitespace-nowrap text-[0.9375rem] ${i.overdue ? "font-semibold text-red-text" : "text-muted"}`}>{i.status === "done" ? "done" : i.due_date ? `${i.overdue ? "overdue since" : "due"} ${day(i.due_date)}` : place(i.location)}</span></li>)}</ul></div>;
    case "optimization": { const o = d as Optimization; return <div className={`${c} space-y-4`}><div className="flex flex-wrap items-baseline justify-between gap-2"><VesselName id={o.vessel_id} name={o.vessel} />{o.changes && <span className="font-semibold text-green-text">{num(o.saving_g_kwh, 1)} g/kWh less, {usd(o.saving.usd_day)} a day</span>}</div>
      <EngineChart o={o} height={360} />{o.changes && <Settings items={o.adjustments} />}<Link href={`/optimize?vessel=${o.vessel_id}`} className="link inline-flex items-center gap-1.5 font-medium">Open with limits and steps <Icon name="arrow" size={16} /></Link></div>; }
    case "prices": return <div className={c}><table className="data-table"><tbody>{d.items.map((v: { key: string; name: string; value: number; unit: string }) => <tr key={v.key}><td>{v.name}</td><td className="num font-semibold">{num(v.value, v.value < 10 ? 3 : v.value % 1 ? 1 : 0)} {v.unit}</td></tr>)}</tbody></table></div>;
    case "reports": return <div className={c}><ul>{d.map((r: { id: string; title: string }) => <li key={r.id} className="border-b border-rule py-2 last:border-0"><Link className="link" href={`/reports/${r.id}`}>{r.title}</Link></li>)}</ul></div>;
    case "today": return <div className={c}><TodayList today={d} ask={ask} /></div>;
    case "navigate": return <Link href={d.href} className="btn btn-navi">Open {d.name}<Icon name="arrow" size={18} /></Link>;
    case "report": return <Link href={`/reports/${d.id}`} className={`${c} flex items-center gap-3 hover:border-rule-strong`}><Icon name="reports" size={26} className="text-magenta-text" /><span className="font-semibold">{d.title}</span><Icon name="arrow" className="ml-auto" /></Link>;
    case "message": return <div className={c}><DraftMessage m={d} /></div>;
    default: return null;
  }
}
function Heading({ id, name, what }: { id: string; name: string; what: string }) {
  return <div className="mb-2"><VesselName id={id} name={name} /><div className="text-[0.9375rem] text-muted">{what}</div></div>;
}
function Comparison({ vessels }: { vessels: Vessel[] }) {
  const rows: [string, (n: Vessel) => React.ReactNode][] = [["Excess cost a day", (n) => (n.reliable ? usd(n.waste.usd_day) : "to be checked")], ["SFOC (g/kWh)", (n) => num(n.sfoc, 1)], ["New engine (g/kWh)", (n) => num(n.sfoc_expected, 1)], ["Fuel a day", (n) => `${num(n.fuel_t_day, 1)} t`], ["Load", (n) => (n.load ? `${num(n.load * 100)}%` : "–")], ["CO₂ rating (estimate)", (n) => n.cii?.rating ?? "–"], ["Problem", (n) => n.problems[0]?.name ?? "none"]];
  return <table className="data-table max-sm:text-[0.875rem] max-sm:[&_td]:px-1.5 max-sm:[&_th]:px-1.5"><thead><tr><th />{vessels.map((n) => <th key={n.id}><VesselName id={n.id} name={n.name} className="text-lg text-ink" /></th>)}</tr></thead><tbody>{rows.map(([t, f]) => <tr key={t}><td className="text-muted">{t}</td>{vessels.map((n) => <td key={n.id} className="font-medium">{f(n)}</td>)}</tr>)}</tbody></table>;
}

export function TodayList({ today, ask }: { today: Today; ask?: (t: string) => void }) {
  const router = useRouter();
  if (!today.items.length) return <p className="text-muted">Nothing urgent: all vessels are in order.</p>;
  const chat = (v: Today["items"][number]) => (v.type === "confirmation" && v.chat_id ? `/?chat=${v.chat_id}` : null);
  return (
    <ul>{today.items.map((v, i) => (
      <li key={i} className="border-b border-rule last:border-0"><button disabled={!chat(v) && (!ask || !v.question)} onClick={() => { const to = chat(v); if (to) router.push(to); else if (v.question) ask?.(v.question); }} className="group flex w-full items-baseline justify-between gap-3 py-2.5 text-left">
        <span className="min-w-0">{v.vessel && <span className="sea-name block text-lg leading-tight group-hover:underline group-disabled:no-underline">{v.vessel}</span>}<span className="block text-[0.9375rem] text-muted">{v.text}</span>
          {!v.usd_day && v.value ? <span className={`mt-0.5 inline-block text-[0.875rem] font-semibold ${v.type === "confirmation" ? "rounded border border-land-border bg-land px-1.5 text-ink" : v.type === "due" ? "text-red-text" : v.type === "data" ? "rounded border border-rule-strong px-1.5 text-ink" : "text-muted"}`}>{v.value}</span> : null}</span>
        {v.usd_day ? <span className={`whitespace-nowrap font-semibold ${v.severity === "high" ? "text-red-text" : ""}`}>{usd(v.usd_day)}</span> : null}</button></li>))}</ul>
  );
}

const FINISHED: Record<string, [string, string]> = { executed: ["Done", "check"], confirmed: ["Done", "check"], undone: ["Undone", "close"], rejected: ["Not done", "close"], not_executed: ["Not done", "close"], expired: ["Expired", "close"], superseded: ["Replaced by a newer one", "close"], error: ["Failed", "problems"], running: ["In progress", "unknown"] };
export function ActionCard({ action: a, update }: { action: Action; update: (a: Action) => void }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const send = async (what: "confirm" | "reject" | "undo") => {
    setBusy(true); setError("");
    try { update(await api<Action>(`actions/${a.action_id}/${what}`, { method: "POST" })); notify(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  if (a.status === "pending") return (
    <div data-pending className="rounded-[10px] border border-land-border bg-land p-4">
      <div className="font-narrow text-[0.9375rem] font-medium">Needs your ok</div><div className="text-lg font-semibold leading-snug">{a.label || a.title}</div>
      {a.details.length > 0 && <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-5 gap-y-1 text-[0.9375rem]">{a.details.map((d, i) => <div key={i} className="contents"><dt className="opacity-80">{d.name}</dt><dd className="font-medium">{d.value}</dd></div>)}</dl>}
      <div className="mt-3 flex gap-2"><button className="btn btn-solid" disabled={busy} onClick={() => send("confirm")}>{busy ? "One moment…" : "Yes, go ahead"}</button><button className="btn btn-outline !border-ink/40 hover:!bg-black/5" disabled={busy} onClick={() => send("reject")}>No</button></div>
      {error && <p role="alert" className="mt-2 font-medium text-red-text">{error}</p>}
    </div>
  );
  const [t, i] = FINISHED[a.status] ?? [a.status, "unknown"], ok = a.status === "executed" || a.status === "confirmed";
  return (
    <div className="sheet flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5"><span className={`badge ${ok ? "text-green-text" : "text-muted"}`}><Icon name={i} size={18} />{t}</span><span className={`min-w-0 flex-1 basis-40 ${ok ? "" : "text-muted"}`}>{a.label || a.title}</span>
      {a.undoable && <button className="btn btn-quiet !min-h-8" disabled={busy} onClick={() => send("undo")}>Undo</button>}{error && <p role="alert" className="w-full text-red-text">{error}</p>}</div>
  );
}
