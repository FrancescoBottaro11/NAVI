"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, notify, sendStreaming, ApiError } from "@/lib/api";
import type { Action, Message, MeasurementFile, PageContext } from "@/lib/types";
import { Icon } from "./Icons";
import { Mascot } from "./Brand";
import { ActionCard, CardView } from "./Cards";

/** The little Markdown NAVI uses: bold, internal links, lists. No HTML. */
function inline(t: string): ReactNode[] {
  return t.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\((?:\/|https:\/\/)[^)\s]+\))/g).map((p, i) => {
    if (p.startsWith("**")) return <strong key={i} className="font-semibold">{p.slice(2, -2)}</strong>;
    const l = p.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    return l ? <Link key={i} href={l[2]} className="link">{l[1]}</Link> : <Fragment key={i}>{p}</Fragment>;
  });
}
export function RichText({ text }: { text: string }) {
  return <div className="space-y-2.5">{text.trim().split(/\n{2,}/).map((b, i) => {
    const r = b.split("\n");
    if (r.every((x) => /^\s*[-*] /.test(x))) return <ul key={i} className="list-disc space-y-1 pl-5 marker:text-magenta">{r.map((x, j) => <li key={j}>{inline(x.replace(/^\s*[-*] /, ""))}</li>)}</ul>;
    if (r.every((x) => /^\s*\d+[.)] /.test(x))) return <ol key={i} className="list-decimal space-y-1 pl-5">{r.map((x, j) => <li key={j}>{inline(x.replace(/^\s*\d+[.)] /, ""))}</li>)}</ol>;
    return <p key={i}>{r.map((x, j) => <Fragment key={j}>{j > 0 && <br />}{inline(x.replace(/^#+ /, ""))}</Fragment>)}</p>;
  })}</div>;
}

const WAITING = ["Reading the data…", "Doing the calculations…", "Checking the limits…", "Almost there…"];
function Thinking({ step }: { step: string }) {
  const [i, setI] = useState(0);
  useEffect(() => { const t = setInterval(() => setI((x) => Math.min(x + 1, WAITING.length - 1)), 2600); return () => clearInterval(t); }, []);
  return <div className="flex items-center gap-3 text-muted" role="status"><Mascot state="thinking" size={34} />{step || WAITING[i]}</div>;
}

export function ChatThread({ chatId, context, empty, initial, narrow = false }: { chatId: string; context?: PageContext; empty: (ask: (t: string) => void) => ReactNode; initial?: string | null; narrow?: boolean }) {
  const [messages, setMessages] = useState<Message[] | null>(null), [text, setText] = useState(""), [busy, setBusy] = useState(false), [error, setError] = useState<{ text: string; retry?: () => void } | null>(null);
  const [step, setStep] = useState("");
  const [files, setFiles] = useState<MeasurementFile[]>([]), [over, setOver] = useState(false), [fresh, setFresh] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null), picker = useRef<HTMLInputElement>(null), started = useRef<string | null>(null), sending = useRef(false);

  const send = useCallback(async (t: string, attached: MeasurementFile[] = [], key = crypto.randomUUID()) => {
    const clean = t.trim();
    if ((!clean && !attached.length) || sending.current) return;
    sending.current = true; setBusy(true); setStep(""); setError(null); setText(""); setFiles([]);
    const mine = { id: `mine-${key}`, role: "user", text: clean, created_at: new Date().toISOString(), sources: [], cards: [], actions: [], followups: [], attachments: attached.map((f) => ({ id: f.id, file_name: f.file_name })), from_page: null, outcomes: [] } as Message;
    setMessages((m) => [...(m ?? []).filter((x) => x.id !== mine.id), mine]);
    try {
      const r = await sendStreaming<{ message: Message; updated_actions: Action[] }>(chatId, { text: clean, attachments: attached.map((f) => f.id), key, context: context ?? { page: "chat" } }, setStep);
      const updated = new Map(r.updated_actions.map((a) => [a.action_id, a]));
      setMessages((m) => [...(m ?? []).map((x) => (x.actions.some((a) => updated.has(a.action_id)) ? { ...x, actions: x.actions.map((a) => updated.get(a.action_id) ?? a) } : x)), { ...r.message, actions: r.message.actions.map((a) => updated.get(a.action_id) ?? a) }]);
      setFresh(r.message.id);
      notify();
    } catch (e) {
      setError({ text: (e as ApiError).message, retry: () => send(clean, attached, key) });
    } finally { sending.current = false; setBusy(false); if (matchMedia("(pointer: fine)").matches) box.current?.focus(); }
  }, [chatId, context]);

  useEffect(() => {
    let alive = true; setMessages(null); setError(null);
    api<{ messages: Message[] }>(`chats/${chatId}`).then((d) => {
      if (!alive) return; setMessages(d.messages);
      if (initial && started.current !== initial) { started.current = initial; send(initial); }
    }).catch((e) => alive && setError({ text: e.message }));
    return () => { alive = false; };
  }, [chatId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    // Opening a chat with something to decide lands on it; otherwise on the latest message
    const waiting = !fresh && !busy ? bottom.current?.parentElement?.querySelector("[data-pending]") : null;
    if (waiting) waiting.scrollIntoView({ block: "center" }); else bottom.current?.scrollIntoView({ block: "end", behavior: fresh ? "smooth" : "auto" });
  }, [messages, busy, error, fresh]);
  useEffect(() => { const a = box.current; if (a) { a.style.height = "auto"; a.style.height = `${Math.min(a.scrollHeight, 180)}px`; } }, [text]);

  const upload = async (list: FileList | null) => {
    for (const f of [...(list ?? [])].slice(0, 5)) {
      const form = new FormData(); form.append("file", f); form.append("chat_id", chatId);
      try { const x = await api<MeasurementFile>("files", { form }); setFiles((q) => [...q, x]); setError(null); } catch (e) { setError({ text: `${f.name}: ${(e as Error).message}` }); }
    }
    if (picker.current) picker.current.value = "";
  };
  const last = messages?.[messages.length - 1], pad = narrow ? "px-4" : "px-4 sm:px-6";
  return (
    <div className="flex h-full min-h-0 flex-col" onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false); }} onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}>
      <div className={`scroll-area min-h-0 flex-1 overflow-y-auto ${over ? "bg-water-light" : ""}`}>
        <div className={`mx-auto max-w-[46rem] pb-6 pt-6 ${pad}`} aria-live="polite">
          {messages?.length === 0 && !busy && empty(send)}
          <div className="space-y-7">
            {messages?.map((m) => m.role === "user" ? (
              <div key={m.id} className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-water px-4 py-2.5">
                {m.attachments.map((f) => <div key={f.id} className="flex items-center gap-1.5 font-medium"><Icon name="clip" size={16} />{f.file_name}</div>)}
                <span className="whitespace-pre-wrap break-words">{m.text}</span></div>
            ) : (
              <div key={m.id} className={`flex gap-3 ${m.id === fresh ? "arrive" : ""}`}>
                {!narrow && <Mascot size={34} state={m.actions.some((a) => a.status === "pending") ? "alert" : m.actions.length ? "done" : "ready"} />}
                <div className="min-w-0 flex-1 space-y-3.5 pt-1">
                  <RichText text={m.text} />
                  {m.cards.map((c, i) => <CardView key={i} card={c} ask={send} />)}
                  {m.actions.map((a) => <ActionCard key={a.action_id} action={a} update={(n) => setMessages((q) => (q ?? []).map((x) => ({ ...x, actions: x.actions.map((y) => (y.action_id === n.action_id ? n : y)) })))} />)}
                  {m.sources.length > 0 && <div className="font-narrow text-[0.875rem] text-muted">From: {m.sources.map((f, i) => <Fragment key={i}>{i > 0 && ", "}{f.href ? <Link href={f.href} className="link">{f.label}</Link> : f.label}</Fragment>)}</div>}
                  {m.id === last?.id && !busy && m.followups.length > 0 && <div className="flex flex-wrap gap-2">{m.followups.filter((s) => !(m.actions.length > 0 && /^(Yes|No)$/.test(s)) && !(s === "Undo" && m.actions.some((a) => a.undoable))).map((s) => <button key={s} className="chip" onClick={() => send(s)}>{s}</button>)}</div>}
                </div>
              </div>
            ))}
            {busy && <Thinking step={step} />}
            {error && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[10px] border border-red bg-red-tint p-3"><span className="min-w-0 flex-1">{error.text}</span>{error.retry && <button className="btn btn-outline" onClick={error.retry}>Try again</button>}</div>}
          </div>
          <div ref={bottom} className="h-1" />
        </div>
      </div>
      <form className={`no-print mx-auto w-full max-w-[46rem] pb-4 ${pad}`} onSubmit={(e) => { e.preventDefault(); send(text, files); }}>
        {files.length > 0 && <div className="mb-2 flex flex-wrap gap-2">{files.map((f) => <span key={f.id} className="flex items-center gap-2 rounded-md bg-water px-2.5 py-1 text-[0.9375rem]"><Icon name="clip" size={16} />{f.file_name}<button type="button" aria-label={`Remove ${f.file_name}`} onClick={() => setFiles((q) => q.filter((x) => x.id !== f.id))}><Icon name="close" size={16} /></button></span>)}</div>}
        <div className="flex items-end gap-1 rounded-2xl border border-rule-strong bg-sheet p-1.5 shadow-[var(--lift)] focus-within:border-ink">
          <input ref={picker} type="file" accept=".csv,.xlsx,.txt,.tsv" multiple hidden onChange={(e) => upload(e.target.files)} />
          <button type="button" className="btn btn-quiet !px-2" aria-label="Attach a measurement file" title="Attach a measurement file (CSV or Excel)" onClick={() => picker.current?.click()}><Icon name="clip" size={22} /></button>
          <textarea ref={box} rows={1} value={text} maxLength={4000} aria-label="Message NAVI" placeholder={narrow ? "Ask or ask to do" : "Ask something, or say what to do"} className="min-h-10 flex-1 resize-none bg-transparent px-1 py-2 outline-none placeholder:text-muted"
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text, files); } }} />
          <button type="submit" className="btn btn-navi !min-w-10 !rounded-xl !px-2" disabled={busy || (!text.trim() && !files.length)} aria-label="Send"><Icon name="send" size={22} /></button>
        </div>
      </form>
    </div>
  );
}
