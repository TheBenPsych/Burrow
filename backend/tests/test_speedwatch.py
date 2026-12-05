"""v0.58.0 see your speed: why was that slow, real speed per model, slowdown alarm after updates."""
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_reply_explains_the_slowest_part(client):
    from burrow import speedwatch
    st = {"secs": 30, "tps": 25, "read_s": 22, "read_n": 12000, "write_s": 6,
          "steps": [{"text": "Searched the web", "state": "done", "secs": 2}]}
    out = speedwatch.reply_explain(st)
    slow = [p for p in out["parts"] if p.get("slowest")]
    assert slow[0]["what"] == "Reading the chat"
    assert out["fix"]["action"] == "compact" and "12,000" in out["why"]
    slow_writer = speedwatch.reply_explain({"secs": 60, "tps": 3, "read_s": 1, "write_s": 55, "steps": []})
    assert slow_writer["fix"]["action"] == "open"
    assert "why" not in speedwatch.reply_explain({"secs": 3, "tps": 30, "read_s": 1, "write_s": 2})  # fast: nothing to say


def test_picture_timeline(client):
    from burrow import speedwatch
    now = time.time()
    job = {"created_at": now - 40, "started_at": now - 30, "first_step_at": now - 10,
           "marks": {"picked": now - 38, "ready_to_room": now - 37, "room": now - 33, "engine": now - 31, "drawn": now - 2},
           "params": {"model_id": "m", "model_file": "x"}}
    t = speedwatch.picture_timeline(job)
    names = [p["what"] for p in t["parts"]]
    assert "Loading the picture model" in names and "Drawing" in names
    assert next(p for p in t["parts"] if p.get("slowest"))["what"] == "Loading the picture model"
    assert t["fix"]["to"] == "settings/memory"


def test_real_speed_and_slowdown_alarm(client, monkeypatch):
    from burrow import config, db, inbox, speedwatch
    db.set_setting(speedwatch.REAL, {})
    db.set_setting(speedwatch.BY_VERSION, {})
    monkeypatch.setattr(config, "VERSION", "0.57.0")
    for _ in range(4):
        speedwatch.note_chat("chatm", {"predicted_per_second": 40, "predicted_n": 100})
        speedwatch.note_picture({"params": {"model_id": "picm", "width": 1024, "height": 1024}, "drew_seconds": 8, "batch": 1})
    speedwatch.note_load("chatm", 12)
    r = client.get("/api/speed/real").json()
    assert r["chatm"]["words_s"] == 30 and r["chatm"]["load_s"] == 12 and r["picm"]["pic_s"] == 8
    monkeypatch.setattr(config, "VERSION", "0.58.0")
    before = len(inbox.items())
    for _ in range(speedwatch.ALARM_AFTER):
        speedwatch.note_chat("chatm", {"predicted_per_second": 40, "predicted_n": 100})  # same speed: no alarm
        speedwatch.note_picture({"params": {"model_id": "picm", "width": 1024, "height": 1024}, "drew_seconds": 14, "batch": 1})
    new = inbox.items()[: len(inbox.items()) - before]
    assert len(new) == 1 and "Pictures got slower" in new[0]["title"] and "Keep it" in new[0]["options"]
    speedwatch.note_picture({"params": {"model_id": "picm", "width": 1024, "height": 1024}, "drew_seconds": 14, "batch": 1})
    assert len(inbox.items()) - before == 1  # told once per version
