"use client";

import { useState } from "react";
import { Field } from "@/components/VesselForm";
import { Problem } from "@/components/Primitives";
import { api, notify } from "@/lib/api";
import type { VesselDetail } from "@/lib/types";

const LIMITS = [["pmax", "Maximum peak pressure (bar)"], ["pressure_rise", "Maximum rise, compression to peak (bar)"], ["t_before_tc", "Maximum temperature before turbine (°C)"], ["tc_speed", "Maximum turbocharger speed (rpm)"], ["nox", "NOx limit (g/kWh)"], ["baseline_backpressure_mmh2o", "Back pressure of the installation (mmH₂O)"]] as const;
const SPECS = [["maker", "Maker"], ["model", "Engine model"], ["mcr_kw", "Maximum power (kW)"], ["mcr_rpm", "RPM at maximum power"], ["cylinders", "Cylinders"], ["bore_mm", "Bore (mm)"], ["stroke_mm", "Stroke (mm)"], ["tc_model", "Turbocharger"], ["tc_count", "Turbochargers"]] as const;

/** Engine data, the maker's limits, the NOx Technical File and the offsets already set on board. */
export function EngineLimits({ vessel, done }: { vessel: VesselDetail; done: () => void }) {
  const card = vessel.engine_card, limits = card.limits, bounds = (limits.technical_file_bounds ?? {}) as Record<string, [number, number]>;
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  return (
    <form className="-mx-5 -my-5 max-h-[72dvh] space-y-5 overflow-y-auto p-5" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setError("");
      const form = new FormData(e.currentTarget), text = (k: string) => String(form.get(k) ?? "").trim();
      const d: Record<string, unknown> = {};
      for (const [k] of [...LIMITS, ...SPECS]) { const s = text(k); if (s !== "" && s !== String((limits[k] ?? (card as Record<string, unknown>)[k]) ?? "")) d[k] = s; }
      for (const k of ["control", "nox_tier", "iso_pmax_mode"]) if (text(k)) d[k] = text(k);
      if (text("firing_order")) d.firing_order = text("firing_order").split(/[^0-9]+/).filter(Boolean).map(Number);
      const tf: Record<string, number[]> = {}, offsets: Record<string, number> = {};
      for (const l of vessel.levers) { const lo = text(`lo_${l.key}`), hi = text(`hi_${l.key}`); if (lo !== "" || hi !== "") tf[l.key] = [Number(lo || 0), Number(hi || 0)]; offsets[l.key] = Number(text(`now_${l.key}`) || 0); }
      d.technical_file_bounds = tf; d.current_adjustments = offsets; d.technical_file_ref = text("technical_file_ref"); d.technical_file_verified = form.has("technical_file_verified");
      try { await api(`vessels/${vessel.id}/engine`, { method: "PATCH", body: d }); notify(); done(); } catch (x) { setError((x as Error).message); } finally { setBusy(false); }
    }}>
      <h3 className="font-semibold">Operating limits</h3>
      <div className="grid gap-3 sm:grid-cols-2">{LIMITS.map(([k, label]) => <Field key={k} label={label}><input className="field" name={k} inputMode="decimal" defaultValue={limits[k] ?? ""} /></Field>)}
        <Field label="NOx tier"><select className="field" name="nox_tier" defaultValue={limits.nox_tier ?? ""}><option value="">Not given</option><option>Tier I</option><option>Tier II</option><option>Tier III</option></select></Field></div>
      <h3 className="font-semibold">NOx Technical File: allowed offsets</h3>
      {vessel.levers.map((l) => <fieldset key={l.key} className="grid grid-cols-3 gap-3"><legend className="mb-1 text-[0.9375rem] font-medium">{l.name} {l.unit && `(${l.unit})`}</legend>
        <Field label="Lowest"><input className="field" name={`lo_${l.key}`} inputMode="decimal" defaultValue={bounds[l.key]?.[0] ?? ""} placeholder={String(l.panel[0])} /></Field>
        <Field label="Highest"><input className="field" name={`hi_${l.key}`} inputMode="decimal" defaultValue={bounds[l.key]?.[1] ?? ""} placeholder={String(l.panel[1])} /></Field>
        <Field label="Set on board now"><input className="field" name={`now_${l.key}`} inputMode="decimal" defaultValue={l.current} /></Field></fieldset>)}
      <Field label="Technical File or EIAPP certificate number"><input className="field" name="technical_file_ref" defaultValue={limits.technical_file_ref ?? ""} /></Field>
      <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" name="technical_file_verified" defaultChecked={!!limits.technical_file_verified} /><span>I have checked these limits and offsets against the approved Technical File.</span></label>
      <details><summary className="toggle font-semibold">Engine data</summary><div className="mt-3 grid gap-3 sm:grid-cols-2">{SPECS.map(([k, label]) => <Field key={k} label={label}><input className="field" name={k} defaultValue={String((card as Record<string, unknown>)[k] ?? "")} /></Field>)}
        <Field label="Control"><select className="field" name="control" defaultValue={card.control}><option value="electronic">Electronic</option><option value="camshaft">Camshaft</option></select></Field>
        <Field label="Firing order"><input className="field" name="firing_order" defaultValue={card.firing_order.join("-")} placeholder="1-5-3-4-2-6" /></Field>
        <Field label="ISO consumption correction"><select className="field" name="iso_pmax_mode" defaultValue={limits.iso_pmax_mode ?? ""}><option value="">By engine type</option><option value="adjusted">Pmax kept at set point</option><option value="unadjusted">Pmax not adjusted</option></select></Field></div></details>
      {error && <Problem>{error}</Problem>}
      <button className="btn btn-solid sticky bottom-0 w-full shadow-[0_0_0_20px_var(--sheet)]" disabled={busy}>{busy ? "Saving…" : "Save engine data"}</button>
    </form>
  );
}
