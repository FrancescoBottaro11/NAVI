"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loading, Section, ErrorBox, Modal, VesselName, BigNumber, HealthBadge, Money, PageHeader, Empty } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { FleetMap } from "@/components/FleetMap";
import { VesselForm } from "@/components/VesselForm";
import { SavingsList } from "@/components/Cards";
import { useData } from "@/lib/api";
import { num, usd, vesselType } from "@/lib/format";
import type { Savings, Totals, Vessel } from "@/lib/types";

export default function FleetPage() {
  const { data, error, reload } = useData<{ vessels: Vessel[]; totals: Totals; is_demo: boolean; savings: Savings }>("fleet"), [adding, setAdding] = useState(false), router = useRouter();
  if (error && !data) return <ErrorBox error={error} retry={reload} />;
  if (!data) return <Loading text="Looking for the vessels…" />;
  const { vessels, totals: t } = data, top = Math.max(1, ...vessels.map((n) => n.waste.usd_day));
  return (
    <>
      <PageHeader title="Fleet" subtitle={vessels.some((n) => n.is_demo) ? "The demo vessels and their data are invented: they are here to try NAVI." : undefined} actions={<button className="btn btn-solid" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Add vessel</button>} />
      {vessels.length === 0 ? <Empty title="There is no vessel yet">Add the first one, or put the demo vessels back from the settings.</Empty> : <>
        <dl className="mb-7 grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4">
          <div><dt className="field-label mb-1">Fuel wasted</dt><dd><Money value={t.waste.usd_day} className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
          <div><dt className="field-label mb-1">Consumption of the whole fleet</dt><dd><BigNumber value={t.fuel_t_day} unit="t a day" className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
          <div><dt className="field-label mb-1">Open problems</dt><dd><BigNumber value={t.problems} className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
          <div><dt className="field-label mb-1">Verified saving</dt><dd className="text-green-text"><Money value={t.saving_usd_day} className="text-[2rem] sm:text-[2.6rem]" /></dd></div>
        </dl>
        <div className="mb-9"><FleetMap vessels={vessels} /></div>
        <Section title="Who wastes the most">
          <div className="sheet overflow-x-auto"><table className="data-table"><thead><tr><th>Vessel</th><th className="hidden sm:table-cell">Status</th><th className="w-[30%]">Waste a day</th><th className="hidden md:table-cell">Cause</th><th className="num hidden sm:table-cell">Consumption</th><th className="num hidden lg:table-cell">CO₂ rating</th></tr></thead>
            <tbody>{vessels.map((n) => <tr key={n.id} className="cursor-pointer hover:bg-water-light" onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) router.push(`/vessels/${n.id}`); }}><td><VesselName id={n.id} name={n.name} className="text-[1.35rem]" /><div className="text-[0.875rem] text-muted">{vesselType(n.type)}</div><div className="sm:hidden"><HealthBadge health={n.health} /></div></td><td className="hidden sm:table-cell"><HealthBadge health={n.health} /></td>
              <td>{n.waste.usd_day > 0 ? <span className="flex items-center gap-2"><span className="hidden h-3 rounded-r sm:block" style={{ width: `${(n.waste.usd_day / top) * 62}%`, minWidth: 3, background: n.health === "alarm" ? "var(--red)" : "var(--blue)" }} /><b className="whitespace-nowrap font-semibold">{usd(n.waste.usd_day)}</b></span> : <span className="text-muted">{n.health === "data" ? "to be checked" : n.health === "no_data" ? "–" : "none"}</span>}</td>
              <td className="hidden max-w-60 text-muted md:table-cell">{n.problems[0]?.name ?? "–"}</td><td className="num hidden sm:table-cell">{n.fuel_t_day ? `${num(n.fuel_t_day, 1)} t` : "–"}</td><td className="num hidden font-semibold lg:table-cell" title={n.cii_note ?? undefined}>{n.cii?.rating ?? "–"}</td></tr>)}</tbody></table></div>
        </Section>
        <Section title="Verified savings" note={`They count only when a measurement taken after the job confirms them. So far: ${usd(data.savings.usd_so_far)}.`}><div className="sheet px-4 py-2"><SavingsList savings={data.savings} /></div></Section>
      </>}
      {adding && <Modal title="Add a vessel" close={() => setAdding(false)}><VesselForm done={(n) => router.push(`/vessels/${n.id}`)} /></Modal>}
    </>
  );
}
