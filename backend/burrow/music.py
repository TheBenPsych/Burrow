"""Story music and sound effects (v0.39.0).

Two optional engines, both run by the picture engine like everything else on the graphics card:
- **Songs and music**: ACE-Step 1.5 (turbo, all-in-one file from Comfy-Org/ACE-Step-1.5 (renamed from ace_step_1.5_ComfyUI_files, Dec 2026), MIT). Style
  words plus optional lyrics make a song with singing, or an instrumental, from 10 seconds to 4 minutes. A song
  takes seconds on an RTX 3090.
- **Sound effects**: Stable Audio 3 Medium (Comfy-Org/stable-audio-3, Stability AI Community Licence: free for
  personal use). Footsteps, a door creaking, rain, a sword clash, a creature's roar, short ambience. Also handy for
  Minecraft mods (Burrow saves an .ogg copy, the format Minecraft's sound files use).

The chat model (or the small helper) turns plain words into what each model wants: style tags and lyrics for a song,
a precise sound description for an effect. "Music for this story" reads the story and writes a fitting instrumental
for it, which the visual novel then plays under that chapter.
"""

from __future__ import annotations

import random
import re
import shutil
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, db
from .engine_jobs import Context, Graph, JobError, Kit, manager, output_path, register

router = APIRouter()

AUDIO_DIR = config.DATA_DIR / "audio"

SONG = register(Kit("music", "Songs and music", {
    "aio": {"repo": "Comfy-Org/ACE-Step-1.5", "path": "checkpoints/ace_step_1.5_turbo_aio.safetensors",
            "kind": "checkpoint", "size_mb": 9800, "label": "ACE-Step 1.5 turbo (music, singing and lyrics)"},
}, licence="MIT", ram_mb=8000, need_mb=lambda p: {"need_mb": 12500, "min_mb": 9000},
    about="Songs with singing (your lyrics or the AI's), or instrumentals. 10 seconds to 4 minutes."))

SFX = register(Kit("sfx", "Sound effects", {
    "model": {"repo": "Comfy-Org/stable-audio-3", "path": "checkpoints/stable_audio_3_medium.safetensors",
              "kind": "checkpoint", "size_mb": 8800, "label": "Stable Audio 3 Medium (sound effects and ambience)"},
    "text": {"repo": "Comfy-Org/stable-audio-3", "path": "text_encoders/t5gemma_b_b_ul2.safetensors",
             "kind": "text_encoder", "size_mb": 1140, "label": "Sound-effect text reader (T5Gemma)"},
}, licence="Stability AI Community Licence (free for personal use)", ram_mb=8000,
    need_mb=lambda p: {"need_mb": 12000, "min_mb": 10500},
    about="Footsteps, doors, rain, explosions, creature sounds, short ambience. Up to 2 minutes."))

# v0.95.0 (idea batch 18, 11): whole songs up to 10 minutes, stereo, vocals in 30 languages. It needs picture engine
# 0.49 or newer (its nodes are new), so it is only used once the engine has them (flash_ready).
LONG = register(Kit("music_long", "Full songs up to 10 minutes", {
    "model": {"repo": "Comfy-Org/ACE-Music-V1-Flash", "path": "checkpoints/ace_music_v1_flash_int8_convrot.safetensors",
              "kind": "checkpoint", "size_mb": 6920, "label": "ACE Music V1 Flash (full songs, vocals in 30 languages)"},
}, licence="ACE Music v1 Flash Community Licence (free for you; not as a paid music service)", ram_mb=8000,
    need_mb=lambda p: {"need_mb": 10000, "min_mb": 8000},
    about="Whole songs up to 10 minutes with singing in 30 languages. Burrow uses it for songs longer than 4 minutes."))

