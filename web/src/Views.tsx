import { useEffect, useState } from "react";
import { call, files, inTab, keep, local, type Check, type Entries, type Entry, type Made, type Work } from "./api";
import { Chart, axis, tip, useLook } from "./chart";
import { at, day, inr, num, pct, rs, size, sum } from "./format";
import { Bar, Card, Drop, Entered, Icon, Pages, Pick, Progress, Table, type Ctx, type Drill } from "./ui";

const Head = ({ title, sub, children }: { title: string; sub?: string; children?: React.ReactNode }) => <div className="head"><div><span className="rainbow pill-bar" aria-hidden="true" /><h1>{title}</h1>{sub && <p>{sub}</p>}</div><span className="grow" />{children}</div>;
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

// ------------------------------------------------------------------ month and files read
export function Month({ work, busy, act, edit, go }: Ctx) {
  const [date, setDate] = useState(work.as_on ?? work.suggest ?? ""), [part, setPart] = useState<[number, number] | null>(null);
  useEffect(() => setDate(work.as_on ?? work.suggest ?? ""), [work.as_on, work.suggest]);
  // One file at a time, so the bar shows how far it is.
  const read = (list: File[]) => act("Reading the files", async () => {
    let w: Work | undefined;
    try { for (const [n, x] of list.entries()) { setPart([(n / list.length) * 100, ((n + 1) / list.length) * 100 - 1]); w = await call<Work>("POST", `work/files${n < list.length - 1 ? "?more=true" : ""}`, files([x])); } }
    catch (e) { await call<Work>("GET", "work").then((x) => act("", async () => x)); throw e; }
    finally { setPart(null); }
    return w;
  }, "The files are added");
  const gl = work.files.some((f) => f.kind === "gl");
  return <><Head title="This month" sub="Add the ERPNext exports. The app finds out what each file is" />
    <div className="stack">
      {work.error && <p className="error">{work.error}</p>}
      {edit && <Drop busy={!!busy} onFiles={read}><b>Drop the GL dumps and trial balances here</b><p className="soft">FCRA and Non FCRA, all together. A new file takes the place of the earlier one of its kind.</p></Drop>}
      {part && <Card title="Reading the GL dump"><Progress now={part[0]} upto={part[1]} label="Reading" /></Card>}
      {!part && !work.projects && <Card title="Add your projects" sub="The GL dump is read against the projects, their cost centres and budget amounts"><button className="main" onClick={() => go("register")}>Open Projects and budgets</button></Card>}
      {!part && !work.as_on && gl && <Card title="As on date" sub="Which date is this month closed on? Entries after it are left out"><div className="row"><input type="date" aria-label="As on date" style={{ width: 190 }} value={date} disabled={!edit} onChange={(e) => setDate(e.target.value)} />{edit && <button className="main" disabled={!!busy || !date} onClick={() => act("Working out the month", async () => { const w = await call<Work>("PUT", "work/date", { as_on: date }); if (w.ready) go("home"); return w; }, "The date is set")}>Use this date</button>}</div></Card>}
      {work.projects > 0 && work.new_cost_centres > 0 && <Card title={`${plural(work.new_cost_centres, "cost centre")} in the GL dump with no project`} sub="Put them under a project or leave them out"><button className="main" onClick={() => go("register")}>Place them</button></Card>}
      <Card title="Files in use"><Table rows={work.files} cols={[{ name: "File", get: (f) => f.name }, { name: "Kind", get: (f) => (f.kind === "gl" ? "GL dump" : "Trial balance") }, { name: "Entity", get: (f) => f.entity },
        { name: "Rows", get: (f) => inr(f.rows), right: true }, { name: "Dates", get: (f) => (f.first ? `${day(f.first)} to ${day(f.last)}` : f.last && f.last !== "None" ? `As on ${day(f.last)}` : "Date not found in the name") },
        { name: "", get: (f) => edit && <button className="link" disabled={!!busy} onClick={() => act("Removing the file", () => call<Work>("DELETE", `work/files/${f.sha}`))}>Remove</button> }]} /></Card>
      {work.as_on && <Card title="As on date" sub="Entries after this date are left out"><div className="row"><input type="date" aria-label="As on date" style={{ width: 190 }} value={date} disabled={!edit} onChange={(e) => setDate(e.target.value)} />
        {edit && <button className="main" disabled={!!busy || !date || date === work.as_on} onClick={() => act("Working out the month", () => call<Work>("PUT", "work/date", { as_on: date }), "The date is changed")}>Use this date</button>}
        {work.ready && <button className="plain" onClick={() => go("home")}>Open the dashboard</button>}</div></Card>}
    </div></>;
}

// ------------------------------------------------------------------ entries, with all options beside each one
export function EntriesView(c: Ctx) {
  const { work, id } = c, f = work.figures;
  const [status, setStatus] = useState(id === "all" ? "" : work.waiting ? "check" : "decided"), [project, setProject] = useState(""), [head, setHead] = useState(""), [month, setMonth] = useState(""), [text, setText] = useState(""), [q, setQ] = useState("");
  const [page, setPage] = useState(0), [data, setData] = useState<Entries | null>(null), [error, setError] = useState("");
  useEffect(() => { const t = setTimeout(() => { setQ(text); setPage(0); }, 350); return () => clearTimeout(t); }, [text]);
  useEffect(() => {
    let on = true;
    call<Entries>("GET", `entries?${new URLSearchParams({ status, project, head, month, q, page: String(page) })}`).then((d) => { if (on) { setData(d); setError(""); } }).catch((e) => on && setError(e.message));
    return () => { on = false; };
  }, [status, project, head, month, q, page, work.stamp, work.waiting]);
  const first = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(0); };
  return <><Head title="Entries" sub={work.waiting ? `${plural(work.waiting, "entry").replace("entrys", "entries")} need a choice from you` : "Every entry has a place. You can still change any of them"} />
    <div className="row" style={{ marginBottom: 14 }}>
      <Pick label="Status" value={status} onChange={first(setStatus)} options={[["check", `To check (${work.waiting})`], ["decided", "Placed by us"], ["clear", "Placed by rule"], ["outside", "Left out"], ["", "All"]]} />
      <select aria-label="Project" style={{ width: 200 }} value={project} onChange={(e) => { setHead(""); first(setProject)(e.target.value); }}><option value="">All projects</option>{f.projects.map((p) => <option key={p.project} value={p.project}>{p.name}</option>)}</select>
      {project && <select aria-label="Budget head" style={{ width: 230 }} value={head} onChange={(e) => first(setHead)(e.target.value)}><option value="">All heads</option>{f.heads.filter((h) => h.project === project).map((h) => <option key={h.head_code} value={h.head_code}>{h.head}</option>)}</select>}
      <select aria-label="Month" style={{ width: 140 }} value={month} onChange={(e) => first(setMonth)(e.target.value)}><option value="">All months</option>{f.months.map((m) => <option key={m}>{m}</option>)}</select>
      <input type="search" aria-label="Search" placeholder="Voucher, account, party, amount" style={{ width: 270 }} value={text} onChange={(e) => setText(e.target.value)} /></div>
    {work.new_cost_centres > 0 && <div className="card row" style={{ marginBottom: 14 }}><span>{plural(work.new_cost_centres, "cost centre")} of the GL dump have no project. Placing them clears all their entries together.</span><span className="grow" /><button className="main" onClick={() => c.go("register")}>Place them</button></div>}
    {error && <p className="error">{error}</p>}
    {data && <><p className="soft" style={{ marginBottom: 10 }}>{inr(data.count) || 0} entries, net Rs {inr(data.total)}</p>
      <div className="stack">{data.rows.map((r) => <One key={r.key} r={r} c={c} />)}{!data.count && <p className="empty">Nothing here.</p>}</div><Pages data={data} onPage={setPage} /></>}</>;
}

