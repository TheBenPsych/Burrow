"""Keeping the PC comfortable: free memory now, download pause/resume, disk cleanup, chat-model speed test and
favourites.

Nothing here loads anything new onto the GPU. The speed test only runs on the chat model that is already loaded
(which got there through the normal fit checks).
"""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import comfy, config, db, downloads, gpu, hold, llm, warm
from .vram import swapper

router = APIRouter()

PARTIAL_SUFFIXES = (".part", ".part.json")
OLD_DAYS = 30


# ---------------- free memory now ----------------

@router.post("/api/memory/free")
async def free_memory() -> dict[str, Any]:
    """Give back all the VRAM and RAM Burrow is holding: unload the chat model, shut the image engine and stop
    reading models into RAM ahead of time. Pictures that are still being made are not interrupted."""
    from . import ahead, busy  # late import: busy imports images, which imports this module's neighbours
    await ahead.stop_all()  # v0.48.0: a story draft written ahead never blocks freeing memory
    if busy.gpu_jobs():
        raise HTTPException(409, "Pictures are still being made. Wait for them to finish (or cancel them), then try again.")
    if hold.busy():
        raise HTTPException(409, hold.message("Free memory"))
    if llm.manager.active > 0:
        raise HTTPException(409, "A reply is still being written. Wait for it to finish (or press Stop), then try again.")
    if swapper.lock.locked():
        raise HTTPException(409, "Burrow is switching models right now. Try again in a moment.")
    before = warm.ram()
    freed: list[str] = []
    warm.preloader.cancel()
    if llm.manager.status()["state"] in ("ready", "loading", "error"):
        swapper.forget_chat()
        await llm.manager.unload()
        freed.append("chat model")
    if comfy.manager.running():
        await comfy.manager.stop()
        freed.append("image engine")
    from . import voice  # late import: voice is optional
    if voice.unload():
        freed.append("voice")
    gpu.invalidate()
    await asyncio.sleep(0.2)  # let the OS hand the memory back before we measure
    after = warm.ram()
    return {"freed": freed, "ram_before_mb": before["available_mb"], "ram_after_mb": after["available_mb"],
            "ram": after, "message": ("Freed the " + " and ".join(freed) + ".") if freed else "Nothing was loaded."}


# ---------------- downloads: pause / resume ----------------

@router.post("/api/downloads/{jid}/pause")
async def pause_download(jid: str) -> dict[str, Any]:
    job = downloads.manager.pause(jid)
    if not job:
        raise HTTPException(404, "Download not found")
    return job


@router.post("/api/downloads/{jid}/resume")
async def resume_download(jid: str) -> dict[str, Any]:
    job = downloads.manager.retry(jid)
    if not job:
        raise HTTPException(404, "Download not found")
    return job


@router.post("/api/downloads/pause-all")
async def pause_all() -> dict[str, int]:
    return {"paused": downloads.manager.pause_all()}


@router.post("/api/downloads/resume-all")
async def resume_all() -> dict[str, int]:
    return {"resumed": downloads.manager.resume_all()}


# ---------------- disk cleanup ----------------

def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def leftovers() -> list[dict[str, Any]]:
    """Files that are safe to delete: pieces of downloads that were given up on, and files left in the image
    'incoming' folder by a download that never finished sorting itself. Anything a current or paused download
    still needs is skipped."""
    keep = downloads.manager.active_files()
    keep_parts = {k.with_name(k.name + s) for k in keep for s in PARTIAL_SUFFIXES}
    out: list[dict[str, Any]] = []
    seen: set[Path] = set()
    for root in (config.LLM_DIR, config.IMAGE_DIR):
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                p = (Path(dirpath) / name).resolve()
                if p in seen or not name.endswith(PARTIAL_SUFFIXES) or p in keep_parts:
                    continue
                seen.add(p)
                out.append({"path": str(p), "name": name, "size_bytes": _size(p), "why": "Unfinished download"})
    incoming = downloads.INCOMING_DIR
    if incoming.is_dir():
        for dirpath, _dirs, files in os.walk(incoming):
            for name in files:
                p = (Path(dirpath) / name).resolve()
                if p in seen or p in keep or p in keep_parts:
                    continue
                seen.add(p)
                out.append({"path": str(p), "name": name, "size_bytes": _size(p), "why": "Left over from a download"})
    return sorted(out, key=lambda f: -f["size_bytes"])


