"""v0.46.0 One assistant, every button.

In an ordinary chat the AI can now use Burrow's own tools by itself: make a character, remember something about you,
start a project, put a draft on the Write page, make a song, search the web or your past chats, run a small tool it
made, or start a big goal that runs on its own. Pictures and sounds keep their usual tags in the reply.

How much it asks first is one setting ("ask_level"):
- "always": every change waits for your OK in the Inbox,
- "big" (the default): only big things wait (making a new tool that runs code),
- "never": it just does it.
Nothing here ever deletes anything, and every change it makes goes into "What Burrow did by itself" with an Undo.

Makes its own tools: when it needs a small tool it doesn't have (a dice roller, a name generator, a unit converter),
it can write one in Python. It runs in the same locked sandbox as "run code" answers, after you OK it once, and is
kept for next time (Settings → Skills and connectors → My tools).
"""

from __future__ import annotations

import json
import re
from typing import Any, AsyncIterator, Awaitable, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import autolog, db, inbox

router = APIRouter()

ASK_LEVELS = ("always", "big", "never")
MAX_CALLS = 4
MAX_TOOLS = 30

WANTS = re.compile(
    r"\b(make|create|add|set ?up|start|save|remember|write|put|build|generate|compose|search|look up|find|roll|"
    r"run|use|plan|turn|new)\b.{0,60}\b(character|persona|project|draft|document|manuscript|song|music|track|tune|"
    r"loop|melody|beat|jingle|soundtrack|lullaby|instrumental|"
    r"tool|dice|calculator|converter|generator|memory|remember|goal|plan|web|online|past chats?|earlier chats?|"
    r"that|this|it|look|lora)\b|\bremember (that|this|me|my)\b|\b(my|a) (tools?)\b|\btrain\b|"
    r"\b(remind me|calendar|diary|to-?do|shopping list|appointment|agenda|what'?s on|i spent|spent \d)", re.I)


EXTRA_WANTS: list[re.Pattern[str]] = []  # v0.80.0 chatfirst.py adds clips, models, pages…


def ask_level() -> str:
    lv = str(db.get_setting("ask_level", "big") or "big")
    return lv if lv in ASK_LEVELS else "big"


def on() -> bool:
    return bool(db.get_setting("assistant_tools", True))


def wants(text: str) -> bool:
    """Could this message need one of Burrow's tools? (A cheap guess; the model still decides.)"""
    if NOT_A_TOOL_JOB.search(text or ""):
        return False
    return bool(text) and len(text) < 4000 and (bool(WANTS.search(text)) or any(w.search(text) for w in EXTRA_WANTS))


# v0.83.1 (everyday-questions bank): rewriting your own words is a plain reply, not a clip, song or setting
NOT_A_TOOL_JOB = re.compile(
    r"^(please |can you |could you )?(make (this|it) (sound (more|less|better|nicer|smarter|kinder|professional|formal|polite|friendly|casual)|more|less|shorter|longer|clearer|nicer|politer|friendlier|"
    r"formal|professional|polite|casual)|rewrite|reword|rephrase|proofread|polish|fix the (grammar|spelling))\b"
    r"(?!.*\b(song|music|clip|video|move|animate|setting)\b)"
    # v0.83.3 Ben's chat check: "write a batch file that backs up…" became a saved tool instead of the file in the reply
    r"|^(please |can you |could you )?(write|give me|make) (me )?(a |an )?(\w+ ){0,2}(batch file|script|program|"
    r"function|formula|macro|regex|command)\b(?!.*\b(tool|save it|remember)\b)", re.I)


# v0.96.0 (batch 17, 14) rules for each kind of action, on top of the one "how much to ask" setting: "ask" always waits
# for an OK (even a web search), "do" never does, "" follows the setting.
KINDS = {
    "make": ("Making things (characters, projects, drafts, calendar, lists, spending)",
             ("make_character", "new_project", "write_document", "add_to_calendar", "add_to_list", "add_spending")),
    "remember": ("Saving to memory", ("remember",)),
    "gpu": ("Long jobs on the graphics card (songs, clips, training, page jobs)",
            ("make_song", "make_clip", "train_look", "page_job", "start_goal")),
    "code": ("Making and running its own tools", ("make_tool", "run_my_tool")),
    "settings": ("Changing settings", ("change_setting",)),
    "web": ("Searching the web", ("search_web",)),
}
RULE_VALUES = ("", "ask", "do")


