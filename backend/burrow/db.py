"""Tiny SQLite layer: conversations, messages, characters, settings, installed models."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from . import config

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS characters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    avatar TEXT NOT NULL DEFAULT '🙂',
    description TEXT NOT NULL DEFAULT '',
    system_prompt TEXT NOT NULL DEFAULT '',
    greeting TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    character_id TEXT,
    system_prompt TEXT NOT NULL DEFAULT '',
    settings TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    reasoning TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS models (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    repo TEXT NOT NULL,
    name TEXT NOT NULL,
    files TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    file_oids TEXT NOT NULL DEFAULT '{}',
    installed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS images (
    id TEXT PRIMARY KEY,
    file TEXT NOT NULL,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    prompt TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL DEFAULT '{}',
    favorite INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_images_created ON images(created_at);
"""

DEFAULT_CHARACTERS = [
    {
        "name": "Helpful Assistant",
        "avatar": "🦊",
        "description": "A friendly all-round helper.",
        "system_prompt": "You are a friendly, helpful assistant. Answer clearly and simply.",
        "greeting": "",
    },
    {
        "name": "Storyteller",
        "avatar": "📖",
        "description": "Co-writes stories with you, one scene at a time.",
        "system_prompt": (
            "You are a creative storyteller. Write vivid, engaging scenes in the second person, "
            "keep characters consistent, and end each reply with a choice or hook for the user."
        ),
        "greeting": "Where shall our story begin? Give me a place, a hero, or just a mood.",
    },
]


def connect() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA foreign_keys = ON")
            _conn.execute("PRAGMA journal_mode = WAL")
            _conn.executescript(SCHEMA)
            _migrate(_conn)
            if _conn.execute("SELECT COUNT(*) FROM characters").fetchone()[0] == 0:
                for c in DEFAULT_CHARACTERS:
                    _insert_character(_conn, c)
            _conn.commit()
        return _conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after a database was first created."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
    if "truncated" not in cols:
        conn.execute("ALTER TABLE messages ADD COLUMN truncated INTEGER NOT NULL DEFAULT 0")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(characters)")}
    if "look" not in cols:  # appearance tags used word for word in pictures
        conn.execute("ALTER TABLE characters ADD COLUMN look TEXT NOT NULL DEFAULT ''")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(models)")}
    if "meta" not in cols:
        conn.execute("ALTER TABLE models ADD COLUMN meta TEXT NOT NULL DEFAULT '{}'")


def close() -> None:
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    with _lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None


# ---------- characters ----------

def _insert_character(conn: sqlite3.Connection, c: dict[str, Any]) -> str:
    cid = new_id()
    conn.execute(
        "INSERT INTO characters (id, name, avatar, description, system_prompt, greeting, look, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (cid, c["name"], c.get("avatar") or "🙂", c.get("description", ""), c.get("system_prompt", ""),
         c.get("greeting", ""), c.get("look", ""), time.time()),
    )
    return cid


def list_characters() -> list[dict[str, Any]]:
    with tx() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM characters ORDER BY created_at")]


def get_character(cid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return row(conn.execute("SELECT * FROM characters WHERE id = ?", (cid,)).fetchone())


def create_character(c: dict[str, Any]) -> dict[str, Any]:
    with tx() as conn:
        cid = _insert_character(conn, c)
    return get_character(cid)  # type: ignore[return-value]


def update_character(cid: str, c: dict[str, Any]) -> dict[str, Any] | None:
    fields = {k: c[k] for k in ("name", "avatar", "description", "system_prompt", "greeting", "look")
              if k in c}
    if fields:
        with tx() as conn:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE characters SET {sets} WHERE id = ?", (*fields.values(), cid))
    return get_character(cid)


def delete_character(cid: str) -> None:
    with tx() as conn:
        conn.execute("UPDATE conversations SET character_id = NULL WHERE character_id = ?", (cid,))
        conn.execute("DELETE FROM characters WHERE id = ?", (cid,))


# ---------- conversations ----------

def _conv(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    d["settings"] = json.loads(d["settings"] or "{}")
    return d


def list_conversations() -> list[dict[str, Any]]:
    with tx() as conn:
        rows = conn.execute("SELECT * FROM conversations ORDER BY updated_at DESC").fetchall()
        return [_conv(r) for r in rows]  # type: ignore[misc]


def get_conversation(cid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return _conv(conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone())


def create_conversation(title: str, character_id: str | None, system_prompt: str,
                        greeting: str = "") -> dict[str, Any]:
    cid = new_id()
    now = time.time()
    with tx() as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, character_id, system_prompt, settings, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, '{}', ?, ?)",
            (cid, title, character_id, system_prompt, now, now),
        )
        if greeting:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, 'assistant', ?, ?)",
                (new_id(), cid, greeting, now),
            )
    return get_conversation(cid)  # type: ignore[return-value]


def update_conversation(cid: str, data: dict[str, Any]) -> dict[str, Any] | None:
    fields: dict[str, Any] = {}
    for k in ("title", "system_prompt", "character_id"):
        if k in data:
            fields[k] = data[k]
    if "settings" in data:
        fields["settings"] = json.dumps(data["settings"] or {})
    if fields:
        fields["updated_at"] = time.time()
        with tx() as conn:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE conversations SET {sets} WHERE id = ?", (*fields.values(), cid))
    return get_conversation(cid)


