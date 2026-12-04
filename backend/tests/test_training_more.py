"""v0.53.0: train from your own pictures, train on any model (the family's base), pick the best save, two styles."""
import base64
import io
import json
import os

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL
from test_training import _locked, _model, wait_state


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "more-janku.safetensors", SDXL)
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "illustrious-xl-base.safetensors", SDXL)
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "more-juggernaut.safetensors", SDXL)
    names = ["more-janku", "illustrious-xl-base", "more-juggernaut"]
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        import time
        from burrow import images
        for j in images.manager.list():  # the save comparison queued pictures: don't leave them for later tests
            images.manager.cancel(j["id"])
        for _ in range(100):
            if not images.manager.busy():
                break
            time.sleep(0.1)
        c.post("/api/images/stop-engine")
        for n in names:  # later tests pick the newest model: leave the set as it was
            (config.IMAGE_DIR / "checkpoints" / f"{n}.safetensors").unlink(missing_ok=True)
        c.post("/api/image-models/scan")


def _png() -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (64, 96), (200, 120, 90)).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_own_pictures_base_model_saves_and_two_styles(client, monkeypatch):
    from burrow import db, lineage, training
    ch = client.post("/api/characters", json={"name": "Tove", "look": "adult, young woman, red hair, green eyes"}).json()
    info = client.get(f"/api/characters/{ch['id']}/training").json()
    assert info["not_ready"] == "no_lock" and not info["ready"]
    # your own pictures, no locked look needed
    for _ in range(11):
        s = client.post(f"/api/characters/{ch['id']}/training/upload", json={"data": _png()}).json()
    assert len(s["picked"]) == 11 and s["uploads"] == 11
    im = db.get_image(s["image_ids"][0])
    assert im["params"]["uploaded"] and im["params"]["training_upload"] == ch["id"]
    assert client.get(f"/api/characters/{ch['id']}/training").json()["ready"]
    bad = client.post(f"/api/characters/{ch['id']}/training/upload", json={"data": "data:image/png;base64,bm90"})
    assert bad.status_code == 400
    # the models it can train on, with the family base marked
    tm = {m["name"]: m for m in client.get("/api/training").json()["train_models"]}
    assert tm["illustrious-xl-base"]["is_base"] and not tm["more-janku"]["is_base"]
    janku = _model(client, "more-janku")
    db.update_model_meta(janku["id"], {**janku["meta"], "base_model": "Illustrious"})
    base = _model(client, "illustrious-xl-base")
    s = client.post(f"/api/characters/{ch['id']}/training/start",
                    json={"trigger": "tove_look", "steps": 300, "base_model_id": base["id"]}).json()
    s = wait_state(client, ch["id"], ["done", "error"])
    assert s["state"] == "done", s
    seen = json.loads(open(os.environ["FAKE_TRAIN_SEEN"]).read())
    assert seen["args"]["save_every_n_steps"] == "100"
    assert all(c.startswith("tove_look, adult, young woman, red hair") for c in seen["captions"])
    c = db.get_character(ch["id"])
    lora = db.get_model(c["trained"]["lora_id"])
    assert lora["meta"]["base_model_id"] == base["id"] and c["trained"]["tree"] == "illustrious"
    assert lineage.fit(lora, db.get_model(janku["id"])) == "good"  # works on the rest of the family
    # two saves along the way plus the final one; the saves are hidden from the LoRA list
    assert [x["step"] for x in s["saves"]] == [100, 200, 300]
    listed = {m["id"] for m in client.get("/api/image-models").json()}
    assert s["saves"][0]["lora_id"] not in listed and lora["id"] in listed
    from burrow import images
    drawn = []  # the comparison only queues pictures; don't really draw them (a slow runner would still be busy later)
    monkeypatch.setattr(images.manager, "start", lambda p: drawn.append(p) or {"id": f"cmp{len(drawn)}", "state": "queued"})
    s = client.post(f"/api/characters/{ch['id']}/training/compare").json()
    assert len(drawn) == 3 and len({p["seed"] for p in drawn}) == 1
    assert all(x.get("job_id") for x in s["saves"])
    s = client.post(f"/api/characters/{ch['id']}/training/use-save", json={"lora_id": s["saves"][0]["lora_id"]}).json()
    assert db.get_character(ch["id"])["trained"]["lora_id"] == s["saves"][0]["lora_id"]
    assert client.post(f"/api/characters/{ch['id']}/training/use-save", json={"lora_id": "nope"}).status_code == 404
    first = db.get_character(ch["id"])["trained"]["lora_id"]
    # a second style: trained on a realistic model, the anime look is kept next to it
    real = _model(client, "more-juggernaut")
    db.update_model_meta(real["id"], {**real["meta"], "base_model": "SDXL 1.0"})
    client.delete(f"/api/characters/{ch['id']}/training")
    for _ in range(10):
        client.post(f"/api/characters/{ch['id']}/training/upload", json={"data": _png()})
    client.post(f"/api/characters/{ch['id']}/training/start", json={"trigger": "tove_real", "steps": 120,
                                                                     "base_model_id": real["id"]})
    s = wait_state(client, ch["id"], ["done", "error"])
    assert s["state"] == "done", s
    c = db.get_character(ch["id"])
    assert c["trained"]["tree"] == "sdxl" and [x["lora_id"] for x in c["trained"]["styles"]] == [first]
    assert training.trained_lora(c, real["id"])["trigger"] == "tove_real"
    assert training.trained_lora(c, janku["id"])["trigger"] == "tove_look"  # the anime look on an anime model
    info = client.get(f"/api/characters/{ch['id']}/training").json()
    assert info["styles"][0]["tree"] == "illustrious"
