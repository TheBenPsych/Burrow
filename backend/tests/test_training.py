"""Stage 6: training a character's look (practice pictures → picking → captions → trainer → LoRA attached)."""
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf, write_safetensors
from test_images import FLUX_DEV, SDXL, last_prompt


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "train-base.safetensors", SDXL)
    write_safetensors(config.IMAGE_DIR / "diffusion_models" / "train-flux.safetensors", FLUX_DEV)
    write_gguf(config.LLM_DIR / "someone__Train-GGUF" / "train-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def _model(client, stem):
    return next(m for m in client.get("/api/image-models").json() if m["files"][0].startswith(stem))


def _locked(client, name="Maren", stem="train-base"):
    from burrow import config, db
    m = _model(client, stem)
    (config.GALLERY_DIR / f"{name}-lock.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    img = db.add_image(f"{name}-lock.png", 832, 1216, "x", {"model_id": m["id"], "style": "anime", "seed": 7,
                                                           "user_prompt": "portrait, upper body"})
    ch = client.post("/api/characters", json={"name": name, "look": "adult, old woman, silver hair, long braid, scar on cheek"}).json()
    assert client.post(f"/api/characters/{ch['id']}/lock-look", json={"image_id": img["id"]}).status_code == 200
    return ch, img


def wait_state(client, cid, states, timeout=60):
    deadline = time.time() + timeout
    s = None
    while time.time() < deadline:
        s = client.get(f"/api/characters/{cid}/training").json()["session"]
        if s and s["state"] in states:
            if s["state"] in ("done", "error", "cancelled"):
                # The run says done before its clean-up ends (deleting the run folder takes a few tries on Windows).
                # Until then a new start is refused as "already training", so wait for the clean-up too.
                from burrow import training
                task = training.trainer.task
                while task and not task.done() and time.time() < deadline:
                    time.sleep(0.05)
            return s
        time.sleep(0.1)
    raise AssertionError(f"training stuck: {s}")


def test_parse_trainer_output():
    from burrow import training
    p = training.parse_line("steps:  27%|##7       | 412/1500 [10:12<23:04,  1.27s/it, avr_loss=0.0812]")
    assert p == {"step": 412, "steps": 1500, "eta_s": 23 * 60 + 4, "sec_per_step": 1.27, "loss": 0.0812}
    p = training.parse_line("steps:   1%|          | 3/800 [00:04<1:02:10,  2.00it/s]")
    assert p["eta_s"] == 3730 and p["sec_per_step"] == 0.5
    assert training.parse_line("INFO caching latents.")["phase"].startswith("Studying")
    assert training.parse_line("100%|####| 3/3 [00:00<00:00]") == {}  # other progress bars aren't training steps


def test_trigger_goes_after_adult():
    from burrow import training
    assert training.with_trigger("adult, old woman, braid", "maren_burrow") == "adult, maren_burrow, old woman, braid"
    assert training.with_trigger("old woman", "m") == "m, old woman"
    assert training.with_trigger("adult, m, braid", "m") == "adult, m, braid"
    assert training.default_trigger("Old Maren!") == "old_maren_burrow"


def test_needs_a_locked_sdxl_look(client):
    ch = client.post("/api/characters", json={"name": "Nolook", "look": "adult, man"}).json()
    r = client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 4})
    assert r.status_code == 400 and "Lock" in r.json()["detail"]
    flux, _ = _locked(client, "Fluxy", "train-flux")
    info = client.get(f"/api/characters/{flux['id']}/training").json()
    assert info["ready"] is False and info["not_ready"] == "wrong_family"
    r = client.post(f"/api/characters/{flux['id']}/training/collect", json={"count": 4})
    assert r.status_code == 400 and "SDXL" in r.json()["detail"]


