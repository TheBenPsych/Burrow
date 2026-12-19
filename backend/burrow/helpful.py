"""v0.83.0 Smarter replies, batch 2 (Ben picked all 8 on 2026-12-08).

1. SEVERAL JOBS FROM ONE MESSAGE: "draw her at the harbor, make it move and add calm music" gets a plan card listing
   every job in order, and the tool step is told to start all of them (the clip waits for the picture by itself).
2. FIX AND RETRY: pictures already retry once by themselves (selfheal.picture_retry); now the chat says what
   happened in one line, a failed picture gets a plain reason and a Try again button, and a clip that runs out of
   graphics memory is tried once more as a shorter clip.
3. LONG WRITING GOES IN A DOCUMENT: a long guide, plan or report in a plain chat is saved as a document in the side
   panel, and the chat keeps a short opening.
4. HEADS-UP BEFORE BIG JOBS: jobs that hold the graphics card for minutes ask first with the time it takes (Go, Go and
   don't ask again, Not now). Skipped when the user listed several jobs at once (the plan card says it instead).
5. LEARNS FROM CORRECTIONS: "no, it's AWD" is saved for this chat and repeated to the model every message.
6. UNDERSTANDS PHOTOS: a photo with "what is this / what's wrong / find this" is looked at first, and the web search
   is about what's in it.
7. DOUBLE-CHECKS NUMBERS: questions about prices, specs and dates search the web first; a reply with prices that no
   search backed up says they're rough.
8. ONE QUESTION CARD FOR VAGUE BIG ASKS: "make me a game" gets one card with 2 or 3 quick choices and a Start button.

Every check is a cheap word match, so ordinary replies are not slower.
"""

from __future__ import annotations

import re
from typing import Any

from . import db

# ---------------- 1: several jobs from one message ----------------

JOBS: list[tuple[str, re.Pattern[str], str]] = [
    ("picture", re.compile(r"\b(draw|paint|sketch|picture|image|illustrat\w*|portrait|photo of)\b", re.I), "Draw the picture"),
    ("clip", re.compile(r"\b(make (it|her|him|them) move|animate|clip|video|moving)\b", re.I),
     "Make it move (starts as soon as the picture is drawn)"),
    ("music", re.compile(r"\b(music|song|soundtrack|tune|melody)\b", re.I), "Make the music"),
    ("sound", re.compile(r"\b(sound effects?|sfx)\b", re.I), "Make the sound effects"),
    ("character", re.compile(r"\b(make|create|new) (a |an )?character\b", re.I), "Make the character"),
    ("logo", re.compile(r"\blogo\b", re.I), "Make the logo ideas"),
    ("model3d", re.compile(r"\b3d (model|prop|object)s?\b", re.I), "Make the 3D models"),
    ("texture", re.compile(r"\btextures?\b", re.I), "Make the texture"),
    ("search", re.compile(r"\b(look (it )?up|search|find out)\b", re.I), "Search the web"),
]
_JOIN = re.compile(r"\b(and|then|also|after that|plus)\b|,", re.I)


def jobs_in(text: str) -> list[tuple[str, str]]:
    """The separate jobs one message asks for, in the order they're written. Fewer than 2 = not a multi-job ask."""
    text = text or ""
    if len(text) > 1200 or not _JOIN.search(text):
        return []
    # v1.3.1 (Ben's six-part test): a numbered list of asks is answered in its own order; a plan card read from its
    # words listed only two of the six ("Search the web, Draw the picture") and sat under the finished answer
    if len(re.findall(r"(?m)^\s*\d+[.)]\s+\S", text)) >= 3:
        return []
    found = []
    for key, rx, label in JOBS:
        m = rx.search(text)
        if m:
            found.append((m.start(), key, label))
    found.sort()
    keys = [k for _p, k, _l in found]
    if "clip" in keys and "picture" not in keys:  # "animate it and add music": the picture already exists
        found = [(p, k, "Make the latest picture move" if k == "clip" else lab) for p, k, lab in found]
    return [(k, lab) for _p, k, lab in found] if len(found) >= 2 else []


TIMES = {"picture": 30, "clip": 150, "music": 90, "sound": 30, "character": 5, "logo": 60, "model3d": 180,
         "texture": 20, "search": 10}


