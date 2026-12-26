"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Attesa, Blocco, Errore, Finestra, NomeNave, Numero, Scelte, Soldi, Testata, Vuoto } from "@/components/Base";
import { CartaMotore } from "@/components/CartaMotore";
import { Mascotte } from "@/components/Marchio";
import { Limiti, Messaggio, Regolazioni } from "@/components/Schede";
import { api, avvisa, useDati, type ErroreApi } from "@/lib/api";
import { giorno, num, segno, usd } from "@/lib/formati";
import type { Nave, NaveDettaglio, Ottimizzazione, Simulazione } from "@/lib/tipi";

const STATI: Record<string, string> = { calcolata: "Calcolata, non applicata", applicata: "Applicata, in attesa della misura", verificata: "Applicata e verificata", annullata: "Annullata" };

export default function PaginaOttimizza() {
  const q = useSearchParams(), router = useRouter(), { dati: f, errore } = useDati<{ navi: Nave[] }>("flotta");
  const scelta = q.get("nave") && f?.navi.some((n) => n.id === q.get("nave")) ? q.get("nave")! : f?.navi.find((n) => n.id === "scirocco")?.id ?? f?.navi.find((n) => n.affidabile && n.carico)?.id ?? f?.navi[0]?.id;
  if (errore && !f) return <Errore e={errore} />;
  if (!f) return <Attesa />;
  return (
    <>
      <Testata titolo="Ottimizza" sotto="Navi prova le regolazioni una alla volta, impara da ogni prova e si tiene lontana dai limiti del motore. Il risultato è una proposta: a bordo decide il direttore di macchina." />
      {scelta ? <><div className="mb-6"><Scelte nome="Nave" voci={f.navi.map((n) => ({ id: n.id, nome: n.nome }))} scelta={scelta} cambia={(id) => router.replace(`/ottimizza?nave=${id}`, { scroll: false })} /></div><Banco key={scelta} id={scelta} /></> : <Vuoto titolo="Non c'è ancora nessuna nave" />}
    </>
  );
}

function Banco({ id }: { id: string }) {
  const { dati: n } = useDati<NaveDettaglio>(`navi/${id}`), { dati: storia, ricarica } = useDati<Ottimizzazione[]>(`ottimizzazioni?nave_id=${id}`);
  const [carico, setCarico] = useState<number | null>(null), [lavora, setLavora] = useState<"" | "cerca" | "applica">(""), [errore, setErrore] = useState<ErroreApi | null>(null), [conferma, setConferma] = useState(false), [msg, setMsg] = useState<{ nave: string; destinatario: string; oggetto: string; testo: string } | null>(null);
  if (!n || !storia) return <Attesa />;
  const o = storia[0], c = carico ?? Math.round((o?.carico ?? n.carico ?? 0.7) * 100);
  const cerca = async () => { setLavora("cerca"); setErrore(null); try { await api(`navi/${id}/ottimizza`, { corpo: { carico: c / 100 } }); await ricarica(); } catch (e) { setErrore(e as ErroreApi); } finally { setLavora(""); } };
  const applica = async () => { setLavora("applica"); setErrore(null); try { await api(`ottimizzazioni/${o.id}/applica`, { metodo: "POST" }); avvisa(); } catch (e) { setErrore(e as ErroreApi); } finally { setLavora(""); setConferma(false); } };
  return (
    <>
      <div className="foglio mb-7 flex flex-wrap items-center gap-x-8 gap-y-3 p-4">
        <NomeNave id={n.id} nome={n.nome} className="text-3xl" />
        <label className="min-w-52 flex-1"><span className="flex justify-between text-[0.9375rem]"><span className="font-medium">Carico del motore</span><b>{c}%</b></span><input type="range" className="cursore" min={35} max={95} value={c} onChange={(e) => setCarico(Number(e.target.value))} /></label>
        <button className="tasto tasto-navi" onClick={cerca} disabled={!!lavora || !n.misura}>{lavora === "cerca" ? "Cerco…" : o ? "Cerca di nuovo" : "Cerca le regolazioni migliori"}</button>
      </div>
      {!n.misura && <Vuoto titolo="Prima serve una misura">Senza i dati del motore non posso calcolare niente.</Vuoto>}
      {errore && <div className="mb-6"><Errore e={errore} /></div>}
      {lavora === "cerca" && !o && <Attesa testo="Provo le regolazioni sul motore simulato…" />}
      {!o && !lavora && !errore && n.misura && <div className="foglio flex flex-wrap items-center gap-5 p-6"><Mascotte misura={64} /><p className="min-w-60 flex-1 max-w-[60ch]">Scegli a che carico viaggia la nave e fai partire la ricerca. Dura meno di un secondo: vedrai la carta del motore, con le prove fatte e il punto consigliato.</p></div>}
      {o && <div className={lavora === "cerca" ? "opacity-50 transition-opacity" : ""}>
        <div className="grid gap-x-10 gap-y-7 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
          <CartaMotore key={o.id} o={o} />
          <div>
            {o.cambia ? <><div className="etichetta">Risparmio previsto</div><Soldi v={o.risparmio.usd_giorno} className="text-[2.6rem] text-verde-testo" />
              <p className="mt-2 text-tenue"><Numero v={o.risparmio_g_kwh} dec={1} className="text-base" /> g/kWh in meno (±{num(o.incertezza_g_kwh, 1)}), {usd(o.risparmio.usd_anno)} l&apos;anno, al {num(o.carico * 100)}% di carico.</p><div className="mt-4"><Regolazioni voci={o.regolazioni} /></div></>
              : <><h2 className="text-xl font-semibold">Va già bene così</h2><p className="mt-1">Al {num(o.carico * 100)}% di carico non trovo regolazioni che facciano risparmiare in modo sicuro.</p></>}
            <p className="mt-4 font-stretta text-[0.9375rem] text-tenue">{STATI[o.stato] ?? o.stato}{o.applicata_il ? `, ${giorno(o.applicata_il, true)}` : ""}</p>
            {o.risparmio_verificato_g_kwh !== null && <p className="mt-1 font-semibold text-verde-testo">Misurato dopo: {num(o.risparmio_verificato_g_kwh, 1)} g/kWh in meno{o.simulata ? " (simulato)" : ""}</p>}
            {o.carta?.avvertenze?.map((a) => <p key={a} className="mt-3 rounded-md bg-terra px-3 py-2 text-[0.9375rem]">{a}</p>)}
            {o.cambia && <div className="mt-4 flex flex-wrap gap-2">{o.stato === "calcolata" && o.ultima && <button className="tasto tasto-pieno" onClick={() => setConferma(true)} disabled={!!lavora}>Applica</button>}<button className="tasto tasto-vuoto" onClick={async () => { try { setMsg(await api("messaggi", { corpo: { nave_id: id, ottimizzazione_id: o.id } })); } catch (e) { setErrore(e as ErroreApi); } }}>Scrivi a bordo</button></div>}
          </div>
        </div>
        <div className="mt-9 grid gap-x-10 lg:grid-cols-2">
          <Blocco titolo="Quanto manca ai limiti" nota="La linea nera è il limite del motore. La zona sabbia è vietata."><Limiti vincoli={o.vincoli} /></Blocco>
          {!!o.passi?.length && <Blocco titolo="Per il direttore di macchina"><ol className="list-decimal space-y-2 pl-5 marker:font-semibold">{o.passi.map((p) => <li key={p}>{p}</li>)}</ol></Blocco>}
        </div>
      </div>}
      {n.misura && n.leve.length > 0 && <Prova n={n} carico={c / 100} />}
      {conferma && o && <Finestra titolo={`Applicare alla ${n.nome}?`} chiudi={() => setConferma(false)}><p>Navi segna queste regolazioni come applicate. Non tocca il motore: a bordo le imposta il direttore di macchina, a piccoli passi.{n.dimostrativa && " Questa nave è dimostrativa, quindi simulo anche la misura di controllo."}</p><div className="my-4"><Regolazioni voci={o.regolazioni} /></div><div className="flex gap-2"><button className="tasto tasto-pieno" onClick={applica} disabled={!!lavora}>{lavora ? "Un attimo…" : "Applica"}</button><button className="tasto tasto-vuoto" onClick={() => setConferma(false)}>Non ora</button></div></Finestra>}
      {msg && <Finestra titolo="Messaggio per la nave" chiudi={() => setMsg(null)}><Messaggio m={msg} /></Finestra>}
    </>
  );
}

