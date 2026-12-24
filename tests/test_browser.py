"""The copy for GitHub Pages: the same app, called without a server."""
import asyncio
import io
import json
import zipfile

import anyio.to_thread
import pytest



@pytest.fixture
def local(tmp_path):
    before = anyio.to_thread.run_sync
    from api.browser import Local
    yield Local(tmp_path / "data")
    anyio.to_thread.run_sync = before


def zipped(**files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


def test_wrong_backup_is_refused_and_changes_nothing(local):
    for data, say in ((b"x", "zip"), (zipped(a="b"), "not a backup"), (zipped(**{"config_seed/projects.yaml": "- nonsense: 1"}), "could not be read")):
        with pytest.raises(ValueError, match=say):
            local.setup(data)
        assert (local.config / "projects.yaml").read_text().strip() == "[]"


def ask(local, path):
    status, kind, _, body = asyncio.run(local.ask("GET", path, "", b""))
    assert status == 200 and "json" in kind
    return json.loads(body)


def test_opens_with_no_setup_and_no_password(local):
    assert ask(local, "/api/me")["user"] == dict(name="F&A Team", role="Reviewer")
    w = ask(local, "/api/work")
    assert w["projects"] == 0 and not w["ready"] and not w["error"]
    local.rename("Tester")
    assert ask(local, "/api/me")["user"]["name"] == "Tester"
    local.setup(local.backup())
    assert ask(local, "/api/projects")["projects"] == []
    local.clear()
    assert not list(local.data.iterdir())
