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
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import agent, autolog, db, inbox, llm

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
        _ready = True


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    for k in ("plan", "log", "parts"):
        d[k] = json.loads(d[k] or "[]")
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
    for k in ("plan", "log", "parts"):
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


def create(goal: str, cid: str = "", when_away: bool = False, draft: bool = False) -> dict[str, Any]:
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
    if draft:
        try:
            asyncio.get_running_loop().create_task(_write_plan(gid))
        except RuntimeError:
            _save(gid, state="draft")
        return get(gid) or {}
    autolog.record("agent", f"Started a big goal{' (only while you are away)' if when_away else ''}: {goal[:140]}")
    kick()
    return get(gid) or {}


PLAN_PROMPT = ("Plan this goal as 3 to 10 short steps, one per line, nothing else (no numbers, no bullets, no "
               "explanations). Each step is one thing you will make or do, in order. Pictures come last, in one step.")


def parse_plan(text: str) -> list[str]:
    import re
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)]|step \d+:?)\s*", "", ln, flags=re.I).strip() for ln in (text or "").splitlines()]
    return [ln[:300] for ln in lines if len(ln) > 2][:20]


async def _write_plan(gid: str) -> None:
    """The plan, written before anything runs, so you can change it first (it costs one short reply)."""
    g = get(gid)
    if not g:
        return
    steps: list[str] = []
    try:
        await _ensure_model()
        out: list[str] = []
        async for ev in llm.manager.chat_stream([{"role": "system", "content": PLAN_PROMPT},
                                                 {"role": "user", "content": g["goal"]}],
                                                {"think": False, "max_tokens": 500, "temperature": 0.4}):
            if ev["type"] == "content":
                out.append(ev["text"])
        steps = parse_plan("".join(out))
    except Exception as e:  # noqa: BLE001 - an empty plan you can fill in yourself is still useful
        _save(gid, error=f"Couldn't write a plan: {str(e)[:200]}")
    _save(gid, state="draft", plan=[{"text": t, "done": False} for t in steps])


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
    msgs: list[dict[str, Any]] = [{"role": "system", "content": RULES},
                                  {"role": "user", "content": f"The goal: {g['goal']}"}]
    if g["plan"] and all(s.get("done") for s in g["plan"]):  # v0.61.0 a finished thread was given something new
        msgs.append({"role": "user", "content": "Your earlier plan is all done. Read the new instruction below, add "
                     "steps for it with update_plan, do them, then call finish again."})
    elif g["plan"]:  # picking up after a pause: say where it was
        msgs.append({"role": "user", "content": "You already planned this (continue from the first step not done):\n"
                     + "\n".join(f"- [{'x' if s.get('done') else ' '}] {s['text']}" for s in g["plan"])})
    from . import threads  # late import
    in_thread = bool(threads.by_goal(gid))
    if in_thread and conv.get("project_id"):  # v0.62.0 every thread reads the shared project memory
        shared = threads.project_context(conv["project_id"])
        if shared:
            msgs.insert(1, {"role": "system", "content": shared})
    seen: set[str] = set()
    cut = 0
    restarts = 0
    crowded = 0
    ctx = {"cid": g["conversation_id"], "conv": conv, "goal": gid}
    try:
        for step in range(MAX_STEPS):
            if gid in _stop:
                _stop.discard(gid)
                _save(gid, state="stopped")
                _log(g, "Stopped")
                return get(gid) or {}
            if g["when_away"] and not _may_run(g):
                _save(gid, state="paused")
                _log(g, "Paused: you're back. It carries on next time you're away.")
                return get(gid) or {}
            await _ensure_model()
            notes = _answers(g, seen)
            if notes:
                msgs.append({"role": "user", "content": "\n".join(notes)})
            if len(msgs) > 24:  # keep the start (rules, shared memory, goal) and the most recent steps
                head = 3 if msgs[1]["role"] == "system" else 2
                msgs = msgs[:head] + msgs[-20:]
                while msgs[head]["role"] == "tool":
                    msgs.pop(head)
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
                msgs.append({"role": "assistant", "content": reply.get("content") or ""})
                msgs.append({"role": "user", "content": "Carry on with the next step using the tools, or call finish."})
                if step and not reply.get("content"):
                    break
                continue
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
                if c["name"] == "finish":
                    await _finish(g, str(args.get("summary") or ""))
                    return get(gid) or {}
        _save(gid, state="done", summary="Stopped after the most steps a goal may take.")
        await _draw(g)
        _log(g, "Stopped after the most steps a goal may take")
    except Exception as e:  # noqa: BLE001
        _save(gid, state="error", error=str(e)[:500])
        _log(g, f"Stopped: {str(e)[:200]}")
        autolog.record("agent", f"A big goal stopped: {str(e)[:160]}")
    return get(gid) or {}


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


