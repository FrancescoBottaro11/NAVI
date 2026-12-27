"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { DemoTour } from "@/components/DemoTour";
import { ChatThread } from "@/components/ChatThread";
import { Loading, ErrorBox, Money, OriginTag } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { SavingValue, TodayList, WasteStrip } from "@/components/Cards";
import { api, useData } from "@/lib/api";
import { usd } from "@/lib/format";
import type { AppStatus, ChatSummary, Today, Vessel } from "@/lib/types";

const greeting = () => { const h = new Date().getHours(); return h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };

export default function ChatPage() {
  const { data: chats, error, reload } = useData<ChatSummary[]>("chats"), { data: today } = useData<Today>("today"), { data: status } = useData<AppStatus>("status"), { data: fleet } = useData<{ vessels: Vessel[] }>("fleet");
  const [selected, setSelected] = useState<string | null>(null), [list, setList] = useState(false), [question, setQuestion] = useState<{ t: string; n: number } | null>(null), [confirming, setConfirming] = useState<string | null>(null);
  const current = chats?.find((c) => c.id === selected) ?? chats?.find((c) => c.is_main);
  const params = useSearchParams(), asked = params.get("chat");
  useEffect(() => { if (asked) setSelected(asked); }, [asked]);
  if (error && !chats) return <div className="p-6"><ErrorBox error={error} retry={reload} /></div>;
  if (!chats || !current) return <div className="px-6"><Loading text="Opening the chat…" /></div>;
  const open = (id: string) => { setSelected(id); setQuestion(null); setList(false); setConfirming(null); };
  const create = async () => { const c = await api<ChatSummary>("chats", { body: {} }); await reload(); open(c.id); };
  const title = (c: ChatSummary) => (c.is_main ? "Main chat" : c.title);
  const messaged = !!current.preview || !!question?.t;
  return (
    <div className="flex h-full min-h-0">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="relative flex shrink-0 items-center justify-between gap-2 border-b border-rule bg-sheet px-2 py-1.5 sm:px-3">
          <button className="btn btn-quiet min-w-0 !text-ink" aria-expanded={list} onClick={() => setList(!list)}><span className="truncate">{title(current)}</span><Icon name="down" size={17} className={`transition-transform ${list ? "rotate-180" : ""}`} /></button>
          <button className="btn btn-quiet" onClick={create}><Icon name="plus" />New chat</button>
          {list && <><div className="fixed inset-0 z-10" onClick={() => setList(false)} /><ul className="sheet absolute left-2 top-full z-20 mt-1 max-h-[60dvh] w-88 max-w-[calc(100vw-1rem)] overflow-y-auto p-1.5 shadow-[var(--lift)] sm:left-3">
            {chats.map((c) => <li key={c.id} className="group flex items-center rounded-md hover:bg-tint"><button className="min-w-0 flex-1 px-3 py-2 text-left" aria-current={c.id === current.id || undefined} onClick={() => open(c.id)}><span className={`block truncate ${c.id === current.id ? "font-semibold" : ""}`}>{title(c)}</span>{c.preview && <span className="block truncate text-[0.8125rem] text-muted">{c.preview.replace(/\*\*/g, "")}</span>}</button>
              {confirming === c.id ? <button className="btn btn-danger btn-sm mr-1" onClick={async () => { await api(c.is_main ? `chats/${c.id}/clear` : `chats/${c.id}`, { method: c.is_main ? "POST" : "DELETE" }); await reload(); setSelected(null); setList(false); setConfirming(null); setQuestion({ t: "", n: Date.now() }); }}>{c.is_main ? "Clear?" : "Delete?"}</button>
                : <button className="btn btn-quiet btn-icon" aria-label={c.is_main ? "Clear the main chat" : `Delete ${c.title}`} onClick={() => setConfirming(c.id)}><Icon name="trash" size={18} /></button>}</li>)}</ul></>}
        </div>
        {messaged && <h1 className="sr-only">NAVI chat: {title(current)}</h1>}
        <DemoTour ask={(t) => setQuestion({ t, n: Date.now() })} />
        <div className="min-h-0 flex-1">
          <ChatThread key={`${current.id}-${question?.n ?? 0}`} chatId={current.id} initial={question?.t} empty={(ask) => (
            <div className="pb-4 sm:pt-[5vh]">
              <p className="text-muted">{greeting()}{status?.name ? `, ${status.name}` : ""}</p>
              <h1 className="mt-1 min-h-[2.3em] max-w-[20ch] text-[1.75rem] font-semibold leading-[1.15] tracking-[-0.01em] sm:text-[2.5rem]">{!today ? "\u00a0" : today.totals.waste.usd_day > 0 ? <>Your fleet wastes about {usd(today.totals.waste.usd_day)} of fuel a day.</> : "No fuel waste to report today."}</h1>
              {fleet && <WasteStrip vessels={fleet.vessels} className="mt-6" />}
              <div className="mt-8 grid gap-x-10 gap-y-7 sm:grid-cols-2 xl:block">
                <section><h2 className="field-label mb-2">Ask in your own words, or start here</h2>
                  <div className="flex flex-col items-start gap-2 xl:flex-row xl:flex-wrap">{[today?.items.find((i) => i.question)?.question, "Optimize Scirocco", "How much are we wasting?", "What is a turbocharger?"].filter((x): x is string => !!x).map((t) => <button key={t} className="chip" onClick={() => ask(t)}>{t}</button>)}</div></section>
                {today && <section className="xl:hidden"><h2 className="field-label mb-1">Needs attention today</h2><TodayList today={today} ask={ask} max={4} /></section>}
              </div>
            </div>)} />
        </div>
      </div>
      <aside className="hidden w-80 shrink-0 overflow-y-auto border-l border-rule bg-sheet px-5 py-5 xl:block" aria-label="Today">
        <h2 className="text-lg font-semibold">Today</h2>
        {today ? <><div className="mt-4"><div className="field-label flex items-center gap-2">Fuel wasted <OriginTag kind="estimate" /></div><Money value={today.totals.waste.usd_day} className="mt-2 inline-block text-[2.25rem]" /></div>
          <div className="mt-4 border-b border-rule-strong pb-5"><div className="field-label flex items-center gap-2">Already saved, verified</div><SavingValue totals={today.totals} className="mt-2 inline-block text-2xl" /></div>
          <h3 className="field-label mb-1 mt-4">What needs attention</h3><TodayList today={today} ask={(t) => setQuestion({ t, n: Date.now() })} /></> : null}
      </aside>
    </div>
  );
}