const STATUS: Record<string, string> = { check: "Needs a choice", decided: "Placed by us", clear: "Placed by rule", outside: "Left out", balance: "Balance sheet" };
function One({ r, c }: { r: Entry; c: Ctx }) {
  const { work, busy, act, edit } = c, [open, setOpen] = useState(r.status === "check");
  const [action, setAction] = useState(r.hint_action ?? r.action ?? ""), [project, setProject] = useState(r.hint_project ?? r.project ?? ""), [head, setHead] = useState(r.hint_head ?? r.head ?? ""), [scope, setScope] = useState("line"), [reason, setReason] = useState("");
  const a = work.actions.find((x) => x.code === action), heads = work.figures.heads.filter((h) => h.project === project);
  const ready = a && (!a.project || project) && (!a.head || heads.some((h) => h.head_code === head)) && reason.trim();
  const save = (body: object, say: string) => act("Placing the entry", () => call<Work>("POST", "decisions", { entries: [r.key], ...body }), say);
  return <article className={`entry ${r.status === "check" ? "todo" : ""}`}>
    <div className="top"><div><b>{r.account}</b><small>{day(r.date)} | {r.voucher} | {r.type} | {r.cost_centre || "No cost centre"}{r.party && ` | ${r.party}`}</small></div><div style={{ textAlign: "right" }}><b>{inr(r.net)}</b><small>{r.entity}</small></div></div>
    <p className="why">{r.remarks}</p>
    <div className="row" style={{ marginTop: 9 }}><span className="pill">{STATUS[r.status] ?? r.status}</span><span className="soft">{r.status === "check" ? r.why : [work.actions.find((x) => x.code === r.action)?.label, r.project_name, r.head_name, r.status === "balance" ? "" : r.why.replaceAll("_", " ")].filter(Boolean).join(", ")}</span><span className="grow" />
      {edit && r.status !== "check" && <button className="plain" onClick={() => setOpen(!open)}>{open ? "Close" : "Change"}</button>}</div>
    {open && edit && <form onSubmit={(e) => { e.preventDefault(); void save({ action, project: a?.project ? project : null, head_code: a?.head ? head : null, scope, reason }, "The entry is placed"); }}>
      {r.hint_action && <p className="soft">A suggestion is filled in. Please confirm it or choose another.</p>}
      <div className="three"><label className="f">Treat as<select value={action} onChange={(e) => setAction(e.target.value)}><option value="">Choose</option>{work.actions.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}</select></label>
        {a?.project && <label className="f">Project<select value={project} onChange={(e) => { setProject(e.target.value); setHead(""); }}><option value="">Choose</option>{work.figures.projects.map((p) => <option key={p.project} value={p.project}>{p.name}</option>)}</select></label>}
        {a?.head && <label className="f">Budget head<select value={head} onChange={(e) => setHead(e.target.value)}><option value="">Choose</option>{heads.map((h) => <option key={h.head_code} value={h.head_code}>{h.head}</option>)}</select></label>}</div>
      <div className="three"><label className="f">Use this for<select value={scope} onChange={(e) => setScope(e.target.value)}><option value="line">Only this entry</option>{r.cost_centre && <><option value="account">All entries of this account in this cost centre</option><option value="cc">All entries of this cost centre</option></>}</select></label>
        <label className="f">Reason<input value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        <div className="row" style={{ alignSelf: "end" }}><button className="main" disabled={!!busy || !ready}>Save</button>{r.status === "decided" && <button type="button" className="plain" disabled={!!busy} onClick={() => save({ action: "reset", scope, reason: reason || "Choice taken back" }, "The choice is taken back")}>Take back</button>}</div></div></form>}
  </article>;
}

