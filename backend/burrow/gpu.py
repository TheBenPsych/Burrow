"""Read GPU memory with nvidia-smi (works inside Docker when the GPU is shared).

v0.75.2: PCs without an NVIDIA card. AMD and Intel Arc cards are read through the chat engine's own device list
(its Vulkan build prints each card with its total and free memory). A PC with no separate graphics card (or only
the graphics built into the processor) is "no card": chat runs on the processor and the fit checks use RAM.
Nothing here changes for NVIDIA cards: this path is only taken when nvidia-smi isn't there."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from typing import Any

from . import host

# Graphics built into the processor share normal RAM: fine for the screen, far too slow for AI models.
_BUILT_IN = re.compile(r"\b(UHD|HD Graphics|Iris|Radeon\(TM\) Graphics|Radeon Graphics|Vega \d+ Graphics|Vega \d+$|"
                       r"Microsoft Basic|llvmpipe|SwiftShader)", re.I)
_DEVICE_LINE = re.compile(r"^\s*([A-Za-z]+\d+):\s*(.+?)\s*\((\d+) MiB, (\d+) MiB free\)\s*$")
_names: list[str] | None = None
_names_read = False


def built_in(name: str) -> bool:
    return bool(_BUILT_IN.search(name or ""))


def maker(name: str) -> str:
    n = (name or "").lower()
    return ("nvidia" if "nvidia" in n or "geforce" in n or "rtx" in n else
            "amd" if "amd" in n or "radeon" in n else "intel" if "intel" in n or "arc" in n else "other")


def windows_cards() -> list[str] | None:
    """The names of this PC's graphics adapters, from Windows (None when they couldn't be read). Read once."""
    global _names, _names_read
    if _names_read:
        return _names
    _names_read = True
    if not host.WINDOWS:
        return None
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                              "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }"],
                             capture_output=True, text=True, timeout=15, **host.no_window()).stdout
        _names = [ln.strip() for ln in out.splitlines() if ln.strip()]
    except Exception:  # noqa: BLE001
        _names = None
    return _names


def card_kind() -> str:
    """Which chat engine this PC needs: "nvidia" (as always), "vulkan" (an AMD or Intel Arc card) or "cpu" (no
    separate card). Any doubt = "nvidia", so nothing changes on PCs that worked before."""
    forced = os.environ.get("BURROW_CARD_KIND", "")
    if forced in ("nvidia", "vulkan", "cpu"):
        return forced
    if shutil.which("nvidia-smi") or not host.WINDOWS:
        return "nvidia"
    names = windows_cards()
    if not names or any(maker(n) == "nvidia" for n in names):
        return "nvidia"
    return "vulkan" if any(not built_in(n) and maker(n) in ("amd", "intel") for n in names) else "cpu"


def parse_devices(text: str) -> list[dict[str, Any]]:
    """The chat engine's --list-devices lines: "  Vulkan0: AMD Radeon RX 7800 XT (16368 MiB, 15900 MiB free)"."""
    out = []
    for line in (text or "").splitlines():
        m = _DEVICE_LINE.match(line)
        if m:
            out.append({"id": m.group(1), "name": m.group(2), "total_mb": int(m.group(3)), "free_mb": int(m.group(4))})
    return out


def _query_other(why: str) -> dict[str, Any]:
    """No nvidia-smi. Ask the chat engine which cards it can use."""
    from . import config
    kind = card_kind()
    if kind == "nvidia":  # an NVIDIA PC whose driver tool is missing, Docker without the card shared…: as before
        return {"available": False, "reason": why}
    if kind == "cpu":
        return {"available": False, "reason": "This PC has no separate graphics card, so chat runs on the processor.",
                "no_card": True}
    try:
        r = subprocess.run([config.LLAMA_SERVER_BIN, "--list-devices"], capture_output=True, text=True, timeout=20,
                           **host.no_window())
        cards = [d for d in parse_devices(r.stdout + "\n" + r.stderr) if not built_in(d["name"])]
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": f"Couldn't read the graphics card: {e}"}
    if not cards:
        return {"available": False, "reason": "The chat engine found no graphics card it can use."}
    d = max(cards, key=lambda c: c["total_mb"])
    return {"available": True, "name": d["name"], "total_mb": d["total_mb"], "free_mb": d["free_mb"],
            "used_mb": max(d["total_mb"] - d["free_mb"], 0), "util_pct": 0, "temp_c": 0, "power_w": 0.0,
            "power_limit_w": 0.0, "fan_pct": 0, "clock_mhz": 0, "maker": maker(d["name"]), "backend": "vulkan"}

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
        return _query_other("nvidia-smi not found (is the GPU shared with Docker?)")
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
        if _cache and _cache[1].get("backend") == "vulkan" and max_age > 0:
            max_age = max(max_age, 5.0)  # asking the engine is heavier than nvidia-smi: not on every poll
        if _cache and _cache[1].get("no_card"):
            max_age = max(max_age, 60.0)
        if _cache and now - _cache[0] < max_age:
            return _lendable(_cache[1])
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
        return _lendable(s)


def _lendable(s: dict[str, Any]) -> dict[str, Any]:
    """v0.75.2: a helper model that sits on the card leaves the moment anything else needs the card, so its memory
    counts as free in every fit check and meter."""
    try:
        from . import helper
        mb = int(helper.helper.card_mb) if helper.helper.on_card else 0
    except Exception:  # noqa: BLE001
        mb = 0
    if not mb or not s.get("available"):
        return s
    mb = min(mb, int(s.get("used_mb") or 0))
    return {**s, "used_mb": s["used_mb"] - mb, "free_mb": s["free_mb"] + mb, "helper_mb": mb}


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
