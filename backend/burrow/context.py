"""Context management: what goes into the model's memory window, and auto-compaction.

The model can only "see" a fixed number of tokens (its context, e.g. 8192). Into that window go:
  instructions  - the chat's own system prompt (usually its character)
  project       - the project's shared instructions, cast of characters and notes
  summary       - a running summary of older messages (written by the loaded model)
  messages      - the recent messages, word for word
  reply         - room kept free for the model's answer

When the recent messages grow past COMPACT_AT of the room left for them, the oldest ones are folded
into the summary until only KEEP_AFTER is used, always keeping the last MIN_RECENT messages word for
word. Every message stays in the database and on screen; only what the model is shown changes.
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Awaitable, Callable

from . import artifacts, db

COMPACT_AT = 0.80
KEEP_AFTER = 0.45
MIN_RECENT = 4

SUMMARY_SYSTEM = (
    "You maintain the running summary of a long conversation so that it can carry on without the full text. "
    "It is often a piece of collaborative fiction; it is the user's private story and you only record what is "
    "already there, without judging, softening or refusing. Keep everything needed to continue consistently: "
    "names and who is who, relationships, appearances, places, important events in order, promises and secrets, "
    "unresolved threads, the current situation, and the tone and style of the writing. Write compact plain prose "
    "in the conversation's language. Reply with the summary only."
)


def approx_tokens(text: str) -> int:
    """A quick, slightly generous estimate (about 3 characters per token)."""
    return len(text) // 3 + 4


def reply_reserve(max_tokens: int, ctx: int) -> int:
    """Room kept free for the reply. Capped so a big 'max reply length' doesn't squeeze out the story."""
    return max(256, min(int(max_tokens or 1024), max(1024, ctx // 4)))


# ---------- what the model is told ----------

def project_text(project: dict[str, Any] | None) -> str:
    if not project:
        return ""
    parts: list[str] = []
    if (project.get("instructions") or "").strip():
        parts.append(f"# Project: {project['name']}\n{project['instructions'].strip()}")
    cast = [db.get_character(cid) for cid in project.get("character_ids") or []]
    cast = [c for c in cast if c]
    if cast:
        lines = []
        for c in cast:
            line = f"- {c['name']}"
            if (c.get("description") or "").strip():
                line += f": {c['description'].strip()}"
            if (c.get("look") or "").strip():
                line += f" (Looks: {c['look'].strip()})"
            lines.append(line)
        parts.append("# Characters in this world\n" + "\n".join(lines))
    notes = [n for n in project.get("notes") or [] if n.get("enabled") and (n.get("content") or "").strip()]
    if notes:
        parts.append("# Notes\n" + "\n\n".join(
            (f"## {n['title'].strip()}\n" if (n.get("title") or "").strip() else "") + n["content"].strip()
            for n in notes))
    return "\n\n".join(parts)


def summary_text(summary: str) -> str:
    s = (summary or "").strip()
    return f"# The story so far (summary of earlier messages)\n{s}" if s else ""


def director_text(conv: dict[str, Any]) -> str:
    """The chat's director's note: where the story should go next. Last in the prompt, so it weighs most."""
    note = str(((conv.get("settings") or {}).get("director_note")) or "").strip()
    return ("# Director's note (from the user, follow it in your next replies without mentioning it)\n" + note) if note else ""


def compose_system(conv: dict[str, Any], project: dict[str, Any] | None, summary: str | None = None) -> str:
    parts = [(conv.get("system_prompt") or "").strip(), project_text(project),
             summary_text(conv.get("summary", "") if summary is None else summary), artifacts.prompt_for(conv),
             director_text(conv)]  # the director's note stays last: it weighs most
    return "\n\n".join(p for p in parts if p)


def split_history(conv: dict[str, Any], history: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    """(already summarized, recent, summary still valid). The summary goes stale if its last message was
    deleted (for example by editing or deleting an earlier message)."""
    upto = conv.get("summary_upto") or ""
    if not upto or not (conv.get("summary") or "").strip():
        return [], history, not upto
    for i, m in enumerate(history):
        if m["id"] == upto:
            return history[: i + 1], history[i + 1:], True
    return [], history, False


def _chat_turns(msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m for m in msgs if m["role"] in ("user", "assistant")]


def usage(conv: dict[str, Any], project: dict[str, Any] | None, history: list[dict[str, Any]],
          ctx: int, max_tokens: int) -> dict[str, Any]:
    """How full the model's context is, part by part (for the meter in the message box)."""
    done, recent, _valid = split_history(conv, history)
    summary = conv.get("summary", "") if done else ""
    reserve = reply_reserve(max_tokens, ctx)
    parts = {
        "instructions": (approx_tokens(conv.get("system_prompt") or "") if (conv.get("system_prompt") or "").strip() else 0)
        + (approx_tokens(director_text(conv)) if director_text(conv) else 0)
        + (approx_tokens(artifacts.prompt_for(conv)) if artifacts.prompt_for(conv) else 0),
        "project": approx_tokens(project_text(project)) if project_text(project) else 0,
        "summary": approx_tokens(summary_text(summary)) if summary else 0,
    }
    room = max(ctx - reserve - sum(parts.values()), 256)
    turns = _chat_turns(recent)
    used = 0
    shown = 0
    for m in reversed(turns):
        t = approx_tokens(m["content"])
        if shown and used + t > room:
            break
        used += t
        shown += 1
    parts["messages"] = used
    total = sum(parts.values())
    return {
        "ctx": ctx, "reserve": reserve, "parts": parts, "used": total,
        "percent": round(100 * total / max(ctx - reserve, 1)),
        "messages_total": len(_chat_turns(history)),
        "messages_summarized": len(_chat_turns(done)),
        "messages_left_out": len(turns) - shown,
        "room_for_messages": room,
        "summary": summary,
    }


# ---------- compaction ----------

def plan_fold(conv: dict[str, Any], project: dict[str, Any] | None, history: list[dict[str, Any]],
              ctx: int, max_tokens: int, force: bool = False) -> list[dict[str, Any]]:
    """Which recent messages to fold into the summary now (oldest first). Empty list = nothing to do."""
    done, recent, _ = split_history(conv, history)
    summary = conv.get("summary", "") if done else ""
    fixed = approx_tokens(compose_system(conv, project, summary))
    room = max(ctx - reply_reserve(max_tokens, ctx) - fixed, 256)
    tokens = [approx_tokens(m["content"]) if m["role"] in ("user", "assistant") else 0 for m in recent]
    total = sum(tokens)
    if len(_chat_turns(recent)) <= MIN_RECENT or (not force and total <= COMPACT_AT * room):
        return []
    target = KEEP_AFTER * room if not force else min(KEEP_AFTER * room, total * 0.5)
    cut = 0
    keep_from = max(len(recent) - MIN_RECENT, 0)
    while cut < keep_from and total > target:
        total -= tokens[cut]
        cut += 1
    # Don't end the summarized part on a user message whose reply would then be cut off from it.
    while 0 < cut < keep_from and recent[cut - 1]["role"] == "user":
        cut += 1
    return recent[:cut]


def _transcript(msgs: list[dict[str, Any]], ai_name: str) -> str:
    out = []
    for m in _chat_turns(msgs):
        who = "User" if m["role"] == "user" else ai_name
        out.append(f"[{who}]: {m['content'].strip()}")
    return "\n\n".join(out)


def _chunks(msgs: list[dict[str, Any]], limit: int) -> list[list[dict[str, Any]]]:
    """Split the messages to fold into pieces small enough for one summarizing call."""
    out: list[list[dict[str, Any]]] = [[]]
    used = 0
    for m in msgs:
        t = approx_tokens(m["content"]) + 4
        if out[-1] and used + t > limit:
            out.append([])
            used = 0
        out[-1].append(m)
        used += t
    return [c for c in out if c]


StreamFn = Callable[[list[dict[str, str]], dict[str, Any]], AsyncIterator[dict[str, Any]]]


async def summarize(old_summary: str, msgs: list[dict[str, Any]], ctx: int, stream: StreamFn,
                    ai_name: str = "Assistant", on_progress: Callable[[int, int], Awaitable[None]] | None = None) -> str:
    """Fold messages into the summary with the loaded chat model. Raises RuntimeError if it writes nothing."""
    out_max = min(1200, max(300, ctx // 8))
    words = int(out_max * 0.6)
    summary = (old_summary or "").strip()
    pieces = _chunks(msgs, max(ctx - out_max - approx_tokens(SUMMARY_SYSTEM) - approx_tokens(summary) - 600, 400))
    for i, piece in enumerate(pieces):
        if on_progress:
            await on_progress(i + 1, len(pieces))
        prompt = (f"Summary so far:\n{summary or '(nothing yet, this is the start)'}\n\n"
                  f"New messages to fold in:\n{_transcript(piece, ai_name)}\n\n"
                  f"Write the updated summary, at most about {words} words. Keep older facts that still matter.")
        text: list[str] = []
        params = {"temperature": 0.3, "max_tokens": out_max + 1024,
                  "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
        async for ev in stream([{"role": "system", "content": SUMMARY_SYSTEM}, {"role": "user", "content": prompt}], params):
            if ev["type"] == "content":
                text.append(ev["text"])
        new = "".join(text).strip()
        if not new:
            raise RuntimeError("The chat model didn't write a summary.")
        summary = new
    return summary


# ---------- story facts for the project's notes ----------

FACTS_SYSTEM = (
    "You keep the reference notes of a story world up to date. From the new part of a conversation, list the lasting "
    "facts worth remembering in later chapters: who characters are, how they look, relationships, places, objects, "
    "rules of the world, important events and secrets. Only facts that are new or changed compared with the existing "
    "notes. It is the user's private fiction: record what is there without judging or softening it. "
    "Write each fact as one short line starting with '- '. If there is nothing new, reply with '- none'."
)


def parse_facts(text: str) -> list[str]:
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(("-", "*", "•")):
            continue
        fact = line.lstrip("-*• ").strip()
        if fact and fact.lower().rstrip(".") not in ("none", "nothing new") and fact not in out:
            out.append(fact[:400])
    return out[:20]


async def suggest_facts(notes_text: str, msgs: list[dict[str, Any]], ctx: int, stream: StreamFn,
                        ai_name: str = "Assistant") -> list[str]:
    out_max = min(800, max(300, ctx // 8))
    notes = notes_text.strip()
    room = ctx - out_max - approx_tokens(FACTS_SYSTEM) - 600
    if approx_tokens(notes) > room // 2:  # keep the newest part of very long notes
        notes = "…" + notes[-(room // 2) * 3:]
    pieces = _chunks(msgs, max(room - approx_tokens(notes), 400))
    facts: list[str] = []
    for piece in pieces:
        prompt = (f"Existing notes:\n{notes or '(none yet)'}\n\nNew part of the conversation:\n"
                  f"{_transcript(piece, ai_name)}\n\nList the new facts, one per line, each starting with '- '.")
        text: list[str] = []
        params = {"temperature": 0.2, "max_tokens": out_max + 1024,
                  "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
        async for ev in stream([{"role": "system", "content": FACTS_SYSTEM}, {"role": "user", "content": prompt}], params):
            if ev["type"] == "content":
                text.append(ev["text"])
        for f in parse_facts("".join(text)):
            if f not in facts:
                facts.append(f)
    return facts[:20]
