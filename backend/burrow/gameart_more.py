"""More game art (v0.50): matching texture sets, any picture to a texture, hand edits, and animated textures.

Texture sets: one click draws the whole family of a new material (ore, raw, ingot or gem, block, nugget, tools) with
one seed and the same colour words, then Burrow gives every texture the same small palette, so they look like one
set. "Put the whole set in" names each file the way Minecraft does (ruby_ore, raw_ruby, ruby_ingot, ruby_sword...).

Animated textures: Minecraft animates a texture that is a tall strip of frames with a small .png.mcmeta file next to
it. Burrow makes the frames from a finished texture (a glow that pulses, a shine that sweeps across, a flow that
scrolls like lava or water, or sparkles) on the processor, and puts both files in the mod."""
from __future__ import annotations

import base64
import io
import json
import random
import re
import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import gameart

router = APIRouter()

PARTS: dict[str, dict[str, str]] = {
    # key: (what the model draws, item or block, Minecraft file name pattern)
    "ore": {"draw": "{m} ore, {c} crystals set in grey stone", "kind": "block", "file": "{m}_ore"},
    "deepslate_ore": {"draw": "{m} ore, {c} crystals set in dark deepslate", "kind": "block", "file": "deepslate_{m}_ore"},
    "raw": {"draw": "a rough raw chunk of {m}, {c}", "kind": "item", "file": "raw_{m}"},
    "ingot": {"draw": "a {m} ingot, {c} metal bar", "kind": "item", "file": "{m}_ingot"},
    "gem": {"draw": "a cut {m} gem, {c}, shiny", "kind": "item", "file": "{m}"},
    "nugget": {"draw": "a small {m} nugget, {c}", "kind": "item", "file": "{m}_nugget"},
    "block": {"draw": "a solid block of {m}, {c}, polished", "kind": "block", "file": "{m}_block"},
    "sword": {"draw": "a {m} sword, {c} blade, wooden handle, pointing up and right", "kind": "item", "file": "{m}_sword"},
    "pickaxe": {"draw": "a {m} pickaxe, {c} head, wooden handle", "kind": "item", "file": "{m}_pickaxe"},
    "axe": {"draw": "a {m} axe, {c} head, wooden handle", "kind": "item", "file": "{m}_axe"},
    "shovel": {"draw": "a {m} shovel, {c} head, wooden handle", "kind": "item", "file": "{m}_shovel"},
    "hoe": {"draw": "a {m} hoe, {c} head, wooden handle", "kind": "item", "file": "{m}_hoe"},
    "helmet": {"draw": "a {m} helmet, {c} armor, item icon", "kind": "item", "file": "{m}_helmet"},
    "chestplate": {"draw": "a {m} chestplate, {c} armor, item icon", "kind": "item", "file": "{m}_chestplate"},
    "leggings": {"draw": "{m} leggings, {c} armor, item icon", "kind": "item", "file": "{m}_leggings"},
    "boots": {"draw": "{m} boots, {c} armor, item icon", "kind": "item", "file": "{m}_boots"},
}
DEFAULT_GEM = ["ore", "deepslate_ore", "gem", "block", "sword", "pickaxe", "axe", "shovel", "hoe"]
DEFAULT_METAL = ["ore", "deepslate_ore", "raw", "ingot", "nugget", "block", "sword", "pickaxe", "axe", "shovel", "hoe"]
EFFECTS = {"glow": "Glow that pulses", "shine": "Shine that sweeps across", "flow": "Flows downward (lava, water)",
           "sparkle": "Sparkles"}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", text.lower()).strip("_")[:30] or "material"


def file_name(part: str, material: str) -> str:
    return PARTS[part]["file"].format(m=_slug(material))


# ---------------- texture sets ----------------

class SetIn(BaseModel):
    material: str = Field(min_length=1, max_length=40)  # "ruby", "mythril"
    color: str = Field("", max_length=80)  # "deep red", "pale blue with silver"
    style: str = Field("gem", pattern="^(gem|metal)$")
    parts: list[str] = Field(default_factory=list, max_length=16)
    size: int = Field(16, ge=8, le=64)
    colors: int = Field(16, ge=4, le=64)


@router.post("/api/gameart/set")
async def start_set(body: SetIn) -> dict[str, Any]:
    from . import pictures
    parts = [p for p in body.parts if p in PARTS] or (DEFAULT_GEM if body.style == "gem" else DEFAULT_METAL)
    m = body.material.strip()
    c = body.color.strip() or m
    model = gameart._model(f"{m} pixel art", [])
    seed = random.randint(1, 2**31 - 1)
    jobs = []
    for part in parts:
        spec = PARTS[part]
        p: dict[str, Any] = {"model_id": model["id"],
                             "prompt": f"{spec['draw'].format(m=m, c=c)}, {c} colour scheme, {gameart.TEXTURE_TAGS[spec['kind']]}",
                             "negative": gameart.TEXTURE_NEG, "batch": 1, "seed": seed, "loras": [], "style": None,
                             "character_ids": [], "people": "", "quick": True}
        pictures._size(p, model, "square", False)
        jobs.append(gameart._start_job(p)["id"])
    return gameart._new("set", f"{m} set", {"material": m, "color": c, "style": body.style, "parts": parts,
                                            "size": body.size, "colors": body.colors}, jobs)


