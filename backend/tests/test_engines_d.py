"""v0.95.0 batch 18 ideas 10-13: newer picture engine (tested, kept on trial, rolled back), and what it brings."""


def _portable(root, tag=None):
    from burrow import desktop, host
    (root / "python_embeded").mkdir(parents=True)
    (root / "python_embeded" / host.exe("python")).write_text("py")
    (root / "ComfyUI").mkdir()
    (root / "ComfyUI" / "main.py").write_text("main")
    if tag:
        (root / desktop.ENGINE_MARK).write_text(tag)


def test_new_picture_engine_swaps_in_and_is_kept_after_a_picture(tmp_path, monkeypatch):
    from burrow import desktop
    cur = tmp_path / "comfy-portable"
    _portable(cur)
    monkeypatch.setattr(desktop, "comfy_root", lambda: cur)
    assert desktop.pictures_tag() == "0.46.0"  # no note: from before v0.95.0
    assert desktop.swap_in_new_pictures() is False  # nothing downloaded yet
    _portable(tmp_path / "comfy-portable.new", desktop.COMFY_VERSION)
    assert desktop.swap_in_new_pictures() is True
    assert desktop.pictures_tag() == desktop.COMFY_VERSION and desktop.pictures_on_trial()
    assert (tmp_path / "comfy-portable.old" / "ComfyUI" / "main.py").exists()
    desktop.pictures_trial_passed()
    assert not (tmp_path / "comfy-portable.old").exists() and not desktop.pictures_on_trial()


def test_new_picture_engine_that_fails_goes_back(tmp_path, monkeypatch):
    from burrow import db, desktop, host
    cur = tmp_path / "comfy-portable"
    _portable(cur)
    monkeypatch.setattr(desktop, "comfy_root", lambda: cur)
    _portable(tmp_path / "comfy-portable.new", desktop.COMFY_VERSION)
    assert desktop.swap_in_new_pictures() is True
    assert desktop.pictures_roll_back() is True
    assert desktop.pictures_tag() == "0.46.0" and not desktop.pictures_on_trial()
    assert db.get_setting("picture_engine_refused") == desktop.COMFY_VERSION
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.setattr(desktop, "installed", lambda name: True)
    assert desktop.pictures_outdated() is False  # not fetched again
    db.set_setting("picture_engine_refused", "")


def test_a_new_engine_that_fails_its_check_is_never_swapped_in(tmp_path, monkeypatch):
    import asyncio

    from burrow import config, db, desktop, host
    cur = tmp_path / "comfy-portable"
    _portable(cur)
    _portable(tmp_path / "comfy-portable.new", desktop.COMFY_VERSION)
    monkeypatch.setattr(desktop, "comfy_root", lambda: cur)
    monkeypatch.setattr(config, "COMFY_MAIN", str(cur / "ComfyUI" / "main.py"))
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.setattr(desktop, "installed", lambda name: True)
    monkeypatch.setattr(desktop, "_pictures_update_tried", False)
    monkeypatch.setattr(desktop, "pictures_check", lambda root: "the GGUF add-on failed to load")
    assert desktop.pictures_outdated()
    assert asyncio.run(desktop.update_picture_engine()) is False
    assert not (tmp_path / "comfy-portable.new").exists() and desktop.pictures_tag() == "0.46.0"
    assert db.get_setting("picture_engine_refused") == desktop.COMFY_VERSION
    db.set_setting("picture_engine_refused", "")


def test_long_songs_use_ace_music_flash(monkeypatch):
    from burrow import music
    monkeypatch.setattr(music.LONG, "status", lambda: {"ready": True})
    monkeypatch.setattr(music.SONG, "status", lambda: {"ready": True})
    assert music.pick_kind("music", 120) == "music"
    assert music.pick_kind("music", 420) == "music_long"
    monkeypatch.setattr(music.SONG, "status", lambda: {"ready": False})
    assert music.pick_kind("music", 60) == "music_long"
    assert music.pick_kind("sfx", 600) == "sfx"
    monkeypatch.setattr(music.LONG, "status", lambda: {"ready": False})
    assert music.pick_kind("music", 420) == "music"


