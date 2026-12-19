"""v1.1.0 (batch 27, idea 3) the chat model looks at its own pictures.

The picture tagger (askcheck.py) can only check tag models (SDXL anime). Natural-language models such as Z-Image were
never checked. When the chat model has a picture reader (an mmproj file next to it), it can look at a finished chat
picture and say whether it shows what was asked for: the right number of people, the main things, the place and what
they are doing. Style and small details don't count.

The picture engine and the chat model take turns on the graphics card, so the check runs when the chat model is back
(usually when you send your next message): while pictures wait to be checked, it comes back with its picture reader
on (vram.py). It is never reloaded under a reply just for this. A picture that clearly misses
something is drawn once more with the missing part spelled out (setting "scene_check_redraw"), and a note under the
chat says why. A redrawn picture is never redrawn again.

picturecheck.py (the picture test bank) uses the same look() for its scene scores.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
from pathlib import Path
from typing import Any

from . import db

SETTING = "scene_check"
REDRAW = "scene_check_redraw"
REDONE = "scene_check_redone"  # chat picture ids already drawn again once
MAX_PENDING = 12
SIDE = 768  # the picture is shrunk to this before the chat model sees it (enough to judge a scene, cheap to read)

ASK = (
    "You check whether a picture shows what was asked for. Asked for: {want}\n"
    "Look only for clear mistakes: the wrong number of people, a main thing or person missing, the wrong place, or "
    "the wrong action. Ignore art style, colours, small details and how good it looks. Reply with JSON only, like "
    '{{"matches": true, "people": 1, "missing": []}} or {{"matches": false, "people": 2, "missing": ["the red '
    'umbrella", "only one person, two were asked for"]}}. Write each missing item in a few plain words.'
)

_pending: list[dict[str, Any]] = []
_task: asyncio.Task[None] | None = None


def on() -> bool:
    return db.get_setting(SETTING, True) is not False


def pending() -> int:
    return len(_pending)


def wants_reader(model: dict[str, Any] | None) -> bool:
    """Bring the chat model back with its picture reader: there are pictures waiting to be checked and it has one."""
    if not (on() and _pending and model):
        return False
    from . import llm
    return bool(llm.vision_file(model))


def _data_url(path: Path) -> str:
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((SIDE, SIDE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def parse(text: str) -> dict[str, Any] | None:
    """The model's answer as {matches, people, missing}. None when it isn't readable."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        got = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(got, dict) or "matches" not in got:
        return None
    missing = [str(x).strip()[:80] for x in (got.get("missing") or []) if str(x).strip()][:4]
    people = got.get("people")
    return {"matches": bool(got.get("matches")) and not missing, "missing": missing,
            "people": int(people) if isinstance(people, (int, float)) else None}


async def look(path: Path, want: str) -> dict[str, Any] | None:
    """Ask the loaded chat model (it must have its picture reader on) about one picture. None: it couldn't say."""
    from . import llm
    if not llm.manager.status().get("vision"):
        return None
    msgs = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": await asyncio.to_thread(_data_url, path)}},
        {"type": "text", "text": ASK.format(want=want.strip()[:600])}]}]
    out = []
    try:
        async for ev in llm.manager.chat_stream(msgs, {"think": False, "temperature": 0.1, "max_tokens": 220}):
            if ev.get("type") == "token":
                out.append(ev.get("text") or "")
    except Exception:  # noqa: BLE001 - a check that fails says nothing
        logging.exception("Scene check couldn't ask the chat model")
        return None
    return parse("".join(out))


