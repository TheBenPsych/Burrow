"""Comic page maker (v0.36.0): a story's pictures laid out as comic pages, with narration boxes, saved as a PDF.

The panels are the pictures already in a story chat (or every chat of a project), in story order. Each panel gets a
caption: the story's words right after the picture, cut to a sentence or two, which the user can change or clear.
Speech bubbles come from the lettering tool (Add words), whose lettered pictures replace the originals in the chat.

Layout: a row holds one wide picture or two narrower ones. Rows fill each page top to bottom, and the panels are
cropped a little (never more than about a quarter) so the page has no big empty gaps, like a printed comic.

Everything runs on the processor with Pillow. The graphics card is never used.
"""

from __future__ import annotations

import io
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

DPI = 150
PAGES = {"a4": (1240, 1754), "letter": (1275, 1650), "phone": (1080, 1920)}
MARGIN = 48
GUTTER = 22
BORDER = 5
TITLE_H = 120
TALL_CAP = 0.62  # a row is never taller than this part of the page (a lone tall picture is centred instead)
MAX_STRETCH = 1.3  # rows may grow this much to fill a page (the panels are cropped to fit)
MAX_PANELS = 120
CAPTION_MAX = 240


# ---------------- panels from a story ----------------

def _plain(text: str) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_#>`~]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _sentences(text: str, want: int = 70, cap: int = CAPTION_MAX) -> str:
    parts = re.split(r"(?<=[.!?…])[\"”’)]?\s+", _plain(text))
    out = ""
    for s in parts:
        if not s:
            continue
        nxt = (out + " " + s).strip()
        if len(nxt) > cap:
            break
        out = nxt
        if len(out) >= want:
            break
    if not out and parts and parts[0]:
        out = parts[0][:cap - 1].rsplit(" ", 1)[0] + "…"
    return out


