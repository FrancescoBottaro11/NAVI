"use client";

import { useState } from "react";
import { Loading, Section, PageError, PageHeader, Empty } from "@/components/Primitives";
import { useAsk } from "@/components/Shell";
import { EngineSchematic } from "@/components/EngineSchematic";
import { RichText } from "@/components/ChatThread";
import { useData } from "@/lib/api";

const ORDER = [1, 5, 3, 4, 2, 6];
const STEPS = [["Air comes in", "The turbocharger pushes it in and the cooler cools it: the colder it is, the more oxygen it carries."], ["Fuel burns", "In the cylinder the pressure pushes the piston. If it burns at the right moment, the push is stronger."], ["Gas goes out", "It spins the turbine, which pushes in more air. Then it goes up the funnel."]];
type Glossary = { entries: { id: string; title: string; text: string }[]; faults: { id: string; title: string; plain: string; why: string; check: string; remedy: string }[] };

export default function LearnPage() {
  const { data, error } = useData<Glossary>("glossary"), [q, setQ] = useState(""), ask = useAsk();
  if (error) return <PageError error={error} />;
  if (!data) return <Loading />;
  const match = (t: string) => t.toLowerCase().includes(q.trim().toLowerCase()), entries = data.entries.filter((v) => match(v.title + v.text)), faults = data.faults.filter((g) => match(g.title + g.plain + g.remedy));
  return (
    <>
      <PageHeader title="Learn" subtitle="How a marine engine works, in plain words. For everything else, ask NAVI." />
      <div className="sheet mb-10"><div className="p-4 sm:p-6"><EngineSchematic cylinders={6} order={ORDER} rpm={75} faults={[]} /></div>
      <ol className="grid border-t border-rule sm:grid-cols-3 sm:divide-x sm:divide-rule">{STEPS.map(([t, d], i) => <li key={t} className="p-4 sm:p-5"><h2 className="flex items-baseline gap-2 font-semibold"><span className="figure text-lg text-muted">{i + 1}</span>{t}</h2><p className="mt-1 text-muted">{d}</p></li>)}</ol></div>
      <input className="field mb-8 max-w-md" type="search" placeholder="Search a word" aria-label="Search a word" value={q} onChange={(e) => setQ(e.target.value)} />
      {entries.length + faults.length === 0 && <Empty icon="unknown" title={`“${q}” is not here`}><button className="link" onClick={() => ask(q)}>Ask NAVI</button> instead.</Empty>}
      {entries.length > 0 && <Section title="The words"><dl className="grid gap-x-10 md:grid-cols-2">{entries.map((v) => <div key={v.id} className="border-t border-rule py-4"><dt className="font-semibold">{v.title}</dt><dd className="mt-0.5 text-muted"><RichText text={v.text} /></dd></div>)}</dl></Section>}
      {faults.length > 0 && <Section title="The faults NAVI recognises"><div className="sheet px-4 py-1">{faults.map((g) => <details key={g.id} className="border-t border-rule py-3 first:border-0"><summary className="toggle w-full! font-semibold">{g.title}</summary><div className="max-w-[70ch] space-y-1.5 pb-1 pl-5 pt-2"><p>{g.plain}</p><p className="text-muted">{g.why}</p><p><b className="font-semibold">Check:</b> {g.check}</p><p><b className="font-semibold">Remedy:</b> {g.remedy}</p></div></details>)}</div></Section>}
    </>
  );
}
