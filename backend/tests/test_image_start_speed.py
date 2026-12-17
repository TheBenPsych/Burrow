"""v0.90.3: the image engine starts in the background after the chat model is ready (when there's room), and the
waiting message uses the real start time on this PC."""
import asyncio


def _setup(monkeypatch, free_mb=6000, ram=True):
    from burrow import comfy, config, gpu, pictures, vram, warm
    calls = {"start": 0, "stop": 0}

    async def start(*a, **k):
        calls["start"] += 1

    async def stop(*a, **k):
        calls["stop"] += 1
    monkeypatch.setattr(comfy.manager, "ensure_started", start)
    monkeypatch.setattr(comfy.manager, "stop", stop)
    monkeypatch.setattr(comfy.manager, "running", lambda: False)
    monkeypatch.setattr(comfy.manager, "busy", False)
    monkeypatch.setattr(comfy.manager, "parked", False)
    monkeypatch.setattr(comfy.manager, "emptied", False)
    monkeypatch.setattr(config, "COMFY_MAIN", __file__)
    monkeypatch.setattr(pictures, "image_models", lambda: [{"id": "x"}])
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "free_mb": free_mb})
    monkeypatch.setattr(warm, "ram_ok", lambda *a, **k: ram)
    return vram.Swapper(), calls


def test_engine_starts_early_when_there_is_room(monkeypatch):
    from burrow import comfy
    sw, calls = _setup(monkeypatch)
    assert asyncio.run(sw.prestart_images()) is True
    assert calls == {"start": 1, "stop": 0}
    assert comfy.manager.parked and comfy.manager.emptied  # kept running with no model, like after a picture


def test_engine_not_started_without_room(monkeypatch):
    from burrow import config, db, vram
    sw, calls = _setup(monkeypatch, free_mb=config.VRAM_SAFETY_MB + 100)
    assert asyncio.run(sw.prestart_images()) is False
    sw, calls2 = _setup(monkeypatch, ram=False)
    assert asyncio.run(sw.prestart_images()) is False
    db.set_setting(vram.EARLY_ENGINE, False)
    sw, calls3 = _setup(monkeypatch)
    assert asyncio.run(sw.prestart_images()) is False
    db.set_setting(vram.EARLY_ENGINE, True)
    assert calls["start"] == calls2["start"] == calls3["start"] == 0


def test_engine_stopped_if_it_took_the_safety_room(monkeypatch):
    from burrow import config, gpu
    sw, calls = _setup(monkeypatch)
    free = iter([6000, config.VRAM_SAFETY_MB - 1])
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "free_mb": next(free)})
    assert asyncio.run(sw.prestart_images()) is False
    assert calls == {"start": 1, "stop": 1}


def test_start_message_uses_real_time():
    from burrow import comfy, db
    db.set_setting(comfy.START_S, 0)
    assert comfy.start_hint() == "the first time takes about a minute"
    comfy.note_start_seconds(41.0)
    assert comfy.start_hint() == "about 40 seconds"
    comfy.note_start_seconds(9.0)  # averages with the last one: 25
    assert comfy.start_hint() == "about 25 seconds"
