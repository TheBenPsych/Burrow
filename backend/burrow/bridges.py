"""v0.64.0 Work with other tools.

- Project from a folder: point Burrow at a folder and it makes a project named after it, reads every readable file
  (the same "Ask your folder" reading), follows changes, and writes short instructions about what's in it.
- Continue in another AI: any chat becomes one block of text to paste into ChatGPT, Claude or another AI, with who's
  who, the summary so far, the project's notes and the latest messages, so it can carry on from there.
- Share your own add-ons: your skills, saved prompts, your own tools and picture styles in one .burrow-addons file.
  Opening one shows what's inside and you pick what to add. Tools that run code stay switched off until you OK them.
- Try any AI project from GitHub: paste a GitHub link. Burrow reads the project's page and files list (not the
  code itself), says in plain words what it does, whether it should fit your PC, and how to try it, and can set it up
  as a project on the Code page for the coding helper (in its locked sandbox).
- Send to Burrow from your phone: a small page on your phone (with phone access on) where you paste text, a link or
  a photo. It lands in the Inbox with buttons to start a chat with it.
"""

from __future__ import annotations

import base64
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db, inbox

router = APIRouter()


# ---------------------------------------------------------------------------------------------- project from a folder

class FolderIn(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000)
    name: str = Field("", max_length=120)


@router.post("/api/projects/from-folder")
async def project_from_folder(body: FolderIn) -> dict[str, Any]:
    from . import folder
    root = Path(body.path.strip().strip('"')).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise HTTPException(400, "Burrow can't find that folder on this PC.")
    if root == Path(root.anchor):
        raise HTTPException(400, "Pick a folder, not a whole drive.")
    kinds: dict[str, int] = {}
    n = 0
    for p in root.rglob("*"):
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts):
            kinds[p.suffix.lower() or "(none)"] = kinds.get(p.suffix.lower() or "(none)", 0) + 1
            n += 1
            if n > 20000:
                break
    top = ", ".join(f"{c} {k}" for k, c in sorted(kinds.items(), key=lambda kv: -kv[1])[:6])
    name = (body.name.strip() or root.name)[:80]
    p = db.create_project({"name": name, "icon": "📂", "description": f"Made from the folder {root}",
                           "instructions": (f"This project follows the folder \"{root.name}\" on the user's PC "
                                            f"({n} files: {top}). Answer from those files and say which file an "
                                            "answer came from.")})
    r = await folder.link(p["id"], folder.LinkIn(path=str(root)))
    return {"project": db.get_project(p["id"]), "read": r}


# ---------------------------------------------------------------------------------------------- continue in another AI

