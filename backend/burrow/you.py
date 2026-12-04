"""About you (v0.13.0): who you are in chats and stories, what Burrow remembers about you across chats, "Write my
line" and one-click reply buttons.

Everything here stays in Burrow's own database on your PC. Memories are only ever added when you say so (you pick
them from suggestions or type them yourself), and you can see, edit and delete every one in Settings.
"""

from __future__ import annotations

import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import context as ctxm
from . import db, llm

router = APIRouter()

MAX_PERSONAS = 12
MAX_MEMORIES = 200
MEMORY_TOKENS = 900  # most of the memory list that goes into a chat (newest first when it's longer)

DEFAULT_QUICK = [
    {"label": "Keep going", "text": "Continue the scene.", "send": True},
    {"label": "Describe it", "text": "Describe the scene around us in more detail.", "send": True},
    {"label": "Skip ahead", "text": "Skip ahead to the next important moment.", "send": True},
    {"label": "Plot twist", "text": "Surprise me with an unexpected twist.", "send": True},
]


# ---------- stored lists ----------

def personas() -> list[dict[str, Any]]:
    v = db.get_setting("personas", []) or []
    return [p for p in v if isinstance(p, dict) and p.get("id")]


def memories() -> list[dict[str, Any]]:
    v = db.get_setting("memories", []) or []
    return [m for m in v if isinstance(m, dict) and m.get("id") and m.get("text")]


def quick_replies() -> list[dict[str, Any]]:
    v = db.get_setting("quick_replies", None)
    return DEFAULT_QUICK if v is None else [q for q in v if isinstance(q, dict) and q.get("label")]


def persona_for(conv: dict[str, Any]) -> dict[str, Any] | None:
    """The persona you are in this chat: the chat's own pick, else the default one ("none" = no persona)."""
    pick = (conv.get("settings") or {}).get("persona")
    if pick == "none":
        return None
    pid = pick or db.get_setting("persona_default", "")
    return next((p for p in personas() if p["id"] == pid), None)


def memory_on(conv: dict[str, Any]) -> bool:
    if (conv.get("settings") or {}).get("incognito"):
        return False  # incognito chats never use or add memories
    v = (conv.get("settings") or {}).get("memory")
    if isinstance(v, bool):
        return v
    return bool(db.get_setting("memory_on", True))


def user_name(conv: dict[str, Any]) -> str:
    p = persona_for(conv)
    return (p or {}).get("name") or "the user"


def text_for(conv: dict[str, Any], late: list[str] | None = None) -> str:
    """The "about the user" part of the AI's instructions for this chat. With `late`, memories picked for this
    message (they change from message to message) go there instead (see context.compose_system)."""
    out = []
    p = persona_for(conv)
    if p:
        about = (p.get("about") or "").strip()
        line = f"THE USER: the person you are talking with is called {p['name']}."
        if about:
            line += f" About them: {about}"
        from . import modes
        if modes.is_story_chat(conv):
            line += f" In stories and role-play, {p['name']} is the user's character: never write {p['name']}'s " \
                    "words or actions for them unless asked."
        out.append(line)
    if memory_on(conv):
        mems = memories()
        picked, used = [], 0
        if conv.get("_query"):  # v0.28.0: more than fit → the ones that match this message, then the newest
            from . import meaning
            picked = [m["text"] for m in reversed(meaning.pick_memories(mems, conv["_query"], MEMORY_TOKENS))]
        else:
            for m in reversed(mems):  # newest first when they don't all fit
                t = ctxm.approx_tokens(m["text"]) + 2
                if used + t > MEMORY_TOKENS:
                    break
                picked.append(m["text"])
                used += t
        if picked:
            block = ("THINGS YOU REMEMBER ABOUT THE USER from earlier chats (use them naturally when they matter; "
                     "don't list them back):\n" + "\n".join(f"- {t}" for t in reversed(picked)))
            (late if late is not None and conv.get("_query") else out).append(block)
    return "\n\n".join(out)


