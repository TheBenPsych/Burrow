import time

import numpy as np
import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def _clip(tmp_path, seconds=1.0, fps=12, size=(160, 96), tone=440):
    from PIL import Image, ImageDraw

    from burrow import media
    pics = []
    for i in range(int(seconds * fps)):
        im = Image.new("RGB", size, (30, 40, 60))
        x = 10 + i * 6
        ImageDraw.Draw(im).rectangle((x, 30, x + 30, 70), fill=(240, 200, 40))
        pics.append(im)
    t = np.arange(int(seconds * 44100)) / 44100
    a = (0.3 * np.sin(2 * np.pi * tone * t)).astype(np.float32)
    p = tmp_path / "clip.mp4"
    media.write_video(p, pics, fps, np.vstack([a, a]), 44100)
    return p


def _upload(client, path, name="clip.mp4"):
    r = client.post(f"/api/av/upload?name={name}", content=path.read_bytes())
    assert r.status_code == 200, r.text
    return r.json()


def _wait(client, j, limit=60):
    for _ in range(limit * 10):
        s = client.get(f"/api/av/jobs/{j['id']}").json()
        if s["state"] != "running":
            return s
        time.sleep(0.1)
    raise AssertionError("job never finished")


def test_upload_edit_gif_and_items(client, tmp_path):
    up = _upload(client, _clip(tmp_path))
    assert up["video"] and up["audio"] and up["seconds"] > 0.5
    r = client.post("/api/av/edit", json={"clips": [{"src": up["id"]}, {"src": up["id"], "speed": 2}],
                                          "shape": "1:1", "title": "Hello", "name": "Test"})
    s = _wait(client, r.json())
    assert s["state"] == "done", s
    item = s["result"]
    from burrow import avstudio, media
    info = media.probe(avstudio._out(item["files"][0]))
    assert info["width"] == info["height"] and info["audio"]
    assert 1.2 < info["seconds"] < 2.0
    s = _wait(client, client.post("/api/av/gif", json={"src": up["id"], "fps": 8, "width": 120, "text": "hi"}).json())
    assert s["state"] == "done", s
    assert client.get(f"/api/av/files/{s['result']['files'][0]}").content[:3] == b"GIF"
    ids = [i["id"] for i in client.get("/api/av/items").json()]
    assert item["id"] in ids
    assert client.delete(f"/api/av/items/{item['id']}").json()["ok"]
    assert not avstudio._out(item["files"][0]).exists()


def test_clean_voice_and_smooth(client, tmp_path):
    up = _upload(client, _clip(tmp_path))
    s = _wait(client, client.post("/api/av/clean", json={"src": up["id"], "hum": "60"}).json())
    assert s["state"] == "done", s
    assert any(f.endswith(".mp4") for f in s["result"]["files"])
    s = _wait(client, client.post("/api/av/voice", json={"src": up["id"], "effect": "robot"}).json())
    assert s["state"] == "done", s
    assert client.post("/api/av/voice", json={"src": up["id"], "effect": "nope"}).status_code == 200  # job fails, not crash
    time.sleep(0.3)
    s = _wait(client, client.post("/api/av/smooth", json={"src": up["id"]}).json())
    assert s["state"] == "done", s
    from burrow import avstudio, media
    info = media.probe(avstudio._out(s["result"]["files"][0]))
    assert info["width"] == 320 and info["fps"] > 20


def test_background_remover(client, tmp_path, monkeypatch):
    from PIL import Image

    from burrow import cutout
    monkeypatch.setattr(cutout, "fetch", lambda: True)
    monkeypatch.setattr(cutout, "mask", lambda im: Image.new("L", im.size, 255))
    up = _upload(client, _clip(tmp_path, seconds=0.5))
    s = _wait(client, client.post("/api/av/background", json={"src": up["id"], "background": "green"}).json())
    assert s["state"] == "done", s
    assert s["result"]["files"][0].endswith(".mp4")


