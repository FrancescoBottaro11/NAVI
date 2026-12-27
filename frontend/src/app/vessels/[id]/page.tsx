"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Loading, Section, PageError, Modal, BigNumber, Choices, HealthBadge, Money, PageHeader, Empty, Stat, Stats } from "@/components/Primitives";
import { TrendChart, CylinderChart, CurveChart } from "@/components/Charts";
import { useAsk } from "@/components/Shell";
import { Icon } from "@/components/Icons";
import { DiagnosisActions } from "@/components/DiagnosisActions";
import { VesselForm } from "@/components/VesselForm";
import { EngineLimits } from "@/components/EngineLimitsModal";
import { ManualMeasurement } from "@/components/ManualMeasurement";
import { Messages } from "@/components/Messages";
import { EngineSchematic } from "@/components/EngineSchematic";
import { SavingsList, DiagnosisCard, QuantityTable, Range } from "@/components/Cards";
import { api, notify, useData } from "@/lib/api";
import { ago, day, num, signed, usd, vesselType } from "@/lib/format";
import type { Curve, Trend, VesselDetail } from "@/lib/types";

const CHARTS = [{ id: "sfoc", name: "SFOC" }, { id: "cost", name: "Waste" }, { id: "slip", name: "Hull" }, { id: "t_exh", name: "Exhaust temp." }, { id: "pmax", name: "Pmax" }, { id: "dp_cooler", name: "Air cooler" }, { id: "tc_speed", name: "Turbo" }] as const;

const PARTS = [["problems", "Problems"], ["trends", "Over time"], ["cylinders", "Cylinders"], ["curve", "Consumption and load"], ["measurement", "Latest measurement"]] as const;
/** Jumps between the parts of a long page, and says which one is on screen. */
function PartsNav() {
  const [here, setHere] = useState("");
  useEffect(() => {
    const seen = new Set<string>(), o = new IntersectionObserver((entries) => { for (const e of entries) if (e.isIntersecting) seen.add(e.target.id); else seen.delete(e.target.id); setHere(PARTS.find(([k]) => seen.has(k))?.[0] ?? ""); }, { rootMargin: "-80px 0px -55% 0px" });
    for (const [k] of PARTS) { const el = document.getElementById(k); if (el) o.observe(el); }
    return () => o.disconnect();
  }, []);
  return <nav aria-label="Parts of this page" className="no-print sticky top-0 z-20 -mx-4 mb-7 flex gap-6 overflow-x-auto border-b border-rule-strong bg-paper px-4 [scrollbar-width:none] sm:-mx-7 sm:px-7">{PARTS.map(([k, t]) => <a key={k} href={`#${k}`} aria-current={here === k ? "location" : undefined} className={`-mb-px whitespace-nowrap border-b-[3px] py-3 text-[0.9375rem] font-medium transition-colors ${here === k ? "border-ink" : "border-transparent text-muted hover:text-ink"}`}>{t}</a>)}</nav>;
}

