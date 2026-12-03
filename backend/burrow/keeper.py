"""Story keeper: a sheet per story chat that keeps itself up to date while the story goes on.

For each person: what they're wearing now, their condition (hurt, tired, where they are) and how they feel about the
others, plus a short list of what has happened. The sheet goes into what the AI reads before every reply, so long
stories don't forget details, and the AI writes the current outfit into its picture tags.

Updating it is a small job: the helper model on the processor does it when one is picked (never touches the graphics
card). Without a helper, the chat model does it, but only when nothing else is waiting (no reply being written, no
pictures being made), so it never slows the story down or makes the picture engine swap back.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import context as ctxm
from . import db

router = APIRouter()

KEY = "keeper"
EVERY = 2  # update after this many new AI replies
# Without a helper model the chat model does it, and the engine then has to read the whole story again for the next
# reply (it keeps one conversation in memory). Every 6 replies keeps that rare (v0.36.1).
EVERY_MAIN = 6
MAX_PEOPLE = 12
MAX_EVENTS = 30
EVENTS_IN_PROMPT = 8
FIELDS = ("wearing", "condition", "feelings")

SYSTEM = (
    "You keep a short record of where a story stands right now. You get the current record and the newest part of "
    "the story. Write the whole updated record in exactly this format, nothing else:\n"
    "PEOPLE\n- Name | wearing: what they wear now | condition: injuries, tiredness, where they are | feelings: how "
    "they feel about the others\n"
    "EVENTS\n- one line for each NEW important thing that happened in the newest part (none if nothing happened)\n"
    "Keep people from the old record unless they are gone for good. Change a field only when the story changed it. "
    "Keep every field short (a few words). It is the user's private fiction: record what is there without judging "
    "or softening it."
)

_locks: dict[str, asyncio.Lock] = {}


def sheet(conv: dict[str, Any]) -> dict[str, Any]:
    s = (conv.get("settings") or {}).get(KEY) or {}
    return {"on": s.get("on"), "people": list(s.get("people") or []), "events": list(s.get("events") or []),
            "upto": s.get("upto", ""), "updated_at": s.get("updated_at", 0)}


def is_story(conv: dict[str, Any]) -> bool:
    return bool(conv.get("character_id") or conv.get("project_id") or ((conv.get("settings") or {}).get("group") or [])
                or conv.get("kind") in ("story", "roleplay"))


def enabled(conv: dict[str, Any]) -> bool:
    """On by default for story chats; a chat's own switch wins."""
    if (conv.get("settings") or {}).get("incognito"):
        return False
    on = sheet(conv)["on"]
    if isinstance(on, bool):
        return on
    return is_story(conv) and bool(db.get_setting("story_keeper", True))


def text_for(conv: dict[str, Any]) -> str:
    if not enabled(conv):
        return ""
    s = sheet(conv)
    if not s["people"] and not s["events"]:
        return ""
    lines = ["STORY KEEPER: where things stand right now. Stay consistent with it (clothes, injuries, feelings) unless "
             "the story changes them; in picture tags, draw people in what they are wearing now."]
    for p in s["people"]:
        bits = [f"{f}: {p[f]}" for f in FIELDS if p.get(f)]
        lines.append(f"- {p['name']}" + (" (" + "; ".join(bits) + ")" if bits else ""))
    if s["events"]:
        lines.append("What has happened lately:")
        lines += [f"- {e}" for e in s["events"][-EVENTS_IN_PROMPT:]]
    return "\n".join(lines)[:2400]


def parse(text: str) -> tuple[list[dict[str, str]], list[str]]:
    people: list[dict[str, str]] = []
    events: list[str] = []
    part = ""
    for raw in text.splitlines():
        line = raw.strip().strip("*").strip()
        head = line.rstrip(":").upper()
        if head in ("PEOPLE", "EVENTS"):
            part = head
            continue
        if not line.startswith(("-", "•", "*")):
            continue
        item = line.lstrip("-•* ").strip()
        if not item or item.lower().rstrip(".") in ("none", "nothing", "nothing new"):
            continue
        if part == "PEOPLE":
            bits = [b.strip() for b in item.split("|")]
            name = bits[0].strip(" :")[:60]
            if not name:
                continue
            p = {"name": name}
            for b in bits[1:]:
                k, _, v = b.partition(":")
                k = k.strip().lower()
                if k in FIELDS and v.strip() and v.strip().lower() not in ("-", "unknown", "n/a"):
                    p[k] = v.strip()[:160]
            people.append(p)
        elif part == "EVENTS":
            events.append(item[:240])
    return people[:MAX_PEOPLE], events


def merge(old: dict[str, Any], people: list[dict[str, str]], events: list[str]) -> dict[str, Any]:
    by = {p["name"].lower(): dict(p) for p in old["people"]}
    order = [p["name"].lower() for p in old["people"]]
    for p in people:
        k = p["name"].lower()
        if k in by:
            by[k].update({f: p[f] for f in FIELDS if p.get(f)})
        else:
            by[k] = p
            order.append(k)
    ev = list(old["events"])
    for e in events:
        if e not in ev:
            ev.append(e)
    return {**old, "people": [by[k] for k in order][-MAX_PEOPLE:], "events": ev[-MAX_EVENTS:]}


