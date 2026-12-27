"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, notify } from "@/lib/api";
import { day, num, place, signed, usd, vesselType } from "@/lib/format";
import type { Action, Card, Constraint, Diagnosis, Intervention, Lever, Measurement, Optimization, Quantity, Savings, Simulation, Today, Totals, Vessel, VesselMessage } from "@/lib/types";
import { Confidence, HealthBadge, Money, OriginTag, Problem, Severity, VesselName } from "./Primitives";
import { EngineChart } from "./EngineChart";
import { CurveChart, CylinderChart, TrendChart } from "./Charts";
import { Icon } from "./Icons";

/** The waste of the fleet as one bar, one piece per vessel: shows at once whether to act on one ship or on all. */
export function WasteStrip({ vessels, className = "" }: { vessels: Vessel[]; className?: string }) {
  const list = vessels.filter((v) => v.waste.usd_day > 0).sort((a, b) => b.waste.usd_day - a.waste.usd_day), total = list.reduce((s, v) => s + v.waste.usd_day, 0);
  if (!total) return null;
  const some = (h: boolean) => list.some((v) => (v.health === "alarm") === h);
  return (
    <div className={className}><ul aria-label="Fuel wasted, by vessel" className="flex gap-0.5">
      {list.map((v) => { const share = v.waste.usd_day / total; return (
        <li key={v.id} className="min-w-1.5" style={{ flex: `${share} 1 0` }} title={`${v.name}: ${usd(v.waste.usd_day)} a day`}>
          <Link href={`/vessels/${v.id}`} className="group block" aria-label={`${v.name}: ${usd(v.waste.usd_day)} a day wasted`}>
            <span className="block h-4 rounded-[2px] transition-opacity group-hover:opacity-80" style={{ background: v.health === "alarm" ? "var(--red)" : "var(--data)" }} />
            {share > 0.17 && <span aria-hidden="true" className="mt-1.5 block"><span className="ship-name block truncate text-[0.6875rem] sm:text-[0.75rem]">{v.name}</span><span className="narrow block text-[0.8125rem] text-muted">{num(share * 100)}%</span></span>}
          </Link>
        </li>); })}
    </ul>
      <p className="mt-2 flex flex-wrap gap-x-4 text-[0.8125rem] text-muted">{some(true) && <span className="flex items-center gap-1.5"><span aria-hidden="true" className="size-2.5 rounded-[2px] bg-red" />High waste</span>}{some(false) && <span className="flex items-center gap-1.5"><span aria-hidden="true" className="size-2.5 rounded-[2px] bg-data" />To watch</span>}</p></div>
  );
}

