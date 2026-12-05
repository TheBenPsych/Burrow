"""v0.67.0 Picture and photo studio.

Everything here runs on the processor unless it says it draws (those go through the normal picture queue, with
the usual graphics card checks).

- Photo studio: bring in your own photos and fix them: one-click Auto fix, light, colour, warmth, sharpen, clean up
  grain, black and white, straighten by quarter turns, crop to a shape, and swap, blur or remove the background.
  "Restore an old photo" cleans grain and colour, then can redraw it larger and sharper.
- Photo memories: "on this day" from earlier years, month albums, and a collage maker.
- Batch edits: the same change to many pictures at once (size, shape, format, a name on each, Auto fix,
  background), into the gallery or one ZIP.
- Picture into layers: the person or thing in front on its own layer, and the background with the gap filled in,
  as PNGs and an .ora file (opens with layers in GIMP and Krita).
- Self-sorting library: every picture gets a few words about what's in it (the tagger, on the processor), so the
  library sorts itself into albums and can be searched by what's in the picture.
- Sketch to picture and live draw: draw rough shapes and colours; Burrow draws the picture from them (live draw
  redraws a quick small version each time you pause).
- Mix your own model: blend two picture models of the same kind into a new one (for example 70% of one, 30% of the
  other). Done piece by piece, so it never needs much memory.
- Print-ready designs: posters, photo prints, canvas, t-shirts, stickers and mugs at the right size and sharpness
  (300 dots per inch), with a margin to trim for posters. It tells you when a picture is too small to print sharp.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import struct
import threading
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

MAX_SIDE = 8000


# ---------------------------------------------------------------------------------------------- helpers

def _img(iid: str) -> tuple[dict[str, Any], Any]:
    from PIL import Image, ImageOps
    im = db.get_image(iid)
    if not im or not (config.GALLERY_DIR / im["file"]).exists():
        raise HTTPException(404, "Picture not found.")
    pic = Image.open(config.GALLERY_DIR / im["file"])
    pic = ImageOps.exif_transpose(pic)
    return im, pic


def _save(pic: Any, prompt: str, params: dict[str, Any], fmt: str = "png") -> dict[str, Any]:
    out = io.BytesIO()
    if fmt == "jpg":
        pic.convert("RGB").save(out, "JPEG", quality=93)
    elif fmt == "webp":
        pic.save(out, "WEBP", quality=92)
    else:
        pic.save(out, "PNG")
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.{fmt}"
    (config.GALLERY_DIR / name).write_bytes(out.getvalue())
    return db.add_image(name, pic.width, pic.height, prompt[:4000], params)


def _data(raw: str) -> bytes:
    head, _, b64 = raw.partition(",")
    if not head.startswith("data:image/"):
        raise HTTPException(400, "That isn't a picture.")
    try:
        return base64.b64decode(b64, validate=True)
    except ValueError:
        raise HTTPException(400, "That picture couldn't be read.") from None


def _hex(c: str) -> tuple[int, int, int]:
    c = c.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        raise HTTPException(400, "Pick a colour.")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


# ---------------------------------------------------------------------------------------------- photo fixes

class Ops(BaseModel):
    auto: bool = False
    restore: bool = False
    bright: float = Field(0, ge=-1, le=1)
    contrast: float = Field(0, ge=-1, le=1)
    warmth: float = Field(0, ge=-1, le=1)
    color: float = Field(0, ge=-1, le=1)
    sharpen: float = Field(0, ge=0, le=1)
    denoise: float = Field(0, ge=0, le=1)
    bw: bool = False
    vignette: float = Field(0, ge=0, le=1)
    turn: int = Field(0, ge=0, le=3)  # quarter turns clockwise
    flip: bool = False
    crop: str = Field("", pattern=r"^(|1:1|4:5|3:2|2:3|16:9|9:16|4:3|3:4)$")
    background: str = Field("", max_length=20)  # "" | "remove" | "blur" | "#rrggbb"
    max_side: int = Field(0, ge=0, le=MAX_SIDE)


def apply_ops(pic: Any, o: Ops) -> Any:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    has_alpha = pic.mode in ("RGBA", "LA") or "transparency" in pic.info
    alpha = pic.convert("RGBA").split()[-1] if has_alpha else None
    rgb = pic.convert("RGB")
    if o.denoise or o.restore:
        import cv2
        import numpy as np
        h = 3 + 9 * (o.denoise or 0.6)
        arr = cv2.fastNlMeansDenoisingColored(np.asarray(rgb)[:, :, ::-1].copy(), None, h, h, 7, 21)
        rgb = Image.fromarray(arr[:, :, ::-1])
    if o.auto or o.restore:
        rgb = ImageOps.autocontrast(rgb, cutoff=0.5)
        import numpy as np
        a = np.asarray(rgb, dtype=np.float32)
        means = a.reshape(-1, 3).mean(0)
        gain = means.mean() / np.maximum(means, 1)
        a = np.clip(a * (0.5 + 0.5 * gain), 0, 255)  # half-way grey-world white balance: no strong colour casts
        rgb = Image.fromarray(a.astype("uint8"))
        rgb = ImageEnhance.Color(rgb).enhance(1.08)
        rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))
    if o.bright:
        rgb = ImageEnhance.Brightness(rgb).enhance(1 + o.bright * 0.6)
    if o.contrast:
        rgb = ImageEnhance.Contrast(rgb).enhance(1 + o.contrast * 0.6)
    if o.color:
        rgb = ImageEnhance.Color(rgb).enhance(1 + o.color)
    if o.warmth:
        r, g, b = rgb.split()
        k = o.warmth * 0.12
        r = r.point(lambda v: min(255, int(v * (1 + k))))
        b = b.point(lambda v: min(255, int(v * (1 - k))))
        rgb = Image.merge("RGB", (r, g, b))
    if o.sharpen:
        rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(40 + 160 * o.sharpen), threshold=2))
    if o.bw:
        rgb = ImageOps.grayscale(rgb).convert("RGB")
    if o.vignette:
        mask = Image.new("L", rgb.size, 0)
        from PIL import ImageDraw
        d = ImageDraw.Draw(mask)
        w, h = rgb.size
        d.ellipse((-w * 0.15, -h * 0.15, w * 1.15, h * 1.15), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(max(w, h) * 0.12))
        dark = ImageEnhance.Brightness(rgb).enhance(1 - 0.6 * o.vignette)
        rgb = Image.composite(rgb, dark, mask)
    out = rgb.convert("RGBA") if alpha is not None else rgb
    if alpha is not None:
        out.putalpha(alpha)
    if o.background:
        out = background(out, o.background)
    if o.turn:
        out = out.rotate(-90 * o.turn, expand=True)
    if o.flip:
        out = ImageOps.mirror(out)
    if o.crop:
        a, b = (int(x) for x in o.crop.split(":"))
        w, h = out.size
        if w / h > a / b:
            nw = int(h * a / b)
            out = out.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
        else:
            nh = int(w * b / a)
            out = out.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    if o.max_side and max(out.size) > o.max_side:
        out.thumbnail((o.max_side, o.max_side), Image.LANCZOS)
    return out


def subject_mask(pic: Any) -> Any:
    from . import cutout
    if not cutout.fetch():
        raise HTTPException(503, "Burrow couldn't get the cut-out tool (about 200 MB, once). Check the internet and try again.")
    return cutout.mask(pic)


def background(pic: Any, how: str) -> Any:
    from PIL import Image, ImageFilter
    m = subject_mask(pic)
    rgba = pic.convert("RGBA")
    if how == "remove":
        rgba.putalpha(m)
        return rgba
    if how == "blur":
        back = pic.convert("RGB").filter(ImageFilter.GaussianBlur(max(pic.size) / 60))
    else:
        back = Image.new("RGB", pic.size, _hex(how))
    back = back.convert("RGBA")
    back.paste(rgba, (0, 0), m)
    return back.convert("RGB")


class ImportIn(BaseModel):
    data: str = Field(..., max_length=60_000_000)
    name: str = Field("", max_length=200)


@router.post("/api/studio/import")
def import_photo(body: ImportIn) -> dict[str, Any]:
    """Your own photo into the gallery (kept as it is; edits make new copies)."""
    from PIL import Image, ImageOps
    raw = _data(body.data)
    try:
        pic = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
        taken = _taken(Image.open(io.BytesIO(raw)))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "That picture couldn't be opened.") from None
    if max(pic.size) > MAX_SIDE:
        pic.thumbnail((MAX_SIDE, MAX_SIDE))
    fmt = "png" if pic.mode in ("RGBA", "LA", "P") else "jpg"
    return _save(pic, Path(body.name).stem or "My photo", {"photo": True, "taken": taken}, fmt)


def _taken(pic: Any) -> float | None:
    """When the photo was taken, from the camera's notes (EXIF), if it says."""
    try:
        exif = pic.getexif()
        raw = exif.get(36867) or exif.get_ifd(0x8769).get(36867) or exif.get(306)
        return datetime.strptime(str(raw), "%Y:%m:%d %H:%M:%S").timestamp() if raw else None
    except Exception:  # noqa: BLE001
        return None


