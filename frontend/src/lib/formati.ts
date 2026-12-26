export const num = (v: number | null | undefined, dec = 0) => (v === null || v === undefined || Number.isNaN(v) ? "–" : new Intl.NumberFormat("it-IT", { minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: "always" as unknown as boolean }).format(v === 0 ? 0 : v));
export const segno = (v: number | null | undefined, dec = 0) => (v === null || v === undefined ? "–" : (Number(v.toFixed(dec)) > 0 ? "+" : "") + num(Number(v.toFixed(dec)), dec).replace("-", "−"));
/** Le stime in dollari si arrotondano: tre cifre sono già più precise di quanto si sappia davvero. */
export function usd(v: number | null | undefined) {
  if (v === null || v === undefined) return "–";
  const a = Math.abs(v);
  const r = a >= 1e4 ? Math.round(v / 100) * 100 : a >= 100 ? Math.round(v / 10) * 10 : Math.round(v);
  if (a >= 1e6) return `${num(v / 1e6, 1)} mln $`;
  if (a >= 1e5) return `${num(Math.round(v / 1000))} mila $`;
  return `${num(r)} $`;
}
const G: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" };
export const giorno = (s: string | null | undefined, anno = false) => (s ? new Intl.DateTimeFormat("it-IT", anno ? { ...G, month: "long", year: "numeric" } : G).format(new Date(s.length === 10 ? s + "T12:00" : s)) : "–");
export const ora = (s: string) => new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit" }).format(new Date(s));
export const maiuscola = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export function quantoFa(s: string | null) {
  if (!s) return "mai";
  const g = Math.floor((Date.now() - new Date(s).getTime()) / 864e5);
  return g <= 0 ? "oggi" : g === 1 ? "ieri" : `${g} giorni fa`;
}
