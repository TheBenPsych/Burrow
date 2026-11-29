import base64

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf, write_safetensors
from test_images import SDXL, SDXL_LORA, last_prompt, classes, wait_job


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "tools-sdxl.safetensors", SDXL)
    write_safetensors(config.IMAGE_DIR / "loras" / "tools-lora.safetensors", SDXL_LORA)
    write_gguf(config.LLM_DIR / "someone__Tools-GGUF" / "tools-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def _model(client, f):
    return next(m for m in client.get("/api/image-models").json() if m["files"][0] == f)


def _first_picture(client):
    m = _model(client, "tools-sdxl.safetensors")
    lo = _model(client, "tools-lora.safetensors")
    ch = client.post("/api/characters", json={"name": "Aya", "look": "adult, woman, red hair"}).json()
    j = client.post("/api/images/jobs", json={"model_id": m["id"], "prompt": "a knight", "width": 832, "height": 1216,
                                               "seed": 7, "loras": [{"id": lo["id"], "strength": 0.7}],
                                               "character_ids": [ch["id"]]}).json()
    j = wait_job(client, j["id"])
    assert j["state"] == "done", j
    return j["images"][0], ch


def test_redo_tools_build_the_right_jobs(client):
    img, ch = _first_picture(client)
    more = wait_job(client, client.post(f"/api/images/{img['id']}/redo", json={"mode": "more"}).json()["id"])
    assert more["state"] == "done" and more["batch"] == 4 and more["params"]["prompt"] == "a knight"
    assert more["params"]["loras"][0]["strength"] == 0.7 and more["params"]["character_ids"] == [ch["id"]]

    up = wait_job(client, client.post(f"/api/images/{img['id']}/redo", json={"mode": "upscale"}).json()["id"])
    assert up["state"] == "done"
    assert (up["params"]["width"], up["params"]["height"]) == (1408, 2048)  # 2x, capped at 2048
    assert up["params"]["seed"] == 7 and up["params"]["denoise"] == 0.35

    # a tiny white-on-black PNG as the painted area
    from test_cards import _png_with
    mask = "data:image/png;base64," + base64.b64encode(_png_with({})).decode()
    r = client.post(f"/api/images/{img['id']}/redo", json={"mode": "repaint", "mask": mask, "fix": "face"})
    rep = wait_job(client, r.json()["id"])
    assert rep["state"] == "done", rep
    assert rep["params"]["prompt"].startswith("detailed face") and rep["params"]["denoise"] == 0.45
    flow = last_prompt()
    assert {"LoadImageMask", "GrowMask", "SetLatentNoiseMask", "ImageCompositeMasked", "RepeatImageBatch"} <= set(classes(flow))
    assert client.post(f"/api/images/{img['id']}/redo", json={"mode": "repaint"}).status_code == 400


def test_queue_eta_learns_speed(client):
    from burrow import db
    speeds = db.get_setting("image_speed", {})
    m = _model(client, "tools-sdxl.safetensors")
    assert speeds.get(m["id"]), speeds  # learned from the jobs above
    ids = [client.post("/api/images/jobs", json={"model_id": m["id"], "prompt": f"q{i}"}).json()["id"] for i in range(2)]
    jobs = {j["id"]: j for j in client.get("/api/images/jobs").json()}
    waiting = [jobs[i] for i in ids if jobs[i]["state"] in ("queued", "preparing", "running")]
    assert all(j.get("wait_s") is not None for j in waiting)
    for i in ids:
        wait_job(client, i)


def test_gallery_filters(client):
    chars = {c["name"]: c for c in client.get("/api/characters").json()}
    aya = chars["Aya"]["id"]
    by_char = client.get(f"/api/images?character={aya}").json()
    assert by_char and all(aya in (g["params"].get("character_ids") or []) for g in by_char)
    assert client.get("/api/images?q=knight").json()
    assert client.get("/api/images?q=zzzznothing").json() == []


def test_prompt_helper_and_wardrobe(client):
    from burrow import cards, db
    from burrow.image_tools import clean_helper_reply, wants_tags
    assert clean_helper_reply("Tags: 1girl, red hair, red hair, sword.", True) == "1girl, red hair, sword"
    m = db.get_model(_model(client, "tools-sdxl.safetensors")["id"])
    assert wants_tags(m, None) and not wants_tags({"meta": {"family": "flux"}}, None)
    client.post("/api/images/stop-engine")
    mid = next(x["id"] for x in client.get("/api/models").json() if "Tools" in x["repo"])
    client.post(f"/api/models/{mid}/load", json={"ctx": 4096})
    r = client.post("/api/images/prompt-helper", json={"text": "a girl with a sword in the rain", "model_id": m["id"]})
    assert r.status_code == 200 and r.json()["kind"] == "tags" and r.json()["prompt"]
    client.post("/api/models/unload")
    ch = client.post("/api/characters", json={"name": "Kei", "look": "adult, man",
                                               "wardrobe": {"outfits": [{"name": "Armor", "tags": "silver plate armor"}],
                                                            "expressions": [{"name": "Angry", "tags": "angry, frown"}]}}).json()
    assert ch["wardrobe"]["outfits"][0]["name"] == "Armor"
    p = cards.picture_params(db.get_character(ch["id"]), cards.PictureIn(model_id=m["id"], outfit="Armor", expression="Angry"))
    assert p["prompt"].startswith("silver plate armor, angry, frown, portrait")
