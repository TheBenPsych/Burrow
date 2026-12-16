"""v0.90.0 Manga Colorizer: black-and-white manga pages (one page, a folder, or a .zip/.cbz chapter) in full colour.

How it works:
- The model is FLUX.2 Klein 9B (base) with a LoRA trained to colour manga from a colour reference picture
  (thedeoxen/FLUX.2-klein-9B-manga-colorization-by-reference-LORA, Apache-2.0, trigger word "mngclranm"). It runs in
  the picture engine as GGUF files through the bundled ComfyUI-GGUF loader. Two sizes: a sharper one for cards with
  about 14 GB or more, and a smaller one that fits 8 GB cards.
- Each page is coloured at a smaller working size (about 0.5 or 1 megapixel). Then, on the processor, the colours
  are laid under the ORIGINAL full-size page: wherever the original is darker (lines, lettering, screentone) the
  original wins, so line art and text stay exactly as drawn. Optionally speech bubbles are kept paper-white.
- Same colours on every page: the same colour reference (uploaded pictures and/or saved Burrow characters, laid out
  as one reference sheet), the same seed and the same settings for the whole chapter. With no reference at all, the
  first coloured page becomes the reference for the rest.
- A chapter ("book") lives in data/colorizer/<id>/ with book.json. Every page is saved the moment it's done, so if
  Burrow closes halfway, "Colour the rest" carries on from where it stopped.
- The graphics card is used only through engine_jobs (fit check, RAM check, chat model moved off, one job at a time).
"""

from __future__ import annotations

import asyncio
import io
import json
import random
import re
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import config, db, fit, gpu
from .engine_jobs import Context, Graph, JobError, Kit, manager, output_path, register

router = APIRouter()

BOOKS_DIR = config.DATA_DIR / "colorizer"
TRIGGER = "mngclranm"
MAX_PAGES = 400
MAX_REFS = 6
MAX_UPLOAD = 300 * 1024 * 1024  # a whole chapter as one .zip/.cbz
PAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
QUALITY_MP = {"fast": 0.5, "better": 1.0}
BIG_CARD_MB = 14000  # from about this much graphics memory, the sharper model is the pick

_REPO_MODEL = "unsloth/FLUX.2-klein-base-9B-GGUF"
_REPO_KLEIN = "Comfy-Org/flux2-klein-9B"
_REPO_LORA = "thedeoxen/FLUX.2-klein-9B-manga-colorization-by-reference-LORA"
_LICENCE = ("FLUX.2 Klein 9B: Black Forest Labs' own licence (free for personal use); colouring add-on: Apache-2.0; "
            "text encoder: Apache-2.0")
_SHARED = {
    "vae": {"repo": _REPO_KLEIN, "path": "split_files/vae/flux2-vae.safetensors", "kind": "vae", "size_mb": 321,
            "label": "FLUX.2 picture decoder"},
    "lora": {"repo": _REPO_LORA, "path": "manga_colorization.safetensors", "kind": "lora", "size_mb": 158,
             "label": "Manga colouring add-on (LoRA)"},
}


def _files(model: str, model_mb: int, te: str, te_mb: int) -> dict[str, dict[str, Any]]:
    return {"model": {"repo": _REPO_MODEL, "path": model, "kind": "diffusion_model", "size_mb": model_mb,
                      "label": f"FLUX.2 Klein 9B ({model.rsplit('-', 1)[-1].removesuffix('.gguf')})"},
            "te": {"repo": _REPO_KLEIN, "path": f"split_files/text_encoders/{te}", "kind": "text_encoder",
                   "size_mb": te_mb, "label": "Qwen3 8B text encoder"},
            **{k: dict(v) for k, v in _SHARED.items()}}


def _need(model_mb: int, te_mb: int):  # type: ignore[no-untyped-def]
    def need(p: dict[str, Any]) -> dict[str, int]:
        act = 3000 if (p or {}).get("quality") == "better" else 1800  # working memory while it draws
        extra = _SHARED["vae"]["size_mb"] + _SHARED["lora"]["size_mb"]
        # the text encoder only reads the words, before the model draws, so the engine needn't hold both at once
        return {"need_mb": model_mb + te_mb + extra + act, "min_mb": max(model_mb + extra + act, te_mb + 500)}
    return need


