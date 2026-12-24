// Runs the Python of the app inside this browser tab. Every file it needs comes from this same site.
import { loadPyodide } from "./py/pyodide.mjs";

let py, local;
const say = (text) => postMessage({ say: text });
const sync = (load) => new Promise((ok, bad) => py.FS.syncfs(load, (e) => (e ? bad(e) : ok())));

// Two tabs would write over each other, so only one tab may hold the app.
const only = () => new Promise((ok) => {
  if (!navigator.locks) return ok(true);
  navigator.locks.request("bva-app", { ifAvailable: true }, (lock) => { ok(!!lock); return lock ? new Promise(() => {}) : undefined; });
});

const OPS = {
  async start() {
    for (let n = 0; !(await only()); n++) {
      if (n > 5) throw new Error("The app is open in another tab. Please use that one, or close it and refresh this page");
      await new Promise((ok) => setTimeout(ok, 500));
    }
    const parts = await (await fetch(new URL("parts.json", import.meta.url), { cache: "no-cache" })).json();
    say("Step 1 of 3. Getting Python");
    py = await loadPyodide({ indexURL: new URL("py/", import.meta.url).href });
    say("Step 2 of 3. Getting the Excel and PowerPoint tools");
    await py.loadPackage(parts.packages, { messageCallback: () => {} });
    say("Step 3 of 3. Opening the app");
    const r = await fetch(new URL(parts.app, import.meta.url));
    if (!r.ok) throw new Error("A part of the app could not be fetched. Please refresh the page");
    py.FS.mkdirTree("/app");
    py.unpackArchive(await r.arrayBuffer(), "zip", { extractDir: "/app" });
    py.FS.mkdirTree("/data");
    py.FS.mount(py.FS.filesystems.IDBFS, {}, "/data");
    await sync(true);
    navigator.storage?.persist?.();
    py.runPython("import sys; sys.path[:0] = ['/app', '/app/libs']");
    local = py.runPython("from api.browser import Local; Local()");
    return local.ready;
  },
  async setup({ name, body }) {
    call(() => local.setup(bytes(body), name));
    await sync(false);
    return true;
  },
  backup: async () => out(call(() => local.backup())),
  async clear() { local.clear(); await sync(false); return true; },
  async ask({ method, path, kind, body }) {
    const r = await local.ask(method, path, kind, bytes(body));
    const [status, type, name] = [r.get(0), r.get(1), r.get(2)];
    const data = out(r.get(3));
    r.destroy();
    if (method !== "GET") await sync(false);
    return { status, type, name, body: data };
  },
};
const bytes = (b) => { const p = py.toPy(new Uint8Array(b)); const x = p.tobytes(); p.destroy(); return x; };
const out = (p) => { if (p instanceof Uint8Array) return p; const x = p.toJs(); p.destroy(); return x; };
// Shows the last line of a Python error, without the long trace.
const call = (f) => { try { return f(); } catch (e) { throw new Error(String(e.message).trim().split("\n").pop().replace(/^[\w.]*(Error|Exception): /, "")); } };

let turn = Promise.resolve(); // one request at a time, as Python here has one thread
onmessage = ({ data }) => {
  turn = turn.then(async () => {
    try { postMessage({ id: data.id, ok: await OPS[data.op](data) }); }
    catch (e) { console.error(e); postMessage({ id: data.id, error: String(e.message ?? e).trim().split("\n").pop() }); }
  });
};