// ------------------------------------------------------------------ projects
export function Projects({ work, id, go }: Ctx) {
  const f = work.figures, l = useLook(), [drill, setDrill] = useState<Drill | null>(null), p = f.projects.find((x) => x.project === id);
  if (!p) return <><Head title="Projects" sub={`${f.projects.length} projects, as on ${day(f.as_on)}`} /><div className="projects">{f.projects.map((x) => {
    const n = f.flags.filter((y) => y.project === x.project && ["above", "going", "near", "spike"].includes(y.kind)).length;
    return <button className="pcard" key={x.project} onClick={() => go("projects", x.project)}><div style={{ background: x.entity === "FCRA" ? "linear-gradient(140deg,#0057d9,#2f2a86)" : "linear-gradient(140deg,#9a3f06,#c2520c)" }}><b>{x.name}</b><span>{x.entity}</span></div><div><Bar used={x.used} mark={f.pace.elapsed} tone={l.entity(x.entity)} /></div>
      <dl><div><dt>Budget</dt><dd>{rs(x.budget)}</dd></div><div><dt>Spent</dt><dd>{rs(x.actual)}, {pct(x.used)}</dd></div><div><dt>Balance</dt><dd>{rs(x.balance)}</dd></div><div><dt>Heads to look at</dt><dd>{n || "None"}</dd></div></dl></button>; })}</div></>;
  const heads = f.heads.filter((h) => h.project === id), reco = work.recos.find((r) => r.project === id), notes = f.notes.projects[id] ?? [];
  const months = f.months.map((_, m) => sum(f.monthly.filter((x) => x[0] === id && x[2] === m), (x) => x[3]));
  return <><Head title={p.name} sub={`${p.entity} | as on ${day(f.as_on)}`}><button className="plain" onClick={() => go("projects")}>All projects</button></Head>
    <section className="tiles" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(170px,1fr))" }}>{([["tone-blue", "Budget", p.budget], ["tone-green", "Spent", p.actual], ["tone-violet", "Balance", p.balance], ["tone-amber", "Expected by 31 March", p.expected], ["tone-teal", "Interest earned on FD", p.interest]] as [string, string, number][]).map(([c, n, v]) =>
      <div className={`tile ${c}`} key={n}><p style={{ minHeight: 0 }}>{n}</p><b>{rs(v)}</b></div>)}</section>
    <div className="grid"><Card className="w12" title="Budget heads" sub="Click a head for its entries. Amounts in INR"><Table rows={heads} onRow={(h) => setDrill({ title: `${p.name}, ${h.head}`, project: id, head: h.head_code, note: h.computed ? "The amount of this head is worked out as per the overhead rule of the project. Entries booked under it are below." : undefined })}
      cols={[{ name: "Budget head", get: (h) => h.head, by: (h) => h.head, total: "Total" }, { name: "Category", get: (h) => h.category ?? "Other", by: (h) => h.category ?? "" }, { name: "Budget", get: (h) => inr(h.budget), by: (h) => h.budget, right: true, total: inr(p.budget) }, { name: "Actual", get: (h) => inr(h.actual), by: (h) => h.actual, right: true, total: inr(p.actual) },
        { name: "Balance", get: (h) => inr(h.balance), by: (h) => h.balance, right: true, total: inr(p.balance) }, { name: "Used", get: (h) => <div style={{ minWidth: 110 }}><Bar used={h.used} mark={f.pace.elapsed} tone={l.category(h.category)} /><small>{h.budget ? pct(h.used) : h.actual ? "No budget" : ""}</small></div>, by: (h) => h.used }, { name: "Expected by 31 March", get: (h) => inr(h.expected), by: (h) => h.expected, right: true, total: inr(p.expected) }]} /></Card>
      <Card className="w6" title="By month"><Chart height={240} columns={f.months.length} label="Spending by month" onPick={(x) => setDrill({ title: p.name, project: id, month: f.months[x.dataIndex], note: "Computed overhead is a part of the total and has no entries of its own." })} option={{ grid: { left: 4, right: 8, top: 24, bottom: 4, containLabel: true }, xAxis: axis(l, { type: "category", data: f.months }), yAxis: axis(l, { type: "value", axisLabel: { color: l.soft, formatter: (v: number) => num(v, "lac") }, name: "Rs Lacs" }),
        tooltip: { formatter: (x: any) => tip(f.months[x.dataIndex], [[l.entity(p.entity), `Rs ${inr(months[x.dataIndex])}`, "spent"]], "Click for the entries") }, series: [{ type: "bar", barMaxWidth: 24, data: months, itemStyle: { color: l.entity(p.entity), borderRadius: [4, 4, 0, 0] } }] }} /></Card>
      <Card className="w6 words" title="Notes">{notes.map((x, i) => <p key={i}>{x}</p>)}{!notes.length && <p className="soft">Nothing to say on this project.</p>}</Card>
      {reco && <Card className="w12" title="Grant reco" sub="Amounts in INR"><div className="two"><Table rows={reco.funds} cols={[{ name: "Fund", get: (x) => x[0], total: "Available" }, { name: "Carried forward", get: (x) => inr(x[1]), right: true, total: inr(sum(reco.funds, (x) => x[1])) }, { name: "Received", get: (x) => inr(x[2]), right: true, total: inr(sum(reco.funds, (x) => x[2])) }]} />
        <Table rows={[["Available", reco.available, ""], ["Spent", -reco.actual, ""], ["Balance as per MIS", reco.balance, ""], ["Balance as per books", reco.books, ""], ["Difference", reco.difference, ""], ...reco.items, ["Unreconciled", reco.unreconciled, ""]] as [string, number, string][]} cols={[{ name: "Item", get: (x) => <>{x[0]}{x[2] && <small className="soft"> {x[2]}</small>}</> }, { name: "Amount", get: (x) => inr(x[1]), right: true }]} /></div></Card>}</div>
    {drill && <Entered drill={drill} onClose={() => setDrill(null)} />}</>;
}

// ------------------------------------------------------------------ checks
const MARK: Record<Check["status"], [string, string]> = { pass: ["check", "Ties"], fail: ["warn", "Does not tie"], accepted: ["check", "Accepted"], note: ["bulb", "For information"] };
export function Checks({ work, busy, act, review }: Ctx) {
  const order = { fail: 0, accepted: 1, note: 2, pass: 3 }, failed = work.checks.filter((c) => c.status === "fail").length;
  return <><Head title="Checks" sub={failed ? `${plural(failed, "check")} must tie, or be accepted with a reason, before files can be made` : "All checks tie"} />
    <div className="stack">{[...work.checks].sort((a, b) => order[a.status] - order[b.status]).map((c) => <details key={c.id} className="entry" open={c.status === "fail"}><summary className="row"><span className={`pill ${c.status}`}><Icon name={MARK[c.status][0]} size={14} />{MARK[c.status][1]}</span><b>{c.title}</b><span className="soft">{c.detail}</span></summary>
      {c.table && <div style={{ marginTop: 12 }}><Table most={320} rows={c.table.rows} cols={c.table.columns.map((n, i) => ({ name: n, get: (r: (string | number | null)[]) => (typeof r[i] === "number" ? inr(r[i] as number) : String(r[i] ?? "")), right: typeof c.table!.rows[0]?.[i] === "number" }))} />{c.table.count > c.table.rows.length && <p className="soft">The first {c.table.rows.length} of {c.table.count} are shown.</p>}</div>}
      {c.status === "fail" && (review ? <Accept c={c} busy={!!busy} save={(reason) => act("Accepting the check", () => call<Work>("POST", `checks/${c.id}/accept`, { reason }), "The check is accepted")} /> : <p className="soft" style={{ marginTop: 10 }}>A Reviewer can accept this with a reason.</p>)}</details>)}</div></>;
}
function Accept({ busy, save }: { c: Check; busy: boolean; save: (r: string) => void }) {
  const [reason, setReason] = useState("");
  return <form className="row" style={{ marginTop: 12 }} onSubmit={(e) => { e.preventDefault(); save(reason); }}><input aria-label="Reason" placeholder="Reason for accepting" style={{ maxWidth: 420 }} value={reason} onChange={(e) => setReason(e.target.value)} /><button className="main" disabled={busy || !reason.trim()}>Accept</button></form>;
}