KIT_BIG = register(Kit(
    "colorizer", "Manga Colorizer", _files("flux-2-klein-base-9b-Q8_0.gguf", 9516, "qwen_3_8b_fp8mixed.safetensors", 8264),
    licence=_LICENCE, need_mb=_need(9516, 8264), ram_mb=9000,
    about="Colours black-and-white manga pages and keeps the line art and lettering exactly as drawn. The sharper "
          "version, for graphics cards with about 14 GB or more."))
KIT_SMALL = register(Kit(
    "colorizer_small", "Manga Colorizer (small)",
    _files("flux-2-klein-base-9b-Q4_K_M.gguf", 5636, "qwen_3_8b_fp4mixed.safetensors", 6488),
    licence=_LICENCE, need_mb=_need(5636, 6488), ram_mb=7000,
    about="The same colouring in a smaller download that fits graphics cards with about 8 GB. A little less sharp."))
KITS = {"big": KIT_BIG, "small": KIT_SMALL}


def pick_size() -> str:
    """The version that suits this PC's own graphics card (never a fixed card size)."""
    budget = fit.total_budget_mb(gpu.status())
    return "big" if budget >= BIG_CARD_MB else "small"


def kit_for(size: str = "") -> Kit:
    """The installed version to use: the one asked for if it's installed, else the PC's pick, else whichever is."""
    if size in KITS and KITS[size].ready():
        return KITS[size]
    best = KITS[pick_size()]
    if best.ready():
        return best
    for k in KITS.values():
        if k.ready():
            return k
    return KITS[size] if size in KITS else best


# ---------------------------------------------------------------------------------------------- books (chapters)

_lock = threading.Lock()
_ID = re.compile(r"^[a-f0-9]{12}$")


def _dir(bid: str) -> Path:
    if not _ID.match(bid or ""):
        raise HTTPException(404, "Not found")
    return BOOKS_DIR / bid


def load(bid: str) -> dict[str, Any]:
    p = _dir(bid) / "book.json"
    if not p.exists():
        raise HTTPException(404, "That chapter is gone.")
    return json.loads(p.read_text("utf-8"))


def save(book: dict[str, Any]) -> dict[str, Any]:
    d = _dir(book["id"])
    d.mkdir(parents=True, exist_ok=True)
    book["updated"] = time.time()
    tmp = d / "book.json.tmp"
    tmp.write_text(json.dumps(book, indent=1), "utf-8")
    tmp.replace(d / "book.json")
    return book


def new_book(title: str = "") -> dict[str, Any]:
    bid = uuid.uuid4().hex[:12]
    book = {"id": bid, "title": (title or "").strip()[:80] or time.strftime("Chapter %Y-%m-%d %H:%M"),
            "created_at": time.time(), "pages": [], "refs": [], "characters": [],
            "settings": {"quality": "fast", "bubbles": True, "prompt": "", "seed": random.randint(0, 2**31),
                         "size": "", "chain": True}}
    for sub in ("pages", "colored", "refs"):
        (_dir(bid) / sub).mkdir(parents=True, exist_ok=True)
    return save(book)


def all_books() -> list[dict[str, Any]]:
    out = []
    if BOOKS_DIR.exists():
        for d in BOOKS_DIR.iterdir():
            if _ID.match(d.name) and (d / "book.json").exists():
                try:
                    out.append(view(json.loads((d / "book.json").read_text("utf-8"))))
                except (OSError, ValueError):
                    continue
    return sorted(out, key=lambda b: -b.get("created_at", 0))


