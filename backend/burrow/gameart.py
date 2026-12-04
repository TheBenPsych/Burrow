"""Game art (v0.43.0): Minecraft textures and game sprite sheets, made with your picture model.

Textures: the picture model draws a few tries of a block or an item (one swap), then Burrow turns each into real
pixel art on the processor: it cuts away a plain background for items, shrinks to 16×16 (or 32×32) and limits the
colours, like a hand-made texture. Pick one and it goes straight into a Code project's textures folder under the
mod's own id (assets/<modid>/textures/block or item), or download the PNG.

Sprite sheets: one picture per pose (idle, walk, jump, attack...) of the same character, all queued together so the
model loads once. A saved character keeps their locked look (and trained look) in every frame, and every frame uses
the same seed. Burrow cuts each frame out, lines them up on the feet, makes them the same size (optionally as pixel
art) and packs them into one sheet PNG with a small JSON file that says where each frame is, like game engines want.
"""
from __future__ import annotations

import io
import json
import random
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

DIR = config.DATA_DIR / "gameart"
SCHEMA = """
CREATE TABLE IF NOT EXISTS game_art (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL DEFAULT '{}',
    jobs TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL DEFAULT 'drawing',
    error TEXT NOT NULL DEFAULT '',
    files TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL
);
"""
_ready = False

TEXTURE_TAGS = {
    "block": "seamless tileable texture, flat square tile seen straight on, pixel art, game block texture, even "
             "lighting, fills the whole picture, no border",
    "item": "single game item icon, pixel art, one object in the middle, flat colours, bold shapes, plain white "
            "background, no shadow",
}
TEXTURE_NEG = "text, watermark, signature, frame, border, perspective, 3d render, isometric, blurry, photo, hands, person"
SPRITE_TAGS = "full body, standing on the ground, whole figure in view, side view, game character sprite, plain white " \
              "background, simple background, no shadow"
SPRITE_NEG = "text, watermark, cropped, out of frame, cut off feet, multiple views, reference sheet, background scenery"
DEFAULT_POSES = ["idle, standing", "walking, left foot forward", "walking, right foot forward", "running",
                 "jumping in the air", "attacking, swinging", "hurt, flinching", "crouching"]
MAX_POSES = 12


def _tx():  # type: ignore[no-untyped-def]
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True
    return db.tx()


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    for k in ("params", "jobs", "files"):
        d[k] = json.loads(d[k] or ("{}" if k == "params" else "[]"))
    return d


def get(aid: str) -> dict[str, Any]:
    with _tx() as conn:
        r = conn.execute("SELECT * FROM game_art WHERE id = ?", (aid,)).fetchone()
    if not r:
        raise HTTPException(404, "Not found")
    return _row(r)


def _update(aid: str, **f: Any) -> None:
    sets = ", ".join(f"{k} = ?" for k in f)
    vals = [json.dumps(v) if k in ("params", "jobs", "files") else v for k, v in f.items()]
    with _tx() as conn:
        conn.execute(f"UPDATE game_art SET {sets} WHERE id = ?", (*vals, aid))


def _folder(aid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{16}", aid):
        raise HTTPException(404, "Not found")
    return DIR / aid


# ---------------- pixel art on the processor ----------------

def clear_background(img: Any, tolerance: int = 42) -> Any:
    """RGBA with the plain background (the colour touching the edges) made see-through."""
    from PIL import Image, ImageChops, ImageDraw
    rgb = img.convert("RGB")
    w, h = rgb.size
    mark = (1, 254, 3)
    filled = rgb.copy()
    for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2)):
        if filled.getpixel(xy) != mark:
            ImageDraw.floodfill(filled, xy, mark, thresh=tolerance)
    diff = ImageChops.difference(filled, Image.new("RGB", (w, h), mark)).convert("L")
    alpha = diff.point(lambda v: 255 if v > 0 else 0)
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def person_cutout(img: Any) -> Any:
    """A sprite frame on a see-through background: the person cutter when it's there, else the plain-colour cut."""
    try:
        from . import cutout
        if cutout.have_model():
            m = cutout.mask(img).point(lambda v: 255 if v > 110 else 0)
            out = img.convert("RGBA")
            out.putalpha(m)
            return out
    except Exception:  # noqa: BLE001 - fall back to the simple cut
        pass
    return clear_background(img)


