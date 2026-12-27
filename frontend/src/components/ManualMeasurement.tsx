"use client";

import { useState } from "react";
import { Field } from "@/components/VesselForm";
import { Problem } from "@/components/Primitives";
import { api, notify } from "@/lib/api";

const VALUES = [["load", "Load (%)"], ["power_kw", "Power (kW)"], ["sfoc", "SFOC (g/kWh)"], ["consumption", "Fuel flow (kg/h)"], ["pmax", "Pmax (bar)"], ["pcomp", "Pcomp (bar)"], ["pscav", "Scavenge air pressure (bar)"], ["t_exh", "Exhaust temp. (°C)"], ["t_before_tc", "Temp. before turbine (°C)"], ["t_after_tc", "Temp. after turbine (°C)"], ["tc_speed", "Turbocharger speed (rpm)"], ["dp_cooler", "Air cooler pressure drop (mmH₂O)"], ["t_scav", "Scavenge air temp. (°C)"], ["t_air", "Intake air (°C)"], ["t_water", "Cooling water inlet (°C)"], ["p_ambient", "Barometer (mbar)"], ["lcv", "Fuel LCV (kJ/kg)"]] as const;

/** A measurement typed in by hand, with each cylinder if wanted. `adjustments`: the trial offsets it was taken with. */
export function ManualMeasurement({ vesselId, cylinders, adjustments, done }: { vesselId: string; cylinders: number; adjustments?: Record<string, number>; done: () => void }) {
  const [error, setError] = useState(""), [busy, setBusy] = useState(false);
  return (
    <form className="-mx-5 -my-5 max-h-[72dvh] space-y-5 overflow-y-auto p-5" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setError("");
      const form = new FormData(e.currentTarget), text = (k: string) => String(form.get(k) ?? "").trim();
      const values = Object.fromEntries(VALUES.map(([k]) => [k, text(k)]).filter(([, v]) => v !== ""));
      const rows = Array.from({ length: cylinders }, (_, i) => ({ n: i + 1, pmax: text(`pmax_${i + 1}`), pcomp: text(`pcomp_${i + 1}`), t_exh: text(`t_exh_${i + 1}`) }));
      try { await api(`vessels/${vesselId}/measurements`, { body: { values, cylinders: rows, pscav_gauge: form.get("pscav_unit") === "gauge", taken_at: text("taken_at") || undefined, adjustments } }); notify(); done(); } catch (x) { setError((x as Error).message); } finally { setBusy(false); }
    }}>
      {adjustments && <p className="notice">Recorded as taken with the trial offsets: {Object.entries(adjustments).map(([k, v]) => `${k.replace("_", " ")} ${v > 0 ? "+" : ""}${v}`).join(", ") || "none"}.</p>}
      <Field label="Date and time" help="Empty means now."><input className="field" type="datetime-local" name="taken_at" /></Field>
      <div className="grid gap-3 sm:grid-cols-2">{VALUES.map(([k, label]) => <Field key={k} label={label}><input className="field" name={k} inputMode="decimal" /></Field>)}
        <Field label="Scavenge pressure reading"><select className="field" name="pscav_unit"><option value="absolute">bar absolute</option><option value="gauge">bar gauge</option></select></Field></div>
      <details><summary className="toggle font-semibold">Each cylinder</summary><table className="data-table mt-2"><thead><tr><th>Cylinder</th><th>Pmax</th><th>Pcomp</th><th>Exhaust temp.</th></tr></thead><tbody>{Array.from({ length: cylinders }, (_, i) => <tr key={i}><td>{i + 1}</td>{(["pmax", "pcomp", "t_exh"] as const).map((k) => <td key={k}><input className="field !w-full" aria-label={`Cylinder ${i + 1} ${k.replace("_", " ")}`} name={`${k}_${i + 1}`} inputMode="decimal" /></td>)}</tr>)}</tbody></table></details>
      {error && <Problem>{error}</Problem>}
      <button className="btn btn-solid sticky bottom-0 w-full shadow-[0_0_0_20px_var(--sheet)]" disabled={busy}>{busy ? "Analysing…" : "Save measurement"}</button>
    </form>
  );
}