def panels_for(convs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from . import pictures
    panels: list[dict[str, Any]] = []
    for conv in convs:
        done: dict[tuple[str, int], list[str]] = {}
        for p in pictures.list_for(conv["id"]):
            if p["state"] == "done" and p["image_ids"]:
                done[(p["message_id"], p["idx"])] = p["image_ids"]
        if not done:
            continue
        for m in db.list_messages(conv["id"]):
            if m["role"] != "assistant" or "<picture" not in m["content"]:
                continue
            pieces = pictures.TAG_RE.split(m["content"])
            # split() with two groups gives text, attrs, body, text, attrs, body, ..., text
            texts = pieces[0::3]
            for k in range(len(texts) - 1):
                ids = done.get((m["id"], k)) or []
                im = next((x for x in (db.get_image(i) for i in ids[:1]) if x), None)
                if not im:
                    continue
                after = texts[k + 1]
                cap = _sentences(after) if _plain(after) else _sentences(texts[k][-600:].rsplit("\n\n", 1)[-1])
                panels.append({"image_id": im["id"], "width": im["width"], "height": im["height"], "caption": cap,
                               "chat": conv["title"]})
                if len(panels) >= MAX_PANELS:
                    return panels
    return panels


# ---------------- layout ----------------

def _ar(p: dict[str, Any]) -> float:
    return p["width"] / max(p["height"], 1)


def _rows(panels: list[dict[str, Any]], width: int) -> list[list[dict[str, Any]]]:
    """Two pictures side by side unless together they'd make a thin strip (two wide ones); a wide one alone."""
    rows: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(panels):
        if i + 1 < len(panels) and _ar(panels[i]) + _ar(panels[i + 1]) <= 2.5:
            rows.append(panels[i:i + 2])
            i += 2
        else:
            rows.append([panels[i]])
            i += 1
    return rows


def _row_height(row: list[dict[str, Any]], width: int, cap: float) -> float:
    return min((width - GUTTER * (len(row) - 1)) / sum(_ar(p) for p in row), cap)


def layout(panels: list[dict[str, Any]], page: str = "a4", per_page: int = 0, title: str = "") -> list[list[dict[str, Any]]]:
    """Pages of placed panels: [{panel, x, y, w, h}]. per_page 0 = as many as fit."""
    pw, ph = PAGES.get(page, PAGES["a4"])
    inner_w = pw - 2 * MARGIN
    rows = _rows(panels, inner_w)
    pages: list[list[list[dict[str, Any]]]] = []
    cur: list[list[dict[str, Any]]] = []
    used = 0.0
    count = 0
    for row in rows:
        avail = ph - 2 * MARGIN - (TITLE_H if not pages and title else 0)
        rh = _row_height(row, inner_w, min(avail, ph * TALL_CAP))
        full = (per_page and count + len(row) > per_page) or (used + rh + (GUTTER if cur else 0) > avail)
        if cur and full:
            pages.append(cur)
            cur, used, count = [], 0.0, 0
            avail = ph - 2 * MARGIN
        cur.append(row)
        used += rh + (GUTTER if len(cur) > 1 else 0)
        count += len(row)
    if cur:
        pages.append(cur)

    out: list[list[dict[str, Any]]] = []
    for n, page_rows in enumerate(pages):
        top = MARGIN + (TITLE_H if n == 0 and title else 0)
        avail = ph - MARGIN - top - GUTTER * (len(page_rows) - 1)
        natural = [_row_height(r, inner_w, min(ph - MARGIN - top, ph * TALL_CAP)) for r in page_rows]
        grow = min(MAX_STRETCH, avail / max(sum(natural), 1))
        heights = [h * grow for h in natural]  # grow < 1 only shrinks an over-tall page to fit
        placed = []
        y = float(top)
        for r, h in zip(page_rows, heights):
            ars = [_ar(p) for p in r]
            room = inner_w - GUTTER * (len(r) - 1)
            widths = [min(room, h * sum(ars)) * a / sum(ars) for a in ars]  # a lone tall picture stays narrower
            x = MARGIN + (room - sum(widths)) / 2
            for p, w in zip(r, widths):
                placed.append({"panel": p, "x": round(x), "y": round(y), "w": round(w), "h": round(h)})
                x += w + GUTTER
            y += h + GUTTER
        out.append(placed)
    return out


# ---------------- drawing ----------------

def _font(kind: str, size: int):  # type: ignore[no-untyped-def]
    from PIL import ImageFont

    from .lettering import FONTS
    return ImageFont.truetype(str(FONTS.get(kind, FONTS["comic"])), size)


def _wrap(draw, text: str, font, width: int) -> list[str]:  # type: ignore[no-untyped-def]
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _cover(img, w: int, h: int):  # type: ignore[no-untyped-def]
    """Scale to fill the box and crop the middle (a bit higher than the middle, where faces usually are)."""
    from PIL import Image
    scale = max(w / img.width, h / img.height)
    nw, nh = max(w, round(img.width * scale)), max(h, round(img.height * scale))
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - w) // 2
    top = int((nh - h) * 0.3)
    return img.crop((left, top, left + w, top + h))


