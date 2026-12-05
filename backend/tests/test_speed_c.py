"""v0.74.4: newer faster maths, Quick draw, the light clip decoder."""


def test_ck_attention_is_used_only_after_its_test_passed(tmp_path, monkeypatch):
    from burrow import config, db, speedup
    comfy_dir = tmp_path / "ComfyUI"
    (comfy_dir / "comfy").mkdir(parents=True)
    (comfy_dir / "comfy" / "cli_args.py").write_text('add_argument("--use-ck-attention")')
    monkeypatch.setattr(config, "COMFY_MAIN", str(comfy_dir / "main.py"))
    assert speedup.ck_supported(refresh=True)
    db.set_setting(speedup.ENGINE, {"ck": None})
    assert speedup.engine_args() == []
    db.set_setting(speedup.ENGINE, {"ck": True})
    assert speedup.engine_args() == [speedup.CK_FLAG]
    # the engine didn't start with it: off, and "try again" is answered with yes
    assert speedup.note_start_failed(["x", speedup.CK_FLAG], "boom")
    assert speedup.engine_args() == []
    (comfy_dir / "comfy" / "cli_args.py").write_text("nothing")
    db.set_setting(speedup.ENGINE, {"ck": True})
    assert not speedup.ck_supported(refresh=True) and speedup.engine_args() == []
    db.set_setting(speedup.ENGINE, {})


def test_black_picture_switches_faster_maths_off(tmp_path):
    from PIL import Image
    from burrow import db, speedup
    black, real = tmp_path / "b.png", tmp_path / "r.png"
    Image.new("RGB", (128, 128), (0, 0, 0)).save(black)
    im = Image.new("RGB", (128, 128), (200, 30, 30))
    im.paste((10, 240, 10), (0, 0, 64, 64))
    im.save(real)
    assert speedup.came_out_black(black) and not speedup.came_out_black(real)
    db.set_setting(speedup.ENGINE, {"ck": None, "sage": None})
    assert not speedup.note_black_picture()  # nothing was on: nothing to blame
    db.set_setting(speedup.ENGINE, {"ck": True})
    assert speedup.note_black_picture()
    assert db.get_setting(speedup.ENGINE)["ck"] is False
    db.set_setting(speedup.ENGINE, {})


def test_quick_draw_rules(monkeypatch):
    from burrow import db, speedup
    monkeypatch.setattr(speedup, "quick_file", lambda: "dmd2.safetensors")
    base = {"family": "sdxl", "vpred": False, "steps": 25, "loras": [{"file": "mine.safetensors", "strength": 0.8}]}
    assert speedup.quick_draw(base, {}) == {}  # off by default
    db.set_setting(speedup.PREFS, {"quick_draw": True})
    try:
        q = speedup.quick_draw(base, {})
        assert q["steps"] == 8 and q["cfg"] == 1.0 and q["sampler"] == "lcm"
        assert [x["file"] for x in q["loras"]] == ["dmd2.safetensors", "mine.safetensors"]
        assert speedup.quick_draw(base, {"steps": 30}) == {}                  # your own steps win
        assert speedup.quick_draw(base, {"speed_override": {}}) == {}         # never for the speed test
        assert speedup.quick_draw({**base, "family": "zimage"}, {}) == {}
        assert speedup.quick_draw({**base, "vpred": True}, {}) == {}
        assert speedup.quick_draw({**base, "steps": 8}, {}) == {}             # already a few-step model
        monkeypatch.setattr(speedup, "quick_file", lambda: None)
        assert speedup.quick_draw(base, {}) == {}                             # file not here yet
    finally:
        db.set_setting(speedup.PREFS, {})


