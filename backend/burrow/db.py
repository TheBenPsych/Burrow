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
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    icon TEXT NOT NULL DEFAULT '📁',
    description TEXT NOT NULL DEFAULT '',
    instructions TEXT NOT NULL DEFAULT '',
    character_id TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS project_notes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_project ON project_notes(project_id, created_at);
CREATE TABLE IF NOT EXISTS project_characters (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    character_id TEXT NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    PRIMARY KEY (project_id, character_id)
);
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
    if "look_recipe" not in cols:  # locked look: the picture settings (model, style, LoRAs, seed) to reuse
        conn.execute("ALTER TABLE characters ADD COLUMN look_recipe TEXT NOT NULL DEFAULT '{}'")
    if "portrait" not in cols:  # gallery image id shown as the character's face
        conn.execute("ALTER TABLE characters ADD COLUMN portrait TEXT NOT NULL DEFAULT ''")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(models)")}
    if "meta" not in cols:
        conn.execute("ALTER TABLE models ADD COLUMN meta TEXT NOT NULL DEFAULT '{}'")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(conversations)")}
    if "project_id" not in cols:  # chats can live inside a project (no foreign key: old tables can't add one)
        conn.execute("ALTER TABLE conversations ADD COLUMN project_id TEXT")
    if "summary" not in cols:  # running summary of older messages (auto-compaction)
        conn.execute("ALTER TABLE conversations ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
    if "summary_upto" not in cols:  # id of the last message folded into the summary
        conn.execute("ALTER TABLE conversations ADD COLUMN summary_upto TEXT NOT NULL DEFAULT ''")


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


def _char(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    try:
        d["look_recipe"] = json.loads(d.get("look_recipe") or "{}")
    except ValueError:
        d["look_recipe"] = {}
    return d


def list_characters() -> list[dict[str, Any]]:
    with tx() as conn:
        return [_char(r) for r in conn.execute("SELECT * FROM characters ORDER BY created_at")]  # type: ignore[misc]


def get_character(cid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return _char(conn.execute("SELECT * FROM characters WHERE id = ?", (cid,)).fetchone())


def create_character(c: dict[str, Any]) -> dict[str, Any]:
    with tx() as conn:
        cid = _insert_character(conn, c)
    return get_character(cid)  # type: ignore[return-value]


def update_character(cid: str, c: dict[str, Any]) -> dict[str, Any] | None:
    fields = {k: c[k] for k in ("name", "avatar", "description", "system_prompt", "greeting", "look", "portrait")
              if k in c and c[k] is not None}
    if c.get("look_recipe") is not None:
        fields["look_recipe"] = json.dumps(c["look_recipe"])
    if fields:
        with tx() as conn:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE characters SET {sets} WHERE id = ?", (*fields.values(), cid))
    return get_character(cid)


def delete_character(cid: str) -> None:
    with tx() as conn:
        conn.execute("UPDATE conversations SET character_id = NULL WHERE character_id = ?", (cid,))
        conn.execute("UPDATE projects SET character_id = NULL WHERE character_id = ?", (cid,))
        conn.execute("DELETE FROM project_characters WHERE character_id = ?", (cid,))
        conn.execute("DELETE FROM characters WHERE id = ?", (cid,))


# ---------- conversations ----------

def _conv(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    d["settings"] = json.loads(d["settings"] or "{}")
    return d


def list_conversations(project_id: str | None = None) -> list[dict[str, Any]]:
    with tx() as conn:
        if project_id:
            rows = conn.execute("SELECT * FROM conversations WHERE project_id = ? ORDER BY updated_at DESC",
                                (project_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM conversations ORDER BY updated_at DESC").fetchall()
        return [_conv(r) for r in rows]  # type: ignore[misc]


def get_conversation(cid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return _conv(conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone())


def create_conversation(title: str, character_id: str | None, system_prompt: str,
                        greeting: str = "", project_id: str | None = None) -> dict[str, Any]:
    cid = new_id()
    now = time.time()
    with tx() as conn:
        conn.execute(
            "INSERT INTO conversations (id, title, character_id, system_prompt, settings, created_at, updated_at,"
            " project_id) VALUES (?, ?, ?, ?, '{}', ?, ?, ?)",
            (cid, title, character_id, system_prompt, now, now, project_id),
        )
        if greeting:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, 'assistant', ?, ?)",
                (new_id(), cid, greeting, now),
            )
    return get_conversation(cid)  # type: ignore[return-value]


def update_conversation(cid: str, data: dict[str, Any]) -> dict[str, Any] | None:
    fields: dict[str, Any] = {}
    for k in ("title", "system_prompt", "character_id", "project_id", "summary", "summary_upto"):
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


def set_summary(cid: str, summary: str, upto: str) -> None:
    """Save the running summary without bumping the chat to the top of Recents."""
    with tx() as conn:
        conn.execute("UPDATE conversations SET summary = ?, summary_upto = ? WHERE id = ?", (summary, upto, cid))


# ---------- projects ----------

def _project(conn: sqlite3.Connection, r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    d["character_ids"] = [x[0] for x in conn.execute(
        "SELECT pc.character_id FROM project_characters pc JOIN characters c ON c.id = pc.character_id"
        " WHERE pc.project_id = ? ORDER BY c.created_at", (d["id"],))]
    d["notes"] = [dict(n, enabled=bool(n["enabled"])) for n in conn.execute(
        "SELECT * FROM project_notes WHERE project_id = ? ORDER BY created_at, rowid", (d["id"],))]
    d["chat_count"] = conn.execute("SELECT COUNT(*) FROM conversations WHERE project_id = ?", (d["id"],)).fetchone()[0]
    return d


def list_projects() -> list[dict[str, Any]]:
    with tx() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
        return [_project(conn, r) for r in rows]  # type: ignore[misc]


def get_project(pid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return _project(conn, conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone())


def _set_cast(conn: sqlite3.Connection, pid: str, character_ids: list[str]) -> None:
    conn.execute("DELETE FROM project_characters WHERE project_id = ?", (pid,))
    for cid in dict.fromkeys(character_ids):
        if conn.execute("SELECT 1 FROM characters WHERE id = ?", (cid,)).fetchone():
            conn.execute("INSERT INTO project_characters (project_id, character_id) VALUES (?, ?)", (pid, cid))


PROJECT_FIELDS = ("name", "icon", "description", "instructions", "character_id")


def create_project(p: dict[str, Any]) -> dict[str, Any]:
    pid = new_id()
    now = time.time()
    with tx() as conn:
        conn.execute(
            "INSERT INTO projects (id, name, icon, description, instructions, character_id, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, p.get("name") or "New project", p.get("icon") or "📁", p.get("description", ""),
             p.get("instructions", ""), p.get("character_id"), now, now),
        )
        _set_cast(conn, pid, p.get("character_ids") or [])
    return get_project(pid)  # type: ignore[return-value]


def update_project(pid: str, p: dict[str, Any]) -> dict[str, Any] | None:
    fields = {k: p[k] for k in PROJECT_FIELDS if k in p}
    with tx() as conn:
        if fields:
            fields["updated_at"] = time.time()
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE projects SET {sets} WHERE id = ?", (*fields.values(), pid))
        if "character_ids" in p:
            _set_cast(conn, pid, p["character_ids"] or [])
    return get_project(pid)


def touch_project(pid: str) -> None:
    with tx() as conn:
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (time.time(), pid))


def delete_project(pid: str, delete_chats: bool = False) -> None:
    with tx() as conn:
        if delete_chats:
            conn.execute("DELETE FROM conversations WHERE project_id = ?", (pid,))
        else:  # keep the chats: they move back to the plain chat list
            conn.execute("UPDATE conversations SET project_id = NULL WHERE project_id = ?", (pid,))
        conn.execute("DELETE FROM projects WHERE id = ?", (pid,))


def add_note(pid: str, title: str, content: str, enabled: bool = True) -> dict[str, Any]:
    nid = new_id()
    with tx() as conn:
        conn.execute(
            "INSERT INTO project_notes (id, project_id, title, content, enabled, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (nid, pid, title, content, int(enabled), time.time()),
        )
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (time.time(), pid))
        r = conn.execute("SELECT * FROM project_notes WHERE id = ?", (nid,)).fetchone()
        return dict(r, enabled=bool(r["enabled"]))


def update_note(nid: str, data: dict[str, Any]) -> dict[str, Any] | None:
    fields = {k: data[k] for k in ("title", "content") if k in data}
    if "enabled" in data:
        fields["enabled"] = int(bool(data["enabled"]))
    with tx() as conn:
        if fields:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE project_notes SET {sets} WHERE id = ?", (*fields.values(), nid))
        r = conn.execute("SELECT * FROM project_notes WHERE id = ?", (nid,)).fetchone()
        return dict(r, enabled=bool(r["enabled"])) if r else None


def get_note(nid: str) -> dict[str, Any] | None:
    with tx() as conn:
        r = conn.execute("SELECT * FROM project_notes WHERE id = ?", (nid,)).fetchone()
        return dict(r, enabled=bool(r["enabled"])) if r else None


def delete_note(nid: str) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM project_notes WHERE id = ?", (nid,))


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
