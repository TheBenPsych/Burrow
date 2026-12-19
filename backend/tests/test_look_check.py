"""v0.35.0 automatic look check: one person with a saved look; their hair and eye colours must be in the picture."""
import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL
from test_regions import wait_job


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "lookcheck-test.safetensors", SDXL)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def test_look_keys():
    from burrow import images
    assert images.look_keys("adult, woman, (long pink hair:1.2), green_eyes, white dress") == {"pink hair", "green eyes"}
    assert images.look_keys("man, short gray hair, light blue eyes") == {"grey hair", "light blue eyes"}
    assert images.look_keys("woman, smile") == set()


def _run(client, monkeypatch, seen_list):
    from burrow import comfy, db, tagger
    calls, runs = [], []
    real = comfy.manager.run

    async def counted(*a, **k):
        runs.append(1)
        return await real(*a, **k)
    monkeypatch.setattr(comfy.manager, "run", counted)
    monkeypatch.setattr(tagger, "have_model", lambda: True)

    def raw(data):
        calls.append(1)
        tags = seen_list[min(len(calls) - 1, len(seen_list) - 1)]
        return [(t, 0.9) for t in tags], []
    monkeypatch.setattr(tagger, "raw_tags", raw)
    model = next(m for m in client.get("/api/image-models").json() if "lookcheck-test" in m["files"][0])
    ann = client.post("/api/characters", json={"name": "Ann", "look": "adult, woman, pink hair, green eyes"}).json()
    db.set_setting("face_fix", False)
    try:
        p = {"model_id": model["id"], "prompt": "cafe", "negative": "", "batch": 1, "seed": 5,
             "style": "anime", "character_ids": [ann["id"]], "loras": []}
        job = wait_job(client, client.post("/api/images/jobs", json=p).json()["id"])
        return job, len(runs)
    finally:
        db.set_setting("face_fix", True)


def test_good_picture_is_kept(client, monkeypatch):
    job, runs = _run(client, monkeypatch, [["pink_hair", "green_eyes", "1girl"]])
    assert job["state"] == "done", job
    assert runs == 1 and job["look_check"]["redrawn"] is False and job["look_check"]["best"] == 1.0
    assert job["images"][0]["params"]["look_match"] == 1.0


def test_wrong_look_is_drawn_again(client, monkeypatch):
    from burrow import images as _im
    monkeypatch.setattr(_im, "extra_draws", lambda: True)  # 2026-12-19 redraws are a switch now
    job, runs = _run(client, monkeypatch, [["blue_hair", "green_eyes"], ["pink_hair", "green_eyes"]])
    assert job["state"] == "done", job
    assert runs == 2 and job["look_check"]["redrawn"] is True and job["look_check"]["best"] == 1.0


def test_switched_off(client, monkeypatch):
    from burrow import db
    db.set_setting("look_check", False)
    try:
        job, runs = _run(client, monkeypatch, [["blue_hair"]])
        assert runs == 1 and "look_check" not in job
    finally:
        db.set_setting("look_check", True)


def test_one_picture_by_default(client, monkeypatch):
    """2026-12-19 (Ben): "make 1 good one". A look that misses is scored but not drawn again, and chat pictures are one each."""
    from burrow import db, pictures
    db.set_setting("extra_draws", False)
    db.set_setting("chat_pick4", None)
    job, runs = _run(client, monkeypatch, [["blue_hair", "green_eyes"], ["pink_hair", "green_eyes"]])
    assert job["state"] == "done", job
    assert runs == 1 and job["look_check"]["redrawn"] is False
    assert pictures.chat_batch() == 1