// ------------------------------------------------------------------ notes
export function NotesView({ work, busy, act, edit }: Ctx) {
  const n = work.figures.notes, join = (x: string[]) => x.join("\n"), cut = (x: string) => x.split("\n");
  const [m, setM] = useState(join(n.management)), [o, setO] = useState(join(n.open_points)), [ps, setPs] = useState<Record<string, string>>({}), [p, setP] = useState(work.figures.projects[0].project);
  useEffect(() => { setM(join(n.management)); setO(join(n.open_points)); setPs(Object.fromEntries(work.figures.projects.map((x) => [x.project, join(n.projects[x.project] ?? [])]))); }, [work.stamp]);
  const changed = m !== join(n.management) || o !== join(n.open_points) || work.figures.projects.some((x) => (ps[x.project] ?? "") !== join(n.projects[x.project] ?? []));
  const rows = (x: string) => Math.max(4, Math.ceil(x.length / 105) + cut(x).length);
  return <><Head title="Notes" sub="These sentences go into the workbook, the decks and the emails. One line is one point">{edit && <><button className="plain" disabled={!!busy} onClick={() => act("Setting back", () => call<Work>("DELETE", "notes"), "The fixed sentences are back")}>Fixed sentences</button>
      {work.llm && <button className="plain" disabled={!!busy} onClick={() => confirm("Only totals and flags go to the LLM, and no GL entry. Ask it for the notes?") && act("Asking the LLM", () => call<Work>("POST", "notes/llm"), "The notes are in")}>Ask the LLM</button>}
      <button className="main" disabled={!!busy || !changed} onClick={() => act("Saving the notes", () => call<Work>("PUT", "notes", { management: cut(m), open_points: cut(o), projects: Object.fromEntries(Object.entries(ps).map(([k, v]) => [k, cut(v)])) }), "The notes are saved")}>Save notes</button></>}</Head>
    <div className="stack">{n.message && <p className="entry">{n.message}</p>}{work.doubts.length > 0 && <div className="entry todo"><b>Please look at these lines</b>{work.doubts.map((x) => <p key={x}>{x}</p>)}</div>}
      <Card title="For management"><textarea aria-label="For management" rows={rows(m)} value={m} readOnly={!edit} onChange={(e) => setM(e.target.value)} /></Card>
      <Card title="For a project" tools={<select aria-label="Project" value={p} onChange={(e) => setP(e.target.value)}>{work.figures.projects.map((x) => <option key={x.project} value={x.project}>{x.name}</option>)}</select>}><textarea aria-label="For the project" rows={rows(ps[p] ?? "")} value={ps[p] ?? ""} readOnly={!edit} onChange={(e) => setPs({ ...ps, [p]: e.target.value })} /></Card>
      <Card title="Open points"><textarea aria-label="Open points" rows={rows(o)} value={o} readOnly={!edit} onChange={(e) => setO(e.target.value)} /></Card></div></>;
}

// ------------------------------------------------------------------ files and email
const KIND: [string, string, string][] = [["workbook", "MIS workbook", "Excel, with formulas and all project sheets"], ["slides", "Deck and project packs", "PowerPoint for management, and a pack for each project"], ["dashboard", "Dashboard file", "One file that opens in any browser, with totals only"]];
export const Links = ({ made }: { made: Made[] }) => <>{made.flatMap((m) => m.files).map((x) => <a key={x.name} className="plain" style={{ textDecoration: "none", display: "inline-flex", gap: 7 }} href={`/api/files/${encodeURIComponent(x.name)}`} download><Icon name="down" size={16} />{x.name} <span className="soft">{size(x.size)}</span></a>)}</>;
export function Files(c: Ctx) {
  const { work, busy, act, edit } = c, failed = work.checks.filter((x) => x.status === "fail").length, has = (k: string) => work.made.find((m) => m.kind === k);
  const both = has("workbook") && has("slides");
  return <><Head title="Files and email" sub={failed ? "The checks must tie first" : "Made from the figures and notes on the screen"}>{edit && <button className="plain" disabled={!!busy || failed > 0 || work.saved} onClick={() => act("Saving the run", () => call<Work>("POST", "save"), "The run is saved with its files")}>{work.saved ? "This run is saved" : "Save this run"}</button>}</Head>
    <div className="stack"><div className="three">{KIND.map(([k, t, s]) => { const m = has(k); return <Card key={k} title={t} sub={s}><div className="row">{m ? <Links made={[m]} /> : edit ? <button className="main" disabled={!!busy || failed > 0} onClick={() => act(`Making the ${t.toLowerCase()}`, () => call<Work>("POST", `make/${k}`), `${t} is ready`)}>Make</button> : <p className="soft">Not made yet.</p>}</div>{m?.say.map((x) => <p className="soft" key={x}>{x}</p>)}</Card>; })}</div>
      {edit && (both ? <Mail {...c} /> : <Card title="Email" sub="Make the workbook, and the deck and packs, to see the emails"><p className="soft">Nothing is sent until you have seen the emails and pressed Send.</p></Card>)}</div></>;
}

