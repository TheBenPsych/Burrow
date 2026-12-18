"""Clips inside stories (v0.40.0): a picture in a chat starts moving, right where it is in the story.

"Make it move" under a chat picture starts an ordinary Video-page job from that picture (the first installed
picture-to-video model, 5 seconds, the gentle default motion unless words are given). When the clip is done it
plays in place of the still picture, looping and silent like a living illustration, and it is in the Video page's
library too. The link lives in its own small table, so the chat picture itself is never changed.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db, images, video

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS picture_clips (
    picture_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    job_id TEXT NOT NULL DEFAULT '',
    video_id TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_picture_clips_conv ON picture_clips(conversation_id);
"""
_ready = False
LIVE = ("queued", "preparing", "drawing", "running")
ENGINE_ORDER = ("wan22_i2v", "wan22_i2v_remix", "wan22_ti2v_5b")


def _tx():  # type: ignore[no-untyped-def]
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True
    return db.tx()


def _picture(pid: str) -> dict[str, Any]:
    from . import pictures
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM message_pictures WHERE id = ?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "Picture not found")
    return pictures._row(r)


def pick_engine() -> str:
    ready = {e["key"] for e in video.engines_out() if e["ready"] and "image" in e["modes"]}
    for k in ENGINE_ORDER:
        if k in ready:
            return k
    return next(iter(sorted(ready)), "")


def clips_for(cid: str) -> dict[str, dict[str, Any]]:
    """{picture id: {state, status, video_id, error}}; finished jobs are written down so they outlive a restart."""
    with _tx() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM picture_clips WHERE conversation_id = ?", (cid,))]
    out = {}
    for r in rows:
        if r["video_id"]:
            if video.get_video(r["video_id"]):
                out[r["picture_id"]] = {"state": "done", "status": "", "video_id": r["video_id"], "error": ""}
            continue
        job = video.manager.jobs.get(r["job_id"]) if r["job_id"] else None
        if job and job["state"] == "done" and job.get("video"):
            with _tx() as conn:
                conn.execute("UPDATE picture_clips SET video_id = ?, updated_at = ? WHERE picture_id = ?",
                             (job["video"]["id"], time.time(), r["picture_id"]))
            out[r["picture_id"]] = {"state": "done", "status": "", "video_id": job["video"]["id"], "error": ""}
        elif job and job["state"] in LIVE:
            out[r["picture_id"]] = {"state": "running", "status": job.get("status") or "Working…", "video_id": "",
                                    "error": "", "job_id": job["id"]}
        elif job and job["state"] == "error":
            out[r["picture_id"]] = {"state": "error", "status": "", "video_id": "", "error": job.get("error") or "Failed"}
    return out


class AnimateIn(BaseModel):
    prompt: str = Field("", max_length=600)  # how it should move; empty = gentle, natural movement
    image_id: str = Field("", max_length=64)  # which of the picture's drawings (default: the first)


@router.post("/api/pictures/{pid}/animate")
async def animate(pid: str, body: AnimateIn) -> dict[str, Any]:
    pic = _picture(pid)
    if pic["state"] != "done" or not pic["image_ids"]:
        raise HTTPException(409, "Wait for the picture to finish first.")
    image_id = body.image_id if body.image_id in pic["image_ids"] else pic["image_ids"][0]
    return start_clip(pic, body.prompt, image_id)


def start_clip(pic: dict[str, Any], prompt: str = "", image_id: str = "", then: list[str] | None = None) -> dict[str, Any]:
    """Start a 5 second clip from a chat picture (v0.80.0: also used by the chat's make_clip tool). v0.97.0: `then` adds
    more 5-second shots (a shot list), up to 15 seconds in all."""
    then = [t.strip()[:600] for t in (then or []) if t and t.strip()][:2]
    image_id = image_id or pic["image_ids"][0]
    engine = pick_engine()
    if not engine:
        raise HTTPException(409, "Making pictures move needs a video model. Ask in a chat for one, or open All tools "
                                 "→ Video and press Get it on Wan 2.2 Animate.")
    try:
        job = video.manager.start({"engine": engine, "quality": "fast", "prompt": prompt.strip(), "negative": "",
                                   "image_id": image_id, "seconds": 5 * (1 + len(then)), "then": then, "seed": -1, "loras": [],
                                   "anime": None, "speedup": True, "lively": True, "extend_of": "", "hd_of": "",
                                   "start_image": "", "shape": ""})
    except video.VideoError as e:
        raise HTTPException(409, str(e)) from e
    with _tx() as conn:
        conn.execute("INSERT OR REPLACE INTO picture_clips (picture_id, conversation_id, job_id, video_id, error,"
                     " updated_at) VALUES (?, ?, ?, '', '', ?)", (pic["id"], pic["conversation_id"], job["id"], time.time()))
    return {"state": "running", "status": job.get("status") or "Waiting…", "video_id": "", "error": "",
            "job_id": job["id"]}


def on_picture_done(job: dict[str, Any]) -> None:
    """v0.80.0 "make it move" before the picture existed: the next chat picture that finishes starts moving."""
    if job.get("state") != "done" or not job.get("images"):
        return
    with db.tx() as conn:
        r = conn.execute("SELECT id, conversation_id FROM message_pictures WHERE job_id = ?", (job["id"],)).fetchone()
    if not r:
        return
    conv = db.get_conversation(r[1]) or {}
    s = dict(conv.get("settings") or {})
    want = s.pop("animate_next", None)
    if not want:
        return
    db.update_conversation(r[1], {"settings": s})
    pic = {"id": r[0], "conversation_id": r[1], "image_ids": [im["id"] for im in job["images"]]}
    try:
        then = list((want or {}).get("then") or [])
        if then:  # v0.97.0 a shot list
            start_clip(pic, str((want or {}).get("motion") or ""), then=then)
        else:
            start_clip(pic, str((want or {}).get("motion") or ""))
    except HTTPException:
        pass  # no video model any more: the picture just stays a picture


images.manager.listeners.append(on_picture_done)


@router.get("/api/conversations/{cid}/clips")
def list_clips(cid: str) -> dict[str, dict[str, Any]]:
    return clips_for(cid)


@router.delete("/api/pictures/{pid}/clip")
def still_again(pid: str) -> dict[str, bool]:
    """Back to the still picture (the clip stays on the Video page)."""
    with _tx() as conn:
        conn.execute("DELETE FROM picture_clips WHERE picture_id = ?", (pid,))
    return {"ok": True}
