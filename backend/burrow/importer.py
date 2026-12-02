"""Bring your chats from ChatGPT or Claude (v0.30.0).

Both let you download all your data (ChatGPT: Settings → Data controls → Export data; Claude: Settings → Privacy →
Export data). You get an email with a .zip. Drop that .zip (or the conversations.json inside it) into Burrow and every
chat comes in as a normal Burrow chat, with its title and dates. Pictures and files from those chats are not
included, only the words. Importing the same file twice skips the chats you already have."""
from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from . import config, db

router = APIRouter()
MAX_UPLOAD = 2 * 1024 ** 3
MAX_JSON = 1024 ** 3


def _ts(v: Any) -> float:
    if isinstance(v, (int, float)) and v > 0:
        return float(v)
    if isinstance(v, str) and v:
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return 0.0


def _chatgpt_text(content: dict[str, Any]) -> str:
    kind = content.get("content_type")
    if kind in ("text", "multimodal_text"):
        out = []
        for p in content.get("parts") or []:
            if isinstance(p, str):
                out.append(p)
            elif isinstance(p, dict) and p.get("content_type", "").startswith("image"):
                out.append("[picture not imported]")
        return "\n".join(x for x in out if x).strip()
    if kind == "code" and content.get("text"):
        return "```\n" + str(content["text"]) + "\n```"
    return ""


def from_chatgpt(conv: dict[str, Any]) -> dict[str, Any] | None:
    mapping = conv.get("mapping") or {}
    node = conv.get("current_node")
    chain = []
    seen = set()
    while node and node in mapping and node not in seen:  # the branch you last saw, newest back to the start
        seen.add(node)
        chain.append(mapping[node])
        node = mapping[node].get("parent")
    msgs = []
    for n in reversed(chain):
        m = n.get("message") or {}
        role = (m.get("author") or {}).get("role")
        if role not in ("user", "assistant") or (m.get("metadata") or {}).get("is_visually_hidden_from_conversation"):
            continue
        text = _chatgpt_text(m.get("content") or {})
        if text:
            msgs.append({"role": role, "content": text, "at": _ts(m.get("create_time"))})
    if not msgs:
        return None
    return {"source": "chatgpt", "source_id": str(conv.get("id") or conv.get("conversation_id") or ""),
            "title": (conv.get("title") or "").strip() or msgs[0]["content"][:48], "messages": msgs,
            "created": _ts(conv.get("create_time")), "updated": _ts(conv.get("update_time"))}


def from_claude(conv: dict[str, Any]) -> dict[str, Any] | None:
    msgs = []
    for m in conv.get("chat_messages") or []:
        role = {"human": "user", "assistant": "assistant"}.get(m.get("sender", ""))
        if not role:
            continue
        text = (m.get("text") or "").strip()
        if not text:
            text = "\n\n".join(c.get("text", "") for c in m.get("content") or [] if isinstance(c, dict) and c.get("type") == "text").strip()
        if m.get("files") or m.get("attachments"):
            text = (text + "\n\n[attached files not imported]").strip()
        if text:
            msgs.append({"role": role, "content": text, "at": _ts(m.get("created_at"))})
    if not msgs:
        return None
    return {"source": "claude", "source_id": str(conv.get("uuid") or ""),
            "title": (conv.get("name") or "").strip() or msgs[0]["content"][:48], "messages": msgs,
            "created": _ts(conv.get("created_at")), "updated": _ts(conv.get("updated_at"))}


def parse(data: Any) -> list[dict[str, Any]]:
    """Chats from a conversations.json of either app (it works out which one)."""
    if isinstance(data, dict):
        data = data.get("conversations") or [data]
    if not isinstance(data, list):
        raise HTTPException(400, "That file doesn't look like a ChatGPT or Claude export.")
    out = []
    for c in data:
        if not isinstance(c, dict):
            continue
        if "mapping" in c:
            got = from_chatgpt(c)
        elif "chat_messages" in c:
            got = from_claude(c)
        else:
            continue
        if got:
            out.append(got)
    return out


def _existing() -> set[str]:
    with db.tx() as conn:
        return {f"{r[0]}:{r[1]}" for r in conn.execute(
            "SELECT json_extract(settings, '$.imported'), json_extract(settings, '$.import_id') FROM conversations "
            "WHERE json_extract(settings, '$.import_id') IS NOT NULL")}


def save(chats: list[dict[str, Any]]) -> dict[str, Any]:
    have = _existing()
    added = skipped = msgs = 0
    sources: set[str] = set()
    now = time.time()
    with db.tx() as conn:
        for c in chats:
            key = f"{c['source']}:{c['source_id']}"
            if c["source_id"] and key in have:
                skipped += 1
                continue
            cid = db.new_id()
            first = c["messages"][0]["at"] or c["created"] or now
            created = c["created"] or first
            updated = c["updated"] or c["messages"][-1]["at"] or created
            settings = {"imported": c["source"], "import_id": c["source_id"]}
            conn.execute("INSERT INTO conversations (id, title, character_id, system_prompt, settings, created_at, updated_at,"
                         " project_id) VALUES (?, ?, NULL, '', ?, ?, ?, NULL)",
                         (cid, c["title"][:200], json.dumps(settings), created, updated))
            last = created
            for m in c["messages"]:
                at = max(m["at"] or last, last) + 0.000001  # keep the order even when times are missing
                last = at
                conn.execute("INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
                             (db.new_id(), cid, m["role"], m["content"], at))
                msgs += 1
            have.add(key)
            added += 1
            sources.add(c["source"])
    return {"added": added, "skipped": skipped, "messages": msgs, "sources": sorted(sources)}


def read_upload(path: Path) -> Any:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == "conversations.json"]
            if not names:
                raise HTTPException(400, "There's no conversations.json in that .zip. Use the export file ChatGPT or "
                                         "Claude emailed you.")
            info = z.getinfo(sorted(names, key=len)[0])
            if info.file_size > MAX_JSON:
                raise HTTPException(413, "That export is too big to import.")
            with z.open(info) as f:
                return json.load(f)
    if path.stat().st_size > MAX_JSON:
        raise HTTPException(413, "That export is too big to import.")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise HTTPException(400, "That file isn't a ChatGPT or Claude export (.zip or conversations.json).") from e


def run(path: Path) -> dict[str, Any]:
    out = save(parse(read_upload(path)))
    if out["added"]:
        from . import meaning
        if meaning.embedder.on():
            import threading
            threading.Thread(target=meaning.index_all, name="meaning-index", daemon=True).start()
    return out


@router.post("/api/import/history")
async def import_history(request: Request) -> dict[str, Any]:
    """Send the export .zip or conversations.json as the request body (not a form)."""
    tmp_root = config.DATA_DIR / ".tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=tmp_root))
    path = tmp / "upload"
    size = 0
    try:
        with open(path, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "That file is too big to import.")
                f.write(chunk)
        if not size:
            raise HTTPException(400, "No file was received.")
        return await asyncio.to_thread(run, path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