def plan_card(cid: str, text: str) -> str:
    """Show the plan card for a multi-job message. Returns a note for the tool step ("" when it's one job)."""
    jobs = jobs_in(text)
    if not jobs or not cid:
        return ""
    from . import chatfirst
    secs = sum(TIMES.get(k, 30) for k, _ in jobs)
    when = f"about {max(1, round(secs / 60))} min" if secs >= 90 else "under a minute or two"
    chatfirst._card(cid, f"Doing these in order ({when} in all)", [{"label": lab, "detail": "", "do": {"type": "none"}}
                                                                   for _k, lab in jobs], kind="plan")
    return ("PLAN: this message asks for several jobs, in this order: " + "; ".join(f"{i + 1}. {lab}" for i, (_k, lab)
                                                                                   in enumerate(jobs))
            + ". Start every one now, in this same turn: call each tool you need (a clip waits for the picture by "
              "itself, so call make_clip too). A plan card already lists them for the user.")


# ---------------- 2: fix and retry, and say what happened ----------------

def note_now(cid: str, text: str, options: list[dict[str, Any]] | None = None, kind: str = "note") -> None:
    """A card under the chat's latest reply right now (a job ended after the reply was written)."""
    from . import chatfirst, flows
    f = flows.create("choice", cid, attach=False, question=text[:200], options=(options or [])[:4], recommended=0,
                     picked=-1, card=kind, result="")
    conv = db.get_conversation(cid) or {}
    last = next((m for m in reversed(conv.get("messages") or db.list_messages(cid)) if m["role"] == "assistant"), None)
    if not last:
        return
    s = dict(conv.get("settings") or {})
    fl = dict(s.get("flows") or {})
    fl[last["id"]] = [*(fl.get(last["id"]) or []), f["id"]]
    s["flows"] = fl
    db.update_conversation(cid, {"settings": s})
    _ = chatfirst


def _chat_of_picture_job(job_id: str) -> tuple[str, str] | None:
    with db.tx() as conn:
        r = conn.execute("SELECT id, conversation_id FROM message_pictures WHERE job_id = ?", (job_id,)).fetchone()
    return (r[0], r[1]) if r else None


def plain_reason(error: str) -> str:
    """A failure in one plain sentence."""
    from . import selfheal
    e = error or ""
    if selfheal.is_oom(e) or "vram" in e.lower():
        return "the graphics card ran out of memory"
    if re.search(r"no (picture|image|video) model|not installed|missing|not found", e, re.I):
        return "the model it needs isn't installed"
    if selfheal.is_crash(e):
        return "the picture engine stopped"
    return e.split("\n")[0][:140].rstrip(".") or "something went wrong"


def on_picture_job(job: dict[str, Any]) -> None:
    """A chat picture ended: if it needed a second try, or failed, say so under the chat in one line."""
    if job.get("state") not in ("done", "error") or job["params"].get("scratch"):
        return
    hit = _chat_of_picture_job(job["id"])
    if not hit:
        return
    from . import chatfirst
    _pid, cid = hit
    if job["state"] == "done" and job.get("healed"):
        note_now(cid, f"The first try {job['healed'].split(', so ')[0]}, so I fixed it and tried again: it "
                             "worked.", [], kind="note")
    elif job["state"] == "error":
        note_now(cid, f"The picture didn't work: {plain_reason(job.get('error') or '')}.",
                        [{"label": "Try again", "detail": "Draw it again (smaller if it ran out of memory).",
                          "do": {"type": "send", "value": "Please try that picture again."}}], kind="open")


def on_clip_job(job: dict[str, Any]) -> None:
    """A clip ended. Out of memory (or the engine stopped): try once more as a shorter clip, and say so."""
    from . import selfheal, story_clips
    if job.get("state") != "error" or job["params"].get("_healed"):
        return
    with db.tx() as conn:
        r = conn.execute("SELECT picture_id, conversation_id FROM picture_clips WHERE job_id = ?", (job["id"],)).fetchone()
    if not r:
        return
    from . import chatfirst, video
    err = job.get("error") or ""
    if selfheal.setting_on() and (selfheal.is_oom(err) or selfheal.is_crash(err)):
        p = {**job["params"], "seconds": 3, "_healed": True}
        try:
            again = video.manager.start(p)
            with db.tx() as conn:
                conn.execute("UPDATE picture_clips SET job_id = ?, error = '' WHERE picture_id = ?", (again["id"], r[0]))
            note_now(r[1], f"The clip stopped ({plain_reason(err)}), so I'm trying a shorter 3 second one.", [],
                            kind="note")
            return
        except Exception:  # noqa: BLE001 - fall through to the plain message
            pass
    _ = story_clips
    note_now(r[1], f"The clip didn't work: {plain_reason(err)}.",
                    [{"label": "Try again", "detail": "Start the clip again.",
                      "do": {"type": "send", "value": "Please try making it move again."}}], kind="open")


# ---------------- 3: long writing goes in a document ----------------

