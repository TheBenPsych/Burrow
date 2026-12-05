"""Stage 5: video clips (Wan 2.2) through the fake ComfyUI, which checks every node against ComfyUI 0.46."""
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL, classes, last_prompt

WAN_I2V = {"patch_embedding.weight": [5120, 36, 1, 2, 2], "blocks.0.cross_attn.k.weight": None}
WAN_T2V = {"patch_embedding.weight": [5120, 16, 1, 2, 2], "blocks.0.cross_attn.k.weight": None}
WAN_5B = {"patch_embedding.weight": [3072, 48, 1, 2, 2], "blocks.0.cross_attn.k.weight": None}
WAN_LORA = {"diffusion_model.blocks.0.cross_attn.k.lora_A.weight": None,
            "diffusion_model.blocks.0.cross_attn.k.lora_B.weight": None}
UMT5 = {"encoder.block.0.layer.0.SelfAttention.k.weight": None}
VAE = {"encoder.downsamples.0.weight": None, "decoder.upsamples.0.weight": None}


def put(kind_dir, name, keys):
    from burrow import config
    write_safetensors(config.IMAGE_DIR / kind_dir / name, keys)


@pytest.fixture(scope="module")
def client():
    from burrow import main, video
    put("checkpoints", "anime-test.safetensors", SDXL)
    for key, f in video.FILES.items():
        if key in ("t2v_high", "t2v_low", "t2v_fast_high", "t2v_fast_low", "tae21"):
            continue  # the text-to-video 14B stays "not downloaded"
        keys = {"diffusion_model": WAN_5B if key == "ti2v_5b" else WAN_I2V, "lora": WAN_LORA,
                "text_encoder": UMT5, "vae": VAE}[f["kind"]]
        put({"diffusion_model": "diffusion_models", "lora": "loras", "text_encoder": "text_encoders",
             "vae": "vae"}[f["kind"]], f["file"], keys)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        import time

        from burrow import busy  # leave no clip or picture running for the next test file (slow Windows runners)
        deadline = time.time() + 90
        while busy.gpu_jobs() and time.time() < deadline:
            time.sleep(0.2)
        c.post("/api/images/stop-engine")


