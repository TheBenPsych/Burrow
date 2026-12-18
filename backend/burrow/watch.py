"""v0.97.0 (batch 17, ideas 1 and 2) Burrow watches and listens to videos and recordings you put in a chat.

Attach a video or a recording to a chat message (or drop it on the message box). While you type, Burrow:
- writes down what is said, with times (the speech reader, on the processor),
- notes the sounds around the speech (music or noise without talking, sudden loud sounds, long quiet parts),
- looks at the picture every few seconds and writes a line about what's on screen (only when the chat model in use can
  see pictures: it is the model already loaded, nothing extra is put on the graphics card),
- and adds a short overview: who seems to be talking and how (calm, excited, upset…).

All of it becomes one timeline the chat model reads like an attached file. Answers give times as [m:ss], which show as
buttons that jump the player under your message to that moment. "Look closer" (an AI tool) looks at a few seconds of
the video at a higher frame rate when a question needs more detail than the timeline has.

Everything stays in the chat's uploads folder and is deleted with the chat.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
import shutil
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from . import attachments, config, db, media

router = APIRouter()

VIDEO_TYPES = {"mp4", "webm", "mov", "mkv", "m4v", "avi"}
AUDIO_TYPES = {"mp3", "wav", "m4a", "ogg", "flac", "aac", "opus"}
MAX_BYTES = 4 * 1024 ** 3
MAX_LOOKS = 40  # frames described for the timeline, at most
FRAME_SIDE = 512
BATCH = 4  # frames per question to the chat model
WINDOW = 1.0  # seconds per sound window
QUIET_DB = -50.0
SOUND_DB = -32.0
JUMP_DB = 15.0

_studying: dict[str, asyncio.Task[None]] = {}


def media_kind(name: str, mime: str = "") -> str:
    ext = attachments.ext_of(name)
    if ext in VIDEO_TYPES or mime.startswith("video/"):
        return "video"
    if ext in AUDIO_TYPES or mime.startswith("audio/"):
        return "audio"
    return ""


def stamp(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def seconds_of(t: str) -> float:
    """"1:23" or "1:02:03" or "83" -> seconds (-1 when it isn't a time)."""
    parts = [p for p in re.split(r"[:.]", (t or "").strip()) if p != ""]
    if not parts or not all(p.isdigit() for p in parts) or len(parts) > 3:
        return -1
    n = 0.0
    for p in parts:
        n = n * 60 + int(p)
    return n


def _desc_path(cid: str, aid: str) -> Path:
    return attachments._dir(cid) / f"{aid}.json"


def media_path(cid: str, aid: str) -> Path | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", aid or ""):
        return None
    try:
        d = json.loads(_desc_path(cid, aid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    p = attachments._dir(cid) / f"{aid}.{d.get('ext') or 'bin'}"
    return p if d.get("kind") in ("video", "audio") and p.exists() else None


def _update(cid: str, aid: str, **kw: Any) -> dict[str, Any]:
    p = _desc_path(cid, aid)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    d.update(kw)
    p.write_text(json.dumps(d), encoding="utf-8")
    return d


# ---------------- what it hears ----------------

def sound_notes(x: np.ndarray, sr: int, speech: list[tuple[float, float]]) -> list[tuple[float, str]]:
    """Sounds around the speech, from loudness alone (no extra model): sound without talking (music or noise),
    sudden loud sounds, and long quiet parts. x is mono float32."""
    if x.size == 0:
        return []
    n = int(sr * WINDOW)
    wins = x[: len(x) // n * n].reshape(-1, n) if len(x) >= n else x.reshape(1, -1)
    db_ = 20 * np.log10(np.sqrt(np.mean(wins ** 2, axis=1)) + 1e-9)
    talking = np.zeros(len(db_), bool)
    for a, b in speech:
        talking[int(a / WINDOW): int(b / WINDOW) + 1] = True
    out: list[tuple[float, str]] = []
    base = float(np.median(db_))
    run_kind, run_start = "", 0
    for i, level in enumerate([*db_, -999.0]):
        if i < len(db_):
            kind = "quiet" if level < QUIET_DB else ("sound" if level > SOUND_DB and not talking[i] else "")
            if i and level - db_[i - 1] > JUMP_DB and db_[i - 1] > QUIET_DB and level > base:
                out.append((i * WINDOW, "a sudden loud sound"))
        else:
            kind = "end"
        if kind != run_kind:
            length = (i - run_start) * WINDOW
            if run_kind == "sound" and length >= 3:
                out.append((run_start * WINDOW, f"music or other sound without talking ({int(length)} s)"))
            elif run_kind == "quiet" and length >= 5:
                out.append((run_start * WINDOW, f"quiet ({int(length)} s)"))
            run_kind, run_start = kind, i
    return sorted(out)


def _hear(path: Path, job: dict[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[float, str]], str]:
    """(speech segments, sound notes, language)."""
    from . import learning, voice
    segs: list[dict[str, Any]] = []
    if voice.installed("stt"):
        segs = learning.transcribe_file(path, job)
    try:
        x = media.read_audio(path, sr=16000, mono=True)[0]
    except Exception:  # noqa: BLE001 - no sound track, or one the decoder can't read
        x = np.zeros(0, np.float32)
    spans = [(s["start"], s.get("end") or s["start"] + 3) for s in segs]
    return segs, sound_notes(x, 16000, spans), str(job.get("language") or "")


# ---------------- what it sees ----------------

def _jpeg(im: Any) -> str:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def grab(path: Path, times: list[float], side: int = FRAME_SIDE) -> list[tuple[float, Any]]:
    """Frames at (about) the given seconds."""
    out: list[tuple[float, Any]] = []
    want = sorted(times)
    if not want:
        return out
    i = 0
    for t, im in _timed_frames(path, side, want[0], want[-1] + 0.5):
        while i < len(want) and t + 0.05 >= want[i]:
            out.append((want[i], im))
            i += 1
        if i >= len(want):
            break
    return out


def _timed_frames(path: Path, side: int, start: float, end: float):  # noqa: ANN202 - a generator of (t, image)
    import av
    from PIL import Image
    with av.open(str(path)) as c:
        v = next((s for s in c.streams if s.type == "video"), None)
        if v is None:
            return
        if start > 2 and v.time_base:
            try:
                c.seek(int(max(0, start - 1) / float(v.time_base)), stream=v, any_frame=False, backward=True)
            except Exception:  # noqa: BLE001 - some files can't seek: read from the start
                pass
        for f in c.decode(v):
            t = float(f.time or 0)
            if t < start - 0.2:
                continue
            if t > end:
                break
            im = f.to_image()
            if max(im.size) > side:
                im.thumbnail((side, side), Image.LANCZOS)
            yield t, im


def look_times(seconds: float) -> list[float]:
    if seconds <= 0:
        return [0.0]
    step = max(2.0, seconds / MAX_LOOKS)
    return [round(t, 1) for t in np.arange(min(1.0, seconds / 2), seconds, step)][:MAX_LOOKS]


async def describe(frames: list[tuple[float, Any]], question: str = "") -> list[tuple[float, str]]:
    """One line per frame from the chat model in use (it must see pictures)."""
    from .everyday import ask
    out: list[tuple[float, str]] = []
    for k in range(0, len(frames), BATCH):
        part = frames[k:k + BATCH]
        ask_for = (f"These are {len(part)} frames from a video, in order, at " + ", ".join(stamp(t) for t, _ in part)
                   + ". For each, write one short line: who or what is on screen, what they are doing, any text shown, "
                   "and what changed since the frame before. Answer only as lines like '1: ...'.")
        if question:
            ask_for += f" Pay special attention to this question: {question}"
        text = await ask("You describe video frames plainly and exactly. Never guess names.", ask_for,
                         [_jpeg(im) for _, im in part], 160 * len(part) + 100, 0.2)
        lines = {int(m.group(1)): m.group(2).strip() for m in re.finditer(r"^\s*(\d+)[:.)]\s*(.+)$", text, re.M)}
        for j, (t, _) in enumerate(part, 1):
            if lines.get(j):
                out.append((t, lines[j][:300]))
    return out


# ---------------- the timeline ----------------

def timeline(name: str, info: dict[str, Any], segs: list[dict[str, Any]], sounds: list[tuple[float, str]],
             looks: list[tuple[float, str]], overview: str, note: str = "") -> str:
    rows = [(float(s["start"]), 0, f"(said) {s['text']}") for s in segs]
    rows += [(t, 1, f"(sound) {x}") for t, x in sounds]
    rows += [(t, 2, f"(on screen) {x}") for t, x in looks]
    rows.sort(key=lambda r: (r[0], r[1]))
    head = [f"{'Video' if info.get('video') else 'Recording'}: {name}, {stamp(info.get('seconds') or 0)} long"]
    if overview:
        head.append(overview.strip())
    if note:
        head.append(note)
    return "\n".join(head) + "\n\nTimeline:\n" + "\n".join(f"[{stamp(t)}] {x}" for t, _, x in rows)


async def study(cid: str, aid: str) -> None:
    """Watch and listen to one upload and write its timeline (never raises)."""
    path = media_path(cid, aid)
    if not path:
        return
    d = json.loads(_desc_path(cid, aid).read_text(encoding="utf-8"))
    job: dict[str, Any] = {}
    try:
        from . import llm, voice
        if d.get("audio"):
            if not voice.installed("stt"):
                _update(cid, aid, status="Getting the speech reader (once, about 500 MB)…")
                try:
                    await voice._install("stt")
                except Exception:  # noqa: BLE001 - no speech, but sounds and pictures still work
                    logging.info("Couldn't get the speech reader", exc_info=True)
            _update(cid, aid, status="Listening…")
        segs, sounds, lang = await asyncio.to_thread(_hear, path, job) if d.get("audio") else ([], [], "")
        looks: list[tuple[float, str]] = []
        note = ""
        if d.get("kind") == "video":
            if getattr(llm.manager, "vision", False) and llm.manager.status()["state"] == "ready":
                _update(cid, aid, status="Watching…")
                frames = await asyncio.to_thread(grab, path, look_times(float(d.get("seconds") or 0)))
                try:
                    looks = await describe(frames)
                except Exception:  # noqa: BLE001
                    logging.info("Couldn't describe the frames", exc_info=True)
            else:
                note = ("(Only the sound was used: the chat model in use can't see pictures. Load one marked \"sees "
                        "pictures\" and attach the video again to have what's on screen too.)")
        overview = ""
        if segs and llm.manager.status()["state"] == "ready":
            _update(cid, aid, status="Writing a short overview…")
            try:
                from .everyday import ask
                said = "\n".join(f"[{stamp(s['start'])}] {s['text']}" for s in segs)[:12000]
                overview = await ask(
                    "You describe recordings in plain words.",
                    "From this transcript, write two short lines: 'Speakers:' how many people seem to talk and how to "
                    "tell them apart (never invent names), and 'Tone:' how they sound (calm, excited, upset, joking…) "
                    f"and where that changes, with times.\n\n{said}", None, 300, 0.2)
            except Exception:  # noqa: BLE001
                overview = ""
        if lang:
            overview = (overview + f"\nLanguage: {lang}").strip()
        text = timeline(d["name"], d, segs, sounds, looks, overview, note)
        (attachments._dir(cid) / f"{aid}.txt").write_text(text, encoding="utf-8")
        _update(cid, aid, state="ready", status="Ready", chars=len(text), tokens=attachments.approx_tokens(text),
                saw=len(looks), heard=len(segs))
    except Exception as e:  # noqa: BLE001
        logging.exception("Couldn't watch %s", d.get("name"))
        _update(cid, aid, state="error", status=f"Couldn't watch it: {e}"[:200])
    finally:
        _studying.pop(aid, None)


async def save_stream(cid: str, name: str, mime: str, chunks: Any) -> dict[str, Any]:
    name = (Path(name or "video").name or "video")[:120]
    kind = media_kind(name, mime)
    if not kind:
        raise HTTPException(400, "That isn't a video or a recording Burrow can open.")
    folder = attachments._dir(cid)
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < 2 * 1024 ** 3:
        raise HTTPException(507, "Your drive is almost full. Free some space first.")
    aid = db.new_id()
    ext = attachments.ext_of(name) or ("mp4" if kind == "video" else "mp3")
    dest = folder / f"{aid}.{ext}"
    size = 0
    with open(dest, "wb") as f:
        async for chunk in chunks:
            size += len(chunk)
            if size > MAX_BYTES:
                f.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(413, "That file is too big (over 4 GB).")
            f.write(chunk)
    if size < 1000:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "That file is empty.")
    try:
        info = await asyncio.to_thread(media.probe, dest)
    except media.MediaError as e:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, str(e)) from e
    if not info.get("video") and not info.get("audio"):
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "Burrow couldn't find any picture or sound in that file.")
    kind = "video" if info.get("video") else "audio"
    desc = {"id": aid, "kind": kind, "name": name, "bytes": size, "ext": ext, "seconds": info.get("seconds") or 0,
            "width": info.get("width"), "height": info.get("height"), "video": bool(info.get("video")),
            "audio": bool(info.get("audio")), "state": "watching", "status": "Starting…"}
    _desc_path(cid, aid).write_text(json.dumps(desc), encoding="utf-8")
    _studying[aid] = config.background(study(cid, aid))
    return desc


async def wait_ready(cid: str, ids: list[str], timeout: float = 600) -> None:
    """A message sent with a video that's still being watched waits for it (the reply needs the timeline)."""
    for aid in ids:
        t = _studying.get(aid)
        if t:
            try:
                await asyncio.wait_for(asyncio.shield(t), timeout)
            except asyncio.TimeoutError:
                pass


# ---------------- look closer (an AI tool) ----------------

def _find_media(cid: str, name: str) -> tuple[str, dict[str, Any]] | None:
    found = None
    for m in db.list_messages(cid):
        for a in attachments.of(m):
            if a.get("kind") == "video" and (not name or name.lower() in a.get("name", "").lower()):
                found = (a["id"], a)
    return found


async def look_closer(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    cid = ctx.get("cid") or ""
    hit = _find_media(cid, str(args.get("video") or "")) if cid else None
    if not hit:
        return "There's no video in this chat to look at."
    aid, a = hit
    path = media_path(cid, aid)
    if not path:
        return "The video file is gone."
    from . import llm
    if not getattr(llm.manager, "vision", False):
        return "The chat model in use can't see pictures, so it can only go by the timeline."
    at = seconds_of(str(args.get("at") or "0"))
    if at < 0:
        return "Say the time to look at, like 1:23."
    span = min(max(float(args.get("seconds") or 4), 1), 10)
    times = [round(at + k * span / 5, 2) for k in range(6)]
    frames = await asyncio.to_thread(grab, path, times, 768)
    if not frames:
        return f"Couldn't get pictures at {stamp(at)}."
    lines = await describe(frames, str(args.get("question") or ""))
    return f"Close look at {a['name']} from {stamp(at)} to {stamp(at + span)}:\n" + "\n".join(
        f"[{stamp(t)}] {x}" for t, x in lines)


ACTIONS = {
    "look_closer": {"fn": look_closer, "changes": False, "say": "Looking closer at the video",
                    "desc": "Look at a few seconds of a video attached in this chat at a higher frame rate, when a "
                            "question needs more detail than its timeline gives (small text, quick movements, who did "
                            "what). Give the time as m:ss.",
                    "params": {"at": "string (m:ss)", "seconds": "number (1-10, default 4)", "question": "string",
                               "video": "string (part of its name, optional)"},
                    "required": ["at"]},
}


# ---------------- routes ----------------

@router.post("/api/conversations/{cid}/media")
async def upload_media(cid: str, request: Request, name: str = "video", mime: str = "") -> dict[str, Any]:
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    return await save_stream(cid, name, mime, request.stream())


@router.get("/api/conversations/{cid}/media/{aid}")
def get_media(cid: str, aid: str) -> FileResponse:
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    p = media_path(cid, aid)
    if not p:
        raise HTTPException(404, "Not found")
    return FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/api/conversations/{cid}/media/{aid}/state")
def media_state(cid: str, aid: str) -> dict[str, Any]:
    try:
        d = json.loads(_desc_path(cid, aid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "Not found") from None
    return {k: d.get(k) for k in ("id", "kind", "state", "status", "seconds", "saw", "heard")}
