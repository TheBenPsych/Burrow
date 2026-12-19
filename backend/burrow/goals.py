"""v0.46.0 Big-goal mode and while-I'm-away jobs.

Give Burrow one goal ("a 10-chapter story with pictures", "five characters for my fantasy world"). It plans the steps,
works through them one by one, writes each part into the goal's chat, checks its own plan as it goes, and stops when
it's done. Pictures are drawn at the end in one go (text first, then one model swap draws them all), like stories.

- Stuck on a question, it leaves it in the Inbox and carries on with the rest; your answer reaches it at its next step.
- A goal can be set to "only while I'm away": it waits until Burrow is open and untouched for 10 minutes, and pauses
  the moment you come back. That's not a timer: nothing runs while Burrow is closed.
- Changes it makes through Burrow's tools follow your "how much to ask you" setting, like in chats.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import agent, artifacts, autolog, db, inbox, llm

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL DEFAULT '',
    goal TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL DEFAULT 'queued',
    when_away INTEGER NOT NULL DEFAULT 0,
    log TEXT NOT NULL DEFAULT '[]',
    parts TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
"""
MAX_STEPS = 40
_ready = False
_lock = asyncio.Lock()
_stop: set[str] = set()
_runner: asyncio.Task[None] | None = None

RULES = """You are working on a goal for the user, on your own, step by step, until it's done.
1. First call update_plan with the steps (3 to 15 short steps).
2. Do the steps in order. Long writing goes into the user's chat with write_part (one chapter or section at a time;
   picture tags like <picture who="Name">what happens</picture> are welcome in the text and are drawn at the end).
3. You may use the user's Burrow tools (characters, memory, projects, Write page, songs, web search).
4. If you truly can't go on without the user, call ask_user with one short question, then carry on with anything that
   doesn't depend on the answer. Answers arrive as notes.
5. Each write_part ticks the next step by itself. Call update_plan again only for a step that wrote nothing, or to
   change the plan. Several tool calls in one turn are fine (e.g. the last write_part and finish).
6. When every step is done, call finish with a two-sentence summary. Don't stop early and don't add extra steps."""

# v1.2.3 (Ben's Pocket Tavern test): the thread planned "Ask 3 questions" and "Split the build into threads", ticked
# them with nothing to show, ticked four build steps off one 315-word part, made its "mockup" out of ASCII boxes and
# finished a game that broke as soon as it was played.
THREAD_RULES = """
7. You are ONE thread of a project. The user's questions were asked before you started (the answers are in the goal),
   and other threads are started by the coordinator. So never plan steps to ask questions, split into threads or
   assemble threads.
8. Every step needs its own work (its own write_part or tool result) before it counts as done."""

VISUAL_RULES = """
9. Anything visual (a mockup, a screen design, a game, a page) is an HTML page in an artifact, never ASCII boxes or a
   text description: <artifact type="html" title="...">...</artifact>. A mockup looks like the real screen.
10. Pixel art is drawn, not described: small sprites as grids of letters turned into coloured squares on a <canvas>
   (CSS image-rendering: pixelated), e.g. const S=["..kk..",".kyyk.","kyyyyk"]; with a colour per letter. Draw the
   characters, furniture and items the game needs this way.
11. Each page you write is opened in a browser, its Start button pressed and the game played a little. Problems come
   back in the tool result: fix them by writing the whole page again before you finish."""

_VISUAL = re.compile(r"\b(game|mock-?ups?|pixel|sprites?|screens?|ui|layout|web ?page|html|app)\b", re.I)
_NOT_THREAD_STEP = re.compile(r"^\s*(ask|get|gather|collect)\b.*\b(questions?|answers?|preferences)\b|"
                              r"\b(split|divide)\b.*\bthreads?\b|\b(assembl\w*|combin\w*|merg\w*)\b.*\bthreads?\b", re.I)


def thread_steps(steps: list[str]) -> list[str]:
    """A thread's own steps: no "ask the user 3 questions" or "split into threads" (the coordinator does those)."""
    kept = [s for s in steps if not _NOT_THREAD_STEP.search(s)]
    return kept or steps


def rules_for(goal: str, in_thread: bool) -> str:
    return RULES + (THREAD_RULES if in_thread else "") + (VISUAL_RULES if _VISUAL.search(goal or "") else "")

GOAL_TOOLS = {
    "update_plan": {"desc": "Set the plan: every step with done true/false.",
                    "schema": {"type": "object", "properties": {"steps": {"type": "array", "items": {
                        "type": "object", "properties": {"text": {"type": "string"}, "done": {"type": "boolean"}},
                        "required": ["text"]}}}, "required": ["steps"]}},
    "write_part": {"desc": "Write the next part (a chapter, a section, a character sheet) into the goal's chat.",
                   "schema": {"type": "object", "properties": {"title": {"type": "string"}, "text": {"type": "string"}},
                              "required": ["text"]}},
    "ask_user": {"desc": "Ask the user one short question (it waits in their Inbox; carry on meanwhile).",
                 "schema": {"type": "object", "properties": {"question": {"type": "string"},
                                                             "options": {"type": "array", "items": {"type": "string"}}},
                            "required": ["question"]}},
    "finish": {"desc": "The goal is done.", "schema": {"type": "object", "properties": {"summary": {"type": "string"}},
                                                        "required": ["summary"]}},
}


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(goals)").fetchall()}
            if "extra" not in cols:  # v0.96.0 time limit, proof, work notes
                conn.execute("ALTER TABLE goals ADD COLUMN extra TEXT NOT NULL DEFAULT '{}'")
        _ready = True


# v0.96.0 (batch 17, 8) keep at it with a time limit: "keep at it for 2 hours" works on the goal until the time is up
# (only while Burrow is open: nothing runs while it's closed), then wraps up with what's done.
LIMIT_RE = re.compile(r"\b(?:for|up to|within|in|max(?:imum)?|limit(?: of)?|spend)\s+(?:about\s+|the next\s+)?"
                      r"(\d{1,3}(?:\.\d)?|an?|one|two|three|four|half an?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b", re.I)
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4}
MAX_MINUTES = 8 * 60
LONG_STEPS = 400  # a goal with a time limit may take many more steps; the clock stops it instead
WRAP_STEPS = 3  # steps it gets after the time is up to write what's left and call finish