type Draft = { key: string; name: string; to: string[]; cc: string[]; subject: string; body: string; problems: string[]; outside: string[]; files: { name: string; size: number }[]; sent: Log[] };
type Log = { at: string; by: string; key: string; name: string; to: string[]; status: string; detail: string; trial: boolean };
type Preview = { way: "smtp" | "microsoft"; account: string | null; seen: string; drafts: Draft[]; log: Log[] };
type Contact = { to: string[]; cc: string[] };
type Settings = { way: "smtp" | "microsoft"; tenant: string; client: string; host: string; port: number; security: string; sender: string | null; user: string; management: Contact; projects: Record<string, Contact> };
const SAID: Record<string, string> = { sent: "Sent", failed: "Failed", trying: "Not sure. Look in the Sent folder" };
function Mail({ work, busy, act, review }: Ctx) {
  const [v, setV] = useState<Preview | null>(null), [error, setError] = useState(""), [open, setOpen] = useState("management"), [picked, setPicked] = useState<string[]>([]), [password, setPassword] = useState(""), [trial, setTrial] = useState(""), [again, setAgain] = useState(false), [set, setSet] = useState(false), [sure, setSure] = useState(false);
  const load = () => call<Preview>("GET", "mail/preview").then((x) => { setV(x); setError(""); setSure(false); }).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, [work.stamp]);
  // The Microsoft sign in is in another tab, so look again when the person comes back.
  useEffect(() => { const f = () => { if (v?.way === "microsoft" && !v.account) void load(); }; addEventListener("focus", f); return () => removeEventListener("focus", f); }, [v]);
  if (!v) return <Card title="Email">{error ? <p className="error">{error}</p> : <p className="soft">Getting the emails ready.</p>}</Card>;
  const d = v.drafts.find((x) => x.key === open)!, chosen = v.drafts.filter((x) => picked.includes(x.key)), twice = chosen.some((x) => x.sent.length), shut = v.way === "microsoft" && !v.account;
  const send = (t: string | null) => act(t ? "Sending the trial" : "Sending", async () => { try { const r = await call<{ results: Log[]; preview: Preview }>("POST", "mail/send", { keys: picked, seen: v.seen, password, trial_to: t, again }); setV(r.preview); const bad = r.results.filter((x) => x.status !== "sent"); if (bad.length) throw new Error(bad.map((x) => `${x.name}: ${x.detail}`).join(". ")); if (!t) setPicked([]); } finally { setSure(false); } }, t ? `The trial went to ${t}` : "The emails are sent");
  return <Card title="Email" sub={local ? "Get them as drafts, then send them from Outlook" : "Look at each email, tick the ones to send, then press Send"} tools={<><a className="plain" style={{ textDecoration: "none" }} href="/api/mail/drafts" download>Get as Outlook drafts</a>{review && <button className="plain" onClick={() => setSet(!set)}>{set ? "Back to the emails" : local ? "Addresses" : "Addresses and mail server"}</button>}</>}>
    {set ? <MailSettings work={work} act={act} busy={busy} done={() => { setSet(false); void load(); }} /> : <><div className="mailbox"><div className="mlist">{!local && <label className="t"><input type="checkbox" checked={picked.length > 0 && picked.length === v.drafts.filter((x) => !x.problems.length).length} onChange={(e) => { setSure(false); setPicked(e.target.checked ? v.drafts.filter((x) => !x.problems.length).map((x) => x.key) : []); }} />All with an address</label>}
      {v.drafts.map((x) => <div key={x.key} className={x.key === open ? "on" : ""}>{!local && <input type="checkbox" aria-label={`Send to ${x.name}`} checked={picked.includes(x.key)} disabled={!trial && x.problems.length > 0} onChange={() => { setSure(false); setPicked(picked.includes(x.key) ? picked.filter((y) => y !== x.key) : [...picked, x.key]); }} />}
        <button onClick={() => setOpen(x.key)}><b>{x.name}</b><small>{x.problems[0] ?? x.to.join(", ")}</small>{x.sent[0] && <small>{SAID[x.sent[0].status]}, {at(x.sent[0].at)}</small>}</button></div>)}</div>
      <div className="entry"><p><b>To:</b> {d.to.join(", ") || "No address yet"}</p>{d.cc.length > 0 && <p><b>Cc:</b> {d.cc.join(", ")}</p>}<p><b>Subject:</b> {d.subject}</p><p><b>Files:</b> {d.files.map((x) => `${x.name} (${size(x.size)})`).join(", ")}</p>
        {d.outside.length > 0 && <p className="error">Outside your organisation: {d.outside.join(", ")}</p>}<pre className="mail">{d.body}</pre></div></div>
      {local ? null : review ? <div className="stack" style={{ marginTop: 16 }}><div className="three">{v.way === "microsoft" ? <div className="row" style={{ alignSelf: "end" }}>{v.account ? <span className="pill pass"><Icon name="check" size={14} />Microsoft: {v.account}</span> : <a className="main" style={{ textDecoration: "none" }} href="/api/mail/microsoft/start" target="_blank" rel="opener">Sign in to Microsoft</a>}</div> : <label className="f">Mail password, used once and not kept<input type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} /></label>}<label className="f">Send a trial to<input type="email" value={trial} placeholder="Your own address" onChange={(e) => setTrial(e.target.value)} /></label>
        <div className="row" style={{ alignSelf: "end" }}><button className="plain" disabled={!!busy || !trial || !picked.length || shut} onClick={() => send(trial)}>Send trial</button>
          {!sure ? <button className="main" disabled={!!busy || shut || !picked.length || chosen.some((x) => x.problems.length) || (twice && !again)} onClick={() => setSure(true)}>Send {plural(picked.length, "email")}</button>
            : <><button className="main" disabled={!!busy} onClick={() => send(null)}><Icon name="mail" size={15} /> Yes, send to {chosen.reduce((t, x) => t + x.to.length + x.cc.length, 0)} addresses</button><button className="plain" onClick={() => setSure(false)}>Not now</button></>}</div></div>
        {twice && <label className="t"><input type="checkbox" checked={again} onChange={(e) => setAgain(e.target.checked)} />Send again, though some of these have gone for this date</label>}</div> : <p className="soft" style={{ marginTop: 14 }}>A Reviewer can send these.</p>}
      {v.log.length > 0 && <details style={{ marginTop: 14 }}><summary>Sent log</summary><Table rows={v.log} cols={[{ name: "When", get: (x) => at(x.at) }, { name: "Email", get: (x) => (x.trial ? `Trial of ${x.name}` : x.name) }, { name: "To", get: (x) => x.to.join(", ") }, { name: "By", get: (x) => x.by }, { name: "Result", get: (x) => `${SAID[x.status]}${x.detail ? `. ${x.detail}` : ""}` }]} /></details>}</>}
  </Card>;
}
const SERVERS: Record<string, Partial<Settings>> = { "Microsoft 365": { way: "microsoft" }, "Google Workspace or Gmail": { way: "smtp", host: "smtp.gmail.com", port: 587, security: "starttls" }, "Other mail server": { way: "smtp", host: "" } };
const wayOf = (s: Settings) => (s.way === "microsoft" ? "Microsoft 365" : s.host === "smtp.gmail.com" ? "Google Workspace or Gmail" : "Other mail server");
function MailSettings({ work, act, busy, done }: { work: Work; act: Ctx["act"]; busy: string; done: () => void }) {
  const [s, setS] = useState<Settings | null>(null), [back, setBack] = useState("");
  useEffect(() => { void act("Getting the settings", async () => { const x = await call<{ settings: Settings; back: string }>("GET", "mail/settings"); setS(x.settings); setBack(x.back); }); }, []);
  if (!s) return null;
  const split = (x: string) => x.split(/[,;]/).map((y) => y.trim()).filter(Boolean);
  const box = (name: string, c: Contact, set: (c: Contact) => void) => <tr key={name}><td><b>{name}</b></td><td><input aria-label={`To of ${name}`} defaultValue={c.to.join(", ")} onBlur={(e) => set({ ...c, to: split(e.target.value) })} /></td><td><input aria-label={`Cc of ${name}`} defaultValue={c.cc.join(", ")} onBlur={(e) => set({ ...c, cc: split(e.target.value) })} /></td></tr>;
  return <div className="stack">{!local && <><div><Pick label="Email system" value={wayOf(s)} onChange={(n) => setS({ ...s, ...SERVERS[n] })} options={Object.keys(SERVERS).map((n) => [n, n])} /></div>
    {s.way === "microsoft" ? <><div className="three"><label className="f">Directory (tenant) ID<input value={s.tenant} onChange={(e) => setS({ ...s, tenant: e.target.value.trim() })} /></label><label className="f">Application (client) ID<input value={s.client} onChange={(e) => setS({ ...s, client: e.target.value.trim() })} /></label><label className="f">Sender, the address you sign in with<input value={s.sender ?? ""} onChange={(e) => setS({ ...s, sender: e.target.value.trim() || null })} /></label></div>
      <p className="soft">IT gives the two IDs after a one time set up. The return address for IT is <b>{back}</b>. You sign in on the page of Microsoft, so the app never sees your password.</p></> : <><div className="three"><label className="f">Mail server<input value={s.host} onChange={(e) => setS({ ...s, host: e.target.value.trim() })} /></label><label className="f">Port<input type="number" value={s.port} onChange={(e) => setS({ ...s, port: Number(e.target.value) })} /></label><label className="f">Security<select value={s.security} onChange={(e) => setS({ ...s, security: e.target.value })}><option value="starttls">STARTTLS</option><option value="ssl">SSL</option><option value="none">None, only for a server on this computer</option></select></label>
      <label className="f">Sender<input value={s.sender ?? ""} onChange={(e) => setS({ ...s, sender: e.target.value.trim() || null })} /></label><label className="f">Sign in name, if it differs<input value={s.user} onChange={(e) => setS({ ...s, user: e.target.value.trim() })} /></label></div>
    <p className="soft">Gmail and Google Workspace need an app password.</p></>}</>}
    <table><thead><tr><th>For</th><th>To</th><th>Cc</th></tr></thead><tbody>{box("Management", s.management, (c) => setS((x) => ({ ...x!, management: c })))}{work.figures.projects.map((p) => box(p.name, s.projects[p.project] ?? { to: [], cc: [] }, (c) => setS((x) => ({ ...x!, projects: { ...x!.projects, [p.project]: c } }))))}</tbody></table>
    <p className="soft">Put a comma between two addresses.</p><div><button className="main" disabled={!!busy} onClick={async () => { if (await act("Saving the settings", async () => { await call("PUT", "mail/settings", s); }, "The settings are saved")) done(); }}>Save settings</button></div></div>;
}

