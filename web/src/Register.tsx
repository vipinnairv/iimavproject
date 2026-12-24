import { useEffect, useMemo, useRef, useState } from "react";
import { call, download, type Work } from "./api";
import { amount, inr, rs, sum } from "./format";
import { Card, Icon, Side, Table, type Ctx } from "./ui";

type Link = { cost_centre: string; accounts?: string[]; pattern?: string | null; valid_from?: string | null; valid_to?: string | null; say?: string };
type Head = { code: string | null; label: string; budget: string; revised: string | null; category: string | null; group: string | null; carried: string | null; received: string | null; links: Link[]; spent?: number };
type Project = { code?: string; name: string; entity: string; active: boolean; start_date: string | null; end_date: string | null; donor: string | null; manager_email: string | null; bank_charges: string;
  overhead: string; overhead_rate: string | null; interest: string; grant_account: string | null; opening: string | null; links: Link[]; heads: Head[] };
type Centre = { name: string; entity: string; spent: number; lines: number; accounts: { name: string; amount: number }[]; group: string; head: string; projects: string[]; left_out: boolean };
type Reg = { projects: Project[]; cost_centres: Centre[]; categories: string[]; grant_accounts: { name: string; opening: number | null }[]; gl: boolean; problem: string; read?: string[] };

const blankHead = (x: Partial<Head> = {}): Head => ({ code: null, label: "", budget: "", revised: null, category: null, group: null, carried: null, received: null, links: [], ...x });
const blank = (x: Partial<Project> = {}): Project => ({ name: "", entity: "FCRA", active: true, start_date: null, end_date: null, donor: null, manager_email: null, bank_charges: "grant_received", overhead: "none",
  overhead_rate: null, interest: "none", grant_account: null, opening: null, links: [], heads: [blankHead()], ...x });
const many = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const show = (v: string | null) => { const n = amount(v ?? ""); return n === null ? v ?? "" : n.toLocaleString("en-IN", { maximumFractionDigits: 2 }); };

/** One budget head for each cost centre of a group, named as in ERPNext. The user types the amounts. */
const fromGroup = (group: string, all: Centre[]): { links: Link[]; heads: Head[]; entity: string } => {
  const mine = all.filter((c) => c.group === group && !c.projects.length), subs = mine.filter((c) => c.head), whole = mine.filter((c) => !c.head);
  const heads = new Map<string, Head>();
  for (const c of subs.length ? subs : whole) { const label = c.head || group, k = label.toLowerCase(), h = heads.get(k) ?? blankHead({ label }); h.links.push({ cost_centre: c.name }); heads.set(k, h); }
  return { entity: mine[0]?.entity ?? "FCRA", links: subs.length ? whole.map((c) => ({ cost_centre: c.name })) : [], heads: [...heads.values()] };
};