def test_flash_workflow_and_engine_defaults(monkeypatch):
    import asyncio
    from burrow import comfy, music
    wf = music.flash_workflow({"files": {"model": "ace.safetensors"}, "tags": "synthwave", "lyrics": "", "bpm": 100,
                               "keyscale": "", "seconds": 300, "seed": 7, "prefix": "x"})
    kinds = {n["class_type"] for n in wf.values()}
    assert set(music.FLASH_NODES) <= kinds and "VAEDecodeAudio" in kinds
    enc = next(n for n in wf.values() if n["class_type"] == "TextEncodeAceMusicFlash")
    assert enc["inputs"]["lyrics"] == "[Instrumental]" and "100 BPM" in enc["inputs"]["caption"]
    assert music.default_of(["INT", {"default": 4}]) == 4
    assert music.default_of([["a", "b"], {}]) == "a"
    assert music.default_of(["COMBO", {"options": ["x"]}]) == "x"

    async def info(name):
        return {"input": {"required": {"clip": ["CLIP"], "extra_knob": ["FLOAT", {"default": 0.5}]}}}
    monkeypatch.setattr(comfy.manager, "object_info", info)
    asyncio.run(music.fill_defaults(wf, ("TextEncodeAceMusicFlash",)))
    assert enc["inputs"]["extra_knob"] == 0.5 and isinstance(enc["inputs"]["clip"], list)


def test_spark_attention_is_timed_and_kept_only_when_faster(monkeypatch):
    import asyncio
    from burrow import comfy, db, video
    db.set_setting(video.SPARSE_STATE, {})
    assert video.sparse_turn() is False  # a plain clip is timed first
    video.sparse_note(False, 10.0, 832, 480, 81)
    assert video.sparse_turn() is True
    video.sparse_note(True, 6.0, 832, 480, 81)
    video.sparse_note(False, 10.0, 832, 480, 81)
    video.sparse_note(True, 6.0, 832, 480, 81)
    st = video.sparse_state()
    assert st["kept"] and "faster" in st["why"] and video.sparse_turn() is True

    db.set_setting(video.SPARSE_STATE, {})
    for used, t in ((False, 10), (True, 9.8), (False, 10), (True, 9.9)):
        video.sparse_note(used, t, 832, 480, 81)
    assert video.sparse_state()["off"] and video.sparse_turn() is False

    async def info(name):
        return {"input": {"required": {"method": [["spark-attn", "sla"]]}}} if name == "BlockSparseAttention" else {}
    monkeypatch.setattr(comfy.manager, "object_info", info)
    assert asyncio.run(video.sparse_node()) == ""  # turned off after timing
    db.set_setting(video.SPARSE_STATE, {})
    assert asyncio.run(video.sparse_node()) == "BlockSparseAttention"
    video.sparse_failed()
    assert asyncio.run(video.sparse_node()) == ""


def test_spark_attention_node_sits_after_the_model(monkeypatch):
    from burrow import video
    e = next(k for k, v in video.ENGINES.items() if not v.get("single"))
    eng = video.ENGINES[e]
    files = {k: f"{k}.safetensors" for k in video.FILES}
    s = {"engine": e, "files": files, "prompt": "a cat", "negative": "", "width": 832, "height": 480, "frames": 81,
         "fps": 16, "steps": 6, "cfg": 1.0, "shift": 5.0, "seed": 1, "speedup": True, "lively_steps": 0,
         "loras_high": [], "loras_low": [], "start_image": "", "prefix": "x", "crf": 24, "parts": [], "save": {},
         "sparse": "BlockSparseAttention"}
    wf = video.build_workflow(s)
    sp = [n for n in wf.values() if n["class_type"] == "BlockSparseAttention"]
    assert len(sp) == 2 and all(n["inputs"]["method"] == "spark-attn" for n in sp)
    samplers = [n for n in wf.values() if n["class_type"].startswith("KSampler")]
    ids = {nid for nid, n in wf.items() if n["class_type"] == "BlockSparseAttention"}
    assert all(str(k["inputs"]["model"][0]) in ids for k in samplers)
    assert eng


def test_picture_engine_falls_back_to_the_newest_real_download(monkeypatch):
    import asyncio

    import httpx
    from burrow import db, desktop
    db.set_setting(desktop.PIC_FOUND_KEY, None)
    asset = {"name": "ComfyUI_windows_portable_nvidia.7z", "browser_download_url": "https://x/a.7z", "size": 5}

    def handler(req):
        path = req.url.path
        if path.endswith(f"/tags/v{desktop.COMFY_VERSION}"):
            return httpx.Response(404, json={})
        if path.endswith("/releases"):
            return httpx.Response(200, json=[
                {"tag_name": "v0.50.0", "assets": [asset]},  # newer than Burrow knows: skipped
                {"tag_name": "v0.49.0", "assets": [asset]},
                {"tag_name": "v0.48.2", "assets": [asset]},
                {"tag_name": "v0.49.1", "assets": []},  # no Windows download
            ])
        return httpx.Response(404, json={})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await desktop._picture_release(c, desktop.ENGINES["pictures"])
    e, assets = asyncio.run(go())
    assert e["tag"] == "v0.49.0" and desktop._pictures_got == "0.49.0" and desktop.pictures_wanted() == "0.49.0"
    db.set_setting(desktop.PIC_FOUND_KEY, None)
    assert desktop.pictures_wanted() == desktop.COMFY_VERSION
