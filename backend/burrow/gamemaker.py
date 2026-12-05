"""v0.72.0 Game maker.

Everything here runs one job at a time on the graphics card, through the usual picture and sound engines and their
fit checks. The rest (shapes, effects, packing, loops) runs on the processor.

- Game maker: describe a game. The chat model plans it, Burrow draws the sprites and makes the sounds, then the
  coding helper builds it for the browser or for Godot and checks it runs.
- Mods for other games: items for Stardew Valley (Content Patcher) and Terraria (tModLoader), and texture swaps for
  Skyrim (DDS files).
- Level designer: paint a level on a grid (or describe it) and export it for Tiled, Godot, a browser game or
  Minecraft.
- Card and board games: the chat model writes the cards, Burrow draws the art, and you get printable sheets and
  rules.
- Game UI kit, effects maker, Roblox game maker (never published by Burrow), game music that loops (calm and intense
  layers), voice lines, tilesets with transitions, icon packs and sound packs.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import random
import re
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()


def slug(text: str, fallback: str = "item") -> str:
    return re.sub(r"[^a-z0-9_]+", "_", text.lower()).strip("_")[:40] or fallback


def camel(text: str, fallback: str = "Item") -> str:
    out = "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", text))
    return (out if out[:1].isalpha() else fallback + out)[:40] or fallback


def _zip(files: dict[str, bytes], name: str, ext: str = "zip") -> Response:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    safe = re.sub(r"[^A-Za-z0-9 _.-]", "", name).strip() or "burrow"
    return Response(b.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{safe}.{ext}"'})


def _png(im: Any) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _gif(frames: list[Any], ms: int = 60) -> bytes:
    b = io.BytesIO()
    fr = [f.convert("RGBA") for f in frames]
    fr[0].save(b, "GIF", save_all=True, append_images=fr[1:], duration=ms, loop=0, disposal=2)
    return b.getvalue()


async def _ask_json(system: str, user: str, max_tokens: int = 3000) -> Any:
    from .everyday import ask, json_from
    got = json_from(await ask(system, user, None, max_tokens, 0.5))
    if got is None:
        raise HTTPException(502, "The chat model's answer wasn't in the right shape. Try again.")
    return got


def _hex(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)) if re.fullmatch(r"[0-9a-fA-F]{6}", h) else (128, 128, 128)


HEX = r"^#[0-9a-fA-F]{6}$"


# ================================================================================ batches of drawings and sounds

def _batches() -> dict[str, Any]:
    return dict(db.get_setting("game_batches", {}) or {})


def _put(b: dict[str, Any]) -> None:
    allb = _batches()
    allb[b["id"]] = b
    db.set_setting("game_batches", dict(list(allb.items())[-60:]))


def _draw(prompt: str, tags: str, negative: str, seed: int, model: dict[str, Any], shape: str = "square") -> str:
    from . import gameart, pictures
    p: dict[str, Any] = {"model_id": model["id"], "prompt": f"{prompt}, {tags}" if tags else prompt, "negative": negative,
                         "batch": 1, "seed": seed, "loras": [], "style": None, "character_ids": [], "people": "", "quick": True}
    pictures._size(p, model, shape, False)
    return gameart._start_job(p)["id"]


def _sound(prompt: str, seconds: float, title: str) -> str:
    from . import music
    from .engine_jobs import JobError
    try:
        return music.start("sfx", {"prompt": prompt, "seconds": seconds, "title": title})["id"]
    except JobError as e:
        raise HTTPException(409, str(e)) from e


def _song(plan: dict[str, Any], seconds: float) -> str:
    from . import music
    from .engine_jobs import JobError
    try:
        return music.start("music", dict(plan, seconds=seconds))["id"]
    except JobError as e:
        raise HTTPException(409, str(e)) from e


def new_batch(kind: str, title: str, params: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    b = {"id": uuid.uuid4().hex[:10], "kind": kind, "title": title, "params": params, "parts": parts, "at": time.time()}
    _put(b)
    return state(b)


def state(b: dict[str, Any]) -> dict[str, Any]:
    """Look up each part's job: drawings give a gallery picture, sounds give a track."""
    from . import images
    from .engine_jobs import manager
    done = failed = 0
    for p in b["parts"]:
        if p.get("result"):
            done += 1
            continue
        if p["type"] == "image":
            j = images.manager.jobs.get(p["job"])
            if j and j["state"] == "done" and j.get("images"):
                p["result"] = j["images"][0]["id"]
        else:
            j = manager.get(p["job"])
            if j and j["state"] == "done" and j.get("result"):
                p["result"] = j["result"]["id"]
        p["state"] = "done" if p.get("result") else (j["state"] if j else "gone")
        if p.get("result"):
            done += 1
        elif p["state"] in ("error", "failed", "cancelled", "gone"):
            failed += 1
    return b | {"done": done, "failed": failed, "finished": done + failed >= len(b["parts"])}


def get_batch(bid: str) -> dict[str, Any]:
    b = _batches().get(bid)
    if not b:
        raise HTTPException(404, "That set is gone.")
    s = state(b)
    _put({k: v for k, v in s.items() if k not in ("done", "failed", "finished")})
    return s


@router.get("/api/games/batches/{bid}")
def api_batch(bid: str) -> dict[str, Any]:
    return get_batch(bid)


@router.get("/api/games/batches")
def api_batches(kind: str = "") -> list[dict[str, Any]]:
    return [b for b in reversed(list(_batches().values())) if not kind or b["kind"] == kind][:30]


def _image_file(iid: str) -> Path | None:
    im = db.get_image(iid)
    p = config.GALLERY_DIR / im["file"] if im else None
    return p if p and p.exists() else None


def _track_file(tid: str) -> Path | None:
    from . import music
    t = music.get_track(tid)
    p = music.AUDIO_DIR / t["file"] if t else None
    return p if p and p.exists() else None


def _pic(iid: str) -> Any:
    from PIL import Image
    p = _image_file(iid)
    if not p:
        return None
    with Image.open(p) as im:
        im.load()
        return im.convert("RGBA")


def _cut(im: Any) -> Any:
    from . import gameart
    try:
        return gameart.clear_background(im)
    except Exception:  # noqa: BLE001
        return im


# ================================================================================ icon pack

ICON_TAGS = {"pixel": "single game item icon, pixel art, one object in the middle, bold shapes, plain white background",
             "painted": "single game icon, hand painted, one object in the middle, rich colours, soft shading, plain white background",
             "flat": "single flat vector game icon, one object in the middle, simple shapes, thick outline, plain white background"}
ICON_NEG = "text, watermark, letters, frame, border, many objects, busy background, person, hands, blurry"


class IconsIn(BaseModel):
    theme: str = Field(..., min_length=2, max_length=200)
    names: list[str] = Field([], max_length=48)
    count: int = Field(16, ge=1, le=48)
    style: str = Field("painted", pattern=r"^(pixel|painted|flat)$")


@router.post("/api/games/icons")
async def api_icons(body: IconsIn) -> dict[str, Any]:
    from . import gameart
    names = [n.strip() for n in body.names if n.strip()]
    if not names:
        got = await _ask_json("You list game icons. Reply with JSON only: {\"icons\": [short names]}.",
                              f"{body.count} icons for: {body.theme}")
        names = [str(n)[:40] for n in (got.get("icons") if isinstance(got, dict) else got) or []][:body.count]
    if not names:
        raise HTTPException(502, "No icon names came back. Type them yourself.")
    model = gameart._model(body.theme, [])
    seed = random.randint(1, 2**31 - 1)
    parts = [{"name": n, "type": "image", "job": _draw(f"{n}, {body.theme}", ICON_TAGS[body.style], ICON_NEG, seed + i, model)}
             for i, n in enumerate(names)]
    return new_batch("icons", body.theme, body.model_dump(), parts)


def icon_files(b: dict[str, Any]) -> dict[str, bytes]:
    from PIL import Image

    from . import gameart
    style = b["params"].get("style", "painted")
    files: dict[str, bytes] = {}
    cells = []
    for p in b["parts"]:
        im = _pic(p.get("result", "")) if p.get("result") else None
        if im is None:
            continue
        sq = gameart._square_on(_cut(im))
        name = slug(p["name"], "icon")
        for size in (32, 64, 128, 256):
            ic = gameart.pixelate(sq, size, 24) if style == "pixel" else sq.resize((size, size), Image.LANCZOS)
            files[f"icons/{size}/{name}.png"] = _png(ic)
        cells.append((name, sq.resize((128, 128), Image.NEAREST if style == "pixel" else Image.LANCZOS)))
    if not cells:
        raise HTTPException(400, "No icons are finished yet.")
    cols = min(8, len(cells))
    sheet = Image.new("RGBA", (cols * 128, math.ceil(len(cells) / cols) * 128), (0, 0, 0, 0))
    atlas = {}
    for i, (n, c) in enumerate(cells):
        x, y = (i % cols) * 128, (i // cols) * 128
        sheet.paste(c, (x, y), c)
        atlas[n] = {"x": x, "y": y, "w": 128, "h": 128}
    files["sheet.png"] = _png(sheet)
    files["sheet.json"] = json.dumps({"frames": atlas, "meta": {"image": "sheet.png", "size": {"w": sheet.width, "h": sheet.height}}}, indent=2).encode()
    return files


# ================================================================================ tileset

class TilesetIn(BaseModel):
    theme: str = Field("grassy meadow", min_length=2, max_length=200)
    terrains: list[str] = Field(["grass", "dirt path", "water", "stone"], min_length=1, max_length=8)
    size: int = Field(32, ge=16, le=64)
    pixel: bool = True


@router.post("/api/games/tileset")
def api_tileset(body: TilesetIn) -> dict[str, Any]:
    from . import gameart
    model = gameart._model(body.theme, [])
    seed = random.randint(1, 2**31 - 1)
    tags = gameart.TEXTURE_TAGS["block"] + ", top-down view, 2d game ground tile"
    parts = [{"name": t, "type": "image", "job": _draw(f"{t} ground, {body.theme} style", tags, gameart.TEXTURE_NEG, seed, model)}
             for t in body.terrains]
    return new_batch("tileset", body.theme, body.model_dump(), parts)


def _seamless(im: Any, size: int, pixel: bool) -> Any:
    from PIL import Image

    from . import gameart, three
    w, h = im.size
    s = min(w, h)
    sq = im.convert("RGB").crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)).resize((512, 512), Image.LANCZOS)
    try:
        sq = three.seamless(sq)
    except Exception:  # noqa: BLE001
        pass
    return gameart.pixelate(sq, size, 24, keep_alpha=False).convert("RGBA") if pixel else sq.resize((size, size), Image.LANCZOS).convert("RGBA")