DOC_WORDS = 700
_DOCLIKE = re.compile(r"^(#{1,3} |\*\*[^*\n]{3,60}\*\*\s*$|\d+\. )", re.M)


def to_document(text: str) -> str:
    """A long guide, plan or report becomes a Markdown document in the side panel; the chat keeps the opening."""
    if not text or "<artifact" in text or "```" in text or "<choices" in text:
        return text
    if len(text.split()) < DOC_WORDS or len(_DOCLIKE.findall(text)) < 3:
        return text
    paras = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    first = paras[0] if paras and not _DOCLIKE.match(paras[0]) and len(paras[0]) < 600 else ""
    body = text.strip()[len(first):].strip() if first else text.strip()
    head = next((ln.lstrip("#* ").rstrip("* ") for ln in body.splitlines() if ln.strip()), "Document")[:70]
    from . import artifacts
    title = head if len(head) > 3 else "Document"
    intro = first or "Here it is, as a document you can read, edit and download."
    return (f"{intro}\n\n<artifact id=\"{artifacts.slug(title)}\" type=\"markdown\" title=\"{title}\">\n{body}\n"
            "</artifact>\n\nIt's open in the panel. Ask me to change any part.")


# ---------------- 4: heads-up before big jobs ----------------

BIG: dict[str, tuple[str, str]] = {
    "make_clip": ("a 5 second clip", "about 2 to 4 minutes"),
    "make_song": ("the music", "about 1 to 2 minutes"),
}
BIG_PAGE_JOBS = {"3d_props": ("the 3D models", "about 2 to 4 minutes each"),
                 "game_music": ("the music", "about 1 to 2 minutes")}


def heads_up(name: str, args: dict[str, Any], ctx: dict[str, Any]) -> str | None:
    """Before a job that holds the graphics card for minutes, ask first (once per chat and kind, and never after
    "don't ask again"). Returns the tool result to give the model, or None to go ahead."""
    if ctx.get("go") or ctx.get("plan") or not ctx.get("cid"):
        return None
    what = BIG.get(name) or (BIG_PAGE_JOBS.get(str(args.get("job") or "")) if name == "page_job" else None)
    if not what or db.get_setting("heads_up", "on") == "off":
        return None
    if name == "make_clip":
        from . import story_clips
        if not story_clips.pick_engine():  # no video model yet: the tool offers one instead
            return None
    from . import chatfirst
    label, time_ = what
    run = {"type": "run", "value": name, "args": args}
    chatfirst._card(ctx["cid"], f"Making {label} takes {time_}. Chat replies pause while the graphics card is busy.",
                    [{"label": "Go", "detail": "", "do": run},
                     {"label": "Go, and don't ask again", "detail": "", "do": {**run, "quiet": True}},
                     {"label": "Not now", "detail": "", "do": {"type": "skip"}}], kind="go")
    return (f"Not started yet: a card asks the user first ({label} takes {time_}). Say in one line that it starts "
            "when they press Go. Don't say it's being made.")


async def run_from_card(do: dict[str, Any], cid: str) -> str:
    from . import agent
    if do.get("quiet"):
        db.set_setting("heads_up", "off")
    return await agent.do(str(do.get("value") or ""), dict(do.get("args") or {}), {"cid": cid, "go": True})


# ---------------- 5: learns from corrections ----------------

_CORRECT = re.compile(
    r"^\s*(no[,.!]?\s+|nope[,.!]?\s+|actually[,]?\s+|wrong[,.!]?\s+|not quite[,.!]?\s+|i said\s+|i meant\s+|"
    r"correction:\s*)(?P<fact>.{4,200})", re.I)
_FACTY = re.compile(r"\b(it'?s|it is|is|are|was|has|have|i have|i'?m|my|her|his|their|they|she|he|not|meant|said)\b", re.I)
MAX_FACTS = 10


def correction(text: str) -> str:
    """The corrected fact in a message like "no, it's AWD" (or "" when it isn't a correction)."""
    t = (text or "").strip()
    if len(t) > 300 or "?" in t[:40]:
        return ""
    m = _CORRECT.match(t)
    if not m:
        return ""
    fact = m.group("fact").strip().rstrip(".!")
    return fact if _FACTY.search(fact) else ""


def learn(conv: dict[str, Any], text: str) -> str:
    fact = correction(text)
    if not fact or not conv.get("id"):
        return ""
    s = dict(conv.get("settings") or {})
    facts = [f for f in (s.get("corrections") or []) if f.lower() != fact.lower()]
    facts = (facts + [fact])[-MAX_FACTS:]
    s["corrections"] = facts
    db.update_conversation(conv["id"], {"settings": s})
    conv["settings"] = s
    return fact


