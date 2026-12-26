"use client";

import { DraftMessage } from "@/components/Cards";
import { Section } from "@/components/Primitives";
import { api, notify, useData } from "@/lib/api";
import { day } from "@/lib/format";
import type { VesselMessage } from "@/lib/types";

/** Messages prepared for the vessel. NAVI sends nothing: the person marks them as sent. */
export function Messages({ vesselId }: { vesselId: string }) {
  const { data } = useData<VesselMessage[]>(`messages?vessel_id=${vesselId}`);
  if (!data?.length) return null;
  const mark = async (m: VesselMessage) => { await api(`messages/${m.id}`, { method: "PATCH", body: { status: m.status === "sent" ? "draft" : "sent" } }); notify(); };
  return (
    <Section title="Messages for the vessel"><ul className="space-y-3">{data.map((m) => <li key={m.id} className="sheet p-4"><details><summary className="flex cursor-pointer flex-wrap justify-between gap-2"><span className="font-semibold">{m.subject}</span><span className="text-muted">{m.status === "sent" ? `marked as sent ${day(m.sent_at ?? "")}` : "draft"}</span></summary><div className="mt-3"><DraftMessage m={m} /></div></details>
      <button className="btn btn-quiet mt-2" onClick={() => mark(m)}>{m.status === "sent" ? "Back to draft" : "Mark as sent"}</button></li>)}</ul></Section>
  );
}
