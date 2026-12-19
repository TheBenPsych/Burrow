"""v0.49.0 Feels like Claude.

- Next-step buttons: after an ordinary reply that didn't end with its own pick list, the small helper model (on the
  processor) suggests two or three short next steps, shown as buttons under the reply.
- Artifacts update in place: to change part of a big page the AI can write only the change
  (<artifact-edit id="x"><find>old</find><replace>new</replace></artifact-edit>). Burrow applies it to the latest
  version and saves the whole page, so the side panel shows the new version without the AI writing it all again.
- Chats file themselves: a new chat outside a project that clearly belongs to one of your projects is moved into it
  (with Undo in "What Burrow did by itself").
- Any language: pick a language and every reply is written in it; the app's own words are translated by the helper
  model, once, and kept.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import artifacts, autolog, db

router = APIRouter()

EDIT_RE = re.compile(r"<artifact-edit\b([^>]*)>(.*?)</artifact-edit\s*>", re.I | re.S)
PAIR_RE = re.compile(r"<find>\n?(.*?)\n?</find>\s*<replace>\n?(.*?)\n?</replace>", re.I | re.S)

EDIT_PROMPT = """
3. Small changes to a big artifact: instead of writing it all again, you may write only the change:
<artifact-edit id="the-same-id">
<find>exact text from the current version</find>
<replace>the new text</replace>
</artifact-edit>
You can put several find/replace pairs in one edit. The find text must match the current version exactly."""

NEXT_PROMPT = """Below is the end of a chat. Suggest 3 short next messages the USER might send now, in the user's own
voice, 2 to 8 words each. Prefer things they'd want DONE next over questions: Burrow can draw pictures, make a picture
move, write and build Minecraft mods and apps, make songs and sounds, logos, textures and 3D models, and continue
stories. Each one must follow from THIS chat (answer a question the AI just asked, or take the same work one step
further, like "Make it move", "Add a boss fight", "Draw this scene"). At most one question to the AI. Never suggest
changes to code, apps or pages unless the chat is about them. One per line, starting with "- ". No numbering, no quotes."""

# v0.78.4: words from old example suggestions that small models copied into every chat; dropped unless the chat used them
_COPIED = {"make it shorter": "shorter", "add a dark mode": "dark mode", "show me the progress": "progress",
           # v0.83.3 Ben's chat check: "Make it move" under a list of TV deals
           "make it move": "<picture", "draw this scene": "<picture", "add a boss fight": "boss"}

FILE_PROMPT = """A new chat started with the message below. Which of these projects does it clearly belong to? Reply with
the project number only, or 0 when none clearly fits.
{projects}"""

TRANSLATE_PROMPT = """Translate each line below into {lang}. These are short labels and sentences from an app's screens.
Keep the same number of lines, in the same order, one translation per line, no numbering, no notes. Keep names like
Burrow, LoRA, GPU and file names as they are."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS translations (
    lang TEXT NOT NULL,
    src TEXT NOT NULL,
    out TEXT NOT NULL,
    PRIMARY KEY (lang, src)
);
"""
_ready = False
_pending: dict[str, set[str]] = {}
_working: set[str] = set()


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


async def _ask(system: str, user: str, max_tokens: int = 200) -> str:
    from . import learn  # late import
    return await learn._ask(system, user, max_tokens)


# ---------------- artifacts update in place ----------------

def edit_prompt(conv: dict[str, Any]) -> str:
    return EDIT_PROMPT if artifacts.setting_on(conv) and db.get_setting("artifact_edits", True) else ""


def latest_artifact(cid: str, aid: str, before: str = "") -> dict[str, Any] | None:
    found = None
    for m in db.list_messages(cid):
        if m["id"] == before:
            break
        if m["role"] != "assistant":
            continue
        for a in artifacts.parse(m.get("content") or "")["artifacts"]:
            if a["id"] == aid:
                found = a
    return found


def apply_edits(cid: str, text: str, before: str = "") -> tuple[str, list[str]]:
    """Turn every <artifact-edit> in a reply into the whole updated artifact. Returns (text, problems)."""
    problems: list[str] = []

    def one(m: re.Match[str]) -> str:
        attrs = artifacts._attrs(m.group(1))
        aid = artifacts.slug(attrs.get("id") or attrs.get("identifier") or "")
        cur = latest_artifact(cid, aid, before)
        if not cur:
            problems.append(f"no artifact called {aid}")
            return m.group(0)
        content = cur["content"]
        n = 0
        for f, r in PAIR_RE.findall(m.group(2)):
            if f and f in content:
                content = content.replace(f, r, 1)
                n += 1
            elif f.strip() and f.strip() in content:
                content = content.replace(f.strip(), r.strip(), 1)
                n += 1
            else:
                problems.append(f"couldn't find a part of {cur['title']} to change")
        if not n:
            return m.group(0)
        lang = f' language="{cur["language"]}"' if cur.get("language") else ""
        return f'<artifact id="{cur["id"]}" type="{cur["type"]}" title="{cur["title"]}"{lang}>\n{content}\n</artifact>'
    return EDIT_RE.sub(one, text), problems


# ---------------- next-step buttons ----------------

def next_on() -> bool:
    return bool(db.get_setting("next_steps", True))


def parse_steps(text: str) -> list[str]:
    out = []
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    for ln in lines:
        # v0.83.6 (Ben's third check): small helpers also number them or bold them; those were all dropped (no buttons)
        m = re.match(r"^(?:[-*•]|\d+[.)])\s*(.+)$", ln)
        s = m.group(1) if m else (ln if len(lines) <= 4 and len(ln.split()) <= 8 else "")
        s = s.strip().strip("*").strip().strip("\"'“”").strip()
        if 2 <= len(s) <= 60 and not s.endswith(":"):
            out.append(s)
    return list(dict.fromkeys(out))[:3]


async def next_steps(cid: str) -> list[str]:
    conv = db.get_conversation(cid)
    if not conv or not next_on():
        return []
    from . import helper  # late import
    msgs = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant")][-4:]
    if not msgs or msgs[-1]["role"] != "assistant" or artifacts.parse(msgs[-1]["content"] or "")["choices"]:
        return []
    first = action_steps(cid, msgs[-1])  # v0.82.0 real next actions first ("Make it move" under a new picture)
    if not helper.picked_id():
        return first  # the rest only with the small helper model, so the graphics card is never used for this
    chat = "\n\n".join(f"{m['role'].upper()}: {_for_steps(m['content'])}" for m in msgs)
    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    if project:
        about = (project.get("description") or project.get("instructions") or "").strip()[:300]
        chat = f"(This chat is in the project \"{project['name']}\"{': ' + about if about else ''})\n\n" + chat
    got = fit_steps(parse_steps(await _ask(NEXT_PROMPT, chat, 80)), chat)
    if not got and not first:  # v0.89.1 (Ben's sixth check: no buttons under two sourced answers): one more try
        got = fit_steps(parse_steps(await _ask(NEXT_PROMPT, chat[-1500:], 80)), chat)
    if not got and not first:  # v0.90.5 (Ben's eighth check): still none, so take the reply's own closing offer
        got = offer_steps(msgs[-1]["content"] or "")
    return list(dict.fromkeys(first + [g for g in got if g.lower() not in {f.lower() for f in first}]))[:3]


_OFFER = re.compile(r"(?:want me to|would you like me to|should i|shall i|i can|i could|happy to)\s+([^?.!\n]{4,90})[?.!]",
                    re.I)


def offer_steps(reply: str) -> list[str]:
    """The offer at the end of a reply ("Want me to narrow these down by size or budget?") as a button. Without one,
    a sourced answer gets "Search again with different wording" (it searches the same question)."""
    body = re.sub(r"\n\s*(\*\*)?(sources?|checked)(\*\*)?\s*:.*$", "", reply or "", flags=re.I | re.S)
    found = _OFFER.findall(body[-600:])
    if found:
        s = re.sub(r"^(help you |go ahead and )", "", found[-1].strip())
        s = re.sub(r"\b(your|you)\b", lambda m: "my" if m.group(1).lower() == "your" else "me", s)
        s = s[0].upper() + s[1:]
        return [s[:60].rsplit(" ", 1)[0] if len(s) > 60 else s]
    # v1.3.1 (Ben's six-part test): not under an answer that also made pages, files or pictures (it would search
    # the whole list of asks again)
    many = len(re.findall(r"(?m)^#{1,4}\s", reply or "")) >= 3 or re.search(r"<(artifact|file|picture)\b", reply or "", re.I)
    if not many and re.search(r"^\s*(\*\*)?sources?(\*\*)?\s*:", reply or "", re.I | re.M):
        return ["Search again with different wording"]
    return []


def _for_steps(text: str) -> str:
    """A message as the helper reads it for next steps: no sources list or links (they crowded out the answer in
    sourced replies), the start and the end (where an offer usually is)."""
    t = re.sub(r"\n\s*(\*\*)?sources?(\*\*)?\s*:?(\*\*)?\s*\n.*$", "", text or "", flags=re.I | re.S)
    t = re.sub(r"https?://\S+|\[\d+\]", "", t).strip()
    return t if len(t) <= 1200 else t[:850] + " … " + t[-350:]


def action_steps(cid: str, last: dict[str, Any]) -> list[str]:
    """Next steps Burrow can do for sure, from what the last reply made (no model needed)."""
    from . import pictures
    out = []
    pics = [p for p in pictures.list_for(cid) if p.get("message_id") == last.get("id") and p.get("state") == "done"]
    if pics and all(has for rx, has in _needs_model() if rx.search("make it move")):  # v1.2.2 only with a video model
        out.append("Make it move")
    return out


def fit_steps(steps: list[str], chat: str) -> list[str]:
    """Drop copied example suggestions that have nothing to do with the chat."""
    low = chat.lower()
    out = []
    for s in steps:
        t = s.lower().rstrip(".!")
        # v0.90.4 (Ben's seventh check: "Draw this scene from the story" under TV deals and flight prices): copied
        # examples count when they START the suggestion, and story suggestions need a story in the chat
        if any(t.startswith(k) and mark not in low for k, mark in _COPIED.items()):
            continue
        if _STORYISH.search(t) and not _STORYISH.search(low):
            continue
        if any(rx.search(t) and not has for rx, has in _needs_model()):  # v1.2.2 no "Make a song" with no music model
            continue
        out.append(s)
    return out


# v1.2.2 (Ben: "make sure suggestions only show if we have the model"): suggestions that need a model you don't have
_NEEDS = (("sounds", re.compile(r"\b(song|music|loop|beat|tune|melody|soundtrack|jingle|lullaby)\b")),
          ("video", re.compile(r"\b(make it move|animate|clip|video)\b")),
          ("image", re.compile(r"^(draw|paint|sketch|illustrate)\b|\b(picture|illustration|drawing) of\b")))


def _needs_model() -> list[tuple[re.Pattern[str], bool]]:
    try:
        from . import chatfirst
        ready = chatfirst.tools_ready()
    except Exception:  # noqa: BLE001 - can't tell: keep every suggestion
        return []
    return [(rx, ready.get(key, True)) for key, rx in _NEEDS]


_STORYISH = re.compile(r"\b(story|stories|scene|chapter|plot|character)\b")


# ---------------- chats file themselves ----------------

def file_on() -> bool:
    return bool(db.get_setting("auto_file", True))


async def file_chat(cid: str) -> dict[str, Any] | None:
    conv = db.get_conversation(cid)
    if not conv or conv.get("project_id") or conv.get("character_id") or not file_on() \
            or (conv.get("settings") or {}).get("incognito"):
        return None
    from . import helper  # late import
    if not helper.picked_id():
        return None  # only with the small helper model: the big model is never kept busy for this
    projects = [p for p in db.list_projects() if not p.get("archived")][:20]
    first = next((m["content"] for m in db.list_messages(cid) if m["role"] == "user"), "")
    if not projects or len(first) < 15:
        return None
    listing = "\n".join(f"{i + 1}. {p['name']}: {(p.get('description') or '')[:150]}" for i, p in enumerate(projects))
    got = re.fullmatch(r"\s*(\d+)\s*\.?\s*", await _ask(FILE_PROMPT.format(projects=listing), first[:1500], 8) or "")
    k = int(got.group(0)) if got else 0
    if not 1 <= k <= len(projects):
        return None
    p = projects[k - 1]
    db.update_conversation(cid, {"project_id": p["id"]})
    autolog.record("agent", f"Moved the chat \"{conv['title']}\" into the project {p['name']}.",
                   {"kind": "chat_filed", "id": cid})
    return p


autolog.on_undo("chat_filed", lambda d: db.update_conversation(d["id"], {"project_id": None}))


# ---------------- any language ----------------

def language() -> str:
    return str(db.get_setting("language", "") or "").strip()


def reply_note() -> str:
    lang = language()
    return f"Write your reply in {lang}." if lang and lang.lower() != "english" else ""


def cached(lang: str, texts: list[str]) -> dict[str, str]:
    _db()
    out: dict[str, str] = {}
    with db.tx() as conn:
        for i in range(0, len(texts), 400):
            part = texts[i:i + 400]
            q = ",".join("?" * len(part))
            for src, o in conn.execute(f"SELECT src, out FROM translations WHERE lang = ? AND src IN ({q})", (lang, *part)):
                out[src] = o
    return out


async def _translate_pending(lang: str) -> None:
    if lang in _working:
        return
    _working.add(lang)
    try:
        while _pending.get(lang):
            batch = sorted(_pending[lang])[:40]
            _pending[lang] -= set(batch)
            raw = await _ask(TRANSLATE_PROMPT.format(lang=lang), "\n".join(b.replace("\n", " ") for b in batch),
                             1500)
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            if len(lines) != len(batch):
                continue  # the model lost count: try those again another time
            with db.tx() as conn:
                conn.executemany("INSERT OR REPLACE INTO translations (lang, src, out) VALUES (?, ?, ?)",
                                 [(lang, s, o[:1000]) for s, o in zip(batch, lines)])
    finally:
        _working.discard(lang)


def translate(texts: list[str]) -> dict[str, Any]:
    lang = language()
    if not lang or lang.lower() == "english":
        return {"lang": "", "done": {}, "waiting": 0}
    texts = [t for t in dict.fromkeys(t.strip() for t in texts) if t and len(t) <= 500]
    done = cached(lang, texts)
    missing = [t for t in texts if t not in done]
    if missing:
        _pending.setdefault(lang, set()).update(missing)
        try:
            asyncio.get_running_loop().create_task(_translate_pending(lang))
        except RuntimeError:
            pass
    return {"lang": lang, "done": done, "waiting": len(missing)}


# ---------------- API ----------------

class TranslateIn(BaseModel):
    texts: list[str] = Field(default_factory=list, max_length=500)


@router.post("/api/translate")
async def post_translate(body: TranslateIn) -> dict[str, Any]:
    return translate(body.texts)


@router.get("/api/conversations/{cid}/next-steps")
async def get_next_steps(cid: str) -> dict[str, Any]:
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    try:
        steps = await asyncio.wait_for(next_steps(cid), 25)
    except Exception:  # noqa: BLE001 - no buttons is fine
        steps = []
    return {"steps": steps}


class FeelIn(BaseModel):
    next_steps: bool | None = None
    auto_file: bool | None = None
    artifact_edits: bool | None = None
    draft_ahead: bool | None = None
    popups: bool | None = None
    language: str | None = Field(None, max_length=40)


@router.get("/api/feel")
def get_feel() -> dict[str, Any]:
    return {"next_steps": next_on(), "auto_file": file_on(), "artifact_edits": bool(db.get_setting("artifact_edits", True)),
            "draft_ahead": bool(db.get_setting("draft_ahead", True)), "popups": bool(db.get_setting("popups", True)),
            "language": language()}


@router.put("/api/feel")
def put_feel(body: FeelIn) -> dict[str, Any]:
    for k, v in body.model_dump().items():
        if v is not None:
            db.set_setting(k, v.strip() if isinstance(v, str) else v)
    return get_feel()
