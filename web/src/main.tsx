import { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ApiError, call, download, inside, inTab, keep, local, type User, type Work } from "./api";
import { flip, useLook } from "./chart";
import { Dashboard } from "./Dashboard";
import { day } from "./format";
import "./style.css";
import { Entered, Icon, type Ctx, type Drill } from "./ui";
import { Admin, Checks, EntriesView, Files, History, Month, NotesView, Own, Plans, Projects } from "./Views";

const VIEWS: Record<string, [string, string, (c: Ctx) => React.ReactNode]> = {
  home: ["Dashboard", "home", (c) => <Home {...c} />], month: ["This month", "up", (c) => <Month {...c} />], entries: ["Entries", "list", (c) => <EntriesView {...c} />], projects: ["Projects", "box", (c) => <Projects {...c} />],
  checks: ["Checks", "check", (c) => <Checks {...c} />], notes: ["Notes", "bulb", (c) => <NotesView {...c} />], files: ["Files and email", "mail", (c) => <Files {...c} />], plans: ["Spend plans", "trend", (c) => <Plans {...c} />],
  own: ["Our workbook", "table", (c) => <Own {...c} />], history: ["Saved runs", "clock", (c) => <History {...c} />], admin: ["Settings", "gear", (c) => <Admin {...c} />],
};
const HUES = ["blue", "amber", "green", "violet", "rose", "teal"];
const FREE = ["month", "history", "admin"]; // open without a finished month

function Home({ work, go }: Ctx) {
  const [drill, setDrill] = useState<Drill | null>(null);
  return <><Dashboard f={work.figures} onDrill={setDrill} onProject={(p) => go("projects", p)} />{drill && <Entered drill={drill} onClose={() => setDrill(null)} />}</>;
}

const place = () => { const [view, id = ""] = location.hash.slice(2).split("/"); return { view: VIEWS[view] ? view : "home", id: decodeURIComponent(id) }; };

