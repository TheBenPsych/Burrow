"""v0.99.0 long clips (FastPAN2) from the engine's own template, with the 2-second safety test first."""
import asyncio

INFO = {
    "UNETLoader": {"input": {"required": {"unet_name": [["f.safetensors"]], "weight_dtype": [["default"]]}}, "output": ["MODEL"]},
    "CLIPLoader": {"input": {"required": {"clip_name": [["t.safetensors"]], "type": [["pan2", "stable_diffusion"]]},
                             "optional": {"device": [["default"]]}}, "output": ["CLIP"]},
    "VAELoader": {"input": {"required": {"vae_name": [["v.safetensors"]]}}, "output": ["VAE"]},
    "LoadImage": {"input": {"required": {"image": [["x.png"], {}]}}, "output": ["IMAGE", "MASK"]},
    "PrimitiveFloat": {"input": {"required": {"value": ["FLOAT", {}]}}, "output": ["FLOAT"]},
    "TextGenerateV2": {"input": {"required": {"clip": ["CLIP"], "prompt": ["STRING", {}]}}, "output": ["STRING"]},
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}], "clip": ["CLIP"]}}, "output": ["CONDITIONING"]},
    "Wan22ImageToVideoLatent": {"input": {"required": {"vae": ["VAE"], "width": ["INT", {}], "height": ["INT", {}],
                                                       "length": ["INT", {}], "batch_size": ["INT", {}]},
                                          "optional": {"start_image": ["IMAGE"]}}, "output": ["LATENT"]},
    "KSampler": {"input": {"required": {"model": ["MODEL"], "seed": ["INT", {"control_after_generate": True}],
                                        "steps": ["INT", {}], "positive": ["CONDITIONING"], "latent_image": ["LATENT"]}},
                 "input_order": {"required": ["model", "seed", "steps", "positive", "latent_image"]}, "output": ["LATENT"]},
    "SaveVideo": {"input": {"required": {"video": ["LATENT"], "filename_prefix": ["STRING", {}]}}, "output_node": True},
    "PreviewAny": {"input": {"required": {"source": ["*"]}}, "output_node": True},
}
UI = {"nodes": [
    {"id": 1, "type": "UNETLoader", "widgets_values": ["fastpan2_int8_convrot.safetensors", "default"]},
    {"id": 3, "type": "CLIPLoader", "widgets_values": ["qwen3.5_9b_int8_convrot.safetensors", "pan2", "default"]},
    {"id": 24, "type": "CLIPLoader", "widgets_values": ["qwen3.8_27b_w4a8.safetensors", "stable_diffusion", "default"]},
    {"id": 4, "type": "VAELoader", "widgets_values": ["wan2.2_vae.safetensors"]},
    {"id": 5, "type": "LoadImage", "widgets_values": ["demo.png", "image"]},
    {"id": 7, "type": "PrimitiveFloat", "title": "Duration (seconds)", "widgets_values": [5]},
    {"id": 9, "type": "PrimitiveStringMultiline", "title": "PAN2 rewriter policy", "widgets_values": ["Answer as JSON."]},
    {"id": 10, "type": "TextGenerateV2", "widgets_values": [""], "inputs": [{"name": "clip", "link": 30}]},
    {"id": 12, "type": "CLIPTextEncode", "title": "Encode positive", "widgets_values": [""],
     "inputs": [{"name": "text", "link": 31, "widget": {"name": "text"}}, {"name": "clip", "link": 32}]},
    {"id": 16, "type": "Wan22ImageToVideoLatent", "widgets_values": [1248, 704, 121, 1],
     "inputs": [{"name": "vae", "link": 33}, {"name": "start_image", "link": 34}]},
    {"id": 17, "type": "KSampler", "widgets_values": [43, "fixed", 8],
     "inputs": [{"name": "model", "link": 35}, {"name": "positive", "link": 36}, {"name": "latent_image", "link": 37}]},
    {"id": 20, "type": "SaveVideo", "widgets_values": ["video/video_fastpan2"], "inputs": [{"name": "video", "link": 38}]},
    {"id": 41, "type": "PreviewAny", "inputs": [{"name": "source", "link": 39}]},
], "links": [[30, 24, 0, 10, 0, "CLIP"], [31, 10, 0, 12, 0, "STRING"], [32, 3, 0, 12, 1, "CLIP"], [33, 4, 0, 16, 0, "VAE"],
             [34, 5, 0, 16, 1, "IMAGE"], [35, 1, 0, 17, 0, "MODEL"], [36, 12, 0, 17, 1, "CONDITIONING"],
             [37, 16, 0, 17, 2, "LATENT"], [38, 17, 0, 20, 0, "LATENT"], [39, 10, 0, 41, 0, "STRING"]]}
