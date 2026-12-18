import base64
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf, write_safetensors

SDXL = {"model.diffusion_model.input_blocks.0.0.weight": None, "model.diffusion_model.label_emb.0.0.weight": None,
        "conditioner.embedders.1.model.ln_final.weight": None, "first_stage_model.decoder.conv_in.weight": None}
SD15 = {"model.diffusion_model.input_blocks.0.0.weight": None,
        "cond_stage_model.transformer.text_model.embeddings.position_ids": None,
        "first_stage_model.decoder.conv_in.weight": None}
FLUX_DEV = {"double_blocks.0.img_attn.norm.key_norm.scale": None, "img_in.weight": None,
            "guidance_in.in_layer.weight": None}
FLUX_SCHNELL = {"double_blocks.0.img_attn.norm.key_norm.scale": None, "img_in.weight": None}
CHROMA = {"double_blocks.0.img_attn.norm.key_norm.scale": None, "distilled_guidance_layer.norms.0.scale": None}
ZIMAGE = {"cap_embedder.1.weight": [3840, 2560], "noise_refiner.0.attention.k_norm.weight": None}
SDXL_LORA = {"lora_unet_down_blocks_0_attn.lora_down.weight": None, "lora_te2_text_model_x.lora_up.weight": None}
FLUX_LORA = {"lora_unet_double_blocks_0_img_attn_proj.lora_down.weight": None}
CLIP_L = {"text_model.embeddings.position_ids": None}
T5 = {"encoder.block.0.layer.0.SelfAttention.k.weight": None}
QWEN = {"model.layers.0.mlp.down_proj.weight": None}
AE = {"encoder.down.0.block.0.conv1.weight": None, "decoder.up.0.block.0.conv1.weight": None}


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    img = config.IMAGE_DIR
    write_safetensors(img / "checkpoints" / "illu-test.safetensors", SDXL)
    write_safetensors(img / "checkpoints" / "flux-dev-unet.safetensors", FLUX_DEV)  # wrong folder on purpose
    write_safetensors(img / "diffusion_models" / "zimage-test.safetensors", ZIMAGE)
    write_safetensors(img / "loras" / "hero-style.safetensors", SDXL_LORA)
    write_gguf(config.LLM_DIR / "someone__Chat-GGUF" / "chat-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")