function App() {
  const [user, setUser] = useState<User | null>(null), [first, setFirst] = useState(false), [known, setKnown] = useState(false), [work, setWork] = useState<Work | null>(null);
  const [at, setAt] = useState(place), [busy, setBusy] = useState(""), [say, setSay] = useState<{ text: string; bad: boolean } | null>(null), l = useLook();
  const enter = useCallback(async () => { const m = await call<{ user: User | null; first: boolean }>("GET", "me"); setUser(m.user); setFirst(m.first); if (m.user) setWork(await call<Work>("GET", "work")); setKnown(true); }, []);
  useEffect(() => { enter().catch((e) => { setSay({ text: e.message, bad: true }); setKnown(true); }); const f = () => { setAt(place()); scrollTo(0, 0); }; addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  useEffect(() => {
    if (!local) return;
    // Links to files have no server behind them here.
    const f = (e: MouseEvent) => { const a = (e.target as Element).closest?.<HTMLAnchorElement>('a[href^="/api/"]'); if (a) { e.preventDefault(); void act("Getting the file", () => download(a.getAttribute("href")!)); } };
    document.addEventListener("click", f); return () => document.removeEventListener("click", f);
  }, []);
  useEffect(() => { if (say && !say.bad) { const t = setTimeout(() => setSay(null), 4000); return () => clearTimeout(t); } }, [say]);
  const act: Ctx["act"] = async (what, f, done) => {
    setBusy(what);
    try { const w = await f(); if (w) setWork(w); if (done) setSay({ text: done, bad: false }); return true; }
    catch (e) { if (e instanceof ApiError && e.status === 401) setUser(null); setSay({ text: (e as Error).message, bad: true }); return false; }
    finally { setBusy(""); }
  };
  const go = (view: string, id = "") => { location.hash = `#/${view}${id ? `/${encodeURIComponent(id)}` : ""}`; };
  const toast = <>{busy && <div className="load" />}{busy && !say && <div className="toast" role="status">{busy}</div>}{say && <div className={`toast ${say.bad ? "bad" : ""}`} role={say.bad ? "alert" : "status"}><span>{say.text}</span><button onClick={() => setSay(null)} aria-label="Close"><Icon name="x" size={16} /></button></div>}</>;
  if (!known) return <div className="load" />;
  if (!user || !work) return <>{toast}<Gate first={first} busy={!!busy} enter={(name, password) => act("Signing in", async () => { await call("POST", first ? "first" : "sign-in", { name, password }); await enter(); })} /></>;
  const review = user.role === "Reviewer", edit = review || user.role === "Preparer", failed = work.ready ? work.checks.filter((c) => c.status === "fail").length : 0;
  const list = Object.keys(VIEWS).filter((v) => (v !== "admin" || review) && (work.ready || FREE.includes(v)) && (v !== "own" || (edit && !local)));
  const view = list.includes(at.view) ? at.view : "month";
  const ctx: Ctx = { work, busy, act, go, id: at.id, edit, review };
  const book = work.made?.find((m) => m.kind === "workbook");
  const excel = () => act("Making the Excel file", async () => {
    const w = book ? work : await call<Work>("POST", "make/workbook");
    await download(`/api/files/${encodeURIComponent(w.made.find((m) => m.kind === "workbook")!.files[0].name)}`);
    return w;
  }, "The Excel file is in your downloads");
  const letters = user.name.split(" ").map((x) => x[0]).slice(0, 2).join("").toUpperCase();
  return <div className="shell"><nav className="nav" aria-label="Screens"><div><span className="logo gradient" aria-hidden="true">BA</span><div><h1>Budget Vs Actual</h1><p>CIIE Initiatives</p></div></div>
    {list.map((v) => <button key={v} className={`go tone-${HUES[Object.keys(VIEWS).indexOf(v) % HUES.length]} ${v === view ? "on" : ""}`} aria-current={v === view ? "page" : undefined} onClick={() => go(v)}><Icon name={VIEWS[v][1]} />{VIEWS[v][0]}{v === "entries" && work.waiting > 0 && <b>{work.waiting}</b>}{v === "checks" && failed > 0 && <b>{failed}</b>}</button>)}
    <div className="out">{local ? <button className="go tone-teal" onClick={() => act("Making the backup", backup, "The backup is in your downloads")}><Icon name="down" />Save a backup</button> : <button className="go tone-rose" onClick={() => act("Signing out", async () => { await call("POST", "sign-out"); setUser(null); setWork(null); })}><Icon name="out" />Sign out</button>}</div></nav>
    <div style={{ minWidth: 0 }}><header className="bar"><i className="rainbow" aria-hidden="true" /><div><span><b>{work.as_on ? `As on ${day(work.as_on)}` : "No month yet"}</b></span>{work.ready && <span className={`pill ${failed ? "fail" : "pass"}`}><Icon name={failed ? "warn" : "check"} size={14} />{failed ? `${failed} to fix in Checks` : "All checks tie"}</span>}<span className="grow" />
      {work.ready && (edit || book) && <button className="main" disabled={!!busy || failed > 0} title={failed ? "The checks must tie first" : "The full MIS workbook as on this date"} onClick={excel}><Icon name="down" size={16} />Export to Excel</button>}
      <button className="icon" onClick={flip} title={l.dark ? "Light colours" : "Dark colours"} aria-label={l.dark ? "Light colours" : "Dark colours"}><Icon name="moon" size={16} /></button><span style={{ textAlign: "right" }}>{user.name}<small>{user.role}</small></span><span className="logo round gradient" aria-hidden="true">{letters}</span></div></header>
      <main key={view + at.id}>{VIEWS[view][2](ctx)}</main></div>{toast}</div>;
}

const POINTS: [string, string, string][] = [["up", "blue", "Drop the GL dumps and see the month in seconds"], ["list", "amber", "Unclear entries come up with all options beside them"], ["check", "green", "Every total ties to the GL and the books"], ["mail", "rose", "Workbook, decks and project packs from one place"]];
const Welcome = () => <section className="left gradient"><span className="logo gradient" aria-hidden="true">BA</span><h1>Budget Vs Actual</h1><p>The monthly MIS of CIIE Initiatives, from the ERPNext GL to the last email.</p>{POINTS.map(([i, h, t]) => <div className={`feature tone-${h}`} key={t}><span><Icon name={i} size={20} /></span>{t}</div>)}</section>;
function Gate({ first, busy, enter }: { first: boolean; busy: boolean; enter: (n: string, p: string) => void }) {
  const [name, setName] = useState(""), [password, setPassword] = useState("");
  return <div className="gate"><Welcome /><div className="right"><form onSubmit={(e) => { e.preventDefault(); enter(name, password); }}><div><h2>{first ? "Start here" : "Sign in"}</h2><p className="soft">{first ? "Make the first user. This person is the Reviewer and can add the others." : "Use the name and password given to you."}</p></div>
    <label className="f">Your name<input autoFocus autoComplete="username" value={name} onChange={(e) => setName(e.target.value)} /></label><label className="f">{first ? "Password, 10 letters or more" : "Password"}<input type="password" autoComplete={first ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
    <button className="main" disabled={busy || !name.trim() || (first ? password.length < 10 : !password)}>{first ? "Start" : "Sign in"}</button></form></div></div>;
}

function Alone() {
  const l = useLook();
  return <><i className="rainbow" aria-hidden="true" /><main><div className="row" style={{ marginBottom: 12 }}><b>Budget Vs Actual, as on {day(inside!.as_on)}</b><span className="grow" /><button className="icon" onClick={flip} aria-label={l.dark ? "Light colours" : "Dark colours"}><Icon name="moon" /></button></div><Dashboard f={inside!} /></main></>;
}
const backup = async () => keep(await inTab<Uint8Array>("backup"), `Budget Vs Actual backup ${new Date().toISOString().slice(0, 10)}.zip`);

/** First screen on GitHub Pages: starts Python, then asks once for the project setup. */
function InTab() {
  const [step, setStep] = useState<"start" | "setup" | "app">("start"), [say, setSay] = useState("Starting the app"), [error, setError] = useState(""), [name, setName] = useState(""), [file, setFile] = useState<File | null>(null), [busy, setBusy] = useState(false);
  useEffect(() => { inTab<boolean>("start", {}, setSay).then((ready) => setStep(ready ? "app" : "setup")).catch((e) => setError(e.message)); }, []);
  if (step === "app") return <App />;
  const load = async () => { setBusy(true); setError(""); try { await inTab("setup", { name, body: await file!.arrayBuffer() }); setStep("app"); } catch (e) { setError((e as Error).message); } setBusy(false); };
  return <div className="gate"><Welcome /><div className="right"><form onSubmit={(e) => { e.preventDefault(); void load(); }}><div><h2>{step === "start" ? "Opening" : "Start here"}</h2><p className="soft">{step === "start" ? "The first time takes about a minute, since the app comes to this computer. After that it is quicker." : "Choose the project setup once. It is the file bva-app ready to run.zip, Project setup.zip or a backup from this app."}</p></div>
    {step === "start" ? !error && <p role="status"><b>{say}</b></p> : <><label className="f">Your name, shown beside your decisions<input autoFocus value={name} onChange={(e) => setName(e.target.value)} /></label><label className="f">Project setup<input type="file" accept=".zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <button className="main" disabled={busy || !file || name.trim().length < 2}>{busy ? "Reading the setup" : "Start"}</button></>}
    {error && <p className="error" role="alert">{error}</p>}
    <p className="soft">Your files are read inside this browser and stay on this computer. Nothing is uploaded. Use it only on your own work computer.</p></form></div></div>;
}
createRoot(document.getElementById("root")!).render(inside ? <Alone /> : local ? <InTab /> : <App />);
