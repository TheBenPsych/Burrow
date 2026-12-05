"""v0.61.0 Projects with a coordinator and threads (part 1).

A project can have a coordinator: one chat on the left that you talk to. It starts threads for pieces of work, talks
to them and tells you what they did. The threads show on the right as cards with their progress.

- A thread is a chat in the project plus a big goal working through it (goals.py). Its plan is the thread's live
  checklist, and what it writes lands in the thread's chat.
- "Waiting on you": a thread that needs an answer puts one question on the stack at the top of the threads list.
  Answer it there and the thread carries on.
- Result cards: when a thread finishes, its result shows as a card on the right, and the coordinator's chat gets a
  short note with what it made.
- New thread from anything: a message, highlighted words or a plain ask can start a thread.
- Pause, stop or change a thread: pause keeps its place, stop ends it, change sends it a new instruction (it reads it
  at its next step, or starts again from where it was if it had stopped).
Threads run one at a time on the chat model (the goal runner's line), so the graphics card is never shared out.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db, goals, inbox

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    goal_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    ask TEXT NOT NULL DEFAULT '',
    hold TEXT NOT NULL DEFAULT '',
    from_ref TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_threads_project ON threads(project_id, created_at);
"""
_ready = False


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


def _raw(tid: str) -> dict[str, Any] | None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM threads WHERE id = ?", (tid,)).fetchone()
    return dict(r) if r else None


def _set(tid: str, **kw: Any) -> None:
    kw["updated_at"] = time.time()
    cols = ", ".join(f"{k} = ?" for k in kw)
    with db.tx() as conn:
        conn.execute(f"UPDATE threads SET {cols} WHERE id = ?", (*kw.values(), tid))


# ---------------------------------------------------------------------------------------------- coordinator

def is_coordinator(conv: dict[str, Any] | None) -> bool:
    return bool(conv and (conv.get("settings") or {}).get("coordinator"))


def thread_of(conv: dict[str, Any] | None) -> str:
    return str(((conv or {}).get("settings") or {}).get("thread") or "")


def coordinator(pid: str) -> dict[str, Any]:
    """The project's coordinator chat (made the first time)."""
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, "Project not found")
    for c in db.list_conversations(pid):
        if is_coordinator(c):
            return c
    conv = db.create_conversation("Coordinator", None, "", project_id=pid)
    return db.update_conversation(conv["id"], {"settings": {"coordinator": True, "kind": "assistant"}}) or conv


def coordinator_id(pid: str) -> str:
    for c in db.list_conversations(pid):
        if is_coordinator(c):
            return c["id"]
    return ""


COORD_RULES = (
    "You are this project's coordinator. The user talks to you here; the work itself happens in threads (each one a "
    "piece of work that runs on its own, with a checklist). Start a thread with start_thread for any piece of work "
    "that takes more than one reply (a chapter, a set of characters, a document, pictures for a scene). Split a big "
    "ask into a few threads. Send a running thread a change with message_thread. Answer quick questions yourself. "
    "Keep replies short: say which threads you started or changed, and what is waiting on the user.")


def coordinator_note(pid: str) -> str:
    rows = list_threads(pid)
    lines = []
    for t in rows[:20]:
        lines.append(f"- \"{t['title']}\" ({t['state_label']}, {t['done']}/{t['total']} steps)"
                     + (f": {t['summary'][:160]}" if t.get("summary") else ""))
    waiting = waiting_on_you(pid)
    if waiting:
        lines.append("Waiting on the user: " + "; ".join(f"{w['thread_title']}: {w['title']}" for w in waiting[:5]))
    return COORD_RULES + "\n\nThreads in this project:\n" + ("\n".join(lines) if lines else "(none yet)")


# ---------------------------------------------------------------------------------------------- threads

LABELS = {"draft": "Plan ready", "planning": "Planning", "queued": "In line", "running": "Working", "paused": "Paused",
          "stopped": "Stopped", "done": "Done", "error": "Stopped by a problem"}