def render_page(placed: list[dict[str, Any]], page: str = "a4", captions: bool = True, dark: bool = False,
                title: str = "", first: bool = False):  # type: ignore[no-untyped-def]
    from PIL import Image, ImageDraw
    pw, ph = PAGES.get(page, PAGES["a4"])
    paper, ink = ((18, 18, 20), (240, 240, 240)) if dark else ((255, 255, 255), (12, 12, 12))
    canvas = Image.new("RGB", (pw, ph), paper)
    d = ImageDraw.Draw(canvas)
    if first and title:
        size = 84
        f = _font("shout", size)
        while d.textlength(title, font=f) > pw - 2 * MARGIN and size > 30:
            size -= 4
            f = _font("shout", size)
        d.text((pw // 2, MARGIN + TITLE_H // 2 - 8), title, font=f, fill=ink, anchor="mm")
    cap_font = _font("comic", 26)
    for item in placed:
        x, y, w, h = item["x"], item["y"], item["w"], item["h"]
        im = db.get_image(item["panel"]["image_id"])
        path = config.GALLERY_DIR / im["file"] if im else None
        if path and path.exists():
            with Image.open(path) as src:
                canvas.paste(_cover(src.convert("RGB"), w, h), (x, y))
        else:
            d.rectangle((x, y, x + w, y + h), fill=(128, 128, 128))
        d.rectangle((x, y, x + w - 1, y + h - 1), outline=ink, width=BORDER)
        text = (item["panel"].get("caption") or "").strip() if captions else ""
        if text:
            pad = 12
            box_w = int(min(w - 2 * BORDER - 8, max(260, w * 0.62)))
            lines = _wrap(d, text, cap_font, box_w - 2 * pad)[:5]
            line_h = 32
            bw = int(max(d.textlength(t, font=cap_font) for t in lines)) + 2 * pad
            bh = line_h * len(lines) + 2 * pad - 4
            bx, by = x + BORDER, y + BORDER
            d.rectangle((bx, by, bx + bw, by + bh), fill=(255, 246, 204), outline=(12, 12, 12), width=3)
            for i, t in enumerate(lines):
                d.text((bx + pad, by + pad + i * line_h), t, font=cap_font, fill=(12, 12, 12))
    return canvas


def build(panels: list[dict[str, Any]], *, page: str = "a4", per_page: int = 0, captions: bool = True,
          dark: bool = False, title: str = "") -> list[Any]:
    pages = layout(panels, page, per_page, title)
    return [render_page(p, page, captions, dark, title, n == 0) for n, p in enumerate(pages)]


def pdf_bytes(pages: list[Any]) -> bytes:
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=DPI)
    return buf.getvalue()


# ---------------- API ----------------

def _convs(kind: str, oid: str) -> tuple[str, list[dict[str, Any]]]:
    if kind == "conversations":
        conv = db.get_conversation(oid)
        if not conv:
            raise HTTPException(404, "Conversation not found")
        return conv["title"], [conv]
    if kind == "projects":
        p = db.get_project(oid)
        if not p:
            raise HTTPException(404, "Project not found")
        return p["name"], sorted(db.list_conversations(oid), key=lambda c: c["created_at"])
    raise HTTPException(404, "Not found")


@router.get("/api/comic/{kind}/{oid}")
def get_panels(kind: str, oid: str) -> dict[str, Any]:
    title, convs = _convs(kind, oid)
    return {"title": title, "panels": panels_for(convs)}


class PanelIn(BaseModel):
    image_id: str = Field(..., pattern=r"^[A-Za-z0-9_-]{1,64}$")
    caption: str = Field("", max_length=600)


class ComicIn(BaseModel):
    title: str = Field("", max_length=120)
    panels: list[PanelIn] = Field(..., min_length=1, max_length=MAX_PANELS)
    page: str = Field("a4", pattern="^(a4|letter|phone)$")
    per_page: int = Field(0, ge=0, le=6)
    captions: bool = True
    dark: bool = False
    format: str = Field("pdf", pattern="^(pdf|png)$")
    page_no: int = Field(0, ge=0)


def _panels_in(body: ComicIn) -> list[dict[str, Any]]:
    out = []
    for p in body.panels:
        im = db.get_image(p.image_id)
        if im:
            out.append({"image_id": im["id"], "width": im["width"], "height": im["height"], "caption": p.caption})
    if not out:
        raise HTTPException(400, "None of those pictures are in Images any more.")
    return out


@router.post("/api/comic/render")
def render(body: ComicIn) -> Response:
    panels = _panels_in(body)
    pages = layout(panels, body.page, body.per_page, body.title)
    headers = {"X-Pages": str(len(pages)), "Cache-Control": "no-store"}
    if body.format == "png":  # a preview of one page
        n = min(body.page_no, len(pages) - 1)
        img = render_page(pages[n], body.page, body.captions, body.dark, body.title, n == 0)
        img.thumbnail((900, 1600))
        buf = io.BytesIO()
        img.save(buf, "PNG", optimize=True)
        return Response(buf.getvalue(), media_type="image/png", headers=headers)
    data = pdf_bytes([render_page(p, body.page, body.captions, body.dark, body.title, n == 0)
                      for n, p in enumerate(pages)])
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in body.title).strip() or "comic"
    headers["Content-Disposition"] = f'attachment; filename="{safe[:80]}.pdf"'
    return Response(data, media_type="application/pdf", headers=headers)
