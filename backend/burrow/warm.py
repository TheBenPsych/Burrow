"""Keeping models "warm" in system RAM so swaps are fast, without ever starving the PC of memory.

Three tricks, all checked against how much RAM is really free:

- The image engine keeps running between pictures. When chat needs the graphics card, Burrow asks it to move its
  model out of VRAM into RAM ("parked") instead of shutting it down, so the next picture skips the engine start and
  the read from disk.
- Linux keeps recently read files in spare RAM (the "page cache"). Burrow reads the model you'll probably want next
  into that cache while you aren't waiting on anything ("preloading"), so loading it later comes from RAM, not disk.
  The cache is given back instantly whenever something else needs the memory, so it can't freeze anything.
- A watchdog checks free RAM every few seconds and throws away the parked image model if memory runs low.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

from . import config, host

MEMINFO = os.environ.get("BURROW_MEMINFO", "/proc/meminfo")
CHUNK = 16 * 1024 * 1024
PARTIAL_MIN_MB = 2048


def ram() -> dict[str, int]:
    """RAM of the Docker/WSL machine Burrow runs in (MB). Zeros if it can't be read."""
    if host.WINDOWS and MEMINFO == "/proc/meminfo":  # the desktop app: Windows itself, all of the PC's RAM
        got = host.meminfo_mb()
        return {"total_mb": got[0], "available_mb": got[1]} if got else {"total_mb": 0, "available_mb": 0}
    vals: dict[str, int] = {}
    try:
        with open(MEMINFO) as f:
            for line in f:
                key, _, rest = line.partition(":")
                parts = rest.split()
                if parts:
                    vals[key] = int(parts[0]) // 1024  # kB -> MB
    except (OSError, ValueError):
        return {"total_mb": 0, "available_mb": 0}
    return {"total_mb": vals.get("MemTotal", 0), "available_mb": vals.get("MemAvailable", vals.get("MemFree", 0))}


def ram_ok(extra_mb: int = 0) -> bool:
    """Is there still at least the safety floor of free RAM, plus `extra_mb` for what's about to happen?"""
    r = ram()
    if not r["total_mb"]:
        return True  # can't tell (not Linux): don't block anything on it
    return r["available_mb"] - extra_mb >= config.RAM_FLOOR_MB


def rss_mb(pid: int | None) -> int:
    """RAM a process is holding (MB)."""
    if not pid:
        return 0
    if host.WINDOWS:
        return host.rss_mb(pid)
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


class Preloader:
    """Reads model files into the page cache in the background, one at a time, and stops the moment it's asked to
    (a swap starts) or RAM gets low."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.current: str = ""
        self.last: dict[str, Any] | None = None
        self.read: dict[str, tuple[float, int, int]] = {}  # v0.90.3: path -> (when, bytes read, file size)

    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, paths: list[Path], reason: str, partial: bool = False) -> bool:
        """Begin preloading. Returns False (and does nothing) if the files wouldn't fit in spare RAM. With
        `partial`, a model bigger than the spare RAM is read as far as fits (at least 2 GB), so that much of it
        loads from RAM later and only the rest from disk."""
        if not config.PRELOAD:
            return False
        files = [p for p in paths if p.is_file()]
        if not files:
            return False
        size_mb = sum(p.stat().st_size for p in files) // (1024 * 1024)
        r = ram()
        spare = r["available_mb"] - config.RAM_FLOOR_MB
        limit_mb = size_mb
        if r["total_mb"] and size_mb > spare and partial and spare >= PARTIAL_MIN_MB:
            limit_mb = spare
        elif r["total_mb"] and size_mb > spare:
            self.last = {"reason": reason, "state": "skipped", "size_mb": size_mb,
                         "note": "Not enough spare RAM to preload this model."}
            return False
        self.cancel()
        self._stop = threading.Event()
        stop = self._stop
        self._thread = threading.Thread(target=self._run, args=(files, size_mb, reason, stop, limit_mb), daemon=True,
                                        name="burrow-preload")
        self._thread.start()
        return True

    def cancel(self, wait: float = 2.0) -> None:
        self._stop.set()
        t = self._thread
        if t and t.is_alive():
            t.join(wait)

    def _run(self, files: list[Path], size_mb: int, reason: str, stop: threading.Event,
             limit_mb: int | None = None) -> None:
        t0 = time.monotonic()
        done = 0
        state = "done"
        limit = (limit_mb if limit_mb is not None else size_mb) * 1024 * 1024
        part = limit_mb is not None and limit_mb < size_mb
        for p in files:
            self.current = p.name
            try:
                with open(p, "rb", buffering=0) as f:
                    n = 0
                    while not stop.is_set():
                        b = f.read(CHUNK)
                        if not b:
                            break
                        done += len(b)
                        n += 1
                        if part and done >= limit:  # that's all the spare RAM there is
                            state = "partial"
                            stop.set()
                        if n % 16 == 0 and not ram_ok():  # every 256 MB, make sure the PC still has room
                            state = "stopped_low_ram"
                            stop.set()
            except OSError:
                state = "failed"
                break
            try:
                self.read[str(p)] = (time.monotonic(), n * CHUNK, p.stat().st_size)
            except OSError:
                pass
            if stop.is_set():
                if state == "done":
                    state = "cancelled"
                break
        self.current = ""
        self.last = {"reason": reason, "state": state, "size_mb": size_mb, "read_mb": done // (1024 * 1024),
                     "seconds": round(time.monotonic() - t0, 1)}

    def cached_share(self, path: Path, max_age: float = 3600.0) -> float:
        """v0.90.3: how much of a file Burrow itself read into spare RAM within the last hour (0 to 1). A model that is
        mostly there loads quicker through the file cache than straight from the drive (llm.read_mode)."""
        hit = self.read.get(str(path))
        if not hit or time.monotonic() - hit[0] > max_age or hit[2] <= 0:
            return 0.0
        return min(1.0, hit[1] / hit[2])

    def status(self) -> dict[str, Any]:
        return {"busy": self.busy(), "file": self.current, "last": self.last}


preloader = Preloader()
