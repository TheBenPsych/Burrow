"""v0.64.0 ComfyUI workflows as a simple form, through the fake ComfyUI."""
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors

UI = {"nodes": [
    {"id": 4, "type": "CheckpointLoaderSimple", "widgets_values": ["recipe_test.safetensors"], "inputs": []},
    {"id": 6, "type": "CLIPTextEncode", "widgets_values": ["a lighthouse at dusk"], "inputs": [{"name": "clip", "link": 3}]},
    {"id": 7, "type": "CLIPTextEncode", "widgets_values": ["blurry"], "inputs": [{"name": "clip", "link": 5}]},
    {"id": 5, "type": "EmptyLatentImage", "widgets_values": [512, 512, 1], "inputs": []},
    {"id": 3, "type": "KSampler", "widgets_values": [42, "randomize", 20, 7, "euler", "normal", 1],
     "inputs": [{"name": "model", "link": 1}, {"name": "positive", "link": 4}, {"name": "negative", "link": 6},
                {"name": "latent_image", "link": 2}]},
    {"id": 8, "type": "VAEDecode", "widgets_values": [], "inputs": [{"name": "samples", "link": 7}, {"name": "vae", "link": 8}]},
    {"id": 9, "type": "SaveImage", "widgets_values": ["out"], "inputs": [{"name": "images", "link": 9}]},
    {"id": 10, "type": "Note", "widgets_values": ["hello"]},
], "links": [[1, 4, 0, 3, 0, "MODEL"], [2, 5, 0, 3, 3, "LATENT"], [3, 4, 1, 6, 0, "CLIP"], [4, 6, 0, 3, 1, "CONDITIONING"],
             [5, 4, 1, 7, 0, "CLIP"], [6, 7, 0, 3, 2, "CONDITIONING"], [7, 3, 0, 8, 0, "LATENT"], [8, 4, 2, 8, 1, "VAE"],
             [9, 8, 0, 9, 0, "IMAGE"]]}


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")


def test_reads_ui_format_into_a_form():
    from burrow import recipes
    api = recipes.to_api(UI)
    assert api["3"]["inputs"]["positive"] == ["6", 0] and api["3"]["inputs"]["seed"] == 42
    labels = {f["label"]: f for f in recipes.fields(api)}
    assert labels["What to draw"]["value"] == "a lighthouse at dusk" and labels["Things to avoid"]["value"] == "blurry"
    assert {"Width", "Height", "Steps"} <= set(labels)
    with pytest.raises(Exception) as e:
        recipes.to_api({"nodes": [{"id": 1, "type": "SomeCustomNode"}], "links": []})
    assert "Export (API)" in str(e.value.detail)


def test_import_missing_model_then_run(client):
    from burrow import config, db
    r = client.post("/api/recipes", json={"name": "Lighthouse", "workflow": UI}).json()
    assert r["files"][0]["have"] is False
    assert client.post(f"/api/recipes/{r['id']}/run", json={}).status_code == 409
    write_safetensors(config.kind_dir("checkpoint") / "recipe_test.safetensors", {"some.weight": None})
    try:
        key = next(f"{f['node']}.{f['input']}" for f in r["fields"] if f["label"] == "What to draw")
        job = client.post(f"/api/recipes/{r['id']}/run", json={"values": {key: "a red barn"}}).json()
        deadline = time.time() + 40
        while time.time() < deadline:
            j = client.get(f"/api/recipes/jobs/{job['id']}").json()
            if j["state"] in ("done", "error", "cancelled"):
                break
            time.sleep(0.1)
        assert j["state"] == "done", j
        im = db.get_image(j["result"]["images"][0])
        assert im["prompt"] == "a red barn"
        db.delete_image(im["id"])
        (config.GALLERY_DIR / im["file"]).unlink(missing_ok=True)
    finally:
        (config.kind_dir("checkpoint") / "recipe_test.safetensors").unlink(missing_ok=True)
        client.delete(f"/api/recipes/{r['id']}")