/** «E se…»: si muovono le regolazioni a mano e si vede subito che cosa cambierebbe. */
function Prova({ n, carico }: { n: NaveDettaglio; carico: number }) {
  const [x, setX] = useState<Record<string, number>>(() => Object.fromEntries(n.leve.map((l) => [l.chiave, l.attuale]))), [r, setR] = useState<Simulazione | null>(null), [ko, setKo] = useState("");
  useEffect(() => { let vivo = true; const t = setTimeout(() => api<Simulazione>(`navi/${n.id}/simula`, { corpo: { regolazioni: x, carico } }).then((d) => { if (vivo) { setR(d); setKo(""); } }).catch((e) => vivo && setKo(e.message)), 180); return () => { vivo = false; clearTimeout(t); }; }, [x, carico, n.id]);
  return (
    <Blocco titolo="Prova tu" nota="Muovi le regolazioni e guarda che cosa succederebbe. È una stima: non cambia niente.">
      <div className="foglio grid gap-x-10 gap-y-6 p-4 sm:p-5 lg:grid-cols-2">
        <div className="space-y-4">{n.leve.map((l) => { const d = l.passo < 0.1 ? 2 : 1; return <label key={l.chiave} className="block"><span className="flex justify-between gap-3"><span className="font-medium">{l.nome}</span><b className="whitespace-nowrap tabular-nums">{segno(x[l.chiave], d)} {l.unita}</b></span><input type="range" className="cursore" min={l.minimo} max={l.massimo} step={l.passo} value={x[l.chiave]} onChange={(e) => setX({ ...x, [l.chiave]: Number(e.target.value) })} /><span className="block text-[0.875rem] text-tenue">{l.spiegazione}</span></label>; })}
          <button className="tasto tasto-vuoto" onClick={() => setX(Object.fromEntries(n.leve.map((l) => [l.chiave, l.attuale])))}>Torna ai valori di ora</button></div>
        <div>{ko ? <p role="alert">{ko}</p> : r && <><div className="mb-1 flex flex-wrap items-baseline gap-x-4 gap-y-1"><span className="text-3xl font-semibold">{segno(r.differenza_g_kwh, 1)} <span className="text-base font-medium text-tenue">g/kWh</span></span><span className={`font-semibold ${r.differenza_g_kwh < -0.05 ? "text-verde-testo" : ""}`}>{Math.abs(r.differenza_g_kwh) < 0.05 ? "nessuna differenza" : `${usd(Math.abs(r.spesa.usd_giorno))} al giorno ${r.differenza_g_kwh < 0 ? "in meno" : "in più"}`}</span></div>
          <p className={`mb-4 ${r.dentro_i_limiti ? "text-tenue" : "font-semibold text-rosso-testo"}`}>{r.dentro_i_limiti ? "Tutti i limiti sono rispettati." : "Da non fare: supera i limiti del motore."}</p><Limiti vincoli={r.vincoli} /></>}</div>
      </div>
    </Blocco>
  );
}
