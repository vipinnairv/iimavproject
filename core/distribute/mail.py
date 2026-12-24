"""Emails to management and project managers (ARCHITECTURE.md section 14).

Nothing goes out from here by itself. The user sees every draft first and then asks for it to be sent.
The password is only handed over for the moment of sending. It is never saved or logged.
"""
import json
import mimetypes
import os
import re
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import AfterValidator, Field

from core.config.schema import Config, Row
from core.distribute import microsoft
from core.insights.metrics import Insights
from core.insights.narrative import Notes, management_email, project_email

MANAGEMENT = "management"
MOST = 20 * 1024 * 1024  # most mail servers stop at 25 MB, and the encoding adds a third
SENT, TRIED, FAILED, TRIAL = "sent", "trying", "failed", "trial"


class MailError(ValueError):
    """Shown to the user as it is."""


def _address(v: str) -> str:
    v = v.strip()
    if not re.fullmatch(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}", v):
        raise ValueError(f"{v or 'An empty line'} is not an email address")
    return v


Address = Annotated[str, AfterValidator(_address)]


class Contact(Row):
    to: list[Address] = []
    cc: list[Address] = []


def _id(v: str) -> str:
    v = v.strip()
    if v and not re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", v):
        raise ValueError("The IDs from IT look like 12345678-1234-1234-1234-123456789012")
    return v


class MailSettings(Row):
    way: Literal["smtp", "microsoft"] = "smtp"
    tenant: Annotated[str, AfterValidator(_id)] = ""  # Directory ID of the organisation in Microsoft 365
    client: Annotated[str, AfterValidator(_id)] = ""  # Application ID that IT gives
    host: str = ""
    port: Annotated[int, Field(gt=0, lt=65536)] = 587
    security: Literal["starttls", "ssl", "none"] = "starttls"
    sender: Address | None = None
    user: str = ""  # sign in name, the sender when empty
    management: Contact = Contact()
    projects: dict[str, Contact] = {}


def load_settings(path: Path, config: Config) -> MailSettings:
    s = MailSettings(**(yaml.safe_load(path.read_text(encoding="utf-8")) or {})) if path.exists() else MailSettings()
    for p in config.projects:
        if p.active and p.manager_email and p.code not in s.projects:
            s.projects[p.code] = Contact(to=[p.manager_email])
    return s


