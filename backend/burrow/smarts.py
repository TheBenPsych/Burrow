"""v0.82.0 Smarter replies, like Claude (Ben picked all 8 on 2026-12-08).

Most of what makes a big assistant feel smart is habit, not size: it knows what it can do, it answers first, it asks
when something is missing, it plans a big job and finishes every part, it checks its own work, and it never says
something its tools contradict. This module gives the chat model those habits:

1. WHAT BURROW CAN DO: a short list, built from the tools that are really there, in every chat's instructions.
2. HOW TO ANSWER: lead with the answer or the result, no filler, plain about limits (plain chats only: characters
   and stories keep their own voice).
3. BLANKS: a message with a placeholder like NAME or [character] gets a note to ask first instead of guessing.
4. BIG JOBS: several parts ("five tools, each with a texture and a recipe") get covered one by one, every part.
5. PICTURE CHECK: when a chat picture finishes, a small picture reader on the processor (no graphics card) checks it
   against the words that asked for it. Of four, the best match goes first; if none shows what was asked, the next
   reply says so and offers to redraw.
6. TOOL RESULTS ARE THE TRUTH: see agent.gather's notes.
7. THINKING: see modes.needs_thinking (mods and code think harder, pictures and chat stay quick).
8. NEXT STEPS: see feel.next_steps (real next actions first).

Everything here is fixed text or a cheap check, so replies are not slower. Stable parts go in the system prompt (the
engine keeps them in memory); per-message notes go in the late notes.
"""

from __future__ import annotations

import re
import threading
from typing import Any

from . import db

# ---------------- 1 + 2: what Burrow can do, and how to answer ----------------

# Things the reply itself can do without a tool call (tags and built-ins)
BUILT_IN = [
    "draw pictures (write a picture tag; they're drawn on this PC)",
    "make short sound effects (sound tag)",
    "search the web when it helps (each search shows in the reply)",
    "write code, web pages, diagrams and documents as artifacts the user can open, run and download",
    "Minecraft mods and apps: write the code, then the Build and check buttons under the reply build and test it",
]


def capabilities() -> str:
    """One line per real capability, from the tools that are registered right now (sorted, so the text is stable)."""
    from . import agent
    lines = []
    for name in sorted(agent.ACTIONS):
        desc = str(agent.ACTIONS[name].get("desc") or "").strip()
        first = re.split(r"(?<=[.!?])\s", desc, maxsplit=1)[0][:160]
        if first:
            lines.append(f"- {first}")
    return "\n".join([f"- {b[0].upper()}{b[1:]}." for b in BUILT_IN] + lines)


STYLE = """HOW TO ANSWER (like a careful, capable assistant):
- Lead with the answer or the result. No warm-up ("Great question", "I'm afraid", "Certainly!"), no recap of the ask.
- Take the user's words at face value. Don't decide they misheard or meant something else ("bar" means a bar); if
  a word really is unclear, ask.
- If one fact would change the answer (AWD or FWD, which version, which device), ask it first or give the short
  likely answer and ask it in the same reply, before any long walkthrough.
- Short questions get short answers; real tasks get complete work. Use lists or a table only when they help.
- Don't invent numbers. Prices, costs, specs and dates come from the web results when there are any; otherwise give
  a range and say it's a rough guess.
- Be plain about limits: say what you did, and what you couldn't do and why, in one sentence. Never claim you did
  something you didn't, and never say you can't do something Burrow can do (see WHAT BURROW CAN DO).
- When a request has several parts (for example five tools, each with a texture and a recipe), quietly list the parts
  to yourself first, then cover every one of them. Never stop after the first part or do "a sample".
- If something essential is missing or a word is clearly a blank (NAME, [character], XXX), ask one short question
  first instead of guessing.
- Do the work instead of telling the user where to click, and never hand them search queries, rewordings or steps
  for something you or Burrow can do yourselves."""


