"use client";

import { useParams } from "next/navigation";
import { Loading, Section, PageError, BigNumber, Money, OriginTag, PageHeader } from "@/components/Primitives";
import { TrendChart, CylinderChart } from "@/components/Charts";
import { Icon } from "@/components/Icons";
import { Ranking, SavingsList, Settings, DiagnosisCard, QuantityTable } from "@/components/Cards";
import { useData } from "@/lib/api";
import { day, num, usd } from "@/lib/format";
import type { Diagnosis, Intervention, Optimization, Savings, Totals, Trend, Vessel, VesselDetail } from "@/lib/types";

type Content = { prices: Record<string, number | string>; vessel?: VesselDetail; trend?: Trend; optimization?: Optimization | null; interventions: Intervention[]; fleet?: { vessels: Vessel[]; totals: Totals }; diagnoses?: Diagnosis[]; savings?: Savings };

export default function ReportPage() {
  const { id } = useParams<{ id: string }>(), { data, error } = useData<{ title: string; created_at: string; content: Content }>(`reports/${id}`);
  if (error) return <PageError error={error} />;
  if (!data) return <Loading />;
  const { vessel: n, fleet: f, ...c } = data.content, diagnoses = n?.diagnoses ?? c.diagnoses ?? [], waste = n?.waste ?? f?.totals.waste, todo = c.interventions.filter((i) => i.status !== "done"), savings = n?.savings ?? c.savings;
  // Reports saved by the Italian version have a different layout and are kept as they are
  if (!waste || !savings) return <><PageHeader title={data.title} /><p className="text-muted">This report was saved by an earlier version of NAVI and can no longer be shown. Create a new one.</p></>;
  return (
    <article className="sheet mx-auto max-w-[58rem] p-4 sm:p-9 print:border-0 print:p-0 [&_.sheet]:border-rule">
      <PageHeader title={data.title} subtitle={n ? `${n.engine}, ${num(n.power_kw)} kW. Measurement of ${day(n.last_measurement, true)}.` : `${f!.totals.vessels} vessels, ${f!.totals.problems} open problems.`} actions={<button className="btn btn-solid" onClick={() => print()}><Icon name="print" size={18} />Print or save as PDF</button>} />
      <dl className="mb-8 grid grid-cols-2 items-end gap-6 border-y-2 border-ink py-5 sm:grid-cols-3"><div><dt className="field-label mb-2 flex items-center gap-2">Waste <OriginTag kind="estimate" /></dt><dd><Money value={waste.usd_day} className="text-3xl" /></dd></div><div><dt className="field-label mb-2">In a year</dt><dd><Money value={waste.usd_year} period="" className="text-3xl" /></dd></div><div><dt className="field-label mb-2">Extra CO₂</dt><dd><BigNumber value={waste.co2_t_year} unit="t a year" className="text-3xl" /></dd></div></dl>
      {f && <Section title="The vessels"><div className="sheet px-4 py-1"><Ranking vessels={f.vessels} /></div></Section>}
      {c.trend && <Section title="SFOC over the last year" note="g/kWh above or below the new engine"><div className="sheet p-4"><TrendChart data={c.trend} /></div></Section>}
      <Section title="Problems">{diagnoses.length ? <div className="space-y-4">{diagnoses.map((d) => <div key={d.id} className="sheet p-4"><DiagnosisCard d={d} compact={!n} hideVessel={!!n} /></div>)}</div> : <p className="text-muted">No open problems.</p>}</Section>
      {c.optimization?.changes && <Section title="Recommended settings" note={`${num(c.optimization.saving_g_kwh, 1)} g/kWh less at ${num(c.optimization.load * 100)}% load, ${usd(c.optimization.saving.usd_day)} a day.`}><div className="sheet px-4 py-1"><Settings items={c.optimization.adjustments} /></div></Section>}
      {todo.length > 0 && <Section title="Planned jobs"><ul className="sheet px-4">{todo.map((i) => <li key={i.id} className="border-b border-rule py-2 last:border-0">{!n && <><span className="ship-name text-[0.8125rem]">{i.vessel}</span> </>}{i.title}{i.due_date ? `, due ${day(i.due_date, true)}` : ""}</li>)}</ul></Section>}
      {n?.measurement && <><Section title="Cylinders"><div className="sheet p-4"><CylinderChart cylinders={n.cylinders} /></div></Section><Section title="All values"><div className="sheet"><QuantityTable items={n.quantities} /></div></Section></>}
      <Section title="Savings after the jobs"><SavingsList savings={savings} /></Section>
      <p className="border-t border-rule pt-4 text-[0.875rem] text-muted">Prices used: VLSFO ${num(Number(c.prices.price_vlsfo))}/t, HSFO ${num(Number(c.prices.price_hsfo))}/t, EU CO₂ €{num(Number(c.prices.eu_co2_eur))}/t. Consumption corrected to ISO conditions. Diagnoses and savings are estimates: check them on board before acting.{(n?.is_demo || f?.vessels.some((x) => x.is_demo)) && " The demo vessels and their data are invented."}</p>
    </article>
  );
}
