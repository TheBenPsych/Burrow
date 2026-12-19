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

import re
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
            cols = {r[1] for r in conn.execute("PRAGMA table_info(threads)")}
            for col, kind in (("after_id", "TEXT NOT NULL DEFAULT ''"), ("aside_until", "REAL NOT NULL DEFAULT 0"),
                              ("pair", "TEXT NOT NULL DEFAULT ''"), ("way", "TEXT NOT NULL DEFAULT ''"),
                              ("folded", "INTEGER NOT NULL DEFAULT 0"), ("made_notes", "TEXT NOT NULL DEFAULT '[]'")):
                if col not in cols:  # v0.62.0 handoffs, set aside, try two ways
                    conn.execute(f"ALTER TABLE threads ADD COLUMN {col} {kind}")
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
    "Keep replies short: say which threads you started or changed, and what is waiting on the user. Never write the "
    "work itself in your reply (no chapters, guides or scenes): the threads write it. Only say a thread started or "
    "changed when Burrow's tool results show it. When asked which piece is quickest, cheapest, longest or the like, "
    "list each one's number first, then pick by those numbers.")

# v0.91.1 (Ben's first project check): the coordinator wrote a story itself, made characters itself, and twice said
# "Starting a thread" without starting one. It now gets only light tools and its own short rules, and Burrow starts
# the thread itself when the model still doesn't.
HANDS_OFF = {"write_document", "make_character", "make_song", "start_goal", "new_project", "train_look", "make_tool",
             "run_my_tool", "page_job"}
THREAD_TOOLS = {"start_thread", "split_into_threads", "try_two_ways", "message_thread"}
GATHER_RULES = (
    "You are this project's coordinator, choosing tools before you reply. Threads do the work; you don't. For any ask "
    "to write, make, plan or create something longer than a short answer (a story, chapters, a guide, characters, a "
    "list with amounts, games with rules), call split_into_threads: one thread per separate piece, or a single "
    "thread for one piece. When a later piece needs an earlier one (characters, then a scene using them; an outline, "
    "then chapters; first X, then Y), set in_order true and list BOTH pieces in the same call: never start only the "
    "first. Split only into separate pieces the user asked for: one list or document with sections (grouped by "
    "person, by day, by room) is ONE thread, and use at most 3 threads unless the user names more pieces. Never add a "
    "thread only to assemble, combine or format the others' pieces: their parts already show in the project. When the "
    "user changes or adds to work a thread is doing or did, call "
    "message_thread with that thread's title and the change. For a quick question or a question about what the "
    "threads made, use no tool or ask_project. Never put the work itself in a tool call. When the user asks you to "
    "ask them questions first, put ALL of them on ONE ask_choice card (the first in question, the rest in more) and "
    "start no thread until the answers come back; then start the threads with the answers in their asks.")


_THEN = re.compile(r"\b(and )?then\b|\bafter that\b|\busing (those|these|them|that|it)\b|\bmust wait\b|\bshould wait\b",
                   re.I)


# v1.2.3 (Ben's Pocket Tavern test: "Ask me 3 questions first" got one question, a thread started with defaults for
# the other two, and "next question coming" never came)
_QFIRST = re.compile(r"\b(ask|give) me (\d+|a few|some|one|two|three|four|five|a couple of)\s+(\w+\s+)?questions?\b", re.I)


def questions_first(question: str) -> bool:
    return bool(_QFIRST.search(question or ""))


def pending_ask(pid: str, answers: str) -> str:
    """The user's earlier ask that wanted questions first, with these answers, when no thread was started since."""
    msgs = [m for m in db.list_messages(coordinator_id(pid)) if m["role"] in ("user", "assistant")]
    users = [i for i, m in enumerate(msgs) if m["role"] == "user"]
    if len(users) < 2:
        return ""
    prev_i = users[-2]
    prev = msgs[prev_i]["content"]
    if not (questions_first(prev) and _WORK.search(prev)):
        return ""
    if any(m["role"] == "assistant" and m["content"].startswith("Started a thread") for m in msgs[prev_i:]):
        return ""
    return f"{prev}\n\nThe user's answers to the questions: {answers.strip()}"


def coordinator_tools(question: str = "") -> list[str]:
    """v0.96.1 (Ben's project check: "first 5 facts, then a story using them" started only the facts thread): an ask
    with pieces in order gets split_into_threads only, so both pieces start, chained."""
    from . import agent  # late import (agent imports this module)
    skip = HANDS_OFF | ({"start_thread"} if _THEN.search(question or "") and _WORK.search(question or "") else set())
    if questions_first(question):  # the questions come first: no thread until they're answered
        skip |= {"start_thread", "split_into_threads", "try_two_ways"}
    return [n for n in agent.ACTIONS if n not in skip]


_WORK = re.compile(r"\b(write|make|create|draft|design|plan|build|draw|compose|outline|come up with|put together|"
                   r"generate|prepare|invent)\b", re.I)
