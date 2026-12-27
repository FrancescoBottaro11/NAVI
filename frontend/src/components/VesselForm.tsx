"use client";

import { useState } from "react";
import { Problem } from "@/components/Primitives";
import { api, notify } from "@/lib/api";
import type { VesselDetail } from "@/lib/types";

export function Field({ label, help, children }: { label: string; help?: string; children: React.ReactNode }) {
  return <label className="block"><span className="mb-1 block text-[0.875rem] font-medium leading-snug">{label}</span>{children}{help && <span className="mt-1 block text-[0.8125rem] text-muted">{help}</span>}</label>;
}
const TEXT_FIELDS = ["name", "fuel", "chief_engineer", "type", "control", "model", "notes", "lng_cycle"];
/** Adds a vessel or corrects its data. */
export function VesselForm({ vessel, done }: { vessel?: VesselDetail; done: (v: VesselDetail) => void }) {
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  return (
    <form className="space-y-4" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setError("");
      const d: Record<string, unknown> = {};
      for (const [k, v] of new FormData(e.currentTarget)) { const s = String(v).trim(); if (s === "" && !vessel) continue; d[k] = TEXT_FIELDS.includes(k) ? s : Number(s.replace(/,/g, "")); }
      if ("eu_share" in d) d.eu_share = Number(d.eu_share) / 100;
      try { const v = await api<VesselDetail>(vessel ? `vessels/${vessel.id}` : "vessels", { method: vessel ? "PATCH" : "POST", body: d }); notify(); done(v); } catch (x) { setError((x as Error).message); } finally { setBusy(false); }
    }}>
      <Field label="Name"><input className="field" name="name" required maxLength={80} defaultValue={vessel?.name} autoFocus /></Field>
      {!vessel && <><div className="grid grid-cols-3 gap-3"><Field label="Power (kW)"><input className="field" name="power_kw" inputMode="decimal" required placeholder="12000" /></Field><Field label="RPM"><input className="field" name="rpm" inputMode="decimal" placeholder="90" /></Field><Field label="Cylinders"><input className="field" name="cylinders" inputMode="numeric" placeholder="6" /></Field></div>
        <Field label="Engine model"><input className="field" name="model" placeholder="6S60ME-C8.5" /></Field>
        <Field label="Control" help="Older engines have a camshaft."><select className="field" name="control"><option value="electronic">Electronic</option><option value="camshaft">Camshaft</option></select></Field></>}
      <div className="grid grid-cols-2 gap-3"><Field label="Fuel"><select className="field" name="fuel" defaultValue={vessel?.fuel ?? "VLSFO"}>{["VLSFO", "HSFO", "MGO", "LNG"].map((c) => <option key={c}>{c}</option>)}</select></Field><Field label="Sea days per year"><input className="field" name="sea_days_per_year" inputMode="numeric" defaultValue={vessel?.sea_days_per_year ?? 250} /></Field></div>
      <Field label="European voyages (%)" help="Used for the CO₂ cost: 100 if it sails only between European ports, 50 if it leaves from or arrives in Europe."><input className="field" name="eu_share" inputMode="decimal" defaultValue={vessel ? Math.round(vessel.eu_share * 100) : 0} /></Field>
      {vessel && <Field label="Auxiliary and boiler fuel (%)" help="Added to main engine fuel for the CO₂ rating estimate, unless noon reports give the total."><input className="field" name="aux_fuel_pct" inputMode="decimal" defaultValue={vessel.aux_fuel_pct} /></Field>}
      {vessel?.fuel === "LNG" && <Field label="Gas engine cycle" help="Sets the methane slip counted for CO₂ costs."><select className="field" name="lng_cycle" defaultValue={vessel.lng_cycle}><option value="diesel_2s">Two-stroke diesel cycle (high pressure)</option><option value="otto_2s">Two-stroke Otto cycle (low pressure)</option><option value="otto_4s">Four-stroke Otto cycle</option></select></Field>}
      <Field label="Chief Engineer"><input className="field" name="chief_engineer" maxLength={80} defaultValue={vessel?.chief_engineer} /></Field>
      {error && <Problem>{error}</Problem>}
      <button className="btn btn-solid w-full" disabled={busy}>{busy ? "Saving…" : vessel ? "Save" : "Add vessel"}</button>
      {!vessel && <p className="text-[0.9375rem] text-muted">Afterwards you can load the real shop test. Until then I use a typical curve and remind you of it.</p>}
    </form>
  );
}
