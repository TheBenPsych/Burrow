"""Read GPU memory with nvidia-smi (works inside Docker when the GPU is shared)."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from collections import deque
from typing import Any

from . import host

_cache: tuple[float, dict[str, Any]] | None = None
_lock = threading.Lock()  # one nvidia-smi at a time
# v0.45.0 graphics card watcher: the last 10 minutes or so of readings (time, °C, watts, MB used, % busy)
history: deque[tuple[float, int, float, int, int]] = deque(maxlen=400)
HOT_C = 83  # an RTX 3090 starts slowing itself down around here
BASE = "name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu"
EXTRA = ",power.draw,power.limit,fan.speed,clocks.gr"
_extra_ok = True  # some drivers don't know the extra fields: then ask without them


def _run(exe: str, fields: str) -> list[str]:
    return subprocess.run([exe, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
                          capture_output=True, text=True, timeout=5, check=True, **host.no_window()).stdout.strip().splitlines()


def _query() -> dict[str, Any]:
    global _extra_ok
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"available": False, "reason": "nvidia-smi not found (is the GPU shared with Docker?)"}
    try:
        try:
            out = _run(exe, BASE + (EXTRA if _extra_ok else ""))
        except subprocess.CalledProcessError:
            if not _extra_ok:
                raise
            _extra_ok = False
            out = _run(exe, BASE)
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": f"nvidia-smi failed: {e}"}
    if not out:
        return {"available": False, "reason": "No NVIDIA GPU found"}
    parts = [p.strip() for p in out[0].split(",")]

    def num(i: int) -> float:
        try:
            return float(parts[i]) if len(parts) > i else 0.0
        except ValueError:  # "[N/A]"
            return 0.0

    return {
        "available": True,
        "name": parts[0],
        "total_mb": int(num(1)),
        "used_mb": int(num(2)),
        "free_mb": int(num(3)),
        "util_pct": int(num(4)),
        "temp_c": int(num(5)),
        "power_w": round(num(6), 1),
        "power_limit_w": round(num(7), 1),
        "fan_pct": int(num(8)),
        "clock_mhz": int(num(9)),
    }


def status(max_age: float = 1.5) -> dict[str, Any]:
    """GPU status, cached for a moment so many UI polls don't spam nvidia-smi."""
    global _cache
    with _lock:
        now = time.monotonic()
        if _cache and now - _cache[0] < max_age:
            return _cache[1]
        s = _query()
        if not s["available"] and _cache and _cache[1].get("available"):
            # nvidia-smi sometimes hiccups when the card is very busy. Ask again before deciding the GPU is gone,
            # because "can't read the GPU" turns off the fit checks.
            time.sleep(0.3)
            s = _query()
        if s.get("available"):
            s["hot"] = s.get("temp_c", 0) >= HOT_C
            history.append((time.time(), s.get("temp_c", 0), s.get("power_w", 0.0), s.get("used_mb", 0),
                            s.get("util_pct", 0)))
        _cache = (time.monotonic(), s)
        return s


def watch() -> dict[str, Any]:
    """Now plus the recent readings, for the graphics card watcher."""
    now = status()
    return {"now": now, "hot_c": HOT_C, "history": [
        {"t": round(t, 1), "temp_c": c, "power_w": w, "used_mb": m, "util_pct": u} for t, c, w, m, u in history]}


def invalidate() -> None:
    global _cache
    _cache = None


COOL_TO = HOT_C - 6   # wait until the card is this cool again
COOL_MAX = 240        # seconds: never wait longer than this for one job


async def cool_down(set_status, should_stop=lambda: False) -> float:  # noqa: ANN001 - small callbacks
    """Cool-down mode (on by default): when the card is hot, wait a little before the next picture or clip, so it
    doesn't run hot for hours. Returns the seconds waited."""
    import asyncio
    from . import db
    if not db.get_setting("gpu_cooldown", True):
        return 0.0
    s = await asyncio.to_thread(status, 0)
    if not s.get("available") or s.get("temp_c", 0) < HOT_C:
        return 0.0
    t0 = time.monotonic()
    first = s.get("temp_c", 0)
    while time.monotonic() - t0 < COOL_MAX and not should_stop():
        set_status(f"Letting the graphics card cool down ({s.get('temp_c', 0)}°C)…")
        await asyncio.sleep(2)
        s = await asyncio.to_thread(status, 0)
        if s.get("temp_c", 0) <= COOL_TO or not s.get("available"):
            break
    waited = time.monotonic() - t0
    try:
        from . import autolog
        autolog.record("cooldown", f"Let the graphics card cool down for {waited:.0f} s ({first}°C → {s.get('temp_c', 0)}°C)")
    except Exception:  # noqa: BLE001 - the timeline is a nice-to-have
        pass
    return waited
