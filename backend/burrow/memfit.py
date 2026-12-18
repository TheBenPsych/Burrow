"""v0.92.0 Exact memory use for pictures and clips (batch 18, idea 7).

Chat models already learn how much graphics memory they really use on this PC (llm.remember_measured). Pictures and
clips still went by an estimate with a safety margin. Now, while a picture or clip is being made, Burrow samples the
picture engine's real memory use about once a second and keeps the peak for that setup (model, size, how many at
once, LoRAs, pose guide; for clips the video model, quality, size and length).

Next time the same setup runs, the fit check uses what was measured instead of the guess:
- measured higher than the estimate: the higher number is used straight away (safety first),
- measured lower: used once it has been seen at least twice, so one lucky run can't make Burrow overconfident.
A margin is always added on top. It works on whatever card the PC has, since it measures, it doesn't assume.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from . import db

KEY = "fit_measured_media"
MARGIN = 1.10          # measured peak x this ...
EXTRA_MB = 400         # ... plus this, for the engine's own working memory and small differences between runs
TRUST_AFTER = 2        # runs before a lower number replaces the estimate
EVERY_S = 1.0
KEEP = 300             # setups remembered


def picture_key(plan: dict[str, Any]) -> str:
    m = plan.get("model") or {}
    mp = int(int(plan.get("width") or 1024) * int(plan.get("height") or 1024) / (256 * 256))
    return (f"pic:{m.get('id', '')}:{mp}:{int(plan.get('batch') or 1)}:{len(plan.get('loras') or [])}:"
            f"{1 if plan.get('control_file') else 0}")


def clip_key(engine: str, quality: str, width: int, height: int, frames: int, loras: int = 0) -> str:
    return f"clip:{engine}:{quality}:{int(width * height / (256 * 256))}:{int(frames) // 16}:{loras}"


def measured(key: str) -> dict[str, Any] | None:
    got = (db.get_setting(KEY, {}) or {}).get(key)
    return got if isinstance(got, dict) and got.get("peak") else None


def adjust(key: str, need_mb: int, min_mb: int) -> tuple[int, int, str]:
    """(need, least, where the number came from: "estimate" or "measured")."""
    m = measured(key)
    if not m:
        return need_mb, min_mb, "estimate"
    real = int(m["peak"] * MARGIN + EXTRA_MB)
    if real > need_mb or int(m.get("n") or 0) >= TRUST_AFTER:
        return real, min(min_mb, real), "measured"
    return need_mb, min_mb, "estimate"


def remember(key: str, peak_mb: int) -> None:
    if peak_mb <= 0 or os.environ.get("BURROW_MEASURE_MEDIA", "on") == "off":  # "off": tests with fake engines
        return
    got = dict(db.get_setting(KEY, {}) or {})
    old = got.get(key) or {}
    runs = ([*(old.get("runs") or []), int(peak_mb)])[-3:]
    got[key] = {"peak": max(runs), "runs": runs, "n": int(old.get("n") or 0) + 1, "at": time.time()}
    if len(got) > KEEP:
        for k in sorted(got, key=lambda k: got[k].get("at", 0))[: len(got) - KEEP]:
            got.pop(k, None)
    db.set_setting(KEY, got)


class Tracker:
    """Samples the picture engine's memory while a job draws; stop() saves the peak for its setup."""

    def __init__(self, key: str) -> None:
        self.key = key
        self.peak = 0
        self._task: asyncio.Task[None] | None = None

    async def _sample(self) -> None:
        from . import comfy
        while True:
            try:
                self.peak = max(self.peak, await comfy.manager.vram_mb())
            except Exception:  # noqa: BLE001 - a missed sample is fine
                pass
            await asyncio.sleep(EVERY_S)

    def start(self) -> "Tracker":
        if self._task is None:
            self._task = asyncio.create_task(self._sample())
        return self

    async def stop(self, keep: bool = True) -> int:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None
            try:  # one last look: short jobs may finish between samples
                from . import comfy
                self.peak = max(self.peak, await comfy.manager.vram_mb())
            except Exception:  # noqa: BLE001
                pass
        if keep:
            remember(self.key, self.peak)
        return self.peak
