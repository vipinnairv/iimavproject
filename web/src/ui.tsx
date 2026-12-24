import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, call, type Entries, type Work } from "./api";
import { day, inr } from "./format";

const PATHS: Record<string, string> = {
  home: "M3 11 12 4l9 7v9h-6v-6H9v6H3z", check: "M4 12l5 5L20 6", list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01", box: "M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10",
  bulb: "M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.500 1 2.500h6c0-1 .3-1.800 1-2.500A6 6 0 0 0 12 3z", file: "M6 3h8l4 4v14H6zM14 3v4h4", mail: "M3 6h18v12H3zM3 7l9 6 9-6",
  clock: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", gear: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4", up: "M12 19V5M6 11l6-6 6 6", warn: "M12 4 2.500 20h19zM12 10v4M12 17h.01",
  down: "M12 4v11M7 11l5 5 5-5M4 20h16", moon: "M20 14A8 8 0 0 1 10 4a8 8 0 1 0 10 10z", x: "M6 6l12 12M18 6 6 18", trend: "M3 17l6-6 4 4 8-8M15 7h6v6", pause: "M9 5v14M15 5v14", near: "M12 3a9 9 0 1 0 9 9M12 7v5l4 2",
  zap: "M13 2 4 14h7l-1 8 9-12h-7z", slow: "M4 7l6 6 4-4 6 8M20 11v6h-6", out: "M15 4h5v16h-5M10 8l-4 4 4 4M6 12h9", table: "M3 5h18v14H3zM3 10h18M9 5v14",
};
export const Icon = ({ name, size = 18 }: { name: string; size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={PATHS[name]} /></svg>);

export function Card({ title, sub, children, table, tools, className = "" }: { title: string; sub?: ReactNode; children: ReactNode; table?: ReactNode; tools?: ReactNode; className?: string }) {
  const [flat, setFlat] = useState(false);
  return (
    <section className={`card ${className}`}>
      <header><div><h2>{title}</h2>{sub && <p>{sub}</p>}</div>
        <div className="tools">{tools}{table && <button className={`icon ${flat ? "on" : ""}`} onClick={() => setFlat(!flat)} aria-pressed={flat}
          title={flat ? "Show the chart" : "Show as a table"} aria-label={flat ? "Show the chart" : "Show as a table"}><Icon name="table" size={16} /></button>}</div></header>
      {flat ? table : children}
    </section>);
}

export type Col<T> = { name: string; get: (r: T) => ReactNode; by?: (r: T) => number | string; right?: boolean; total?: ReactNode };
export function Table<T>({ rows, cols, onRow, most = 0 }: { rows: T[]; cols: Col<T>[]; onRow?: (r: T) => void; most?: number }) {
  const [order, setOrder] = useState<[number, boolean] | null>(null);
  const by = order && cols[order[0]]?.by;
  const shown = by ? [...rows].sort((a, b) => { const x = by(a), y = by(b); return (x < y ? -1 : x > y ? 1 : 0) * (order![1] ? -1 : 1); }) : rows;
  const totals = cols.some((c) => c.total !== undefined);
  return (
    <div className="scroll" style={most ? { maxHeight: most } : undefined}><table>
      <thead><tr>{cols.map((c, n) => (
        <th key={c.name + n} className={c.right ? "r" : ""} aria-sort={order?.[0] === n ? (order[1] ? "descending" : "ascending") : undefined}>
          {c.by ? <button onClick={() => setOrder(order?.[0] === n ? (order[1] ? [n, false] : null) : [n, true])}>{c.name}{order?.[0] === n ? (order[1] ? " ↓" : " ↑") : ""}</button> : c.name}</th>))}</tr></thead>
      <tbody>{shown.map((r, i) => (
        <tr key={i} className={onRow ? "go" : ""} onClick={onRow && (() => onRow(r))} tabIndex={onRow ? 0 : undefined}
          onKeyDown={onRow && ((e) => { if (e.key === "Enter" && e.target === e.currentTarget) onRow(r); })}>
          {cols.map((c, n) => <td key={n} className={c.right ? "r" : ""}>{c.get(r)}</td>)}</tr>))}
        {!rows.length && <tr><td colSpan={cols.length} className="none">Nothing to show</td></tr>}</tbody>
      {totals && rows.length > 0 && <tfoot><tr>{cols.map((c, n) => <td key={n} className={c.right ? "r" : ""}>{c.total}</td>)}</tr></tfoot>}
    </table></div>);
}

export const Pick = <T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: [T, string][]; label: string }) => (
  <div className="pick" role="group" aria-label={label}>{options.map(([v, t]) => <button key={v} className={v === value ? "on" : ""} aria-pressed={v === value} onClick={() => onChange(v)}>{t}</button>)}</div>);

export function Many({ label, options, value, onChange }: { label: string; options: [string, string, string?][]; value: string[]; onChange: (v: string[]) => void }) {
  const box = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const f = (e: Event) => { if (box.current?.open && (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current.contains(e.target as Node))) box.current.open = false; };
    document.addEventListener("pointerdown", f); document.addEventListener("keydown", f);
    return () => { document.removeEventListener("pointerdown", f); document.removeEventListener("keydown", f); };
  }, []);
  const one = value.length === 1 ? options.find((o) => o[0] === value[0])?.[1] : null;
  return (
    <details className="many" ref={box}><summary className={value.length ? "on" : ""}>{one ?? (value.length ? `${value.length} ${label.toLowerCase()}` : `All ${label.toLowerCase()}`)}</summary>
      <div>{options.map(([v, t, colour]) => (
        <label key={v}><input type="checkbox" checked={value.includes(v)} onChange={() => onChange(value.includes(v) ? value.filter((x) => x !== v) : [...value, v])} />
          {colour && <i style={{ background: colour }} />}{t}</label>))}
        {value.length > 0 && <button className="link" onClick={() => onChange([])}>Clear</button>}</div></details>);
}