async def _tool(g: dict[str, Any], name: str, args: dict[str, Any], ctx: dict[str, Any]) -> str:
    if name == "update_plan":
        steps = [{"text": str(s.get("text") or "")[:200], "done": bool(s.get("done"))}
                 for s in (args.get("steps") or []) if isinstance(s, dict) and s.get("text")][:20]
        if steps:
            # v0.91.1 (Ben's project check: both threads ended at 1/6 and 1/7 though every part was written): a step
            # once done stays done when the model sends the plan again without the tick.
            was = {s["text"].strip().lower() for s in g["plan"] if s.get("done")}
            for st in steps:
                st["done"] = st["done"] or st["text"].strip().lower() in was
            g["plan"] = steps
            _save(g["id"], plan=steps)
            done = sum(s["done"] for s in steps)
            _log(g, f"Plan: {done} of {len(steps)} steps done")
        return "Plan saved."
    if name == "write_part":
        text = str(args.get("text") or "").strip()
        if not text:
            return "Nothing to write."
        title = str(args.get("title") or "").strip()
        msg = db.add_message(g["conversation_id"], "assistant", (f"## {title}\n\n" if title else "") + text)
        g["parts"] = [*g["parts"], msg["id"]]
        _save(g["id"], parts=g["parts"])
        tick_for_part(g)
        _log(g, f"Wrote {title or 'a part'} ({len(text.split())} words)")
        return f"Written (part {len(g['parts'])})."
    if name == "ask_user":
        q = str(args.get("question") or "").strip()[:300]
        opts = [str(o)[:80] for o in (args.get("options") or [])][:5]
        inbox.add("question", q, f"From the goal: {g['goal'][:200]}", opts, ref={"handler": "goal_answer", "goal": g["id"]})
        _log(g, f"Asked you: {q}")
        return "Asked. Carry on with what doesn't depend on the answer."
    if name == "finish":
        return "Finished."
    if name in ("save_to_project", "ask_thread", "ask_project"):
        from . import threads  # late import
        out = await threads.goal_tool(name, args, g)
        _log(g, f"{name.replace('_', ' ').capitalize()}: {out[:150]}")
        return out
    if name in agent.ACTIONS:
        a = agent.ACTIONS[name]
        out = await agent.do(name, args, ctx)
        _log(g, f"{a['say']}: {out[:150]}")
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


async def _finish(g: dict[str, Any], summary: str, all_done: bool = True) -> None:
    if all_done and g.get("plan") and not all(st.get("done") for st in g["plan"]):  # v0.91.1 finish = every step done
        g["plan"] = [{**st, "done": True} for st in g["plan"]]
        _save(g["id"], plan=g["plan"])
    pics = await _draw(g)
    _save(g["id"], state="done", summary=summary[:1000])
    _log(g, "Done" + (f"; drawing {pics} pictures" if pics else ""))
    if summary:
        db.add_message(g["conversation_id"], "assistant", f"**Goal done.** {summary}")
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