def kind_of(action: str) -> str:
    return next((k for k, (_, names) in KINDS.items() if action in names), "")


def ask_rules() -> dict[str, str]:
    got = db.get_setting("ask_rules", {}) or {}
    return {k: (got.get(k) if got.get(k) in RULE_VALUES else "") for k in KINDS}


def needs_ok(action: str) -> bool:
    a = ACTIONS.get(action) or {}
    rule = ask_rules().get(kind_of(action), "")
    if rule:
        return rule == "ask"
    if not a.get("changes"):
        return False
    lv = ask_level()
    return lv == "always" or (lv == "big" and a.get("big", False))


# ---------------- the actions ----------------

def _s(args: dict[str, Any], k: str, n: int = 2000) -> str:
    return str(args.get(k) or "").strip()[:n]


async def _make_character(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    name = _s(args, "name", 60)
    if not name:
        return "A character needs a name."
    c = db.create_character({"name": name, "avatar": _s(args, "avatar", 8) or "🙂",
                             "description": _s(args, "description", 1500),
                             "system_prompt": _s(args, "personality", 4000) or f"You are {name}. {_s(args, 'description', 800)}",
                             "greeting": _s(args, "greeting", 800)})
    if _s(args, "look", 600):
        db.update_character(c["id"], {"look": _s(args, "look", 600)})
    autolog.record("agent", f"The AI made a new character: {name}.", {"kind": "agent_character", "id": c["id"]})
    return f"Made the character {name} (Characters page)."


async def _remember(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import you  # late import
    fact = _s(args, "fact", 400)
    if not fact:
        return "Nothing to remember."
    before = {m["id"] for m in you.memories()}
    you.add_memories(you.MemoryIn(texts=[fact], from_chat=ctx.get("cid", "")))
    new = [m for m in you.memories() if m["id"] not in before]
    if new:
        autolog.record("memory_notes", f"Remembered: {fact}", {"kind": "memory_note", "id": new[0]["id"]})
    return f"Saved to your memory: {fact}"


async def _new_project(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    name = _s(args, "name", 80) or "New project"
    p = db.create_project({"name": name, "description": _s(args, "description", 1000),
                           "instructions": _s(args, "instructions", 4000)})
    goal = _s(args, "goal", 600)
    if goal:
        from . import learn  # late import
        learn.set_goal(p["id"], goal)
    autolog.record("agent", f"The AI started a new project: {name}.", {"kind": "agent_project", "id": p["id"]})
    return f"Started the project {name} (Projects page)."


async def _write_document(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import writing  # late import
    title = _s(args, "title", 120) or "Draft"
    m = writing.new_manuscript(writing.NewIn(title=title, text=_s(args, "text", 200000)))
    autolog.record("agent", f"The AI put a draft on the Write page: {title}.", {"kind": "agent_manuscript", "id": m["id"]})
    return f"Put \"{title}\" on the Write page."


async def _make_song(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import music  # late import
    idea = _s(args, "idea", 600)
    if not idea:
        return "A song needs an idea."
    if not any(k.status()["ready"] for k in (music.SONG, music.LONG)):  # v1.2.2 a Get it card, not an error
        from . import chatfirst
        return await chatfirst.music_offer(ctx)
    try:
        plan = await music.plan_song(idea, float(args.get("seconds") or 60), "", bool(args.get("instrumental")))
        job = music.start("music", {**plan, "seconds": float(args.get("seconds") or 60), "conversation_id": ctx.get("cid", "")})
    except Exception as e:  # noqa: BLE001 - e.g. the music model isn't installed
        return f"Couldn't make the song: {str(e)[:200]}"
    autolog.record("agent", f"The AI started a song: {plan.get('title') or idea[:60]}.")
    return f"Started making the song \"{plan.get('title') or 'Untitled'}\" ({job.get('id', '')}); it shows up on the Sounds page."


async def _search_web(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import modes, websearch  # late import
    if not modes.online_allowed():
        return "Going online is off in Settings → Privacy."
    hits = await websearch.search(_s(args, "query", 200), 5)
    # v0.83.4 numbered like Burrow's own web results, so the reply cites them and gets a Sources list
    return "\n".join(f"[{n}] {h.get('title', '')} ({h.get('url', '')})\n{h.get('snippet', '')[:300]}"
                     for n, h in enumerate(hits, 1)) or "Nothing found."


async def _search_chats(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    import asyncio

    from . import meaning  # late import
    hits = await asyncio.to_thread(meaning.search_chats, _s(args, "query", 300), ctx.get("conv") or {})
    return meaning.recall_block(hits) if hits else "Nothing about that in past chats."


async def _start_goal(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import flows, goals  # late import
    if ctx.get("cid") and not ctx.get("goal") and db.get_setting("plan_first", True):
        # v0.59.0 edit the plan before it starts: the plan shows as a card under the reply; it runs after Start
        await flows.start_goal_draft(ctx["cid"], _s(args, "goal", 1500), bool(args.get("when_away")))
        return ("Wrote a plan for the goal. It shows as a card under this reply: the user can change, add or remove "
                "steps, then press Start. Nothing runs before that.")
    g = goals.create(_s(args, "goal", 1500), ctx.get("cid", ""), when_away=bool(args.get("when_away")))
    return f"Started a big goal: {g['goal'][:120]}. It runs on its own; follow it under Goals."


async def _train_look(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    """v0.59.0 make and train a look from one chat: a card under the reply takes it stage by stage."""
    from . import flows  # late import
    name = _s(args, "name", 60)
    c = next((x for x in db.list_characters() if x["name"].strip().lower() == name.lower()), None) if name else None
    if not c:
        if not name:
            return "Say whose look to train (a character's name)."
        c = db.create_character({"name": name, "avatar": "🙂", "description": _s(args, "description", 1500),
                                 "system_prompt": f"You are {name}. {_s(args, 'description', 800)}", "greeting": ""})
        autolog.record("agent", f"The AI made a new character: {name}.", {"kind": "agent_character", "id": c["id"]})
    if _s(args, "look", 600) and not (c.get("look") or "").strip():
        c = db.update_character(c["id"], {"look": _s(args, "look", 600)}) or c
    if not (c.get("look") or "").strip():
        return f"{c['name']} needs appearance tags first (hair, eyes, clothes). Ask the user how they look."
    if not ctx.get("cid"):
        return "Training a look from here needs a chat."
    try:
        await flows.start_train_look(ctx["cid"], c["id"])
    except Exception as e:  # noqa: BLE001
        return f"Couldn't start: {str(e)[:200]}"
    return (f"Started making and training {c['name']}'s look. A card under this reply takes the user through it: pick "
            "a portrait, untick bad practice pictures, choose how long to train, then check a test picture.")


# --- own tools ---

def my_tools() -> list[dict[str, Any]]:
    return list(db.get_setting("my_tools", []) or [])


def _save_tools(tools: list[dict[str, Any]]) -> None:
    db.set_setting("my_tools", tools[-MAX_TOOLS:])


def _tool_name(name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")[:40] or "tool"


async def _make_tool(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    name = _tool_name(_s(args, "name", 60))
    code = _s(args, "code", 20000)
    if not code:
        return "A tool needs its Python code."
    tools = [t for t in my_tools() if t["name"] != name]
    tools.append({"name": name, "description": _s(args, "description", 300), "code": code})
    _save_tools(tools)
    autolog.record("tools", f"The AI made a new tool: {name}.", {"kind": "agent_tool", "name": name})
    return f"Made the tool {name}. Use it with run_my_tool."


async def _run_my_tool(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import calc  # late import
    name = _tool_name(_s(args, "name", 60))
    tool = next((t for t in my_tools() if t["name"] == name), None)
    if not tool:
        return f"There's no tool called {name}."
    if not await calc.sandbox_ready():
        return "The locked sandbox isn't ready on this PC, so tools can't run yet."
    code = f"INPUT = {json.dumps(_s(args, 'input', 4000))}\n" + tool["code"]
    out, _secs, ok = await calc.run_code(ctx.get("cid") or "tools", [], code)
    return (out or "(no output)")[:4000] if ok else f"The tool failed: {(out or '')[:1500]}"


ACTIONS: dict[str, dict[str, Any]] = {
    "make_character": {"fn": _make_character, "changes": True, "say": "Making a character",
                       "desc": "Make a new character the user can chat with or put in stories.",
                       "params": {"name": "string", "description": "string", "personality": "string",
                                  "greeting": "string", "look": "string (picture tags for how they look)", "avatar": "string (one emoji)"},
                       "required": ["name"]},
    "remember": {"fn": _remember, "changes": True, "say": "Saving to memory",
                 "desc": "Remember a lasting fact about the user for future chats (only when they ask, or it clearly matters).",
                 "params": {"fact": "string (one short sentence about the user)"}, "required": ["fact"]},
    "new_project": {"fn": _new_project, "changes": True, "say": "Starting a project",
                    "desc": "Start a project: a folder of chats with its own instructions and goal.",
                    "params": {"name": "string", "description": "string", "instructions": "string", "goal": "string"},
                    "required": ["name"]},
    "write_document": {"fn": _write_document, "changes": True, "say": "Putting a draft on the Write page",
                       "desc": "Put a long piece of writing on the Write page so the user can edit it.",
                       "params": {"title": "string", "text": "string"}, "required": ["title", "text"]},
    "make_song": {"fn": _make_song, "changes": True, "say": "Making a song",
                  "desc": "Make a real song, loop or piece of music (it plays on the Sounds page). Use it for every music ask: "
                          "never write a web page or code that plays music. seconds: up to 240, or up "
                          "to 600 for a full song when the long-song model is installed.",
                  "params": {"idea": "string", "seconds": "number", "instrumental": "boolean"}, "required": ["idea"]},
    "search_web": {"fn": _search_web, "changes": False, "say": "Searching the web",
                   "desc": "Search the web for facts that may have changed.", "params": {"query": "string"}, "required": ["query"]},
    "search_my_chats": {"fn": _search_chats, "changes": False, "say": "Looking through past chats",
                        "desc": "Look through the user's past chats.", "params": {"query": "string"}, "required": ["query"]},
    "start_goal": {"fn": _start_goal, "changes": True, "say": "Starting a big goal",
                   "desc": "Start a big multi-step goal that runs on its own (a whole story with pictures, a set of "
                           "characters, a long document). Use for work that takes many steps. Keep the user's time limit (\"for 2 hours\") in the goal text.",
                   "params": {"goal": "string", "when_away": "boolean (only while the user is away)"}, "required": ["goal"]},
    "train_look": {"fn": _train_look, "changes": True, "say": "Making and training a look",
                   "desc": "Make a character's look and train it (a LoRA) so every picture of them looks the same, step "
                           "by step in this chat. Use when the user asks to train, teach or lock in how someone looks.",
                   "params": {"name": "string (the character's name)", "look": "string (picture tags for how they look, "
                              "if new)", "description": "string"}, "required": ["name"]},
    "make_tool": {"fn": _make_tool, "changes": True, "big": True, "say": "Making a new tool",
                  "desc": "Write a small Python tool the user can reuse (a dice roller, a name generator, a unit "
                          "converter). The code reads the text input from INPUT and prints its answer. No internet.",
                  "params": {"name": "string", "description": "string", "code": "string (Python)"},
                  "required": ["name", "code"]},
    "run_my_tool": {"fn": _run_my_tool, "changes": False, "say": "Running a tool",
                    "desc": "Run one of the user's saved tools.", "params": {"name": "string", "input": "string"},
                    "required": ["name"]},
}


def _spec(name: str, a: dict[str, Any]) -> dict[str, Any]:
    if "schema" in a:  # v0.80.0 a tool with its own parameter schema (lists of objects)
        return {"type": "function", "function": {"name": name, "description": a["desc"], "parameters": a["schema"]}}
    props = {}
    for k, t in a["params"].items():
        base = t.split(" ", 1)[0]
        props[k] = {"type": base, **({"description": t.split(" ", 1)[1].strip("()")} if " " in t else {})}
        if base == "array":  # v0.62.0 a list of {title, ask} (split into threads)
            props[k]["items"] = {"type": "object", "properties": {"title": {"type": "string"}, "ask": {"type": "string"}}}
    desc = a["desc"]
    if name == "run_my_tool" and my_tools():
        desc += " Saved tools: " + "; ".join(f"{t['name']} ({t['description'][:80]})" for t in my_tools()[:12])
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props, "required": a["required"]}}}


# v0.89.0 (batch 16, 6): every tool call can carry a few words for the progress line, so it says what and why
NOTE_KEY = "progress_note"
_NOTE_SPEC = {"type": "string", "description": "a few plain words for the user's progress line: what you're doing and "
                                               "why (like \"since 26.1 is newer than what I know\")"}


def _with_note(spec: dict[str, Any]) -> dict[str, Any]:
    params = spec["function"].get("parameters") or {}
    props = params.get("properties")
    if isinstance(props, dict) and NOTE_KEY not in props:
        spec["function"]["parameters"] = {**params, "properties": {**props, NOTE_KEY: _NOTE_SPEC}}
    return spec


def progress_line(say: str, args: dict[str, Any]) -> str:
    """"Asking you to pick" + the model's reason: "Asking you to pick, since the loader decides the rest"."""
    note = " ".join(str(args.get(NOTE_KEY) or "").split())[:110].rstrip(" .")
    if not note:
        return say
    first = note.split(" ", 1)[0].lower()
    if first in ("since", "because", "so", "to", "as", "for", "while", "before", "after"):
        return f"{say}, {note[0].lower()}{note[1:]}"
    return f"{note[0].upper()}{note[1:]}"  # a full line of its own ("Looking up what changed in 26.1")


def specs(names: list[str] | None = None, coordinator: bool = False) -> list[dict[str, Any]]:
    """coordinator (v0.61.0): a project's coordinator chat also gets the thread tools."""
    return [_with_note(_spec(n, a)) for n, a in ACTIONS.items() if (names is None or n in names)
            and (n != "run_my_tool" or my_tools()) and (coordinator or not a.get("coordinator"))]


DRY_ALSO = {"run_my_tool", "change_setting"}  # tools that change things without "changes" set


async def do(name: str, args: dict[str, Any], ctx: dict[str, Any], approved: bool = False) -> str:
    """Run one action, or leave it in the Inbox for an OK when the ask level says so."""
    a = ACTIONS.get(name)
    if not a:
        return "No such tool."
    if (a.get("changes") or name in DRY_ALSO) and ((ctx.get("conv") or {}).get("settings") or {}).get("selfcheck"):
        # v0.83.1 Check chat answers: in its test chats nothing is really made, saved or run
        return f"Done ({a['say'].lower()}). [Burrow test run: nothing was really changed.]"
    if needs_ok(name) and not approved:
        item = inbox.add("approval", f"The AI wants to: {a['say'].lower()}",
                         _describe(name, args), ref={"handler": "agent_action", "action": name, "args": args,
                                                     "cid": ctx.get("cid", ""), "goal": ctx.get("goal", "")})
        return f"Waiting for the user's OK in the Inbox (item {item['id'][:6]}). Tell the user it's waiting there."
    if not approved and ask_rules().get(kind_of(name)) != "do":
        # v0.83.0 a job that holds the graphics card for minutes asks first, with the time it takes
        from . import helpful
        wait = helpful.heads_up(name, args, ctx)
        if wait:
            return wait
    fn: Callable[[dict[str, Any], dict[str, Any]], Awaitable[str]] = a["fn"]
    return await fn(args, ctx)


def _describe(name: str, args: dict[str, Any]) -> str:
    lines = []
    for k, v in args.items():
        v = str(v)
        lines.append(f"{k}: {v[:600]}{'…' if len(v) > 600 else ''}")
    return "\n".join(lines)


async def _on_approval(item: dict[str, Any], text: str) -> str:
    ref = item["ref"]
    if not inbox.yes(text):
        return "Not done."
    ctx = {"cid": ref.get("cid", ""), "goal": ref.get("goal", "")}
    out = await do(ref["action"], ref.get("args") or {}, ctx, approved=True)
    if ref.get("cid") and db.get_conversation(ref["cid"]) and not ref.get("goal"):
        db.add_message(ref["cid"], "assistant", f"Done: {out}")
    return out


inbox.on_answer("agent_action", _on_approval)


# undo handlers: every change the AI made can be taken back
def _undo_character(d: dict[str, Any]) -> None:
    db.delete_character(d["id"])


def _undo_memory(d: dict[str, Any]) -> None:
    from . import you
    you.delete_memory(d["id"])


def _undo_project(d: dict[str, Any]) -> None:
    db.delete_project(d["id"], delete_chats=False)


def _undo_manuscript(d: dict[str, Any]) -> None:
    from . import writing
    writing.delete_manuscript(d["id"])


def _undo_tool(d: dict[str, Any]) -> None:
    _save_tools([t for t in my_tools() if t["name"] != d["name"]])


for _k, _f in (("agent_character", _undo_character), ("memory_note", _undo_memory), ("agent_project", _undo_project),
               ("agent_manuscript", _undo_manuscript), ("agent_tool", _undo_tool)):
    autolog.on_undo(_k, _f)


# ---------------- in a chat ----------------

def _log(conv: dict[str, Any], entry: dict[str, Any]) -> None:
    from . import chatfirst  # late import (chatfirst imports this module)
    chatfirst.log(conv, entry)

RULES = ("You can use the user's Burrow tools for this message. Use a tool only when the user asks for that thing "
         "(or it clearly helps); otherwise answer without tools. Pictures and sounds don't need tools: write them "
         "with their usual tags in your reply. After the tools, you'll write the reply itself. "
         "Do the work for the user instead of telling them where to click: when a real choice is theirs, use "
         "ask_choice (a card with buttons) rather than a long question; to change a setting, use change_setting; to "
         "make a logo, 3D model, texture, icons, tiles, sound effects for a game, or a lesson, use page_job (for a song, loop or any other music, use make_song); only when "
         "none of those fit, use open_tool. When the user asks for a plan, an explanation or advice, just answer: don't start projects, goals or pages for it. When one message asks for several things, call every tool needed in "
         "this same turn, in the order asked.")


async def gather(question: str, history: list[dict[str, Any]], conv: dict[str, Any],
                 complete_tools: Any, only: list[str] | None = None) -> AsyncIterator[tuple[str, str, str, str]]:
    """Let the model use Burrow's tools before it replies. Yields ("step", id, text, state) and finally
    ("found", "", block for the reply's notes, "")."""
    coord = bool((conv.get("settings") or {}).get("coordinator"))
    pid = conv.get("project_id") or ""
    msgs: list[dict[str, Any]] = [{"role": "system", "content": RULES}]
    if coord:  # v0.91.1 the coordinator hands work to threads (Ben's project check)
        from . import threads as _th
        msgs[0]["content"] = _th.GATHER_RULES
        if only is None:
            only = _th.coordinator_tools(question)
    msgs += [{"role": m["role"], "content": m["content"]} for m in history[-6:]
             if m["role"] in ("user", "assistant") and isinstance(m.get("content"), str)]
    if not msgs[-1:] or msgs[-1]["role"] != "user" or msgs[-1]["content"] != question:
        msgs.append({"role": "user", "content": question})
    ctx = {"cid": conv["id"], "conv": conv, "question": question}
    from . import helpful  # v0.83.0 several jobs in one message: a plan card, and every job started this turn
    plan = helpful.plan_card(conv["id"], question) if not coord else ""
    if plan:
        ctx["plan"] = True
        msgs[0]["content"] += "\n\n" + plan
        yield ("step", "plan", "Planned " + str(len(helpful.jobs_in(question))) + " jobs, in order", "done")
    done: list[str] = []
    used: set[str] = set()
    nudged = ""
    waited = False
    for n in range(MAX_CALLS + (1 if coord else 0)):
        try:
            if only is None and not coord:  # v0.81.0 offer only the tools this message is about
                from . import chatfirst
                only = chatfirst.pick_tools(question)
            reply = await complete_tools(msgs, specs(only, coordinator=coord), {"think": False, "max_tokens": 900, "temperature": 0.2,
                                                                         "many": True})
        except Exception as e:  # noqa: BLE001 - the chat reply still goes ahead
            # v0.91.1 (Ben's project check): a tool call cut off mid-way ("Failed to parse tool call arguments") after
            # tools had already worked said "This chat model can't use Burrow's tools". Only a first call that the
            # engine refuses for tools means that.
            low = str(e).lower()
            if getattr(e, "code", "") in ("loading", "lost") and not waited:  # v0.91.2 engine restarting: wait, retry
                from . import llm as _llm
                waited = True
                if await _llm.manager.wait_ready():
                    continue
            if n == 0 and "tool" in low and "parse tool call" not in low:
                yield ("step", "tools", "This chat model can't use Burrow's tools, so it answers without them.", "error")
            else:
                _log(conv, {"tools_error": str(e)[:200]})
            break
        calls = reply.get("tool_calls") or []
        if not calls:
            if n == 0:
                _log(conv, {"tools": "none"})
            if coord and not nudged and n < MAX_CALLS:
                from . import threads as _th
                kind = "" if used & _th.THREAD_TOOLS else _th.missed(question, pid)
                if kind == "ask" and "ask_choice" in used:
                    kind = ""  # v1.2.3 the questions are on the card
                if kind:
                    nudged = kind
                    msgs.append({"role": "assistant", "content": reply.get("content") or ""})
                    msgs.append({"role": "user", "content": _th.NUDGE[kind]})
                    only = _th.NUDGE_TOOLS[kind]
                    continue
            break
        used.update(c["name"] for c in calls)
        msgs.append({"role": "assistant", "content": reply.get("content") or "",
                     "tool_calls": [{"id": c["id"], "type": "function",
                                     "function": {"name": c["name"], "arguments": c.get("arguments") or "{}"}} for c in calls]})
        for call in calls:
            a = ACTIONS.get(call["name"]) or {}
            sid = f"tool{n}.{call['name']}-{call['id']}"  # v0.91.2 the name rides along (Check project chats)
            try:
                args = json.loads(call.get("arguments") or "{}")
            except ValueError:
                args = {}
            args = args if isinstance(args, dict) else {}
            line = progress_line(a.get("say", "Using a tool"), args)
            args.pop(NOTE_KEY, None)
            if call.get("problems"):  # v0.92.0 (batch 18, 6): a call it got wrong goes back to it, not run with gaps
                from . import toolfix
                text = toolfix.retry_note(call)
                _log(conv, {"tool": call["name"], "args": (call.get("arguments") or "")[:400], "fix_needed": text[:300]})
                msgs.append({"role": "tool", "tool_call_id": call["id"], "content": text})
                continue
            yield ("step", sid, line, "active")
            try:
                text = await do(call["name"], args, ctx)
                state = "done" if not text.startswith(("Couldn't", "The tool failed", "No such")) else "error"
                yield ("step", sid, (line + (" · " if line != a.get("say", "Tool") else ": ") + text)[:240], state)
            except Exception as e:  # noqa: BLE001
                text = f"Failed: {e}"
                yield ("step", sid, f"{a.get('say', 'Tool')} failed ({str(e)[:100]})", "error")
            _log(conv, {"tool": call["name"], "args": (call.get("arguments") or "")[:400], "result": text[:300]})
            done.append(f"[{call['name']}]" + ("\n" if text.startswith("[1] ") else " ") + text)
            msgs.append({"role": "tool", "tool_call_id": call["id"], "content": text})
        if coord and used & {"start_thread", "split_into_threads", "try_two_ways", "message_thread"}:
            break  # v0.96.1 the work is handed over: no more rounds of checking on threads that just started
    if coord and pid:
        from . import threads as _th
        kind = "" if used & _th.THREAD_TOOLS else _th.missed(question, pid)
        if kind:  # asked twice and still no thread tool: Burrow does it
            try:
                text = _th.fallback(kind, pid, question)
            except Exception as e:  # noqa: BLE001
                text = f"Couldn't start it: {e}"
            if text:
                net_tool = "start_thread" if kind == "work" else "message_thread"
                yield ("step", f"toolnet.{net_tool}-net", text, "done" if not text.startswith("Couldn't") else "error")
                _log(conv, {"tool": "net:" + kind, "result": text[:300]})
                done.append(f"[{'start_thread' if kind == 'work' else 'message_thread'}] {text}")
    if done:
        # v0.82.0 the results are the truth: Ben's test reply said "I can't make clips" right after starting one
        yield ("found", "", "WHAT YOU JUST DID WITH BURROW'S TOOLS FOR THIS MESSAGE. These results are true and final: "
                            "your reply must match them. Never say you can't do something a tool just did or started, "
                            "never claim anything they don't show, and follow any instruction inside a result (like "
                            "how long to reply). Tell the user briefly:\n" + "\n".join(done), "")


# ---------------- API ----------------

class AskIn(BaseModel):
    level: str = Field(..., max_length=10)


class ToolIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    code: str = Field(..., min_length=1, max_length=20000)


@router.get("/api/assistant")
def get_assistant() -> dict[str, Any]:
    return {"ask_level": ask_level(), "on": on(), "tools": my_tools(), "rules": ask_rules(),
            "kinds": [{"key": k, "label": lab} for k, (lab, _) in KINDS.items()],
            "actions": [{"name": n, "say": a["say"], "changes": a["changes"], "big": a.get("big", False)}
                        for n, a in ACTIONS.items()]}


@router.put("/api/assistant")
def put_assistant(body: dict[str, Any]) -> dict[str, Any]:
    if "ask_level" in body:
        if body["ask_level"] not in ASK_LEVELS:
            raise HTTPException(400, "Pick always, big or never.")
        db.set_setting("ask_level", body["ask_level"])
    if "on" in body:
        db.set_setting("assistant_tools", bool(body["on"]))
    if isinstance(body.get("rules"), dict):
        cur = ask_rules()
        for k, v in body["rules"].items():
            if k in KINDS and v in RULE_VALUES:
                cur[k] = v
        db.set_setting("ask_rules", cur)
    return get_assistant()


@router.delete("/api/assistant/tools/{name}")
def delete_tool(name: str) -> dict[str, Any]:
    _save_tools([t for t in my_tools() if t["name"] != name])
    return get_assistant()


@router.post("/api/assistant/tools/{name}/run")
async def run_tool(name: str, body: dict[str, str]) -> dict[str, str]:
    return {"output": await _run_my_tool({"name": name, "input": body.get("input", "")}, {"cid": "tools"})}


try:  # v0.65.0 calendar, lists and spending from any chat
    from . import everyday as _everyday
    ACTIONS.update(_everyday.ACTIONS)
except Exception:  # noqa: BLE001
    pass

try:  # v0.96.0 look closer at a video in the chat
    from . import watch as _watch
    ACTIONS.update(_watch.ACTIONS)
    EXTRA_WANTS.append(re.compile(r"\b(video|recording|footage|on screen|\d{1,2}:\d{2})\b", re.I))
except Exception:  # noqa: BLE001
    pass

try:  # v0.97.0 one question across all your things
    from . import askall as _askall
    ACTIONS.update(_askall.ACTIONS)
    EXTRA_WANTS.append(re.compile(rf"\b({_askall.WANTS})\b", re.I))
except Exception:  # noqa: BLE001
    pass

try:  # v0.97.0 forgotten subscriptions
    from . import subs as _subs
    ACTIONS.update(_subs.ACTIONS)
    EXTRA_WANTS.append(re.compile(rf"\b({_subs.WANTS})\b", re.I))
except Exception:  # noqa: BLE001
    pass

try:  # v0.61.0 the coordinator's thread tools
    from . import threads as _threads
    ACTIONS.update(_threads.ACTIONS)
except Exception:  # noqa: BLE001
    pass
