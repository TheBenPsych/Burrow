"""Speech bubble lettering: words in a clean comic font, written into a finished picture's speech bubbles.

Image models can't spell: a bubble they fill comes out as scribbles. So for manga, comic and speech-bubble pictures
Burrow asks the model for EMPTY bubbles (blank_bubbles, used by images._prompts), and the words are added afterwards:
you click a bubble, type a line, and this module finds the bubble's shape, wipes anything scribbled inside it, and
fits your words in it (biggest size that fits, wrapped to the bubble's shape, centred). Clicking where there is no
bubble draws a plain round one there.

The original picture is never changed: the lettered picture is saved as a new gallery picture that remembers the
original (params.lettered_from) and its words (params.letters), so the words can be changed later.

Everything runs on the processor (OpenCV + Pillow), never on the graphics card.
"""

from __future__ import annotations

import io
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db

FONT_DIR = Path(__file__).parent / "assets" / "fonts"
FONTS = {  # both SIL Open Font License (assets/fonts/OFL-*.txt)
    "comic": FONT_DIR / "ComicNeue-Bold.ttf",  # clean and easy to read
    "shout": FONT_DIR / "Bangers-Regular.ttf",  # loud, for shouting and sound effects
}
# words that make a picture a comic page, so its bubbles are asked for empty and the "Add words" button shows
BUBBLE_RE = re.compile(r"\b(speech[ _]bubbles?|word[ _]balloons?|thought[ _]bubbles?|manga|comics?|4koma|"
                       r"panels?|doujin\w*|webtoon)\b", re.I)
WANT_TEXT_RE = re.compile(r"\b(text|dialogue|onomatopoeia|sound effects?|lettering|english text)\b", re.I)
BLANK_TAGS = ["blank speech bubble"]  # the Danbooru tag for an empty bubble ("empty speech bubble" means the same)
TEXT_IN_BUBBLE_NEGATIVE = ["text", "english text"]  # what the model would scribble inside them
MAX_LETTERS = 30
MAX_TEXT = 300


def wants_bubbles(p: dict[str, Any]) -> bool:
    """Is this picture a comic page / does it ask for speech bubbles? (its description and each person's words)"""
    said = " ".join([p.get("prompt", "") or "", *(str(r.get("extra") or "") for r in p.get("regions") or [])])
    return bool(BUBBLE_RE.search(said))


def blank_bubbles(p: dict[str, Any], prompt: str, negative: str) -> tuple[str, str]:
    """Comic pages get empty speech bubbles, for the words to be written in afterwards (Settings > Pictures in chat
    can switch it off). Words you typed always win: asking for text or dialogue keeps text allowed."""
    if not db.get_setting("blank_bubbles", True) or not wants_bubbles(p):
        return prompt, negative
    have = {t.strip().lower().replace("_", " ") for t in prompt.split(",")}
    if not ({"blank speech bubble", "empty speech bubble"} & have):
        prompt = ", ".join(x for x in (prompt.strip().strip(","), *BLANK_TAGS) if x)
    if not WANT_TEXT_RE.search(prompt):
        neg_have = {t.strip().lower() for t in negative.split(",")}
        more = [t for t in TEXT_IN_BUBBLE_NEGATIVE if t not in neg_have]
        negative = ", ".join(x for x in (negative.strip().strip(","), *more) if x)
    return prompt, negative


# ---------------------------------------------------------------- finding bubbles

def _load(path: Path):
    import cv2
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Burrow couldn't open this picture.")
    return img


def _filled(mask):
    """The mask with its holes filled (scribbles inside a bubble belong to the bubble)."""
    import cv2
    import numpy as np
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = np.zeros_like(mask)
    if cs:
        cv2.drawContours(out, [max(cs, key=cv2.contourArea)], -1, 255, -1)
    return out