def wait_job(client, jid, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = next(x for x in client.get("/api/images/jobs").json() if x["id"] == jid)
        if j["state"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError(f"job stuck: {j}")


def last_prompt():
    from burrow import config
    return json.loads((config.COMFY_WORK_DIR / "last_prompt.json").read_text())


def classes(prompt):
    return [n["class_type"] for n in prompt.values()]


def model_by_file(client, name):
    return next(m for m in client.get("/api/image-models").json() if m["files"][0] == name)


def test_classify_files(tmp_path):
    from burrow import safetensors_info as st
    cases = [(SDXL, "checkpoint", "sdxl"), (SD15, "checkpoint", "sd15"), (FLUX_DEV, "diffusion_model", "flux"),
             (CHROMA, "diffusion_model", "chroma"), (ZIMAGE, "diffusion_model", "zimage"),
             (SDXL_LORA, "lora", "sdxl"), (FLUX_LORA, "lora", "flux"), (AE, "vae", ""), (T5, "text_encoder", "")]
    for i, (keys, kind, fam) in enumerate(cases):
        p = tmp_path / f"{i}.safetensors"
        write_safetensors(p, keys)
        info = st.inspect(p)
        assert (info["kind"], info["family"]) == (kind, fam), (keys, info)
    p = tmp_path / "s.safetensors"
    write_safetensors(p, FLUX_SCHNELL)
    assert st.inspect(p)["variant"] == "schnell"
    (tmp_path / "junk.safetensors").write_bytes(b"not a model")
    assert st.inspect(tmp_path / "junk.safetensors")["kind"] == "unknown"


def test_scan_sorts_hand_copied_files(client):
    from burrow import config
    models = client.get("/api/image-models").json()
    by = {m["files"][0]: m for m in models}
    assert by["illu-test.safetensors"]["kind"] == "checkpoint" and by["illu-test.safetensors"]["family"] == "sdxl"
    flux = by["flux-dev-unet.safetensors"]
    assert flux["kind"] == "diffusion_model" and flux["family"] == "flux"
    assert (config.IMAGE_DIR / "diffusion_models" / "flux-dev-unet.safetensors").exists()  # moved
    assert set(flux["missing_helpers"]) == {"clip_l", "t5xxl", "ae"}
    assert by["hero-style.safetensors"]["kind"] == "lora"
    assert by["illu-test.safetensors"]["defaults"]["width"] == 1024
    assert by["illu-test.safetensors"]["need_mb"] > 0


def test_txt2img_with_lora_and_gallery(client):
    ck = model_by_file(client, "illu-test.safetensors")
    # tell Burrow it's an Illustrious model -> clip skip 2 by default
    client.patch(f"/api/image-models/{ck['id']}", json={"family": "sdxl"})
    from burrow import db
    db.update_model_meta(ck["id"], {**db.get_model(ck["id"])["meta"], "base_model": "Illustrious"})
    lora = model_by_file(client, "hero-style.safetensors")
    job = client.post("/api/images/jobs", json={
        "model_id": ck["id"], "prompt": "a fox in a library", "negative": "blurry", "width": 832, "height": 1216,
        "batch": 2, "seed": 42, "loras": [{"id": lora["id"], "strength": 0.7}]}).json()
    j = wait_job(client, job["id"])
    assert j["state"] == "done", j
    assert len(j["images"]) == 2 and j["seed"] == 42
    p = last_prompt()
    cs = classes(p)
    assert cs.count("LoraLoader") == 1 and "CLIPSetLastLayer" in cs and "EmptyLatentImage" in cs
    ks = next(n for n in p.values() if n["class_type"] == "KSampler")["inputs"]
    assert ks["seed"] == 42 and ks["sampler_name"] == "euler_ancestral" and ks["denoise"] == 1.0
    lo = next(n for n in p.values() if n["class_type"] == "LoraLoader")["inputs"]
    assert lo["strength_model"] == 0.7 and lo["lora_name"] == "hero-style.safetensors"

    gallery = client.get("/api/images").json()
    im = next(g for g in gallery if g["id"] == j["images"][0]["id"])
    assert im["prompt"] == "a fox in a library" and im["params"]["loras"][0]["name"]
    r = client.get(f"/api/images/{im['id']}/file")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert client.patch(f"/api/images/{im['id']}", json={"favorite": True}).json()["favorite"] is True
    assert [g["id"] for g in client.get("/api/images", params={"favorites": True}).json()] == [im["id"]]

    # use it as the starting picture for image-to-image
    start = client.post(f"/api/images/{im['id']}/as-start").json()["name"]
    job = client.post("/api/images/jobs", json={"model_id": ck["id"], "prompt": "same fox, at night",
                                                "init_image": start, "denoise": 0.45}).json()
    assert wait_job(client, job["id"])["state"] == "done"
    p = last_prompt()
    assert {"LoadImage", "ImageScale", "VAEEncode"} <= set(classes(p))
    assert next(n for n in p.values() if n["class_type"] == "KSampler")["inputs"]["denoise"] == 0.45

    assert client.delete(f"/api/images/{im['id']}").json()["ok"]
    assert client.get(f"/api/images/{im['id']}/file").status_code == 404


def test_upload_start_picture(client):
    ck = model_by_file(client, "illu-test.safetensors")
    from burrow.images import png_size  # noqa: F401
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 30).decode()
    name = client.post("/api/images/upload", json={"data": f"data:image/png;base64,{png}"}).json()["name"]
    assert client.get(f"/api/images/input/{name}").status_code == 200
    assert client.post("/api/images/upload", json={"data": "data:text/html;base64,AAAA"}).status_code == 400
    assert client.post("/api/images/jobs", json={"model_id": ck["id"], "prompt": "x",
                                                 "init_image": "../../etc/passwd"}).status_code == 400


def test_flux_needs_helpers_then_works(client):
    from burrow import config
    flux = model_by_file(client, "flux-dev-unet.safetensors")
    r = client.post("/api/images/jobs", json={"model_id": flux["id"], "prompt": "castle"})
    assert r.status_code == 409 and r.json()["code"] == "missing_helpers"
    assert set(r.json()["details"]["helpers"]) == {"clip_l", "t5xxl", "ae"}
    write_safetensors(config.IMAGE_DIR / "text_encoders" / "clip_l.safetensors", CLIP_L)
    write_safetensors(config.IMAGE_DIR / "text_encoders" / "t5xxl_fp8_e4m3fn.safetensors", T5)
    write_safetensors(config.IMAGE_DIR / "vae" / "ae.safetensors", AE)
    client.post("/api/image-models/scan")
    job = client.post("/api/images/jobs", json={"model_id": flux["id"], "prompt": "castle", "width": 1000}).json()
    j = wait_job(client, job["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    cs = classes(p)
    assert {"UNETLoader", "DualCLIPLoader", "VAELoader", "FluxGuidance", "EmptySD3LatentImage"} <= set(cs)
    assert next(n for n in p.values() if n["class_type"] == "EmptySD3LatentImage")["inputs"]["width"] == 1024


def test_zimage_recipe(client):
    from burrow import config
    write_safetensors(config.IMAGE_DIR / "text_encoders" / "qwen_3_4b.safetensors", QWEN)
    client.post("/api/image-models/scan")
    z = model_by_file(client, "zimage-test.safetensors")
    assert z["defaults"]["steps"] == 8
    j = wait_job(client, client.post("/api/images/jobs", json={"model_id": z["id"], "prompt": "portrait"}).json()["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    assert "ModelSamplingAuraFlow" in classes(p)
    cl = next(n for n in p.values() if n["class_type"] == "CLIPLoader")["inputs"]
    assert cl == {"clip_name": "qwen_3_4b.safetensors", "type": "lumina2"}


def test_out_of_memory_is_explained(client):
    ck = model_by_file(client, "illu-test.safetensors")
    j = wait_job(client, client.post("/api/images/jobs", json={"model_id": ck["id"], "prompt": "TRIGGER_OOM"}).json()["id"])
    assert j["state"] == "error" and "ran out of memory" in j["error"]


def _fake_gpu(monkeypatch, used_fn):
    from burrow import gpu

    def status(max_age=0):
        used = used_fn()
        return {"available": True, "name": "RTX 3090", "total_mb": 24576, "used_mb": used, "free_mb": 24576 - used}
    monkeypatch.setattr(gpu, "status", status)


def test_auto_swap_chat_and_images(client, monkeypatch, tmp_path):
    from burrow import memfit  # v0.92.0: this test checks the estimate-based swaps; measured memory is tested in test_memfit
    monkeypatch.setattr(memfit, "remember", lambda *a, **k: None)
    from burrow import llm
    from burrow.vram import swapper
    # the GPU shows whatever our chat model is estimated to use, plus 800 MB for Windows
    _fake_gpu(monkeypatch, lambda: 800 + llm.manager.status()["est_mb"])
    chat = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Chat-GGUF")
    st = client.post(f"/api/models/{chat['id']}/load", json={"ctx": 4096}).json()
    assert st["state"] == "ready"
    # pretend the chat model is a big 27B one taking 18 GB
    monkeypatch.setattr(llm.manager, "est_mb", 18 * 1024)
    ck = model_by_file(client, "illu-test.safetensors")
    big = {"model_id": ck["id"], "prompt": "huge", "width": 2048, "height": 2048, "batch": 4}

    client.put("/api/settings", json={"auto_swap": False})
    j = wait_job(client, client.post("/api/images/jobs", json=big).json()["id"])
    assert j["state"] == "error" and j["code"] == "needs_room"
    assert client.get("/api/system").json()["llm"]["state"] == "ready"

    client.put("/api/settings", json={"auto_swap": True})
    j = wait_job(client, client.post("/api/images/jobs", json=big).json()["id"])
    assert j["state"] == "done", j
    s = client.get("/api/system").json()
    assert s["llm"]["state"] == "idle" and s["chat_swapped_out"]["model_id"] == chat["id"]
    assert s["image"]["state"] == "ready"

    assert s["last_swap"]["to"] == "image" and any("Unloading chat" in st["text"] for st in s["last_swap"]["steps"])

    # chatting again brings the chat model back. With plenty of spare RAM the image engine is parked (kept warm)
    _fake_ram(monkeypatch, tmp_path, total=24000, available=20000)
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hello again"})
    events = [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]
    assert any(e["type"] == "step" and "Swapping back" in e.get("text", "") for e in events)
    assert events[-1]["type"] == "done", events
    s = client.get("/api/system").json()
    assert s["llm"]["state"] == "ready" and s["chat_swapped_out"] is None
    assert s["image"]["state"] == "ready" and s["image"]["parked"] and s["warm"]["image_parked"]
    assert s["activity"] is None
    ls = s["last_swap"]
    assert ls["to"] == "chat" and ls["warm"] and ls["seconds"] >= 0
    assert [st["text"].split(" ")[0] for st in ls["steps"]] == ["Moving", "Loading"]

    # the next picture reuses the parked engine (no engine start) and says it's coming from RAM
    monkeypatch.setattr(llm.manager, "est_mb", 18 * 1024)
    j = wait_job(client, client.post("/api/images/jobs", json=big).json()["id"])
    assert j["state"] == "done", j
    s = client.get("/api/system").json()
    assert s["last_swap"]["warm"] and not any("Starting" in st["text"] for st in s["last_swap"]["steps"])

    # some RAM, but not enough for the image model next to chat: the engine keeps running with its model let go
    monkeypatch.setattr(llm.manager, "est_mb", 18 * 1024)
    j = wait_job(client, client.post("/api/images/jobs", json=big).json()["id"])
    assert j["state"] == "done", j
    _fake_ram(monkeypatch, tmp_path, total=24000, available=7000)
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "once more"})
    s = client.get("/api/system").json()
    assert s["llm"]["state"] == "ready" and s["image"]["state"] == "ready"
    assert s["image"]["parked"] and s["image"]["emptied"]
    assert s["warm"]["image_engine_kept"] and not s["warm"]["image_parked"]
    assert "kept only the image engine running" in s["warm"]["note"]
    assert [st["text"].split(" ")[0] for st in s["last_swap"]["steps"]] == ["Putting", "Loading"]
    assert not s["last_swap"]["warm"] and len(s["swap_history"]) >= 3
    # the next picture needs no engine start, and doesn't claim to come from RAM
    monkeypatch.setattr(llm.manager, "est_mb", 18 * 1024)
    j = wait_job(client, client.post("/api/images/jobs", json=big).json()["id"])
    assert j["state"] == "done", j
    s = client.get("/api/system").json()
    assert not any("Starting" in st["text"] or "from RAM" in st["text"] for st in s["last_swap"]["steps"])
    assert not s["last_swap"]["warm"] and not s["image"]["emptied"]

    # low on RAM: the image engine is closed completely instead of kept warm
    _fake_ram(monkeypatch, tmp_path, total=16000, available=4000)
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "and again"})
    s = client.get("/api/system").json()
    assert s["llm"]["state"] == "ready" and s["image"]["state"] == "off" and not s["image"]["parked"]
    assert "didn't fit in spare RAM" in s["warm"]["note"]
    assert not s["last_swap"]["warm"]
    client.post("/api/models/unload")


def _fake_ram(monkeypatch, tmp_path, total, available):
    from burrow import warm
    f = tmp_path / f"meminfo-{available}"
    f.write_text(f"MemTotal: {total * 1024} kB\nMemFree: 100 kB\nMemAvailable: {available * 1024} kB\n")
    monkeypatch.setattr(warm, "MEMINFO", str(f))


def test_ram_watchdog_lets_go_of_parked_model(client, monkeypatch, tmp_path):
    from burrow import comfy, warm
    from burrow.vram import swapper
    _fake_ram(monkeypatch, tmp_path, total=16000, available=15000)
    assert warm.ram() == {"total_mb": 16000, "available_mb": 15000}
    assert warm.ram_ok() and not warm.ram_ok(13000)

    async def go():
        await comfy.manager.ensure_started()
        assert await comfy.manager.park() and comfy.manager.parked
        assert not await swapper.check_ram()  # plenty of RAM: keep it
        _fake_ram(monkeypatch, tmp_path, total=16000, available=1000)
        assert await swapper.check_ram()
        assert comfy.manager.status()["state"] == "off" and not comfy.manager.parked
        assert "RAM got low" in swapper.note
    client.portal.call(go)  # on the app's own event loop
    swapper.note = ""


def test_image_engine_vram_is_read_from_the_graphics_card(client, monkeypatch):
    """ComfyUI's dynamic VRAM keeps models outside PyTorch, so its own number says ~0 while 8 GB is in use. Burrow
    must go by the card: used now, minus chat, minus what was used before the engine started."""
    from burrow import comfy, gpu
    used = {"mb": 700}
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "total_mb": 24576, "used_mb": used["mb"],
                                                        "free_mb": 24576 - used["mb"]})

    async def go():
        await comfy.manager.stop()
        await comfy.manager.ensure_started()
        assert comfy.manager.idle_mb == 700
        used["mb"] = 9000  # a model is loaded, though the engine's own count (the fake's) is 0
        assert await comfy.manager.vram_mb() == 8300
        monkeypatch.setattr(comfy.manager, "chat_mb", lambda: 300)
        assert await comfy.manager.vram_mb() == 8000
        monkeypatch.setattr(comfy.manager, "chat_mb", lambda: 0)
        assert not await comfy.manager.park(timeout=1.5)  # the card is still full: not parked yet
        assert not comfy.manager.parked
        used["mb"] = 1100  # now it has really let go (an idle engine keeps a little)
        assert await comfy.manager.park(empty=True) and comfy.manager.parked and comfy.manager.emptied
        await comfy.manager.stop()
        assert not comfy.manager.parked and not comfy.manager.emptied
    client.portal.call(go)


