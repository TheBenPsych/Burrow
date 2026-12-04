"""The Writing page (v0.14.0): a manuscript you write yourself, with the AI helping right inside the text.

Pick a passage and ask the AI to rewrite, expand, shorten, polish or change it in your own words, or let it continue
from where the text stops. Its suggestion appears next to your text; nothing changes until you press Use it.
Manuscripts can belong to a project, so the AI knows that world's characters and notes.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import context as ctxm
from . import db, llm, sampling

router = APIRouter()

MAX_TEXT = 3_000_000  # characters (a long novel)

SCHEMA = """
CREATE TABLE IF NOT EXISTS manuscripts (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    project_id TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
"""

_ready = False


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


def _words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def _out(r: Any, full: bool) -> dict[str, Any]:
    d = dict(r)
    d["words"] = _words(d["text"])
    if not full:
        d["preview"] = d["text"][:160]
        del d["text"]
    return d


def get(mid: str) -> dict[str, Any] | None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM manuscripts WHERE id = ?", (mid,)).fetchone()
    return _out(r, True) if r else None


@router.get("/api/writing")
def list_manuscripts() -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        rows = conn.execute("SELECT * FROM manuscripts ORDER BY updated_at DESC").fetchall()
    return [_out(r, False) for r in rows]


class NewIn(BaseModel):
    title: str = Field("", max_length=200)
    text: str = Field("", max_length=MAX_TEXT)
    project_id: str | None = Field(None, max_length=64)
    from_chat: str = Field("", max_length=64)


def story_text(cid: str) -> str:
    """A chat's story: the AI's replies (and your own lines in story chats), without picture tags or pages."""
    conv = db.get_conversation(cid)
    if not conv:
        return ""
    keep_user = bool(conv.get("character_id") or conv.get("project_id"))
    parts = []
    for m in db.list_messages(cid):
        if m["role"] == "assistant" or (keep_user and m["role"] == "user"):
            t = re.sub(r"<picture\b[^>]*>.*?</picture>", "", m["content"], flags=re.S | re.I)
            t = re.sub(r"<artifact\b[^>]*>.*?</artifact>", "", t, flags=re.S | re.I)
            t = re.sub(r"<choices>.*?</choices>", "", t, flags=re.S | re.I).strip()
            if t:
                parts.append(f"> {t}" if m["role"] == "user" else t)
    return "\n\n".join(parts)


@router.post("/api/writing")
def new_manuscript(body: NewIn) -> dict[str, Any]:
    _db()
    text, title, project = body.text, body.title.strip(), body.project_id or None
    if body.from_chat:
        conv = db.get_conversation(body.from_chat)
        if not conv:
            raise HTTPException(404, "Chat not found")
        text = story_text(body.from_chat)
        title = title or conv["title"]
        project = project or conv.get("project_id")
    if project and not db.get_project(project):
        raise HTTPException(404, "Project not found")
    mid, now = db.new_id(), time.time()
    with db.tx() as conn:
        conn.execute("INSERT INTO manuscripts (id, title, text, project_id, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                     (mid, title or "Untitled story", text, project, now, now))
    return get(mid) or {}


@router.get("/api/writing/{mid}")
def get_manuscript(mid: str) -> dict[str, Any]:
    m = get(mid)
    if not m:
        raise HTTPException(404, "Not found")
    return m


class SaveIn(BaseModel):
    title: str | None = Field(None, max_length=200)
    text: str | None = Field(None, max_length=MAX_TEXT)
    project_id: str | None = Field(None, max_length=64)


@router.put("/api/writing/{mid}")
def save_manuscript(mid: str, body: SaveIn) -> dict[str, Any]:
    if not get(mid):
        raise HTTPException(404, "Not found")
    sets, vals = [], []
    if body.title is not None:
        sets.append("title = ?")
        vals.append(body.title.strip() or "Untitled story")
    if body.text is not None:
        sets.append("text = ?")
        vals.append(body.text)
    if body.project_id is not None:
        if body.project_id and not db.get_project(body.project_id):
            raise HTTPException(404, "Project not found")
        sets.append("project_id = ?")
        vals.append(body.project_id or None)
    if sets:
        with db.tx() as conn:
            conn.execute(f"UPDATE manuscripts SET {', '.join(sets)}, updated_at = ? WHERE id = ?", (*vals, time.time(), mid))
    out = get(mid) or {}
    if body.text is not None:
        try:  # v0.47.0: learns your writing taste (offers a "My writing" style now and then)
            from . import storypilot
            storypilot.note_writing(out)
        except Exception:  # noqa: BLE001
            pass
    out.pop("text", None)  # the page already has it; saving often shouldn't send a whole novel back
    return out


@router.delete("/api/writing/{mid}")
def delete_manuscript(mid: str) -> dict[str, bool]:
    _db()
    with db.tx() as conn:
        conn.execute("DELETE FROM manuscripts WHERE id = ?", (mid,))
    return {"ok": True}


# ---------- the AI's help ----------

ACTIONS = {
    "rewrite": "Rewrite THE PASSAGE so it reads better: smoother sentences, stronger words. Keep everything that "
               "happens and keep about the same length.",
    "expand": "Expand THE PASSAGE: add detail, senses, feelings and small actions so it's about twice as long. Keep "
              "everything that happens, in the same order.",
    "shorten": "Make THE PASSAGE tighter and about half as long. Keep what matters; cut repetition and filler.",
    "polish": "Fix spelling, grammar, punctuation and clumsy wording in THE PASSAGE. Change as little as possible "
              "and keep the author's style.",
    "dialogue": "Rewrite THE PASSAGE with more dialogue: let the characters show it by talking.",
    "continue": "Continue the story from exactly where THE STORY SO FAR stops. Write the next two to four "
                "paragraphs. Don't repeat or summarize what came before.",
    "custom": "",
}

SYSTEM = ("You are a skilled fiction editor and co-writer helping the user with their own manuscript. Match their "
          "voice, tense and point of view. Reply with ONLY the new text, ready to drop into the manuscript: no notes, "
          "no explanations, no quote marks around it, no heading.")


class AssistIn(BaseModel):
    action: str = Field(..., pattern="^(rewrite|expand|shorten|polish|dialogue|continue|custom)$")
    text: str = Field(..., max_length=MAX_TEXT)  # the manuscript as it is on screen (may be unsaved)
    start: int = Field(0, ge=0)
    end: int = Field(0, ge=0)
    instruction: str = Field("", max_length=1000)


def build(body: AssistIn, manuscript: dict[str, Any], ctx: int) -> tuple[list[dict[str, str]], int]:
    """The messages for one request, and the reply length to allow."""
    text = body.text
    start, end = min(body.start, len(text)), min(max(body.end, body.start), len(text))
    if body.action == "continue":
        before, passage, after = text[:end or len(text)], "", ""
    else:
        if start == end:  # no selection: the paragraph the cursor is in
            a = text.rfind("\n\n", 0, start)
            b = text.find("\n\n", start)
            start, end = (a + 2 if a >= 0 else 0), (b if b >= 0 else len(text))
        before, passage, after = text[:start], text[start:end], text[end:]
        if not passage.strip():
            raise HTTPException(400, "Select some text first (or put the cursor in a paragraph).")
    task = ACTIONS[body.action] if body.action != "custom" else (
        f"Change THE PASSAGE like this: {body.instruction.strip()}" if body.instruction.strip() else "")
    if not task:
        raise HTTPException(400, "Say what to change first.")
    if body.action != "custom" and body.instruction.strip():
        task += f" Also: {body.instruction.strip()}"
    project = db.get_project(manuscript["project_id"]) if manuscript.get("project_id") else None
    system = SYSTEM
    world = ctxm.project_text(project, (before[-4000:] + passage)) if project else ""
    if world:
        system += "\n\n" + world
    out_tokens = 900 if body.action == "continue" else min(max(ctxm.approx_tokens(passage) * 3, 300), 2500)
    room = max(ctx - out_tokens - ctxm.approx_tokens(system) - ctxm.approx_tokens(passage) - 400, 600)
    before_chars = int(room * 0.85) * 3
    after_chars = int(room * 0.15) * 3
    ctx_before = ("…" if len(before) > before_chars else "") + before[-before_chars:]
    ctx_after = after[:after_chars] + ("…" if len(after) > after_chars else "")
    if body.action == "continue":
        prompt = f"THE STORY SO FAR:\n{ctx_before or '(nothing yet: start the story)'}\n\nTASK: {task}"
    else:
        prompt = (f"THE STORY BEFORE THE PASSAGE (for context only):\n{ctx_before or '(start of the story)'}\n\n"
                  f"THE PASSAGE:\n{passage}\n\nTHE STORY AFTER THE PASSAGE (for context only):\n"
                  f"{ctx_after or '(end of the story)'}\n\nTASK: {task}\nWrite only the new version of THE PASSAGE.")
    return [{"role": "system", "content": system}, {"role": "user", "content": prompt}], out_tokens


def _params(action: str, out_tokens: int) -> dict[str, Any]:
    model = db.get_model(llm.manager.model_id) if llm.manager.model_id else None
    mode = db.get_setting("sampling_mode", "model") or "model"
    picked = sampling.resolve(model_name=(model or {}).get("name", ""), info=llm.model_info(model) if model else {},
                              think=False, story=True, mode=mode if mode in ("model", "mine") else "model",
                              global_gen=db.get_setting("generation", {}) or {}, chat_gen={},
                              no_repeat=action in ("continue", "expand"))
    if action == "polish":
        picked["temperature"] = 0.3
    extra = dict(picked.pop("extra", {}) or {})
    extra["chat_template_kwargs"] = {"enable_thinking": False}
    return {**picked, "max_tokens": out_tokens, "think": False, "extra": extra}


def _sse(obj: dict[str, Any]) -> str:
    return f"data: {json.dumps(obj)}\n\n"


@router.post("/api/writing/{mid}/assist")
async def assist(mid: str, body: AssistIn) -> StreamingResponse:
    from . import images
    from .vram import swapper  # the chat model may be resting while pictures are made

    manuscript = get(mid)
    if not manuscript:
        raise HTTPException(404, "Not found")
    if llm.manager.status()["state"] != "ready" and not swapper.swapped_out:
        raise HTTPException(409, "Load a chat model first (top right of a chat, or Models).")

    async def stream() -> AsyncIterator[str]:
        try:
            if llm.manager.status()["state"] != "ready":
                yield _sse({"type": "step", "text": "Bringing the chat model back"})
                await swapper.ensure_chat(images_busy=images.manager.busy)
            ctx = llm.manager.status().get("ctx") or 8192
            msgs, out_tokens = build(body, manuscript, ctx)
            async for ev in llm.manager.chat_stream(msgs, _params(body.action, out_tokens)):
                if ev["type"] == "content":
                    yield _sse({"type": "content", "text": ev["text"]})
            yield _sse({"type": "done"})
        except HTTPException as e:
            yield _sse({"type": "error", "detail": str(e.detail)})
        except llm.LoadError as e:
            yield _sse({"type": "error", "detail": str(e)})
        except Exception as e:  # noqa: BLE001
            yield _sse({"type": "error", "detail": f"Writing help failed: {e}"})

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
