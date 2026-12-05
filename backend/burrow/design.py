"""v0.69.0 Design kit.

- Logo and vector maker: the picture model draws logo ideas (flat, simple, on white), and any picture turns into a
  clean SVG (scales to any size) plus a logo pack (app icons, favicon).
- Font maker: print a sheet, write the letters by hand (or draw them in Burrow), and get a real font file (.ttf)
  you can install on Windows.
- Animated intro maker: a short title intro (fade, zoom, slide, typewriter or glitch) with an optional whoosh.
- Stream kit: starting soon, be right back, offline and ending screens, a webcam frame, an overlay, panels and an
  alert box in one ZIP, in matching colours.
- Sticker and emote pack: pictures cut out, outlined and sized for Twitch, Discord, WhatsApp and Telegram, and new
  expressions of a character drawn by the picture model (same look every time).

Everything except drawing new pictures runs on the processor.
"""

from __future__ import annotations

import io
import json
import re
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()


def design_dir() -> Path:
    d = config.DATA_DIR / "design"
    (d / "fonts").mkdir(parents=True, exist_ok=True)
    return d


def _zip(files: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


def _png(im: Any) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _zip_response(files: dict[str, bytes], name: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9 _-]", "", name).strip() or "burrow"
    return Response(_zip(files), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.zip"'})


def _font(size: int, bold: bool = True) -> Any:
    from PIL import ImageFont
    for name in (["DejaVuSans-Bold.ttf", "arialbd.ttf", "segoeuib.ttf"] if bold else ["DejaVuSans.ttf", "arial.ttf", "segoeui.ttf"]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _hex(c: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    c = (c or "").lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if re.fullmatch(r"[0-9a-fA-F]{6}", c) else fallback  # type: ignore[return-value]


def palette(im: Any, n: int = 4) -> list[tuple[int, int, int]]:
    """The main colours of a picture, most used first (greys and near-white left to the end)."""
    import cv2
    small = np.asarray(im.convert("RGB").resize((96, 96))).reshape(-1, 3).astype(np.float32)
    k = min(n + 2, len(small))
    _c, labels, centers = cv2.kmeans(small, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 3,
                                     cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=k)
    cols = [tuple(int(v) for v in centers[i]) for i in np.argsort(-counts)]
    sat = [max(c) - min(c) for c in cols]
    order = sorted(range(len(cols)), key=lambda i: (sat[i] < 30, -counts[np.argsort(-counts)[i]]))
    return [cols[i] for i in order][:n]  # type: ignore[misc]


# ---------------------------------------------------------------------------------------------- logos and vectors

LOGO_STYLES = {
    "flat": "flat vector logo, simple bold shapes, two or three colours",
    "mascot": "mascot logo, cute character, bold outline, flat colours",
    "emblem": "emblem badge logo, circular, bold shapes, flat colours",
    "letter": "lettermark logo, one stylised letter, bold geometric shapes",
    "line": "minimal line art logo, single thick line, monoline icon",
    "pixel": "pixel art logo icon, crisp pixels, limited palette",
}
LOGO_TAIL = ", centered, plain white background, no text, no watermark, professional graphic design, high contrast"
LOGO_NEG = "photo, realistic, gradient, shadow, 3d render, blurry, noisy, busy background, text, letters, watermark"


class LogoIn(BaseModel):
    idea: str = Field(..., min_length=2, max_length=400)
    style: str = Field("flat", max_length=20)
    colors: str = Field("", max_length=80)
    count: int = Field(4, ge=1, le=8)
    model_id: str = ""


@router.post("/api/design/logo")
async def logo(body: LogoIn) -> dict[str, Any]:
    from .main import ImageJobIn, start_image_job
    from .studio import _default_model
    style = LOGO_STYLES.get(body.style, LOGO_STYLES["flat"])
    colors = f", colours: {body.colors.strip()}" if body.colors.strip() else ""
    return await start_image_job(ImageJobIn(model_id=body.model_id or _default_model(), width=1024, height=1024,
                                            prompt=f"{style}, {body.idea.strip()}{colors}{LOGO_TAIL}",
                                            negative=LOGO_NEG, batch=body.count))


def vectorize(im: Any, colors: int = 6, detail: float = 0.6, drop_white: bool = True, max_side: int = 768) -> str:
    """A picture as an SVG: a few flat colours, each traced into smooth shapes (holes kept)."""
    import cv2
    pic = im.convert("RGBA")
    pic.thumbnail((max_side, max_side))
    a = np.asarray(pic)
    rgb = cv2.bilateralFilter(np.ascontiguousarray(a[..., :3]), 7, 40, 7)
    alpha = a[..., 3] > 127
    h, w = alpha.shape
    pts = rgb[alpha].reshape(-1, 3).astype(np.float32)
    if not len(pts):
        raise HTTPException(400, "That picture is empty.")
    k = max(2, min(colors, 16, len(pts)))
    _c, lab, centers = cv2.kmeans(pts, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5), 3,
                                  cv2.KMEANS_PP_CENTERS)
    labels = np.full((h, w), -1, np.int32)
    labels[alpha] = lab.ravel()
    lab8 = (labels + 1).astype(np.uint8)
    lab8 = cv2.medianBlur(lab8, 5)  # no specks
    eps = max(0.4, 2.2 * (1 - detail))
    min_area = max(4.0, (h * w) * 0.00004 * (1.2 - detail))
    counts = [(int((lab8 == i + 1).sum()), i) for i in range(k)]
    paths = []
    for _n, i in sorted(counts, reverse=True):  # biggest areas first, details on top
        col = tuple(int(v) for v in centers[i])
        if drop_white and min(col) > 235:
            continue
        mask = ((lab8 == i + 1) * 255).astype(np.uint8)
        found, hier = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if hier is None:
            continue
        d = []
        for c in found:
            if abs(cv2.contourArea(c)) < min_area:
                continue
            c = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
            if len(c) < 3:
                continue
            d.append("M" + " L".join(f"{x} {y}" for x, y in c) + "Z")
        if d:
            paths.append(f'<path fill="#{col[0]:02x}{col[1]:02x}{col[2]:02x}" fill-rule="evenodd" d="{" ".join(d)}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            + "".join(paths) + "</svg>")


class VectorIn(BaseModel):
    colors: int = Field(6, ge=2, le=16)
    detail: float = Field(0.6, ge=0, le=1)
    drop_white: bool = True


@router.post("/api/design/{iid}/vector")
def api_vector(iid: str, body: VectorIn) -> Response:
    from .studio import _img
    _im, pic = _img(iid)
    svg = vectorize(pic, body.colors, body.detail, body.drop_white)
    return Response(svg, media_type="image/svg+xml", headers={"Content-Disposition": 'inline; filename="logo.svg"',
                                                                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


ICON_SIZES = (16, 32, 48, 64, 128, 180, 192, 256, 512, 1024)


@router.post("/api/design/{iid}/logo-pack")
def api_logo_pack(iid: str, body: VectorIn) -> Response:
    from PIL import Image

    from . import cutout
    from .studio import _img
    _im, pic = _img(iid)
    pic = pic.convert("RGBA")
    if body.drop_white and cutout.fetch():
        pic.putalpha(cutout.mask(pic.convert("RGB")))
    box = pic.getchannel("A").getbbox() or (0, 0, pic.width, pic.height)
    pic = pic.crop(box)
    side = max(pic.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(pic, ((side - pic.width) // 2, (side - pic.height) // 2))
    files: dict[str, bytes] = {"logo.svg": vectorize(pic, body.colors, body.detail, body.drop_white).encode()}
    for s in ICON_SIZES:
        files[f"png/logo-{s}.png"] = _png(sq.resize((s, s), Image.LANCZOS))
    ico = io.BytesIO()
    sq.resize((256, 256), Image.LANCZOS).save(ico, "ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])
    files["favicon.ico"] = ico.getvalue()
    files["README.txt"] = (b"logo.svg: scales to any size (use it for print and websites).\r\n"
                           b"png/: square sizes for app icons and profile pictures (180 = Apple, 192/512 = Android).\r\n"
                           b"favicon.ico: the little icon in a browser tab.\r\n")
    return _zip_response(files, "logo-pack")


# ---------------------------------------------------------------------------------------------- font maker

GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,!?'\"-:;()&@#$%+/"
COLS, ROWS = 8, 10
MM = 8  # pixels per millimetre when a sheet is read
SHEET = {"w": 210.0, "h": 297.0, "left": 15.0, "top": 40.0, "cell": 22.5, "marker": 8.0}
BASELINE = 0.72  # of the cell, from the top
UNITS = 1100  # one cell in font units (1000 per em)


def _marker_centres() -> list[tuple[float, float]]:
    s = SHEET
    gw, gh = s["cell"] * COLS, s["cell"] * ROWS
    m = s["marker"]
    x0, y0, x1, y1 = s["left"] - m, s["top"] - m, s["left"] + gw + m, s["top"] + gh + m
    return [(x0 + m / 2, y0 + m / 2), (x1 - m / 2, y0 + m / 2), (x1 - m / 2, y1 - m / 2), (x0 + m / 2, y1 - m / 2)]


def template_pdf(name: str = "My handwriting") -> bytes:
    from fpdf import FPDF
    s = SHEET
    pdf = FPDF("P", "mm", "A4")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 15)
    pdf.set_xy(15, 12)
    pdf.cell(0, 8, f"Burrow font sheet: {name}"[:70])
    pdf.set_font("helvetica", "", 9)
    pdf.set_xy(15, 20)
    pdf.multi_cell(180, 4.5, "Write each letter big inside its box with a black pen or marker, sitting on the dotted line "
                             "(tails of g, j, p, q, y go below it). Then take a straight photo or scan of the whole page "
                             "with all four black squares in view, and add it in Burrow (Design, Font maker).")
    pdf.set_fill_color(0, 0, 0)
    for cx, cy in _marker_centres():
        pdf.rect(cx - s["marker"] / 2, cy - s["marker"] / 2, s["marker"], s["marker"], "F")
    pdf.set_draw_color(190, 190, 190)
    pdf.set_line_width(0.2)
    for i, ch in enumerate(GLYPHS):
        r, c = divmod(i, COLS)
        x, y = s["left"] + c * s["cell"], s["top"] + r * s["cell"]
        pdf.rect(x, y, s["cell"], s["cell"])
        pdf.set_text_color(185, 185, 185)
        pdf.set_font("helvetica", "", 7)
        pdf.set_xy(x + 0.8, y + 0.6)
        pdf.cell(4, 3, ch)
        pdf.set_dash_pattern(dash=0.6, gap=0.8)
        pdf.line(x + 1.5, y + s["cell"] * BASELINE, x + s["cell"] - 1.5, y + s["cell"] * BASELINE)
        pdf.set_dash_pattern()
    return bytes(pdf.output())


@router.get("/api/design/font/template.pdf")
def api_template(name: str = "My handwriting") -> Response:
    return Response(template_pdf(name[:60]), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="burrow-font-sheet.pdf"'})


def find_markers(gray: np.ndarray) -> list[tuple[float, float]] | None:
    """The four black corner squares of a photographed sheet: top-left, top-right, bottom-right, bottom-left."""
    import cv2
    h, w = gray.shape
    _t, bw = cv2.threshold(cv2.GaussianBlur(gray, (5, 5), 0), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    found, _h = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    squares = []
    for c in found:
        area = cv2.contourArea(c)
        if area < h * w * 0.0004:
            continue
        x, y, cw, ch = cv2.boundingRect(c)
        if not (0.7 < cw / max(ch, 1) < 1.4) or area < 0.8 * cw * ch:
            continue
        squares.append((x + cw / 2, y + ch / 2, area))
    if len(squares) < 4:
        return None
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    out = []
    for cx, cy in corners:
        best = min(squares, key=lambda s: (s[0] - cx) ** 2 + (s[1] - cy) ** 2)
        out.append((best[0], best[1]))
    return out if len({(round(x), round(y)) for x, y in out}) == 4 else None


def cells_from_sheet(data: bytes) -> dict[str, np.ndarray]:
    import cv2
    arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if arr is None:
        raise HTTPException(400, "That picture couldn't be read.")
    if max(arr.shape) > 4000:
        f = 4000 / max(arr.shape)
        arr = cv2.resize(arr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    got = find_markers(arr)
    if not got:
        raise HTTPException(400, "Burrow couldn't find the four black squares. Take the photo straight on, with the whole "
                                 "page in view and good light.")
    dst = np.float32([[x * MM, y * MM] for x, y in _marker_centres()])
    M = cv2.getPerspectiveTransform(np.float32(got), dst)
    flat = cv2.warpPerspective(arr, M, (int(SHEET["w"] * MM), int(SHEET["h"] * MM)), borderValue=255)
    cells = {}
    s = SHEET
    inset = int(1.2 * MM)
    size = int(s["cell"] * MM)
    for i, ch in enumerate(GLYPHS):
        r, c = divmod(i, COLS)
        x, y = int((s["left"] + c * s["cell"]) * MM), int((s["top"] + r * s["cell"]) * MM)
        cell = flat[y:y + size, x:x + size].copy()
        cell[:inset, :] = 255
        cell[-inset:, :] = 255
        cell[:, :inset] = 255
        cell[:, -inset:] = 255
        cell[: int(4 * MM), : int(5 * MM)] = 255  # the little printed letter
        cells[ch] = cell
    return cells


def ink(cell: np.ndarray) -> np.ndarray:
    """Dark pen strokes (the light grey guide lines and letters drop out)."""
    import cv2
    g = cv2.GaussianBlur(cell, (3, 3), 0)
    m = (g < min(120, int(np.median(g)) - 60)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m)
    keep = np.zeros_like(m)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] >= max(6, m.size * 0.0004):
            keep[lab == i] = 255
    return keep


def glyph_contours(mask: np.ndarray) -> tuple[list[list[tuple[int, int]]], tuple[int, int]]:
    """Outlines in font units (y up, baseline at 0), outer shapes clockwise and holes the other way, as TrueType
    wants. Also the left and right edge of the ink."""
    import cv2
    h = mask.shape[0]
    scale = UNITS / h
    found, hier = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    xs = []
    if hier is None:
        return [], (0, 0)
    for k, c in enumerate(found):
        if cv2.contourArea(c) < 4:
            continue
        c = cv2.approxPolyDP(c, max(0.8, h / 220), True).reshape(-1, 2)
        if len(c) < 3:
            continue
        pts = [(int(round(x * scale)), int(round((h * BASELINE - y) * scale))) for x, y in c]
        area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True))
        is_hole = hier[0][k][3] != -1
        clockwise = area < 0
        if clockwise == is_hole:
            pts.reverse()
        out.append(pts)
        xs += [p[0] for p in pts]
    return out, ((min(xs), max(xs)) if xs else (0, 0))


def build_font(name: str, masks: dict[str, np.ndarray]) -> bytes:
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    fam = re.sub(r"[^A-Za-z0-9 ]", "", name).strip()[:40] or "My Handwriting"
    order = [".notdef", "space"]
    cmap = {32: "space"}
    glyphs: dict[str, Any] = {}
    metrics: dict[str, tuple[int, int]] = {}
    pen = TTGlyphPen(None)
    glyphs[".notdef"] = pen.glyph()
    metrics[".notdef"] = (500, 0)
    glyphs["space"] = TTGlyphPen(None).glyph()
    metrics["space"] = (320, 0)
    widths = []
    for ch, m in masks.items():
        contours, (lo, hi) = glyph_contours(m)
        if not contours:
            continue
        gname = f"uni{ord(ch):04X}"
        pen = TTGlyphPen(None)
        side = 60
        for pts in contours:
            pen.moveTo((pts[0][0] - lo + side, pts[0][1]))
            for x, y in pts[1:]:
                pen.lineTo((x - lo + side, y))
            pen.closePath()
        glyphs[gname] = pen.glyph()
        adv = hi - lo + 2 * side
        metrics[gname] = (adv, side)
        widths.append(adv)
        order.append(gname)
        cmap[ord(ch)] = gname
    if len(order) < 3:
        raise HTTPException(400, "Burrow couldn't find any letters. Write them darker and bigger.")
    metrics["space"] = (int(np.median(widths) * 0.45) if widths else 320, 0)
    asc, desc = int(UNITS * BASELINE), -int(UNITS * (1 - BASELINE))
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=asc, descent=desc)
    fb.setupNameTable({"familyName": fam, "styleName": "Regular", "uniqueFontIdentifier": f"Burrow:{fam}:{int(time.time())}",
                       "fullName": f"{fam} Regular", "psName": fam.replace(" ", "") + "-Regular", "version": "Version 1.0"})
    fb.setupOS2(sTypoAscender=asc, sTypoDescender=desc, usWinAscent=asc, usWinDescent=-desc, achVendID="BURW")
    fb.setupPost()
    b = io.BytesIO()
    fb.save(b)
    return b.getvalue()


def _fonts() -> list[dict[str, Any]]:
    return list(db.get_setting("design_fonts", []) or [])


def _save_font(name: str, data: bytes, count: int) -> dict[str, Any]:
    fid = uuid.uuid4().hex[:12]
    (design_dir() / "fonts" / f"{fid}.ttf").write_bytes(data)
    f = {"id": fid, "name": name[:60] or "My handwriting", "glyphs": count, "at": time.time()}
    db.set_setting("design_fonts", [*_fonts(), f][-100:])
    return f


class SheetIn(BaseModel):
    name: str = Field("My handwriting", max_length=60)
    data: str  # a photo of the filled sheet (data: URL)


@router.post("/api/design/font/sheet")
def api_font_sheet(body: SheetIn) -> dict[str, Any]:
    from .studio import _data
    masks = {ch: ink(c) for ch, c in cells_from_sheet(_data(body.data)).items()}
    masks = {ch: m for ch, m in masks.items() if m.any()}
    return _save_font(body.name, build_font(body.name, masks), len(masks)) | {"found": "".join(masks)}


class DrawnIn(BaseModel):
    name: str = Field("My letters", max_length=60)
    glyphs: dict[str, str] = Field(..., max_length=len(GLYPHS))  # character -> drawing (data: URL, square, baseline 72%)


@router.post("/api/design/font/drawn")
def api_font_drawn(body: DrawnIn) -> dict[str, Any]:
    import cv2

    from .studio import _data
    masks = {}
    for ch, raw in body.glyphs.items():
        if len(ch) != 1 or ch not in GLYPHS:
            continue
        arr = cv2.imdecode(np.frombuffer(_data(raw), np.uint8), cv2.IMREAD_UNCHANGED)
        if arr is None:
            continue
        if arr.ndim == 3 and arr.shape[2] == 4:  # strokes drawn on a see-through canvas
            m = (arr[..., 3] > 100).astype(np.uint8) * 255
        else:
            g = arr if arr.ndim == 2 else cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
            m = (g < 128).astype(np.uint8) * 255
        if m.any():
            masks[ch] = m
    return _save_font(body.name, build_font(body.name, masks), len(masks))


@router.get("/api/design/fonts")
def api_fonts() -> list[dict[str, Any]]:
    return list(reversed(_fonts()))


def _font_file(fid: str) -> Path:
    p = design_dir() / "fonts" / f"{Path(fid).name}.ttf"
    if not p.exists():
        raise HTTPException(404, "That font is gone.")
    return p


@router.get("/api/design/fonts/{fid}.ttf")
def api_font_file(fid: str) -> FileResponse:
    f = next((x for x in _fonts() if x["id"] == fid), {"name": "font"})
    return FileResponse(_font_file(fid), media_type="font/ttf", filename=re.sub(r"[^A-Za-z0-9 _-]", "", f["name"]) + ".ttf")


@router.get("/api/design/fonts/{fid}/preview")
def api_font_preview(fid: str, text: str = "The quick brown fox jumps over the lazy dog 0123456789") -> Response:
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(str(_font_file(fid)), 56)
    lines = [text[i:i + 28] for i in range(0, min(len(text), 140), 28)]
    im = Image.new("RGB", (1000, 30 + 80 * len(lines)), (255, 255, 255))
    d = ImageDraw.Draw(im)
    for k, ln in enumerate(lines):
        d.text((20, 15 + 80 * k), ln, font=font, fill=(20, 20, 20))
    return Response(_png(im), media_type="image/png")


@router.delete("/api/design/fonts/{fid}")
def api_font_delete(fid: str) -> dict[str, bool]:
    _font_file(fid).unlink(missing_ok=True)
    db.set_setting("design_fonts", [f for f in _fonts() if f["id"] != fid])
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- animated intros

class IntroIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=60)
    subtitle: str = Field("", max_length=80)
    image_id: str = ""  # a logo or picture (optional)
    style: str = Field("zoom", pattern=r"^(fade|zoom|slide|type|glitch)$")
    background: str = Field("#14121a", max_length=7)
    color: str = Field("#ffffff", max_length=7)
    accent: str = Field("", max_length=7)
    seconds: float = Field(4, ge=2, le=10)
    shape: str = Field("wide", pattern=r"^(wide|tall|square)$")
    sound: bool = True


def _ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


def whoosh(seconds: float, sr: int = 44100, hit_at: float = 0.6) -> np.ndarray:
    """A rising whoosh into a soft low hit, made from noise (no files needed)."""
    n = int(seconds * sr)
    rng = np.random.default_rng(7)
    t = np.arange(n) / sr
    noise = rng.standard_normal(n).astype(np.float32)
    spec = np.fft.rfft(noise)
    f = np.fft.rfftfreq(n, 1 / sr)
    spec *= 1 / np.maximum(1, f / 300) ** 0.6
    noise = np.fft.irfft(spec, n).astype(np.float32)
    env = np.clip(t / hit_at, 0, 1) ** 2 * (t < hit_at) + np.exp(-(t - hit_at) * 9) * (t >= hit_at) * 0.6
    boom = np.sin(2 * np.pi * 55 * t) * np.exp(-np.maximum(0, t - hit_at) * 5) * (t >= hit_at)
    y = noise / (np.abs(noise).max() + 1e-6) * env * 0.5 + boom * 0.6
    y /= max(1e-6, float(np.abs(y).max())) / 0.8
    return np.vstack([y, y]).astype(np.float32)


def intro_frames(body: IntroIn, logo: Any = None, fps: int = 30) -> Any:
    from PIL import Image, ImageDraw, ImageFilter
    W, H = {"wide": (1920, 1080), "tall": (1080, 1920), "square": (1080, 1080)}[body.shape]
    bg, fg = _hex(body.background, (20, 18, 26)), _hex(body.color, (255, 255, 255))
    accent = _hex(body.accent, palette(logo, 1)[0] if logo is not None else (255, 120, 60))
    title_font = _font(int(min(W, H) * 0.11))
    sub_font = _font(int(min(W, H) * 0.045), bold=False)
    if logo is not None:
        logo = logo.convert("RGBA")
        logo.thumbnail((int(min(W, H) * 0.32), int(min(W, H) * 0.32)))
    total = int(body.seconds * fps)
    rng = np.random.default_rng(3)
    for n in range(total):
        t = n / fps
        p = _ease(t / min(1.2, body.seconds * 0.4))  # the way in
        out = 1 - _ease((t - (body.seconds - 0.6)) / 0.6) if t > body.seconds - 0.6 else 1.0  # fade at the end
        im = Image.new("RGB", (W, H), bg)
        # a soft accent glow behind
        r = int(min(W, H) * (0.25 + 0.15 * p))
        glow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(glow).ellipse((W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r), fill=int(90 * p))
        glow = glow.filter(ImageFilter.GaussianBlur(r / 2))
        im = Image.composite(Image.new("RGB", (W, H), accent), im, glow)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        title = body.title
        if body.style == "type":
            title = title[: int(len(title) * min(1, t / max(0.5, body.seconds * 0.5)))]
        tw = ld.textlength(body.title, font=title_font)
        ty = H / 2 + (min(W, H) * 0.12 if logo is not None else -min(W, H) * 0.06)
        tx = (W - tw) / 2
        if body.style == "slide":
            tx -= (1 - p) * W * 0.6
        ld.text((tx, ty), title, font=title_font, fill=(*fg, 255))
        if body.subtitle:
            sp = _ease((t - 0.6) / 0.8)
            sw = ld.textlength(body.subtitle, font=sub_font)
            ld.text(((W - sw) / 2, ty + min(W, H) * 0.14), body.subtitle, font=sub_font, fill=(*fg, int(220 * sp)))
            ld.rectangle(((W - sw * sp) / 2, ty + min(W, H) * 0.13, (W + sw * sp) / 2, ty + min(W, H) * 0.133), fill=(*accent, 255))
        if logo is not None:
            lx, ly = (W - logo.width) // 2, int(H / 2 - logo.height - min(W, H) * 0.02)
            if body.style == "slide":
                lx += int((1 - p) * W * 0.6)
            layer.alpha_composite(logo, (lx, ly))
        if body.style == "zoom":
            s = 0.6 + 0.4 * p
            small = layer.resize((max(1, int(W * s)), max(1, int(H * s))))
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            layer.alpha_composite(small, ((W - small.width) // 2, (H - small.height) // 2))
        alpha = p if body.style in ("fade", "zoom") else 1.0
        if body.style == "glitch" and t < 1.2:
            arr = np.asarray(layer).copy()
            for _ in range(6):  # a few rows shifted sideways
                y0 = int(rng.integers(0, H - 40))
                tall = int(rng.integers(4, 30))
                arr[y0:y0 + tall] = np.roll(arr[y0:y0 + tall], int(rng.integers(-60, 60)), axis=1)
            layer = Image.fromarray(arr)
            alpha = 1.0 if rng.random() > 0.15 else 0.4
        a = layer.getchannel("A").point(lambda v, k=alpha * out: int(v * k))
        layer.putalpha(a)
        base = im.convert("RGBA")
        base.alpha_composite(layer)
        if out < 1:
            base = Image.blend(Image.new("RGBA", (W, H), (*bg, 255)), base, out)
        yield base.convert("RGB")


def make_intro(j: dict[str, Any], body: IntroIn) -> dict[str, Any]:
    from . import avstudio, media
    from .studio import _img
    logo = _img(body.image_id)[1] if body.image_id else None
    total = int(body.seconds * 30)

    def pics() -> Any:
        for n, f in enumerate(intro_frames(body, logo)):
            avstudio._check(j)
            j.update(progress=n / total, status=f"Frame {n + 1} of {total}")
            yield f
    out = avstudio._out(f"{uuid.uuid4().hex[:12]}.mp4")
    media.write_video(out, pics(), 30, whoosh(body.seconds) if body.sound else None, 44100, crf=18)
    return avstudio._remember("video", f"Intro: {body.title}", [out])


@router.post("/api/design/intro")
async def api_intro(body: IntroIn) -> dict[str, Any]:
    from . import avstudio
    j = avstudio._job("Animated intro")
    avstudio._run(j, make_intro, body)
    return j


# ---------------------------------------------------------------------------------------------- stream kit

class StreamIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    image_id: str = ""  # art or a logo for the background and colours (optional)
    accent: str = Field("", max_length=7)
    background: str = Field("", max_length=7)
    panels: list[str] = Field(["About me", "Schedule", "Rules", "Support", "Socials"], max_length=10)
    socials: str = Field("", max_length=120)


def _screen(W: int, H: int, art: Any, bg: tuple[int, int, int], accent: tuple[int, int, int], big: str, small: str) -> Any:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    im = Image.new("RGB", (W, H), bg)
    if art is not None:
        back = ImageOps.fit(art.convert("RGB"), (W, H)).filter(ImageFilter.GaussianBlur(18))
        im = Image.blend(im, back, 0.45)
    d = ImageDraw.Draw(im)
    f1, f2 = _font(int(H * 0.11)), _font(int(H * 0.035), bold=False)
    w1 = d.textlength(big, font=f1)
    d.text(((W - w1) / 2, H * 0.40), big, font=f1, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
    d.rectangle(((W - w1) / 2, H * 0.40 + H * 0.135, (W + w1) / 2, H * 0.40 + H * 0.145), fill=accent)
    if small:
        w2 = d.textlength(small, font=f2)
        d.text(((W - w2) / 2, H * 0.60), small, font=f2, fill=(235, 235, 235))
    return im


def stream_kit(body: StreamIn) -> dict[str, bytes]:
    from PIL import Image, ImageDraw, ImageOps

    from .studio import _img
    art = _img(body.image_id)[1] if body.image_id else None
    cols = palette(art, 3) if art is not None else []
    accent = _hex(body.accent, cols[0] if cols else (255, 120, 60))
    bg = _hex(body.background, tuple(int(c * 0.25) for c in (cols[1] if len(cols) > 1 else (60, 50, 80))))  # type: ignore[arg-type]
    W, H = 1920, 1080
    files: dict[str, bytes] = {}
    for fname, big, small in (("starting-soon", "Starting soon", body.name), ("be-right-back", "Be right back", body.name),
                              ("offline", "Offline", body.socials or body.name), ("ending", "Thanks for watching", body.socials or body.name)):
        files[f"screens/{fname}.png"] = _png(_screen(W, H, art, bg, accent, big, small))
    # overlay: a frame line along the bottom with the name, and a webcam box in the corner (see-through middle)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    cam = (W - 520, H - 340, W - 40, H - 70)
    d.rounded_rectangle(cam, 18, outline=(*accent, 255), width=8)
    d.rectangle((0, H - 56, W, H), fill=(*bg, 230))
    d.rectangle((0, H - 56, W, H - 52), fill=(*accent, 255))
    d.text((32, H - 46), body.name, font=_font(34), fill=(255, 255, 255, 255))
    if body.socials:
        f = _font(26, bold=False)
        d.text((W - 40 - d.textlength(body.socials, font=f), H - 42), body.socials, font=f, fill=(230, 230, 230, 255))
    files["overlay.png"] = _png(ov)
    webcam = Image.new("RGBA", (640, 360), (0, 0, 0, 0))
    ImageDraw.Draw(webcam).rounded_rectangle((4, 4, 635, 355), 20, outline=(*accent, 255), width=8)
    files["webcam-frame.png"] = _png(webcam)
    alert = Image.new("RGBA", (800, 220), (0, 0, 0, 0))
    ad = ImageDraw.Draw(alert)
    ad.rounded_rectangle((0, 0, 799, 219), 28, fill=(*bg, 235), outline=(*accent, 255), width=6)
    if art is not None:
        thumb = ImageOps.fit(art.convert("RGBA"), (170, 170))
        alert.alpha_composite(thumb, (25, 25))
    ad.text((220, 50), "New follower!", font=_font(54), fill=(255, 255, 255, 255))
    ad.text((222, 125), "{name}", font=_font(40, bold=False), fill=(*accent, 255))
    files["alert-box.png"] = _png(alert)
    for p in body.panels:
        if not p.strip():
            continue
        pan = Image.new("RGB", (320, 100), bg)
        pd = ImageDraw.Draw(pan)
        pd.rectangle((0, 92, 320, 100), fill=accent)
        f = _font(34)
        pd.text(((320 - pd.textlength(p[:16], font=f)) / 2, 26), p[:16], font=f, fill=(255, 255, 255))
        files[f"panels/{re.sub(r'[^a-z0-9]+', '-', p.lower()).strip('-') or 'panel'}.png"] = _png(pan)
    files["colours.json"] = json.dumps({"accent": "#%02x%02x%02x" % accent, "background": "#%02x%02x%02x" % bg}).encode()
    files["README.txt"] = (b"In OBS: add each screen as an Image source on its own scene (Starting soon, Be right back, Offline, "
                           b"Ending). Put overlay.png above your game and webcam on the main scene; line your webcam up with "
                           b"the box in the corner. alert-box.png is for your alerts tool ({name} is where the name goes). "
                           b"Panels go under your Twitch channel's About tab.\r\n")
    return files


@router.post("/api/design/stream-kit")
def api_stream_kit(body: StreamIn) -> Response:
    return _zip_response(stream_kit(body), f"{body.name} stream kit")


@router.post("/api/design/stream-kit/preview")
def api_stream_preview(body: StreamIn) -> Response:
    files = stream_kit(body)
    return Response(files["screens/starting-soon.png"], media_type="image/png")


# ---------------------------------------------------------------------------------------------- stickers and emotes

def sticker(pic: Any, outline: int = 0, cut: bool = True) -> Any:
    """Cut out, outlined in white like a real sticker, cropped and centred on a square."""
    import cv2
    from PIL import Image

    from . import cutout
    rgba = pic.convert("RGBA")
    if cut and cutout.fetch():
        rgba.putalpha(cutout.mask(pic.convert("RGB")))
    a = np.asarray(rgba.getchannel("A"))
    if outline:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * outline + 1, 2 * outline + 1))
        grown = cv2.dilate((a > 40).astype(np.uint8) * 255, k)
        grown = cv2.GaussianBlur(grown, (3, 3), 0)
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 0))
        white.putalpha(Image.fromarray(grown))
        white.alpha_composite(rgba)
        rgba = white
    box = rgba.getchannel("A").getbbox()
    if box:
        rgba = rgba.crop(box)
    side = int(max(rgba.size) * 1.06)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.alpha_composite(rgba, ((side - rgba.width) // 2, (side - rgba.height) // 2))
    return sq


class PackIn(BaseModel):
    image_ids: list[str] = Field(..., min_length=1, max_length=50)
    kind: str = Field("both", pattern=r"^(emote|sticker|both)$")
    cut: bool = True
    name: str = Field("my-pack", max_length=40)


@router.post("/api/design/pack")
def api_pack(body: PackIn) -> Response:
    from PIL import Image

    from .studio import _img
    files: dict[str, bytes] = {}
    for n, iid in enumerate(body.image_ids, 1):
        _im, pic = _img(iid)
        if max(pic.size) > 1600:
            pic.thumbnail((1600, 1600))
        if body.kind in ("emote", "both"):
            e = sticker(pic, 0, body.cut)
            for s in (112, 56, 28):
                files[f"twitch/{n:02d}-{s}.png"] = _png(e.resize((s, s), Image.LANCZOS))
            files[f"discord/{n:02d}.png"] = _png(e.resize((128, 128), Image.LANCZOS))
        if body.kind in ("sticker", "both"):
            s = sticker(pic, max(6, max(pic.size) // 60), body.cut).resize((512, 512), Image.LANCZOS)
            files[f"stickers/{n:02d}.png"] = _png(s)
            b = io.BytesIO()
            s.save(b, "WEBP", quality=90)
            files[f"stickers-webp/{n:02d}.webp"] = b.getvalue()
    files["README.txt"] = (b"twitch/: upload the 112, 56 and 28 sizes for each emote.\r\ndiscord/: 128 x 128 emoji.\r\n"
                           b"stickers/: 512 x 512 with a white edge (Telegram, Discord stickers).\r\n"
                           b"stickers-webp/: the same for WhatsApp sticker apps.\r\n")
    return _zip_response(files, body.name)


EXPRESSIONS = {"happy": "big happy smile", "laugh": "laughing, eyes closed, mouth open", "love": "heart eyes, blushing",
               "sad": "sad, teary eyes", "angry": "angry, puffed cheeks", "surprised": "surprised, wide eyes, open mouth",
               "think": "thinking, hand on chin", "cool": "smug grin, sunglasses", "sleepy": "sleepy, yawning",
               "wave": "waving hello, smiling", "thumbs": "thumbs up, wink", "cry": "crying a lot, comedic tears"}


class ExpressionsIn(BaseModel):
    character_id: str
    expressions: list[str] = Field(..., min_length=1, max_length=12)
    chibi: bool = True
    model_id: str = ""


@router.post("/api/design/expressions")
async def api_expressions(body: ExpressionsIn) -> dict[str, Any]:
    from .main import ImageJobIn, start_image_job
    from .studio import _default_model
    if not db.get_character(body.character_id):
        raise HTTPException(404, "Character not found.")
    jobs = []
    model = body.model_id or _default_model()
    for e in body.expressions:
        if e not in EXPRESSIONS:
            continue
        look = "chibi, sticker style, " if body.chibi else "sticker style, "
        jobs.append(await start_image_job(ImageJobIn(
            model_id=model, character_ids=[body.character_id], width=1024, height=1024,
            prompt=f"{look}upper body, {EXPRESSIONS[e]}, thick clean outline, plain white background, simple, centered",
            negative="busy background, text, watermark, extra people, cropped head")))
    if not jobs:
        raise HTTPException(400, "Pick at least one expression.")
    return {"jobs": [j["id"] for j in jobs]}


@router.get("/api/design/options")
def api_options() -> dict[str, Any]:
    return {"logo_styles": list(LOGO_STYLES), "expressions": EXPRESSIONS, "glyphs": GLYPHS}
