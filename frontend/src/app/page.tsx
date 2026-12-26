"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { DemoTour } from "@/components/DemoTour";
import { ChatThread } from "@/components/ChatThread";
import { Loading, ErrorBox, Money } from "@/components/Primitives";
import { Icon } from "@/components/Icons";
import { Mascot } from "@/components/Brand";
import { TodayList } from "@/components/Cards";
import { api, useData } from "@/lib/api";
import type { AppStatus, ChatSummary, Today } from "@/lib/types";

const greeting = () => { const h = new Date().getHours(); return h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; };

export default function ChatPage() {
  const { data: chats, error, reload } = useData<ChatSummary[]>("chats"), { data: today } = useData<Today>("today"), { data: status } = useData<AppStatus>("status");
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
        <div className="relative flex shrink-0 items-center justify-between gap-2 border-b border-rule px-3 py-2">
          <button className="btn btn-quiet min-w-0 !text-ink" aria-expanded={list} onClick={() => setList(!list)}><Icon name="menu" /><span className="truncate">{title(current)}</span></button>
          <button className="btn btn-quiet" onClick={create}><Icon name="plus" />New chat</button>
          {list && <><div className="fixed inset-0 z-10" onClick={() => setList(false)} /><ul className="sheet absolute left-3 top-full z-20 mt-1 max-h-[60dvh] w-80 max-w-[calc(100vw-1.5rem)] overflow-y-auto p-1.5 shadow-[var(--lift)]">
            {chats.map((c) => <li key={c.id} className="group flex items-center rounded-md hover:bg-water-light"><button className={`min-w-0 flex-1 px-3 py-2 text-left ${c.id === current.id ? "font-semibold" : ""}`} onClick={() => open(c.id)}><span className="block truncate">{title(c)}</span>{c.preview && <span className="block truncate text-[0.875rem] font-normal text-muted">{c.preview}</span>}</button>
              {confirming === c.id ? <button className="btn !min-h-8 mr-1 text-red-text" onClick={async () => { await api(c.is_main ? `chats/${c.id}/clear` : `chats/${c.id}`, { method: c.is_main ? "POST" : "DELETE" }); await reload(); setSelected(null); setList(false); setConfirming(null); setQuestion({ t: "", n: Date.now() }); }}>{c.is_main ? "Clear?" : "Delete?"}</button>
                : <button className="btn btn-quiet !px-2" aria-label={c.is_main ? "Clear the main chat" : `Delete ${c.title}`} onClick={() => setConfirming(c.id)}><Icon name="trash" size={18} /></button>}</li>)}</ul></>}
        </div>
        {messaged && <h1 className="sr-only">NAVI chat: {title(current)}</h1>}
        <DemoTour ask={(t) => setQuestion({ t, n: Date.now() })} />
        <div className="min-h-0 flex-1">
          <ChatThread key={`${current.id}-${question?.n ?? 0}`} chatId={current.id} initial={question?.t} empty={(ask) => (
            <div className="pb-4 pt-[8vh]">
              <Mascot size={76} />
              <h1 className="mt-5 text-3xl font-semibold leading-tight sm:text-4xl">{greeting()}{status?.name ? `, ${status.name}` : ""}.</h1>
              <p className="mt-2 max-w-[52ch] text-lg text-muted">I read the engine data, tell you where fuel is wasted and what to adjust. Ask in your own words.</p>
              <div className="mt-6 flex flex-wrap gap-2">{[today?.items.find((i) => i.question)?.question, "Optimize Scirocco", "How much are we wasting?", "What is a turbocharger?"].filter((x): x is string => !!x).map((t) => <button key={t} className="chip" onClick={() => ask(t)}>{t}</button>)}</div>
            </div>)} />
        </div>
      </div>
      <aside className="hidden w-80 shrink-0 overflow-y-auto border-l border-rule px-5 py-6 xl:block" aria-label="Today">
        <h2 className="text-xl font-semibold">Today</h2>
        {today ? <><div className="mt-4"><div className="field-label">Fuel wasted</div><Money value={today.totals.waste.usd_day} className="text-[2.1rem]" /></div>
          <div className="mt-4 border-b border-rule-strong pb-4"><div className="field-label">Already saved, verified</div><Money value={today.totals.saving_usd_day} className="text-2xl text-green-text" /></div>
          <div className="mt-1"><TodayList today={today} ask={(t) => setQuestion({ t, n: Date.now() })} /></div></> : null}
      </aside>
    </div>
  );
}
