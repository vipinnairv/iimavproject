import { useMemo, useState } from "react";
import type { Figures, Gap, Head, Project } from "./api";
import { axis, CATEGORIES, Chart, legend, tip, useLook } from "./chart";
import { day, inr, num, pct, rs, scaled, sum, UNIT, type Unit } from "./format";
import { Bar, Card, Icon, Many, Pick, Table, type Drill } from "./ui";

const many = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
const FLAG: Record<string, [string, string]> = { above: ["warn", "crit"], going: ["trend", "serious"], near: ["near", "warn"], spike: ["zap", "warn"], nil: ["pause", "calm"], low: ["slow", "calm"] };
const AREA = (v: number) => Math.max(0, v);

export function Dashboard({ f, onDrill, onProject }: { f: Figures; onDrill?: (d: Drill) => void; onProject?: (code: string) => void }) {
  const l = useLook();
  const [entity, setEntity] = useState("all"), [projects, setProjects] = useState<string[]>([]), [cats, setCats] = useState<string[]>([]);
  const [months, setMonths] = useState<string[]>([]), [unit, setUnit] = useState<Unit>("cr"), [split, setSplit] = useState<"category" | "entity">("category");
  const [kind, setKind] = useState("");

  const v = useMemo(() => {
    const on = new Set(months.length ? months.map((m) => f.months.indexOf(m)) : f.months.map((_, i) => i));
    const heads = f.heads.filter((h) => (entity === "all" || h.entity === entity) && (!projects.length || projects.includes(h.project)) && (!cats.length || cats.includes(h.category ?? "")));
    const by = new Map(heads.map((h) => [`${h.project}|${h.head_code}`, h]));
    const cells = f.monthly.filter(([p, h]) => by.has(`${p}|${h}`)).map(([p, h, m, x]) => ({ head: by.get(`${p}|${h}`)!, m, x }));
    const spent = new Map<Head, number>();
    for (const c of cells) if (on.has(c.m)) spent.set(c.head, (spent.get(c.head) ?? 0) + c.x);
    const shown = f.projects.filter((p) => heads.some((h) => h.project === p.project));
    const project = shown.map((p) => {
      const mine = heads.filter((h) => h.project === p.project);
      const budget = sum(mine, (h) => h.budget), actual = sum(mine, (h) => h.actual);
      return { ...p, budget, actual, spent: sum(mine, (h) => spent.get(h) ?? 0), expected: sum(mine, (h) => h.expected), used: budget ? actual / budget : 0 };
    });
    const category = [...CATEGORIES, null].map((c) => {
      const mine = heads.filter((h) => (c === null ? !CATEGORIES.includes(h.category ?? "") : h.category === c));
      return { name: c ?? "Other", key: c ?? "", budget: sum(mine, (h) => h.budget), spent: sum(mine, (h) => spent.get(h) ?? 0), n: mine.length };
    }).filter((c) => c.n);
    return { on, heads, cells, spent, project, category, budget: sum(heads, (h) => h.budget), actual: sum(heads, (h) => h.actual), period: sum([...spent.values()], (x) => x),
      expected: sum(heads, (h) => h.expected), burn: sum(heads, (h) => h.burn) };
  }, [f, entity, projects, cats, months]);

  const filtered = entity !== "all" || projects.length > 0 || cats.length > 0 || months.length > 0;
  // The list of projects stays whole when one is picked, so the next one is a click away.
  const usage = f.projects.map((p) => { const mine = f.heads.filter((h) => h.project === p.project && (entity === "all" || h.entity === entity) && (!cats.length || cats.includes(h.category ?? "")));
    const budget = sum(mine, (h) => h.budget), actual = sum(mine, (h) => h.actual); return { ...p, n: mine.length, budget, actual, used: budget ? actual / budget : 0 }; }).filter((p) => p.n).sort((a, b) => b.budget - a.budget);
  const flags = f.flags.filter((x) => v.heads.some((h) => h.project === x.project && h.head_code === x.head_code));
  const used = v.budget ? v.actual / v.budget : 0, left = v.budget - v.expected;
  const period = months.length ? months.length === 1 ? months[0] : `${months.length} months` : `till ${day(f.as_on)}`;
  const n = (x: number) => num(x, unit), u = UNIT[unit];
  const colName = v.project.length === 1 ? v.project[0].name : filtered ? "Selected projects" : "CIIE Initiatives";
  const drill = (h: Head, month?: string) => onDrill?.({ title: `${f.projects.find((p) => p.project === h.project)!.name}, ${h.head}`, project: h.project, head: h.head_code, month,
    note: h.computed ? "The amount of this head is worked out as per the overhead rule of the project. Entries booked under it are below." : undefined });

  const trend = useMemo(() => {
    const names = split === "category" ? v.category.map((c) => c.name) : ["FCRA", "Non FCRA"].filter((e) => v.heads.some((h) => h.entity === e));
    const of = (h: Head) => (split === "category" ? (CATEGORIES.includes(h.category ?? "") ? h.category! : "Other") : h.entity);
    const rows = names.map((name) => f.months.map((_, m) => sum(v.cells.filter((c) => c.m === m && of(c.head) === name), (c) => c.x)));
    const totals = f.months.map((_, m) => sum(rows, (r) => r[m]));
    return { names, rows, totals };
  }, [v, split, f]);
  const trendChart = useMemo(() => ({
    grid: { left: 4, right: 8, top: 30, bottom: 4, containLabel: true },
    xAxis: axis(l, { type: "category", data: f.months }), yAxis: axis(l, { type: "value", name: u, nameTextStyle: { color: l.soft, align: "right" }, axisLabel: { color: l.soft, formatter: (x: number) => Math.round(x * 100) / 100 } }),
    tooltip: { trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: l.dark ? "rgba(255,255,255,.05)" : "rgba(37,125,224,.07)" } },
      formatter: (ps: any[]) => { const m = ps[0].dataIndex; return tip(f.months[m], [...trend.names.map((name, i) => [split === "category" ? l.category(name) : l.entity(name), num(trend.rows[i][m], unit), name] as [string, string, string]).filter((_, i) => Math.round(trend.rows[i][m])),
        [null, num(trend.totals[m], unit), "Total"]], "Click to pick the month"); } },
    series: [...trend.names.map((name, i) => ({ name, type: "bar", stack: "a", barMaxWidth: 24, itemStyle: { color: split === "category" ? l.category(name) : l.entity(name), borderColor: l.card, borderWidth: 1, borderRadius: 3 },
      data: trend.rows[i].map((x, m) => ({ value: scaled(x, unit), itemStyle: { opacity: v.on.has(m) ? 1 : 0.25 } })) })),
      { name: "Total", type: "line", data: trend.totals.map((x) => scaled(x, unit)), symbol: "circle", symbolSize: 1, itemStyle: { color: "transparent" }, lineStyle: { width: 0 }, silent: true, tooltip: { show: false },
        label: { show: true, position: "top", color: l.ink, fontWeight: 600, formatter: (p: any) => num(trend.totals[p.dataIndex], unit) } }],
  }), [trend, l.dark, unit, v]);

  const catChart = useMemo(() => {
    const rows = [...v.category].sort((a, b) => a.budget - b.budget);
    return { rows, option: {
      grid: { left: 4, right: 110, top: 4, bottom: 4, containLabel: true }, yAxis: axis(l, { type: "category", data: rows.map((r) => r.name), axisLabel: { color: l.ink, fontSize: 12, width: 150, overflow: "break" } }),
      xAxis: axis(l, { type: "value", axisLabel: { show: false }, splitLine: { show: false } }),
      tooltip: { formatter: (p: any) => { const r = rows[p.dataIndex]; return tip(r.name, [[l.category(r.key), n(r.spent), `spent ${period}`], [l.track, n(r.budget), "budget of the year"], [null, r.budget ? pct(r.spent / r.budget) : "", "of the budget"]], "Click to filter"); } },
      series: [{ type: "bar", barWidth: 18, barGap: "-100%", itemStyle: { color: l.track, borderRadius: 4 }, data: rows.map((r) => scaled(r.budget, unit)),
        label: { show: true, position: "right", color: l.soft, formatter: (p: any) => { const r = rows[p.dataIndex]; return `${n(r.spent)} of ${n(r.budget)}`; } } },
      { type: "bar", barWidth: 18, z: 3, data: rows.map((r) => ({ value: scaled(r.spent, unit), itemStyle: { color: l.category(r.key), borderRadius: 4 } })) }],
    } };
  }, [v, l.dark, unit]);

  const tree = useMemo(() => ({
    tooltip: { formatter: (p: any) => p.data?.head ? tip(p.data.head.head, [[l.category(p.data.head.category), n(p.value * 1), "spent"], [null, n(p.data.head.budget), "budget of the year"]], `${p.data.project}, ${p.data.head.category ?? "Other"}`)
      : tip(p.name, [[null, n(p.value), "spent"]]) },
    series: [{ type: "treemap", roam: false, nodeClick: false, breadcrumb: { show: false }, width: "100%", height: "100%", top: 0, left: 0, right: 0, bottom: 0, itemStyle: { borderColor: l.card, borderWidth: 2, gapWidth: 2 },
      levels: [{ itemStyle: { borderWidth: 0, gapWidth: 6 } }, { upperLabel: { show: true, height: 26, color: l.ink, fontWeight: 600, fontSize: 12 }, itemStyle: { borderColor: l.dark ? "#1d2740" : "#eef3fc", borderWidth: 4, gapWidth: 2, borderRadius: 8 } },
        { itemStyle: { borderRadius: 4 }, label: { show: true, fontSize: 12, overflow: "truncate", formatter: (p: any) => `${p.name}\n${n(p.value)}` } }],
      data: v.project.filter((p) => p.spent > 0).map((p) => ({ name: p.name, value: p.spent, children: v.heads.filter((h) => h.project === p.project && AREA(v.spent.get(h) ?? 0) > 0)
        .map((h) => ({ name: h.head, value: v.spent.get(h), head: h, project: p.name, itemStyle: { color: l.category(h.category) }, label: { color: l.on(l.category(h.category)) } })) })) }],
  }), [v, l.dark, unit]);

  const heat = useMemo(() => {
    const ps = v.project.filter((p) => p.actual || p.spent), rows = [...ps].reverse();
    const at = rows.flatMap((p, y) => f.months.map((_, m) => [m, y, sum(v.cells.filter((c) => c.head.project === p.project && c.m === m), (c) => c.x)]));
    const top = Math.max(1, ...at.map((x) => x[2]));
    return { rows, at, option: {
      grid: { left: 4, right: 8, top: 4, bottom: 34, containLabel: true }, xAxis: axis(l, { type: "category", data: f.months, splitLine: { show: false } }), yAxis: axis(l, { type: "category", data: rows.map((p) => p.name), splitLine: { show: false }, axisLabel: { color: l.ink, width: 140, overflow: "break" } }),
      visualMap: { min: 0, max: top, orient: "horizontal", left: "center", bottom: 0, itemHeight: 140, itemWidth: 10, text: [`${n(top)} ${u}`, "0"], textStyle: { color: l.soft }, inRange: { color: l.ramp }, calculable: false },
      tooltip: { formatter: (p: any) => tip(`${rows[p.value[1]].name}, ${f.months[p.value[0]]}`, [[null, n(p.value[2]), "spent"]], onDrill ? "Click for the entries" : "") },
      series: [{ type: "heatmap", data: at, itemStyle: { borderColor: l.card, borderWidth: 2, borderRadius: 5 }, label: { show: true, fontSize: 11, formatter: (p: any) => (Math.round(p.value[2]) ? n(p.value[2]) : "") },
        emphasis: { itemStyle: { borderColor: l.ink } } }],
    } };
  }, [v, l.dark, unit]);
  // Dark cells need light words, so the label colour is set cell by cell.
  const heatOption = useMemo(() => { const top = Math.max(1, ...heat.at.map((x) => x[2]));
    return { ...heat.option, series: [{ ...heat.option.series[0], data: heat.at.map((x) => ({ value: x, label: { color: (x[2] / top > 0.5) !== l.dark ? "#ffffff" : l.dark && x[2] / top > 0.5 ? "#0b1220" : l.ink } })) }] }; }, [heat, l.dark]);

  const close = useMemo(() => {
    const rows = v.project.filter((p) => p.budget).sort((a, b) => a.expected / a.budget - b.expected / b.budget);
    return { rows, option: {
      legend: legend(l, ["Spent", "Rest of the year at this rate"]), grid: { left: 4, right: 52, top: 40, bottom: 4, containLabel: true }, yAxis: axis(l, { type: "category", data: rows.map((r) => r.name), axisLabel: { color: l.ink, width: 140, overflow: "break" } }),
      xAxis: axis(l, { type: "value", axisLabel: { color: l.soft, formatter: "{value}%" } }), 
      tooltip: { trigger: "axis", axisPointer: { type: "none" }, formatter: (ps: any[]) => { const r = rows[ps[0].dataIndex]; return tip(r.name, [[l.hue[0], n(r.actual), "spent"], [l.hue[2], n(r.expected - r.actual), "rest of the year at this rate"], [null, n(r.budget), "budget"], [null, n(r.budget - r.expected), "unspent on 31 March"]]); } },
      series: [{ name: "Spent", type: "bar", stack: "a", barWidth: 16, itemStyle: { color: l.hue[0], borderColor: l.card, borderWidth: 1, borderRadius: 4 }, data: rows.map((r) => (r.actual / r.budget) * 100),
        markLine: { symbol: "none", silent: true, lineStyle: { color: l.ink, type: "solid", width: 1.5 }, label: { formatter: "Budget", color: l.ink, position: "end" }, data: [{ xAxis: 100 }] } },
      { name: "Rest of the year at this rate", type: "bar", stack: "a", barWidth: 16, itemStyle: { color: l.hue[2], borderColor: l.card, borderWidth: 1, borderRadius: 4 }, data: rows.map((r) => ((r.expected - r.actual) / r.budget) * 100),
        label: { show: true, position: "right", color: l.ink, formatter: (p: any) => pct(rows[p.dataIndex].expected / rows[p.dataIndex].budget) } }],
    } };
  }, [v, l.dark, unit]);

  const codes = new Set(v.project.map((p) => p.project)), startups = f.startups.filter((s) => codes.has(s.project) && (s.sanctioned || s.paid));
  const earned = f.projects.filter((p) => codes.has(p.project) && Math.round(p.interest)).sort((a, b) => b.interest - a.interest);
  const most = Math.max(1, ...earned.map((p) => p.interest));
  const plans = f.gaps.filter((g) => codes.has(g.project) && g.planned !== null) as (Gap & { planned: number; gap: number; unspent: number })[];
  const kinds = Object.keys(f.flag_labels).filter((k) => flags.some((x) => x.kind === k));
  const list = kind && kinds.includes(kind) ? flags.filter((x) => x.kind === kind) : flags;
  const byProject = (c: { name: string; get: (p: Project & { spent: number }) => number }[]) => (
    <Table rows={v.project} cols={[{ name: "Project", get: (p) => p.name, by: (p) => p.name, total: "Total" }, ...c.map((x) => ({ name: `${x.name} (${u})`, get: (p: any) => n(x.get(p)), by: (p: any) => x.get(p), right: true, total: n(sum(v.project, x.get)) }))]} />);

  return (
    <div className="dash">
      <section className="hero gradient">
        <div className="orb a" /><div className="orb b" />
        <div className="big"><p>{colName} | FY {f.fy}</p><h1>{rs(v.actual)}</h1>
          <p className="say">spent till {day(f.as_on)} against a budget of {rs(v.budget)}. {pct(f.pace.elapsed)} of the year is over.</p>
          <div className="chips"><span>{many(v.project.length, "project")}</span><span>{many(v.heads.length, "budget head")}</span><span>Average of {rs(v.burn)} a month</span></div></div>
        <div className="ring" role="img" aria-label={`${pct(used)} of the budget is used`}>
          <svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="50" className="t" /><circle cx="60" cy="60" r="50" className="u" strokeDasharray={`${Math.min(1, Math.max(0, used)) * 314.16} 314.16`} />
            <line x1="60" y1="3" x2="60" y2="17" transform={`rotate(${f.pace.elapsed * 360} 60 60)`} /></svg>
          <div><b>{pct(used)}</b><small>of the budget used</small></div></div>
      </section>

      <div className="filters">
        <Pick label="Entity" value={entity} onChange={setEntity} options={[["all", "All"], ["FCRA", "FCRA"], ["Non FCRA", "Non FCRA"]]} />
        <Many label="Projects" value={projects} onChange={setProjects} options={f.projects.filter((p) => entity === "all" || p.entity === entity).map((p) => [p.project, p.name])} />
        <Many label="Categories" value={cats} onChange={setCats} options={CATEGORIES.map((c) => [c, c, l.category(c)])} />
        <Many label="Months" value={months} onChange={setMonths} options={f.months.map((m) => [m, m])} />
        {filtered && <button className="link" onClick={() => { setEntity("all"); setProjects([]); setCats([]); setMonths([]); }}>Clear filters</button>}
        <span className="grow" /><Pick label="Unit" value={unit} onChange={setUnit} options={[["cr", "Rs Cr"], ["lac", "Rs Lacs"], ["rs", "Rs"]]} />
      </div>
      {!v.heads.length && <p className="empty">No budget head matches these filters.</p>}

      <section className="tiles">
        <Tile colour="blue" icon="box" name="Budget of the year" value={n(v.budget)} unit={u} sub={many(v.heads.length, "head")} />
        <Tile colour="green" icon="check" name={months.length ? `Spent in ${period}` : "Spent till now"} value={n(v.period)} unit={u} sub={v.budget ? `${pct(v.period / v.budget)} of the budget` : "No budget"} />
        <Tile colour="violet" icon="near" name="Balance to spend" value={n(v.budget - v.actual)} unit={u} sub={`${f.pace.left} months left`} />
        <Tile colour="amber" icon="trend" name="Expected by 31 March" value={n(v.expected)} unit={u} sub={`At ${rs(v.burn)} a month`} />
        <Tile colour="teal" icon="pause" name={left < 0 ? "Above budget at this rate" : "Unspent at this rate"} value={n(Math.abs(left))} unit={u} sub={v.budget ? `${pct(Math.abs(left) / v.budget)} of the budget` : ""} />
        <Tile colour="rose" icon="warn" name="Heads to look at" value={String(new Set(flags.filter((x) => ["above", "going", "near", "spike"].includes(x.kind)).map((x) => `${x.project}|${x.head_code}`)).size)} sub={`${flags.filter((x) => x.kind === "above").length} above budget`} />
      </section>

      <div className="grid">
        <Card className="w8" title="Spending by month" sub="Click a bar to pick a month" tools={<Pick label="Split by" value={split} onChange={setSplit} options={[["category", "Category"], ["entity", "Entity"]]} />}
          table={<Table rows={f.months.map((m, i) => ({ m, i }))} cols={[{ name: "Month", get: (r) => r.m, total: "Total" }, ...trend.names.map((x, k) => ({ name: x, get: (r: { i: number }) => n(trend.rows[k][r.i]), right: true, total: n(sum(trend.rows[k], (y) => y)) })), { name: "Total", get: (r) => n(trend.totals[r.i]), right: true, total: n(sum(trend.totals, (y) => y)) }]} />}>
          <div className="key">{trend.names.map((x) => <span key={x}><i style={{ background: split === "category" ? l.category(x) : l.entity(x) }} />{x}</span>)}</div>
          <Chart height={Math.max(300, usage.length * 41 - 6)} option={trendChart} columns={f.months.length} label="Spending by month" onPick={(p) => setMonths((x) => toggle(x, f.months[p.dataIndex]))} /></Card>
        <Card className="w4" title="Budget used by project" sub={<><i className="tick" /> {pct(f.pace.elapsed)} of the year is over. Click a project to filter</>}
          table={byProject([{ name: "Budget", get: (p) => p.budget }, { name: "Spent", get: (p) => p.actual }])}>
          <div className="usage">{usage.map((p) => (
            <button key={p.project} className={projects.includes(p.project) ? "on" : ""} aria-pressed={projects.includes(p.project)} onClick={() => setProjects(toggle(projects, p.project))}>
              <span><b>{p.name}</b><small>{n(p.actual)} of {n(p.budget)}</small><em>{pct(p.used)}</em></span><Bar used={p.used} mark={f.pace.elapsed} tone={l.entity(p.entity)} /></button>))}</div>
          <div className="key"><span><i style={{ background: l.entity("FCRA") }} />FCRA</span><span><i style={{ background: l.entity("Non FCRA") }} />Non FCRA</span><span><i style={{ background: "var(--bad)" }} />Above budget</span></div></Card>

        <Card className="w6" title="Budget and spending by category" sub="Click a category to filter"
          table={<Table rows={v.category} cols={[{ name: "Category", get: (c) => c.name, total: "Total" }, { name: `Budget (${u})`, get: (c) => n(c.budget), by: (c) => c.budget, right: true, total: n(v.budget) }, { name: `Spent (${u})`, get: (c) => n(c.spent), by: (c) => c.spent, right: true, total: n(v.period) }]} />}>
          <Chart height={Math.max(180, catChart.rows.length * 38 + 16)} option={catChart.option} label="Budget and spending by category" onPick={(p) => { const c = catChart.rows[p.dataIndex].key; if (c) setCats((x) => toggle(x, c)); }} /></Card>
        <Card className="w6" title="Where each project closes on 31 March" sub={`Share of the budget, from the average of ${f.pace.used.join(", ")}. Startup tranches come in steps, so read those with care`}
          table={byProject([{ name: "Budget", get: (p) => p.budget }, { name: "Spent", get: (p) => p.actual }, { name: "Expected", get: (p) => p.expected }, { name: "Unspent", get: (p) => p.budget - p.expected }])}>
          <Chart height={Math.max(180, close.rows.length * 27 + 60)} option={close.option} label="Expected spending by 31 March" onPick={(p) => close.rows[p.dataIndex] && setProjects((x) => toggle(x, close.rows[p.dataIndex].project))} /></Card>

        <Card className="w12" title="Where the money went" sub={onDrill ? "Size shows the amount spent. Click a box for its entries" : "Size shows the amount spent"}
          table={<Table most={420} rows={v.heads} onRow={onDrill && ((h) => drill(h))} cols={[{ name: "Project", get: (h) => f.projects.find((p) => p.project === h.project)!.name, by: (h) => h.project, total: "Total" }, { name: "Head", get: (h) => h.head, by: (h) => h.head }, { name: "Category", get: (h) => h.category ?? "Other", by: (h) => h.category ?? "" },
            { name: `Budget (${u})`, get: (h) => n(h.budget), by: (h) => h.budget, right: true, total: n(v.budget) }, { name: `Spent (${u})`, get: (h) => n(v.spent.get(h) ?? 0), by: (h) => v.spent.get(h) ?? 0, right: true, total: n(v.period) }]} />}>
          <div className="key">{v.category.map((c) => <span key={c.name}><i style={{ background: l.category(c.key) }} />{c.name}</span>)}</div>
          <Chart height={430} option={tree} label="Spending by project and head" onPick={onDrill && ((p) => p.data?.head && drill(p.data.head, months.length === 1 ? months[0] : undefined))} /></Card>

        <Card className="w7" title={`Project by month (${u})`} sub={onDrill ? "Click a cell for its entries" : undefined}
          table={<Table rows={[...heat.rows].reverse()} cols={[{ name: "Project", get: (p) => p.name }, ...f.months.map((m, i) => ({ name: m, get: (p: Project) => n(sum(v.cells.filter((c) => c.head.project === p.project && c.m === i), (c) => c.x)), right: true }))]} />}>
          <Chart height={Math.max(200, heat.rows.length * 34 + 70)} option={heatOption} label="Spending by project and month" onPick={onDrill && ((p) => { const r = heat.rows[p.value[1]]; onDrill({ title: r.name, project: r.project, month: f.months[p.value[0]], note: "Computed overhead is a part of the total and has no entries of its own." }); })} /></Card>
        <Card className="w5" title="Heads to look at" sub="From the budget and the last three months">
          <div className="kinds">{kinds.map((k) => <button key={k} className={`flag ${FLAG[k][1]} ${kind === k ? "on" : ""}`} aria-pressed={kind === k} onClick={() => setKind(kind === k ? "" : k)}><Icon name={FLAG[k][0]} size={14} />{f.flag_labels[k]} <b>{flags.filter((x) => x.kind === k).length}</b></button>)}</div>
          <div className="flags">{list.map((x, i) => { const h = v.heads.find((y) => y.project === x.project && y.head_code === x.head_code)!; return (
            <button key={i} onClick={() => drill(h)} disabled={!onDrill}><span className={`dot ${FLAG[x.kind][1]}`}><Icon name={FLAG[x.kind][0]} size={15} /></span>
              <span><b>{x.head}</b><small>{x.name}. {f.flag_labels[x.kind]}</small></span><span className="amt"><b>{n(x.actual)}</b><small>of {n(x.budget)}</small></span></button>); })}
            {!list.length && <p className="none">Nothing to look at here.</p>}</div></Card>

        {plans.length > 0 && <Card className="w12" title="Plans of project managers against the present rate" sub="From today till 31 March">
          <Table rows={plans} cols={[{ name: "Project", get: (g) => g.name, total: "Total" }, { name: `Plan (${u})`, get: (g) => n(g.planned), by: (g) => g.planned, right: true, total: n(sum(plans, (g) => g.planned)) }, { name: `At the present rate (${u})`, get: (g) => n(g.rate), by: (g) => g.rate, right: true, total: n(sum(plans, (g) => g.rate)) },
            { name: `Gap (${u})`, get: (g) => n(g.gap), by: (g) => g.gap, right: true, total: n(sum(plans, (g) => g.gap)) }, { name: `Unspent as per plan (${u})`, get: (g) => n(g.unspent), by: (g) => g.unspent, right: true, total: n(sum(plans, (g) => g.unspent)) }]} /></Card>}

        {startups.length > 0 && <Card className="w7" title="Startup support" sub="Paid against sanctioned, for all years">
          <div className="starts">{startups.map((s) => <div key={s.project}><span><b>{s.name}</b><em>{s.startups > 0 && `${s.startups} startup${s.startups > 1 ? "s" : ""}`}</em></span><Bar used={s.sanctioned ? s.paid / s.sanctioned : 0} tone={l.hue[6]} />
            <small>{n(s.paid)} paid of {n(s.sanctioned)}. {n(s.paid_in_fy)} in this year, {n(s.pending)} to be paid</small></div>)}</div></Card>}
        {earned.length > 0 && <Card className="w5" title="Interest earned on FD" sub={`${n(sum(earned, (p) => p.interest))} ${u} in the year`}>
          <div className="starts">{earned.map((p) => <div key={p.project}><span><b>{p.name}</b><em>{n(p.interest)}</em></span><Bar used={Math.max(0, p.interest / most) * 0.9999} tone={l.hue[3]} /></div>)}</div></Card>}
        <Card className="w12 words" title="In words"><div>{f.notes.management.map((x, i) => <p key={i}>{x}</p>)}</div></Card>
      </div>
      {onProject && projects.length === 1 && <p className="more"><button className="main" onClick={() => onProject(projects[0])}>Open {f.projects.find((p) => p.project === projects[0])!.name}</button></p>}
      <p className="soft foot">Figures are from the GL dumps as on {day(f.as_on)}. Total Rs {inr(v.actual)}. Brackets show a credit or an amount above the budget.</p>
    </div>);
}

const Tile = ({ colour, icon, name, value, unit, sub }: { colour: string; icon: string; name: string; value: string; unit?: string; sub: string }) => (
  <div className={`tile tone-${colour}`}><span><Icon name={icon} size={20} /></span><p>{name}</p><b>{value}</b>{unit && <i>{unit}</i>}<small>{sub}</small></div>);
