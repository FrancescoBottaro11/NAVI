const D: Record<string, string> = {
  chat: "M4 5h16v11H9l-5 4z",
  flotta: "M3 15h18l-2.5 5H6zM6 15V9h9l3 6M10 9V5",
  problemi: "M12 4 21 20H3zM12 10v4.500M12 17v.5",
  ottimizza: "M4 20V4M4 20h16M7 15c3 0 3-8 6-8s3 5 7 5",
  interventi: "M9 6h11M9 12h11M9 18h11M4 6h1M4 12h1M4 18h1",
  dati: "M12 4v11M7.5 11 12 15.5 16.5 11M4 20h16",
  rapporti: "M6 3h9l4 4v14H6zM9 11h7M9 15h7",
  capire: "M4 5c3-1 6-1 8 1 2-2 5-2 8-1v13c-3-1-6-1-8 1-2-2-5-2-8-1zM12 6v13",
  impostazioni: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
  sole: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2",
  luna: "M19 14A8 8 0 0 1 10 5a8 8 0 1 0 9 9z",
  invia: "M12 20V5M6 11l6-6 6 6",
  graffetta: "M8 12.5 14 6.500a3 3 0 0 1 4 4L10 18.500a5 5 0 0 1-7-7L10.5 4",
  chiudi: "M6 6l12 12M18 6 6 18",
  spunta: "M5 12.5 10 17.5 19 7",
  freccia: "M5 12h14M13 6l6 6-6 6",
  piu: "M12 5v14M5 12h14",
  menu: "M4 7h16M4 12h16M4 17h16",
  cestino: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  copia: "M9 9h11v11H9zM5 15H4V4h11v1",
  posta: "M3 6h18v12H3zM3 7l9 7 9-7",
  dato: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM9.5 10a2.5 2.5 0 1 1 3.5 2.300c-.7.4-1 .8-1 1.700M12 16.500v.5",
  stampa: "M7 9V4h10v5M7 17H4V9h16v8h-3M7 14h10v6H7z",
  matita: "M4 20l1-4L16 5l3 3L8 19z",
};
export function Icona({ nome, misura = 20, className = "" }: { nome: string; misura?: number; className?: string }) {
  return <svg viewBox="0 0 24 24" width={misura} height={misura} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden className={`shrink-0 ${className}`}><path d={D[nome] ?? D.dato} /></svg>;
}
