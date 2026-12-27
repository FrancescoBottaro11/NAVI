"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Loading, PageError, PageHeader, Empty, Problem } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { api, notify, useData } from "@/lib/api";
import { day } from "@/lib/format";
import type { Vessel } from "@/lib/types";

export default function ReportsPage() {
  const { data, error, reload } = useData<{ id: string; title: string; kind: string; created_at: string }[]>("reports"), { data: fleet } = useData<{ vessels: Vessel[] }>("fleet"), router = useRouter(), [vessel, setVessel] = useState(""), [busy, setBusy] = useState(false), [failure, setFailure] = useState("");
  if (error && !data) return <PageError error={error} retry={reload} />;
  if (!data) return <Loading />;
  return (
    <>
      <PageHeader title="Reports" subtitle="A snapshot of the fleet or of one vessel, to print or save as PDF." actions={<><select className="field !w-auto" aria-label="About what" value={vessel} onChange={(e) => setVessel(e.target.value)}><option value="">Whole fleet</option>{fleet?.vessels.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</select><button className="btn btn-solid" disabled={busy} onClick={async () => { setBusy(true); setFailure(""); try { const r = await api<{ id: string }>("reports", { body: { vessel_id: vessel || null } }); router.push(`/reports/${r.id}`); } catch (e) { setFailure((e as Error).message); } finally { setBusy(false); } }}>{busy ? "Creating…" : "Create report"}</button></>} />
      {failure && <div className="mb-4"><Problem>{failure}</Problem></div>}
      {data.length === 0 ? <Empty icon="reports" title="No reports yet">Create one here, or ask for it in chat.</Empty> : <ul className="sheet px-4">{data.map((r) => <li key={r.id} className="flex items-center gap-3 border-b border-rule py-3 last:border-0"><Icon name="reports" className="text-muted max-sm:hidden" /><Link href={`/reports/${r.id}`} className="min-w-0 flex-1 font-semibold hover:underline">{r.title}</Link><span className="narrow whitespace-nowrap text-muted">{day(r.created_at)}</span><button className="btn btn-quiet !px-2" aria-label={`Delete ${r.title}`} onClick={async () => { await api(`reports/${r.id}`, { method: "DELETE" }); notify(); }}><Icon name="trash" size={18} /></button></li>)}</ul>}
    </>
  );
}