def model_rows() -> list[dict[str, Any]]:
    """Every installed model with its size and when it was last used, biggest first."""
    now = time.time()
    rows = []
    for m in db.list_models():
        used = (m.get("meta") or {}).get("last_used") or 0
        idle = (now - (used or m["installed_at"])) / 86400
        rows.append({"id": m["id"], "kind": m["kind"], "name": m["name"], "size_bytes": m["size_bytes"],
                     "last_used": used, "installed_at": m["installed_at"], "idle_days": int(idle),
                     "unused": idle >= OLD_DAYS})
    return sorted(rows, key=lambda r: -r["size_bytes"])


@router.get("/api/cleanup")
async def cleanup_overview() -> dict[str, Any]:
    files = await asyncio.to_thread(leftovers)
    models = model_rows()
    return {"leftovers": files, "leftover_bytes": sum(f["size_bytes"] for f in files), "models": models,
            "unused_bytes": sum(m["size_bytes"] for m in models if m["unused"]), "old_days": OLD_DAYS}


class CleanIn(BaseModel):
    paths: list[str] = Field([], max_length=2000)


@router.post("/api/cleanup")
async def cleanup(body: CleanIn) -> dict[str, Any]:
    """Delete the chosen leftover files. Only paths that are on the current leftovers list are touched."""
    allowed = {f["path"]: f["size_bytes"] for f in await asyncio.to_thread(leftovers)}
    freed = removed = 0
    for path in body.paths:
        if path not in allowed:
            continue
        try:
            Path(path).unlink()
            freed += allowed[path]
            removed += 1
        except FileNotFoundError:
            pass
        except OSError as e:
            raise HTTPException(500, f"Couldn't delete {Path(path).name}: {e}") from e
    return {"removed": removed, "freed_bytes": freed}


# ---------------- chat model speed test and favourites ----------------

SPEED_PROMPT = [
    {"role": "system", "content": "You are a storyteller."},
    {"role": "user", "content": "Write a short paragraph about a fox exploring a quiet forest at dawn."},
]
SPEED_TOKENS = 160


def rate_speed(tok_s: float) -> str:
    if tok_s >= 40:
        return "Very fast"
    if tok_s >= 20:
        return "Fast"
    if tok_s >= 8:
        return "Comfortable to read along"
    if tok_s >= 3:
        return "Slow"
    return "Very slow (part of it is probably on the CPU)"


@router.post("/api/models/{mid}/speed-test")
async def speed_test(mid: str) -> dict[str, Any]:
    """Time a short reply from the loaded chat model. Saved on the model so the list can show it."""
    m = db.get_model(mid)
    if not m:
        raise HTTPException(404, "Model not found")
    st = llm.manager.status()
    if st["model_id"] != mid or st["state"] != "ready":
        raise HTTPException(409, "Load this model first, then run the speed test.")
    params = {"max_tokens": SPEED_TOKENS, "temperature": 0.7, "think": False}
    chunks = 0
    timings: dict[str, Any] = {}
    t0 = time.monotonic()
    first: float | None = None
    try:
        async for ev in llm.manager.chat_stream(SPEED_PROMPT, params):
            if ev["type"] in ("content", "reasoning"):
                chunks += 1
                if first is None:
                    first = time.monotonic()
            elif ev["type"] == "timings":
                timings = ev["timings"]
    except llm.LoadError as e:
        raise HTTPException(502, str(e)) from e
    end = time.monotonic()
    if timings.get("predicted_per_second"):
        tok_s = float(timings["predicted_per_second"])
        tokens = int(timings.get("predicted_n") or chunks)
    else:  # engine didn't report timings: count streamed pieces (about one token each)
        tokens = chunks
        tok_s = chunks / max(end - (first or t0), 1e-3)
    wait = (first or end) - t0
    result = {"tok_s": round(tok_s, 1), "tokens": tokens, "first_s": round(wait, 2), "rating": rate_speed(tok_s),
              "ctx": st.get("ctx"), "gpu_layers": st.get("gpu_layers"), "tested_at": time.time()}
    db.update_model_meta(mid, {**(m.get("meta") or {}), "speed": result})
    return result


class FavoriteIn(BaseModel):
    favorite: bool = True


@router.put("/api/models/{mid}/favorite")
def set_favorite(mid: str, body: FavoriteIn) -> dict[str, Any]:
    m = db.get_model(mid)
    if not m:
        raise HTTPException(404, "Model not found")
    meta = {**(m.get("meta") or {})}
    if body.favorite:
        meta["favorite"] = True
    else:
        meta.pop("favorite", None)
    db.update_model_meta(mid, meta)
    return {"id": mid, "favorite": body.favorite}


def mark_used(mid: str) -> None:
    """Remember when a model was last used (for the cleanup page)."""
    m = db.get_model(mid)
    if m:
        db.update_model_meta(mid, {**(m.get("meta") or {}), "last_used": time.time()})