def test_light_decoder_only_decodes(monkeypatch):
    from burrow import db, video
    e = video.ENGINES["wan22_i2v"]
    files = {k: video.FILES[k]["file"] for k in e["files"]}
    s = {"engine": "wan22_i2v", "files": files, "prompt": "a", "negative": "", "width": 832, "height": 480,
         "frames": 81, "fps": 16, "steps": 4, "cfg": 1.0, "shift": 5.0, "seed": 1, "speedup": True, "lively_steps": 0,
         "loras_high": [], "loras_low": [], "start_image": "x.png", "prefix": "p", "crf": 24, "parts": [], "save": {},
         "batch": None, "easycache": 0.0}
    plain = video.build_workflow({**s, "light_vae": ""})
    light = video.build_workflow({**s, "light_vae": "lighttaew2_1.safetensors"})
    loaders = [n for n in light.values() if n["class_type"] == "VAELoader"]
    assert len(loaders) == 2 and len([n for n in plain.values() if n["class_type"] == "VAELoader"]) == 1
    light_id = next(i for i, n in light.items() if n["class_type"] == "VAELoader"
                    and n["inputs"]["vae_name"] == "lighttaew2_1.safetensors")
    for n in light.values():
        uses = [v for v in n["inputs"].values() if isinstance(v, list) and v and v[0] == light_id]
        assert bool(uses) == (n["class_type"] == "VAEDecode")  # the start picture is still read by the full one
    # which clips get it
    monkeypatch.setattr(video, "light_file", lambda: "lighttaew2_1.safetensors")
    db.set_setting(video.LIGHT_OFF, False)
    assert video.light_for(e, "fast", 1, None) == "lighttaew2_1.safetensors"
    assert video.light_for(e, "hd", 1, None) == ""
    assert video.light_for(e, "fast", 2, None) == ""
    assert video.light_for(e, "fast", 1, {"frames": 81}) == ""
    assert video.light_for(video.ENGINES["wan22_5b"], "fast", 1, None) == ""
    db.set_setting(video.LIGHT_OFF, True)
    assert video.light_for(e, "fast", 1, None) == ""
    db.set_setting(video.LIGHT_OFF, False)


def test_int8_pick_is_listed_as_an_alternative():
    import json
    from pathlib import Path
    import burrow
    d = json.loads((Path(burrow.__file__).parent / "recommendations.json").read_text(encoding="utf-8"))
    assert d["models"]["zimage-turbo-int8"]["path"].endswith("int8_convrot.safetensors")
    assert any("zimage-turbo-int8" in s.get("alternatives", []) for s in d["setups"])


def test_helper_goes_on_the_card_only_with_clear_room(monkeypatch):
    from burrow import config, gpu, helper, hold, images, video
    monkeypatch.setattr(hold, "busy", lambda: False)
    monkeypatch.setattr(images.manager, "busy", lambda: False)
    monkeypatch.setattr(video.manager, "busy", lambda: False)
    need = 1300 + helper.CARD_EXTRA_MB + config.VRAM_SAFETY_MB + helper.CARD_SPARE_MB
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "free_mb": need + 10, "used_mb": 100})
    assert helper.card_room(1300)
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "free_mb": need - 10, "used_mb": 100})
    assert not helper.card_room(1300)
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "free_mb": 24000, "used_mb": 100})
    monkeypatch.setattr(images.manager, "busy", lambda: True)
    assert not helper.card_room(1300)  # a picture is being drawn: the card is theirs
    monkeypatch.setattr(images.manager, "busy", lambda: False)
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": False})
    assert not helper.card_room(1300)


def test_helper_memory_on_the_card_counts_as_free(monkeypatch):
    from burrow import gpu, helper
    raw = {"available": True, "used_mb": 9000, "free_mb": 15000, "total_mb": 24000}
    assert gpu._lendable(raw) is raw
    monkeypatch.setattr(helper.helper, "on_card", True)
    monkeypatch.setattr(helper.helper, "card_mb", 2000)
    out = gpu._lendable(raw)
    assert out["free_mb"] == 17000 and out["used_mb"] == 7000 and raw["free_mb"] == 15000
