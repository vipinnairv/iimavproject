"""Microsoft 365, against a stand in on this computer. No call goes to Microsoft."""
import base64
import hashlib
import json
import threading
import time
from email import message_from_bytes, policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from core.distribute import microsoft
from core.distribute.mail import FAILED, SENT, TRIED, Draft, MailError, MailSettings, send
from tests.test_api import KEY, app, people, person  # noqa: F401

ID = "12345678-1234-1234-1234-123456789012"


@pytest.fixture
def cloud(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, x):
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps(x).encode())

        def do_GET(self):
            self.reply(200, dict(mail="FA@ciie.co", userPrincipalName="fa@ciie.onmicrosoft.com"))

        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.endswith("/token"):
                s.form = {k: v[0] for k, v in parse_qs(data.decode()).items()}
                return self.reply(200, dict(access_token="the-pass", expires_in=3600))
            s.mails.append((self.headers["Authorization"], self.headers["Content-Type"], message_from_bytes(base64.b64decode(data), policy=policy.default)))
            self.reply(s.answer, dict(error=dict(message="Not allowed")))

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.mails, s.answer, s.form = [], 202, {}
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(microsoft, "LOGIN", f"http://127.0.0.1:{s.server_port}")
    monkeypatch.setattr(microsoft, "GRAPH", f"http://127.0.0.1:{s.server_port}")
    yield s
    s.shutdown()
    s.server_close()


def account(till=3600):
    return microsoft.Account({"fa@ciie.co"}, "fa@ciie.co", time.time() + till, "the-pass")


SETTINGS = MailSettings(way="microsoft", tenant=ID, client=ID, sender="fa@ciie.co")
DRAFT = Draft("P", "P", ["pm@ciie.co"], ["cc@ciie.co"], "Subject", "Body", {"a.xlsx": b"book"})


def test_email_goes_whole_through_microsoft(cloud):
    assert send(SETTINGS, "", [DRAFT], lambda r: None, account=account())[0]["status"] == SENT
    who, kind, m = cloud.mails[0]
    assert (who, kind, m["To"], m["Cc"]) == ("Bearer the-pass", "text/plain", "pm@ciie.co", "cc@ciie.co")
    assert next(m.iter_attachments()).get_content() == b"book"


@pytest.mark.parametrize("answer, status", [(403, FAILED), (401, FAILED), (429, FAILED), (503, TRIED)])
def test_refused_or_unsure_is_told_apart_and_never_repeated(cloud, answer, status):
    cloud.answer = answer
    rows = []
    send(SETTINGS, "", [DRAFT], rows.append, account=account())
    assert [r["status"] for r in rows] == [TRIED, status] and len(cloud.mails) == 1 and "the-pass" not in str(rows)


@pytest.mark.parametrize("change, who, say", [({}, None, "sign in"), ({}, account(-1), "sign in"), (dict(sender="other@ciie.co"), account(), "must be the same")])
def test_not_sent_without_the_right_sign_in(cloud, change, who, say):
    with pytest.raises(MailError, match=say):
        send(SETTINGS.model_copy(update=change), "", [DRAFT], lambda r: None, account=who)
    assert not cloud.mails


def test_large_email_is_refused_before_any_is_sent(cloud):
    big = Draft("M", "M", ["a@ciie.co"], [], "S", "B", {"a.xlsx": b"x" * 2_500_000})
    with pytest.raises(MailError, match="too large"):
        send(SETTINGS, "", [DRAFT, big], lambda r: None, account=account())
    assert not cloud.mails


def test_sign_in_from_the_app(cloud, app, people):  # noqa: F811
    boss, prep, _ = people
    assert boss.get("/api/mail/microsoft/start", follow_redirects=False).status_code == 400
    assert boss.put("/api/mail/settings", json=dict(way="microsoft", tenant="../x", client=ID)).status_code == 400
    assert boss.put("/api/mail/settings", json=SETTINGS.model_dump(mode="json")).status_code == 200
    assert prep.get("/api/mail/microsoft/start", follow_redirects=False).status_code == 403
    url = boss.get("/api/mail/microsoft/start", follow_redirects=False).headers["location"]
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    assert f"/{ID}/oauth2/v2.0/authorize" in url and "Mail.Send" in q["scope"] and q["redirect_uri"].startswith("http://localhost")

    outside = person(app)  # Microsoft sends the browser back without the cookie
    assert "too old" in outside.get("/api/mail/microsoft/back", params=dict(state="made up", code="c")).text
    back = outside.get("/api/mail/microsoft/back", params=dict(state=q["state"], code="c"))
    assert "signed in as FA@ciie.co" in back.text and "the-pass" not in back.text
    assert base64.urlsafe_b64encode(hashlib.sha256(cloud.form["code_verifier"].encode()).digest()).rstrip(b"=").decode() == q["code_challenge"]
    assert "too old" in outside.get("/api/mail/microsoft/back", params=dict(state=q["state"], code="c")).text
    assert not [p for p in app.state.work.runs.rglob("*") if p.is_file() and b"the-pass" in p.read_bytes()]


def test_refusal_text_cannot_carry_a_script(cloud, people):  # noqa: F811
    boss = people[0]
    boss.put("/api/mail/settings", json=SETTINGS.model_dump(mode="json"))
    url = boss.get("/api/mail/microsoft/start", follow_redirects=False).headers["location"]
    r = boss.get("/api/mail/microsoft/back", params=dict(state=parse_qs(urlsplit(url).query)["state"][0], error="x", error_description="<script>alert(1)</script>"))
    assert "did not allow" in r.text and "<script>" not in r.text
