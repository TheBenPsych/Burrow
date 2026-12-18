"""v0.99.0 (batch 20, 2): sharper cut-outs with BiRefNet v2 in the picture engine, lite model as the fallback."""
import asyncio

from PIL import Image


LOAD = {"input": {"required": {"bg_removal_name": [["birefnet_v2_dis5k_bf16.safetensors"]]}},
        "output": ["BACKGROUND_REMOVAL"]}
CUT = {"input": {"required": {"bg_removal_model": ["BACKGROUND_REMOVAL_MODEL"], "image": ["IMAGE"]},
                 "optional": {"resolution": ["INT", {"default": 1024}]}}, "output": ["MASK"]}


def _fake_engine(monkeypatch, seen):
    from burrow import config, cutout, engine_jobs
    async def info(node):
        return {"LoadBackgroundRemovalModel": LOAD, "RemoveBackground": CUT}.get(node, {})

    class Ctx:
        async def run(self, wf, doing=""):
            seen.append(wf)
            out = config.COMFY_WORK_DIR / "output" / "burrow-cut"
            out.mkdir(parents=True, exist_ok=True)
            Image.new("L", (64, 64), 255).save(out / "m_00001_.png")
            return [{"filename": "m_00001_.png", "subfolder": "burrow-cut"}]

    def start(kit, params, run, label=""):
        job = {"id": "j1", "state": "running"}
        asyncio.run(run(job, {"model": "birefnet_v2_dis5k_bf16.safetensors"}, Ctx()))
        job["state"] = "done"
        return job

    monkeypatch.setattr(cutout, "_info", info)
    monkeypatch.setattr(engine_jobs.manager, "start", start)
    monkeypatch.setattr(cutout, "V2_ON", True)
    monkeypatch.setattr(config, "MAIN_LOOP", object())
    monkeypatch.setattr(cutout.v2_kit(), "ready", lambda: True)


def test_v2_mask_builds_the_engine_job(monkeypatch):
    from burrow import config, cutout
    seen = []
    _fake_engine(monkeypatch, seen)
    m = cutout.mask(Image.new("RGB", (200, 100), "red"))
    assert m.mode == "L" and m.size == (200, 100) and m.getextrema() == (255, 255)
    nodes = {n["class_type"]: n["inputs"] for n in seen[0].values()}
    assert nodes["LoadBackgroundRemovalModel"] == {"bg_removal_name": "birefnet_v2_dis5k_bf16.safetensors"}
    rb = nodes["RemoveBackground"]
    assert rb["resolution"] == 1024 and len(rb["image"]) == 2 and len(rb["bg_removal_model"]) == 2
    assert "MaskToImage" in nodes and "SaveImage" in nodes
    assert not list((config.COMFY_WORK_DIR / "input").glob("burrow-cut-*"))  # the input copy is tidied


def test_falls_back_to_lite_when_engine_says_no(monkeypatch):
    from burrow import config, cutout
    seen = []
    _fake_engine(monkeypatch, seen)

    async def old(node):
        return {}
    monkeypatch.setattr(cutout, "_info", old)
    monkeypatch.setattr(cutout, "_lite_mask", lambda img: "lite")
    assert cutout.mask(Image.new("RGB", (10, 10))) == "lite"


def test_never_waits_on_the_event_loop(monkeypatch):
    from burrow import config, cutout
    seen = []
    _fake_engine(monkeypatch, seen)
    monkeypatch.setattr(cutout, "_lite_mask", lambda img: "lite")

    async def on_loop():
        return cutout.mask(Image.new("RGB", (10, 10)))
    assert asyncio.run(on_loop()) == "lite" and not seen


def test_kit_is_hidden_and_named():
    from burrow import config, cutout
    k = cutout.v2_kit()
    f = k.files["model"]
    assert f["repo"] == "Comfy-Org/BiRefNet-v2" and f["kind"] == "background_removal"
    assert config.kind_dir("background_removal").name == "background_removal"