def shared_palette(textures: list[Any], colors: int) -> Any:
    """One palette for the whole set, from the opaque pixels of every texture."""
    from PIL import Image
    pixels: list[tuple[int, int, int]] = []
    for t in textures:
        rgba = t.convert("RGBA")
        pixels += [px[:3] for px in rgba.getdata() if px[3] >= 128]
    if not pixels:
        return None
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata(pixels)
    return strip.quantize(colors=max(2, min(colors, 256)), method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)


def to_palette(img: Any, pal: Any) -> Any:
    from PIL import Image
    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    out = rgba.convert("RGB").quantize(palette=pal, dither=Image.Dither.NONE).convert("RGBA")
    out.putalpha(alpha)
    return out


def finish_set(art: dict[str, Any], jobs: list[dict[str, Any] | None]) -> list[str]:
    from PIL import Image
    folder = gameart._folder(art["id"])
    pr = art["params"]
    made: list[tuple[str, Any]] = []
    for part, job in zip(pr["parts"], jobs):
        paths = gameart._image_paths(job or {})
        if not paths:
            continue
        raw = gameart.make_texture(paths[0], PARTS[part]["kind"], pr["size"], pr["colors"])
        made.append((part, Image.open(io.BytesIO(raw))))
        shutil.copyfile(paths[0], folder / f"big{part.replace('_', '')}.png")
    if not made:
        raise RuntimeError("The picture model made nothing.")
    pal = shared_palette([im for _, im in made], pr["colors"])
    files = []
    for part, im in made:
        name = f"{part.replace('_', '')}.png"
        (to_palette(im, pal) if pal is not None else im).save(folder / name)
        files.append(name)
    return files


class SetToProjectIn(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)


@router.post("/api/gameart/{aid}/set-to-project")
def set_to_project(aid: str, body: SetToProjectIn) -> dict[str, Any]:
    """Put every texture of a set into a Code project, each with its Minecraft name."""
    art = gameart.get(aid)
    if art["kind"] != "set" or art["state"] != "done":
        raise HTTPException(409, "That set isn't ready.")
    out = []
    for part in art["params"]["parts"]:
        f = f"{part.replace('_', '')}.png"
        if f not in art["files"]:
            continue
        r = gameart.to_project(aid, gameart.ToProjectIn(project_id=body.project_id, pick=f,
                                                        name=file_name(part, art["params"]["material"])),
                               kind=PARTS[part]["kind"])
        out.append(r["path"])
    return {"paths": out, "count": len(out)}


# ---------------- any picture to a texture ----------------

@router.post("/api/gameart/from-picture")
async def from_picture(request: Request, kind: str = "item", size: int = 16, colors: int = 16,
                       title: str = "My picture") -> dict[str, Any]:
    """A picture you already have (the raw file as the body) → a texture, right away on the processor."""
    import asyncio
    import tempfile
    from PIL import Image
    if kind not in ("item", "block") or not 8 <= size <= 64 or not 4 <= colors <= 64:
        raise HTTPException(400, "Pick item or block, a size of 8 to 64 and 4 to 64 colours.")
    raw = await request.body()
    if not raw or len(raw) > 30 * 1024 * 1024:
        raise HTTPException(400, "Pick a picture (up to 30 MB).")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            src = im.convert("RGBA")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, "That file isn't a picture Burrow can read.") from e
    art = gameart._new("texture", title.strip()[:80] or "My picture", {"kind": kind, "size": size, "colors": colors,
                                                                       "what": title.strip()[:80], "from_picture": True}, [])
    folder = gameart._folder(art["id"])
    folder.mkdir(parents=True, exist_ok=True)
    if kind == "item" and src.getchannel("A").getextrema()[0] < 128:
        data = await asyncio.to_thread(_cutout_texture, src, size, colors)  # already cut out: keep its own edges
    else:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "src.png"
            src.convert("RGB").save(p)
            data = await asyncio.to_thread(gameart.make_texture, p, kind, size, colors)
    (folder / "try1.png").write_bytes(data)
    src.save(folder / "big1.png")
    gameart._update(art["id"], state="done", files=["try1.png"])
    return gameart._out(gameart.get(art["id"]))


def _cutout_texture(src: Any, size: int, colors: int) -> bytes:
    art = gameart.pixelate(gameart._square_on(src), size, colors)
    buf = io.BytesIO()
    art.save(buf, "PNG")
    return buf.getvalue()


# ---------------- hand edits from the pixel editor ----------------

class EditIn(BaseModel):
    png: str = Field(min_length=10, max_length=2_000_000)  # base64 PNG from the editor