def touch_conversation(cid: str) -> None:
    with tx() as conn:
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (time.time(), cid))


def delete_conversation(cid: str) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM conversations WHERE id = ?", (cid,))


# ---------- messages ----------

def list_messages(conv_id: str) -> list[dict[str, Any]]:
    with tx() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at, rowid", (conv_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def add_message(conv_id: str, role: str, content: str, reasoning: str = "", model: str = "") -> dict[str, Any]:
    mid = new_id()
    now = time.time()
    with tx() as conn:
        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, content, reasoning, model, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (mid, conv_id, role, content, reasoning, model, now),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conv_id))
        return dict(conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone())


def get_message(mid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return row(conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone())


def update_message(mid: str, content: str, truncated: bool | None = None) -> dict[str, Any] | None:
    with tx() as conn:
        conn.execute("UPDATE messages SET content = ? WHERE id = ?", (content, mid))
        if truncated is not None:
            conn.execute("UPDATE messages SET truncated = ? WHERE id = ?", (int(truncated), mid))
        return row(conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone())


def set_truncated(mid: str, truncated: bool) -> dict[str, Any] | None:
    with tx() as conn:
        conn.execute("UPDATE messages SET truncated = ? WHERE id = ?", (int(truncated), mid))
        return row(conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone())


def delete_messages_from(conv_id: str, mid: str) -> None:
    """Delete a message and everything after it (used by regenerate / edit)."""
    with tx() as conn:
        target = conn.execute(
            "SELECT created_at, rowid FROM messages WHERE id = ? AND conversation_id = ?", (mid, conv_id)
        ).fetchone()
        if target is None:
            return
        conn.execute(
            "DELETE FROM messages WHERE conversation_id = ? AND (created_at > ? OR (created_at = ? AND rowid >= ?))",
            (conv_id, target["created_at"], target["created_at"], target["rowid"]),
        )


# ---------- settings ----------

def get_setting(key: str, default: Any = None) -> Any:
    with tx() as conn:
        r = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default


def set_setting(key: str, value: Any) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )


# ---------- installed models ----------

def _model(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    d["files"] = json.loads(d["files"])
    d["file_oids"] = json.loads(d["file_oids"] or "{}")
    d["meta"] = json.loads(d.get("meta") or "{}")
    return d


def list_models(kind: str | None = None) -> list[dict[str, Any]]:
    with tx() as conn:
        if kind:
            rows = conn.execute("SELECT * FROM models WHERE kind = ? ORDER BY installed_at DESC", (kind,))
        else:
            rows = conn.execute("SELECT * FROM models ORDER BY installed_at DESC")
        return [_model(r) for r in rows]  # type: ignore[misc]


def get_model(mid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return _model(conn.execute("SELECT * FROM models WHERE id = ?", (mid,)).fetchone())


def upsert_model(m: dict[str, Any]) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO models (id, kind, repo, name, files, size_bytes, file_oids, installed_at, meta)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET files = excluded.files, size_bytes = excluded.size_bytes,"
            " file_oids = excluded.file_oids, installed_at = excluded.installed_at, meta = excluded.meta",
            (m["id"], m["kind"], m["repo"], m["name"], json.dumps(m["files"]), m["size_bytes"],
             json.dumps(m.get("file_oids", {})), time.time(), json.dumps(m.get("meta", {}))),
        )


def update_model_meta(mid: str, meta: dict[str, Any]) -> None:
    with tx() as conn:
        conn.execute("UPDATE models SET meta = ? WHERE id = ?", (json.dumps(meta), mid))


def delete_model(mid: str) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM models WHERE id = ?", (mid,))


# ---------- gallery ----------

def _image(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    d["params"] = json.loads(d["params"] or "{}")
    d["favorite"] = bool(d["favorite"])
    return d


def add_image(file: str, width: int, height: int, prompt: str, params: dict[str, Any]) -> dict[str, Any]:
    iid = new_id()
    with tx() as conn:
        conn.execute(
            "INSERT INTO images (id, file, width, height, prompt, params, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (iid, file, width, height, prompt, json.dumps(params), time.time()),
        )
        return _image(conn.execute("SELECT * FROM images WHERE id = ?", (iid,)).fetchone())  # type: ignore[return-value]


def list_images(limit: int = 200, before: float | None = None, favorites: bool = False) -> list[dict[str, Any]]:
    q = "SELECT * FROM images WHERE created_at < ?"
    args: list[Any] = [before or 1e18]
    if favorites:
        q += " AND favorite = 1"
    q += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    with tx() as conn:
        return [_image(r) for r in conn.execute(q, args)]  # type: ignore[misc]


def get_image(iid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return _image(conn.execute("SELECT * FROM images WHERE id = ?", (iid,)).fetchone())


def set_image_favorite(iid: str, fav: bool) -> dict[str, Any] | None:
    with tx() as conn:
        conn.execute("UPDATE images SET favorite = ? WHERE id = ?", (int(fav), iid))
    return get_image(iid)


def delete_image(iid: str) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM images WHERE id = ?", (iid,))
