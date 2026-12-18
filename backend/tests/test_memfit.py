"""v0.92.0 batch 18 idea 7: measured memory for pictures and clips."""
import asyncio


def test_adjust_rules(monkeypatch):
    monkeypatch.setenv("BURROW_MEASURE_MEDIA", "on")
    from burrow import db, memfit
    db.set_setting(memfit.KEY, {})
    k = memfit.clip_key("wan", "fast", 832, 480, 81)
    assert memfit.adjust(k, 18000, 12000) == (18000, 12000, "estimate")
    memfit.remember(k, 12000)  # lower than the guess, seen once: not trusted yet
    assert memfit.adjust(k, 18000, 15000)[2] == "estimate"
    memfit.remember(k, 12500)
    need, least, src = memfit.adjust(k, 18000, 15000)
    assert src == "measured" and need == int(12500 * memfit.MARGIN + memfit.EXTRA_MB) and least == need
    big = memfit.clip_key("wan", "hd", 1280, 720, 81)
    memfit.remember(big, 21000)  # higher than the guess: used at once
    need, _, src = memfit.adjust(big, 15000, 12000)
    assert src == "measured" and need > 21000


def test_tracker_keeps_the_peak(monkeypatch):
    monkeypatch.setenv("BURROW_MEASURE_MEDIA", "on")
    from burrow import comfy, memfit
    seen = iter([3000, 9000, 7000] + [5000] * 50)

    async def fake_vram(strict=False):
        return next(seen)
    monkeypatch.setattr(comfy.manager, "vram_mb", fake_vram)
    monkeypatch.setattr(memfit, "EVERY_S", 0.01)

    async def run():
        t = memfit.Tracker("pic:test:16:1:0:0").start()
        await asyncio.sleep(0.08)
        return await t.stop()
    assert asyncio.run(run()) == 9000
    assert memfit.measured("pic:test:16:1:0:0")["peak"] == 9000