FILES = {"model": "fastpan2_int8_convrot.safetensors", "reader": "qwen3.5_9b_int8_convrot.safetensors",
         "vae": "wan2.2_vae.safetensors"}


def test_build_uses_burrows_caption_and_skips_the_big_caption_model():
    from burrow import longclip
    api = longclip.build(UI, INFO, {"files": FILES, "image": "in.png", "caption": "A long scene.", "seconds": 7,
                                    "width": 704, "height": 1248, "seed": 9, "prefix": "burrow-long/x"})
    classes = [n["class_type"] for n in api.values()]
    assert "TextGenerateV2" not in classes and "PreviewAny" not in classes
    assert [n["inputs"]["clip_name"] for n in api.values() if n["class_type"] == "CLIPLoader"] == [FILES["reader"]]
    enc = next(n for n in api.values() if n["class_type"] == "CLIPTextEncode")["inputs"]
    assert enc["text"] == "A long scene."
    lat = next(n for n in api.values() if n["class_type"] == "Wan22ImageToVideoLatent")["inputs"]
    assert (lat["width"], lat["height"]) == (704, 1248) and lat["start_image"] == ["5", 0]
    ks = next(n for n in api.values() if n["class_type"] == "KSampler")["inputs"]
    assert ks["seed"] == 9 and ks["steps"] == 8
    assert longclip.frames_for(5) == 121 and longclip.frames_for(20) == 481


def test_caption_extraction():
    from burrow import longclip
    assert longclip.extract_caption('Sure! {"refined_prompt": "She walks \\"slowly\\"."} hope this helps') == 'She walks "slowly".'
    assert longclip.extract_caption('{"refined_prompt": {"scene": "x"}}') == '{"scene": "x"}'
    assert longclip.extract_caption("no json") == ""
    assert longclip.max_seconds(10000) == 20 and longclip.max_seconds(5000) == 10 and longclip.max_seconds(100) == 5


def test_safety_test_first_then_the_clip(monkeypatch, tmp_path):
    from burrow import comfy, config, db, longclip, templates, video, warm
    db.set_setting(longclip.SAFE_KEY, {})
    runs = []

    async def load(name):
        return UI

    async def info():
        return INFO

    class Ctx:
        jobs = None
        job = {"id": "j"}

        def say(self, m):
            pass

        def cancelled(self):
            return False

        async def run(self, wf, doing=""):
            runs.append((doing, wf))
            out = config.COMFY_WORK_DIR / "output" / "burrow-long"
            out.mkdir(parents=True, exist_ok=True)
            name = f"c{len(runs)}.mp4"
            (out / name).write_bytes(b"fake")
            return [{"filename": name, "subfolder": "burrow-long"}]

    async def caption(policy, prompt, seconds, picture):
        assert policy == "Answer as JSON."
        return "A long scene."

    monkeypatch.setattr(templates, "load", load)
    monkeypatch.setattr(comfy.manager, "object_info_all", info)
    monkeypatch.setattr(longclip, "write_caption", caption)
    monkeypatch.setattr(warm, "ram", lambda: {"available_mb": 7000})
    added = []
    monkeypatch.setattr(video, "add_video", lambda *a: added.append(a) or {"id": "v1"})
    s = {"image": "in.png", "image_id": "i1", "prompt": "she walks", "seconds": 20, "width": 1248, "height": 704,
         "seed": 3, "picture": None}
    job = {"id": "j"}
    asyncio.run(longclip._runner(s)(job, FILES, Ctx()))
    assert [d for d, _ in runs] == ["Making a 2-second test clip", "Making the clip"]
    assert db.get_setting(longclip.SAFE_KEY)["ok"] and db.get_setting(longclip.SAFE_KEY)["max_seconds"] == 15
    assert added and added[0][3]["seconds"] == 15  # 7 GB left after the test: up to 15 s
    assert job["video"] == {"id": "v1"}
    # a PC that ran low in the test: no long clips
    db.set_setting(longclip.SAFE_KEY, {})
    monkeypatch.setattr(warm, "ram", lambda: {"available_mb": 2000})
    runs.clear()
    import pytest
    from burrow.engine_jobs import JobError
    with pytest.raises(JobError, match="isn't safe"):
        asyncio.run(longclip._runner(dict(s))({"id": "k"}, FILES, Ctx()))
    assert len(runs) == 1 and db.get_setting(longclip.SAFE_KEY)["ok"] is False
    db.set_setting(longclip.SAFE_KEY, {})
