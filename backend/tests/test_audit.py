"""The 0.7.5 audit: nothing restarts Burrow under a running job, other websites can't poke at it, small pictures."""

import io
import sqlite3
import zipfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def training():
    from burrow import hold
    hold.take("training", "Burrow is learning Mira's look")
    yield
    hold.release()


def test_nothing_restarts_burrow_while_a_job_runs(client, training, monkeypatch):
    from burrow import phone, updater
    assert any("Mira" in r for r in client.get("/api/busy").json()["reasons"])
    for call in (lambda: client.post("/api/update"), lambda: client.post("/api/shutdown"),
                 lambda: client.post("/api/restore", content=b"x"), lambda: client.post("/api/memory/free")):
        r = call()
        assert r.status_code == 409 and "Mira" in r.json()["detail"], r.text
    # the phone switch restarts Burrow too
    client.put("/api/lock/pin", json={"pin": "4821"})
    monkeypatch.setattr(phone, "available", lambda: True)
    monkeypatch.setattr(phone, "current", lambda: phone.LOCAL)
    try:
        r = client.put("/api/phone", json={"on": True})
        assert r.status_code == 409 and phone.wanted() is False
    finally:
        client.put("/api/lock/pin", json={"pin": "", "current": "4821"})

    # "do it anyway" is still possible for update and shut down
    async def fake_apply():
        return {"state": "running"}
    monkeypatch.setattr(updater, "apply", fake_apply)
    assert client.post("/api/update?force=true").status_code == 200


def test_idle_burrow_is_not_busy(client):
    assert client.get("/api/busy").json() == {"reasons": []}


def test_free_memory_waits_for_a_reply(client, monkeypatch):
    from burrow import llm
    monkeypatch.setattr(llm.manager, "active", 1)
    r = client.post("/api/memory/free")
    assert r.status_code == 409 and "reply" in r.json()["detail"]


def test_other_websites_cannot_change_things(client):
    evil = {"origin": "https://evil.example"}
    r = client.post("/api/memory/free", headers=evil)
    assert r.status_code == 403 and r.json()["code"] == "foreign"
    assert client.post("/api/shutdown", headers={"origin": "null"}).status_code == 403  # sandboxed page
    assert client.get("/api/health", headers=evil).status_code == 200  # reading is not changing
    # Burrow's own page (same address as the request) is fine, also from a phone
    assert client.put("/api/lock/blur", json={"blur": False}, headers={"origin": "http://testserver"}).status_code == 200
    r = client.put("/api/lock/blur", json={"blur": False}, headers={"origin": "http://192.168.1.20:7700", "host": "192.168.1.20:7700"})
    assert r.status_code == 200


def test_restoring_an_old_backup_adds_newer_tables(client):
    from burrow import config, db
    r = client.get("/api/backup?pictures=false")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        files = {n: z.read(n) for n in z.namelist()}
    old = config.DATA_DIR / "old-backup.db"
    old.write_bytes(files["burrow.db"])
    conn = sqlite3.connect(old)
    conn.execute("DROP TABLE message_pictures")  # a backup from before pictures in chat
    conn.commit()
    conn.close()
    files["burrow.db"] = old.read_bytes()
    old.unlink()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
    r = client.post("/api/restore", content=buf.getvalue())
    assert r.status_code == 200, r.text
    with db.tx() as conn:
        assert conn.execute("SELECT COUNT(*) FROM message_pictures").fetchone()[0] == 0


def test_gallery_thumbnails(client):
    import cv2
    import numpy as np

    from burrow import config, db, main
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(config.GALLERY_DIR / "thumb-test.png"), np.full((1600, 1200, 3), 90, np.uint8))
    im = db.add_image("thumb-test.png", 1200, 1600, "p", {})
    r = client.get(f"/api/images/{im['id']}/thumb")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    small = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
    assert small.shape[:2] == (512, 384)
    assert (main.THUMB_DIR / f"{im['id']}.webp").exists()
    assert client.get(f"/api/images/{im['id']}/thumb").content == r.content  # kept, not remade
    client.delete(f"/api/images/{im['id']}")
    assert not (main.THUMB_DIR / f"{im['id']}.webp").exists()
    assert client.get("/api/images/nope/thumb").status_code == 404


def test_finished_picture_jobs_are_forgotten(client):
    from burrow import images
    m = images.manager
    before = dict(m.jobs)
    try:
        for i in range(images.KEEP_FINISHED + 15):
            m.jobs[f"old{i}"] = {"id": f"old{i}", "state": "done", "created_at": i}
        m.jobs["live"] = {"id": "live", "state": "running", "created_at": 0}
        m._prune()
        assert len(m.jobs) == images.KEEP_FINISHED + 1 and "live" in m.jobs and "old0" not in m.jobs
    finally:
        m.jobs.clear()
        m.jobs.update(before)
