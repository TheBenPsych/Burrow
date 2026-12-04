"""Ask your folder (v0.45.0): a project can hold a whole folder of your files, and the AI answers from them with
the file names as sources, like Claude's project knowledge with search.

You pick a folder (or files) in the browser; Burrow keeps the text of every readable file (documents, PDFs, notes,
code, spreadsheets) in its own small table, never the originals. For each message in a chat of that project it
searches the files for the parts that match (by meaning when the meaning model is on, else by words) and gives the
AI only those parts, each labelled with its file, so it can say where an answer came from. Nothing leaves your PC."""
from __future__ import annotations

import asyncio
import base64
import os
import re
import time
import uuid
from typing import Any

from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import attachments, config, db, meaning

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS folder_files (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    path TEXT NOT NULL,
    text TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0,
    added_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_folder_files_project ON folder_files(project_id);
"""
_ready = False
READABLE = attachments.TEXT_TYPES | attachments.DOC_TYPES
SKIP_DIRS = re.compile(r"(^|/)(\.git|node_modules|__pycache__|\.gradle|build|dist|\.idea|\.venv|venv|target)(/|$)")
MAX_FILE = 25 * 1024 * 1024
MAX_FILES = 3000
PIECE = 1100
SHARE = 0.25  # most of the AI's memory the folder's matching parts may fill
_pieces_cache: dict[str, tuple[float, list[tuple[str, str]], dict[str, str]]] = {}


def _tx():  # type: ignore[no-untyped-def]
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True
        try:  # v0.50: when each file last changed, for a linked folder that stays up to date
            with db.tx() as conn:
                conn.execute("ALTER TABLE folder_files ADD COLUMN mtime REAL NOT NULL DEFAULT 0")
        except Exception:  # noqa: BLE001 - already there
            pass
    return db.tx()


def _changed(pid: str) -> None:
    _pieces_cache.pop(pid, None)


def files_of(pid: str) -> list[dict[str, Any]]:
    with _tx() as conn:
        return [dict(r) for r in conn.execute("SELECT id, path, size, length(text) AS chars, added_at FROM folder_files "
                                              "WHERE project_id = ? ORDER BY path", (pid,))]


def has_files(pid: str | None) -> bool:
    if not pid:
        return False
    with _tx() as conn:
        return conn.execute("SELECT 1 FROM folder_files WHERE project_id = ? LIMIT 1", (pid,)).fetchone() is not None


def pieces(pid: str) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """(key, text) pieces of every file, and key -> file path. Cached until the folder changes."""
    with _tx() as conn:
        stamp = conn.execute("SELECT COALESCE(MAX(added_at), 0) + COUNT(*) FROM folder_files WHERE project_id = ?",
                             (pid,)).fetchone()[0]
        hit = _pieces_cache.get(pid)
        if hit and hit[0] == stamp:
            return hit[1], hit[2]
        rows = conn.execute("SELECT id, path, text FROM folder_files WHERE project_id = ?", (pid,)).fetchall()
    out: list[tuple[str, str]] = []
    where: dict[str, str] = {}
    for r in rows:
        for i, p in enumerate(meaning._pieces_of(r["text"], PIECE)):
            key = f"f:{r['id']}:{i}"
            out.append((key, f"{r['path']}\n{p}"))
            where[key] = r["path"]
    _pieces_cache[pid] = (stamp, out, where)
    return out, where


def _word_rank(query: str, items: list[tuple[str, str]]) -> list[str]:
    qw = set(meaning.words(query))
    if not qw:
        return []
    scored = []
    for k, t in items:
        tw = meaning.words(t)
        hits = len(qw & set(tw))
        if hits:
            scored.append((hits / (len(qw) ** 0.5) + hits / (10 + len(tw) ** 0.5), k))
    return [k for _, k in sorted(scored, reverse=True)]


def search(pid: str, query: str, budget_tokens: int) -> list[dict[str, str]]:
    """The parts of the folder that match the message, best first, within the budget: [{path, text}]."""
    items, where = pieces(pid)
    if not items or not query.strip():
        return []
    text_of = dict(items)
    order: list[str] = []
    if meaning.embedder.on():
        try:
            order = [k for s, k, by in meaning.rank(query, items) if not by or s >= meaning.MIN_COSINE - 0.12][:8]
        except Exception:  # noqa: BLE001 - words still work
            order = []
    for k in _word_rank(query, items)[:4 if order else 8]:  # exact names and numbers: words find those best
        if k not in order:
            order.append(k)
    out, used = [], 0
    for k in order:
        t = len(text_of[k]) // 3 + 8
        if used + t > budget_tokens:
            continue
        out.append({"path": where[k], "text": text_of[k].split("\n", 1)[-1]})
        used += t
    return out


def block(hits: list[dict[str, str]]) -> str:
    parts = [f"[File: {h['path']}]\n{h['text']}" for h in hits]
    return ("FROM THE USER'S FOLDER (the parts of their files that match this message, found by searching them). "
            "Answer from these when they help, and say which file each fact comes from, like (from notes/plan.md). "
            "If they don't answer the question, say the folder doesn't seem to cover it:\n\n" + "\n\n".join(parts))


async def warm(pid: str) -> None:
    """Make the meaning numbers for the folder ahead of time (in steps, on the processor), so searches are quick."""
    if not meaning.embedder.on():
        return
    items, _ = pieces(pid)
    for i in range(0, len(items), meaning.EMBED_CAP):
        try:
            await asyncio.to_thread(meaning.vectors, items[i:i + meaning.EMBED_CAP])
        except Exception:  # noqa: BLE001 - searches fall back to words
            return


class FileIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    data: str = Field(max_length=36_000_000)  # base64


class AddIn(BaseModel):
    files: list[FileIn] = Field(max_length=200)


def _clean_path(p: str) -> str:
    p = p.replace("\\", "/").strip("/")
    parts = [x for x in p.split("/") if x not in ("", ".", "..")]
    return "/".join(parts)[:400]


@router.post("/api/projects/{pid}/folder")
async def add_files(pid: str, body: AddIn) -> dict[str, Any]:
    """Add a batch of files (the page sends a folder in batches). Same path again = replaced."""
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    with _tx() as conn:
        count = conn.execute("SELECT COUNT(*) FROM folder_files WHERE project_id = ?", (pid,)).fetchone()[0]
    added, skipped = 0, []
    rows = []
    for f in body.files:
        path = _clean_path(f.path)
        ext = attachments.ext_of(path)
        if not path or SKIP_DIRS.search(path) or ext not in READABLE:
            skipped.append(path)
            continue
        try:
            raw = base64.b64decode(f.data, validate=False)
        except ValueError:
            skipped.append(path)
            continue
        if len(raw) > MAX_FILE or count + added >= MAX_FILES:
            skipped.append(path)
            continue
        try:
            text, _ = await asyncio.to_thread(attachments.extract_text, path, raw)
        except Exception:  # noqa: BLE001 - a broken file is skipped, the rest still go in
            skipped.append(path)
            continue
        text = (text or "")[:attachments.MAX_TEXT_CHARS]
        if not text.strip():
            skipped.append(path)
            continue
        rows.append((path, text, len(raw)))
        added += 1
    with _tx() as conn:
        for path, text, size in rows:
            conn.execute("DELETE FROM folder_files WHERE project_id = ? AND path = ?", (pid, path))
            conn.execute("INSERT INTO folder_files (id, project_id, path, text, size, added_at) VALUES (?, ?, ?, ?, ?, ?)",
                         (uuid.uuid4().hex[:16], pid, path, text, size, time.time()))
    _changed(pid)
    if rows:
        config.background(warm(pid))
    return {"added": added, "skipped": skipped[:50], "skipped_count": len(skipped)}


@router.get("/api/projects/{pid}/folder")
def list_files(pid: str) -> dict[str, Any]:
    fs = files_of(pid)
    return {"files": fs, "total_chars": sum(f["chars"] for f in fs), "meaning": meaning.embedder.on(),
            "linked": link_of(pid)}


@router.delete("/api/projects/{pid}/folder/{fid}")
def remove_file(pid: str, fid: str) -> dict[str, bool]:
    with _tx() as conn:
        conn.execute("DELETE FROM folder_files WHERE project_id = ? AND id = ?", (pid, fid))
    _changed(pid)
    return {"ok": True}


@router.delete("/api/projects/{pid}/folder")
def clear(pid: str) -> dict[str, bool]:
    with _tx() as conn:
        conn.execute("DELETE FROM folder_files WHERE project_id = ?", (pid,))
    _changed(pid)
    return {"ok": True}


# ---------------- v0.50: a linked folder that stays up to date ----------------

SYNC_EVERY = 30.0  # seconds between looks at a linked folder (it's only checked when it's used)
_last_sync: dict[str, float] = {}
_sync_lock = asyncio.Lock()


def link_of(pid: str) -> str:
    return str(db.get_setting(f"folder_link:{pid}", "") or "")


def _walk(root: Path) -> dict[str, tuple[Path, int, float]]:
    """rel path -> (full path, size, mtime) of every readable file under root."""
    out: dict[str, tuple[Path, int, float]] = {}
    for dirpath, dirs, names in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not SKIP_DIRS.search(f"{rel_dir}/{d}/"))
        for n in sorted(names):
            rel = n if rel_dir == "." else f"{rel_dir}/{n}"
            if attachments.ext_of(rel) not in READABLE:
                continue
            full = Path(dirpath) / n
            try:
                st = full.stat()
            except OSError:
                continue
            if st.st_size <= MAX_FILE:
                out[rel] = (full, st.st_size, st.st_mtime)
            if len(out) >= MAX_FILES:
                return out
    return out


def sync_now(pid: str) -> dict[str, Any]:
    """Read new and changed files of the linked folder again, and forget the ones that are gone."""
    where = link_of(pid)
    if not where:
        return {"linked": False}
    root = Path(where)
    if not root.is_dir():
        return {"linked": True, "path": where, "missing": True, "added": 0, "changed": 0, "removed": 0}
    found = _walk(root)
    with _tx() as conn:
        have = {r["path"]: (r["size"], r["mtime"]) for r in
                conn.execute("SELECT path, size, mtime FROM folder_files WHERE project_id = ?", (pid,))}
    added = changed = 0
    rows = []
    for rel, (full, size, mtime) in found.items():
        old = have.get(rel)
        if old and old[0] == size and abs(old[1] - mtime) < 1:
            continue
        try:
            text, _ = attachments.extract_text(rel, full.read_bytes())
        except Exception:  # noqa: BLE001 - a file that can't be read is skipped
            continue
        text = (text or "")[:attachments.MAX_TEXT_CHARS]
        if not text.strip():
            continue
        rows.append((rel, text, size, mtime))
        added += old is None
        changed += old is not None
    gone = [p for p in have if p not in found]
    with _tx() as conn:
        for rel, text, size, mtime in rows:
            conn.execute("DELETE FROM folder_files WHERE project_id = ? AND path = ?", (pid, rel))
            conn.execute("INSERT INTO folder_files (id, project_id, path, text, size, added_at, mtime) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)", (uuid.uuid4().hex[:16], pid, rel, text, size, time.time(), mtime))
        for rel in gone:
            conn.execute("DELETE FROM folder_files WHERE project_id = ? AND path = ?", (pid, rel))
    _last_sync[pid] = time.time()
    if rows or gone:
        _changed(pid)
    return {"linked": True, "path": where, "missing": False, "added": added, "changed": changed, "removed": len(gone)}


async def maybe_sync(pid: str) -> dict[str, Any] | None:
    """Before a chat searches the folder: look for changes if it's been a while."""
    if not link_of(pid) or time.time() - _last_sync.get(pid, 0) < SYNC_EVERY:
        return None
    async with _sync_lock:
        r = await asyncio.to_thread(sync_now, pid)
    if r.get("added") or r.get("changed"):
        config.background(warm(pid))
    return r


class LinkIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


@router.put("/api/projects/{pid}/folder/link")
async def link(pid: str, body: LinkIn) -> dict[str, Any]:
    """Link a folder on this PC: Burrow reads it now and again whenever it changes (desktop app)."""
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    root = Path(body.path.strip()).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise HTTPException(400, "Burrow can't find that folder on this PC.")
    if root == Path(root.anchor):
        raise HTTPException(400, "Pick a folder, not a whole drive.")
    db.set_setting(f"folder_link:{pid}", str(root))
    async with _sync_lock:
        r = await asyncio.to_thread(sync_now, pid)
    config.background(warm(pid))
    return r


@router.post("/api/projects/{pid}/folder/unlink")
def unlink(pid: str) -> dict[str, bool]:
    """Stop following the folder (the files read so far stay until you remove them)."""
    db.set_setting(f"folder_link:{pid}", "")
    _last_sync.pop(pid, None)
    return {"ok": True}


@router.post("/api/projects/{pid}/folder/sync")
async def sync(pid: str) -> dict[str, Any]:
    if not link_of(pid):
        raise HTTPException(409, "This project's folder isn't linked.")
    async with _sync_lock:
        r = await asyncio.to_thread(sync_now, pid)
    config.background(warm(pid))
    return r


def spot(text: str, near: str) -> tuple[int, int]:
    """Where in a file's text the part that best matches `near` is: (start, end), or (0, 0)."""
    pieces_ = meaning._pieces_of(text, PIECE)
    if not pieces_ or not near.strip():
        return 0, 0
    qw = set(meaning.words(near))
    best, at = -1.0, 0
    for i, p in enumerate(pieces_):
        pw = meaning.words(p)
        hits = len(qw & set(pw))
        score = hits / (1 + len(qw) ** 0.5) + hits / (10 + len(pw) ** 0.5)
        if score > best:
            best, at = score, i
    if best <= 0:
        return 0, 0
    cursor, start = 0, -1
    for i, p in enumerate(pieces_[:at + 1]):  # walk in order: the same words can appear in more than one place
        found = text.find(p.strip().split("\n", 1)[0][:60], cursor)  # first line only: the gaps between may differ
        if found < 0:
            return 0, 0
        start, cursor = found, found + max(1, len(p.strip()) - 40)
    piece = pieces_[at]
    return start, min(len(text), start + len(piece))


@router.get("/api/projects/{pid}/folder/open")
def open_file(pid: str, path: str, near: str = "") -> dict[str, Any]:
    """A folder file's text, with the part that matches `near` (the sentence that named it) marked."""
    path = _clean_path(path)
    with _tx() as conn:
        row = conn.execute("SELECT path, text FROM folder_files WHERE project_id = ? AND path = ?", (pid, path)).fetchone()
        if not row:  # the AI often says only the file's name
            row = conn.execute("SELECT path, text FROM folder_files WHERE project_id = ? AND (path = ? OR path LIKE ?) "
                               "ORDER BY length(path) LIMIT 1", (pid, path, "%/" + path)).fetchone()
    if not row:
        raise HTTPException(404, "That file isn't in this project's folder.")
    text = row["text"].replace("\r\n", "\n")  # files made on Windows
    start, end = spot(text, near[:2000])
    where = link_of(pid)
    full = str(Path(where) / row["path"]) if where else ""
    return {"path": row["path"], "text": text, "start": start, "end": end, "full_path": full,
            "on_disk": bool(full and Path(full).is_file())}
