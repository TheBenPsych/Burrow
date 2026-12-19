"""2026-12-19: one memory slider (card first, then normal RAM) that the Models lists and Recommended setups follow."""
G16 = {"available": True, "total_mb": 16376, "name": "RTX 4080"}
RAM32 = {"total_mb": 32768, "available_mb": 9000}


def test_automatic_is_the_whole_safe_card_and_ram():
    from burrow import db, hf, llm, memlimit
    db.set_setting(memlimit.KEY, 0)
    lim = memlimit.limits(G16, RAM32)
    assert lim["auto"] and lim["card_mb"] == 16376 - memlimit.config.VRAM_SAFETY_MB
    assert lim["ram_mb"] == 32768 - memlimit.RAM_KEEP_MB and lim["value_mb"] == lim["max_mb"]
    assert memlimit.card_budget(lim["card_max_mb"]) == lim["card_max_mb"]
    assert memlimit.ram_allowed_mb(RAM32, G16) is None


def test_slider_fills_the_card_first_then_ram():
    from burrow import db, hf, llm, memlimit
    card = 16376 - memlimit.config.VRAM_SAFETY_MB
    db.set_setting(memlimit.KEY, 10 * 1024)
    lim = memlimit.limits(G16, RAM32)
    assert lim["card_mb"] == 10 * 1024 and lim["ram_mb"] == 0
    assert memlimit.card_budget(card) == 10 * 1024
    assert memlimit.ram_allowed_mb(RAM32, G16) == 0
    db.set_setting(memlimit.KEY, card + 6 * 1024)
    lim = memlimit.limits(G16, RAM32)
    assert lim["card_mb"] == card and lim["ram_mb"] == 6 * 1024
    assert memlimit.card_budget(card) == card
    db.set_setting(memlimit.KEY, 0)


def test_slider_can_never_go_past_the_safe_top():
    from burrow import db, hf, llm, memlimit
    db.set_setting(memlimit.KEY, 10 ** 7)
    lim = memlimit.limits(G16, RAM32)
    assert lim["value_mb"] == lim["max_mb"] and lim["ram_mb"] == 32768 - memlimit.RAM_KEEP_MB
    db.set_setting(memlimit.KEY, 0)


def test_expert_ram_follows_the_slider(monkeypatch):
    from burrow import db, hf, llm, memlimit
    monkeypatch.setattr(memlimit.gpu, "status", lambda: G16)
    monkeypatch.setattr(memlimit, "_ram", lambda: RAM32)
    db.set_setting(memlimit.KEY, 16376 - memlimit.config.VRAM_SAFETY_MB + 4096)
    assert hf.ram_for_experts(RAM32) == 4096 + llm.MOE_RAM_FLOOR_MB
    db.set_setting(memlimit.KEY, 0)
    assert hf.ram_for_experts(RAM32) == 32768 - hf.RAM_KEEP_MB + llm.MOE_RAM_FLOOR_MB
