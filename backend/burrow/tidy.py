"""v0.63.0 Tidy.

- Tidy now (and the coordinator tidies by itself): in a project, gives unclear chat names a clear one, folds finished
  threads into one line, sets aside old drafts and stopped threads, and switches off notes that say the same thing
  twice. Every tidy is kept with what it changed, so **Undo all** puts it back exactly. Nothing is deleted.
- Storage per project: how much room its chats, pictures and notes take.
- Clear file names: Download the project's library as a ZIP with names like "Chapter 1 - 03 - The harbour at dawn.png".
- Project decision list: every choice made in the project (answers to threads, plans started, ways kept, things the
  threads decided) in one list, newest first.
- Undo a whole thread: its chat and the notes it saved are put aside (hidden, not deleted). Undo brings them back.
"""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import config, db, goals, threads

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS tidy_log (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    at REAL NOT NULL,
    auto INTEGER NOT NULL DEFAULT 0,
    actions TEXT NOT NULL DEFAULT '[]',
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS project_decisions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    at REAL NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    thread_id TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_decisions_project ON project_decisions(project_id, at);
"""
_ready = False
UNCLEAR = re.compile(r"^(new chat|untitled|chat|chat \d+|new thread|thread|\.+|\s*)$", re.I)
DRAFT_DAYS = 1
STOPPED_DAYS = 3
AUTO_EVERY = 3  # the coordinator tidies once there are this many things to tidy


def _db() -> None:
    global _ready
    if not _ready:
        threads._db()
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


# ---------------------------------------------------------------------------------------------- decisions

def decide(pid: str, text: str, source: str, thread_id: str = "") -> None:
    _db()
    with db.tx() as conn:
        conn.execute("INSERT INTO project_decisions (id, project_id, at, text, source, thread_id) VALUES (?,?,?,?,?,?)",
                     (db.new_id(), pid, time.time(), text[:500], source[:40], thread_id))


def decisions(pid: str) -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM project_decisions WHERE project_id = ? ORDER BY at DESC LIMIT 300", (pid,))]


# ---------------------------------------------------------------------------------------------- tidy now

def _clear_name(cid: str) -> str:
    first = next((m["content"] for m in db.list_messages(cid) if m["role"] == "user" and m["content"].strip()), "")
    words = re.sub(r"[#*_>`\[\]()]", " ", first).split()
    name = " ".join(words[:7]).strip(" ,.;:-")
    return (name[:1].upper() + name[1:])[:60] if name else ""


def plan(pid: str) -> list[dict[str, Any]]:
    """What a tidy would change, each with what it takes to undo it."""
    _db()
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Project not found")
    now = time.time()
    out: list[dict[str, Any]] = []
    for c in db.list_conversations(pid):
        if threads.is_coordinator(c) or not UNCLEAR.match(c.get("title") or ""):
            continue
        name = _clear_name(c["id"])
        if name and name != c["title"]:
            out.append({"kind": "rename", "id": c["id"], "from": c["title"], "to": name,
                        "say": f"Named \"{c['title'] or 'an unnamed chat'}\" → \"{name}\""})
    with db.tx() as conn:
        raw = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM threads WHERE project_id = ?", (pid,))}
    for t in threads.list_threads(pid):
        r = raw.get(t["id"]) or {}
        idle = now - t["updated_at"]
        if t["state"] == "done" and not r.get("folded"):
            out.append({"kind": "fold", "id": t["id"], "say": f"Folded the finished thread \"{t['title']}\" into one line"})
        elif t["state"] == "draft" and idle > DRAFT_DAYS * 86400:
            out.append({"kind": "aside", "id": t["id"], "hold": r.get("hold", ""),
                        "say": f"Put away the unstarted plan \"{t['title']}\""})
        elif t["state"] in ("stopped", "error") and idle > STOPPED_DAYS * 86400:
            out.append({"kind": "aside", "id": t["id"], "hold": r.get("hold", ""),
                        "say": f"Set aside the stopped thread \"{t['title']}\""})
    seen: dict[str, str] = {}
    for n in p.get("notes") or []:
        key = re.sub(r"\s+", " ", (n["title"] + "|" + n["content"]).lower()).strip()
        if not n.get("enabled", True):
            continue
        if key in seen:
            out.append({"kind": "note_off", "id": n["id"], "say": f"Switched off a second copy of the note \"{n['title']}\""})
        else:
            seen[key] = n["id"]
    return out


def apply(pid: str, auto: bool = False) -> dict[str, Any]:
    acts = plan(pid)
    for a in acts:
        if a["kind"] == "rename":
            db.update_conversation(a["id"], {"title": a["to"]})
        elif a["kind"] == "fold":
            threads._set(a["id"], folded=1)
        elif a["kind"] == "aside":
            threads._set(a["id"], hold="aside", aside_until=0)
        elif a["kind"] == "note_off":
            db.update_note(a["id"], {"enabled": False})
    tid = db.new_id()
    if acts:
        with db.tx() as conn:
            conn.execute("INSERT INTO tidy_log (id, project_id, at, auto, actions) VALUES (?,?,?,?,?)",
                         (tid, pid, time.time(), int(auto), json.dumps(acts)))
    return {"id": tid if acts else "", "done": [a["say"] for a in acts]}


def undo(pid: str, log_id: str = "") -> dict[str, Any]:
    """Undo all: puts back everything the last tidy (or the one named) changed."""
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM tidy_log WHERE project_id = ? AND undone = 0" + (" AND id = ?" if log_id else "")
                         + " ORDER BY at DESC LIMIT 1", (pid, log_id) if log_id else (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "There's no tidy to undo.")
    acts = json.loads(r["actions"] or "[]")
    for a in reversed(acts):
        if a["kind"] == "rename":
            db.update_conversation(a["id"], {"title": a["from"]})
        elif a["kind"] == "fold":
            threads._set(a["id"], folded=0)
        elif a["kind"] == "aside":
            threads._set(a["id"], hold=a.get("hold", ""))
        elif a["kind"] == "note_off":
            db.update_note(a["id"], {"enabled": True})
    with db.tx() as conn:
        conn.execute("UPDATE tidy_log SET undone = 1 WHERE id = ?", (r["id"],))
    return {"undone": len(acts)}


def last(pid: str) -> dict[str, Any] | None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM tidy_log WHERE project_id = ? AND undone = 0 ORDER BY at DESC LIMIT 1", (pid,)).fetchone()
    if not r:
        return None
    return {"id": r["id"], "at": r["at"], "auto": bool(r["auto"]), "done": [a["say"] for a in json.loads(r["actions"])]}


def auto_tidy(pid: str) -> None:
    """The coordinator tidies up by itself once enough has piled up (setting "auto_tidy", on by default)."""
    if not db.get_setting("auto_tidy", True):
        return
    try:
        if len(plan(pid)) < AUTO_EVERY:
            return
        r = apply(pid, auto=True)
    except Exception:  # noqa: BLE001 - tidying is a nicety
        return
    if r["done"]:
        threads._coord_say(pid, "I tidied up: " + "; ".join(r["done"][:6]) + (" and more" if len(r["done"]) > 6 else "")
                           + ". Press **Undo tidy** in the threads list to put it all back.")


# ---------------------------------------------------------------------------------------------- undo a whole thread

def undo_thread(tid: str) -> dict[str, Any]:
    t = threads._need(tid)
    _db()
    if t["goal_id"]:
        goals.stop(t["goal_id"])
    with db.tx() as conn:
        made = json.loads((conn.execute("SELECT made_notes FROM threads WHERE id = ?", (tid,)).fetchone() or ["[]"])[0] or "[]")
    for nid in made:
        db.update_note(nid, {"enabled": False})
    conv = db.get_conversation(t["conversation_id"]) or {}
    db.update_conversation(t["conversation_id"], {"settings": {**(conv.get("settings") or {}), "undone": True}})
    threads._set(tid, hold="undone")
    decide(t["project_id"], f"Undid the thread \"{t['title']}\"", "undo", tid)
    return {"ok": True, "notes": len(made)}


def redo_thread(tid: str) -> dict[str, Any]:
    t = threads._need(tid)
    with db.tx() as conn:
        made = json.loads((conn.execute("SELECT made_notes FROM threads WHERE id = ?", (tid,)).fetchone() or ["[]"])[0] or "[]")
    for nid in made:
        db.update_note(nid, {"enabled": True})
    conv = db.get_conversation(t["conversation_id"]) or {}
    st = dict(conv.get("settings") or {})
    st.pop("undone", None)
    db.update_conversation(t["conversation_id"], {"settings": st})
    threads._set(tid, hold="paused")
    return threads.get(tid) or {}


def note_made(tid: str, nid: str) -> None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT made_notes FROM threads WHERE id = ?", (tid,)).fetchone()
        made = json.loads((r[0] if r else "[]") or "[]")
        conn.execute("UPDATE threads SET made_notes = ? WHERE id = ?", (json.dumps([*made, nid][-200:]), tid))


# ---------------------------------------------------------------------------------------------- storage and files

def _image_ids(cid: str) -> list[str]:
    from . import pictures
    return [i for p in pictures.list_for(cid) for i in (p.get("image_ids") or [])]


def storage(pid: str) -> dict[str, Any]:
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Project not found")
    convs = db.list_conversations(pid, include_incognito=True)
    text = sum(len(m["content"].encode()) for c in convs for m in db.list_messages(c["id"]))
    pics, n_pics = 0, 0
    for c in convs:
        for iid in _image_ids(c["id"]):
            im = db.get_image(iid)
            f = config.GALLERY_DIR / im["file"] if im else None
            if f and f.exists():
                pics += f.stat().st_size
                n_pics += 1
    notes = sum(len((n["title"] + n["content"]).encode()) for n in p.get("notes") or [])
    return {"chats": len(convs), "text_bytes": text, "pictures": n_pics, "picture_bytes": pics, "note_bytes": notes,
            "total_bytes": text + pics + notes}


def _safe(name: str, n: int = 60) -> str:
    name = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "", name).strip(" .")
    return re.sub(r"\s+", " ", name)[:n] or "Untitled"


def library_zip(pid: str) -> tuple[str, bytes]:
    """Everything the project made, with clear file names, in one ZIP."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Project not found")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for c in db.list_conversations(pid):
            if threads.is_coordinator(c):
                continue
            folder = _safe(c["title"])
            msgs = [m for m in db.list_messages(c["id"]) if m["role"] == "assistant" and m["content"].strip()]
            if msgs:
                z.writestr(f"{folder}/{folder} - text.md", "\n\n---\n\n".join(m["content"] for m in msgs))
            for i, iid in enumerate(_image_ids(c["id"]), 1):
                im = db.get_image(iid)
                f = config.GALLERY_DIR / im["file"] if im else None
                if f and f.exists():
                    words = _safe(" ".join((im.get("prompt") or "").replace(",", " ").split()[:6]), 40)
                    z.write(f, f"{folder}/{folder} - {i:02d} - {words}{f.suffix}")
        if p.get("notes"):
            z.writestr("Project notes.md", "\n\n".join(f"## {n['title']}\n\n{n['content']}" for n in p["notes"]))
    return f"{_safe(p['name'])}.zip", buf.getvalue()


