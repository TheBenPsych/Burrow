"""v0.52.1 load speed: skip the engine's own fit trial, give Windows back mapped model pages, don't preload the
word table."""


def test_trim_memory_is_windows_only(monkeypatch):
    from burrow import host
    monkeypatch.setattr(host, "WINDOWS", False)
    assert host.trim_memory(1234) is False
    assert host.trim_memory(None) is False


def test_trim_ram_only_for_a_mapped_engine():
    from burrow import llm
    m = llm.LlamaManager()
    assert m.trim_ram() is False  # nothing loaded
    m.mapped, m.state = True, "ready"
    assert m.trim_ram() is False  # no engine process


def test_watchdog_trims_chat_engine_before_closing_parked_images(monkeypatch):
    import asyncio

    from burrow import comfy, llm, vram, warm
    ram = {"ok": False}
    monkeypatch.setattr(warm, "ram_ok", lambda *a, **k: ram["ok"])

    def trim():
        ram["ok"] = True
        return True
    monkeypatch.setattr(llm.manager, "trim_ram", trim)
    monkeypatch.setattr(comfy.manager, "parked", True)
    assert asyncio.run(vram.Swapper().check_ram()) is False  # trimming was enough: the image model stays warm


def test_preload_skips_word_table_file(tmp_path, monkeypatch):
    from burrow import config, gguf, vram
    monkeypatch.setattr(config, "LLM_DIR", tmp_path)
    (tmp_path / "main.gguf").write_bytes(b"x" * 1000)
    (tmp_path / "engram.gguf").write_bytes(b"x" * 1000)
    monkeypatch.setattr(gguf, "lazy_bytes", lambda paths: 900 if paths[0].name == "engram.gguf" else 0)
    files = vram.chat_files_to_preload({"files": ["main.gguf", "engram.gguf", "gone.gguf"]})
    assert [p.name for p in files] == ["main.gguf"]


HELP_NEW = "--load-mode {none,mmap}  --lazy-mode {auto,on,off}  --fit"


def test_word_table_model_is_read_in_on_windows():
    """v0.78.3: Qwen4 on Windows reads the model in once (the word table stays mapped by the engine), so loading
    doesn't crawl through a 20 GB mapped file, and Burrow doesn't trim memory that is now its own."""
    from burrow import llm
    args, mapped, read_in = llm.file_args(11 * 2**30, HELP_NEW, windows=True)
    assert args == ["-ot", "per_layer_token_embd=CPU", "--lazy-mode", "on", "--load-mode", "none"]
    assert mapped is False and read_in is True


def test_word_table_model_falls_back_to_mapping():
    from burrow import llm
    args, mapped, read_in = llm.file_args(5, HELP_NEW, windows=True, read_ok=False)
    assert "--load-mode" not in args and mapped is True and read_in is False
    args, mapped, read_in = llm.file_args(5, "--lazy-mode", windows=True)  # engine without --load-mode
    assert "--load-mode" not in args and mapped is True
    args, mapped, _ = llm.file_args(5, "", windows=True)  # engine without lazy mode: map like before
    assert args == ["-ot", "per_layer_token_embd=CPU"] and mapped is True


def test_linux_and_plain_models_unchanged():
    from burrow import llm
    assert llm.file_args(5, HELP_NEW, windows=False) == (["-ot", "per_layer_token_embd=CPU", "--lazy-mode", "on"], False, False)
    assert llm.file_args(0, HELP_NEW, windows=True) == (["--load-mode", "none"], False, False)
    assert llm.file_args(0, "--no-mmap", windows=True) == (["--no-mmap"], False, False)
    assert llm.file_args(0, HELP_NEW, windows=False) == ([], False, False)


HELP_DIO = ("-lm, --load-mode MODE  model loading mode (default: auto)\n- none: no special loading mode\n"
            "- mmap: memory-map model\n- dio: use DirectIO if available\n--lazy-mode --fit")


def test_direct_read_when_engine_has_it(monkeypatch, tmp_path):
    """v0.90.3: a read-in model comes straight off the drive in big pieces, unless Burrow just put it in spare RAM."""
    from burrow import db, llm
    path = tmp_path / "m.gguf"
    assert llm.engine_has_dio(HELP_DIO) and not llm.engine_has_dio(HELP_NEW)
    db.set_setting(llm.READ_TIMES, {"m": {"none": 30.0}})
    assert llm.read_mode(HELP_DIO, "m", [path], lambda p: 0.0) == "dio"
    assert llm.read_mode(HELP_DIO, "m", [path], lambda p: 0.8) == "none"  # mostly in RAM already
    assert llm.read_mode(HELP_NEW, "m", [path], lambda p: 0.0) == "none"  # older engine
    db.set_setting(llm.DIO_OFF, {"m": True})
    assert llm.read_mode(HELP_DIO, "m", [path], lambda p: 0.0) == "none"  # it failed before
    db.set_setting(llm.DIO_OFF, {})
    db.set_setting(llm.FAST_READ, False)
    assert llm.read_mode(HELP_DIO, "m", [path], lambda p: 0.0) == "none"  # switched off
    db.set_setting(llm.FAST_READ, True)
    args, mapped, read_in = llm.file_args(5, HELP_DIO, windows=True, read="dio")
    assert args[-2:] == ["--load-mode", "dio"] and mapped is False and read_in is True
    assert llm.file_args(0, HELP_DIO, windows=True, read="dio") == (["--load-mode", "dio"], False, False)
    assert llm.file_args(0, HELP_DIO, windows=False, read="dio") == ([], False, False)