def pixelate(img: Any, size: int, colors: int = 16, keep_alpha: bool = True) -> Any:
    """Shrink to size×size real pixels (box average, hard alpha) with at most `colors` colours."""
    from PIL import Image
    rgba = img.convert("RGBA")
    small = rgba.resize((size, size), Image.BOX)
    alpha = small.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
    rgb = small.convert("RGB")
    q = rgb.quantize(colors=max(2, min(colors, 256)), method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    out = q.convert("RGBA")
    if keep_alpha:
        out.putalpha(alpha)
    return out


def _square_on(img: Any, pad: float = 0.06) -> Any:
    """Crop to what's not see-through, centred on a transparent square with a little room around it."""
    from PIL import Image
    box = img.getchannel("A").getbbox()
    if not box:
        return img
    part = img.crop(box)
    side = int(max(part.size) * (1 + pad * 2))
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(part, ((side - part.size[0]) // 2, (side - part.size[1]) // 2), part)
    return sq


def make_texture(src: Path, kind: str, size: int, colors: int) -> bytes:
    from PIL import Image
    with Image.open(src) as im:
        im.load()
        if kind == "item":
            art = pixelate(_square_on(clear_background(im)), size, colors)
        else:
            w, h = im.size
            s = min(w, h)
            sq = im.convert("RGB").crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
            art = pixelate(sq, size, colors, keep_alpha=False)
    buf = io.BytesIO()
    art.save(buf, "PNG")
    return buf.getvalue()


def pack_sheet(frames: list[Any], cell: int, pixel: bool, colors: int = 24) -> tuple[Any, list[Any], dict[str, Any]]:
    """Frames cut out → same scale, feet on one line, packed in rows of up to 4. (sheet, cells, frame info)."""
    from PIL import Image
    boxes = [f.getchannel("A").getbbox() or (0, 0, f.size[0], f.size[1]) for f in frames]
    parts = [f.crop(b) for f, b in zip(frames, boxes)]
    tallest = max(p.size[1] for p in parts) or 1
    widest = max(p.size[0] for p in parts) or 1
    room = int(cell * 0.92)
    scale = room / max(tallest, widest)
    cells = []
    for p in parts:
        w, h = max(1, round(p.size[0] * scale)), max(1, round(p.size[1] * scale))
        big = Image.new("RGBA", (cell, cell), (0, 0, 0, 0))
        if pixel:  # draw at 8× then shrink: clean edges
            tile = Image.new("RGBA", (cell * 8, cell * 8), (0, 0, 0, 0))
            pr = p.resize((w * 8, h * 8), Image.LANCZOS)
            tile.paste(pr, ((cell * 8 - w * 8) // 2, cell * 8 - h * 8 - cell * 8 // 25), pr)
            big = pixelate(tile, cell, colors)
        else:
            pr = p.resize((w, h), Image.LANCZOS)
            big.paste(pr, ((cell - w) // 2, cell - h - cell // 25), pr)
        cells.append(big)
    cols = min(4, len(cells))
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGBA", (cols * cell, rows * cell), (0, 0, 0, 0))
    info: dict[str, Any] = {"frame_width": cell, "frame_height": cell, "columns": cols, "rows": rows, "frames": []}
    for i, c in enumerate(cells):
        x, y = (i % cols) * cell, (i // cols) * cell
        sheet.paste(c, (x, y), c)
        info["frames"].append({"index": i, "x": x, "y": y, "w": cell, "h": cell})
    return sheet, cells, info


# ---------------- starting the drawings ----------------

def _model(text: str, char_ids: list[str]) -> dict[str, Any]:
    from . import pictures
    model = pictures.pick_model({}, char_ids, text)
    if not model:
        raise HTTPException(409, "There's no picture model yet. Get one in Models → Image models (or Recommended "
                                 "setups) first.")
    return model


def _start_job(p: dict[str, Any]) -> dict[str, Any]:
    from . import images, upkeep
    try:
        job = images.manager.start(p)
    except images.ImageError as e:
        raise HTTPException(409, str(e)) from e
    upkeep.mark_used(p["model_id"])
    return job


def _new(kind: str, title: str, params: dict[str, Any], jobs: list[str]) -> dict[str, Any]:
    aid = uuid.uuid4().hex[:16]
    with _tx() as conn:
        conn.execute("INSERT INTO game_art (id, kind, title, params, jobs, state, created_at) VALUES (?, ?, ?, ?, ?, "
                     "'drawing', ?)", (aid, kind, title, json.dumps(params), json.dumps(jobs), time.time()))
    return get(aid)


class TextureIn(BaseModel):
    what: str = Field(min_length=1, max_length=300)  # "ruby ore", "a glowing mushroom"
    kind: str = Field("item", pattern="^(block|item)$")
    size: int = Field(16, ge=8, le=64)
    colors: int = Field(16, ge=4, le=64)
    tries: int = Field(4, ge=1, le=4)


@router.post("/api/gameart/texture")
async def start_texture(body: TextureIn) -> dict[str, Any]:
    from . import pictures
    model = _model(body.what, [])
    p: dict[str, Any] = {"model_id": model["id"], "prompt": f"{body.what.strip()}, {TEXTURE_TAGS[body.kind]}",
                         "negative": TEXTURE_NEG, "batch": body.tries, "seed": -1, "loras": [], "style": None,
                         "character_ids": [], "people": "", "quick": True}
    pictures._size(p, model, "square", False)
    job = _start_job(p)
    return _new("texture", body.what.strip()[:80], {"kind": body.kind, "size": body.size, "colors": body.colors,
                                                    "what": body.what.strip()}, [job["id"]])


class SpritesIn(BaseModel):
    character_id: str = Field("", max_length=64)  # a saved character (keeps their look), or
    look: str = Field("", max_length=600)  # words for who it is ("a knight in blue armour with a red cape")
    poses: list[str] = Field(default_factory=list, max_length=MAX_POSES)
    cell: int = Field(64, ge=16, le=512)
    pixel: bool = True
    colors: int = Field(24, ge=4, le=64)


@router.post("/api/gameart/sprites")
async def start_sprites(body: SpritesIn) -> dict[str, Any]:
    from . import cards, pictures
    ch = db.get_character(body.character_id) if body.character_id else None
    if body.character_id and not ch:
        raise HTTPException(404, "Character not found")
    if not ch and not body.look.strip():
        raise HTTPException(400, "Pick a character or say who it is.")
    poses = [re.sub(r"\s+", " ", x).strip()[:120] for x in body.poses if x.strip()][:MAX_POSES] or DEFAULT_POSES[:4]
    char_ids = [ch["id"]] if ch else []
    model = _model(body.look or (ch or {}).get("look", ""), char_ids)
    seed = random.randint(1, 2**31 - 1)
    jobs = []
    for pose in poses:
        p: dict[str, Any] = {"model_id": model["id"], "prompt": f"{body.look.strip() + ', ' if body.look.strip() else ''}"
                             f"{pose}, {SPRITE_TAGS}", "negative": SPRITE_NEG, "batch": 1, "seed": seed, "loras": [],
                             "style": pictures.pick_style(model), "character_ids": char_ids, "people": "",
                             "quick": not ch}  # a saved character gets the face touch-up and look check too
        if ch:
            r = ch.get("look_recipe") or {}
            if r.get("model_id") == model["id"]:
                for k in ("style", "steps", "cfg", "sampler", "scheduler", "clip_skip", "guidance", "shift"):
                    if r.get(k) not in (None, ""):
                        p[k] = r[k]
            p["look_weight"] = pictures.LOOK_WEIGHT
            p = cards.apply_locked_looks(p)
        pictures._size(p, model, "square", False)
        jobs.append(_start_job(p)["id"])
    title = (ch or {}).get("name") or body.look.strip()[:60]
    return _new("sprites", title, {"poses": poses, "cell": body.cell, "pixel": body.pixel, "colors": body.colors,
                                   "character_id": body.character_id}, jobs)


# ---------------- when the drawings are done ----------------

def _image_paths(job: dict[str, Any]) -> list[Path]:
    out = []
    for im in job.get("images") or []:
        row = db.get_image(im["id"]) if im.get("id") else None
        if row and (config.GALLERY_DIR / row["file"]).exists():
            out.append(config.GALLERY_DIR / row["file"])
    return out


def finish(aid: str) -> None:
    """All drawings of this piece are done: make the pixel art / sheet (runs in a worker thread)."""
    from PIL import Image
    from . import images
    art = get(aid)
    jobs = [images.manager.jobs.get(j) for j in art["jobs"]]
    folder = _folder(aid)
    folder.mkdir(parents=True, exist_ok=True)
    pr = art["params"]
    try:
        if art["kind"] == "set":  # v0.50 matching texture sets
            from . import gameart_more
            _update(aid, state="done", files=gameart_more.finish_set(art, jobs), error="")
        elif art["kind"] == "texture":
            files = []
            for n, src in enumerate(_image_paths(jobs[0] or {})):
                (folder / f"try{n + 1}.png").write_bytes(make_texture(src, pr["kind"], pr["size"], pr["colors"]))
                shutil.copyfile(src, folder / f"big{n + 1}.png")
                files.append(f"try{n + 1}.png")
            if not files:
                raise RuntimeError("The picture model made nothing.")
            _update(aid, state="done", files=files, error="")
        else:
            frames, names = [], []
            for j, pose in zip(jobs, pr["poses"]):
                paths = _image_paths(j or {})
                if not paths:
                    continue
                with Image.open(paths[0]) as im:
                    im.load()
                    frames.append(person_cutout(im))
                names.append(pose)
            if not frames:
                raise RuntimeError("The picture model made nothing.")
            sheet, cells, info = pack_sheet(frames, pr["cell"], pr["pixel"], pr["colors"])
            for f, name in zip(info["frames"], names):
                f["name"] = name
            files = ["sheet.png", "sheet.json"]
            sheet.save(folder / "sheet.png")
            for i, c in enumerate(cells):
                c.save(folder / f"frame{i + 1}.png")
                files.append(f"frame{i + 1}.png")
            (folder / "sheet.json").write_text(json.dumps({"image": "sheet.png", **info}, indent=2), encoding="utf-8")
            _update(aid, state="done", files=files, error="")
    except Exception as e:  # noqa: BLE001 - say what went wrong on the card
        _update(aid, state="error", error=f"Couldn't finish it: {e}"[:300])


def on_job_finished(job: dict[str, Any]) -> None:
    from . import images
    with _tx() as conn:
        rows = [_row(r) for r in conn.execute("SELECT * FROM game_art WHERE state = 'drawing' AND jobs LIKE ?",
                                              (f'%{job["id"]}%',))]
    for art in rows:
        states = [(images.manager.jobs.get(j) or {}).get("state") for j in art["jobs"]]
        if any(s in ("queued", "preparing", "running") for s in states):
            continue
        if not any(s == "done" for s in states):
            err = next((images.manager.jobs[j].get("error") for j in art["jobs"] if j in images.manager.jobs
                        and images.manager.jobs[j].get("error")), "") or "Cancelled"
            _update(art["id"], state="error", error=err[:300])
            continue
        _update(art["id"], state="finishing")
        import asyncio
        try:
            config.background(asyncio.to_thread(finish, art["id"]))
        except RuntimeError:  # no running loop (tests calling directly)
            finish(art["id"])


def _register() -> None:
    from . import images
    if on_job_finished not in images.manager.listeners:
        images.manager.listeners.append(on_job_finished)


_register()


# ---------------- API ----------------

def _out(art: dict[str, Any]) -> dict[str, Any]:
    from . import images
    status = ""
    if art["state"] == "drawing":
        live = [images.manager.jobs.get(j) or {} for j in art["jobs"]]
        done = sum(1 for j in live if j.get("state") == "done")
        now = next((j for j in live if j.get("state") in ("preparing", "running")), None)
        status = (now or {}).get("status") or "Waiting…"
        if len(live) > 1:
            status = f"Frame {min(done + 1, len(live))} of {len(live)}: {status}"
    return {**art, "status": status}


@router.get("/api/gameart")
def list_art() -> list[dict[str, Any]]:
    with _tx() as conn:
        rows = [_row(r) for r in conn.execute("SELECT * FROM game_art ORDER BY created_at DESC LIMIT 200")]
    return [_out(r) for r in rows]


@router.get("/api/gameart/{aid}")
def one(aid: str) -> dict[str, Any]:
    return _out(get(aid))


@router.get("/api/gameart/{aid}/file/{name}")
def file(aid: str, name: str, download: bool = False) -> FileResponse:
    if not re.fullmatch(r"[a-z]+\d*\.(png|json)", name):
        raise HTTPException(404, "Not found")
    p = _folder(aid) / name
    if not p.exists():
        raise HTTPException(404, "Not found")
    art = get(aid)
    nice = re.sub(r"[^a-z0-9_]+", "_", art["title"].lower()).strip("_")[:40] or "art"
    return FileResponse(p, filename=f"{nice}_{name}" if download else None,
                        media_type="application/json" if name.endswith(".json") else "image/png")


@router.post("/api/gameart/{aid}/cancel")
def cancel(aid: str) -> dict[str, Any]:
    from . import images
    art = get(aid)
    for j in art["jobs"]:
        images.manager.cancel(j)
    _update(aid, state="error", error="Cancelled")
    return _out(get(aid))


@router.delete("/api/gameart/{aid}")
def delete(aid: str) -> dict[str, bool]:
    get(aid)
    shutil.rmtree(_folder(aid), ignore_errors=True)
    with _tx() as conn:
        conn.execute("DELETE FROM game_art WHERE id = ?", (aid,))
    return {"ok": True}


def mod_id(root: Path) -> str:
    """The mod's id from fabric.mod.json or mods.toml / neoforge.mods.toml; "" when it isn't a mod."""
    fm = root / "src" / "main" / "resources" / "fabric.mod.json"
    if fm.exists():
        try:
            return str(json.loads(fm.read_text(encoding="utf-8")).get("id") or "")
        except (ValueError, OSError):
            pass
    for name in ("neoforge.mods.toml", "mods.toml"):
        t = root / "src" / "main" / "resources" / "META-INF" / name
        if t.exists():
            m = re.search(r'^\s*modId\s*=\s*"([^"]+)"', t.read_text(encoding="utf-8", errors="replace"), re.M)
            if m and "${" not in m.group(1):
                return m.group(1)
            gp = root / "gradle.properties"
            if gp.exists():
                m2 = re.search(r"^\s*mod_id\s*=\s*(\S+)", gp.read_text(encoding="utf-8", errors="replace"), re.M)
                if m2:
                    return m2.group(1)
    return ""


class ToProjectIn(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)
    pick: str = Field("try1.png", max_length=40)
    name: str = Field(min_length=1, max_length=60)  # file name in the mod, like ruby_ore


@router.post("/api/gameart/{aid}/to-project")
def to_project(aid: str, body: ToProjectIn, kind: str = "") -> dict[str, Any]:
    """Put a texture (or a sprite sheet) into a Code project. An animated texture brings its .png.mcmeta."""
    from . import coder
    art = get(aid)
    if art["state"] != "done" or body.pick not in art["files"] or not body.pick.endswith(".png"):
        raise HTTPException(409, "That picture isn't ready.")
    try:
        root = coder.project_root(body.project_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(404, "Project not found") from e
    if not root.is_dir():
        raise HTTPException(404, "Project not found")
    name = re.sub(r"[^a-z0-9_]+", "_", body.name.lower()).strip("_") or "texture"
    mid = mod_id(root)
    if art["kind"] in ("texture", "set"):
        where = kind if kind in ("block", "item") else art["params"].get("kind", "item")
        if not mid:
            rel = f"textures/{name}.png"
        else:
            rel = f"src/main/resources/assets/{mid}/textures/{where}/{name}.png"
    else:
        rel = f"src/main/resources/assets/{mid}/textures/entity/{name}.png" if mid else f"sprites/{name}.png"
    dest = coder.safe_path(root, rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_folder(aid) / body.pick, dest)
    anim_meta = _folder(aid) / f"{body.pick[:-4]}.json"
    if body.pick.startswith("anim") and anim_meta.exists():  # v0.50: Minecraft reads <name>.png.mcmeta
        shutil.copyfile(anim_meta, dest.parent / f"{dest.name}.mcmeta")
    if art["kind"] == "sprites" and (_folder(aid) / "sheet.json").exists():
        shutil.copyfile(_folder(aid) / "sheet.json", dest.with_suffix(".json"))
    try:
        coder.touch_project(body.project_id)
    except Exception:  # noqa: BLE001
        pass
    return {"path": rel, "mod_id": mid}