def _view(t: dict[str, Any]) -> dict[str, Any]:
    g = goals.get(t["goal_id"]) if t["goal_id"] else None
    plan = (g or {}).get("plan") or []
    state = (g or {}).get("state", "queued")
    if t["hold"] == "paused" and state in ("stopped", "queued"):
        state = "paused"
    elif t["hold"] == "stopped":
        state = "stopped"
    waits = [i for i in inbox.items("open", 200) if (i["ref"] or {}).get("goal") == t["goal_id"] and t["goal_id"]]
    log = (g or {}).get("log") or []
    return {"id": t["id"], "project_id": t["project_id"], "conversation_id": t["conversation_id"], "goal_id": t["goal_id"],
            "title": t["title"], "ask": t["ask"], "state": state, "state_label": "Waiting on you" if waits and state not in ("done", "stopped") else LABELS.get(state, state),
            "plan": plan, "done": sum(1 for s in plan if s.get("done")), "total": len(plan),
            "last": log[-1]["text"] if log else "", "summary": (g or {}).get("summary", ""), "error": (g or {}).get("error", ""),
            "waiting": len(waits), "created_at": t["created_at"], "updated_at": max(t["updated_at"], (g or {}).get("updated_at", 0))}


def get(tid: str) -> dict[str, Any] | None:
    t = _raw(tid)
    return _view(t) if t else None


def list_threads(pid: str) -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM threads WHERE project_id = ? ORDER BY created_at DESC", (pid,))]
    return [_view(r) for r in rows]


def by_goal(gid: str) -> dict[str, Any] | None:
    _db()
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM threads WHERE goal_id = ?", (gid,)).fetchone()
    return dict(r) if r else None


def find(pid: str, name: str) -> dict[str, Any] | None:
    name = name.strip().lower()
    rows = list_threads(pid)
    return next((t for t in rows if t["title"].lower() == name), None) or \
        next((t for t in rows if name and name in t["title"].lower()), None)


def start(pid: str, title: str, ask: str, from_ref: str = "", plan_first: bool | None = None) -> dict[str, Any]:
    """A new thread: a chat in the project and a goal that works through it."""
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    ask = ask.strip()
    if not ask:
        raise HTTPException(400, "Say what the thread should do.")
    title = (title.strip() or ask)[:80]
    _db()
    conv = db.create_conversation(title, None, "", project_id=pid)
    tid, now = db.new_id(), time.time()
    db.update_conversation(conv["id"], {"settings": {"thread": tid}})
    with db.tx() as conn:
        conn.execute("INSERT INTO threads (id, project_id, conversation_id, title, ask, from_ref, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?)", (tid, pid, conv["id"], title, ask[:4000], from_ref[:200], now, now))
    db.add_message(conv["id"], "user", ask)
    first = bool(db.get_setting("plan_first", True)) if plan_first is None else plan_first
    g = goals.create(ask, conv["id"], draft=first)
    _set(tid, goal_id=g["id"])
    _coord_say(pid, f"Started a thread: **{title}**" + (" (its plan is ready to check first)" if first else ""))
    return get(tid) or {}


def _coord_say(pid: str, text: str) -> None:
    cid = coordinator_id(pid)
    if cid:
        db.add_message(cid, "assistant", text)


def pause(tid: str) -> dict[str, Any]:
    t = _need(tid)
    goals.stop(t["goal_id"]) if t["goal_id"] else None
    _set(tid, hold="paused")
    return get(tid) or {}


def resume(tid: str) -> dict[str, Any]:
    t = _need(tid)
    _set(tid, hold="")
    g = goals.get(t["goal_id"]) or {}
    if g.get("state") in ("draft", "planning"):
        goals.start_draft(t["goal_id"])
    elif g.get("state") in ("stopped", "error", "paused"):
        goals.resume(t["goal_id"])
    return get(tid) or {}


def stop(tid: str) -> dict[str, Any]:
    t = _need(tid)
    if t["goal_id"]:
        goals.stop(t["goal_id"])
    _set(tid, hold="stopped")
    return get(tid) or {}


def change(tid: str, text: str) -> dict[str, Any]:
    """A new instruction: read at the thread's next step; a thread that had ended picks up again."""
    t = _need(tid)
    text = text.strip()
    if not text:
        raise HTTPException(400, "Write the change first.")
    db.add_message(t["conversation_id"], "user", text)
    if t["goal_id"]:
        goals.tell(t["goal_id"], text)
    if t["hold"] == "stopped":
        _set(tid, hold="")
    return get(tid) or {}


def _need(tid: str) -> dict[str, Any]:
    t = _raw(tid)
    if not t:
        raise HTTPException(404, "Thread not found")
    return t


def waiting_on_you(pid: str) -> list[dict[str, Any]]:
    """Questions threads asked, newest first, for the stack at the top of the threads list."""
    by = {t["goal_id"]: t for t in list_threads(pid) if t["goal_id"]}
    out = []
    for i in inbox.items("open", 300):
        ref = i.get("ref") or {}
        t = by.get(str(ref.get("goal") or ""))
        if t:
            out.append({**i, "thread_id": t["id"], "thread_title": t["title"]})
    return out


