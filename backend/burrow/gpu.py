"""Read GPU memory with nvidia-smi (works inside Docker when the GPU is shared)."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from typing import Any

from . import host

_cache: tuple[float, dict[str, Any]] | None = None
_lock = threading.Lock()  # one nvidia-smi at a time


def _query() -> dict[str, Any]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"available": False, "reason": "nvidia-smi not found (is the GPU shared with Docker?)"}
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=True, **host.no_window(),
        ).stdout.strip().splitlines()
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": f"nvidia-smi failed: {e}"}
    if not out:
        return {"available": False, "reason": "No NVIDIA GPU found"}
    parts = [p.strip() for p in out[0].split(",")]

    def num(s: str) -> int:
        try:
            return int(float(s))
        except ValueError:
            return 0

    return {
        "available": True,
        "name": parts[0],
        "total_mb": num(parts[1]),
        "used_mb": num(parts[2]),
        "free_mb": num(parts[3]),
        "util_pct": num(parts[4]) if len(parts) > 4 else 0,
        "temp_c": num(parts[5]) if len(parts) > 5 else 0,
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
        _cache = (time.monotonic(), s)
        return s


def invalidate() -> None:
    global _cache
    _cache = None