def corner_mask(size: int, corners: tuple[int, int, int, int], seed: int = 3) -> np.ndarray:
    """Where the top terrain shows (1) in a tile whose corners (top-left, top-right, bottom-right, bottom-left) are
    top terrain or not: a smooth blend of the corners with a ragged, natural edge."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / max(size - 1, 1)
    tl, tr, br, bl = corners
    v = tl * (1 - xx) * (1 - yy) + tr * xx * (1 - yy) + br * xx * yy + bl * (1 - xx) * yy
    rng = np.random.default_rng(seed)
    noise = rng.random((size // 4 + 2, size // 4 + 2)).astype(np.float32)
    import cv2
    noise = cv2.resize(noise, (size, size), interpolation=cv2.INTER_CUBIC)
    # the same edge pattern on every tile edge, so neighbours line up
    edge = np.minimum.reduce([xx, 1 - xx, yy, 1 - yy])
    v = v + (noise - 0.5) * 0.25 * np.clip(edge * 4, 0, 1)
    return (v > 0.5).astype(np.float32)


def transitions(top: Any, bottom: Any, size: int) -> list[tuple[tuple[int, int, int, int], Any]]:
    """The 16 corner tiles (a Wang corner set) of `top` over `bottom`."""
    from PIL import Image
    a, b = np.asarray(top, np.float32), np.asarray(bottom, np.float32)
    out = []
    for n in range(16):
        c = ((n >> 3) & 1, (n >> 2) & 1, (n >> 1) & 1, n & 1)
        m = corner_mask(size, c)[..., None]
        out.append((c, Image.fromarray((a * m + b * (1 - m)).astype(np.uint8), "RGBA")))
    return out


def tileset_files(b: dict[str, Any]) -> dict[str, bytes]:
    from PIL import Image
    size = int(b["params"].get("size", 32))
    pixel = bool(b["params"].get("pixel", True))
    tiles = []
    for p in b["parts"]:
        im = _pic(p.get("result", "")) if p.get("result") else None
        if im is not None:
            tiles.append((slug(p["name"], "tile"), _seamless(im, size, pixel)))
    if not tiles:
        raise HTTPException(400, "No tiles are finished yet.")
    files: dict[str, bytes] = {}
    rows: list[list[tuple[str, Any]]] = [[(n, t) for n, t in tiles]]
    wang = []
    for (na, ta), (nb, tb) in zip(tiles[1:], tiles[:-1]):
        row = []
        for c, t in transitions(ta, tb, size):
            row.append((f"{na}_over_{nb}_{''.join(map(str, c))}", t))
        rows.append(row)
        wang.append({"top": na, "bottom": nb, "row": len(rows) - 1,
                     "corners": "16 tiles; corner order top-left, top-right, bottom-right, bottom-left; 1 = top terrain"})
    cols = max(len(r) for r in rows)
    sheet = Image.new("RGBA", (cols * size, len(rows) * size), (0, 0, 0, 0))
    names = []
    for y, row in enumerate(rows):
        for x, (n, t) in enumerate(row):
            sheet.paste(t, (x * size, y * size))
            files[f"tiles/{n}.png"] = _png(t)
            names.append({"id": y * cols + x, "name": n})
    files["tileset.png"] = _png(sheet)
    files["tileset.json"] = json.dumps({"tile_size": size, "columns": cols, "tiles": names, "transitions": wang}, indent=2).encode()
    files["tileset.tsx"] = (f'<?xml version="1.0" encoding="UTF-8"?>\n<tileset version="1.10" name="{escape(b["title"])}" '
                            f'tilewidth="{size}" tileheight="{size}" tilecount="{cols * len(rows)}" columns="{cols}">\n'
                            f' <image source="tileset.png" width="{sheet.width}" height="{sheet.height}"/>\n</tileset>\n').encode()
    files["preview.png"] = _png(sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST))
    return files


# ================================================================================ sound pack

class SoundsIn(BaseModel):
    theme: str = Field(..., min_length=2, max_length=200)
    names: list[str] = Field([], max_length=30)
    count: int = Field(10, ge=1, le=30)


@router.post("/api/games/sounds")
async def api_sounds(body: SoundsIn) -> dict[str, Any]:
    want = [n.strip() for n in body.names if n.strip()]
    got = await _ask_json(
        "You plan game sound effects. Reply with JSON only: {\"sounds\": [{\"name\": short file name, \"prompt\": a precise "
        "description for a sound-effect model (what makes the sound, material, space, no music), \"seconds\": 1 to 8}]}.",
        f"Game: {body.theme}\n" + (f"Exactly these sounds: {', '.join(want)}" if want else f"{body.count} sounds the game needs."))
    plan = [s for s in ((got.get("sounds") if isinstance(got, dict) else None) or []) if isinstance(s, dict) and s.get("prompt")]
    if not plan:
        raise HTTPException(502, "The chat model didn't plan any sounds. Try again.")
    parts = [{"name": str(s.get("name") or f"sound {i + 1}")[:40], "type": "sfx",
              "job": _sound(str(s["prompt"])[:900], max(1.0, min(10.0, float(s.get("seconds") or 3))), str(s.get("name") or "sound"))}
             for i, s in enumerate(plan[:30])]
    return new_batch("sounds", body.theme, body.model_dump(), parts)


def _trim(x: np.ndarray, sr: int) -> np.ndarray:
    """Cut silence off both ends (keeps a few milliseconds) and fade the very end."""
    level = np.abs(x).max(axis=0)
    on = np.where(level > 0.01)[0]
    if not len(on):
        return x
    a, b = max(0, on[0] - sr // 200), min(x.shape[1], on[-1] + sr // 20)
    y = x[:, a:b].copy()
    f = min(y.shape[1], sr // 50)
    if f:
        y[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
    return y


def sound_files(b: dict[str, Any]) -> dict[str, bytes]:
    import soundfile as sf

    from . import media
    files: dict[str, bytes] = {}
    for p in b["parts"]:
        src = _track_file(p.get("result", "")) if p.get("result") else None
        if not src:
            continue
        x = media.read_audio(src, 44100)
        if not x.shape[1]:
            continue
        x = _trim(media.loudness(x, -14), 44100)
        n = slug(p["name"], "sound")
        for fmt, ext, sub in (("WAV", "wav", "PCM_16"), ("OGG", "ogg", "VORBIS")):
            buf = io.BytesIO()
            sf.write(buf, np.clip(x, -1, 1).T, 44100, format=fmt, subtype=sub)
            files[f"{ext}/{n}.{ext}"] = buf.getvalue()
    if not files:
        raise HTTPException(400, "No sounds are finished yet.")
    return files


# ================================================================================ looping music

class LoopIn(BaseModel):
    idea: str = Field(..., min_length=3, max_length=600)
    seconds: int = Field(60, ge=20, le=180)
    layers: bool = True  # a calm and an intense version that line up, for music that changes with the action


@router.post("/api/games/music")
async def api_music(body: LoopIn) -> dict[str, Any]:
    from . import music
    plan = await music.plan_song(body.idea + ". Game background music, steady tempo, loopable.", body.seconds, "", True)
    plan["seed"] = random.randint(1, 2**40)
    seconds = body.seconds + 8  # a little extra: the end is folded into the start
    parts = [{"name": "calm" if body.layers else "loop", "type": "music",
              "job": _song(dict(plan, tags=plan["tags"] + (", calm, soft, sparse" if body.layers else ""), title=plan["title"] or "Loop"), seconds)}]
    if body.layers:
        parts.append({"name": "intense", "type": "music",
                      "job": _song(dict(plan, tags=plan["tags"] + ", intense, driving drums, full, energetic", title=(plan["title"] or "Loop") + " (intense)"), seconds)})
    return new_batch("music", body.idea[:80], body.model_dump() | {"bpm": plan["bpm"]}, parts)


def make_loop(x: np.ndarray, sr: int, bpm: float, bars: int = 0, fade_s: float = 0.0) -> np.ndarray:
    """Whole bars only, with the bit after the cut crossfaded into the start, so it repeats without a click or a gap."""
    bar = int(round(4 * 60 / max(bpm, 30) * sr))
    if x.shape[1] < bar * 3:
        bar = max(1, x.shape[1] // 4)
    n = bars or max(1, (x.shape[1] - bar) // bar)
    length = n * bar
    fade = min(int((fade_s or 60 / max(bpm, 30)) * sr), x.shape[1] - length, length // 2)
    y = x[:, :length].copy()
    if fade > 0:
        t = np.linspace(0, 1, fade, dtype=np.float32)
        fin, fout = np.sqrt(t), np.sqrt(1 - t)
        y[:, :fade] = y[:, :fade] * fin + x[:, length:length + fade] * fout
    return y


def music_files(b: dict[str, Any]) -> dict[str, bytes]:
    import soundfile as sf

    from . import media
    bpm = float(b["params"].get("bpm") or 100)
    got = []
    for p in b["parts"]:
        src = _track_file(p.get("result", "")) if p.get("result") else None
        if src:
            got.append((slug(p["name"], "loop"), media.read_audio(src, 44100)))
    if not got:
        raise HTTPException(400, "The music isn't finished yet.")
    bar = int(round(4 * 60 / bpm * 44100))
    bars = max(1, (min(x.shape[1] for _, x in got) - bar) // bar)
    files: dict[str, bytes] = {}
    for n, x in got:
        y = make_loop(media.loudness(x, -16), 44100, bpm, bars)
        for fmt, ext, sub in (("OGG", "ogg", "VORBIS"), ("WAV", "wav", "PCM_16")):
            buf = io.BytesIO()
            sf.write(buf, np.clip(y, -1, 1).T, 44100, format=fmt, subtype=sub)
            files[f"{n}.{ext}"] = buf.getvalue()
    if len(got) > 1:
        files["adaptive.js"] = ADAPTIVE_JS.encode()
        files["adaptive.gd"] = ADAPTIVE_GD.encode()
    files["README.txt"] = (f"Seamless loops: {bars} bars at {bpm:g} BPM. Set them to loop in your engine.\r\n"
                           + ("Both layers are the same length and line up: play them together and fade between them\r\n"
                              "(adaptive.js for browser games, adaptive.gd for Godot).\r\n" if len(got) > 1 else "")).encode()
    return files


ADAPTIVE_JS = """// Play calm and intense together and fade between them (0 = calm, 1 = intense).
const ctx = new AudioContext();
async function load(url) { return ctx.decodeAudioData(await (await fetch(url)).arrayBuffer()); }
export async function startMusic() {
  const [calm, intense] = await Promise.all([load("calm.ogg"), load("intense.ogg")]);
  const gains = [ctx.createGain(), ctx.createGain()];
  const at = ctx.currentTime + 0.1;
  [calm, intense].forEach((buf, i) => {
    const s = ctx.createBufferSource(); s.buffer = buf; s.loop = true;
    s.connect(gains[i]).connect(ctx.destination); s.start(at);
  });
  gains[1].gain.value = 0;
  return (level, seconds = 1.5) => {
    const t = ctx.currentTime;
    gains[0].gain.linearRampToValueAtTime(1 - level, t + seconds);
    gains[1].gain.linearRampToValueAtTime(level, t + seconds);
  };
}
"""

ADAPTIVE_GD = """# Godot 4: add this to a Node, and two AudioStreamPlayer children named Calm and Intense (loop on).
extends Node
var level := 0.0
func _ready():
    $Calm.play(); $Intense.play(); $Intense.volume_db = -80
