"use client";

import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";
import { Loading, Section, ErrorBox, PageHeader, Empty } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { api, notify, useData } from "@/lib/api";
import { day, num } from "@/lib/format";
import type { AppStatus, Measurement, MeasurementFile, Vessel } from "@/lib/types";

const STATUS: Record<string, string> = { imported: "Read", read: "To be confirmed", error: "Not read", discarded: "Discarded" };

export default function DataPage() {
  const q = useSearchParams(), { data: files, error, reload } = useData<MeasurementFile[]>("files"), { data: fleet } = useData<{ vessels: Vessel[] }>("fleet"), { data: status } = useData<AppStatus>("status");
  const [over, setOver] = useState(false), [failure, setFailure] = useState(""), [busy, setBusy] = useState(false), [chosen, setChosen] = useState(q.get("vessel") ?? ""), picker = useRef<HTMLInputElement>(null);
  const vesselId = chosen || fleet?.vessels[0]?.id, { data: measurements } = useData<Measurement[]>(vesselId ? `vessels/${vesselId}/measurements` : null);
  if (error && !files) return <ErrorBox error={error} retry={reload} />;
  if (!files || !fleet) return <Loading />;
  const upload = async (l: FileList | null) => { setFailure(""); setBusy(true); for (const x of [...(l ?? [])]) { const form = new FormData(); form.append("file", x); try { await api("files", { form }); } catch (e) { setFailure(`${x.name}: ${(e as Error).message}`); } } setBusy(false); if (picker.current) picker.current.value = ""; reload(); };
  const demo = fleet.vessels.filter((n) => n.is_demo && n.last_measurement), closed = (x: MeasurementFile) => ["imported", "discarded"].includes(x.status), open = files.filter((x) => !closed(x)), done = files.filter(closed);
  return (
    <>
      <PageHeader title="Data" subtitle="Engine measurements, from a CSV or Excel file. NAVI recognises the columns by itself, in English and Italian, and converts the units." />
      <div className={`mb-3 rounded-[10px] border-2 border-dashed p-7 text-center transition-colors sm:p-10 ${over ? "border-blue bg-water" : "border-rule-strong bg-water-light"}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}>
        <input ref={picker} type="file" hidden multiple accept=".csv,.xlsx,.txt,.tsv" onChange={(e) => upload(e.target.files)} /><Icon name="data" size={34} className="mx-auto mb-2" />
        <p className="text-lg font-semibold">{busy ? "Reading the file…" : "Drop the measurements here"}</p><p className="mb-4 text-muted">or choose them from your computer</p><button className="btn btn-solid" onClick={() => picker.current?.click()} disabled={busy}>Choose a file</button></div>
      {failure && <p role="alert" className="mb-3 rounded-md bg-red-tint px-4 py-2.5">{failure}</p>}
      <p className="mb-9 text-[0.9375rem] text-muted"><a className="link" href="/api/v1/template.csv">Download the template to fill in</a>{demo.length > 0 && <>, or <a className="link" href={`/api/v1/sample.csv?vessel_id=${demo.find((n) => n.id === "tramontana")?.id ?? demo[0].id}`}>a sample file</a> to drop here</>}.{status && <> Files put in <code className="rounded bg-water-light px-1.5 py-0.5 text-ink [overflow-wrap:anywhere]">{status.inbox}</code> are read by themselves.</>}</p>
      {open.length > 0 && <Section title="To check"><ul className="space-y-3">{open.map((x) => <OpenFile key={x.id} x={x} vessels={fleet.vessels} />)}</ul></Section>}
      <Section title="Measurements" actions={<select className="field !w-auto" aria-label="Vessel" value={vesselId} onChange={(e) => setChosen(e.target.value)}>{fleet.vessels.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</select>}>
        {measurements?.length ? <div className="sheet overflow-x-auto"><table className="data-table"><thead><tr><th>Date</th><th className="num">Load</th><th className="num">Power</th><th className="num">ISO SFOC</th><th>Source</th><th>Notes</th></tr></thead><tbody>{measurements.map((m) => <tr key={m.id}><td className="whitespace-nowrap">{day(m.taken_at, true)}</td><td className="num">{num(m.load * 100)}%</td><td className="num">{num(m.power_kw)} kW</td><td className="num font-semibold">{num(m.sfoc, 1)}</td><td>{m.file_name ?? m.source}</td><td className="text-muted">{m.reliable ? "" : "doubtful data"}</td></tr>)}</tbody></table></div> : measurements ? <Empty title="This vessel has no measurements yet" /> : null}
        {vesselId && !!measurements?.length && <a className="link mt-2 inline-block text-[0.9375rem]" href={`/api/v1/vessels/${vesselId}/measurements.csv`}>Download as CSV</a>}
      </Section>
      {done.length > 0 && <Section title="Files read"><ul className="sheet px-4">{done.map((x) => <li key={x.id} className="flex flex-wrap justify-between gap-x-4 border-b border-rule py-2.5 last:border-0"><span className="min-w-0 [overflow-wrap:anywhere]"><b className="font-semibold">{x.file_name}</b> <span className="text-muted">{x.outcome ?? STATUS[x.status]}</span></span><span className="text-muted">{day(x.created_at)}</span></li>)}</ul></Section>}
    </>
  );
}
function OpenFile({ x, vessels }: { x: MeasurementFile; vessels: Vessel[] }) {
  const [vessel, setVessel] = useState(x.vessel_id ?? ""), [failure, setFailure] = useState(""), [busy, setBusy] = useState(false);
  const run = async (f: () => Promise<unknown>) => { setBusy(true); setFailure(""); try { await f(); notify(); } catch (e) { setFailure((e as Error).message); } finally { setBusy(false); } };
  const load = (shop_test: boolean) => run(() => api(`files/${x.id}/import`, { body: { vessel_id: vessel, shop_test } }));
  return (
    <li className="sheet p-4"><div className="flex flex-wrap items-baseline justify-between gap-2"><b className="font-semibold [overflow-wrap:anywhere]">{x.file_name}</b></div>
      {x.outcome && <p className="mt-1">{x.outcome}</p>}{x.notes.map((n) => <p key={n} className="mt-1 text-[0.9375rem] text-muted">{n}</p>)}{x.ignored.length > 0 && <p className="mt-1 text-[0.9375rem] text-muted">Columns I do not use: {x.ignored.join(", ")}.</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">{x.measurements > 0 && <><select className="field !w-auto" aria-label="Which vessel is it from" value={vessel} onChange={(e) => setVessel(e.target.value)}><option value="">Choose the vessel</option>{vessels.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</select>
        <button className="btn btn-solid" disabled={!vessel || busy} onClick={() => load(false)}>{busy ? "Analysing…" : "Import the measurements"}</button>{x.measurements >= 3 && <button className="btn btn-outline" disabled={!vessel || busy} title="Values of the new engine: use these as the reference" onClick={() => load(true)}>It is the shop test</button>}</>}
        <button className="btn btn-quiet" disabled={busy} onClick={() => run(() => api(`files/${x.id}`, { method: "DELETE" }))}>Discard</button></div>{failure && <p role="alert" className="mt-2 font-medium text-red-text">{failure}</p>}</li>
  );
}