def test_subtitle_formats_and_translate(monkeypatch):
    from burrow import avstudio
    segs = [{"start": 0.0, "end": 1.5, "text": "Hello there"}, {"start": 61.25, "end": 3725.5, "text": "Bye"}]
    srt = avstudio.to_srt(segs)
    assert "00:00:01,500" in srt and "01:02:05,500" in srt and srt.startswith("1\n")
    assert avstudio.to_vtt(segs).startswith("WEBVTT") and "00:01:01.250" in avstudio.to_vtt(segs)

    def fake_sync(coro):
        coro.close()
        return "1. Hola\n2. Adiós"
    monkeypatch.setattr(avstudio, "_sync", fake_sync)
    out = avstudio.translate(segs, "Spanish")
    assert [s["text"] for s in out] == ["Hola", "Adiós"] and out[1]["start"] == 61.25


def test_sheet_music_pieces():
    from burrow import avstudio
    fps = avstudio.BP_SR / avstudio.BP_HOP
    note = np.zeros((400, 88), np.float32)
    onset = np.zeros((400, 88), np.float32)
    for start, p in ((10, 39), (100, 43), (200, 46)):  # C4, E4, G4 (index + 21)
        onset[start, p] = 0.9
        note[start:start + 60, p] = 0.8
    notes = avstudio.to_notes(note, onset)
    assert [n[2] for n in notes] == [60, 64, 67]
    assert abs(notes[0][0] - 10 / fps) < 1e-6
    mid = avstudio.midi_bytes(notes, 100)
    assert mid[:4] == b"MThd" and b"MTrk" in mid
    xml = avstudio.musicxml(notes, 100, "Test")
    assert "<step>C</step>" in xml and "<step>E</step>" in xml and "<octave>4</octave>" in xml
    t = np.arange(44100 * 6) / 44100
    clicks = (np.sin(2 * np.pi * 1000 * t) * (np.mod(t, 0.5) < 0.03)).astype(np.float32)
    assert 110 <= avstudio.tempo(clicks, 44100) <= 130


def test_settings_switch(client):
    assert client.get("/api/av/settings").json()["clip_sound"] is True
    assert client.put("/api/av/settings", json={"clip_sound": False}).json()["clip_sound"] is False
    from burrow import avstudio
    assert avstudio.queue_clip_sound({"id": "x", "file": "nope.mp4"}) is None
    client.put("/api/av/settings", json={"clip_sound": True})


def test_motion_workflow_and_control_video(client, tmp_path, monkeypatch):
    from burrow import avstudio, config, pose, video
    s = {"engine": "wan22_motion", "files": {k: video.FILES[k]["file"] for k in video.ENGINES["wan22_motion"]["files"]},
         "prompt": "dance", "negative": "", "width": 480, "height": 832, "frames": 81, "fps": 16, "steps": 4,
         "cfg": 1.0, "shift": 5.0, "seed": 1, "speedup": True, "lively_steps": 0, "loras_high": [], "loras_low": [],
         "start_image": "burrow_0123456789abcdef.png", "control_video": "burrow_ctrl_0123456789abcdef.mp4",
         "prefix": "x", "save": {"mp4": True}}
    wf = video.build_workflow(s)
    kinds = [n["class_type"] for n in wf.values()]
    assert "Wan22FunControlToVideo" in kinds and "WanImageToVideo" not in kinds
    fc = next(n for n in wf.values() if n["class_type"] == "Wan22FunControlToVideo")
    assert "ref_image" in fc["inputs"] and "control_video" in fc["inputs"]
    assert video.CONTROL_NAME_RE.match(s["control_video"])
    # the movement video: one stick figure per frame, held to 81 frames
    monkeypatch.setattr(pose, "detect", lambda data, max_people=2: ([], [], (0, 0)))
    from burrow import db
    up = _upload(client, _clip(tmp_path, seconds=2.0, fps=16))
    from PIL import Image
    gal = config.GALLERY_DIR
    gal.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (512, 768), (90, 90, 90)).save(gal / "motion-test.png")
    iid = db.add_image("motion-test.png", 512, 768, "test", {})["id"]
    j = {"cancel": False}
    name = avstudio.control_video(j, avstudio.MotionIn(src=up["id"], image_id=iid))
    p = config.COMFY_WORK_DIR / "input" / name
    from burrow import media
    info = media.probe(p)
    assert video.CONTROL_NAME_RE.match(name) and 4.9 < info["seconds"] < 5.3
    p.unlink()
