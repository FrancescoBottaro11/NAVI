const LOCALE = "en-US";

export const num = (v: number | null | undefined, dec = 0) => (v === null || v === undefined || Number.isNaN(v) ? "–" : new Intl.NumberFormat(LOCALE, { minimumFractionDigits: dec, maximumFractionDigits: dec }).format(v === 0 ? 0 : v));
export const signed = (v: number | null | undefined, dec = 0) => (v === null || v === undefined ? "–" : (Number(v.toFixed(dec)) > 0 ? "+" : "") + num(Number(v.toFixed(dec)), dec).replace("-", "−"));
/** Dollar estimates are rounded: three figures are already more precise than what is really known. */
export function usd(v: number | null | undefined) {
  if (v === null || v === undefined) return "–";
  const a = Math.abs(v), sign = v < 0 ? "−" : "";
  const r = a >= 1e4 ? Math.round(a / 100) * 100 : a >= 100 ? Math.round(a / 10) * 10 : Math.round(a);
  if (a >= 1e6) return `${sign}$${num(a / 1e6, 1)}M`;
  if (a >= 1e5) return `${sign}$${num(Math.round(a / 1000))}k`;
  return `${sign}$${num(r)}`;
}
const SHORT: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" };
export const day = (s: string | null | undefined, withYear = false) => (s ? new Intl.DateTimeFormat(LOCALE, withYear ? { ...SHORT, month: "long", year: "numeric" } : SHORT).format(new Date(s.length === 10 ? s + "T12:00" : s)) : "–");
export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export function ago(s: string | null) {
  if (!s) return "never";
  const d = Math.floor((Date.now() - new Date(s).getTime()) / 864e5);
  return d <= 0 ? "today" : d === 1 ? "yesterday" : `${d} days ago`;
}
const TYPES: Record<string, string> = { container_ship: "Container ship", bulk_carrier: "Bulk carrier", oil_tanker: "Oil tanker", chemical_tanker: "Chemical tanker", gas_carrier: "Gas carrier", lng_carrier: "LNG carrier", other: "Vessel" };
export const vesselType = (t: string) => TYPES[t] ?? capitalize(t.replace(/_/g, " "));
const PLACES: Record<string, string> = { at_sea: "At sea", in_port: "In port", dry_dock: "Dry dock" };
export const place = (p: string) => PLACES[p] ?? p;
