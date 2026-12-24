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


def test_wrong_setup_is_refused_and_changes_nothing(local):
    for data, say in ((b"x", "zip"), (zipped(a="b"), "no project setup"), (zipped(**{"config_seed/projects.yaml": "- nonsense: 1"}), "could not be read")):
        with pytest.raises(ValueError, match=say):
            local.setup(data, "Tester")
        assert not local.ready and not local.data.exists()


def test_one_user_without_password_can_call_the_app(local):
    from api.main import create_app
    local.data.mkdir()
    (local.data / "name.txt").write_text("Tester")
    local.start()
    status, kind, _, body = asyncio.run(local.ask("GET", "/api/me", "", b""))
    assert create_app and status == 200 and "json" in kind and json.loads(body)["user"] == dict(name="Tester", role="Reviewer")
    local.clear()
    assert not list(local.data.iterdir())
