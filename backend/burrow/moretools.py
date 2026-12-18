"""v0.100.0 (batch 20, idea 7): the rest of the pages from the chat, and follow-ups that act on the last job.

New page jobs (chatfirst.JOBS) so the chat can start work on the pages that had no chat tool yet:
- ringtone: the latest song (in this chat, else the newest) cut to its liveliest 30 seconds with soft ends (Video and audio)
- gif: the latest clip as a GIF (Video and audio)
- photo_fix: the latest picture in this chat (else the newest) brightened and cleaned up, as a new picture (Photo studio)
- mc_pack: a Minecraft resource pack in a theme (Minecraft)
- app: a Windows app, Discord bot or Firefox add-on that the coding helper starts building (Apps and bots)
- letter, trip, meals: a letter or form, a trip plan, or meals from what's in the fridge, saved on the Helpers page

redo_last: "again but darker", "another one", "same but 10 seconds" runs the last job of this chat again with the change.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import HTTPException

from . import agent, chatfirst, db

RING_SECONDS = 30


# ---------------- finding "the last one" ----------------

def last_track(cid: str = "") -> dict[str, Any] | None:
    from . import music
    for t in (music.list_tracks(conversation_id=cid, limit=20) if cid else []) + music.list_tracks(limit=20):
        if (music.AUDIO_DIR / t["file"]).exists():
            return t
    return None


def last_clip() -> dict[str, Any] | None:
    from . import video
    for v in video.list_videos(10):
        if (video.VIDEO_DIR / v["file"]).exists():
            return v
    return None


def last_picture(cid: str = "") -> str:
    """The id of the newest picture in this chat, else the newest picture anywhere ('' if none)."""
    from . import pictures
    if cid:
        try:
            done = [p for p in pictures.list_for(cid) if p.get("state") == "done" and p.get("image_ids")]
            if done:
                return done[-1]["image_ids"][-1]
        except Exception:  # noqa: BLE001 - an old chat without pictures
            pass
    got = db.list_images(1)
    return got[0]["id"] if got else ""


# ---------------- ringtone ----------------

def liveliest(x: Any, sr: int, seconds: float) -> float:
    """Where the loudest stretch of `seconds` starts (often the chorus), in seconds."""
    import numpy as np
    n = x.shape[1]
    if n <= seconds * sr:
        return 0.0
    per = np.sqrt(np.mean(x[:, : (n // sr) * sr].reshape(x.shape[0], -1, sr) ** 2, axis=(0, 2)))  # loudness per second
    w = int(seconds)
    sums = np.convolve(per, np.ones(w), "valid")
    return float(int(np.argmax(sums)))


def make_ringtone(j: dict[str, Any], src: Any, title: str, seconds: float, start: float | None) -> dict[str, Any]:
    import uuid

    import numpy as np

    from . import avstudio, media
    sr = avstudio.SR
    x = media.read_audio(src, sr)
    if not x.shape[1]:
        raise HTTPException(400, "That song has no sound.")
    j["status"] = "Finding the best part…"
    at = liveliest(x, sr, seconds) if start is None else max(0.0, start)
    part = x[:, int(at * sr): int((at + seconds) * sr)].copy()
    fade = min(part.shape[1] // 4, int(sr * 1.5))
    if fade:
        part[:, :fade] *= np.linspace(0, 1, fade)
        part[:, -fade:] *= np.linspace(1, 0, fade)
    part = media.loudness(part, -14)
    base = uuid.uuid4().hex[:12]
    out = avstudio._out(f"{base}.mp3")
    try:
        import soundfile as sf
        sf.write(str(out), np.clip(part, -1, 1).T, sr, format="MP3")
    except Exception:  # noqa: BLE001 - an older sound library without MP3: a WAV works on phones too
        out.unlink(missing_ok=True)
        out = avstudio._out(f"{base}.wav")
        media.write_wav(out, part, sr)
    return avstudio._remember("audio", f"Ringtone: {title}"[:120], [out], {"seconds": round(part.shape[1] / sr, 1),
                                                                         "from_second": at})


async def _job_ringtone(a: dict[str, Any]) -> Any:
    from . import avstudio, music
    t = last_track(a.get("_cid", ""))
    if not t:
        raise HTTPException(404, "There's no song yet. Ask for one first (\"make me a song about ...\").")
    secs = float(a.get("seconds") or RING_SECONDS)
    secs = max(5.0, min(secs, 60.0))
    start = a.get("start")
    j = avstudio._job("Ringtone")
    avstudio._run(j, make_ringtone, music.AUDIO_DIR / t["file"], t.get("title") or "song", secs,
                  float(start) if isinstance(start, (int, float)) else None)
    return j


async def _job_gif(a: dict[str, Any]) -> Any:
    from . import avstudio
    v = last_clip()
    if not v:
        raise HTTPException(404, "There's no clip yet. Make one first (\"make it move\").")
    words = str(a.get("style") or "").strip()[:120]
    return await avstudio.api_gif(avstudio.GifIn(src=f"clip:{v['id']}", text=words))


# ---------------- photo studio ----------------

LOOKS: list[tuple[str, dict[str, Any]]] = [
    (r"\b(dark(er)?|moody|night)\b", {"bright": -0.25, "contrast": 0.15}),
    (r"\b(bright(er|en)?|light(er|en)?)\b", {"bright": 0.25}),
    (r"\b(warm(er)?|golden|sunny)\b", {"warmth": 0.35}),
    (r"\b(cool(er)?|cold(er)?|blue)\b", {"warmth": -0.35}),
    (r"\b(black and white|b&w|grey ?scale|gray ?scale|mono(chrome)?)\b", {"bw": True}),
    (r"\b(sharp(er|en)?|crisp)\b", {"sharpen": 0.6}),
    (r"\b(grain|noise|noisy|smooth(er)?)\b", {"denoise": 0.6}),
    (r"\b(vivid|colou?rful|pop|saturat\w*)\b", {"color": 0.35}),
    (r"\b(old|faded|damaged|scratch\w*|restore)\b", {"restore": True}),
    (r"\b(remove|cut out|no) (the )?background\b", {"background": "remove"}),
    (r"\b(blur) (the )?background\b", {"background": "blur"}),
    (r"\bsquare\b", {"crop": "1:1"}),
]


def photo_ops(words: str) -> dict[str, Any]:
    ops: dict[str, Any] = {}
    for rx, o in LOOKS:
        if re.search(rx, words or "", re.I):
            ops.update(o)
    if not ops or not any(k in ops for k in ("bright", "warmth", "bw", "background", "restore")):
        ops["auto"] = True  # "fix my photo": the auto light and colour, plus whatever else was asked
    return ops


async def _job_photo_fix(a: dict[str, Any]) -> Any:
    from . import studio
    iid = last_picture(a.get("_cid", ""))
    if not iid:
        raise HTTPException(404, "There's no picture yet. Put a photo in the chat or make a picture first.")
    return await studio.fix(iid, studio.Ops(**photo_ops(a["what"])))


# ---------------- Minecraft, apps, helpers ----------------

async def _job_mc_pack(a: dict[str, Any]) -> Any:
    from . import mc
    blocks = [b for b in mc.RP_BLOCKS if not b.endswith(("_top", "_front"))][:8]
    return await asyncio.to_thread(mc.api_rpack, mc.PackIn(theme=a["what"][:120], blocks=blocks, items=mc.RP_ITEMS[:8]))


def app_kind(words: str) -> str:
    if re.search(r"\bdiscord\b|\bbot\b", words, re.I):
        return "discord"
    if re.search(r"\b(firefox|browser) (add-?on|extension)\b|\badd-?on\b|\bextension\b", words, re.I):
        return "firefox"
    return "windows"


async def _job_app(a: dict[str, Any]) -> Any:
    from . import apps
    words = a["what"]
    name = str(a.get("style") or "").strip() or re.sub(r"[^\w ]+", "", words).strip()[:40] or "My app"
    return await apps.api_new(apps.NewAppIn(kind=app_kind(words), name=name[:60], idea=words[:4000]))


def _helper(kind: str, key: str) -> Any:
    async def run(a: dict[str, Any]) -> Any:
        from . import everyday
        fields = {key: a["what"], "online": False}
        if a.get("items"):
            fields["to" if kind == "letter" else "days" if kind == "trip" else "people"] = str(a["items"])[:200]
        out = await everyday.write(kind, fields)
        return everyday.save_doc(kind, out)
    return run


NEW_JOBS: dict[str, tuple[str, str, Any]] = {
    "ringtone": ("av", "a ringtone", _job_ringtone),
    "gif": ("av", "a GIF", _job_gif),
    "photo_fix": ("studio", "a fixed-up photo", _job_photo_fix),
    "mc_pack": ("minecraft", "a Minecraft resource pack", _job_mc_pack),
    "app": ("apps", "an app", _job_app),
    "letter": ("helpers", "a letter", _helper("letter", "what")),
    "trip": ("helpers", "a trip plan", _helper("trip", "where")),
    "meals": ("helpers", "meal ideas", _helper("meals", "have")),
}
JOB_HELP = ("ringtone (the latest song cut to its best 30 s; seconds = length), gif (the latest clip as a GIF; style = "
            "words on it), photo_fix (the latest picture brightened and cleaned up; what = how, like 'warmer' or 'black "
            "and white'), mc_pack (a Minecraft resource pack; what = the theme), app (a Windows app, Discord bot or "
            "Firefox add-on the coding helper builds; what = what it does; style = its name), letter (a letter or form; "
            "items = who to), trip (a trip plan; what = where; items = how many days), meals (meals from what's in the "
            "fridge; what = the food).")


# ---------------- follow-ups act on the last job ----------------

REDOABLE = ("page_job", "make_song", "make_clip")
MAIN_WORDS = {"page_job": "what", "make_song": "idea", "make_clip": "motion"}


def remember_job(cid: str, action: str, args: dict[str, Any]) -> None:
    conv = db.get_conversation(cid) if cid else None
    if not conv:
        return
    s = dict(conv.get("settings") or {})
    s["last_job"] = {"action": action, "args": {k: v for k, v in args.items() if not str(k).startswith("_")}}
    db.update_conversation(cid, {"settings": s})


def last_job(cid: str) -> dict[str, Any] | None:
    conv = db.get_conversation(cid) if cid else None
    got = ((conv or {}).get("settings") or {}).get("last_job")
    return got if isinstance(got, dict) and got.get("action") in REDOABLE else None


def changed(action: str, args: dict[str, Any], change: str) -> dict[str, Any]:
    """The last job's arguments with the follow-up worked in."""
    out = dict(args)
    change = change.strip()
    m = re.search(r"\b(\d{1,3})\s*(s|sec|secs|seconds?)\b", change, re.I)
    if m:
        out["seconds"] = int(m.group(1))
    if action == "make_clip":
        out.pop("shots", None)  # a changed clip is one new shot
    key = MAIN_WORDS[action]
    words = re.sub(r"^\s*(again|same|one more|another( one)?|redo|do it again)\b[,.]?\s*(but\s+)?", "", change, flags=re.I).strip()
    if words:
        out[key] = (f"{str(out.get(key) or '').strip()}, {words}").strip(", ")[:600]
    return out