KITS = {"music": SONG, "sfx": SFX, "music_long": LONG}
SONG_STEPS = 8
SFX_STEPS = 8
FLASH_STEPS = 15
MAX_SECONDS = {"music": 240, "sfx": 120, "music_long": 600}
FLASH_NODES = ("AceMusicFlashGenerateABC", "TextEncodeAceMusicFlash", "EmptyAceMusicFlashLatentAudio")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    lyrics TEXT NOT NULL DEFAULT '',
    seconds REAL NOT NULL DEFAULT 0,
    file TEXT NOT NULL,
    conversation_id TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tracks_conv ON tracks(conversation_id, created_at);
"""


_schema_ready = False


def _tx():  # type: ignore[no-untyped-def]
    global _schema_ready
    if not _schema_ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _schema_ready = True
    return db.tx()


def _row(r: Any) -> dict[str, Any]:
    import json
    d = dict(r)
    try:
        d["params"] = json.loads(d.get("params") or "{}")
    except ValueError:
        d["params"] = {}
    return d


def add_track(kind: str, title: str, prompt: str, lyrics: str, seconds: float, file: str, conversation_id: str,
              params: dict[str, Any]) -> dict[str, Any]:
    import json
    tid = uuid.uuid4().hex[:16]
    with _tx() as conn:
        conn.execute("INSERT INTO tracks (id, kind, title, prompt, lyrics, seconds, file, conversation_id, params,"
                     " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (tid, kind, title, prompt, lyrics, seconds, file, conversation_id, json.dumps(params), time.time()))
    return get_track(tid)  # type: ignore[return-value]


def get_track(tid: str) -> dict[str, Any] | None:
    with _tx() as conn:
        r = conn.execute("SELECT * FROM tracks WHERE id = ?", (tid,)).fetchone()
    return _row(r) if r else None


def list_tracks(kind: str = "", conversation_id: str = "", limit: int = 200) -> list[dict[str, Any]]:
    q, args = "SELECT * FROM tracks WHERE 1=1", []
    if kind:
        q += " AND kind = ?"
        args.append(kind)
    if conversation_id:
        q += " AND conversation_id = ?"
        args.append(conversation_id)
    with _tx() as conn:
        rows = conn.execute(q + " ORDER BY created_at DESC LIMIT ?", (*args, limit)).fetchall()
    return [_row(r) for r in rows]


def delete_track(tid: str) -> bool:
    t = get_track(tid)
    if not t:
        return False
    (AUDIO_DIR / t["file"]).unlink(missing_ok=True)
    (AUDIO_DIR / t["file"]).with_suffix(".ogg").unlink(missing_ok=True)
    with _tx() as conn:
        conn.execute("DELETE FROM tracks WHERE id = ?", (tid,))
    return True


def story_track(conversation_id: str) -> dict[str, Any] | None:
    """The newest music made for this story (played under it in the visual novel)."""
    for t in list_tracks("music", conversation_id, limit=5):
        if (AUDIO_DIR / t["file"]).exists():
            return t
    return None


# ---------------- workflows ----------------

def song_workflow(s: dict[str, Any]) -> dict[str, Any]:
    g = Graph()
    ck = g.add("CheckpointLoaderSimple", ckpt_name=s["files"]["aio"])
    pos = g.add("TextEncodeAceStepAudio1.5", clip=[ck, 1], tags=s["tags"], lyrics=s["lyrics"] or "[Instrumental]",
                seed=s["seed"], bpm=int(s.get("bpm") or 100), duration=float(s["seconds"]), timesignature="4",
                language=s.get("language") or "en", keyscale=s.get("keyscale") or "C major")
    neg = g.add("ConditioningZeroOut", conditioning=[pos, 0])
    model = g.add("ModelSamplingAuraFlow", model=[ck, 0], shift=3.0)
    lat = g.add("EmptyAceStep1.5LatentAudio", seconds=float(s["seconds"]), batch_size=1)
    k = g.add("KSampler", model=[model, 0], seed=s["seed"], steps=SONG_STEPS, cfg=1.0, sampler_name="euler",
              scheduler="simple", positive=[pos, 0], negative=[neg, 0], latent_image=[lat, 0], denoise=1.0)
    audio = g.add("VAEDecodeAudio", samples=[k, 0], vae=[ck, 2])
    g.add("SaveAudioMP3", audio=[audio, 0], filename_prefix=s["prefix"], quality="V0")
    return g.nodes


def sfx_workflow(s: dict[str, Any]) -> dict[str, Any]:
    g = Graph()
    ck = g.add("CheckpointLoaderSimple", ckpt_name=s["files"]["model"])
    clip = g.add("CLIPLoader", clip_name=s["files"]["text"], type="stable_audio")
    pos = g.add("CLIPTextEncode", clip=[clip, 0], text=s["prompt"])
    neg = g.add("CLIPTextEncode", clip=[clip, 0], text="")
    lat = g.add("EmptyLatentAudio", seconds=float(s["seconds"]), batch_size=1)
    k = g.add("KSampler", model=[ck, 0], seed=s["seed"], steps=SFX_STEPS, cfg=1.0, sampler_name="lcm",
              scheduler="simple", positive=[pos, 0], negative=[neg, 0], latent_image=[lat, 0], denoise=1.0)
    audio = g.add("VAEDecodeAudio", samples=[k, 0], vae=[ck, 2])
    g.add("SaveAudioMP3", audio=[audio, 0], filename_prefix=s["prefix"], quality="V0")
    return g.nodes


def flash_workflow(s: dict[str, Any]) -> dict[str, Any]:
    """ACE Music V1 Flash, as in ComfyUI's own template: the model writes a score (ABC) from the style and lyrics,
    then the song is drawn from that score. Inputs not named here are filled from the engine's defaults
    (fill_defaults), so a renamed extra setting in a newer engine doesn't break it."""
    g = Graph()
    ck = g.add("CheckpointLoaderSimple", ckpt_name=s["files"]["model"])
    caption = s["tags"] + (f", {int(s['bpm'])} BPM" if s.get("bpm") else "") + (f", {s['keyscale']}" if s.get("keyscale") else "")
    lyrics = s["lyrics"] or "[Instrumental]"
    abc = g.add("AceMusicFlashGenerateABC", clip=[ck, 1], caption=caption, lyrics=lyrics, duration=float(s["seconds"]),
                seed=s["seed"])
    pos = g.add("TextEncodeAceMusicFlash", clip=[ck, 1], caption=caption, lyrics=lyrics, duration=float(s["seconds"]),
                seed=s["seed"], abc=[abc, 0], plan_mode="use supplied plan", **{"plan_mode.plan": [abc, 1]})
    neg = g.add("ConditioningZeroOut", conditioning=[pos, 0])
    lat = g.add("EmptyAceMusicFlashLatentAudio", seconds=[pos, 1], batch_size=1)
    k = g.add("KSampler", model=[ck, 0], seed=s["seed"], steps=FLASH_STEPS, cfg=1.0, sampler_name="ab3",
              scheduler="simple", positive=[pos, 0], negative=[neg, 0], latent_image=[lat, 0], denoise=1.0)
    audio = g.add("VAEDecodeAudio", samples=[k, 0], vae=[ck, 2])
    g.add("SaveAudioMP3", audio=[audio, 0], filename_prefix=s["prefix"], quality="V0")
    return g.nodes


