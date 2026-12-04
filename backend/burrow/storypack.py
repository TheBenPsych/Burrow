"""Share a whole story in one file (v0.49): a .burrowstory holds a project (or one chat) with everything in it.

Inside (a ZIP): every chat with its messages, the project's notes and lore, the pictures drawn in the story (as
pictures in the right place), and each character in it as a character pack (.burrowchar, with their look, outfits,
voice and, if you choose, their LoRA files). A plain story.md is in there too, so anyone can read it without Burrow.

Opening one adds it as a new project on this or another PC: the characters are added (as "(shared)" when one with
that name is already here), the chats point at them, and the pictures go into Images. Nothing in it is ever run."""
from __future__ import annotations

import asyncio
import io
import json
import re
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import config, db, sharepack

router = APIRouter()

FORMAT = 1
MAX_PACK = 6 * 1024**3


def _convs(kind: str, oid: str) -> tuple[str, dict[str, Any] | None, list[dict[str, Any]]]:
    if kind == "projects":
        p = db.get_project(oid)
        if not p:
            raise HTTPException(404, "Project not found")
        return p["name"], p, sorted(db.list_conversations(oid), key=lambda c: c["created_at"])
    c = db.get_conversation(oid)
    if not c:
        raise HTTPException(404, "Conversation not found")
    return c["title"], None, [c]


def build(kind: str, oid: str, with_loras: bool = False) -> tuple[str, bytes]:
    """(file name, the .burrowstory ZIP bytes)."""
    from . import main as m_
    from . import pictures
    title, proj, convs = _convs(kind, oid)
    refs: dict[str, str] = {}  # character id -> ref inside the pack

    def ref(cid: str | None) -> str:
        if not cid or not db.get_character(cid):
            return ""
        if cid not in refs:
            refs[cid] = f"c{len(refs) + 1}"
        return refs[cid]

    buf = io.BytesIO()
    pics_in: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        chats = []
        for c in convs:
            done = {}
            for p in pictures.list_for(c["id"]):
                if p["state"] == "done" and p["image_ids"]:
                    done.setdefault(p["message_id"], []).append(p)
            msgs = []
            for msg in db.list_messages(c["id"]):
                if msg["role"] not in ("user", "assistant", "system"):
                    continue
                pics = []
                for p in done.get(msg["id"], []):
                    files = []
                    for iid in p["image_ids"]:
                        im = db.get_image(iid)
                        if im and (config.GALLERY_DIR / im["file"]).exists():
                            arc = f"pictures/{iid}{Path(im['file']).suffix or '.png'}"
                            if iid not in pics_in:
                                z.write(config.GALLERY_DIR / im["file"], arc, compress_type=zipfile.ZIP_STORED)
                                pics_in.add(iid)
                            files.append({"file": arc, "width": im.get("width"), "height": im.get("height"),
                                          "prompt": im.get("prompt") or ""})
                    if files:
                        pics.append({"idx": p["idx"], "prompt": p["prompt"], "who": p["who"], "files": files})
                msgs.append({"role": msg["role"], "content": msg["content"], "reasoning": msg.get("reasoning") or "",
                             "speaker": msg.get("speaker") or "", "pictures": pics})
            settings = dict(c.get("settings") or {})
            if settings.get("group"):
                settings["group"] = [r for r in (ref(x) for x in settings["group"]) if r]
            chats.append({"title": c["title"], "system_prompt": c.get("system_prompt") or "",
                          "character": ref(c.get("character_id")), "settings": settings,
                          "summary": c.get("summary") or "", "messages": msgs})
        project = None
        if proj:
            project = {k: proj.get(k) for k in ("name", "icon", "description", "instructions", "kind")}
            project["character"] = ref(proj.get("character_id"))
            project["cast"] = [r for r in (ref(x) for x in proj.get("character_ids") or []) if r]
            project["notes"] = [{"title": n["title"], "content": n["content"], "enabled": bool(n["enabled"]),
                                 "keys": n.get("keys") or ""} for n in proj.get("notes") or []]
        chars = {}
        for cid, r in list(refs.items()):
            _, data = sharepack.build(cid, with_loras)
            z.writestr(f"characters/{r}.burrowchar", data, compress_type=zipfile.ZIP_STORED)
            chars[r] = {"file": f"characters/{r}.burrowchar", "name": (db.get_character(cid) or {}).get("name", "")}
        try:
            z.writestr("story.md", m_._export_body(convs, "story", "md", title, len(convs) > 1))
        except Exception:  # noqa: BLE001 - the readable copy is a bonus
            pass
        data = {"format": FORMAT, "app": "Burrow", "version": config.VERSION, "made_at": time.time(), "title": title,
                "project": project, "chats": chats, "characters": chars, "pictures": len(pics_in)}
        z.writestr("story.json", json.dumps(data, indent=1))
    nice = re.sub(r"[^\w\- ]+", "", title).strip() or "story"
    return f"{nice[:80]}.burrowstory", buf.getvalue()


