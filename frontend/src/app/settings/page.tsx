"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { TOUR_KEY } from "@/components/DemoTour";
import { Loading, PageError, Modal, PageHeader } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { api, notify, useData } from "@/lib/api";
import { day, num } from "@/lib/format";
import type { AppStatus } from "@/lib/types";

type Item = { key: string; name: string; unit: string; value: number; min: number; max: number };
export default function SettingsPage() {
  const { data, error, reload } = useData<{ items: Item[]; price_date: string; name: string }>("settings"), { data: memories } = useData<{ id: string; text: string }[]>("memories"), { data: status } = useData<AppStatus>("status"), [reset, setReset] = useState(false), [everything, setEverything] = useState(true), router = useRouter(), [message, setMessage] = useState("");
  if (error && !data) return <PageError error={error} retry={reload} />;
  if (!data) return <Loading />;
  return (
    <div className="max-w-[62rem]">
      <PageHeader title="Settings" />
      <Group title="Your name" note="NAVI uses it to greet you."><Value label="Name" initial={data.name} save={(v) => api("user", { method: "PUT", body: { name: v } })} /></Group>
      <Group title="Prices" note={`They turn grams into money. Prices as of ${day(data.price_date, true)}: update them when they change, here or in chat.`}><div className="sheet px-4">{data.items.map((v) => <div key={v.key} className="flex flex-wrap items-center justify-between gap-3 border-b border-rule py-2.5 last:border-0"><span>{v.name} <span className="text-muted">{v.unit}</span></span><Value label={v.name} numeric initial={num(v.value, v.value < 10 ? 4 : v.value % 1 ? 2 : 0).replace(/,/g, "")} save={(t) => api("settings", { method: "PATCH", body: { key: v.key, value: Number(t.replace(/,/g, "")) } })} /></div>)}</div></Group>
      <Group title="Chat engine"><div className="sheet p-4">{status?.mode === "local" ? <><p className="font-semibold">The local brain</p><p className="mt-1 text-muted">It works with no keys and no internet, and the data stay on this computer. It understands requests about engines but cannot hold a free conversation. To use a real model, put the key in the <code className="text-ink">backend/.env</code> file, as the README explains.</p><TestConnection /></> : <><p className="font-semibold">{status?.model || "No model"}</p><p className="mt-1 text-muted">{status?.ready ? "Chat messages and the data needed to answer are sent to this provider." : "The key is missing: check the backend/.env file."}</p><TestConnection /></>}</div></Group>
      <Group title="What it remembers about you" note="In chat you can say “remember that…”.">{memories?.length ? <ul className="sheet px-4">{memories.map((r) => <li key={r.id} className="flex items-center justify-between gap-3 border-b border-rule py-2 last:border-0"><span>{r.text}</span><button className="btn btn-quiet !px-2" aria-label={`Forget: ${r.text}`} onClick={async () => { await api(`memories/${r.id}`, { method: "DELETE" }); notify(); }}><Icon name="trash" size={18} /></button></li>)}</ul> : <p className="text-muted">Nothing yet.</p>}</Group>
      <Group title="Demo vessels" note="Puts the eight invented vessels back as on day one. Your vessels are not touched."><div className="flex flex-wrap gap-2"><button className="btn btn-outline" onClick={() => setReset(true)}>Restart the demo</button><button className="btn btn-outline" onClick={() => { try { localStorage.removeItem(TOUR_KEY); } catch {} router.push("/"); }}>Start guided tour</button></div>{message && <p role="status" className="mt-2">{message}</p>}</Group>
      {reset && <Modal title="Restart the demo?" close={() => setReset(false)}><p>Changes made to the demo vessels are lost: interventions, settings, measurements and savings.</p><label className="mt-3 flex items-start gap-2"><input type="checkbox" className="mt-1" checked={everything} onChange={(e) => setEverything(e.target.checked)} />Also clear the main chat and fleet reports, and put prices back to their defaults</label><div className="mt-5 flex gap-2"><button className="btn btn-danger" onClick={async () => { setReset(false); setMessage("One moment…"); try { await api("demo/reset", { body: { include_chats_and_prices: everything } }); setMessage("Done: the demo vessels are as new."); notify(); } catch (e) { setMessage((e as Error).message); } }}>Restart</button><button className="btn btn-outline" onClick={() => setReset(false)}>Leave it</button></div></Modal>}
    </div>
  );
}
/** What a setting is on the left, the setting itself on the right. */
function Group({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return <section className="grid gap-x-10 gap-y-3 border-t border-rule py-7 first-of-type:border-0 first-of-type:pt-0 lg:grid-cols-[16rem_minmax(0,1fr)]"><div><h2 className="font-semibold">{title}</h2>{note && <p className="mt-1 text-[0.875rem] text-muted">{note}</p>}</div><div className="min-w-0">{children}</div></section>;
}
function TestConnection() {
  const [busy, setBusy] = useState(false), [result, setResult] = useState<{ ok: boolean; message: string; error_code: string | null } | null>(null);
  const run = async () => {
    setBusy(true); setResult(null);
    try { setResult(await api("settings/test-llm", { method: "POST" })); } catch (e) { setResult({ ok: false, message: (e as Error).message, error_code: null }); }
    setBusy(false);
  };
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3">
      <button className="btn btn-outline" disabled={busy} onClick={run}>{busy ? "Testing connection…" : "Test connection"}</button>
      <span role="status" className={result && !result.ok ? "text-red-text" : ""}>{result && (result.error_code === "invalid_key" ? "Invalid API key — check backend/.env" : result.message)}</span>
    </div>
  );
}
function Value({ label, initial, save, numeric = false }: { label: string; initial: string; save: (v: string) => Promise<unknown>; numeric?: boolean }) {
  const [v, setV] = useState<string | null>(null), [failure, setFailure] = useState(""), [ok, setOk] = useState(false), changed = v !== null && v !== initial;
  return <form className="flex flex-wrap items-center gap-2" onSubmit={async (e) => { e.preventDefault(); if (!changed) return; setFailure(""); try { await save(v!); notify(); setOk(true); setTimeout(() => { setOk(false); setV(null); }, 1200); } catch (x) { setFailure((x as Error).message); } }}><input className={`field ${numeric ? "!w-28 text-right tabular-nums" : "!w-64"}`} aria-label={label} inputMode={numeric ? "decimal" : undefined} value={v ?? initial} onChange={(e) => setV(e.target.value)} />{(changed || ok) && <button className="btn btn-solid">{ok ? "Saved" : "Save"}</button>}{failure && <span role="alert" className="w-full text-red-text">{failure}</span>}</form>;
}