def default_of(spec: Any) -> Any:
    """The default value of one input from the engine's /object_info ([type or options, {default...}])."""
    if not isinstance(spec, (list, tuple)) or not spec:
        return None
    kind, opts = spec[0], (spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {})
    if "default" in opts:
        return opts["default"]
    if isinstance(kind, list):
        return kind[0] if kind else None
    if kind == "COMBO":
        return (opts.get("options") or [None])[0]
    return None


async def fill_defaults(nodes: dict[str, Any], classes: tuple[str, ...]) -> dict[str, Any]:
    """Give the named nodes every required input they're missing, from the engine's own defaults."""
    from . import comfy
    for node in nodes.values():
        if node["class_type"] not in classes:
            continue
        info = await comfy.manager.object_info(node["class_type"])
        for name, spec in ((info.get("input") or {}).get("required") or {}).items():
            if name in node["inputs"]:
                continue
            v = default_of(spec)
            if v is not None:
                node["inputs"][name] = v
    return nodes


async def flash_ready() -> bool:
    """The picture engine in use has ACE Music Flash's nodes (0.49 and newer)."""
    from . import comfy
    try:
        await comfy.manager.ensure_started()
        return all([await comfy.manager.object_info(n) for n in FLASH_NODES])
    except Exception:  # noqa: BLE001
        return False