def contents(kind: str, oid: str) -> dict[str, Any]:
    """What a pack would hold (for the share dialog)."""
    from . import pictures
    _, proj, convs = _convs(kind, oid)
    cids: set[str] = set()
    pics = msgs = 0
    for c in convs:
        cids |= {x for x in [c.get("character_id"), *((c.get("settings") or {}).get("group") or [])] if x}
        msgs += len(db.list_messages(c["id"]))
        pics += sum(len(p["image_ids"]) for p in pictures.list_for(c["id"]) if p["state"] == "done")
    if proj:
        cids |= {x for x in [proj.get("character_id"), *(proj.get("character_ids") or [])] if x}
    chars = [db.get_character(x) for x in cids]
    chars = [c for c in chars if c]
    lora_mb = sum(sum(lo["mb"] for lo in sharepack.contents(c)["loras"]) for c in chars)
    return {"chats": len(convs), "messages": msgs, "pictures": pics, "notes": len((proj or {}).get("notes") or []),
            "characters": [c["name"] for c in chars], "lora_mb": lora_mb}


def unpack(raw: bytes) -> dict[str, Any]:
    """Add the story in the pack as a new project. Returns {project, chats, characters, pictures}."""
    from PIL import Image

    from . import pictures
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        data = json.loads(z.read("story.json"))
    except (zipfile.BadZipFile, KeyError, ValueError) as e:
        raise HTTPException(400, "That isn't a Burrow story file (.burrowstory).") from e
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("chats"), list):
        raise HTTPException(400, "That story file is from a newer Burrow. Update Burrow first.")
    names = set(z.namelist())
    new_char: dict[str, str] = {}
    for r, info in (data.get("characters") or {}).items():
        arc = str((info or {}).get("file") or "")
        if arc in names:
            try:
                new_char[r] = sharepack.unpack(z.read(arc))["character"]["id"]
            except HTTPException:
                continue
    proj_in = data.get("project") or {}
    title = str(proj_in.get("name") or data.get("title") or "Shared story")[:120]
    p = db.create_project({"name": title, "icon": proj_in.get("icon") or "📖",
                           "description": str(proj_in.get("description") or ""),
                           "instructions": str(proj_in.get("instructions") or ""), "kind": proj_in.get("kind") or "",
                           "character_id": new_char.get(proj_in.get("character") or ""),
                           "character_ids": [new_char[r] for r in proj_in.get("cast") or [] if r in new_char]})
    for n in proj_in.get("notes") or []:
        db.add_note(p["id"], str(n.get("title") or "")[:200], str(n.get("content") or ""), bool(n.get("enabled", True)),
                    str(n.get("keys") or ""))
    saved_pics: dict[str, str] = {}
    pic_count = 0
    for ch in data["chats"]:
        conv = db.create_conversation(str(ch.get("title") or "Chapter")[:200], new_char.get(ch.get("character") or ""),
                                      str(ch.get("system_prompt") or ""), project_id=p["id"])
        settings = dict(ch.get("settings") or {})
        if settings.get("group"):
            settings["group"] = [new_char[r] for r in settings["group"] if r in new_char]
        db.update_conversation(conv["id"], {"settings": settings})
        for msg in ch.get("messages") or []:
            if msg.get("role") not in ("user", "assistant", "system"):
                continue
            row = db.add_message(conv["id"], msg["role"], str(msg.get("content") or ""), str(msg.get("reasoning") or ""),
                                 speaker=str(msg.get("speaker") or ""))
            for pic in msg.get("pictures") or []:
                ids = []
                for f in pic.get("files") or []:
                    arc = str(f.get("file") or "")
                    if arc not in names or not re.fullmatch(r"pictures/[0-9A-Za-z_-]{1,40}\.(png|jpg|jpeg|webp)", arc):
                        continue
                    if arc not in saved_pics:
                        try:
                            with Image.open(io.BytesIO(z.read(arc))) as im:
                                im.load()
                                w, h = im.size
                                fname = f"shared-{uuid.uuid4().hex[:12]}.png"
                                config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
                                im.save(config.GALLERY_DIR / fname)
                        except Exception:  # noqa: BLE001 - a broken picture is skipped
                            continue
                        saved_pics[arc] = db.add_image(fname, w, h, str(f.get("prompt") or "")[:4000],
                                                       {"shared_story": True})["id"]
                        pic_count += 1
                    ids.append(saved_pics[arc])
                if ids:
                    rec = pictures._add(conv["id"], row["id"], int(pic.get("idx") or 0), str(pic.get("prompt") or ""),
                                        str(pic.get("who") or ""))
                    pictures._update(rec["id"], state="done", image_ids=ids)
        if ch.get("summary"):
            db.update_conversation(conv["id"], {"summary": str(ch["summary"])})
    return {"project": db.get_project(p["id"]), "chats": len(data["chats"]), "characters": len(new_char),
            "pictures": pic_count}


@router.get("/api/{kind}/{oid}/storypack")
def pack_info(kind: str, oid: str) -> dict[str, Any]:
    if kind not in ("projects", "conversations"):
        raise HTTPException(404, "Not found")
    return contents(kind, oid)


@router.get("/api/{kind}/{oid}/storypack/file")
async def pack_file(kind: str, oid: str, loras: bool = False) -> Response:
    if kind not in ("projects", "conversations"):
        raise HTTPException(404, "Not found")
    name, data = await asyncio.to_thread(build, kind, oid, loras)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.post("/api/storypack")
async def pack_import(request: Request) -> dict[str, Any]:
    """The .burrowstory file as the raw request body."""
    raw = await request.body()
    if not raw:
        raise HTTPException(400, "No file.")
    if len(raw) > MAX_PACK:
        raise HTTPException(413, "That story file is too big.")
    return await asyncio.to_thread(unpack, raw)
