"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Loading, Section, ErrorBox, PageError, Modal, Choices, Money, OriginTag, PageHeader, Empty } from "@/components/Primitives";
import { EngineChart } from "@/components/EngineChart";
import { Icon } from "@/components/Icons";
import { ManualMeasurement } from "@/components/ManualMeasurement";
import Link from "next/link";
import { Limits, DraftMessage, Settings } from "@/components/Cards";
import { api, notify, useData, type ApiError } from "@/lib/api";
import { day, num, signed, usd } from "@/lib/format";
import type { Optimization, Simulation, Vessel, VesselDetail, VesselMessage } from "@/lib/types";

const STATUS: Record<string, string> = { calculated: "Calculated, not applied", proposed: "Proposed, not applied", applied: "Applied, waiting for the measurement", verified: "Applied and verified", discarded: "Discarded" };

export default function OptimizePage() {
  const q = useSearchParams(), router = useRouter(), { data: fleet, error } = useData<{ vessels: Vessel[] }>("fleet");
  const chosen = q.get("vessel") && fleet?.vessels.some((n) => n.id === q.get("vessel")) ? q.get("vessel")! : fleet?.vessels.find((n) => n.id === "scirocco")?.id ?? fleet?.vessels.find((n) => n.reliable && n.load)?.id ?? fleet?.vessels[0]?.id;
  if (error && !fleet) return <PageError error={error} />;
  if (!fleet) return <Loading />;
  return (
    <>
      <PageHeader title="Optimize" subtitle="NAVI tries the settings one at a time, learns from each trial and keeps away from the engine limits. The result is a proposal: on board the Chief Engineer decides." />
      {chosen ? <><div className="mb-3"><Choices label="Vessel" items={fleet.vessels.map((n) => ({ id: n.id, name: n.name }))} value={chosen} onChange={(id) => router.replace(`/optimize?vessel=${id}`, { scroll: false })} /></div><Bench key={chosen} id={chosen} /></> : <Empty title="There is no vessel yet" />}
    </>
  );
}