@router.post("/api/studio/{iid}/fix")
async def fix(iid: str, o: Ops) -> dict[str, Any]:
    im, pic = _img(iid)
    out = await asyncio.to_thread(apply_ops, pic, o)
    params = {**{k: v for k, v in (im.get("params") or {}).items() if k in ("photo", "taken", "character_ids")},
              "edited_from": iid, "studio": o.model_dump(exclude_defaults=True)}
    fmt = "png" if out.mode == "RGBA" else ("jpg" if im["file"].lower().endswith((".jpg", ".jpeg")) else "png")
    return _save(out, im.get("prompt") or "", params, fmt)


@router.post("/api/studio/{iid}/preview")
async def preview(iid: str, o: Ops) -> Response:
    """A small quick preview of the changes (nothing is saved)."""
    from PIL import Image
    _im, pic = _img(iid)
    small = pic.copy()
    small.thumbnail((900, 900), Image.LANCZOS)
    if o.background:  # the cut-out runs at its own size anyway; a preview doesn't need it twice
        pass
    out = await asyncio.to_thread(apply_ops, small, o)
    buf = io.BytesIO()
    out.save(buf, "PNG" if out.mode == "RGBA" else "JPEG", quality=85)
    return Response(buf.getvalue(), media_type="image/png" if out.mode == "RGBA" else "image/jpeg")


