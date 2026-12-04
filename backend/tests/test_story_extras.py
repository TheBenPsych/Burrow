"""v0.40.0: pictures that move inside a story, and the AI drawing a comic's missing panels."""
import time

import pytest
from fastapi.testclient import TestClient

from test_images import SDXL
from test_video import UMT5, VAE, WAN_5B, WAN_I2V, WAN_LORA, gallery_picture, put


@pytest.fixture(scope="module")
def client():
    from burrow import main, video
    put("checkpoints", "story-extras.safetensors", SDXL)
    for key, f in video.FILES.items():
        if not key.startswith("i2v") and key not in ("umt5", "vae21"):
            continue
        keys = {"diffusion_model": WAN_5B if key == "ti2v_5b" else WAN_I2V, "lora": WAN_LORA,
                "text_encoder": UMT5, "vae": VAE}[f["kind"]]
        put({"diffusion_model": "diffusion_models", "lora": "loras", "text_encoder": "text_encoders",
             "vae": "vae"}[f["kind"]], f["file"], keys)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def story(client, replies):
    from burrow import db
    c = client.post("/api/conversations", json={}).json()
    msgs = []
    for r in replies:
        db.add_message(c["id"], "user", "Go on.")
        msgs.append(db.add_message(c["id"], "assistant", r))
    return c, msgs


def test_a_story_picture_starts_moving(client):
    from burrow import pictures, story_clips
    c, (m,) = story(client, ["The knight raises her sword as the storm breaks over the castle walls."])
    im = gallery_picture()
    pic = pictures._add(c["id"], m["id"], 100, "knight, storm", "")
    pictures._update(pic["id"], state="done", image_ids=[im["id"]])
    assert story_clips.pick_engine() == "wan22_i2v"
    r = client.post(f"/api/pictures/{pic['id']}/animate", json={}).json()
    assert r["state"] == "running"
    deadline = time.time() + 40
    while time.time() < deadline:
        clips = client.get(f"/api/conversations/{c['id']}/clips").json()
        if clips[pic["id"]]["state"] != "running":
            break
        time.sleep(0.2)
    clip = clips[pic["id"]]
    assert clip["state"] == "done", clip
    assert client.get(f"/api/videos/{clip['video_id']}/file").status_code == 200
    assert client.delete(f"/api/pictures/{pic['id']}/clip").json()["ok"]
    assert pic["id"] not in client.get(f"/api/conversations/{c['id']}/clips").json()


def test_ai_draws_the_missing_comic_panels(client, monkeypatch):
    from burrow import comic, pictures
    long = "The storm rolled over the hills and the riders came down to the river, cold and tired. " * 4
    c, msgs = story(client, [long, "Short.", long.replace("storm", "fog")])
    seen = []

    async def fake_prompt(conv, msg, model):
        seen.append(msg["id"])
        return f"riders, river, panel {len(seen)}", ""
    monkeypatch.setattr(pictures, "ai_prompt", fake_prompt)
    before = client.get(f"/api/comic/conversations/{c['id']}").json()
    assert before["missing"] == 2 and before["panels"] == []
    job = client.post(f"/api/comic/plan/conversations/{c['id']}", json={}).json()
    deadline = time.time() + 40
    while time.time() < deadline:
        job = client.get(f"/api/comic-plan/{job['id']}").json()
        d = client.get(f"/api/comic/conversations/{c['id']}").json()
        if job["state"] != "running" and not d["drawing"]:
            break
        time.sleep(0.2)
    assert job["state"] == "done" and job["started"] == 2, job
    assert seen == [msgs[0]["id"], msgs[2]["id"]]  # the short reply gets no panel
    assert d["missing"] == 0 and len(d["panels"]) == 2
    assert d["panels"][0]["caption"]  # the reply's last words are the panel's caption
    assert client.post(f"/api/comic/plan/conversations/{c['id']}", json={}).status_code == 409
    assert comic.gaps([client.get(f"/api/conversations/{c['id']}").json()]) == []
