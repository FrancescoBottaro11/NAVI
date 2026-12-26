"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Attesa, Errore, Testata, Vuoto } from "@/components/Base";
import { Icona } from "@/components/Icone";
import { api, avvisa, useDati } from "@/lib/api";
import { giorno } from "@/lib/formati";
import type { Nave } from "@/lib/tipi";

export default function PaginaRapporti() {
  const { dati, errore, ricarica } = useDati<{ id: string; titolo: string; tipo: string; creato_il: string }[]>("rapporti"), { dati: f } = useDati<{ navi: Nave[] }>("flotta"), router = useRouter(), [nave, setNave] = useState(""), [lavora, setLavora] = useState(false);
  if (errore && !dati) return <Errore e={errore} riprova={ricarica} />;
  if (!dati) return <Attesa />;
  return (
    <>
      <Testata titolo="Rapporti" sotto="Una fotografia della flotta o di una nave, da stampare o salvare in PDF." azioni={<><select className="campo !w-auto" aria-label="Di che cosa" value={nave} onChange={(e) => setNave(e.target.value)}><option value="">Tutta la flotta</option>{f?.navi.map((n) => <option key={n.id} value={n.id}>{n.nome}</option>)}</select><button className="tasto tasto-pieno" disabled={lavora} onClick={async () => { setLavora(true); try { const r = await api<{ id: string }>("rapporti", { corpo: { nave_id: nave || null } }); router.push(`/rapporti/${r.id}`); } finally { setLavora(false); } }}>Crea rapporto</button></>} />
      {dati.length === 0 ? <Vuoto titolo="Ancora nessun rapporto">Creane uno qui, oppure chiedilo in chat.</Vuoto> : <ul className="foglio px-4">{dati.map((r) => <li key={r.id} className="flex items-center gap-3 border-b border-riga py-3 last:border-0"><Icona nome="rapporti" className="text-tenue" /><Link href={`/rapporti/${r.id}`} className="min-w-0 flex-1 font-semibold hover:underline">{r.titolo}</Link><span className="hidden text-tenue sm:inline">{giorno(r.creato_il)}</span><button className="tasto tasto-nudo !px-2" aria-label={`Elimina ${r.titolo}`} onClick={async () => { await api(`rapporti/${r.id}`, { metodo: "DELETE" }); avvisa(); }}><Icona nome="cestino" misura={18} /></button></li>)}</ul>}
    </>
  );
}