def view(book: dict[str, Any]) -> dict[str, Any]:
    """The book for the page, with counts. A page left "working" by a closed Burrow shows as not done yet."""
    running = {p for j in manager.list() if j["kit"] in ("colorizer", "colorizer_small")
               and j["state"] in ("queued", "preparing", "running") and (j["params"] or {}).get("book") == book["id"]
               for p in (j["params"] or {}).get("pages", [])}
    for p in book["pages"]:
        if p["state"] == "working" and p["n"] not in running:
            p["state"] = "todo"
    done = sum(1 for p in book["pages"] if p["state"] == "done")
    return {**book, "done": done, "total": len(book["pages"]), "busy": bool(running)}


def _natural(name: str) -> list[Any]:
    """Page 2 before page 10."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _clean_name(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    return re.sub(r"[^A-Za-z0-9 ._()-]+", "_", base)[:80] or "page"


def _read_picture(data: bytes) -> Any:
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:  # noqa: BLE001 - any unreadable file
        raise HTTPException(400, "That file isn't a picture Burrow can read.") from e
    im = ImageOps.exif_transpose(im)
    if im.width < 64 or im.height < 64:
        raise HTTPException(400, "That picture is too small to be a page.")
    if im.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        rgba = im.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[3])
        im = bg
    return im.convert("RGB")


def add_pages(bid: str, name: str, data: bytes) -> list[dict[str, Any]]:
    """One picture, or every picture inside a .zip/.cbz, added as pages in name order."""
    found: list[tuple[str, bytes]] = []
    if name.lower().endswith((".zip", ".cbz")) or data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if info.is_dir() or Path(info.filename).suffix.lower() not in PAGE_EXT:
                        continue
                    if "__MACOSX" in info.filename or Path(info.filename).name.startswith("."):
                        continue
                    if info.file_size > 60 * 1024 * 1024:
                        continue
                    found.append((info.filename, z.read(info)))
        except zipfile.BadZipFile as e:
            raise HTTPException(400, "That .zip or .cbz file couldn't be opened.") from e
        if not found:
            raise HTTPException(400, "There are no pictures in that .zip or .cbz file.")
        found.sort(key=lambda f: _natural(f[0]))
    else:
        found.append((name, data))
    added = []
    with _lock:
        book = load(bid)
        if len(book["pages"]) + len(found) > MAX_PAGES:
            raise HTTPException(400, f"A chapter can have up to {MAX_PAGES} pages. Start a second one for the rest.")
        for fname, raw in found:
            im = _read_picture(raw)
            n = max([p["n"] for p in book["pages"]] + [0]) + 1
            file = f"{n:04d}.png"
            im.save(_dir(bid) / "pages" / file)
            page = {"n": n, "name": _clean_name(fname), "file": file, "w": im.width, "h": im.height,
                    "state": "todo", "error": "", "colored": "", "colored_at": 0}
            book["pages"].append(page)
            added.append(page)
        book["pages"].sort(key=lambda p: _natural(p["name"]))
        save(book)
    return added


def add_ref(bid: str, data: bytes) -> dict[str, Any]:
    im = _read_picture(data)
    im.thumbnail((1536, 1536))
    with _lock:
        book = load(bid)
        if len(book["refs"]) >= MAX_REFS:
            raise HTTPException(400, f"Up to {MAX_REFS} colour references. Remove one first.")
        file = f"ref-{uuid.uuid4().hex[:8]}.png"
        im.save(_dir(bid) / "refs" / file)
        book["refs"].append(file)
        return save(book)


# ---------------------------------------------------------------------------------------------- picture work (CPU)

def work_size(w: int, h: int, mp: float) -> tuple[int, int]:
    """The page's shape at about `mp` megapixels, both sides a multiple of 16 (what FLUX.2 wants). Never cropped."""
    scale = (mp * 1_000_000 / max(w * h, 1)) ** 0.5
    scale = min(scale, 1.0) if w * h > 256 * 256 else scale
    ww = max(256, int(round(w * scale / 16)) * 16)
    hh = max(256, int(round(h * scale / 16)) * 16)
    return ww, hh


