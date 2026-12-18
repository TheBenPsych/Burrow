"""v0.56.0 faster pictures and clips: step caching, faster maths, compiled models, the speed tuner."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image



@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture(scope="module", autouse=True)
def _mods():
    # imported only once the test folders are set up (importing at the top would fix the paths too early)
    global db, families, speedup, video
    from burrow import db, families, speedup, video  # noqa: F811


def _job(**kw):
    base = {"family": "sdxl", "loader": "checkpoint", "model_file": "m.safetensors", "text_encoders": [],
            "vae_file": "", "loras": [], "prompt": "a frog", "negative": "", "width": 1024, "height": 1024,
            "batch": 1, "steps": 28, "cfg": 5.0, "sampler": "euler", "scheduler": "normal", "seed": 1}
    base.update(kw)
    return base


def _classes(wf):
    return [n["class_type"] for n in wf.values()]


def test_no_speedups_unless_tested(client):
    db.set_setting(speedup.PROFILES, {})
    assert speedup.picture_opts("m.safetensors", 28) == {"easycache": 0.0, "compile": False}
    wf = families.build_workflow(_job(**speedup.picture_opts("m.safetensors", 28)))
    assert "EasyCache" not in _classes(wf) and "TorchCompileModel" not in _classes(wf)


def test_step_caching_only_where_the_test_kept_it(client):
    db.set_setting(speedup.PROFILES, {"m.safetensors": {"cache": True}})
    db.set_setting(speedup.PREFS, {})
    opts = speedup.picture_opts("C:/models/M.safetensors", 28)
    assert opts["easycache"] == speedup.CACHE_THRESHOLD
    wf = families.build_workflow(_job(**opts))
    ec = [n for n in wf.values() if n["class_type"] == "EasyCache"][0]
    ks = [n for n in wf.values() if n["class_type"] == "KSampler"][0]
    # the sampler draws with the cached model
    assert wf[ks["inputs"]["model"][0]]["class_type"] == "EasyCache"
    assert ec["inputs"]["reuse_threshold"] == speedup.CACHE_THRESHOLD
    # few-step models have nothing to skip
    assert speedup.picture_opts("m.safetensors", 8)["easycache"] == 0
    # the switch turns it off everywhere
    db.set_setting(speedup.PREFS, {"cache": False})
    assert speedup.picture_opts("m.safetensors", 28)["easycache"] == 0
    db.set_setting(speedup.PREFS, {})
    db.set_setting(speedup.PROFILES, {})


def test_override_wins_for_the_speed_test(client):
    assert speedup.picture_opts("x", 28, {"cache": 0.2}) == {"easycache": 0.2, "compile": False}
    assert speedup.picture_opts("x", 28, {})["easycache"] == 0
    wf = families.build_workflow(_job(compile=True))
    assert "TorchCompileModel" in _classes(wf)


def test_prompt_reading_is_the_same_for_a_reroll(client):
    """The engine keeps the work of reading a prompt as long as that part of the drawing is unchanged, so a re-roll
    (only the seed differs) must leave every prompt node exactly as it was."""
    a = families.build_workflow(_job(seed=1))
    b = families.build_workflow(_job(seed=99))
    enc = lambda wf: {k: v for k, v in wf.items() if v["class_type"] == "CLIPTextEncode"}  # noqa: E731
    assert enc(a) == enc(b)


def test_clips_cache_only_on_slow_clips(client):
    db.set_setting(speedup.PROFILES, {"a": {"cache": True}})
    assert speedup.clip_cache(4) == 0  # fast 4-step clips
    assert speedup.clip_cache(20) == speedup.CACHE_THRESHOLD
    db.set_setting(speedup.PROFILES, {"a": {"cache": True}, "b": {"cache": False}})
    assert speedup.clip_cache(20) == 0  # it changed how some pictures look on this PC: keep clips plain too
    db.set_setting(speedup.PROFILES, {})
    assert speedup.clip_cache(20) == 0  # never tested


def test_video_workflow_gets_step_caching():
    s = {"engine": next(iter(video.ENGINES)), "files": {}, "prompt": "a frog jumps", "negative": "", "width": 832,
         "height": 480, "frames": 33, "fps": 16, "steps": 20, "cfg": 3.5, "shift": 8.0, "seed": 1, "speedup": False,
         "loras_high": [], "loras_low": [], "start_image": "", "prefix": "x", "crf": 18, "easycache": 0.2}
    e = video.ENGINES[s["engine"]]
    s["files"] = {k: "f" for k in ("umt5", e["vae"], e.get("single") or e.get("high"), e.get("low") or "")}
    wf = video.build_workflow(s)
    assert "EasyCache" in _classes(wf)
    assert "EasyCache" not in _classes(video.build_workflow({**s, "easycache": 0}))


def test_triton_matches_torch():
    assert speedup.triton_spec("2.7.1+cu128", False) is None  # Linux torch brings its own
    assert speedup.triton_spec("2.7.1+cu128", True) == "triton-windows<3.4"
    assert speedup.triton_spec("2.9.0+cu128", True) == "triton-windows<3.6"
    assert speedup.triton_spec("", True) == "triton-windows"


def _pic(path: Path, color: int) -> Path:
    Image.new("RGB", (64, 64), (color, color, color)).save(path)
    return path


def test_decide_keeps_only_faster_and_same(tmp_path):
    a = _pic(tmp_path / "a.png", 100)
    same = _pic(tmp_path / "b.png", 102)
    other = _pic(tmp_path / "c.png", 200)
    assert speedup.decide(10.0, a, 6.0, same)["keep"]
    r = speedup.decide(10.0, a, 6.0, other)
    assert not r["keep"] and "different" in r["why"]
    r = speedup.decide(10.0, a, 9.8, same)
    assert not r["keep"] and "faster" in r["why"]
    assert not speedup.decide(10.0, a, 5.0, None)["keep"]


def test_sage_flag_only_when_installed_and_not_failed(client, monkeypatch):
    monkeypatch.setattr(speedup, "extras_ready", lambda refresh=False: True)
    db.set_setting(speedup.ENGINE, {})
    assert speedup.engine_args() == []  # not installed
    db.set_setting(speedup.ENGINE, {"installed": True, "sage": None})
    assert speedup.engine_args() == []  # installed but not tested yet
    db.set_setting(speedup.ENGINE, {"installed": True, "sage": True})
    assert speedup.engine_args() == ["--use-sage-attention"]
    assert speedup.note_start_failed(["x", "--use-sage-attention"], "boom\nImportError: sageattention")
    assert speedup.engine_state()["sage"] is False and "sageattention" in speedup.engine_state()["error"]
    assert speedup.engine_args() == []
    assert not speedup.note_start_failed(["x"], "boom")
    db.set_setting(speedup.ENGINE, {})


def test_speed_api(client):
    r = client.get("/api/speed").json()
    assert r["prefs"] == {"cache": True, "sage": True, "compile": True, "finish_upscale": False,
                          "quick_draw": False, "light_decode": True, "sparse_attention": True}
    r = client.post("/api/speed/prefs", json={"compile": False}).json()
    assert r["prefs"]["compile"] is False
    client.post("/api/speed/prefs", json={"compile": True})
    assert client.post("/api/speed/forget").json()["profiles"] == {}


def test_finish_upscale_only_for_new_pictures(client):
    db.set_setting(speedup.PREFS, {"finish_upscale": True})
    assert speedup.finish_upscale({"prompt": "x"})
    assert not speedup.finish_upscale({"prompt": "x", "init_image": "a.png"})  # already a redo: no endless chain
    assert not speedup.finish_upscale({"prompt": "x", "scratch": True})
    assert not speedup.finish_upscale({"prompt": "x", "finish_upscale": False})  # this picture said no
    db.set_setting(speedup.PREFS, {})
    assert not speedup.finish_upscale({"prompt": "x"})  # off unless switched on
    assert speedup.finish_upscale({"prompt": "x", "finish_upscale": True})
