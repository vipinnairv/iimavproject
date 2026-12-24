"""Users, sign in and the audit log, in one SQLite file beside the runs."""
import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

PREPARER, REVIEWER, VIEWER = "Preparer", "Reviewer", "Viewer"
ROLES = [PREPARER, REVIEWER, VIEWER]
HOURS = 12
LEAST = 10  # letters in a password

TABLES = """
create table if not exists users(name text primary key collate nocase, salt blob not null, hash blob not null, role text not null, active integer not null default 1);
create table if not exists sessions(token text primary key, name text not null, till real not null);
create table if not exists audit(id integer primary key, at text not null, who text not null, what text not null, detail text not null);
"""


class AccountError(ValueError):
    """Shown to the user as it is."""


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


class Accounts:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.misses: dict[str, tuple[int, float]] = {}
        with self._db() as db:
            db.executescript(TABLES)

    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return _Closing(db)

    def users(self) -> list[dict]:
        with self._db() as db:
            return [dict(r) for r in db.execute("select name, role, active from users order by name")]

    def add(self, name: str, password: str, role: str, first: bool = False) -> None:
        name = " ".join(name.split())
        if not 2 <= len(name) <= 60:
            raise AccountError("Give a name of 2 to 60 letters")
        if role not in ROLES:
            raise AccountError("Choose a role")
        self._good(password)
        salt = secrets.token_bytes(16)
        with self._db() as db:
            # One statement, so two people opening a new app together cannot both become the first user.
            done = db.execute(f"insert or ignore into users(name, salt, hash, role) select ?,?,?,? {'where not exists (select 1 from users)' if first else ''}",
                              (name, salt, _hash(password, salt), role))
            if not done.rowcount:
                raise AccountError("The first user is already there. Please sign in" if first else f"{name} is already there")

    @staticmethod
    def _good(password: str) -> None:
        if len(password) < LEAST:
            raise AccountError(f"The password needs {LEAST} letters or more")

    def change(self, name: str, role: str | None = None, active: bool | None = None, password: str | None = None) -> None:
        with self._db() as db:
            now = db.execute("select * from users where name=?", (name,)).fetchone()
            if not now:
                raise AccountError(f"There is no user {name}")
            role, active = role or now["role"], now["active"] if active is None else int(active)
            if role not in ROLES:
                raise AccountError("Choose a role")
            others = db.execute("select count(*) from users where role=? and active=1 and name<>?", (REVIEWER, name)).fetchone()[0]
            if not others and not (role == REVIEWER and active):
                raise AccountError("One active Reviewer must stay, or nobody can manage the app")
            db.execute("update users set role=?, active=? where name=?", (role, active, name))
            if password:
                self._good(password)
                salt = secrets.token_bytes(16)
                db.execute("update users set salt=?, hash=? where name=?", (salt, _hash(password, salt), name))
            if password or not active:
                db.execute("delete from sessions where name=? collate nocase", (name,))

    def sign_in(self, name: str, password: str) -> str:
        name = " ".join(name.split())
        n, at = self.misses.get(name.lower(), (0, 0.0))
        if n >= 5 and time.time() - at < 60:
            raise AccountError("Too many wrong tries. Please wait a minute")
        with self._db() as db:
            u = db.execute("select * from users where name=? and active=1", (name,)).fetchone()
            right = hmac.compare_digest(_hash(password, u["salt"] if u else b"0" * 16), u["hash"] if u else b"")
            if not right:
                if len(self.misses) > 1000:
                    self.misses.clear()
                self.misses[name.lower()] = (n + 1, time.time())
                raise AccountError("The name or the password is not right")
            self.misses.pop(name.lower(), None)
        return self.open_session(u["name"])

    def open_session(self, name: str, hours: float = HOURS) -> str:
        token = secrets.token_urlsafe(32)
        with self._db() as db:
            db.execute("delete from sessions where till<?", (time.time(),))
            db.execute("insert into sessions values(?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), name, time.time() + hours * 3600))
        return token

    def who(self, token: str | None) -> dict | None:
        if not token:
            return None
        with self._db() as db:
            r = db.execute("select u.name, u.role from sessions s join users u on u.name=s.name where s.token=? and s.till>? and u.active=1",
                           (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
        return dict(r) if r else None

    def sign_out(self, token: str | None) -> None:
        with self._db() as db:
            db.execute("delete from sessions where token=?", (hashlib.sha256((token or "").encode()).hexdigest(),))

    def note(self, who: str, what: str, detail: str = "") -> None:
        with self._db() as db:
            db.execute("insert into audit(at, who, what, detail) values(?,?,?,?)", (datetime.now().isoformat(timespec="seconds"), who, what, detail[:1000]))

    def audit(self, limit: int = 300) -> list[dict]:
        with self._db() as db:
            return [dict(r) for r in db.execute("select at, who, what, detail from audit order by id desc limit ?", (limit,))]


class _Closing:
    """Commits and closes. sqlite3 itself only commits, and an open file cannot be moved on Windows."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db.__enter__()

    def __exit__(self, *e):
        with closing(self.db):
            return self.db.__exit__(*e)