async def ensure_reader() -> bool:
    """The chat model is loaded with its picture reader on. Brings it back after pictures and reloads it with the
    reader when needed. False when it has none (or can't load)."""
    from . import images, llm, vram
    try:
        await vram.swapper.ensure_chat(images_busy=images.manager.busy)
    except Exception:  # noqa: BLE001
        return False
    st = llm.manager.status()
    if st.get("state") != "ready":
        return False
    if st.get("vision"):
        return True
    model = db.get_model(st.get("model_id") or "")
    if not model or not llm.vision_file(model):
        return False
    try:
        await llm.manager.load(model["id"], int(st.get("ctx") or 8192), vision=True)
    except Exception:  # noqa: BLE001
        logging.exception("Scene check couldn't turn on picture reading")
        return False
    return bool(llm.manager.status().get("vision"))


def _redone() -> list[str]:
    return list(db.get_setting(REDONE, []) or [])


def on_picture_job(job: dict[str, Any]) -> None:
    """images.manager calls this when a picture job ends: remember chat pictures to check."""
    if not on() or job.get("state") != "done" or job["params"].get("scratch") or job["params"].get("quick"):
        return
    with db.tx() as conn:
        r = conn.execute("SELECT id, conversation_id, prompt FROM message_pictures WHERE job_id = ?",
                         (job["id"],)).fetchone()
    if not r or not job.get("images"):
        return
    conv = db.get_conversation(r[1]) or {}
    if (conv.get("settings") or {}).get("selfcheck"):
        return
    from . import config
    first = job["images"][0]
    _pending.append({"pid": r[0], "cid": r[1], "want": r[2] or job["params"].get("prompt") or "",
                     "path": str(config.GALLERY_DIR / first["file"])})
    del _pending[:-MAX_PENDING]
    _kick()


def _kick() -> None:
    global _task
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _task is None or _task.done():
        _task = loop.create_task(_drain())


async def _drain() -> None:
    """Check waiting pictures whenever the chat model is ready with its picture reader. It isn't loaded just for this:
    the check waits until the chat model comes back by itself."""
    from . import images, llm
    for _ in range(2 * 60 * 60):  # gives up after two hours of no chat
        if not _pending:
            return
        st = llm.manager.status()
        if st.get("state") == "ready" and not images.manager.busy():
            if st.get("vision"):
                break
            if not llm.manager.can_see():
                _pending.clear()  # this chat model has no picture reader: nothing to check
                return
            # It can see but came back without the reader (loaded by hand): never reload it under a reply; wait for
            # the next time it comes back after pictures (vram passes vision=True then).
        await asyncio.sleep(1)
    while _pending:
        item = _pending.pop(0)
        try:
            await check_one(item)
        except Exception:  # noqa: BLE001 - one bad check never stops the rest
            logging.exception("Scene check failed")


async def check_one(item: dict[str, Any]) -> dict[str, Any] | None:
    path = Path(item["path"])
    if not path.exists():
        return None
    got = await look(path, item["want"])
    if not got or got["matches"]:
        return got
    from . import helpful, pictures
    what = ", ".join(got["missing"][:3]) or "what you asked for"
    pic = pictures.get(item["pid"])
    done = _redone()
    from .images import extra_draws
    if pic and extra_draws() and db.get_setting(REDRAW, True) is not False and item["pid"] not in done:
        conv = db.get_conversation(item["cid"])
        if conv:
            db.set_setting(REDONE, (done + [item["pid"]])[-200:])
            fix = "; ".join(got["missing"][:3])
            pictures._start({**pic, "prompt": f"{pic['prompt']}, clearly showing {fix}"}, conv)
            helpful.note_now(item["cid"], f"The picture didn't show {what}, so I'm drawing it once more with that "
                                          "spelled out.", [], kind="note")
            return got
    helpful.note_now(item["cid"], f"Heads up: the picture doesn't seem to show {what}.",
                     [{"label": "Draw it again", "detail": "Draw the picture again.",
                       "do": {"type": "send", "value": f"Please draw that picture again, and make sure it shows {what}."}}],
                     kind="open")
    return got


def _register() -> None:
    from . import images
    if on_picture_job not in images.manager.listeners:
        images.manager.listeners.append(on_picture_job)


_register()