def corrections_note(conv: dict[str, Any], newest: str) -> str:
    facts = list((conv.get("settings") or {}).get("corrections") or [])
    if not facts:
        return ""
    now = f" The user just corrected you: \"{newest}\". Say \"got it\" in a few words, fix the answer, and don't " \
          "argue." if newest else ""
    return ("CORRECTIONS THE USER MADE IN THIS CHAT (these are true, use them in every reply from now on): "
            + "; ".join(facts) + "." + now
            + " If one is a lasting fact about the user (their car, their name), also save it with remember.")


# ---------------- 6: understands photos ----------------

PHOTO_ASK = re.compile(r"\b(what('?s| is) (this|that|it|wrong)|identify|which (part|model|plant|one)|what (part|model|"
                       r"kind|type|plant|bug|error)|find (this|it|one)|where (can|do) i (buy|get)|how (do|can) i fix|"
                       r"what does (this|it) mean|error|broken|recogni[sz]e)\b", re.I)
DESCRIBE = ("Name exactly what this photo shows in one line of at most 20 words, for a web search: brand, model, part "
            "name, printed numbers or the exact error text if any. No sentence, just the words.")


def photo_ask(text: str) -> bool:
    return bool(PHOTO_ASK.search(text or "")) or not (text or "").strip()


async def describe_photo(urls: list[str]) -> str:
    from . import llm
    msgs = [{"role": "user", "content": [*({"type": "image_url", "image_url": {"url": u}} for u in urls[:2]),
                                         {"type": "text", "text": DESCRIBE}]}]
    out: list[str] = []
    async for ev in llm.manager.chat_stream(msgs, {"think": False, "max_tokens": 60, "temperature": 0.1}):  # type: ignore[arg-type]
        if ev.get("type") == "content":
            out.append(ev["text"])
    return re.sub(r"\s+", " ", "".join(out)).strip().strip('"')[:200]


# ---------------- 7: double-checks numbers ----------------

NUMBERS_ASK = re.compile(r"\b(how much (is|are|does|do|would|will)|price|prices|cost|costs|msrp|cheapest|specs?|"
                         r"horsepower|mpg|battery life|release date|come out|coming out|released|launch date|top speed|"
                         r"torque|how many (gb|tb|watts|miles|calories)|salary|interest rate|tax rate)\b", re.I)
_MONEY = re.compile(r"[$€£]\s?\d|\b\d[\d,.]*\s?(dollars|usd|euros|pounds)\b", re.I)


def asks_numbers(text: str) -> bool:
    from . import modes  # v0.83.2: a sum you gave all the numbers for is worked out, not looked up
    return bool(NUMBERS_ASK.search(text or "")) and not modes.is_calculation(text or "")


def rough_numbers(reply: str, searched: bool) -> str:
    """A reply with prices that no search backed: one honest line at the end."""
    if searched or not _MONEY.search(reply or "") or "rough" in (reply or "").lower()[-400:]:
        return reply
    return reply.rstrip() + "\n\n*Prices here are rough estimates I couldn't confirm with a search.*"


# ---------------- 8: one question card for vague big asks ----------------

VAGUE = re.compile(r"^\s*(please\s+)?(can you\s+|could you\s+)?(make|build|create|write|plan|design|give)( me)?\s+"
                   r"(a|an|my|some)\s+(?P<thing>game|story|app|website|site|trip|vacation|party|workout|diet|meal "
                   r"plan|book|novel|comic|song|logo|business plan|budget|schedule|course|lesson|mod|world|campaign)"
                   r"\s*[.!]?\s*$", re.I)


def vague_big(text: str) -> str:
    """The thing a short, vague big ask is about ("game" for "make me a game"), or ""."""
    m = VAGUE.match(text or "")
    return m.group("thing").lower() if m else ""


def form_note(thing: str) -> str:
    return (f"NOTE: \"{thing}\" is a big ask with no details. Before making anything, call ask_choice ONCE with "
            "the most important question as question/options, and up to 2 more in 'more' (each with its own "
            "question and 2 to 4 short options; for a game: genre, length, look). It shows as one card with a "
            "Start button. Say one short line, nothing else.")


# ---------------- 9: "show me" a real thing shows real photos ----------------
# Ben's test (2026-12-08): "Show me the Eiffel tower" drew four AI towers with one giant arch. A real place, thing or
# famous person gets real photos from Wikimedia Commons (free, with the page each came from); Burrow only draws when
# the user asks to draw, make or imagine something.