def test_prepare_starts_the_engine_ahead_of_the_first_picture(client, monkeypatch):
    """A chat with pictures on asks for this when it opens: the engine starts in the background if there's room."""
    import time
    from burrow import comfy, gpu
    client.portal.call(comfy.manager.stop)
    assert client.post("/api/images/prepare", json={}).json()["engine"] == "skipped"  # can't read the GPU: don't
    free = {"mb": 3000}
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "total_mb": 24576,
                                                        "used_mb": 24576 - free["mb"], "free_mb": free["mb"]})
    assert client.post("/api/images/prepare", json={}).json()["engine"] == "skipped"  # no room beside chat
    assert client.get("/api/system").json()["image"]["state"] == "off"
    free["mb"] = 20000
    assert client.post("/api/images/prepare", json={}).json()["engine"] == "starting"
    for _ in range(100):
        if client.get("/api/system").json()["image"]["state"] == "ready":
            break
        time.sleep(0.1)
    assert client.post("/api/images/prepare", json={}).json()["engine"] == "running"
    client.portal.call(comfy.manager.stop)


def test_preloader_reads_part_of_a_model_that_is_too_big(monkeypatch, tmp_path):
    from burrow import warm
    f = tmp_path / "big.gguf"
    f.write_bytes(b"x" * (96 * 1024 * 1024))
    monkeypatch.setattr(warm, "PARTIAL_MIN_MB", 16)
    _fake_ram(monkeypatch, tmp_path, total=16000, available=3072 + 40)  # 40 MB to spare for a 96 MB file
    p = warm.Preloader()
    assert not p.start([f], "test") and p.status()["last"]["state"] == "skipped"
    assert p.start([f], "test", partial=True)
    p._thread.join(10)
    last = p.status()["last"]
    assert last["state"] == "partial" and 40 <= last["read_mb"] <= 64 and last["size_mb"] == 96
    _fake_ram(monkeypatch, tmp_path, total=16000, available=3072 + 8)  # too little to be worth it
    assert not p.start([f], "test", partial=True)


