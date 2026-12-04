"""v0.43.0 Safe updates.

- Safety copy before updates: right before an update installs, Burrow copies your chats, characters and settings
  (the database) to a "safety" folder. The newest three are kept. This happens only at update time, never on a timer.
- Self-test after updates: the first time a new version opens, it checks itself (the database reads back, the app's
  page is there, the chat engine is still in place). If something is broken, the desktop app goes back to the version
  you had by itself, and that version isn't offered again until a newer one comes out.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter

from . import autolog, config, db, host

router = APIRouter()
KEEP = 3


def safety_dir() -> Path:
    d = config.DATA_DIR / "safety"
    d.mkdir(parents=True, exist_ok=True)
    return d


def safety_copy(reason: str = "update") -> Path | None:
    """Copy the database (chats, characters, settings, projects...) with SQLite's own backup, which is safe while
    Burrow is running. Keeps the newest KEEP copies. Never raises."""
    try:
        dest = safety_dir() / f"burrow-v{config.VERSION}-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() // 1000 % 1000000:06d}.db"
        src = db.connect()
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
        finally:
            out.close()
        for old in sorted(safety_dir().glob("burrow-v*.db"), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP:]:
            old.unlink(missing_ok=True)
        autolog.record("update", f"Made a safety copy of your chats, characters and settings before the {reason} "
                       f"(kept in {dest.parent.name}/{dest.name}).")
        return dest
    except Exception:  # noqa: BLE001 - a copy that can't be made never blocks the update
        return None


def copies() -> list[dict[str, Any]]:
    return [{"name": p.name, "bytes": p.stat().st_size, "at": p.stat().st_mtime}
            for p in sorted(safety_dir().glob("burrow-v*.db"), key=lambda p: p.stat().st_mtime, reverse=True)]


# ---------------- self-test ----------------

def self_test() -> list[str]:
    """What's broken after an update ([] = all good). Only things an update itself can break."""
    problems = []
    try:
        with db.tx() as conn:
            ok = conn.execute("PRAGMA quick_check").fetchone()[0]
        if ok != "ok":
            problems.append(f"the database didn't read back cleanly ({ok})")
    except Exception as e:  # noqa: BLE001
        problems.append(f"the database couldn't be opened ({e})")
    if host.DESKTOP and getattr(sys, "frozen", False) and not (config.STATIC_DIR / "index.html").exists():
        problems.append("the app's page is missing")
    if db.get_setting("engine_present", False) and not Path(config.LLAMA_SERVER_BIN).exists():
        problems.append("the chat engine is missing")
    return problems


def can_roll_back() -> bool:
    return host.WINDOWS and host.DESKTOP and bool(getattr(sys, "frozen", False))


async def release_for(version: str) -> dict[str, Any] | None:
    """The installer of an earlier desktop version."""
    from . import desktop, selfupdate, updater
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as c:
        r = await c.get(f"{desktop.GITHUB_API}/repos/{updater.REPO}/releases/tags/desktop-v{version}",
                        headers={"Accept": "application/vnd.github+json"})
    if r.status_code != 200:
        return None
    asset = next((a for a in r.json().get("assets") or [] if a.get("name") == selfupdate.ASSET), None)
    if not asset:
        return None
    return {"version": version, "name": selfupdate.ASSET, "url": asset["browser_download_url"],
            "size": int(asset.get("size") or 0), "sha256": str(asset.get("digest") or "").removeprefix("sha256:")}


async def roll_back(version: str) -> str:
    from . import desktop, selfupdate
    rel = await release_for(version)
    if not rel:
        return f"couldn't find version {version} to go back to"
    setup = host.home() / "updates" / f"Burrow-Setup-{version}.exe"
    job: dict[str, Any] = {"state": "working", "done_mb": 0, "total_mb": rel["size"] // 2 ** 20}
    await desktop.download(rel, setup, job)
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    flags = 0x08000000 | host.outside_job().get("creationflags", 0)
    subprocess.Popen([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command",
                      selfupdate.installer_script(os.getpid(), setup, Path(sys.executable),
                                                  config.LOG_DIR / "desktop-update.log")], creationflags=flags, close_fds=True)
    (host.home() / "quit-now").write_text("1")
    return f"going back to {version}"


def skipped_version() -> str:
    return str(db.get_setting("skip_version", "") or "")


async def on_start() -> dict[str, Any] | None:
    """Run once when Burrow opens. Returns the self-test result when this is a new version's first start."""
    try:
        if Path(config.LLAMA_SERVER_BIN).exists():
            db.set_setting("engine_present", True)
        before = str(db.get_setting("ran_version", "") or "")
        db.set_setting("ran_version", config.VERSION)
        if not before or before == config.VERSION:
            return None
        from . import updater
        if updater.parse_version(before) > updater.parse_version(config.VERSION):
            return None  # going back on purpose (or after a failed update): nothing to test
        problems = self_test()
        result = {"from": before, "to": config.VERSION, "ok": not problems, "problems": problems, "at": time.time()}
        db.set_setting("update_selftest", result)
        if not problems:
            autolog.record("update", f"Updated from {before} to {config.VERSION}. The self-test passed.")
            return result
        why = "; ".join(problems)
        if can_roll_back() and db.get_setting("selfheal_rolled", "") != config.VERSION:
            db.set_setting("selfheal_rolled", config.VERSION)
            db.set_setting("skip_version", config.VERSION)
            autolog.record("update", f"Version {config.VERSION} failed its self-test ({why}), so Burrow is going back "
                           f"to {before}. It won't offer {config.VERSION} again.")
            result["rolled_back"] = await roll_back(before)
        else:
            autolog.record("update", f"Version {config.VERSION} failed its self-test: {why}. Use Copy for Claude.")
        db.set_setting("update_selftest", result)
        return result
    except Exception:  # noqa: BLE001 - starting up must never fail because of this
        return None


@router.get("/api/update/safety")
def get_safety() -> dict[str, Any]:
    return {"copies": copies(), "selftest": db.get_setting("update_selftest", None), "skip_version": skipped_version()}