def _wrap(name: str) -> None:
    spec = agent.ACTIONS.get(name)
    if not spec or spec.get("_remembers"):
        return
    fn = spec["fn"]

    async def remembering(args: dict[str, Any], ctx: dict[str, Any]) -> str:
        out = await fn(args, ctx)
        if ctx.get("cid") and not re.match(r"\s*(couldn't|no such|say what|a clip from here needs)", str(out), re.I):
            try:
                remember_job(ctx["cid"], name, args)
            except Exception:  # noqa: BLE001 - remembering never breaks the job
                pass
        return out

    agent.ACTIONS[name] = {**spec, "fn": remembering, "_remembers": True}


async def _redo_last(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    cid = ctx.get("cid") or ""
    got = last_job(cid)
    if not got:
        return "Nothing was made in this chat yet to do again. Ask for the thing itself."
    change = str(args.get("change") or "").strip()[:400]
    new = changed(got["action"], got["args"], change)
    return await agent.ACTIONS[got["action"]]["fn"](new, ctx)


ACTIONS = {
    "redo_last": {"fn": _redo_last, "changes": True, "say": "Doing it again with your change",
                  "desc": "Do the last thing made in this chat (a page job, song or clip) again with a change: 'again "
                          "but darker', 'another one', 'same but 10 seconds', 'make it calmer'. Not for pictures drawn "
                          "in the reply (just draw again) and not for something new.",
                  "params": {"change": "string (the change, in the user's words; empty = the same again)"},
                  "required": []},
}
AREA = (re.compile(r"\b(ringtone|gif|resource ?pack|texture ?pack|windows app|discord bot|firefox|add-?on|extension|"
                   r"letter|complaint|form|trip|holiday|itinerary|meals?|dinners?|fridge|"
                   r"(fix|brighten|clean up|restore|enhance) (up )?(my|the|this|that) (photo|picture|pic))\b", re.I),
        ["page_job"])
AGAIN = re.compile(r"^\s*(again|one more|another( one)?|same (again|but)|redo|do (it|that) again|try again)\b|"
                   r"\b(again|this time) but\b|\bbut (darker|lighter|brighter|warmer|cooler|longer|shorter|faster|slower|"
                   r"calmer|louder|quieter|bigger|smaller|happier|sadder)\b", re.I)


def install() -> None:
    chatfirst.JOBS.update(NEW_JOBS)
    spec = agent.ACTIONS.get("page_job")
    if spec and "ringtone" not in spec["desc"]:
        spec["desc"] = spec["desc"].rstrip(".") + ", " + JOB_HELP
        spec["params"] = {**spec["params"], "seconds": "number (optional)"}
    for name in REDOABLE:
        _wrap(name)
    agent.ACTIONS.update(ACTIONS)
    label, names = agent.KINDS["gpu"]
    if "redo_last" not in names:
        agent.KINDS["gpu"] = (label, (*names, "redo_last"))
    if AREA not in chatfirst.AREAS:
        chatfirst.AREAS.append(AREA)
        chatfirst.AREAS.append((AGAIN, ["redo_last"]))
    agent.EXTRA_WANTS.append(AREA[0])
    agent.EXTRA_WANTS.append(AGAIN)
