"""v0.49.0 The next reply, drafted early.

In a story, the most likely next step is "keep writing". While you read a reply, Burrow quietly writes that
continuation with the model that is already loaded, so pressing Keep writing shows it at once. Anything else you do
(sending your own message, another chat, pictures) cancels the draft straight away, so it never makes you wait.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from . import db, llm

START_DELAY_S = 1.5
_drafts: dict[str, dict[str, Any]] = {}


def on() -> bool:
    return bool(db.get_setting("draft_ahead", True))


def cancel_all(keep: str = "") -> None:
    for cid in list(_drafts):
        if cid != keep:
            d = _drafts.pop(cid)
            t = d.get("task")
            if t and not t.done():
                t.cancel()


async def stop_all() -> None:
    """Cancel every draft and wait (briefly) until their streams are closed."""
    tasks = [d["task"] for d in _drafts.values() if d.get("task") and not d["task"].done()]
    cancel_all()
    if tasks:
        await asyncio.wait(tasks, timeout=3)


def take(cid: str, after_id: str) -> str | None:
    """A finished draft for "keep writing" after this message, or None. Any other draft is dropped."""
    d = _drafts.pop(cid, None)
    cancel_all()
    if not d or d["after"] != after_id:
        if d and d.get("task") and not d["task"].done():
            d["task"].cancel()
        return None
    if not d.get("done") or not d.get("text", "").strip():
        if d.get("task") and not d["task"].done():
            d["task"].cancel()
        return None
    return d["text"]


async def replay(text: str) -> AsyncIterator[dict[str, Any]]:
    step = 40
    for i in range(0, len(text), step):
        yield {"type": "content", "text": text[i:i + step]}
        await asyncio.sleep(0)
    yield {"type": "finish", "reason": "stop"}


def start(cid: str, after_id: str, messages: list[dict[str, Any]], gen: dict[str, Any]) -> None:
    if not on():
        return
    cancel_all()
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    d: dict[str, Any] = {"after": after_id, "text": "", "done": False}
    _drafts[cid] = d
    d["task"] = loop.create_task(_write(cid, d, messages, gen))


async def _write(cid: str, d: dict[str, Any], messages: list[dict[str, Any]], gen: dict[str, Any]) -> None:
    from . import images  # late import
    await asyncio.sleep(START_DELAY_S)
    if llm.manager.active > 0 or llm.manager.status()["state"] != "ready" or images.manager.busy():
        _drafts.pop(cid, None)
        return
    got: list[str] = []
    agen = llm.manager.chat_stream(messages, {**gen, "think": False, "lane": "main"})
    try:
        async for ev in agen:
            if ev["type"] == "content":
                got.append(ev["text"])
            elif ev["type"] == "finish" and ev.get("reason") == "length":
                break  # a draft that ran out of room isn't used
        else:
            d.update(text="".join(got), done=True)
    except asyncio.CancelledError:
        if _drafts.get(cid) is d:
            _drafts.pop(cid, None)
        raise
    except Exception:  # noqa: BLE001 - a draft that fails is just not there
        if _drafts.get(cid) is d:
            _drafts.pop(cid, None)
    finally:
        await agen.aclose()