# The long list from every tool's description cost about 870 words of room in every chat (and pushed small chats
# into folding early); the tools carry their own details when they're offered.
CAN = ("draw pictures and make them move (short clips); make songs, music and sound effects; search the web; write "
       "code, web pages, documents and diagrams the user can open, run and download; build and test Minecraft mods and "
       "apps; make characters and train their look so they always look the same; start projects and big goals that "
       "run on their own; make logos, 3D models, textures, icons and game art; change Burrow's settings; find and "
       "download models that fit this PC; remember things about the user; calendar, lists and spending")


def guide(conv: dict[str, Any], story: bool) -> str:
    """Fixed instructions for every chat. Plain chats get the full answering style; characters and stories only the
    list (so they don't say "I can't make clips" in the middle of a scene) and keep their own voice."""
    head = "WHAT BURROW CAN DO ON THIS PC (you can do all of these; use them when asked): " + CAN + "."
    if story:
        return head + "\nStay in your role and voice; these are only so you never refuse something Burrow can do."
    return head + "\n\n" + STYLE


# ---------------- 3: blanks in the message ----------------

_BLANK = re.compile(
    r"(?<![\w'])(NAME|CHARACTER|PERSON|PLACE|TOPIC|THING|TITLE|XXX+|YOUR NAME|INSERT \w+)(?![\w'])"
    r"|\[(name|character|person|place|topic|your [a-z ]+|insert [a-z ]+)\]"
    r"|<(name|character|person|place|topic)>|\{(name|character|person|place|topic)\}|_{4,}", re.I)


def blanks(text: str) -> list[str]:
    """Placeholders left in a message ("chat with NAME"). All-caps words only count in capitals, so "my name" is fine."""
    out = []
    for m in _BLANK.finditer(text or ""):
        word = m.group(0)
        if m.group(1) and word != word.upper():
            continue  # "name" in normal writing, not a blank
        out.append(word)
    return list(dict.fromkeys(out))[:4]


def blank_note(conv: dict[str, Any], text: str) -> str:
    found = blanks(text)
    if not found:
        return ""
    names = [c["name"] for c in db.list_characters() if c.get("name") not in ("Helpful Assistant", "Storyteller")][:6]
    who = f" Their characters are: {', '.join(names)}." if names else ""
    return (f"NOTE: the user's message still has a blank in it: {', '.join(found)}. They probably meant to fill it in."
            f"{who} Don't write the blank into your reply or a story. Ask which one they mean first: with the "
            "ask_choice card if you can (offer the likely options), or one short question.")


# ---------------- 5: check a finished chat picture ----------------

# Words in a picture request that the picture reader can check (it knows thousands of tags like these)
_SKIP = {"a", "an", "the", "and", "with", "of", "in", "on", "at", "to", "her", "his", "their", "is", "are", "very",
         "masterpiece", "best", "quality", "detailed", "highly", "high", "realistic", "photo", "photorealistic", "8k",
         "4k", "1girl", "1boy", "solo", "adult", "young", "woman", "man", "girl", "boy", "female", "male", "person"}
_names_cache: set[str] | None = None


def _tag_words() -> set[str]:
    global _names_cache
    if _names_cache is None:
        from . import tagger
        try:
            _names_cache = {n.replace("_", " ").lower() for n, _cat in tagger._load_names()}
        except Exception:  # noqa: BLE001 - no reader downloaded: nothing to check
            _names_cache = set()
    return _names_cache


def checkable(prompt: str, vocab: set[str]) -> list[str]:
    """The tags in the reader's list that the prompt asks for ("waving", "sunset", "long hair", "boots")."""
    words = re.findall(r"[a-z][a-z'-]*", (prompt or "").lower())
    found: list[str] = []
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i:i + n])
            if phrase in _SKIP or (n == 1 and len(phrase) < 4):
                continue
            if phrase in vocab and not any(phrase in f for f in found):
                found.append(phrase)
    # verbs the reader writes differently ("waves" -> "waving")
    for w in words:
        if not w.endswith("s"):
            continue
        stem = w[:-1]
        ing = (stem[:-1] if stem.endswith("e") else stem) + "ing"
        if ing in vocab and ing not in found:
            found.append(ing)
    return found[:12]


def score(tags: set[str], wanted: list[str]) -> float:
    return sum(1 for w in wanted if w in tags) / len(wanted) if wanted else 1.0