def test_read_mode_keeps_the_faster_read():
    """v0.91.5: start with the usual read, try the direct read once, keep whichever was faster on this PC."""
    from pathlib import Path

    from burrow import db, llm
    path = Path("m.gguf")
    db.set_setting(llm.READ_TIMES, {})
    assert llm.read_mode(HELP_DIO, "q", [path], lambda p: 0.0) == "none"  # nothing timed yet
    llm.note_read_time("q", "none", 21.0)
    assert llm.read_mode(HELP_DIO, "q", [path], lambda p: 0.0) == "dio"  # try the direct read once
    llm.note_read_time("q", "dio", 44.0)  # Ben's PC, 2026-12-18
    assert llm.read_mode(HELP_DIO, "q", [path], lambda p: 0.0) == "none"
    db.set_setting(llm.READ_TIMES, {"q": {"none": 30.0, "dio": 10.0}})
    assert llm.read_mode(HELP_DIO, "q", [path], lambda p: 0.0) == "dio"
    llm.note_read_time("q", "cached", 3.0)  # ignored
    assert set(db.get_setting(llm.READ_TIMES)["q"]) == {"none", "dio"}


def test_menu_load_time_uses_recent_loads():
    from burrow import db, speedwatch
    db.set_setting(speedwatch.REAL, {"q": {"load_s": 60.0, "loads": 9}})
    for s in (24.0, 22.0, 26.0):
        speedwatch.note_load("q", s)
    assert speedwatch.real_speed()["q"]["load_s"] == 24


def test_preloader_reports_cached_share(tmp_path, monkeypatch):
    import threading

    from burrow import config, warm
    monkeypatch.setattr(config, "PRELOAD", True)
    monkeypatch.setattr(warm, "ram_ok", lambda *a, **k: True)
    f = tmp_path / "a.gguf"
    f.write_bytes(b"x" * 1000)
    pre = warm.Preloader()
    assert pre.cached_share(f) == 0.0
    pre._run([f], 0, "test", threading.Event())
    assert pre.cached_share(f) == 1.0
    assert pre.cached_share(f, max_age=-1) == 0.0


def test_engine_help_is_kept_between_starts(monkeypatch, tmp_path):
    import subprocess

    from burrow import config, llm
    exe = tmp_path / "llama-server"
    exe.write_text("x")
    monkeypatch.setattr(config, "LLAMA_SERVER_BIN", str(exe))
    calls = []

    def fake_run(*a, **k):
        calls.append(1)
        return subprocess.CompletedProcess(a, 0, stdout="--load-mode", stderr="")
    monkeypatch.setattr(subprocess, "run", fake_run)
    llm._help_cache.clear()
    assert llm._engine_help() == "--load-mode" and len(calls) == 1
    llm._help_cache.clear()  # the app was closed and opened again
    assert llm._engine_help() == "--load-mode" and len(calls) == 1


def test_load_during_engine_download_is_not_timed(monkeypatch):
    """v0.96.2: Ben's Qwen4 took 75 s while the new picture engine downloaded and unpacked at the same time."""
    from burrow import desktop, llm
    monkeypatch.setitem(desktop._jobs, "pictures", {"state": "working"})
    assert llm.disk_busy()
    monkeypatch.setitem(desktop._jobs, "pictures", {"state": "done"})
    assert not llm.disk_busy()


def test_picture_engine_update_waits_for_chat_model(monkeypatch):
    import asyncio

    from burrow import desktop, startup
    order = []

    async def fake_inner(delay):
        order.append("chat")

    async def fake_update():
        order.append("pictures")
        return True

    monkeypatch.setattr(startup, "_auto_load", fake_inner)
    monkeypatch.setattr(desktop, "pictures_outdated", lambda: True)
    monkeypatch.setattr(desktop, "update_picture_engine", fake_update)

    async def run():
        await startup.auto_load(0)
        await asyncio.gather(*startup._background)
    asyncio.run(run())
    assert order == ["chat", "pictures"]