def test_preloader_reads_into_spare_ram_only(monkeypatch, tmp_path):
    from burrow import warm
    f = tmp_path / "model.gguf"
    f.write_bytes(b"x" * (40 * 1024 * 1024))
    _fake_ram(monkeypatch, tmp_path, total=16000, available=3200)  # 3.2 GB free, floor is 3 GB: 40 MB fits
    p = warm.Preloader()
    assert p.start([f], "test")
    p._thread.join(10)
    assert p.status()["last"]["state"] == "done" and p.status()["last"]["read_mb"] == 40
    _fake_ram(monkeypatch, tmp_path, total=16000, available=3000)  # nothing to spare: don't even start
    assert not p.start([f], "test") and p.status()["last"]["state"] == "skipped"
    assert not p.start([tmp_path / "missing.gguf"], "test")


def test_civitai_search_and_download(client, monkeypatch):
    from burrow import civitai, config
    payload = b"x" * 10
    header = json.dumps({"lora_unet_x.lora_down.weight": {"dtype": "F16", "shape": [1], "data_offsets": [0, 0]}}).encode()
    data = len(header).to_bytes(8, "little") + header + payload
    seen = {}
    item = {"id": 77, "name": "Hero Style", "type": "LORA", "nsfw": False, "creator": {"username": "artist"},
            "stats": {"downloadCount": 5, "thumbsUpCount": 2}, "tags": ["style"],
            "modelVersions": [{"id": 701, "name": "v1", "baseModel": "Illustrious", "trainedWords": ["herostyle"],
                               "images": [{"url": "https://image.example/1.jpg", "nsfwLevel": 1}],
                               "files": [{"id": 9001, "name": "hero_style.safetensors", "type": "Model", "sizeKB": 1,
                                          "primary": True, "metadata": {"format": "SafeTensor", "fp": "fp16"},
                                          "downloadUrl": "https://civitai.test/api/download/models/701",
                                          "hashes": {"SHA256": "ABC"}},
                                         {"id": 9002, "name": "hero.pt", "type": "Model", "sizeKB": 1,
                                          "metadata": {"format": "PickleTensor"}}]}]}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v1/models":
            seen["params"] = dict(req.url.params.multi_items())
            return httpx.Response(200, json={"items": [item], "metadata": {"nextCursor": "c2"}})
        if req.url.path == "/api/v1/models/77":
            return httpx.Response(200, json=item)
        if req.url.path == "/api/download/models/701":
            seen["api_auth"] = req.headers.get("authorization")
            return httpx.Response(302, headers={"Location": "https://storage.test/files/hero?sig=1"})
        if req.url.host == "storage.test":
            seen["storage_auth"] = req.headers.get("authorization")
            return httpx.Response(200, content=data)
        return httpx.Response(404)

    monkeypatch.setattr(config, "CIVITAI_ENDPOINT", "https://civitai.test")
    monkeypatch.setattr(civitai, "transport", httpx.MockTransport(handler))
    client.put("/api/settings", json={"civitai_token": "secret-civitai-key"})
    res = client.get("/api/image-hub/civitai", params={"q": "hero", "kind": "lora"}).json()
    assert seen["params"]["query"] == "hero" and seen["params"]["nsfw"] == "true"
    m = res["items"][0]
    assert res["next"] == "c2" and m["type"] == "lora" and m["family"] == "sdxl"
    f = m["versions"][0]["files"]
    assert [x["name"] for x in f] == ["hero_style.safetensors"] and f[0]["installed"] is False

    job = client.post("/api/image-downloads", json={"source": "civitai", "civitai_model": 77,
                                                     "civitai_version": 701, "civitai_file": 9001}).json()
    for _ in range(100):
        d = next(x for x in client.get("/api/downloads").json() if x["id"] == job["id"])
        if d["state"] not in ("queued", "downloading"):
            break
        time.sleep(0.05)
    assert d["state"] == "done", d
    assert seen["api_auth"] == "Bearer secret-civitai-key"
    assert seen["storage_auth"] is None  # the key never leaves Civitai
    lora = next(x for x in client.get("/api/image-models").json() if x["id"] == job["model_id"])
    assert lora["kind"] == "lora" and lora["meta"]["trained_words"] == ["herostyle"]
    assert (config.IMAGE_DIR / "loras" / "hero_style.safetensors").exists()
    assert client.get("/api/settings").json()["civitai_token_hint"].startswith("secr")
    client.put("/api/settings", json={"civitai_token": ""})

    # a v2 comes out: Burrow notices, and one click swaps the old file for the new one
    assert client.get("/api/image-models/updates").json()[lora["id"]]["update"] is False
    v2 = json.loads(json.dumps(item["modelVersions"][0]))
    v2.update(id=702, name="v2")
    v2["files"][0].update(id=9101, name="hero_style_v2.safetensors", downloadUrl="https://civitai.test/api/download/models/701")
    item["modelVersions"].insert(0, v2)
    up = client.get("/api/image-models/updates").json()[lora["id"]]
    assert up["update"] is True and up["version_name"] == "v2" and up["fit"] == "fits"
    job = client.post(f"/api/image-models/{lora['id']}/update").json()
    for _ in range(100):
        d = next(x for x in client.get("/api/downloads").json() if x["id"] == job["id"])
        if d["state"] not in ("queued", "downloading"):
            break
        time.sleep(0.05)
    assert d["state"] == "done", d
    ids = {m["id"] for m in client.get("/api/image-models").json()}
    assert lora["id"] not in ids and job["model_id"] in ids
    assert not (config.IMAGE_DIR / "loras" / "hero_style.safetensors").exists()
    assert (config.IMAGE_DIR / "loras" / "hero_style_v2.safetensors").exists()
    assert client.delete(f"/api/models/{job['model_id']}").json()["ok"]


