"""v0.75.2: PCs without an NVIDIA card (AMD, Intel Arc, or no card at all). Named to run after test_app.py, which
needs to be the first to start the app."""


def test_reading_the_engines_device_list():
    from burrow import gpu
    text = ("Available devices:\n"
            "  Vulkan0: AMD Radeon RX 7800 XT (16368 MiB, 15900 MiB free)\n"
            "  Vulkan1: AMD Radeon(TM) Graphics (15000 MiB, 14000 MiB free)\n")
    got = gpu.parse_devices(text)
    assert got[0] == {"id": "Vulkan0", "name": "AMD Radeon RX 7800 XT", "total_mb": 16368, "free_mb": 15900}
    assert len(got) == 2 and gpu.built_in(got[1]["name"]) and not gpu.built_in(got[0]["name"])
    assert gpu.parse_devices("nothing here") == []
    assert gpu.built_in("Intel(R) UHD Graphics 770") and gpu.built_in("Intel(R) Iris(R) Xe Graphics")
    assert not gpu.built_in("Intel(R) Arc(TM) A750 Graphics")
    assert gpu.maker("Intel(R) Arc(TM) A750 Graphics") == "intel" and gpu.maker("NVIDIA GeForce RTX 3090") == "nvidia"


def test_which_engine_a_pc_gets(monkeypatch):
    from burrow import desktop, gpu, host
    monkeypatch.delenv("BURROW_CARD_KIND", raising=False)
    monkeypatch.setattr(host, "WINDOWS", True)
    monkeypatch.setattr(gpu.shutil, "which", lambda name: None)

    def cards(names):
        monkeypatch.setattr(gpu, "windows_cards", lambda: names)
        return gpu.card_kind()

    assert cards(["AMD Radeon RX 7800 XT"]) == "vulkan"
    assert cards(["Intel(R) UHD Graphics 770", "Intel(R) Arc(TM) A750 Graphics"]) == "vulkan"
    assert cards(["Intel(R) UHD Graphics 770"]) == "cpu"
    assert cards(["AMD Radeon(TM) Graphics"]) == "cpu"
    assert cards(["NVIDIA GeForce RTX 3090"]) == "nvidia"       # card there, driver tool missing: as before
    assert cards(None) == "nvidia"                              # couldn't tell: as before
    monkeypatch.setattr(gpu, "windows_cards", lambda: ["AMD Radeon RX 7800 XT"])
    assert desktop.wanted_tag() == desktop.LLAMA_BUILD + "+vulkan"
    e = {**desktop.ENGINES["chat"], "assets": desktop.CHAT_ASSETS["vulkan"]}
    names = [{"name": n} for n in ("llama-b1-bin-win-cuda-12.4-x64.zip", "llama-b1-bin-win-vulkan-x64.zip",
                                   "llama-b1-bin-win-cpu-x64.zip")]
    assert [a["name"] for a in desktop.pick_assets(e, names)] == ["llama-b1-bin-win-vulkan-x64.zip"]
    e = {**desktop.ENGINES["chat"], "assets": desktop.CHAT_ASSETS["cpu"]}
    assert [a["name"] for a in desktop.pick_assets(e, names)] == ["llama-b1-bin-win-cpu-x64.zip"]
    monkeypatch.setattr(gpu.shutil, "which", lambda name: "nvidia-smi")
    assert gpu.card_kind() == "nvidia" and desktop.wanted_tag() == desktop.LLAMA_BUILD


def test_other_cards_are_read_through_the_engine(monkeypatch):
    from burrow import gpu

    class R:
        stdout = "Available devices:\n  Vulkan0: Intel(R) Arc(TM) A750 Graphics (8128 MiB, 7900 MiB free)\n"
        stderr = ""

    monkeypatch.setattr(gpu, "card_kind", lambda: "vulkan")
    monkeypatch.setattr(gpu.subprocess, "run", lambda *a, **k: R())
    s = gpu._query_other("no nvidia-smi")
    assert s["available"] and s["total_mb"] == 8128 and s["used_mb"] == 228 and s["backend"] == "vulkan"
    monkeypatch.setattr(gpu, "card_kind", lambda: "cpu")
    s = gpu._query_other("no nvidia-smi")
    assert not s["available"] and s["no_card"]
    monkeypatch.setattr(gpu, "card_kind", lambda: "nvidia")
    s = gpu._query_other("no nvidia-smi")
    assert not s["available"] and "no_card" not in s and s["reason"] == "no nvidia-smi"


def test_no_card_picks():
    from burrow import recommend
    data = recommend.plus_no_card(recommend.bundled())
    assert recommend.validate(data) == []
    assert data["tiers"][0]["id"] == "cpu"
    mine = [s for s in data["setups"] if s["tier"] == "cpu"]
    assert mine and all(s["mode"] == "chat_only" and s["picks"] == [{"slot": "chat", "model": "qwen35-4b"}] for s in mine)
    assert recommend.plus_no_card(data) is data  # added once
    assert recommend.tier_for({"available": False, "no_card": True}, data)["id"] == "cpu"
    assert recommend.tier_for({"available": False}, data) is None               # a card that couldn't be read
    assert recommend.tier_for({"available": True, "total_mb": 6000}, data)["id"] == "8"  # small cards stay cards
    assert recommend.tier_for({"available": True, "total_mb": 24576}, data)["id"] == "24"
