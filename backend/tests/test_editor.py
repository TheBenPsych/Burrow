"""v0.35.0 picture editor (Qwen-Image-2.1) through the fake ComfyUI."""
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL, classes, last_prompt
from test_video import gallery_picture

QWEN = {"transformer_blocks.0.attn.to_q.weight": None, "img_in.weight": None}
TE = {"model.layers.0.self_attn.q_proj.weight": None}
VAE = {"encoder.conv_in.weight": None, "decoder.conv_in.weight": None}
LORA = {"diffusion_model.transformer_blocks.0.attn.to_q.lora_A.weight": None}


def put_files():
    from burrow import config, editor
    folders = {"diffusion_model": "diffusion_models", "lora": "loras", "text_encoder": "text_encoders", "vae": "vae"}
    keys = {"diffusion_model": QWEN, "lora": LORA, "text_encoder": TE, "vae": VAE}
    for f in editor.FILES.values():
        write_safetensors(config.IMAGE_DIR / folders[f["kind"]] / f["file"], keys[f["kind"]])


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "editor-sdxl-test.safetensors", SDXL)
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")


def wait(client, jid, timeout=40):
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = client.get(f"/api/editor/jobs/{jid}").json()
        if j["state"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError(f"edit job stuck: {j}")


def test_node_shape_reads_the_engine():
    from burrow import editor
    s = editor.node_shape({"input": {"required": {"clip": ["CLIP"], "text": ["STRING"]},
                                     "optional": {"vae": ["VAE"], "image1": ["IMAGE"], "image2": ["IMAGE"]}},
                           "output": ["CONDITIONING", "LATENT"]})
    assert s["images"] == ["image1", "image2"] and s["prompt"] == "text" and s["latent"] == 1 and s["neg"] == -1
    s = editor.node_shape({"input": {"required": {"clip": ["CLIP"], "prompt": ["STRING"]},
                                     "optional": {"images": ["COMFY_AUTOGROW_V3", {}]}}})
    assert s["images"][0] == "images.image_1" and len(s["images"]) == 10 and s["neg"] == 1 and s["latent"] == 2


def test_not_installed_then_install(client, monkeypatch):
    from burrow import downloads
    st = client.get("/api/editor").json()
    assert not st["ready"] and st["missing_mb"] > 17000 and "non-commercial" in st["licence"]
    r = client.post("/api/editor/jobs", json={"prompt": "red jacket", "image_id": "x"})
    assert r.status_code == 400 and "isn't installed" in r.json()["detail"]
    seen = []
    monkeypatch.setattr(downloads.manager, "start_image", lambda **kw: seen.append(kw) or kw)
    client.post("/api/editor/install")
    assert len(seen) == 4 and all(s["repo"] == "Comfy-Org/Qwen-Image-2.1" for s in seen)


def test_change_with_words_and_new_scene(client):
    from burrow import config, db
    put_files()
    client.post("/api/image-models/scan")
    names = {m["files"][0] for m in client.get("/api/image-models").json()}
    assert "editor-sdxl-test.safetensors" in names and not any("qwen" in n for n in names)
    assert client.get("/api/editor").json()["ready"]
    im = gallery_picture()
    before = set((config.COMFY_WORK_DIR / "input").glob("burrow_*"))
    j = wait(client, client.post("/api/editor/jobs", json={"prompt": "make her jacket red", "image_id": im["id"],
                                                           "seed": 3}).json()["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    cs = classes(p)
    assert "TextEncodeQwenImage21" in cs and cs.count("LoadImage") == 1 and "EmptyLatentImage" not in cs
    enc = next(n for n in p.values() if n["class_type"] == "TextEncodeQwenImage21")["inputs"]
    assert enc["prompt"] == "make her jacket red" and "images.image_1" in enc and enc["resolution"] == 0
    ks = next(n for n in p.values() if n["class_type"] == "KSampler")["inputs"]
    assert ks["steps"] == 8 and ks["cfg"] == 1.0 and ks["latent_image"] == [ks["positive"][0], 2]
    out = j["image"]
    assert out["params"]["edited_from"] == im["id"] and out["params"]["editor"] == "qwen_image_2.1"
    assert set((config.COMFY_WORK_DIR / "input").glob("burrow_*")) == before
    # same person, new scene: a character's portrait is the reference
    ch = client.post("/api/characters", json={"name": "Ann", "look": "pink hair"}).json()
    db.update_character(ch["id"], {"portrait": im["id"]})
    j = wait(client, client.post("/api/editor/jobs", json={"prompt": "Ann at the beach", "character_ids": [ch["id"]],
                                                           "shape": "wide"}).json()["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    lat = next(n for n in p.values() if n["class_type"] == "EmptyLatentImage")["inputs"]
    assert (lat["width"], lat["height"]) == (1216, 832)
    assert j["image"]["params"]["references"] == [im["id"]] and ch["id"] in j["image"]["params"]["character_ids"]
    # nothing to go on
    r = client.post("/api/editor/jobs", json={"prompt": "a cat"})
    assert r.status_code == 400 and "Pick a picture" in r.json()["detail"]