def wait(client, jid, timeout=40):
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = next(x for x in client.get("/api/video/jobs").json() if x["id"] == jid)
        if j["state"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError(f"video job stuck: {j}")


def gallery_picture(width=832, height=1216, style="anime"):
    from burrow import config, db
    import struct
    import zlib

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\0" + b"\x80\x40\x20" * 8 for _ in range(12))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 12, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    name = f"test-{time.time_ns()}.png"
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    (config.GALLERY_DIR / name).write_bytes(png)
    return db.add_image(name, width, height, "1girl, smile", {"style": style, "model_id": "x"})


def test_classify_video_files(tmp_path):
    from burrow import safetensors_info as si
    for keys, variant in ((WAN_I2V, "i2v"), (WAN_T2V, "t2v"), (WAN_5B, "ti2v")):
        write_safetensors(tmp_path / "m.safetensors", keys)
        info = si.inspect(tmp_path / "m.safetensors")
        assert (info["kind"], info["family"], info["variant"], info["video"]) == ("diffusion_model", "wan", variant, True)
    write_safetensors(tmp_path / "l.safetensors", WAN_LORA)
    assert si.inspect(tmp_path / "l.safetensors")["family"] == "wan"
    # picture LoRAs are not mistaken for video ones
    write_safetensors(tmp_path / "s.safetensors", {"lora_unet_down_blocks_0_attentions_0.lora_down.weight": None,
                                                   "lora_te2_text_model_x.lora_up.weight": None})
    assert si.inspect(tmp_path / "s.safetensors")["family"] == "sdxl"


def test_noise_half_and_sizes():
    from burrow import video
    assert video.noise_half("myMove_HIGH_v2.safetensors") == "high"
    assert video.noise_half("wan22-move-low-noise.safetensors") == "low"
    assert video.noise_half("move_HN.safetensors") == "high" and video.noise_half("move_LN.safetensors") == "low"
    assert video.noise_half("bounce.safetensors") == "both"
    w, h = video.clip_size(832, 1216, "fast")
    assert h > w and w % 16 == 0 and h % 16 == 0 and 0.35e6 < w * h < 0.45e6
    w, h = video.clip_size(1216, 832, "hd")
    assert w > h and 0.8e6 < w * h < 1.0e6
    assert video.clip_size(0, 0, "fast") == (832, 480)


def test_video_files_stay_off_picture_pages(client):
    names = {m["files"][0] for m in client.get("/api/image-models").json()}
    assert "anime-test.safetensors" in names
    assert not any(n.startswith(("wan2.2", "umt5", "wan_2.1")) for n in names)
    from burrow import pictures
    assert all("wan" not in m["files"][0] for m in pictures.image_models())


def test_engines_and_install(client, monkeypatch):
    eng = {e["key"]: e for e in client.get("/api/video/engines").json()["engines"]}
    assert eng["wan22_i2v"]["ready"] and eng["wan22_i2v"]["recommended"] and eng["wan22_5b"]["ready"]
    assert not eng["wan22_t2v"]["ready"] and eng["wan22_t2v"]["missing_mb"] > 30000
    from burrow import downloads
    seen = []
    monkeypatch.setattr(downloads.manager, "start_image", lambda **kw: seen.append(kw) or kw)
    assert client.post("/api/video/engines/wan22_t2v/install").json()["started"] == 4
    assert {s["kind_hint"] for s in seen} == {"diffusion_model", "lora"}
    assert all(s["repo"] == "Comfy-Org/Wan-2.2" and "/resolve/main/split_files/" in s["items"][0]["url"] for s in seen)
    # and nothing for a model that is already there
    seen.clear()
    assert client.post("/api/video/engines/wan22_i2v/install").json()["started"] == 0


def test_animate_a_picture_fast_then_hd(client):
    from burrow import config, hold
    im = gallery_picture()
    inputs_before = set((config.COMFY_WORK_DIR / "input").glob("burrow_*"))
    job = client.post("/api/video/jobs", json={"engine": "wan22_i2v", "image_id": im["id"],
                                               "prompt": "she waves and smiles", "seed": 7}).json()
    j = wait(client, job["id"])
    assert j["state"] == "done", j
    assert not hold.busy()  # the graphics card is free again
    p = last_prompt()
    cs = classes(p)
    assert cs.count("UNETLoader") == 2 and cs.count("KSamplerAdvanced") == 3 and "WanImageToVideo" in cs
    assert cs.count("LoraLoaderModelOnly") == 2 and "SaveVideo" in cs and "CreateVideo" in cs  # MP4 (v0.37.0)
    sv = next(n for n in p.values() if n["class_type"] == "SaveVideo")["inputs"]
    assert sv["format"] == "mp4" and sv["codec"] == "h264"
    i2v = next(n for n in p.values() if n["class_type"] == "WanImageToVideo")["inputs"]
    assert i2v["height"] > i2v["width"] and i2v["length"] == 81 and "start_image" in i2v
    ks = [n["inputs"] for n in p.values() if n["class_type"] == "KSamplerAdvanced"]
    # livelier motion: 2 plain steps with real guidance, then the speed-up halves (2 + 2)
    assert [(k["start_at_step"], k["end_at_step"]) for k in ks] == [(0, 2), (2, 4), (4, 10000)]
    assert ks[0]["cfg"] == 3.5 and ks[1]["cfg"] == 1.0 and ks[0]["steps"] == 6
    assert ks[0]["add_noise"] == "enable" and ks[1]["add_noise"] == "disable"
    plain = p[ks[0]["model"][0]]["inputs"]["model"][0]
    assert p[plain]["class_type"] == "UNETLoader"  # no speed-up LoRA on the first steps, same loaded model
    assert j["video"]["params"]["took_s"] >= 0
    text = [n["inputs"]["text"] for n in p.values() if n["class_type"] == "CLIPTextEncode"]
    assert text[0].startswith("anime style") and "she waves" in text[0]  # anime picture -> anime clip
    v = j["video"]
    assert v["image_id"] == im["id"] and v["frames"] == 81 and v["fps"] == 16
    r = client.get(f"/api/videos/{v['id']}/file")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert [x["id"] for x in client.get("/api/videos", params={"image_id": im["id"]}).json()] == [v["id"]]
    assert set((config.COMFY_WORK_DIR / "input").glob("burrow_*")) == inputs_before  # the start picture is tidied

    hd = client.post(f"/api/videos/{v['id']}/hd").json()
    j2 = wait(client, hd["id"])
    assert j2["state"] == "done", j2
    i2v = next(n for n in last_prompt().values() if n["class_type"] == "WanImageToVideo")["inputs"]
    assert i2v["height"] >= 1100 and j2["video"]["params"]["seed"] == 7 and j2["video"]["params"]["hd_of"] == v["id"]
    ks = [n["inputs"] for n in last_prompt().values() if n["class_type"] == "KSamplerAdvanced"]
    assert ks[0]["steps"] == 8 and len(ks) == 3

    # without livelier motion: the plain two-half layout
    job = client.post("/api/video/jobs", json={"engine": "wan22_i2v", "image_id": im["id"], "lively": False}).json()
    assert wait(client, job["id"])["state"] == "done"
    ks = [n["inputs"] for n in last_prompt().values() if n["class_type"] == "KSamplerAdvanced"]
    assert len(ks) == 2 and ks[0]["end_at_step"] == 2 and ks[0]["steps"] == 4

    assert client.delete(f"/api/videos/{v['id']}").json()["ok"]
    assert client.get(f"/api/videos/{v['id']}/file").status_code == 404


def test_video_lora_pair_goes_on_matching_halves(client):
    from burrow import db
    put("loras", "wave_high.safetensors", WAN_LORA)
    put("loras", "wave_low.safetensors", WAN_LORA)
    client.post("/api/image-models/scan")
    for m in db.list_models("lora"):
        if m["files"][0].startswith("wave_"):
            db.update_model_meta(m["id"], {**m["meta"], "civitai_version": 555, "base_model": "Wan Video 2.2 I2V-A14B",
                                           "trained_words": ["w4ve"], "video": True})
    loras = client.get("/api/video/loras").json()
    g = next(x for x in loras if x["key"] == "civitai_555")
    assert sorted(f["half"] for f in g["files"]) == ["high", "low"] and g["engines"] == ["wan22_i2v", "wan22_i2v_remix"]
    assert not any("lightx2v" in f["file"] for x in loras for f in x["files"])  # the speed-ups aren't listed
    im = gallery_picture(1216, 832, style="")
    job = client.post("/api/video/jobs", json={"engine": "wan22_i2v", "image_id": im["id"], "seconds": 3,
                                               "loras": [{"key": "civitai_555", "strength": 0.8}]}).json()
    assert wait(client, job["id"])["state"] == "done"
    p = last_prompt()
    chains = {}
    for nid, n in p.items():
        if n["class_type"] == "LoraLoaderModelOnly" and n["inputs"]["lora_name"].startswith("wave_"):
            up = n["inputs"]["model"][0]
            while p[up]["class_type"] != "UNETLoader":
                up = p[up]["inputs"]["model"][0]
            chains[n["inputs"]["lora_name"]] = p[up]["inputs"]["unet_name"]
    assert "high_noise" in chains["wave_high.safetensors"] and "low_noise" in chains["wave_low.safetensors"]
    text = next(n for n in p.values() if n["class_type"] == "CLIPTextEncode")["inputs"]["text"]
    assert "w4ve" in text and not text.startswith("anime")
    assert next(n for n in p.values() if n["class_type"] == "WanImageToVideo")["inputs"]["length"] == 49
    assert client.delete("/api/video/loras/civitai_555").json()["ok"]


def test_straight_from_words_with_the_light_model(client):
    job = client.post("/api/video/jobs", json={"engine": "wan22_5b", "prompt": "rain on a neon street",
                                               "shape": "tall"}).json()
    j = wait(client, job["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    lat = next(n for n in p.values() if n["class_type"] == "Wan22ImageToVideoLatent")["inputs"]
    assert "start_image" not in lat and lat["height"] > lat["width"] and lat["width"] % 32 == 0
    assert lat["length"] == 121 and j["video"]["fps"] == 24
    assert "KSampler" in classes(p)


def test_wrong_or_missing_model_is_explained(client):
    r = client.post("/api/video/jobs", json={"engine": "wan22_t2v", "prompt": "a cat"})
    assert r.status_code == 409 and "Get it" in r.json()["detail"] and r.json()["code"] == "missing_files"
    im = gallery_picture()
    r = client.post("/api/video/jobs", json={"engine": "nope", "image_id": im["id"]})
    assert r.status_code == 409 and r.json()["code"] == "no_engine"
    r = client.post("/api/video/jobs", json={"engine": "wan22_i2v", "prompt": "no picture"})
    assert r.status_code == 409 and "picture" in r.json()["detail"]


def test_from_a_description_draws_the_first_picture(client):
    ck = next(m for m in client.get("/api/image-models").json() if m["files"][0] == "anime-test.safetensors")
    job = client.post("/api/video/jobs", json={
        "engine": "wan22_i2v", "prompt": "she turns around",
        "picture": {"model_id": ck["id"], "prompt": "1girl, red scarf, snow", "style": "anime",
                    "width": 832, "height": 1216}}).json()
    j = wait(client, job["id"], timeout=60)
    assert j["state"] == "done", j
    assert j["video"]["image_id"] and "WanImageToVideo" in classes(last_prompt())


def test_hold_message_names_the_video_page():
    from burrow import hold
    hold.take("video", "Burrow is making a video", "the Video page")
    try:
        assert "cancel it in the Video page" in hold.message("pictures")
    finally:
        hold.release()
    hold.take("training", "Burrow is training X's look")
    try:
        assert "LoRA training" in hold.message("pictures")
    finally:
        hold.release()


def test_engine_loads_disk_backed_on_smaller_pcs(monkeypatch):
    from burrow import comfy, db, warm
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 24033, "available_mb": 9000})
    db.set_setting("comfy_fast_disk", "auto")
    assert comfy.fast_disk()
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 64 * 1024, "available_mb": 40000})
    assert not comfy.fast_disk()
    db.set_setting("comfy_fast_disk", "on")
    assert comfy.fast_disk()
    db.set_setting("comfy_fast_disk", "auto")


