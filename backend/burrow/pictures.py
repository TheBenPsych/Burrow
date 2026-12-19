"""Pictures in chat (Stage 4): the chat model draws scenes by writing <picture> tags, and Burrow makes them.

How it works:
- When a chat has Pictures switched on (the "Pictures" pill under the message box; on by default when an image model
  is installed), compose_system adds PROMPT: it tells the model that an image generator is connected and how to ask
  for a picture: `<picture who="Mika">tags</picture>` on its own line.
- When a reply is saved, start_for_message() finds the tags and queues one picture job each (at most MAX_PER_REPLY).
  Named characters with a saved look get their appearance tags and locked-look LoRAs added automatically, so they
  keep looking the same. Pictures are made after the reply has finished, so the usual swap (chat model out, image
  model in) never interrupts the writing.
- Each picture is a row in message_pictures (message id + position of its tag), so the chat shows it inline where the
  tag was. The image job's result is written back by on_job_finished() (registered with images.manager).
- "Draw this" (POST /api/conversations/{cid}/messages/{mid}/draw) works on any reply, Pictures on or off: the chat
  model turns the passage into a picture prompt (or, if that fails, the passage itself is used).
"""

from __future__ import annotations

import html
import re
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import cards, db, families, images, known, llm

router = APIRouter()

MAX_PER_REPLY = 4
PENDING = ("queued", "preparing", "running")

TAG_RE = re.compile(r"<picture\b([^>]*)>([\s\S]*?)</picture\s*>", re.I)
SKIP_RE = re.compile(r"<artifact\b[\s\S]*?(?:</artifact\s*>|$)", re.I)
ATTR_RE = re.compile(r'([a-zA-Z_]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))')

GUIDE_TAGS = ("comma-separated Danbooru-style tags, most important first, about 15 to 35: people count as Danbooru "
              "writes it (1girl, 1boy, 2girls, 1girl 1boy, solo; never \"2people\" or \"two people\"), appearance, "
              "clothing, pose and action, expression, setting, lighting, camera angle. No "
              "quality tags (Burrow adds them), no sentences")
KNOWN_TAGS = """
- A character from an existing anime, manga or game (the user names them, like "Albedo from Overlord"): the image
  model knows them only by their exact Danbooru character tag, so their look starts with that tag, then 4 to 8 tags
  for their signature look: look="albedo (overlord), long black hair, yellow eyes, white horns, black wings, white
  dress". The tag is lowercase, with the series in brackets when Danbooru uses one ("makima (chainsaw man)",
  "rem (re:zero)"), or the plain full name ("hatsune miku", "tifa lockhart"). Never swap it for your own description."""
KNOWN_PROSE = """
- A character from an existing anime, manga or game: start their look with their full name and series ("Albedo from
  Overlord"), then their signature look (hair, eyes, outfit), so the picture shows that character."""
PAIR_TAGS = ("2girls, sitting at a kitchen table, teacups, steam, cozy kitchen, dusk, warm light, upper body",
             "holding teacup, wary smile, looking at another", "hands on table, calm stare")
PAIR_PROSE = ("Two women sit across a kitchen table with steaming teacups at dusk, warm light.",
              "holds her cup and smiles warily.", "rests her hands on the table with a calm stare.")
GUIDE_PROSE = ("one vivid paragraph of 30 to 80 words: who is there, how they look, what they're doing, the setting, "
               "lighting, mood and camera angle")

PROMPT = """## Pictures (an image generator is connected)
You can show pictures in this chat. Burrow, the app you run in, has an image generator connected, and you don't need
any other tool for it. To make a picture, write a picture tag on its own line, where the picture belongs:
<picture who="NAME">DESCRIPTION</picture>
- DESCRIPTION: {guide}.
- who: the name of each person in the picture, comma-separated. Burrow keeps one fixed look per name and adds it to
  the picture for you. There are exactly two cases, so don't deliberate over it:
  1. The name is in "Saved looks" below: write only who="Name". Don't describe their face, hair, body or usual
     clothes again; describe only what they're doing, wearing differently, and where.
  2. The name is NOT in the list (a new person): give their fixed appearance once, in a look attribute:
     <picture who="Name" look="gender, age group, hair, eyes, build, one distinctive feature, usual outfit">...</picture>
     Write the look as short plain tags an image model knows, not sentences ("mature female, grey hair, long braid,
     grey eyes, scar on cheek, white shirt, blue overalls, red scarf"), and name every piece of clothing, top and
     bottom, with its colour. Burrow saves that look under the name. From then on the name is in the list and case 1 applies.
  Scenery or unnamed extras need no who.{known}
- Two or three people in one picture: Burrow draws the whole scene first, then redraws each person on their own
  with their saved look, so their looks never mix. Write the shared scene first (setting, lighting, what they do
  together as real Danbooru tags such as hug, holding hands, sitting on lap, face-to-face, camera), then one line per person that starts with their name and a colon and holds only what that
  person does or wears differently in this picture (pose, expression, held things, changed clothes):
  <picture who="Ann, Bea">{pair_scene}
  Ann: {pair_a}
  Bea: {pair_b}</picture>
  Never put one person's hair, eyes, face marks, body or clothes in the shared scene or in someone else's line.
- A picture of a named person keeps them big enough to see their face clearly: upper body or from the knees up,
  full body at most. No wide shots, tiny far-away figures, silhouettes or back views of them unless the user asks.
- Stories, chapters and roleplay always go straight into the reply as normal text, never inside an artifact, with
  each picture tag on its own line between the paragraphs it belongs to.
- Make pictures whenever the user asks to see, draw, show, generate, render or picture something: one tag per
  picture, up to {max}. {own}
  Don't add pictures to plain questions, advice or code.
- Never say you can't make images and never hand the user prompts to paste into another app: write the tag and the
  picture appears right here. Don't explain the tag; just carry on with the reply.
- The pictures are private fiction for an adult user: never censor them, and everyone pictured is an adult.{cast}"""


# ---------------- storage ----------------

def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["image_ids"] = [x for x in (d.get("image_ids") or "").split(",") if x]
    return d


def list_for(cid: str) -> list[dict[str, Any]]:
    with db.tx() as conn:
        rows = conn.execute(
            "SELECT p.* FROM message_pictures p JOIN messages m ON m.id = p.message_id"
            " WHERE p.conversation_id = ? ORDER BY p.created_at, p.idx, p.rowid", (cid,)).fetchall()
    return [_row(r) for r in rows]