_ASKING = re.compile(r"^\s*(quick question\b.*|what|which|who|when|where|why|how (many|much|long|often)|is|are|was|were|"
                     r"does|did|do you)\b", re.I)
_CHANGE = re.compile(r"^\s*(change|also|add|update|edit|fix|instead|actually|make (it|the|them)|for the|in the|"
                     r"please (change|add|update))\b|\bchange (for|to) the\b", re.I)


def missed(question: str, pid: str) -> str:
    """What the coordinator should have done with a thread tool: "work", "change" or ""."""
    q = (question or "").strip()
    if not q or not pid:
        return ""
    if questions_first(q):
        return "ask"
    if pending_ask(pid, q):
        return "work"  # the answers to the questions asked first: now the work starts
    rows = list_threads(pid)
    if _CHANGE.search(q) and rows:
        return "change"
    if (any(t["state"] in ("draft", "planning") for t in rows) and len(q.split()) <= 8 and "?" not in q
            and not _ASKING.search(q) and not _NO.search(q) and (_GO.search(q) or _picked_card(pid, q))):
        return "start"  # v1.1.4 a short go-ahead ("Design document first", "yes, go") while a plan waits for Start
    if _WORK.search(q) and not _ASKING.search(q) and len(q.split()) >= 5:
        return "work"
    return ""


_GO = re.compile(r"\b(yes|yeah|yep|yup|go|start|ok|okay|sure|good|great|perfect|do it|proceed|approved?|fine|"
                 r"let'?s)\b", re.I)


def _picked_card(pid: str, q: str) -> bool:
    """The message is one of the options on a choice card in this project's coordinator chat (a tap)."""
    from . import flows  # late import
    cid, want = coordinator_id(pid), q.strip().lower()
    for f in flows._all().values():
        if f.get("conversation_id") == cid and f.get("kind") == "choice":
            if any(str(o.get("label") or "").strip().lower() == want for o in (f.get("data") or {}).get("options") or []):
                return True
    return False


_NO = re.compile(r"\b(no|not|don't|dont|wait|hold|stop|later|cancel|never)\b", re.I)

NUDGE = {"ask": "(Burrow: the user asked for questions first. Call ask_choice ONCE with every question on the same "
                "card: the first in question and options, the others in more (each with its own question and "
                "options). Start no thread yet: the work starts when the answers come back.)",
         "work": "(Burrow: this message asks for a piece of work, and no thread was started. Start it now with "
                 "split_into_threads: one thread per separate piece, in_order true when a later piece needs an earlier "
                 "one.)",
         "change": "(Burrow: this message changes a thread's work, and no thread was told. Send it now with "
                   "message_thread, naming the thread.)",
         "start": "(Burrow: a thread's plan is waiting for Start and this message reads as the user's go-ahead. If it "
                  "is, call message_thread for that thread with start true and the user's pick as the message.)"}
NUDGE_TOOLS = {"ask": ["ask_choice"], "work": ["split_into_threads", "start_thread"], "change": ["message_thread"], "start": ["message_thread"]}

_VERB = (r"(write|make|create|draft|design|plan|build|draw|compose|outline|come up with|put together|generate|prepare|"
         r"invent|code|program)")
# v1.2.3 (Ben's Pocket Tavern test: "Plan and build a small browser game" became the thread "And build a small
# browser game"): every leading verb goes, "plan and build", "design, then make" too
_LEAD = re.compile(r"^\s*(please |can you |could you |i need you to |help me |i want you to |i'd like you to )*"
                   + _VERB + r"((,| and| then| and then|,? then)\s+" + _VERB + r")*( me| us)?\s+(a |an |the |some |my )?", re.I)
_TAIL = {"a", "an", "the", "for", "to", "of", "and", "with", "in", "on", "about", "my", "your", "at", "by"}


def title_from(question: str) -> str:
    """A short thread title from the ask: "Write a beginner's guide to caring for a pet hamster, in four…" ->
    "Beginner's guide to caring"."""
    first = re.split(r"[,.;:!?\n]", _LEAD.sub("", question.strip(), 1), 1)[0]
    words = first.split()[:6]
    while words and words[-1].lower() in _TAIL:
        words.pop()
    t = " ".join(words) or "New piece of work"
    return clean_title(t)


def clean_title(t: str) -> str:
    """No title starts with "And", "Then" or "Also" (they read like half a sentence)."""
    t = re.sub(r"^\s*(and|then|also|and then|so)\b[\s,]*", "", t.strip(), flags=re.I).strip() or t.strip()
    return t[:1].upper() + t[1:] if t else t