SHOW = re.compile(r"^\s*(please\s+)?(can you\s+|could you\s+)?(show me|let me see|what does|what do|photos? of|pictures? of|"
                  r"images? of)\s+(?P<what>.{2,80}?)(\s+look(s)? like)?\s*[?.!]*\s*$", re.I)
_MAKE = re.compile(r"\b(draw|paint|sketch|imagine|make|generate|create|render|design|art|anime|cartoon|fantasy|style|"
                   r"version|as a|wearing|fictional|story|scene|character|you|yourself|me|her|him|them|us|my|our)\b", re.I)


def show_real(text: str) -> str:
    """The real thing a message wants to see ("the Eiffel tower"), or "" (draw it as usual)."""
    m = SHOW.match(text or "")
    if not m:
        return ""
    if m.group(3).lower().startswith("what") and not m.group(5):  # "what does it mean" is not a look
        return ""
    what = re.sub(r"^(a |an |the )?(photo|picture|image)s? of ", "", m.group("what").strip(), flags=re.I).strip()
    if m.group(5):  # v0.83.1 "show me what the inside of a Model Y looks like": the thing is after "what"
        what = re.sub(r"^what\s+(does\s+|do\s+)?", "", what, flags=re.I).strip()
    if re.match(r"(how|why|where|when|which|what|who|it|this|that|these|those|some|something)\b", what, re.I):
        return ""
    if not what or _MAKE.search(what):
        return ""
    names = {str(c.get("name") or "").lower() for c in db.list_characters()}
    if any(n and n in what.lower() for n in names):  # one of the user's own characters: draw them
        return ""
    if _DIGITAL.search(what):  # v0.84.1 a game's texture is not on Wikimedia Commons (Ben got grey noise)
        return ""
    return what


# v0.84.1 (Ben: "Show me the texture for a Minecraft grass block" got grey Commons photos AND started making a texture).
# Things inside games and apps are seen on their own sites and wikis, not in real photos.
_DIGITAL = re.compile(r"\b(textures?|sprites?|skins?|icons?|logos?|fonts?|ui|menus?|screenshots?|in[- ]game|pixel art|"
                      r"emojis?|minecraft|roblox|fortnite|terraria|stardew|pokemon|pok\u00e9mon|zelda|mario|sims|"
                      r"game|video game|website|web ?site|app|wallpaper)\b", re.I)
DIGITAL_NOTE = ("NOTE: the user wants to SEE something from a game, app or website as it really is. Don't write a "
                "picture tag, don't draw it and don't start making one. Describe it in 1 to 3 sentences and link the "
                "official page or wiki (from the WEB RESULTS) where they can see it. Offer to make their own version "
                "only as a short last line.")


def show_digital(text: str) -> bool:
    """v0.84.1 "show me the texture for a Minecraft grass block": a look at a real thing inside a game or app."""
    m = SHOW.match(text or "")
    return bool(m and _DIGITAL.search(m.group("what")) and not re.search(
        r"\b(draw|paint|make|generate|create|design|render|imagine)\b", text, re.I))


COMMONS = "https://commons.wikimedia.org/w/api.php"


