export type Unit = "cr" | "lac" | "rs";
export const UNIT: Record<Unit, string> = { cr: "Rs Cr", lac: "Rs Lacs", rs: "Rs" };

/** Whole rupees in Indian grouping, brackets for a credit. */
export const inr = (v: number | null | undefined) => {
  if (v === null || v === undefined) return "";
  const n = Math.round(v);
  const t = Math.abs(n).toLocaleString("en-IN");
  return n < 0 ? `(${t})` : t;
};
export const scaled = (v: number, u: Unit) => (u === "cr" ? v / 1e7 : u === "lac" ? v / 1e5 : v);
export const num = (v: number | null | undefined, u: Unit) => {
  if (v === null || v === undefined) return "";
  if (u === "rs") return inr(v);
  const n = Math.round(scaled(v, u) * 100) / 100;
  const t = Math.abs(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return n === 0 ? "0.00" : n < 0 ? `(${t})` : t;
};
/** As in the notes: Rs 4.5 Lacs, Rs 2.09 Cr. */
export const rs = (v: number) => {
  const a = Math.abs(v), sign = Math.round(v) < 0 ? "minus " : "";
  const cut = (x: number) => String(Math.round(x * 100) / 100);
  return `${sign}Rs ${a >= 9999500 ? `${cut(a / 1e7)} Cr` : a >= 99999.5 ? `${cut(a / 1e5)} Lacs` : Math.round(a).toLocaleString("en-IN")}`;
};
export const pct = (v: number) => `${Math.round(v * 100)}%`;
export const day = (iso: string | null | undefined) => (iso ? iso.slice(0, 10).split("-").reverse().join(".") : "");
export const at = (iso: string) => `${day(iso)} ${iso.slice(11, 16)}`;
export const size = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
export const sum = <T,>(rows: T[], f: (r: T) => number) => rows.reduce((t, r) => t + f(r), 0);
export const total = (o: Record<string, number>) => Object.values(o).reduce((a, b) => a + b, 0);
/** Reads an amount as people type it: 25,00,000 or 25 Lacs or Rs 1.2 Cr. null when it is no amount. */
export const amount = (s: string): number | null => {
  const m = /^(-?)\s*(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(cr|crs|crores?|l|lacs?|lakhs?)?\.?$/i.exec(s.trim());
  if (!m) return null;
  const n = Number(m[2].replace(/,/g, "")) * (m[1] ? -1 : 1);
  return m[3] ? Math.round(n * (/^c/i.test(m[3]) ? 1e7 : 1e5) * 100) / 100 : n;
};