export default function VesselPage() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), ask = useAsk();
  const { data: n, error, reload } = useData<VesselDetail>(`vessels/${id}`);
  const [quantity, setQuantity] = useState<(typeof CHARTS)[number]["id"]>("sfoc"), [editing, setEditing] = useState(false), [removing, setRemoving] = useState(false), [failure, setFailure] = useState(""), [limits, setLimits] = useState(false), [adding, setAdding] = useState(false);
  const { data: trend } = useData<Trend>(n?.measurement ? `vessels/${id}/trend?quantity=${quantity}` : null), { data: curve } = useData<Curve>(n ? `vessels/${id}/curve` : null);
  if (error && !n) return <PageError error={error} retry={reload} />;
  if (!n) return <Loading text="Reading the engine data…" />;
  const m = n.measurement, s = n.engine_card, rest = (n.excess_g ?? 0) - (n.explained_g ?? 0);
  return (
    <>
      <PageHeader ship title={n.name} above={<Link href="/fleet" className="text-[0.875rem] text-muted hover:text-ink">Fleet /</Link>}
        subtitle={<><span className="mb-1 flex flex-wrap items-center gap-x-4"><HealthBadge health={n.health} />{n.route_name && <span className="text-ink">{n.route_name}</span>}</span>{vesselType(n.type)}{n.year ? `, built ${n.year}` : ""}, engine {n.engine}, {num(s.mcr_kw)} kW{n.is_demo && ". Demo vessel, invented data"}.</>}
        actions={<><button className="btn btn-outline" onClick={() => setEditing(true)}><Icon name="pencil" size={18} />Edit</button><button className="btn btn-outline" onClick={() => setLimits(true)}>Engine &amp; limits</button><button className="btn btn-outline" onClick={() => setAdding(true)}>Add measurement</button><Link className="btn btn-navi" href={`/optimize?vessel=${n.id}`}><Icon name="optimize" size={18} />Optimize</Link></>} />
      {!n.is_demo && !s.limits.technical_file_verified && <div className="notice mb-4 flex flex-wrap items-center gap-x-3 gap-y-2 text-[0.9375rem]"><span className="flex-1 basis-56">NAVI is using typical limits for this engine, not those of its certificate.</span><button className="btn btn-outline btn-sm" onClick={() => setLimits(true)}>Generic limits: enter Technical File</button></div>}
      {n.notes && <p className="mb-4 rounded-md border border-rule bg-wash px-4 py-2.5"><span className="field-label">Note </span>{n.notes}</p>}
      {m && <Stats className="!rounded-b-none !border-b-0">
        <Stat label="Waste" origin={n.reliable ? "estimate" : undefined} note={n.reliable ? <>{n.waste.usd_day > 0 && <Range cost={n.waste} />}{n.waste.usd_year > 0 && `${usd(n.waste.usd_year)} a year`}</> : "The instruments disagree: check them before judging the engine."}>{n.reliable ? <Money value={n.waste.usd_day} className={`text-[2rem] ${n.health === "alarm" ? "text-red-text" : ""}`} /> : <HealthBadge health="data" />}</Stat>
        <Stat label="Specific fuel consumption (SFOC)" origin="measured" note={`ISO corrected, new engine ${num(n.sfoc_expected, 1)} (${signed((n.sfoc ?? 0) - (n.sfoc_expected ?? 0), 1)})`}><BigNumber value={n.sfoc} dec={1} unit="g/kWh" className="text-[2rem]" /></Stat>
        <Stat label="Fuel burned" note={`at ${num((n.load ?? 0) * 100)}% load`}><BigNumber value={n.fuel_t_day} dec={1} unit="t a day" className="text-[2rem]" /></Stat>
        <Stat label="CO₂ rating of the year" origin="estimate" note={<>{n.cii && (n.cii.ratio > 1 ? `${num((n.cii.ratio - 1) * 100)}% above the required value` : `${num((1 - n.cii.ratio) * 100)}% below the required value`)}{n.cii_note && <details className="mt-1 text-[0.8125rem]"><summary className="toggle">How it is estimated</summary><p className="mt-1">{n.cii_note}</p></details>}</>}><span className="figure text-[2rem] leading-none">{n.cii?.rating ?? "–"}</span></Stat>
      </Stats>}
      <div className={`sheet mb-6 p-4 sm:px-6 ${m ? "!rounded-t-none" : ""}`}><EngineSchematic cylinders={s.cylinders} order={s.firing_order} rpm={n.rpm} faults={n.diagnoses} />
        <p className="mt-1 flex items-center justify-center gap-2 text-center text-[0.875rem] text-muted">{n.diagnoses.length ? <><span aria-hidden="true" className="size-2.5 shrink-0 rounded-[2px] border-2 border-red bg-red-tint" />In red: {n.diagnoses.map((d) => d.name.toLowerCase()).join(", ")}.</> : m ? "No part shows a problem." : "The engine stays still until a measurement arrives."}</p></div>
      {!m ? <Empty icon="data" title="No measurements yet">Load a file from the <Link href={`/data?vessel=${n.id}`} className="link">Data</Link> page, or dictate the values to NAVI in chat.</Empty> : <>
        <PartsNav />
        <Section id="problems" title={n.diagnoses.length ? "What is wrong" : "Problems"} note={(n.excess_g ?? 0) > 0 && rest > 0.25 ? `These problems explain ${num(n.explained_g, 1)} of the ${num(n.excess_g, 1)} g/kWh of excess. The rest (${num(rest, 1)}) has no clear cause for now.` : undefined}>
          {n.diagnoses.length ? <div className="space-y-4">{n.diagnoses.map((d) => <div key={d.id} className="sheet p-4 sm:p-6"><DiagnosisCard d={d} hideVessel><div className="mt-5 flex flex-wrap gap-2"><DiagnosisActions d={d} /></div></DiagnosisCard></div>)}</div> : <Empty title="No problem found">You can try to burn even less: <Link className="link" href={`/optimize?vessel=${n.id}`}>look for better settings</Link>.</Empty>}
        </Section>
        <Section id="trends" title="Over time" actions={<Choices label="Quantity" items={[...CHARTS]} value={quantity} onChange={setQuantity} />}><div className="sheet p-4 sm:p-5">{trend ? <><p className="mb-3 text-[0.875rem] text-muted"><b className="font-semibold text-ink">{trend.name}</b>, {trend.unit}{trend.relative ? " above or below the new engine, at the same load and climate" : ""}</p><TrendChart data={trend} /></> : <div className="h-64" />}</div></Section>
        <Section id="cylinders" title="Cylinder by cylinder" note="Each bar is the distance from the average of the others. All cylinders should work the same way."><div className="sheet p-4 sm:p-5"><CylinderChart cylinders={n.cylinders} problems={n.diagnoses} /></div></Section>
        {curve && <Section id="curve" title="Consumption and load" note="The engine is most efficient around three quarters of its power. Slowing down still burns less fuel in total."><div className="sheet p-4 sm:p-5"><CurveChart data={curve} /></div></Section>}
        <Section id="measurement" title="Latest measurement" note={`${day(m.taken_at, true)} (${ago(m.taken_at)}). The ISO correction removes the effect of heat, sea water and fuel type, so that numbers can be compared.`} actions={<a className="link text-[0.9375rem]" href={`/api/v1/vessels/${n.id}/measurements.csv`}>Download all measurements</a>}>
          {m.warnings.map((a) => <p key={a} className="notice mb-3">{a}</p>)}<div className="sheet"><QuantityTable items={n.quantities} /></div></Section>
        {n.savings.items.length > 0 && <Section title="Savings after the jobs"><div className="sheet px-4 py-1"><SavingsList savings={n.savings} /></div></Section>}
      </>}
      <div className="mt-8"><Messages vesselId={n.id} /></div>
      <div className="no-print flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-5"><button className="btn btn-outline" onClick={() => ask("Create the report of this vessel")}><Icon name="reports" size={18} />Create the report</button><button className="btn btn-quiet" onClick={() => setRemoving(true)}><Icon name="trash" size={18} />Delete the vessel</button></div>
      {limits && <Modal title="Engine and limits" close={() => setLimits(false)}><EngineLimits vessel={n} done={() => setLimits(false)} /></Modal>}
      {adding && <Modal title={`Add a measurement: ${n.name}`} close={() => setAdding(false)}><ManualMeasurement vesselId={n.id} cylinders={s.cylinders} done={() => setAdding(false)} /></Modal>}
      {editing && <Modal title="Edit vessel" close={() => setEditing(false)}><VesselForm vessel={n} done={() => setEditing(false)} /></Modal>}
      {removing && <Modal title={`Delete ${n.name}?`} close={() => setRemoving(false)}><p>Measurements, problems, interventions and settings of this vessel are lost. It cannot be undone.</p>{failure && <p role="alert" className="mt-2 text-red-text">{failure}</p>}<div className="mt-5 flex gap-2"><button className="btn btn-danger" onClick={async () => { try { await api(`vessels/${n.id}`, { method: "DELETE" }); router.push("/fleet"); notify(); } catch (e) { setFailure((e as Error).message); } }}>Delete the vessel</button><button className="btn btn-outline" onClick={() => setRemoving(false)}>Keep it</button></div></Modal>}
    </>
  );
}
