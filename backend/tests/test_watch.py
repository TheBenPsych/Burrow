"""v0.97.0 batch 17 ideas 1-2: videos and recordings in a chat are watched and listened to."""
import asyncio
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_times():
    from burrow import watch
    assert watch.seconds_of("1:23") == 83 and watch.seconds_of("1:02:03") == 3723 and watch.seconds_of("x") == -1
    assert watch.stamp(83) == "1:23" and watch.stamp(3723) == "1:02:03"
    assert watch.media_kind("a.MP4") == "video" and watch.media_kind("b.m4a") == "audio" and watch.media_kind("c.pdf") == ""
    assert len(watch.look_times(600)) == watch.MAX_LOOKS and watch.look_times(10)[0] == 1.0


def test_sound_notes():
    from burrow import watch
    sr = 16000
    quiet = np.zeros(sr * 6, np.float32)
    tone = 0.3 * np.sin(np.arange(sr * 5) * 2 * np.pi * 440 / sr).astype(np.float32)
    talk = 0.01 * np.sin(np.arange(sr * 4) * 2 * np.pi * 200 / sr).astype(np.float32)
    talk[sr * 2: sr * 3] *= 60  # a bang while someone talks
    x = np.concatenate([quiet, tone, talk])
    notes = watch.sound_notes(x, sr, [(11.0, 15.0)])
    kinds = " ".join(t for _, t in notes)
    assert "quiet (6 s)" in kinds and "without talking (5 s)" in kinds and "sudden loud sound" in kinds
    assert all(t < 11 for t, x_ in notes if "without talking" in x_)


def _video(path):
    from PIL import Image
    from burrow import media
    pics = [Image.new("RGB", (64, 64), (255 if i < 24 else 0, 0, 0 if i < 24 else 255)) for i in range(48)]
    audio = (0.2 * np.sin(np.arange(44100 * 2) * 2 * np.pi * 330 / 44100)).astype(np.float32)[None].repeat(2, 0)
    media.write_video(path, pics, 24, audio, 44100)


def test_video_in_chat_is_watched_and_looked_at_closer(client, monkeypatch, tmp_path):
    from burrow import db, everyday, llm, voice, watch
    src = tmp_path / "clip.mp4"
    _video(src)
    asked = []

    async def ask(system, user, images=None, max_tokens=2000, temp=0.5):
        asked.append((user, len(images or [])))
        return "\n".join(f"{i}: a {'red' if i % 2 else 'blue'} square" for i in range(1, len(images or []) + 1))
    monkeypatch.setattr(everyday, "ask", ask)
    monkeypatch.setattr(llm.manager, "vision", True, raising=False)
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "ready"})
    monkeypatch.setattr(voice, "installed", lambda part: False)

    async def no_install(part):
        return None
    monkeypatch.setattr(voice, "_install", no_install)
    conv = db.create_conversation("video", None, "")
    r = client.post(f"/api/conversations/{conv['id']}/media?name=clip.mp4", content=src.read_bytes())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kind"] == "video" and d["seconds"] > 1.5
    for _ in range(100):
        st = client.get(f"/api/conversations/{conv['id']}/media/{d['id']}/state").json()
        if st["state"] != "watching":
            break
        time.sleep(0.1)
    assert st["state"] == "ready" and st["saw"] >= 1, st
    text = client.get(f"/api/conversations/{conv['id']}/attachments/{d['id']}").text
    assert "Timeline:" in text and "(on screen) a red square" in text
    assert client.get(f"/api/conversations/{conv['id']}/media/{d['id']}").content[:12] == src.read_bytes()[:12]
    db.add_message(conv["id"], "user", "what happens?", attachments=[d])
    out = asyncio.run(watch.look_closer({"at": "0:01", "seconds": 1, "question": "what colour?"}, {"cid": conv["id"]}))
    assert "Close look at clip.mp4" in out and "square" in out and "what colour?" in asked[-1][0]
    from burrow import attachments
    block = attachments.files_block(conv["id"], db.list_messages(conv["id"]), "what happens", 4000)
    assert "Give times as [m:ss]" in block and "red square" in block


def test_not_media_is_refused(client):
    from burrow import db
    conv = db.create_conversation("x", None, "")
    r = client.post(f"/api/conversations/{conv['id']}/media?name=notes.txt", content=b"x" * 2000)
    assert r.status_code == 400


def test_clip_checks_itself(tmp_path):
    from PIL import Image
    from burrow import clipcheck, media
    still = tmp_path / "still.mp4"
    media.write_video(still, [Image.new("RGB", (64, 64), (90, 90, 90)) for _ in range(32)], 16)
    c = clipcheck.check(still, "a cat walking")
    assert c["ok"] is False and "barely moves" in c["notes"][0]
    moving = tmp_path / "moving.mp4"
    media.write_video(moving, [Image.new("RGB", (64, 64), (i * 8, 255 - i * 8, 40)) for i in range(32)], 16)
    m = clipcheck.check(moving, "a cat walking")
    assert m["ok"] and m["move"] > clipcheck.MOVE_MIN
    assert clipcheck.rank(m) > clipcheck.rank(c)


def test_longer_clip_shows_a_shot_list_first(monkeypatch):
    from burrow import chatfirst, db, flows, pictures, story_clips
    conv = db.create_conversation("shots", None, "")
    pic = {"id": "p1", "conversation_id": conv["id"], "state": "done", "image_ids": ["i1"]}
    monkeypatch.setattr(pictures, "list_for", lambda cid: [pic])
    monkeypatch.setattr(story_clips, "pick_engine", lambda: "wan22")
    started = []
    monkeypatch.setattr(story_clips, "start_clip", lambda p, m, image_id="", then=None: started.append((m, then)))
    assert chatfirst.shot_list({"seconds": 15}, "waves") == ["waves", "waves", "waves"]
    assert chatfirst.shot_list({"shots": "1. walks in\n2. sits down"}, "") == ["walks in", "sits down"]
    out = asyncio.run(chatfirst._make_clip({"shots": ["walks in, wide shot", "sits down, close-up"]}, {"cid": conv["id"]}))
    assert "shot list" in out and not started
    f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
    v = flows.view(f)["choice"]
    assert v["kind"] == "shots" and v["options"][0]["detail"] == "walks in, wide shot / sits down, close-up"
    r = asyncio.run(chatfirst.act_choice(f, 0))
    assert started == [("walks in, wide shot", ["sits down, close-up"])] and "10 second" in r["choice"]["result"]