function Bench({ id }: { id: string }) {
  const { data: vessel } = useData<VesselDetail>(`vessels/${id}`), { data: history, reload } = useData<Optimization[]>(`optimizations?vessel_id=${id}`);
  const [load, setLoad] = useState<number | null>(null), [busy, setBusy] = useState<"" | "search" | "apply">(""), [error, setError] = useState<ApiError | null>(null), [confirm, setConfirm] = useState(false), [message, setMessage] = useState<VesselMessage | null>(null), [run, setRun] = useState<string | null>(null);
  if (!vessel || !history) return <Loading />;
  const o = history.find((h) => h.id === run) ?? history[0], confirmed = o?.status === "verified" && (o.chart?.verification?.status ?? "confirmed") === "confirmed", c = load ?? Math.round((o?.load ?? vessel.load ?? 0.7) * 100);
  const search = async () => { setBusy("search"); setError(null); try { await api(`vessels/${id}/optimize`, { body: { load: c / 100 } }); await reload(); setRun(null); } catch (e) { setError(e as ApiError); } finally { setBusy(""); } };
  const apply = async () => { setBusy("apply"); setError(null); try { await api(`optimizations/${o.id}/apply`, { method: "POST" }); notify(); } catch (e) { setError(e as ApiError); } finally { setBusy(""); setConfirm(false); } };
  return (
    <>
      <div className="sheet mb-6 flex flex-wrap items-center gap-x-8 gap-y-3 p-4">
        <Link href={`/vessels/${vessel.id}`} className="ship-name text-xl leading-tight hover:underline">{vessel.name}</Link>
        <label className="min-w-52 flex-1"><span className="flex items-baseline justify-between"><span className="field-label">Engine load to optimize for</span><b className="figure text-lg leading-none">{c}%</b></span><input type="range" className="slider" min={35} max={95} value={c} onChange={(e) => setLoad(Number(e.target.value))} /></label>
        <button className={`btn ${o ? "btn-outline" : "btn-navi"}`} onClick={search} disabled={!!busy || !vessel.measurement}><Icon name="optimize" size={18} />{busy === "search" ? "Searching…" : o ? "Search again" : "Find the best settings"}</button>
      </div>
      {!vessel.measurement && <Empty icon="data" title="A measurement is needed first">Without engine data there is nothing to calculate.</Empty>}
      {error && <div className="mb-6"><ErrorBox error={error} /></div>}
      {busy === "search" && !o && <Loading text={vessel.is_demo ? "Running simulated trials…" : "Running safe trial model from vessel measurements…"} />}
      {history.length > 1 && <label className="mb-4 flex flex-wrap items-center gap-2 "><span className="field-label">Search shown</span><select className="field !w-auto max-w-full" value={o.id} onChange={(e) => setRun(e.target.value)}>{history.map((h) => <option key={h.id} value={h.id}>{day(h.created_at, true)} · {num(h.load * 100)}% load · {STATUS[h.status] ?? h.status}</option>)}</select></label>}
      {!o && !busy && !error && vessel.measurement && <div className="mb-10"><Empty icon="optimize" title="No search for this vessel yet">Choose the load the vessel sails at and start the search. It takes less than a second: you will see the engine chart, with the trials made and the recommended point.</Empty></div>}
      {o && <div className={busy === "search" ? "opacity-50 transition-opacity" : ""}>
        <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
          <div className="sheet p-4 sm:p-5"><EngineChart key={o.id} o={o} /></div>
          <div className="sheet p-4 sm:p-5">
            <p className="mb-4 flex flex-wrap items-center gap-2 border-b border-rule pb-3 text-[0.875rem]">{o.status === "verified" ? confirmed && <OriginTag kind="verified" /> : o.changes && o.status !== "applied" && <OriginTag kind="proposal" />}{o.simulated && <OriginTag kind="simulated" />}<span className="text-muted">{o.status === "verified" && !confirmed ? "Applied, measured, not yet confirmed" : STATUS[o.status] ?? o.status}{o.applied_at ? `, ${day(o.applied_at, true)}` : ""}</span></p>
            {o.changes ? <><h2 className="field-label flex items-center gap-2">Expected saving <OriginTag kind="estimate" /></h2><Money value={o.saving.usd_day} className="mt-2 inline-block text-[2.75rem]" />
              <p className="mt-2 text-muted"><b className="font-semibold text-ink">{num(o.saving_g_kwh, 1)}</b> g/kWh less (±{num(o.uncertainty_g_kwh, 1)}), {usd(o.saving.usd_year)} a year, at {num(o.load * 100)}% load.</p><div className="mt-3"><Settings items={o.adjustments} /></div></>
              : o.chart?.mode === "trial_campaign" ? <><h2 className="text-lg font-semibold">No permanent setting yet</h2><p className="mt-1">Not enough onboard trials yet to recommend a permanent setting at {num(o.load * 100)}% load{o.chart.next_trial ? ": the suggested safe trial is below." : "."}</p></>
              : <><h2 className="text-lg font-semibold">It is already fine</h2><p className="mt-1">At {num(o.load * 100)}% load I find no settings that would safely save fuel.</p></>}
            {o.verified_saving_g_kwh !== null && <p className={`mt-3 ${confirmed ? "rounded-md bg-green-tint px-3 py-2 font-semibold text-green-text" : "notice"}`}>Measured afterwards: {num(o.verified_saving_g_kwh, 1)} g/kWh less{o.simulated ? " (simulated)" : ""}{confirmed ? "" : ". More measurements are needed to confirm it."}</p>}
            {o.chart?.prior_dominated && <p className="notice mt-3"><b className="font-semibold">Few onboard trials.</b> This result rests mostly on the general engine model, not on this vessel.</p>}
            {o.chart?.warnings?.map((a) => <p key={a} className="notice mt-3">{a}</p>)}
            {o.changes && <div className="mt-4 flex flex-wrap gap-2">{(o.status === "calculated" || o.status === "proposed") && o.latest && <button className="btn btn-solid" onClick={() => setConfirm(true)} disabled={!!busy}>{o.simulated ? "Apply" : "Adopt verified setting"}</button>}<button className="btn btn-outline" onClick={async () => { try { setMessage(await api("messages", { body: { vessel_id: id, optimization_id: o.id } })); } catch (e) { setError(e as ApiError); } }}>Draft a message</button></div>}
            {(o.changes || o.chart?.next_trial) && <p className="mt-4"><Link className="link inline-flex items-center gap-1.5" href={`/vessels/${id}/sheet/${o.id}`}>Open the Chief Engineer sheet<Icon name="arrow" size={16} /></Link></p>}
          </div>
        </div>
        {o.chart?.next_trial && <TrialStep o={o} cylinders={vessel.engine_card.cylinders} />}
        <div className="mt-10 grid gap-x-5 lg:grid-cols-2">
          <Section title="How far from the limits" note="The upright line is the engine limit and the hatched part is beyond it. The thin line inside a bar is the 95% range of the prediction."><div className="sheet p-4 sm:p-5"><Limits constraints={o.constraints} /></div></Section>
          {!!o.steps?.length && <Section title="For the Chief Engineer" note="The order to follow on board. NAVI does not touch the engine."><ol className="sheet list-decimal space-y-3 p-4 pl-9 marker:font-semibold sm:p-5 sm:pl-10">{o.steps.map((p) => <li key={p} className="pl-1">{p}</li>)}</ol></Section>}
        </div>
      </div>}
      {vessel.measurement && vessel.levers.length > 0 && <WhatIf vessel={vessel} load={c / 100} />}
      {confirm && o && <Modal title={`Apply to ${vessel.name}?`} close={() => setConfirm(false)}><p>NAVI records these settings as applied. It does not touch the engine: on board the Chief Engineer sets them, in small steps.{vessel.is_demo && " This is a demo vessel, so I also simulate the check measurement."}</p><div className="my-4"><Settings items={o.adjustments} /></div><div className="flex gap-2"><button className="btn btn-solid" onClick={apply} disabled={!!busy}>{busy ? "One moment…" : "Apply"}</button><button className="btn btn-outline" onClick={() => setConfirm(false)}>Not now</button></div></Modal>}
      {message && <Modal title="Message for the vessel" close={() => setMessage(null)}><DraftMessage m={message} /></Modal>}
    </>
  );
}