export function Ranking({ vessels, max }: { vessels: Vessel[]; max?: number }) {
  const top = Math.max(1, ...vessels.map((n) => n.waste.usd_day));
  return (
    <ul>
      {vessels.slice(0, max).map((n) => (
        <li key={n.id} className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1.5 border-b border-rule py-2.5 last:border-0 sm:grid-cols-[9rem_1fr_auto]">
          <VesselName id={n.id} name={n.name} className="text-[0.875rem]" />
          <span className="min-w-0 max-sm:order-last max-sm:col-span-2">
            {n.waste.usd_day > 0 ? <span className="mb-1 block h-2 rounded-r-[3px]" style={{ width: `${Math.max(1.5, (n.waste.usd_day / top) * 100)}%`, background: n.health === "alarm" ? "var(--red)" : "var(--data)" }} /> : null}
            <span className="block truncate text-[0.875rem] text-muted">{n.problems[0]?.name ?? (n.health === "no_data" ? "Waiting for the first file" : "No problem found")}</span>
          </span>
          <span className="figure text-right text-[1.0625rem]">{n.health === "data" || n.health === "no_data" || !n.waste.usd_day ? <HealthBadge health={n.health} /> : usd(n.waste.usd_day)}</span>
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
  const top = Math.max(...d.evidence.map((p) => p.weight), 1), measured = d.family === "measurement";
  return (
    <article className="@container">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div className="min-w-0">{!hideVessel && <VesselName id={d.vessel_id} name={d.vessel} className="text-[0.875rem]" />}
          <h3 className="text-[1.1875rem] font-semibold leading-snug">{d.name}</h3>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1"><Severity level={d.severity} />{d.status === "in_progress" && <span className="badge text-ink"><Icon name="interventions" size={16} />Job planned</span>}{d.fault === "unknown_anomaly" && <span className="badge text-amber-text"><Icon name="unknown" size={16} />Cause not recognised</span>}{measured && <HealthBadge health="data" />}</div></div>
        {!measured && <div className="@md:text-right"><div className="field-label flex items-center gap-2 @md:justify-end">Costs <OriginTag kind="estimate" /></div><div className="mt-1">{d.cost.usd_day ? <><span className="figure text-2xl leading-none">{usd(d.cost.usd_day)}</span><span className="narrow text-muted"> a day</span><Range cost={d.cost} /></> : <span className="font-semibold">little, for now</span>}</div></div>}
      </div>
      <p className="mt-3 max-w-[68ch]">{d.plain}</p>
      <div className="mt-4 grid gap-x-10 gap-y-4 @xl:grid-cols-2">
        <div className="space-y-3"><div><div className="field-label">What to do</div><p className="font-medium">{d.remedy}</p></div>{!compact && <div><div className="field-label">Check first</div><p>{d.check}</p></div>}
          <dl className="flex flex-wrap gap-x-8 gap-y-2"><div><dt className="field-label">Where</dt><dd className="font-medium">{place(d.location)}</dd></div><div><dt className="field-label">Time</dt><dd className="font-medium">{d.duration}</dd></div></dl></div>
        {d.evidence.length > 0 && <div><div className="field-label mb-1.5">What shows it, compared with the new engine</div>
          <ul className="space-y-2">{d.evidence.slice(0, compact ? 3 : 5).map((p) => <li key={p.key}><div className="flex justify-between gap-3 text-[0.9375rem] leading-snug"><span className="min-w-0">{p.name}</span><b className="figure whitespace-nowrap text-base">{signed(p.delta, Number.isInteger(p.delta) ? 0 : Math.abs(p.delta) < 1 ? 2 : 1)} {p.unit}</b></div><div className="mt-1 h-1 rounded-full bg-rule" title="How much this reading weighs in the diagnosis"><div className="h-1 rounded-full bg-data" style={{ width: `${Math.min(100, (p.weight / top) * 100)}%` }} /></div></li>)}</ul></div>}
      </div>
      <dl className="mt-4 flex flex-wrap items-baseline gap-x-3 gap-y-1 border-t border-rule pt-3 text-[0.875rem]"><dt className="text-muted">Model confidence</dt><dd><Confidence match={d.match} value={d.confidence} /></dd>
        {!measured && d.fault !== "fouled_hull" && <dd className="w-full text-[0.8125rem] text-muted">Based on generic engine fault signatures; verify on board before opening machinery.</dd>}</dl>
      {children}
    </article>
  );
}

const SOURCE: Record<string, string> = { measured_gp: "Learned from measurements", simulated_sensor: "Simulated test-bed sensor", technical_file: "Technical File limit", analytical_unmeasured: "Estimate, not measured: verify against the Technical File", twin: "Estimate from the engine model" };
/** Each quantity against its load line: the hatched part is beyond the engine limit. */
export function Limits({ constraints }: { constraints: Constraint[] }) {
  return (
    <ul className="space-y-4">
      {constraints.map((v) => {
        const q = Math.min(1, v.after / v.limit), at = (x: number) => `${Math.max(0, Math.min(100, (x / v.limit / 1.08) * 100))}%`, broken = v.after > v.limit, close = !broken && q > 0.985;
        const dec = v.unit === "°C" ? 0 : 1;
        return (
          <li key={v.key}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-3"><span className="font-medium">{v.name}</span><span className={broken ? "text-red-text" : ""}><b className="figure text-[1.0625rem]">{num(v.after, dec)}</b> <span className={`narrow ${broken ? "font-semibold" : "text-muted"}`}>of {num(v.limit, dec)} {v.unit}{broken ? ", exceeded" : ""}</span></span></div>
            <div className="relative mt-1.5 h-2.5" title={`Before ${num(v.before, dec)}, after ${num(v.after, dec)} ${v.unit}`}>
              <div className="absolute inset-y-0 left-0 rounded-l-[2px] bg-rule" style={{ width: at(v.limit) }} />
              <div className="absolute inset-y-0 right-0 rounded-r-[2px] border border-l-0 border-[var(--forbidden-line)]" style={{ left: at(v.limit), background: "repeating-linear-gradient(135deg, var(--forbidden-line) 0 1px, transparent 1px 4px)" }} />
              <div className="absolute inset-y-0 left-0 rounded-l-[2px]" style={{ width: at(v.after), background: broken ? "var(--red)" : close ? "var(--amber)" : "var(--data)" }} />
              {v.ci_high !== undefined && v.ci_low !== undefined && <div className="absolute top-1/2 h-0.5 min-w-0.5 -translate-y-1/2 bg-ink" style={{ left: at(v.ci_low), width: `calc(${at(v.ci_high)} - ${at(v.ci_low)})` }} />}
              <div className="absolute -inset-y-1 w-[3px] -translate-x-1/2 bg-ink" style={{ left: at(v.limit) }} />
            </div>
            {(close || (v.source && SOURCE[v.source])) && <div className="mt-1 text-[0.8125rem] text-muted">{close && <b className="font-semibold text-amber-text">Close to the limit. </b>}{v.source && SOURCE[v.source]}{v.source && v.ci_high !== undefined && `, 95% range ${num(v.ci_low ?? v.after, dec)} to ${num(v.ci_high, dec)}`}</div>}
          </li>
        );
      })}
    </ul>
  );
}
export function Settings({ items, to = "Recommended" }: { items: (Lever & { from: number; to: number })[]; to?: string }) {
  return (
    <table className="data-table flush"><thead><tr><th>Setting</th><th className="num">Now</th><th className="num">{to}</th></tr></thead>
      <tbody>{items.map((v) => { const d = v.step < 0.1 ? 2 : 1; return <tr key={v.key}><td>{v.name}</td><td className="num text-muted">{signed(v.from, d)}</td><td className={`num ${v.to !== v.from ? "text-base font-semibold text-magenta-text" : "text-muted"}`}>{v.to === v.from ? "unchanged" : `${signed(v.to, d)} ${v.unit}`}</td></tr>; })}</tbody></table>
  );
}
export function QuantityTable({ items }: { items: Quantity[] }) {
  return (
    <div className="overflow-x-auto"><table className="data-table"><thead><tr><th>Quantity</th><th className="num max-sm:hidden">Read</th><th className="num"><span className="max-sm:hidden">ISO corrected</span><span className="sm:hidden">ISO</span></th><th className="num"><span className="max-sm:hidden">New engine</span><span className="sm:hidden">New</span></th><th className="num">Deviation</th></tr></thead>
      <tbody>{items.map((g) => <tr key={g.key}><td title={g.explanation}>{g.name} <span className="narrow whitespace-nowrap text-muted">{g.unit}</span></td><td className="num text-muted max-sm:hidden">{num(g.raw, g.decimals)}</td><td className="num">{num(g.iso, g.decimals)}</td><td className="num text-muted">{num(g.expected, g.decimals)}</td>
        <td className={`num ${g.status === "alarm" ? "font-semibold text-red-text" : g.status !== "ok" ? "font-semibold" : ""}`}>{g.status !== "ok" && g.delta !== null && <><Icon name="problems" size={14} className="mr-1 inline align-[-2px]" /><span className="sr-only">{g.status === "alarm" ? "Alarm: " : "To watch: "}</span></>}{signed(g.delta, g.delta_decimals)}{g.delta_unit !== g.unit ? ` ${g.delta_unit}` : ""}</td></tr>)}</tbody></table></div>
  );
}
export function SavingValue({ totals: t, className }: { totals: Totals; className: string }) {
  const provisional = t.saving_provisional_usd_day ?? 0, verified = t.saving_usd_day - provisional;
  return <><Money value={verified} className={`${className} ${verified > 0 ? "text-green-text" : ""}`} />{provisional > 0 && <span className="mt-1.5 flex items-center gap-1.5 text-[0.8125rem] text-amber-text"><Icon name="watch" size={14} />{usd(provisional)} a day provisional</span>}</>;
}
export function SavingsList({ savings }: { savings: Savings }) {
  if (!savings.items.length) return <p className="py-2 text-muted">No savings measured yet.</p>;
  return <ul>{savings.items.map((v) => { const provisional = v.status === "provisional"; return <li key={v.id} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-b border-rule py-3 last:border-0"><span className="min-w-0 flex-1 basis-56"><VesselName id={v.vessel_id} name={v.vessel} className="text-[0.875rem]" /><span className="block">{v.description}</span><span className="mt-1 flex flex-wrap gap-1.5">{provisional ? <span className="badge text-amber-text"><Icon name="watch" size={15} />Provisional</span> : <OriginTag kind="verified" />}{v.simulated && <OriginTag kind="simulated" />}</span></span>
    <span className="sm:text-right"><span className={`figure text-lg ${provisional ? "" : "text-green-text"}`}>{usd(v.usd_day)}</span><span className="narrow text-muted"> a day</span>{provisional && <span className="block max-w-72 text-[0.8125rem] text-muted">{num(v.g_kwh, 1)} ± {num(v.ci_95 ?? 0, 1)} g/kWh from 1 reading. Confirm with a second.</span>}</span></li>; })}</ul>;
}
export function DraftMessage({ m }: { m: VesselMessage }) {
  const [copied, setCopied] = useState(false);
  return (
    <div><div className="field-label">To {m.recipient || "the Chief Engineer"}, {m.vessel}</div><div className="font-semibold">{m.subject}</div>
      <p className="my-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-md border border-rule bg-wash p-3.5">{m.text}</p>
      <div className="flex flex-wrap gap-2"><button className="btn btn-outline" onClick={async () => { await navigator.clipboard.writeText(`${m.subject}\n\n${m.text}`); setCopied(true); setTimeout(() => setCopied(false), 1800); }}><Icon name={copied ? "check" : "copy"} size={18} />{copied ? "Copied" : "Copy"}</button>
        <a className="btn btn-outline" href={`mailto:?subject=${encodeURIComponent(m.subject)}&body=${encodeURIComponent(m.text)}`}><Icon name="mail" size={18} />Open in email</a></div></div>
  );
}

export function CardView({ card, ask }: { card: Card; ask?: (t: string) => void }) {
  const c = "sheet p-4", d = card.data;
  switch (card.type) {
    case "ranking": return <div className={c}><Ranking vessels={d.vessels} /></div>;
    case "vessel": { const n = d as Vessel; return (
      <Link href={`/vessels/${n.id}`} className={`${c} block transition-colors hover:border-muted`}><div className="flex flex-wrap items-baseline justify-between gap-2"><span className="ship-name text-lg leading-tight">{n.name}</span><HealthBadge health={n.health} /></div>
        <div className="text-muted">{n.engine}, {n.route_name || vesselType(n.type)}</div>
        <dl className="mt-4 grid grid-cols-2 gap-x-7 gap-y-3 border-t border-rule pt-3 sm:grid-cols-4 [&_dd]:mt-0.5"><div><dt className="field-label">SFOC</dt><dd className="font-semibold">{num(n.sfoc, 1)} g/kWh</dd></div><div><dt className="field-label">New engine</dt><dd className="font-semibold">{num(n.sfoc_expected, 1)} g/kWh</dd></div><div><dt className="field-label">Excess cost</dt><dd className="font-semibold">{n.reliable ? `${usd(n.waste.usd_day)} a day` : "to be checked"}</dd></div>{n.load ? <div><dt className="field-label">Load</dt><dd className="font-semibold">{num(n.load * 100)}%</dd></div> : null}</dl></Link>); }
    case "diagnosis": { const list = d as Diagnosis[]; return <div className="space-y-3">{list.slice(0, 3).map((x) => <div key={x.id} className={c}><DiagnosisCard d={x} compact /></div>)}
      {list.length > 3 && <div className={c}><ul>{list.slice(3).map((x) => <li key={x.id} className="flex justify-between gap-3 border-b border-rule py-1.5 last:border-0"><span><VesselName id={x.vessel_id} name={x.vessel} className="text-[0.8125rem]" /> <span className="text-muted">{x.name}</span></span><b className="whitespace-nowrap font-semibold">{x.family === "measurement" ? "" : usd(x.cost.usd_day)}</b></li>)}</ul></div>}</div>; }
    case "measurement": { const m = d.measurement as Measurement; return <div className="sheet"><div className="flex flex-wrap items-baseline justify-between gap-2 px-4 pb-1 pt-4"><VesselName id={d.vessel_id} name={d.vessel} /><span className="text-muted">{day(m.taken_at, true)}, {num(m.load * 100)}% load</span></div><QuantityTable items={d.quantities} /></div>; }
    case "cylinders": return <div className={c}><div className="mb-3"><VesselName id={d.vessel_id} name={d.vessel} /></div><CylinderChart cylinders={d.cylinders} problems={d.problems} /></div>;
    case "trend": return <div className={c}><Heading id={d.vessel_id} name={d.vessel} what={`${d.name} (${d.unit}${d.relative ? " above or below the new engine" : ""})`} /><TrendChart data={d} /></div>;
    case "curve": return <div className={c}><Heading id={d.vessel_id} name={d.vessel} what={`${d.name} (${d.unit})`} /><CurveChart data={d} /></div>;
    case "comparison": return <div className={`${c} overflow-x-auto`}><Comparison vessels={d} /></div>;
    case "savings": return <div className={c}><SavingsList savings={d} /></div>;
    case "simulation": { const x = d as Simulation; return <div className={c}><div className="mb-3 flex flex-wrap items-baseline justify-between gap-2"><VesselName id={x.vessel_id} name={x.vessel} /><span className="flex items-center gap-2"><OriginTag kind="estimate" /><b className="figure text-xl">{signed(x.delta_g_kwh, 1)} g/kWh</b></span></div><Limits constraints={x.constraints} /></div>; }
    case "interventions": return <div className={c}><ul>{(d as Intervention[]).slice(0, 8).map((i) => <li key={i.id} className="flex items-baseline justify-between gap-3 border-b border-rule py-2 last:border-0"><span className="min-w-0"><VesselName id={i.vessel_id} name={i.vessel} className="mr-1.5 text-[0.8125rem]" /> {i.title}</span><span className={`whitespace-nowrap text-[0.9375rem] ${i.overdue ? "font-semibold text-red-text" : "text-muted"}`}>{i.status === "done" ? "done" : i.due_date ? `${i.overdue ? "overdue since" : "due"} ${day(i.due_date)}` : place(i.location)}</span></li>)}</ul></div>;
    case "optimization": { const o = d as Optimization; return <div className={`${c} space-y-4`}><div className="flex flex-wrap items-baseline justify-between gap-2"><VesselName id={o.vessel_id} name={o.vessel} />{o.changes && <OriginTag kind="proposal" />}</div>
      {o.changes && <><p className="flex flex-wrap items-baseline gap-x-2"><span className="figure text-2xl leading-none">{num(o.saving_g_kwh, 1)} g/kWh less</span><span className="text-muted">about {usd(o.saving.usd_day)} a day, estimated</span></p><Settings items={o.adjustments} /></>}
      <EngineChart o={o} height={340} /><Link href={`/optimize?vessel=${o.vessel_id}`} className="link inline-flex items-center gap-1.5 font-medium">Open with limits and steps <Icon name="arrow" size={16} /></Link></div>; }
    case "prices": return <div className={c}><table className="data-table flush"><tbody>{d.items.map((v: { key: string; name: string; value: number; unit: string }) => <tr key={v.key}><td>{v.name}</td><td className="num font-semibold">{num(v.value, v.value < 10 ? 3 : v.value % 1 ? 1 : 0)} {v.unit}</td></tr>)}</tbody></table></div>;
    case "reports": return <div className={c}><ul>{d.map((r: { id: string; title: string }) => <li key={r.id} className="border-b border-rule py-2 last:border-0"><Link className="link" href={`/reports/${r.id}`}>{r.title}</Link></li>)}</ul></div>;
    case "today": return <div className={c}><TodayList today={d} ask={ask} /></div>;
    case "navigate": return <Link href={d.href} className="btn btn-navi">Open {d.name}<Icon name="arrow" size={18} /></Link>;
    case "report": return <Link href={`/reports/${d.id}`} className={`${c} flex items-center gap-3 hover:border-muted`}><Icon name="reports" size={24} className="text-muted" /><span className="font-semibold">{d.title}</span><Icon name="arrow" className="ml-auto" /></Link>;
    case "message": return <div className={c}><DraftMessage m={d} /></div>;
    default: return null;
  }
}
function Heading({ id, name, what }: { id: string; name: string; what: string }) {
  return <div className="mb-2"><VesselName id={id} name={name} /><div className="text-[0.9375rem] text-muted">{what}</div></div>;
}
function Comparison({ vessels }: { vessels: Vessel[] }) {
  const rows: [string, (n: Vessel) => React.ReactNode][] = [["Excess cost a day", (n) => (n.reliable ? usd(n.waste.usd_day) : "to be checked")], ["SFOC (g/kWh)", (n) => num(n.sfoc, 1)], ["New engine (g/kWh)", (n) => num(n.sfoc_expected, 1)], ["Fuel a day", (n) => `${num(n.fuel_t_day, 1)} t`], ["Load", (n) => (n.load ? `${num(n.load * 100)}%` : "–")], ["CO₂ rating (estimate)", (n) => n.cii?.rating ?? "–"], ["Problem", (n) => n.problems[0]?.name ?? "none"]];
  return <table className="data-table flush max-sm:text-[0.875rem]"><thead><tr><th />{vessels.map((n) => <th key={n.id}><VesselName id={n.id} name={n.name} className="text-[0.8125rem] text-ink" /></th>)}</tr></thead><tbody>{rows.map(([t, f]) => <tr key={t}><td className="text-muted">{t}</td>{vessels.map((n) => <td key={n.id} className="font-medium">{f(n)}</td>)}</tr>)}</tbody></table>;
}

const TODAY_VALUE: Record<string, [string, string]> = { confirmation: ["watch", "text-amber-text"], data: ["sensor", "text-amber-text"], due: ["interventions", "text-red-text"] };
export function TodayList({ today, ask, max }: { today: Today; ask?: (t: string) => void; max?: number }) {
  const router = useRouter();
  if (!today.items.length) return <p className="text-muted">Nothing urgent: all vessels are in order.</p>;
  const chat = (v: Today["items"][number]) => (v.type === "confirmation" && v.chat_id ? `/?chat=${v.chat_id}` : null);
  return (
    <ul className="-mx-2">{today.items.slice(0, max).map((v, i) => { const [icon, tone] = TODAY_VALUE[v.type] ?? ["arrow", "text-muted"]; return (
      <li key={i} className="border-b border-rule last:border-0"><button disabled={!chat(v) && (!ask || !v.question)} onClick={() => { const to = chat(v); if (to) router.push(to); else if (v.question) ask?.(v.question); }} className="flex w-full items-baseline justify-between gap-3 rounded-md px-2 py-2.5 text-left transition-colors enabled:hover:bg-tint">
        <span className="min-w-0">{v.vessel && <span className="ship-name block text-[0.8125rem] leading-snug">{v.vessel}</span>}<span className={`block text-[0.9375rem] leading-snug ${v.vessel ? "text-muted" : "font-medium"}`}>{v.text}</span>
          {!v.usd_day && v.value ? <span className={`badge mt-1 ${tone}`}><Icon name={icon} size={15} />{v.value}</span> : null}</span>
        {v.usd_day ? <span className={`figure whitespace-nowrap text-[1.0625rem] ${v.severity === "high" ? "text-red-text" : ""}`}>{usd(v.usd_day)}</span> : null}</button></li>); })}</ul>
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
    <div data-pending className="overflow-hidden rounded-lg border border-amber-line bg-sheet">
      <div className="flex items-center gap-2 bg-amber-tint px-4 py-2 text-[0.875rem] font-semibold text-amber-text"><Icon name="watch" size={17} />Needs your ok</div>
      <div className="p-4"><div className="text-lg font-semibold leading-snug">{a.label || a.title}</div>
        {a.details.length > 0 && <dl className="mt-2.5 grid gap-x-6 sm:grid-cols-[auto_1fr] sm:gap-y-1.5">{a.details.map((d, i) => <div key={i} className="contents"><dt className="text-muted">{d.name}</dt><dd className="font-semibold max-sm:mb-2">{d.value}</dd></div>)}</dl>}
        <div className="mt-4 flex gap-2"><button className="btn btn-solid" disabled={busy} onClick={() => send("confirm")}>{busy ? "One moment…" : "Yes, go ahead"}</button><button className="btn btn-outline" disabled={busy} onClick={() => send("reject")}>No</button></div>
        {error && <div className="mt-3"><Problem>{error}</Problem></div>}</div>
    </div>
  );
  const [t, i] = FINISHED[a.status] ?? [a.status, "unknown"], ok = a.status === "executed" || a.status === "confirmed";
  return (
    <div className="sheet flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5"><span className={`badge ${ok ? "text-green-text" : "text-muted"}`}><Icon name={i} size={18} />{t}</span><span className={`min-w-0 flex-1 basis-40 ${ok ? "" : "text-muted"}`}>{a.label || a.title}</span>
      {a.undoable && <button className="btn btn-outline btn-sm" disabled={busy} onClick={() => send("undo")}>Undo</button>}{error && <p role="alert" className="w-full text-red-text">{error}</p>}</div>
  );
}
