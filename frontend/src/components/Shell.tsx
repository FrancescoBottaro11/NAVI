"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { createContext, Suspense, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, notify, useData } from "@/lib/api";
import type { AppStatus, ChatSummary, PageContext } from "@/lib/types";
import { ChatThread } from "./ChatThread";
import { Icon } from "./Icons";
import { Logo, NaviMark } from "./Brand";

type Page = readonly [href: string, name: string, icon: string];
const WORK: Page[] = [["/", "Chat", "chat"], ["/fleet", "Fleet", "fleet"], ["/problems", "Problems", "problems"], ["/optimize", "Optimize", "optimize"], ["/interventions", "Interventions", "interventions"]];
const RECORDS: Page[] = [["/data", "Data", "data"], ["/reports", "Reports", "reports"]];
const SUPPORT: Page[] = [["/learn", "Learn", "learn"], ["/settings", "Settings", "settings"]];
/** On a phone the four pages used most stay under the thumb, the others are behind "More". */
const THUMB = WORK.slice(0, 4), BEHIND = [WORK[4], ...RECORDS, ...SUPPORT];
const active = (p: string, v: string) => (v === "/" ? p === "/" : p.startsWith(v) || (v === "/fleet" && p.startsWith("/vessels")));

const Assistant = createContext<(t?: string) => void>(() => {});
/** From any page: opens NAVI, if needed with a question already asked. */
export const useAsk = () => useContext(Assistant);

function useTheme() {
  const [theme, setTheme] = useState<string>("day");
  useEffect(() => setTheme(document.documentElement.dataset.theme ?? "day"), []);
  return [theme, () => { const t = theme === "night" ? "day" : "night"; document.documentElement.dataset.theme = t; try { localStorage.setItem("navi-theme", t); } catch {} setTheme(t); }] as const;
}

/* Items of the side bar: an icon with a small name on tablets, a full row on wide screens. */
const ITEM = "group relative flex w-full flex-col items-center gap-1 rounded-md px-1 py-2 text-center text-[0.6875rem] font-medium leading-tight transition-colors lg:flex-row lg:gap-3 lg:px-3 lg:text-left lg:text-[0.9375rem]";
const IDLE = "text-on-hull-muted hover:bg-hull-raised hover:text-on-hull";

function ThemeButton({ compact = false }: { compact?: boolean }) {
  const [t, toggle] = useTheme(), icon = <Icon name={t === "night" ? "sun" : "moon"} />;
  return <button className={compact ? `btn btn-icon ${IDLE}` : `${ITEM} ${IDLE}`} onClick={toggle} aria-label={t === "night" ? "Switch to day colors" : "Switch to night colors"}>{icon}{!compact && (t === "night" ? "Day" : "Night")}</button>;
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
  const waiting = status?.to_confirm ?? 0, chat = p === "/";
  const side = (pages: Page[]) => pages.map(([h, n, i]) => (
    <Link key={h} href={h} aria-current={active(p, h) ? "page" : undefined} className={`${ITEM} ${active(p, h) ? "bg-hull-raised text-on-hull" : IDLE}`}>
      {active(p, h) && <span aria-hidden="true" className="absolute -left-2 top-1/2 h-[3px] w-3.5 -translate-y-1/2 bg-[var(--hull-magenta)] lg:-left-3 lg:w-4" />}
      <Icon name={i} />{n}
      {h === "/" && waiting > 0 && <span className="pending-count absolute right-1.5 top-1 rounded bg-amber-tint px-1.5 text-[0.75rem] font-semibold text-amber-text lg:static lg:ml-auto">{waiting}<span className="sr-only"> waiting for your ok</span></span>}
    </Link>
  ));
  const answeredBy = status && (status.mode === "local" ? "Answered by the local brain" : status.ready ? `Answered by ${status.model}` : "The model key is missing");
  return (
    <Assistant.Provider value={ask}>
      <div className="screen-h flex flex-col md:flex-row">
        <aside className="no-print on-hull hidden w-[5.25rem] shrink-0 flex-col overflow-y-auto overflow-x-hidden bg-hull px-2 py-4 text-on-hull md:flex lg:w-56 lg:px-3 lg:py-5">
          <Link href="/" className="mb-5 self-center lg:mb-7 lg:self-start lg:px-3"><span className="lg:hidden"><Logo compact /></span><span className="hidden lg:block"><Logo /></span></Link>
          <nav aria-label="Pages" className="space-y-0.5">{side(WORK)}<div className="!my-3 border-t border-hull-line" />{side(RECORDS)}<div className="!my-3 border-t border-hull-line" />{side(SUPPORT)}</nav>
          <div className="mt-auto space-y-1 pt-6">{!chat && <AskButton onClick={() => ask()} stacked />}<ThemeButton />{answeredBy && <Link href="/settings" className="hidden px-3 pt-1 text-[0.8125rem] text-on-hull-muted hover:text-on-hull lg:block">{answeredBy}</Link>}</div>
        </aside>
        <header className="no-print on-hull flex h-13 shrink-0 items-center justify-between bg-hull pl-4 pr-2 text-on-hull md:hidden"><Link href="/"><Logo /></Link><span className="flex items-center gap-1">{!chat && <AskButton onClick={() => ask()} />}<ThemeButton compact /></span></header>
        <main className={`relative min-h-0 min-w-0 flex-1 ${chat ? "" : "scroll-area overflow-y-auto scroll-smooth"}`}>{chat ? children : <div className="mx-auto max-w-[76rem] px-4 pb-14 pt-6 sm:px-7 lg:pt-8">{children}</div>}</main>
        {!chat && <Panel open={open} close={() => setOpen(false)} vesselName={vesselName} context={context} question={question} />}
        {menu && <><div className="no-print fixed inset-0 z-30 bg-[#071215]/50 md:hidden" onClick={() => setMenu(false)} />
          <nav id="more-pages" aria-label="More pages" className="no-print on-hull arrive fixed inset-x-0 bottom-[calc(3.75rem+env(safe-area-inset-bottom))] z-40 grid grid-cols-2 gap-1 rounded-t-xl bg-hull p-3 text-on-hull md:hidden">
            {BEHIND.map(([h, n, i]) => <Link key={h} href={h} aria-current={active(p, h) ? "page" : undefined} className={`flex min-h-12 items-center gap-3 rounded-md px-3 font-medium ${active(p, h) ? "bg-hull-raised" : "text-on-hull-muted"}`}><Icon name={i} />{n}</Link>)}
          </nav></>}
        <nav aria-label="Main pages" className="no-print on-hull relative z-40 grid h-[calc(3.75rem+env(safe-area-inset-bottom))] shrink-0 grid-cols-5 bg-hull pb-[env(safe-area-inset-bottom)] text-on-hull md:hidden">
          {THUMB.map(([h, n, i]) => <Link key={h} href={h} aria-current={active(p, h) ? "page" : undefined} className={`relative flex flex-col items-center justify-center gap-1 text-[0.6875rem] font-medium ${active(p, h) && !menu ? "" : "text-on-hull-muted"}`}>
            {active(p, h) && !menu && <span aria-hidden="true" className="absolute top-0 h-[3px] w-8 bg-[var(--hull-magenta)]" />}<Icon name={i} size={22} />{n}
            {h === "/" && waiting > 0 && <span className="absolute right-[calc(50%-1.35rem)] top-2 size-2.5 rounded-full border-2 border-hull bg-[#e0a63e]"><span className="sr-only">{waiting} waiting for your ok</span></span>}</Link>)}
          <button aria-expanded={menu} aria-controls="more-pages" onClick={() => setMenu(!menu)} className={`flex flex-col items-center justify-center gap-1 text-[0.6875rem] font-medium ${menu || BEHIND.some(([h]) => active(p, h)) ? "" : "text-on-hull-muted"}`}><Icon name={menu ? "close" : "more"} size={22} />More</button>
        </nav>
      </div>
    </Assistant.Provider>
  );
}

