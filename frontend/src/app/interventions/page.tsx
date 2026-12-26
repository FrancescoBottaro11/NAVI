"use client";

import { useState } from "react";
import { Loading, ErrorBox, Modal, Severity, VesselName, PageHeader } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { Field } from "@/components/VesselForm";
import { api, notify, useData } from "@/lib/api";
import { day, place, usd } from "@/lib/format";
import type { Intervention, Vessel } from "@/lib/types";

const COLUMNS = [["todo", "To do", "Nothing planned. Jobs are created from problems, or by asking in chat."], ["in_progress", "In progress", "No job in progress."], ["done", "Done", "None yet."]] as const;

export default function InterventionsPage() {
  const { data, error, reload } = useData<Intervention[]>("interventions"), { data: fleet } = useData<{ vessels: Vessel[] }>("fleet"), [open, setOpen] = useState<Intervention | "new" | null>(null), [notice, setNotice] = useState("");
  if (error && !data) return <ErrorBox error={error} retry={reload} />;
  if (!data) return <Loading />;
  const move = async (i: Intervention, status: string) => { setNotice(""); try { const r = await api<{ outcome?: string }>(`interventions/${i.id}`, { method: "PATCH", body: { status } }); if (r.outcome) setNotice(r.outcome); notify(); } catch (e) { setNotice((e as Error).message); } };
  return (
    <>
      <PageHeader title="Interventions" subtitle="When you mark a job as done, the next measurement says whether the saving is real." actions={<button className="btn btn-solid" onClick={() => setOpen("new")}><Icon name="plus" size={18} />New intervention</button>} />
      {notice && <p role="status" className="mb-5 rounded-md bg-green-tint px-4 py-2.5">{notice}</p>}
      <div className="grid gap-x-6 gap-y-8 lg:grid-cols-3">
        {COLUMNS.map(([s, t, none]) => { const list = data.filter((i) => i.status === s); return (
          <section key={s}><h2 className="mb-3 flex items-baseline justify-between border-b border-ink pb-1.5 text-lg font-semibold">{t}<span className="font-narrow text-base font-normal text-muted">{list.length}</span></h2>
            {list.length === 0 && <p className="text-muted">{none}</p>}
            <ul className="space-y-3">{list.map((i) => <li key={i.id} className="sheet p-3.5"><div className="flex items-start justify-between gap-2"><VesselName id={i.vessel_id} name={i.vessel} className="text-lg" />{s !== "done" && <Severity level={i.priority} />}</div>
              <button className="mt-0.5 text-left font-semibold hover:underline" onClick={() => setOpen(i)}>{i.title}</button>
              <p className={`text-[0.9375rem] ${i.overdue ? "font-semibold text-red-text" : "text-muted"}`}>{s === "done" ? `Done on ${day(i.completed_at)}` : i.due_date ? `${i.overdue ? "Overdue since" : "Due"} ${day(i.due_date)}, ${place(i.location).toLowerCase()}` : `${place(i.location)}, no due date`}</p>
              {!!i.saving_usd_day && s !== "done" && <p className="text-[0.9375rem]">Worth about <b className="font-semibold">{usd(i.saving_usd_day)}</b> a day</p>}
              <div className="mt-2 flex gap-1.5">{s === "todo" && <button className="btn btn-outline !min-h-9" onClick={() => move(i, "in_progress")}>Start</button>}{s !== "done" && <button className="btn btn-outline !min-h-9" onClick={() => move(i, "done")}><Icon name="check" size={16} />Done</button>}{s === "done" && <button className="btn btn-quiet !min-h-9 !px-1" onClick={() => move(i, "todo")}>Reopen</button>}</div></li>)}</ul></section>); })}
      </div>
      {open && <Modal title={open === "new" ? "New intervention" : "Edit intervention"} close={() => setOpen(null)}><InterventionForm i={open === "new" ? null : open} vessels={fleet?.vessels ?? []} done={() => setOpen(null)} /></Modal>}
    </>
  );
}
function InterventionForm({ i, vessels, done }: { i: Intervention | null; vessels: Vessel[]; done: () => void }) {
  const [error, setError] = useState(""), [sure, setSure] = useState(false);
  const run = async (f: () => Promise<unknown>) => { setError(""); try { await f(); notify(); done(); } catch (e) { setError((e as Error).message); } };
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const d = Object.fromEntries(new FormData(e.currentTarget)); run(() => api(i ? `interventions/${i.id}` : "interventions", { method: i ? "PATCH" : "POST", body: { ...d, due_date: d.due_date || null } })); }}>
      {!i && <Field label="Vessel"><select className="field" name="vessel_id">{vessels.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</select></Field>}
      <Field label="Job"><input className="field" name="title" required maxLength={200} defaultValue={i?.title} /></Field><Field label="Notes"><textarea className="field" name="description" rows={3} maxLength={2000} defaultValue={i?.description} /></Field>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3"><Field label="Priority"><select className="field" name="priority" defaultValue={i?.priority ?? "medium"}><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></Field><Field label="Where"><select className="field" name="location" defaultValue={i?.location ?? "in_port"}><option value="at_sea">At sea</option><option value="in_port">In port</option><option value="dry_dock">Dry dock</option></select></Field><Field label="Due"><input className="field" type="date" name="due_date" defaultValue={i?.due_date ?? ""} /></Field></div>
      {error && <p role="alert" className="font-medium text-red-text">{error}</p>}
      <div className="flex justify-between gap-2"><button className="btn btn-solid">Save</button>{i && <button type="button" className={`btn ${sure ? "text-red-text" : "btn-quiet"}`} onClick={() => (sure ? run(() => api(`interventions/${i.id}`, { method: "DELETE" })) : setSure(true))}>{sure ? "Yes, delete" : "Delete"}</button>}</div>
    </form>
  );
}