# ---------- API ----------

class PersonaIn(BaseModel):
    id: str = Field("", max_length=64)
    name: str = Field(..., min_length=1, max_length=60)
    about: str = Field("", max_length=2000)


class AboutYouIn(BaseModel):
    personas: list[PersonaIn] | None = Field(None, max_length=MAX_PERSONAS)
    persona_default: str | None = Field(None, max_length=64)
    memory_on: bool | None = None
    quick_replies: list[dict[str, Any]] | None = Field(None, max_length=12)
    quick_on: str | None = Field(None, pattern="^(stories|all|off)$")


def _state() -> dict[str, Any]:
    return {"personas": personas(), "persona_default": db.get_setting("persona_default", "") or "",
            "memory_on": bool(db.get_setting("memory_on", True)), "memories": memories(),
            "quick_replies": quick_replies(), "quick_on": db.get_setting("quick_on", "stories")}


@router.get("/api/you")
def get_you() -> dict[str, Any]:
    return _state()


@router.put("/api/you")
def put_you(body: AboutYouIn) -> dict[str, Any]:
    if body.personas is not None:
        out = []
        for p in body.personas:
            pid = p.id if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", p.id or "") else db.new_id()
            out.append({"id": pid, "name": p.name.strip(), "about": p.about.strip()})
        db.set_setting("personas", out)
        if (db.get_setting("persona_default", "") or "") not in {p["id"] for p in out}:
            db.set_setting("persona_default", out[0]["id"] if out else "")
    if body.persona_default is not None:
        if body.persona_default and body.persona_default not in {p["id"] for p in personas()}:
            raise HTTPException(400, "That persona doesn't exist.")
        db.set_setting("persona_default", body.persona_default)
    if body.memory_on is not None:
        db.set_setting("memory_on", body.memory_on)
    if body.quick_replies is not None:
        clean = []
        for q in body.quick_replies:
            label, text = str(q.get("label") or "").strip()[:40], str(q.get("text") or "").strip()[:1000]
            if label and text:
                clean.append({"label": label, "text": text, "send": bool(q.get("send", True))})
        db.set_setting("quick_replies", clean)
    if body.quick_on is not None:
        db.set_setting("quick_on", body.quick_on)
    return _state()


class MemoryIn(BaseModel):
    texts: list[str] = Field(default_factory=list, max_length=50)
    from_chat: str = Field("", max_length=64)


@router.post("/api/you/memories")
def add_memories(body: MemoryIn) -> dict[str, Any]:
    mems = memories()
    have = {m["text"].lower() for m in mems}
    for t in body.texts:
        t = re.sub(r"\s+", " ", t).strip()[:400]
        if t and t.lower() not in have:
            mems.append({"id": db.new_id(), "text": t, "created_at": time.time(), "from_chat": body.from_chat})
            have.add(t.lower())
    db.set_setting("memories", mems[-MAX_MEMORIES:])
    return _state()


class MemoryEdit(BaseModel):
    text: str = Field(..., min_length=1, max_length=400)


@router.put("/api/you/memories/{mid}")
def edit_memory(mid: str, body: MemoryEdit) -> dict[str, Any]:
    mems = memories()
    for m in mems:
        if m["id"] == mid:
            m["text"] = body.text.strip()
    db.set_setting("memories", mems)
    return _state()


@router.delete("/api/you/memories/{mid}")
def delete_memory(mid: str) -> dict[str, Any]:
    db.set_setting("memories", [m for m in memories() if m["id"] != mid])
    return _state()


@router.delete("/api/you/memories")
def forget_all() -> dict[str, Any]:
    db.set_setting("memories", [])
    return _state()


