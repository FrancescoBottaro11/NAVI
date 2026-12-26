"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Loading, Section, ErrorBox, Modal, BigNumber, Choices, HealthBadge, Money, PageHeader, Empty } from "@/components/Primitives";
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

export default function VesselPage() {
  const { id } = useParams<{ id: string }>(), router = useRouter(), ask = useAsk();
  const { data: n, error, reload } = useData<VesselDetail>(`vessels/${id}`);
  const [quantity, setQuantity] = useState<(typeof CHARTS)[number]["id"]>("sfoc"), [editing, setEditing] = useState(false), [removing, setRemoving] = useState(false), [failure, setFailure] = useState(""), [limits, setLimits] = useState(false), [adding, setAdding] = useState(false);
  const { data: trend } = useData<Trend>(n?.measurement ? `vessels/${id}/trend?quantity=${quantity}` : null), { data: curve } = useData<Curve>(n ? `vessels/${id}/curve` : null);
  if (error && !n) return <ErrorBox error={error} retry={reload} />;
  if (!n) return <Loading text="Going down to the engine room…" />;
  const m = n.measurement, s = n.engine_card, rest = (n.excess_g ?? 0) - (n.explained_g ?? 0);
  return (
    <>
      <PageHeader sea title={n.name} subtitle={<>{vesselType(n.type)}{n.year ? `, built ${n.year}` : ""}, engine {n.engine}, {num(s.mcr_kw)} kW{n.route_name && <>. {n.route_name}</>}{n.is_demo && ". Demo vessel, invented data"}.</>}
        actions={<><button className="btn btn-outline" onClick={() => setEditing(true)}><Icon name="pencil" size={18} />Edit</button><button className="btn btn-outline" onClick={() => setLimits(true)}>Engine &amp; limits</button><button className="btn btn-outline" onClick={() => setAdding(true)}>Add measurement</button><Link className="btn btn-navi" href={`/optimize?vessel=${n.id}`}><Icon name="optimize" size={18} />Optimize</Link></>} />
      {!n.is_demo && !s.limits.technical_file_verified && <p className="mb-4"><button className="rounded-md border border-land-border bg-land px-3 py-1.5 text-[0.9375rem] font-semibold" onClick={() => setLimits(true)}>Generic limits: enter Technical File</button></p>}
      {n.notes && <p className="mb-6 rounded-md bg-land px-4 py-2.5">{n.notes}</p>}
      <div className="sheet mb-7 p-4 sm:p-6"><EngineSchematic cylinders={s.cylinders} order={s.firing_order} rpm={n.rpm} faults={n.diagnoses} />
        <p className="mt-2 text-center text-[0.9375rem] text-muted">{n.diagnoses.length ? `In red: ${n.diagnoses.map((d) => d.name.toLowerCase()).join(", ")}.` : m ? "No part shows a problem." : "The engine stays still until a measurement arrives."}</p></div>
      {!m ? <Empty title="No measurements yet">Load a file from the <Link href={`/data?vessel=${n.id}`} className="link">Data</Link> page, or dictate the values to NAVI in chat.</Empty> : <>
        <dl className="mb-9 grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4">
          <div><dt className="field-label mb-1">Waste</dt><dd>{n.reliable ? <Money value={n.waste.usd_day} className="text-[2rem]" /> : <HealthBadge health="data" />}{n.reliable && n.waste.usd_day > 0 && <div className="mt-1 text-[0.9375rem]"><Range cost={n.waste} /></div>}{n.reliable && n.waste.usd_year > 0 && <div className="mt-1 text-[0.9375rem] text-muted">{usd(n.waste.usd_year)} a year</div>}</dd></div>
          <div><dt className="field-label mb-1">Specific fuel consumption (SFOC)</dt><dd><BigNumber value={n.sfoc} dec={1} unit="g/kWh" className="text-[2rem]" /><div className="mt-1 text-[0.9375rem] text-muted">new engine {num(n.sfoc_expected, 1)} ({signed((n.sfoc ?? 0) - (n.sfoc_expected ?? 0), 1)})</div></dd></div>
          <div><dt className="field-label mb-1">Fuel burned</dt><dd><BigNumber value={n.fuel_t_day} dec={1} unit="t a day" className="text-[2rem]" /><div className="mt-1 text-[0.9375rem] text-muted">at {num((n.load ?? 0) * 100)}% load</div></dd></div>
          <div><dt className="field-label mb-1">CO₂ rating of the year (estimate)</dt><dd><span className="text-[2rem] font-semibold leading-none">{n.cii?.rating ?? "–"}</span>{n.cii && <div className="mt-1 text-[0.9375rem] text-muted">{n.cii.ratio > 1 ? `${num((n.cii.ratio - 1) * 100)}% above the required value` : `${num((1 - n.cii.ratio) * 100)}% below the required value`}</div>}{n.cii_note && <div className="mt-1 text-[0.8125rem] text-muted">{n.cii_note}</div>}</dd></div>
        </dl>
        <Section title={n.diagnoses.length ? "What is wrong" : "Problems"} note={(n.excess_g ?? 0) > 0 && rest > 0.25 ? `These problems explain ${num(n.explained_g, 1)} of the ${num(n.excess_g, 1)} g/kWh of excess. The rest (${num(rest, 1)}) has no clear cause for now.` : undefined}>
          {n.diagnoses.length ? <div className="space-y-4">{n.diagnoses.map((d) => <div key={d.id} className="sheet p-4 sm:p-5"><DiagnosisCard d={d} hideVessel><div className="mt-4 flex flex-wrap gap-2"><DiagnosisActions d={d} /></div></DiagnosisCard></div>)}</div> : <Empty title="No problem found">You can try to burn even less: <Link className="link" href={`/optimize?vessel=${n.id}`}>look for better settings</Link>.</Empty>}
        </Section>
        <Section title="Over time"><div className="mb-3"><Choices label="Quantity" items={[...CHARTS]} value={quantity} onChange={setQuantity} /></div><div className="sheet p-4">{trend ? <><p className="mb-2 text-[0.9375rem] text-muted">{trend.name} ({trend.unit}{trend.relative ? " above or below the new engine, at the same load and climate" : ""})</p><TrendChart data={trend} /></> : <div className="h-60" />}</div></Section>
        <Section title="Cylinder by cylinder" note="Each bar is the distance from the average of the others. All cylinders should work the same way."><div className="sheet p-4 sm:p-5"><CylinderChart cylinders={n.cylinders} problems={n.diagnoses} /></div></Section>
        {curve && <Section title="Consumption and load" note="The engine is most efficient around three quarters of its power. Slowing down still burns less fuel in total."><div className="sheet p-4"><CurveChart data={curve} /></div></Section>}
        <Section title="Latest measurement" note={`${day(m.taken_at, true)} (${ago(m.taken_at)}). The ISO correction removes the effect of heat, sea water and fuel type, so that numbers can be compared.`} actions={<a className="link" href={`/api/v1/vessels/${n.id}/measurements.csv`}>Download all measurements</a>}>
          {m.warnings.map((a) => <p key={a} className="mb-3 rounded-md bg-land px-4 py-2">{a}</p>)}<div className="sheet"><QuantityTable items={n.quantities} /></div></Section>
        {n.savings.items.length > 0 && <Section title="Verified savings"><div className="sheet px-4 py-2"><SavingsList savings={n.savings} /></div></Section>}
      </>}
      <div className="no-print flex flex-wrap items-center gap-2 border-t border-rule pt-5"><button className="btn btn-quiet" onClick={() => ask("Create the report of this vessel")}>Create the report</button><button className="btn btn-quiet" onClick={() => setRemoving(true)}>Delete the vessel</button></div>
      <Messages vesselId={n.id} />
      {limits && <Modal title="Engine and limits" close={() => setLimits(false)}><EngineLimits vessel={n} done={() => setLimits(false)} /></Modal>}
      {adding && <Modal title={`Add a measurement: ${n.name}`} close={() => setAdding(false)}><ManualMeasurement vesselId={n.id} cylinders={s.cylinders} done={() => setAdding(false)} /></Modal>}
      {editing && <Modal title="Edit vessel" close={() => setEditing(false)}><VesselForm vessel={n} done={() => setEditing(false)} /></Modal>}
      {removing && <Modal title={`Delete ${n.name}?`} close={() => setRemoving(false)}><p>Measurements, problems, interventions and settings of this vessel are lost. It cannot be undone.</p>{failure && <p role="alert" className="mt-2 text-red-text">{failure}</p>}<div className="mt-5 flex gap-2"><button className="btn btn-solid" onClick={async () => { try { await api(`vessels/${n.id}`, { method: "DELETE" }); router.push("/fleet"); notify(); } catch (e) { setFailure((e as Error).message); } }}>Delete the vessel</button><button className="btn btn-outline" onClick={() => setRemoving(false)}>Keep it</button></div></Modal>}
    </>
  );
}