def fallback(kind: str, pid: str, question: str) -> str:
    """The model still used no thread tool: Burrow does what it should have."""
    if kind == "ask":
        return ""  # only the model can write the questions
    if kind == "work":
        question = pending_ask(pid, question) or question
        t = start(pid, title_from(question), question, from_ref="coordinator-net")
        return f"Started the thread \"{t['title']}\"."
    rows = list_threads(pid)
    if kind == "start":
        waiting = [t for t in rows if t["state"] in ("draft", "planning")]
        if not waiting:
            return ""
        t = max(waiting, key=lambda x: x.get("updated_at") or 0)
        change(t["id"], question, start_now=True)
        return f"Sent to \"{t['title']}\", and its plan started."
    if not rows:
        return ""
    words = {w for w in re.findall(r"\w{4,}", question.lower())}
    best = max(rows, key=lambda t: (len(words & set(re.findall(r"\w{4,}", (t["title"] + " " + (t.get("ask") or "")).lower()))),
                                    t.get("updated_at") or 0))
    change(best["id"], question)
    return f"Sent to \"{best['title']}\"."


def coordinator_note(pid: str) -> str:
    rows = list_threads(pid)
    lines = []
    for t in rows[:20]:
        lines.append(f"- \"{t['title']}\" ({t['state_label']}"
                     + (": waits for the user to press Start or say go" if t["state"] in ("draft", "planning") else "")
                     + f", {t['done']}/{t['total']} steps)"
                     + (f": {t['summary'][:160]}" if t.get("summary") else ""))
    waiting = waiting_on_you(pid)
    if waiting:
        lines.append("Waiting on the user: " + "; ".join(f"{w['thread_title']}: {w['title']}" for w in waiting[:5]))
    return COORD_RULES + "\n\nThreads in this project:\n" + ("\n".join(lines) if lines else "(none yet)")


def cpu_rules(pid: str) -> str:
    """v0.62.0 the coordinator on the small helper model (the graphics card is busy): no tool calls, so it starts
    threads with plain lines that Burrow turns into real ones."""
    from .context import project_about  # late import (v0.78.4: the quick coordinator knows the project too)
    about = project_about(db.get_project(pid))
    return ((about + "\n\n" if about else "") + coordinator_note(pid) + "\n\nTo start a thread, end your reply with one line per thread, exactly like:\n"
            "START THREAD: short title | what the thread should do, in full\nOnly start threads the user asked for.")


def apply_cpu_reply(pid: str, text: str) -> str:
    import re
    keep, made = [], []
    for line in text.splitlines():
        m = re.match(r"\s*START THREAD:\s*(.+?)\s*\|\s*(.+)$", line, re.I)
        if m:
            try:
                made.append(start(pid, m.group(1), m.group(2), from_ref="coordinator-cpu")["title"])
            except HTTPException:
                pass
        else:
            keep.append(line)
    out = "\n".join(keep).strip()
    if made:
        goals.kick()
        out += "\n\nStarted: " + ", ".join(f"**{t}**" for t in made)
    return out


# ---------------------------------------------------------------------------------------------- threads

LABELS = {"after": "Waits for another thread", "aside": "Set aside", "undone": "Undone", "draft": "Plan ready", "planning": "Planning", "queued": "In line", "running": "Working", "paused": "Paused",
          "stopped": "Stopped", "done": "Done", "error": "Stopped by a problem"}


def _view(t: dict[str, Any]) -> dict[str, Any]:
    g = goals.get(t["goal_id"]) if t["goal_id"] else None
    plan = (g or {}).get("plan") or []
    state = (g or {}).get("state", "queued")
    if t["hold"] == "paused" and state in ("stopped", "queued"):
        state = "paused"
    elif t["hold"] == "stopped":
        state = "stopped"
    elif t["hold"] == "aside":
        state = "aside"
    elif t["hold"] == "undone":
        state = "undone"
    elif not t["goal_id"] and t.get("after_id"):
        state = "after"
    waits = [i for i in inbox.items("open", 200) if (i["ref"] or {}).get("goal") == t["goal_id"] and t["goal_id"]]
    log = (g or {}).get("log") or []
    return {"id": t["id"], "project_id": t["project_id"], "conversation_id": t["conversation_id"], "goal_id": t["goal_id"],
            "title": t["title"], "ask": t["ask"], "state": state, "state_label": "Waiting on you" if waits and state not in ("done", "stopped") else LABELS.get(state, state),
            "plan": plan, "done": sum(1 for s in plan if s.get("done")), "total": len(plan),
            "last": log[-1]["text"] if log else "", "summary": (g or {}).get("summary", ""), "error": (g or {}).get("error", ""),
            "waiting": len(waits), "after_id": t.get("after_id", ""), "aside_until": t.get("aside_until", 0),
            "pair": t.get("pair", ""), "way": t.get("way", ""), "folded": bool(t.get("folded")), "line": _line_pos(t["goal_id"]) if state == "queued" else 0,
            "created_at": t["created_at"], "updated_at": max(t["updated_at"], (g or {}).get("updated_at", 0))}


def get(tid: str) -> dict[str, Any] | None:
    t = _raw(tid)
    return _view(t) if t else None