MEMORY_SYSTEM = (
    "You read a chat and pick out lasting facts about the USER (the human) that would help in future, unrelated "
    "chats: their name, what they like and dislike, their projects, hobbies, how they like replies written, "
    "important things about their life they chose to share. Never include story events, things a story character "
    "did, passwords, money or account details, or anything already in the known list. Write each fact as one short "
    "sentence about 'the user', one per line starting with '- '. If there is nothing worth remembering, write NONE.")


def _need_model() -> None:
    if llm.manager.status()["state"] != "ready":
        raise HTTPException(409, "Load a chat model first: it reads the chat for you.")


async def _ask(messages: list[dict[str, Any]], max_tokens: int, temperature: float) -> str:
    out: list[str] = []
    params = {"temperature": temperature, "top_p": 0.95, "min_p": 0.05, "max_tokens": max_tokens,
              "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
    async for ev in llm.manager.chat_stream(messages, params):
        if ev["type"] == "content":
            out.append(ev["text"])
    return "".join(out).strip()


@router.post("/api/conversations/{cid}/memories/suggest")
async def suggest_memories(cid: str) -> dict[str, Any]:
    """Ask the loaded model what's worth remembering about you from this chat. Nothing is saved until you pick."""
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    _need_model()
    msgs = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant")][-40:]
    if not any(m["role"] == "user" for m in msgs):
        return {"suggestions": []}
    known = "\n".join(f"- {m['text']}" for m in memories()) or "(nothing yet)"
    lines = []
    for m in msgs:
        who = "USER" if m["role"] == "user" else "AI"
        lines.append(f"{who}: {m['content'][:1500]}")
    st = llm.manager.status()
    room = max((st.get("ctx") or 8192) - 1500, 1500) * 3
    transcript = "\n\n".join(lines)[-room:]
    text = await _ask([{"role": "system", "content": MEMORY_SYSTEM},
                       {"role": "user", "content": f"Already known:\n{known}\n\nChat:\n{transcript}\n\nNew facts:"}],
                      500, 0.2)
    found = [f for f in ctxm.parse_facts(text) if f.upper() != "NONE"][:8]
    have = {m["text"].lower() for m in memories()}
    return {"suggestions": [f for f in found if f.lower() not in have]}


class LineIn(BaseModel):
    hint: str = Field("", max_length=500)


@router.post("/api/conversations/{cid}/write-my-line")
async def write_my_line(cid: str, body: LineIn) -> dict[str, Any]:
    """Write your next message for you (it goes into the message box; you can change it before sending)."""
    from .main import _gen, build_prompt  # the same instructions and history a normal reply gets

    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    _need_model()
    history = db.list_messages(cid)
    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    done, recent, _ = ctxm.split_history(conv, history)
    system = ctxm.compose_system(conv, project, conv.get("summary", "") if done else "", recent)
    st = llm.manager.status()
    ctx = st.get("ctx") or 8192
    msgs = build_prompt(conv, ctxm.label_turns(conv, recent), ctx, 900, system)
    me = user_name(conv)
    ask = (f"[Out of character: write the user's next message for them, as {me if me != 'the user' else 'the user'}, "
           "in their own voice and style, first person, one to three sentences (dialogue and/or action). Move the "
           "scene forward. Reply with only the message itself, no quotes around it, no name in front.]")
    if body.hint.strip():
        ask = ask[:-1] + f" It should: {body.hint.strip()}]"
    if msgs and msgs[-1]["role"] == "user":
        msgs.append({"role": "assistant", "content": "(waiting for the user)"})
    msgs.append({"role": "user", "content": ask})
    gen = _gen(conv)
    text = await _ask(msgs, 300, float(gen.get("temperature") or 0.8))
    text = re.sub(r"^\s*(\*\*)?" + re.escape(me) + r"(\*\*)?\s*:\s*", "", text) if me != "the user" else text
    text = text.strip().strip('"').strip()
    if not text:
        raise HTTPException(502, "The chat model didn't write anything. Try again.")
    return {"text": text}