def test_no_talking_unless_asked(client):
    im = gallery_picture()
    for words, talks in (("she smiles and winks", False), ("she talks to the viewer", True)):
        job = client.post("/api/video/jobs", json={"engine": "wan22_i2v", "image_id": im["id"], "prompt": words}).json()
        assert wait(client, job["id"])["state"] == "done"
        neg = [n["inputs"]["text"] for n in last_prompt().values() if n["class_type"] == "CLIPTextEncode"][1]
        assert ("talking" in neg) is not talks


def test_adult_tuned_remix_engine(client, monkeypatch):
    from burrow import downloads, video
    eng = {e["key"]: e for e in client.get("/api/video/engines").json()["engines"]}
    assert eng["wan22_i2v_remix"]["ready"] and eng["wan22_i2v_remix"]["baked"]
    # downloads come from Civitai by version id, checked against the listed fingerprint
    real = video.find_file
    monkeypatch.setattr(video, "find_file", lambda k: None if k.startswith("remix") else real(k))
    seen = []
    monkeypatch.setattr(downloads.manager, "start_image", lambda **kw: seen.append(kw) or kw)
    assert client.post("/api/video/engines/wan22_i2v_remix/install").json()["started"] == 2
    assert all(s["source"] == "civitai" and "/api/download/models/27" in s["items"][0]["url"]
               and len(s["meta"]["sha256"]) == 64 for s in seen)
    monkeypatch.setattr(video, "find_file", real)
    # the speed-up is built in: no speed-up LoRAs, no livelier steps, 4 steps at cfg 1
    im = gallery_picture()
    job = client.post("/api/video/jobs", json={"engine": "wan22_i2v_remix", "image_id": im["id"]}).json()
    assert wait(client, job["id"])["state"] == "done"
    p = last_prompt()
    ks = [n["inputs"] for n in p.values() if n["class_type"] == "KSamplerAdvanced"]
    assert len(ks) == 2 and ks[0]["steps"] == 4 and ks[0]["cfg"] == 1.0
    assert "LoraLoaderModelOnly" not in classes(p)
    assert {n["inputs"]["unet_name"] for n in p.values() if n["class_type"] == "UNETLoader"} == \
        {video.FILES["remix_high"]["file"], video.FILES["remix_low"]["file"]}