export function Bar({ used, mark, tone }: { used: number; mark?: number; tone?: string }) {
  const over = used > 1.0001;
  return (
    <div className="meter" title={`${Math.round(used * 100)}% used`}><div style={{ width: `${Math.max(0, Math.min(1, used)) * 100}%`, background: over ? "var(--bad)" : tone ?? "var(--blue)" }} />
      {mark !== undefined && <i style={{ left: `${mark * 100}%` }} />}</div>);
}

export function Drop({ onFiles, busy, children, multiple = true }: { onFiles: (f: File[]) => void; busy: boolean; children: ReactNode; multiple?: boolean }) {
  const [over, setOver] = useState(false), input = useRef<HTMLInputElement>(null);
  return (
    <div className={`drop ${over ? "over" : ""} ${busy ? "busy" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (!busy && e.dataTransfer.files.length) onFiles([...e.dataTransfer.files].slice(0, multiple ? 40 : 1)); }}>
      <Icon name="up" size={26} /><div>{children}</div>
      <button className="main" disabled={busy} onClick={() => input.current!.click()}>{busy ? "Please wait" : multiple ? "Choose files" : "Choose the file"}</button>
      <input ref={input} type="file" accept=".xlsx" multiple={multiple} hidden aria-label="Choose files" onChange={(e) => { const f = [...e.target.files!]; e.target.value = ""; if (f.length) onFiles(f); }} />
    </div>);
}

/** A bar with the percentage. It moves on slowly towards `upto` while a part that cannot be counted is running. */
export function Progress({ now, upto, label }: { now: number; upto: number; label: string }) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    const from = performance.now();
    const t = setInterval(() => setShown((x) => Math.max(x, now + (upto - now) * (1 - Math.exp((from - performance.now()) / 5000)))), 80);
    setShown((x) => Math.max(x, now));
    return () => clearInterval(t);
  }, [now, upto]);
  const n = Math.min(100, Math.floor(shown));
  return <div className="progress"><div className="row"><b>{label}</b><span className="grow" /><b className="n">{n}%</b></div>
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={n}><i style={{ width: `${shown}%` }} /></div></div>;
}

export function Side({ title, sub, onClose, children }: { title: string; sub?: string; onClose: () => void; children: ReactNode }) {
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => { box.current!.showModal(); }, []);
  return (
    <dialog className="side" ref={box} onClose={onClose} onClick={(e) => { if (e.target === box.current) box.current!.close(); }}>
      <div><header><div><h2>{title}</h2>{sub && <p>{sub}</p>}</div><button className="icon" onClick={() => box.current!.close()} aria-label="Close"><Icon name="x" /></button></header>{children}</div>
    </dialog>);
}

export type Drill = { title: string; project?: string; head?: string; month?: string; note?: string };
export function Entered({ drill, onClose }: { drill: Drill; onClose: () => void }) {
  const [data, setData] = useState<Entries | null>(null), [error, setError] = useState(""), [page, setPage] = useState(0);
  useEffect(() => {
    let on = true;
    const q = new URLSearchParams({ counted: "true", page: String(page), project: drill.project ?? "", head: drill.head ?? "", month: drill.month ?? "" });
    call<Entries>("GET", `entries?${q}`).then((d) => on && setData(d)).catch((e: ApiError) => on && setError(e.message));
    return () => { on = false; };
  }, [drill, page]);
  return (
    <Side title={drill.title} sub={drill.month ? `Entries of ${drill.month}` : "Entries of the year"} onClose={onClose}>
      {error && <p className="error">{error}</p>}
      {drill.note && <p className="soft">{drill.note}</p>}
      {data && <><p className="soft">{data.count} entries, Rs {inr(data.total)}</p>
        {data.rows.map((r) => (
          <article key={r.key} className="line"><div><b>{r.account}</b><b>{inr(r.net)}</b></div>
            <small>{day(r.date)} | {r.voucher} | {r.cost_centre || "No cost centre"}{r.head_name ? ` | ${r.head_name}` : ""}</small><p>{r.remarks}</p></article>))}
        <Pages data={data} onPage={setPage} /></>}
    </Side>);
}
export const Pages = ({ data, onPage }: { data: Entries; onPage: (n: number) => void }) => data.count <= data.size ? null : (
  <div className="pages"><button disabled={!data.page} onClick={() => onPage(data.page - 1)}>Newer</button>
    <span>{data.page * data.size + 1} to {Math.min(data.count, (data.page + 1) * data.size)} of {data.count}</span>
    <button disabled={(data.page + 1) * data.size >= data.count} onClick={() => onPage(data.page + 1)}>Older</button></div>);

/** What every screen gets: the month, a way to change it, and who may do what. */
export type Ctx = { work: Work; busy: string; act: (what: string, f: () => Promise<Work | void>, done?: string) => Promise<boolean>; go: (view: string, id?: string) => void; id: string;
  edit: boolean; review: boolean };