def test_hf_image_repo_listing(client, monkeypatch):
    from burrow import hf

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/api/models":
            assert req.url.params["pipeline_tag"] == "text-to-image"
            return httpx.Response(200, json=[{"id": "acme/cool-xl", "tags": ["stable-diffusion-xl"]}])
        if p == "/api/models/acme/cool-xl":
            return httpx.Response(200, json={"id": "acme/cool-xl", "tags": ["stable-diffusion-xl", "license:openrail"]})
        if p == "/api/models/acme/cool-xl/tree/main":
            return httpx.Response(200, json=[
                {"type": "file", "path": "coolXL_v2.safetensors", "lfs": {"size": 6_900_000_000, "oid": "a"}},
                {"type": "file", "path": "unet/diffusion_pytorch_model.safetensors", "lfs": {"size": 5, "oid": "b"}},
                {"type": "file", "path": "vae/diffusion_pytorch_model.safetensors", "lfs": {"size": 5, "oid": "c"}},
                {"type": "file", "path": "README.md", "size": 10}])
        return httpx.Response(404)

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    res = client.get("/api/image-hub/hf", params={"q": "cool"}).json()
    assert res[0]["family"] == "sdxl"
    repo = client.get("/api/image-hub/hf/repo", params={"repo": "acme/cool-xl"}).json()
    assert [f["path"] for f in repo["files"]] == ["coolXL_v2.safetensors"]
    assert repo["files"][0]["kind"] == "checkpoint" and repo["license"] == "openrail"