# ---------------------------------------------------------------------------------------------- API

@router.get("/api/projects/{pid}/tidy")
def api_plan(pid: str) -> dict[str, Any]:
    return {"plan": [a["say"] for a in plan(pid)], "last": last(pid), "auto": bool(db.get_setting("auto_tidy", True))}


@router.post("/api/projects/{pid}/tidy")
def api_apply(pid: str) -> dict[str, Any]:
    return apply(pid)


@router.post("/api/projects/{pid}/tidy/undo")
def api_undo(pid: str) -> dict[str, Any]:
    return undo(pid)


class AutoIn(BaseModel):
    on: bool


@router.put("/api/tidy/auto")
def api_auto(body: AutoIn) -> dict[str, Any]:
    db.set_setting("auto_tidy", body.on)
    return {"auto": body.on}


@router.get("/api/projects/{pid}/decisions")
def api_decisions(pid: str) -> dict[str, Any]:
    return {"decisions": decisions(pid)}


class DecisionIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)


@router.post("/api/projects/{pid}/decisions")
def api_add_decision(pid: str, body: DecisionIn) -> dict[str, Any]:
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    decide(pid, body.text.strip(), "you")
    return {"decisions": decisions(pid)}


@router.get("/api/projects/{pid}/storage")
def api_storage(pid: str) -> dict[str, Any]:
    return storage(pid)


@router.get("/api/projects/{pid}/library.zip")
def api_zip(pid: str) -> StreamingResponse:
    name, data = library_zip(pid)
    return StreamingResponse(iter([data]), media_type="application/zip",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{_quote(name)}"})


def _quote(s: str) -> str:
    from urllib.parse import quote
    return quote(s)


@router.post("/api/threads/{tid}/undo")
def api_undo_thread(tid: str) -> dict[str, Any]:
    return undo_thread(tid)


@router.post("/api/threads/{tid}/redo")
def api_redo_thread(tid: str) -> dict[str, Any]:
    return redo_thread(tid)
