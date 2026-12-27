"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loading, Section, PageError, Modal, VesselName, BigNumber, HealthBadge, Money, PageHeader, Empty, Stat, Stats } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { FleetMap } from "@/components/FleetMap";
import { VesselForm } from "@/components/VesselForm";
import { SavingsList, SavingValue, WasteStrip } from "@/components/Cards";
import { useData } from "@/lib/api";
import { num, usd, vesselType } from "@/lib/format";
import type { Savings, Totals, Vessel } from "@/lib/types";

export default function FleetPage() {
  const { data, error, reload } = useData<{ vessels: Vessel[]; totals: Totals; is_demo: boolean; savings: Savings }>("fleet"), [adding, setAdding] = useState(false), router = useRouter();
  if (error && !data) return <PageError error={error} retry={reload} />;
  if (!data) return <Loading text="Looking for the vessels…" />;
  const { vessels, totals: t } = data;
  return (
    <>
      <PageHeader title="Fleet" subtitle={vessels.some((n) => n.is_demo) ? "The demo vessels and their data are invented: they are here to try NAVI." : undefined} actions={<button className="btn btn-solid" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Add vessel</button>} />
      {vessels.length === 0 ? <Empty icon="fleet" title="There is no vessel yet">Add the first one, or put the demo vessels back from the settings.</Empty> : <>
        <Stats className="mb-5">
          <Stat label="Fuel wasted" origin="estimate"><Money value={t.waste.usd_day} className="text-[2rem]" /></Stat>
          <Stat label="Verified saving" origin={t.saving_usd_day > (t.saving_provisional_usd_day ?? 0) ? "verified" : undefined} note={t.saving_usd_day > 0 ? undefined : "None confirmed yet"}><SavingValue totals={t} className="text-[2rem]" /></Stat>
          <Stat label="Open problems"><BigNumber value={t.problems} className="text-[2rem]" /></Stat>
          <Stat label="Fuel burned by the fleet"><BigNumber value={t.fuel_t_day} unit="t a day" className="text-[2rem]" /></Stat>
        </Stats>
        <Section title="Who wastes the most">
          <div className="sheet overflow-hidden">
            <WasteStrip vessels={vessels} className="border-b border-rule p-4" />
            <table className="data-table"><thead><tr><th>Vessel</th><th className="hidden sm:table-cell">Status</th><th className="hidden md:table-cell">Main cause</th><th className="num">Waste a day</th><th className="num hidden sm:table-cell">Fuel a day</th><th className="num hidden lg:table-cell">CO₂ rating (est.)</th></tr></thead>
            <tbody>{vessels.map((n) => <tr key={n.id} className="cursor-pointer transition-colors hover:bg-wash" onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) router.push(`/vessels/${n.id}`); }}>
              <td><VesselName id={n.id} name={n.name} className="text-[0.9375rem]" /><div className="text-[0.8125rem] text-muted">{vesselType(n.type)}</div><div className="mt-1 flex flex-wrap gap-x-3 sm:hidden"><HealthBadge health={n.health} /></div>{n.problems[0] && <div className="text-[0.875rem] md:hidden">{n.problems[0].name}</div>}</td>
              <td className="hidden sm:table-cell"><HealthBadge health={n.health} /></td>
              <td className="hidden md:table-cell">{n.problems[0]?.name ?? <span className="text-muted">–</span>}{n.problems.length > 1 && <span className="text-muted"> and {n.problems.length - 1} more</span>}</td>
              <td className="num">{n.waste.usd_day > 0 ? <span className={`figure text-[1.0625rem] ${n.health === "alarm" ? "text-red-text" : ""}`}>{usd(n.waste.usd_day)}</span> : <span className="text-muted">{n.health === "data" ? "to be checked" : n.health === "no_data" ? "–" : "none"}</span>}</td>
              <td className="num hidden sm:table-cell">{n.fuel_t_day ? `${num(n.fuel_t_day, 1)} t` : "–"}</td><td className="num hidden lg:table-cell" title={n.cii_note ?? undefined}><b className="font-semibold">{n.cii?.rating ?? "–"}</b></td></tr>)}</tbody></table></div>
        </Section>
        <Section title="Where they are"><FleetMap vessels={vessels} /></Section>
        <Section title="Savings after the jobs" note={`Provisional after one measurement, verified when more measurements confirm it. Earned since the jobs: ${usd(data.savings.usd_so_far)}.`}><div className="sheet px-4 py-1"><SavingsList savings={data.savings} /></div></Section>
      </>}
      {adding && <Modal title="Add a vessel" close={() => setAdding(false)}><VesselForm done={(n) => router.push(`/vessels/${n.id}`)} /></Modal>}
    </>
  );
}