// ------------------------------------------------------------------ plans and own workbook
export function Plans({ work, busy, act, edit }: Ctx) {
  const [say, setSay] = useState<{ file: string; ok: boolean; text: string }[]>([]), [open, setOpen] = useState(""), gaps = work.figures.gaps, got = gaps.filter((g) => g.planned !== null), g = got.find((x) => x.project === open) ?? got[0];
  const share = (x: { planned: number; gap: number }) => (x.gap > 0 ? "above the present rate" : x.gap < 0 ? "below the present rate" : "as per the present rate");
  return <><Head title="Spend plans" sub={`${got.length} of ${gaps.length} project managers have sent a plan for ${day(work.as_on)}`} /><div className="stack">
    {edit && <Drop busy={!!busy} onFiles={(f) => act("Reading the plans", async () => { const r = await call<{ results: typeof say; work: Work }>("POST", "plans", files(f)); setSay(r.results); return r.work; })}><b>Drop the spend plans that came back</b><p className="soft">The file finds its project by itself. A new file takes the place of the earlier one.</p></Drop>}
    {say.map((x) => <p key={x.file} className={x.ok ? "" : "error"}>{x.file}: {x.text}</p>)}
    <Card title="Plan against the present rate" sub="From now till 31 March, in INR"><Table rows={gaps} onRow={(x) => x.planned !== null && setOpen(x.project)} cols={[{ name: "Project", get: (x) => x.name }, { name: "Balance", get: (x) => inr(x.budget - x.actual), by: (x) => x.budget - x.actual, right: true }, { name: "Plan", get: (x) => (x.planned === null ? "Not received" : inr(x.planned)), by: (x) => x.planned ?? -1, right: true }, { name: "At the present rate", get: (x) => inr(x.rate), by: (x) => x.rate, right: true },
      { name: "Gap", get: (x) => inr(x.gap), by: (x) => x.gap ?? 0, right: true }, { name: "Unspent as per plan", get: (x) => inr(x.unspent), by: (x) => x.unspent ?? 0, right: true }, { name: "Taken by", get: (x) => x.taken_at && `${x.taken_by}, ${at(x.taken_at)}` }]} /></Card>
    {g && <Card title={g.name} sub={`The plan is ${rs(Math.abs(g.gap!))} ${share({ planned: g.planned!, gap: g.gap! })}`}><Table rows={g.heads} cols={[{ name: "Budget head", get: (h) => h.head }, ...g.months.map((m, i) => ({ name: m, get: (h: (typeof g.heads)[0]) => inr(h.months[i]), right: true })), { name: "Total plan", get: (h) => inr(h.planned), right: true }, { name: "At the present rate", get: (h) => inr(h.rate), right: true }, { name: "Balance after plan", get: (h) => inr(h.after), right: true }, { name: "Remarks", get: (h) => h.remark }]} /></Card>}</div></>;
}

type Report = { before: string; after: string; months_added: string[]; changes: { sheet: string; cell: string; what: string; old: number; new: number }[]; left: { sheet: string; cell: string; what: string; workbook: number; app: number }[]; by_hand: string[]; tested: boolean };
export function Own({ work, busy, act, edit }: Ctx) {
  const [r, setR] = useState<Report | null>(null), made = work.made.filter((m) => m.kind === "own");
  return <><Head title="Update our own workbook" sub="The app fills a copy of the Catalyst workbook. Your file is not touched" /><div className="stack">
    {edit && <Drop busy={!!busy} multiple={false} onFiles={(f) => act("Updating the copy, about half a minute", async () => { const x = await call<{ report: Report; work: Work }>("POST", "update-workbook", files(f)); setR(x.report); return x.work; }, "The updated copy is ready")}><b>Drop the last version of the workbook here</b><p className="soft">It fills the Monthly Trend sheets, adds a new month where needed, and updates the actuals in the project sheets.</p></Drop>}
    {made.length > 0 && <div className="row"><Links made={made} /></div>}
    {r && <><p>{r.before && r.before !== r.after ? `Taken from ${r.before} to ${r.after}. ` : `As on ${r.after}. `}{r.months_added.length > 0 && `Added ${r.months_added.join(", ")}. `}{plural(r.changes.length, "cell")} changed.{!r.tested && " LibreOffice is not on this computer, so the formulas could not be tested."}</p>
      <Card title="Cells that do not agree with the app" sub="These have formulas of their own, so the app has left them for you"><Table rows={r.left} cols={[{ name: "Sheet", get: (x) => x.sheet }, { name: "Cell", get: (x) => x.cell }, { name: "Head", get: (x) => x.what }, { name: "Workbook", get: (x) => inr(x.workbook), right: true }, { name: "App", get: (x) => inr(x.app), right: true }]} /></Card>
      <Card title="Still to be done by hand">{r.by_hand.map((x) => <p key={x}>{x}</p>)}</Card>
      <Card title="Cells changed"><Table most={420} rows={r.changes} cols={[{ name: "Sheet", get: (x) => x.sheet }, { name: "Cell", get: (x) => x.cell }, { name: "Head", get: (x) => x.what }, { name: "Earlier", get: (x) => inr(x.old), right: true }, { name: "Now", get: (x) => inr(x.new), right: true }]} /></Card></>}</div></>;
}