def handoff(cid: str, size: str = "medium") -> str:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    keep = {"short": 6, "medium": 16, "long": 40}.get(size, 16)
    limit = {"short": 6000, "medium": 20000, "long": 60000}.get(size, 20000)
    msgs = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant") and m["content"].strip()]
    parts = ["I'm moving this conversation over from another AI app. Here is everything you need to carry on "
             "exactly where it left off. Don't summarize it back to me; just continue naturally from the last message."]
    ch = db.get_character(conv["character_id"]) if conv.get("character_id") else None
    if ch:
        parts.append(f"## You are playing {ch['name']}\n{ch.get('description') or ''}\n{ch.get('system_prompt') or ''}".strip())
    if conv.get("system_prompt"):
        parts.append("## Instructions\n" + conv["system_prompt"])
    if conv.get("project_id"):
        pr = db.get_project(conv["project_id"]) or {}
        notes = "\n".join(f"- {n['title']}: {n['content'][:600]}" for n in pr.get("notes") or [] if n.get("enabled", True))
        if pr.get("instructions") or notes:
            parts.append(f"## Project: {pr.get('name', '')}\n{pr.get('instructions') or ''}\n{notes}".strip())
    if conv.get("summary"):
        parts.append("## What happened earlier (summary)\n" + conv["summary"])
    recent = msgs[-keep:]
    if len(msgs) > keep and not conv.get("summary"):
        parts.append(f"(The first {len(msgs) - keep} messages are left out to keep this short.)")
    you_name = "Me"
    ai_name = ch["name"] if ch else "You"
    lines = [f"**{you_name if m['role'] == 'user' else ai_name}:** {re.sub(r'<think>.*?</think>', '', m['content'], flags=re.S).strip()}"
             for m in recent]
    parts.append("## The latest messages\n" + "\n\n".join(lines))
    parts.append("Carry on from here.")
    text = "\n\n".join(parts)
    if len(text) > limit:  # cut from the oldest messages, keep the start and the end
        head, tail = text[: limit // 4], text[-(limit * 3 // 4):]
        text = head + "\n\n(…some messages left out to fit…)\n\n" + tail
    return text


@router.get("/api/conversations/{cid}/handoff")
def api_handoff(cid: str, size: str = "medium") -> dict[str, Any]:
    t = handoff(cid, size)
    return {"text": t, "words": len(t.split())}


# ---------------------------------------------------------------------------------------------- share your own add-ons

ADDON_KINDS = ("skills", "prompts", "my_tools", "styles")


def _addon_lists() -> dict[str, list[dict[str, Any]]]:
    from . import prompts, skills
    from .agent import my_tools
    out: dict[str, list[dict[str, Any]]] = {"skills": [], "prompts": [], "my_tools": [], "styles": []}
    starter_skills = {s["id"] for s in skills.STARTERS}
    starter_prompts = {p["id"] for p in prompts.STARTERS}
    out["skills"] = [{k: s.get(k) for k in ("name", "when", "text")} for s in skills.all_skills()
                     if s.get("id") not in starter_skills]
    out["prompts"] = [{k: p.get(k) for k in ("title", "text")} for p in prompts.all_prompts()
                      if p.get("id") not in starter_prompts]
    out["my_tools"] = [{k: t.get(k) for k in ("name", "description", "code")} for t in my_tools()]
    out["styles"] = list(db.get_setting("my_styles", []) or [])
    return out


@router.get("/api/addons/export")
def addons_export() -> dict[str, Any]:
    """Everything you made yourself (the starter ones are left out)."""
    return {"burrow_addons": 1, "made": time.time(), **_addon_lists()}


class AddonIn(BaseModel):
    pack: dict[str, Any]
    pick: dict[str, list[int]] | None = None  # {kind: [index, ...]}; None = just look


@router.post("/api/addons/import")
def addons_import(body: AddonIn) -> dict[str, Any]:
    pack = body.pack
    if pack.get("burrow_addons") != 1:
        raise HTTPException(400, "That isn't a Burrow add-ons file.")
    view = {k: [x for x in (pack.get(k) or []) if isinstance(x, dict)][:200] for k in ADDON_KINDS}
    if body.pick is None:
        return {"inside": {k: [x.get("name") or x.get("title") or "?" for x in v] for k, v in view.items()},
                "warning": bool(view["my_tools"])}
    added = 0
    from . import prompts, skills
    for i in body.pick.get("skills", []):
        if 0 <= i < len(view["skills"]):
            s = view["skills"][i]
            text = str(s.get("text") or s.get("instructions") or "")[:8000]
            if text:
                skills._add({"name": str(s.get("name") or "Shared skill")[:60], "when": str(s.get("when") or "")[:600],
                             "text": text})
                added += 1
    cur = prompts.all_prompts()
    for i in body.pick.get("prompts", []):
        if 0 <= i < len(view["prompts"]):
            p = view["prompts"][i]
            cur.append({"id": uuid.uuid4().hex[:12], "title": str(p.get("title") or "Shared prompt")[:80], "text": str(p.get("text") or "")[:8000]})
            added += 1
    db.set_setting("prompts", cur[-prompts.MAX_PROMPTS:])
    waiting = 0
    for i in body.pick.get("my_tools", []):  # code someone else wrote: each one waits for your OK in the Inbox
        if 0 <= i < len(view["my_tools"]):
            t = view["my_tools"][i]
            args = {"name": str(t.get("name") or "tool")[:60], "description": str(t.get("description") or "")[:300],
                    "code": str(t.get("code") or "")[:20000]}
            inbox.add("approval", f"Add the shared tool \"{args['name']}\"?",
                      f"{args['description']}\n\nIt runs in the locked sandbox (no internet, no access to your files). "
                      f"Its code:\n\n```python\n{args['code'][:5000]}\n```",
                      ref={"handler": "agent_action", "action": "make_tool", "args": args, "cid": "", "goal": ""})
            waiting += 1
    styles = list(db.get_setting("my_styles", []) or [])
    for i in body.pick.get("styles", []):
        if 0 <= i < len(view["styles"]):
            styles.append(view["styles"][i])
            added += 1
    db.set_setting("my_styles", styles)
    return {"added": added, "tools_waiting": waiting}


# ---------------------------------------------------------------------------------------------- try a GitHub project

GH = re.compile(r"github\.com/([\w.-]+)/([\w.-]+)", re.I)
REQ_FILES = ("requirements.txt", "pyproject.toml", "environment.yml", "package.json", "Dockerfile", "setup.py")


def _parse_gh(url: str) -> tuple[str, str]:
    m = GH.search(url.strip())
    if not m:
        raise HTTPException(400, "Paste a GitHub link, like https://github.com/someone/project")
    return m.group(1), m.group(2).removesuffix(".git")


def _fit_guess(text: str) -> dict[str, Any]:
    """Graphics memory the project says it needs (when it says), against this PC."""
    from . import gpu as _gpu
    nums = [int(x) for x in re.findall(r"(\d{1,3})\s*GB\s*(?:of\s*)?(?:VRAM|GPU|video memory|graphics)", text, re.I)]
    have = 0
    try:
        have = int((_gpu.status() or {}).get("total_mb", 0)) // 1024
    except Exception:  # noqa: BLE001
        pass
    need = min(nums) if nums else 0
    return {"needs_gb": need, "have_gb": have,
            "fits": (need <= have) if need and have else None}


async def read_github(url: str) -> dict[str, Any]:
    from .coding import online_ok
    if not online_ok():
        raise HTTPException(409, "Going online is off (Settings → Privacy), so Burrow can't read GitHub.")
    owner, repo = _parse_gh(url)
    api = f"https://api.github.com/repos/{owner}/{repo}"
    async with httpx.AsyncClient(timeout=20, headers={"Accept": "application/vnd.github+json", "User-Agent": "Burrow"}) as c:
        r = await c.get(api)
        if r.status_code == 404:
            raise HTTPException(404, "That GitHub project doesn't exist or is private.")
        r.raise_for_status()
        info = r.json()
        readme = ""
        rr = await c.get(f"{api}/readme")
        if rr.status_code == 200:
            readme = base64.b64decode(rr.json().get("content", "")).decode("utf-8", "replace")
        tree = await c.get(f"{api}/contents")
        files = [x["name"] for x in tree.json()] if tree.status_code == 200 and isinstance(tree.json(), list) else []
        reqs = {}
        for f in REQ_FILES:
            if f in files:
                fr = await c.get(f"https://raw.githubusercontent.com/{owner}/{repo}/{info.get('default_branch', 'main')}/{f}")
                if fr.status_code == 200:
                    reqs[f] = fr.text[:4000]
    return {"owner": owner, "repo": repo, "url": info.get("html_url"), "about": info.get("description") or "",
            "stars": info.get("stargazers_count", 0), "licence": (info.get("license") or {}).get("spdx_id") or "none given",
            "updated": info.get("pushed_at", ""), "language": info.get("language") or "", "files": files[:80],
            "readme": readme[:20000], "requirements": reqs, "fit": _fit_guess(readme)}


EXPLAIN_GH = ("You explain a GitHub AI project to someone brand new to coding. Using only the README and files below, "
              "write three short parts with these headings: **What it does** (2 sentences), **Will it run on this PC** "
              "(the PC: Windows, RTX 3090 with 24 GB graphics memory, 32 GB RAM; say plainly if the README doesn't "
              "say), **How to try it** (numbered steps in plain words; say if it needs Linux, Docker or Python). "
              "Don't invent anything that isn't in the README.")


@router.post("/api/github/look")
async def github_look(body: dict[str, str]) -> dict[str, Any]:
    info = await read_github(str(body.get("url") or ""))
    from . import llm
    explained = ""
    if llm.manager.status().get("state") == "ready":
        from .you import _ask
        try:
            explained = await _ask([{"role": "system", "content": EXPLAIN_GH},
                                    {"role": "user", "content": f"Project: {info['owner']}/{info['repo']} ({info['about']})\n"
                                     f"Files: {', '.join(info['files'])}\nRequirements: {json.dumps(info['requirements'])[:3000]}\n\n"
                                     f"README:\n{info['readme'][:12000]}"}], 900, 0.3)
        except Exception:  # noqa: BLE001
            explained = ""
    return {**{k: v for k, v in info.items() if k != "readme"}, "readme_start": info["readme"][:1500], "explained": explained}


@router.post("/api/github/try")
async def github_try(body: dict[str, str]) -> dict[str, Any]:
    """A Code page project for it: the coding helper downloads it in its locked sandbox when you ask it to."""
    owner, repo = _parse_gh(str(body.get("url") or ""))
    from . import coder
    p = coder.new_project(f"{repo} (from GitHub)", "empty")
    first = (f"Download https://github.com/{owner}/{repo} into this project (git clone --depth 1, with internet), read "
             "its README, then tell me in plain words what it does and the exact steps to try it here. Don't run "
             "anything big without asking me first.")
    return {"project": p, "first_message": first}


# ---------------------------------------------------------------------------------------------- send from your phone

class SendIn(BaseModel):
    text: str = Field("", max_length=20000)
    image: str = Field("", max_length=15_000_000)  # data URL
    name: str = Field("", max_length=200)


@router.post("/api/phone/send")
def phone_send(body: SendIn) -> dict[str, Any]:
    text = body.text.strip()
    if not text and not body.image:
        raise HTTPException(400, "Add some text, a link or a photo first.")
    drop: dict[str, Any] = {"id": uuid.uuid4().hex[:12], "at": time.time(), "text": text}
    if body.image:
        m = re.match(r"data:image/(png|jpe?g|webp|gif);base64,(.+)", body.image, re.S)
        if not m:
            raise HTTPException(400, "Only photos and pictures can be sent.")
        raw = base64.b64decode(m.group(2))
        name = f"phone-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.{m.group(1).replace('jpeg', 'jpg')}"
        (config.GALLERY_DIR / name).write_bytes(raw)
        from .images import png_size
        w, h = png_size(config.GALLERY_DIR / name)
        drop["image_id"] = db.add_image(name, w or 0, h or 0, body.name or "Sent from your phone", {"from_phone": True})["id"]
    link = re.search(r"https?://\S+", text)
    title = "From your phone: " + (("a link" if link and len(text) < len(link.group(0)) + 5 else text[:60]) if text else "a photo")
    inbox.add("question", title, (text or "")[:6000], ["Start a chat with it", "Keep it here"],
              ref={"handler": "phone_drop", **{k: v for k, v in drop.items() if k in ("id", "image_id")}})
    drops = list(db.get_setting("phone_drops", []) or [])
    db.set_setting("phone_drops", [*drops, drop][-100:])
    return {"ok": True}


def _drop(did: str) -> dict[str, Any] | None:
    return next((d for d in db.get_setting("phone_drops", []) or [] if d.get("id") == did), None)


def _on_phone_answer(item: dict[str, Any], text: str) -> str:
    if not text.lower().startswith("start"):
        return "Kept in your Inbox."
    d = _drop(item["ref"].get("id", "")) or {}
    conv = db.create_conversation("From my phone", None, "")
    body = d.get("text") or "I sent you this picture from my phone."
    db.add_message(conv["id"], "user", body)
    db.set_setting("phone_last_chat", conv["id"])
    return "Started a chat with it. Open it from the chat list (\"From my phone\")."


inbox.on_answer("phone_drop", _on_phone_answer)


# ---------------------------------------------------------------------------------------------- v0.75.0 continue in a new chat

@router.post("/api/conversations/{cid}/continue-new")
async def continue_new(cid: str) -> dict[str, Any]:
    """A fresh chat that starts with a short summary of this one (Claude-style "continue in a new chat")."""
    from . import context as ctxm
    from . import llm
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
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
            pass
    if not summary:  # no model loaded: the last few messages, trimmed
        summary = "\n".join(f"{'Me' if m['role'] == 'user' else 'You'}: {m['content'][:400]}" for m in turns[-6:])
    carry = f"## Where we left off (from the chat \"{conv['title']}\")\n{summary.strip()}"
    sp = ((conv.get("system_prompt") or "").strip() + "\n\n" + carry).strip()
    new = db.create_conversation(f"{conv['title']} (continued)"[:120], conv.get("character_id"), sp, "", conv.get("project_id"))
    keep = {k: conv["settings"][k] for k in ("group", "think", "generation", "style") if k in conv.get("settings", {})}
    new = link_parts(conv, new, keep)
    return {"conversation": {**new, "messages": []}, "summary": summary}


# ---------------------------------------------------------------------------------------------- one long chat
# A chat that was continued in a new one (Continue in a new chat, Next chapter) is shown as ONE long chat: the newest
# part shows the earlier parts above its own messages, read-only, and the chat list shows only the newest part. The AI
# still reads only the newest part plus the short summary it started with, so it stays fast and light on memory.

MAX_PARTS = 30


def link_parts(old: dict[str, Any], new: dict[str, Any], keep: dict[str, Any] | None = None) -> dict[str, Any]:
    """Marks new as the next part of old (only the new part is written, so a stale save of the old one can't undo it).
    keep: other settings to give the new part."""
    settings = {**(new.get("settings") or {}), **(keep or {}), "continued_from": old["id"]}
    return db.update_conversation(new["id"], {"settings": settings}) or new


def _shown(c: dict[str, Any] | None) -> bool:
    s = (c or {}).get("settings") or {}
    return bool(c) and not s.get("trashed")


def earlier_parts(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """The chats this one continues, oldest first (stops at one that is gone or in the Trash; no loops)."""
    out: list[dict[str, Any]] = []
    seen = {conv["id"]}
    prev = (conv.get("settings") or {}).get("continued_from")
    while isinstance(prev, str) and prev not in seen and len(out) < MAX_PARTS:
        seen.add(prev)
        c = db.get_conversation(prev)
        if not c or not _shown(c):
            break
        out.append(c)
        prev = (c.get("settings") or {}).get("continued_from")
    return list(reversed(out))


def _next_part(cid: str) -> str | None:
    with db.tx() as conn:
        row = conn.execute("SELECT id FROM conversations WHERE json_extract(settings, '$.continued_from') = ? AND "
                           "COALESCE(json_extract(settings, '$.trashed'), 0) = 0 ORDER BY created_at DESC LIMIT 1",
                           (cid,)).fetchone()
    return row[0] if row else None


def newest_part(conv: dict[str, Any]) -> str | None:
    """The newest chat that carries this one on, if there is one."""
    seen = {conv["id"]}
    best = None
    nid = _next_part(conv["id"])
    while nid and nid not in seen and len(seen) <= MAX_PARTS:
        seen.add(nid)
        best = nid
        nid = _next_part(nid)
    return best


@router.get("/api/conversations/{cid}/parts")
def api_parts(cid: str) -> dict[str, Any]:
    """The earlier parts of a continued chat (to show above it) and the newest part (when this is an old one)."""
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    parts = [{"id": c["id"], "title": c["title"], "created_at": c.get("created_at") or 0,
              "messages": [m for m in db.list_messages(c["id"]) if m["role"] in ("user", "assistant")]}
             for c in earlier_parts(conv)]
    return {"earlier": parts, "newest": newest_part(conv)}


# ---------------------------------------------------------------------------------------------- v0.76.0 restore a page version

class RestoreIn(BaseModel):
    id: str = Field(..., min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    type: str = Field(..., pattern=r"^(html|svg|mermaid|markdown|code)$")
    title: str = Field("", max_length=200)
    language: str = Field("", max_length=40, pattern=r"^[A-Za-z0-9_+#.-]*$")
    content: str = Field(..., min_length=1, max_length=2_000_000)
    n: int = Field(1, ge=1, le=10_000)


@router.post("/api/conversations/{cid}/artifact-restore")
def restore_artifact(cid: str, body: RestoreIn) -> dict[str, Any]:
    """Makes an older version of a page the newest one again, without asking the AI to write it out."""
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    if re.search(r"</artifact\s*>", body.content, re.I):
        raise HTTPException(400, "That version can't be restored.")
    title = body.title.replace('"', "'").replace("<", "").replace(">", "")
    lang = f' language="{body.language}"' if body.type == "code" and body.language else ""
    text = (f"Restored version {body.n} of “{title}”.\n\n"
            f'<artifact id="{body.id}" type="{body.type}" title="{title}"{lang}>\n{body.content}\n</artifact>')
    db.add_message(cid, "assistant", text)
    return {"messages": db.list_messages(cid)}
