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
CREATE TABLE IF NOT EXISTS message_versions (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    anchor TEXT NOT NULL DEFAULT '',
    messages TEXT NOT NULL,
    first_at REAL NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_versions_conv ON message_versions(conversation_id, anchor);
CREATE TABLE IF NOT EXISTS message_pictures (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    prompt TEXT NOT NULL DEFAULT '',
    who TEXT NOT NULL DEFAULT '',
    job_id TEXT NOT NULL DEFAULT '',
    image_ids TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'queued',
    error TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msgpics_conv ON message_pictures(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_msgpics_msg ON message_pictures(message_id);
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
            # v0.37.1: with WAL, NORMAL only skips a disk flush per write (still safe if Burrow or the PC stops);
            # every setting saved and every streamed reply saved was waiting on a full flush before
            _conn.execute("PRAGMA synchronous = NORMAL")
            _conn.execute("PRAGMA temp_store = MEMORY")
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
    if "speaker" not in cols:  # group scenes: which character wrote this reply ('' = the chat's own character)
        conn.execute("ALTER TABLE messages ADD COLUMN speaker TEXT NOT NULL DEFAULT ''")
    if "attachments" not in cols:  # v0.12.0: pictures and files sent with a message (JSON list, '' = none)
        conn.execute("ALTER TABLE messages ADD COLUMN attachments TEXT NOT NULL DEFAULT ''")
    if "stats" not in cols:  # v0.52.0: how long a reply took and how fast it was written (JSON, '' = unknown)
        conn.execute("ALTER TABLE messages ADD COLUMN stats TEXT NOT NULL DEFAULT ''")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(project_notes)")}
    if "keys" not in cols:  # lore book: comma-separated keywords; a note with keys is only sent when one comes up
        conn.execute("ALTER TABLE project_notes ADD COLUMN keys TEXT NOT NULL DEFAULT ''")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(characters)")}
    if "look" not in cols:  # appearance tags used word for word in pictures
        conn.execute("ALTER TABLE characters ADD COLUMN look TEXT NOT NULL DEFAULT ''")
    if "look_recipe" not in cols:  # locked look: the picture settings (model, style, LoRAs, seed) to reuse
        conn.execute("ALTER TABLE characters ADD COLUMN look_recipe TEXT NOT NULL DEFAULT '{}'")
    if "voice" not in cols:  # read-aloud voice: {"id": "af_heart", "speed": 1.0}
        conn.execute("ALTER TABLE characters ADD COLUMN voice TEXT NOT NULL DEFAULT '{}'")
    if "wardrobe" not in cols:  # saved outfits and expressions: {"outfits": [{name, tags}], "expressions": [...]}
        conn.execute("ALTER TABLE characters ADD COLUMN wardrobe TEXT NOT NULL DEFAULT '{}'")
    if "portrait" not in cols:  # gallery image id shown as the character's face
        conn.execute("ALTER TABLE characters ADD COLUMN portrait TEXT NOT NULL DEFAULT ''")
    if "trained" not in cols:  # trained look (Stage 6): {"lora_id", "trigger", "strength", "at", "off"}
        conn.execute("ALTER TABLE characters ADD COLUMN trained TEXT NOT NULL DEFAULT '{}'")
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
    if "pinned" not in cols:
        conn.execute("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    if "facts_upto" not in cols:  # last message already checked for story facts
        conn.execute("ALTER TABLE conversations ADD COLUMN facts_upto TEXT NOT NULL DEFAULT ''")
    if "facts_pending" not in cols:  # v0.85.1: story facts Burrow suggested that you haven't added or dismissed yet
        conn.execute("ALTER TABLE conversations ADD COLUMN facts_pending TEXT NOT NULL DEFAULT ''")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(projects)")}
    if "pinned" not in cols:
        conn.execute("ALTER TABLE projects ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
    if "kind" not in cols:  # v0.45.1: "" (older projects: story), "auto" (decided per chat), "story", "assistant"
        conn.execute("ALTER TABLE projects ADD COLUMN kind TEXT NOT NULL DEFAULT ''")
    if "color" not in cols:  # v1.0.0: the project icon's colour ("" = plain grey)
        conn.execute("ALTER TABLE projects ADD COLUMN color TEXT NOT NULL DEFAULT ''")
    if "defaults" not in cols:  # v0.77.0: the model, style and modes the project's chats used last
        conn.execute("ALTER TABLE projects ADD COLUMN defaults TEXT NOT NULL DEFAULT '{}'")
    # v0.37.1: a project's chats and the chat list (newest first) are found without reading every chat
    conn.execute("CREATE INDEX IF NOT EXISTS idx_conv_project ON conversations(project_id, updated_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_conv_updated ON conversations(updated_at)")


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
    for k in ("look_recipe", "wardrobe", "voice", "trained"):
        try:
            d[k] = json.loads(d.get(k) or "{}")
        except ValueError:
            d[k] = {}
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
    for k in ("look_recipe", "wardrobe", "voice", "trained"):
        if c.get(k) is not None:
            fields[k] = json.dumps(c[k])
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
    d["pinned"] = bool(d.get("pinned"))
    try:
        raw = d.get("facts_pending")
        d["facts_pending"] = [str(x) for x in (json.loads(raw) if raw else []) if str(x).strip()]
    except (ValueError, TypeError):
        d["facts_pending"] = []
    return d


def set_facts_pending(cid: str, facts: list[str]) -> None:
    """v0.85.1: keep the suggested story facts with the chat (doesn't move the chat to the top of the list)."""
    seen: set[str] = set()
    keep = []
    for f in facts:
        f = " ".join(str(f).split())[:500]
        if f and f.lower() not in seen:
            seen.add(f.lower())
            keep.append(f)
    with tx() as conn:
        conn.execute("UPDATE conversations SET facts_pending = ? WHERE id = ?", (json.dumps(keep[:100]), cid))


# v0.63.0: a thread you undid is hidden too (Undo brings it back)
# v0.90.1 a deleted chat waits in the Trash for a day (settings.trashed = when), hidden like these
_NOT_INCOGNITO = ("COALESCE(json_extract(settings, '$.incognito'), 0) = 0"
                  " AND COALESCE(json_extract(settings, '$.undone'), 0) = 0"
                  " AND COALESCE(json_extract(settings, '$.trashed'), 0) = 0")


def list_conversations(project_id: str | None = None, include_incognito: bool = False) -> list[dict[str, Any]]:
    """Newest first. Incognito chats (v0.22.0) are left out unless asked for."""
    hide = "" if include_incognito else f" AND {_NOT_INCOGNITO}"
    with tx() as conn:
        if project_id:
            rows = conn.execute(f"SELECT * FROM conversations WHERE project_id = ?{hide} ORDER BY updated_at DESC",
                                (project_id,)).fetchall()
        else:
            rows = conn.execute(f"SELECT * FROM conversations WHERE 1=1{hide} ORDER BY updated_at DESC").fetchall()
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
    for k in ("title", "system_prompt", "character_id", "project_id", "summary", "summary_upto", "facts_upto"):
        if k in data:
            fields[k] = data[k]
    if "pinned" in data:
        fields["pinned"] = int(bool(data["pinned"]))
    if fields or "settings" in data:
        fields["updated_at"] = time.time()
        with tx() as conn:
            if "settings" in data:
                # v0.90.2: only the Trash itself (trash_conversation / restore_conversation) moves a chat in or out
                # of the Trash. Settings are saved whole from copies read earlier (a reply still being written, an
                # open page), and such a save used to pull a deleted chat back out, or put a restored one back in.
                new = {k: v for k, v in (data["settings"] or {}).items() if k != "trashed"}
                row = conn.execute("SELECT json_extract(settings, '$.trashed') FROM conversations WHERE id = ? "
                                   "AND json_valid(settings)", (cid,)).fetchone()
                if row and row[0]:
                    new["trashed"] = row[0]
                fields["settings"] = json.dumps(new)
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE conversations SET {sets} WHERE id = ?", (*fields.values(), cid))
    return get_conversation(cid)


def touch_conversation(cid: str) -> None:
    with tx() as conn:
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (time.time(), cid))


TRASH_HOURS = 24


def trash_conversation(cid: str) -> None:
    """v0.90.1 (Ben's idea): a deleted chat goes to the Trash first and is deleted for good a day later."""
    with tx() as conn:
        conn.execute("UPDATE conversations SET settings = json_set(COALESCE(NULLIF(settings, ''), '{}'), '$.trashed', ?) "
                     "WHERE id = ?", (time.time(), cid))


def restore_conversation(cid: str) -> bool:
    with tx() as conn:
        return conn.execute("UPDATE conversations SET settings = json_remove(settings, '$.trashed') WHERE id = ? "
                            "AND json_extract(settings, '$.trashed') IS NOT NULL", (cid,)).rowcount > 0


def list_trash() -> list[dict[str, Any]]:
    """Chats in the Trash, most recently deleted first."""
    with tx() as conn:
        rows = conn.execute("SELECT * FROM conversations WHERE COALESCE(json_extract(settings, '$.trashed'), 0) > 0 "
                            "ORDER BY json_extract(settings, '$.trashed') DESC").fetchall()
        return [_conv(r) for r in rows]  # type: ignore[misc]


def trash_due(now: float | None = None) -> list[str]:
    """Ids of chats that have been in the Trash for a day or more."""
    cut = (now or time.time()) - TRASH_HOURS * 3600
    with tx() as conn:
        return [r[0] for r in conn.execute(
            "SELECT id FROM conversations WHERE COALESCE(json_extract(settings, '$.trashed'), 0) > 0 "
            "AND json_extract(settings, '$.trashed') <= ?", (cut,)).fetchall()]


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
    d["pinned"] = bool(d.get("pinned"))
    try:
        d["defaults"] = json.loads(d.get("defaults") or "{}")
    except ValueError:
        d["defaults"] = {}
    d["character_ids"] = [x[0] for x in conn.execute(
        "SELECT pc.character_id FROM project_characters pc JOIN characters c ON c.id = pc.character_id"
        " WHERE pc.project_id = ? ORDER BY c.created_at", (d["id"],))]
    d["notes"] = [dict(n, enabled=bool(n["enabled"])) for n in conn.execute(
        "SELECT * FROM project_notes WHERE project_id = ? ORDER BY created_at, rowid", (d["id"],))]
    d["chat_count"] = conn.execute(f"SELECT COUNT(*) FROM conversations WHERE project_id = ? AND {_NOT_INCOGNITO}",
                                   (d["id"],)).fetchone()[0]
    return d


def list_projects() -> list[dict[str, Any]]:
    with tx() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY pinned DESC, updated_at DESC").fetchall()
        return [_project(conn, r) for r in rows]  # type: ignore[misc]


def get_project(pid: str) -> dict[str, Any] | None:
    with tx() as conn:
        return _project(conn, conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone())


def _set_cast(conn: sqlite3.Connection, pid: str, character_ids: list[str]) -> None:
    conn.execute("DELETE FROM project_characters WHERE project_id = ?", (pid,))
    for cid in dict.fromkeys(character_ids):
        if conn.execute("SELECT 1 FROM characters WHERE id = ?", (cid,)).fetchone():
            conn.execute("INSERT INTO project_characters (project_id, character_id) VALUES (?, ?)", (pid, cid))


PROJECT_FIELDS = ("name", "icon", "description", "instructions", "character_id", "kind", "color")
PROJECT_DEFAULTS = ("model_id", "style", "think", "web")  # v0.77.0


def project_kind(pid: str) -> str:
    """v0.45.1: what a project's chats are: "" (made before 0.45.1, like a story), "auto", "story" or "assistant"."""
    with tx() as conn:
        r = conn.execute("SELECT kind FROM projects WHERE id = ?", (pid,)).fetchone()
    return (r[0] or "") if r else ""


def create_project(p: dict[str, Any]) -> dict[str, Any]:
    pid = new_id()
    now = time.time()
    with tx() as conn:
        conn.execute(
            "INSERT INTO projects (id, name, icon, description, instructions, character_id, created_at, updated_at, kind, color)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, p.get("name") or "New project", p.get("icon") or "📁", p.get("description", ""),
             p.get("instructions", ""), p.get("character_id"), now, now, p.get("kind") or "", p.get("color") or ""),
        )
        _set_cast(conn, pid, p.get("character_ids") or [])
    return get_project(pid)  # type: ignore[return-value]


def update_project(pid: str, p: dict[str, Any]) -> dict[str, Any] | None:
    fields = {k: p[k] for k in PROJECT_FIELDS if k in p}
    if "pinned" in p:  # pinning doesn't count as an edit
        with tx() as conn:
            conn.execute("UPDATE projects SET pinned = ? WHERE id = ?", (int(bool(p["pinned"])), pid))
    if isinstance(p.get("defaults"), dict):  # v0.77.0 remembered model / style / modes (not an edit either)
        with tx() as conn:
            r = conn.execute("SELECT defaults FROM projects WHERE id = ?", (pid,)).fetchone()
            try:
                cur = json.loads((r[0] if r else "") or "{}")
            except ValueError:
                cur = {}
            cur.update({k: v for k, v in p["defaults"].items() if k in PROJECT_DEFAULTS})
            conn.execute("UPDATE projects SET defaults = ? WHERE id = ?", (json.dumps(cur), pid))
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


def project_chat_ids(pid: str) -> list[dict[str, Any]]:
    """Every chat of a project, hidden ones (incognito, undone, in the Trash) included."""
    with tx() as conn:
        return [{"id": r[0]} for r in conn.execute("SELECT id FROM conversations WHERE project_id = ?", (pid,))]


def delete_project(pid: str, delete_chats: bool = False) -> None:
    with tx() as conn:
        if delete_chats:
            conn.execute("DELETE FROM conversations WHERE project_id = ?", (pid,))
        else:  # keep the chats: they move back to the plain chat list
            conn.execute("UPDATE conversations SET project_id = NULL WHERE project_id = ?", (pid,))
        conn.execute("DELETE FROM projects WHERE id = ?", (pid,))


def add_note(pid: str, title: str, content: str, enabled: bool = True, keys: str = "") -> dict[str, Any]:
    nid = new_id()
    with tx() as conn:
        conn.execute(
            "INSERT INTO project_notes (id, project_id, title, content, enabled, created_at, keys) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (nid, pid, title, content, int(enabled), time.time(), clean_keys(keys)),
        )
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (time.time(), pid))
        r = conn.execute("SELECT * FROM project_notes WHERE id = ?", (nid,)).fetchone()
        return dict(r, enabled=bool(r["enabled"]))


def clean_keys(keys: str | list[str] | None) -> str:
    """Lore keywords as one tidy comma-separated string."""
    items = keys if isinstance(keys, list) else (keys or "").split(",")
    return ", ".join(dict.fromkeys(k.strip() for k in items if k and k.strip()))[:1000]


def update_note(nid: str, data: dict[str, Any]) -> dict[str, Any] | None:
    fields = {k: data[k] for k in ("title", "content") if k in data}
    if "keys" in data:
        fields["keys"] = clean_keys(data["keys"])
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


def add_message(conv_id: str, role: str, content: str, reasoning: str = "", model: str = "",
                speaker: str = "", attachments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    mid = new_id()
    now = time.time()
    with tx() as conn:
        conn.execute(
            "INSERT INTO messages (id, conversation_id, role, content, reasoning, model, created_at, speaker, attachments)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (mid, conv_id, role, content, reasoning, model, now, speaker, json.dumps(attachments) if attachments else ""),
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


def set_stats(mid: str, stats: dict[str, Any]) -> dict[str, Any] | None:
    """v0.52.0: {"secs": seconds the reply took, "tokens": tokens written, "tps": tokens per second}."""
    with tx() as conn:
        conn.execute("UPDATE messages SET stats = ? WHERE id = ?", (json.dumps(stats), mid))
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


# ---------- other versions of a reply (branching) ----------
# Regenerating a reply, or editing one of your messages, keeps the old "tail" of the chat (that message and
# everything after it) as another version. A version is keyed by its anchor: the id of the message just before
# it ("" = the very start). Switching swaps the current tail with the chosen one, keeping all message ids.

MAX_VERSIONS = 30


def archive_tail(conv_id: str, mid: str) -> str | None:
    """Move message `mid` and everything after it into a saved version. Returns the anchor, or None."""
    with tx() as conn:
        msgs = [dict(r) for r in conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at, rowid", (conv_id,))]
        idx = next((i for i, m in enumerate(msgs) if m["id"] == mid), None)
        if idx is None:
            return None
        anchor = msgs[idx - 1]["id"] if idx > 0 else ""
        tail = msgs[idx:]
        _save_version(conn, conv_id, anchor, tail)
        conn.executemany("DELETE FROM messages WHERE id = ?", [(m["id"],) for m in tail])
        return anchor


def _save_version(conn: sqlite3.Connection, conv_id: str, anchor: str, tail: list[dict[str, Any]]) -> None:
    if not tail:
        return
    conn.execute(
        "INSERT INTO message_versions (id, conversation_id, anchor, messages, first_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (new_id(), conv_id, anchor, json.dumps(tail), tail[0]["created_at"], time.time()),
    )
    old = conn.execute("SELECT id FROM message_versions WHERE conversation_id = ? AND anchor = ? ORDER BY first_at DESC"
                       " LIMIT -1 OFFSET ?", (conv_id, anchor, MAX_VERSIONS)).fetchall()
    conn.executemany("DELETE FROM message_versions WHERE id = ?", [(r[0],) for r in old])


def list_versions(conv_id: str) -> dict[str, list[dict[str, Any]]]:
    """{anchor: [{id, first_at, preview}]} for the saved (not shown) versions."""
    out: dict[str, list[dict[str, Any]]] = {}
    with tx() as conn:
        for r in conn.execute("SELECT id, anchor, first_at, messages FROM message_versions WHERE conversation_id = ?"
                              " ORDER BY first_at", (conv_id,)):
            first = (json.loads(r["messages"]) or [{}])[0]
            out.setdefault(r["anchor"], []).append(
                {"id": r["id"], "first_at": r["first_at"], "preview": (first.get("content") or "")[:80]})
    return out


def switch_version(conv_id: str, vid: str) -> bool:
    with tx() as conn:
        v = conn.execute("SELECT * FROM message_versions WHERE id = ? AND conversation_id = ?", (vid, conv_id)).fetchone()
        if v is None:
            return False
        msgs = [dict(r) for r in conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at, rowid", (conv_id,))]
        anchor = v["anchor"]
        if anchor:
            idx = next((i for i, m in enumerate(msgs) if m["id"] == anchor), None)
            if idx is None:
                return False
            tail = msgs[idx + 1:]
        else:
            tail = msgs
        conn.execute("DELETE FROM message_versions WHERE id = ?", (vid,))
        _save_version(conn, conv_id, anchor, tail)
        conn.executemany("DELETE FROM messages WHERE id = ?", [(m["id"],) for m in tail])
        cols = ("id", "conversation_id", "role", "content", "reasoning", "model", "created_at", "truncated", "speaker",
                "attachments")
        for m in json.loads(v["messages"]):
            conn.execute(f"INSERT INTO messages ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                         tuple(m.get(c, 0 if c == "truncated" else "") for c in cols))
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (time.time(), conv_id))
        return True


def prune_versions(conv_id: str) -> None:
    """Forget versions whose anchor message no longer exists (after a real delete)."""
    with tx() as conn:
        ids = {r[0] for r in conn.execute("SELECT id FROM messages WHERE conversation_id = ?", (conv_id,))}
        rows = conn.execute("SELECT id, anchor FROM message_versions WHERE conversation_id = ?", (conv_id,)).fetchall()
        dead = [(r["id"],) for r in rows if r["anchor"] and r["anchor"] not in ids]
        if not ids:
            dead += [(r["id"],) for r in rows if not r["anchor"]]
        conn.executemany("DELETE FROM message_versions WHERE id = ?", dead)


# ---------- search ----------

def search(q: str, limit: int = 40) -> list[dict[str, Any]]:
    """Chats whose title or messages contain the words (case-insensitive), newest first, with a snippet."""
    words = [w for w in q.lower().split() if w][:6]
    if not words:
        return []
    out: dict[str, dict[str, Any]] = {}
    with tx() as conn:
        conds = " AND ".join("LOWER(m.content) LIKE ? ESCAPE '\\'" for _ in words)
        args = [f"%{_esc(w)}%" for w in words]
        for r in conn.execute(
            f"SELECT m.id, m.conversation_id, m.content, m.created_at FROM messages m JOIN conversations c ON c.id = m.conversation_id"
            f" WHERE {conds} AND COALESCE(json_extract(c.settings, '$.incognito'), 0) = 0"
            " AND COALESCE(json_extract(c.settings, '$.undone'), 0) = 0"
            " AND COALESCE(json_extract(c.settings, '$.trashed'), 0) = 0"
            " ORDER BY m.created_at DESC, m.rowid DESC LIMIT 400", args):
            cid = r["conversation_id"]
            if cid not in out:
                out[cid] = {"conversation_id": cid, "snippet": _snippet(r["content"], words[0]), "at": r["created_at"],
                            "message_id": r["id"]}
        tconds = " AND ".join("LOWER(title) LIKE ? ESCAPE '\\'" for _ in words)
        for r in conn.execute(f"SELECT id, updated_at FROM conversations WHERE {tconds} AND {_NOT_INCOGNITO}", args):
            out.setdefault(r["id"], {"conversation_id": r["id"], "snippet": "", "at": r["updated_at"]})
        res = []
        for hit in sorted(out.values(), key=lambda h: -h["at"])[:limit]:
            c = conn.execute("SELECT title, project_id, updated_at FROM conversations WHERE id = ?",
                             (hit["conversation_id"],)).fetchone()
            if c:
                res.append({**hit, "title": c["title"], "project_id": c["project_id"], "updated_at": c["updated_at"]})
        return res


def _esc(w: str) -> str:
    return w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _snippet(text: str, word: str, width: int = 140) -> str:
    i = text.lower().find(word)
    start = max(0, i - width // 3)
    s = text[start:start + width].replace("\n", " ")
    return ("…" if start else "") + s + ("…" if start + width < len(text) else "")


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


def upsert_model(m: dict[str, Any], share: bool = True) -> None:
    """share=False: don't note it in the models folder's list (catalog.adopt is reading that list)."""
    _upsert_model(m)
    if share:
        from . import catalog
        catalog.remember(m)


def _upsert_model(m: dict[str, Any]) -> None:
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
    m = get_model(mid)
    if m:
        from . import catalog
        catalog.remember(m)


def delete_model(mid: str) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM models WHERE id = ?", (mid,))
    from . import catalog
    catalog.forget(mid)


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


def list_images(limit: int = 200, before: float | None = None, favorites: bool = False,
                character: str = "", text: str = "") -> list[dict[str, Any]]:
    # "superseded" pictures are first drawings that got a face touch-up: kept so it can be undone, not shown twice
    q = "SELECT * FROM images WHERE created_at < ? AND params NOT LIKE '%\"superseded\": true%'"
    args: list[Any] = [before or 1e18]
    if favorites:
        q += " AND favorite = 1"
    if character:  # pictures made with this character (their id is in params.character_ids)
        q += " AND params LIKE ?"
        args.append(f'%"{character}"%')
    if text.strip():
        q += " AND prompt LIKE ?"
        args.append(f"%{text.strip()}%")
    q += " ORDER BY created_at DESC, rowid DESC LIMIT ?"  # (Windows clocks tick in 15 ms steps: ties happen)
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


def tag_image(iid: str, character_id: str, on: bool) -> bool:
    """Tag a picture to a character by hand (stored in params.tagged, so the "Everyone" filter finds it).
    Untagging only removes hand-made tags: a picture drawn with a character keeps that link."""
    with tx() as conn:
        r = conn.execute("SELECT params FROM images WHERE id = ?", (iid,)).fetchone()
        if r is None:
            return False
        params = json.loads(r[0] or "{}")
        tagged = [t for t in params.get("tagged") or [] if t != character_id]
        if on:
            tagged.append(character_id)
        params["tagged"] = tagged
        conn.execute("UPDATE images SET params = ? WHERE id = ?", (json.dumps(params), iid))
        return True


def artifact_messages(limit: int = 2000) -> list[dict[str, Any]]:
    """Replies that may hold an artifact (v0.20.0 Artifacts page), newest first, with their chat's title."""
    rows = connect().execute(
        "SELECT m.id, m.conversation_id, m.content, m.created_at, c.title AS chat_title, c.project_id FROM messages m "
        "JOIN conversations c ON c.id = m.conversation_id WHERE m.role = 'assistant' AND (m.content LIKE '%<artifact%' "
        "OR m.content LIKE '%```html%' OR m.content LIKE '%```svg%' OR m.content LIKE '%```mermaid%' OR m.content LIKE '%<svg%' OR m.content LIKE '%<file %') "
        "AND (NOT json_valid(c.settings) OR (COALESCE(json_extract(c.settings, '$.incognito'), 0) = 0 "
        "AND COALESCE(json_extract(c.settings, '$.trashed'), 0) = 0)) "  # v0.90.2 not from chats in the Trash
        "ORDER BY m.created_at DESC, m.rowid DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