def save_settings(path: Path, s: MailSettings) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_text(yaml.safe_dump(s.model_dump(mode="json"), sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.replace(new, path)


@dataclass
class Draft:
    key: str  # management or a project code
    name: str
    to: list[str]
    cc: list[str]
    subject: str
    body: str
    files: dict[str, bytes] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return sum(map(len, self.files.values()))

    def problems(self) -> list[str]:
        out = [] if self.to else ["No address in To"]
        if not self.files:
            out.append("No file is attached")
        if self.size > MOST:
            out.append(f"The files come to {self.size / 1048576:.0f} MB, above the limit of 20 MB")
        return out


def make_drafts(i: Insights, notes: Notes, s: MailSettings, workbook: dict[str, bytes], deck: dict[str, bytes],
                packs: dict[str, dict[str, bytes]]) -> list[Draft]:
    """Management gets the workbook and the deck. Each project manager gets only the pack of that project."""
    def draft(key, name, contact, text, files):
        first, body = text.split("\n\n", 1)
        return Draft(key, name, list(contact.to), list(contact.cc), first.removeprefix("Subject: "), body, files)
    out = [draft(MANAGEMENT, "Management", s.management, management_email(i, notes), workbook | deck)]
    for r in i.projects.itertuples():
        files = {n: d for n, d in packs[r.name].items() if n.endswith((".pptx", ".xlsx"))}
        out.append(draft(r.project, r.name, s.projects.get(r.project, Contact()), project_email(i, notes, r.project), files))
    return out


def outsiders(d: Draft, s: MailSettings) -> list[str]:
    """Addresses that are not of the sender's own domain, so a wrong one is seen before sending."""
    home = (s.sender or "@").split("@")[1].lower()
    return [a for a in [*d.to, *d.cc] if a.split("@")[1].lower() != home]


def message(d: Draft, sender: str | None, trial_to: str | None = None) -> EmailMessage:
    m = EmailMessage()
    if sender:
        m["From"] = sender
    m["To"] = trial_to or ", ".join(d.to)
    if d.cc and not trial_to:
        m["Cc"] = ", ".join(d.cc)
    m["Subject"] = f"Trial: {d.subject}" if trial_to else d.subject
    m["Date"] = formatdate(localtime=True)
    body = d.body
    if trial_to:
        body = f"This is a trial. The real email goes to {', '.join(d.to) or 'nobody yet'}" + (f", with a copy to {', '.join(d.cc)}" if d.cc else "") + f".\n\n{body}"
    m.set_content(body)
    for name, data in d.files.items():
        kind = (mimetypes.guess_type(name)[0] or "application/octet-stream").split("/")
        m.add_attachment(data, maintype=kind[0], subtype=kind[1], filename=name)
    return m


def eml(d: Draft, sender: str | None) -> bytes:
    """A draft that Outlook opens ready to send, for when the app cannot reach the mail server."""
    m = message(d, sender)
    m["X-Unsent"] = "1"
    return m.as_bytes()


def _open(s: MailSettings, password: str):
    local = s.host in ("localhost", "127.0.0.1", "::1")
    if s.security == "none" and not local:
        raise MailError("The mail server must use STARTTLS or SSL")
    safe = ssl.create_default_context()
    server = None
    try:
        server = smtplib.SMTP_SSL(s.host, s.port, timeout=30, context=safe) if s.security == "ssl" else smtplib.SMTP(s.host, s.port, timeout=30)
        if s.security == "starttls":
            server.starttls(context=safe)
        if password:
            server.login(s.user or s.sender, password)
        return server
    except smtplib.SMTPAuthenticationError as e:
        why = ("The mail server did not accept the sign in. Gmail and Google Workspace need an app password. "
               "Microsoft 365 may have sign in by password switched off, which only IT can change")
    except (smtplib.SMTPException, OSError) as e:
        why = f"The mail server {s.host}:{s.port} could not be used: {str(e)[:200]}"
    if server is not None:
        server.close()
    raise MailError(why)


def send(s: MailSettings, password: str, drafts: list[Draft], log: Callable[[dict], None], trial_to: str | None = None,
         account: microsoft.Account | None = None) -> list[dict]:
    """One result per draft. No email is tried twice, so nobody gets it twice when the answer of the server is lost."""
    graph = s.way == "microsoft"
    if graph:
        if not account or not account.live:
            raise MailError("Please sign in to Microsoft first")
        if not s.sender or s.sender.lower() not in account.names:
            raise MailError(f"You are signed in to Microsoft as {account.mail}, and the sender is {s.sender or 'empty'}. They must be the same")
    elif not s.host or not s.sender:
        raise MailError("Fill the mail server and the sender first")
    if trial_to:
        trial_to = _address(trial_to)
    for d in drafts:
        if bad := [p for p in d.problems() if not (trial_to and p.startswith("No address"))]:
            raise MailError(f"{d.name}: {'. '.join(bad)}")
        if graph and len(message(d, s.sender, trial_to).as_bytes()) * 4 / 3 > microsoft.MOST:
            raise MailError(f"{d.name}: the files are too large to go through Microsoft. Use the Outlook drafts for this one")
    server, out = None if graph else _open(s, password), []
    try:
        for d in drafts:
            m = message(d, s.sender, trial_to)
            m["Message-ID"] = make_msgid(domain=s.sender.split("@")[1])
            row = dict(key=d.key, name=d.name, to=[trial_to] if trial_to else d.to, cc=[] if trial_to else d.cc, subject=m["Subject"],
                       files=list(d.files), message_id=m["Message-ID"], trial=bool(trial_to))
            log(row | dict(status=TRIED, detail=""))
            try:
                refused = {}
                if graph:
                    microsoft.post(account, m.as_bytes())
                else:
                    server = server or _open(s, password)
                    refused = server.send_message(m)
                row |= dict(status=SENT, detail=f"Not taken by the server: {', '.join(refused)}" if refused else "")
            except microsoft.MicrosoftError as e:
                row |= dict(status=TRIED, detail=f"Look in the Sent folder. {e}") if e.unsure else dict(status=FAILED, detail=str(e))
            except MailError as e:
                row |= dict(status=FAILED, detail=str(e))
            except smtplib.SMTPRecipientsRefused as e:
                row |= dict(status=FAILED, detail=f"The server refused {', '.join(e.recipients)}")
                server.rset()
            except (smtplib.SMTPServerDisconnected, OSError) as e:
                # The email may or may not have gone. It is for the user to look in the Sent folder.
                row |= dict(status=TRIED, detail=f"The connection was lost, so look in the Sent folder: {str(e)[:150]}")
                server = None
            except smtplib.SMTPException as e:
                row |= dict(status=FAILED, detail=str(e)[:200])
            log(row)
            out.append(row)
    finally:
        if server is not None:
            try:
                server.quit()
            except (smtplib.SMTPException, OSError):
                server.close()
    return out


def logger(folder: Path, who: str) -> Callable[[dict], None]:
    """Adds to the sent log of a saved run. Rows are only added."""
    def add(row: dict) -> None:
        with open(folder / "sent_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(at=datetime.now().isoformat(timespec="seconds"), by=who) | row, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
    return add


def read_log(root: Path, as_on: date) -> list[dict]:
    """Last word on every email of this as on date, newest first."""
    last = {}
    for p in sorted((root / str(as_on)).glob("*/sent_log.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            last[r["message_id"]] = r
    return sorted(last.values(), key=lambda r: r["at"], reverse=True)