def test_longer_clip_joins_parts_and_keep_going(client):
    """v0.37.0: a 10 second clip is two 5 second clips, the second starting from the first one's last frame."""
    im = gallery_picture(style="")
    job = client.post("/api/video/jobs", json={"engine": "wan22_i2v", "image_id": im["id"], "seconds": 10,
                                               "prompt": "she walks to the door", "then": ["she opens it"]}).json()
    j = wait(client, job["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    cs = classes(p)
    assert cs.count("WanImageToVideo") == 2 and cs.count("VAEDecode") == 2 and cs.count("ImageBatch") == 1
    assert cs.count("KSamplerAdvanced") == 6 and cs.count("UNETLoader") == 2  # the models load once
    text = [n["inputs"]["text"] for n in p.values() if n["class_type"] == "CLIPTextEncode"]
    assert "she walks to the door" in text[0] and "she opens it" in text[1]
    i2v = [n["inputs"] for n in p.values() if n["class_type"] == "WanImageToVideo"]
    second = p[i2v[1]["start_image"][0]]
    assert second["class_type"] == "ImageFromBatch" and second["inputs"]["batch_index"] == 80
    v = j["video"]
    assert v["frames"] == 161 and v["params"]["clips"] == 2 and v["image_id"] == im["id"]
    assert j["total_steps"] == 12

    # Keep going: continue the clip from its last frame, same size, joined onto it
    job = client.post("/api/video/jobs", json={"engine": "wan22_i2v", "extend_of": v["id"],
                                               "prompt": "she steps outside"}).json()
    j2 = wait(client, job["id"])
    assert j2["state"] == "done", j2
    p = last_prompt()
    cs = classes(p)
    assert "LoadVideo" in cs and "GetVideoComponents" in cs and cs.count("ImageBatch") == 1
    start = next(n for n in p.values() if n["class_type"] == "WanImageToVideo")["inputs"]["start_image"]
    assert p[start[0]]["inputs"]["batch_index"] == 160
    v2 = j2["video"]
    assert v2["frames"] == 241 and (v2["width"], v2["height"]) == (v["width"], v["height"])
    assert v2["params"]["extend_of"] == v["id"] and v2["image_id"] == im["id"]
    assert client.post(f"/api/videos/{v2['id']}/hd").status_code == 409
    from burrow import config
    assert not list((config.COMFY_WORK_DIR / "input").glob("burrow_*.mp4"))  # the copy is tidied
    assert client.post("/api/video/jobs", json={"engine": "wan22_i2v", "extend_of": "nope"}).status_code >= 400