def list_threads(pid: str) -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM threads WHERE project_id = ? ORDER BY created_at DESC", (pid,))]
    now = time.time()
    for r in rows:  # v0.62.0 a thread set aside comes back when its days are up
        if r["hold"] == "aside" and r.get("aside_until") and r["aside_until"] <= now:
            _set(r["id"], hold="paused", aside_until=0)
            r["hold"], r["aside_until"] = "paused", 0
            _coord_say(pid, f"**{r['title']}** is back from being set aside. Press Carry on when you want it to go on.")
    return [_view(r) for r in rows]


def _line_pos(gid: str) -> int:
    """Place in the graphics card line: threads take turns on the chat model, one at a time."""
    if not gid:
        return 0
    queued = [g["id"] for g in reversed(goals.all_goals(200)) if g["state"] == "queued"]
    return queued.index(gid) + 1 if gid in queued else 0


def card_line() -> dict[str, Any]:
    """Who has the graphics card now, and who's next (for the strip at the top of the threads list)."""
    gs = goals.all_goals(200)
    run = next((g for g in gs if g["state"] == "running"), None)
    nxt = [g for g in reversed(gs) if g["state"] == "queued"]
    name = lambda g: ((by_goal(g["id"]) or {}).get("title") or g["goal"][:50])  # noqa: E731
    from . import images
    return {"now": name(run) if run else "", "next": [name(g) for g in nxt[:3]], "pictures": bool(images.manager.busy())}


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


