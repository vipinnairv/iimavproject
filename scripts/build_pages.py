"""Builds the copy of the app that runs inside a browser tab, for GitHub Pages.

    uv run python -m scripts.build_pages <folder of the npm package pyodide>

Python for the browser comes from the npm package. The other packages come from the Pyodide site and PyPI, and each
is checked against its sha256. They are kept in pages/, so the page calls no other site. No project data goes in.
"""
import hashlib
import io
import json
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "pages"
PARTS = ["pandas", "pyarrow", "lxml", "pyyaml", "pydantic", "fastapi", "pillow", "tzdata"]
PURE = ["openpyxl", "et-xmlfile", "xlsxwriter", "python-pptx", "python-multipart"]  # versions as in uv.lock
CORE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]


def get(url: str, sha: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != sha:
        raise SystemExit(f"{url} is not the file it should be")
    return data


def main(pyodide: Path) -> None:
    py = OUT / "py"
    py.mkdir(parents=True, exist_ok=True)
    for name in CORE:
        shutil.copy(pyodide / name, py)
    version = json.loads((pyodide / "package.json").read_text())["version"]
    known = json.loads((pyodide / "pyodide-lock.json").read_text())["packages"]
    need, todo = set(), list(PARTS)
    while todo:
        n = todo.pop().lower().replace("_", "-")
        if n not in need:
            need.add(n)
            todo += known[n]["depends"]
    names = {known[n]["file_name"] for n in need}
    for n in sorted(need):
        p = known[n]
        path = py / p["file_name"]
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != p["sha256"]:
            path.write_bytes(get(f"https://cdn.jsdelivr.net/pyodide/v{version}/full/{p['file_name']}", p["sha256"]))
    for old in py.glob("*.whl"):
        if old.name not in names:
            old.unlink()

    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name: str, data: bytes) -> None:
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
        for f in sorted([*ROOT.glob("api/**/*.py"), *ROOT.glob("core/**/*.py"), *(p for p in ROOT.glob("web/dist/**/*") if p.is_file())]):
            put(f.relative_to(ROOT).as_posix(), f.read_bytes())
        put("config_seed/rules.yaml", (ROOT / "config_seed/rules.yaml").read_bytes())  # the rules only, never the project files
        for n in PURE:
            part = re.search(rf'name = "{n}"\n.*?(?=\n\[\[package\]\]|\Z)', lock, re.S)[0]
            url, sha = re.search(r'url = "([^"]+-none-any\.whl)", hash = "sha256:([0-9a-f]+)"', part).groups()
            with zipfile.ZipFile(io.BytesIO(get(url, sha))) as w:
                for i in w.infolist():
                    if not i.is_dir():
                        put(f"libs/{i.filename}", w.read(i))
    data = box.getvalue()
    name = f"app-{hashlib.sha256(data).hexdigest()[:12]}.zip"
    for old in OUT.glob("app-*.zip"):
        old.unlink()
    (OUT / name).write_bytes(data)
    size = len(data) + sum((py / n).stat().st_size for n in [*names, *CORE] if not n.endswith(".mjs"))  # for the loading bar
    (OUT / "parts.json").write_text(json.dumps(dict(packages=PARTS, app=name, size=size)), encoding="utf-8")

    shutil.rmtree(OUT / "assets", ignore_errors=True)
    shutil.copytree(ROOT / "web/dist/assets", OUT / "assets")
    page = (ROOT / "web/dist/index.html").read_text(encoding="utf-8").replace("./assets/", "./pages/assets/")
    rule = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'")
    head = f'<meta http-equiv="Content-Security-Policy" content="{rule}" />\n    <meta name="bva-mode" content="browser" />\n    <meta name="robots" content="noindex" />\n    <title>'
    (ROOT / "index.html").write_text(page.replace("<title>", head, 1), encoding="utf-8")
    (ROOT / ".nojekyll").touch()
    print(f"{sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file()) / 1e6:.1f} MB in pages/")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
