"""v0.47.0 Stories and pictures on autopilot.

Story chats look after themselves while you write:
- Character cards: someone new the AI made up (with a remembered look) gets a "make a card?" offer in the Inbox.
- Lore book fills itself: in a project, new places, groups, things and rules are added to the project's notes (with
  keys, so they only come up when they're mentioned). Each shows in "What Burrow did by itself" with Undo.
- Look training offer: a character with enough kept pictures and no trained look gets a "train their look?" offer.
- Keep writing: a story can carry on by itself while you're away (a big goal in that chat).
- Chapter titles and covers: "Next chapter" names the chapter from the recap and draws a cover when pictures are on.

Pictures:
- Best first: of several drawings, ones with broken hands or faces go last (the picture tagger checks, on the
  processor). A single drawing with broken hands is drawn once more and the better one kept.
- Picture taste: Burrow notes which pictures you keep (favourite) and delete, and offers to add what you like to every
  picture and keep out what you don't.
- Writing taste: from what you write on the Write page it offers a "My writing" style.
- LoRA finder and tester: finds a look add-on on Civitai for a known character (online only when allowed), and tests a
  character's add-on at three strengths to keep the one that matches their look best.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from collections import Counter
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import autolog, db, inbox

router = APIRouter()

EVERY = 4  # story checks every 4 replies
TRAIN_AT = 12  # kept pictures of a character before a training offer
TASTE_AT = 12  # picture keeps/deletes before a taste offer
WRITE_TASTE_WORDS = 1500
FLAWS = {"bad hands": 3, "bad anatomy": 2, "extra digits": 3, "extra fingers": 3, "missing fingers": 3,
         "fused fingers": 3, "bad feet": 2, "extra arms": 3, "extra legs": 3, "deformed": 2, "bad face": 2,
         "artistic error": 1, "anatomical nonsense": 2}
HANDS = {"bad hands", "extra digits", "extra fingers", "missing fingers", "fused fingers"}
FLAW_SEEN = 0.35
_tasks: set[asyncio.Task[Any]] = set()

SETTINGS = {  # key: (default, what it does)
    "story_cards": (True, "Offer character cards for people the AI made up"),
    "auto_lore": (True, "Lore book fills itself"),
    "train_offer": (True, "Offer look training when a character has enough pictures"),
    "chapter_titles": (True, "Name new chapters by themselves"),
    "chapter_covers": (True, "Draw a cover for each new chapter"),
    "best_pick": (True, "Cleanest drawing first, broken hands drawn again"),
    "picture_taste": (True, "Learn my picture taste"),
    "writing_taste": (True, "Learn my writing taste"),
    "lora_finder": (True, "Find look add-ons for known characters"),
}

LORE_PROMPT = """Below is the latest part of a story. List NEW places, groups, important things or world rules that
were named in it and are worth remembering for later chapters (not people). Already known: {known}.
Reply with JSON only: [{{"title": "name", "content": "one or two sentences", "keys": "name, other words for it"}}].
Reply [] when there is nothing new."""

CHAPTER_PROMPT = """Below is the recap of a story chapter. Reply with JSON only:
{{"title": "a short evocative chapter title (2 to 6 words, no quotes, no chapter number)",
"scene": "one striking scene for the next chapter's cover, in 10 to 25 plain words"}}"""

STYLE_PROMPT = """Below are passages the user wrote themselves. Describe their writing style in 3 to 5 short
instructions an AI could follow to write like them (sentence length, tense and person, tone, how much description and
dialogue, any habits). Reply with the instructions only, one per line, starting with "- "."""


def on(key: str) -> bool:
    return bool(db.get_setting(f"sp_{key}", SETTINGS[key][0]))


def _bg(coro: Any) -> None:
    try:
        t = asyncio.get_running_loop().create_task(_safe(coro))
    except RuntimeError:
        coro.close()
        return
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def _safe(coro: Any) -> Any:
    try:
        return await coro
    except Exception:  # noqa: BLE001  (autopilot never gets in the way of the story)
        return None


async def _ask(system: str, user: str, max_tokens: int = 400) -> str:
    from . import learn  # late import
    return await learn._ask(system, user, max_tokens)


def _json(text: str, kind: type) -> Any:
    m = re.search(r"\[.*\]" if kind is list else r"\{.*\}", text or "", re.S)
    if not m:
        return kind()
    try:
        v = json.loads(m.group(0))
        return v if isinstance(v, kind) else kind()
    except json.JSONDecodeError:
        return kind()


def _offered(key: str) -> bool:
    seen: dict[str, float] = db.get_setting("sp_offered", {}) or {}
    return key in seen


def _mark(key: str) -> None:
    seen: dict[str, float] = db.get_setting("sp_offered", {}) or {}
    seen[key] = time.time()
    db.set_setting("sp_offered", dict(list(seen.items())[-500:]))


# ---------------- story chats ----------------

def after_story_reply(conv: dict[str, Any]) -> None:
    if not conv or (conv.get("settings") or {}).get("incognito"):
        return
    n = sum(1 for m in db.list_messages(conv["id"]) if m["role"] == "assistant")
    if not n or n % EVERY:
        return
    if on("story_cards"):
        try:
            offer_cards(conv)
        except Exception:  # noqa: BLE001
            pass
    if on("train_offer"):
        try:
            offer_training(conv)
        except Exception:  # noqa: BLE001
            pass
    if on("auto_lore") and conv.get("project_id"):
        _bg(fill_lore(conv))
    if on("lora_finder"):
        _bg(find_loras(conv))


def offer_cards(conv: dict[str, Any]) -> list[dict[str, Any]]:
    from . import pictures  # late import
    have = {c["name"].strip().lower() for c in db.list_characters()}
    out = []
    for name, look in pictures.chat_looks(conv).items():
        key = f"card:{name.strip().lower()}"
        if name.strip().lower() in have or _offered(key):
            continue
        _mark(key)
        out.append(inbox.add("suggestion", f"Make a character card for {name}?",
                             f"{name} came up in \"{conv.get('title') or 'a story'}\". A card keeps their look the same in "
                             f"every picture and lets you chat with them or put them in other stories.\n\nLook: {look}",
                             ["Make the card", "No thanks"],
                             ref={"handler": "sp_card", "name": name, "look": look, "cid": conv["id"]}))
    return out


def _on_card(item: dict[str, Any], text: str) -> str:
    if not inbox.yes(text) and not text.lower().startswith("make"):
        return "No card made."
    ref = item["ref"]
    conv = db.get_conversation(ref.get("cid", "")) or {}
    c = db.create_character({"name": ref["name"], "avatar": "🙂",
                             "description": f"From the story \"{conv.get('title') or ''}\".".replace(' ""', ""),
                             "system_prompt": f"You are {ref['name']}.", "greeting": ""})
    db.update_character(c["id"], {"look": ref.get("look", "")})
    if conv.get("project_id"):
        p = db.get_project(conv["project_id"])
        if p:
            db.update_project(p["id"], {"character_ids": [*p["character_ids"], c["id"]]})
    autolog.record("agent", f"Made a character card for {ref['name']}.", {"kind": "agent_character", "id": c["id"]})
    return f"Made the card for {ref['name']} (Characters page)."


inbox.on_answer("sp_card", _on_card)


def offer_training(conv: dict[str, Any]) -> list[dict[str, Any]]:
    from . import training  # late import
    ids = [conv.get("character_id")] + list((conv.get("settings") or {}).get("group") or [])
    out = []
    for cid in dict.fromkeys(i for i in ids if i):
        c = db.get_character(cid)
        if not c or training.trained_lora(c) or _offered(f"train:{cid}"):
            continue
        kept = db.list_images(500, None, False, cid)
        if len(kept) < TRAIN_AT:
            continue
        _mark(f"train:{cid}")
        out.append(inbox.add("suggestion", f"Train {c['name']}'s look?",
                             f"You have {len(kept)} pictures of {c['name']}. Training their look (LoRA training page, "
                             "about 30 to 60 minutes, uses the whole graphics card) makes every later picture of them "
                             "match much better.", ["Open LoRA training", "Not now"],
                             ref={"handler": "sp_train", "character_id": cid}))
    return out


def _on_train(item: dict[str, Any], text: str) -> str:
    if text.lower().startswith(("not", "no")):
        return "Not now."
    return f"Open the LoRA training page and pick them: #/training/{item['ref'].get('character_id', '')}"


inbox.on_answer("sp_train", _on_train)


async def fill_lore(conv: dict[str, Any]) -> list[dict[str, Any]]:
    p = db.get_project(conv["project_id"])
    if not p:
        return []
    known = {n["title"].strip().lower() for n in p.get("notes") or []}
    known |= {c["name"].strip().lower() for c in db.list_characters()}
    text = "\n\n".join(m["content"][:1500] for m in db.list_messages(conv["id"])[-6:] if m["role"] == "assistant")
    if not text:
        return []
    items = _json(await _ask(LORE_PROMPT.format(known=", ".join(sorted(known)[:60]) or "nothing yet"), text, 600), list)
    added = []
    for it in items[:3]:
        if not isinstance(it, dict):
            continue
        title, content = str(it.get("title") or "").strip()[:120], str(it.get("content") or "").strip()[:1000]
        if not title or not content or title.lower() in known:
            continue
        keys = str(it.get("keys") or title)[:200]
        n = db.add_note(p["id"], title, content, True, keys)
        known.add(title.lower())
        added.append(n)
        autolog.record("lore", f"Added \"{title}\" to the lore of {p['name']}.", {"kind": "lore_note", "id": n["id"]})
    return added


autolog.on_undo("lore_note", lambda d: db.delete_note(d["id"]))


# ---------------- chapters ----------------

async def chapter_extras(old: dict[str, Any], new: dict[str, Any], recap: str, number: int, titled: bool) -> dict[str, Any]:
    """After "Next chapter": a title from the recap (when you didn't give one) and a cover picture."""
    out: dict[str, Any] = {}
    if not recap or not (on("chapter_titles") or on("chapter_covers")):
        return out
    d = _json(await _ask(CHAPTER_PROMPT, recap[:4000], 120), dict)
    title = re.sub(r"\s+", " ", str(d.get("title") or "")).strip().strip("\"'“”.")[:60]
    if title and not titled and on("chapter_titles"):
        new = db.update_conversation(new["id"], {"title": f"Chapter {number}: {title}"}) or new
        out["title"] = new["title"]
    scene = str(d.get("scene") or "").strip()[:300]
    if scene and on("chapter_covers"):
        out["cover"] = start_cover(new, scene)
    return out


def start_cover(conv: dict[str, Any], scene: str) -> dict[str, Any] | None:
    from . import images, pictures  # late import
    if not pictures.setting_on(conv) or not pictures.image_models():
        return None
    try:
        cast = [c["name"] for c in pictures.cast_for(conv)][:2]
        params = pictures.job_params(conv, f"book cover illustration, dramatic, {scene}", ", ".join(cast), "tall")
        job = images.manager.start(params)
    except Exception:  # noqa: BLE001
        return None
    autolog.record("pictures", f"Drawing a cover for {conv.get('title') or 'the new chapter'}.")
    return {"job_id": job["id"]}


# ---------------- keep writing ----------------

def keep_writing(conv: dict[str, Any], on_: bool, scenes: int = 3) -> dict[str, Any]:
    from . import goals  # late import
    s = dict(conv.get("settings") or {})
    old = s.get("keep_writing_goal")
    if old:
        g = goals.get(old)
        if g and g["state"] in ("queued", "paused", "running"):
            goals.stop(old)
    if not on_:
        s.pop("keep_writing_goal", None)
        db.update_conversation(conv["id"], {"settings": s})
        return {"on": False}
    recent = [m for m in db.list_messages(conv["id"]) if m["role"] in ("user", "assistant")][-8:]
    story = "\n\n".join(m["content"][:800] for m in recent)[-4000:]
    who = (db.get_character(conv.get("character_id") or "") or {}).get("name", "")
    g = goals.create(
        f"Carry on this story by yourself for {scenes} more scenes, one write_part each, in the same voice, tense and "
        f"style{f' (written as {who})' if who else ''}. Keep every character consistent. Add a <picture> tag in a "
        f"scene when something is worth seeing. Don't wrap it up unless the story is clearly ending.\n\n"
        f"The story so far (latest part):\n{story}", conv["id"], when_away=True)
    s["keep_writing_goal"] = g["id"]
    db.update_conversation(conv["id"], {"settings": s})
    return {"on": True, "goal": g}


# ---------------- pictures: best first, broken hands ----------------

def flaws(src: Any) -> dict[str, float]:
    from . import tagger  # late import
    general, _ = tagger.raw_tags(src.read_bytes())
    seen = {n.replace("_", " "): sc for n, sc in general}
    return {t: sc for t, sc in seen.items() if t in FLAWS and sc >= FLAW_SEEN}


def flaw_score(found: dict[str, float]) -> int:
    return sum(FLAWS[t] for t in found)


async def best_first(mgr: Any, job: dict[str, Any], p: dict[str, Any], settings: dict[str, Any],
                     outputs: list[dict[str, Any]], progress: Any) -> list[dict[str, Any]]:
    """Drawings with broken hands or faces go last (the order is otherwise kept, so the look check still decides
    first). A single drawing with broken hands is drawn once more with a new seed and the cleaner one kept."""
    from . import comfy, config, families, images, tagger  # late import
    if not on("best_pick") or images.quick_test(p) or not tagger.have_model() or not outputs:
        return outputs

    def src_of(o: dict[str, Any]) -> Any:
        return config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]

    async def score(o: dict[str, Any]) -> int:
        try:
            return flaw_score(await asyncio.to_thread(flaws, src_of(o)))
        except Exception:  # noqa: BLE001 - can't check: don't move it
            return 0
    job["status"] = "Checking hands and faces…"
    got = [await score(o) for o in outputs]
    looks = job.get("look_scores")
    from .images import extra_draws
    if len(outputs) == 1 and got[0] >= 3 and not mgr._cancelled(job) and extra_draws():
        job["status"] = "The hands looked wrong: drawing it once more…"
        try:
            more = await comfy.manager.run(families.build_workflow({**settings, "seed": int(settings["seed"]) + 104729}),
                                           progress, lambda: job["id"] in mgr._cancel)
        except comfy.ComfyError:
            more = []
        if more:
            s2 = await score(more[0])
            keep, drop = (more[0], outputs[0]) if s2 < got[0] else (outputs[0], more[0])
            src_of(drop).unlink(missing_ok=True)
            for o in more[1:]:
                src_of(o).unlink(missing_ok=True)
            job["hands_redrawn"] = True
            got = [min(s2, got[0])]
            outputs = [keep]
    order = sorted(range(len(outputs)), key=lambda i: (got[i] >= 3, i))  # clean ones first, otherwise as they were
    job["flaws"] = [got[i] for i in order]
    if looks and len(looks) == len(outputs):
        job["look_scores"] = [looks[i] for i in order]
    return [outputs[i] for i in order]