function AskButton({ onClick, stacked = false }: { onClick: () => void; stacked?: boolean }) {
  return <button onClick={onClick} style={{ ["--mark-disc" as string]: "var(--hull-magenta)" }} className={`ask-navi flex items-center rounded-md border border-[var(--hull-magenta)] font-semibold text-on-hull transition-colors hover:bg-hull-raised ${stacked ? "mb-2 w-full flex-col justify-center gap-1 px-1 py-2 text-[0.6875rem] lg:flex-row lg:gap-2.5 lg:text-[0.9375rem]" : "min-h-10 gap-2 px-3 text-[0.875rem]"}`}><NaviMark size={22} />Ask NAVI</button>;
}

/** NAVI beside the page: a column of its own when there is room, so the data stay readable, a sheet on top otherwise. */
function Panel({ open, close, vesselName, context, question }: { open: boolean; close: () => void; vesselName?: string; context: PageContext; question: { t: string; n: number } | null }) {
  const { data: chats } = useData<ChatSummary[]>(open ? "chats" : null), id = chats?.find((c) => c.is_main)?.id;
  useEffect(() => { if (!open) return; const f = (e: KeyboardEvent) => e.key === "Escape" && !document.querySelector("dialog[open]") && close(); addEventListener("keydown", f); return () => removeEventListener("keydown", f); }, [open, close]);
  if (!open) return null;
  return (
    <section aria-label="NAVI" className="no-print arrive fixed inset-x-0 bottom-0 z-50 flex h-[88dvh] flex-col rounded-t-xl border border-rule-strong bg-paper shadow-[var(--lift)] md:inset-y-0 md:left-auto md:right-0 md:h-auto md:w-[26rem] md:rounded-none md:border-y-0 md:border-r-0 xl:static xl:z-auto xl:shadow-none">
      <div className="flex items-center justify-between gap-2 border-b border-rule bg-sheet py-2 pl-4 pr-2"><span className="flex min-w-0 items-center gap-2.5 font-semibold"><NaviMark size={24} />NAVI{vesselName && <span className="truncate text-[0.875rem] font-normal text-muted">Context: {vesselName}</span>}</span><span className="flex shrink-0"><Link href="/" className="btn btn-quiet btn-sm">Open the chat</Link><button className="btn btn-quiet btn-sm btn-icon" onClick={close} aria-label="Close NAVI"><Icon name="close" /></button></span></div>
      <div className="min-h-0 flex-1">{id && <ChatThread key={`${id}-${question?.n ?? 0}`} chatId={id} context={context} initial={question?.t} narrow empty={(ask) => <div className="space-y-3"><p>Ask me anything about this page.</p><div className="flex flex-col items-start gap-2">{(context.vessel_id ? ["Why is it burning so much?", "How can it be improved?", "Show me the trend"] : ["What should I look at today?", "How much are we wasting?", "How is the fleet?"]).map((t) => <button key={t} className="chip" onClick={() => ask(t)}>{t}</button>)}</div></div>} />}</div>
    </section>
  );
}
