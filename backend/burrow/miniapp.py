"""Smart mini-apps (v0.29.0), like Claude's AI-powered artifacts.

An HTML artifact can ask the chat model a question (await burrow.ask("...")) and remember things between visits
(await burrow.store.get("key") / burrow.store.set("key", value)). The artifact still runs sandboxed with no internet
and no access to Burrow: it can only reach these two things, through the chat page, and only while it's open there.

The memory is kept per artifact (chat + artifact id), up to 256 KB each, and goes into backups like your chats."""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db, llm

router = APIRouter()

MAX_APP_BYTES = 256 * 1024
MAX_APPS = 200
PER_MINUTE = 20
APP_RE = re.compile(r"^[A-Za-z0-9:_-]{1,140}$")
SYSTEM = ("You are the AI inside a small app the user is using. Answer the app's request directly and briefly, with "
          "no preamble. If it asks for JSON, reply with only valid JSON.")

PROMPT = """- Smart apps: an HTML artifact can also use the AI and remember things. `await burrow.ask("prompt")` returns
the AI's reply as text (add {system: "..."} as a second argument for instructions; ask for JSON and use JSON.parse when
you need data). `await burrow.store.set("key", value)` saves any JSON value and `await burrow.store.get("key")` reads
it back next time (null when missing). Use these for flashcards, quizzes, trackers, journals, games with an AI
opponent, and other small apps. Show a loading state while burrow.ask runs, and catch its errors."""

_lock = asyncio.Lock()
_calls: dict[str, list[float]] = {}


def _app(app: str) -> str:
    if not APP_RE.match(app or ""):
        raise HTTPException(400, "Bad app id")
    return app


def _all() -> dict[str, dict[str, Any]]:
    v = db.get_setting("miniapp_store", {}) or {}
    return v if isinstance(v, dict) else {}


class AskIn(BaseModel):
    app: str = Field(min_length=1, max_length=140)
    prompt: str = Field(min_length=1, max_length=8000)
    system: str = Field(default="", max_length=2000)


@router.post("/api/miniapp/ask")
async def ask(body: AskIn) -> dict[str, str]:
    app = _app(body.app)
    now = time.monotonic()
    recent = [t for t in _calls.get(app, []) if now - t < 60]
    if len(recent) >= PER_MINUTE:
        raise HTTPException(429, "This app is asking the AI too often. Wait a minute.")
    _calls[app] = [*recent, now]
    if llm.manager.status()["state"] != "ready":
        raise HTTPException(409, "No chat model is loaded. Pick one next to Send, then try again.")
    system = SYSTEM + ("\n\n" + body.system.strip() if body.system.strip() else "")
    got: list[str] = []
    async with _lock:  # one app question at a time
        async for ev in llm.manager.chat_stream([{"role": "system", "content": system},
                                                 {"role": "user", "content": body.prompt}],
                                                {"think": False, "max_tokens": 900, "temperature": 0.7}):
            if ev.get("type") == "content":
                got.append(ev["text"])
    return {"text": "".join(got).strip()}


@router.get("/api/miniapp/store/{app}")
def get_store(app: str) -> dict[str, Any]:
    return _all().get(_app(app), {})


class SetIn(BaseModel):
    key: str = Field(min_length=1, max_length=200)
    value: Any = None


@router.put("/api/miniapp/store/{app}")
def set_store(app: str, body: SetIn) -> dict[str, bool]:
    app = _app(app)
    every = _all()
    mine = dict(every.get(app, {}))
    if body.value is None:
        mine.pop(body.key, None)
    else:
        mine[body.key] = body.value
    if len(json.dumps(mine)) > MAX_APP_BYTES:
        raise HTTPException(400, "This app has saved too much (256 KB is the most). Clear some of its data.")
    every[app] = mine
    if len(every) > MAX_APPS:  # forget the oldest apps' data
        for k in list(every)[: len(every) - MAX_APPS]:
            every.pop(k, None)
    db.set_setting("miniapp_store", every)
    return {"ok": True}


@router.delete("/api/miniapp/store/{app}")
def clear_store(app: str) -> dict[str, bool]:
    every = _all()
    every.pop(_app(app), None)
    db.set_setting("miniapp_store", every)
    return {"ok": True}