func set_intensity(to: float, seconds := 1.5):
    var tw = create_tween().set_parallel()
    tw.tween_property($Calm, "volume_db", linear_to_db(max(1.0 - to, 0.001)), seconds)
    tw.tween_property($Intense, "volume_db", linear_to_db(max(to, 0.001)), seconds)
"""


# ================================================================================ voice lines

class Line(BaseModel):
    character: str = Field("Narrator", max_length=40)
    voice: str = Field("af_heart", pattern=r"^[a-z]{2}_[a-z]+$")
    text: str = Field(..., min_length=1, max_length=600)
    speed: float = Field(1.0, ge=0.6, le=1.5)


class LinesIn(BaseModel):
    lines: list[Line] = Field(..., min_length=1, max_length=200)


@router.post("/api/games/voices")
async def api_voices(body: LinesIn) -> Response:
    from . import voice
    files: dict[str, bytes] = {}
    script = []
    import soundfile as sf
    for i, ln in enumerate(body.lines, 1):
        wav = await asyncio.to_thread(voice.synth, voice.speakable(ln.text), ln.voice, ln.speed)
        name = f"{slug(ln.character, 'voice')}/{i:03d}_{slug(' '.join(ln.text.split()[:5]), 'line')}"
        files[f"wav/{name}.wav"] = wav
        x, sr = sf.read(io.BytesIO(wav), dtype="float32")
        buf = io.BytesIO()
        sf.write(buf, x, sr, format="OGG", subtype="VORBIS")
        files[f"ogg/{name}.ogg"] = buf.getvalue()
        script.append({"file": name, "character": ln.character, "text": ln.text})
    files["lines.json"] = json.dumps(script, indent=2, ensure_ascii=False).encode()
    files["lines.csv"] = ("file,character,text\n" + "\n".join(f'{s["file"]},"{s["character"]}","{s["text"].replace(chr(34), chr(39))}"' for s in script)).encode()
    return _zip(files, "voice lines")


class WriteLinesIn(BaseModel):
    about: str = Field(..., min_length=3, max_length=1500)  # the game and its characters
    count: int = Field(20, ge=1, le=80)


@router.post("/api/games/voices/write")
async def api_voices_write(body: WriteLinesIn) -> dict[str, Any]:
    from . import voice
    vs = voice.voices()
    got = await _ask_json(
        "You write short game voice lines (barks, greetings, hurt, victory, shop talk). Reply with JSON only: "
        "{\"lines\": [{\"character\": str, \"text\": str}]}. Under 15 words each.", f"{body.about}\n{body.count} lines.")
    lines = [ln for ln in ((got.get("lines") if isinstance(got, dict) else None) or []) if isinstance(ln, dict) and ln.get("text")]
    chars = list(dict.fromkeys(str(ln.get("character") or "Narrator")[:40] for ln in lines))
    pick = {c: vs[i % len(vs)]["id"] if vs else "af_heart" for i, c in enumerate(chars)}
    return {"lines": [{"character": str(ln.get("character") or "Narrator")[:40], "voice": pick[str(ln.get("character") or "Narrator")[:40]],
                       "text": str(ln["text"])[:600], "speed": 1.0} for ln in lines]}


# ================================================================================ effects

EFFECTS = ["fire", "smoke", "sparkle", "explosion", "magic", "hit", "heal", "lightning", "rain", "snow", "portal", "poison"]


class EffectIn(BaseModel):
    kind: str = Field("fire", max_length=20)
    color: str = Field("", pattern=r"^(|#[0-9a-fA-F]{6})$")
    color2: str = Field("", pattern=r"^(|#[0-9a-fA-F]{6})$")
    frames: int = Field(16, ge=4, le=48)
    size: int = Field(128, ge=32, le=512)
    pixel: bool = False
    seed: int = 7


EFFECT_COLORS = {"fire": ("#ffd24a", "#d4260f"), "smoke": ("#bbbbbb", "#444444"), "sparkle": ("#ffffff", "#ffd700"),
                 "explosion": ("#fff2a0", "#ff4a00"), "magic": ("#e0b0ff", "#6a00ff"), "hit": ("#ffffff", "#ff3030"),
                 "heal": ("#d0ffd0", "#20c050"), "lightning": ("#ffffff", "#60a0ff"), "rain": ("#c8e0ff", "#6090d0"),
                 "snow": ("#ffffff", "#c8d8ff"), "portal": ("#ffb0ff", "#2000a0"), "poison": ("#d0ff80", "#40a000")}


def effect_frames(e: EffectIn) -> list[Any]:
    """A particle effect, drawn frame by frame on the processor: additive glowing dots, or soft puffs for smoke."""
    from PIL import Image, ImageFilter
    if e.kind not in EFFECTS:
        raise HTTPException(400, "Pick an effect from the list.")
    c1, c2 = (np.array(_hex(c or d), np.float32) for c, d in zip((e.color, e.color2), EFFECT_COLORS[e.kind]))
    rng = np.random.default_rng(e.seed)
    S, F = e.size, e.frames
    n = {"rain": 120, "snow": 90, "lightning": 1, "smoke": 40}.get(e.kind, 140)
    t0 = rng.random(n)  # each particle's start, as a share of the loop
    ang = rng.random(n) * 2 * np.pi
    spd = 0.3 + rng.random(n) * 0.7
    x0 = rng.random(n)
    frames = []
    for f in range(F):
        t = f / F
        canvas = np.zeros((S, S, 3), np.float32)
        alpha = np.zeros((S, S), np.float32)
        if e.kind == "lightning":
            r = np.random.default_rng(e.seed + f // 3)
            pts = [(S / 2, 0.0)]
            while pts[-1][1] < S:
                pts.append((pts[-1][0] + r.normal(0, S / 12), pts[-1][1] + S / 10))
            im = Image.new("L", (S, S))
            from PIL import ImageDraw
            ImageDraw.Draw(im).line(pts, fill=255, width=max(2, S // 40))
            a = np.asarray(im.filter(ImageFilter.GaussianBlur(S / 60)), np.float32) / 255 * (1 if f % 3 != 2 else 0.2)
            alpha = np.clip(a * 1.6, 0, 1)
            canvas = c1 * a[..., None] + c2 * (1 - a[..., None])
        else:
            life = (t - t0) % 1.0
            yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
            for i in range(n):
                L = life[i]
                if e.kind in ("fire", "poison", "heal"):
                    px, py = S / 2 + (x0[i] - 0.5) * S * 0.45 * (1 - L), S * 0.9 - L * S * 0.8 * spd[i]
                    rad, a = S * 0.07 * (1 - L) + 1, 1 - L
                elif e.kind == "smoke":
                    px, py = S / 2 + (x0[i] - 0.5) * S * 0.3 + math.sin(L * 6 + i) * S * 0.05, S * 0.9 - L * S * 0.75
                    rad, a = S * (0.05 + 0.15 * L), 0.5 * (1 - L)
                elif e.kind in ("explosion", "hit", "sparkle", "magic"):
                    burst = t if e.kind in ("explosion", "hit") else L
                    reach = {"explosion": 0.45, "hit": 0.3, "sparkle": 0.35, "magic": 0.4}[e.kind]
                    px = S / 2 + math.cos(ang[i]) * burst * S * reach * spd[i]
                    py = S / 2 + math.sin(ang[i]) * burst * S * reach * spd[i] - (L * S * 0.1 if e.kind == "magic" else 0)
                    rad = S * (0.06 if e.kind == "explosion" else 0.025) * (1 - burst * 0.7) + 1
                    a = (1 - burst) ** 1.5 if e.kind in ("explosion", "hit") else math.sin(L * math.pi)
                elif e.kind == "portal":
                    r_ = S * 0.42 * (1 - L)
                    px, py = S / 2 + math.cos(ang[i] + L * 6) * r_, S / 2 + math.sin(ang[i] + L * 6) * r_
                    rad, a = S * 0.02 + 1, math.sin(L * math.pi)
                else:  # rain, snow
                    fall = 1.0 if e.kind == "rain" else 0.35
                    px = (x0[i] * S + (math.sin(L * 8 + i) * S * 0.03 if e.kind == "snow" else -L * S * 0.1)) % S
                    py = ((L * fall * 2 + t0[i]) % 1.0) * S
                    rad, a = (S * 0.008 + 0.7, 0.7) if e.kind == "rain" else (S * 0.015 + 0.8, 0.9)
                d2 = (xx - px) ** 2 + ((yy - py) / (4 if e.kind == "rain" else 1)) ** 2
                blob = np.exp(-d2 / (2 * rad * rad)) * a
                col = c1 * (1 - L) + c2 * L
                canvas += blob[..., None] * col
                alpha += blob
            if e.kind != "smoke":
                canvas = canvas / np.maximum(alpha[..., None], 1e-3) * np.clip(alpha[..., None], 0, 1) + c1 * np.clip(alpha[..., None] - 1, 0, 1) * 0.3
            else:
                canvas = canvas / np.maximum(alpha[..., None], 1e-3)
            alpha = np.clip(alpha, 0, 1)
        rgba = np.dstack([np.clip(canvas, 0, 255), alpha * 255]).astype(np.uint8)
        im = Image.fromarray(rgba, "RGBA")
        if e.pixel:
            small = max(16, S // 4)
            im = im.resize((small, small), Image.BILINEAR).quantize(16, method=Image.Quantize.FASTOCTREE).convert("RGBA").resize((S, S), Image.NEAREST)
        frames.append(im)
    return frames


def _sheet(frames: list[Any]) -> tuple[Any, dict[str, Any]]:
    from PIL import Image
    S = frames[0].width
    cols = min(8, len(frames))
    sheet = Image.new("RGBA", (cols * S, math.ceil(len(frames) / cols) * S), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        sheet.paste(f, ((i % cols) * S, (i // cols) * S))
    return sheet, {"frame_width": S, "frame_height": S, "columns": cols, "frames": len(frames), "fps": 16}


@router.post("/api/games/effect/preview")
def api_effect_preview(body: EffectIn) -> Response:
    small = body.model_copy(update={"size": min(body.size, 128)})
    return Response(_gif(effect_frames(small), 1000 // 16), media_type="image/gif")


@router.post("/api/games/effect")
def api_effect(body: EffectIn) -> Response:
    frames = effect_frames(body)
    sheet, info = _sheet(frames)
    files = {"sheet.png": _png(sheet), "sheet.json": json.dumps(info, indent=2).encode(), "preview.gif": _gif(frames, 1000 // 16)}
    for i, f in enumerate(frames):
        files[f"frames/{body.kind}_{i:02d}.png"] = _png(f)
    return _zip(files, f"{body.kind} effect")


# ================================================================================ game UI kit

class UiIn(BaseModel):
    name: str = Field("My UI", min_length=1, max_length=40)
    style: str = Field("fantasy", pattern=r"^(flat|pixel|fantasy|scifi|cute)$")
    main: str = Field("#8b5a2b", pattern=HEX)
    accent: str = Field("#e8c170", pattern=HEX)
    text: str = Field("#fff6e0", pattern=HEX)
    scale: int = Field(2, ge=1, le=4)


def _shade(c: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(int(max(0, min(255, v * k))) for v in c)  # type: ignore[return-value]


def ui_parts(u: UiIn) -> dict[str, tuple[Any, list[int]]]:
    """Every UI piece as (picture, 9-slice margins [left, top, right, bottom])."""
    from PIL import Image, ImageDraw
    s = u.scale
    main, acc, txt = _hex(u.main), _hex(u.accent), _hex(u.text)
    rad = {"flat": 6, "pixel": 0, "fantasy": 8, "scifi": 2, "cute": 14}[u.style] * s
    border = {"flat": 0, "pixel": 2, "fantasy": 3, "scifi": 2, "cute": 3}[u.style] * s

    def box(w: int, h: int, fill: tuple[int, int, int], edge: tuple[int, int, int], inner: bool = True) -> Any:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), rad, fill=edge + (255,))
        b = max(border, 1)
        d.rounded_rectangle((b, b, w - 1 - b, h - 1 - b), max(rad - b, 0), fill=fill + (255,))
        if inner and u.style in ("fantasy", "cute", "flat"):  # a soft highlight on the top half
            d.rounded_rectangle((b + s, b + s, w - 1 - b - s, h // 2), max(rad - b, 0), fill=_shade(fill, 1.12) + (255,))
        if u.style == "scifi":  # cut corners and a glow line
            c = 6 * s
            for pts in (((0, 0), (c, 0), (0, c)), ((w, 0), (w - c, 0), (w, c)), ((0, h), (c, h), (0, h - c)), ((w, h), (w - c, h), (w, h - c))):
                d.polygon(pts, fill=(0, 0, 0, 0))
            d.line((c, b + s, w - c, b + s), fill=acc + (255,), width=s)
        if u.style == "fantasy":  # little studs in the corners
            for x, y in ((b + 3 * s, b + 3 * s), (w - b - 4 * s, b + 3 * s), (b + 3 * s, h - b - 4 * s), (w - b - 4 * s, h - b - 4 * s)):
                d.ellipse((x - s, y - s, x + s, y + s), fill=acc + (255,))
        return im
    m = max(rad, border) + 4 * s
    sl = [m, m, m, m]
    parts: dict[str, tuple[Any, list[int]]] = {
        "button": (box(96 * s, 32 * s, main, _shade(main, 0.55)), sl),
        "button_hover": (box(96 * s, 32 * s, _shade(main, 1.2), acc), sl),
        "button_pressed": (box(96 * s, 32 * s, _shade(main, 0.8), _shade(main, 0.45), inner=False), sl),
        "button_disabled": (box(96 * s, 32 * s, (110, 110, 110), (70, 70, 70)), sl),
        "panel": (box(128 * s, 96 * s, _shade(main, 0.6), _shade(main, 0.35)), sl),
        "frame": (box(64 * s, 64 * s, (0, 0, 0), acc), sl),
        "tooltip": (box(80 * s, 28 * s, (30, 30, 34), acc, inner=False), sl),
        "tab": (box(64 * s, 24 * s, main, _shade(main, 0.55)), sl),
        "tab_active": (box(64 * s, 24 * s, _shade(main, 1.2), acc), sl),
        "bar_back": (box(96 * s, 12 * s, (30, 30, 34), _shade(main, 0.45), inner=False), [4 * s, 2 * s, 4 * s, 2 * s]),
        "bar_health": (box(96 * s, 12 * s, (210, 50, 50), (120, 20, 20)), [4 * s, 2 * s, 4 * s, 2 * s]),
        "bar_mana": (box(96 * s, 12 * s, (60, 110, 230), (20, 40, 120)), [4 * s, 2 * s, 4 * s, 2 * s]),
        "bar_xp": (box(96 * s, 12 * s, acc, _shade(acc, 0.5)), [4 * s, 2 * s, 4 * s, 2 * s]),
        "slot": (box(24 * s, 24 * s, _shade(main, 0.35), _shade(main, 0.6), inner=False), [6 * s] * 4),
    }
    for on in (False, True):
        im = box(16 * s, 16 * s, _shade(main, 0.4), acc if on else _shade(main, 0.6), inner=False)
        if on:
            d = ImageDraw.Draw(im)
            d.line((4 * s, 8 * s, 7 * s, 11 * s, 12 * s, 4 * s), fill=txt + (255,), width=2 * s)
        parts["checkbox_on" if on else "checkbox_off"] = (im, [0, 0, 0, 0])
    knob = Image.new("RGBA", (14 * s, 14 * s), (0, 0, 0, 0))
    ImageDraw.Draw(knob).ellipse((0, 0, 14 * s - 1, 14 * s - 1), fill=acc + (255,), outline=_shade(acc, 0.5) + (255,), width=s)
    parts["slider_knob"] = (knob, [0, 0, 0, 0])
    cur = Image.new("RGBA", (16 * s, 16 * s), (0, 0, 0, 0))
    ImageDraw.Draw(cur).polygon(((0, 0), (0, 13 * s), (4 * s, 10 * s), (7 * s, 15 * s), (9 * s, 14 * s), (6 * s, 9 * s), (11 * s, 9 * s)),
                                fill=txt + (255,), outline=_shade(main, 0.3) + (255,))
    parts["cursor"] = (cur, [0, 0, 0, 0])
    if u.style == "pixel":
        for k, (im, sl2) in list(parts.items()):
            parts[k] = (im.resize((im.width // s, im.height // s), Image.NEAREST).resize(im.size, Image.NEAREST), sl2)
    return parts


def ui_preview(u: UiIn, parts: dict[str, tuple[Any, list[int]]]) -> Any:
    from PIL import Image, ImageDraw
    s = u.scale
    W, H = 360 * s, 240 * s
    im = Image.new("RGBA", (W, H), (24, 26, 30, 255))
    panel = nine(parts["panel"][0], parts["panel"][1], 300 * s, 200 * s)
    im.paste(panel, (30 * s, 20 * s), panel)
    d = ImageDraw.Draw(im)
    d.text((48 * s, 34 * s), u.name, fill=_hex(u.text) + (255,))
    for i, k in enumerate(("button", "button_hover", "button_pressed")):
        b = parts[k][0]
        im.paste(b, (48 * s + i * 88 * s, 60 * s), b)
    for i, k in enumerate(("bar_health", "bar_mana", "bar_xp")):
        back = nine(parts["bar_back"][0], parts["bar_back"][1], 200 * s, 12 * s)
        im.paste(back, (48 * s, 110 * s + i * 18 * s), back)
        fill = nine(parts[k][0], parts[k][1], int(200 * s * (0.8 - i * 0.2)), 12 * s)
        im.paste(fill, (48 * s, 110 * s + i * 18 * s), fill)
    for i in range(5):
        sl = parts["slot"][0]
        im.paste(sl, (48 * s + i * 28 * s, 170 * s), sl)
    for i, k in enumerate(("checkbox_off", "checkbox_on")):
        c = parts[k][0]
        im.paste(c, (210 * s + i * 22 * s, 174 * s), c)
    return im


def nine(im: Any, m: list[int], w: int, h: int) -> Any:
    """Stretch a 9-slice picture to w×h, keeping the corners."""
    from PIL import Image
    L, T, R, B = m
    if not any(m):
        return im.resize((w, h))
    w, h = max(w, L + R + 1), max(h, T + B + 1)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sw, sh = im.size
    xs, ys = [(0, L, 0, L), (L, sw - R, L, w - R), (sw - R, sw, w - R, w)], [(0, T, 0, T), (T, sh - B, T, h - B), (sh - B, sh, h - B, h)]
    for a, b_, c, d in xs:
        for e, f, g, hh in ys:
            if b_ > a and f > e and d > c and hh > g:
                out.paste(im.crop((a, e, b_, f)).resize((d - c, hh - g)), (c, g))
    return out


@router.post("/api/games/ui/preview")
def api_ui_preview(body: UiIn) -> Response:
    return Response(_png(ui_preview(body, ui_parts(body))), media_type="image/png")


@router.post("/api/games/ui")
def api_ui(body: UiIn) -> Response:
    parts = ui_parts(body)
    files = {f"ui/{k}.png": _png(im) for k, (im, _m) in parts.items()}
    files["nine_slice.json"] = json.dumps({k: {"left": m[0], "top": m[1], "right": m[2], "bottom": m[3]} for k, (_i, m) in parts.items()}, indent=2).encode()
    files["preview.png"] = _png(ui_preview(body, parts))
    files["README.txt"] = (b"nine_slice.json lists how many pixels on each side stay the same size when a piece stretches.\r\n"
                           b"Godot: use a StyleBoxTexture with these margins. Unity: Sprite Editor > Border. Phaser: NineSlice.\r\n")
    return _zip(files, f"{body.name} UI kit")


class DescribeIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=800)


@router.post("/api/games/ui/describe")
async def api_ui_describe(body: DescribeIn) -> dict[str, Any]:
    got = await _ask_json("You design game UI colours. Reply with JSON only: {\"style\": one of flat, pixel, fantasy, scifi, cute, "
                          "\"main\": \"#rrggbb\", \"accent\": \"#rrggbb\", \"text\": \"#rrggbb\"}.", body.text, 300)
    try:
        return UiIn(name=body.text[:40], **{k: got[k] for k in ("style", "main", "accent", "text") if k in got}).model_dump()
    except Exception:  # noqa: BLE001
        raise HTTPException(502, "The chat model's colours weren't usable. Try again.") from None


# ================================================================================ level designer

class Tile(BaseModel):
    name: str = Field(..., min_length=1, max_length=30)
    color: str = Field("#888888", pattern=HEX)
    solid: bool = False
    image_id: str = ""  # a finished tile picture (from a tileset)


class LevelIn(BaseModel):
    name: str = Field("Level 1", min_length=1, max_length=40)
    tiles: list[Tile] = Field(..., min_length=1, max_length=32)
    grid: list[list[int]] = Field(..., min_length=1, max_length=200)
    tile_size: int = Field(32, ge=8, le=128)
    view: str = Field("top", pattern=r"^(top|side)$")  # top-down or side-on (platformer)


class LevelIdeaIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=800)
    tiles: list[Tile] = Field(..., min_length=1, max_length=32)
    width: int = Field(32, ge=8, le=120)
    height: int = Field(18, ge=8, le=80)
    view: str = Field("top", pattern=r"^(top|side)$")


def _check_grid(grid: list[list[int]], n: int) -> list[list[int]]:
    w = max(len(r) for r in grid)
    if w > 200:
        raise HTTPException(400, "Levels can be up to 200 tiles wide.")
    return [[c if isinstance(c, int) and 0 <= c < n else 0 for c in r] + [0] * (w - len(r)) for r in grid]


@router.post("/api/games/level/describe")
async def api_level_describe(body: LevelIdeaIn) -> dict[str, Any]:
    keys = "0123456789abcdefghijklmnopqrstuv"[:len(body.tiles)]
    legend = ", ".join(f"{k} = {t.name}{' (solid)' if t.solid else ''}" for k, t in zip(keys, body.tiles))
    from .everyday import ask
    reply = await ask("You design 2D game levels as a grid of characters. Reply with exactly the grid: "
                      f"{body.height} lines of {body.width} characters, nothing else. Legend: {legend}. "
                      + ("Side view: row 1 is the sky, the bottom row is the ground; leave room to jump." if body.view == "side"
                         else "Top-down view."), body.text, None, 4000, 0.6)
    rows = [ln.strip().strip("`") for ln in reply.splitlines() if ln.strip() and set(ln.strip()) <= set(keys + "`")]
    if len(rows) < body.height // 2:
        raise HTTPException(502, "The chat model didn't draw a usable grid. Try again or describe it differently.")
    grid = [[keys.index(ch) for ch in r[:body.width].ljust(body.width, keys[0])] for r in rows[:body.height]]
    while len(grid) < body.height:
        grid.append([0] * body.width)
    return {"grid": grid}


def level_picture(body: LevelIn) -> Any:
    from PIL import Image
    grid = _check_grid(body.grid, len(body.tiles))
    ts = body.tile_size
    imgs = {}
    for i, t in enumerate(body.tiles):
        pic = _pic(t.image_id) if t.image_id else None
        imgs[i] = pic.resize((ts, ts), Image.NEAREST) if pic is not None else Image.new("RGBA", (ts, ts), _hex(t.color) + (255,))
    out = Image.new("RGBA", (len(grid[0]) * ts, len(grid) * ts))
    for y, row in enumerate(grid):
        for x, c in enumerate(row):
            out.paste(imgs[c], (x * ts, y * ts))
    return out


def level_files(body: LevelIn) -> dict[str, bytes]:
    from . import mc
    grid = _check_grid(body.grid, len(body.tiles))
    h, w = len(grid), len(grid[0])
    ts = body.tile_size
    files: dict[str, bytes] = {}
    files["level.json"] = json.dumps({"name": body.name, "width": w, "height": h, "tile_size": ts, "view": body.view,
                                      "tiles": [t.model_dump(exclude={"image_id"}) for t in body.tiles], "grid": grid}, indent=2).encode()
    files["level.png"] = _png(level_picture(body))
    # Tiled map (one tileset made of the tiles in order)
    from PIL import Image
    pal = Image.new("RGBA", (ts * len(body.tiles), ts))
    for i, t in enumerate(body.tiles):
        pic = _pic(t.image_id) if t.image_id else None
        pal.paste(pic.resize((ts, ts), Image.NEAREST) if pic is not None else Image.new("RGBA", (ts, ts), _hex(t.color) + (255,)), (i * ts, 0))
    files["tiles.png"] = _png(pal)
    files["level.tmj"] = json.dumps({
        "type": "map", "version": "1.10", "orientation": "orthogonal", "renderorder": "right-down", "width": w, "height": h,
        "tilewidth": ts, "tileheight": ts, "infinite": False, "nextlayerid": 2, "nextobjectid": 1,
        "layers": [{"id": 1, "name": "ground", "type": "tilelayer", "width": w, "height": h, "x": 0, "y": 0, "opacity": 1,
                    "visible": True, "data": [c + 1 for row in grid for c in row]}],
        "tilesets": [{"firstgid": 1, "name": "tiles", "image": "tiles.png", "imagewidth": pal.width, "imageheight": ts,
                      "tilewidth": ts, "tileheight": ts, "tilecount": len(body.tiles), "columns": len(body.tiles), "margin": 0, "spacing": 0,
                      "tiles": [{"id": i, "properties": [{"name": "solid", "type": "bool", "value": t.solid},
                                                          {"name": "name", "type": "string", "value": t.name}]} for i, t in enumerate(body.tiles)]}],
    }, indent=2).encode()
    files["level.csv"] = "\n".join(",".join(map(str, r)) for r in grid).encode()
    # a playable browser preview
    files["play.html"] = LEVEL_HTML.replace("__LEVEL__", files["level.json"].decode()).encode()
    # Minecraft: each tile becomes the nearest coloured block; solid tiles are walls 3 high (top view) or blocks (side view)
    cols = np.array([_hex(t.color) for t in body.tiles], np.uint8)
    names = mc.nearest_blocks(cols)
    blocks: dict[tuple[int, int, int], str] = {}
    for y, row in enumerate(grid):
        for x, c in enumerate(row):
            if body.view == "top":
                blocks[(x, 0, y)] = names[c]
                if body.tiles[c].solid:
                    for k in (1, 2):
                        blocks[(x, k, y)] = names[c]
            elif body.tiles[c].solid or c != 0:
                blocks[(x, h - 1 - y, 0)] = names[c]
    files["minecraft data pack.zip"] = _inner_zip(mc.build_pack(body.name, blocks, mc.NEWEST))
    files["README.txt"] = (b"level.tmj opens in Tiled (and imports into Godot with the Tiled importer). level.json and level.csv are\r\n"
                           b"for your own code. play.html walks the level in a browser (arrow keys). The Minecraft data pack builds it\r\n"
                           b"from blocks: see its README.\r\n")
    return files


def _inner_zip(files: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


LEVEL_HTML = """<!doctype html><meta charset="utf-8"><title>Level preview</title>
<style>body{margin:0;background:#111;color:#ccc;font:14px sans-serif}canvas{display:block;margin:auto;image-rendering:pixelated}</style>
<canvas id="c"></canvas><p style="text-align:center">Arrow keys move. Made with Burrow.</p><script>
const L=__LEVEL__,T=24,c=document.getElementById("c"),g=c.getContext("2d");c.width=L.width*T;c.height=L.height*T;
const solid=(x,y)=>{const r=L.grid[Math.floor(y)];if(!r)return true;const t=r[Math.floor(x)];return t===undefined||L.tiles[t].solid};
let p={x:1,y:1,vy:0};for(let y=0;y<L.height;y++)for(let x=0;x<L.width;x++)if(!solid(x,y)){p.x=x+.5;p.y=y+.5;y=L.height;break}
const k={};onkeydown=e=>k[e.key]=1;onkeyup=e=>k[e.key]=0;
function step(){const s=.12;let nx=p.x+((k.ArrowRight?1:0)-(k.ArrowLeft?1:0))*s;if(!solid(nx,p.y))p.x=nx;
if(L.view==="side"){p.vy+=.02;if(k.ArrowUp&&solid(p.x,p.y+.5))p.vy=-.33;let ny=p.y+p.vy;if(solid(p.x,ny+.4)||solid(p.x,ny-.4))p.vy=0;else p.y=ny}
else{let ny=p.y+((k.ArrowDown?1:0)-(k.ArrowUp?1:0))*s;if(!solid(p.x,ny))p.y=ny}
for(let y=0;y<L.height;y++)for(let x=0;x<L.width;x++){g.fillStyle=L.tiles[L.grid[y][x]].color;g.fillRect(x*T,y*T,T,T)}
g.fillStyle="#fff";g.beginPath();g.arc(p.x*T,p.y*T,T*.35,0,7);g.fill();requestAnimationFrame(step)}step();
</script>"""


@router.post("/api/games/level/preview")
def api_level_preview(body: LevelIn) -> Response:
    return Response(_png(level_picture(body)), media_type="image/png")


@router.post("/api/games/level")
def api_level(body: LevelIn) -> Response:
    return _zip(level_files(body), f"{body.name} level")


# ================================================================================ card and board games

class Card(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    cost: str = Field("", max_length=8)
    type: str = Field("", max_length=30)
    text: str = Field("", max_length=300)
    art: str = Field("", max_length=300)  # what the picture shows
    copies: int = Field(1, ge=1, le=20)
    power: str = Field("", max_length=8)


class CardsIn(BaseModel):
    name: str = Field("My card game", min_length=1, max_length=60)
    rules: str = Field("", max_length=8000)
    cards: list[Card] = Field(..., min_length=1, max_length=120)
    style: str = Field("painted fantasy card art", max_length=120)
    frame: str = Field("#3a2a1a", pattern=HEX)
    board: str = Field("", max_length=300)  # a board to draw, for board games


@router.post("/api/games/cards/write")
async def api_cards_write(body: DescribeIn) -> dict[str, Any]:
    got = await _ask_json(
        "You design tabletop card games and board games. Reply with JSON only: {\"name\": str, \"rules\": markdown rules "
        "(setup, turn, winning), \"board\": a description of the board picture or \"\" for card-only games, \"cards\": "
        "[{\"name\": str, \"cost\": short, \"type\": str, \"power\": short or \"\", \"text\": card rules under 30 words, "
        "\"art\": what the card picture shows, \"copies\": int}]}. 10 to 40 different cards, balanced.", body.text, 6000)
    cards = []
    for c in (got.get("cards") if isinstance(got, dict) else None) or []:
        try:
            cards.append(Card(**{k: (str(v) if k != "copies" else int(v)) for k, v in c.items() if k in Card.model_fields}).model_dump())
        except Exception:  # noqa: BLE001
            continue
    if not cards:
        raise HTTPException(502, "The chat model's cards weren't usable. Try again.")
    return {"name": str(got.get("name") or "My card game")[:60], "rules": str(got.get("rules") or "")[:8000],
            "board": str(got.get("board") or "")[:300], "cards": cards}


@router.post("/api/games/cards")
def api_cards(body: CardsIn) -> dict[str, Any]:
    from . import gameart
    model = gameart._model(body.style, [])
    seed = random.randint(1, 2**31 - 1)
    parts = [{"name": c.name, "type": "image", "job": _draw(c.art or c.name, f"{body.style}, illustration, no text, no border",
                                                            "text, letters, words, watermark, border, frame, card", seed + i, model)}
             for i, c in enumerate(body.cards)]
    if body.board:
        parts.append({"name": "__board__", "type": "image", "job": _draw(body.board, f"board game board seen from above, flat, {body.style}, no text",
                                                                          "text, letters, watermark, perspective, hands, people", seed, model)})
    return new_batch("cards", body.name, body.model_dump(), parts)


def _font(size: int) -> Any:
    from PIL import ImageFont
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap(d: Any, text: str, font: Any, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def render_card(c: dict[str, Any], art: Any, frame: tuple[int, int, int]) -> Any:
    """A 63×88 mm card at 300 dpi (744×1039)."""
    from PIL import Image, ImageDraw, ImageOps
    W, H = 744, 1039
    im = Image.new("RGB", (W, H), frame)
    d = ImageDraw.Draw(im)
    light = tuple(min(255, v + 140) for v in frame)
    d.rounded_rectangle((24, 24, W - 25, H - 25), 28, fill=light)
    if art is not None:
        pic = ImageOps.fit(art.convert("RGB"), (W - 96, 520))
        im.paste(pic, (48, 120))
    else:
        d.rectangle((48, 120, W - 48, 640), fill=(200, 200, 200))
    d.rectangle((48, 48, W - 48, 108), fill=frame)
    d.text((64, 56), c["name"], font=_font(42), fill=(255, 255, 255))
    if c.get("cost"):
        d.ellipse((W - 118, 40, W - 40, 118), fill=(250, 220, 90), outline=frame, width=5)
        f = _font(40)
        d.text((W - 79, 79), str(c["cost"]), font=f, fill=(30, 20, 10), anchor="mm")
    d.rectangle((48, 650, W - 48, 700), fill=frame)
    d.text((64, 656), c.get("type", ""), font=_font(32), fill=(255, 255, 255))
    f = _font(30)
    y = 722
    for line in _wrap(d, c.get("text", ""), f, W - 130)[:8]:
        d.text((64, y), line, font=f, fill=(20, 20, 20))
        y += 38
    if c.get("power"):
        d.rounded_rectangle((W - 170, H - 120, W - 48, H - 48), 16, fill=frame)
        d.text((W - 109, H - 84), str(c["power"]), font=_font(40), fill=(255, 255, 255), anchor="mm")
    return im


def card_files(b: dict[str, Any]) -> dict[str, bytes]:
    from PIL import Image
    p = b["params"]
    frame = _hex(p.get("frame", "#3a2a1a"))
    arts = {part["name"]: part.get("result") for part in b["parts"]}
    files: dict[str, bytes] = {}
    faces = []
    for c in p["cards"]:
        art = _pic(arts.get(c["name"]) or "") if arts.get(c["name"]) else None
        face = render_card(c, art, frame)
        files[f"cards/{slug(c['name'], 'card')}.png"] = _png(face)
        faces += [face] * int(c.get("copies", 1))
    back = Image.new("RGB", (744, 1039), frame)
    from PIL import ImageDraw
    dd = ImageDraw.Draw(back)
    dd.rounded_rectangle((40, 40, 703, 998), 30, outline=tuple(min(255, v + 120) for v in frame), width=10)
    dd.text((372, 520), p["name"], font=_font(56), fill=(255, 255, 255), anchor="mm")
    files["cards/_back.png"] = _png(back)
    # A4 print sheets, 3×3 cards at 300 dpi, plus a page of backs
    A4 = (2480, 3508)
    pages = []
    for i in range(0, len(faces), 9):
        pg = Image.new("RGB", A4, "white")
        for k, f in enumerate(faces[i:i + 9]):
            pg.paste(f, (124 + (k % 3) * 744, 196 + (k // 3) * 1039))
        pages.append(pg)
    pb = Image.new("RGB", A4, "white")
    for k in range(9):
        pb.paste(back, (124 + (k % 3) * 744, 196 + (k // 3) * 1039))
    pages.append(pb)
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=300)
    files["print-cards.pdf"] = buf.getvalue()
    if arts.get("__board__"):
        board = _pic(arts["__board__"])
        if board is not None:
            files["board.png"] = _png(board)
    files["rules.md"] = f"# {p['name']}\n\n{p.get('rules', '')}\n".encode()
    files["cards.csv"] = ("name,cost,type,power,copies,text\n" + "\n".join(
        f'"{c["name"]}","{c.get("cost", "")}","{c.get("type", "")}","{c.get("power", "")}",{c.get("copies", 1)},"{c.get("text", "").replace(chr(34), chr(39))}"'
        for c in p["cards"])).encode()
    files["README.txt"] = (b"Print print-cards.pdf at 100% (actual size) on A4. The last page is the backs: print it on the other side\r\n"
                           b"or glue it on. Cards are 63 x 88 mm, the usual card size, so standard sleeves fit.\r\n")
    return files


# ================================================================================ Roblox

class RobloxIn(BaseModel):
    idea: str = Field(..., min_length=3, max_length=1500)
    kind: str = Field("obby", pattern=r"^(obby|arena|custom)$")
    stages: int = Field(12, ge=3, le=60)
    seed: int = 1


def _part(name: str, pos: tuple[float, float, float], size: tuple[float, float, float], color: tuple[int, int, int],
          cls: str = "Part", extra: str = "", ref: str = "") -> str:
    x, y, z = pos
    return (f'<Item class="{cls}" referent="{ref or "RBX" + uuid.uuid4().hex[:12].upper()}"><Properties>'
            f'<string name="Name">{escape(name)}</string><bool name="Anchored">true</bool>'
            f'<CoordinateFrame name="CFrame"><X>{x:.2f}</X><Y>{y:.2f}</Y><Z>{z:.2f}</Z><R00>1</R00><R01>0</R01><R02>0</R02>'
            f'<R10>0</R10><R11>1</R11><R12>0</R12><R20>0</R20><R21>0</R21><R22>1</R22></CoordinateFrame>'
            f'<Vector3 name="size"><X>{size[0]:.2f}</X><Y>{size[1]:.2f}</Y><Z>{size[2]:.2f}</Z></Vector3>'
            f'<Color3uint8 name="Color3uint8">{(color[0] << 16) | (color[1] << 8) | color[2] | 0xFF000000}</Color3uint8>'
            f'{extra}</Properties></Item>')


def obby_parts(stages: int, seed: int) -> tuple[list[str], int]:
    """A course of platforms going up and forward, a checkpoint every few, lava between some, a goal at the end."""
    rng = random.Random(seed)
    out, z, y, x = [], 0.0, 1.0, 0.0
    cp = 0
    for s in range(stages):
        kind = rng.choice(["jump", "jump", "lava", "thin", "steps"])
        for k in range(3):
            z += rng.uniform(9, 13)
            y += rng.uniform(0, 2.5)
            x += rng.uniform(-4, 4)
            size = (2.0, 1.0, 6.0) if kind == "thin" else (6.0, 1.0, 6.0)
            out.append(_part(f"Stage{s + 1}_{k + 1}", (x, y, z), size, (90, 160, 255) if kind != "lava" else (120, 120, 130)))
            if kind == "lava" and k < 2:
                out.append(_part("Lava", (x, y - 3, z + 6), (14, 1, 6), (255, 80, 20)))
        if (s + 1) % 3 == 0:
            cp += 1
            z += 10
            out.append(_part(f"Checkpoint{cp}", (x, y, z), (10, 1, 10), (60, 220, 90), "SpawnLocation",
                             '<bool name="Neutral">true</bool><bool name="AllowTeamChangeOnTouch">false</bool>'))
    out.append(_part("Goal", (x, y, z + 14), (12, 1, 12), (255, 215, 0)))
    return out, cp


OBBY_SCRIPT = """-- Made with Burrow. Lava kills, checkpoints remember where you respawn, the goal shows a message.
local Players = game:GetService("Players")
local saved = {}
for _, p in ipairs(workspace:GetDescendants()) do
  if p:IsA("BasePart") and p.Name == "Lava" then
    p.Touched:Connect(function(hit)
      local h = hit.Parent and hit.Parent:FindFirstChildOfClass("Humanoid")
      if h then h.Health = 0 end
    end)
  elseif p:IsA("SpawnLocation") then
    p.Touched:Connect(function(hit)
      local plr = Players:GetPlayerFromCharacter(hit.Parent)
      if plr then saved[plr] = p; plr.RespawnLocation = p end
    end)
  elseif p.Name == "Goal" then
    p.Touched:Connect(function(hit)
      local plr = Players:GetPlayerFromCharacter(hit.Parent)
      if plr and not plr:GetAttribute("Won") then
        plr:SetAttribute("Won", true)
        local m = Instance.new("Message", workspace); m.Text = plr.Name .. " finished the course!"
        task.delay(4, function() m:Destroy() end)
      end
    end)
  end
end
Players.PlayerRemoving:Connect(function(plr) saved[plr] = nil end)
"""


def _script(name: str, source: str, cls: str = "Script") -> str:
    return (f'<Item class="{cls}" referent="RBX{uuid.uuid4().hex[:12].upper()}"><Properties><string name="Name">{escape(name)}</string>'
            f'<ProtectedString name="Source"><![CDATA[{source.replace("]]>", "]] >")}]]></ProtectedString></Properties></Item>')


def roblox_place(title: str, parts: list[str], scripts: list[tuple[str, str]]) -> bytes:
    base = _part("Baseplate", (0, -5, 0), (512, 10, 512), (100, 160, 90))
    spawn = _part("Start", (0, 1, 0), (12, 1, 12), (230, 230, 230), "SpawnLocation", '<bool name="Neutral">true</bool>')
    ws = "".join([base, spawn] + parts)
    sss = "".join(_script(n, s) for n, s in scripts)
    return (f'<roblox version="4"><Meta name="ExplicitAutoJoints">true</Meta>'
            f'<Item class="Workspace" referent="RBXWS"><Properties><string name="Name">Workspace</string></Properties>{ws}</Item>'
            f'<Item class="ServerScriptService" referent="RBXSSS"><Properties><string name="Name">ServerScriptService</string></Properties>{sss}</Item>'
            f'</roblox>').encode()


@router.post("/api/games/roblox")
async def api_roblox(body: RobloxIn) -> Response:
    parts: list[str] = []
    scripts: list[tuple[str, str]] = []
    if body.kind == "obby":
        parts, _ = obby_parts(body.stages, body.seed)
        scripts.append(("ObbyRules", OBBY_SCRIPT))
    from .everyday import ask
    reply = await ask(
        "You write Roblox server scripts in Luau. Reply with one ```lua code block only. The script runs in "
        "ServerScriptService, builds anything it needs with Instance.new (parts anchored), and uses only Roblox's built-in "
        "services. No HttpService, no loadstring, no require by asset id, no external links.",
        f"Game idea: {body.idea}\n" + ("There is already an obby course with Lava, SpawnLocation checkpoints and a Goal part; "
                                       "add extras that fit (coins, timer, leaderboard)." if body.kind == "obby" else ""), None, 5000, 0.4)
    m = re.search(r"```(?:lua|luau)?\s*\n([\s\S]*?)```", reply)
    code = (m.group(1) if m else "").strip()
    if code and not re.search(r"HttpService|loadstring|require\s*\(\s*\d", code):
        scripts.append(("GameScript", "-- Written by the chat model in Burrow. Check it in Studio before publishing.\n" + code))
    files = {"game.rbxlx": roblox_place(body.idea[:40], parts, scripts),
             "README.txt": (b"1. Open Roblox Studio > File > Open from File, and pick game.rbxlx.\r\n2. Press Play to test.\r\n"
                            b"3. Publishing to Roblox is up to you (File > Publish to Roblox). Burrow never publishes anything.\r\n")}
    for n, s in scripts:
        files[f"scripts/{n}.server.luau"] = s.encode()
    return _zip(files, "roblox game")


# ================================================================================ mods for other games

class OtherItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    description: str = Field("", max_length=200)
    image_id: str
    price: int = Field(100, ge=0, le=100000)
    kind: str = Field("item", pattern=r"^(item|food|weapon)$")
    power: int = Field(10, ge=0, le=1000)  # food: energy; weapon: damage


class OtherModIn(BaseModel):
    game: str = Field("stardew", pattern=r"^(stardew|terraria)$")
    name: str = Field("My mod", min_length=1, max_length=40)
    author: str = Field("Burrow user", max_length=40)
    items: list[OtherItem] = Field(..., min_length=1, max_length=40)


def _icon(iid: str, size: int) -> Any:
    from PIL import Image

    from . import gameart
    p = _image_file(iid)
    if not p:
        raise HTTPException(404, "A picture is gone.")
    return Image.open(io.BytesIO(gameart.make_texture(p, "item", size, 24))).convert("RGBA")


def stardew_mod(body: OtherModIn) -> dict[str, bytes]:
    """A Content Patcher pack for Stardew Valley 1.6: new objects with their own sprites."""
    from PIL import Image
    mid = f"Burrow.{camel(body.name, 'Mod')}"
    folder = f"[CP] {body.name}"
    sheet = Image.new("RGBA", (16 * max(1, len(body.items)), 16), (0, 0, 0, 0))
    entries = {}
    for i, it in enumerate(body.items):
        sheet.paste(_icon(it.image_id, 16), (i * 16, 0))
        key = f"{{{{ModId}}}}_{camel(it.name)}"
        e: dict[str, Any] = {"Name": key, "DisplayName": it.name, "Description": it.description or it.name, "Type": "Basic",
                             "Category": -2 if it.kind == "item" else -7, "Price": it.price, "Texture": "Mods/{{ModId}}/Objects",
                             "SpriteIndex": i}
        if it.kind == "food":
            e.update({"Type": "Cooking", "Edibility": max(1, it.power)})
        entries[key] = e
    content = {"Format": "2.0.0", "Changes": [
        {"Action": "Load", "Target": "Mods/{{ModId}}/Objects", "FromFile": "assets/objects.png"},
        {"Action": "EditData", "Target": "Data/Objects", "Entries": entries}]}
    manifest = {"Name": body.name, "Author": body.author, "Version": "1.0.0", "Description": "Made with Burrow", "UniqueID": mid,
                "UpdateKeys": [], "ContentPackFor": {"UniqueID": "Pathoschild.ContentPatcher"}}
    return {f"{folder}/manifest.json": json.dumps(manifest, indent=2).encode(),
            f"{folder}/content.json": json.dumps(content, indent=2).encode(),
            f"{folder}/assets/objects.png": _png(sheet),
            "README.txt": (b"Needs SMAPI and Content Patcher (both free, on Nexus Mods). Put the [CP] folder in Stardew Valley's Mods\r\n"
                           b"folder. The new items exist in the game; get them with a cheat mod such as CJB Item Spawner, or add them\r\n"
                           b"to a shop with more Content Patcher edits.\r\n")}


def terraria_mod(body: OtherModIn) -> dict[str, bytes]:
    """A tModLoader mod's source: tModLoader builds it (Workshop > Develop Mods > Build)."""
    name = camel(body.name, "Mod")
    files: dict[str, bytes] = {
        f"{name}/build.txt": f"displayName = {body.name}\nauthor = {body.author}\nversion = 1.0\n".encode(),
        f"{name}/description.txt": b"Made with Burrow.",
        f"{name}/{name}.cs": f"using Terraria.ModLoader;\n\nnamespace {name}\n{{\n\tpublic class {name} : Mod\n\t{{\n\t}}\n}}\n".encode(),
        f"{name}/{name}.csproj": (f'<Project Sdk="Microsoft.NET.Sdk">\n  <Import Project="..\\tModLoader.targets" />\n  <PropertyGroup>\n'
                                  f"    <AssemblyName>{name}</AssemblyName>\n    <LangVersion>latest</LangVersion>\n  </PropertyGroup>\n</Project>\n").encode(),
    }
    lang = [f"Mods: {{\n\t{name}: {{\n\t\tItems: {{"]
    for it in body.items:
        cls = camel(it.name)
        files[f"{name}/Content/Items/{cls}.png"] = _png(_icon(it.image_id, 32))
        if it.kind == "weapon":
            defaults = (f"\t\t\tItem.damage = {max(1, it.power)};\n\t\t\tItem.DamageType = DamageClass.Melee;\n\t\t\tItem.width = 32;\n"
                        "\t\t\tItem.height = 32;\n\t\t\tItem.useTime = 20;\n\t\t\tItem.useAnimation = 20;\n"
                        "\t\t\tItem.useStyle = ItemUseStyleID.Swing;\n\t\t\tItem.knockBack = 6;\n\t\t\tItem.autoReuse = true;\n"
                        "\t\t\tItem.UseSound = SoundID.Item1;\n")
        elif it.kind == "food":
            defaults = (f"\t\t\tItem.DefaultToFood(32, 32, BuffID.WellFed, {max(60, it.power * 60)});\n")
        else:
            defaults = "\t\t\tItem.width = 32;\n\t\t\tItem.height = 32;\n\t\t\tItem.maxStack = Item.CommonMaxStack;\n"
        files[f"{name}/Content/Items/{cls}.cs"] = (
            f"using Terraria;\nusing Terraria.ID;\nusing Terraria.ModLoader;\n\nnamespace {name}.Content.Items\n{{\n"
            f"\tpublic class {cls} : ModItem\n\t{{\n\t\tpublic override void SetDefaults()\n\t\t{{\n{defaults}"
            f"\t\t\tItem.value = Item.buyPrice(copper: {it.price});\n\t\t\tItem.rare = ItemRarityID.Blue;\n\t\t}}\n\n"
            f"\t\tpublic override void AddRecipes()\n\t\t{{\n\t\t\tCreateRecipe().AddIngredient(ItemID.DirtBlock, 1).AddTile(TileID.WorkBenches).Register();\n"
            f"\t\t}}\n\t}}\n}}\n").encode()
        tip = (it.description or "").replace('"', "'")
        lang.append(f'\t\t\t{cls}: {{\n\t\t\t\tDisplayName: "{it.name}"\n\t\t\t\tTooltip: "{tip}"\n\t\t\t}}')
    lang.append("\t\t}\n\t}\n}\n")
    files[f"{name}/Localization/en-US_Mods.{name}.hjson"] = "\n".join(lang).encode()
    files["README.txt"] = (f"1. Copy the {name} folder to Documents\\My Games\\Terraria\\tModLoader\\ModSources\\\r\n"
                           f"2. Start tModLoader > Workshop > Develop Mods > Build next to {body.name}.\r\n"
                           f"3. Each item is crafted from 1 dirt block at a workbench, to try it out. Change the recipe in its .cs file.\r\n").encode()
    return files


@router.post("/api/games/othermod")
def api_othermod(body: OtherModIn) -> Response:
    files = stardew_mod(body) if body.game == "stardew" else terraria_mod(body)
    return _zip(files, f"{body.name} {body.game}")


class SkyrimIn(BaseModel):
    name: str = Field("My retexture", min_length=1, max_length=40)
    swaps: list[dict[str, str]] = Field(..., min_length=1, max_length=40)  # {"path": "textures/...dds", "image_id": "..."}
    size: int = Field(1024, ge=256, le=4096)


@router.post("/api/games/skyrim")
def api_skyrim(body: SkyrimIn) -> Response:
    """Texture swaps for Skyrim Special Edition: loose DDS files at the game's own paths, in a zip mod managers install."""
    from PIL import Image
    files: dict[str, bytes] = {}
    for s in body.swaps:
        path = s.get("path", "").replace("\\", "/").strip().lower()
        if not re.fullmatch(r"textures/[a-z0-9_ /.-]+\.dds", path) or ".." in path:
            raise HTTPException(400, f"'{path}' isn't a Skyrim texture path (it starts with textures/ and ends with .dds).")
        p = _image_file(s.get("image_id", ""))
        if not p:
            raise HTTPException(404, "A picture is gone.")
        with Image.open(p) as im:
            pic = im.convert("RGBA").resize((body.size, body.size), Image.LANCZOS)
        b = io.BytesIO()
        pic.save(b, "DDS", pixel_format="DXT5")
        files[path] = b.getvalue()
    files["README.txt"] = (b"Install with Vortex or Mod Organizer 2 (Install from file), or copy the textures folder into Skyrim's Data\r\n"
                           b"folder. Only the colour textures change; the matching _n normal maps stay as they were.\r\n")
    return _zip(files, body.name)


# ================================================================================ game maker

class GameIn(BaseModel):
    idea: str = Field(..., min_length=5, max_length=3000)
    target: str = Field("browser", pattern=r"^(browser|godot)$")
    pixel: bool = True
    sounds: bool = True


@router.post("/api/games/make")
async def api_make_game(body: GameIn) -> dict[str, Any]:
    from . import gameart
    got = await _ask_json(
        "You plan small 2D games that one person can finish. Reply with JSON only: {\"title\": str, \"genre\": str, "
        "\"summary\": two sentences, \"controls\": str, \"rules\": short list of how it plays and how you win or lose, "
        "\"sprites\": [{\"name\": file name, \"draw\": what the picture shows, one thing}], \"sounds\": [{\"name\": file "
        "name, \"prompt\": sound description, \"seconds\": 1 to 4}]}. 3 to 10 sprites (player, enemies, items, background "
        "tile), 3 to 8 sounds.", body.idea, 3000)
    if not isinstance(got, dict) or not got.get("sprites"):
        raise HTTPException(502, "The chat model's plan wasn't usable. Try again.")
    model = gameart._model(body.idea, [])
    seed = random.randint(1, 2**31 - 1)
    tag = gameart.TEXTURE_TAGS["item"] if body.pixel else "single 2d game sprite, clean shapes, plain white background, one object"
    parts = [{"name": str(s.get("name") or f"sprite{i}")[:30], "type": "image",
              "job": _draw(str(s.get("draw") or s.get("name"))[:300] + f", {got.get('genre', '')} game", tag, ICON_NEG, seed, model)}
             for i, s in enumerate(got["sprites"][:10]) if isinstance(s, dict)]
    if body.sounds:
        for s in (got.get("sounds") or [])[:8]:
            if isinstance(s, dict) and s.get("prompt"):
                parts.append({"name": str(s.get("name") or "sound")[:30], "type": "sfx",
                              "job": _sound(str(s["prompt"])[:900], max(0.5, min(5.0, float(s.get("seconds") or 1.5))), str(s.get("name") or "sound"))})
    plan = {k: got.get(k) for k in ("title", "genre", "summary", "controls", "rules")}
    b = new_batch("game", str(got.get("title") or "My game")[:60], body.model_dump() | {"plan": plan}, parts)
    asyncio.create_task(_build_when_ready(b["id"]))
    return b


def game_assets(b: dict[str, Any]) -> dict[str, bytes]:
    from . import gameart
    files: dict[str, bytes] = {}
    pixel = b["params"].get("pixel", True)
    for p in b["parts"]:
        if not p.get("result"):
            continue
        n = slug(p["name"], "asset")
        if p["type"] == "image":
            im = _pic(p["result"])
            if im is not None:
                sq = gameart._square_on(_cut(im))
                files[f"assets/{n}.png"] = _png(gameart.pixelate(sq, 32, 24) if pixel else sq.resize((128, 128)))
        else:
            src = _track_file(p["result"])
            if src:
                import soundfile as sf

                from . import media
                x = _trim(media.loudness(media.read_audio(src, 44100), -14), 44100)
                buf = io.BytesIO()
                sf.write(buf, np.clip(x, -1, 1).T, 44100, format="OGG", subtype="VORBIS")
                files[f"assets/{n}.ogg"] = buf.getvalue()
    return files


def game_brief(b: dict[str, Any], assets: list[str]) -> str:
    p = b["params"]
    plan = p.get("plan") or {}
    if p.get("target") == "godot":
        how = ("Build it as a Godot 4 project (project.godot, scenes as .tscn, GDScript). Use the files in assets/ "
               "(import them as they are). Keep it to a few scenes. Add a README with how to open it in Godot and export it.")
    else:
        how = ("Build it as a browser game: index.html with a <canvas> and plain JavaScript (no build step, no internet "
               "needed). Load the files in assets/. Make it start with a title screen and a 'click to play' (so sound can "
               "start), and show the score. Then open it in the preview, play it, and fix anything that breaks.")
    return (f"Make this game: {b['title']}.\nIdea: {p['idea']}\nGenre: {plan.get('genre', '')}\nSummary: {plan.get('summary', '')}\n"
            f"Controls: {plan.get('controls', '')}\nRules: {plan.get('rules', '')}\n\nThe art and sounds are already made:\n"
            + "\n".join(f"- {a}" for a in assets) + f"\n\n{how}")


async def _build_when_ready(bid: str, wait_s: float = 3.0) -> None:
    """Wait for every drawing and sound, then put them in a new code project and let the coding helper build the game."""
    from . import coder
    for _ in range(int(3 * 3600 / wait_s)):
        b = get_batch(bid)
        if b["finished"]:
            break
        await asyncio.sleep(wait_s)
    else:
        return
    if b.get("project"):
        return
    try:
        meta = coder.new_project(b["title"], "web" if b["params"].get("target") != "godot" else "empty")
        root = coder.project_root(meta["id"])
        assets = game_assets(b)
        for k, v in assets.items():
            (root / k).parent.mkdir(parents=True, exist_ok=True)
            (root / k).write_bytes(v)
        b["project"] = meta["id"]
        t = coder.new_task(meta["id"], f"Build {b['title']}", "build")
        b["task"] = t["id"]
        _put({k: v for k, v in b.items() if k not in ("done", "failed", "finished")})
        while coder.busy():
            await asyncio.sleep(10)
        coder.start(t, game_brief(b, sorted(assets)))
    except Exception as e:  # noqa: BLE001
        b["error"] = f"Couldn't start building: {str(e)[:200]}"
        _put({k: v for k, v in b.items() if k not in ("done", "failed", "finished")})


# ================================================================================ downloads for batches

FILES = {"icons": icon_files, "tileset": tileset_files, "sounds": sound_files, "music": music_files, "cards": card_files,
         "game": game_assets}


@router.get("/api/games/batches/{bid}/zip")
def api_batch_zip(bid: str) -> Response:
    b = get_batch(bid)
    return _zip(FILES[b["kind"]](b), f"{b['title']} {b['kind']}")


@router.get("/api/games/options")
def api_options() -> dict[str, Any]:
    return {"effects": EFFECTS, "effect_colors": EFFECT_COLORS, "icon_styles": list(ICON_TAGS)}
