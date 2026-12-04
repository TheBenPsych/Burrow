"""v0.51.2 load speed: skip the engine's own fit trial, give Windows back mapped model pages, don't preload the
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
