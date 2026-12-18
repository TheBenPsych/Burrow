"""v0.97.0 (batch 17, idea 16): one question across all your things.

"When is the dentist?", "what did I spend at the garage?", "which chat had the dragon names?" — Burrow looks in past
chats, files put in chats, project notes, the calendar, to-dos, spending, Helpers documents, Write drafts, pictures,
characters and the things it remembers about you, and answers from what it finds, saying where each bit came from.
Hidden chats (incognito, in Trash, undone) are never searched. Everything stays on this PC.
"""
from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter

from . import attachments, db, meaning

router = APIRouter()
MOST = 10          # bits to give the model
BUDGET = 9000      # characters of them in all
PIECE = 700


def _hidden(settings: Any) -> bool:
    try:
        s = settings if isinstance(settings, dict) else json.loads(settings or "{}")
    except ValueError:
        return False
    return bool(s.get("incognito") or s.get("trashed") or s.get("undone"))


def _when(t: float) -> str:
    return time.strftime("%d %b %Y", time.localtime(t)) if t else ""


def items() -> list[dict[str, Any]]:
    """Every searchable thing apart from chat messages: {key, where, title, text, open}."""
    out: list[dict[str, Any]] = []

    def add(where: str, title: str, text: str, open_: dict[str, str] | None = None, at: float = 0) -> None:
        text = " ".join(str(text or "").split())
        if not text.strip():
            return
        for i, part in enumerate(meaning._pieces_of(text, PIECE)[:20]):
            out.append({"key": f"{where}:{len(out)}", "where": where, "title": title[:120], "text": part,
                        "open": open_ or {}, "when": _when(at), "part": i})

    with db.tx() as conn:
        convs = {r["id"]: r for r in conn.execute("SELECT id, title, settings, updated_at FROM conversations")}
        for r in conn.execute("SELECT conversation_id, attachments, created_at FROM messages "
                              "WHERE attachments IS NOT NULL AND attachments NOT IN ('', '[]') "
                              "ORDER BY created_at DESC LIMIT 300"):
            c = convs.get(r["conversation_id"])
            if not c or _hidden(c["settings"]):
                continue
            for a in attachments.of(dict(r)):
                if a.get("kind") in ("text", "doc", "video", "audio") and a.get("id"):
                    add("File", f"{a.get('name', 'a file')} (in the chat \"{c['title']}\")",
                        attachments.text_of(r["conversation_id"], a["id"])[:40000],
                        {"chat": r["conversation_id"]}, r["created_at"])
        for r in conn.execute("SELECT n.title, n.content, n.created_at, p.name, p.id FROM project_notes n "
                              "JOIN projects p ON p.id = n.project_id"):
            add("Project note", f"{r['title'] or 'Note'} (project \"{r['name']}\")", r["content"], {"href": f"#/project/{r['id']}"},
                r["created_at"])
        for r in conn.execute("SELECT id, name, description FROM characters"):
            add("Character", r["name"], f"{r['name']}: {r['description']}", {"href": "#/characters"})
        for r in conn.execute("SELECT prompt, created_at FROM images WHERE prompt != '' "
                              "AND params NOT LIKE '%\"superseded\": true%' ORDER BY created_at DESC LIMIT 400"):
            add("Picture", "a picture", r["prompt"][:400], {"href": "#/image"}, r["created_at"])
    try:
        from . import everyday
        for r in everyday._rows("SELECT title, start, notes FROM day_events ORDER BY start DESC LIMIT 400"):
            add("Calendar", f"{r['title']} on {r['start'][:16].replace('T', ' ')}", f"{r['title']} {r['start']} {r['notes']}",
                {"href": "#/helpers"})
        for r in everyday._rows("SELECT text, list, due, done FROM day_todos ORDER BY created_at DESC LIMIT 400"):
            add("To-do", r["list"], f"{r['text']}" + (f" (due {r['due']})" if r["due"] else "") +
                (" (done)" if r["done"] else ""), {"href": "#/helpers"})
        for r in everyday._rows("SELECT day, shop, total, category, items, note FROM spending ORDER BY day DESC LIMIT 1000"):
            names = ", ".join(i.get("name", "") for i in json.loads(r["items"] or "[]")[:20])
            add("Spending", f"{r['shop'] or 'a shop'} on {r['day']}",
                f"{r['day']} {r['shop']} {r['total']:.2f} {r['category']} {names} {r['note']}", {"href": "#/helpers/spending"})
        for d in everyday._docs()[-200:]:
            add("Helpers", f"{d.get('title', 'a document')} ({d.get('kind', '')})", d.get("text", ""), {"href": "#/helpers"},
                float(d.get("at") or 0))
    except Exception:  # noqa: BLE001 - the helpers' tables may not exist yet
        pass
    try:
        from . import writing
        writing._db()
        with db.tx() as conn:
            for r in conn.execute("SELECT id, title, text, updated_at FROM manuscripts ORDER BY updated_at DESC LIMIT 60"):
                add("Write page", r["title"], r["text"][:60000], {"href": "#/write"}, r["updated_at"])
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import you
        for m in you.memories():
            add("Memory", "something Burrow remembers about you", m["text"], {"href": "#/settings/you"})
    except Exception:  # noqa: BLE001
        pass
    return out


