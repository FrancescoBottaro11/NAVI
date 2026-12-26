"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { createContext, Suspense, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, notify, useData } from "@/lib/api";
import type { AppStatus, ChatSummary, PageContext } from "@/lib/types";
import { ChatThread } from "./ChatThread";
import { Icon } from "./Icons";
import { Logo, Mascot } from "./Brand";

const PAGES = [["/", "Chat", "chat"], ["/fleet", "Fleet", "fleet"], ["/problems", "Problems", "problems"], ["/optimize", "Optimize", "optimize"], ["/interventions", "Interventions", "interventions"], ["/data", "Data", "data"], ["/reports", "Reports", "reports"], ["/learn", "Learn", "learn"], ["/settings", "Settings", "settings"]] as const;
const active = (p: string, v: string) => (v === "/" ? p === "/" : p.startsWith(v) || (v === "/fleet" && p.startsWith("/vessels")));

const Assistant = createContext<(t?: string) => void>(() => {});
/** From any page: opens NAVI, if needed with a question already asked. */
export const useAsk = () => useContext(Assistant);

function useTheme() {
  const [theme, setTheme] = useState<string>("day");
  useEffect(() => setTheme(document.documentElement.dataset.theme ?? "day"), []);
  return [theme, () => { const t = theme === "night" ? "day" : "night"; document.documentElement.dataset.theme = t; try { localStorage.setItem("navi-theme", t); } catch {} setTheme(t); }] as const;
}
function ThemeButton({ compact = false }: { compact?: boolean }) {
  const [t, toggle] = useTheme();
  return <button className={`btn btn-quiet ${compact ? "!px-2" : "w-full !justify-start !px-3 !font-medium"}`} onClick={toggle} aria-label={t === "night" ? "Switch to day colors" : "Switch to night colors"}><Icon name={t === "night" ? "sun" : "moon"} />{!compact && (t === "night" ? "Day" : "Night")}</button>;
}

export function Shell({ children }: { children: ReactNode }) {
  return <Suspense><Inner>{children}</Inner></Suspense>;
}
function Inner({ children }: { children: ReactNode }) {
  const p = usePathname(), q = useSearchParams(), [menu, setMenu] = useState(false), [open, setOpen] = useState(false), [question, setQuestion] = useState<{ t: string; n: number } | null>(null);
  const { data: status } = useData<AppStatus>("status"), lastFile = useRef<string | null | undefined>(undefined);
  useEffect(() => { setMenu(false); }, [p, q]);
  // Files that arrive in the watched folder change the pages by themselves
  useEffect(() => {
    const t = setInterval(async () => { if (document.hidden) return; try { const s = await api<AppStatus>("status"); if (lastFile.current !== undefined && s.last_file !== lastFile.current) notify(); lastFile.current = s.last_file; } catch {} }, 8000);
    return () => clearInterval(t);
  }, []);
  const vesselId = p.startsWith("/vessels/") ? decodeURIComponent(p.split("/")[2]) : q.get("vessel");
  const { data: inView } = useData<{ name: string }>(vesselId ? `vessels/${encodeURIComponent(vesselId)}` : null);
  const vesselName = vesselId ? inView?.name : undefined;
  const context = useMemo<PageContext>(() => {
    const base = p === "/" ? "chat" : p.split("/")[1], vessel = p.startsWith("/vessels/") ? decodeURIComponent(p.split("/")[2]) : q.get("vessel");
    return { page: base === "vessels" ? "vessel" : ["fleet", "problems", "optimize", "interventions", "data", "reports", "settings"].includes(base) ? base : base === "learn" ? "settings" : "chat", vessel_id: vessel };
  }, [p, q]);
  const ask = (t?: string) => { setOpen(true); if (t) setQuestion({ t, n: Date.now() }); };
  const nav = () => PAGES.map(([h, n, i]) => <Link key={h} href={h} aria-current={active(p, h) ? "page" : undefined} className={`flex items-center gap-3 rounded-lg px-3 py-2 font-medium transition-colors ${active(p, h) ? "bg-water text-ink" : "text-muted hover:bg-water-light hover:text-ink"}`}><Icon name={i} />{n}{h === "/" && !!status?.to_confirm && <span className="pending-count ml-auto rounded-full border border-land-border bg-land px-2 text-[0.8125rem] font-semibold text-ink">{status.to_confirm}<span className="sr-only"> waiting for your ok</span></span>}</Link>);
  return (
    <Assistant.Provider value={ask}>
      <div className="screen-h flex flex-col lg:flex-row">
        <aside className="no-print hidden w-56 shrink-0 flex-col border-r border-rule px-3 py-5 lg:flex">
          <Link href="/" className="mb-6 px-3"><Logo /></Link><nav aria-label="Pages" className="space-y-0.5">{nav()}</nav>
          <div className="mt-auto space-y-1">{p !== "/" && <AskButton onClick={() => ask()} className="mb-2 w-full justify-center" />}<ThemeButton />{status && <Link href="/settings" className="block px-3 font-narrow text-[0.875rem] text-muted hover:text-ink">{status.mode === "local" ? "Answered by the local brain" : status.ready ? `Answered by ${status.model}` : "The model key is missing"}</Link>}</div>
        </aside>
        <header className="no-print flex shrink-0 items-center justify-between border-b border-rule px-3 py-2 lg:hidden"><button className="btn btn-quiet !px-2" aria-label="Menu" aria-expanded={menu} onClick={() => setMenu(!menu)}><Icon name={menu ? "close" : "menu"} size={24} /></button><Link href="/"><Logo /></Link><span className="flex items-center gap-1">{p !== "/" && <AskButton onClick={() => ask()} />}<ThemeButton compact /></span></header>
        {menu && <nav aria-label="Pages" className="absolute inset-x-0 top-[57px] z-30 grid grid-cols-2 gap-1 border-b border-rule bg-paper p-3 shadow-[var(--lift)] lg:hidden">{nav()}</nav>}
        <main className={`min-h-0 min-w-0 flex-1 ${p === "/" ? "" : "scroll-area overflow-y-auto"}`}>{p === "/" ? children : <div className="mx-auto max-w-[72rem] px-4 pb-12 pt-6 sm:px-8 lg:pt-4"><div className="no-print mb-1 hidden min-h-9 justify-end lg:flex"><AskButton onClick={() => ask()} context={vesselName} /></div>{children}</div>}</main>
        {p !== "/" && <Panel open={open} close={() => setOpen(false)} vesselName={vesselName} context={context} question={question} />}
      </div>
    </Assistant.Provider>
  );
}

