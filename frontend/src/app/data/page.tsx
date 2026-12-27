"use client";

import { useSearchParams } from "next/navigation";
import { Fragment, useRef, useState } from "react";
import { Loading, Section, PageError, PageHeader, Empty, Modal, Problem } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { ManualMeasurement } from "@/components/ManualMeasurement";
import { api, notify, useData } from "@/lib/api";
import { capitalize, day, num, signed } from "@/lib/format";
import type { AppStatus, Measurement, MeasurementFile, Vessel, VesselDetail } from "@/lib/types";

const STATUS: Record<string, string> = { imported: "Read", read: "To be confirmed", error: "Not read", discarded: "Discarded" };

export default function DataPage() {
  const q = useSearchParams(), { data: files, error, reload } = useData<MeasurementFile[]>("files"), { data: fleet } = useData<{ vessels: Vessel[] }>("fleet"), { data: status } = useData<AppStatus>("status");
  const [over, setOver] = useState(false), [failure, setFailure] = useState(""), [busy, setBusy] = useState(false), [chosen, setChosen] = useState(q.get("vessel") ?? ""), picker = useRef<HTMLInputElement>(null);
  const vesselId = chosen || fleet?.vessels[0]?.id, { data: measurements } = useData<Measurement[]>(vesselId ? `vessels/${vesselId}/measurements` : null);
  const [adding, setAdding] = useState(false), [opened, setOpened] = useState(""), [removing, setRemoving] = useState<Measurement | null>(null), [problem, setProblem] = useState("");
  const { data: vesselDetail } = useData<VesselDetail>(vesselId ? `vessels/${vesselId}` : null);
  const change = async (f: () => Promise<unknown>) => { setProblem(""); try { await f(); notify(); } catch (e) { setProblem((e as Error).message); } };
  if (error && !files) return <PageError error={error} retry={reload} />;
  if (!files || !fleet) return <Loading />;
  const upload = async (l: FileList | null) => { setFailure(""); setBusy(true); for (const x of [...(l ?? [])]) { const form = new FormData(); form.append("file", x); try { await api("files", { form }); } catch (e) { setFailure(`${x.name}: ${(e as Error).message}`); } } setBusy(false); if (picker.current) picker.current.value = ""; reload(); };
  const demo = fleet.vessels.filter((n) => n.is_demo && n.last_measurement), closed = (x: MeasurementFile) => ["imported", "discarded"].includes(x.status), open = files.filter((x) => !closed(x)), done = files.filter(closed);
  return (
    <>
      <PageHeader title="Data" subtitle="Engine measurements, from a CSV or Excel file. NAVI recognises the columns by itself, in English and Italian, and converts the units." />
      <div className="mb-10 grid gap-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-7 text-center transition-colors ${over ? "border-data bg-tint" : "border-rule-strong bg-sheet"}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}>
          <input ref={picker} type="file" hidden multiple accept=".csv,.xlsx,.txt,.tsv" onChange={(e) => upload(e.target.files)} /><Icon name="data" size={30} className="mb-2 text-muted" />
          <p className="text-lg font-semibold">{busy ? "Reading the file…" : "Drop the measurements here"}</p><p className="mb-4 text-muted">or choose them from your computer</p><button className="btn btn-solid" onClick={() => picker.current?.click()} disabled={busy}>Choose a file</button>
          {failure && <div className="mt-4 w-full text-left"><Problem>{failure}</Problem></div>}</div>
        <div className="sheet p-4 sm:p-5"><h2 className="font-semibold">Files to start from</h2>
          <dl className="mt-2">
            <Files title="Engine measurements"><a className="link" href="/api/v1/template.csv">Empty template</a>{demo.length > 0 && <a className="link" href={`/api/v1/sample.csv?vessel_id=${demo.find((n) => n.id === "tramontana")?.id ?? demo[0].id}`}>Sample file</a>}</Files>
            {demo.length > 0 && <Files title="Shop test, the engine when new"><a className="link" href="/api/v1/sample-shop-test.csv">Sample shop test</a></Files>}
            <Files title="Daily noon reports"><a className="link" href="/api/v1/noon-template.csv">Empty template</a>{vesselId && <a className="link" href={`/api/v1/sample-noon.csv?vessel_id=${vesselId}`}>Sample for the vessel below</a>}</Files>
            {status && <Files title="Watched folder: files put here are read by themselves"><code className="text-[0.8125rem] text-ink [overflow-wrap:anywhere]">{status.inbox}</code></Files>}
          </dl></div>
      </div>
      {open.length > 0 && <Section title="To check"><ul className="space-y-3">{open.map((x) => <OpenFile key={x.id} x={x} vessels={fleet.vessels} />)}</ul></Section>}
      <Section title="Measurements" actions={<div className="flex flex-wrap items-center gap-2">{vesselId && <button className="btn btn-outline" onClick={() => setAdding(true)}>Add measurement manually</button>}<select className="field !w-auto" aria-label="Vessel" value={vesselId} onChange={(e) => setChosen(e.target.value)}>{fleet.vessels.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</select></div>}>
        {problem && <div className="mb-3"><Problem>{problem}</Problem></div>}
        {measurements?.length ? <div className="sheet overflow-x-auto"><table className="data-table"><thead><tr><th>Date</th><th className="num">Load</th><th className="num">Power</th><th className="num">ISO SFOC</th><th>Data quality</th><th>Source</th></tr></thead><tbody>{measurements.map((m) => <Fragment key={m.id}><tr><td className="whitespace-nowrap"><button className="flex items-center gap-1.5 font-medium hover:underline" aria-expanded={opened === m.id} onClick={() => setOpened(opened === m.id ? "" : m.id)}><Icon name="down" size={15} className={`text-muted transition-transform ${opened === m.id ? "" : "-rotate-90"}`} />{day(m.taken_at, true)}</button></td><td className="num">{num(m.load * 100)}%</td><td className="num">{num(m.power_kw)} kW</td><td className="num font-semibold">{num(m.sfoc, 1)}</td><td>{m.flagged ? <span className="badge text-amber-text"><Icon name="unknown" size={16} />Flagged by you</span> : m.reliable ? <span className="badge text-muted"><Icon name="check" size={16} />Consistent</span> : <span className="badge text-amber-text"><Icon name="sensor" size={16} />Doubtful data</span>}</td><td className="text-muted">{m.file_name ?? capitalize(m.source.replace(/_/g, " "))}</td></tr>
          {opened === m.id && <tr><td colSpan={6} className="bg-wash"><p className="field-label mb-2">Values read, and in brackets how far they are from the new engine</p><dl className="grid grid-cols-2 gap-x-6 gap-y-3 py-1 sm:grid-cols-4">{Object.entries(m.values).map(([k, v]) => <div key={k}><dt className="field-label">{k.replace(/_/g, " ")}</dt><dd className="tabular-nums">{num(v, 2)}{m.deviations[k] !== undefined && <span className="text-muted"> ({signed(m.deviations[k], 1)})</span>}</dd></div>)}</dl>
            {m.warnings.map((w) => <p key={w} className="notice mt-3">{w}</p>)}
            <div className="mt-3 flex flex-wrap gap-2"><button className="btn btn-outline btn-sm" onClick={() => change(() => api(`vessels/${vesselId}/measurements/${m.id}`, { method: "PATCH", body: { flagged_unreliable: !m.flagged, flag_reason: "Flagged on the Data page" } }))}>{m.flagged ? "Remove the flag" : "Flag as unreliable"}</button><button className="btn btn-quiet btn-sm" onClick={() => setRemoving(m)}>Delete measurement</button></div></td></tr>}
        </Fragment>)}</tbody></table></div> : measurements ? <Empty icon="data" title="This vessel has no measurements yet">Drop a file above, or type the values in.</Empty> : null}
        {vesselId && !!measurements?.length && <a className="link mt-2 inline-block text-[0.9375rem]" href={`/api/v1/vessels/${vesselId}/measurements.csv`}>Download as CSV</a>}
      </Section>
      {adding && vesselId && vesselDetail && <Modal title={`Add a measurement: ${vesselDetail.name}`} close={() => setAdding(false)}><ManualMeasurement vesselId={vesselId} cylinders={vesselDetail.engine_card.cylinders} done={() => setAdding(false)} /></Modal>}
      {removing && <Modal title="Delete this measurement?" close={() => setRemoving(null)}><p>{day(removing.taken_at, true)}. What it changed in the problems and savings is taken back. It cannot be undone.</p><div className="mt-5 flex gap-2"><button className="btn btn-danger" onClick={async () => { const id = removing.id; setRemoving(null); await change(() => api(`vessels/${vesselId}/measurements/${id}`, { method: "DELETE" })); }}>Delete</button><button className="btn btn-outline" onClick={() => setRemoving(null)}>Keep it</button></div></Modal>}
      {done.length > 0 && <Section title="Files read"><ul className="sheet px-4">{done.map((x) => <li key={x.id} className="flex flex-wrap justify-between gap-x-4 border-b border-rule py-2.5 last:border-0"><span className="min-w-0 [overflow-wrap:anywhere]"><b className="font-semibold">{x.file_name}</b> <span className="text-muted">{x.outcome ?? STATUS[x.status]}</span></span><span className="text-muted">{day(x.created_at)}</span></li>)}</ul></Section>}
    </>
  );
}
function Files({ title, children }: { title: string; children: React.ReactNode }) {
  return <div className="border-t border-rule py-2.5 first:border-0"><dt className="field-label">{title}</dt><dd className="mt-0.5 flex flex-wrap gap-x-5 gap-y-1">{children}</dd></div>;
}
function OpenFile({ x, vessels }: { x: MeasurementFile; vessels: Vessel[] }) {
  const [vessel, setVessel] = useState(x.vessel_id ?? ""), [failure, setFailure] = useState(""), [busy, setBusy] = useState(false);
  const run = async (f: () => Promise<unknown>) => { setBusy(true); setFailure(""); try { await f(); notify(); } catch (e) { setFailure((e as Error).message); } finally { setBusy(false); } };
  const load = (shop_test: boolean) => run(() => api(`files/${x.id}/import`, { body: { vessel_id: vessel, shop_test } }));
  return (
    <li className="sheet p-4 sm:p-5"><div className="flex flex-wrap items-center justify-between gap-2"><b className="font-semibold [overflow-wrap:anywhere]">{x.file_name}</b><span className={`badge ${x.status === "error" ? "text-red-text" : "text-amber-text"}`}><Icon name={x.status === "error" ? "problems" : "watch"} size={16} />{STATUS[x.status] ?? x.status}</span></div>
      {x.outcome && <p className="mt-1">{x.outcome}</p>}{x.notes.map((n) => <p key={n} className="mt-1 text-[0.9375rem] text-muted">{n}</p>)}{x.ignored.length > 0 && <p className="mt-2 flex flex-wrap items-center gap-1 text-[0.875rem]"><span className="text-muted">Columns I do not use:</span>{x.ignored.map((c) => <span key={c} className="rounded border border-amber-line bg-amber-tint px-1.5">{c}</span>)}</p>}
      {x.columns.length > 0 && <details className="mt-2" open><summary className="toggle font-medium">How the columns are read</summary><div className="mt-1 max-h-60 overflow-auto"><table className="data-table"><thead><tr><th>File column</th><th>NAVI reads it as</th></tr></thead><tbody>{x.columns.map((c) => <tr key={c.column}><td className="[overflow-wrap:anywhere]">{c.column}</td><td>{c.as.replace(/_/g, " ")}{c.cylinder !== null ? `, cylinder ${c.cylinder}` : ""}</td></tr>)}</tbody></table></div></details>}
      <div className="mt-3 flex flex-wrap items-center gap-2">{x.measurements + x.noon_reports > 0 && <><select className="field !w-auto" aria-label="Which vessel is it from" value={vessel} onChange={(e) => setVessel(e.target.value)}><option value="">Choose the vessel</option>{vessels.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</select>
        <button className="btn btn-solid" disabled={!vessel || busy} onClick={() => load(false)}>{busy ? "Analysing…" : x.kind === "noon" ? "Import the noon reports" : "Import the measurements"}</button>{x.measurements >= 3 && <button className="btn btn-outline" disabled={!vessel || busy} title="Values of the new engine: use these as the reference" onClick={() => load(true)}>It is the shop test</button>}</>}
        <button className="btn btn-quiet" disabled={busy} onClick={() => run(() => api(`files/${x.id}`, { method: "DELETE" }))}>Discard</button></div>{failure && <div className="mt-3"><Problem>{failure}</Problem></div>}</li>
  );
}
