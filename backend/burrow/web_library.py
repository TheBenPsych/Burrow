"""Characters and projects routes. Moved out of main.py in v0.98.0 (batch 20, 10) so each part is easier to change safely.
main.py includes this router before the web UI's catch-all page."""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import mimetypes
import os
import random
import re
import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import artifacts, civitai, comfy, config, db, downloads, faces, families, fit, gpu, hf, images, jobswitch, llm
from . import pngmeta, pose, recommend, safetensors_info, storage, tagger, updater, warm
from . import archs, desktop, host, lineage, startup
from . import bestmodel, looktune, resume, toolfix, usuals
from . import attachments, autoupdate, calc, chatfirst, helpful, coder, coding, compare, connectors, docmake, helper, importer, meaning, miniapp, modes, prompts, quickopen, skills, styles, openai_api, sampling, tls, video, websearch, writing, you
from . import browse, crashlog, designer, folder, gameart, gameart_more, mctest, sharepack, storypack
from . import backup, backupfolder, colorize, comic, editor, engine_jobs, keeper, music, novel, talk, figure, story_clips, storymap, voice_plus, guard, busy, cards, lettering, cleanup, diag, image_tools, known, lock, phone, pictures, story, training, upkeep, voice
from . import autolog, autopilot, catalog, doctor, fixit, safeupdate, selfheal, selftest
from . import modeltest, projectcheck, selfcheck, selfhelp
from . import agent, goals, inbox, learn, storypilot
from . import smarts
from . import ahead, avstudio, bridges, design, three, mc, mcserver, gamemaker, apps, dupes, everyday, faster, feel, flows, learning, msgbox, notify, recipes, reuse, scanner, speedup, speedwatch, studio, threads, tidy, tuneup
from . import usage
from . import health as healthcheck
from . import context as ctxm
from .vram import RoomError, swapper
from . import watch as _watch
from . import subs as _subs
from . import askall as _askall

from fastapi import APIRouter

router = APIRouter()

from .main import _404, _delete_for_good  # noqa: E402 - main has these by the time it imports this file


class CharacterIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    avatar: str = "🙂"
    description: str = ""
    system_prompt: str = ""
    greeting: str = ""
    look: str = Field("", max_length=2000)  # appearance tags for pictures, reused word for word
    look_recipe: dict[str, Any] | None = None  # locked look (see cards.py); None leaves it as it is
    wardrobe: dict[str, Any] | None = None  # saved outfits / expressions; None leaves them as they are
    voice: dict[str, Any] | None = None  # read-aloud voice {"id", "speed"}; None leaves it as it is
    portrait: str | None = None


@router.get("/api/characters")
def list_characters() -> list[dict[str, Any]]:
    return db.list_characters()


@router.post("/api/characters")
def create_character(c: CharacterIn) -> dict[str, Any]:
    out = db.create_character(c.model_dump())
    if c.look_recipe or c.portrait or c.wardrobe or c.voice:
        out = db.update_character(out["id"], {"look_recipe": c.look_recipe, "portrait": c.portrait,
                                              "wardrobe": c.wardrobe, "voice": c.voice}) or out
    return out


@router.put("/api/characters/{cid}")
def update_character(cid: str, c: CharacterIn) -> dict[str, Any]:
    out = db.update_character(cid, c.model_dump(exclude_none=True))
    if not out:
        raise _404("Character not found")
    return out


@router.delete("/api/characters/{cid}")
def delete_character(cid: str) -> dict[str, bool]:
    db.delete_character(cid)
    return {"ok": True}


# ---------------- projects ----------------

class ProjectIn(BaseModel):
    name: str | None = Field(None, max_length=120)
    icon: str | None = Field(None, max_length=16)
    description: str | None = Field(None, max_length=2000)
    instructions: str | None = Field(None, max_length=200_000)
    character_id: str | None = None  # who new chats in this project talk to (e.g. the Storyteller)
    character_ids: list[str] | None = None  # the shared cast
    pinned: bool | None = None
    kind: str | None = Field(None, pattern="^(auto|story|assistant)$")  # v0.45.1: what its chats are
    color: str | None = Field(None, pattern="^(|teal|blue|violet|pink|red|orange|green)$")  # v1.0.0 icon colour
    defaults: dict[str, str | bool | None] | None = None  # v0.77.0 model / style / modes its chats used last


class NoteIn(BaseModel):
    title: str | None = Field(None, max_length=200)
    content: str | None = Field(None, max_length=200_000)
    enabled: bool | None = None
    keys: str | None = Field(None, max_length=1000)  # lore book keywords, comma-separated ('' = always sent)


def _project_or_404(pid: str) -> dict[str, Any]:
    p = db.get_project(pid)
    if not p:
        raise _404("Project not found")
    return p


@router.get("/api/projects")
def list_projects() -> list[dict[str, Any]]:
    return db.list_projects()


@router.post("/api/projects")
def create_project(p: ProjectIn) -> dict[str, Any]:
    data = p.model_dump(exclude_none=True)
    if not (data.get("name") or "").strip():
        data["name"] = "New project"
    return db.create_project(data)


@router.get("/api/projects/{pid}")
def get_project(pid: str) -> dict[str, Any]:
    p = _project_or_404(pid)
    return {**p, "conversations": db.list_conversations(pid)}


@router.patch("/api/projects/{pid}")
def patch_project(pid: str, p: ProjectIn) -> dict[str, Any]:
    _project_or_404(pid)
    data = p.model_dump(exclude_unset=True)
    if "name" in data and not (data["name"] or "").strip():
        data.pop("name")
    return db.update_project(pid, data)  # type: ignore[return-value]


@router.delete("/api/projects/{pid}")
def delete_project(pid: str, delete_chats: bool = False) -> dict[str, bool]:
    threads.forget_project(pid)  # v0.61.0: its threads stop and go (their chats follow delete_chats)
    # v0.90.2 (Ben, 2026-12-17): chats deleted with their project wait in the Trash for a day like any deleted chat
    # (restored, they come back as plain chats). Incognito chats still go at once, with their files.
    if delete_chats:
        for c in db.project_chat_ids(pid):
            st = (db.get_conversation(c["id"]) or {}).get("settings") or {}
            if st.get("incognito"):
                try:
                    _delete_for_good(c["id"])
                except Exception:  # noqa: BLE001 - the project goes either way
                    pass
            elif not st.get("trashed"):
                db.trash_conversation(c["id"])
    db.delete_project(pid, False)  # what's left (now in the Trash) is only unhooked from the project
    folder.clear(pid)  # v0.45.0: the folder's text goes with the project
    return {"ok": True}


@router.post("/api/projects/{pid}/notes")
def add_note(pid: str, n: NoteIn) -> dict[str, Any]:
    _project_or_404(pid)
    return db.add_note(pid, n.title or "", n.content or "", True if n.enabled is None else n.enabled, n.keys or "")


@router.patch("/api/projects/{pid}/notes/{nid}")
def patch_note(pid: str, nid: str, n: NoteIn) -> dict[str, Any]:
    note = db.get_note(nid)
    if not note or note["project_id"] != pid:
        raise _404("Note not found")
    return db.update_note(nid, n.model_dump(exclude_none=True))  # type: ignore[return-value]


@router.delete("/api/projects/{pid}/notes/{nid}")
def delete_note(pid: str, nid: str) -> dict[str, bool]:
    note = db.get_note(nid)
    if note and note["project_id"] == pid:
        db.delete_note(nid)
    return {"ok": True}