def _image_bytes(image_id: str) -> bytes | None:
    from . import config
    try:
        img = db.get_image(image_id)
        path = config.GALLERY_DIR / img["file"] if img and img.get("file") else None
        return path.read_bytes() if path and path.exists() else None
    except Exception:  # noqa: BLE001
        return None


def check_picture(pid: str, prompt: str, image_ids: list[str]) -> dict[str, Any] | None:
    """Score each of the pictures against the prompt; put the best first. None when nothing could be checked."""
    from . import pictures, tagger
    if not tagger.have_model():
        return None
    vocab = _tag_words()
    wanted = checkable(prompt, vocab)
    if len(wanted) < 3:
        return None  # too little to judge fairly
    scored = []
    for iid in image_ids:
        data = _image_bytes(iid)
        if not data:
            continue
        try:
            general, _chars = tagger.raw_tags(data)
        except Exception:  # noqa: BLE001 - no free RAM right now: skip quietly
            return None
        tags = {t.replace("_", " ").lower() for t, p in general if p >= 0.3}
        scored.append((score(tags, wanted), iid, [w for w in wanted if w not in tags]))
    if not scored:
        return None
    best = max(scored, key=lambda s: s[0])
    pic = pictures.get(pid) or {}
    if len(scored) > 1 and pic.get("image_ids") and pic["image_ids"][0] != best[1]:
        pictures._update(pid, image_ids=[best[1]] + [i for i in pic["image_ids"] if i != best[1]])
    return {"pid": pid, "score": round(best[0], 2), "missing": best[2][:5], "wanted": wanted}


POOR = 0.34  # under a third of the asked-for things visible = it clearly missed


def _remember(cid: str, result: dict[str, Any]) -> None:
    conv = db.get_conversation(cid)
    if not conv:
        return
    s = dict(conv.get("settings") or {})
    if result["score"] < POOR:
        s["picture_miss"] = {"pid": result["pid"], "missing": result["missing"]}
    else:
        s.pop("picture_miss", None)
    db.update_conversation(cid, {"settings": s})


def on_job_done(job: dict[str, Any]) -> None:
    """images.manager calls this when a picture job ends. Runs the check on a side thread (processor only)."""
    if job.get("state") != "done" or len(job.get("images") or []) == 0 or not db.get_setting("picture_check", True):
        return
    with db.tx() as conn:
        r = conn.execute("SELECT id, conversation_id, prompt FROM message_pictures WHERE job_id = ?",
                         (job["id"],)).fetchone()
    if not r:
        return
    pid, cid, prompt = r[0], r[1], r[2] or ""
    ids = [im["id"] for im in job["images"]]

    def run() -> None:
        try:
            res = check_picture(pid, prompt, ids)
        except Exception:  # noqa: BLE001 - a check must never break pictures
            return
        if res:
            _remember(cid, res)

    threading.Thread(target=run, daemon=True, name="picture-check").start()


def late_notes(conv: dict[str, Any], text: str) -> list[str]:
    """Per-message notes: blanks in this message, and a picture that missed what was asked."""
    out = []
    b = blank_note(conv, text)
    if b:
        out.append(b)
    miss = (conv.get("settings") or {}).get("picture_miss")
    if miss and miss.get("missing"):
        out.append("NOTE: Burrow's picture reader checked the last picture in this chat, and it doesn't seem to show: "
                   + ", ".join(miss["missing"]) + ". If the user's message is about that picture, say so honestly in one "
                   "line and offer to redraw it (don't redraw unless they want it).")
        s = dict(conv.get("settings") or {})
        s.pop("picture_miss", None)  # said once
        db.update_conversation(conv["id"], {"settings": s})
    return out


class _BlankWant:
    """Lets agent.wants() offer the tools (the ask_choice card) for a message with a blank in it."""
    def search(self, text: str) -> bool:
        return bool(blanks(text))


def _register() -> None:
    from . import agent, images
    if on_job_done not in images.manager.listeners:
        images.manager.listeners.append(on_job_done)
    if not any(isinstance(w, _BlankWant) for w in agent.EXTRA_WANTS):
        agent.EXTRA_WANTS.append(_BlankWant())  # type: ignore[arg-type]


_register()