def colour_words(look: str) -> str:
    """The parts of a character's look tags that say a colour (hair, eyes, skin, clothes)."""
    colours = (r"black|white|grey|gray|silver|blonde?|golden|gold|brown|red|crimson|orange|yellow|green|teal|cyan|"
               r"blue|navy|purple|violet|pink|magenta|beige|tan|pale|dark|light|platinum|auburn|ginger|aqua|"
               r"emerald|scarlet|lavender|maroon|cream")
    keep = [t.strip() for t in (look or "").split(",") if re.search(rf"\b({colours})\b", t, re.I)]
    return ", ".join(keep[:12])


def character_refs(ids: list[str]) -> tuple[list[Path], list[str]]:
    """Portrait pictures and colour words of saved Burrow characters."""
    pics, words = [], []
    for cid in ids[:MAX_REFS]:
        c = db.get_character(cid)
        if not c:
            continue
        w = colour_words(c.get("look") or "")
        if w:
            words.append(f"{c['name']}: {w}")
        im = db.get_image(c.get("portrait") or "") if c.get("portrait") else None
        if im and (config.GALLERY_DIR / im["file"]).exists():
            pics.append(config.GALLERY_DIR / im["file"])
    return pics, words


def reference_sheet(paths: list[Path], mp: float = 1.0) -> Any:
    """Every colour reference side by side on white, as one picture of about `mp` megapixels."""
    from PIL import Image
    ims = []
    for p in paths:
        try:
            ims.append(Image.open(p).convert("RGB"))
        except OSError:
            continue
    if not ims:
        return None
    h = 1024
    ims = [im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS) for im in ims]
    cols = len(ims) if len(ims) <= 3 else (len(ims) + 1) // 2
    rows = (len(ims) + cols - 1) // cols
    cell_w = max(im.width for im in ims)
    sheet = Image.new("RGB", (cell_w * cols + 16 * (cols - 1), h * rows + 16 * (rows - 1)), (255, 255, 255))
    for i, im in enumerate(ims):
        r, c = divmod(i, cols)
        sheet.paste(im, (c * (cell_w + 16) + (cell_w - im.width) // 2, r * (h + 16)))
    w, hh = work_size(sheet.width, sheet.height, mp)
    return sheet.resize((w, hh), Image.LANCZOS)


def merge(original: Any, colored: Any, bubbles: bool = True) -> Any:
    """The model's colours under the original full-size page.

    Lightness: wherever the original page is darker than the model's colour (lines, lettering, screentone), the
    original wins, so every line and letter is exactly as drawn. The model's own (blurry, upscaled) lines are wiped
    out of its colour layer first, so they never leave a halo. Colour (the a/b part of Lab) comes from the model,
    softened a little, and none on black ink. Speech bubbles can be kept paper-white."""
    import cv2
    import numpy as np
    orig = np.asarray(original.convert("RGB"))
    H, W = orig.shape[:2]
    col = cv2.resize(np.asarray(colored.convert("RGB")), (W, H), interpolation=cv2.INTER_LANCZOS4)
    lab = cv2.cvtColor(col, cv2.COLOR_RGB2LAB).astype(np.float32)
    o_l = cv2.cvtColor(orig, cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32)
    scale = max(W / max(colored.width, 1), H / max(colored.height, 1), 1.0)
    k = int(2 * round(scale) + 3) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    m_l = cv2.morphologyEx(lab[..., 0], cv2.MORPH_CLOSE, kernel)  # wipe thin dark lines out of the model's lightness
    m_l = cv2.GaussianBlur(m_l, (0, 0), max(1.0, scale * 0.6))
    ab = cv2.GaussianBlur(lab[..., 1:], (0, 0), max(1.0, scale * 0.5))
    ink = np.clip(o_l / 160.0, 0.0, 1.0)[..., None]  # black ink stays neutral black, not dark red or blue
    ab = 128 + (ab - 128) * ink
    out = np.dstack([np.minimum(o_l, m_l), ab]).clip(0, 255).astype(np.uint8)
    rgb = cv2.cvtColor(out, cv2.COLOR_LAB2RGB)
    if bubbles:
        from . import lettering
        try:
            found = lettering.find_bubbles_in(cv2.cvtColor(orig, cv2.COLOR_RGB2BGR), limit=40)
        except Exception:  # noqa: BLE001 - bubbles are a nicety; the coloured page still works
            found = []
        if found:
            mask = np.zeros((H, W), np.uint8)
            for b in found:
                pts = np.array(b.get("points") or [], np.int32)
                if len(pts) >= 3:
                    cv2.fillPoly(mask, [pts], 255)
            if mask.any():
                mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
                rgb = np.where(mask[..., None] > 0, orig, rgb)
    from PIL import Image
    return Image.fromarray(rgb)


# ---------------------------------------------------------------------------------------------- the engine job

def workflow(s: dict[str, Any]) -> dict[str, Any]:
    """FLUX.2 Klein edit: the page (and the colour reference) as reference latents, coloured with the LoRA."""
    g = Graph()
    unet = g.add("UnetLoaderGGUF", unet_name=s["files"]["model"])
    model = g.add("LoraLoaderModelOnly", model=[unet, 0], lora_name=s["files"]["lora"], strength_model=1.0)
    clip = g.add("CLIPLoader", clip_name=s["files"]["te"], type="flux2")
    vae = g.add("VAELoader", vae_name=s["files"]["vae"])
    pos = g.add("CLIPTextEncode", text=s["prompt"], clip=[clip, 0])
    neg = g.add("CLIPTextEncode", text="", clip=[clip, 0])
    refs = [s["page"]] + ([s["ref"]] if s.get("ref") else [])
    for name in refs:
        lat = g.add("VAEEncode", pixels=[g.add("LoadImage", image=name), 0], vae=[vae, 0])
        pos = g.add("ReferenceLatent", conditioning=[pos, 0], latent=[lat, 0])
        neg = g.add("ReferenceLatent", conditioning=[neg, 0], latent=[lat, 0])
    guider = g.add("CFGGuider", model=[model, 0], positive=[pos, 0], negative=[neg, 0], cfg=float(s.get("cfg", 4.0)))
    sigmas = g.add("Flux2Scheduler", steps=int(s["steps"]), width=s["w"], height=s["h"])
    latent = g.add("EmptyFlux2LatentImage", width=s["w"], height=s["h"], batch_size=1)
    sampled = g.add("SamplerCustomAdvanced", noise=[g.add("RandomNoise", noise_seed=int(s["seed"])), 0],
                    guider=[guider, 0], sampler=[g.add("KSamplerSelect", sampler_name="euler"), 0],
                    sigmas=[sigmas, 0], latent_image=[latent, 0])
    pixels = g.add("VAEDecode", samples=[sampled, 0], vae=[vae, 0])
    g.add("SaveImage", images=[pixels, 0], filename_prefix=s["prefix"])
    return g.nodes


def prompt_for(book: dict[str, Any], words: list[str]) -> str:
    parts = [TRIGGER, "full colour manga page, clean flat colours, keep every line and all text unchanged"]
    if words:
        parts.append("; ".join(words))
    extra = (book["settings"].get("prompt") or "").strip()
    if extra:
        parts.append(extra[:300])
    return ", ".join(parts)


def _set_page(bid: str, n: int, **kv: Any) -> None:
    with _lock:
        book = load(bid)
        for p in book["pages"]:
            if p["n"] == n:
                p.update(kv)
        save(book)


def _runner(bid: str, pages: list[int]):  # type: ignore[no-untyped-def]
    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        from PIL import Image
        book = load(bid)
        st = book["settings"]
        mp = QUALITY_MP.get(st.get("quality") or "fast", 0.5)
        inp = config.COMFY_WORK_DIR / "input"
        inp.mkdir(parents=True, exist_ok=True)
        made: list[Path] = []
        pics, words = character_refs(book.get("characters") or [])
        ref_paths = [_dir(bid) / "refs" / r for r in book.get("refs") or []] + pics
        if not ref_paths and st.get("chain", True):  # no reference: the first coloured page keeps the rest the same
            first = next((p for p in book["pages"] if p["state"] == "done" and p.get("colored")), None)
            if first:
                ref_paths = [_dir(bid) / "colored" / first["colored"]]
        ref_name = ""
        sheet = await asyncio.to_thread(reference_sheet, ref_paths) if ref_paths else None
        if sheet is not None:
            ref_name = f"color-ref-{job['id']}.png"
            sheet.save(inp / ref_name)
            made.append(inp / ref_name)
        prompt = prompt_for(book, words)
        done = 0
        try:
            for i, n in enumerate(pages):
                if ctx.cancelled():
                    break
                page = next((p for p in load(bid)["pages"] if p["n"] == n), None)
                if not page:
                    continue
                job.update(page=i + 1, pages=len(pages))
                ctx.say(f"Colouring page {i + 1} of {len(pages)}…")
                _set_page(bid, n, state="working", error="")
                src = Image.open(_dir(bid) / "pages" / page["file"]).convert("RGB")
                w, h = work_size(src.width, src.height, mp)
                name = f"color-page-{job['id']}-{n}.png"
                src.convert("L").convert("RGB").resize((w, h), Image.LANCZOS).save(inp / name)
                made.append(inp / name)
                s = {"files": files, "page": name, "ref": ref_name, "prompt": prompt, "w": w, "h": h,
                     "steps": 28 if st.get("quality") == "better" else 20, "cfg": 4.0, "seed": int(st.get("seed") or 1234),
                     "prefix": f"burrow-color/{job['id']}-{n}"}
                try:
                    outs = await ctx.run(workflow(s), f"Colouring page {i + 1} of {len(pages)}")
                except Exception as e:  # noqa: BLE001 - mark the page, then let the job report it
                    _set_page(bid, n, state="error", error=str(e)[:300])
                    raise
                if ctx.cancelled():
                    _set_page(bid, n, state="todo")
                    break
                pngs = [o for o in outs if o["filename"].lower().endswith(".png") and output_path(o).exists()]
                if not pngs:
                    _set_page(bid, n, state="error", error="The engine finished but no picture came out.")
                    continue
                ctx.say(f"Putting the original lines back on page {i + 1}…")
                colored = Image.open(output_path(pngs[0])).convert("RGB")
                result = await asyncio.to_thread(merge, src, colored, bool(st.get("bubbles", True)))
                file = f"{n:04d}.png"
                result.save(_dir(bid) / "colored" / file)
                (_dir(bid) / "colored" / f"{n:04d}-raw.png").unlink(missing_ok=True)
                shutil.move(str(output_path(pngs[0])), _dir(bid) / "colored" / f"{n:04d}-raw.png")
                _set_page(bid, n, state="done", colored=file, colored_at=time.time(), error="")
                done += 1
                if not ref_name and st.get("chain", True) and not ref_paths:  # page 1 becomes the reference
                    ref_name = f"color-ref-{job['id']}.png"
                    reference_sheet([_dir(bid) / "colored" / file]).save(inp / ref_name)
                    made.append(inp / ref_name)
                    ref_paths = [_dir(bid) / "colored" / file]
        finally:
            for p in made:
                p.unlink(missing_ok=True)
            with _lock:
                book = load(bid)
                for p in book["pages"]:
                    if p["n"] in pages and p["state"] == "working":
                        p["state"] = "todo"
                save(book)
        job.update(result={"book": bid, "colored": done})
    return run


def start(bid: str, which: str = "rest", pages: list[int] | None = None, redo: bool = False) -> dict[str, Any]:
    book = view(load(bid))
    if book["busy"]:
        raise HTTPException(409, "This chapter is already being coloured.")
    allp = book["pages"]
    if not allp:
        raise HTTPException(400, "Add some pages first.")
    if pages:
        todo = [p["n"] for p in allp if p["n"] in pages]
    elif which == "first":
        todo = [allp[0]["n"]]
    else:
        todo = [p["n"] for p in allp if redo or p["state"] != "done"]
    if not todo:
        raise HTTPException(400, "Every page is already coloured.")
    kit = kit_for(book["settings"].get("size") or "")
    params = {"book": bid, "pages": todo, "quality": book["settings"].get("quality") or "fast"}
    try:
        return manager.start(kit, params, _runner(bid, todo), f"Colour {len(todo)} page{'s' if len(todo) != 1 else ''}"
                             f": {book['title']}")
    except JobError as e:
        raise HTTPException(409 if e.code == "missing_files" else 400, str(e)) from e


# ---------------------------------------------------------------------------------------------- API

@router.get("/api/colorizer/status")
def status() -> dict[str, Any]:
    return {"pick": pick_size(), "kits": {k: v.status() for k, v in KITS.items()}}


@router.post("/api/colorizer/install")
def install(size: str = "") -> dict[str, Any]:
    from . import hf
    try:
        return {"started": KITS[size if size in KITS else pick_size()].install()}
    except hf.HubError as e:
        raise HTTPException(400, str(e)) from e


class BookIn(BaseModel):
    title: str = Field("", max_length=80)


@router.get("/api/colorizer/books")
def api_books() -> list[dict[str, Any]]:
    return all_books()


@router.post("/api/colorizer/books")
def api_new(body: BookIn) -> dict[str, Any]:
    return view(new_book(body.title))


@router.get("/api/colorizer/books/{bid}")
def api_book(bid: str) -> dict[str, Any]:
    return view(load(bid))


class SettingsIn(BaseModel):
    title: str | None = Field(None, max_length=80)
    characters: list[str] | None = Field(None, max_length=MAX_REFS)
    quality: str | None = Field(None, pattern="^(fast|better)$")
    bubbles: bool | None = None
    chain: bool | None = None
    prompt: str | None = Field(None, max_length=300)
    size: str | None = Field(None, pattern="^(|big|small)$")
    new_seed: bool = False


@router.put("/api/colorizer/books/{bid}")
def api_update(bid: str, body: SettingsIn) -> dict[str, Any]:
    with _lock:
        book = load(bid)
        if body.title is not None and body.title.strip():
            book["title"] = body.title.strip()
        if body.characters is not None:
            book["characters"] = [c for c in body.characters if db.get_character(c)]
        for k in ("quality", "bubbles", "chain", "prompt", "size"):
            v = getattr(body, k)
            if v is not None:
                book["settings"][k] = v
        if body.new_seed:
            book["settings"]["seed"] = random.randint(0, 2**31)
        return view(save(book))


@router.delete("/api/colorizer/books/{bid}")
def api_delete(bid: str) -> dict[str, bool]:
    if view(load(bid))["busy"]:
        raise HTTPException(409, "Stop the colouring first.")
    shutil.rmtree(_dir(bid), ignore_errors=True)
    return {"ok": True}


async def _body(request: Request, limit: int) -> bytes:
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(400, f"That file is too big ({limit // (1024 * 1024)} MB max).")
    if not data:
        raise HTTPException(400, "The file was empty.")
    return data


@router.post("/api/colorizer/books/{bid}/pages")
async def api_add_pages(bid: str, request: Request, name: str = "page.png") -> dict[str, Any]:
    load(bid)
    added = await asyncio.to_thread(add_pages, bid, name, await _body(request, MAX_UPLOAD))
    return {"added": len(added), "book": view(load(bid))}


@router.delete("/api/colorizer/books/{bid}/pages/{n}")
def api_remove_page(bid: str, n: int) -> dict[str, Any]:
    with _lock:
        book = load(bid)
        page = next((p for p in book["pages"] if p["n"] == n), None)
        if not page:
            raise HTTPException(404, "No such page.")
        if page["state"] == "working":
            raise HTTPException(409, "That page is being coloured right now.")
        book["pages"] = [p for p in book["pages"] if p["n"] != n]
        for f in (_dir(bid) / "pages" / page["file"], _dir(bid) / "colored" / f"{n:04d}.png",
                  _dir(bid) / "colored" / f"{n:04d}-raw.png"):
            f.unlink(missing_ok=True)
        return view(save(book))


@router.post("/api/colorizer/books/{bid}/refs")
async def api_add_ref(bid: str, request: Request) -> dict[str, Any]:
    load(bid)
    return view(await asyncio.to_thread(add_ref, bid, await _body(request, 40 * 1024 * 1024)))


@router.delete("/api/colorizer/books/{bid}/refs/{ref}")
def api_remove_ref(bid: str, ref: str) -> dict[str, Any]:
    with _lock:
        book = load(bid)
        if ref not in book["refs"]:
            raise HTTPException(404, "No such reference.")
        book["refs"].remove(ref)
        (_dir(bid) / "refs" / ref).unlink(missing_ok=True)
        return view(save(book))


@router.get("/api/colorizer/books/{bid}/refs/{ref}")
def api_ref_file(bid: str, ref: str) -> FileResponse:
    if ref not in load(bid)["refs"]:
        raise HTTPException(404, "No such reference.")
    return FileResponse(_dir(bid) / "refs" / ref, media_type="image/png")


def _thumb(path: Path, size: int) -> Response | FileResponse:
    if not size:
        return FileResponse(path, media_type="image/png")
    from PIL import Image
    im = Image.open(path)
    im.thumbnail((size, size * 2))
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=85)
    return Response(b.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "max-age=60"})