def forget_project(pid: str) -> None:
    for t in list_threads(pid):
        if t["goal_id"] and t["state"] in ("running", "queued", "paused"):
            goals.stop(t["goal_id"])
    with db.tx() as conn:
        conn.execute("DELETE FROM threads WHERE project_id = ?", (pid,))


def on_goal_done(g: dict[str, Any], summary: str) -> None:
    """Result card: the coordinator says what the thread made."""
    t = by_goal(g["id"])
    if not t:
        return
    _coord_say(t["project_id"], f"**{t['title']}** is done. {summary}".strip())


# ---------------------------------------------------------------------------------------------- coordinator tools

async def _a_start(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    pid = (ctx.get("conv") or {}).get("project_id") or ""
    if not pid:
        return "This chat isn't in a project, so it can't start threads."
    t = start(pid, str(args.get("title") or ""), str(args.get("ask") or args.get("goal") or ""),
              from_ref=f"coordinator:{ctx.get('cid', '')}")
    return f"Started the thread \"{t['title']}\"." + (" Its plan is ready for the user to check." if t["state"] in ("draft", "planning") else "")


async def _a_message(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    pid = (ctx.get("conv") or {}).get("project_id") or ""
    t = find(pid, str(args.get("thread") or "")) if pid else None
    if not t:
        return "No thread by that name in this project."
    change(t["id"], str(args.get("message") or ""))
    return f"Sent to \"{t['title']}\"."


async def _a_list(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    pid = (ctx.get("conv") or {}).get("project_id") or ""
    return coordinator_note(pid).split("\n\n", 1)[-1] if pid else "Not in a project."


ACTIONS = {
    "start_thread": {"fn": _a_start, "changes": False, "coordinator": True, "say": "Starting a thread",
                     "desc": "Start a thread: a piece of work that runs on its own in this project, with a checklist.",
                     "params": {"title": "string (2 to 6 words)", "ask": "string (what the thread should do, in full)"},
                     "required": ["title", "ask"]},
    "message_thread": {"fn": _a_message, "changes": False, "coordinator": True, "say": "Telling a thread",
                       "desc": "Send a running or finished thread a change or a new instruction.",
                       "params": {"thread": "string (the thread's title)", "message": "string"},
                       "required": ["thread", "message"]},
    "list_threads": {"fn": _a_list, "changes": False, "coordinator": True, "say": "Checking the threads",
                     "desc": "See every thread in this project, how far each is, and what waits on the user.",
                     "params": {}, "required": []},
}


# ---------------------------------------------------------------------------------------------- API

@router.get("/api/projects/{pid}/threads")
def api_list(pid: str) -> dict[str, Any]:
    return {"threads": list_threads(pid), "waiting": waiting_on_you(pid), "coordinator_id": coordinator_id(pid)}


@router.post("/api/projects/{pid}/coordinator")
def api_coordinator(pid: str) -> dict[str, Any]:
    return coordinator(pid)


class ThreadIn(BaseModel):
    title: str = Field("", max_length=120)
    ask: str = Field(..., min_length=1, max_length=8000)
    from_ref: str = Field("", max_length=200)
    plan_first: bool | None = None


@router.post("/api/projects/{pid}/threads")
def api_start(pid: str, body: ThreadIn) -> dict[str, Any]:
    t = start(pid, body.title, body.ask, body.from_ref, body.plan_first)
    goals.kick()
    return t


@router.get("/api/threads/{tid}")
def api_get(tid: str) -> dict[str, Any]:
    t = get(tid)
    if not t:
        raise HTTPException(404, "Thread not found")
    return t


class ActIn(BaseModel):
    action: str = Field(..., pattern="^(pause|resume|stop|change|plan)$")
    text: str = Field("", max_length=4000)
    steps: list[str] | None = Field(None, max_length=20)


def start_plan(tid: str, steps: list[str]) -> dict[str, Any]:
    """The checked plan: saved and started (edit the plan before it starts)."""
    t = _need(tid)
    if t["goal_id"]:
        goals.set_plan(t["goal_id"], steps)
        goals.start_draft(t["goal_id"])
    return get(tid) or {}


@router.post("/api/threads/{tid}/act")
def api_act(tid: str, body: ActIn) -> dict[str, Any]:
    out = {"pause": pause, "resume": resume, "stop": stop}.get(body.action)
    if body.action == "plan":
        t = start_plan(tid, body.steps or [])
    else:
        t = out(tid) if out else change(tid, body.text)
    goals.kick()
    return t
