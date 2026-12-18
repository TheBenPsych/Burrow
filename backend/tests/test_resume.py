"""v0.92.0 batch 18 idea 8: jobs survive a crash or a close."""
import time

import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_left_jobs_become_one_card_and_carry_on(client, monkeypatch):
    from burrow import db, images, resume, video
    now = time.time()
    images.manager.jobs["p1"] = {"id": "p1", "state": "queued", "params": {"prompt": "a castle gate"},
                                 "created_at": now}
    video.manager.jobs["v1"] = {"id": "v1", "state": "running", "params": {"prompt": "waves"}, "created_at": now + 1}
    images.manager.jobs["p0"] = {"id": "p0", "state": "done", "params": {"prompt": "old"}, "created_at": now - 5}
    try:
        snap = resume.snapshot()
        assert [j["id"] for j in snap] == ["p1", "v1"]
        resume.remember_now()
        resume.on_start()  # as if Burrow had just opened again
        assert db.get_setting(resume.KEY) == []
        card = client.get("/api/resume").json()["card"]
        assert "1 picture" in card["question"] and "1 clip" in card["question"]
        assert card["options"][0]["id"] == "carry_on" and card["options"][0]["recommended"]
        started = []
        monkeypatch.setattr(images.manager, "start", lambda p: started.append(("picture", p)) or {})
        monkeypatch.setattr(video.manager, "start", lambda p: started.append(("clip", p)) or {})
        r = client.post("/api/resume", json={"action": "carry_on"}).json()
        assert r["started"] == 2 and [k for k, _ in started] == ["picture", "clip"]
        assert started[0][1]["prompt"] == "a castle gate"
        assert client.get("/api/resume").json()["card"] is None
    finally:
        for jid in ("p0", "p1"):
            images.manager.jobs.pop(jid, None)
        video.manager.jobs.pop("v1", None)


def test_drop_and_old_leftovers(client):
    from burrow import db, resume
    db.set_setting(resume.KEY, [{"kind": "picture", "id": "x", "at": time.time(), "label": "Picture", "params": {}},
                                {"kind": "picture", "id": "y", "at": time.time() - 30 * 24 * 3600, "label": "Old",
                                 "params": {}}])
    resume.on_start()
    card = resume.card()
    assert card and len(card["items"]) == 1
    assert client.post("/api/resume", json={"action": "drop"}).json() == {"dropped": 1}
    assert resume.card() is None
    assert client.post("/api/resume", json={"action": "nope"}).status_code == 400