let start: Project | null = null; // what a new project opens with, kept while the screen changes
export function Register(c: Ctx) {
  const { act, busy, go, id, review, work } = c, [reg, setReg] = useState<Reg | null>(null), file = useRef<HTMLInputElement>(null);
  useEffect(() => { void act("Opening", async () => setReg(await call<Reg>("GET", "projects"))); }, []);
  if (!reg) return null;
  // The register is saved first, and then the month is worked out again.
  const save = (what: string, f: () => Promise<Reg>, done: string) => act(what, async () => { setReg(await f()); return call<Work>("GET", "work"); }, done);
  const load = (f: File) => save("Reading the Excel file", () => { const b = new FormData(); b.append("file", f); return call<Reg>("POST", "projects-excel", b); }, "The projects are in");
  const open = reg.projects.find((p) => p.code === id), fresh = id === "new";
  if (fresh || open) return <Editor key={id} c={c} reg={reg} first={open ?? start ?? blank()} onDone={() => { start = null; go("register"); }} save={save} />;
  const add = (p: Project | null) => { start = p; go("register", "new"); };
  const loose = reg.cost_centres.filter((x) => !x.projects.length && !x.left_out && x.lines > 0);
  const budget = (p: Project) => sum(p.heads, (h) => Number(h.revised ?? h.budget));
  const excel = <><button className="plain" disabled={!!busy} onClick={() => file.current!.click()}><Icon name="up" size={16} />Load from Excel</button>
    <input ref={file} type="file" accept=".xlsx" hidden aria-label="Excel with projects" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void load(f); }} /></>;
  return <><div className="head"><div><span className="rainbow pill-bar" aria-hidden="true" /><h1>Projects and budgets</h1><p>Every project with its cost centres and budget amounts. The GL dump is read against this list</p></div><span className="grow" />
      {review && reg.projects.length > 0 && <>{excel}<button className="plain" disabled={!!busy} onClick={() => act("Making the Excel file", () => download("/api/projects-excel"), "The Excel file is in your downloads")}><Icon name="down" size={16} />Save as Excel</button><button className="main" onClick={() => add(null)}>Add a project</button></>}</div>
    <div className="stack">{reg.problem && <p className="error">{reg.problem}</p>}
      {!reg.projects.length && <section className="card empty-start"><Icon name="box" size={34} /><h2>Add your first project</h2><p className="soft">Give its name, choose its cost centres and type the budget amounts. {reg.gl ? "The cost centres of your GL dump are ready to pick." : "If the GL dump is added first, the cost centres can be picked from it."}</p>
        {review && <div className="row"><button className="main" onClick={() => add(null)}>Add a project</button>{excel}{!reg.gl && <button className="plain" onClick={() => go("month")}>Add the GL dump</button>}</div>}
        <button className="link" onClick={() => act("Making the Excel format", () => download("/api/projects-excel?empty=true"), "The Excel format is in your downloads")}>Get the Excel format to fill many projects together</button></section>}
      {reg.projects.length > 0 && <Card title={many(reg.projects.length, "project")} sub="Click a project to change its cost centres or budget. Amounts in INR"><Table rows={reg.projects} onRow={(p) => go("register", p.code)} cols={[
        { name: "Project", get: (p) => <b>{p.name}</b>, by: (p) => p.name, total: "Total" }, { name: "Kind", get: (p) => p.entity, by: (p) => p.entity }, { name: "Budget heads", get: (p) => p.heads.length, by: (p) => p.heads.length, right: true },
        { name: "Cost centres", get: (p) => new Set([...p.links, ...p.heads.flatMap((h) => h.links)].map((k) => k.cost_centre)).size || <span className="error">None</span>, right: true },
        { name: "Budget amount", get: (p) => inr(budget(p)), by: budget, right: true, total: inr(sum(reg.projects.filter((p) => p.active), budget)) },
        { name: "In use", get: (p) => (p.active ? "Yes" : "No"), by: (p) => String(p.active) }]} /></Card>}
      {reg.gl && <Loose key={loose.length} loose={loose} reg={reg} busy={!!busy} review={review} save={save} make={(g) => { const x = fromGroup(g, reg.cost_centres); add(blank({ name: g, ...x })); }} />}
      {reg.projects.length > 0 && work.ready && <div className="row"><button className="plain" onClick={() => go("home")}>Open the dashboard</button></div>}</div></>;
}

