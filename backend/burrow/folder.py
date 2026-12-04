"""Ask your folder (v0.45.0): a project can hold a whole folder of your files, and the AI answers from them with
the file names as sources, like Claude's project knowledge with search.

You pick a folder (or files) in the browser; Burrow keeps the text of every readable file (documents, PDFs, notes,
code, spreadsheets) in its own small table, never the originals. For each message in a chat of that project it
searches the files for the parts that match (by meaning when the meaning model is on, else by words) and gives the
AI only those parts, each labelled with its file, so it can say where an answer came from. Nothing leaves your PC."""
from __future__ import annotations

import asyncio
import base64
import re
import time
import uuid
from typing import Any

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
    return {"files": fs, "total_chars": sum(f["chars"] for f in fs), "meaning": meaning.embedder.on()}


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