// ------------------------------------------------------------------ saved runs
type Run = { id: string; as_on: string; saved_by: string; saved_at: string; checks: Record<string, string>; signed: { by: string; at: string } | null; files: string[]; inputs: string[] };
type Diff = { first: string; second: string; rows: ({ project: string; name: string; head: string; before: number; after: number; change: number; budget_before: number; budget_after: number } & Record<string, number | string>)[]; total: Record<string, number>; reasons: Record<string, string> };
export function History({ busy, act, review, work }: Ctx) {
  const [runs, setRuns] = useState<Run[]>([]), [a, setA] = useState(""), [b, setB] = useState(""), [d, setD] = useState<Diff | null>(null);
  useEffect(() => { void act("Getting the saved runs", async () => { const x = await call<Run[]>("GET", "runs"); setRuns(x); setB(x[0]?.id ?? ""); setA(x[1]?.id ?? ""); }); }, [work.stamp]);
  const name = (r: Run) => `${day(r.as_on)}, saved ${at(r.saved_at)}`;
  return <><Head title="Saved runs" sub="Every saved month with its files" /><div className="stack">
    <Card title="Runs"><Table rows={runs} cols={[{ name: "As on", get: (r) => <b>{day(r.as_on)}</b> }, { name: "Saved", get: (r) => `${at(r.saved_at)} by ${r.saved_by}` }, { name: "Files made", get: (r) => <div className="row">{r.files.map((x) => <a key={x} href={`/api/runs/${r.id}/outputs/${encodeURIComponent(x)}`} download style={{ color: "var(--deep)" }}>{x}</a>)}</div> }, { name: "Files read", get: (r) => <details><summary>{r.inputs.length} files</summary>{r.inputs.map((x) => <a key={x} href={`/api/runs/${r.id}/inputs/${encodeURIComponent(x)}`} download style={{ color: "var(--deep)", display: "block" }}>{x}</a>)}</details> },
      { name: "Sign off", get: (r) => (r.signed ? `${r.signed.by}, ${at(r.signed.at)}` : review ? <button className="plain" disabled={!!busy} onClick={() => act("Signing off", async () => setRuns(await call<Run[]>("POST", `runs/${r.id}/sign`)), "The run is signed off")}>Sign off</button> : "Not yet") }]} /></Card>
    {runs.length > 1 && <Card title="Compare two runs"><div className="row">{([[a, setA, "Earlier run"], [b, setB, "Later run"]] as [string, (x: string) => void, string][]).map(([v, set, t]) => <label className="f" key={t}>{t}<select value={v} onChange={(e) => { set(e.target.value); setD(null); }}>{runs.map((r) => <option key={r.id} value={r.id}>{name(r)}</option>)}</select></label>)}
      <button className="main" style={{ alignSelf: "end" }} disabled={!!busy || !a || !b || a === b} onClick={() => act("Comparing", async () => setD(await call<Diff>("GET", `compare?${new URLSearchParams({ first: a, second: b })}`)))}>Compare</button></div>
      {d && <div style={{ marginTop: 16 }}><p>Spending went from {rs(d.total.before)} to {rs(d.total.after)}. {Object.entries(d.reasons).filter(([k]) => Math.round(d.total[k])).map(([k, t]) => `${t}: ${rs(d.total[k])}. `)}{Math.round(d.total.budget_after - d.total.budget_before) !== 0 && `The budget went from ${rs(d.total.budget_before)} to ${rs(d.total.budget_after)}.`}</p>
        <Table most={520} rows={d.rows} cols={[{ name: "Project", get: (r) => r.name, by: (r) => r.name, total: "Total" }, { name: "Head", get: (r) => r.head, by: (r) => r.head }, { name: "Earlier", get: (r) => inr(r.before), by: (r) => r.before, right: true, total: inr(d.total.before) }, { name: "Later", get: (r) => inr(r.after), by: (r) => r.after, right: true, total: inr(d.total.after) }, { name: "Change", get: (r) => inr(r.change), by: (r) => r.change, right: true, total: inr(d.total.after - d.total.before) },
          ...Object.entries(d.reasons).map(([k, t]) => ({ name: t, get: (r: Diff["rows"][0]) => inr(r[k] as number), by: (r: Diff["rows"][0]) => r[k] as number, right: true, total: inr(d.total[k]) }))]} /></div>}</Card>}</div></>;
}

// ------------------------------------------------------------------ settings for the Reviewer
type Limits = { near_budget: number; low_use: number; low_use_months: number; spike_times: number; reco_tolerance: number };
type Setting = { limits: Limits; gl: boolean; choices: { code: string; label: string }[]; accounts: { name: string; amount: number; treatment: string; fixed: string; mine: boolean }[] };
export function Admin(c: Ctx) {
  const { act, busy, work } = c, [tab, setTab] = useState<"users" | "accounts" | "alerts" | "audit">("users"), [set, setSet] = useState<Setting | null>(null);
  const [users, setUsers] = useState<{ name: string; role: string; active: number }[]>([]), [log, setLog] = useState<{ at: string; who: string; what: string; detail: string }[]>([]), [n, setN] = useState({ name: "", password: "", role: "Preparer" });
  useEffect(() => { void act("Opening", async () => { if (tab === "accounts" || tab === "alerts") setSet(await call("GET", "settings")); else if (tab === "users") setUsers((await call<{ users: typeof users }>("GET", "users")).users); else setLog(await call("GET", "audit")); }); }, [tab]);
  const put = (name: string, body: object, say: string) => act("Changing the user", async () => setUsers((await call<{ users: typeof users }>("PUT", `users/${encodeURIComponent(name)}`, body)).users), say);
  const save = (path: string, body: object, say: string) => act("Saving", async () => { setSet(await call<Setting>("PUT", `settings/${path}`, body)); return call<Work>("GET", "work"); }, say);
  return <><Head title="Settings" sub="The usual settings are already in place. Change one only when you need to"><Pick label="Part" value={tab} onChange={setTab} options={[["users", local ? "Name and backup" : "Users"], ["accounts", "Accounts"], ["alerts", "Alerts"], ["audit", "Who did what"]]} /></Head>
    {tab === "accounts" && set && <Accounts set={set} busy={!!busy} save={save} go={c.go} />}
    {tab === "alerts" && set && <Alerts key={JSON.stringify(set.limits)} now={set.limits} busy={!!busy} save={save} />}
    {tab === "users" && local && <Computer act={act} busy={busy} me={work.user.name} />}
    {tab === "users" && !local && <div className="stack"><Card title="Users" sub="A Preparer does the month. A Reviewer also accepts checks, signs off, sends emails and changes settings. A Viewer reads and downloads"><Table rows={users} cols={[{ name: "Name", get: (u) => u.name }, { name: "Role", get: (u) => <select aria-label={`Role of ${u.name}`} style={{ width: 150 }} value={u.role} disabled={!!busy} onChange={(e) => put(u.name, { role: e.target.value }, "The role is changed")}>{["Preparer", "Reviewer", "Viewer"].map((x) => <option key={x}>{x}</option>)}</select> },
      { name: "", get: (u) => <div className="row"><button className="plain" disabled={!!busy || u.name === work.user.name} onClick={() => put(u.name, { active: !u.active }, u.active ? "The user is stopped" : "The user can sign in again")}>{u.active ? "Stop" : "Start again"}</button><NewPassword busy={!!busy} save={(password) => put(u.name, { password }, "The password is changed")} /></div> }]} /></Card>
      <Card title="Add a user"><form className="three" onSubmit={(e) => { e.preventDefault(); void act("Adding the user", async () => { setUsers((await call<{ users: typeof users }>("POST", "users", n)).users); setN({ name: "", password: "", role: "Preparer" }); }, "The user is added"); }}><label className="f">Name<input value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} /></label><label className="f">First password, 10 letters or more<input type="password" autoComplete="new-password" value={n.password} onChange={(e) => setN({ ...n, password: e.target.value })} /></label><div className="row" style={{ alignSelf: "end" }}><select aria-label="Role" style={{ width: 150 }} value={n.role} onChange={(e) => setN({ ...n, role: e.target.value })}>{["Preparer", "Reviewer", "Viewer"].map((x) => <option key={x}>{x}</option>)}</select><button className="main" disabled={!!busy || !n.name || n.password.length < 10}>Add</button></div></form></Card></div>}
    {tab === "audit" && <Card title="Who did what"><Table most={640} rows={log} cols={[{ name: "When", get: (x) => at(x.at) }, { name: "Who", get: (x) => x.who }, { name: "What", get: (x) => x.what }, { name: "Details", get: (x) => x.detail }]} /></Card>}</>;
}
type Save = (path: string, body: object, say: string) => Promise<boolean>;
/** Every account of the GL dump with how it is counted. */
function Accounts({ set, busy, save, go }: { set: Setting; busy: boolean; save: Save; go: Ctx["go"] }) {
  const [show, setShow] = useState("expense"), [q, setQ] = useState(""), words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!set.accounts.length) return <Card title="Accounts" sub="Every account of the GL dump comes here with how it is counted, and you can change it"><button className="main" onClick={() => go("month")}>Add the GL dump</button></Card>;
  const count = (k: string) => set.accounts.filter((x) => (k === "mine" ? x.mine : x.treatment === k)).length;
  const rows = set.accounts.filter((x) => words.length ? words.every((w) => x.name.toLowerCase().includes(w)) : show === "mine" ? x.mine : x.treatment === show);
  const change = (name: string, treatment: string | null, say: string) => confirm(`Count ${name} as ${say}? This changes the figures of the MIS.`) && save("account", { account: name, treatment }, "The account is changed");
  return <Card title="How each account is counted" sub="An Expense goes to the Budget Vs Actual. A Bank charge is reduced from the grant or currency gain. Amounts in INR, till the as on date">
    <div className="row" style={{ marginBottom: 12 }}><Pick label="Show" value={show} onChange={(v) => { setShow(v); setQ(""); }} options={[...set.choices.map((x) => [x.code, `${x.label} (${count(x.code)})`] as [string, string]), ["mine", `Changed by you (${count("mine")})`]]} /><span className="grow" /><input type="search" aria-label="Search an account" placeholder="Search an account" style={{ width: 270 }} value={q} onChange={(e) => setQ(e.target.value)} /></div>
    <Table most={620} rows={rows} cols={[{ name: "Account", get: (x) => x.name, by: (x) => x.name.toLowerCase() }, { name: "Amount", get: (x) => inr(x.amount), by: (x) => x.amount, right: true },
      { name: "Counted as", get: (x) => x.fixed ? <span className="soft">{x.fixed}</span> : <select aria-label={`Count ${x.name} as`} style={{ width: 180 }} disabled={busy} value={x.treatment} onChange={(e) => change(x.name, e.target.value, set.choices.find((y) => y.code === e.target.value)!.label)}>{set.choices.map((y) => <option key={y.code} value={y.code}>{y.label}</option>)}</select> },
      { name: "", get: (x) => x.mine && <button className="link" disabled={busy} onClick={() => change(x.name, null, "it was at first")}>Undo my change</button> }]} /></Card>;
}