def test_anime_style_and_character_look(client):
    ck = model_by_file(client, "illu-test.safetensors")
    mika = client.post("/api/characters", json={"name": "Mika", "look": "young woman, long wavy pink hair, green eyes, "
                                                "mole under left eye, cream sweater, denim apron"}).json()
    assert mika["look"].startswith("young woman")
    j = wait_job(client, client.post("/api/images/jobs", json={
        "model_id": ck["id"], "style": "anime", "prompt": "reading a book, cozy cafe", "people": "1girl",
        "character_ids": [mika["id"]], "negative": "my own list", "tamer": True}).json()["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    texts = [n["inputs"]["text"] for n in p.values() if n["class_type"] == "CLIPTextEncode"]
    assert texts[0] == ("masterpiece, best quality, amazing quality, very aesthetic, anime coloring, 1girl, adult, "
                        "young woman, long wavy pink hair, green eyes, mole under left eye, cream sweater, denim apron, "
                        "reading a book, cozy cafe")
    # the style's adults-only words, then the automatic ones for one girl alone (v0.7.19), then your own list
    assert texts[1].startswith("child, loli, shota, underage, multiple girls, multiple boys, 1boy, male focus") \
        and "my own list" in texts[1] and texts[1].endswith("lazynsfw")
    ks = next(n for n in p.values() if n["class_type"] == "KSampler")["inputs"]
    assert (ks["sampler_name"], ks["steps"], ks["cfg"]) == ("euler_ancestral", 28, 5.0)
    assert next(n for n in p.values() if n["class_type"] == "CLIPSetLastLayer")["inputs"]["stop_at_clip_layer"] == -2
    im = j["images"][0]
    assert im["params"]["user_prompt"] == "reading a book, cozy cafe" and im["params"]["style"] == "anime"
    client.delete(f"/api/characters/{mika['id']}")


def test_image_options(client):
    o = client.get("/api/image-options").json()
    assert "euler" in o["samplers"] and set(o["families"]) >= {"sd15", "sdxl", "flux", "chroma", "zimage"}
    assert o["helpers"]["clip_l"]["installed"] is True
    assert o["styles"]["anime"]["recommended"]["civitai_model"] == 1277670


def test_storage_page(client, monkeypatch, tmp_path):
    from burrow import config, storage
    mounts = tmp_path / "mounts"
    mounts.write_text(f"overlay / overlay rw 0 0\nC:\\134 {config.GALLERY_DIR} 9p rw 0 0\n")
    monkeypatch.setattr(storage, "MOUNTS", str(mounts))
    r = client.get("/api/storage").json()
    locs = {loc["key"]: loc for loc in r["locations"]}
    assert set(locs) == {"models", "pictures", "data"}
    assert locs["models"]["fast"] and locs["models"]["fs"] == "overlay"
    assert not locs["pictures"]["fast"] and locs["pictures"]["fs"] == "9p"
    assert locs["models"]["free_bytes"] > 0 and locs["models"]["used_bytes"] >= 0
    monkeypatch.setattr(storage, "TEST_MB", 8)
    t = client.post("/api/storage/models/speed-test").json()
    assert t["read_mb_s"] > 0 and t["write_mb_s"] > 0 and t["rating"]
    assert not list(config.MODELS_DIR.glob(".burrow-speedtest-*"))
    assert client.post("/api/storage/nope/speed-test").status_code == 400
