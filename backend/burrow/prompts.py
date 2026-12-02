"""Prompt library (v0.30.0): messages you use often, saved once and dropped into any chat from the + menu.

A prompt can have blanks in curly brackets, like {topic}: when you pick it, the first blank is selected so you can
type over it."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db

router = APIRouter()
MAX_PROMPTS = 200

STARTERS: list[dict[str, str]] = [
    {"id": "p_explain", "title": "Explain like I'm new", "text": "Explain {topic} to me like I'm brand new to it. Start simple, use an everyday comparison, then give me numbered steps."},
    {"id": "p_improve", "title": "Improve my writing", "text": "Make this clearer and smoother, but keep my voice. Show the new version, then list the main changes.\n\n{paste your text}"},
    {"id": "p_summary", "title": "Summarize", "text": "Summarize this in five bullet points, then one sentence on what matters most:\n\n{paste the text}"},
    {"id": "p_story", "title": "Story starter", "text": "Start a story about {idea}. Write the first scene in about 400 words and end on a hook."},
    {"id": "p_plan", "title": "Make a plan", "text": "Help me plan {goal}. Ask me up to three questions first if you need to, then give me a step-by-step plan."},
]


def all_prompts() -> list[dict[str, Any]]:
    v = db.get_setting("prompts", None)
    if v is None:
        return [dict(p) for p in STARTERS]
    return [p for p in v if isinstance(p, dict) and p.get("id") and p.get("text")]


class PromptIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=8000)


@router.get("/api/prompts")
def list_prompts() -> list[dict[str, Any]]:
    return all_prompts()


@router.post("/api/prompts")
def add_prompt(p: PromptIn) -> list[dict[str, Any]]:
    cur = all_prompts()
    if len(cur) >= MAX_PROMPTS:
        raise HTTPException(400, f"You can keep up to {MAX_PROMPTS} prompts.")
    db.set_setting("prompts", [{"id": "p_" + uuid.uuid4().hex[:10], **p.model_dump()}, *cur])
    return all_prompts()


@router.put("/api/prompts/{pid}")
def edit_prompt(pid: str, p: PromptIn) -> list[dict[str, Any]]:
    cur = all_prompts()
    if not any(x["id"] == pid for x in cur):
        raise HTTPException(404, "No such prompt")
    db.set_setting("prompts", [{**x, **p.model_dump()} if x["id"] == pid else x for x in cur])
    return all_prompts()


@router.delete("/api/prompts/{pid}")
def delete_prompt(pid: str) -> list[dict[str, Any]]:
    db.set_setting("prompts", [x for x in all_prompts() if x["id"] != pid])
    return all_prompts()