def test_train_a_look_end_to_end(client, monkeypatch):
    from burrow import config, db, hold, training
    ch, lock = _locked(client)
    s = client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 6}).json()
    assert s["state"] == "collecting" and s["want"] == 6 and lock["id"] in s["picked"]
    s = wait_state(client, ch["id"], ["picking"])
    assert len(s["image_ids"]) == 7 and len(s["picked"]) == 7
    # practice pictures use the locked look and different ideas
    prompts = {db.get_image(i)["params"]["user_prompt"] for i in s["image_ids"][1:]}
    assert len(prompts) == 3 and all("portrait" in p or "body" in p or "shot" in p or "close-up" in p for p in prompts)
    # too few pictures
    r = client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 100})
    assert r.status_code == 400 and "at least 10" in r.json()["detail"]
    client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 6})
    s = wait_state(client, ch["id"], ["picking"])
    assert len(s["image_ids"]) == 13
    more = {db.get_image(i)["params"]["user_prompt"] for i in s["image_ids"][7:]}
    assert not more & prompts  # "Make more" carries on with new ideas
    # untick two
    keep = s["image_ids"][:-2]
    s = client.put(f"/api/characters/{ch['id']}/training/pick", json={"image_ids": keep + ["not-a-picture"]}).json()
    assert s["picked"] == keep
    # train
    s = client.post(f"/api/characters/{ch['id']}/training/start",
                    json={"trigger": "maren look!", "preset": "quick", "steps": 120, "strength": 0.7}).json()
    assert s["state"] in ("preparing", "training") and s["trigger"] == "maren_look"
    s = wait_state(client, ch["id"], ["done", "error"])
    assert s["state"] == "done", s
    assert not hold.busy()
    seen = json.loads(open(os.environ["FAKE_TRAIN_SEEN"]).read())
    assert seen["images"] == 11 and seen["base_exists"]
    assert all(c.startswith("maren_look, adult, old woman, silver hair") for c in seen["captions"])
    assert "network_train_unet_only" in seen["flags"] and seen["args"]["max_train_steps"] == "120"
    assert seen["args"]["network_dim"] == "16" and seen["args"]["network_alpha"] == "8"
    assert " " not in seen["args"]["pretrained_model_name_or_path"]
    # the LoRA is installed and attached
    c = db.get_character(ch["id"])
    t = c["trained"]
    lora = db.get_model(t["lora_id"])
    assert lora["kind"] == "lora" and lora["meta"]["trained_words"] == ["maren_look"] and t["strength"] == 0.7
    assert (config.kind_dir("lora") / lora["files"][0]).exists()
    for _ in range(50):  # tidied in the background (slower on Windows)
        if not (training.TRAIN_DIR / ch["id"] / "run").exists():
            break
        time.sleep(0.1)
    assert not (training.TRAIN_DIR / ch["id"] / "run").exists()  # cached files tidied away
    # every picture of her now uses it, with the trigger word
    r = client.post(f"/api/characters/{ch['id']}/picture", json={"prompt": "cooking", "batch": 1}).json()
    from test_images import wait_job
    j = wait_job(client, r["id"])
    assert j["state"] == "done"
    assert any(lo["id"] == lora["id"] and lo["strength"] == 0.7 for lo in j["params"]["loras"])
    text = json.dumps(last_prompt())
    assert "adult, maren_look, old woman" in text and lora["files"][0] in text
    # turning it off / strength
    info = client.put(f"/api/characters/{ch['id']}/trained", json={"strength": 0.5, "off": True}).json()
    assert info["trained"]["strength"] == 0.5 and info["trained"]["off"] is True
    from burrow import cards
    assert not cards.apply_locked_looks({"character_ids": [ch["id"]], "loras": [], "model_id": c["look_recipe"]["model_id"]})["loras"]
    client.put(f"/api/characters/{ch['id']}/trained", json={"off": False})
    # not added to a Flux picture (wrong kind of model)
    flux = _model(client, "train-flux")
    assert not cards.apply_locked_looks({"character_ids": [ch["id"]], "loras": [], "model_id": flux["id"]})["loras"]
    # unlocking the look keeps the trained LoRA
    client.delete(f"/api/characters/{ch['id']}/lock-look")
    assert db.get_character(ch["id"])["trained"]["lora_id"] == lora["id"]
    assert client.delete(f"/api/characters/{ch['id']}/trained").json()["trained"] == {}
    # learned speed is remembered for the next estimate
    assert db.get_setting("train_sec_per_step", None) is not None