class RedrawIn(BaseModel):
    model_id: str = ""
    prompt: str = Field("", max_length=2000)
    strength: float = Field(0.3, ge=0.1, le=0.9)
    bigger: bool = True


def _default_model() -> str:
    from . import pictures
    ms = pictures.image_models()
    last = pictures._last_image()
    want = ((last or {}).get("params") or {}).get("model_id", "")
    pick = next((m for m in ms if m["id"] == want), None) or (ms[0] if ms else None)
    if not pick:
        raise HTTPException(409, "Get a picture model first (Models → Get image models).")
    return pick["id"]


@router.post("/api/studio/{iid}/redraw")
async def redraw(iid: str, body: RedrawIn) -> dict[str, Any]:
    """Redraw a photo (or any picture) lightly with a picture model: sharper, larger, cleaner. Goes through the
    normal picture queue (graphics card checks included)."""
    from . import images
    from .main import ImageJobIn, start_image_job
    im, pic = _img(iid)
    w, h = pic.size
    f = min(2.0 if body.bigger else 1.0, 2048 / max(w, h))
    if not body.bigger:
        f = min(1.0, 1536 / max(w, h)) if max(w, h) > 1536 else 1.0
    w2, h2 = max(256, round(w * f / 64) * 64), max(256, round(h * f / 64) * 64)
    start = images.from_gallery(im)
    prompt = body.prompt.strip() or "a sharp, clear, detailed photo, natural colours, high quality"
    return await start_image_job(ImageJobIn(model_id=body.model_id or _default_model(), prompt=prompt, width=w2, height=h2,
                                            init_image=start, denoise=body.strength, batch=1,
                                            negative="blurry, noisy, jpeg artifacts, oversaturated, cartoon"))


# ---------------------------------------------------------------------------------------------- batch edits

class BatchIn(BaseModel):
    ids: list[str] = Field(..., min_length=1, max_length=500)
    ops: Ops = Field(default_factory=Ops)
    fmt: str = Field("png", pattern=r"^(png|jpg|webp)$")
    label: str = Field("", max_length=80)  # written in a corner of each picture
    to: str = Field("zip", pattern=r"^(zip|gallery)$")
    name: str = Field("picture", max_length=60)


def _label(pic: Any, text: str) -> Any:
    from PIL import ImageDraw, ImageFont
    out = pic.convert("RGBA")
    d = ImageDraw.Draw(out)
    size = max(14, min(out.size) // 28)
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), text, font=font)
    x, y = out.width - (box[2] - box[0]) - size, out.height - (box[3] - box[1]) - size
    d.text((x + 1, y + 1), text, fill=(0, 0, 0, 150), font=font)
    d.text((x, y), text, fill=(255, 255, 255, 210), font=font)
    return out if pic.mode == "RGBA" else out.convert("RGB")


def batch(body: BatchIn) -> tuple[bytes | None, list[str]]:
    buf = io.BytesIO()
    made: list[str] = []
    safe = re.sub(r"[^\w-]+", "-", body.name).strip("-") or "picture"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for n, iid in enumerate(body.ids, 1):
            try:
                im, pic = _img(iid)
            except HTTPException:
                continue
            out = apply_ops(pic, body.ops)
            if body.label.strip():
                out = _label(out, body.label.strip())
            fmt = "png" if out.mode == "RGBA" and body.fmt == "jpg" else body.fmt
            if body.to == "gallery":
                made.append(_save(out, im.get("prompt") or "", {"edited_from": iid, "batch": True}, fmt)["id"])
            else:
                b = io.BytesIO()
                if fmt == "jpg":
                    out.convert("RGB").save(b, "JPEG", quality=92)
                else:
                    out.save(b, fmt.upper())
                z.writestr(f"{safe}-{n:03d}.{fmt}", b.getvalue())
    return (buf.getvalue() if body.to == "zip" else None), made


