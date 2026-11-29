"""Face touch-up: finding small faces, and redrawing them inside the same picture job."""
import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "faces-test.safetensors", SDXL)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def test_decode_yolo_scales_boxes_and_drops_duplicates():
    from burrow import faces
    out = np.zeros((5, 4), dtype=np.float32)
    out[:, 0] = [320, 160, 64, 64, 0.9]    # a face in the middle top of a 640x640 input
    out[:, 1] = [322, 161, 66, 62, 0.6]    # the same face again, a bit off: must be merged
    out[:, 2] = [100, 500, 40, 40, 0.2]    # too unsure
    out[:, 3] = [500, 500, 32, 32, 0.5]    # a second face
    got = faces.decode_yolo(out, size=(1280, 960), infer=(640, 640))
    assert [g[:4] for g in got] == [(576, 192, 128, 96), (968, 726, 64, 48)]
    assert got[0][4] > got[1][4]
    assert faces.decode_yolo(np.zeros((5, 0), dtype=np.float32), (10, 10), (640, 640)) == []


def test_only_small_faces_get_a_square():
    from burrow import faces
    size = (1216, 832)
    big, small, tiny = (300, 100, 260, 260, 0.9), (600, 300, 120, 130, 0.8), (50, 50, 12, 12, 0.9)
    assert faces.boxes_for([big, tiny], size) == []          # a big clear face is left alone; a speck can't be fixed
    (x, y, w, h), = faces.boxes_for([big, small, tiny], size)
    assert w == h == 256 and w % 8 == 0                       # twice the face, so hair and neck blend in
    assert x <= 600 and x + w >= 720 and y <= 300 and y + h >= 430
    edge, = faces.boxes_for([(1180, 800, 30, 30, 0.9)], size)   # near a corner: the square stays inside the picture
    assert edge[0] + edge[2] <= 1216 and edge[1] + edge[3] <= 832
    assert len(faces.boxes_for([(100 + 200 * i, 100, 100, 100, 0.9) for i in range(5)], size)) == faces.MAX_FACES


def test_detect_never_raises(tmp_path):
    from burrow import faces
    assert faces.detect(tmp_path / "missing.png") == []
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a picture")
    assert faces.detect(bad) == [] and faces.touch_up_boxes(bad) == []


def wait_job(client, jid, timeout=40):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = next(j for j in client.get("/api/images/jobs").json() if j["id"] == jid)
        if job["state"] in ("done", "error", "cancelled"):
            return job
        time.sleep(0.2)
    raise AssertionError(f"job stuck: {job}")


def test_touch_up_runs_in_the_same_job_and_keeps_the_first_drawing(client, monkeypatch):
    from burrow import config, db, faces
    mid = next(m["id"] for m in client.get("/api/image-models").json() if "faces-test" in m["files"][0])
    seen = []
    monkeypatch.setattr(faces, "touch_up_boxes", lambda path, size=None: seen.append(path) or [[8, 8, 48, 48]])
    job = wait_job(client, client.post("/api/images/jobs", json={"model_id": mid, "prompt": "1girl, beach"}).json()["id"])
    assert job["state"] == "done", job
    image, = job["images"]
    assert image["params"]["faces_fixed"] == 1
    first = db.get_image(image["params"]["before_touchup"])
    assert first and first["params"]["superseded"] is True and (config.GALLERY_DIR / first["file"]).exists()
    wf = json.loads((config.COMFY_WORK_DIR / "last_prompt.json").read_text())
    kinds = [n["class_type"] for n in wf.values()]
    assert {"ImageCrop", "FeatherMask", "ImageCompositeMasked"} <= set(kinds) and kinds.count("KSampler") == 1
    crop = next(n for n in wf.values() if n["class_type"] == "ImageCrop")["inputs"]
    assert (crop["x"], crop["y"], crop["width"], crop["height"]) == (8, 8, 48, 48)
    text = next(n for n in wf.values() if n["class_type"] == "CLIPTextEncode")["inputs"]["text"]
    assert text.startswith("detailed face")
    # the gallery shows the touched-up picture once, not the first drawing as well
    ids = [g["id"] for g in client.get("/api/images").json()]
    assert image["id"] in ids and first["id"] not in ids
    # deleting the picture takes its hidden first drawing with it
    client.delete(f"/api/images/{image['id']}")
    assert db.get_image(first["id"]) is None and not (config.GALLERY_DIR / first["file"]).exists()

    # a failing touch-up never costs the picture
    def boom(path, size=None):
        raise RuntimeError("no faces today")
    monkeypatch.setattr(faces, "touch_up_boxes", boom)
    job = wait_job(client, client.post("/api/images/jobs", json={"model_id": mid, "prompt": "1girl, beach"}).json()["id"])
    assert job["state"] == "done" and "before_touchup" not in job["images"][0]["params"]

    # switched off in Settings: nobody looks for faces
    seen.clear()
    monkeypatch.setattr(faces, "touch_up_boxes", lambda path, size=None: seen.append(path) or [])
    assert client.put("/api/settings", json={"face_fix": False}).json()["face_fix"] is False
    wait_job(client, client.post("/api/images/jobs", json={"model_id": mid, "prompt": "1girl, beach"}).json()["id"])
    assert seen == []
    client.put("/api/settings", json={"face_fix": True})


def test_the_anime_face_cascade_ships_with_burrow():
    import cv2
    from burrow import faces
    assert faces.ANIME_CASCADE.exists() and not cv2.CascadeClassifier(str(faces.ANIME_CASCADE)).empty()