def _is_bubble(gray, filled, area: float, total: float, soft: bool = False) -> bool:
    """A bright, flat, rounded, closed shape with a darker outline around it. A white shirt or a lit wall fails:
    they have shading (not flat), folds (not round) or no line around them. soft: the outline may be light grey
    (drawn bubbles often have one), it only has to be clearly darker than the inside."""
    import cv2
    import numpy as np
    if not 0.002 * total <= area <= 0.3 * total:
        return False
    cs, _ = cv2.findContours(filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return False
    c = max(cs, key=cv2.contourArea)
    hull = cv2.contourArea(cv2.convexHull(c)) or 1
    if cv2.contourArea(c) / hull < 0.8:  # speech bubbles are round-ish; a tail is fine, a lit wall isn't
        return False
    x, y, w, h = cv2.boundingRect(c)
    if min(w, h) < 24 or max(w, h) / max(1, min(w, h)) > 4.5:
        return False
    H, W = gray.shape
    full, _ = cv2.findContours(filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    pts = max(full, key=cv2.contourArea).reshape(-1, 2)  # every point, so lengths along the edge count
    if float(((pts[:, 0] <= 1) | (pts[:, 1] <= 1) | (pts[:, 0] >= W - 2) | (pts[:, 1] >= H - 2)).mean()) > 0.45:
        return False  # mostly cut off by the picture's edge: a background or a shirt, not a bubble
    inside = gray[filled > 0]
    # the white itself, away from any words or scribbles in it (their soft edges aren't shading)
    clean = cv2.erode((gray >= 200).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2)
    paper = gray[(filled > 0) & (clean > 0)]
    # paper-flat white (words or scribbles in it are fine); a shirt or a wall has shading
    if float((inside >= 225).mean()) < 0.7 or (paper.size and float(np.percentile(paper, 95) - np.percentile(paper, 5)) > 12):
        return False
    k = np.ones((5, 5), np.uint8)
    ring = cv2.dilate(filled, k, iterations=1) & ~filled
    vals = gray[ring > 0]
    if not vals.size:
        return False
    line = vals < (float(np.median(inside)) - 45 if soft else 150)
    return float(line.mean()) > (0.6 if soft else 0.45)  # most of the edge is a line


def find_bubbles(path: Path, limit: int = 24) -> list[dict[str, Any]]:
    """Every speech bubble Burrow can see in a picture, biggest first: box, middle and outline points."""
    return find_bubbles_in(_load(path), limit)


def find_bubbles_in(img, limit: int = 24) -> list[dict[str, Any]]:
    import cv2
    import numpy as np
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    bright = (gray >= 225).astype(np.uint8) * 255
    n, labels, stats, _ = cv2.connectedComponentsWithStats(bright, connectivity=4)
    found = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 0.002 * W * H or area > 0.3 * W * H:
            continue  # tiny specks and the whole background (a bubble cut off by the edge is fine)
        sub = (labels[y:y + h, x:x + w] == i).astype(np.uint8) * 255
        pad = cv2.copyMakeBorder(sub, 3, 3, 3, 3, cv2.BORDER_CONSTANT, value=0)
        filled = _filled(pad)[3:-3, 3:-3]
        full = np.zeros_like(gray)
        full[y:y + h, x:x + w] = filled
        if not _is_bubble(gray, full, float(filled.sum() / 255), float(W * H)):
            continue
        found.append(_describe(full))
    found.sort(key=lambda b: -b["w"] * b["h"])
    return found[:limit]


def _describe(mask) -> dict[str, Any]:
    import cv2
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    c = max(cs, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(c)
    pts = cv2.approxPolyDP(c, 2.0, True).reshape(-1, 2).tolist()
    cx, cy = _middle(mask)
    return {"x": int(x), "y": int(y), "w": int(w), "h": int(h), "cx": cx, "cy": cy, "points": pts}


def _middle(mask) -> tuple[int, int]:
    """The point deepest inside a shape (a bubble's body, not its tail)."""
    import cv2
    d = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
    _, _, _, (mx, my) = cv2.minMaxLoc(d)
    return int(mx), int(my)


def _shape_at(gray, x: int, y: int):
    """The speech bubble holding (x, y), holes filled, or None (a white shirt or wall is not a bubble). Drawn bubbles often have a soft grey outline with a
    gap, or touch a white panel gutter or a white shirt; a plain fill would run out through those into half the
    picture. So the shape is cut out by brightness, and if it is too big, thin bridges are snipped (opened with a
    growing brush) until the bubble stands on its own."""
    import cv2
    import numpy as np
    H, W = gray.shape
    total = float(W * H)
    def size_at(t: int) -> float:
        _, lab = cv2.connectedComponents((gray >= t).astype(np.uint8), connectivity=4)
        return float(_filled((lab == lab[y, x]).astype(np.uint8) * 255).sum() / 255) if lab[y, x] else 0.0

    for thresh in (225, 205):
        if not gray[y, x] >= thresh:
            continue
        # a bubble ends at its ink line; white that keeps going a little darker is shading (a shirt, a wall)
        if size_at(thresh - 25) > 1.25 * size_at(thresh):
            continue
        bright = (gray >= thresh).astype(np.uint8) * 255
        for k in (0, 5, 9, 15, 23):
            part = bright if not k else cv2.morphologyEx(
                bright, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
            if not part[y, x]:
                break
            _, labels = cv2.connectedComponents(part, connectivity=4)
            piece = (labels == labels[y, x]).astype(np.uint8) * 255
            if k:  # give back the edge the brush took off, without crossing the bubble's own outline
                piece = cv2.dilate(piece, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) & bright
            filled = _filled(piece)
            area = float(filled.sum() / 255)
            if area < 0.002 * total:
                break
            if _is_bubble(gray, filled, area, total, soft=True):
                return filled
    return None


def bubble_at(img, x: int, y: int):
    """(mask, drawn) for the bubble under a click: the bright shape you clicked in, or (no bubble there) a plain
    round bubble Burrow draws itself, centred on the click. drawn=True means Burrow drew it."""
    import cv2
    import numpy as np
    H, W = img.shape[:2]
    x, y = min(max(int(x), 0), W - 1), min(max(int(y), 0), H - 1)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if gray[y, x] < 200:  # clicked on a scribble or a letter inside the bubble: start from the nearest bright spot
        r = max(6, W // 30)
        y0, x0 = max(0, y - r), max(0, x - r)
        ys, xs = np.nonzero(gray[y0:y + r + 1, x0:x + r + 1] >= 225)
        if len(xs):
            k = int(np.argmin((xs + x0 - x) ** 2 + (ys + y0 - y) ** 2))
            x, y = int(xs[k] + x0), int(ys[k] + y0)
    if gray[y, x] >= 200:
        found = _shape_at(gray, x, y)
        if found is not None:
            return found, False
    # no bubble there (or only something white that isn't one, like a shirt): draw one, never wipe the picture
    mask = np.zeros((H, W), np.uint8)
    ax, ay = int(W * 0.17), int(H * 0.075)
    cx, cy = min(max(x, ax + 4), W - ax - 4), min(max(y, ay + 4), H - ay - 4)
    cv2.ellipse(mask, (cx, cy), (ax, ay), 0, 0, 360, 255, -1)
    return mask, True


# ---------------------------------------------------------------- fitting words

def _font(kind: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONTS.get(kind) or FONTS["comic"]), size)


def _runs(mask, cx: int):
    """For every row: the run of inside pixels that holds column cx, as (left, right) arrays; left = -1 where cx
    isn't inside on that row."""
    import numpy as np
    H, W = mask.shape
    a = mask[:, :cx + 1][:, ::-1] > 0
    b = mask[:, cx:] > 0
    left = np.where(a.all(1), 0, cx - np.argmin(a, 1) + 1)
    right = np.where(b.all(1), W, cx + np.argmin(b, 1))
    left[~a[:, 0]] = -1
    return left, right


def _spans(runs, top: int, bottom: int) -> tuple[int, int] | None:
    """The width free inside the shape on every row from top to bottom (left, right)."""
    left, right = runs
    if top < 0 or bottom > len(left) or bottom <= top or (left[top:bottom] < 0).any():
        return None
    lo, hi = int(left[top:bottom].max()), int(right[top:bottom].min())
    return (lo, hi) if hi - lo > 4 else None


def _wrap(words: list[str], widths: list[tuple[int, int] | None], font) -> list[str] | None:
    """Words into lines, line i no wider than widths[i]; None if they don't all fit."""
    lines, i = [], 0
    for span in widths:
        if span is None:
            return None
        room = span[1] - span[0]
        line = ""
        while i < len(words):
            test = f"{line} {words[i]}".strip()
            if font.getlength(test) <= room:
                line, i = test, i + 1
            else:
                break
        if not line:  # one word too long for this line
            return None
        lines.append(line)
        if i == len(words):
            return lines if len(lines) == len(widths) else None
    return None


def fit(mask, text: str, kind: str = "comic", scale: float = 1.0) -> dict[str, Any] | None:
    """The biggest font size at which the words fit inside the shape: {size, lines: [(text, x_mid, y_top)]}."""
    import cv2
    import numpy as np
    words = text.split()
    if not words:
        return None
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    bw, bh = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
    pad = max(3, int(min(bw, bh) * 0.08))  # breathing room from the outline
    inner = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=pad)
    if not inner.any():
        inner = mask
    cx, cy = _middle(inner)
    runs = _runs(inner, cx)
    H = mask.shape[0]
    biggest = max(10, min(int(bh * 0.45), int(H / 14)))  # a single short word doesn't become giant
    biggest = max(8, int(biggest * min(max(scale, 0.3), 1.6)))
    for size in range(biggest, 7, -1 if biggest < 30 else -2):
        font = _font(kind, size)
        line_h = int(size * 1.12)
        for n in range(1, min(len(words), 14) + 1):
            total = n * line_h
            top = cy - total // 2
            widths = [_spans(runs, top + k * line_h, top + (k + 1) * line_h) for k in range(n)]
            if any(w is None for w in widths):
                if total > bh:
                    break
                continue
            lines = _wrap(words, widths, font)
            if lines:
                return {"size": size, "line_h": line_h, "lines": [
                    (ln, (w[0] + w[1]) // 2, top + k * line_h) for k, (ln, w) in enumerate(zip(lines, widths))]}
    return None


def _forced(mask, text: str, kind: str) -> dict[str, Any]:
    """Words that won't fit at any size: written small across the shape anyway, so nothing is lost."""
    import numpy as np
    ys, xs = np.nonzero(mask)
    size = 9
    font = _font(kind, size)
    left, right = int(xs.min()), int(xs.max())
    lines, line = [], ""
    for w in text.split():
        test = f"{line} {w}".strip()
        if font.getlength(test) > right - left and line:
            lines.append(line)
            line = w
        else:
            line = test
    lines.append(line)
    line_h = int(size * 1.12)
    top = int((ys.min() + ys.max()) / 2 - len(lines) * line_h / 2)
    return {"size": size, "line_h": line_h, "lines": [(ln, (left + right) // 2, top + k * line_h) for k, ln in enumerate(lines)]}


def clean_letter(raw: dict[str, Any]) -> dict[str, Any] | None:
    text = " ".join(str(raw.get("text") or "").split())[:MAX_TEXT]
    if not text:
        return None
    try:
        x, y = int(float(raw.get("x", 0))), int(float(raw.get("y", 0)))
        scale = float(raw.get("scale") or 1.0)
    except (TypeError, ValueError):
        return None
    return {"x": x, "y": y, "text": text, "font": raw.get("font") if raw.get("font") in FONTS else "comic",
            "caps": bool(raw.get("caps")), "scale": round(min(max(scale, 0.3), 1.6), 2)}


def render(path: Path, letters: list[dict[str, Any]]):
    """The picture with every letter written in (a new image; the file on disk is not touched)."""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw
    img = _load(path)
    out = img.copy()
    placed = []
    for raw in letters[:MAX_LETTERS]:
        lt = clean_letter(raw)
        if not lt:
            continue
        mask, drawn = bubble_at(img, lt["x"], lt["y"])
        if drawn:  # a plain white bubble with an ink outline
            cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(out, cs, -1, (255, 255, 255), -1)
            cv2.drawContours(out, cs, -1, (20, 20, 20), max(2, img.shape[1] // 300), cv2.LINE_AA)
            inside = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=max(2, img.shape[1] // 250))
        else:  # wipe anything the model scribbled inside it, in the bubble's own colour
            inside = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=2)
            vals = img[(mask > 0) & (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) >= 200)]
            colour = np.median(vals, axis=0).astype(np.uint8) if len(vals) else np.array([255, 255, 255], np.uint8)
            out[inside > 0] = colour
        text = lt["text"].upper() if lt["caps"] else lt["text"]
        placed.append((inside, text, lt))
    pil = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)
    for inside, text, lt in placed:
        f = fit(inside, text, lt["font"], lt["scale"]) or _forced(inside, text, lt["font"])
        font = _font(lt["font"], f["size"])
        for ln, mid, top in f["lines"]:
            draw.text((mid, top + f["line_h"] / 2), ln, font=font, fill=(18, 18, 18), anchor="mm")
    return pil


# ---------------------------------------------------------------- API

router = APIRouter()


def _image_or_404(iid: str) -> tuple[dict[str, Any], Path]:
    im = db.get_image(iid)
    path = config.GALLERY_DIR / im["file"] if im else None
    if not im or not path or not path.exists():
        raise HTTPException(404, "Picture not found")
    return im, path


def _base(im: dict[str, Any]) -> tuple[dict[str, Any], Path, list[dict[str, Any]]]:
    """The clean picture the words go on: a lettered copy is redone from its original (so changed words don't land
    on top of the old ones). If the original was deleted, the copy itself is the base and starts with no words."""
    params = im.get("params") or {}
    orig = db.get_image(params.get("lettered_from") or "")
    if orig and (config.GALLERY_DIR / orig["file"]).exists():
        return orig, config.GALLERY_DIR / orig["file"], list(params.get("letters") or [])
    return im, config.GALLERY_DIR / im["file"], []


def _replace_in_chats(old: str, new: str) -> None:
    with db.tx() as conn:
        rows = conn.execute("SELECT id, image_ids FROM message_pictures WHERE image_ids LIKE ?", (f"%{old}%",)).fetchall()
        for r in rows:
            ids = [new if i == old else i for i in (r["image_ids"] or "").split(",") if i]
            conn.execute("UPDATE message_pictures SET image_ids = ? WHERE id = ?", (",".join(ids), r["id"]))


@router.get("/api/images/{iid}/bubbles")
def get_bubbles(iid: str) -> dict[str, Any]:
    """The speech bubbles Burrow sees, and the words already written (for a lettered copy)."""
    im, _ = _image_or_404(iid)
    base, path, letters = _base(im)
    try:
        bubbles = find_bubbles(path)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - not finding bubbles still lets you click and type
        bubbles = []
    return {"base_id": base["id"], "width": base["width"], "height": base["height"], "bubbles": bubbles,
            "letters": letters, "lettered": base["id"] != im["id"]}


class LettersIn(BaseModel):
    letters: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_LETTERS)
    chat_picture: str = ""  # a picture in a chat: show the lettered one there


@router.post("/api/images/{iid}/letter/preview")
def preview(iid: str, body: LettersIn) -> Response:
    im, _ = _image_or_404(iid)
    _, path, _ = _base(im)
    buf = io.BytesIO()
    render(path, body.letters).convert("RGB").save(buf, "JPEG", quality=88)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/api/images/{iid}/letter")
def save(iid: str, body: LettersIn) -> dict[str, Any]:
    """Save the lettered picture as a new gallery picture; the original stays as it is. From a lettered copy, the
    new one takes the copy's place."""
    im, _ = _image_or_404(iid)
    base, path, _ = _base(im)
    letters = [lt for lt in (clean_letter(x) for x in body.letters) if lt]
    if not letters:
        raise HTTPException(400, "Type some words in a bubble first.")
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}-words.png"
    tmp = config.GALLERY_DIR / f".{name}.part"
    render(path, letters).save(tmp, "PNG")
    shutil.move(str(tmp), config.GALLERY_DIR / name)
    params = {**(base.get("params") or {}), "lettered_from": base["id"], "letters": letters}
    params.pop("superseded", None)
    params.pop("before_touchup", None)  # the touch-up's first drawing belongs to the original
    out = db.add_image(name, base["width"], base["height"], base["prompt"], params)
    if im["id"] != base["id"]:
        # new words on a lettered copy: it is replaced by a new picture (a new id, because pictures are cached by
        # id), and chats that showed the old copy show the new one
        if im.get("favorite"):
            out = db.set_image_favorite(out["id"], True) or out
        _replace_in_chats(im["id"], out["id"])
        (config.GALLERY_DIR / im["file"]).unlink(missing_ok=True)
        (config.DATA_DIR / "thumbs" / f"{im['id']}.webp").unlink(missing_ok=True)
        db.delete_image(im["id"])
    if body.chat_picture:
        from . import pictures  # late import: pictures imports images
        pic = pictures.get(body.chat_picture)
        if pic:
            rest = [i for i in pic["image_ids"] if i != out["id"]]
            pictures._update(pic["id"], image_ids=[out["id"], *rest])
    return out