def search(query: str, conv: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The best bits across everything, chats included, best first."""
    query = query.strip()[:300]
    if not query:
        return []
    hits: list[dict[str, Any]] = []
    here = (conv or {}).get("id")
    for h in meaning.search_chats(query, None, k=5):  # every chat, not only this project's
        if h["conversation_id"] == here:
            continue
        hits.append({"where": "Chat", "title": h["title"], "text": h["text"], "when": _when(h["updated_at"]),
                     "open": {"chat": h["conversation_id"], "message": h["message_id"]}, "score": h["score"]})
    stuff = items()
    by_key = {i["key"]: i for i in stuff}
    seen_titles: dict[str, int] = {}
    for score, key, by_meaning in meaning.rank(query, [(i["key"], f"{i['where']}: {i['title']}. {i['text']}") for i in stuff]):
        # by words (no meaning model), one shared word is enough here: the user asked to look everywhere
        if (not meaning._good(score, by_meaning, query) and (by_meaning or score < 0.5)) or len(hits) >= MOST * 2:
            break
        it = by_key[key]
        t = it["where"] + it["title"]
        if seen_titles.get(t, 0) >= 2:
            continue
        seen_titles[t] = seen_titles.get(t, 0) + 1
        hits.append({**{k: it[k] for k in ("where", "title", "text", "when", "open")}, "score": round(score, 3)})
    hits.sort(key=lambda h: -h["score"])
    out, used = [], 0
    for h in hits:
        if len(out) >= MOST or used + len(h["text"]) > BUDGET:
            continue
        out.append(h)
        used += len(h["text"])
    return out


def block(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return ("Nothing about that in the user's chats, files, notes, calendar, to-dos, spending, documents, drafts, "
                "pictures, characters or memories. Say so plainly, and don't make anything up.")
    parts = [f"[{h['where']}: {h['title']}{', ' + h['when'] if h['when'] else ''}]\n{h['text']}" for h in hits]
    return ("FOUND ACROSS THE USER'S THINGS (searched just now). Answer from these, and say where each fact came from "
            "(\"from your calendar\", \"in the chat '...'\", \"in the file ...\"). If two disagree, say so and give the "
            "newer one. If they don't answer the question, say you couldn't find it:\n\n" + "\n\n".join(parts))


async def _a_ask(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    import asyncio
    q = str(args.get("question") or args.get("query") or "").strip()
    if not q:
        return "What should Burrow look for?"
    return block(await asyncio.to_thread(search, q, ctx.get("conv") or {}))


ACTIONS = {
    "search_my_things": {
        "fn": _a_ask, "changes": False, "say": "Looking through your things",
        "desc": "Answer a question from everything the user has in Burrow at once: past chats, files put in chats, "
                "project notes, calendar, to-dos, spending, Helpers documents, Write drafts, pictures, characters and "
                "memories. Use it for 'when/where/what did I...', 'do I have...', 'find the ...' questions.",
        "params": {"question": "string"}, "required": ["question"]},
}
WANTS = (r"(when|where|what|which|how much|did) (did|do|have|was|is) (i|my|we)|do i have|have i (got|ever)|"
         r"my (things|stuff|files|notes|calendar|to-?dos?|spending|documents|drafts)|find (the|my|that)|"
         r"look (through|in) (my|everything)|across (my|everything)|anywhere in burrow|everything i")


@router.get("/api/ask-all")
def api_search(q: str = "") -> list[dict[str, Any]]:
    """The Search box's "Everywhere" results."""
    return [{k: h[k] for k in ("where", "title", "text", "when", "open")} for h in search(q)]