async def find_photos(what: str, n: int = 4) -> list[dict[str, str]]:
    """[{title, image, page}] real photos of `what` from Wikimedia Commons."""
    import httpx

    from . import websearch
    params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": "6",
              "gsrsearch": f"{what} filetype:bitmap", "gsrlimit": str(n * 3), "prop": "imageinfo",
              "iiprop": "url|mime", "iiurlwidth": "640"}
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent": websearch.BOT_UA}) as c:
        r = await c.get(COMMONS, params=params)
    pages = sorted(((r.json().get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 99))
    out = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        if not str(info.get("mime") or "").startswith(("image/jpeg", "image/png", "image/webp")) or not info.get("thumburl"):
            continue
        title = re.sub(r"^File:|\.\w+$", "", str(p.get("title") or "")).replace("_", " ")[:80]
        out.append({"title": title, "image": info["thumburl"], "page": info.get("descriptionurl") or ""})
        if len(out) >= n:
            break
    return out


def photos_card(cid: str, what: str, found: list[dict[str, str]]) -> None:
    from . import chatfirst
    chatfirst._card(cid, f"Real photos of {what}", [{"label": f["title"], "detail": f["page"], "image": f["image"],
                                                    "do": {"type": "none"}} for f in found], kind="photos")


PHOTOS_NOTE = ("NOTE: real photos of this are shown to the user in a card with your reply (from Wikimedia "
               "Commons). Don't write a picture tag, don't draw it and don't make an SVG, map or page of it. Answer in 1 to 3 sentences about it. If they "
               "want an AI picture instead, they can ask you to draw it.")


NO_PHOTOS_NOTE = ("NOTE: the user wants to see a real thing. Don't write a picture tag and don't draw it (an AI "
                  "drawing of a real thing can be wrong). Describe it in 1 to 3 sentences from the WEB RESULTS and give "
                  "links where they can see real photos.")


_TOOL_CALL = re.compile(r"<tool_call>.*?(</tool_call>|$)|<function=[\w.-]+>.*?(</function>|$)", re.S)
NO_ANSWER = ("Sorry, I didn't get to a real answer that time. Ask me again and I'll look it up properly.")
_SEARCH_FN = re.compile(r"<function=\w*search\w*>|\"name\"\s*:\s*\"\w*search\w*\"", re.I)
_CALL_ARG = re.compile(r"<parameter=\w+>\s*(.+?)\s*(?:</parameter>|$)|\"(?:query|q|search)\"\s*:\s*\"([^\"]+)\"", re.S)


def search_call(text: str) -> str:
    """v0.83.4 (Ben's second check): a reply that is only a raw web search call ("<tool_call><function=web_search>…").
    Returns the search it wanted, so Burrow runs it for real and writes the reply again; "" for anything else."""
    if "<tool_call>" not in text and "<function=" not in text:
        return ""
    calls = [m.group(0) for m in _TOOL_CALL.finditer(text)]
    call = next((c for c in calls if _SEARCH_FN.search(c)), "")
    left = _TOOL_CALL.sub("", text)
    if not call or len(re.split(r"(?im)^\W*\**sources\**\W*$", left)[0].split()) >= 40:
        return ""
    m = _CALL_ARG.search(call)
    return " ".join((m.group(1) or m.group(2) or "").split())[:200] if m else ""


def strip_tool_calls(text: str) -> str:
    """v0.83.3 (Ben's chat check): the model sometimes writes a raw tool call as its reply ("<tool_call>…"). The call
    can't run there, so it's taken out; a reply that was nothing else says so instead of showing code."""
    if "<tool_call>" not in text and "<function=" not in text:
        return text
    kept = _TOOL_CALL.sub("", text).strip()
    body = re.split(r"(?im)^\W*\**sources\**\W*$", kept)[0].strip()
    return kept if len(body.split()) >= 12 else NO_ANSWER


# ---------------- hooks ----------------

def late_notes(conv: dict[str, Any], text: str, story: bool) -> list[str]:
    """Per-message notes for the reply (corrections, vague asks)."""
    out = []
    fact = learn(conv, text) if text else ""
    note = corrections_note(conv, fact and text)
    if note:
        out.append(note)
    thing = "" if story else vague_big(text)
    if thing:
        out.append(form_note(thing))
    pc = "" if story else pc_note(text)
    if pc:
        out.append(pc)
    for extra in ("" if story else days_note(text), "" if story else length_note(text),
                  "" if story else casual_note(text), "" if story else pick_after_vague(conv, text),
                  "" if story else ability_note(text)):
        if extra:
            out.append(extra)
    return out


_ABILITY = re.compile(r"^\s*((can|could|do) you (make|draw|create|write|code|search|read|see|hear|sing|play|do|help)( me)?"
                      r" (?!(a|an|the|my|me|this|that|it|some|one|with|fix|out)\b)[\w' -]{0,25}\?*\s*$|what (can|else can) you (do|make|help( me)? with)\b|how can you help\b)", re.I)


def ability_note(text: str) -> str:
    """v1.0.1 (Ben's fourth chat check: "Can you make pictures?" got a picture drawn as a demo): a question about
    what Burrow can do gets a short answer, not the thing itself."""
    if not _ABILITY.search(text or "") or len((text or "").split()) > 9:
        return ""
    return ("NOTE: the user asks WHETHER you can, not for one yet. Answer yes or no and how to ask for it, in two or "
            "three sentences. Make nothing now: no <picture>, <artifact>, <sound> or other tags, and no example.")


# v0.91.1 (Ben's chat check, 2026-12-18): six everyday answers ran 182-260 words though the base rules ask for about
# 150. Rules far up in the instructions fade; a one-line budget beside the newest message holds.
_QUICK = re.compile(
    r"^\s*(is it (bad|ok|okay|safe|fine|normal|true)|is there|are there|can i|should i|do i|does|how often|how long|"
    r"how many|how much|what'?s the difference|what is the difference|difference between|why (is|do|does|are)|"
    r"how do i|how can i|how to|what (tire|size|kind|type|temperature|temp|setting)|what'?s the best way to|"
    r"what('?s| is) a good \w+( \w+)?\s*\??$|what (does|do) [\w' -]{1,40} (do|mean)\b)\b|^\s*(is|are|can|does|do|should|will|would) [\w' -]{1,60}\?\s*$"
    r"|\bwhat (should|do) i do( right now| now)?\b|\bhow much should i\b"
    r"|^\s*[\w' -]{1,40}\bor\b[\w' ,-]{1,90}(\?|$)", re.I)
_HOW = re.compile(r"^\s*(how do i|how can i|how to|how should i|what'?s the best way to)\b|\bhow do i\b", re.I)
_SIMPLE = re.compile(r"\b(in plain english|plain words|keep it simple|simple terms|simply|like i'?m (5|five|a kid)|eli5|"
                     r"to a (kid|child|\d+.year.old))\b", re.I)
_CASUAL = re.compile(r"^\s*(i'?m (so )?bored|entertain me|tell me a joke|make me laugh|cheer me up|say something (fun|funny)|"
                     r"surprise me|how are you|what'?s up|sup|hey|hi|hello)\b", re.I)
_BIG_ASK = re.compile(r"\b(plan|write|guide|step.by.step|in detail|detailed|everything|full|complete|list|recipe|"
                      r"compare|essay|story|code|mod|explain (it )?(fully|in depth))\b", re.I)


def casual_note(text: str) -> str:
    """v0.96.1 (Ben's 13th check: "I'm bored, entertain me" built a 1,600-word game page)."""
    t = (text or "").strip()
    if not _CASUAL.search(t) or len(t.split()) > 12:
        return ""
    return ("SHAPE FOR THIS REPLY: casual chat. Answer like a friend in a few sentences (a joke, a riddle, a fun fact, "
            "or a quick game played right here in the chat), under about 80 words. Don't build a page, app or artifact.")


_QUOTE_ASK = re.compile(r"\b(what did [\w .'-]{2,40} say|speech|poem|lyrics|quote|famous lines?|(inaugural|gettysburg|farewell) address)\b", re.I)
_WHOLE = re.compile(r"\b(full|whole|entire|complete|all (of )?the) (text|speech|poem|lyrics|words)\b|\bword for word\b", re.I)


def length_note(text: str) -> str:
    """A word budget for a quick everyday question ("is it bad to…", "X or Y?", "difference between…").
    v0.91.2 (Ben's 12th check): how-tos lost their numbered steps under the budget, and answers still ran 181-193
    words, so the budget is 130 and how-tos keep their steps."""
    t = (text or "").strip()
    if t and _QUOTE_ASK.search(t) and len(t.split()) <= 25 and not _WHOLE.search(t):
        # v1.2.2 (Ben's 15th check: a made-up "1990 Lincoln speech" got the whole Gettysburg Address, 341 words)
        return ("LENGTH FOR THIS REPLY: under about 130 words. Quote at most two lines of any speech, poem, song or "
                "book, and offer the full text instead of pasting it.")
    if t and _SIMPLE.search(t) and len(t.split()) <= 25 and not _BIG_ASK.search(t):
        return ("LENGTH FOR THIS REPLY: the user asked for it simple. Under about 110 words, everyday words, one short "
                "example at most. No headings.")
    if not t or len(t.split()) > 25 or not _QUICK.search(t) or _BIG_ASK.search(t) or _CASUAL.search(t):
        return ""
    how = bool(_HOW.search(t))
    return ("LENGTH FOR THIS REPLY: a quick everyday question. Keep the answer under about 130 words (the Sources list "
            "and Checked line don't count). " + (
                "Give the way to do it as a short numbered list of steps (1., 2., 3.), one line each, then at most "
                "one tip." if how else
                "The answer first, then only the three or four points that matter most. Leave out rare cases and "
                "long tips lists."))


def pick_after_vague(conv: dict[str, Any], text: str) -> str:
    """v0.96.1 (Ben's 13th check: "Dig into a specific size or budget" searched three times, then only asked "What size
    or budget are you thinking?")."""
    from . import websearch  # late import
    t = (text or "").strip()
    if not t or len(t.split()) > 14 or not (websearch._VAGUE_FOLLOW.search(t) or websearch.FOLLOW_ON.search(t)):
        return ""
    return ("SHAPE FOR THIS REPLY: a vague follow-up. Don't answer with only a question: give your best picks for the "
            "two or three most common choices (for example the usual sizes or budget levels) from what you know and "
            "any results, then ask one short question to narrow it further.")


_DAYS = re.compile(r"\b(\d+|two|three|four|five|six|seven|a)[ -]?(day|night)s?\b|\bweekend\b|\bitinerary\b|\bweek.long\b",
                   re.I)
_TRIP = re.compile(r"\b(trip|visit|vacation|holiday|getaway|itinerary|weekend in|days? in)\b", re.I)


def days_note(text: str) -> str:
    """v0.91.1 "Plan a cheap 3 day weekend trip to Chicago" came back by topic (lodging, transport) with no days."""
    t = text or ""
    if not (_DAYS.search(t) and _TRIP.search(t) and re.search(r"\b(plan|itinerary|schedule|what (to|should we) do)\b", t, re.I)):
        return ""
    return ("SHAPE FOR THIS REPLY: a trip plan. Lay it out day by day under headings like \"Day 1 (Friday)\", \"Day 2\", "
            "each with morning, afternoon and evening, then a short cost total.")


# v0.83.6 (Ben's third check): "What graphics card do I have?" tried to run a command and got no answer. Burrow
# already knows this PC's parts, so questions about them get them in the notes.
_MY_PC = re.compile(
    r"\b(my|this|our) (pc|computer|laptop|desktop|rig|machine|system|graphics card|gpu|video card|ram|memory|cpu|"
    r"processor|specs?)\b|\b(graphics card|gpu|video card|ram|memory|cpu|processor|vram|specs?)\b.{0,25}\b(do|have) "
    r"i (have|got)\b|\bcan (i|my (pc|computer|laptop)) run\b", re.I)


# v1.0.1 (Ben's fourth chat check: "my laptop fan is loud" was told about the RAM free on the PC running Burrow)
_OTHER_DEVICE = re.compile(r"\b(laptop|notebook|macbook|mac|phone|iphone|android|tablet|ipad|chromebook|xbox|"
                           r"playstation|ps[45]|router|printer)\b|\b(kid|son|daughter|wife|husband|work|friend|mom|"
                           r"dad|school)'?s? (pc|computer)\b", re.I)


def _on_battery_pc() -> bool:
    """Is the PC running Burrow a laptop (it has a battery)? Then "my laptop" means this one."""
    try:
        import psutil
        return psutil.sensors_battery() is not None
    except Exception:  # noqa: BLE001
        return False


def pc_note(text: str) -> str:
    if not text or not _MY_PC.search(text):
        return ""
    other = _OTHER_DEVICE.search(text)
    if other and not (re.match(r"(laptop|notebook)", other.group(0), re.I) and _on_battery_pc()):
        return ""
    import platform

    from . import gpu, host
    parts = []
    try:
        g = gpu.status()
        if g.get("available") and g.get("name"):
            parts.append(f"graphics card {g['name']} with {round((g.get('total_mb') or 0) / 1024)} GB of video memory")
    except Exception:  # noqa: BLE001
        pass
    mem = host.meminfo_mb()
    if mem:
        parts.append(f"{round(mem[0] / 1024)} GB of RAM ({round(mem[1] / 1024)} GB free now)")
    cpu = (platform.processor() or "").strip()
    if cpu:
        parts.append(f"processor {cpu[:80]}")
    if not parts:
        return ""
    return ("THIS PC (read by Burrow just now, so it's true; no command is needed to find it): " + "; ".join(parts)
            + ". Answer questions about the user's own PC from this.")


class _Want:  # agent.EXTRA_WANTS entries need .search: these messages get the tool step
    def search(self, text: str) -> bool:
        return bool(jobs_in(text) or vague_big(text))


def _register() -> None:
    from . import agent, images, video
    if on_picture_job not in images.manager.listeners:
        images.manager.listeners.append(on_picture_job)
    if on_clip_job not in video.manager.listeners:
        video.manager.listeners.append(on_clip_job)
    if not any(isinstance(w, _Want) for w in agent.EXTRA_WANTS):
        agent.EXTRA_WANTS.append(_Want())  # type: ignore[arg-type]


_register()


# ---------------- v0.89.1 "near me" without a town ----------------

_NEAR = re.compile(r"\b(near me|nearby|near here|around here|close to me|close by|in my (area|town|city|neighbou?rhood))\b",
                   re.I)
_PLACE = re.compile(r"\b\d{5}\b|\b(in|near|around|at) [A-Z][a-z]+|\b[A-Z][a-z]+, ?[A-Z]{2}\b")
NEAR_ME_NOTE = ("The user asked for something near them, but Burrow doesn't know their town. Don't search and don't "
                "name any place, business or address. Ask in one short question for their city or ZIP code, and in "
                "one or two sentences say what makes a good pick (so they know what to look for meanwhile).")


def near_me_no_place(text: str, earlier: list[str] | None = None) -> bool:
    """ "pizza near me" with no town in this message or the chat so far ."""
    if not _NEAR.search(text or ""):
        return False
    return not any(_PLACE.search(t or "") for t in [text, *(earlier or [])[-6:]])