@router.post("/api/studio/batch")
async def api_batch(body: BatchIn) -> Any:
    data, made = await asyncio.to_thread(batch, body)
    if data is not None:
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{body.name or "pictures"}.zip"'})
    return {"made": made}


# ---------------------------------------------------------------------------------------------- picture into layers

def layers(pic: Any) -> dict[str, Any]:
    """{"subject": RGBA, "background": RGB with the gap filled, "mask": L}"""
    import cv2
    import numpy as np
    from PIL import Image
    rgb = pic.convert("RGB")
    m = subject_mask(rgb)
    subject = rgb.convert("RGBA")
    subject.putalpha(m)
    hard = (np.asarray(m) > 100).astype("uint8") * 255
    hard = cv2.dilate(hard, np.ones((15, 15), np.uint8), iterations=2)
    small = 1024 / max(rgb.size)
    if small < 1:  # fill the gap at a smaller size (much faster), then lay it back over the full-size picture
        sw, sh = int(rgb.width * small), int(rgb.height * small)
        bg_s = cv2.inpaint(np.asarray(rgb.resize((sw, sh)))[:, :, ::-1].copy(), cv2.resize(hard, (sw, sh)), 9, cv2.INPAINT_TELEA)
        filled = Image.fromarray(bg_s[:, :, ::-1]).resize(rgb.size, Image.BICUBIC)
        back = rgb.copy()
        back.paste(filled, (0, 0), Image.fromarray(hard))
    else:
        back = Image.fromarray(cv2.inpaint(np.asarray(rgb)[:, :, ::-1].copy(), hard, 9, cv2.INPAINT_TELEA)[:, :, ::-1])
    return {"subject": subject, "background": back, "mask": m}