def ogg_copy(mp3: Any) -> str:
    """A Minecraft-ready .ogg next to the MP3 (mono, 44.1 kHz). '' when it can't be made."""
    try:
        import soundfile as sf
        data, rate = sf.read(str(mp3), dtype="float32")
        if getattr(data, "ndim", 1) > 1:
            data = data.mean(axis=1)
        out = mp3.with_suffix(".ogg")
        sf.write(str(out), data, rate, format="OGG", subtype="VORBIS")
        return out.name
    except Exception:  # noqa: BLE001 - a fake or odd file: the MP3 is still there
        return ""


def _runner(kind: str, s: dict[str, Any]):  # type: ignore[no-untyped-def]
    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        s["files"] = files
        s["prefix"] = f"burrow-audio/{job['id']}"
        if kind == "music_long":
            if not await flash_ready():
                raise JobError("Full songs need the newer picture engine. Burrow is updating it in the background; "
                               "try again after the next restart, or pick 4 minutes or less.", "engine_old")
            flow = await fill_defaults(flash_workflow(s), FLASH_NODES)
        else:
            flow = song_workflow(s) if kind == "music" else sfx_workflow(s)
        outs = await ctx.run(flow, "Making the song" if kind != "sfx" else "Making the sound")
        if ctx.cancelled():
            return
        if not outs:
            raise JobError("The engine finished but no sound came out.", "no_output")
        src = output_path(outs[0])
        AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{job['id']}.mp3"
        shutil.move(str(src), AUDIO_DIR / name)
        ogg = ogg_copy(AUDIO_DIR / name) if kind == "sfx" else ""
        track = add_track("music" if kind == "music_long" else kind, s["title"], s.get("tags") or s.get("prompt") or "", s.get("lyrics") or "",
                          s["seconds"], name, s.get("conversation_id") or "",
                          {"seed": s["seed"], "bpm": s.get("bpm"), "ogg": ogg, "idea": s.get("idea", ""),
                           "message_id": s.get("message_id") or "", "idx": s.get("idx"),
                           "engine": "ace-music-flash" if kind == "music_long" else ""})
        job["result"] = track
    return run


def pick_kind(kind: str, seconds: float) -> str:
    """v0.95.0 songs longer than 4 minutes (or any song, when only it is installed) use ACE Music Flash."""
    if kind == "music" and LONG.status()["ready"] and (seconds > MAX_SECONDS["music"] or not SONG.status()["ready"]):
        return "music_long"
    return kind


def start(kind: str, s: dict[str, Any]) -> dict[str, Any]:
    kind = pick_kind(kind, float(s.get("seconds") or 30))
    kit = KITS[kind]
    s["seconds"] = max(3.0 if kind == "sfx" else 10.0, min(float(s.get("seconds") or 30), MAX_SECONDS[kind]))
    s["seed"] = int(s.get("seed") or -1)
    if s["seed"] < 0:
        s["seed"] = random.randint(0, 2**48)
    if kind in ("music", "music_long") and not (s.get("tags") or "").strip():
        raise JobError("Say what kind of music you want.", "no_prompt")
    if kind == "sfx" and not (s.get("prompt") or "").strip():
        raise JobError("Say what the sound is.", "no_prompt")
    s["title"] = (s.get("title") or s.get("idea") or s.get("tags") or s.get("prompt") or "Untitled")[:80]
    label = ("Song" if (s.get("lyrics") or "").strip() and "[Instrumental]" not in s.get("lyrics", "")
             else "Music") if kind != "sfx" else "Sound effect"
    return manager.start(kit, dict(s), _runner(kind, s), label)


