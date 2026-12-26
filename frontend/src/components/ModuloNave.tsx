"use client";

import { useState } from "react";
import { api, avvisa } from "@/lib/api";
import type { NaveDettaglio } from "@/lib/tipi";

export function Campo({ nome, aiuto, children }: { nome: string; aiuto?: string; children: React.ReactNode }) {
  return <label className="block"><span className="mb-1 block text-[0.9375rem] font-medium">{nome}</span>{children}{aiuto && <span className="mt-0.5 block text-[0.875rem] text-tenue">{aiuto}</span>}</label>;
}
/** Aggiunge una nave o ne corregge i dati. */
export function ModuloNave({ nave, fatto }: { nave?: NaveDettaglio; fatto: (n: NaveDettaglio) => void }) {
  const [errore, setErrore] = useState(""), [lavora, setLavora] = useState(false);
  return (
    <form className="space-y-4" onSubmit={async (e) => {
      e.preventDefault(); setLavora(true); setErrore("");
      const d: Record<string, unknown> = {};
      for (const [k, v] of new FormData(e.currentTarget)) { const s = String(v).trim(); if (s === "" && !nave) continue; d[k] = ["nome", "carburante", "direttore", "tipo", "controllo", "modello", "note"].includes(k) ? s : Number(s.replace(",", ".")); }
      if ("quota_ue" in d) d.quota_ue = Number(d.quota_ue) / 100;
      try { const n = await api<NaveDettaglio>(nave ? `navi/${nave.id}` : "navi", { metodo: nave ? "PATCH" : "POST", corpo: d }); avvisa(); fatto(n); } catch (x) { setErrore((x as Error).message); } finally { setLavora(false); }
    }}>
      <Campo nome="Nome"><input className="campo" name="nome" required maxLength={80} defaultValue={nave?.nome} autoFocus /></Campo>
      {!nave && <><div className="grid grid-cols-3 gap-3"><Campo nome="Potenza (kW)"><input className="campo" name="potenza_kw" inputMode="decimal" required placeholder="12000" /></Campo><Campo nome="Giri"><input className="campo" name="giri" inputMode="decimal" placeholder="90" /></Campo><Campo nome="Cilindri"><input className="campo" name="cilindri" inputMode="numeric" placeholder="6" /></Campo></div>
        <Campo nome="Modello del motore"><input className="campo" name="modello" placeholder="6S60ME-C8.5" /></Campo>
        <Campo nome="Comando" aiuto="I motori più vecchi hanno l'albero a camme."><select className="campo" name="controllo"><option value="elettronico">Elettronico</option><option value="camme">Albero a camme</option></select></Campo></>}
      <div className="grid grid-cols-2 gap-3"><Campo nome="Carburante"><select className="campo" name="carburante" defaultValue={nave?.carburante ?? "VLSFO"}>{["VLSFO", "HSFO", "MGO", "GNL"].map((c) => <option key={c}>{c}</option>)}</select></Campo><Campo nome="Giorni in mare l'anno"><input className="campo" name="giorni_mare_anno" inputMode="numeric" defaultValue={nave?.giorni_mare_anno ?? 250} /></Campo></div>
      <Campo nome="Viaggi in Europa (%)" aiuto="Serve per il costo della CO₂: 100 se naviga solo fra porti europei, 50 se parte o arriva in Europa."><input className="campo" name="quota_ue" inputMode="decimal" defaultValue={nave ? Math.round(nave.quota_ue * 100) : 0} /></Campo>
      <Campo nome="Direttore di macchina"><input className="campo" name="direttore" maxLength={80} defaultValue={nave?.direttore} /></Campo>
      {errore && <p role="alert" className="font-medium text-rosso-testo">{errore}</p>}
      <button className="tasto tasto-pieno w-full" disabled={lavora}>{lavora ? "Salvo…" : nave ? "Salva" : "Aggiungi nave"}</button>
      {!nave && <p className="text-[0.9375rem] text-tenue">Dopo potrai caricare la prova al banco vera. Finché manca, uso una curva tipica e te lo ricordo.</p>}
    </form>
  );
}
