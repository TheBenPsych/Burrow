"""v0.43.0 "What Burrow did by itself": one timeline of every automatic action (a crash it recovered from, a smaller
picture after running out of memory, temp files it tidied, a safety copy before an update...), each with an Undo
button when the action can be undone.

Other modules call record(); the ones whose actions can be undone register a handler with on_undo(kind, fn), where
fn(undo_data) undoes it (and raises with a plain message when it can't)."""

from __future__ import annotations

import json
import time
from typing import Any, Callable

from fastapi import APIRouter, HTTPException

from . import db

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS auto_actions (
    id TEXT PRIMARY KEY,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    undo TEXT NOT NULL DEFAULT '',
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_auto_actions_at ON auto_actions(at);
"""
KEEP = 500  # the newest actions kept; older ones are dropped
_ready = False
_undo: dict[str, Callable[[dict[str, Any]], Any]] = {}

# Plain names for the kinds, shown as a small label on each row.
KINDS = {
    "heal": "Fixed itself", "memory": "Memory", "tidy": "Tidy up", "update": "Updates", "download": "Downloads",
    "settings": "Settings", "models": "Models", "story": "Stories", "chats": "Chats", "agent": "AI helper",
    "pictures": "Pictures", "memory_notes": "Memory", "skills": "Skills", "tools": "Tools",
}


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


def on_undo(kind: str, fn: Callable[[dict[str, Any]], Any]) -> None:
    """Register how to undo actions of this kind."""
    _undo[kind] = fn


def record(kind: str, text: str, undo: dict[str, Any] | None = None) -> dict[str, Any]:
    """Note an automatic action. Never raises: a timeline that can't be written must not break the action itself."""
    try:
        _db()
        aid = db.new_id()
        with db.tx() as conn:
            conn.execute("INSERT INTO auto_actions (id, at, kind, text, undo) VALUES (?, ?, ?, ?, ?)",
                         (aid, time.time(), kind, text[:500], json.dumps(undo) if undo else ""))
            conn.execute("DELETE FROM auto_actions WHERE id NOT IN "
                         "(SELECT id FROM auto_actions ORDER BY at DESC LIMIT ?)", (KEEP,))
        return {"id": aid, "kind": kind, "text": text}
    except Exception:  # noqa: BLE001
        return {"id": "", "kind": kind, "text": text}


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    undo = json.loads(d.pop("undo") or "null")
    d["can_undo"] = bool(undo) and not d["undone"] and (undo.get("kind") or d["kind"]) in _undo
    d["undone"] = bool(d["undone"])
    d["label"] = KINDS.get(d["kind"], "Automatic")
    return d


def recent(limit: int = 100, kind: str = "") -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        if kind:
            rows = conn.execute("SELECT * FROM auto_actions WHERE kind = ? ORDER BY at DESC LIMIT ?", (kind, limit)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM auto_actions ORDER BY at DESC LIMIT ?", (limit,)).fetchall()
    return [_row(r) for r in rows]


def undo(aid: str) -> dict[str, Any]:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM auto_actions WHERE id = ?", (aid,)).fetchone()
    if not r:
        raise HTTPException(404, "That action isn't in the list any more.")
    if r["undone"]:
        raise HTTPException(409, "That was already undone.")
    data = json.loads(r["undo"] or "null")
    if not data:
        raise HTTPException(409, "This one can't be undone (there was nothing to put back).")
    fn = _undo.get(data.get("kind") or r["kind"])
    if not fn:
        raise HTTPException(409, "This one can't be undone.")
    try:
        fn(data)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(409, f"Couldn't undo it: {e}") from e
    with db.tx() as conn:
        conn.execute("UPDATE auto_actions SET undone = 1 WHERE id = ?", (aid,))
    return {"ok": True}


def _set_back(data: dict[str, Any]) -> None:
    """Undo for a settings change: put the old values back."""
    for key, value in (data.get("before") or {}).items():
        db.set_setting(key, value)


on_undo("settings", _set_back)


@router.get("/api/auto/log")
def get_log(limit: int = 100, kind: str = "") -> dict[str, Any]:
    return {"items": recent(max(1, min(limit, KEEP)), kind)}


@router.post("/api/auto/log/{aid}/undo")
def post_undo(aid: str) -> dict[str, Any]:
    return undo(aid)