function AskButton({ onClick, context, className = "" }: { onClick: () => void; context?: string; className?: string }) {
  return <button onClick={onClick} className={`ask-navi flex min-h-9 items-center gap-2 whitespace-nowrap rounded-full border border-magenta py-0.5 pl-1.5 pr-3 text-[0.9375rem] font-semibold text-magenta-text hover:bg-magenta-tint ${className}`}><Mascot size={26} />Ask NAVI{context && <span className="font-medium"> · {context}</span>}</button>;
}

function Panel({ open, close, vesselName, context, question }: { open: boolean; close: () => void; vesselName?: string; context: PageContext; question: { t: string; n: number } | null }) {
  const { data: chats } = useData<ChatSummary[]>(open ? "chats" : null), id = chats?.find((c) => c.is_main)?.id;
  useEffect(() => { if (!open) return; const f = (e: KeyboardEvent) => e.key === "Escape" && !document.querySelector("dialog[open]") && close(); addEventListener("keydown", f); return () => removeEventListener("keydown", f); }, [open, close]);
  if (!open) return null;
  return (
    <section aria-label="NAVI" className="no-print arrive fixed inset-x-0 bottom-0 z-40 flex h-[88dvh] flex-col rounded-t-2xl border border-rule-strong bg-paper shadow-[var(--lift)] sm:inset-x-auto sm:bottom-5 sm:right-5 sm:h-[min(44rem,calc(100dvh-2.5rem))] sm:w-[27rem] sm:rounded-2xl">
      <div className="flex items-center justify-between border-b border-rule py-2 pl-4 pr-2"><span className="flex items-center gap-2 font-semibold"><Mascot size={28} />NAVI{vesselName && <span className="rounded-full bg-water px-2 py-0.5 text-[0.8125rem] font-medium">Context: {vesselName}</span>}</span><span><Link href="/" className="btn btn-quiet !min-h-9 !font-medium">Open the chat</Link><button className="btn btn-quiet !min-h-9 !px-2" onClick={close} aria-label="Close NAVI"><Icon name="close" /></button></span></div>
      <div className="min-h-0 flex-1">{id && <ChatThread key={`${id}-${question?.n ?? 0}`} chatId={id} context={context} initial={question?.t} narrow empty={(ask) => <div className="space-y-3"><p>Ask me anything about this page.</p><div className="flex flex-wrap gap-2">{(context.vessel_id ? ["Why is it burning so much?", "How can it be improved?", "Show me the trend"] : ["What should I look at today?", "How much are we wasting?", "How is the fleet?"]).map((t) => <button key={t} className="chip" onClick={() => ask(t)}>{t}</button>)}</div></div>} />}</div>
    </section>
  );
}