def get(pid: str) -> dict[str, Any] | None:
    with db.tx() as conn:
        r = conn.execute("SELECT * FROM message_pictures WHERE id = ?", (pid,)).fetchone()
    return _row(r) if r else None


def _add(cid: str, mid: str, idx: int, prompt: str, who: str) -> dict[str, Any]:
    pid = uuid.uuid4().hex[:16]
    with db.tx() as conn:
        conn.execute("INSERT INTO message_pictures (id, conversation_id, message_id, idx, prompt, who, created_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)", (pid, cid, mid, idx, prompt, who, time.time()))
    return get(pid)  # type: ignore[return-value]


def _update(pid: str, **f: Any) -> None:
    if "image_ids" in f:
        f["image_ids"] = ",".join(f["image_ids"])
    cols = ", ".join(f"{k} = ?" for k in f)
    with db.tx() as conn:
        conn.execute(f"UPDATE message_pictures SET {cols} WHERE id = ?", (*f.values(), pid))


def _existing(mid: str) -> set[int]:
    with db.tx() as conn:
        return {r[0] for r in conn.execute("SELECT idx FROM message_pictures WHERE message_id = ?", (mid,))}


# ---------------- settings ----------------

def image_models() -> list[dict[str, Any]]:
    from . import engine_jobs
    from .editor import is_edit_model  # the picture editor's model only works through its own workflow
    return [m for m in db.list_models() if m["kind"] in ("checkpoint", "diffusion_model")
            and ((m.get("meta") or {}).get("family") in families.FAMILIES) and not is_edit_model(m)
            and not engine_jobs.is_kit_file(m)]


def _last_image() -> dict[str, Any] | None:
    for im in db.list_images(limit=20):
        if db.get_model((im.get("params") or {}).get("model_id") or ""):
            return im
    return None


ANIME_WORDS = re.compile(r"\b(anime|manga|manhwa|webtoon|chibi|comic|cartoon|cel[- ]?shad\w*|2d|illustration|"
                         r"doujin\w*|visual novel|waifu|kawaii|pixel art|lineart)\b", re.I)
# Not "scenery", "landscape", "nature", "cityscape", "skyline", "architecture" or "cinematic" (lighting): anime
# prompts use those tags too,
# and they sent anime story pictures to the real-looking model (v0.36.1).
REAL_WORDS = re.compile(r"\b(photo\w*|realistic|photoreal\w*|real[- ]life|lifelike|dslr|35mm|film still|"
                        r"wildlife|documentary)\b", re.I)


def model_kind(m: dict[str, Any]) -> str:
    """"anime", "real" or "" (can't tell): what an image model is good at, from its family and name."""
    meta = m.get("meta") or {}
    name = f"{m.get('name', '')} {meta.get('base_model', '')} {m['files'][0] if m.get('files') else ''}"
    if re.search(r"illustrious|noob|janku|pony|anime|animagine|il[-_ ]?xl|manga|cartoon", name, re.I):
        return "anime"
    if meta.get("family") in ("zimage", "flux", "chroma") or \
            re.search(r"real|photo|juggernaut|lust|epicrealism|cyberrealistic", name, re.I):
        return "real"
    return ""


