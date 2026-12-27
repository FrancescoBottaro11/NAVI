"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useData } from "@/lib/api";
import type { Vessel } from "@/lib/types";
import { Icon } from "./Icons";

export const TOUR_KEY = "navi-tour-dismissed";
const STEPS: { title: string; text: string; prompt?: string }[] = [
  { title: "Fleet triage", text: "See who wastes fuel, and whether it is the hull or the engine.", prompt: "How is the fleet doing?" },
  { title: "Sensor guard", text: "A faulty instrument must not drive an adjustment.", prompt: "Can I trust Ponente's data?" },
  { title: "Diagnose, act, verify", text: "Find the fault, schedule the job, mark it done, check the saving.", prompt: "Why is Libeccio wasting fuel?" },
  { title: "Safe optimization", text: "Settings within the engine limits, for the Chief Engineer to approve.", prompt: "Optimize Scirocco" },
  { title: "Bring your own vessel", text: "Import a performance report, a shop test or noon reports." },
];

/** A short guided walk through the demo fleet. Hidden once closed, and absent when there are no demo vessels. */
export function DemoTour({ ask }: { ask: (t: string) => void }) {
  const [shown, setShown] = useState(false), [i, setI] = useState(0);
  const { data } = useData<{ vessels: Vessel[] }>("fleet");
  useEffect(() => { try { setShown(!localStorage.getItem(TOUR_KEY)); } catch {} }, []);
  if (!shown || !data?.vessels.some((v) => v.is_demo)) return null;
  const s = STEPS[i], close = () => { try { localStorage.setItem(TOUR_KEY, "1"); } catch {} setShown(false); };
  return (
    <section aria-label="Guided tour" className="no-print shrink-0 border-b border-rule bg-tint px-4 py-2.5 sm:px-6">
      <div className="mx-auto flex max-w-[46rem] flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-52 flex-1 basis-64"><p className="flex items-center gap-2.5 text-[0.8125rem] text-muted"><span>Tour {i + 1} of {STEPS.length}</span><span aria-hidden="true" className="flex gap-1">{STEPS.map((x, k) => <span key={x.title} className={`h-[3px] w-4 ${k <= i ? "bg-ink" : "bg-rule-strong"}`} />)}</span></p>
          <p className="leading-snug"><b className="font-semibold">{s.title}.</b> {s.text}</p></div>
        <div className="flex flex-wrap items-center gap-1">{s.prompt ? <button className="chip mr-1" onClick={() => ask(s.prompt!)}>{s.prompt}</button> : <Link className="chip mr-1" href="/data">Open Data</Link>}
          <button className="btn btn-quiet btn-sm" disabled={i === 0} onClick={() => setI(i - 1)}>Back</button>
          <button className="btn btn-quiet btn-sm" disabled={i === STEPS.length - 1} onClick={() => setI(i + 1)}>Next</button>
          <button className="btn btn-quiet btn-sm btn-icon" aria-label="Close the tour" onClick={close}><Icon name="close" size={18} /></button>
        </div>
      </div>
    </section>
  );
}
