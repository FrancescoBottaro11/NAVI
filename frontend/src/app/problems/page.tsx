"use client";

import { useEffect, useState } from "react";
import { DiagnosisActions } from "@/components/DiagnosisActions";
import { Loading, ErrorBox, HealthBadge, Severity, VesselName, Choices, PageHeader, Empty } from "@/components/Primitives";
import { DiagnosisCard } from "@/components/Cards";
import { Icon } from "@/components/Icons";
import { useData } from "@/lib/api";
import { day, usd } from "@/lib/format";
import type { Diagnosis, Totals } from "@/lib/types";

const isClosed = (d: Diagnosis) => d.status === "resolved" || d.status === "dismissed";

/** True when there is room for the list and the open problem side by side. */
function useWide() {
  const [wide, setWide] = useState(true);
  useEffect(() => { const m = matchMedia("(min-width: 1024px)"), f = () => setWide(m.matches); f(); m.addEventListener("change", f); return () => m.removeEventListener("change", f); }, []);
  return wide;
}

export default function ProblemsPage() {
  const [which, setWhich] = useState<"open" | "closed">("open"), { data, error, reload, loading } = useData<Diagnosis[]>(which === "open" ? "diagnoses" : "diagnoses?closed=true");
  const { data: fleet } = useData<{ totals: Totals }>("fleet");
  const list = data?.every((d) => isClosed(d) === (which === "closed")) ? data : null;
  return (
    <>
      <PageHeader title="Problems" subtitle={which === "open" && list?.length ? `${list.length} open. Doubtful data first, then the most expensive.` : undefined} actions={<Choices label="Which problems" items={[{ id: "open", name: "Open" }, { id: "closed", name: "Closed" }]} value={which} onChange={setWhich} />} />
      {error ? <ErrorBox error={error} retry={reload} /> : !list ? loading ? <Loading /> : null : list.length === 0 ? <Empty title={which === "open" ? "No open problems" : "No closed problems yet"}>{which === "open" ? "New ones appear here when a measurement shows them." : "Problems move here when they are solved or marked as a false alarm."}</Empty> : which === "open"
        ? <>{fleet && <Reconciliation t={fleet.totals} />}<Triage list={list} /></>
        : <ul className="sheet px-4">{list.map((d) => <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-rule py-3 last:border-0"><span><VesselName id={d.vessel_id} name={d.vessel} className="text-[0.875rem]" /><span className="block font-medium">{d.name}</span><span className="text-[0.875rem] text-muted">{d.status === "dismissed" ? "False alarm" : "Resolved"}{d.closed_at ? ` on ${day(d.closed_at, true)}` : ""}</span></span><DiagnosisActions d={d} /></li>)}</ul>}
    </>
  );
}

/** Problems found and what is left unexplained add up to the waste of the fleet: said openly, so nothing seems hidden. */
function Reconciliation({ t }: { t: Totals }) {
  const parts: [string, number, string][] = [["", t.attributed_usd_day, "explained by these problems"], ...(t.unexplained_usd_day ? [[t.unexplained_usd_day < 0 ? "−" : "+", Math.abs(t.unexplained_usd_day), "with no clear cause"] as [string, number, string]] : []), ["=", t.waste.usd_day, "wasted by the fleet, a day"]];
  return <p className="mb-5 flex flex-wrap items-baseline gap-x-3 gap-y-1">{parts.map(([sign, v, what]) => <span key={what} className="flex items-baseline gap-1.5">{sign && <span className="text-muted">{sign}</span>}<b className="figure text-xl leading-none">{usd(v)}</b><span className="text-[0.875rem] text-muted">{what}</span></span>)}</p>;
}

/** The list to choose from and one problem open: beside it on wide screens, under its row on small ones. */
function Triage({ list }: { list: Diagnosis[] }) {
  const wide = useWide(), [chosen, setChosen] = useState<string | null>(null);
  const open = list.find((d) => d.id === chosen) ?? (wide ? list[0] : undefined);
  const detail = (d: Diagnosis) => <DiagnosisCard key={d.id} d={d} hideVessel={!wide}><div className="mt-5 flex flex-wrap gap-2"><DiagnosisActions d={d} /></div></DiagnosisCard>;
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,23rem)_minmax(0,1fr)]">
      <ul className="sheet overflow-hidden">{list.map((d) => { const on = d.id === open?.id; return (
        <li key={d.id} className="border-b border-rule last:border-0">
          <button aria-expanded={on} onClick={() => setChosen(on && !wide ? null : d.id)} className={`relative flex w-full items-start justify-between gap-3 px-4 py-3 text-left transition-colors ${on ? "bg-tint" : "hover:bg-wash"}`}>
            {on && <span aria-hidden="true" className="absolute left-0 top-[1.4rem] h-[3px] w-2.5 bg-ink" />}
            <span className="min-w-0"><span className="ship-name block text-[0.8125rem] leading-snug">{d.vessel}</span><span className="block font-medium leading-snug">{d.name}</span><span className="mt-1 flex flex-wrap items-center gap-x-3"><Severity level={d.severity} />{d.interventions.length > 0 && <span className="badge text-muted"><Icon name="interventions" size={14} />Job planned</span>}</span></span>
            <span className="shrink-0 text-right">{d.family === "measurement" ? <HealthBadge health="data" /> : <span className="figure text-lg leading-snug">{usd(d.cost.usd_day)}</span>}</span>
          </button>
          {!wide && on && <div className="border-t border-rule px-4 py-5">{detail(d)}</div>}
        </li>); })}</ul>
      {wide && open && <div className="sheet sticky top-6 p-6">{detail(open)}</div>}
    </div>
  );
}
