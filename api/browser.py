"""The app inside a browser tab, for GitHub Pages. Python runs on the user's computer and no file leaves it.

pages/worker.js starts Python and calls the functions here. The routes, rules and figures are the same as on a server.
"""
import io
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

import anyio.to_thread

from api.accounts import REVIEWER
from api.main import COOKIE, create_app
from core.config.loader import SEED, load_config

DATA = Path("/data")
CONFIG_ENDS = (".yaml", ".csv")


async def _here(call, *args, **_):
    """A browser tab has no threads, so the work runs where it is asked."""
    return call(*args)


anyio.to_thread.run_sync = _here


class Local:
    def __init__(self, data: Path = DATA):
        self.data, self.runs, self.config = data, data / "runs", data / "config_seed"
        self.app = self.token = None
        if self.ready:
            self.start()

    @property
    def ready(self) -> bool:
        return (self.config / "projects.yaml").exists() and (self.data / "name.txt").exists()

    def start(self) -> None:
        self.app = create_app(self.runs, self.config)
        name, accounts = (self.data / "name.txt").read_text(encoding="utf-8"), self.app.state.accounts
        # The computer's own sign in guards this copy, so there is one user here and no password.
        with accounts._db() as db:
            db.execute("insert or ignore into users(name, salt, hash, role) values(?,?,?,?)", (name, b"none", b"none", REVIEWER))
        self.token = accounts.open_session(name, 24 * 365)

    def setup(self, data: bytes, name: str) -> None:
        """Takes the project setup, the ready to run zip or a backup. The new config is tested before the old one goes."""
        name = " ".join(name.split())
        if not self.ready and not 2 <= len(name) <= 60:
            raise ValueError("Give your name in 2 to 60 letters")
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ValueError("Choose a zip file") from None
        with z, tempfile.TemporaryDirectory() as tmp:
            config, runs = Path(tmp, "config_seed"), Path(tmp, "runs")
            config.mkdir()
            shutil.copy(SEED / "rules.yaml", config)
            for i in z.infolist():
                p = PurePosixPath(i.filename.replace("\\", "/"))
                if i.is_dir() or ".." in p.parts or p.is_absolute():
                    continue
                if p.parent.name == "config_seed" and p.suffix in CONFIG_ENDS:
                    (config / p.name).write_bytes(z.read(i))
                elif p.parts[0] == "runs":
                    to = Path(tmp, *p.parts)
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(z.read(i))
            if not (config / "projects.yaml").exists():
                raise ValueError("This zip has no project setup in it. Choose the ready to run zip, the project setup or a backup")
            try:
                load_config(config)
            except Exception as e:
                raise ValueError(f"The project setup could not be read: {str(e)[:300]}") from None
            self.data.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(self.config, ignore_errors=True)
            shutil.copytree(config, self.config)
            if runs.exists():
                shutil.rmtree(self.runs, ignore_errors=True)
                shutil.copytree(runs, self.runs)
        if name:
            (self.data / "name.txt").write_text(name, encoding="utf-8")
        self.start()

    def backup(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(self.data.rglob("*")):
                if p.is_file() and p.relative_to(self.data).parts[0] in ("runs", "config_seed"):
                    z.write(p, p.relative_to(self.data).as_posix())
        return out.getvalue()

    def clear(self) -> None:
        self.app = self.token = None
        for p in self.data.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()

    async def ask(self, method: str, path: str, kind: str, body: bytes) -> tuple[int, str, str, bytes]:
        """One call of the screen: status, content type, content disposition and body."""
        path, _, query = path.partition("?")
        head = [(b"host", b"localhost"), (b"x-bva", b"1"), (b"cookie", f"{COOKIE}={self.token}".encode()), (b"content-length", str(len(body)).encode())]
        if kind:
            head.append((b"content-type", kind.encode("latin-1")))
        scope = dict(type="http", asgi={"version": "3.0"}, http_version="1.1", method=method, scheme="http", path=unquote(path), raw_path=path.encode(),
                     query_string=query.encode(), root_path="", headers=head, client=("127.0.0.1", 1), server=("localhost", 80))
        sent, got, start = False, [], {}

        async def receive():
            nonlocal sent
            if sent:
                await anyio.sleep_forever()
            sent = True
            return dict(type="http.request", body=body, more_body=False)

        async def send(m):
            if m["type"] == "http.response.start":
                start.update(m)
            else:
                got.append(m.get("body", b""))
        await self.app(scope, receive, send)
        h = {k.decode().lower(): v.decode("latin-1") for k, v in start["headers"]}
        return start["status"], h.get("content-type", ""), h.get("content-disposition", ""), b"".join(got)