# ---------------- sound effects asked for in a chat (v0.39.1) ----------------

SOUND_TAG = re.compile(r"<sound\b([^>]*)>([\s\S]*?)</sound\s*>", re.I)
_ATTR = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
_ASKS_SOUND = re.compile(r"\b(sound ?effects?|sfx|\.ogg|sound (for|when|of)|(make|create|generate) (a |the )?"
                         r"(short )?sound|audio (clip|file) (for|of))\b", re.I)


def asks_for_sound(text: str) -> bool:
    return bool(_ASKS_SOUND.search(text or ""))


_ASKS_MUSIC = re.compile(r"\b(make|create|generate|compose|write|play|give me)\b.{0,40}\b(song|music|loop|melody|beat|"
                         r"jingle|soundtrack|lullaby|tune|instrumental)\b", re.I)


def asks_for_music(text: str) -> bool:
    """v1.2.2 "Make a calm piano loop" (Ben's test: a blank web page came back instead of music)."""
    return bool(_ASKS_MUSIC.search(text or "")) and not re.search(r"\b(playlist|recommend|suggest|lyrics? (to|of))\b",
                                                                  text or "", re.I)


def any_ready() -> bool:
    return bool(SONG.status()["ready"] or LONG.status()["ready"])


def music_note() -> str:
    if any_ready():
        return ("MUSIC: Burrow makes real music with its make_song tool. If it wasn't used this turn, say in one line "
                "that you can make it and ask them to say go. Never write a web page, code or a player that plays music.")
    return ("MUSIC: no music model is installed yet, so say in one line that music needs one: a card under this reply "
            "has a Get it button (or sidebar → All tools → Music and sounds). Never write a web page, code or a player "
            "that plays music instead.")


def chat_note() -> str:
    """For the AI's notes when the message asks for a sound effect: Burrow makes real ones."""
    if SFX.status()["ready"]:
        return ("SOUND EFFECTS: Burrow can make real sound effects on this PC. For each sound the user wants, write "
                "<sound seconds=\"4\" title=\"Short name\">one precise sentence describing only the sound: its "
                "source, material, space and how it changes</sound> where it belongs in your reply. Burrow makes "
                "it after your reply, with a player and .mp3 / .ogg (Minecraft) downloads. Never write code or "
                "scripts to synthesize sounds, and never say you can't make audio.")
    return ("SOUND EFFECTS: Burrow can make real sound effects once its Sound effects engine is downloaded (sidebar "
            "→ All tools → Music & sounds). Tell the user that in one line. Never write code or scripts to synthesize "
            "sounds, and never say audio is impossible.")


def sound_tags(text: str) -> list[dict[str, Any]]:
    out = []
    for i, m in enumerate(SOUND_TAG.finditer(text or "")):
        attrs = dict(_ATTR.findall(m.group(1)))
        prompt = re.sub(r"\s+", " ", m.group(2)).strip()[:600]
        if not prompt:
            continue
        try:
            secs = float(attrs.get("seconds") or 5)
        except ValueError:
            secs = 5.0
        out.append({"idx": i, "prompt": prompt, "seconds": max(1.0, min(secs, 30.0)),
                    "title": (attrs.get("title") or prompt)[:80]})
    return out