def ora(parts: dict[str, Any]) -> bytes:
    """An OpenRaster file: a ZIP that GIMP and Krita open with the layers kept."""
    def png(p: Any) -> bytes:
        b = io.BytesIO()
        p.save(b, "PNG")
        return b.getvalue()
    w, h = parts["background"].size
    merged = parts["background"].convert("RGBA")
    merged.alpha_composite(parts["subject"])
    thumb = merged.copy()
    thumb.thumbnail((256, 256))
    stack = (f'<?xml version="1.0" encoding="UTF-8"?>\n<image w="{w}" h="{h}">\n<stack>\n'
             '<layer name="Front" src="data/front.png" x="0" y="0" opacity="1.0" visibility="visible"/>\n'
             '<layer name="Background" src="data/background.png" x="0" y="0" opacity="1.0" visibility="visible"/>\n'
             "</stack>\n</image>\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "image/openraster")  # first and uncompressed, as the format asks
        z.writestr("stack.xml", stack, zipfile.ZIP_DEFLATED)
        z.writestr("data/front.png", png(parts["subject"]))
        z.writestr("data/background.png", png(parts["background"]))
        z.writestr("mergedimage.png", png(merged))
        z.writestr("Thumbnails/thumbnail.png", png(thumb))
    return buf.getvalue()


@router.post("/api/studio/{iid}/layers")
async def api_layers(iid: str, fmt: str = "zip") -> Any:
    im, pic = _img(iid)
    parts = await asyncio.to_thread(layers, pic)
    if fmt == "gallery":
        a = _save(parts["subject"], im.get("prompt") or "", {"edited_from": iid, "layer": "front"})
        b = _save(parts["background"], im.get("prompt") or "", {"edited_from": iid, "layer": "background"})
        return {"made": [a["id"], b["id"]]}
    data = await asyncio.to_thread(ora, parts)
    if fmt == "ora":
        return Response(data, media_type="image/openraster", headers={"Content-Disposition": 'attachment; filename="layers.ora"'})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("layers.ora", data)
        for k in ("subject", "background"):
            b = io.BytesIO()
            parts[k].save(b, "PNG")
            z.writestr(f"{'front' if k == 'subject' else 'background'}.png", b.getvalue())
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="layers.zip"'})


# ---------------------------------------------------------------------------------------------- self-sorting library

_sorting = threading.Lock()
SKIP_TAGS = {"general", "sensitive", "questionable", "explicit", "rating", "solo", "1girl", "1boy", "highres",
             "absurdres", "simple background", "white background", "looking at viewer", "no humans"}


def _pic_tags() -> dict[str, list[str]]:
    return dict(db.get_setting("pic_tags", {}) or {})


def sort_new(limit: int = 300) -> int:
    """Read a few words for pictures that don't have them yet (processor only; a few hundred at a time)."""
    from . import tagger
    if not _sorting.acquire(blocking=False):
        return 0
    try:
        if not tagger.have_model():
            return 0
        tags = _pic_tags()
        n = 0
        for im in db.list_images(limit=20000):
            if im["id"] in tags:
                continue
            try:
                general, chars = tagger.raw_tags((config.GALLERY_DIR / im["file"]).read_bytes())
            except Exception:  # noqa: BLE001
                tags[im["id"]] = []
                continue
            words = [t for t, s in general if s >= 0.45 and t not in SKIP_TAGS and not tagger.is_look(t)][:12]
            tags[im["id"]] = [*[t for t, s in chars if s >= 0.6][:2], *words]
            n += 1
            if n >= limit:
                break
        if n:
            keep = {im["id"] for im in db.list_images(limit=20000)}
            db.set_setting("pic_tags", {k: v for k, v in tags.items() if k in keep})
        return n
    finally:
        _sorting.release()


def library() -> dict[str, Any]:
    ims = db.list_images(limit=20000)
    tags = _pic_tags()
    count: dict[str, int] = {}
    for im in ims:
        for t in tags.get(im["id"], []):
            count[t] = count.get(t, 0) + 1
    albums = [{"name": t, "count": c} for t, c in sorted(count.items(), key=lambda kv: -kv[1]) if c >= 3][:24]
    months: dict[str, int] = {}
    for im in ims:
        when = (im.get("params") or {}).get("taken") or im["created_at"]
        m = datetime.fromtimestamp(when).strftime("%Y-%m")
        months[m] = months.get(m, 0) + 1
    chars = {}
    for im in ims:
        for cid in (im.get("params") or {}).get("character_ids") or []:
            chars[cid] = chars.get(cid, 0) + 1
    people = [{"id": cid, "name": (db.get_character(cid) or {}).get("name", "?"), "count": n}
              for cid, n in sorted(chars.items(), key=lambda kv: -kv[1]) if db.get_character(cid)][:24]
    photos = sum(1 for im in ims if (im.get("params") or {}).get("photo"))
    return {"albums": albums, "months": [{"month": k, "count": v} for k, v in sorted(months.items(), reverse=True)],
            "people": people, "photos": photos, "total": len(ims),
            "unsorted": sum(1 for im in ims if im["id"] not in tags)}


def find(album: str = "", month: str = "", photos: bool = False, words: str = "") -> list[dict[str, Any]]:
    tags = _pic_tags()
    want = [w.strip().lower() for w in re.split(r"[,]+", words) if w.strip()]
    out = []
    for im in db.list_images(limit=20000):
        p = im.get("params") or {}
        t = tags.get(im["id"], [])
        if album and album not in t:
            continue
        if month and datetime.fromtimestamp(p.get("taken") or im["created_at"]).strftime("%Y-%m") != month:
            continue
        if photos and not p.get("photo"):
            continue
        if want and not all(any(w in x for x in t) or w in (im.get("prompt") or "").lower() for w in want):
            continue
        out.append({"id": im["id"], "width": im["width"], "height": im["height"], "created_at": im["created_at"]})
        if len(out) >= 400:
            break
    return out


def on_this_day(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now()
    out = []
    for im in db.list_images(limit=20000):
        d = datetime.fromtimestamp((im.get("params") or {}).get("taken") or im["created_at"])
        if d.month == now.month and abs(d.day - now.day) <= 1 and d.year < now.year:
            out.append({"id": im["id"], "years": now.year - d.year, "width": im["width"], "height": im["height"]})
    return out[:60]


@router.get("/api/studio/library")
def api_library() -> dict[str, Any]:
    from . import tagger
    lib = library()
    if lib["unsorted"] and tagger.have_model():  # keeps itself sorted: new pictures are read in the background
        threading.Thread(target=sort_new, name="library-sort", daemon=True).start()
    return {**lib, "on_this_day": on_this_day()}


@router.post("/api/studio/library/sort")
async def api_sort() -> dict[str, Any]:
    from . import tagger
    if not tagger.have_model():
        ok = await asyncio.to_thread(tagger.fetch)
        if not ok:
            raise HTTPException(503, "Burrow couldn't get the picture reader (about 450 MB, once). Check the internet.")
    n = await asyncio.to_thread(sort_new, 400)
    return {"sorted": n, **library()}


@router.get("/api/studio/library/find")
def api_find(album: str = "", month: str = "", photos: bool = False, words: str = "") -> list[dict[str, Any]]:
    return find(album, month, photos, words)


class CollageIn(BaseModel):
    ids: list[str] = Field(..., min_length=2, max_length=16)
    title: str = Field("", max_length=80)
    shape: str = Field("square", pattern=r"^(square|wide|tall)$")


def collage(body: CollageIn) -> Any:
    import math

    from PIL import Image, ImageDraw, ImageFont, ImageOps
    W, H = {"square": (2048, 2048), "wide": (2400, 1350), "tall": (1350, 2400)}[body.shape]
    top = 140 if body.title.strip() else 0
    pics = [_img(i)[1].convert("RGB") for i in body.ids]
    n = len(pics)
    cols = math.ceil(math.sqrt(n * W / max(H - top, 1)))
    rows = math.ceil(n / cols)
    gap = 16
    cw, ch = (W - gap * (cols + 1)) // cols, (H - top - gap * (rows + 1)) // rows
    sheet = Image.new("RGB", (W, H), (250, 248, 244))
    for k, p in enumerate(pics):
        r, c = divmod(k, cols)
        sheet.paste(ImageOps.fit(p, (cw, ch), Image.LANCZOS), (gap + c * (cw + gap), top + gap + r * (ch + gap)))
    if top:
        d = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.load_default(size=72)
        except TypeError:
            font = ImageFont.load_default()
        tw = d.textlength(body.title, font=font)
        d.text(((W - tw) / 2, 34), body.title, fill=(40, 36, 32), font=font)
    return sheet


@router.post("/api/studio/collage")
async def api_collage(body: CollageIn) -> dict[str, Any]:
    sheet = await asyncio.to_thread(collage, body)
    return _save(sheet, body.title or "Collage", {"collage": body.ids}, "jpg")


# ---------------------------------------------------------------------------------------------- sketch and live draw

class SketchIn(BaseModel):
    sketch: str = Field(..., max_length=30_000_000)  # PNG data URL of the drawing
    prompt: str = Field(..., min_length=1, max_length=4000)
    model_id: str = ""
    follow: float = Field(0.5, ge=0, le=1)  # how closely to follow the drawing
    live: bool = False
    style: str | None = None


_live_job: dict[str, str] = {}


@router.post("/api/studio/sketch")
async def api_sketch(body: SketchIn) -> dict[str, Any]:
    from PIL import Image

    from . import images
    from .main import ImageJobIn, start_image_job
    raw = _data(body.sketch)
    pic = Image.open(io.BytesIO(raw)).convert("RGBA")
    flat = Image.new("RGB", pic.size, (255, 255, 255))
    flat.paste(pic, (0, 0), pic)
    if body.live:
        jid = _live_job.get("id")
        if jid:
            j = next((x for x in images.manager.list() if x.get("id") == jid), None)
            if j and j.get("state") in ("queued", "preparing", "running"):
                return {"busy": True, "id": jid}
        flat.thumbnail((768, 768))
    buf = io.BytesIO()
    flat.save(buf, "PNG")
    start = images.save_upload(buf.getvalue(), "png")
    w, h = flat.size
    f = (768 if body.live else 1024) / max(w, h)
    w2, h2 = max(256, round(w * f / 64) * 64), max(256, round(h * f / 64) * 64)
    denoise = round(0.95 - 0.4 * body.follow, 2)  # follow 0 -> 0.95 (loose), 1 -> 0.55 (close to the lines)
    job_in = ImageJobIn(model_id=body.model_id or _default_model(), prompt=body.prompt, width=w2, height=h2,
                        init_image=start, denoise=denoise, batch=1, style=body.style)
    if body.live:
        job_in.steps = 10
    job = await start_image_job(job_in)
    if body.live:
        _live_job["id"] = job.get("id", "")
    return job


# ---------------------------------------------------------------------------------------------- mix your own model

DTYPES = {"F16": ("<f2", 2), "F32": ("<f4", 4), "BF16": ("<u2", 2), "F64": ("<f8", 8)}
_mix: dict[str, Any] = {"state": "idle"}


def _header(path: Path) -> tuple[dict[str, Any], int]:
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        if n > 100 * 1024 * 1024:
            raise HTTPException(400, f"{path.name} doesn't look like a model file.")
        return json.loads(f.read(n)), 8 + n


def _as_f32(raw: bytes, dtype: str) -> Any:
    import numpy as np
    if dtype == "BF16":
        return (np.frombuffer(raw, "<u2").astype(np.uint32) << 16).view(np.float32)
    return np.frombuffer(raw, DTYPES[dtype][0]).astype(np.float32)


def _back(x: Any, dtype: str) -> bytes:
    import numpy as np
    if dtype == "BF16":
        u = x.astype(np.float32).view(np.uint32)
        return ((u + 0x7FFF + ((u >> 16) & 1)) >> 16).astype("<u2").tobytes()  # round to nearest even
    return x.astype(DTYPES[dtype][0]).tobytes()


def mix_files(a: Path, b: Path, out: Path, ratio: float, progress: Any = None) -> dict[str, int]:
    """out = ratio * a + (1 - ratio) * b, tensor by tensor (only one tensor in memory at a time). Tensors b doesn't
    have (or has in another shape) are copied from a."""
    ha, sa = _header(a)
    hb, sb = _header(b)
    keys = [k for k in ha if k != "__metadata__"]
    mixed = copied = 0
    tmp = out.with_suffix(".part")
    meta = {**(ha.get("__metadata__") or {}), "burrow_mix": f"{ratio:.2f} {a.name} + {1 - ratio:.2f} {b.name}"}
    head = {**{k: v for k, v in ha.items() if k != "__metadata__"}, "__metadata__": {k: str(v) for k, v in meta.items()}}
    hj = json.dumps(head, separators=(",", ":")).encode()
    hj += b" " * ((8 - len(hj) % 8) % 8)
    order = sorted(keys, key=lambda k: ha[k]["data_offsets"][0])
    with open(a, "rb") as fa, open(b, "rb") as fb, open(tmp, "wb") as fo:
        fo.write(struct.pack("<Q", len(hj)))
        fo.write(hj)
        for i, k in enumerate(order):
            ta = ha[k]
            s, e = ta["data_offsets"]
            fa.seek(sa + s)
            raw = fa.read(e - s)
            tb = hb.get(k)
            if tb and tb["shape"] == ta["shape"] and ta["dtype"] in DTYPES and tb["dtype"] in DTYPES:
                fb.seek(sb + tb["data_offsets"][0])
                rb = fb.read(tb["data_offsets"][1] - tb["data_offsets"][0])
                x = _as_f32(raw, ta["dtype"]) * ratio + _as_f32(rb, tb["dtype"]) * (1 - ratio)
                raw = _back(x, ta["dtype"])
                mixed += 1
            else:
                copied += 1
            fo.write(raw)
            if progress and i % 50 == 0:
                progress(i / max(len(order), 1))
    tmp.replace(out)
    return {"mixed": mixed, "copied": copied}


class MixIn(BaseModel):
    a: str
    b: str
    ratio: float = Field(0.5, ge=0.05, le=0.95)
    name: str = Field(..., min_length=1, max_length=60)


def _mix_run(body: MixIn) -> None:
    import shutil

    from .main import scan_image_models
    try:
        ma, mb = db.get_model(body.a), db.get_model(body.b)
        pa = config.kind_dir(ma["kind"]) / ma["files"][0]
        pb = config.kind_dir(mb["kind"]) / mb["files"][0]
        name = re.sub(r"[^\w .-]+", "", body.name).strip()[:60] or "My mix"
        out = config.kind_dir(ma["kind"]) / f"{name}.safetensors"
        if out.exists():
            raise ValueError(f"There's already a model called {name}. Pick another name.")
        if shutil.disk_usage(out.parent).free < pa.stat().st_size * 1.2:
            raise ValueError("Not enough free space on the drive for the new model.")
        _mix.update(state="running", status="Mixing…", progress=0.0, name=name)
        r = mix_files(pa, pb, out, body.ratio, lambda p: _mix.update(progress=round(p, 3), status=f"Mixing… {int(p * 100)}%"))
        scan_image_models()
        _mix.update(state="done", status=f"Made {name}. It's in your image models now.", progress=1.0, **r)
    except Exception as e:  # noqa: BLE001
        _mix.update(state="error", status=str(e)[:300])
        try:  # a half-written mix can be many GB: don't leave it on the drive
            (config.kind_dir(ma["kind"]) / f"{name}.part").unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass


@router.post("/api/studio/mix")
def api_mix(body: MixIn) -> dict[str, Any]:
    if _mix.get("state") == "running":
        raise HTTPException(409, "A mix is already being made.")
    ma, mb = db.get_model(body.a), db.get_model(body.b)
    if not ma or not mb or body.a == body.b:
        raise HTTPException(400, "Pick two different picture models.")
    if ma["kind"] not in ("checkpoint", "diffusion_model") or mb["kind"] != ma["kind"]:
        raise HTTPException(400, "Both must be whole picture models of the same kind.")
    fa, fb = (ma.get("meta") or {}).get("family", ""), (mb.get("meta") or {}).get("family", "")
    if fa and fb and fa != fb:
        raise HTTPException(400, f"These two are different kinds ({fa} and {fb}), so they can't be mixed. Pick two of the same kind.")
    _mix.clear()
    _mix.update(state="running", status="Starting…", progress=0.0)
    threading.Thread(target=_mix_run, args=(body,), name="model-mix", daemon=True).start()
    return dict(_mix)


@router.get("/api/studio/mix")
def api_mix_status() -> dict[str, Any]:
    return dict(_mix)


# ---------------------------------------------------------------------------------------------- print-ready

MM = 25.4
PRODUCTS: dict[str, dict[str, Any]] = {
    "a4": {"label": "Poster A4", "mm": (210, 297), "bleed": 3},
    "a3": {"label": "Poster A3", "mm": (297, 420), "bleed": 3},
    "a2": {"label": "Poster A2", "mm": (420, 594), "bleed": 3},
    "photo6x4": {"label": "Photo print 6×4 in", "mm": (152.4, 101.6), "bleed": 0},
    "photo7x5": {"label": "Photo print 7×5 in", "mm": (177.8, 127), "bleed": 0},
    "canvas16x20": {"label": "Canvas 16×20 in", "mm": (406.4, 508), "bleed": 38},  # wraps round the frame
    "tshirt": {"label": "T-shirt front (transparent)", "mm": (304.8, 406.4), "bleed": 0, "cut": True},
    "sticker": {"label": "Sticker 3 in (with white edge)", "mm": (76.2, 76.2), "bleed": 0, "cut": True, "edge": True},
    "mug": {"label": "Mug wrap 8.5×3.5 in", "mm": (215.9, 88.9), "bleed": 2},
}
DPI = 300


def print_ready(pic: Any, product: str, landscape: bool | None = None) -> tuple[bytes, str, str, dict[str, Any]]:
    from PIL import Image, ImageFilter, ImageOps
    pr = PRODUCTS[product]
    wmm, hmm = pr["mm"]
    if landscape is None:
        landscape = pic.width > pic.height
    if (wmm > hmm) != landscape and product not in ("mug", "tshirt", "sticker"):
        wmm, hmm = hmm, wmm
    b = pr["bleed"]
    W, H = round((wmm + 2 * b) / MM * DPI), round((hmm + 2 * b) / MM * DPI)
    real_dpi = round(min(pic.width / ((wmm + 2 * b) / MM), pic.height / ((hmm + 2 * b) / MM)))
    if pr.get("cut"):
        cut = background(pic, "remove") if pic.mode != "RGBA" else pic
        box = cut.getbbox() or (0, 0, cut.width, cut.height)
        cut = cut.crop(box)
        real_dpi = round(min(cut.width / (wmm / MM), cut.height / (hmm / MM)))
        scale = min(W / cut.width, H / cut.height)
        cut = cut.resize((max(1, int(cut.width * scale)), max(1, int(cut.height * scale))), Image.LANCZOS)
        if pr.get("edge"):
            a = cut.split()[-1]
            pad = max(8, W // 40)
            grown = Image.new("L", (cut.width + 2 * pad, cut.height + 2 * pad), 0)
            grown.paste(a, (pad, pad))
            grown = grown.filter(ImageFilter.MaxFilter(pad * 2 + 1 if pad < 50 else 99))
            white = Image.new("RGBA", grown.size, (255, 255, 255, 0))
            white.putalpha(grown)
            white.alpha_composite(cut, (pad, pad))
            cut = white
            scale = min(W / cut.width, H / cut.height)
            cut = cut.resize((max(1, int(cut.width * scale)), max(1, int(cut.height * scale))), Image.LANCZOS)
        sheet = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sheet.alpha_composite(cut, ((W - cut.width) // 2, (H - cut.height) // 2))
        buf = io.BytesIO()
        sheet.save(buf, "PNG", dpi=(DPI, DPI))
        data, mime, ext = buf.getvalue(), "image/png", "png"
    else:
        sheet = ImageOps.fit(pic.convert("RGB"), (W, H), Image.LANCZOS)
        from fpdf import FPDF
        pdf = FPDF(unit="mm", format=(wmm + 2 * b, hmm + 2 * b))
        pdf.set_auto_page_break(False)
        pdf.add_page()
        img_buf = io.BytesIO()
        sheet.save(img_buf, "JPEG", quality=95, dpi=(DPI, DPI))
        img_buf.seek(0)
        pdf.image(img_buf, x=0, y=0, w=wmm + 2 * b, h=hmm + 2 * b)
        data, mime, ext = bytes(pdf.output()), "application/pdf", "pdf"
    note = {"dpi": real_dpi, "sharp": real_dpi >= 200, "size_mm": [wmm, hmm], "bleed_mm": b, "label": pr["label"]}
    return data, mime, ext, note


@router.get("/api/studio/print/products")
def api_products() -> list[dict[str, Any]]:
    return [{"id": k, "label": v["label"], "px": [round(v["mm"][0] / MM * DPI), round(v["mm"][1] / MM * DPI)]}
            for k, v in PRODUCTS.items()]


@router.get("/api/studio/{iid}/print-check")
def api_print_check(iid: str) -> list[dict[str, Any]]:
    _im, pic = _img(iid)
    out = []
    for k, v in PRODUCTS.items():
        wmm, hmm = sorted(v["mm"], reverse=pic.width > pic.height)
        dpi = round(min(pic.width / (wmm / MM), pic.height / (hmm / MM)))
        out.append({"id": k, "label": v["label"], "dpi": dpi, "sharp": dpi >= 200})
    return out


@router.get("/api/studio/{iid}/print")
async def api_print(iid: str, product: str) -> Response:
    if product not in PRODUCTS:
        raise HTTPException(400, "Unknown product.")
    _im, pic = _img(iid)
    data, mime, ext, note = await asyncio.to_thread(print_ready, pic, product)
    name = f"{re.sub(r'[^A-Za-z0-9]+', '-', note['label']).strip('-').lower()}-{iid[:6]}.{ext}"
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                    "X-Print-Dpi": str(note["dpi"])})