/** Real vessels: the next safe step to try on board, separate from any recommendation. */
function TrialStep({ o, cylinders }: { o: Optimization; cylinders: number }) {
  const [open, setOpen] = useState(false), [logging, setLogging] = useState(false), t = o.chart!.next_trial!;
  return (
    <Section className="mt-10" title={`Safe trial step ${t.number}`} note="A trial to learn how this engine responds. It is not a setting to adopt.">
      <div className="sheet p-4 sm:p-5">
        <Settings items={t.moves.filter((m) => m.from !== m.to) as never} to="Trial" />
        <p className="mt-3 text-[0.9375rem]">Expected consumption change <b className="font-semibold">{signed(t.expected_sfoc_delta, 1)} ± {num(t.uncertainty_95, 1)} g/kWh</b>. Model estimate of staying within all limits: <b className="font-semibold">{t.safety >= 0.99 ? "over 99%" : `at least ${num(t.safety * 100)}%`}</b>. It is a calculation, not a guarantee: watch the limits during the trial.</p>
        {open ? <ol className="mt-3 list-decimal space-y-2 pl-5 marker:font-semibold">{o.trial_steps?.map((p) => <li key={p}>{p}</li>)}</ol> : <button className="btn btn-solid mt-3" onClick={() => setOpen(true)}>Start safe trial step {t.number}</button>}
        {" "}<button className="btn btn-outline mt-3" onClick={() => setLogging(true)}>Log trial result</button>
        {logging && <Modal title="Log the trial result" close={() => setLogging(false)}><ManualMeasurement vesselId={o.vessel_id} cylinders={cylinders} adjustments={Object.fromEntries(t.moves.filter((m) => m.to).map((m) => [m.key, m.to]))} done={() => setLogging(false)} /></Modal>}
      </div>
    </Section>
  );
}

/** "What if…": the settings are moved by hand and what would change shows at once. */
function WhatIf({ vessel, load }: { vessel: VesselDetail; load: number }) {
  const current = () => Object.fromEntries(vessel.levers.map((l) => [l.key, l.current]));
  const [x, setX] = useState<Record<string, number>>(current), [r, setR] = useState<Simulation | null>(null), [failure, setFailure] = useState("");
  useEffect(() => { let alive = true; const t = setTimeout(() => api<Simulation>(`vessels/${vessel.id}/simulate`, { body: { adjustments: x, load } }).then((d) => { if (alive) { setR(d); setFailure(""); } }).catch((e) => alive && setFailure(e.message)), 180); return () => { alive = false; clearTimeout(t); }; }, [x, load, vessel.id]);
  return (
    <Section title="Try it yourself" note="Move the settings and see what would happen. It is an estimate: nothing changes.">
      <div className="sheet grid gap-x-10 gap-y-7 p-4 sm:p-5 lg:grid-cols-2">
        <div className="space-y-5">{vessel.levers.map((l) => { const d = l.step < 0.1 ? 2 : 1; return <label key={l.key} className="block"><span className="flex justify-between gap-3"><span className="font-medium">{l.name}</span><b className="figure whitespace-nowrap text-[1.0625rem]">{signed(x[l.key], d)} {l.unit}</b></span><input type="range" className="slider" min={l.min} max={l.max} step={l.step} value={x[l.key]} onChange={(e) => setX({ ...x, [l.key]: Number(e.target.value) })} /><span className="block text-[0.875rem] text-muted">{l.explanation}</span></label>; })}
          <button className="btn btn-outline" onClick={() => setX(current())}>Back to the current values</button></div>
        <div>{failure ? <p role="alert">{failure}</p> : r && <><p className="field-label mb-2 flex items-center gap-2">Change in consumption <OriginTag kind="estimate" /></p><div className="mb-1.5 flex flex-wrap items-baseline gap-x-4 gap-y-1"><span className="figure text-3xl leading-none">{signed(r.delta_g_kwh, 1)} <span className="text-base font-medium text-muted">g/kWh</span></span><span className={`font-semibold ${r.delta_g_kwh < -0.05 ? "text-green-text" : ""}`}>{Math.abs(r.delta_g_kwh) < 0.05 ? "no difference" : `${usd(Math.abs(r.cost?.usd_day ?? 0))} a day ${r.delta_g_kwh < 0 ? "less" : "more"}`}</span></div>
          <p className={`mb-5 flex items-center gap-2 ${r.within_limits ? "text-muted" : "font-semibold text-red-text"}`}><Icon name={r.within_limits ? "check" : "problems"} size={18} />{r.within_limits ? "The model keeps all limits respected." : "Do not do it: it exceeds the engine limits."}</p><Limits constraints={r.constraints} /></>}</div>
      </div>
    </Section>
  );
}