@router.get("/api/colorizer/books/{bid}/pages/{n}")
def api_page_file(bid: str, n: int, which: str = "before", size: int = 0) -> Any:
    page = next((p for p in load(bid)["pages"] if p["n"] == n), None)
    if not page:
        raise HTTPException(404, "No such page.")
    if which == "after":
        if not page.get("colored"):
            raise HTTPException(404, "Not coloured yet.")
        path = _dir(bid) / "colored" / page["colored"]
    else:
        path = _dir(bid) / "pages" / page["file"]
    if not path.exists():
        raise HTTPException(404, "The file is gone.")
    return _thumb(path, max(0, min(size, 2048)))


class ColorIn(BaseModel):
    which: str = Field("rest", pattern="^(first|rest|all)$")
    pages: list[int] = Field(default_factory=list, max_length=MAX_PAGES)
    redo: bool = False


@router.post("/api/colorizer/books/{bid}/color")
async def api_color(bid: str, body: ColorIn) -> dict[str, Any]:
    return start(bid, body.which, body.pages, body.redo or body.which == "all")


@router.get("/api/colorizer/jobs")
def api_jobs() -> list[dict[str, Any]]:
    return [j for j in manager.list() if j["kit"] in ("colorizer", "colorizer_small")]


@router.post("/api/colorizer/jobs/{jid}/cancel")
def api_cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}


