"use client";

import Link from "next/link";
import { useState } from "react";
import { api, notify } from "@/lib/api";
import type { Diagnosis, VesselMessage } from "@/lib/types";
import { Modal, Problem } from "./Primitives";
import { DraftMessage } from "./Cards";

/** The same things that can be asked in chat, with a button. */
export function DiagnosisActions({ d }: { d: Diagnosis }) {
  const [error, setError] = useState(""), [busy, setBusy] = useState(false), [message, setMessage] = useState<VesselMessage | null>(null);
  const run = async (f: () => Promise<unknown>) => { setBusy(true); setError(""); try { await f(); notify(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); } };
  if (d.status === "resolved" || d.status === "dismissed") return <button className="btn btn-outline" disabled={busy} onClick={() => run(() => api(`diagnoses/${d.id}`, { method: "PATCH", body: { status: "open" } }))}>Reopen</button>;
  return (
    <>
      {d.adjustable && <Link className="btn btn-navi" href={`/optimize?vessel=${d.vessel_id}`}>Find the setting</Link>}
      {d.interventions.length ? <Link className="btn btn-outline" href="/interventions">See the intervention</Link> : <button className={`btn ${d.adjustable ? "btn-outline" : "btn-solid"}`} disabled={busy} onClick={() => run(() => api("interventions", { body: { vessel_id: d.vessel_id, diagnosis_id: d.id } }))}>Create intervention</button>}
      <button className="btn btn-outline" disabled={busy} onClick={() => run(async () => setMessage(await api("messages", { body: { vessel_id: d.vessel_id, diagnosis_id: d.id } })))}>Draft a message</button>
      <button className="btn btn-quiet" disabled={busy} onClick={() => run(() => api(`diagnoses/${d.id}`, { method: "PATCH", body: { status: "dismissed" } }))}>False alarm</button>
      {error && <div className="w-full"><Problem>{error}</Problem></div>}
      {message && <Modal title="Message for the vessel" close={() => setMessage(null)}><DraftMessage m={message} /></Modal>}
    </>
  );
}
