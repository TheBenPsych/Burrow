"""Chapters and group scenes.

Chapters: a project is the story world and each chat in it is a chapter. "Next chapter" writes a recap of the
current chat into the project's notes (so every later chapter knows what happened) and opens a fresh chat.

Group scenes: a chat's settings.group lists two or more characters; the chat endpoint picks who answers next.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import context as ctxm
from . import db, llm

router = APIRouter()


def chapters(project_id: str) -> list[dict[str, Any]]:
    """The project's chats, oldest first: chapter 1, 2, 3…"""
    convs = db.list_conversations(project_id)
    return sorted(convs, key=lambda c: c.get("created_at") or 0)


def chapter_number(conv: dict[str, Any]) -> int:
    if not conv.get("project_id"):
        return 0
    ids = [c["id"] for c in chapters(conv["project_id"])]
    return ids.index(conv["id"]) + 1 if conv["id"] in ids else 0


@router.get("/api/projects/{pid}/chapters")
def list_chapters(pid: str) -> list[dict[str, Any]]:
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    return [{"id": c["id"], "title": c["title"], "number": i + 1, "updated_at": c["updated_at"]}
            for i, c in enumerate(chapters(pid))]


class NextChapterIn(BaseModel):
    title: str = Field("", max_length=120)
    recap: bool = True  # write a recap of this chapter into the project's notes


@router.post("/api/conversations/{cid}/next-chapter")
async def next_chapter(cid: str, body: NextChapterIn) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    if not conv.get("project_id"):
        raise HTTPException(400, "Chapters live in projects. Move this chat into a project first (chat settings → Project).")
    n = chapter_number(conv)
    recap_note = None
    if body.recap:
        history = db.list_messages(cid)
        done, recent, _ = ctxm.split_history(conv, history)
        summary = (conv.get("summary") or "").strip() if done else ""
        turns = [m for m in recent if m["role"] in ("user", "assistant")]
        if turns and llm.manager.status()["state"] == "ready":
            ctx = int(llm.manager.status().get("ctx") or 4096)
            ai = (db.get_character(conv["character_id"]) or {}).get("name", "Assistant") if conv.get("character_id") else "Assistant"
            try:
                summary = await ctxm.summarize(summary, turns, ctx, llm.manager.chat_stream, ai)
            except RuntimeError:
                pass  # keep whatever summary there was
        if summary:
            recap_note = db.add_note(conv["project_id"], f"Chapter {n} recap: {conv['title']}"[:200], summary)
    title = body.title.strip() or f"Chapter {n + 1}"
    settings: dict[str, Any] = {k: conv["settings"][k] for k in ("group", "think", "generation") if k in conv["settings"]}
    new = db.create_conversation(title, conv.get("character_id"), conv.get("system_prompt") or "", "",
                                 conv["project_id"])
    from .bridges import link_parts  # v1.3: shown as one long chat with the chapters before it
    new = link_parts(conv, new, settings)
    db.touch_project(conv["project_id"])
    extras: dict[str, Any] = {}
    if recap_note:  # v0.47.0: a chapter title from the recap (when you didn't give one) and a cover picture
        from . import storypilot
        try:
            extras = await storypilot.chapter_extras(conv, new, recap_note["content"], n + 1, bool(body.title.strip()))
        except Exception:  # noqa: BLE001
            extras = {}
        if extras.get("title"):
            new = db.get_conversation(new["id"]) or new
    return {"conversation": {**new, "messages": []}, "recap": recap_note, "number": n + 1, **extras}


class GroupIn(BaseModel):
    character_ids: list[str] = Field([], max_length=8)


@router.put("/api/conversations/{cid}/group")
def set_group(cid: str, body: GroupIn) -> dict[str, Any]:
    """Turn a chat into a group scene (2+ characters) or back into a normal chat (fewer than 2)."""
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    ids = [i for i in dict.fromkeys(body.character_ids) if db.get_character(i)]
    settings = {**conv["settings"]}
    if len(ids) >= 2:
        settings["group"] = ids
    else:
        settings.pop("group", None)
    return db.update_conversation(cid, {"settings": settings})  # type: ignore[return-value]
