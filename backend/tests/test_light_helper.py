"""v0.98.0 (batch 20, 6) a lighter text reader, kept only if the test pictures look the same."""
from pathlib import Path

from PIL import Image


def _fake_installed(monkeypatch, have):
    from burrow import images
    monkeypatch.setenv("BURROW_LIGHT_HELPER", "on")
    monkeypatch.setattr(images, "find_helper", lambda k: {"files": [k + ".safetensors"], "size_bytes": 1} if k in have else None)


def test_pick_and_pairs(monkeypatch):
    from burrow import db, lighthelper
    assert lighthelper.pairs()["qwen3_4b"] == "qwen3_4b_fp8"
    _fake_installed(monkeypatch, {"qwen3_4b", "qwen3_4b_fp8"})
    db.set_setting(lighthelper.KEY, {})
    assert lighthelper.pick("qwen3_4b") == "qwen3_4b"           # not tested yet
    lighthelper._set("qwen3_4b_fp8", verdict="kept")
    assert lighthelper.pick("qwen3_4b") == "qwen3_4b_fp8"       # passed its test
    assert lighthelper.pick("qwen3_4b", {"helper_override": {"qwen3_4b": "qwen3_4b"}}) == "qwen3_4b"
    db.set_setting(lighthelper.SETTING, False)
    assert lighthelper.pick("qwen3_4b") == "qwen3_4b"           # switched off
    db.set_setting(lighthelper.SETTING, True)
    assert lighthelper.pick("t5xxl") == "t5xxl"                  # no light copy
    db.set_setting(lighthelper.KEY, {})


def test_compare_and_verdict(tmp_path, monkeypatch):
    from burrow import db, images, lighthelper
    a, b, c = tmp_path / "a.png", tmp_path / "b.png", tmp_path / "c.png"
    Image.new("RGB", (256, 256), (120, 90, 60)).save(a)
    Image.new("RGB", (256, 256), (123, 92, 61)).save(b)   # nearly the same
    Image.new("RGB", (256, 256), (20, 200, 240)).save(c)  # very different
    assert lighthelper.difference(a, b) < lighthelper.SAME_MAX < lighthelper.difference(a, c)
    db.set_setting(lighthelper.KEY, {})
    for second, want in ((b, "kept"), (c, "dropped")):
        f1, f2 = tmp_path / "1.png", tmp_path / "2.png"
        f1.write_bytes(a.read_bytes()); f2.write_bytes(second.read_bytes())
        monkeypatch.setattr(images.manager, "jobs", {"j1": {"scratch": [str(f1)]}, "j2": {"scratch": [str(f2)]}})
        lighthelper._finish({"full": "qwen3_4b", "light": "qwen3_4b_fp8", "jobs": {"j1": "qwen3_4b", "j2": "qwen3_4b_fp8"}})
        assert lighthelper.verdict("qwen3_4b_fp8") == want
        assert not f1.exists() and not f2.exists()  # test pictures are tidied away
    db.set_setting(lighthelper.KEY, {})


def test_after_a_picture_it_gets_then_tests(monkeypatch):
    from burrow import db, images, lighthelper, modes
    db.set_setting(lighthelper.KEY, {})
    model = {"id": "zm", "kind": "diffusion_model", "name": "Z", "meta": {"family": "zimage"}}
    monkeypatch.setattr(db, "get_model", lambda mid: model if mid == "zm" else None)
    monkeypatch.setattr(modes, "online_allowed", lambda: True)
    got, tests = [], []
    monkeypatch.setattr(lighthelper, "_get", lambda light: (got.append(light), lighthelper._set(light, verdict="getting")))
    monkeypatch.setattr(lighthelper, "start_test", lambda f, l, m: tests.append((f, l)))
    job = {"id": "x", "state": "done", "params": {"model_id": "zm"}}
    _fake_installed(monkeypatch, {"qwen3_4b"})
    lighthelper.on_job(job)
    assert got == ["qwen3_4b_fp8"] and not tests
    lighthelper.on_job(job)  # still downloading: nothing new
    assert got == ["qwen3_4b_fp8"]
    _fake_installed(monkeypatch, {"qwen3_4b", "qwen3_4b_fp8"})
    lighthelper.on_job(job)  # downloaded: test it
    assert tests == [("qwen3_4b", "qwen3_4b_fp8")]
    lighthelper.on_job({**job, "params": {"model_id": "zm", "scratch": True}})  # test pictures never start more
    assert len(tests) == 1
    db.set_setting(lighthelper.KEY, {})


def test_pick_without_override_or_light_copy():
    from burrow import lighthelper
    assert lighthelper.pick("ae", {}) == "ae" and lighthelper.pick("t5xxl", {"helper_override": {}}) == "t5xxl"