@router.post("/api/gameart/{aid}/edit/{name}")
def save_edit(aid: str, name: str, body: EditIn) -> dict[str, Any]:
    """Save the pixel editor's version over the texture (the first original is kept as orig<name>)."""
    from PIL import Image
    art = gameart.get(aid)
    if name not in art["files"] or not name.endswith(".png") or name.startswith("orig") or name.startswith("big"):
        raise HTTPException(404, "Not found")
    try:
        raw = base64.b64decode(body.png.split(",", 1)[-1])
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            img = im.convert("RGBA")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, "That isn't a picture.") from e
    if img.size[0] > 128 or img.size[1] > 128 * 32:
        raise HTTPException(400, "That's too big for a texture.")
    folder = gameart._folder(aid)
    orig = folder / f"orig{name}"
    if not orig.exists():
        shutil.copyfile(folder / name, orig)
    img.save(folder / name)
    return gameart._out(gameart.get(aid))


@router.post("/api/gameart/{aid}/undo-edit/{name}")
def undo_edit(aid: str, name: str) -> dict[str, Any]:
    art = gameart.get(aid)
    folder = gameart._folder(aid)
    orig = folder / f"orig{name}"
    if name not in art["files"] or not orig.exists():
        raise HTTPException(404, "Nothing to undo.")
    shutil.copyfile(orig, folder / name)
    orig.unlink()
    return gameart._out(gameart.get(aid))


# ---------------- animated textures ----------------

def animate(img: Any, effect: str, frames: int) -> list[Any]:
    """Frames of a looping animation made from one texture."""
    from PIL import Image, ImageEnhance
    import math
    base = img.convert("RGBA")
    w, h = base.size
    alpha = base.getchannel("A")
    out = []
    rnd = random.Random(7)
    spots = [(rnd.randrange(w), rnd.randrange(h)) for _ in range(max(3, w * h // 40))]
    for i in range(frames):
        t = i / frames
        if effect == "glow":
            f = 1.0 + 0.45 * (0.5 - 0.5 * math.cos(2 * math.pi * t))
            fr = ImageEnhance.Brightness(base.convert("RGB")).enhance(f).convert("RGBA")
        elif effect == "flow":
            fr = Image.new("RGBA", (w, h))
            dy = round(t * h)
            fr.paste(base, (0, dy))
            fr.paste(base, (0, dy - h))
        elif effect == "shine":
            fr = base.copy()
            px = fr.load()
            pos = -w + t * 3 * w  # a diagonal band moving across
            for y in range(h):
                for x in range(w):
                    d = abs((x + y) - pos)
                    if d < max(2, w / 8):
                        r, g, b, a = px[x, y]
                        k = 1 - d / max(2, w / 8)
                        px[x, y] = (min(255, int(r + (255 - r) * 0.7 * k)), min(255, int(g + (255 - g) * 0.7 * k)),
                                    min(255, int(b + (255 - b) * 0.7 * k)), a)
        else:  # sparkle
            fr = base.copy()
            px = fr.load()
            for n, (x, y) in enumerate(spots):
                phase = (t + n / len(spots)) % 1.0
                if phase < 0.18 and px[x, y][3] >= 128:
                    px[x, y] = (255, 255, 240, 255)
        if effect != "flow":
            fr.putalpha(alpha)
        out.append(fr)
    return out


class AnimIn(BaseModel):
    pick: str = Field("try1.png", max_length=40)
    effect: str = Field("glow", pattern="^(glow|shine|flow|sparkle)$")
    frames: int = Field(8, ge=2, le=32)
    frametime: int = Field(2, ge=1, le=20)  # game ticks per frame (20 ticks = 1 second)


@router.post("/api/gameart/{aid}/animate")
def make_animation(aid: str, body: AnimIn) -> dict[str, Any]:
    """A Minecraft animated texture (a tall strip of frames + .png.mcmeta) from a finished texture."""
    from PIL import Image
    art = gameart.get(aid)
    if art["state"] != "done" or body.pick not in art["files"] or not body.pick.endswith(".png") \
            or body.pick.startswith(("anim", "big", "orig")):
        raise HTTPException(409, "Pick a finished texture first.")
    folder = gameart._folder(aid)
    with Image.open(folder / body.pick) as im:
        im.load()
        frames = animate(im, body.effect, body.frames)
    w, h = frames[0].size
    strip = Image.new("RGBA", (w, h * len(frames)), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        strip.paste(f, (0, i * h))
    stem = body.pick[:-4]
    name = f"anim{re.sub(r'[^a-z0-9]', '', stem)}.png"
    strip.save(folder / name)
    meta = {"animation": {"frametime": body.frametime, "interpolate": body.effect in ("glow",)}}
    (folder / f"{name[:-4]}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    files = [f for f in art["files"] if f not in (name, f"{name[:-4]}.json")] + [name, f"{name[:-4]}.json"]
    params = {**art["params"], "anims": {**(art["params"].get("anims") or {}), name: {
        "effect": body.effect, "frames": body.frames, "frametime": body.frametime, "from": body.pick}}}
    gameart._update(aid, files=files, params=params)
    return gameart._out(gameart.get(aid))