def test_training_holds_the_card_and_cancels(client, monkeypatch):
    from burrow import db, hold
    ch, _ = _locked(client, "Daichi")
    client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 10})
    wait_state(client, ch["id"], ["picking"])
    monkeypatch.setenv("FAKE_TRAIN_DELAY", "0.05")
    # a chat model is loaded: training puts it away first and remembers it for later
    llm_id = next(m["id"] for m in client.get("/api/models").json() if "Train" in m["repo"] or "train" in m["name"].lower())
    assert client.post(f"/api/models/{llm_id}/load", json={"ctx": 4096}).status_code == 200
    client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 400})
    s = wait_state(client, ch["id"], ["training"])
    deadline = time.time() + 20
    while time.time() < deadline and not (s.get("progress") or {}).get("step"):
        time.sleep(0.1)
        s = client.get(f"/api/characters/{ch['id']}/training").json()["session"]
    assert s["progress"]["step"] > 0 and s["progress"]["steps"] == 400 and "eta_s" in s["progress"]
    sysinfo = client.get("/api/system").json()
    assert sysinfo["llm"]["state"] == "idle" and sysinfo["training"]["name"] == "Daichi"
    assert sysinfo["chat_swapped_out"]["model_id"] == llm_id
    # nothing else may take the card meanwhile
    r = client.post(f"/api/models/{llm_id}/load", json={"ctx": 4096})
    assert r.status_code == 409 and r.json()["code"] == "training"
    r = client.post(f"/api/characters/{ch['id']}/picture", json={"batch": 1}).json()
    from test_images import wait_job
    j = wait_job(client, r["id"])
    assert j["state"] == "error" and j["code"] == "training" and "training Daichi" in j["error"]
    # a second training waits its turn
    r = client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 100})
    assert r.status_code == 409
    client.post(f"/api/characters/{ch['id']}/training/cancel")
    s = wait_state(client, ch["id"], ["cancelled"], timeout=20)
    assert not hold.busy() and not db.get_character(ch["id"])["trained"]
    assert client.get("/api/system").json()["training"] is None


def test_out_of_memory_is_explained(client, monkeypatch):
    ch, _ = _locked(client, "Oomy")
    client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 10})
    wait_state(client, ch["id"], ["picking"])
    monkeypatch.setenv("FAKE_TRAIN_FAIL", "oom")
    client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 100})
    s = wait_state(client, ch["id"], ["error"])
    assert "ran out of memory" in s["error"] and "Pictures at a time" in s["error"]
    assert "LoRA trainer log" in client.post("/api/diagnostics", json={}).json()["text"]
    # start over
    assert client.delete(f"/api/characters/{ch['id']}/training").json()["ok"]
    assert client.get(f"/api/characters/{ch['id']}/training").json()["session"] is None


def test_overview_lists_characters(client):
    o = client.get("/api/training").json()
    assert o["installed"] and o["presets"]["normal"]["passes"] == 90 and o["defaults"]["rank"] == 16
    assert any(c["name"] == "Maren" for c in o["characters"])


def test_outfit_is_kept_apart_from_the_person():
    from burrow import training
    look = "adult, old woman, silver hair, scar on cheek, white long-sleeved shirt, blue denim overalls, red wool scarf"
    person, outfit = training.split_look(look)
    assert person == "adult, old woman, silver hair, scar on cheek"
    assert outfit == "white long-sleeved shirt, blue denim overalls, red wool scarf"
    assert training.look_for(look, "smile, kitchen") == look
    assert training.look_for(look, "red scarf blowing in the wind, cliff") == look  # her own clothes: keep the outfit
    assert training.look_for(look, "black dress, ballroom") == person
    assert training.look_for(look, "adult, nude, completely nude, bath") == person
    assert training.look_for("adult, man, short hair, silver ring", "kimono") == "adult, man, short hair, silver ring"


def test_varied_outfits_practice_set(client):
    from burrow import db
    ch, _ = _locked(client, "Varia")
    s = client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 8, "outfits": "varied_nsfw"}).json()
    assert s["outfits"] == "varied_nsfw"
    s = wait_state(client, ch["id"], ["picking"])
    prompts = [db.get_image(i)["params"]["user_prompt"] for i in s["image_ids"][1:]]
    assert sum(p.startswith("adult, ") for p in prompts) >= 4  # three in four wear something else
    other = next(i for i in s["image_ids"][1:] if db.get_image(i)["params"]["user_prompt"].startswith("adult, "))
    from burrow.training import trainer
    cap = trainer.caption(db.get_character(ch["id"]), db.get_image(other), "varia_burrow")
    assert cap.startswith("varia_burrow, adult, old woman, silver hair, long braid, scar on cheek, ")
    assert client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 2, "outfits": "bogus"}).status_code == 422


def test_uncensored_set_covers_every_clothing_state():
    from burrow import training
    wear = [training.outfit_for(k, "varied_nsfw") for k in range(12)]  # 24 pictures = 12 batches of 2
    assert wear.count(training.NUDE) == 3 and wear.count("") == 3
    assert len({w for w in wear if w in training.PARTLY}) == 3
    assert all(training.outfit_for(k, "same") == "" for k in range(12))
    assert not any(training.NUDE in training.outfit_for(k, "varied") for k in range(12))
    look = "adult, young woman, silver hair, scar on cheek, white shirt, red knit scarf"
    cap_look = training.look_for(look, f"adult, {training.NUDE}, full body")
    assert "shirt" not in cap_look and "scarf" not in cap_look and "silver hair" in cap_look


