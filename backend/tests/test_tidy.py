import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def project(client):
    p = client.post("/api/projects", json={"name": "Tidy test"}).json()
    yield p
    client.delete(f"/api/projects/{p['id']}")


def test_tidy_now_and_undo_all(client, project, monkeypatch):
    import time
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    c = db.create_conversation("New chat", None, "", project_id=pid)
    db.add_message(c["id"], "user", "Plan the harbour festival for the town")
    t = threads.start(pid, "Done one", "Do a thing", plan_first=False)
    goals._save(t["goal_id"], state="done")
    d = threads.start(pid, "Old draft", "Draft thing", plan_first=False)
    goals._save(d["goal_id"], state="draft")
    threads._set(d["id"])  # touch
    with db.tx() as conn:
        conn.execute("UPDATE threads SET updated_at = ? WHERE id = ?", (time.time() - 3 * 86400, d["id"]))
    goals._save(d["goal_id"], state="draft")
    with db.tx() as conn:
        conn.execute("UPDATE goals SET updated_at = ? WHERE id = ?", (time.time() - 3 * 86400, d["goal_id"]))
    db.add_note(pid, "Town", "Vell by the sea")
    db.add_note(pid, "Town", "Vell by the sea")
    plan = client.get(f"/api/projects/{pid}/tidy").json()["plan"]
    assert len(plan) == 4, plan
    r = client.post(f"/api/projects/{pid}/tidy").json()
    assert len(r["done"]) == 4
    assert db.get_conversation(c["id"])["title"] == "Plan the harbour festival for the town"
    assert threads.get(d["id"])["state"] == "aside" and threads.get(t["id"])["folded"]
    assert sum(n["enabled"] for n in db.get_project(pid)["notes"]) == 1
    client.post(f"/api/projects/{pid}/tidy/undo")
    assert db.get_conversation(c["id"])["title"] == "New chat"
    assert threads.get(d["id"])["state"] == "draft" and not threads.get(t["id"])["folded"]
    assert sum(n["enabled"] for n in db.get_project(pid)["notes"]) == 2


def test_decisions_undo_thread_storage_zip(client, project, monkeypatch):
    import asyncio
    import io
    import zipfile
    from burrow import db, goals, inbox, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    t = threads.start(pid, "Lore", "Make lore", plan_first=False)
    asyncio.new_event_loop().run_until_complete(
        threads.goal_tool("save_to_project", {"title": "Capital", "fact": "Vell."}, goals.get(t["goal_id"])))
    item = inbox.add("question", "Sea or mountains?", "", ["Sea"], ref={"handler": "goal_answer", "goal": t["goal_id"]})
    client.post(f"/api/inbox/{item['id']}", json={"answer": "Sea"})
    ds = client.get(f"/api/projects/{pid}/decisions").json()["decisions"]
    assert any("Sea or mountains? → Sea" in d["text"] for d in ds) and any("Capital" in d["text"] for d in ds)
    client.post(f"/api/threads/{t['id']}/undo")
    assert t["conversation_id"] not in {c["id"] for c in db.list_conversations(pid)}
    assert not any(n["enabled"] for n in db.get_project(pid)["notes"] if n["title"] == "Capital")
    client.post(f"/api/threads/{t['id']}/redo")
    assert t["conversation_id"] in {c["id"] for c in db.list_conversations(pid)}
    st = client.get(f"/api/projects/{pid}/storage").json()
    assert st["chats"] >= 1 and st["total_bytes"] > 0
    db.add_message(t["conversation_id"], "assistant", "## Lore\n\nThe sea is cold.")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{pid}/library.zip").content))
    assert "Lore/Lore - text.md" in z.namelist() and "Project notes.md" in z.namelist()


def test_tidy_folder_moves_and_undoes(client, tmp_path):
    import os
    import shutil
    import uuid
    from pathlib import Path
    # on Windows the temp folder sits inside AppData, which Tidy rightly refuses, so use a folder in home there
    base = Path.home() / f"burrow-tidy-test-{uuid.uuid4().hex[:6]}" if os.name == "nt" else tmp_path
    d = base / "Downloads"
    d.mkdir(parents=True)
    try:
        _tidy_folder_checks(client, d)
    finally:
        if base != tmp_path:
            shutil.rmtree(base, ignore_errors=True)


def _tidy_folder_checks(client, d):
    (d / "a.png").write_bytes(b"x")
    (d / "b.pdf").write_bytes(b"x")
    (d / "c.weird").write_bytes(b"x")
    p = client.post("/api/tidy-folder/plan", json={"path": str(d)}).json()
    assert p["counts"] == {"Pictures": 1, "Documents": 1, "Other": 1}
    assert client.post("/api/tidy-folder/apply", json={"path": str(d)}).json()["moved"] == 3
    assert (d / "Pictures" / "a.png").exists() and not (d / "a.png").exists()
    assert client.post("/api/tidy-folder/undo", json={"path": str(d)}).json()["moved_back"] == 3
    assert (d / "a.png").exists() and not (d / "Pictures").exists()
    assert client.post("/api/tidy-folder/plan", json={"path": "/etc"}).status_code == 400


def test_duplicate_pictures_found(client, monkeypatch):
    from PIL import Image
    from burrow import config, db
    paths = []
    for n in range(2):
        f = config.GALLERY_DIR / f"dupe_test_{n}.png"
        img = Image.new("RGB", (64, 64), (10, 10, 10))
        for x in range(32):
            for y in range(64):
                img.putpixel((x, y), (240, 240, 240))
        img.save(f)
        paths.append(f)
    ids = [db.add_image(p.name, 64, 64, "dupe test", {}) for p in paths] if hasattr(db, "add_image") else []
    if not ids:
        pytest.skip("no add_image helper")
    ids = [i["id"] if isinstance(i, dict) else i for i in ids]
    try:
        groups = client.get("/api/duplicates").json()["pictures"]
        g = next(g for g in groups if set(ids) <= {i["id"] for i in g["items"]})
        assert client.post("/api/duplicates/remove", json={"ids": ids, "confirm": "nope"}).status_code == 400
        assert client.post("/api/duplicates/remove", json={"ids": ids, "confirm": "delete"}).json()["removed"] == 1
        assert db.get_image(g["keep"])
    finally:
        for i in ids:
            im = db.get_image(i)
            if im:
                db.delete_image(i)
        for p in paths:
            p.unlink(missing_ok=True)
