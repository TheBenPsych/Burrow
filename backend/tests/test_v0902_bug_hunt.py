"""v0.90.2 bug hunt (thread "Find gaps and bugs in Burrow"): fixes found by opening every page and calling every route."""
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src"


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_get_it_buttons_start_downloads_from_plain_handlers(client, monkeypatch):
    """"Get it" for the Manga Colorizer, picture editor, music, talking clips, figures and 3D scans runs in a plain
    (non-async) handler on a helper thread. Starting the download there failed with "no running event loop", so the
    button did nothing. The download itself is replaced here (no network); what's checked is that it starts."""
    import asyncio
    from burrow import downloads, editor, engine_jobs

    async def fake_run(job):
        return None
    monkeypatch.setattr(engine_jobs.Kit, "find", lambda self, k: None)  # nothing installed, whatever ran before
    monkeypatch.setattr(editor, "find_file", lambda k, engine="qwen": None)
    monkeypatch.setattr(downloads.manager, "_run", fake_run)
    monkeypatch.setattr(downloads.shutil, "disk_usage", lambda p: type("D", (), {"free": 10**13, "total": 10**13, "used": 0})())
    started = 0
    for url in ("/api/colorizer/install", "/api/editor/install", "/api/figures/install", "/api/3d/scan/install",
                "/api/music/install/sfx", "/api/talk/install/one"):
        r = client.post(url)
        assert r.status_code == 200, (url, r.text)
        st = r.json().get("started")
        new = [j for j in st if isinstance(j, dict)] if isinstance(st, list) else []
        started += len(new)
        assert all(isinstance(downloads.manager._tasks.get(j["id"]), asyncio.Task) for j in new), url
    for jid in list(downloads.manager.jobs):  # tidy, so later tests see no waiting downloads
        downloads.manager.cancel(jid)
        downloads.manager.jobs.pop(jid, None)
        downloads.manager._tasks.pop(jid, None)
    assert started >= 8  # colorizer 4, editor 4, plus the kits that answer with a list


def test_on_loop_runs_on_the_apps_loop_from_any_thread(client):
    import asyncio
    from burrow import config
    seen = {}

    @config.on_loop
    def where():
        seen["loop"] = asyncio.get_running_loop()
        return 7

    out = []
    t = threading.Thread(target=lambda: out.append(where()))
    t.start()
    t.join(10)
    assert out == [7] and seen["loop"] is config.MAIN_LOOP

    async def nothing():
        seen["ran"] = True
    t = threading.Thread(target=lambda: out.append(config.background(nothing())))
    t.start()
    t.join(10)
    assert len(out) == 2 and isinstance(out[1], asyncio.Task)


def test_only_the_trash_moves_a_chat_in_or_out_of_the_trash(client):
    """Settings are saved whole from copies read earlier (a reply still being written, an open page). Such a save
    pulled a deleted chat back out of the Trash, or put a restored one back in (to be deleted a day later)."""
    from burrow import db
    cid = client.post("/api/conversations", json={}).json()["id"]
    before = db.get_conversation(cid)["settings"]
    client.delete(f"/api/conversations/{cid}")
    stale_trashed = db.get_conversation(cid)["settings"]
    assert stale_trashed.get("trashed")
    db.update_conversation(cid, {"settings": {**before, "think": True}})  # an old copy, saved late
    now = db.get_conversation(cid)["settings"]
    assert now.get("trashed") and now.get("think") is True
    assert cid not in [c["id"] for c in client.get("/api/conversations").json()]
    assert client.patch(f"/api/conversations/{cid}", json={"settings": {"web": True}}).status_code == 200
    assert db.get_conversation(cid)["settings"].get("trashed")
    client.post(f"/api/trash/{cid}/restore")
    db.update_conversation(cid, {"settings": stale_trashed})  # a copy read while it was in the Trash
    assert "trashed" not in db.get_conversation(cid)["settings"]
    assert cid in [c["id"] for c in client.get("/api/conversations").json()]


def test_artifacts_page_skips_chats_in_the_trash(client):
    from burrow import db
    cid = client.post("/api/conversations", json={}).json()["id"]
    db.add_message(cid, "assistant", "```html\n<h1>trash-check-page</h1>\n```")
    assert any(m["conversation_id"] == cid for m in db.artifact_messages())
    client.delete(f"/api/conversations/{cid}")
    assert not any(m["conversation_id"] == cid for m in db.artifact_messages())
    client.post(f"/api/trash/{cid}/restore")
    assert any(m["conversation_id"] == cid for m in db.artifact_messages())


def test_deleting_a_project_with_its_chats_sends_them_to_the_trash(client):
    """Ben, 2026-12-17: chats deleted with their project wait in the Trash like any other; when the day is up their
    uploaded files go with them. Kept chats (delete_chats off) just move to the plain list."""
    import time
    from burrow import attachments, db, main
    pid = client.post("/api/projects", json={"name": "Gone soon"}).json()["id"]
    cid = client.post("/api/conversations", json={"project_id": pid}).json()["id"]
    folder = attachments._dir(cid)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "note.txt").write_text("hello")
    assert client.delete(f"/api/projects/{pid}?delete_chats=true").status_code == 200
    assert db.get_project(pid) is None
    assert cid in [c["id"] for c in client.get("/api/trash").json()["chats"]]
    assert cid not in [c["id"] for c in client.get("/api/conversations").json()]
    assert folder.exists()
    assert client.post(f"/api/trash/{cid}/restore").status_code == 200
    back = db.get_conversation(cid)
    assert back and not back.get("project_id") and cid in [c["id"] for c in client.get("/api/conversations").json()]
    client.delete(f"/api/conversations/{cid}")
    with db.tx() as conn:
        conn.execute("UPDATE conversations SET settings = json_set(settings, '$.trashed', ?) WHERE id = ?",
                     (time.time() - 25 * 3600, cid))
    assert main.empty_old_trash() >= 1 and db.get_conversation(cid) is None and not folder.exists()
    pid = client.post("/api/projects", json={"name": "Keep chats"}).json()["id"]
    keep = client.post("/api/conversations", json={"project_id": pid}).json()["id"]
    client.delete(f"/api/projects/{pid}")
    assert keep in [c["id"] for c in client.get("/api/conversations").json()]


def test_unreadable_3d_file_gets_a_readable_error(client):
    r = client.post("/api/3d/print/fix?name=a.stl", content=b"garbage{}")
    assert r.status_code == 400 and "couldn't read" in r.json()["detail"]


def test_tab_buttons_keep_you_on_the_page():
    """Tab buttons on nine tool pages set the address without the leading slash ("#minecraft/pack"), which the app
    read as an unknown page and showed the home page instead."""
    import re
    app = (FRONT / "App.tsx").read_text("utf-8")
    assert 'replace(/^#\\/?/, "").split("/")' in app  # both "#/page/id" and "#page/id" are understood
    bad = []
    for f in (FRONT / "pages").glob("*.tsx"):
        for m in re.finditer(r"window\.location\.hash = `([^`]*)`", f.read_text("utf-8")):
            if not m.group(1).startswith(("#/", "/")):
                bad.append((f.name, m.group(1)))
    assert not bad, bad