/** Cost centres that came in the GL dump and are with no project. */
function Loose({ loose, reg, busy, review, save, make }: { loose: Centre[]; reg: Reg; busy: boolean; review: boolean; save: (w: string, f: () => Promise<Reg>, d: string) => Promise<boolean>; make: (group: string) => void }) {
  const [on, setOn] = useState<string[]>([]), [project, setProject] = useState(""), [head, setHead] = useState("");
  const groups = useMemo(() => { const g = new Map<string, Centre[]>(); for (const x of loose) g.set(x.group, [...(g.get(x.group) ?? []), x]); return [...g].map(([name, rows]) => ({ name, rows, spent: sum(rows, (r) => r.spent) })).sort((a, b) => b.spent - a.spent); }, [loose]);
  const out = reg.cost_centres.filter((x) => x.left_out), heads = reg.projects.find((p) => p.code === project)?.heads ?? [], all = loose.map((x) => x.name);
  const flip = (names: string[]) => setOn(names.every((n) => on.includes(n)) ? on.filter((n) => !names.includes(n)) : [...new Set([...on, ...names])]);
  const post = (body: object, done: string) => save("Placing the cost centres", () => call<Reg>("POST", "cost-centres", body), done);
  return <Card title={loose.length ? `${many(loose.length, "cost centre")} in the GL dump with no project` : "Every cost centre of the GL dump has a place"} sub={loose.length ? "Make a project from them, add them to a budget head, or leave them out of the MIS" : undefined}>
    {loose.length > 0 && <><div className="bulk">{review && <><label className="row"><input type="checkbox" checked={on.length === all.length} onChange={() => setOn(on.length === all.length ? [] : all)} />Tick all</label><span className="soft">{on.length} ticked</span><span className="grow" />
        <select aria-label="Project" value={project} onChange={(e) => { setProject(e.target.value); setHead(""); }}><option value="">Project</option>{reg.projects.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}</select>
        <select aria-label="Budget head" value={head} disabled={!project} onChange={(e) => setHead(e.target.value)}><option value="">Budget head</option>{heads.map((h) => <option key={h.code} value={h.code!}>{h.label}</option>)}</select>
        <button className="main" disabled={busy || !on.length || !head} onClick={() => post({ cost_centres: on, project, head_code: head }, "The cost centres are placed")}>Add to this head</button>
        <button className="plain" disabled={busy || !on.length} onClick={() => post({ cost_centres: on }, "They are left out of the MIS")}>Leave out of the MIS</button></>}</div>
      <div className="groups">{groups.map((g) => <details key={g.name}><summary>{review && <input type="checkbox" aria-label={`Tick ${g.name}`} checked={g.rows.every((r) => on.includes(r.name))} onChange={() => flip(g.rows.map((r) => r.name))} onClick={(e) => e.stopPropagation()} />}<b>{g.name}</b><span className="soft">{many(g.rows.length, "cost centre")}</span><span className="grow" /><span>Rs {inr(g.spent) || 0}</span>
        {review && <button className="link" onClick={(e) => { e.preventDefault(); make(g.name); }}>Make a project</button>}</summary>
        {g.rows.map((r) => <label key={r.name}>{review && <input type="checkbox" checked={on.includes(r.name)} onChange={() => flip([r.name])} />}<span>{r.name}</span><span className="grow" /><span>{inr(r.spent) || 0}</span></label>)}</details>)}</div></>}
    {out.length > 0 && <details className="more"><summary className="link">{many(out.length, "cost centre")} left out of the MIS</summary><div className="groups">{out.map((x) => <label key={x.name}><span>{x.name}</span><span className="grow" /><span>{x.spent ? inr(x.spent) : ""}</span>{review && <button className="link" disabled={busy} onClick={() => post({ cost_centres: [x.name], back: true }, "It is back in the list")}>Bring back</button>}</label>)}</div></details>}</Card>;
}

const Money = ({ value, onChange, label, off }: { value: string | null; onChange: (v: string) => void; label: string; off?: boolean }) => {
  const [text, setText] = useState(show(value)), bad = !!text.trim() && amount(text) === null;
  useEffect(() => { if (amount(text) !== amount(value ?? "")) setText(show(value)); }, [value]);
  return <input inputMode="decimal" className={`money ${bad ? "wrong" : ""}`} aria-label={label} aria-invalid={bad} disabled={off} placeholder="0" value={text} onChange={(e) => { setText(e.target.value); onChange(e.target.value); }} onBlur={() => setText(show(text))} />;
};