def minutes_in(text: str) -> int:
    """The time limit asked for in the goal's words, in minutes (0 = none)."""
    m = LIMIT_RE.search(text or "")
    if not m:
        return 0
    n_raw, unit = m.group(1).lower(), m.group(2).lower()
    if n_raw.startswith("half"):
        n = 0.5
    else:
        n = float(WORDS.get(n_raw, 0) or n_raw)
    mins = n * 60 if unit.startswith("h") else n
    return max(0, min(int(mins), MAX_MINUTES))


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    for k in ("plan", "log", "parts"):
        d[k] = json.loads(d[k] or "[]")
    try:
        d["extra"] = json.loads(d.get("extra") or "{}")
    except (TypeError, ValueError):
        d["extra"] = {}
    d["when_away"] = bool(d["when_away"])
    return d


def get(gid: str) -> dict[str, Any] | None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM goals WHERE id = ?", (gid,)).fetchone()
    return _row(r) if r else None


def all_goals(limit: int = 50) -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        rows = conn.execute("SELECT * FROM goals ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [_row(r) for r in rows]


def _save(gid: str, **kw: Any) -> None:
    kw["updated_at"] = time.time()
    for k in ("plan", "log", "parts", "extra"):
        if k in kw:
            kw[k] = json.dumps(kw[k])
    if "when_away" in kw:
        kw["when_away"] = int(kw["when_away"])
    cols = ", ".join(f"{k} = ?" for k in kw)
    with db.tx() as conn:
        conn.execute(f"UPDATE goals SET {cols} WHERE id = ?", (*kw.values(), gid))


def _log(g: dict[str, Any], text: str) -> None:
    g["log"] = [*g["log"], {"at": time.time(), "text": text[:300]}][-200:]
    _save(g["id"], log=g["log"])


def create(goal: str, cid: str = "", when_away: bool = False, draft: bool = False, minutes: int = 0) -> dict[str, Any]:
    """draft=True (v0.59.0 edit the plan before it starts): the plan is written first and shown in the chat; nothing
    runs until you press Start."""
    goal = goal.strip()
    if not goal:
        raise HTTPException(400, "Write the goal first.")
    _db()
    if not cid or not db.get_conversation(cid):
        conv = db.create_conversation(goal[:60] or "Big goal", None, "")
        cid = conv["id"]
    gid, now = db.new_id(), time.time()
    with db.tx() as conn:
        conn.execute("INSERT INTO goals (id, conversation_id, goal, when_away, state, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?)",
                     (gid, cid, goal[:4000], int(when_away), "planning" if draft else "queued", now, now))
    mins = max(0, min(int(minutes or 0), MAX_MINUTES)) or minutes_in(goal)
    if mins:
        _save(gid, extra={"minutes": mins})
    if draft:
        try:
            asyncio.get_running_loop().create_task(_write_plan(gid))
        except RuntimeError:
            _save(gid, state="draft")
        return get(gid) or {}
    autolog.record("agent", f"Started a big goal{' (only while you are away)' if when_away else ''}: {goal[:140]}")
    kick()
    return get(gid) or {}


PLAN_PROMPT = ("You plan work; you don't do it. Read the goal, then reply with ONLY its plan: 3 to 10 short steps, one "
               "per line, each under 12 words, in order (no numbers, bullets, headings, explanations or questions). "
               "Each step is one thing you will make or do. Pictures come last, in one step. Never start the work "
               "itself: no research notes, no document, no code.")

# v1.1.4 (Ben's Minecraft mod test): the plan writer was handed a long brief and wrote the design document itself, and
# every line of it ("# DEEPHOLLOW", "*Version Target:*", "[Mod Identity](#1-mod-identity)") became one of 20 steps.
_NOT_A_STEP = re.compile(
    r"^(#|\||>|```|\[.*\]\(|\*\*?[^*]+:\*|[-=*_]{3,}$)|"
    r"^(now |here is|here's|okay|ok,|sure|let me|i will|i'll|i have|i need|i found|researching|searching|looking|"
    r"first,? let me|based on|this (plan|document)|the goal)\b", re.I)
MAX_PLAN = 10


def parse_plan(text: str) -> list[str]:
    import re
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    lines = [re.sub(r"^\s*(?:[-*\u2022]|\d+[.)]|step \d+:?)\s*", "", ln, flags=re.I).strip() for ln in text.splitlines()]
    return [ln[:300] for ln in lines if len(ln) > 2][:20]


def clean_plan(text: str) -> list[str]:
    """Only the lines that read like steps; [] when the reply wasn't a plan at all."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    raw = [ln.strip() for ln in text.splitlines() if ln.strip()]
    steps = []
    for ln in raw:
        bare = re.sub(r"^(?:[-\u2022]\s+|\*\s+|\d+[.)]\s*|step \d+:?\s*)", "", ln, flags=re.I).strip()
        if (_NOT_A_STEP.search(ln) or _NOT_A_STEP.search(bare) or len(bare) < 3 or len(bare.split()) > 20
                or bare.endswith((":", "?"))):
            continue
        steps.append(re.sub(r"[*_`]+", "", bare).strip().rstrip(".")[:200])
    if not steps or len(raw) > 2 * MAX_PLAN or len(steps) < max(2, len(raw) // 2):
        return []  # a document, notes or a cut-off answer: not a plan
    return steps[:MAX_PLAN]


def plan_from_goal(goal: str) -> list[str]:
    """No usable plan from the model: one step per numbered or headed item in the ask itself, else simple steps."""
    import re
    items = []
    for ln in (goal or "").splitlines():
        m = re.match(r"^\s*(?:\d+[.)]|[-*\u2022]|#+)\s*(.+)", ln)
        if m:
            t = re.sub(r"[*_`#]+", "", m.group(1)).strip()
            t = re.split(r"(?<=\w)[:\u2014]\s|\s[-\u2013]\s", t, 1)[0].strip()
            if 2 < len(t) <= 80:
                items.append(t[0].upper() + t[1:])
    if len(items) >= 2:
        return [f"Write: {t}" for t in items[:MAX_PLAN - 1]] + ["Check it all fits together and finish"]
    return ["Work out what's needed and note anything to ask", "Do the main work", "Check it against the ask and finish"]


async def _write_plan(gid: str) -> None:
    """The plan, written before anything runs, so you can change it first (it costs one short reply)."""
    g = get(gid)
    if not g:
        return
    steps: list[str] = []
    try:
        await _ensure_model()
        for attempt in range(2):
            out: list[str] = []
            ask = ("Goal to plan (don't do it, only list the steps):\n<goal>\n" + g["goal"][:6000] + "\n</goal>"
                   + ("\n\nYour last answer wasn't a plan. Reply with 3 to 10 short step lines and nothing else."
                      if attempt else ""))
            async for ev in llm.manager.chat_stream([{"role": "system", "content": PLAN_PROMPT},
                                                     {"role": "user", "content": ask}],
                                                    {"think": False, "max_tokens": 400, "temperature": 0.3}):
                if ev["type"] == "content":
                    out.append(ev["text"])
            steps = clean_plan("".join(out))
            if steps:
                break
    except Exception as e:  # noqa: BLE001 - an empty plan you can fill in yourself is still useful
        _save(gid, error=f"Couldn't write a plan: {str(e)[:200]}")
    steps = steps or plan_from_goal(g["goal"])
    from . import threads  # late import
    if threads.by_goal(gid):
        steps = thread_steps(steps)
    now = get(gid) or g
    if now["state"] not in ("planning", "draft"):  # Start was pressed while it was planning: keep going with this plan
        _save(gid, plan=[{"text": t, "done": False} for t in steps])
        return
    _save(gid, state="draft", plan=[{"text": t, "done": False} for t in steps])
    say_plan(get(gid) or g, waiting=True)


def say_plan(g: dict[str, Any], waiting: bool = False) -> None:
    """v1.1.4 (Ben: "the thread was supposed to have the chunk of response and questions"): a thread opens with its
    own reply, like Claude's threads: what it will do, step by step, and what it needs from you."""
    from . import threads  # late import
    if not threads.by_goal(g["id"]) or not g.get("plan"):
        return
    extra = g.setdefault("extra", {})
    if extra.get("said_plan") == ("wait" if waiting else "go"):
        return
    steps = "\n".join(f"{i}. {s['text']}" for i, s in enumerate(g["plan"], 1))
    if waiting:
        text = (f"Here's my plan ({len(g['plan'])} steps):\n\n{steps}\n\nPress **Start** when it looks right, or tell "
                "me what to change first. Nothing runs before that.")
    elif extra.get("said_plan") == "wait":
        text = "Starting now. I'll write each part here as it's done and ask here if I need anything."
    else:
        text = (f"On it. My plan ({len(g['plan'])} steps):\n\n{steps}\n\nI'll write each part here as it's done and "
                "ask here if I need anything.")
    db.add_message(g["conversation_id"], "assistant", text)
    extra["said_plan"] = "wait" if waiting else "go"
    _save(g["id"], extra=extra)


def replan(gid: str, change: str) -> None:
    """v1.1.4 a change for a plan that waits for Start: it joins the ask and the plan is written again (still waiting)."""
    g = get(gid)
    if not g or g["state"] not in ("draft", "planning"):
        return
    goal = (g["goal"] + "\n\nChange from the user: " + change.strip())[:8000]
    extra = g.get("extra") or {}
    extra.pop("said_plan", None)
    _save(gid, goal=goal, state="planning", extra=extra)
    try:
        asyncio.get_running_loop().create_task(_write_plan(gid))
    except RuntimeError:
        _save(gid, state="draft")


def set_plan(gid: str, steps: list[str]) -> dict[str, Any]:
    g = get(gid)
    if not g:
        raise HTTPException(404, "Goal not found")
    if g["state"] not in ("draft", "planning", "queued", "paused", "stopped"):
        raise HTTPException(409, "The goal is running; stop it first to change the plan.")
    keep = {s["text"]: s.get("done", False) for s in g["plan"]}
    _save(gid, plan=[{"text": t.strip()[:300], "done": keep.get(t.strip(), False)} for t in steps if t.strip()][:20])
    return get(gid) or {}


def start_draft(gid: str) -> dict[str, Any]:
    g = get(gid)
    if not g:
        raise HTTPException(404, "Goal not found")
    if g["state"] in ("draft", "planning", "stopped"):
        _save(gid, state="queued")
        autolog.record("agent", f"Started a big goal with your plan: {g['goal'][:140]}")
        kick()
    return get(gid) or {}


def kick() -> None:
    """Make sure the runner is going (it works through queued goals one at a time)."""
    global _runner
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _runner is None or _runner.done():
        _runner = loop.create_task(_run_all())


def _may_run(g: dict[str, Any]) -> bool:
    if not g["when_away"]:
        return True
    from . import autopilot  # late import
    return autopilot.away()


# v0.91.4 (Ben: "Yes do that idea"): two threads side by side. The chat engine already keeps two lanes that share one
# memory (reuse.py), so a second thread costs no extra graphics card memory: it writes in the other lane while the
# first one writes, instead of waiting in line (the party check's games thread waited 61 s for the food list).
_active: dict[str, int] = {}  # goal id -> engine lane it writes in
_lane = contextvars.ContextVar("goal_lane", default=None)


def side_by_side() -> int:
    """How many goals may write at once: 2 when the engine has two lanes and room for them, else 1."""
    if not db.get_setting("threads_side_by_side", True):
        return 1
    st = llm.manager
    from . import reuse
    return 2 if st.state == "ready" and st.lanes == 2 and int(st.ctx or 0) >= reuse.LANE_MIN_CTX else 1


def why_one_at_a_time() -> str:
    """Why threads take turns right now, in plain words ("" when two can write at once)."""
    if side_by_side() == 2:
        return ""
    if not db.get_setting("threads_side_by_side", True):
        return "the setting is off"
    st = llm.manager
    from . import reuse
    if st.state != "ready":
        return "the chat engine wasn't ready"
    if int(st.ctx or 0) < reuse.LANE_MIN_CTX:
        return f"chat memory {int(st.ctx or 0) // 1024}K is under {reuse.LANE_MIN_CTX // 1024}K"
    if not reuse.lane_on():
        return "the side lane setting is off"
    if getattr(st, "lane_why", ""):  # v1.1.4: what the engine start itself found
        return st.lane_why
    if llm.extras_off(st.model_id or ""):
        return "this model's engine failed to start with the second lane before"
    if st.cpu_moe:
        return "part of the model sits in normal memory"
    return "no room on the graphics card for the second lane"


async def _run_in_lane(gid: str, lane: int) -> None:
    _active[gid] = lane
    _lane.set(lane)
    try:
        await run(gid)
    finally:
        _active.pop(gid, None)


async def _run_all() -> None:
    tasks: dict[str, asyncio.Task[None]] = {}
    while True:
        for gid in [k for k, t in tasks.items() if t.done()]:
            tasks.pop(gid)
        queued = [g for g in all_goals(200) if g["state"] in ("queued", "paused") and g["id"] not in tasks]
        ready = [g for g in reversed(queued) if _may_run(g)]
        room = side_by_side() - len(tasks)
        if ready and room > 0:
            free = [n for n in (0, 1) if n not in _active.values()]
            g = ready[0]
            tasks[g["id"]] = asyncio.get_running_loop().create_task(_run_in_lane(g["id"], free[0] if free else 0))
            await asyncio.sleep(0.2)  # let it mark itself running before looking again
            continue
        if not tasks and not ready:
            if not queued:
                return
            await asyncio.sleep(30)  # waiting for you to be away
            continue
        await asyncio.sleep(1.0)


def _specs(in_thread: bool = False) -> list[dict[str, Any]]:
    tools = dict(GOAL_TOOLS)
    if in_thread:  # v0.62.0 shared project memory, ask other threads, ask the project
        from . import threads
        tools.update(threads.GOAL_TOOLS)
    out = [{"type": "function", "function": {"name": n, "description": t["desc"], "parameters": t["schema"]}}
           for n, t in tools.items()]
    # v0.91.1 (Ben's project check): a thread copied its whole 2,000-word list into one write_document call, the
    # engine cut it off and the thread stopped. A thread's parts are its result, so it doesn't get write_document.
    skip = {"start_goal", *(("write_document",) if in_thread else ())}
    return out + agent.specs([n for n in agent.ACTIONS if n not in skip])


def tell(gid: str, text: str) -> None:
    """v0.61.0 a new instruction for a goal (a thread's "change it"): read at its next step. A goal that had ended
    picks up again from where it was."""
    told = db.get_setting("goal_told", {}) or {}
    told[gid] = [*(told.get(gid) or []), text[:4000]][-10:]
    db.set_setting("goal_told", told)
    g = get(gid)
    if g and g["state"] in ("done", "stopped", "error", "paused"):
        _save(gid, state="queued", error="")
        kick()


def _told(gid: str) -> list[str]:
    told = db.get_setting("goal_told", {}) or {}
    out = told.pop(gid, None) or []
    if out:
        db.set_setting("goal_told", told)
    return [f"New instruction from the user: {t}" for t in out]


def _answers(g: dict[str, Any], seen: set[str]) -> list[str]:
    out = _told(g["id"])
    for t in out:
        _log(g, "Read what you added: " + t.removeprefix("New instruction from the user: ")[:120])
    for it in inbox.answered("goal", g["id"]):
        if it["id"] not in seen:
            seen.add(it["id"])
            out.append(f"The user answered \"{it['title']}\": {it['answer']}")
    return out


async def _ensure_model(wait: float = 900.0) -> None:
    """A chat model is ready when this returns. v0.89.1 (Ben: "it was already loaded and then it tried to load
    again"): a model that is still loading, or a swap that is still running, is waited for instead of failing with
    "No chat model could be loaded"."""
    from . import images, startup  # late import
    from .vram import swapper
    end = time.monotonic() + wait
    tried = False
    while True:
        if llm.manager.status()["state"] == "ready":
            return
        if swapper.swapped_out:
            await swapper.ensure_chat(images_busy=images.manager.busy)
            return
        busy = llm.manager.status()["state"] == "loading" or swapper.lock.locked()
        if busy and time.monotonic() < end:
            await asyncio.sleep(1.0)
            continue
        if not busy and not tried and startup.can_auto_load():
            tried = True
            await startup.auto_load(delay=0)
            continue
        break
    raise llm.LoadError("No chat model could be loaded for the goal.", code="not_loaded")


async def run(gid: str) -> dict[str, Any]:
    g = get(gid)
    if not g or g["state"] in ("done", "stopped"):
        return g or {}
    conv = db.get_conversation(g["conversation_id"]) or {}
    _save(gid, state="running", error="")
    g["state"] = "running"
    _log(g, "Working on it")
    from . import threads  # late import
    msgs: list[dict[str, Any]] = [{"role": "system", "content": rules_for(g["goal"], bool(threads.by_goal(gid)))},
                                  {"role": "user", "content": f"The goal: {g['goal']}"}]
    if g["plan"] and all(s.get("done") for s in g["plan"]):  # v0.61.0 a finished thread was given something new
        msgs.append({"role": "user", "content": "Your earlier plan is all done. Read the new instruction below, add "
                     "steps for it with update_plan, do them, then call finish again."})
    elif g["plan"]:  # picking up after a pause: say where it was
        msgs.append({"role": "user", "content": "You already planned this (continue from the first step not done):\n"
                     + "\n".join(f"- [{'x' if s.get('done') else ' '}] {s['text']}" for s in g["plan"])})
    from . import threads  # late import
    in_thread = bool(threads.by_goal(gid))
    if in_thread and g["plan"] and (g.get("extra") or {}).get("said_plan") == "wait":
        say_plan(g)  # v1.1.4 a plan you started: the thread says it's starting, in its chat
    if in_thread and conv.get("project_id"):  # v0.62.0 every thread reads the shared project memory
        shared = threads.project_context(conv["project_id"])
        if shared:
            msgs.insert(1, {"role": "system", "content": shared})
    seen: set[str] = set()
    cut = 0
    restarts = 0
    crowded = 0
    idle = 0  # replies in a row with no tool call
    ctx = {"cid": g["conversation_id"], "conv": conv, "goal": gid}
    extra = g.setdefault("extra", {})
    limit_s = int(extra.get("minutes") or 0) * 60
    used0, t0, wrap = float(extra.get("used") or 0), time.time(), -1
    if limit_s:
        msgs.append({"role": "user", "content": f"You have {_left(limit_s - used0)} for this. Keep working until the "
                     "goal is really done or the time is up; don't stop early."})
    try:
        for step in range(LONG_STEPS if limit_s else MAX_STEPS):
            if limit_s:
                extra["used"] = used0 + time.time() - t0
                if extra["used"] >= limit_s:
                    wrap += 1
                    if wrap == 0:
                        extra["time_up"] = True
                        _log(g, "Time is up: wrapping up")
                        msgs.append({"role": "user", "content": "The time limit is up. Write anything that's half "
                                     "done as a short last part, then call finish with what was done and what's left."})
                    elif wrap > WRAP_STEPS:
                        _save(gid, extra=extra)
                        await _finish(g, f"Stopped at the {_left(limit_s)} time limit with {len(g['parts'])} part(s) "
                                      "written.", all_done=False)
                        return get(gid) or {}
            if gid in _stop:
                _stop.discard(gid)
                _save(gid, state="stopped", extra=extra)
                _log(g, "Stopped")
                return get(gid) or {}
            if g["when_away"] and not _may_run(g):
                _save(gid, state="paused", extra=extra)
                _log(g, "Paused: you're back. It carries on next time you're away.")
                return get(gid) or {}
            await _ensure_model()
            notes = _answers(g, seen)
            if notes:
                msgs.append({"role": "user", "content": "\n".join(notes)})
            if len(msgs) > 24:  # keep the start (rules, shared memory, goal) and the most recent steps
                head = 3 if msgs[1]["role"] == "system" else 2
                msgs = msgs[:head] + [work_notes(g)] + msgs[-20:]
                while msgs[head + 1]["role"] == "tool":
                    msgs.pop(head + 1)
            try:
                lane = _lane.get()
                reply = await llm.manager.complete_tools(msgs, _specs(in_thread), {
                    "think": False, "max_tokens": 3000, "temperature": 0.7, "many": True,
                    "extra": {"id_slot": lane} if lane is not None and len(_active) > 1 else {}})
            except llm.LoadError as e:
                if e.code == "ctx_full" and len(_active) > 1 and crowded < 3:
                    # two threads filled the shared memory: wait for the other one to finish, then do the step again
                    crowded += 1
                    _log(g, "Waiting for the other thread to make room in the chat model's memory")
                    while len(_active) > 1:
                        await asyncio.sleep(2)
                    continue
                if e.code in ("loading", "lost", "not_loaded", "engine_crashed") and restarts < 3:
                    # v0.91.2 (Ben's project check: Chapter 1 stopped with "Lost the connection" while the engine
                    # restarted): wait for the chat model and do the step again.
                    restarts += 1
                    _log(g, "The chat model was restarting; waiting for it")
                    await asyncio.sleep(2)
                    await _ensure_model()
                    continue
                # v0.91.1 a tool call too long for one reply comes back as "Failed to parse tool call arguments":
                # ask for shorter calls (twice), then finish with what's written instead of stopping with an error.
                if "parse tool call" not in str(e).lower():
                    raise
                cut += 1
                _log(g, "A step was too long and got cut off; trying it shorter")
                if cut > 2:
                    if g["parts"]:
                        await _finish(g, f"Wrote {len(g['parts'])} part(s); the last step was too long to finish.", all_done=False)
                        return get(gid) or {}
                    raise
                msgs.append({"role": "user", "content": "Your last tool call was too long and got cut off. Keep every "
                             "tool call under about 1,200 words: write long text as several write_part calls, and "
                             "never repeat text you already wrote. If everything is written, call finish."})
                continue
            calls = reply.get("tool_calls") or []
            if not calls:
                idle += 1
                said = (reply.get("content") or "").strip()
                if idle >= 3 and said:
                    # v0.96.0: a model that keeps answering in words (often "All done.") after being sent back would
                    # loop until the step limit, and old steps trimmed from view made it redo them. Wrap up instead.
                    await _finish(g, said[:600], all_done=False)
                    return get(gid) or {}
                msgs.append({"role": "assistant", "content": said})
                msgs.append({"role": "user", "content": "Carry on with the next step using the tools, or call finish."})
                if step and not said:
                    break
                continue
            idle = 0
            msgs.append({"role": "assistant", "content": reply.get("content") or "",
                         "tool_calls": [{"id": c["id"], "type": "function",
                                         "function": {"name": c["name"], "arguments": c.get("arguments") or "{}"}}
                                        for c in calls]})
            for c in calls:
                try:
                    args = json.loads(c.get("arguments") or "{}")
                    args = args if isinstance(args, dict) else {}
                except json.JSONDecodeError:
                    args = {}
                if c.get("problems"):  # v0.92.0 (batch 18, 6): hand a wrong call back instead of running it
                    from . import toolfix
                    msgs.append({"role": "tool", "tool_call_id": c["id"], "content": toolfix.retry_note(c)})
                    continue
                result = await _tool(g, c["name"], args, ctx)
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": result})
                if c["name"] == "finish" and result == "Finished.":
                    await _finish(g, str(args.get("summary") or ""))
                    return get(gid) or {}
        _save(gid, state="done", summary="Stopped after the most steps a goal may take.", extra=extra)
        await _draw(g)
        _log(g, "Stopped after the most steps a goal may take")
    except Exception as e:  # noqa: BLE001
        _save(gid, state="error", error=str(e)[:500], extra=extra)
        _log(g, f"Stopped: {str(e)[:200]}")
        autolog.record("agent", f"A big goal stopped: {str(e)[:160]}")
    return get(gid) or {}


def _left(secs: float) -> str:
    m = max(1, round(secs / 60))
    return f"{m // 60} h {m % 60} min".replace(" 0 min", "") if m >= 60 else f"{m} min"


# v0.96.0 (batch 17, 11) long jobs don't re-read: a look-up done once is remembered, and when old steps are trimmed
# from what the model sees, a short "work so far" note takes their place.
LOOKUPS = {"search_web", "search_my_chats", "my_agenda", "ask_project", "list_threads", "find_models"}


def work_notes(g: dict[str, Any]) -> dict[str, Any]:
    done = [f"- {e['text']}" for e in (g.get("log") or [])[-15:]]
    seen = list(((g.get("extra") or {}).get("seen") or {}).values())[-8:]
    text = "Work so far (older steps were trimmed; don't redo them):\n" + "\n".join(done)
    if seen:
        text += "\nLook-ups already done (use these, don't search again):\n" + "\n".join(f"- {x}" for x in seen)
    return {"role": "user", "content": text[:4000]}


def _lookup_key(name: str, args: dict[str, Any]) -> str:
    return name + ":" + json.dumps(args, sort_keys=True).lower()[:300]


# v0.96.0 (batch 17, 12) proof for "done": each step keeps what showed it was done (a part written, a tool's result),
# and finish is turned back once when steps are still open.
def _evidence(g: dict[str, Any], text: str) -> None:
    g["_ev"] = [*(g.get("_ev") or []), text[:160]][-6:]


def _mark_proof(g: dict[str, Any], before: set[str]) -> None:
    extra = g.setdefault("extra", {})
    proof = extra.setdefault("proof", {})
    newly = [st["text"] for st in g.get("plan") or [] if st.get("done") and st["text"] not in before]
    if newly and g.get("_ev"):
        for t in newly:
            proof[t] = "; ".join(g["_ev"])
        g["_ev"] = []
    _save(g["id"], extra=extra)


def proof_lines(g: dict[str, Any]) -> list[str]:
    proof = (g.get("extra") or {}).get("proof") or {}
    out = []
    for st in g.get("plan") or []:
        if not st.get("done"):
            out.append(f"- ✗ {st['text']}: not done")
        elif proof.get(st["text"]):
            out.append(f"- ✓ {st['text']}: {proof[st['text']]}")
        else:
            out.append(f"- ✓ {st['text']}: marked done, nothing of its own to show")
    return out


def _done_set(g: dict[str, Any]) -> set[str]:
    return {st["text"] for st in g.get("plan") or [] if st.get("done")}


def tick_for_part(g: dict[str, Any]) -> None:
    """Each written part ticks the next open step when the model hasn't ticked any for it (a plan of "write part 1,
    part 2…" stayed at 1/6 because the model wrote and never sent update_plan again)."""
    plan = g.get("plan") or []
    if not plan or sum(1 for s in plan if s.get("done")) >= min(len(g.get("parts") or []), len(plan)):
        return
    nxt = next((s for s in plan if not s.get("done")), None)
    if nxt:
        nxt["done"] = True
        _save(g["id"], plan=plan)


def _words(t: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in ("and", "the", "a", "of", "to", "your")]


def _needs_heading(title: str, text: str) -> bool:
    """v1.0.1 (Ben's fourth project check: the hamster guide read "## Handling" then "## Handling" again): a part
    whose text already opens with a heading for the same thing doesn't get the title put on top as well."""
    if not title:
        return False
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    m = re.match(r"\s*#{1,4}\s+(.+)", first)
    if not m:
        return True
    a, b = _words(title), _words(m.group(1))
    return not (a and b and (a[0] == b[0] or set(a) <= set(b) or set(b) <= set(a)))


async def _tool(g: dict[str, Any], name: str, args: dict[str, Any], ctx: dict[str, Any]) -> str:
    if name == "update_plan":
        steps = [{"text": str(s.get("text") or "")[:200], "done": bool(s.get("done"))}
                 for s in (args.get("steps") or []) if isinstance(s, dict) and s.get("text")][:20]
        from . import threads  # late import
        in_thread = bool(threads.by_goal(g["id"]))
        if in_thread and steps:  # v1.2.3 no "ask questions" or "split into threads" steps in a thread
            keep = set(thread_steps([st["text"] for st in steps]))
            steps = [st for st in steps if st["text"] in keep]
        refused: list[str] = []
        if steps:
            # v0.91.1 (Ben's project check: both threads ended at 1/6 and 1/7 though every part was written): a step
            # once done stays done when the model sends the plan again without the tick.
            was = {s["text"].strip().lower() for s in g["plan"] if s.get("done")}
            before = _done_set(g)
            # v1.2.3 (Ben's Pocket Tavern test: four build steps ticked off one part): a step only becomes done with
            # work of its own; one new tick per new piece of work (one with nothing new to show at most)
            room = max(1, len(g.get("_ev") or []))
            for st in steps:
                if st["text"].strip().lower() in was:
                    st["done"] = True
                elif st["done"] and in_thread:
                    if room > 0:
                        room -= 1
                    else:
                        st["done"] = False
                        refused.append(st["text"])
            g["plan"] = steps
            _save(g["id"], plan=steps)
            _mark_proof(g, before)
            done = sum(s["done"] for s in steps)
            _log(g, f"Plan: {done} of {len(steps)} steps done")
            say_plan(g)
        if refused:
            return ("Plan saved, but these steps are not ticked: each needs its own work first (its own write_part or "
                    "tool result): " + "; ".join(refused[:6]) + ".")
        return "Plan saved."
    if name == "write_part":
        text = str(args.get("text") or "").strip()
        if not text:
            return "Nothing to write."
        title = str(args.get("title") or "").strip()
        msg = db.add_message(g["conversation_id"], "assistant", (f"## {title}\n\n" if _needs_heading(title, text) else "") + text)
        g["parts"] = [*g["parts"], msg["id"]]
        _save(g["id"], parts=g["parts"])
        _evidence(g, f"wrote {title or 'part ' + str(len(g['parts']))} ({len(text.split())} words)")
        before = _done_set(g)
        tick_for_part(g)
        _mark_proof(g, before)
        _log(g, f"Wrote {title or 'a part'} ({len(text.split())} words)")
        return f"Written (part {len(g['parts'])})." + await _part_checks(g, title, text)
    if name == "ask_user":
        q = str(args.get("question") or "").strip()[:300]
        opts = [str(o)[:80] for o in (args.get("options") or [])][:5]
        inbox.add("question", q, f"From the goal: {g['goal'][:200]}", opts, ref={"handler": "goal_answer", "goal": g["id"]})
        from . import threads  # late import: v1.1.4 a thread asks in its own chat too, with the choices under it
        if threads.by_goal(g["id"]):
            db.add_message(g["conversation_id"], "assistant", f"**A question for you:** {q}"
                           + ("\n\n" + "\n".join(f"- {o}" for o in opts) if opts else "")
                           + "\n\nAnswer below. I'll carry on with what doesn't depend on it meanwhile.")
        _log(g, f"Asked you: {q}")
        return "Asked. Carry on with what doesn't depend on the answer."
    if name == "finish":
        extra = g.setdefault("extra", {})
        open_steps = [st["text"] for st in g.get("plan") or [] if not st.get("done")]
        if open_steps and not extra.get("pushed_back") and not extra.get("time_up"):
            extra["pushed_back"] = True
            _save(g["id"], extra=extra)
            _log(g, f"Asked to finish with {len(open_steps)} step(s) still open: sent back once")
            return ("Not finished yet: these steps have nothing done for them: " + "; ".join(open_steps[:8])
                    + ". Do them now, or call finish again and say in the summary why each one isn't needed.")
        from . import threads  # late import
        if threads.by_goal(g["id"]):
            more = _finish_problems(g)
            if more and extra.get("pushed_more", 0) < 2 and not extra.get("time_up"):
                extra["pushed_more"] = extra.get("pushed_more", 0) + 1
                _save(g["id"], extra=extra)
                _log(g, "Asked to finish with work missing: sent back")
                return "Not finished yet. " + " ".join(more) + " Fix this first, then call finish again."
        return "Finished."
    if name in ("save_to_project", "ask_thread", "ask_project"):
        from . import threads  # late import
        out = await threads.goal_tool(name, args, g)
        _log(g, f"{name.replace('_', ' ').capitalize()}: {out[:150]}")
        return out
    if name in agent.ACTIONS:
        a = agent.ACTIONS[name]
        extra = g.setdefault("extra", {})
        key = _lookup_key(name, args)
        if name in LOOKUPS and key in (extra.get("seen") or {}):
            _log(g, f"Skipped a repeat look-up ({name.replace('_', ' ')})")
            return "You already did this exact look-up. What it gave: " + extra["seen"][key]
        out = await agent.do(name, args, ctx)
        _log(g, f"{a['say']}: {out[:150]}")
        _evidence(g, f"{a['say'].lower()}: {out[:100]}")
        if name in LOOKUPS:
            seen = extra.setdefault("seen", {})
            seen[key] = f"{a['say']} ({json.dumps(args)[:120]}): {out[:600]}"
            while len(seen) > 30:
                seen.pop(next(iter(seen)))
            _save(g["id"], extra=extra)
        return out
    return "No such tool."


async def _draw(g: dict[str, Any]) -> int:
    """Text first, then the pictures of every part in one go."""
    from . import pictures  # late import
    conv = db.get_conversation(g["conversation_id"])
    if not conv or not pictures.setting_on(conv) or (conv.get("settings") or {}).get("selfcheck"):
        return 0  # v0.91.0 test threads (Check project chats) draw nothing
    n = 0
    for mid in get(g["id"])["parts"]:  # type: ignore[index]
        try:
            n += len(pictures.start_for_message(conv, db.get_message(mid)))
        except Exception:  # noqa: BLE001
            pass
    return n


_ASCII_BOX = re.compile(r"^[ \t]*[+|][-=+| \t\[\]\w:/.()]{20,}[+|][ \t]*$", re.M)
_PIXELS = re.compile(r"<canvas|image-rendering\s*:\s*(pixelated|crisp-edges)|<rect\b[^>]*\bwidth=[\"']?1\b", re.I)


def _pages(g: dict[str, Any]) -> list[str]:
    """The html pages a goal wrote, oldest first."""
    out = []
    for mid in g.get("parts") or []:
        m = db.get_message(mid)
        for a in artifacts.parse((m or {}).get("content") or "")["artifacts"]:
            if a.get("type") == "html" and (a.get("content") or "").strip():
                out.append(a["content"])
    return out


async def _part_checks(g: dict[str, Any], title: str, text: str) -> str:
    """v1.2.3 what a thread's part is checked for: a mockup in ASCII boxes, and a page that breaks when it's played."""
    from . import pagecheck, threads  # late import
    if not threads.by_goal(g["id"]):
        return ""
    notes = []
    pages = [a["content"] for a in artifacts.parse(text)["artifacts"] if a.get("type") == "html" and (a.get("content") or "").strip()]
    if not pages and re.search(r"mock-?up|layout|screen design|wireframe", title + "\n" + text[:400], re.I) \
            and len(_ASCII_BOX.findall(text)) >= 3:
        notes.append("This mockup is ASCII text. Write it again as an HTML page artifact that looks like the real "
                     "screen (with the pixel art drawn), as a new part.")
    extra = g.setdefault("extra", {})
    if pages and pagecheck.on():
        r = await pagecheck.check(pages[-1])
        probs = [p for p in r.get("problems") or [] if p.startswith(("Script error", "The page", "The page's"))]
        extra["page_problems"] = probs
        _save(g["id"], extra=extra)
        if probs:
            _log(g, "The page check found: " + " ".join(probs)[:200])
            notes.append("The page was opened in a browser and played, and it has problems: " + " ".join(probs)[:700]
                         + " Fix them and write the whole page again as a new part.")
        elif r.get("ran"):
            _log(g, "The page check opened and played the page: no errors")
    return (" " + " ".join(notes)) if notes else ""


def _finish_problems(g: dict[str, Any]) -> list[str]:
    """What still stops a thread from being done (v1.2.3)."""
    out = []
    extra = g.get("extra") or {}
    if extra.get("page_problems"):
        out.append("The last page still has problems: " + " ".join(extra["page_problems"])[:500])
    pages = _pages(g)
    if re.search(r"\bpixel", g.get("goal") or "", re.I) and pages and not any(_PIXELS.search(p) for p in pages):
        out.append("No pixel art was drawn: the pages have no <canvas> sprites or pixel grids.")
    if re.search(r"mock-?up", g.get("goal") or "", re.I) and len(pages) < 2 and \
            any(_ASCII_BOX.search((db.get_message(m) or {}).get("content") or "") for m in g.get("parts") or []):
        out.append("The mockup is ASCII text: show it as an HTML page that looks like the real screen.")
    return out


def _tick_covered(g: dict[str, Any]) -> None:
    """Open steps that a written part covers (most of the step's words are in it) are ticked, with that part as proof;
    the rest stay open, so the checklist says what really was done."""
    texts = [(db.get_message(m) or {}).get("content") or "" for m in g.get("parts") or []]
    proof = g.setdefault("extra", {}).setdefault("proof", {})
    for st in g.get("plan") or []:
        if st.get("done"):
            continue
        words = {w for w in re.findall(r"[a-z]{4,}", st["text"].lower())} - {"with", "that", "this", "from", "into",
                                                                              "make", "create", "build", "write", "final"}
        for i, tx in enumerate(texts, 1):
            low = tx.lower()
            hit = sum(1 for w in words if w in low)
            if words and hit >= max(2, round(len(words) * 0.6)):
                st["done"] = True
                proof[st["text"]] = f"covered in part {i}"
                break
    _save(g["id"], plan=g["plan"], extra=g["extra"])


async def _finish(g: dict[str, Any], summary: str, all_done: bool = True) -> None:
    from . import threads  # late import
    if all_done and g.get("plan") and not all(st.get("done") for st in g["plan"]):  # v0.91.1 finish = every step done
        if threads.by_goal(g["id"]):
            # v1.2.3 a thread's step is done only when something it wrote covers it (Ben's Pocket Tavern test: every
            # step ticked at the end, the pixel art one with none made)
            _tick_covered(g)
        else:
            g["plan"] = [{**st, "done": True} for st in g["plan"]]
            _save(g["id"], plan=g["plan"])
    pics = await _draw(g)
    _save(g["id"], state="done", summary=summary[:1000], extra=g.get("extra") or {})
    _log(g, "Done" + (f"; drawing {pics} pictures" if pics else ""))
    if summary:
        proof = proof_lines(g)
        db.add_message(g["conversation_id"], "assistant", f"**Goal done.** {summary}"
                       + ("\n\n**What shows each step is done**\n" + "\n".join(proof) if proof else ""))
    autolog.record("agent", f"Finished a big goal: {g['goal'][:140]}")
    _notify(g, summary)
    try:
        from . import threads  # late import: v0.61.0 result cards
        threads.on_goal_done(g, summary)
    except Exception:  # noqa: BLE001
        pass


def _notify(g: dict[str, Any], summary: str) -> None:
    if ((db.get_conversation(g["conversation_id"]) or {}).get("settings") or {}).get("selfcheck"):
        return  # v0.91.0 no pop-ups for test threads
    try:
        from . import notify  # late import (Windows pop-ups, once that part is built)
        notify.send("Burrow finished a goal", (summary or g["goal"])[:200])
    except Exception:  # noqa: BLE001
        pass


def _on_answer(item: dict[str, Any], text: str) -> str:
    try:  # v0.63.0 project decision list
        from . import threads
        threads.on_answer(item["ref"].get("goal", ""), item.get("title", ""), text)
        gg = get(item["ref"].get("goal", ""))
        if gg and threads.by_goal(gg["id"]):  # v1.1.4 the answer shows in the thread's chat, under its question
            db.add_message(gg["conversation_id"], "user", text)
    except Exception:  # noqa: BLE001
        pass
    g = get(item["ref"].get("goal", ""))
    if g and g["state"] in ("done", "error", "stopped"):
        return "The goal had already finished; the answer is noted."
    return "Passed to the goal."


inbox.on_answer("goal_answer", _on_answer)


async def resume_waiting() -> None:
    """At start: goals that were running when Burrow closed carry on (or wait for you to be away)."""
    await asyncio.sleep(30)
    for g in all_goals(200):
        if g["state"] == "running":
            _save(g["id"], state="queued")
    kick()


# ---------------- API ----------------

class GoalIn(BaseModel):
    goal: str = Field(..., min_length=3, max_length=4000)
    conversation_id: str = Field("", max_length=64)
    when_away: bool = False


@router.get("/api/goals")
def list_goals() -> dict[str, Any]:
    return {"goals": all_goals()}


@router.post("/api/goals")
async def new_goal(body: GoalIn) -> dict[str, Any]:
    return create(body.goal, body.conversation_id, body.when_away)


class TellIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


@router.post("/api/goals/{gid}/tell")
def tell_route(gid: str, body: TellIn) -> dict[str, Any]:
    """v0.96.0 (batch 17, 9) tell a running job more: read at its next step, without stopping it."""
    if not get(gid):
        raise HTTPException(404, "Goal not found")
    tell(gid, body.text)
    return get(gid) or {}


def running_in(cid: str) -> dict[str, Any] | None:
    """The goal working in this chat right now, if any."""
    if not cid:
        return None
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM goals WHERE conversation_id = ? AND state IN ('running', 'queued') "
                         "ORDER BY created_at DESC LIMIT 1", (cid,)).fetchone()
    return _row(r) if r else None


@router.get("/api/goals/{gid}")
def one(gid: str) -> dict[str, Any]:
    g = get(gid)
    if not g:
        raise HTTPException(404, "Goal not found")
    return g


@router.post("/api/goals/{gid}/stop")
def stop(gid: str) -> dict[str, Any]:
    g = get(gid)
    if not g:
        raise HTTPException(404, "Goal not found")
    if g["state"] == "running":
        _stop.add(gid)
    elif g["state"] in ("queued", "paused"):
        _save(gid, state="stopped")
    return get(gid) or {}


@router.post("/api/goals/{gid}/resume")
def resume(gid: str) -> dict[str, Any]:
    g = get(gid)
    if not g:
        raise HTTPException(404, "Goal not found")
    if g["state"] in ("stopped", "error", "paused"):
        _save(gid, state="queued", error="")
        kick()
    return get(gid) or {}


@router.delete("/api/goals/{gid}")
def delete(gid: str) -> dict[str, Any]:
    _db()
    _stop.add(gid)
    with db.tx() as conn:
        conn.execute("DELETE FROM goals WHERE id = ?", (gid,))
    return {"ok": True}