const FIRST: Limits = { near_budget: 90, low_use: 30, low_use_months: 4, spike_times: 2, reco_tolerance: 5 };
function Alerts({ now, busy, save }: { now: Limits; busy: boolean; save: Save }) {
  const [x, setX] = useState<Record<string, string>>(Object.fromEntries(Object.entries(now).map(([k, v]) => [k, String(v)])));
  const box = (k: keyof Limits, label: string) => <input inputMode="decimal" className="tiny" aria-label={label} value={x[k]} onChange={(e) => setX({ ...x, [k]: e.target.value })} />;
  const value = Object.fromEntries(Object.entries(x).map(([k, v]) => [k, Number(v)])), bad = Object.entries(x).some(([k, v]) => !v.trim() || !Number.isFinite(value[k])), same = Object.entries(now).every(([k, v]) => value[k] === v);
  return <Card title="When should the app alert you" sub="These only decide which heads are pointed out. They do not change any amount"><form className="alerts" onSubmit={(e) => { e.preventDefault(); void save("limits", value, "The alerts are changed"); }}>
    <p><b>Budget nearly over</b><span>Alert when a head has used {box("near_budget", "Budget used in %")} % of its budget</span></p>
    <p><b>Money not being used</b><span>Alert when a head has used below {box("low_use", "Low use in %")} % and fewer than {box("low_use_months", "Months left")} months are left</span></p>
    <p><b>Sudden high spending</b><span>Alert when a month is above {box("spike_times", "Times the average")} times the average of the three months before</span></p>
    <p><b>Grant reco</b><span>Ignore a difference up to Rs {box("reco_tolerance", "Difference in Rs")}</span></p>
    <div className="row"><button className="main" disabled={busy || bad || same}>Save</button><button type="button" className="plain" disabled={busy} onClick={() => setX(Object.fromEntries(Object.entries(FIRST).map(([k, v]) => [k, String(v)])))}>Usual values</button></div></form></Card>;
}

/** Backup, restore and removal of what this browser keeps. Only on GitHub Pages. */
function Computer({ act, busy, me }: { act: Ctx["act"]; busy: string; me: string }) {
  const [f, setF] = useState<File | null>(null);
  const [name, setName] = useState(me);
  return <div className="stack"><Card title="Your name" sub="It is shown beside your decisions and in the list of who did what"><form className="row" onSubmit={(e) => { e.preventDefault(); void act("Saving the name", async () => { await inTab("rename", { name }); return call<Work>("GET", "work"); }, "The name is saved"); }}><input aria-label="Your name" style={{ maxWidth: 320 }} value={name} onChange={(e) => setName(e.target.value)} /><button className="plain" disabled={!!busy || name.trim().length < 2 || name.trim() === me}>Save</button></form></Card>
    <Card title="Backup" sub="The projects, month and decisions are kept in this browser. Clearing the browser data removes them, so save a backup every month"><button className="main" disabled={!!busy} onClick={() => act("Making the backup", async () => keep(await inTab<Uint8Array>("backup"), `Budget Vs Actual backup ${new Date().toISOString().slice(0, 10)}.zip`), "The backup is in your downloads")}>Save a backup</button></Card>
    <Card title="Load a backup" sub="It takes the place of what this browser has now"><div className="row"><input type="file" accept=".zip" aria-label="Backup" onChange={(e) => setF(e.target.files?.[0] ?? null)} /><button className="plain" disabled={!!busy || !f} onClick={() => confirm("Replace what this browser has with this file?") && act("Loading", async () => { await inTab("setup", { body: await f!.arrayBuffer() }); location.reload(); })}>Load</button></div></Card>
    <Card title="Remove everything from this computer" sub="Save a backup first. The files you downloaded stay"><button className="plain" disabled={!!busy} onClick={() => confirm("Remove the budgets, GL files, decisions and saved runs from this browser?") && act("Removing", async () => { await inTab("clear"); location.reload(); })}>Remove everything</button></Card></div>;
}
function NewPassword({ save, busy }: { save: (p: string) => void; busy: boolean }) {
  const [open, setOpen] = useState(false), [p, setP] = useState("");
  return !open ? <button className="plain" onClick={() => setOpen(true)}>New password</button> : <form className="row" onSubmit={(e) => { e.preventDefault(); save(p); setP(""); setOpen(false); }}><input type="password" aria-label="New password" autoComplete="new-password" style={{ width: 180 }} value={p} onChange={(e) => setP(e.target.value)} /><button className="main" disabled={busy || p.length < 10}>Set</button></form>;
}
