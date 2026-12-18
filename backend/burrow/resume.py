"""v0.92.0 Jobs survive a crash or a close (batch 18, idea 8).

If Burrow closes, crashes or the PC restarts while pictures, clips or a look's training are waiting or running,
what was already finished is kept as always (each picture and clip is saved the moment it's done), and the rest is
remembered. The next time Burrow opens, one card asks: "Carry on" (the unfinished jobs go back in the line, in
their old order, with the same settings) or "Keep what's done and stop". Nothing restarts by itself.

How it remembers: every few seconds a small note of the unfinished jobs is written to the database (only when it
changed). Big goals already carry on by themselves after a restart (goals.resume_waiting), so they aren't here.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db

router = APIRouter()

KEY = "unfinished_jobs"      # what's unfinished right now (rewritten while Burrow runs)
LEFT_KEY = "interrupted_jobs"  # what the last run left unfinished (shown on the card until answered)
EVERY_S = 3.0
LIVE = ("queued", "preparing", "drawing", "running")
MAX_AGE_S = 7 * 24 * 3600  # a week-old leftover isn't offered any more

_task: asyncio.Task[None] | None = None
_last: list[dict[str, Any]] | None = None


def _label(kind: str, p: dict[str, Any]) -> str:
    text = " ".join(str(p.get("prompt") or p.get("text") or "").split())
    if kind == "training":
        return f"Training {p.get('name') or 'a look'}"
    noun = {"picture": "Picture", "clip": "Clip"}[kind]
    return f"{noun}: {text[:70]}{'…' if len(text) > 70 else ''}" if text else noun


def snapshot() -> list[dict[str, Any]]:
    """The jobs that are waiting or running now, oldest first, with what's needed to start them again."""
    out: list[dict[str, Any]] = []
    from . import images, training, video
    for kind, mgr in (("picture", images.manager), ("clip", video.manager)):
        for j in list(mgr.jobs.values()):
            if j.get("state") in LIVE and isinstance(j.get("params"), dict):
                out.append({"kind": kind, "id": j["id"], "at": j.get("created_at") or time.time(),
                            "label": _label(kind, j["params"]), "params": j["params"]})
    t = training.trainer
    if t.task and not t.task.done() and t.running_cid:
        s = t.sessions.get(t.running_cid) or {}
        if s:
            out.append({"kind": "training", "id": f"train-{t.running_cid}", "at": s.get("started_at") or time.time(),
                        "label": _label("training", {"name": s.get("name")}),
                        "params": {"cid": t.running_cid, "settings": s.get("settings") or {},
                                   "trigger": s.get("trigger") or ""}})
    return sorted(out, key=lambda x: x["at"])


def remember_now() -> None:
    global _last
    snap = snapshot()
    if snap != _last:
        db.set_setting(KEY, snap)
        _last = snap


async def _watch() -> None:
    while True:
        try:
            remember_now()
        except Exception:  # noqa: BLE001 - never let the note stop Burrow
            pass
        await asyncio.sleep(EVERY_S)


def on_start() -> None:
    """At start-up: what the last run left behind becomes the card's list; then start noting this run's jobs."""
    global _task
    left = [j for j in (db.get_setting(KEY, []) or []) if isinstance(j, dict)
            and time.time() - float(j.get("at") or 0) < MAX_AGE_S]
    if left:
        db.set_setting(LEFT_KEY, left)
    db.set_setting(KEY, [])
    if _task is None or _task.done():
        _task = asyncio.create_task(_watch())


def stop() -> None:
    """Before Burrow shuts its jobs down: stop noting, so a normal close still leaves the list for next time."""
    global _task
    if _task:
        _task.cancel()
        _task = None


def card() -> dict[str, Any] | None:
    left = db.get_setting(LEFT_KEY, []) or []
    if not left:
        return None
    counts: dict[str, int] = {}
    for j in left:
        counts[j["kind"]] = counts.get(j["kind"], 0) + 1
    words = {"picture": ("picture", "pictures"), "clip": ("clip", "clips"), "training": ("look's training",
                                                                                         "looks' training")}
    parts = [f"{n} {words[k][0] if n == 1 else words[k][1]}" for k, n in counts.items()]
    return {"question": "Burrow closed before these were finished: " + " and ".join(parts) + ".",
            "items": [{"kind": j["kind"], "label": j["label"]} for j in left],
            "options": [{"id": "carry_on", "label": "Carry on", "recommended": True,
                         "note": "They go back in the line with the same settings."},
                        {"id": "drop", "label": "Keep what's done and stop",
                         "note": "Finished pictures and clips stay in your gallery."}]}


def carry_on() -> dict[str, Any]:
    left = db.get_setting(LEFT_KEY, []) or []
    db.set_setting(LEFT_KEY, [])
    from . import images, training, video
    started, failed = 0, []
    for j in left:
        try:
            if j["kind"] == "picture":
                images.manager.start(dict(j["params"]))
            elif j["kind"] == "clip":
                video.manager.start(dict(j["params"]))
            elif j["kind"] == "training":
                c = db.get_character(j["params"]["cid"])
                if not c:
                    raise ValueError("that character isn't there any more")
                training.trainer.start(c, dict(j["params"].get("settings") or {}), j["params"].get("trigger") or "")
            started += 1
        except Exception as e:  # noqa: BLE001 - one that can't start again doesn't stop the rest
            failed.append(f"{j['label']}: {getattr(e, 'detail', None) or e}")
    return {"started": started, "failed": failed}


def drop() -> dict[str, Any]:
    n = len(db.get_setting(LEFT_KEY, []) or [])
    db.set_setting(LEFT_KEY, [])
    return {"dropped": n}


class AnswerIn(BaseModel):
    action: str = Field(..., max_length=12)


@router.get("/api/resume")
def api_card() -> dict[str, Any]:
    return {"card": card()}


@router.post("/api/resume")
async def api_answer(body: AnswerIn) -> dict[str, Any]:
    if body.action == "carry_on":
        return carry_on()
    if body.action == "drop":
        return drop()
    raise HTTPException(400, "Answer with carry_on or drop.")