def _save(cid: str, s: dict[str, Any]) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    settings = dict(conv.get("settings") or {})
    settings[KEY] = {k: s.get(k) for k in ("on", "people", "events", "upto", "updated_at")}
    db.update_conversation(cid, {"settings": settings})
    return sheet({"settings": settings})


def _new_messages(cid: str, upto: str) -> list[dict[str, Any]]:
    msgs = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant") and m["content"].strip()]
    if upto:
        idx = next((i for i, m in enumerate(msgs) if m["id"] == upto), None)
        msgs = msgs[idx + 1:] if idx is not None else msgs
    return msgs


StreamFn = Callable[[list[dict[str, Any]], dict[str, Any]], AsyncIterator[dict[str, Any]]]


async def update(cid: str, stream: StreamFn, *, budget: int = 2600) -> dict[str, Any]:
    """Read the story since the last update and fold it into the sheet. Raises RuntimeError on an empty answer."""
    lock = _locks.setdefault(cid, asyncio.Lock())
    async with lock:
        conv = db.get_conversation(cid)
        if not conv:
            raise HTTPException(404, "Conversation not found")
        s = sheet(conv)
        msgs = _new_messages(cid, s["upto"])
        if not msgs:
            return s
        last_id = msgs[-1]["id"]
        # the newest part only, cut from the front to fit a small model's memory
        c = db.get_character(conv["character_id"]) if conv.get("character_id") else None
        ai = c["name"] if c else "Narrator"
        text = ctxm._transcript(msgs, ai)
        if ctxm.approx_tokens(text) > budget:
            text = "…" + text[-budget * 3:]
        old = "\n".join(["PEOPLE"] + [f"- {p['name']} | " + " | ".join(f"{f}: {p.get(f, '')}" for f in FIELDS)
                                      for p in s["people"]] + ["EVENTS (already recorded)"]
                        + [f"- {e}" for e in s["events"][-EVENTS_IN_PROMPT:]])
        prompt = f"Current record:\n{old}\n\nNewest part of the story:\n{text}\n\nWrite the updated record."
        got: list[str] = []
        params = {"think": False, "temperature": 0.2, "max_tokens": 700,
                  "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
        async for ev in stream([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], params):
            if ev.get("type") == "content":
                got.append(ev["text"])
        people, events = parse("".join(got))
        if not people and not events:
            raise RuntimeError("The model didn't write a story record. Try again, or pick a bigger helper model.")
        new = merge(s, people, events)
        new.update(upto=last_id, updated_at=time.time())
        return _save(cid, new)


def due(conv: dict[str, Any], every: int = EVERY) -> bool:
    if not enabled(conv):
        return False
    s = sheet(conv)
    return sum(1 for m in _new_messages(conv["id"], s["upto"]) if m["role"] == "assistant") >= every


async def after_reply(cid: str, main_stream: StreamFn) -> None:
    """Called once a reply is saved. Quietly does nothing when it isn't time yet or something else needs the model."""
    from . import busy, helper
    conv = db.get_conversation(cid)
    if not conv or not due(conv):
        return
    if not await helper.helper.ensure():
        if not due(conv, EVERY_MAIN):
            return
        await asyncio.sleep(4)  # let a picture job start first, so we can see it
        if busy.reasons(with_downloads=False):
            return  # the chat model is needed elsewhere: catch up next time
    try:
        await update(cid, helper.quick(main_stream))
    except Exception:  # noqa: BLE001 - a background tidy-up never bothers the story
        return


class SheetIn(BaseModel):
    on: bool | None = None
    people: list[dict[str, str]] | None = None
    events: list[str] | None = None


@router.get("/api/conversations/{cid}/keeper")
def get_keeper(cid: str) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return {**sheet(conv), "enabled": enabled(conv), "story": is_story(conv)}


@router.put("/api/conversations/{cid}/keeper")
def put_keeper(cid: str, body: SheetIn) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    s = sheet(conv)
    if body.on is not None:
        s["on"] = body.on
    if body.people is not None:
        s["people"] = [{"name": str(p.get("name", "")).strip()[:60], **{f: str(p.get(f, "")).strip()[:160] for f in FIELDS}}
                       for p in body.people if str(p.get("name", "")).strip()][:MAX_PEOPLE]
    if body.events is not None:
        s["events"] = [str(e).strip()[:240] for e in body.events if str(e).strip()][-MAX_EVENTS:]
    _save(cid, s)
    return get_keeper(cid)


@router.post("/api/conversations/{cid}/keeper/update")
async def update_now(cid: str) -> dict[str, Any]:
    from . import helper, llm
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    if not helper.picked_id() and llm.manager.state != "ready":
        raise HTTPException(409, "Pick a chat model first (the button next to Send): it reads the story for you.")
    try:
        await update(cid, helper.quick(llm.manager.chat_stream))
    except RuntimeError as e:
        raise HTTPException(502, str(e)) from e
    return get_keeper(cid)
