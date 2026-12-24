"""Emails, against a mail server on this computer."""
import json
from email import message_from_bytes, policy

import pytest
from pydantic import ValidationError

from core.config.schema import Config
from core.distribute.mail import (FAILED, MANAGEMENT, SENT, TRIED, Contact, Draft, MailError, MailSettings, eml, load_settings, logger, make_drafts,
                                  outsiders, read_log, save_settings, send)
from core.insights.metrics import insights
from core.insights.narrative import fixed_notes
from tests.smtp_server import Server
from tests.test_engine import AS_ON, make, work


@pytest.fixture
def server():
    s = Server()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def settings(server):
    return MailSettings(host="127.0.0.1", port=server.port, security="none", sender="fa@ciie.co", management=Contact(to=["head@ciie.co"], cc=["cc@ciie.co"]),
                        projects={"P": Contact(to=["pm@ciie.co"])})


@pytest.fixture
def drafts(settings):
    _, config, result = work(("Travel - FC", 100))
    i = insights(result, config)
    packs = {n: {f"Deck {n}.pptx": n.encode(), f"Plan {n}.xlsx": b"x", "Email.txt": b"t"} for n in "PMS"}
    return make_drafts(i, fixed_notes(i, config, []), settings, {"MIS.xlsx": b"book"}, {"Deck.pptx": b"deck"}, packs)


def test_each_manager_gets_only_the_own_pack(drafts):
    files = {d.key: list(d.files) for d in drafts}
    assert files == {MANAGEMENT: ["MIS.xlsx", "Deck.pptx"], "P": ["Deck P.pptx", "Plan P.xlsx"], "M": ["Deck M.pptx", "Plan M.xlsx"], "S": ["Deck S.pptx", "Plan S.xlsx"]}
    assert all(d.subject and "Subject:" not in d.body for d in drafts)


def test_sent_with_files_and_logged_without_the_password(server, settings, drafts, tmp_path):
    folder = tmp_path / str(AS_ON) / "run"
    folder.mkdir(parents=True)
    done = send(settings, "secret-pass", drafts[:2], logger(folder, "Tester"))
    assert [r["status"] for r in done] == [SENT, SENT] and len(server.logins) == 1
    to, mail = server.mails[0]
    assert to == ["head@ciie.co", "cc@ciie.co"] and [a.get_filename() for a in mail.iter_attachments()] == ["MIS.xlsx", "Deck.pptx"]
    assert next(mail.iter_attachments()).get_content() == b"book"
    text = (folder / "sent_log.jsonl").read_text()
    assert "secret-pass" not in text and [json.loads(x)["status"] for x in text.splitlines()] == [TRIED, SENT] * 2
    assert {r["status"] for r in read_log(tmp_path, AS_ON)} == {SENT}


def test_trial_goes_only_to_the_given_address(server, settings, drafts):
    done = send(settings, "", drafts, lambda r: None, trial_to="me@ciie.co")
    assert {tuple(to) for to, _ in server.mails} == {("me@ciie.co",)} and all(r["trial"] for r in done)
    assert all(m["Cc"] is None and m["Subject"].startswith("Trial: ") for _, m in server.mails)
    assert "The real email goes to head@ciie.co" in server.mails[0][1].get_body().get_content()


def test_refused_address_does_not_stop_the_next_email(server, settings, drafts):
    server.refuse = {"head@ciie.co", "cc@ciie.co"}
    assert [r["status"] for r in send(settings, "", drafts[:2], lambda r: None)] == [FAILED, SENT]


def test_lost_answer_is_never_sent_twice(server, settings, drafts):
    server.drop = True
    rows = send(settings, "", drafts[:1], lambda r: None)
    assert len(server.mails) == 1 and rows[0]["status"] == TRIED and "Sent folder" in rows[0]["detail"]


def test_nothing_goes_out_when_one_draft_is_not_ready(server, settings, drafts):
    with pytest.raises(MailError, match="No address"):
        send(settings, "", drafts, lambda r: None)
    assert not server.mails


def test_open_connection_is_refused_for_other_servers(settings, drafts):
    with pytest.raises(MailError, match="STARTTLS"):
        send(settings.model_copy(update=dict(host="mail.example.com")), "", drafts[:1], lambda r: None)


@pytest.mark.parametrize("bad", ["x", "a@b", "a@b.co\nBcc: c@d.co", "A <a@b.co>", ""])
def test_wrong_addresses_are_refused(bad):
    with pytest.raises(ValidationError):
        Contact(to=[bad])


def test_settings_keep_no_password_and_take_the_manager_from_config(tmp_path, settings):
    config = make().model_dump()
    config["projects"][1]["manager_email"] = "m@ciie.co"
    save_settings(tmp_path / "mail.yaml", settings)
    s = load_settings(tmp_path / "mail.yaml", Config(**config))
    assert s.projects["M"].to == ["m@ciie.co"] and s.projects["P"].to == ["pm@ciie.co"]
    assert "password" not in (tmp_path / "mail.yaml").read_text()


def test_outside_address_and_outlook_draft():
    d = Draft("P", "P", ["a@ciie.co"], ["b@gmail.com"], "S", "B", {"é.xlsx": b"1"})
    s = MailSettings(sender="fa@ciie.co")
    assert outsiders(d, s) == ["b@gmail.com"]
    m = message_from_bytes(eml(d, s.sender), policy=policy.default)
    assert m["X-Unsent"] == "1" and m["To"] == "a@ciie.co" and next(m.iter_attachments()).get_filename() == "é.xlsx"
