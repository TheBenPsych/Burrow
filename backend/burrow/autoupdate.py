"""Stage 7: what's new, the full change list, and (only if you turn it on) updates that install themselves at night.

Automatic installs are off by default. When on, Burrow looks once in a while; it only installs when all of these hold:
  * "Going online" allows update checks (not "off"),
  * it's between 3 and 6 in the morning on your computer's clock (the browser tells Burrow its time zone),
  * nobody has clicked or typed anything in Burrow for 45 minutes,
  * nothing is running (busy.reasons(): no pictures, replies, training, clips or downloads),
  * it hasn't already tried tonight.
The update itself is the same one the Update button runs, with the same safety net (build first, roll back on failure).
"""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import busy, config, db, updater, host

router = APIRouter()

NIGHT = (3, 6)            # local hours: from 3:00 up to 6:00
IDLE_S = 45 * 60          # no clicks or typing for this long
LOOK_EVERY_S = 10 * 60    # how often the night watch looks
_last_touch = time.time()  # when someone last changed something in Burrow (any non-GET API request)

# GET requests the page makes by itself all the time don't count as "someone is using Burrow".
_QUIET_PREFIXES = ("/api/update", "/api/settings/clock", "/api/fixit/suggest")


def touch() -> None:
    global _last_touch
    _last_touch = time.time()


def idle_seconds() -> float:
    return time.time() - _last_touch


async def middleware(request: Request, call_next: Any) -> Any:
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/") \
            and not request.url.path.startswith(_QUIET_PREFIXES):
        touch()
    return await call_next(request)


# ---------------- the change list that came with this copy of Burrow ----------------

def _changelog_path() -> Path | None:
    here = Path(__file__).resolve().parent
    for p in (config.CHANGELOG_PATH, here.parent / "CHANGELOG.md", here.parent.parent / "CHANGELOG.md"):
        if p and p.is_file():
            return p
    return None


def changelog(since: str = "", upto: str = "", limit: int = 0) -> list[dict[str, str]]:
    """Versions newer than `since` and no newer than `upto` (both optional), newest first."""
    p = _changelog_path()
    if not p:
        return []
    text = p.read_text(encoding="utf-8", errors="replace")  # v0.83.7: Windows read it as cp1252 ("â†’" for →)
    out = []
    for m in re.finditer(r"^## \[([^\]]+)\]([^\n]*)\n(.*?)(?=^## \[|\Z)", text, re.S | re.M):
        v = m.group(1)
        if not re.match(r"\d", v):
            continue  # "Unreleased" and the like
        pv = updater.parse_version(v)
        if since and pv <= updater.parse_version(since):
            continue
        if upto and pv > updater.parse_version(upto):
            continue
        date = re.search(r"\d{4}-\d{2}-\d{2}", m.group(2))
        out.append({"version": v, "date": date.group(0) if date else "", "notes": updater.unwrap(m.group(3).strip())})
    return out[:limit] if limit else out


@router.get("/api/changelog")
def get_changelog(since: str = "", limit: int = 0) -> dict[str, Any]:
    return {"current": config.VERSION, "versions": changelog(since=since, upto=config.VERSION, limit=max(0, limit))}


# ---------------- night-time installs ----------------

class ClockIn(BaseModel):
    offset_min: int = Field(..., ge=-14 * 60, le=14 * 60)  # minutes ahead of UTC (London 0, New York -300)


@router.put("/api/settings/clock")
def set_clock(c: ClockIn) -> dict[str, int]:
    """The page tells Burrow the computer's time zone (Docker's clock is UTC), so 'at night' means your night."""
    db.set_setting("tz_offset_min", c.offset_min)
    return {"offset_min": c.offset_min}


def local_now(now: datetime | None = None) -> datetime:
    off = db.get_setting("tz_offset_min", 0)
    try:
        off = int(off)
    except (TypeError, ValueError):
        off = 0
    return (now or datetime.now(timezone.utc)).astimezone(timezone(timedelta(minutes=off)))


def enabled() -> bool:
    return bool(db.get_setting("auto_update", False))


def why_not(now: datetime | None = None) -> str:
    """Empty when an automatic install may start right now, otherwise the reason it waits."""
    from .main import online_checks  # late import: main imports this module
    if not enabled():
        return "off"
    if online_checks() == "off":
        return "Going online is set to Nothing, so Burrow doesn't look for updates by itself."
    if not host.DESKTOP and not updater.docker_available():  # v0.79.0: the desktop app updates itself (no Docker)
        return "This copy of Burrow can't update itself yet."
    loc = local_now(now)
    if not (NIGHT[0] <= loc.hour < NIGHT[1]):
        return "waiting for the night"
    if db.get_setting("auto_update_tried", "") == loc.date().isoformat():
        return "already tried tonight"
    if idle_seconds() < IDLE_S:
        return "Burrow was used in the last 45 minutes"
    if busy.reasons():
        return "Burrow is busy"
    if updater.status()["state"] == "running":
        return "an update is already running"
    return ""


async def look_once(now: datetime | None = None) -> str:
    """One look: install the newest version if everything allows it. Returns what happened (for tests and the log)."""
    reason = why_not(now)
    if reason:
        return reason
    db.set_setting("auto_update_tried", local_now(now).date().isoformat())
    if host.DESKTOP:  # v0.43.0: the desktop app installs its own new version (this used to ask Docker)
        from . import selfupdate
        info = await selfupdate.check()
        if not info.get("available") or not info.get("can_update"):
            return "up to date" if not info.get("error") else info["error"]
        if host.shared_home() is not None:
            # v0.54.0: installed for everyone, an update needs Windows' "Allow changes?" Yes: nobody is there at night
            return "installed for everyone: Update now needs you to click Yes, so it waits for you"
        try:
            await selfupdate.apply()
        except RuntimeError as e:
            return str(e)
        db.set_setting("auto_update_last", {"from": config.VERSION, "to": info.get("latest"), "at": time.time()})
        return f"installing {info.get('latest')}"
    info = await updater.check()
    if not info.get("available"):
        return "up to date" if not info.get("error") else info["error"]
    try:
        from . import safeupdate
        safeupdate.safety_copy("update")
        await updater.apply()
    except RuntimeError as e:
        return str(e)
    db.set_setting("auto_update_last", {"from": config.VERSION, "to": info.get("latest"), "at": time.time()})
    return f"installing {info.get('latest')}"


async def night_watch() -> None:
    while True:
        await asyncio.sleep(LOOK_EVERY_S)
        try:
            await look_once()
        except Exception:  # never let a hiccup end the watch
            pass


def status() -> dict[str, Any]:
    loc = local_now()
    return {"on": enabled(), "waiting": why_not(), "local_time": loc.strftime("%H:%M"),
            "clock_known": db.get_setting("tz_offset_min", None) is not None,
            "last": db.get_setting("auto_update_last", None)}
