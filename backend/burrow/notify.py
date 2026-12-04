"""v0.48.0 Windows pop-ups when a long job finishes (only while Burrow is open).

Burrow keeps a short list of finished-job notes. The app asks for it every few seconds and, when its window isn't the
one you're looking at, shows each new note as a Windows pop-up (the browser's own notifications, so they appear in the
Windows notification area). Nothing is sent anywhere, and nothing pops up once Burrow is closed.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

from fastapi import APIRouter, Query

from . import db

router = APIRouter()

LONG_S = 60  # a job that took at least this long gets a pop-up
_notes: deque[dict[str, Any]] = deque(maxlen=50)


def on() -> bool:
    return bool(db.get_setting("popups", True))


def send(title: str, body: str = "", link: str = "") -> dict[str, Any] | None:
    if not on():
        return None
    n = {"id": f"{time.time():.6f}", "at": time.time(), "title": title[:120], "body": body[:300], "link": link[:200]}
    _notes.append(n)
    return n


def since(after: float) -> list[dict[str, Any]]:
    return [n for n in _notes if n["at"] > after]


def _on_picture(job: dict[str, Any]) -> None:
    started = job.get("started_at") or job.get("created_at") or time.time()
    if job.get("state") == "done" and time.time() - started >= LONG_S:
        k = len(job.get("images") or [])
        send("Your pictures are ready" if k > 1 else "Your picture is ready", job.get("model_name", ""), "#/image")


def watch_pictures() -> None:
    from . import images  # late import
    if _on_picture not in images.manager.listeners:
        images.manager.listeners.append(_on_picture)


@router.get("/api/notify")
def get_notes(after: float = Query(0.0)) -> dict[str, Any]:
    return {"on": on(), "notes": since(after), "now": time.time()}
