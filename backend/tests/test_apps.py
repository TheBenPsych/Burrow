import io
import json
import zipfile

import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_starters_and_xpi(client):
    from burrow import apps, coder
    r = client.post("/api/apps/new", json={"kind": "firefox", "name": "Tab Counter"}).json()
    pid = r["project"]["id"]
    root = coder.project_root(pid)
    m = json.loads((root / "manifest.json").read_text())
    assert m["browser_specific_settings"]["gecko"]["id"] == "tab-counter@burrow.local"
    assert (root / "icons" / "icon-48.png").exists()
    assert apps.check_addon(root) == []
    x = client.get(f"/api/apps/{pid}/xpi")
    assert x.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(x.content)).namelist()
    assert "manifest.json" in names and "README.md" not in names
    (root / "popup.html").unlink()
    assert any("popup.html" in p for p in apps.check_addon(root))
    assert client.get(f"/api/apps/{pid}/xpi").status_code == 400

    w = client.post("/api/apps/new", json={"kind": "windows", "name": "Notes App"}).json()["project"]["id"]
    wr = coder.project_root(w)
    assert '--name "NotesApp"' in (wr / "build.bat").read_text() and "webview.create_window" in (wr / "app.py").read_text()
    compile((wr / "app.py").read_text(), "app.py", "exec")
    d = client.post("/api/apps/new", json={"kind": "discord", "name": "Dice Bot"}).json()["project"]["id"]
    dr = coder.project_root(d)
    compile((dr / "bot.py").read_text(), "bot.py", "exec")
    assert "DISCORD_TOKEN" in (dr / "bot.py").read_text()


def test_bot_token_and_site(client):
    from burrow import backup, coder
    d = client.post("/api/apps/new", json={"kind": "discord", "name": "Bot"}).json()["project"]["id"]
    assert client.put(f"/api/apps/{d}/token", json={"token": "nope"}).status_code == 400
    tok = "A" * 24 + "." + "B" * 6 + "." + "C" * 38
    assert client.put(f"/api/apps/{d}/token", json={"token": tok}).json()["token"]
    assert client.get(f"/api/apps/{d}/bot").json()["token"]
    assert "bot_tokens" in backup.SECRETS and "github_token" in backup.SECRETS
    w = client.post("/api/code/projects", json={"name": "Site", "starter": "web"}).json()["project"]["id"]
    (coder.project_root(w) / "secret.env").write_text("x")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/apps/{w}/site.zip").content))
    assert "index.html" in z.namelist() and "secret.env" not in z.namelist()
    r = client.post(f"/api/apps/{w}/publish", json={"repo": "my-site"})
    assert r.status_code == 400 and "public" in r.json()["detail"]


def test_sandbox_timeout_is_adjustable():
    import inspect

    from burrow import sandbox
    assert "timeout_min" in inspect.signature(sandbox.run).parameters
