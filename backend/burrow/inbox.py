"""v0.46.0 Inbox: questions and OKs from the AI's background work, in one place.

When a job running while you're away gets stuck on a question, it leaves it here and carries on with the rest. When
the AI wants to do something your "how much to ask you" setting says needs an OK, the OK waits here. Suggestions
(a skill the AI could save) wait here too. Answering one hands the answer back to whatever asked.

Handlers: on_answer(kind, fn) where fn(item, answer) runs when you answer and returns a short note (or raises with a
plain message)."""

from __future__ import annotations

import json
import time
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS inbox_items (
    id TEXT PRIMARY KEY,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    options TEXT NOT NULL DEFAULT '[]',
    ref TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL DEFAULT 'open',
    answer TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_inbox_at ON inbox_items(at);
"""
_ready = False
Handler = Callable[[dict[str, Any], str], Awaitable[str] | str]
_handlers: dict[str, Handler] = {}


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


def on_answer(kind: str, fn: Handler) -> None:
    _handlers[kind] = fn


def add(kind: str, title: str, body: str = "", options: list[str] | None = None,
        ref: dict[str, Any] | None = None) -> dict[str, Any]:
    """kind: "question" (free text or one of the options), "approval" (Yes / No), "suggestion" (Save / No thanks)."""
    _db()
    iid = db.new_id()
    opts = options if options is not None else (["Yes, do it", "No"] if kind == "approval" else
                                                 ["Save it", "No thanks"] if kind == "suggestion" else [])
    with db.tx() as conn:
        conn.execute("INSERT INTO inbox_items (id, at, kind, title, body, options, ref) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (iid, time.time(), kind, title[:300], body[:6000], json.dumps(opts), json.dumps(ref or {})))
    return get(iid) or {}


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["options"] = json.loads(d["options"] or "[]")
    d["ref"] = json.loads(d["ref"] or "{}")
    return d


def get(iid: str) -> dict[str, Any] | None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM inbox_items WHERE id = ?", (iid,)).fetchone()
    return _row(r) if r else None


def items(state: str = "", limit: int = 100) -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        if state:
            rows = conn.execute("SELECT * FROM inbox_items WHERE state = ? ORDER BY at DESC LIMIT ?", (state, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM inbox_items ORDER BY (state = 'open') DESC, at DESC LIMIT ?", (limit,)).fetchall()
    return [_row(r) for r in rows]


def open_count() -> int:
    _db()
    with db.tx() as conn:
        return int(conn.execute("SELECT count(*) FROM inbox_items WHERE state = 'open'").fetchone()[0])


def answered(ref_key: str, ref_value: str) -> list[dict[str, Any]]:
    """Answered items whose ref[ref_key] == ref_value (a job reads the answers to its questions)."""
    return [i for i in items("answered", 500) if str(i["ref"].get(ref_key)) == ref_value]


def _set(iid: str, **kw: Any) -> None:
    cols = ", ".join(f"{k} = ?" for k in kw)
    with db.tx() as conn:
        conn.execute(f"UPDATE inbox_items SET {cols} WHERE id = ?", (*kw.values(), iid))


async def answer(iid: str, text: str) -> dict[str, Any]:
    item = get(iid)
    if not item:
        raise HTTPException(404, "That isn't in your inbox any more.")
    if item["state"] != "open":
        raise HTTPException(409, "That was already answered.")
    text = text.strip()[:4000]
    if not text:
        raise HTTPException(400, "Write an answer or pick one.")
    note = ""
    fn = _handlers.get(item["ref"].get("handler") or item["kind"])
    if fn:
        out = fn(item, text)
        note = (await out) if hasattr(out, "__await__") else out  # type: ignore[misc]
    _set(iid, state="answered", answer=text, note=str(note or "")[:500])
    return get(iid) or {}


def close(iid: str) -> None:
    _set(iid, state="closed")


def yes(text: str) -> bool:
    t = text.strip().lower()
    return t.startswith(("yes", "save", "ok", "do it", "sure", "go")) or t in ("y", "approve")


class AnswerIn(BaseModel):
    answer: str = Field(..., min_length=1, max_length=4000)


@router.get("/api/inbox")
def get_inbox() -> dict[str, Any]:
    return {"items": items(), "open": open_count()}


@router.post("/api/inbox/{iid}")
async def post_answer(iid: str, body: AnswerIn) -> dict[str, Any]:
    return await answer(iid, body.answer)


@router.delete("/api/inbox/{iid}")
def dismiss(iid: str) -> dict[str, Any]:
    if not get(iid):
        raise HTTPException(404, "That isn't in your inbox any more.")
    close(iid)
    return {"ok": True}