function Editor({ c, reg, first, onDone, save }: { c: Ctx; reg: Reg; first: Project; onDone: () => void; save: (w: string, f: () => Promise<Reg>, d: string) => Promise<boolean> }) {
  const { busy, review } = c, [p, setP] = useState<Project>(first), [pick, setPick] = useState<number | null>(null), [paste, setPaste] = useState(false), [text, setText] = useState(""), [tried, setTried] = useState(false);
  const [wide, setWide] = useState(first.heads.some((h) => h.revised !== null || Number(h.carried) || Number(h.received)));
  const set = (x: Partial<Project>) => setP((o) => ({ ...o, ...x })), head = (n: number, x: Partial<Head>) => set({ heads: p.heads.map((h, i) => (i === n ? { ...h, ...x } : h)) });
  const free = reg.cost_centres.filter((x) => !x.projects.length), groups = [...new Set(free.map((x) => x.group))].sort((a, b) => a.localeCompare(b));
  const spent = (h: Head) => sum(h.links, (k) => { const cc = reg.cost_centres.find((x) => x.name === k.cost_centre); return !cc ? 0 : k.accounts?.length ? sum(cc.accounts.filter((a) => k.accounts!.includes(a.name)), (a) => a.amount) : k.pattern ? NaN : cc.spent; });
  const total = (f: (h: Head) => string | null) => sum(p.heads, (h) => amount(f(h) ?? "") ?? 0);
  const rows = p.heads.filter((h) => h.label.trim() || h.budget.trim() || h.links.length);
  const wrong = !p.name.trim() ? "Give the project a name" : !rows.length ? "Add at least one budget head with its amount" : rows.some((h) => !h.label.trim()) ? "Every budget head needs a name"
    : rows.some((h) => amount(h.budget) === null) ? `Type the budget amount of ${rows.find((h) => amount(h.budget) === null)!.label}. Write 0 if there is none` : "";
  const fill = (g: string) => { const x = fromGroup(g, reg.cost_centres), have = new Set(p.heads.flatMap((h) => h.links.map((k) => k.cost_centre))); set({ name: p.name || g, entity: p.code ? p.entity : x.entity, links: [...p.links, ...x.links.filter((k) => !p.links.some((o) => o.cost_centre === k.cost_centre))],
    heads: [...p.heads.filter((h) => h.label.trim() || h.links.length || h.budget), ...x.heads.filter((h) => !h.links.every((k) => have.has(k.cost_centre)))] }); };
  const pasted = text.split("\n").map((l) => l.split("\t").map((x) => x.trim())).map((x) => { const n = x.slice(1).findIndex((y) => amount(y) !== null); return { label: x[0], budget: n < 0 ? "" : x[n + 1] }; }).filter((x) => x.label && x.budget);
  const usePaste = () => { const heads = p.heads.filter((h) => h.label.trim()).map((h) => { const hit = pasted.find((x) => x.label.toLowerCase() === h.label.trim().toLowerCase()); return hit ? { ...h, budget: hit.budget } : h; });
    set({ heads: [...heads, ...pasted.filter((x) => !heads.some((h) => h.label.trim().toLowerCase() === x.label.toLowerCase())).map((x) => blankHead(x))] }); setPaste(false); setText(""); };
  const link = (k: Link) => ({ cost_centre: k.cost_centre, accounts: k.accounts ?? [], pattern: k.accounts?.length ? null : k.pattern ?? null, valid_from: k.valid_from ?? null, valid_to: k.valid_to ?? null });
  const num = (v: string | null) => (v === null || !v.trim() ? null : amount(v));
  const send = async () => {
    setTried(true); if (wrong) return;
    const { code, ...x } = p, body = { ...x, overhead_rate: Number(p.overhead_rate) || null, opening: num(p.opening), links: p.links.map(link), heads: rows.map(({ spent: _, ...h }) => ({ ...h, budget: num(h.budget), revised: num(h.revised), carried: num(h.carried), received: num(h.received), links: h.links.map(link) })) };
    if (await save("Saving the project", () => call<Reg>(code ? "PUT" : "POST", code ? `projects/${encodeURIComponent(code)}` : "projects", body), `${p.name.trim()} is saved`)) onDone();
  };
  const chips = (links: Link[], onRemove: (n: number) => void) => links.map((k, n) => <span className="chip" key={n} title={k.accounts?.join(", ") || k.say || undefined}>{k.cost_centre}{(k.accounts?.length || k.pattern) && <em>{k.accounts?.length ? many(k.accounts.length, "account") : "some accounts"}</em>}{review && <button aria-label={`Remove ${k.cost_centre}`} onClick={() => onRemove(n)}><Icon name="x" size={12} /></button>}</span>);
  const area = p.heads.some((h) => h.category === "Overhead");
  return <><div className="head"><div><span className="rainbow pill-bar" aria-hidden="true" /><h1>{p.code ? first.name : "New project"}</h1><p>Name, cost centres and budget amounts</p></div><span className="grow" /><button className="plain" onClick={onDone}>Back</button>{review && <button className="main" disabled={!!busy} onClick={send}>Save project</button>}</div>
    {tried && wrong && <p className="error" role="alert" style={{ marginBottom: 12 }}>{wrong}</p>}
    <fieldset className="stack plainset" disabled={!review}>
      <Card title="Project"><div className="three"><label className="f">Project name<input autoFocus={!p.code} value={p.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <label className="f">FCRA or Non FCRA<select value={p.entity} onChange={(e) => set({ entity: e.target.value })}><option>FCRA</option><option>Non FCRA</option></select></label>
        <label className="f">Manager's email, for the project pack<input type="email" value={p.manager_email ?? ""} onChange={(e) => set({ manager_email: e.target.value || null })} /></label></div></Card>
      <Card title="Cost centres and budget amounts" sub="One row for each budget head. An amount can be typed as 25,00,000 or 25 Lacs or 1.2 Cr" tools={review && <div className="row" style={{ flexWrap: "nowrap" }}>
          {groups.length > 0 && <select aria-label="Fill from the GL dump" value="" onChange={(e) => e.target.value && fill(e.target.value)}><option value="">Fill from the GL dump</option>{groups.map((g) => <option key={g}>{g}</option>)}</select>}
          <button className="plain" onClick={() => setPaste(!paste)}>Paste from Excel</button></div>}>
        {paste && <div className="paste"><textarea aria-label="Paste budget heads and amounts" rows={6} autoFocus placeholder={"Copy two columns in Excel, budget head and amount, and paste them here"} value={text} onChange={(e) => setText(e.target.value)} /><button className="main" disabled={!pasted.length} onClick={usePaste}>{pasted.length ? `Use ${many(pasted.length, "row")}` : "Use"}</button></div>}
        <div className="scroll"><table className="edit"><thead><tr><th>Budget head</th><th>Cost centres</th><th className="r">Budget amount</th>{wide && <><th className="r">Revised budget</th><th className="r">Carried forward</th><th className="r">Received this year</th></>}<th>Category</th><th className="r">In the GL so far</th><th /></tr></thead>
          <tbody>{p.heads.map((h, n) => { const s = h.links.length ? spent(h) : 0; return <tr key={n}><td><input aria-label={`Budget head ${n + 1}`} value={h.label} onChange={(e) => head(n, { label: e.target.value })} /></td>
            <td className="ccs">{chips(h.links, (i) => head(n, { links: h.links.filter((_, x) => x !== i) }))}{review && <button className="link" onClick={() => setPick(n)}>{h.links.length ? "Change" : "Choose cost centres"}</button>}</td>
            <td><Money label={`Budget amount of ${h.label || `row ${n + 1}`}`} value={h.budget} onChange={(v) => head(n, { budget: v })} /></td>
            {wide && (["revised", "carried", "received"] as const).map((f) => <td key={f}><Money label={`${{ revised: "Revised budget", carried: "Carried forward", received: "Received this year" }[f]} of ${h.label}`} value={h[f]} onChange={(v) => head(n, { [f]: v.trim() ? v : null })} /></td>)}
            <td><select aria-label={`Category of ${h.label || `row ${n + 1}`}`} value={h.category ?? ""} onChange={(e) => head(n, { category: e.target.value || null })}><option value="">Not chosen</option>{reg.categories.map((x) => <option key={x}>{x}</option>)}</select></td>
            <td className="r">{Number.isNaN(s) ? inr(h.spent ?? 0) : inr(s)}</td><td>{review && <button className="icon" aria-label={`Remove ${h.label || `row ${n + 1}`}`} onClick={() => set({ heads: p.heads.filter((_, i) => i !== n) })}><Icon name="x" size={14} /></button>}</td></tr>; })}</tbody>
          <tfoot><tr><td>Total</td><td /><td className="r">{inr(total((h) => h.budget)) || 0}</td>{wide && <><td className="r">{inr(total((h) => h.revised))}</td><td className="r">{inr(total((h) => h.carried))}</td><td className="r">{inr(total((h) => h.received))}</td></>}<td /><td /><td /></tr></tfoot></table></div>
        {review && <div className="row" style={{ marginTop: 10 }}><button className="plain" onClick={() => set({ heads: [...p.heads, blankHead()] })}>Add a budget head</button><label className="row"><input type="checkbox" checked={wide} onChange={(e) => setWide(e.target.checked)} />Show revised budget and grant received</label><span className="grow" /><span className="soft">Budget {rs(total((h) => h.revised?.trim() ? h.revised : h.budget))}</span></div>}</Card>
      <details className="card" open={p.overhead !== "none" || p.links.length > 0}><summary className="link">Overhead, bank charges, interest and dates</summary><div className="three" style={{ marginTop: 14 }}>
        <label className="f">Overhead<select value={p.overhead} onChange={(e) => set({ overhead: e.target.value })}><option value="none">As booked in the GL</option><option value="percent">A percentage of the direct cost</option><option value="ratio">Same share as in the budget</option></select></label>
        {p.overhead === "percent" && <label className="f">Overhead rate in %<input inputMode="decimal" value={p.overhead_rate ?? ""} onChange={(e) => set({ overhead_rate: e.target.value })} /></label>}
        <label className="f">Bank charges reduce<select value={p.bank_charges} onChange={(e) => set({ bank_charges: e.target.value })}><option value="grant_received">Grant received</option><option value="currency_gain">Currency Gain</option><option value="management_fee">Part of Overhead or Management Fees</option></select></label>
        <label className="f">Bank interest of this project<select value={p.interest} onChange={(e) => set({ interest: e.target.value })}><option value="none">Not shown</option><option value="grant">Goes to the grant at year end</option><option value="income">Stays as income</option></select></label>
        <label className="f">Grant ledger in the books<select value={p.grant_account ?? ""} onChange={(e) => { const g = reg.grant_accounts.find((x) => x.name === e.target.value); set({ grant_account: e.target.value || null, opening: g?.opening != null ? String(g.opening) : p.opening }); }}><option value="">None</option>{[...new Set([...(p.grant_account ? [p.grant_account] : []), ...reg.grant_accounts.map((x) => x.name)])].map((x) => <option key={x}>{x}</option>)}</select></label>
        {p.grant_account && <label className="f">Its balance on 1 April<input inputMode="decimal" value={p.opening ?? ""} onChange={(e) => set({ opening: e.target.value })} /></label>}
        <label className="f">Donor<input value={p.donor ?? ""} onChange={(e) => set({ donor: e.target.value || null })} /></label>
        <label className="f">Start date<input type="date" value={p.start_date ?? ""} onChange={(e) => set({ start_date: e.target.value || null })} /></label><label className="f">End date<input type="date" value={p.end_date ?? ""} onChange={(e) => set({ end_date: e.target.value || null })} /></label></div>
        {(p.overhead !== "none" || p.bank_charges === "management_fee") && !area && <p className="error" style={{ marginTop: 10 }}>Choose the category Overhead for the budget head that takes this amount.</p>}
        <div style={{ marginTop: 14 }}><b>Cost centres of the project with no budget head</b><p className="soft">The app asks for the head of each entry booked here</p><div className="ccs">{chips(p.links, (i) => set({ links: p.links.filter((_, x) => x !== i) }))}{review && <button className="link" onClick={() => setPick(-1)}>Choose cost centres</button>}</div></div></details>
      {p.code && review && <div className="row"><label className="row"><input type="checkbox" checked={p.active} onChange={(e) => set({ active: e.target.checked })} />In use. Untick to keep the project out of the reports</label><span className="grow" /><button className="link error" disabled={!!busy} onClick={async () => { if (confirm(`Delete ${first.name} with its budget and cost centres?`) && await save("Deleting the project", () => call<Reg>("DELETE", `projects/${encodeURIComponent(p.code!)}`), "The project is deleted")) onDone(); }}>Delete this project</button></div>}
    </fieldset>
    {pick !== null && <Centres reg={reg} mine={first.name} title={pick < 0 ? "Whole project" : p.heads[pick].label || "Budget head"} links={pick < 0 ? p.links : p.heads[pick].links} others={p.heads.flatMap((h, i) => (i === pick ? [] : h.links.map((k) => [k.cost_centre, h.label || `row ${i + 1}`, !!(k.accounts?.length || k.pattern)] as [string, string, boolean])))}
      onChange={(links) => (pick < 0 ? set({ links }) : head(pick, { links, ...(p.heads[pick].label || links.length !== 1 ? {} : { label: reg.cost_centres.find((x) => x.name === links[0].cost_centre)?.head ?? "" }) }))} onClose={() => setPick(null)} />}</>;
}

/** Picks cost centres for a budget head, whole or only some accounts of one. */
function Centres({ reg, mine, title, links, others, onChange, onClose }: { reg: Reg; mine: string; title: string; links: Link[]; others: [string, string, boolean][]; onChange: (l: Link[]) => void; onClose: () => void }) {
  const [q, setQ] = useState(""), [split, setSplit] = useState(""), words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const extra = links.filter((k) => !reg.cost_centres.some((x) => x.name === k.cost_centre)).map((k): Centre => ({ name: k.cost_centre, entity: "", spent: 0, lines: 0, accounts: [], group: "", head: "", projects: [], left_out: false }));
  const near = new Set(reg.cost_centres.filter((x) => links.some((k) => k.cost_centre === x.name) || others.some((o) => o[0] === x.name)).map((x) => x.group));
  const has = (n: string) => links.some((k) => k.cost_centre === n), rows = [...extra, ...reg.cost_centres].filter((x) => words.every((w) => x.name.toLowerCase().includes(w)));
  const shown = [...rows.filter((x) => has(x.name)), ...rows.filter((x) => !has(x.name)).sort((a, b) => Number(near.has(b.group)) - Number(near.has(a.group)))].slice(0, 150), exact = rows.some((x) => x.name.toLowerCase() === q.trim().toLowerCase());
  const flip = (n: string) => onChange(has(n) ? links.filter((k) => k.cost_centre !== n) : [...links, { cost_centre: n }]);
  return <Side title={title} sub="Tick the cost centres of this budget head" onClose={onClose}><input type="search" autoFocus aria-label="Search cost centres" placeholder="Search a cost centre" value={q} onChange={(e) => setQ(e.target.value)} />
    <div className="groups" style={{ marginTop: 12 }}>{shown.map((x) => { const other = x.projects.find((n) => n !== mine), under = others.find((o) => o[0] === x.name), k = links.find((l) => l.cost_centre === x.name), accounts = k?.accounts ?? [];
      return <div key={x.name}><label className={other ? "off" : ""}><input type="checkbox" checked={!!k} disabled={!!other} onChange={() => flip(x.name)} /><span>{x.name}<small>{other ? `With ${other}` : under ? `Also under ${under[1]}` : x.left_out ? "Left out of the MIS till now" : ""}</small></span><span className="grow" /><span>{x.spent ? inr(x.spent) : ""}</span></label>
        {k && !k.pattern && x.accounts.length > 1 && <button className="link small" onClick={() => setSplit(split === x.name ? "" : x.name)}>{accounts.length ? `Only ${many(accounts.length, "account")}` : "All accounts. Take only some"}</button>}
        {k && !k.pattern && split === x.name && <div className="accounts">{x.accounts.map((a) => <label key={a.name}><input type="checkbox" checked={accounts.includes(a.name)} onChange={() => onChange(links.map((l) => (l === k ? { ...k, accounts: accounts.includes(a.name) ? accounts.filter((y) => y !== a.name) : [...accounts, a.name] } : l)))} /><span>{a.name}</span><span className="grow" /><span>{inr(a.amount)}</span></label>)}</div>}
        {k?.pattern && <p className="soft small">Only these accounts: {k.say}</p>}</div>; })}
      {!shown.length && !q && <p className="empty">Add the GL dump and its cost centres come here. You can also type a name above.</p>}
      {q.trim() && !exact && <button className="link" onClick={() => { flip(q.trim()); setQ(""); }}>Add {q.trim()}</button>}</div>
    <div className="row" style={{ marginTop: 16 }}><button className="main" onClick={onClose}>Done</button></div></Side>;
}
