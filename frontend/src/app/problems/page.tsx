"use client";

import { useState } from "react";
import { DiagnosisActions } from "@/components/DiagnosisActions";
import { Loading, ErrorBox, VesselName, Choices, PageHeader, Empty } from "@/components/Primitives";
import { DiagnosisCard } from "@/components/Cards";
import { useData } from "@/lib/api";
import { day, usd } from "@/lib/format";
import type { Diagnosis, Totals } from "@/lib/types";

const isClosed = (d: Diagnosis) => d.status === "resolved" || d.status === "dismissed";

export default function ProblemsPage() {
  const [which, setWhich] = useState<"open" | "closed">("open"), { data, error, reload, loading } = useData<Diagnosis[]>(which === "open" ? "diagnoses" : "diagnoses?closed=true");
  const { data: fleet } = useData<{ totals: Totals }>("fleet");
  const list = data?.every((d) => isClosed(d) === (which === "closed")) ? data : null;
  return (
    <>
      <PageHeader title="Problems" subtitle={which === "open" && list?.length ? `${list.length} open. Doubtful data first, then the most expensive.` : undefined} actions={<Choices label="Which problems" items={[{ id: "open", name: "Open" }, { id: "closed", name: "Closed" }]} value={which} onChange={setWhich} />} />
      {which === "open" && fleet && list && <p className="mb-5 text-[0.9375rem]">Attributed to open problems: <b className="font-semibold">{usd(fleet.totals.attributed_usd_day)} a day</b>.
        {fleet.totals.unexplained_usd_day !== 0 && <> Unexplained SFOC residual across the fleet: <b className="font-semibold">{usd(fleet.totals.unexplained_usd_day)} a day</b>.</>} Fleet waste: <b className="font-semibold">{usd(fleet.totals.waste.usd_day)} a day</b>.</p>}
      {error ? <ErrorBox error={error} retry={reload} /> : !list ? loading ? <Loading /> : null : list.length === 0 ? <Empty title={which === "open" ? "No open problems" : "No closed problems yet"} /> : which === "open"
        ? <div className="space-y-4">{list.map((d) => <div key={d.id} className="sheet p-4 sm:p-5"><DiagnosisCard d={d}><div className="mt-4 flex flex-wrap gap-2"><DiagnosisActions d={d} /></div></DiagnosisCard></div>)}</div>
        : <ul className="sheet px-4">{list.map((d) => <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-rule py-3 last:border-0"><span><VesselName id={d.vessel_id} name={d.vessel} /><span className="block">{d.name}</span><span className="text-[0.9375rem] text-muted">{d.status === "dismissed" ? "False alarm" : "Resolved"}{d.closed_at ? ` on ${day(d.closed_at, true)}` : ""}</span></span><DiagnosisActions d={d} /></li>)}</ul>}
    </>
  );
}
