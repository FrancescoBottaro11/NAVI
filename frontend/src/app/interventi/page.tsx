"use client";

import { useState } from "react";
import { Attesa, Errore, Finestra, Gravita, NomeNave, Testata } from "@/components/Base";
import { Icona } from "@/components/Icone";
import { Campo } from "@/components/ModuloNave";
import { api, avvisa, useDati } from "@/lib/api";
import { giorno, usd } from "@/lib/formati";
import type { Intervento, Nave } from "@/lib/tipi";

const COLONNE = [["da_fare", "Da fare"], ["in_corso", "In corso"], ["fatto", "Fatti"]] as const;

export default function PaginaInterventi() {
  const { dati, errore, ricarica } = useDati<Intervento[]>("interventi"), { dati: f } = useDati<{ navi: Nave[] }>("flotta"), [aperto, setAperto] = useState<Intervento | "nuovo" | null>(null), [avviso, setAvviso] = useState("");
  if (errore && !dati) return <Errore e={errore} riprova={ricarica} />;
  if (!dati) return <Attesa />;
  const sposta = async (i: Intervento, stato: string) => { setAvviso(""); try { const r = await api<{ esito?: { frase?: string } | string }>(`interventi/${i.id}`, { metodo: "PATCH", corpo: { stato } }); const e = typeof r.esito === "string" ? r.esito : r.esito?.frase; if (e) setAvviso(e); avvisa(); } catch (e) { setAvviso((e as Error).message); } };
  return (
    <>
      <Testata titolo="Interventi" sotto="Quando segni un lavoro come fatto, la misura successiva dice se il risparmio c'è davvero." azioni={<button className="tasto tasto-pieno" onClick={() => setAperto("nuovo")}><Icona nome="piu" misura={18} />Nuovo intervento</button>} />
      {avviso && <p role="status" className="mb-5 rounded-md bg-verde-velo px-4 py-2.5">{avviso}</p>}
      <div className="grid gap-x-6 gap-y-8 lg:grid-cols-3">
        {COLONNE.map(([s, t]) => { const v = dati.filter((i) => i.stato === s); return (
          <section key={s}><h2 className="mb-3 flex items-baseline justify-between border-b border-ink pb-1.5 text-lg font-semibold">{t}<span className="font-stretta text-base font-normal text-tenue">{v.length}</span></h2>
            {v.length === 0 && <p className="text-tenue">{s === "da_fare" ? "Niente in programma. Si creano dai problemi, o chiedendolo in chat." : s === "in_corso" ? "Nessun lavoro in corso." : "Ancora nessuno."}</p>}
            <ul className="space-y-3">{v.map((i) => <li key={i.id} className="foglio p-3.5"><div className="flex items-start justify-between gap-2"><NomeNave id={i.nave_id} nome={i.nave} className="text-lg" />{s !== "fatto" && <Gravita livello={i.priorita} />}</div>
              <button className="mt-0.5 text-left font-semibold hover:underline" onClick={() => setAperto(i)}>{i.titolo}</button>
              <p className={`text-[0.9375rem] ${i.scaduto ? "font-semibold text-rosso-testo" : "text-tenue"}`}>{s === "fatto" ? `Fatto il ${giorno(i.completato_il)}` : i.scadenza ? `${i.scaduto ? "Scaduto il" : "Entro il"} ${giorno(i.scadenza)}, ${i.dove}` : `${i.dove}, senza scadenza`}</p>
              {!!i.risparmio_usd_giorno && s !== "fatto" && <p className="text-[0.9375rem]">Vale circa <b className="font-semibold">{usd(i.risparmio_usd_giorno)}</b> al giorno</p>}
              <div className="mt-2 flex gap-1.5">{s === "da_fare" && <button className="tasto tasto-vuoto !min-h-9" onClick={() => sposta(i, "in_corso")}>Comincia</button>}{s !== "fatto" && <button className="tasto tasto-vuoto !min-h-9" onClick={() => sposta(i, "fatto")}><Icona nome="spunta" misura={16} />Fatto</button>}{s === "fatto" && <button className="tasto tasto-nudo !min-h-9 !px-1" onClick={() => sposta(i, "da_fare")}>Riapri</button>}</div></li>)}</ul></section>); })}
      </div>
      {aperto && <Finestra titolo={aperto === "nuovo" ? "Nuovo intervento" : "Modifica intervento"} chiudi={() => setAperto(null)}><Modulo i={aperto === "nuovo" ? null : aperto} navi={f?.navi ?? []} fatto={() => setAperto(null)} /></Finestra>}
    </>
  );
}
function Modulo({ i, navi, fatto }: { i: Intervento | null; navi: Nave[]; fatto: () => void }) {
  const [errore, setErrore] = useState(""), [sicuro, setSicuro] = useState(false);
  const manda = async (f: () => Promise<unknown>) => { setErrore(""); try { await f(); avvisa(); fatto(); } catch (e) { setErrore((e as Error).message); } };
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const d = Object.fromEntries(new FormData(e.currentTarget)); manda(() => api(i ? `interventi/${i.id}` : "interventi", { metodo: i ? "PATCH" : "POST", corpo: { ...d, scadenza: d.scadenza || null } })); }}>
      {!i && <Campo nome="Nave"><select className="campo" name="nave_id">{navi.map((n) => <option key={n.id} value={n.id}>{n.nome}</option>)}</select></Campo>}
      <Campo nome="Lavoro"><input className="campo" name="titolo" required maxLength={200} defaultValue={i?.titolo} /></Campo><Campo nome="Note"><textarea className="campo" name="descrizione" rows={3} maxLength={2000} defaultValue={i?.descrizione} /></Campo>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3"><Campo nome="Urgenza"><select className="campo" name="priorita" defaultValue={i?.priorita ?? "media"}><option value="alta">Alta</option><option value="media">Media</option><option value="bassa">Bassa</option></select></Campo><Campo nome="Dove"><select className="campo" name="dove" defaultValue={i?.dove ?? "in porto"}><option>in mare</option><option>in porto</option><option>in bacino</option></select></Campo><Campo nome="Entro il"><input className="campo" type="date" name="scadenza" defaultValue={i?.scadenza ?? ""} /></Campo></div>
      {errore && <p role="alert" className="font-medium text-rosso-testo">{errore}</p>}
      <div className="flex justify-between gap-2"><button className="tasto tasto-pieno">Salva</button>{i && <button type="button" className={`tasto ${sicuro ? "text-rosso-testo" : "tasto-nudo"}`} onClick={() => (sicuro ? manda(() => api(`interventi/${i.id}`, { metodo: "DELETE" })) : setSicuro(true))}>{sicuro ? "Sì, elimina" : "Elimina"}</button>}</div>
    </form>
  );
}
