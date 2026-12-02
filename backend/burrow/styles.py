"""Reply styles and your profile (v0.22.0), like Claude's "Styles" and "Personal preferences".

A style changes how replies are written (short, explanatory, formal, or your own), not what they say. Each chat can
pick one in the "+" menu; new chats use the default. Your profile (what to call you is already in About you; this adds
what you do and how you like answers) goes into every chat's instructions.

Incognito chats are kept out of the chat list, search and the Artifacts page, never use or add memories, and are
deleted when you leave them (and at the latest when Burrow starts again)."""
from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db

router = APIRouter()

BUILTIN: list[dict[str, str]] = [
    {"id": "normal", "name": "Normal", "blurb": "The usual replies", "text": ""},
    {"id": "concise", "name": "Concise", "blurb": "Shorter, straight to the point",
     "text": "Keep replies short and direct: answer first, skip warm-ups, recaps and filler. Use a list only when it "
             "really helps. In stories, keep scenes tight and move the action on."},
    {"id": "explanatory", "name": "Explanatory", "blurb": "Teaches step by step, for learning",
     "text": "Explain like a patient teacher for someone new to the topic: plain words, one idea at a time, a small "
             "example for each step, and say why, not just what. Define any jargon the first time you use it."},
    {"id": "formal", "name": "Formal", "blurb": "Clear, polished and professional",
     "text": "Write in a clear, polished, professional tone: full sentences, well organised, no slang, jokes or emoji."},
]
MAX_CUSTOM = 20


def custom() -> list[dict[str, Any]]:
    v = db.get_setting("reply_styles", []) or []
    return [s for s in v if isinstance(s, dict) and s.get("id") and s.get("name")]


def all_styles() -> list[dict[str, Any]]:
    return [*BUILTIN, *({**s, "custom": True} for s in custom())]


def default_style() -> str:
    return str(db.get_setting("default_style", "normal") or "normal")


def style_for(conv: dict[str, Any]) -> dict[str, Any] | None:
    sid = (conv.get("settings") or {}).get("style") or default_style()
    return next((s for s in all_styles() if s["id"] == sid), None)


def text_for(conv: dict[str, Any]) -> str:
    """The style and profile part of the AI's instructions for this chat."""
    out = []
    prefs = str(db.get_setting("profile_prefs", "") or "").strip()
    work = str(db.get_setting("profile_work", "") or "").strip()
    if work:
        out.append(f"ABOUT THE USER'S WORK OR INTERESTS: {work}")
    if prefs:
        out.append(f"THE USER'S PREFERENCES FOR REPLIES (follow them unless the chat asks otherwise): {prefs}")
    s = style_for(conv)
    if s and (s.get("text") or s.get("sample")):
        line = f"REPLY STYLE ({s['name']}): {(s.get('text') or '').strip()}".rstrip()
        sample = (s.get("sample") or "").strip()
        if sample:
            line += "\nMatch the voice, rhythm and word choice of this writing sample (not its topic):\n" + sample[:3000]
        out.append(line)
    return "\n\n".join(out)


def incognito(conv: dict[str, Any] | None) -> bool:
    return bool(((conv or {}).get("settings") or {}).get("incognito"))


def clear_incognito() -> int:
    """Delete incognito chats left over (Burrow was closed while one was open)."""
    gone = 0
    for c in db.list_conversations(include_incognito=True):
        if incognito(c):
            db.delete_conversation(c["id"])
            gone += 1
    return gone


# ---------- API ----------

class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    text: str = Field(default="", max_length=2000)
    sample: str = Field(default="", max_length=6000)


class StylesPut(BaseModel):
    default: str | None = None


class ProfileIn(BaseModel):
    work: str | None = Field(default=None, max_length=600)
    prefs: str | None = Field(default=None, max_length=2000)


def _out() -> dict[str, Any]:
    return {"styles": all_styles(), "default": default_style()}


@router.get("/api/styles")
def get_styles() -> dict[str, Any]:
    return _out()


@router.put("/api/styles")
def put_styles(p: StylesPut) -> dict[str, Any]:
    if p.default is not None:
        if not any(s["id"] == p.default for s in all_styles()):
            raise HTTPException(404, "No such style")
        db.set_setting("default_style", p.default)
    return _out()


def _clean(s: StyleIn) -> dict[str, str]:
    if not s.text.strip() and not s.sample.strip():
        raise HTTPException(400, "Describe the style, or paste a sample of writing to copy.")
    return {"name": re.sub(r"\s+", " ", s.name).strip(), "text": s.text.strip(), "sample": s.sample.strip()}


@router.post("/api/styles")
def add_style(s: StyleIn) -> dict[str, Any]:
    cur = custom()
    if len(cur) >= MAX_CUSTOM:
        raise HTTPException(400, f"You can keep up to {MAX_CUSTOM} styles of your own.")
    new = {"id": "s_" + uuid.uuid4().hex[:10], **_clean(s)}
    db.set_setting("reply_styles", [*cur, new])
    return {**_out(), "made": new["id"]}


@router.put("/api/styles/{sid}")
def edit_style(sid: str, s: StyleIn) -> dict[str, Any]:
    cur = custom()
    if not any(x["id"] == sid for x in cur):
        raise HTTPException(404, "No such style")
    db.set_setting("reply_styles", [{**x, **_clean(s)} if x["id"] == sid else x for x in cur])
    return _out()


@router.delete("/api/styles/{sid}")
def delete_style(sid: str) -> dict[str, Any]:
    db.set_setting("reply_styles", [x for x in custom() if x["id"] != sid])
    if default_style() == sid:
        db.set_setting("default_style", "normal")
    return _out()


@router.get("/api/profile")
def get_profile() -> dict[str, str]:
    return {"work": str(db.get_setting("profile_work", "") or ""), "prefs": str(db.get_setting("profile_prefs", "") or "")}


@router.put("/api/profile")
def put_profile(p: ProfileIn) -> dict[str, str]:
    if p.work is not None:
        db.set_setting("profile_work", p.work.strip())
    if p.prefs is not None:
        db.set_setting("profile_prefs", p.prefs.strip())
    return get_profile()
