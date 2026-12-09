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

import re
from typing import Any, AsyncIterator, Awaitable, Callable

from . import artifacts, db, pictures

COMPACT_AT = 0.80
# v0.39.1: with a helper model, older messages are folded in the background (on the processor) from this point,
# so the chat engine reads less each message and the 80% fold before a reply rarely has to happen.
EARLY_AT = 0.55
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
    """A quick, slightly generous estimate: about 3 characters per token until the loaded chat model has been
    measured, then its real letters-per-token (v0.74.1, reuse.measure)."""
    from . import reuse
    return int(len(text) / reuse.chars_per_token()) + 4


def fit_system(system: str | None, ctx: int, share: float = 0.45) -> str | None:
    """v0.83.6: the instructions plus anything added for this turn (web pages read, attached files) cut down to a share
    of the model's real memory, keeping the start (the rules come first; the added material comes last)."""
    if not system or approx_tokens(system) <= ctx * share:
        return system
    from . import reuse
    keep = max(int(ctx * share * reuse.chars_per_token()) - 80, 400)
    return system[:keep].rstrip() + "\n\n[The rest was cut so this turn fits in the model's memory.]"


def reply_reserve(max_tokens: int, ctx: int) -> int:
    """Room kept free for the reply. Capped so a big 'max reply length' doesn't squeeze out the story."""
    return max(256, min(int(max_tokens or 1024), max(1024, ctx // 4)))


# ---------- what the model is told ----------

LORE_SCAN = 6  # a lore entry is sent when one of its keywords is in the last few messages


def note_keys(note: dict[str, Any]) -> list[str]:
    return [k.strip().lower() for k in str(note.get("keys") or "").split(",") if k.strip()]


def lore_hit(note: dict[str, Any], scan: str) -> bool:
    """True when the note is always on (no keywords) or one of its keywords appears in the recent text."""
    keys = note_keys(note)
    if not keys:
        return True
    return any(re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", scan) for k in keys)


def scan_text(history: list[dict[str, Any]] | None) -> str:
    turns = [m for m in history or [] if m.get("role") in ("user", "assistant")][-LORE_SCAN:]
    return "\n".join(m.get("content") or "" for m in turns).lower()


def project_about(project: dict[str, Any] | None) -> str:
    """v0.78.4: the project's name, what it is for and its instructions. Always sent in a project chat, even when the
    instructions are empty, so "this project" means something to the AI (before, a project with only a description
    sent nothing at all)."""
    if not project:
        return ""
    name = (project.get("name") or "").strip() or "Untitled project"
    lines = [f"# Project: {name}",
             f'This chat is inside the user\'s project "{name}". When the user says "this project" or "the project", '
             "they mean this one: use what is written here and in the project's notes and files below."]
    desc = (project.get("description") or "").strip()
    if desc:
        lines.append(f"What the project is for: {desc}")
    instr = (project.get("instructions") or "").strip()
    if instr:
        lines.append(f"Project instructions (follow them in every reply):\n{instr}")
    files = [(n.get("title") or "").strip() for n in project.get("notes") or [] if n.get("enabled")
             and (n.get("content") or "").strip() and (n.get("title") or "").strip()]
    if files:
        lines.append("Notes and files in this project: " + ", ".join(files[:40]) + (" and more" if len(files) > 40 else ""))
    return "\n".join(lines)


def project_text(project: dict[str, Any] | None, scan: str | None = None, late: list[str] | None = None) -> str:
    """The project block. `scan` is the recent chat text that decides which lore entries (keyed notes) are sent;
    None sends none of the keyed ones. With `late` (v0.37.1), the keyed entries that came up go there instead
    (they change from message to message; see compose_system)."""
    if not project:
        return ""
    parts: list[str] = [project_about(project)]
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
    notes = [n for n in project.get("notes") or [] if n.get("enabled") and (n.get("content") or "").strip()
             and (not note_keys(n) or (scan is not None and lore_hit(n, scan)))]

    def block(ns: list[dict[str, Any]], head: str) -> str:
        return head + "\n" + "\n\n".join(
            (f"## {n['title'].strip()}\n" if (n.get("title") or "").strip() else "") + n["content"].strip() for n in ns)
    if late is not None:
        keyed = [n for n in notes if note_keys(n)]
        notes = [n for n in notes if not note_keys(n)]
        if keyed:
            late.append(block(keyed, "# Notes that came up in the story just now"))
    if notes:
        parts.append(block(notes, "# Project notes and files"))
    return "\n\n".join(parts)


def summary_text(summary: str) -> str:
    s = (summary or "").strip()
    return f"# The story so far (summary of earlier messages)\n{s}" if s else ""


def director_text(conv: dict[str, Any]) -> str:
    """The chat's director's note: where the story should go next. Last in the prompt, so it weighs most."""
    note = str(((conv.get("settings") or {}).get("director_note")) or "").strip()
    return ("# Director's note (from the user, follow it in your next replies without mentioning it)\n" + note) if note else ""


# ---------- group scenes ----------

def group_members(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """Characters taking part in a group scene (empty list = a normal one-character chat)."""
    ids = (conv.get("settings") or {}).get("group") or []
    out = [db.get_character(i) for i in ids if isinstance(i, str)]
    out = [c for c in out if c]
    return out if len(out) >= 2 else []


def group_text(speaker: dict[str, Any], members: list[dict[str, Any]]) -> str:
    others = [m for m in members if m["id"] != speaker["id"]]
    lines = []
    for m in others:
        line = f"- {m['name']}"
        if (m.get("description") or "").strip():
            line += f": {m['description'].strip()}"
        lines.append(line)
    return ("# Group scene\nThis is a scene with several characters. Also present:\n" + "\n".join(lines) +
            f"\n\nWrite ONLY {speaker['name']}'s next reply: their words, actions and thoughts. Never write lines for "
            f"the user or for the other characters, and don't start with your name.")


def pick_speaker(members: list[dict[str, Any]], history: list[dict[str, Any]], wanted: str | None = None) -> dict[str, Any]:
    """Who talks next: the one asked for, else one named in the user's last message, else the next in turn."""
    if wanted:
        for m in members:
            if m["id"] == wanted:
                return m
    turns = [h for h in history if h.get("role") in ("user", "assistant")]
    last_user = next((h for h in reversed(turns) if h["role"] == "user"), None)
    last_speaker = next((h.get("speaker") for h in reversed(turns) if h["role"] == "assistant" and h.get("speaker")), "")
    if last_user and turns and turns[-1] is last_user:
        text = last_user["content"].lower()
        named = [m for m in members if re.search(r"(?<!\w)" + re.escape(m["name"].split()[0].lower()) + r"(?!\w)", text)]
        named = [m for m in named if m["id"] != last_speaker] or named
        if named:
            return named[0]
    ids = [m["id"] for m in members]
    if last_speaker in ids:
        return members[(ids.index(last_speaker) + 1) % len(members)]
    return members[0]


def label_turns(conv: dict[str, Any], history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """In a group scene, show the model who said what ("Mira: ...")."""
    members = {m["id"]: m["name"] for m in group_members(conv)}
    if not members:
        return history
    out = []
    for m in history:
        if m.get("role") == "assistant" and members.get(m.get("speaker") or ""):
            m = {**m, "content": f"{members[m['speaker']]}: {m['content']}"}
        out.append(m)
    return out


def strip_name(text: str, name: str) -> str:
    """Drop a "Name:" the model put at the start of its reply anyway."""
    return re.sub(r"^\s*\**\s*" + re.escape(name) + r"\s*(?::\**|\**\s*:)\s*", "", text, count=1)


def today_text(conv: dict[str, Any], members: list[Any]) -> str:
    """Plain chats get today's date (models only know the date their training ended). Character chats and
    stories don't: their world keeps its own time."""
    if members or conv.get("character_id") or conv.get("kind") in ("story", "roleplay"):
        return ""
    from . import websearch
    try:
        out = f"Today's date is {websearch.today()}."
    except Exception:  # noqa: BLE001
        out = ""
    where = region()  # v0.83.0 Ben's coupon test offered UK-only NHS discounts to a US user
    if where:
        out += (f" The user is in {where} (from this PC's settings): use its currency, units, shops, laws and services "
                "unless they say otherwise.")
    return out.strip()


_COUNTRIES = {"US": "the United States", "GB": "the United Kingdom", "UK": "the United Kingdom", "CA": "Canada",
              "AU": "Australia", "NZ": "New Zealand", "IE": "Ireland", "IN": "India", "DE": "Germany", "FR": "France",
              "ES": "Spain", "IT": "Italy", "NL": "the Netherlands", "SE": "Sweden", "NO": "Norway", "DK": "Denmark",
              "FI": "Finland", "PL": "Poland", "BR": "Brazil", "MX": "Mexico", "JP": "Japan", "KR": "South Korea",
              "CN": "China", "ZA": "South Africa", "PH": "the Philippines", "SG": "Singapore"}
_region_cache: list[str] = []


def region() -> str:
    """The user's country, from Settings (region) or this PC's own region setting. "" when unknown."""
    import locale
    import sys
    picked = str(db.get_setting("region", "") or "").strip()
    if picked:
        return picked
    if _region_cache:
        return _region_cache[0]
    code = ""
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(16)
            if ctypes.windll.kernel32.GetUserDefaultGeoName(buf, 16):  # type: ignore[attr-defined]
                code = buf.value
        except Exception:  # noqa: BLE001
            code = ""
    if not code:
        try:
            loc = locale.getlocale()[0] or ""
        except Exception:  # noqa: BLE001
            loc = ""
        if "_" in loc:
            tail = loc.split("_", 1)[1].split(".")[0]
            code = tail if len(tail) == 2 else next((k for k, v in _COUNTRIES.items() if v.endswith(tail)), "")
    name = _COUNTRIES.get(code.upper(), code if len(code) > 2 else "")
    _region_cache.append(name)
    return name


def compose_system(conv: dict[str, Any], project: dict[str, Any] | None, summary: str | None = None,
                   recent: list[dict[str, Any]] | None = None, speaker: dict[str, Any] | None = None,
                   late: list[str] | None = None) -> str:
    """The AI's instructions. With `late` (a list to fill, v0.37.1), the parts that change from message to message
    (lore entries that came up, the story keeper's sheet, memories picked for this message, known characters just
    named) go there instead, and the chat puts them next to the newest message. The engine keeps everything before
    the first change in memory, so a long story is no longer read again from the start before each reply."""
    members = group_members(conv)
    if members and speaker is None:
        speaker = members[0]
    if members and speaker:
        head = "\n\n".join(x for x in [(speaker.get("system_prompt") or "").strip(), group_text(speaker, members)] if x)
    else:
        head = (conv.get("system_prompt") or "").strip()
    from . import keeper, modes, smarts, styles, you  # (here: you.py uses this module)

    # v0.82.0 what Burrow can do + how to answer (fixed text, so the engine keeps it in memory)
    story = bool(members) or modes.is_story_chat(conv) or conv.get("kind") in ("story", "roleplay")
    head = "\n\n".join(x for x in [head, smarts.guide(conv, story)] if x)

    if late is None:
        parts = [head, today_text(conv, members), you.text_for(conv), project_text(project, scan_text(recent)),
                 summary_text(conv.get("summary", "") if summary is None else summary), artifacts.prompt_for(conv),
                 pictures.prompt_for(conv, recent), keeper.text_for(conv), styles.text_for(conv), director_text(conv)]  # the director's note stays last: it weighs most
        return "\n\n".join(p for p in parts if p)
    parts = [head, today_text(conv, members), you.text_for(conv, late), project_text(project, scan_text(recent), late),
             summary_text(conv.get("summary", "") if summary is None else summary), artifacts.prompt_for(conv),
             pictures.prompt_for(conv, recent, late), styles.text_for(conv), director_text(conv)]
    keep = keeper.text_for(conv)
    if keep:
        late.append(keep)
    newest = next((m.get("content") or "" for m in reversed(recent or []) if m.get("role") == "user"), "")
    late.extend(smarts.late_notes(conv, newest if isinstance(newest, str) else ""))
    from . import helpful  # v0.83.0 corrections and vague big asks
    late.extend(helpful.late_notes(conv, newest if isinstance(newest, str) else "", story))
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
    def count(text: str) -> int:
        return approx_tokens(text) if text and text.strip() else 0

    from . import you

    parts = {
        "instructions": count(conv.get("system_prompt") or "") + count(director_text(conv)) + count(you.text_for(conv))
        + count(artifacts.prompt_for(conv)) + count(pictures.prompt_for(conv, recent)),
        "project": count(project_text(project, scan_text(history))),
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
              ctx: int, max_tokens: int, force: bool = False, early: bool = False) -> list[dict[str, Any]]:
    """Which recent messages to fold into the summary now (oldest first). Empty list = nothing to do."""
    done, recent, _ = split_history(conv, history)
    summary = conv.get("summary", "") if done else ""
    fixed = approx_tokens(compose_system(conv, project, summary, history))
    room = max(ctx - reply_reserve(max_tokens, ctx) - fixed, 256)
    from . import reuse
    kept = reuse.notes_tokens(conv["id"], recent) if conv.get("id") else {}  # notes that stay with their message
    tokens = [approx_tokens(m["content"]) + kept.get(m.get("id") or "", 0) if m["role"] in ("user", "assistant") else 0
              for m in recent]
    total = sum(tokens)
    if len(_chat_turns(recent)) <= MIN_RECENT or (not force and total <= (EARLY_AT if early else COMPACT_AT) * room):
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
                    ai_name: str = "Assistant", on_progress: Callable[[int, int], Awaitable[None]] | None = None,
                    out_max: int | None = None) -> str:
    """Fold messages into the summary with the loaded chat model (or the helper, with its small `ctx` and the
    summary length `out_max` the chat model would use). Raises RuntimeError if it writes nothing."""
    out_max = out_max or min(1200, max(300, ctx // 8))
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