def start(pid: str, title: str, ask: str, from_ref: str = "", plan_first: bool | None = None, after: str = "",
          pair: str = "", way: str = "") -> dict[str, Any]:
    """A new thread: a chat in the project and a goal that works through it. after (v0.62.0 handoffs): it waits for
    that thread to finish, then starts with what it made."""
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    ask = ask.strip()
    if not ask:
        raise HTTPException(400, "Say what the thread should do.")
    title = clean_title(title.strip() or title_from(ask))[:80]
    _db()
    conv = db.create_conversation(title, None, "", project_id=pid)
    tid, now = db.new_id(), time.time()
    coord = db.get_conversation(coordinator_id(pid)) or {}
    dry = bool((coord.get("settings") or {}).get("selfcheck"))  # v0.91.0 Check project chats: its threads change nothing
    db.update_conversation(conv["id"], {"settings": {"thread": tid, **({"selfcheck": True, "projectcheck": True} if dry else {})}})
    if dry:
        plan_first = False  # nobody is there to press Start on the plan
    with db.tx() as conn:
        conn.execute("INSERT INTO threads (id, project_id, conversation_id, title, ask, from_ref, after_id, pair, way, "
                     "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (tid, pid, conv["id"], title, ask[:4000], from_ref[:200], after, pair, way[:400], now, now))
    db.add_message(conv["id"], "user", ask + (f"\n\n(Way to try: {way})" if way else ""))
    first = bool(db.get_setting("plan_first", True)) if plan_first is None else plan_first
    dep = _raw(after) if after else None
    if dep and ((goals.get(dep["goal_id"]) or {}).get("state") != "done"):
        _coord_say(pid, f"Started a thread: **{title}**. It starts when **{dep['title']}** is done, with what that made.")
        _set(tid, hold="")
        return get(tid) or {}
    _begin(tid, first)
    _coord_say(pid, f"Started a thread: **{title}**" + (" (its plan is ready to check first)" if first else ""))
    return get(tid) or {}


def _begin(tid: str, plan_first: bool, handoff: str = "") -> None:
    t = _need(tid)
    ask = t["ask"] + (f"\n\nTry it this way: {t['way']}" if t.get("way") else "")
    if handoff:
        ask += ("\n\nWhat the thread before this one made (build on it; this is all of it, so there's no need to ask "
                "that thread or the project again):\n" + handoff)
        db.add_message(t["conversation_id"], "assistant", "**Handed over from the thread before:**\n\n" + handoff[:3000])
    g = goals.create(ask, t["conversation_id"], draft=plan_first)
    _set(tid, goal_id=g["id"])


def handoff_text(t: dict[str, Any], limit: int = 6000) -> str:
    """A finished thread's result: its summary and the parts it wrote (newest last), cut to fit."""
    g = goals.get(t["goal_id"]) or {}
    parts = [db.get_message(m) for m in g.get("parts") or []]
    body = "\n\n".join(m["content"] for m in parts if m)
    text = (g.get("summary") or "") + ("\n\n" + body if body else "")
    return text[-limit:].strip()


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


def change(tid: str, text: str, start_now: bool = False) -> dict[str, Any]:
    """A new instruction: read at the thread's next step; a thread that had ended picks up again. start_now (v1.1.4):
    a plan waiting for Start starts too (the user said go)."""
    t = _need(tid)
    text = text.strip()
    if not text:
        raise HTTPException(400, "Write the change first.")
    db.add_message(t["conversation_id"], "user", text)
    g = goals.get(t["goal_id"]) if t["goal_id"] else None
    if g and g["state"] in ("draft", "planning"):
        # v1.1.4 a plan still waiting for Start: the change goes into the ask and the plan is written again
        if start_now:
            goals.tell(t["goal_id"], text)
            goals.start_draft(t["goal_id"])
        else:
            goals.replan(t["goal_id"], text)
    elif t["goal_id"]:
        goals.tell(t["goal_id"], text)
    if t["goal_id"]:
        _close_questions(t["goal_id"])
    if t["hold"] == "stopped":
        _set(tid, hold="")
    return get(tid) or {}


def _close_questions(gid: str) -> None:
    """v1.1.4 an answer typed in the thread's own chat also answers its open questions (they leave Waiting on you)."""
    for it in inbox.items("open"):
        if (it.get("ref") or {}).get("goal") == gid and it.get("kind") == "question":
            inbox.close(it["id"])


def start_waiting(tid: str) -> dict[str, Any]:
    """v1.1.4 (Ben's mod test: he picked "Design document first" and the coordinator said it told the thread, but the
    plan sat at 0 of 20): the user's go starts a plan that waits for Start."""
    t = _need(tid)
    g = goals.get(t["goal_id"]) if t["goal_id"] else None
    if g and g["state"] in ("draft", "planning"):
        goals.start_draft(t["goal_id"])
    return get(tid) or {}


def set_aside(tid: str, days: int) -> dict[str, Any]:
    """v0.62.0 set a thread aside: it pauses and folds away; after the days you picked it comes back (0 = until you
    bring it back)."""
    t = _need(tid)
    if t["goal_id"]:
        goals.stop(t["goal_id"])
    _set(tid, hold="aside", aside_until=time.time() + days * 86400 if days > 0 else 0)
    return get(tid) or {}


def keep_way(tid: str) -> dict[str, Any]:
    """v0.62.0 try two ways: keep this one, and the other way is stopped and set aside."""
    t = _need(tid)
    if t.get("pair"):
        _db()
        with db.tx() as conn:
            others = [dict(r) for r in conn.execute("SELECT * FROM threads WHERE pair = ? AND id != ?", (t["pair"], tid))]
        for o in others:
            if o["goal_id"]:
                goals.stop(o["goal_id"])
            _set(o["id"], hold="aside", aside_until=0)
        _set(tid, pair="")
        _decide(t, f"Kept \"{t['title']}\" ({t.get('way') or 'this way'}) over the other way", "two ways")
        _coord_say(t["project_id"], f"Kept **{t['title']}** ({t.get('way') or 'this way'}). The other way is set aside.")
    return get(tid) or {}


def try_two_ways(pid: str, title: str, ask: str, way_a: str, way_b: str) -> list[dict[str, Any]]:
    pair = db.new_id()
    return [start(pid, f"{title} (way {n})", ask, pair=pair, way=w, plan_first=False)
            for n, w in (("A", way_a), ("B", way_b))]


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


def on_answer(gid: str, question: str, answer: str) -> None:
    """A thread's question answered: it goes on the project's decision list."""
    t = by_goal(gid)
    if t:
        _decide(t, f"{question} → {answer}", "answer")


def on_goal_done(g: dict[str, Any], summary: str) -> None:
    """Result card: the coordinator says what the thread made."""
    t = by_goal(g["id"])
    if not t:
        return
    _coord_say(t["project_id"], f"**{t['title']}** is done. {summary}".strip())
    _db()
    with db.tx() as conn:
        waiting = [dict(r) for r in conn.execute("SELECT * FROM threads WHERE after_id = ? AND goal_id = ''", (t["id"],))]
    for w in waiting:  # v0.62.0 handoffs: the next thread starts with what this one made
        _begin(w["id"], False, handoff_text(t))
        _coord_say(t["project_id"], f"Handed over to **{w['title']}**, which starts now.")
    try:  # v0.63.0 the coordinator tidies up
        from . import tidy
        tidy.auto_tidy(t["project_id"])
    except Exception:  # noqa: BLE001
        pass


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
    waiting = t["state"] in ("draft", "planning")
    go = waiting and str(args.get("start") or "").lower() in ("true", "1", "yes")
    change(t["id"], str(args.get("message") or "") or "Go ahead.", start_now=go)
    if go:
        return f"Sent to \"{t['title']}\", and its plan started (the user said go)."
    if waiting:  # v1.1.4 say so plainly, so the reply doesn't claim the thread is writing
        return (f"Sent to \"{t['title']}\". Its plan was written again with this change and still waits for the user to "
                "press Start (nothing is running yet). Send it again with start true only once the user says go.")
    return f"Sent to \"{t['title']}\"."


async def _a_list(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    pid = (ctx.get("conv") or {}).get("project_id") or ""
    return coordinator_note(pid).split("\n\n", 1)[-1] if pid else "Not in a project."


_JOIN = re.compile(r"\b(assembl\w*|compil\w*|combin\w*|merg\w*|put (it |them |everything )?together|final "
                   r"(booklet|document|version|copy)|format(ting)? the)\b", re.I)


async def _a_split(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    """Split a big ask into threads; each one can wait for the one before and start with what it made."""
    pid = (ctx.get("conv") or {}).get("project_id") or ""
    if not pid:
        return "This chat isn't in a project."
    parts = [p for p in (args.get("threads") or []) if isinstance(p, dict) and (p.get("ask") or p.get("title"))][:8]
    if not parts:
        return "Give the threads as a list of {title, ask}."
    chain = bool(args.get("in_order"))
    # v1.0.1 (Ben's fourth project check: "3 dinners" became 3 recipe threads plus "Booklet Assembly", chained one
    # after another just so the last could copy them all again): no thread only to put the others together
    joins = [p for p in parts if _JOIN.search(str(p.get("title") or ""))]
    if joins and len(parts) > len(joins):
        parts = [p for p in parts if p not in joins]
        chain = chain and bool(_THEN.search(str(ctx.get("question") or "")))
    made, prev = [], ""
    for i, p in enumerate(parts):
        ask = str(p.get("ask") or p.get("title"))
        # v0.91.3 (Ben's project check: the "characters" thread also wrote a 1,900-word scene, which the next thread
        # then wrote again): each thread knows what the others do, so it sticks to its own piece
        others = [f"\"{q.get('title') or q.get('ask', '')[:40]}\"" for j, q in enumerate(parts) if j != i]
        if others:
            ask += ("\n\n(Other threads do the rest: " + ", ".join(others) + ". Do only this piece; don't write "
                    "theirs.)")
        t = start(pid, str(p.get("title") or ""), ask, from_ref="split", after=prev if chain else "")
        made.append(t["title"])
        prev = t["id"]
    return f"Started {len(made)} threads: " + ", ".join(made) + (" (each starts when the one before is done)" if chain else "")


async def _a_two(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    pid = (ctx.get("conv") or {}).get("project_id") or ""
    if not pid:
        return "This chat isn't in a project."
    ts = try_two_ways(pid, str(args.get("title") or "Two ways"), str(args.get("ask") or ""), str(args.get("way_a") or ""),
                      str(args.get("way_b") or ""))
    return f"Started two threads to compare: {ts[0]['title']} and {ts[1]['title']}. The user keeps the one they like."


async def _a_ask(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    pid = (ctx.get("conv") or {}).get("project_id") or ""
    try:
        if args.get("thread"):
            return await ask_thread(pid, str(args["thread"]), str(args.get("question") or ""))
        return await ask_project(pid, str(args.get("question") or ""))
    except HTTPException as e:
        return str(e.detail)


ACTIONS = {
    "start_thread": {"fn": _a_start, "changes": False, "coordinator": True, "say": "Starting a thread",
                     "desc": "Start a thread: a piece of work that runs on its own in this project, with a checklist.",
                     "params": {"title": "string (2 to 6 words)", "ask": "string (what the thread should do, in full)"},
                     "required": ["title", "ask"]},
    "split_into_threads": {"fn": _a_split, "changes": False, "coordinator": True, "say": "Splitting it into threads",
                           "desc": "Split a big ask into 2 to 8 threads. With in_order true, each thread waits for the one "
                                   "before and starts with what it made (a handoff), e.g. outline, then chapters.",
                           "params": {"threads": "array (of {title, ask})", "in_order": "boolean"}, "required": ["threads"]},
    "try_two_ways": {"fn": _a_two, "changes": False, "coordinator": True, "say": "Trying two ways",
                     "desc": "Start two threads that do the same ask two different ways, so the user can keep the better one.",
                     "params": {"title": "string", "ask": "string", "way_a": "string", "way_b": "string"},
                     "required": ["ask", "way_a", "way_b"]},
    "ask_project": {"fn": _a_ask, "changes": False, "coordinator": True, "say": "Reading the project",
                    "desc": "Answer from the project: its notes and what the threads made. Name a thread to ask only that one.",
                    "params": {"question": "string", "thread": "string (optional thread title)"}, "required": ["question"]},
    "message_thread": {"fn": _a_message, "changes": False, "coordinator": True, "say": "Telling a thread",
                       "desc": "Send a thread a change or a new instruction. For a thread whose plan waits for Start: "
                               "set start true when the user said go (picked an option, said yes, go ahead).",
                       "params": {"thread": "string (the thread's title)", "message": "string",
                                  "start": "boolean (start a plan that waits for Start)"},
                       "required": ["thread", "message"]},
    "list_threads": {"fn": _a_list, "changes": False, "coordinator": True, "say": "Checking the threads",
                     "desc": "See every thread in this project, how far each is, and what waits on the user.",
                     "params": {}, "required": []},
}


# ---------------------------------------------------------------------------------------------- shared memory, asking

def project_context(pid: str, limit: int = 3000) -> str:
    """v0.62.0 shared project memory: what every thread in the project reads (instructions and switched-on notes)."""
    p = db.get_project(pid) or {}
    notes = [f"- {n['title']}: {n['content'][:400]}" for n in p.get("notes") or [] if n.get("enabled", True) and not (n.get("keys") or "").strip()]
    from .context import project_about  # late import
    text = "\n".join([project_about(p) if p else "", *notes]).strip()
    return ("Shared project memory (every thread reads this; add to it with save_to_project):\n" + text[:limit]) if text else ""


def _gather(pid: str, question: str, limit: int = 9000) -> str:
    """Everything in the project that may answer a question: notes, then each thread's result, best matches first."""
    words = {w for w in question.lower().split() if len(w) > 3}
    chunks: list[tuple[int, str]] = []
    for n in (db.get_project(pid) or {}).get("notes") or []:
        body = f"[Note: {n['title']}] {n['content'][:1500]}"
        chunks.append((sum(w in body.lower() for w in words) + 1, body))
    for t in list_threads(pid):
        raw = _raw(t["id"]) or {}
        body = f"[Thread: {t['title']} ({t['state_label']})] " + (handoff_text(raw, 2500) if raw.get("goal_id") else t["ask"][:500])
        chunks.append((sum(w in body.lower() for w in words), body))
    chunks.sort(key=lambda c: -c[0])
    out, used = [], 0
    for _, c in chunks:
        if used + len(c) > limit:
            continue
        out.append(c)
        used += len(c)
    return "\n\n".join(out)


ASK_RULES = ("Answer the question using only what's below from the user's project. Say plainly when it isn't there. "
             "Keep it short and say which note or thread it came from.")


async def _answer(messages: list[dict[str, Any]]) -> str:
    from . import helper, llm
    from .you import _ask
    if llm.manager.status().get("state") == "ready":
        return await _ask(messages, 600, 0.3)
    if helper.picked_id() and await helper.helper.ensure():  # the graphics card is busy: the helper on the processor
        out = []
        async for ev in helper.helper.stream(messages, {"think": False, "max_tokens": 600, "temperature": 0.3}):
            if ev.get("type") == "content":
                out.append(ev["text"])
        return "".join(out).strip()
    raise HTTPException(409, "Load a chat model first (or pick a helper model in Settings → Models) so it can read the project.")


async def ask_project(pid: str, question: str) -> str:
    ctx = _gather(pid, question)
    return await _answer([{"role": "system", "content": ASK_RULES},
                          {"role": "user", "content": f"{ctx}\n\nQuestion: {question}"}])


async def ask_thread(pid: str, name: str, question: str) -> str:
    t = find(pid, name)
    if not t:
        return "No thread by that name in this project."
    raw = _raw(t["id"]) or {}
    body = handoff_text(raw, 7000) if raw.get("goal_id") else t["ask"]
    return await _answer([{"role": "system", "content": "Answer from what this thread made, briefly. Say so if it isn't there."},
                          {"role": "user", "content": f"Thread \"{t['title']}\" made:\n{body or '(nothing yet)'}\n\nQuestion: {question}"}])


GOAL_TOOLS = {  # v0.62.0 extra tools for a goal that runs as a thread
    "save_to_project": {"desc": "Save a fact or decision to the shared project memory, so every thread and chat in "
                                "the project knows it (names, places, rules, choices made).",
                        "schema": {"type": "object", "properties": {"title": {"type": "string"}, "fact": {"type": "string"}},
                                   "required": ["fact"]}},
    "ask_thread": {"desc": "Ask another thread in this project about what it made (it answers from its work).",
                   "schema": {"type": "object", "properties": {"thread": {"type": "string"}, "question": {"type": "string"}},
                              "required": ["thread", "question"]}},
    "ask_project": {"desc": "Ask the whole project: its notes and every thread's results.",
                    "schema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}},
}


async def goal_tool(name: str, args: dict[str, Any], g: dict[str, Any]) -> str:
    t = by_goal(g["id"])
    if not t:
        return "This only works inside a project's thread."
    pid = t["project_id"]
    if name == "save_to_project":
        fact = str(args.get("fact") or "").strip()[:1500]
        if not fact:
            return "Nothing to save."
        title = str(args.get("title") or fact[:48]).strip()[:80]
        n = db.add_note(pid, title, fact)
        from . import tidy  # late import
        tidy.note_made(t["id"], n["id"])
        tidy.decide(pid, f"{title}: {fact[:300]}", "thread", t["id"])
        return "Saved to the project's shared memory."
    try:
        if name == "ask_thread":
            return await ask_thread(pid, str(args.get("thread") or ""), str(args.get("question") or ""))
        if name == "ask_project":
            return await ask_project(pid, str(args.get("question") or ""))
    except HTTPException as e:
        return str(e.detail)
    return "No such tool."


def library(pid: str) -> dict[str, Any]:
    """v0.62.0 project library: everything the threads made, in one place."""
    from . import pictures
    items: list[dict[str, Any]] = []
    for t in list_threads(pid):
        g = goals.get(t["goal_id"]) if t["goal_id"] else None
        for mid in (g or {}).get("parts") or []:
            m = db.get_message(mid)
            if not m:
                continue
            first = m["content"].strip().splitlines()[0] if m["content"].strip() else ""
            items.append({"kind": "writing", "thread": t["title"], "conversation_id": t["conversation_id"], "message_id": mid,
                          "title": first.lstrip("# ")[:80] or "A part", "words": len(m["content"].split()), "at": m["created_at"]})
        for pic in pictures.list_for(t["conversation_id"]):
            for iid in pic.get("image_ids") or []:
                items.append({"kind": "picture", "thread": t["title"], "conversation_id": t["conversation_id"],
                              "message_id": pic["message_id"], "image_id": iid, "title": pic.get("prompt", "")[:80], "at": pic["created_at"]})
    notes = [{"kind": "note", "id": n["id"], "title": n["title"], "at": n.get("created_at", 0)}
             for n in (db.get_project(pid) or {}).get("notes") or []]
    items.sort(key=lambda x: -x["at"])
    return {"items": items, "notes": notes}


# ---------------------------------------------------------------------------------------------- API

@router.get("/api/projects/{pid}/threads")
def api_list(pid: str) -> dict[str, Any]:
    return {"threads": list_threads(pid), "waiting": waiting_on_you(pid), "coordinator_id": coordinator_id(pid),
            "line": card_line()}


@router.post("/api/projects/{pid}/coordinator")
def api_coordinator(pid: str) -> dict[str, Any]:
    return coordinator(pid)


class ThreadIn(BaseModel):
    title: str = Field("", max_length=120)
    ask: str = Field(..., min_length=1, max_length=8000)
    from_ref: str = Field("", max_length=200)
    plan_first: bool | None = None
    after: str = Field("", max_length=64)


@router.post("/api/projects/{pid}/threads")
def api_start(pid: str, body: ThreadIn) -> dict[str, Any]:
    if body.after and not (_raw(body.after) or {}).get("project_id") == pid:
        raise HTTPException(400, "That thread isn't in this project.")
    t = start(pid, body.title, body.ask, body.from_ref, body.plan_first, after=body.after)
    goals.kick()
    return t


@router.get("/api/projects/{pid}/library")
def api_library(pid: str) -> dict[str, Any]:
    return library(pid)


class AskIn(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    thread: str = Field("", max_length=120)


@router.post("/api/projects/{pid}/ask")
async def api_ask(pid: str, body: AskIn) -> dict[str, Any]:
    if not db.get_project(pid):
        raise HTTPException(404, "Project not found")
    text = await (ask_thread(pid, body.thread, body.question) if body.thread else ask_project(pid, body.question))
    return {"answer": text}


class TwoIn(BaseModel):
    title: str = Field("", max_length=120)
    ask: str = Field(..., min_length=1, max_length=8000)
    way_a: str = Field(..., min_length=1, max_length=400)
    way_b: str = Field(..., min_length=1, max_length=400)


@router.post("/api/projects/{pid}/threads/two-ways")
def api_two(pid: str, body: TwoIn) -> dict[str, Any]:
    ts = try_two_ways(pid, body.title, body.ask, body.way_a, body.way_b)
    goals.kick()
    return {"threads": ts}


@router.get("/api/threads/{tid}")
def api_get(tid: str) -> dict[str, Any]:
    t = get(tid)
    if not t:
        raise HTTPException(404, "Thread not found")
    return t


class ActIn(BaseModel):
    action: str = Field(..., pattern="^(pause|resume|stop|change|plan|aside|keep)$")
    text: str = Field("", max_length=4000)
    days: int = Field(0, ge=0, le=30)
    steps: list[str] | None = Field(None, max_length=20)


def start_plan(tid: str, steps: list[str]) -> dict[str, Any]:
    """The checked plan: saved and started (edit the plan before it starts)."""
    t = _need(tid)
    if t["goal_id"]:
        goals.set_plan(t["goal_id"], steps)
        goals.start_draft(t["goal_id"])
        _decide(t, f"Started \"{t['title']}\" with a {len([x for x in steps if x.strip()])}-step plan", "plan")
    return get(tid) or {}


def _decide(t: dict[str, Any], text: str, source: str) -> None:
    try:
        from . import tidy  # late import: v0.63.0 project decision list
        tidy.decide(t["project_id"], text, source, t["id"])
    except Exception:  # noqa: BLE001
        pass


@router.post("/api/threads/{tid}/act")
def api_act(tid: str, body: ActIn) -> dict[str, Any]:
    out = {"pause": pause, "resume": resume, "stop": stop}.get(body.action)
    if body.action == "plan":
        t = start_plan(tid, body.steps or [])
    elif body.action == "aside":
        t = set_aside(tid, body.days)
    elif body.action == "keep":
        t = keep_way(tid)
    else:
        t = out(tid) if out else change(tid, body.text)
    goals.kick()
    return t

try:  # v1.2.3 register the thread tools here too: when this module is imported before agent, agent's own
    # registration ran while this module was half loaded and was skipped (tests that import threads first lost them)
    from . import agent as _agent
    _agent.ACTIONS.update(ACTIONS)
except Exception:  # noqa: BLE001
    pass
