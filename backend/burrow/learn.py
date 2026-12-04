"""v0.46.0 Burrow learns by itself: memory that fills itself, skills it writes itself, project goals.

- Memory fills itself: every few of your messages in an ordinary chat (not stories, not incognito, not with memory
  off) the small helper model (or the big one when there's no helper) picks out lasting facts about you and saves
  them to your memory. Each one shows in "What Burrow did by itself" with an Undo.
- Skills it writes itself: when you correct the AI the same way twice ("shorter please", "don't use lists"), it
  offers to save that as a skill in your Inbox. Nothing is saved until you say yes.
- Project goals: a project can have a goal. After chats in it, Burrow notes the progress and the next step, and the
  project page shows a "Do it" button that hands the next step to big-goal mode.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import autolog, db, inbox

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS project_goals (
    project_id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    progress TEXT NOT NULL DEFAULT '',
    next_step TEXT NOT NULL DEFAULT '',
    replies INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);
"""
_ready = False
EVERY = 4  # look for facts every 4 of your messages
GOAL_EVERY = 3  # update a project goal every 3 replies
_tasks: set[asyncio.Task[Any]] = set()

FACTS_PROMPT = """Below are recent messages the user wrote. List lasting facts about the user worth remembering in
future chats: their name, job, likes, dislikes, people and pets, ongoing projects, how they want answers. One fact per
line, starting with "- ", written about "the user" in plain words. Skip passing details, questions and anything about
stories or made-up characters. If there is nothing worth remembering, reply with NONE."""

GOAL_PROMPT = """A project has this goal: {goal}
Known progress so far: {progress}
Below is the latest chat in the project. Reply with JSON only: {{"progress": "one or two sentences on how far the goal
has come", "next_step": "the single next thing to do, as a short instruction"}}"""

CORRECTION = re.compile(
    r"^\s*(no[,.! ]|nope|don'?t |do not |stop |please don'?t|never |always |i said|i told you|not like that|too long|"
    r"too short|shorter|longer|less |more |use |without )", re.I)


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


def _bg(coro: Any) -> None:
    try:
        t = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        coro.close()
        return
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def _ask(system: str, user: str, max_tokens: int = 300) -> str:
    from . import helper, llm  # late import
    got: list[str] = []
    async for ev in helper.quick(llm.manager.chat_stream)([{"role": "system", "content": system},
                                                         {"role": "user", "content": user[:6000]}],
                                                        {"think": False, "max_tokens": max_tokens, "temperature": 0.2}):
        if ev.get("type") == "content":
            got.append(ev["text"])
    return "".join(got).strip()


def _story(conv: dict[str, Any]) -> bool:
    return bool(conv.get("character_id") or (conv.get("settings") or {}).get("story"))


# ---------------- memory that fills itself ----------------

def memory_auto_on() -> bool:
    return bool(db.get_setting("auto_memory", True))


def _user_texts(cid: str, n: int) -> list[str]:
    msgs = [m for m in db.list_messages(cid) if m["role"] == "user"]
    return [m["content"] for m in msgs[-n:]]


def parse_facts(text: str) -> list[str]:
    if not text or text.strip().upper().startswith("NONE"):
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(("-", "*", "•")):
            continue
        f = line.lstrip("-*• ").strip()
        if 8 <= len(f) <= 300 and not f.upper().startswith("NONE"):
            out.append(f)
    return out[:5]


async def fill_memory(conv: dict[str, Any]) -> list[str]:
    from . import you  # late import
    msgs = _user_texts(conv["id"], EVERY)
    if not msgs:
        return []
    facts = parse_facts(await _ask(FACTS_PROMPT, "\n\n".join(f"- {m[:800]}" for m in msgs)))
    saved = []
    for f in facts:
        before = {m["id"] for m in you.memories()}
        you.add_memories(you.MemoryIn(texts=[f], from_chat=conv["id"]))
        new = [m for m in you.memories() if m["id"] not in before]
        if new:
            saved.append(f)
            autolog.record("memory_notes", f"Remembered: {f}", {"kind": "memory_note", "id": new[0]["id"]})
    return saved


# ---------------- skills it writes itself ----------------

def _words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z']{3,}", t.lower()) if w not in {"the", "and", "you", "please", "that", "this"}}


def is_correction(text: str) -> bool:
    return bool(CORRECTION.match(text)) and len(text) <= 300


def note_correction(text: str) -> dict[str, Any] | None:
    """Keep recent corrections; when two are alike, offer a skill (once per kind of correction)."""
    if not is_correction(text):
        return None
    seen: list[dict[str, Any]] = db.get_setting("corrections", []) or []
    w = _words(text)
    match = None
    for c in seen:
        cw = set(c["words"])
        if w and cw and len(w & cw) / max(1, min(len(w), len(cw))) >= 0.5 and not c.get("offered"):
            match = c
            break
    if match:
        match["offered"] = True
        db.set_setting("corrections", seen[-30:])
        rule = text.strip().rstrip(".!") + "."
        item = inbox.add("suggestion", "Save this as a skill?",
                         f"You told the AI this more than once:\n\n“{match['text']}”\n“{text.strip()}”\n\n"
                         f"Saving it as a skill means it follows this in every chat without being told.",
                         ref={"handler": "learn_skill", "rule": rule[:400], "name": _skill_name(text)})
        return item
    seen.append({"text": text.strip()[:300], "words": sorted(w), "at": time.time()})
    db.set_setting("corrections", seen[-30:])
    return None


