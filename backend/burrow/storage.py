"""Where Burrow keeps things, how fast those drives are, and how much room is left (Settings → Storage)."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any

from . import config, host

MOUNTS = os.environ.get("BURROW_MOUNTS", "/proc/mounts")
# Filesystems that go through Windows file sharing: much slower for big model files than Docker's own disk.
SLOW_FS = {"9p", "drvfs", "v9fs", "cifs", "smb3", "smbfs", "fuse", "fuseblk", "fuse.sshfs", "virtiofs", "nfs", "nfs4"}
TEST_MB = 256


def _mounts() -> list[tuple[str, str]]:
    if host.WINDOWS and MOUNTS == "/proc/mounts":  # drives like C:\ (NTFS) instead of Linux mount points
        return [(mnt, typ.lower()) for _dev, mnt, typ in host.disks()]
    out = []
    try:
        with open(MOUNTS) as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3:
                    out.append((parts[1].replace("\\040", " "), parts[2]))
    except OSError:
        pass
    return out


def fs_type(path: Path) -> str:
    """Filesystem type of the mount that holds `path` (longest matching mount point)."""
    p = str(path.resolve())
    best, kind = "", ""
    for mnt, typ in _mounts():
        if host.WINDOWS and MOUNTS == "/proc/mounts":
            hit = p.lower().startswith(mnt.lower())
        else:
            hit = p == mnt or p.startswith(mnt.rstrip("/") + "/") or mnt == "/"
        if hit and len(mnt) >= len(best):
            best, kind = mnt, typ
    return kind


def folder_size(path: Path, limit: float = 3.0) -> tuple[int, bool]:
    """Bytes used under `path`. Stops after `limit` seconds (returns what it counted and False)."""
    total, t0 = 0, time.monotonic()
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
        if time.monotonic() - t0 > limit:
            return total, False
    return total, True


LOCATIONS = {
    "models": ("Models", "Chat and picture models (the big files)", lambda: config.MODELS_DIR),
    "pictures": ("Pictures", "Your gallery", lambda: config.GALLERY_DIR),
    "data": ("Chats and settings", "Chats, projects, characters, settings and logs", lambda: config.DATA_DIR),
}


def overview() -> dict[str, Any]:
    out = []
    for key, (name, what, where) in LOCATIONS.items():
        path = where()
        du = shutil.disk_usage(path)
        size, complete = folder_size(path)
        if key == "data":  # the gallery is listed on its own
            gal = config.GALLERY_DIR
            if config.DATA_DIR in gal.resolve().parents:
                size = max(size - folder_size(gal)[0], 0)
        kind = fs_type(path)
        out.append({"key": key, "name": name, "what": what, "path": str(path), "fs": kind or "unknown",
                    "fast": kind not in SLOW_FS, "used_bytes": size, "size_complete": complete,
                    "free_bytes": du.free, "total_bytes": du.total, "device": os.stat(path).st_dev})
    devices = {loc["device"] for loc in out}
    return {"locations": out, "one_disk": len(devices) == 1, "desktop": host.DESKTOP}


def speed_test(key: str) -> dict[str, Any]:
    """Write then read a temporary 256 MB file in that location. Doesn't touch your models or the RAM cache of them."""
    if key not in LOCATIONS:
        raise ValueError("Unknown location")
    path = LOCATIONS[key][2]()
    if shutil.disk_usage(path).free < (TEST_MB + 1024) * 1024 * 1024:
        raise ValueError("Not enough free space to run the speed test here.")
    tmp = path / f".burrow-speedtest-{os.getpid()}"
    block = os.urandom(4 * 1024 * 1024)
    try:
        t0 = time.monotonic()
        with open(tmp, "wb", buffering=0) as f:
            for _ in range(TEST_MB // 4):
                f.write(block)
            os.fsync(f.fileno())
        write_s = time.monotonic() - t0
        fd = os.open(tmp, os.O_RDONLY)
        try:
            if hasattr(os, "posix_fadvise"):
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)  # forget it from RAM so we time the drive
            t0 = time.monotonic()
            while os.read(fd, 4 * 1024 * 1024):
                pass
            read_s = time.monotonic() - t0
        finally:
            os.close(fd)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    read = TEST_MB / max(read_s, 1e-3)
    write = TEST_MB / max(write_s, 1e-3)
    return {"key": key, "read_mb_s": round(read), "write_mb_s": round(write), "rating": rate(read),
            "load_17gb_s": round(17 * 1024 / read, 1)}


def rate(read_mb_s: float) -> str:
    if read_mb_s >= 1500:
        return "Very fast (NVMe SSD)"
    if read_mb_s >= 400:
        return "Fast (SSD)"
    if read_mb_s >= 120:
        return "Slow (hard drive or Windows folder)"
    return "Very slow"