# ---------------- picture taste ----------------

def _tags(prompt: str) -> list[str]:
    out = []
    for t in (prompt or "").split(","):
        t = re.sub(r"[()\[\]{}]|:\s*[\d.]+", "", t).strip().lower()
        if 2 < len(t) <= 40 and not t.startswith("<"):
            out.append(t)
    return list(dict.fromkeys(out))


def note_picture(image: dict[str, Any] | None, liked: bool) -> dict[str, Any] | None:
    if not image or not on("picture_taste"):
        return None
    t: dict[str, Any] = db.get_setting("sp_taste", {}) or {}
    likes, dislikes = Counter(t.get("likes") or {}), Counter(t.get("dislikes") or {})
    user = (image.get("params") or {}).get("user_prompt") or image.get("prompt") or ""
    for tag in _tags(user):
        (likes if liked else dislikes)[tag] += 1
    t.update(likes=dict(likes.most_common(300)), dislikes=dict(dislikes.most_common(300)),
             signals=int(t.get("signals") or 0) + 1)
    db.set_setting("sp_taste", t)
    if t["signals"] >= TASTE_AT and t["signals"] - int(t.get("offered_at") or 0) >= TASTE_AT:
        return offer_taste(t)
    return None


def taste_picks(t: dict[str, Any]) -> tuple[list[str], list[str]]:
    likes, dislikes = Counter(t.get("likes") or {}), Counter(t.get("dislikes") or {})
    have = db.get_setting("picture_taste_on", {}) or {}
    add = [k for k, v in likes.most_common(40) if v >= 3 and dislikes.get(k, 0) <= v // 4 and k not in (have.get("add") or [])][:5]
    avoid = [k for k, v in dislikes.most_common(40) if v >= 3 and likes.get(k, 0) <= v // 4 and k not in (have.get("avoid") or [])][:5]
    return add, avoid


def offer_taste(t: dict[str, Any]) -> dict[str, Any] | None:
    add, avoid = taste_picks(t)
    t["offered_at"] = t["signals"]
    db.set_setting("sp_taste", t)
    if not add and not avoid:
        return None
    body = "From the pictures you kept and deleted:\n\n"
    if add:
        body += "You like: " + ", ".join(add) + "\n"
    if avoid:
        body += "You don't: " + ", ".join(avoid) + "\n"
    body += "\nUse this for every new picture? (You can take it back in Settings.)"
    return inbox.add("suggestion", "Learned your picture taste", body, ["Use it", "No thanks"],
                     ref={"handler": "sp_taste", "add": add, "avoid": avoid})


def _on_taste(item: dict[str, Any], text: str) -> str:
    if not (inbox.yes(text) or text.lower().startswith("use")):
        return "Not used."
    have = db.get_setting("picture_taste_on", {}) or {}
    before = dict(have)
    have = {"add": list(dict.fromkeys([*(have.get("add") or []), *item["ref"].get("add", [])]))[:12],
            "avoid": list(dict.fromkeys([*(have.get("avoid") or []), *item["ref"].get("avoid", [])]))[:12]}
    db.set_setting("picture_taste_on", have)
    autolog.record("settings", "Now using your picture taste for new pictures.",
                   {"kind": "settings", "before": {"picture_taste_on": before}})
    return "New pictures use your taste."


inbox.on_answer("sp_taste", _on_taste)


def apply_taste(p: dict[str, Any]) -> dict[str, Any]:
    """Add what you like to a new picture's words and keep out what you don't (not for edits or quick tests)."""
    have = db.get_setting("picture_taste_on", {}) or {}
    if not (have.get("add") or have.get("avoid")) or p.get("init_image") or p.get("quick") or p.get("_taste"):
        return p
    words = (p.get("prompt") or "").lower()
    add = [t for t in have.get("add") or [] if t not in words]
    neg = (p.get("negative") or "").lower()
    avoid = [t for t in have.get("avoid") or [] if t not in neg]
    q = dict(p)
    if add:
        q["prompt"] = ", ".join(x for x in (p.get("prompt") or "", *add) if x)
    if avoid:
        q["negative"] = ", ".join(x for x in (p.get("negative") or "", *avoid) if x)
    q["_taste"] = True
    return q


# ---------------- writing taste ----------------

def note_writing(manuscript: dict[str, Any]) -> None:
    if not on("writing_taste"):
        return
    t: dict[str, Any] = db.get_setting("sp_write", {}) or {}
    t["saves"] = int(t.get("saves") or 0) + 1
    db.set_setting("sp_write", t)
    text = str(manuscript.get("content") or manuscript.get("text") or "")
    if t["saves"] % 10 or len(text.split()) < WRITE_TASTE_WORDS or time.time() - float(t.get("offered") or 0) < 7 * 86400:
        return
    t["offered"] = time.time()
    db.set_setting("sp_write", t)
    _bg(offer_style(text))


async def offer_style(text: str) -> dict[str, Any] | None:
    words = text.split()
    mid = len(words) // 2
    sample = " ".join(words[:400]) + "\n\n" + " ".join(words[mid:mid + 400])
    rules = [ln.strip()[2:].strip() for ln in (await _ask(STYLE_PROMPT, sample, 300)).splitlines()
             if ln.strip().startswith(("- ", "* "))][:6]
    if not rules:
        return None
    desc = "\n".join(f"- {r}" for r in rules)
    return inbox.add("suggestion", "Save your writing style?",
                     f"From what you write on the Write page:\n\n{desc}\n\nSaved as the style \"My writing\", any chat or "
                     "story can be written like you.", ["Save it", "No thanks"],
                     ref={"handler": "sp_style", "text": desc, "sample": " ".join(words[:300])})


def _on_style(item: dict[str, Any], text: str) -> str:
    if not inbox.yes(text):
        return "Not saved."
    from . import styles  # late import
    out = styles.add_style(styles.StyleIn(name="My writing", text=item["ref"]["text"][:2000],
                                          sample=item["ref"].get("sample", "")[:6000]))
    autolog.record("agent", "Saved your writing style as \"My writing\".")
    return f"Saved (pick it under Styles). {out.get('made', '')}".strip()


inbox.on_answer("sp_style", _on_style)


# ---------------- LoRA finder and tester ----------------

async def find_loras(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """For a known character (from a show, game or book) without a look add-on, look on Civitai for one."""
    from . import civitai, known, modes, pictures  # late import
    if not modes.online_allowed():
        return []
    model = pictures.pick_model(conv) or {}
    out = []
    for c in pictures.cast_for(conv)[:3]:
        tags = known.in_tags(c.get("look") or "")
        if not tags:
            continue  # only characters that exist outside Burrow (a known tag in their look) have add-ons by others
        if tags[0].get("how") == "well":
            continue  # the picture model already knows them well from the tag: no add-on needed
        if ((c.get("look_recipe") or {}).get("loras")) or _offered(f"lora:{c['id']}"):
            continue
        _mark(f"lora:{c['id']}")
        from . import lineage  # v0.53.0: only add-ons from the picture model's own family (Illustrious, Pony ...)
        tree = lineage.tree(model) if model else ""
        found = (await civitai.search(c["name"], kind="lora", sort="popular", limit=6,
                                      base=lineage.CIVITAI_BASES.get(tree, ""))).get("items") or []
        fam = (model.get("meta") or {}).get("family") or ""
        fits = [m for m in found if c["name"].split()[0].lower() in m["name"].lower() and (not fam or m["family"] == fam)
                and (not tree or lineage.tree_from_base(m["base_model"]) in ("", tree))]
        if not fits:
            continue
        m = fits[0]
        size = (m["versions"][0]["files"] or [{}])[0].get("size_bytes", 0)
        out.append(inbox.add("suggestion", f"Found a look add-on for {c['name']}",
                             f"\"{m['name']}\" on Civitai ({m['base_model']}, {size // (1024 * 1024)} MB, "
                             f"{m['downloads']:,} downloads) may make {c['name']} look right in every picture. It "
                             f"fits next to your picture model. Open it on the Models page (Find on Civitai) to "
                             f"download, then use \"Test strengths\" on {c['name']}'s card.\n\n"
                             f"{civitai.page_url(m['id'], m.get('nsfw', False))}", ["Thanks", "No thanks"],
                             ref={"handler": "sp_lora", "model": m["id"]}))
    return out


inbox.on_answer("sp_lora", lambda item, text: "Noted.")

STRENGTHS = (0.6, 0.8, 1.0)


def test_lora(character_id: str, lora_id: str) -> dict[str, Any]:
    from . import cards, images  # late import
    c = db.get_character(character_id)
    lo = db.get_model(lora_id)
    if not c or not lo:
        raise HTTPException(404, "Character or add-on not found")
    base = cards.picture_params(c, cards.PictureIn())
    seed = int(base.get("seed", -1))
    if seed < 0:
        seed = random.randint(0, 2**40)
    jobs = {}
    for s in STRENGTHS:
        loras = [x for x in base.get("loras") or [] if x.get("id") != lora_id] + [{"id": lora_id, "strength": s, "enabled": True}]
        job = images.manager.start({**base, "seed": seed, "batch": 1, "loras": loras, "face_fix": False})
        jobs[job["id"]] = s
    tests = db.get_setting("sp_lora_tests", {}) or {}
    tid = db.new_id()
    tests[tid] = {"character_id": character_id, "lora_id": lora_id, "jobs": jobs, "at": time.time()}
    db.set_setting("sp_lora_tests", dict(list(tests.items())[-20:]))
    return {"id": tid, "jobs": list(jobs)}


def _on_job(job: dict[str, Any]) -> None:
    tests = db.get_setting("sp_lora_tests", {}) or {}
    for tid, t in list(tests.items()):
        if job["id"] not in t["jobs"]:
            continue
        from . import images
        states = {j: (images.manager.jobs.get(j) or {}).get("state") for j in t["jobs"]}
        if any(s not in ("done", "error", "cancelled", None) for s in states.values()):
            return
        tests.pop(tid)
        db.set_setting("sp_lora_tests", tests)
        try:
            _finish_test(t)
        except Exception:  # noqa: BLE001
            pass
        return


def _finish_test(t: dict[str, Any]) -> None:
    from . import config, images  # late import
    c = db.get_character(t["character_id"]) or {}
    wanted = sorted(images.look_keys(c.get("look") or ""))
    scored = []
    for jid, s in t["jobs"].items():
        for im in (images.manager.jobs.get(jid) or {}).get("images") or []:
            sc = images.look_match(config.GALLERY_DIR / im["file"], wanted) if wanted else 1.0
            scored.append((sc, -abs(s - 0.8), s, im["id"]))
    if not scored:
        return
    best = max(scored)
    lo = db.get_model(t["lora_id"]) or {}
    r = dict(c.get("look_recipe") or {})
    if r:
        before = json.loads(json.dumps(r))
        r["loras"] = [x for x in r.get("loras") or [] if x.get("id") != t["lora_id"]] + [{"id": t["lora_id"], "strength": best[2]}]
        db.update_character(c["id"], {"look_recipe": r})
        autolog.record("pictures", f"Tested {lo.get('name', 'the add-on')} on {c.get('name')}: {best[2]} looked best.",
                       {"kind": "sp_recipe", "id": c["id"], "before": before})
    inbox.add("suggestion", f"{lo.get('name', 'The add-on')} on {c.get('name')}: strength {best[2]} looked best",
              "The three test pictures are in your gallery. " + ("It's saved on their locked look." if r else
                                                                   "Lock a look on their card to keep this strength."),
              ["OK"], ref={"handler": "sp_lora"})


autolog.on_undo("sp_recipe", lambda d: db.update_character(d["id"], {"look_recipe": d["before"]}))


def _listen() -> None:
    from . import images  # late import
    if _on_job not in images.manager.listeners:
        images.manager.listeners.append(_on_job)


# ---------------- API ----------------

class KeepIn(BaseModel):
    on: bool
    scenes: int = Field(3, ge=1, le=10)


@router.put("/api/conversations/{cid}/keep-writing")
def put_keep_writing(cid: str, body: KeepIn) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return keep_writing(conv, body.on, body.scenes)


@router.get("/api/storypilot")
def get_settings() -> dict[str, Any]:
    t = db.get_setting("picture_taste_on", {}) or {}
    return {"settings": [{"key": k, "on": on(k), "label": v[1]} for k, v in SETTINGS.items()],
            "taste": {"add": t.get("add") or [], "avoid": t.get("avoid") or []}}


@router.put("/api/storypilot")
def put_settings(body: dict[str, Any]) -> dict[str, Any]:
    for k, v in body.items():
        if k in SETTINGS:
            db.set_setting(f"sp_{k}", bool(v))
    if body.get("clear_taste"):
        db.set_setting("picture_taste_on", {})
    return get_settings()


@router.post("/api/characters/{cid}/test-lora/{lora_id}")
def post_test_lora(cid: str, lora_id: str) -> dict[str, Any]:
    _listen()
    return test_lora(cid, lora_id)


try:  # LoRA tests finish when their pictures do
    _listen()
except Exception:  # noqa: BLE001
    pass
