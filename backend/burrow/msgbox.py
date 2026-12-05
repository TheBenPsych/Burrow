"""v0.60.0 Smarter message box.

- @ mentions: type @ in the message box to pick a character, a project or an earlier chat. When you send, Burrow reads
  what you named and hands it to the AI with your message (the character's description, the project's notes, the
  chat's summary and last messages).
- Save to notes: highlight words in a reply and save them. In a project chat they become a project note; anywhere
  else they become something Burrow remembers about you.
- Explain any setting: the ? next to a setting explains it in plain words, with what it's set to now. The loaded chat
  model writes it when one is ready; otherwise the setting's own help text is used (nothing is loaded for it).
"""

from __future__ import annotations

import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db, llm

router = APIRouter()

PER_KIND = 6
NOTE_CHARS = 6000  # most one mention adds


def _things() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in db.list_characters():
        out.append({"kind": "character", "id": c["id"], "name": c["name"], "hint": (c.get("description") or "")[:80]})
    for p in db.list_projects():
        out.append({"kind": "project", "id": p["id"], "name": p["name"], "hint": f"{len(p.get('notes') or [])} notes"})
    for c in db.list_conversations()[:200]:
        out.append({"kind": "chat", "id": c["id"], "name": c["title"], "hint": "Chat"})
    return [t for t in out if t["name"]]


def find(q: str) -> list[dict[str, Any]]:
    q = q.strip().lower()
    got: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for t in _things():
        n = t["name"].lower()
        if q and q not in n:
            continue
        if counts.get(t["kind"], 0) >= PER_KIND:
            continue
        counts[t["kind"]] = counts.get(t["kind"], 0) + 1
        got.append({**t, "starts": n.startswith(q)})
    got.sort(key=lambda t: (not t.pop("starts"), ["character", "project", "chat"].index(t["kind"])))
    return got


def mentioned(text: str) -> list[dict[str, Any]]:
    """Things named with @ in a message. Longest names first, so "@Anna Lee" wins over "@Anna"."""
    if "@" not in text:
        return []
    low = text.lower()
    out, taken = [], []
    for t in sorted(_things(), key=lambda t: -len(t["name"])):
        i = low.find("@" + t["name"].lower())
        if i < 0 or any(a <= i < b for a, b in taken):
            continue
        end = i + 1 + len(t["name"])
        if end < len(low) and (low[end].isalnum()):
            continue
        taken.append((i, end))
        out.append(t)
    return out[:5]


def _about(t: dict[str, Any]) -> str:
    if t["kind"] == "character":
        c = db.get_character(t["id"]) or {}
        parts = [c.get("description") or "", c.get("system_prompt") or ""]
        if c.get("look"):
            parts.append(f"Looks: {c['look']}")
        return "\n".join(p for p in parts if p)
    if t["kind"] == "project":
        p = db.get_project(t["id"]) or {}
        notes = [f"- {n['title']}: {n['content']}" for n in p.get("notes") or [] if n.get("enabled", True)]
        return "\n".join([p.get("instructions") or p.get("description") or "", *notes]).strip()
    c = db.get_conversation(t["id"]) or {}
    msgs = [m for m in db.list_messages(t["id"]) if m["role"] in ("user", "assistant")][-8:]
    lines = [f"Summary so far: {c['summary']}"] if c.get("summary") else []
    lines += [f"{'User' if m['role'] == 'user' else 'AI'}: {m['content'][:800]}" for m in msgs]
    return "\n".join(lines)


def note(text: str) -> tuple[str, list[str]]:
    """(the block for the AI, the names read)."""
    found = mentioned(text)
    if not found:
        return "", []
    blocks = []
    for t in found:
        body = _about(t).strip()[:NOTE_CHARS]
        if body:
            kind = {"character": "Character", "project": "Project", "chat": "Earlier chat"}[t["kind"]]
            blocks.append(f"[{kind} @{t['name']}]\n{body}")
    if not blocks:
        return "", []
    return ("The user named these with @ in their message. Use what's here when it helps answer:\n\n"
            + "\n\n".join(blocks)), [t["name"] for t in found]


@router.get("/api/mentions")
def get_mentions(q: str = "") -> list[dict[str, Any]]:
    return find(q[:80])


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/api/conversations/{cid}/save-note")
def save_note(cid: str, body: NoteIn) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    text = re.sub(r"[ \t]+", " ", body.text).strip()
    if conv.get("project_id") and db.get_project(conv["project_id"]):
        title = re.sub(r"\s+", " ", text)[:48] + ("…" if len(text) > 48 else "")
        db.add_note(conv["project_id"], title, text)
        return {"saved": "project", "message": "Saved to this project's notes."}
    from . import you
    mems = you.memories()
    if text.lower() not in {m["text"].lower() for m in mems}:
        mems.append({"id": db.new_id(), "text": text[:400], "created_at": time.time(), "from_chat": cid})
        db.set_setting("memories", mems[-you.MAX_MEMORIES:])
    return {"saved": "memory", "message": "Saved to what Burrow remembers about you."}


class ExplainIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    hint: str = Field("", max_length=2000)
    value: str = Field("", max_length=200)


EXPLAIN = ("You explain one setting of Burrow (a private AI app for stories, chat and pictures on the user's own PC) "
           "to someone brand new to computers. In 3 short sentences: what it does, when to turn it on or change it, "
           "and what happens with it as it is now. Plain words, no jargon, no lists, no headings.")


@router.post("/api/settings/explain")
async def explain(body: ExplainIn) -> dict[str, Any]:
    base = body.hint.strip() or f"{body.label} changes how Burrow works."
    now = f" Right now it's set to: {body.value}." if body.value else ""
    if llm.manager.status().get("state") != "ready":
        return {"text": base + now, "by": "help"}
    from .you import _ask
    try:
        text = await _ask([{"role": "system", "content": EXPLAIN},
                           {"role": "user", "content": f"Setting: {body.label}\nHelp text: {body.hint}\nNow: {body.value or 'unknown'}"}],
                          220, 0.3)
    except Exception:  # noqa: BLE001 - fall back to the help text
        text = ""
    return {"text": text or base + now, "by": "model" if text else "help"}
