"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { PageError, Loading } from "@/components/Primitives";
import { Settings } from "@/components/Cards";
import { useData } from "@/lib/api";
import { day, num } from "@/lib/format";
import type { Optimization, VesselDetail } from "@/lib/types";

const RECORD = ["Date", "Position", "Engine hours", "Parameter changed", "Old value", "New value", "Technical File ref.", "Chief Engineer signature"];

/** The sheet the Chief Engineer prints and takes to the control room. */
export default function SheetPage() {
  const { id, optId } = useParams<{ id: string; optId: string }>();
  const { data: vessel, error } = useData<VesselDetail>(`vessels/${id}`), { data: list } = useData<Optimization[]>(`optimizations?vessel_id=${id}`);
  if (error && !vessel) return <PageError error={error} />;
  if (!vessel || !list) return <Loading />;
  const o = list.find((x) => x.id === optId);
  if (!o) return <p role="alert">This setting search does not exist. <Link className="link" href={`/optimize?vessel=${id}`}>Back to Optimize</Link></p>;
  const trial = o.chart?.next_trial, moves = (o.changes ? o.adjustments : (trial?.moves ?? [])).filter((m) => m.from !== m.to), steps = o.changes ? o.steps : o.trial_steps;
  const card = vessel.engine_card;
  return (
    <article className="sheet mx-auto max-w-[54rem] p-5 sm:p-8 print:border-0 print:p-0">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-4 print:hidden"><Link className="link" href={`/optimize?vessel=${id}`}>Back to Optimize</Link><button className="btn btn-solid" onClick={() => window.print()}>Print the sheet</button></div>
      <h1 className="text-2xl font-semibold">Chief Engineer adjustment sheet</h1>
      <p className="ship-name mt-3 text-lg">{vessel.name}</p>
      <p>{card.maker} {card.model}, {num(card.mcr_kw)} kW. Load {num(o.load * 100)}%. Prepared {day(o.created_at, true)}.{vessel.is_demo && " Demo vessel, invented data."}</p>
      <p className="notice mt-4">{o.changes ? "Recommended setting." : trial ? `Safe trial step ${trial.number}: a trial, not a setting to adopt.` : "No change is proposed."} A proposal of a decision support tool: the Chief Engineer decides.</p>
      {moves.length > 0 && <><h2 className="mb-2 mt-7 text-lg font-semibold">Offsets and panel path</h2><Settings items={moves as never} to="Target" /><ul className="mt-2 text-[0.9375rem]">{moves.map((m) => <li key={m.key}>{m.name}: {m.location}</li>)}</ul></>}
      {!!steps?.length && <><h2 className="mb-2 mt-7 text-lg font-semibold">Step by step</h2><ol className="list-decimal space-y-1 pl-5">{steps.map((s) => <li key={s}>{s}</li>)}</ol></>}
      <h2 className="mb-2 mt-7 text-lg font-semibold">Abort criteria</h2>
      <ul className="list-disc pl-5"><li>A cylinder differs from the average peak pressure by more than 3 bar.</li>{o.constraints.map((c) => <li key={c.key}>{c.name} reaches {num(c.limit, 1)} {c.unit}.</li>)}</ul>
      <h2 className="mb-2 mt-7 text-lg font-semibold">IMO NOx Technical Code: Record Book of Engine Parameters entry</h2>
      <p className="mb-2 text-[0.9375rem]">Technical File reference: {card.limits.technical_file_ref || "not entered"}.</p>
      <div className="overflow-x-auto"><table className="data-table border border-rule"><thead><tr>{RECORD.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{(moves.length ? moves : [null]).map((m, i) => <tr key={i} className="h-12">{RECORD.map((h) => <td key={h} className="border border-rule">{h === "Parameter changed" ? m?.name : h === "Old value" ? m?.from : h === "New value" ? m?.to : h === "Technical File ref." ? card.limits.technical_file_ref : ""}</td>)}</tr>)}</tbody></table></div>
    </article>
  );
}