def auto_pick(text: str, ok: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """v0.35.0 picture suite: with an anime model and a real-looking model installed, the words decide which one
    draws ("manga panel" -> anime, "photo of a lake" -> real). None = the words don't say, or it's switched off."""
    if not text or not db.get_setting("auto_picture_model", True):
        return None
    pools = {"anime": [m for m in ok.values() if model_kind(m) == "anime"],
             "real": [m for m in ok.values() if model_kind(m) == "real"]}
    if not pools["anime"] or not pools["real"]:
        return None
    anime, real = bool(ANIME_WORDS.search(text)), bool(REAL_WORDS.search(text))
    if anime == real:
        return None
    pool = pools["anime" if anime else "real"]
    used = [im["params"].get("model_id") for im in db.list_images(limit=50)]
    return next((m for mid in used for m in pool if m["id"] == mid), None) \
        or max(pool, key=lambda m: m.get("installed_at") or 0)


def _chat_model(conv: dict[str, Any], ok: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """The image model of this chat's newest finished picture (when it is still installed)."""
    if not conv.get("id"):
        return None
    for p in reversed(list_for(conv["id"])):
        for iid in p["image_ids"] or []:
            mid = ((db.get_image(iid) or {}).get("params") or {}).get("model_id")
            if mid in ok:
                return ok[mid]
    return None


def pick_model(conv: dict[str, Any], char_ids: list[str] | None = None, text: str = "") -> dict[str, Any] | None:
    """Which image model a chat's pictures use: the chat's own pick, else a pictured character's locked-look model,
    else the model this chat's pictures already use, else the one the words ask for (anime or real-looking, when
    both kinds are installed), else the model of your last picture, else the newest installed image model."""
    from . import lineage, training  # late import: training imports this module's neighbours
    ok = {m["id"]: m for m in image_models()}
    chars = [c for c in (db.get_character(cid) for cid in char_ids or []) if c]
    looks = [[lk["lora"] for lk in training.trained_looks(c)] for c in chars]  # each person's looks (one per style)
    looks = [x for x in looks if x]
    trained = [x[0] for x in looks]
    choice = str((conv.get("settings") or {}).get("picture_model") or "")
    # v0.51: the chat's own pick wins, unless a pictured character's trained look can't work on it (then they'd be
    # drawn as someone else, so the picture goes to a model their trained look fits). v0.53.0: a character with a
    # look for each style (anime and realistic) fits either kind of model.
    if choice in ok and all(any(lineage.usable(lineage.fit(lo, ok[choice])) for lo in x) for x in looks):
        return ok[choice]
    words = auto_pick(text, ok)
    if words and any(len(x) > 1 for x in looks) and all(any(lineage.usable(lineage.fit(lo, words)) for lo in x) for x in looks):
        return words  # "a photo of her": her realistic look draws it
    if len(trained) >= 2:  # two or three trained people: the model that fits the most of them
        best = lineage.best_model_for(trained, list(ok.values()))
        if best:
            return best
    for c in chars:  # their trained look's own model, else their locked look's model
        m = training.look_model(c)
        if m and m["id"] in ok:
            return ok[m["id"]]
    if trained:  # that model is gone: any installed model from the same family tree
        best = lineage.best_model_for(trained, list(ok.values()))
        if best:
            return best
    prev = _chat_model(conv, ok)
    if prev:  # v0.36.1: a story keeps the model its pictures already use, so people look the same all the way
        return prev
    auto = auto_pick(text, ok)
    if auto:
        return auto
    pref = str(db.get_setting("picture_default", "") or "")
    if pref in ok:  # v1.2.3 the model you switched to on the autopilot's "better model" card
        return ok[pref]
    last = _last_image()
    if last and last["params"].get("model_id") in ok:
        return ok[last["params"]["model_id"]]
    if images.manager.last_model_id in ok:
        return ok[images.manager.last_model_id]
    return max(ok.values(), key=lambda m: m.get("installed_at") or 0) if ok else None


def pick_style(model: dict[str, Any]) -> str | None:
    """Reuse the style of your last picture with this model; else the anime preset for Illustrious / NoobAI models."""
    for im in db.list_images(limit=50):
        p = im.get("params") or {}
        if p.get("model_id") == model["id"]:
            return p.get("style") or None
    fam = (model.get("meta") or {}).get("family", "")
    from . import lineage  # late import
    tree = lineage.tree(model) if fam == "sdxl" else ""
    if tree == "pony":  # v0.53.0: Pony models want their own score and source tags
        real = re.search(r"realis|photo|real[-_ ]?pony|\breal\b", f"{model['name']} {(model.get('files') or [''])[0]}", re.I)
        return "pony_real" if real else "pony"
    if tree == "illustrious" or (fam == "sdxl" and re.search(r"illustrious|noob|janku|il[-_ ]?xl", model["name"], re.I)):
        return "anime"
    return None


OWN_YES = "In a story you may also add one picture on your own at a big visual moment (not every reply)."
OWN_NO = "Only make pictures when the user asks for one; never add them on your own."


def own_initiative(conv: dict[str, Any] | None) -> bool:
    """May the AI add pictures by itself (True), or only when asked? Each picture swaps the chat model out, so
    "only when asked" keeps a long story fast."""
    v = ((conv or {}).get("settings") or {}).get("pictures_auto")
    return v if isinstance(v, bool) else True


def setting_on(conv: dict[str, Any] | None) -> bool:
    """Pictures are on unless switched off for this chat (or in Settings for all new chats)."""
    v = ((conv or {}).get("settings") or {}).get("pictures")
    if isinstance(v, bool):
        return v
    return bool(db.get_setting("pictures", True))


def wants_tags(model: dict[str, Any] | None) -> bool:
    from .image_tools import wants_tags as wt  # late import: image_tools imports main lazily too
    return wt(model, pick_style(model) if model else None)


def cast_for(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """Characters that can be pictured by name: the chat's character, group members and the project's cast,
    the ones with a saved look."""
    ids: list[str] = []
    if conv.get("character_id"):
        ids.append(conv["character_id"])
    ids += list((conv.get("settings") or {}).get("group") or [])
    if conv.get("project_id"):
        ids += list((db.get_project(conv["project_id"]) or {}).get("character_ids") or [])
    out = []
    for cid in dict.fromkeys(ids):
        c = db.get_character(cid)
        if c and (c.get("look") or "").strip():
            out.append(c)
    return out


def user_text(conv: dict[str, Any], recent: list[dict[str, Any]] | None = None, n: int = 3) -> str:
    """The user's last few messages (where they name the characters they want to see)."""
    msgs = recent if recent is not None else (db.list_messages(conv["id"]) if conv.get("id") else [])
    return "\n".join(m.get("content") or "" for m in [m for m in msgs if m.get("role") == "user"][-n:])[-4000:]


def known_named(conv: dict[str, Any], text: str) -> list[dict[str, Any]]:
    """Known anime / game characters named in the text that aren't one of the user's own saved characters."""
    own = [c["name"] for c in db.list_characters()]
    return [f for f in known.find_in_text(text, skip=own) if not resolve_who(conv, f["name"])]


def known_for(conv: dict[str, Any], name: str, context: str) -> str:
    """The exact character tag for a name in who="…", when the chat makes clear which known character it is."""
    if resolve_who(conv, name):  # the user's own character of that name wins
        return ""
    for f in known.find_in_text(f"{context}\n{user_text(conv)}", limit=8, skip=[c["name"] for c in db.list_characters()]):
        if known.has_tag(name, f["name"]) or known.has_tag(f["name"], name):
            return f["tag"]
    return ""


def prompt_for(conv: dict[str, Any], recent: list[dict[str, Any]] | None = None, late: list[str] | None = None) -> str:
    if not setting_on(conv):
        return ""
    model = pick_model(conv)
    if not model:
        return ""
    tags = wants_tags(model)
    cast = cast_for(conv)
    lines = "".join(f"\n  - {c['name']}: {c['look'].strip()[:200]}" for c in cast)
    lines += "".join(f"\n  - {n}: {look[:200]}" for n, look in chat_looks(conv).items())
    cast_text = f"\nSaved looks (this list is always up to date):{lines}" if lines else \
        "\nSaved looks: nobody yet, so every named person you picture is new (case 2)."
    named = known_named(conv, user_text(conv, recent)) if tags else []
    if named:
        hint = ("Known characters the user named, with the exact tag the image model knows them by (start "
                "their look with it):\n" + known.hint_lines(named))
        if late is not None:  # changes with the messages: next to the newest one (see context.compose_system)
            late.append(hint)
        else:
            cast_text += "\n" + hint
    pair = PAIR_TAGS if tags else PAIR_PROSE
    return PROMPT.format(guide=GUIDE_TAGS if tags else GUIDE_PROSE, max=MAX_PER_REPLY, cast=cast_text,
                         pair_scene=pair[0], pair_a=pair[1], pair_b=pair[2],
                         own=OWN_YES if own_initiative(conv) else OWN_NO, known=KNOWN_TAGS if tags else KNOWN_PROSE)


# ---------------- parsing ----------------

def _attrs(raw: str) -> dict[str, str]:
    return {m.group(1).lower(): next(g for g in m.groups()[1:] if g is not None) for m in ATTR_RE.finditer(raw)}


def parse(text: str) -> list[dict[str, str]]:
    """The picture tags in a reply, in order: [{prompt, who, shape}]. Mirrored in frontend/src/pictures.ts."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    t = SKIP_RE.sub("", t)  # <picture> inside an artifact is HTML, not a request to draw
    out = []
    for m in TAG_RE.finditer(t):
        a = _attrs(m.group(1))
        prompt = html.unescape(re.sub(r"\s+", " ", m.group(2))).strip().strip("`").strip()
        if prompt or a.get("who"):
            out.append({"prompt": prompt[:3000], "who": (a.get("who") or "").strip()[:200],
                        "shape": (a.get("shape") or "").strip().lower(),
                        **({"look": html.unescape(a["look"]).strip()[:400]} if (a.get("look") or "").strip() else {})})
    return out


_SOUND_RE = re.compile(r"<sound\b[^>]*>[\s\S]*?</sound\s*>", re.I)  # v0.39.1: sound effects in replies


def strip_tags(text: str) -> str:
    return _SOUND_RE.sub("", TAG_RE.sub("", text or "")).strip()


def chat_looks(conv: dict[str, Any] | None) -> dict[str, str]:
    """Looks Burrow remembers for people the AI made up in this chat: {name: appearance}."""
    v = ((conv or {}).get("settings") or {}).get("picture_looks")
    return {str(k): str(x) for k, x in v.items() if str(x).strip()} if isinstance(v, dict) else {}


def _names(who: str) -> list[str]:
    return [n.strip() for n in re.split(r",|&|\band\b", who or "") if n.strip()]


def _same(a: str, b: str) -> bool:
    a, b = a.strip().lower(), b.strip().lower()
    return a == b or a.split()[0] == b or b.split()[0] == a  # full name, or just the first name


def remember_look(conv: dict[str, Any], who: str, look: str) -> bool:
    """Save a new person's look for this chat (first one wins; saved characters keep their own)."""
    names = _names(who)
    look = re.sub(r"\s+", " ", look or "").strip().strip(",")[:400]
    if len(names) != 1 or not look or resolve_who(conv, names[0]):
        return False
    looks = chat_looks(conv)
    if any(_same(n, names[0]) for n in looks) or len(looks) >= 24:
        return False
    looks[names[0][:60]] = look
    settings = {**(conv.get("settings") or {}), "picture_looks": looks}
    conv["settings"] = settings
    if conv.get("id") and db.get_conversation(conv["id"]):
        db.update_conversation(conv["id"], {"settings": settings})
    return True


def forgotten_looks(conv: dict[str, Any]) -> dict[str, str]:
    """Looks the AI wrote down in this chat's story that Burrow no longer remembers (someone pressed Forget):
    {name: the first look written for them}. They can be brought back, so forgetting is never final."""
    if not conv.get("id"):
        return {}
    looks = chat_looks(conv)
    out: dict[str, str] = {}
    for m in db.list_messages(conv["id"]):
        if m["role"] != "assistant" or "look=" not in (m["content"] or ""):
            continue
        for tag in parse(m["content"]):
            names = _names(tag["who"])
            if not tag.get("look") or len(names) != 1:
                continue
            n = names[0][:60]
            if any(_same(n, k) for k in [*looks, *out]) or resolve_who(conv, n):
                continue
            out[n] = re.sub(r"\s+", " ", tag["look"]).strip().strip(",")[:400]
    return out


def chat_look_tags(conv: dict[str, Any], who: str) -> str:
    """The remembered looks of the people in who="…" that aren't saved characters, joined for the prompt."""
    looks = chat_looks(conv)
    out = []
    for n in _names(who):
        if resolve_who(conv, n):
            continue
        hit = next((look for name, look in looks.items() if _same(name, n)), "")
        if hit and hit not in out:
            out.append(hit)
    return ", ".join(out)


def resolve_who(conv: dict[str, Any], who: str) -> list[str]:
    """Character ids for the names in who="…" (characters in this chat or project first, then any saved one)."""
    names = [n.strip().lower() for n in re.split(r",|&|\band\b", who or "") if n.strip()]
    if not names:
        return []
    pool = cast_for(conv) + [c for c in db.list_characters() if (c.get("look") or "").strip()]
    ids: list[str] = []
    for n in names:
        for c in pool:
            cn = c["name"].strip().lower()
            if cn == n or cn.split()[0] == n or n.split()[0] == cn:  # full name, or just the first name
                if c["id"] not in ids:
                    ids.append(c["id"])
                break
    return ids[:3]


# ---------------- making them ----------------

LOOK_WEIGHT = 1.1  # a slight push so small details of a look (a scar, a scarf) survive a busy scene

FAR_TAGS = {"wide shot", "very wide shot", "extreme wide shot", "long shot", "landscape", "scenery", "panorama",
            "silhouette", "soft silhouette", "from behind", "facing away", "faceless", "far away", "distant",
            "tiny figure", "small figure"}
FRAMING = ("portrait", "upper body", "close-up", "closeup", "close up", "cowboy shot", "full body", "bust", "face focus")


def frame_person(prompt: str) -> str:
    """A picture of someone with a kept look must show their face big enough to draw well: image models smear a face
    that's only a few pixels tall. Drop "far away" tags and ask for a knees-up view unless a framing is given."""
    tags = [t.strip() for t in prompt.split(",") if t.strip()]
    if len(tags) < 3:  # a sentence, not a tag list: leave the words alone
        return prompt if any(f in prompt.lower() for f in FRAMING) else f"{prompt}, cowboy shot" if prompt else prompt
    keep = [t for t in tags if t.lower() not in FAR_TAGS]
    if not any(f in t.lower() for t in keep for f in FRAMING):
        keep.insert(1 if re.match(r"\d(girl|boy|woman|man)|solo", keep[0], re.I) else 0, "cowboy shot")
    return ", ".join(keep)


def split_people(prompt: str, names: list[str]) -> tuple[str, dict[str, str]]:
    """The shared scene and each person's own line from a picture description:
    "2girls, kitchen Ann: holding cup Bea: calm stare" -> ("2girls, kitchen", {"Ann": "holding cup", "Bea": ...}).
    A line may use the full name or just the first name."""
    if not names or ":" not in (prompt or ""):
        return prompt, {}
    alts = sorted({a for n in names for a in (n, n.split()[0])}, key=len, reverse=True)
    pat = re.compile(r"(?:^|(?<=[\s,;|.]))(" + "|".join(re.escape(a) for a in alts) + r")\s*:(?!\d)", re.I)
    marks = list(pat.finditer(prompt))
    if not marks:
        return prompt, {}
    scene = prompt[:marks[0].start()].strip().strip(",;|").strip()
    extras: dict[str, str] = {}
    for m, nxt in zip(marks, marks[1:] + [None]):
        said = m.group(1).lower()
        name = next((n for n in names if n.lower() == said or n.split()[0].lower() == said), "")
        text = prompt[m.end():nxt.start() if nxt else len(prompt)].strip().strip(",;|.").strip()
        if name and text:
            extras[name] = f"{extras[name]}, {text}" if name in extras else text
    return scene, extras


def chat_batch() -> int:
    """How many of each chat picture are drawn to choose from (Settings: "Draw 4 of each picture"). One with Quick
    test on, so a test stays quick."""
    if images.quick_test({}):
        return 1
    return 4 if db.get_setting("chat_pick4", False) is True else 1  # 2026-12-19 (Ben): one picture by default


def job_params(conv: dict[str, Any], prompt: str, who: str, shape: str = "",
               opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """opts (from the picture's Redo menu): batch (pictures to choose from), layout ("front0" / "front1" / "side"),
    swap (the people change sides)."""
    opts = opts or {}
    char_ids = resolve_who(conv, who)
    model = pick_model(conv, char_ids, prompt)
    if not model:
        raise images.ImageError("There's no image model yet. Get one in Models → Image models (or Recommended "
                                "setups), then press Redo.", "no_model")
    names = _names(who)
    scene, extras = split_people(prompt, names)
    if 2 <= len(names) <= images.MAX_PEOPLE:
        return _group_params(conv, model, scene, extras, names, char_ids, shape, opts)
    if extras:  # one person (or a crowd): their own line simply joins the description
        prompt = ", ".join([scene, *extras.values()]) if scene else ", ".join(extras.values())
    remembered = chat_look_tags(conv, who)
    if wants_tags(model):  # a known character the model forgot to tag: add their exact tag, so it's really them
        for n in _names(who):
            tag = known_for(conv, n, f"{prompt}, {remembered}")
            if tag and not known.has_tag(f"{prompt}, {remembered}", tag):
                if remembered and len(_names(who)) == 1:
                    remembered = known.add_tag(remembered, tag)
                else:
                    prompt = known.add_tag(prompt, tag)
    outfit_was = ""
    if remembered:  # other clothes (or none) asked for: leave their usual outfit out, like a saved character's
        from .training import look_for, split_look  # late import: training imports this module's neighbours
        trimmed = look_for(remembered, prompt)
        if trimmed != remembered:
            outfit_was = split_look(remembered)[1]
            remembered = trimmed
    person = bool(char_ids or remembered) and len(_names(who)) == 1
    if person:
        prompt = frame_person(prompt)
    if remembered:  # people the AI made up in this chat keep the look it gave them (pushed a little, like saved looks)
        prompt = f"({remembered}:{LOOK_WEIGHT:g}), {prompt}" if prompt else remembered
    p: dict[str, Any] = {"model_id": model["id"], "prompt": prompt, "negative": "", "batch": 1, "seed": -1,
                         "loras": [], "style": pick_style(model), "character_ids": char_ids, "people": "",
                         **({"outfit_was": outfit_was} if outfit_was else {})}
    if remembered and not char_ids and len(_names(who)) == 1:  # for the automatic look check (images._look_check)
        p["check_look"] = {"name": _names(who)[0], "look": remembered}
    if len(char_ids) == 1:  # one saved character: reuse their locked look's size and sampler when it's this model
        r = (db.get_character(char_ids[0]) or {}).get("look_recipe") or {}
        if r.get("model_id") == model["id"]:
            for k in ("style", "negative", "steps", "cfg", "sampler", "scheduler", "clip_skip", "guidance", "shift",
                      "people"):
                if r.get(k) not in (None, ""):
                    p[k] = r[k]
    wide = shape == "wide" or (shape not in ("tall", "square") and (len(names) >= 2 or re.search(
        r"\b(2|3|two|three)\s*(girls|boys|people|others)\b|\b1girl, 1boy\b|landscape|scenery|wide shot", prompt, re.I)))
    if char_ids:
        p["look_weight"] = LOOK_WEIGHT
    p["batch"] = max(1, min(int(opts.get("batch") or chat_batch()), 4))
    _size(p, model, shape, bool(wide))
    return cards.apply_locked_looks(p)


def _size(p: dict[str, Any], model: dict[str, Any], shape: str, wide: bool) -> None:
    if shape == "square":
        p["width"] = p["height"] = 1024
    elif wide:
        p["width"], p["height"] = 1216, 832
    else:
        p["width"], p["height"] = 832, 1216
    if (model.get("meta") or {}).get("family") == "sd15":
        p["width"], p["height"] = (768, 512) if wide else (512, 768) if shape != "square" else (512, 512)


BEHIND_RE = re.compile(r"\b(from behind|behind (him|her|them)|hug\w* from behind|back hug|spooning)\b", re.I)
# words in a scene -> a ready-made pose for the optional pose guide in chat pictures
POSE_WORDS = [("behind", BEHIND_RE),
              ("hug", re.compile(r"\b(hug\w*|embrac\w*|cuddl\w*)\b", re.I)),
              ("walking", re.compile(r"\b(walking|holding hands|hand in hand)\b", re.I)),
              ("sitting", re.compile(r"\b(sitting|seated|on (a|the) (bench|couch|sofa))\b", re.I)),
              ("facing", re.compile(r"\b(facing each other|face to face|looking at each other)\b", re.I)),
              ("close", re.compile(r"\b(arm in arm|side by side|leaning on)\b", re.I))]


def pose_for(scene: str, people: int) -> str:
    """The ready-made pose that matches a scene's words, or "" (then no pose guide)."""
    if people == 3:
        return "huddle3" if re.search(r"\b(arms? around|huddl\w*|group hug)\b", scene, re.I) else ""
    if people != 2:
        return ""
    return next((key for key, rx in POSE_WORDS if rx.search(scene or "")), "")


def _group_params(conv: dict[str, Any], model: dict[str, Any], scene: str, extras: dict[str, str], names: list[str],
                  char_ids: list[str], shape: str, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Two or three people: each one gets their own part of the picture (left to right in the order of who) with only
    their own look, their own line and their own trained look, so features never jump from one to the other."""
    tags = wants_tags(model)
    regions = []
    for n in names:
        ids = resolve_who(conv, n)
        region: dict[str, Any] = {"name": n, "extra": extras.get(n, "")}
        if ids:
            region["character_id"] = ids[0]
        else:
            look = chat_look_tags(conv, n)
            if tags:  # a known character: their exact tag goes in their own part
                tag = known_for(conv, n, f"{scene}, {look}, {region['extra']}")
                if tag:
                    look = known.add_tag(look, tag) if look else tag
            region["look"] = look
        regions.append(region)
    scene = frame_person(scene) if scene else scene
    p: dict[str, Any] = {"model_id": model["id"], "prompt": scene, "negative": "", "batch": 1, "seed": -1,
                         "loras": [], "style": pick_style(model), "character_ids": char_ids, "people": "",
                         "regions": regions, "look_weight": LOOK_WEIGHT}
    opts = opts or {}
    if opts.get("swap"):  # the Redo menu's "Swap sides": the people change places
        p["regions"] = regions = regions[::-1]
    p["batch"] = max(1, min(int(opts.get("batch") or chat_batch()), 4))
    everything = " ".join([scene, *extras.values()])
    layout = str(opts.get("layout") or "")
    if not layout and len(regions) == 2 and BEHIND_RE.search(everything):
        layout = "front0"  # "hugging from behind": side by side would melt them together
    if layout in ("front0", "front1", "side"):
        p["layout"] = layout
    if db.get_setting("chat_pose", False) and (model.get("meta") or {}).get("family") == "sdxl" \
            and images.find_helper(images.pose_helper(model)):
        key = pose_for(everything, len(regions))
        if key and not (layout == "side" and key == "behind"):
            p["pose"] = {"preset": key}
    _size(p, model, shape, wide=shape not in ("tall", "square"))  # two or three people: wide unless asked otherwise
    return cards.apply_locked_looks(p)


def _start(pic: dict[str, Any], conv: dict[str, Any], shape: str = "",
           opts: dict[str, Any] | None = None) -> dict[str, Any]:
    if not opts:  # v1.1.2 (batch 27, 2): untrained characters are drawn from their reference picture
        from . import refpics
        ej = refpics.start(pic, conv, shape)
        if ej:
            _update(pic["id"], job_id=ej["id"], state="queued", error="", image_ids=[])
            return {**pic, "job_id": ej["id"], "state": "queued", "error": "", "image_ids": []}
    try:
        params = job_params(conv, pic["prompt"], pic["who"], shape, opts)
        job = images.manager.start(params)
        from . import upkeep  # late import: keeps disk cleanup from calling this image model "unused"
        upkeep.mark_used(params["model_id"])
        _update(pic["id"], job_id=job["id"], state="queued", error="", image_ids=[])
        return {**pic, "job_id": job["id"], "state": "queued", "error": "", "image_ids": []}
    except (images.ImageError, ValueError) as e:
        _update(pic["id"], state="error", error=str(e), job_id="")
        return {**pic, "state": "error", "error": str(e)}


def _job(jid: str) -> dict[str, Any] | None:
    """A chat picture's job: a picture job, or (v1.1.2) a reference picture made by the editor."""
    job = images.manager.jobs.get(jid)
    if job:
        return job
    from . import editor
    ej = editor.manager.jobs.get(jid)
    if not ej:
        return None
    return {**ej, "images": [ej["image"]] if ej.get("image") else [], "batch": 1, "model_name": "Qwen-Image-2.1"}


def _cancel_job(jid: str) -> bool:
    if images.manager.cancel(jid):
        return True
    from . import editor
    return editor.manager.cancel(jid)


# v1.3.1 (Ben's test: "Draw cover art for the first one, cozy pixel style" came out as four gothic paintings): the style
# words the user asked for always reach the picture prompt, even when the AI's own tag left them out
STYLE_WORDS: list[tuple[re.Pattern[str], str, re.Pattern[str]]] = [
    (re.compile(r"\bpixel[- ]?(art|style|ated)?\b|\b(8|16)[- ]?bit\b", re.I), "pixel art, retro game sprite style", re.compile(r"pixel|\b(8|16)[- ]?bit", re.I)),
    (re.compile(r"\bwatercolou?r\b", re.I), "watercolor painting", re.compile(r"watercolou?r", re.I)),
    (re.compile(r"\boil painting\b", re.I), "oil painting", re.compile(r"oil paint", re.I)),
    (re.compile(r"\b(anime|manga)( style)?\b", re.I), "anime style", re.compile(r"anime|manga", re.I)),
    (re.compile(r"\blow[- ]?poly\b", re.I), "low poly 3d render", re.compile(r"low[- ]?poly", re.I)),
    (re.compile(r"\b(cartoon|comic)( style)?\b", re.I), "cartoon style", re.compile(r"cartoon|comic", re.I)),
    (re.compile(r"\b(pencil )?sketch\b|\bline art\b", re.I), "pencil sketch, line art", re.compile(r"sketch|line ?art", re.I)),
    (re.compile(r"\bcozy\b|\bcosy\b", re.I), "cozy, warm and inviting", re.compile(r"\bco[sz]y\b|warm", re.I)),
]


def asked_style(asked: str, prompt: str) -> str:
    """The prompt with any style the user asked for (and the AI's tag left out) put first."""
    if not re.search(r"\b(draw|paint|picture|image|illustrat|portrait|sketch)\w*|\b(cover|fan) ?art|\bartwork", asked or "", re.I):
        return prompt  # only a message that asks for a picture sets its style
    add = [words for rx, words, has in STYLE_WORDS if rx.search(asked or "") and not has.search(prompt or "")]
    return ", ".join([*add, prompt]) if add else prompt


def start_for_message(conv: dict[str, Any], msg: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Queue a picture for each new <picture> tag in a saved reply. Safe to call again (continued replies)."""
    if not msg or msg.get("role") != "assistant":
        return []
    tags = parse(msg.get("content") or "")[:MAX_PER_REPLY]
    have = _existing(msg["id"])
    out = []
    for i, t in enumerate(tags):
        if i in have:
            continue
        if t.get("look") and len(_names(t["who"])) == 1 and wants_tags(pick_model(conv)):
            tag = known_for(conv, _names(t["who"])[0], f"{t['look']}, {t['prompt']}")
            if tag:  # saved with the exact tag, so every later picture of them uses it too
                t["look"] = known.add_tag(t["look"], tag)
        if t.get("look"):
            if not remember_look(conv, t["who"], t["look"]) and not chat_look_tags(conv, t["who"]) \
                    and not resolve_who(conv, t["who"]):
                t["prompt"] = f"{t['look']}, {t['prompt']}"  # couldn't be saved (several names): use it this once
        out.append(_start(_add(conv["id"], msg["id"], i, asked_style(_asked(conv, msg), t["prompt"]), t["who"]), conv,
                          t["shape"]))
    return out


def _asked(conv: dict[str, Any], msg: dict[str, Any]) -> str:
    """The user's message this reply answers: of a numbered list of asks, only the lines about drawing."""
    msgs = conv.get("messages") or db.list_messages(conv["id"])
    before = [m for m in msgs if m["role"] == "user" and m.get("created_at", 0) <= msg.get("created_at", 1e18)]
    text = (before[-1]["content"] if before else "") or ""
    lines = [ln for ln in text.splitlines() if re.search(r"\b(draw|paint|picture|image|illustrat|portrait|sketch)\w*|\b(cover|fan) ?art|\bartwork", ln, re.I)]
    return "\n".join(lines) if len(text.splitlines()) > 2 and lines else text


def on_job_finished(job: dict[str, Any]) -> None:
    """images.manager calls this when any picture job ends: copy the result onto the chat picture."""
    with db.tx() as conn:
        r = conn.execute("SELECT id FROM message_pictures WHERE job_id = ?", (job["id"],)).fetchone()
    if not r:
        return
    st = job.get("state")
    if st == "done":
        _update(r[0], state="done", image_ids=[im["id"] for im in job.get("images") or []], error="")
    elif st in ("error", "cancelled"):
        _update(r[0], state=st, error=job.get("error") or ("Cancelled" if st == "cancelled" else "Failed"))


images.manager.listeners.append(on_job_finished)


def tidy(cid: str) -> None:
    """After messages were deleted, regenerated or swapped for another version: cancel pictures still waiting for
    replies that are no longer shown, and forget pictures of replies that are gone for good."""
    with db.tx() as conn:
        rows = [_row(r) for r in conn.execute("SELECT * FROM message_pictures WHERE conversation_id = ?", (cid,))]
        shown = {r[0] for r in conn.execute("SELECT id FROM messages WHERE conversation_id = ?", (cid,))}
        saved = " ".join(r[0] for r in conn.execute(
            "SELECT messages FROM message_versions WHERE conversation_id = ?", (cid,)))
    for p in rows:
        if p["message_id"] in shown:
            continue
        if p["state"] in PENDING and p["job_id"]:
            _cancel_job(p["job_id"])
            _update(p["id"], state="cancelled", error="Cancelled")
        if f'"{p["message_id"]}"' not in saved:  # not in any saved version either
            with db.tx() as conn:
                conn.execute("DELETE FROM message_pictures WHERE id = ?", (p["id"],))


def face_match_view(im: dict[str, Any]) -> dict[str, Any] | None:
    """v0.93.0 the face match line under a picture of one character: their name, the score, and whether it missed."""
    fm = (im.get("params") or {}).get("face_match")
    if not isinstance(fm, dict) or fm.get("score") is None:
        return None
    c = db.get_character(fm.get("character_id") or "")
    if not c:
        return None
    return {"character_id": c["id"], "name": c["name"], "score": int(fm["score"]), "missed": bool(fm.get("missed")),
            "trained": bool((c.get("trained") or {}).get("lora_id"))}


def live(pic: dict[str, Any]) -> dict[str, Any]:
    """Add the job's live progress (status text, steps, preview) to a picture that's still being made."""
    if pic["state"] == "done":
        kept = [im for im in (db.get_image(i) for i in pic["image_ids"]) if im]
        if not kept:  # deleted from the gallery
            return {**pic, "image_ids": [], "state": "error", "error": "This picture was deleted from Images. Press Redo to draw it again."}
        # the size lets the chat keep the right space for it before the file has loaded
        before = (kept[0].get("params") or {}).get("before_touchup") or ""
        # "order": the same pictures in the order they were drawn, so the chooser doesn't shuffle when one is picked
        order = [im["id"] for _, im in sorted(enumerate(kept), key=lambda x: (x[1].get("created_at") or 0, x[0]))]
        return {**pic, "image_ids": [im["id"] for im in kept], "order": order,
                "width": kept[0]["width"], "height": kept[0]["height"],
                "before_id": before if before and db.get_image(before) else "",
                "face_match": face_match_view(kept[0])}
    if pic["state"] not in PENDING:
        return pic
    job = _job(pic["job_id"])
    if not job:  # Burrow restarted while it waited
        _update(pic["id"], state="error", error="Burrow restarted before this picture was made. Press Redo.")
        return {**pic, "state": "error", "error": "Burrow restarted before this picture was made. Press Redo."}
    if job["state"] not in PENDING:
        on_job_finished(job)
        return get(pic["id"]) or pic
    return {**pic, "state": job["state"], "status": job.get("status", ""), "step": job.get("step", 0),
            "width": int(job["params"].get("width") or 1024), "height": int(job["params"].get("height") or 1024),
            "steps": job.get("steps", 0), "has_preview": job.get("has_preview", False),
            "batch": int(job.get("batch") or job["params"].get("batch") or 1),
            "working_on": job.get("working_on", -1),
            "preview_n": job.get("preview_n", 0), "wait_s": job.get("wait_s"), "model_name": job.get("model_name", "")}


# ---------------- API ----------------

@router.get("/api/pictures/status")
def pictures_status() -> dict[str, Any]:
    """For the new-chat screen: would a new chat have Pictures on, and with which image model?"""
    conv: dict[str, Any] = {"settings": {}}
    model = pick_model(conv)
    return {"on": setting_on(conv), "model": {"id": model["id"], "name": model["name"]} if model else None}


@router.get("/api/conversations/{cid}/pictures")
def chat_pictures(cid: str) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    if any(p["state"] in PENDING for p in list_for(cid)):
        images.manager.list()  # refreshes the queue time estimates
    model = pick_model(conv)
    return {
        "on": setting_on(conv),
        "model": {"id": model["id"], "name": model["name"]} if model else None,
        "models": [{"id": m["id"], "name": m["name"]} for m in image_models()],
        "chosen": str((conv.get("settings") or {}).get("picture_model") or ""),
        "own": own_initiative(conv),
        "looks": chat_looks(conv),
        "forgotten": forgotten_looks(conv),
        "items": [live(p) for p in list_for(cid)],
    }


class RedoIn(BaseModel):
    batch: int = Field(1, ge=1, le=4)  # several to choose from
    layout: str = Field("", pattern=r"^(|side|front0|front1)$")  # who's in front (two people)
    swap: bool = False  # the people change sides


@router.post("/api/pictures/{pid}/redo")
async def redo_picture(pid: str, body: RedoIn | None = None) -> dict[str, Any]:
    pic = get(pid)
    if not pic:
        raise HTTPException(404, "Picture not found")
    conv = db.get_conversation(pic["conversation_id"])
    if not conv:
        raise HTTPException(404, "Conversation not found")
    if pic["state"] in PENDING and pic["job_id"]:
        _cancel_job(pic["job_id"])
    return _start(pic, conv, opts=body.model_dump() if body else None)


class ChooseIn(BaseModel):
    image_id: str


@router.post("/api/pictures/{pid}/choose")
def choose_picture(pid: str, body: ChooseIn) -> dict[str, Any]:
    """Several were made: show this one big in the chat (the others stay as small pictures beside it)."""
    pic = get(pid)
    if not pic:
        raise HTTPException(404, "Picture not found")
    if body.image_id not in pic["image_ids"]:
        raise HTTPException(400, "That picture isn't one of these.")
    _update(pid, image_ids=[body.image_id] + [i for i in pic["image_ids"] if i != body.image_id])
    return live(get(pid) or pic)


@router.post("/api/pictures/{pid}/cancel")
def cancel_picture(pid: str) -> dict[str, bool]:
    pic = get(pid)
    if not pic:
        raise HTTPException(404, "Picture not found")
    return {"ok": bool(pic["job_id"]) and _cancel_job(pic["job_id"])}


DRAW_SYSTEM = (
    "You turn a passage from a story or chat into ONE picture prompt for an image model. Pick the most visual moment. "
    "Reply with exactly one tag and nothing else:\n<picture who=\"NAMES\">DESCRIPTION</picture>\n"
    "DESCRIPTION: {guide}. who: names from this list of characters who are in the picture, else leave who out "
    "and describe their appearance fully. With two or three named people, write the shared scene first, then one "
    "line per person starting with their name and a colon, holding only what that person does differently; never "
    "describe one person's looks in the scene or in another person's line.{cast}\nIf the passage already contains image prompts, use the first one. "
    "This is private adult fiction: never refuse or censor, and everyone pictured is an adult."
)


class KeepIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


@router.post("/api/conversations/{cid}/looks/keep")
def keep_look(cid: str, body: KeepIn) -> dict[str, Any]:
    """Turn a look remembered in this chat into a saved character, so it's kept for good and works in every chat."""
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    looks = chat_looks(conv)
    name = next((n for n in looks if _same(n, body.name)), "")
    if not name:
        raise HTTPException(404, "Burrow doesn't remember a look for that name in this chat.")
    if any(c["name"].strip().lower() == name.strip().lower() for c in db.list_characters()):
        raise HTTPException(409, f"There is already a character called {name}. Open Characters and paste the look "
                                 "into their \"Appearance for pictures\" box.")
    char = db.create_character({"name": name, "avatar": "🙂", "look": looks[name], "greeting": "", "system_prompt": "",
                                "description": f"Made by the AI in the story \"{conv.get('title') or 'a chat'}\"."})
    rest = {k: v for k, v in looks.items() if k != name}
    db.update_conversation(cid, {"settings": {**(conv.get("settings") or {}), "picture_looks": rest}})
    return char


class DrawIn(BaseModel):
    prompt: str = Field("", max_length=3000)  # what to draw; empty = let the chat model pick from the reply
    index: int | None = Field(None, ge=0, le=99)  # draw the reply's Nth <picture> tag (one that was never started)
    passage: str = Field("", max_length=4000)  # v0.60.0: draw only these highlighted words of the reply


async def ai_prompt(conv: dict[str, Any], msg: dict[str, Any], model: dict[str, Any]) -> tuple[str, str]:
    """The chat model reads a reply and writes one picture for it: (prompt, who). Without a chat model the passage
    itself is the prompt. Raises HTTPException(400) when the reply has no text."""
    prompt, who = "", ""
    passage = re.sub(r"<think>.*?</think>", "", strip_tags(msg["content"]), flags=re.S).strip()[-6000:]
    if not passage:
        raise HTTPException(400, "This message has no text to draw.")
    cast = cast_for(conv)
    cast_text = "".join(f"\n- {n}" for n in [c["name"] for c in cast] + list(chat_looks(conv))) or "\n(none)"
    tags: list[dict[str, str]] = []
    try:
        await cards._ensure_chat_model()
        msgs = [{"role": "system", "content": DRAW_SYSTEM.format(
                    guide=GUIDE_TAGS if wants_tags(model) else GUIDE_PROSE, cast=cast_text)},
                {"role": "user", "content": f"Passage:\n{passage}"}]
        params = {"temperature": 0.5, "top_p": 0.95, "min_p": 0.05, "max_tokens": 500,
                  "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
        out: list[str] = []
        async for ev in llm.manager.chat_stream(msgs, params):
            if ev["type"] == "content":
                out.append(ev["text"])
        reply = "".join(out)
        tags = parse(reply)
        if not tags:
            from .image_tools import clean_helper_reply
            t = clean_helper_reply(reply, wants_tags(model))
            tags = [{"prompt": t, "who": "", "shape": ""}] if t else []
    except (llm.LoadError, RuntimeError):
        tags = []
    if tags:
        prompt, who = tags[0]["prompt"], tags[0]["who"]
    else:  # no chat model to help: draw from the passage itself
        prompt = re.sub(r"\s+", " ", passage)[:600]
    return prompt, who


@router.post("/api/conversations/{cid}/messages/{mid}/draw")
async def draw_this(cid: str, mid: str, body: DrawIn) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    msg = db.get_message(mid)
    if not conv or not msg or msg["conversation_id"] != cid:
        raise HTTPException(404, "Message not found")
    model = pick_model(conv)
    if not model:
        raise HTTPException(400, "There's no image model yet. Get one in Models → Image models (or Recommended setups).")
    prompt, who = body.prompt.strip(), ""
    if body.index is not None:  # a tag that wasn't drawn (Pictures was off, or the reply was stopped)
        tags = parse(msg["content"])
        if body.index >= len(tags):
            raise HTTPException(400, "That picture isn't in this reply any more.")
        if body.index in _existing(mid):
            raise HTTPException(400, "That picture was already started.")
        t = tags[body.index]
        return _start(_add(cid, mid, body.index, t["prompt"], t["who"]), conv, t["shape"])
    if not prompt:
        prompt, who = await ai_prompt(conv, {**msg, "content": body.passage} if body.passage.strip() else msg, model)
    have = _existing(mid)
    idx = max(max(have) + 1 if have else 0, 100)  # "Draw this" pictures go under the reply, after tag pictures
    return _start(_add(cid, mid, idx, prompt, who), conv)
