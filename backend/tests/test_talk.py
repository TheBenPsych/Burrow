"""v0.39.0 talking characters through the fake ComfyUI."""
import time

import pytest
from fastapi.testclient import TestClient

from test_images import classes, last_prompt
from test_music import install_kit


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")


def wait(client, jid, timeout=40):
    deadline = time.time() + timeout
    j = None
    while time.time() < deadline:
        j = next((x for x in client.get("/api/talk/jobs").json() if x["id"] == jid), None)
        if j and j["state"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError(f"talk job stuck: {j}")


def picture(name="talk.png", size=(96, 64)):
    from PIL import Image
    from burrow import config, db
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (120, 90, 200)).save(config.GALLERY_DIR / name)
    return db.add_image(name, *size, "a face", {})


def fake_speech(seconds):
    import numpy as np

    async def speak(character_id, text):
        return np.zeros(int(16000 * seconds), dtype="float32") + 0.01, 16000
    return speak


def test_pieces_and_lines():
    from burrow import talk
    assert talk.frames_for(2.0) == (1, 81)
    assert talk.frames_for(5.0) == (2, 153)
    assert talk.frames_for(20.0)[1] >= 20 * 25 + 1
    text = 'Mara turns. "Run," she says. "Now!"\n\nTom shrugs. "Fine."'
    assert talk.lines_of(text, "Mara") == ["Run, Now!"]
    assert talk.lines_of('"Hello there."', "") == ["Hello there."]
    assert talk.lines_of('The gate. <picture who="Mara">gate</picture>\n\n"Quick," Mara says.', "Mara") == ["Quick,"]
    assert talk.clip_size(1200, 800) == (832, 480) and talk.clip_size(800, 1200) == (480, 832)


def test_not_installed(client):
    st = client.get("/api/talk/status").json()
    assert not st["kits"]["one"]["ready"] and "Apache" in st["kits"]["one"]["licence"]
    im = picture()
    r = client.post("/api/talk", json={"image_id": im["id"], "line": "Hello"})
    assert r.status_code == 409 and "isn't installed" in r.json()["detail"]


def test_one_person_talks(client, monkeypatch):
    from burrow import config, talk, video
    install_kit(talk.ONE)
    monkeypatch.setattr(talk, "speech", fake_speech(5.0))
    im = picture("one.png")
    j = client.post("/api/talk", json={"image_id": im["id"], "line": "We have to go now, before they wake.",
                                       "seed": 3}).json()
    j = wait(client, j["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    cs = classes(p)
    assert cs.count("WanInfiniteTalkToVideo") == 2 and cs.count("ImageBatch") == 1
    talks = [n["inputs"] for n in p.values() if n["class_type"] == "WanInfiniteTalkToVideo"]
    assert talks[0]["mode"] == "single_speaker" and "previous_frames" not in talks[0] and "previous_frames" in talks[1]
    assert (talks[0]["width"], talks[0]["height"]) == (832, 480)
    assert any(n["class_type"] == "CreateVideo" and "audio" in n["inputs"] for n in p.values())
    clip = j["result"]
    assert clip["params"]["source"] == "talk" and clip["frames"] == 153 and clip["fps"] == 25
    assert (video.VIDEO_DIR / clip["file"]).exists()
    assert not list((config.COMFY_WORK_DIR / "input").glob("talk-*"))  # the sound and picture are tidied up


def test_two_people_and_limits(client, monkeypatch):
    from burrow import talk
    install_kit(talk.TWO)
    monkeypatch.setattr(talk, "speech", fake_speech(2.0))
    im = picture("two.png", (128, 64))
    r = client.post("/api/talk", json={"image_id": im["id"], "mode": "two", "line": "Hi"})
    assert r.status_code == 400 and "both" in r.json()["detail"]
    j = wait(client, client.post("/api/talk", json={"image_id": im["id"], "mode": "two", "line": "Hi.",
                                                    "line2": "Hello."}).json()["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    t = next(n["inputs"] for n in p.values() if n["class_type"] == "WanInfiniteTalkToVideo")
    assert t["mode"] == "two_speakers" and "mode.mask_1" in t and "mode.audio_encoder_output_2" in t
    assert classes(p).count("LoadImageMask") == 2 and classes(p).count("AudioEncoderEncode") == 2
    monkeypatch.setattr(talk, "speech", fake_speech(15.0))
    r = client.post("/api/talk", json={"image_id": im["id"], "line": "A very long speech."})
    assert r.status_code == 400 and "Split it up" in r.json()["detail"]
