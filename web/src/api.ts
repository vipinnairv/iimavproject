export type Project = { project: string; name: string; entity: string; budget: number; actual: number; balance: number; used: number; funds: number;
  fund_balance: number; books: number; unreconciled: number; burn: number; expected: number; unspent: number; interest: number };
export type Head = { project: string; head_code: string; head: string; entity: string; category: string | null; budget: number; actual: number; balance: number;
  used: number; burn: number; expected: number; unspent: number; computed: boolean };
export type Flag = { project: string; name: string; head_code: string; head: string; kind: string; amount: number; budget: number; actual: number; used: number;
  burn: number; expected: number; latest: number; earlier: number };
export type GapHead = { head_code: string; head: string; balance: number; planned: number; rate: number; gap: number; after: number; months: number[]; remark: string };
export type Gap = { project: string; name: string; budget: number; actual: number; rate: number; planned: number | null; gap: number | null; unspent: number | null;
  months: string[]; heads: GapHead[]; taken_by: string | null; taken_at: string | null };
export type Notes = { management: string[]; projects: Record<string, string[]>; open_points: string[]; by_llm: boolean; message: string };
export type Figures = { as_on: string; fy: string; months: string[]; total: Record<string, number>;
  pace: { elapsed: number; left: number; used: string[]; ahead: string[] }; projects: Project[]; heads: Head[]; monthly: [string, string, number, number][];
  interest: [string, number, number][]; flags: Flag[]; flag_labels: Record<string, string>;
  startups: { project: string; name: string; startups: number; sanctioned: number; paid: number; paid_in_fy: number; pending: number }[]; gaps: Gap[]; notes: Notes };
export type Check = { id: string; title: string; status: "pass" | "fail" | "accepted" | "note"; detail: string;
  table: { columns: string[]; rows: (string | number | null)[][]; count: number } | null };
export type Reco = { project: string; funds: [string, number, number][]; actual: number; books: number; items: [string, number, string][]; available: number;
  balance: number; difference: number; unreconciled: number };
export type User = { name: string; role: string };
export type InFile = { name: string; sha: string; kind: "gl" | "tb"; entity: string; rows: number; first: string | null; last: string | null };
export type Made = { kind: string; files: { name: string; size: number }[]; say: string[] };
export type Work = { user: User; files: InFile[]; as_on: string | null; ready: boolean; error: string; projects: number; new_cost_centres: number; suggest: string | null; stamp: string; figures: Figures; made: Made[]; saved: boolean;
  checks: Check[]; waiting: number; doubts: string[]; previous: string | null; recos: Reco[];
  actions: { code: string; label: string; project: boolean; head: boolean }[]; llm: boolean };
export type Entry = { key: string; date: string; voucher: string; type: string; account: string; cost_centre: string; party: string; remarks: string; net: number;
  entity: string; status: string; action: string | null; project: string | null; project_name: string | null; head: string | null; head_name: string | null; why: string;
  hint_action: string | null; hint_project: string | null; hint_head: string | null };
export type Entries = { count: number; total: number; rows: Entry[]; page: number; size: number };

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  let r: Response;
  try {
    r = local ? await tab(method, `/api/${path}`, body) : await fetch(`/api/${path}`, { method, headers: { "x-bva": "1", ...(body && !form ? { "Content-Type": "application/json" } : {}) },
      body: form ? body : body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError("The app is not answering. Check that it is still running", 0);
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(typeof data?.detail === "string" ? data.detail : `The app could not do this (${r.status})`, r.status);
  return data as T;
}

/** True on GitHub Pages, where Python runs in a worker of this tab and no file leaves the computer. */
export const local = !!document.querySelector('meta[name="bva-mode"][content="browser"]');
type Answer = { status: number; type: string; name: string; body: Uint8Array };
const waiting = new Map<number, [(x: any) => void, (e: Error) => void]>();
let worker: Worker | null = null, count = 0, told: (now: number, upto: number) => void = () => {};
export function inTab<T>(op: string, x: object = {}, tell?: (now: number, upto: number) => void): Promise<T> {
  if (tell) told = tell;
  if (!worker) {
    worker = new Worker(new URL("pages/worker.js", document.baseURI), { type: "module" });
    worker.onmessage = ({ data }) => { if (data.at !== undefined) return told(data.at, data.upto); const w = waiting.get(data.id); waiting.delete(data.id); if (data.error) w?.[1](new Error(data.error)); else w?.[0](data.ok); };
    worker.onerror = () => { waiting.forEach((w) => w[1](new Error("The app could not start in this browser. Please use the latest Chrome or Edge"))); waiting.clear(); };
  }
  return new Promise((ok, bad) => { waiting.set(++count, [ok, bad]); worker!.postMessage({ id: count, op, ...x }); });
}
async function tab(method: string, path: string, body?: unknown): Promise<Response> {
  const q = new Response(body instanceof FormData ? body : body === undefined ? null : JSON.stringify(body));
  const a = await inTab<Answer>("ask", { method, path, kind: body instanceof FormData ? q.headers.get("content-type") : body === undefined ? "" : "application/json", body: await q.arrayBuffer() });
  return new Response(a.body as BlobPart, { status: a.status, headers: { "content-type": a.type, "content-disposition": a.name } });
}
const put = (href: string, name: string) => { const a = document.createElement("a"); a.href = href; a.download = name; document.body.append(a); a.click(); a.remove(); };
export const keep = (data: Uint8Array, name: string, type = "application/zip") => { const u = URL.createObjectURL(new Blob([data as BlobPart], { type })); put(u, name); setTimeout(() => URL.revokeObjectURL(u), 60000); };
/** Downloads a file of the app. */
export async function download(path: string) {
  if (!local) return put(path, "");
  const r = await tab("GET", path);
  if (!r.ok) throw new ApiError((await r.json().catch(() => null))?.detail ?? "The file could not be made", r.status);
  keep(new Uint8Array(await r.arrayBuffer()), /filename="([^"]+)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? "file", r.headers.get("content-type") ?? "");
}

export const files = (list: Iterable<File>) => {
  const f = new FormData();
  for (const x of list) f.append("files", x);
  return f;
};

/** Set when the page is the single file dashboard, which has the figures inside it and no app behind it. */
export const inside: Figures | null = (() => {
  const t = document.getElementById("figures")?.textContent;
  return t ? JSON.parse(t) : null;
})();
