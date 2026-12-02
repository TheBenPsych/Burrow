"""Skills (v0.24.0), like Claude's: small instruction packs the AI picks up by itself when a message needs them.

A skill has a name, a "use it when" line and instructions. Before each reply Burrow compares your message with every
switched-on skill's name and "use it when" words (a quick word check, no extra model call) and adds the best one or
two to the AI's instructions. The reply shows which skill was used. You can also call one by name: "/skill-name".

Skills can be shared as SKILL.md files (the same layout Claude uses: a small header with name and description, then
the instructions)."""
from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db

router = APIRouter()
MAX_SKILLS = 60
MAX_USED = 2

STARTERS: list[dict[str, Any]] = [
    {"id": "k_mcmod", "name": "Minecraft mod helper", "enabled": True,
     "when": "Minecraft mod modding Fabric Forge NeoForge Java block item entity recipe mixin gradle",
     "text": "When helping with Minecraft mods: ask which loader (Fabric, Forge or NeoForge) and Minecraft version if it "
             "isn't clear. Give complete files with their full path (src/main/java/..., src/main/resources/...), not "
             "fragments. Mention the registry, the lang file and the model/texture JSON a new block or item needs. "
             "Explain how to test it: run the gradle task runClient and where to find the item in creative."},
    {"id": "k_outline", "name": "Story outline", "enabled": True,
     "when": "outline plot plan story chapters arc structure beats acts novel",
     "text": "When planning a story: give a one-line premise, the main characters with one want and one fear each, then "
             "the story in numbered beats (setup, turning point, midpoint, crisis, climax, ending). Keep each beat to "
             "two sentences, and end with three questions that would make the story stronger."},
    {"id": "k_sheet", "name": "Character sheet", "enabled": True,
     "when": "character sheet profile backstory personality appearance design OC original character",
     "text": "When making a character: use these headings: Name, Age, Look (hair, eyes, build, clothes), Personality "
             "(3 traits), Voice (how they talk, one sample line), Backstory (short), Wants, Secret. Keep looks concrete "
             "so pictures can match them."},
    {"id": "k_explain", "name": "Explain simply", "enabled": True,
     "when": "explain beginner new to learn understand how does what is basics simple terms",
     "text": "When explaining something to a beginner: start with a one-sentence answer, then a simple everyday "
             "comparison, then numbered steps. Define each technical word the first time. End with what to try next."},
]

_STOP = set("""a an and are as at be but by can do does for from have how i if in into is it its me my of on or our so
that the their them then there these they this to too us use used using was we what when where which who why will with
you your about just like make made want need help please some any all more most very""".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9+#-]{2,}", (text or "").lower()) if w not in _STOP}


def all_skills() -> list[dict[str, Any]]:
    v = db.get_setting("skills", None)
    if v is None:
        return [dict(s) for s in STARTERS]
    return [s for s in v if isinstance(s, dict) and s.get("id") and s.get("name")]


def _save(items: list[dict[str, Any]]) -> None:
    db.set_setting("skills", items)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def pick(text: str, conv: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The skills that fit this message, best first (at most two)."""
    if ((conv or {}).get("settings") or {}).get("skills") is False:
        return []
    t = (text or "").strip()
    if not t:
        return []
    on = [s for s in all_skills() if s.get("enabled", True) and (s.get("text") or "").strip()]
    called = {m.lower() for m in re.findall(r"(?:^|\s)/([a-z0-9][a-z0-9-]*)", t, re.I)}
    if called:
        hit = [s for s in on if slug(s["name"]) in called]
        if hit:
            return hit[:MAX_USED]
    c = conv or {}
    if c.get("character_id") or c.get("project_id") or (c.get("settings") or {}).get("group"):
        return []  # stories and role-play: only skills you call by name, so a scene never turns into a worksheet
    msg = _words(t)
    scored = []
    for s in on:
        name_words = _words(s["name"])
        score = len(msg & _words(s.get("when", ""))) + 2 * len(msg & name_words)
        if name_words and name_words <= msg:
            score += 3
        if score >= 2:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:MAX_USED]]


def block(skills: list[dict[str, Any]]) -> str:
    if not skills:
        return ""
    return "\n\n".join(f"SKILL ({s['name']}): follow these instructions for this reply.\n{s['text'].strip()}" for s in skills)


# ---------- SKILL.md files ----------

def to_md(s: dict[str, Any]) -> str:
    desc = re.sub(r"\s+", " ", s.get("when", "")).strip().replace('"', "'")
    return f"---\nname: {slug(s['name'])}\ndescription: \"{desc}\"\ntitle: {s['name']}\n---\n\n{s.get('text', '').strip()}\n"


def from_md(md: str) -> dict[str, str]:
    m = re.match(r"\s*---\s*\n(.*?)\n---\s*\n?(.*)", md, re.S)
    head, body = (m.group(1), m.group(2)) if m else ("", md)
    meta: dict[str, str] = {}
    for line in head.splitlines():
        k, _, v = line.partition(":")
        if v:
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    name = meta.get("title") or meta.get("name", "").replace("-", " ").strip().capitalize() or "Imported skill"
    text = body.strip()
    if not text:
        raise HTTPException(400, "That file has no instructions under its header.")
    return {"name": name[:60], "when": meta.get("description", "")[:600], "text": text[:8000]}


# ---------- API ----------

class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    when: str = Field(default="", max_length=600)
    text: str = Field(min_length=1, max_length=8000)
    enabled: bool = True


class SkillPatch(BaseModel):
    enabled: bool | None = None


class SkillFile(BaseModel):
    md: str = Field(min_length=1, max_length=20000)


@router.get("/api/skills")
def list_skills() -> list[dict[str, Any]]:
    return all_skills()


def _add(data: dict[str, Any]) -> list[dict[str, Any]]:
    cur = all_skills()
    if len(cur) >= MAX_SKILLS:
        raise HTTPException(400, f"You can keep up to {MAX_SKILLS} skills.")
    _save([*cur, {"id": "k_" + uuid.uuid4().hex[:10], "enabled": True, **data}])
    return all_skills()


@router.post("/api/skills")
def add_skill(s: SkillIn) -> list[dict[str, Any]]:
    return _add(s.model_dump())


@router.post("/api/skills/import")
def import_skill(f: SkillFile) -> list[dict[str, Any]]:
    return _add(from_md(f.md))


@router.put("/api/skills/{sid}")
def edit_skill(sid: str, s: SkillIn) -> list[dict[str, Any]]:
    cur = all_skills()
    if not any(x["id"] == sid for x in cur):
        raise HTTPException(404, "No such skill")
    _save([{**x, **s.model_dump()} if x["id"] == sid else x for x in cur])
    return all_skills()


@router.patch("/api/skills/{sid}")
def patch_skill(sid: str, p: SkillPatch) -> list[dict[str, Any]]:
    cur = all_skills()
    if not any(x["id"] == sid for x in cur):
        raise HTTPException(404, "No such skill")
    if p.enabled is not None:
        _save([{**x, "enabled": p.enabled} if x["id"] == sid else x for x in cur])
    return all_skills()


@router.delete("/api/skills/{sid}")
def delete_skill(sid: str) -> list[dict[str, Any]]:
    _save([x for x in all_skills() if x["id"] != sid])
    return all_skills()


@router.get("/api/skills/{sid}/md")
def skill_md(sid: str) -> dict[str, str]:
    s = next((x for x in all_skills() if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "No such skill")
    return {"name": slug(s["name"]) + ".md", "md": to_md(s)}