@router.get("/api/colorizer/books/{bid}/download")
def api_download(bid: str, fmt: str = "zip", originals: bool = False) -> Response:
    from PIL import Image
    book = load(bid)
    done = [p for p in book["pages"] if p.get("colored") and (_dir(bid) / "colored" / p["colored"]).exists()]
    if not done:
        raise HTTPException(400, "No coloured pages yet.")
    safe = re.sub(r"[^A-Za-z0-9 _-]+", "", book["title"]).strip().replace(" ", "_")[:60] or "chapter"
    if fmt == "pdf":
        from .comic import pdf_bytes
        ims = [Image.open(_dir(bid) / "colored" / p["colored"]).convert("RGB") for p in done]
        return Response(pdf_bytes(ims), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{safe}.pdf"'})
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED if fmt == "cbz" else zipfile.ZIP_DEFLATED) as z:
        for i, p in enumerate(done, 1):
            z.write(_dir(bid) / "colored" / p["colored"], f"{i:03d}.png")
            if originals and fmt != "cbz":
                z.write(_dir(bid) / "pages" / p["file"], f"originals/{i:03d}.png")
    ext = "cbz" if fmt == "cbz" else "zip"
    return Response(b.getvalue(), media_type="application/vnd.comicbook+zip" if ext == "cbz" else "application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.{ext}"'})