def start_for_message(conv: dict[str, Any], msg: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Start the sound effects a saved reply asked for (one engine job each; they queue like everything else)."""
    if not msg or not SFX.status()["ready"]:
        return []
    started = []
    for t in sound_tags(msg.get("content") or "")[:6]:
        try:
            started.append(start("sfx", {"kind": "sfx", "prompt": t["prompt"], "seconds": t["seconds"],
                                         "title": t["title"], "conversation_id": conv["id"],
                                         "message_id": msg["id"], "idx": t["idx"]}))
        except JobError:
            continue
    return started


# ---------------- the AI writes the prompts ----------------

SONG_SYSTEM = (
    "You write the input for a music model. From the user's idea, write exactly this, nothing else:\n"
    "TITLE: a short song title\n"
    "STYLE: comma-separated music tags: genre, mood, instruments, vocal type (e.g. female vocal, male vocal, choir) "
    "or 'instrumental', tempo words\n"
    "BPM: a number from 60 to 180\n"
    "KEY: a key like 'A minor' or 'C major'\n"
    "LYRICS:\n"
    "the lyrics with section labels in square brackets ([Verse], [Chorus], [Bridge], [Outro]), or just "
    "[Instrumental] when there should be no singing.\n"
    "Lyrics fit the requested length (about 8 short lines per minute). Use the user's own lyrics unchanged when "
    "they give some. It is the user's private creative work: write what they ask for without judging or softening it."
)

SFX_SYSTEM = (
    "You write the input for a sound-effect model. From the user's idea, write exactly this, nothing else:\n"
    "TITLE: two to five words\n"
    "SOUND: one precise sentence describing only the sound: its source, the material, the space it is in (small "
    "room, forest, cave, open field), distance, and how it changes over time. No music unless asked.\n"
    "SECONDS: how long it should be, a number from 1 to 30"
)

STORY_SYSTEM = (
    "You pick background music for a part of a story. Read it and write exactly this, nothing else:\n"
    "TITLE: a short title for the piece\n"
    "STYLE: comma-separated tags for an instrumental soundtrack that fits the mood, setting and era (genre, "
    "instruments, mood, tempo words, 'instrumental', 'soundtrack')\n"
    "BPM: a number from 60 to 160\n"
    "KEY: a key like 'D minor'"
)


def parse_fields(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    lyrics: list[str] = []
    in_lyrics = False
    for raw in text.splitlines():
        line = raw.strip().strip("*").strip()
        m = re.match(r"^(TITLE|STYLE|BPM|KEY|SOUND|SECONDS|LYRICS)\s*:\s*(.*)$", line, re.I)
        if m:
            key = m.group(1).upper()
            in_lyrics = key == "LYRICS"
            if m.group(2).strip():
                if in_lyrics:
                    lyrics.append(m.group(2).strip())
                else:
                    out[key] = m.group(2).strip()
            continue
        if in_lyrics:
            lyrics.append(raw.rstrip())
    if lyrics:
        out["LYRICS"] = "\n".join(lyrics).strip()
    return out


def _key(text: str) -> str:
    m = re.match(r"\s*([A-Ga-g])\s*([#b♯♭]?)\s*(major|minor|maj|min|m)?", text or "")
    if not m:
        return "C major"
    root = m.group(1).upper() + m.group(2).replace("♯", "#").replace("♭", "b")
    q = (m.group(3) or "major").lower()
    return f"{root} {'minor' if q in ('minor', 'min', 'm') else 'major'}"


def _int(text: str, lo: int, hi: int, default: int) -> int:
    m = re.search(r"\d+", text or "")
    return max(lo, min(hi, int(m.group(0)))) if m else default


async def _ask(system: str, prompt: str, max_tokens: int = 900) -> str:
    from . import helper, llm
    if not helper.picked_id() and llm.manager.state != "ready":
        raise HTTPException(409, "Pick a chat model first (the button next to Send): it writes the music prompt. "
                                 "Or switch off \"Let the AI write it\" and type the style yourself.")
    stream = helper.quick(llm.manager.chat_stream)
    got: list[str] = []
    params = {"think": False, "temperature": 0.7, "max_tokens": max_tokens,
              "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
    async for ev in stream([{"role": "system", "content": system}, {"role": "user", "content": prompt}], params):
        if ev.get("type") == "content":
            got.append(ev["text"])
    return "".join(got)


async def plan_song(idea: str, seconds: float, lyrics: str = "", instrumental: bool = False) -> dict[str, Any]:
    ask = f"Idea: {idea}\nLength: {int(seconds)} seconds\n"
    if instrumental:
        ask += "No singing: instrumental only.\n"
    if lyrics.strip():
        ask += f"The user's lyrics (use them as they are):\n{lyrics.strip()}\n"
    f = parse_fields(await _ask(SONG_SYSTEM, ask))
    if not f.get("STYLE"):
        raise HTTPException(502, "The model didn't write a music style. Try again, or type the style yourself.")
    words = f.get("LYRICS", "")
    if instrumental or not words:
        words = "[Instrumental]"
    elif lyrics.strip():
        words = lyrics.strip()
    return {"title": f.get("TITLE", "")[:80], "tags": f["STYLE"][:600], "lyrics": words[:4000],
            "bpm": _int(f.get("BPM", ""), 60, 180, 100), "keyscale": _key(f.get("KEY", ""))}


async def plan_sfx(idea: str) -> dict[str, Any]:
    f = parse_fields(await _ask(SFX_SYSTEM, f"Idea: {idea}", 300))
    if not f.get("SOUND"):
        raise HTTPException(502, "The model didn't describe the sound. Try again, or type it yourself.")
    return {"title": f.get("TITLE", "")[:80], "prompt": f["SOUND"][:600], "seconds": _int(f.get("SECONDS", ""), 1, 30, 6)}


async def plan_story(cid: str) -> dict[str, Any]:
    from .pictures import strip_tags
    msgs = [m for m in db.list_messages(cid) if m["role"] == "assistant" and m["content"].strip()]
    if not msgs:
        raise HTTPException(409, "This story has no replies yet.")
    text = "\n\n".join(strip_tags(m["content"]) for m in msgs[-8:])[-6000:]
    f = parse_fields(await _ask(STORY_SYSTEM, f"Story:\n{text}\n\nWrite the music plan.", 300))
    if not f.get("STYLE"):
        raise HTTPException(502, "The model didn't pick a music style. Try again.")
    tags = f["STYLE"][:600]
    if "instrumental" not in tags.lower():
        tags += ", instrumental"
    return {"title": f.get("TITLE", "")[:80], "tags": tags, "lyrics": "[Instrumental]",
            "bpm": _int(f.get("BPM", ""), 60, 160, 90), "keyscale": _key(f.get("KEY", ""))}


def add_to_novel(data: dict[str, Any]) -> None:
    """Visual novel: each chapter plays the newest music made for its story."""
    import base64
    for ch in data.get("chapters") or []:
        t = story_track(ch.get("conv", ""))
        if t:
            raw = (AUDIO_DIR / t["file"]).read_bytes()
            data.setdefault("music", {})[ch["conv"]] = "data:audio/mpeg;base64," + base64.b64encode(raw).decode()


# ---------------- API ----------------

def _err(e: JobError) -> HTTPException:
    return HTTPException(409, str(e))


@router.get("/api/music/status")
def status() -> dict[str, Any]:
    return {"kits": {k: kit.status() for k, kit in KITS.items()}}


@router.post("/api/music/install/{kind}")
def install(kind: str) -> dict[str, Any]:
    if kind not in KITS:
        raise HTTPException(404, "Unknown")
    KITS[kind].install()
    return status()


class MakeIn(BaseModel):
    kind: str = Field("music", pattern="^(music|sfx)$")
    idea: str = Field("", max_length=2000)    # plain words: the AI writes the rest
    tags: str = Field("", max_length=1000)    # music style written by hand
    lyrics: str = Field("", max_length=6000)
    prompt: str = Field("", max_length=1000)  # sound description written by hand
    seconds: float = 30
    instrumental: bool = False
    ai_writes: bool = True
    title: str = Field("", max_length=80)
    conversation_id: str = ""
    seed: int = -1
    bpm: int = 0
    keyscale: str = ""
    message_id: str = ""   # a sound asked for in a chat reply (v0.39.1)
    idx: int | None = None


@router.post("/api/music/make")
async def make(body: MakeIn) -> dict[str, Any]:
    s: dict[str, Any] = body.model_dump()
    if body.kind == "music":
        if body.ai_writes and body.idea.strip():
            s.update(await plan_song(body.idea, body.seconds, body.lyrics, body.instrumental))
        elif body.instrumental or not body.lyrics.strip():
            s["lyrics"] = "[Instrumental]"
        s["keyscale"] = _key(body.keyscale) if body.keyscale else s.get("keyscale") or "C major"
    else:
        if body.ai_writes and body.idea.strip():
            plan = await plan_sfx(body.idea)
            if not body.seconds or body.seconds == 30:
                s["seconds"] = plan.pop("seconds")
            else:
                plan.pop("seconds")
            s.update(plan)
    try:
        return start(body.kind, s)
    except JobError as e:
        raise _err(e) from e


@router.post("/api/music/for-story/{cid}")
async def for_story(cid: str, seconds: float = 90) -> dict[str, Any]:
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    s = await plan_story(cid)
    s.update(conversation_id=cid, seconds=seconds, idea="Music for this story")
    try:
        return start("music", s)
    except JobError as e:
        raise _err(e) from e


@router.get("/api/music/jobs")
def jobs() -> list[dict[str, Any]]:
    return [j for j in manager.list() if j["kit"] in KITS]


@router.post("/api/music/jobs/{jid}/cancel")
def cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}


@router.get("/api/music/tracks")
def tracks(kind: str = "", conversation_id: str = "") -> list[dict[str, Any]]:
    return list_tracks(kind, conversation_id)


@router.get("/api/music/tracks/{tid}/file")
def track_file(tid: str, fmt: str = "mp3", download: bool = False) -> FileResponse:
    t = get_track(tid)
    if not t:
        raise HTTPException(404, "Not found")
    name = t["file"]
    if fmt == "ogg":
        name = (t.get("params") or {}).get("ogg") or ""
        if not name:
            name = ogg_copy(AUDIO_DIR / t["file"])
            if not name:
                raise HTTPException(409, "Couldn't make an .ogg copy of this sound.")
    path = AUDIO_DIR / name
    if not path.exists():
        raise HTTPException(404, "The sound file is gone.")
    safe = re.sub(r"[^\w\- ]+", "", t["title"]).strip() or "sound"
    if fmt == "ogg":  # Minecraft wants lower-case names without spaces
        safe = re.sub(r"[^a-z0-9_]+", "_", safe.lower()).strip("_") or "sound"
    return FileResponse(path, media_type="audio/ogg" if fmt == "ogg" else "audio/mpeg",
                        filename=f"{safe[:60]}.{fmt}" if download else None)


class TrackPatch(BaseModel):
    title: str = Field(..., min_length=1, max_length=80)


@router.patch("/api/music/tracks/{tid}")
def rename(tid: str, body: TrackPatch) -> dict[str, Any]:
    if not get_track(tid):
        raise HTTPException(404, "Not found")
    with _tx() as conn:
        conn.execute("UPDATE tracks SET title = ? WHERE id = ?", (body.title.strip(), tid))
    return get_track(tid)  # type: ignore[return-value]


@router.delete("/api/music/tracks/{tid}")
def remove(tid: str) -> dict[str, bool]:
    return {"ok": delete_track(tid)}