def _skill_name(text: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z']+", text)][:5]
    return (" ".join(words).capitalize() or "My preference")[:40]


def _on_skill(item: dict[str, Any], text: str) -> str:
    if not inbox.yes(text):
        return "Not saved."
    from . import skills  # late import
    ref = item["ref"]
    skills._add({"name": ref.get("name") or "My preference", "when": "write answer reply chat explain story tell help " + ref.get("rule", "")[:300],
                 "text": ref.get("rule", "")})
    autolog.record("agent", f"Saved a skill from your corrections: {ref.get('name')}")
    return "Saved as a skill (Settings, Skills)."


inbox.on_answer("learn_skill", _on_skill)


# ---------------- project goals ----------------

def get_goal(pid: str) -> dict[str, Any] | None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM project_goals WHERE project_id = ?", (pid,)).fetchone()
    return dict(r) if r else None


def set_goal(pid: str, goal: str) -> dict[str, Any]:
    _db()
    goal = goal.strip()[:600]
    with db.tx() as conn:
        if not goal:
            conn.execute("DELETE FROM project_goals WHERE project_id = ?", (pid,))
            return {}
        conn.execute("INSERT INTO project_goals (project_id, goal, updated_at) VALUES (?, ?, ?) "
                     "ON CONFLICT(project_id) DO UPDATE SET goal = excluded.goal, updated_at = excluded.updated_at",
                     (pid, goal, time.time()))
    return get_goal(pid) or {}


def _json(text: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
        return d if isinstance(d, dict) else {}
    except json.JSONDecodeError:
        return {}


async def update_goal(pid: str, cid: str) -> dict[str, Any] | None:
    g = get_goal(pid)
    if not g:
        return None
    msgs = db.list_messages(cid)[-8:]
    chat = "\n".join(f"{m['role']}: {m['content'][:600]}" for m in msgs)
    d = _json(await _ask(GOAL_PROMPT.format(goal=g["goal"], progress=g["progress"] or "nothing yet"), chat, 200))
    if not d:
        return g
    with db.tx() as conn:
        conn.execute("UPDATE project_goals SET progress = ?, next_step = ?, updated_at = ? WHERE project_id = ?",
                     (str(d.get("progress") or g["progress"])[:600], str(d.get("next_step") or g["next_step"])[:300],
                      time.time(), pid))
    return get_goal(pid)


# ---------------- after each reply ----------------

def after_reply(conv: dict[str, Any], user_text: str = "") -> None:
    """Called after every finished reply. Cheap: any model work runs in the background."""
    if not conv or (conv.get("settings") or {}).get("incognito"):
        return
    from . import you  # late import
    if user_text and not _story(conv):
        try:
            note_correction(user_text)
        except Exception:  # noqa: BLE001
            pass
    if memory_auto_on() and you.memory_on(conv) and not _story(conv):
        n = sum(1 for m in db.list_messages(conv["id"]) if m["role"] == "user")
        if n and n % EVERY == 0:
            _bg(_safe(fill_memory(conv)))
    pid = conv.get("project_id")
    if pid and get_goal(pid):
        with db.tx() as conn:
            conn.execute("UPDATE project_goals SET replies = replies + 1 WHERE project_id = ?", (pid,))
        if (get_goal(pid) or {}).get("replies", 0) % GOAL_EVERY == 0:
            _bg(_safe(update_goal(pid, conv["id"])))


async def _safe(coro: Any) -> Any:
    try:
        return await coro
    except Exception:  # noqa: BLE001  (learning never gets in the way of chatting)
        return None


# ---------------- API ----------------

class GoalIn(BaseModel):
    goal: str = Field("", max_length=600)


@router.get("/api/projects/{pid}/goal")
def read_goal(pid: str) -> dict[str, Any]:
    return get_goal(pid) or {}


@router.put("/api/projects/{pid}/goal")
def write_goal(pid: str, body: GoalIn) -> dict[str, Any]:
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    return set_goal(pid, body.goal)


@router.post("/api/projects/{pid}/goal/do")
def do_next(pid: str) -> dict[str, Any]:
    g = get_goal(pid)
    if not g or not g["next_step"]:
        raise HTTPException(400, "There's no next step yet. Chat in the project first.")
    from . import goals  # late import
    conv = db.create_conversation(g["next_step"][:60], None, "")
    db.update_conversation(conv["id"], {"project_id": pid})
    return goals.create(f"{g['next_step']}\n\n(This is a step toward the project goal: {g['goal']})", conv["id"])
