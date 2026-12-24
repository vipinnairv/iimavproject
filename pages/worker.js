// Runs the Python of the app inside this browser tab. Every file it needs comes from this same site.
import { loadPyodide } from "./py/pyodide.mjs";

let py, local;
const at = (now, upto) => postMessage({ at: now, upto });
// Counts the bytes of the files as they come in, for the loading bar. Downloading takes it to 70%.
function count(total) {
  const plain = self.fetch.bind(self);
  let got = 0, last = 0;
  self.fetch = async (...x) => {
    const r = await plain(...x);
    if (!r.ok || !r.body) return r;
    const body = r.body.pipeThrough(new TransformStream({ transform(part, out) {
      got += part.byteLength;
      const now = Math.min(70, (got / total) * 70);
      if (now - last >= 0.5) at((last = now), Math.min(70, now + 2));
      out.enqueue(part);
    } }));
    return new Response(body, { status: r.status, headers: r.headers });
  };
  return () => { self.fetch = plain; };
}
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
    const done = count(parts.size);
    py = await loadPyodide({ indexURL: new URL("py/", import.meta.url).href });
    await py.loadPackage(parts.packages, { messageCallback: () => {} });
    const r = await fetch(new URL(parts.app, import.meta.url));
    if (!r.ok) throw new Error("A part of the app could not be fetched. Please refresh the page");
    py.FS.mkdirTree("/app");
    const zip = await r.arrayBuffer();
    done();
    at(72, 78);
    py.unpackArchive(zip, "zip", { extractDir: "/app" });
    py.FS.mkdirTree("/data");
    py.FS.mount(py.FS.filesystems.IDBFS, {}, "/data");
    await sync(true);
    at(80, 97);
    navigator.storage?.persist?.();
    py.runPython("import sys; sys.path[:0] = ['/app', '/app/libs']");
    local = py.runPython("from api.browser import Local; Local()");
    await sync(false);
    at(97, 99);
    return true;
  },
  async setup({ body }) {
    call(() => local.setup(bytes(body)));
    await sync(false);
    return true;
  },
  async rename({ name }) { call(() => local.rename(name)); await sync(false); return true; },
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