def test_uncensored_refused_for_underage_looks(client):
    from burrow import training
    assert training.minor_coded("adult, schoolgirl, pink hair")
    assert training.minor_coded("girl, 16 years old")
    assert not training.minor_coded("adult, young woman, baby blue eyes, minor scar")
    ch, _ = _locked(client, "Tamsin")
    from burrow import db
    db.update_character(ch["id"], {**db.get_character(ch["id"]), "look": "loli, pink hair"})
    r = client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 2, "outfits": "varied_nsfw"})
    assert r.status_code == 400 and "underage" in r.json()["detail"]


def test_length_follows_the_number_of_pictures():
    from burrow import training
    assert training.preset_steps("normal", 19, 2) == 855  # 90 passes over 19 pictures, 2 at a time
    assert training.preset_steps("quick", 19, 2) == 475
    assert training.preset_steps("quick", 10, 4) == 300  # never too short
    assert training.preset_steps("thorough", 60, 1) == 4000  # never endless


def test_fast_mode_falls_back_to_the_memory_saver(client, monkeypatch):
    from burrow import gpu, training
    ch, _ = _locked(client, "Speedy")
    client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 10})
    wait_state(client, ch["id"], ["picking"])
    # a 48 GB card: clearly room for fast mode (a 24 GB card keeps the memory saver at 2 pictures at a time)
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "total_mb": 49152, "used_mb": 600})
    monkeypatch.setenv("FAKE_TRAIN_FAIL", "oom_fast")
    client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 100})
    s = wait_state(client, ch["id"], ["done", "error"])
    assert s["state"] == "done", s
    assert s["settings"]["fast"] is False
    log = training.LOG_FILE.read_text()
    assert "fast (no memory saver)" in log and "starting again with the memory saver" in log
    seen = json.loads(open(os.environ["FAKE_TRAIN_SEEN"]).read())
    assert "gradient_checkpointing" in seen["flags"]
    # plenty of room and no trouble: trains without the memory saver
    monkeypatch.setenv("FAKE_TRAIN_FAIL", "")
    r = client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 100})
    assert r.status_code == 200, r.text
    s = wait_state(client, ch["id"], ["done", "error"])
    assert s["state"] == "done" and s["settings"]["fast"] is True
    assert "gradient_checkpointing" not in json.loads(open(os.environ["FAKE_TRAIN_SEEN"]).read())["flags"]


def test_fast_mode_that_crawls_restarts_with_the_memory_saver(client, monkeypatch):
    """Windows spills a full card into RAM instead of failing: steps crawl. Burrow notices, starts again with the memory
    saver, and never uses fast mode on this PC again. A crawling speed isn't learned for later estimates."""
    from burrow import db, gpu, training
    ch, _ = _locked(client, "Crawly")
    client.post(f"/api/characters/{ch['id']}/training/collect", json={"count": 10})
    wait_state(client, ch["id"], ["picking"])
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "total_mb": 49152, "used_mb": 600})
    monkeypatch.setattr(training, "SEC_PER_STEP", 0.02)
    monkeypatch.setenv("FAKE_TRAIN_FAIL", "spill_fast")
    db.set_setting("train_no_fast", False)
    before = db.get_setting("train_sec_per_step", None)
    client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 100})
    s = wait_state(client, ch["id"], ["done", "error"])
    assert s["state"] == "done", s
    assert s["settings"]["fast"] is False
    assert "graphics card full in fast mode" in training.LOG_FILE.read_text()
    assert "gradient_checkpointing" in json.loads(open(os.environ["FAKE_TRAIN_SEEN"]).read())["flags"]
    assert db.get_setting("train_no_fast", False) is True
    assert db.get_setting("train_sec_per_step", None) == before or \
        float(db.get_setting("train_sec_per_step")) <= training.SPILL_FACTOR * 0.02 * 2
    # next time: straight to the memory saver
    monkeypatch.setenv("FAKE_TRAIN_FAIL", "")
    r = client.post(f"/api/characters/{ch['id']}/training/start", json={"steps": 100})
    assert r.status_code == 200, r.text
    s = wait_state(client, ch["id"], ["done", "error"])
    assert s["state"] == "done" and s["settings"]["fast"] is False
    db.set_setting("train_no_fast", False)


def test_missing_trainer_part_is_explained():
    # v0.33.8: this message used to crash (it read a variable that didn't exist), hiding the real error
    from burrow import training
    msg = training._explain(["Traceback", "ModuleNotFoundError: No module named 'xformers'"], 1)
    assert "missing a part" in msg
    assert "code 2" in training._explain(["some other problem"], 2)
