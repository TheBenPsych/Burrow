"""Pose guides and finding people in a picture (for two- and three-person pictures).

1. Ready-made poses: stick figures for a few common two- and three-person scenes (side by side, a hug, one behind the
   other, ...). Burrow draws them as an OpenPose picture, and the ControlNet "pose guide" makes the image model put each
   body where its stick figure is, so two people can't melt into one.
2. A pose from a picture: DWPose (yzd-v/DWPose on Hugging Face: a YOLOX person finder plus a body-point reader) finds
   the people in any picture and reads their poses. It runs with onnxruntime on the CPU, like the face finder and the
   picture reader, so it never takes graphics card memory. The two files (about 350 MB) download once into
   models/tools/dwpose the first time they're needed.
3. Body shapes: from a pose (made up or read from a finished picture) Burrow draws a rough silhouette of each person.
   They become each person's own part of the picture (so their words only work on their own body) and the area the
   "fix each person" pass repaints with only that person's look and trained LoRA.

Points use the OpenPose order: 0 nose, 1 neck, 2-4 right shoulder/elbow/wrist, 5-7 left shoulder/elbow/wrist,
8-10 right hip/knee/ankle, 11-13 left hip/knee/ankle, 14/15 right/left eye, 16/17 right/left ear. "Right" is the
person's own right, which is on the left of the picture when they face you.
"""

from __future__ import annotations

import os
import threading
import time
from itertools import permutations
from typing import Any

import httpx

from . import config

Point = tuple[float, float] | None
Person = list[Point]  # 18 points in pixels (None: not visible)

# ---------------- drawing an OpenPose picture ----------------

LIMBS = [(1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10), (1, 11), (11, 12), (12, 13),
         (1, 0), (0, 14), (14, 16), (0, 15), (15, 17)]
COLORS = [(255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0), (0, 255, 0),
          (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255), (0, 0, 255), (85, 0, 255),
          (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85)]  # RGB, the colours ControlNet was trained on


def _visible(pt: Point, w: int, h: int) -> bool:
    return pt is not None and -0.02 * w <= pt[0] <= 1.02 * w and -0.02 * h <= pt[1] <= 1.02 * h


def draw(people: list[Person], w: int, h: int) -> bytes:
    """An OpenPose stick-figure picture (PNG): coloured limbs on black, the way ControlNet pose models expect."""
    import cv2
    import numpy as np
    canvas = np.zeros((h, w, 3), np.uint8)
    stick = max(4, round(min(w, h) / 170))
    for person in people:
        for i, (a, b) in enumerate(LIMBS):
            pa, pb = person[a], person[b]
            if pa is None or pb is None or not (_visible(pa, w, h) or _visible(pb, w, h)):
                continue
            mx, my = (pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2
            length = ((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2) ** 0.5
            angle = float(np.degrees(np.arctan2(pa[1] - pb[1], pa[0] - pb[0])))
            poly = cv2.ellipse2Poly((int(mx), int(my)), (int(length / 2), stick), int(angle), 0, 360, 1)
            cv2.fillConvexPoly(canvas, poly, [int(c * 0.6) for c in COLORS[i]])
        for i, pt in enumerate(person):
            if pt is not None and _visible(pt, w, h):
                cv2.circle(canvas, (int(pt[0]), int(pt[1])), stick, COLORS[i], thickness=-1)
    ok, buf = cv2.imencode(".png", cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR))
    if not ok:
        raise ValueError("couldn't draw the pose")
    return buf.tobytes()


# ---------------- ready-made poses ----------------

# A person facing you, in parts of their own height (0 = top of the head, 1 = the feet; x from their middle).
STAND: list[tuple[float, float]] = [
    (0, 0.085), (0, 0.17), (-0.105, 0.19), (-0.13, 0.32), (-0.13, 0.44), (0.105, 0.19), (0.13, 0.32),
    (0.13, 0.44), (-0.06, 0.51), (-0.065, 0.73), (-0.065, 0.95), (0.06, 0.51), (0.065, 0.73), (0.065, 0.95),
    (-0.022, 0.07), (0.022, 0.07), (-0.05, 0.08), (0.05, 0.08)]
SIT_LEGS = {8: (-0.065, 0.53), 11: (0.065, 0.53), 9: (-0.11, 0.62), 10: (-0.075, 0.84), 12: (0.11, 0.62),
            13: (0.075, 0.84)}


def figure(cx: float, top: float, height: float, w: int, h: int, turn: float = 0.0,
           moves: dict[int, tuple[float, float]] | None = None, sit: bool = False) -> Person:
    """One stick figure: middle at cx (share of the picture's width), head top at `top` (share of its height),
    `height` tall (share of the picture's height, more than 1 when the legs go out of the picture). turn: -1 looks
    to the picture's left, +1 to its right. moves: points to put elsewhere, in the same body units (before turning)."""
    pts = dict(enumerate(STAND))
    if sit:
        pts.update(SIT_LEGS)
    pts.update(moves or {})
    hp = height * h
    narrow = 1 - 0.45 * min(abs(turn), 1)
    out: Person = []
    for i in range(18):
        x, y = pts[i]
        if i in (0, 14, 15, 16, 17):  # the face turns further than the body
            x = x * narrow + 0.035 * turn
        elif i not in (moves or {}):
            x *= narrow
        out.append((cx * w + x * hp, top * h + y * hp))
    if turn > 0.45:  # the far ear (and eye, when nearly side-on) is hidden
        out[16] = None
        if turn > 0.8:
            out[14] = None
    elif turn < -0.45:
        out[17] = None
        if turn < -0.8:
            out[15] = None
    return out


def _at(cx: float, other_cx: float, height: float, w: int, h: int, dy: float = 0.0) -> tuple[float, float]:
    """A point at another person's x (in the first person's body units): for hands that reach someone."""
    return ((other_cx - cx) * w / (height * h), dy)


# Each preset: label, how many people, layout ("side": left to right; "front_back": person 0 in front), builder.
def _side(w: int, h: int) -> list[Person]:
    return [figure(0.32, 0.08, 1.25, w, h, 0.3), figure(0.68, 0.08, 1.25, w, h, -0.3)]


def _close(w: int, h: int) -> list[Person]:
    a, b = 0.41, 0.59
    return [figure(a, 0.08, 1.25, w, h, 0.25, {6: (0.15, 0.30), 7: (_at(a, b, 1.25, w, h)[0] - 0.05, 0.40)}),
            figure(b, 0.09, 1.22, w, h, -0.25, {3: (-0.15, 0.30), 4: (_at(b, a, 1.22, w, h)[0] + 0.05, 0.40)})]


def _facing(w: int, h: int) -> list[Person]:
    a, b = 0.35, 0.65
    return [figure(a, 0.08, 1.25, w, h, 0.9, {6: (0.11, 0.29), 7: (0.20, 0.36)}),
            figure(b, 0.09, 1.22, w, h, -0.9, {3: (-0.11, 0.29), 4: (-0.20, 0.36)})]


def _hug(w: int, h: int) -> list[Person]:
    """Chest to chest, seen from the side: each one's arms go around the other's back, heads beside each other."""
    a, b = 0.44, 0.56
    return [figure(a, 0.08, 1.25, w, h, 0.7, {3: (-0.03, 0.32), 4: (0.08, 0.37), 6: (0.11, 0.30), 7: (0.19, 0.31)}),
            figure(b, 0.10, 1.22, w, h, -0.7, {3: (-0.11, 0.26), 4: (-0.19, 0.24), 6: (0.03, 0.30),
                                                7: (-0.08, 0.33)})]


def _behind(w: int, h: int) -> list[Person]:
    f, b = 0.47, 0.56  # person 0 stands in front, person 1 right behind, arms around their waist
    rb = _at(b, f, 1.32, w, h)[0]
    return [figure(f, 0.14, 1.25, w, h, 0.1, {3: (-0.13, 0.33), 4: (-0.05, 0.43), 6: (0.13, 0.33), 7: (0.05, 0.43)}),
            figure(b, 0.03, 1.32, w, h, -0.25, {3: (rb - 0.12, 0.36), 4: (rb - 0.01, 0.45), 6: (rb + 0.11, 0.36),
                                                  7: (rb + 0.02, 0.46)})]


def _sitting(w: int, h: int) -> list[Person]:
    return [figure(0.33, 0.12, 1.05, w, h, 0.3, {4: (-0.09, 0.47), 7: (0.07, 0.49)}, sit=True),
            figure(0.67, 0.13, 1.03, w, h, -0.3, {4: (-0.07, 0.49), 7: (0.09, 0.47)}, sit=True)]


def _walking(w: int, h: int) -> list[Person]:
    a, b = 0.38, 0.62
    meet = _at(a, (a + b) / 2, 1.25, w, h)[0]
    return [figure(a, 0.08, 1.25, w, h, 0.35, {6: (0.13, 0.30), 7: (meet, 0.44), 12: (0.09, 0.71), 13: (0.13, 0.93)}),
            figure(b, 0.09, 1.22, w, h, 0.35, {3: (-0.13, 0.30), 4: (_at(b, (a + b) / 2, 1.22, w, h)[0], 0.44),
                                                9: (-0.03, 0.71), 10: (-0.01, 0.93)})]


def _row3(w: int, h: int) -> list[Person]:
    return [figure(0.2, 0.1, 1.15, w, h, 0.35), figure(0.5, 0.08, 1.18, w, h), figure(0.8, 0.1, 1.15, w, h, -0.35)]


def _huddle3(w: int, h: int) -> list[Person]:
    xs = (0.27, 0.5, 0.73)
    s = 1.18
    return [figure(xs[0], 0.1, s, w, h, 0.25, {6: (0.12, 0.2), 7: (_at(xs[0], xs[1], s, w, h)[0] + 0.06, 0.165)}),
            figure(xs[1], 0.08, s, w, h, 0.0, {3: (-0.16, 0.2), 4: (_at(xs[1], xs[0], s, w, h)[0] - 0.06, 0.18),
                                                6: (0.16, 0.2), 7: (_at(xs[1], xs[2], s, w, h)[0] + 0.06, 0.18)}),
            figure(xs[2], 0.1, s, w, h, -0.25, {3: (-0.12, 0.2), 4: (_at(xs[2], xs[1], s, w, h)[0] - 0.06, 0.165)})]


PRESETS: dict[str, dict[str, Any]] = {
    "side": {"tags": "standing side by side", "label": "Side by side", "people": 2, "layout": "side", "make": _side},
    "close": {"tags": "standing, arm around waist", "label": "Close together", "people": 2, "layout": "side", "make": _close},
    "facing": {"tags": "facing another, looking at another, holding hands", "label": "Facing each other", "people": 2, "layout": "side", "make": _facing},
    "hug": {"tags": "hug, hugging, arms around each other, face-to-face", "label": "Hugging", "people": 2, "layout": "side", "make": _hug},
    "behind": {"tags": "hug from behind, arms around waist", "label": "One behind the other", "people": 2, "layout": "front_back", "make": _behind},
    "sitting": {"tags": "sitting, side-by-side", "label": "Sitting together", "people": 2, "layout": "side", "make": _sitting},
    "walking": {"tags": "walking, holding hands", "label": "Walking hand in hand", "people": 2, "layout": "side", "make": _walking},
    "row3": {"tags": "standing, side-by-side", "label": "Three in a row", "people": 3, "layout": "side", "make": _row3},
    "huddle3": {"tags": "arm around shoulder, side-by-side", "label": "Arms around each other", "people": 3, "layout": "side", "make": _huddle3},
}


def preset(key: str, w: int, h: int) -> list[Person]:
    return PRESETS[key]["make"](w, h)


def presets_for(w: int, h: int) -> list[dict[str, Any]]:
    """Every ready-made pose with its points as shares of the picture (0..1), for drawing a preview."""
    out = []
    for key, p in PRESETS.items():
        people = [[(round(pt[0] / w, 4), round(pt[1] / h, 4)) if pt else None for pt in person]
                  for person in p["make"](w, h)]
        out.append({"key": key, "label": p["label"], "people_count": p["people"], "layout": p["layout"],
                    "people": people})
    return out


def from_shares(people: list[list[Any]], aspect: float, w: int, h: int) -> list[Person]:
    """A pose read from a picture (points as shares of that picture, aspect = its width / height) fitted into a
    w x h picture: the whole pose stays in, centred."""
    aspect = max(0.2, min(float(aspect or 1), 5))
    if aspect >= w / h:
        sw, sh = w, w / aspect
    else:
        sw, sh = h * aspect, h
    ox, oy = (w - sw) / 2, (h - sh) / 2
    out = []
    for person in people[:6]:
        pts: Person = []
        for pt in (list(person) + [None] * 18)[:18]:
            try:
                pts.append((ox + float(pt[0]) * sw, oy + float(pt[1]) * sh) if pt else None)
            except (TypeError, ValueError, IndexError):
                pts.append(None)
        out.append(pts)
    return out


def left_to_right(people: list[Person]) -> list[int]:
    """Indexes of the people sorted by where their body is (neck, else the middle of their points)."""
    def x(p: Person) -> float:
        if p[1]:
            return p[1][0]
        xs = [pt[0] for pt in p if pt]
        return sum(xs) / len(xs) if xs else 0.0
    return sorted(range(len(people)), key=lambda i: x(people[i]))


# ---------------- body shapes ----------------

def _size(p: Person) -> float:
    """Rough body size in pixels (shoulder width, neck-to-hip, head) for line thickness."""
    def d(a: int, b: int) -> float:
        pa, pb = p[a], p[b]
        return ((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2) ** 0.5 if pa and pb else 0.0
    return max(d(2, 5) * 1.1, d(1, 8), d(1, 11), d(0, 1) * 2.2, 20.0)


def silhouettes(people: list[Person], w: int, h: int, front: int = -1) -> list[Any]:
    """A soft body-shaped mask (float 0..1, h x w) per person. Where two bodies overlap, each spot goes to the person
    whose skeleton is nearer, except that the person in front (front >= 0) keeps everything of theirs."""
    import cv2
    import numpy as np
    shapes, dists = [], []
    for p in people:
        s = _size(p)
        bones = np.zeros((h, w), np.uint8)
        shape = np.zeros((h, w), np.uint8)
        for a, b in LIMBS[:12]:
            if p[a] and p[b]:
                pa, pb = (int(p[a][0]), int(p[a][1])), (int(p[b][0]), int(p[b][1]))
                cv2.line(bones, pa, pb, 255, 2)
                thick = 0.42 if (a, b) in ((1, 8), (1, 11)) else 0.2
                cv2.line(shape, pa, pb, 255, max(3, int(s * thick)))
        torso = [p[i] for i in (2, 5, 11, 8) if p[i]]
        if len(torso) >= 3:
            cv2.fillPoly(shape, [np.array([(int(x), int(y)) for x, y in torso], np.int32)], 255)
        head = p[0] or p[14] or p[15] or (p[1] and (p[1][0], p[1][1] - s * 0.35))
        if head:
            cv2.circle(shape, (int(head[0]), int(head[1])), max(4, int(s * 0.36)), 255, -1)
            if p[1]:
                cv2.line(bones, (int(head[0]), int(head[1])), (int(p[1][0]), int(p[1][1])), 255, 2)
        k = max(3, int(s * 0.12)) | 1
        shape = cv2.dilate(shape, np.ones((k, k), np.uint8))
        shapes.append(shape > 0)
        dists.append(cv2.distanceTransform(255 - bones, cv2.DIST_L2, 3) if bones.any()
                     else np.full((h, w), 1e9, np.float32))
    if not shapes:
        return []
    near = np.argmin(np.stack(dists), axis=0)
    masks = []
    for i, shape in enumerate(shapes):
        others = np.any([s for j, s in enumerate(shapes) if j != i], axis=0) if len(shapes) > 1 else np.zeros_like(shape)
        mine = shape & ((near == i) | ~others)  # a shared spot goes to the nearer skeleton
        if 0 <= front < len(shapes):
            mine = shape if i == front else mine & ~shapes[front]
        blur = max(3, int(_size(people[i]) * 0.15)) | 1
        masks.append(cv2.GaussianBlur(mine.astype(np.float32), (blur, blur), 0))
    return masks


def rect_masks(spans: list[tuple[int, int, int, int]], w: int, h: int) -> list[Any]:
    """Soft rectangle masks [(x, y, width, height)] when no pose is known."""
    import cv2
    import numpy as np
    out = []
    for x, y, rw, rh in spans:
        m = np.zeros((h, w), np.float32)
        m[max(0, y):y + rh, max(0, x):x + rw] = 1
        k = max(3, w // 24) | 1
        out.append(cv2.GaussianBlur(m, (k, k), 0))
    return out


def front_back_masks(w: int, h: int, front: int) -> list[Any]:
    """Two people, one in front of the other, without a pose: the front one gets the middle from the chest down,
    the one behind gets the top and the sides above it."""
    import numpy as np
    fm, bm = rect_masks([(int(w * 0.2), int(h * 0.28), int(w * 0.6), h), (0, 0, w, int(h * 0.62))], w, h)
    bm = np.clip(bm - fm, 0, 1)
    return [fm, bm] if front == 0 else [bm, fm]


def mask_png(mask: Any) -> bytes:
    import cv2
    import numpy as np
    ok, buf = cv2.imencode(".png", np.clip(mask * 255, 0, 255).astype(np.uint8))
    if not ok:
        raise ValueError("couldn't save the mask")
    return buf.tobytes()


def match(found: list[Any], wanted: list[Any]) -> list[int] | None:
    """Which found body (mask) is which wanted person (mask): the pairing that overlaps most. None if fewer bodies
    were found than people wanted."""
    import numpy as np
    if len(found) < len(wanted) or not wanted:
        return None
    score = np.array([[float((f * wm).sum()) for f in found] for wm in wanted])  # [wanted][found]
    best, pick = -1.0, None
    for perm in permutations(range(len(found)), len(wanted)):
        s = sum(score[i, j] for i, j in enumerate(perm))
        if s > best:
            best, pick = s, list(perm)
    return pick


# ---------------- finding people in a picture (DWPose, on the CPU) ----------------

REPO = "yzd-v/DWPose"
TOOLS_DIR = config.MODELS_DIR / "tools" / "dwpose"
DETECTOR = TOOLS_DIR / "yolox_l.onnx"
READER = TOOLS_DIR / "dw-ll_ucoco_384.onnx"
SIZE_MB = 335
AUTO_FETCH = os.environ.get("BURROW_POSE_FINDER", "auto") != "off"  # "off": never download (tests, offline PCs)
IDLE_CLOSE = 180

_lock = threading.Lock()
_fetch_lock = threading.Lock()
_sessions: dict[str, Any] = {}
_last_used = 0.0
_last_try = 0.0
state: dict[str, Any] = {"downloading": False, "done_mb": 0, "total_mb": SIZE_MB, "error": ""}


def have_model() -> bool:
    return all(p.exists() and p.stat().st_size > 1_000_000 for p in (DETECTOR, READER))


def status() -> dict[str, Any]:
    return {"ready": have_model(), **state}


def fetch() -> bool:
    """Download the two pose files once (blocking). True when they're there."""
    if have_model():
        return True
    if not _fetch_lock.acquire(blocking=False):
        return False
    try:
        state.update(downloading=True, done_mb=0, error="")
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        done = 0
        for dest in (DETECTOR, READER):
            if dest.exists() and dest.stat().st_size > 1_000_000:
                done += dest.stat().st_size >> 20
                continue
            part = dest.with_suffix(".part")
            url = f"{config.HF_ENDPOINT}/{REPO}/resolve/main/{dest.name}"
            with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(120, connect=15)) as r:
                r.raise_for_status()
                with part.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 16):
                        f.write(chunk)
                        state["done_mb"] = done + (part.stat().st_size >> 20)
            if part.stat().st_size < 1_000_000:
                part.unlink(missing_ok=True)
                raise ValueError("the file was too small to be the pose reader")
            part.replace(dest)
            done += dest.stat().st_size >> 20
        return True
    except Exception as e:  # noqa: BLE001 - no network, blocked host, disk full: say so, try again later
        state["error"] = f"Couldn't download the pose reader: {e}"
        return False
    finally:
        state["downloading"] = False
        _fetch_lock.release()


def fetch_in_background() -> None:
    global _last_try
    if not AUTO_FETCH or have_model() or state["downloading"] or time.time() - _last_try < 600:
        return
    _last_try = time.time()
    state["downloading"] = True
    threading.Thread(target=fetch, daemon=True).start()


def _session(path: Any) -> Any:
    s = _sessions.get(str(path))
    if s is None:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4  # leaves the rest of the CPU for everything else
        s = _sessions[str(path)] = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        if len(_sessions) == 1:
            threading.Thread(target=_close_when_idle, daemon=True).start()
    return s


def _close_when_idle() -> None:
    while True:
        time.sleep(30)
        with _lock:
            if not _sessions:
                return
            if time.time() - _last_used > IDLE_CLOSE:
                _sessions.clear()  # gives the RAM back
                return


def _nms(boxes: Any, scores: Any, iou: float) -> list[int]:
    import numpy as np
    x0, y0, x1, y1 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    area = (x1 - x0) * (y1 - y0)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        xx0, yy0 = np.maximum(x0[i], x0[order[1:]]), np.maximum(y0[i], y0[order[1:]])
        xx1, yy1 = np.minimum(x1[i], x1[order[1:]]), np.minimum(y1[i], y1[order[1:]])
        inter = np.maximum(0, xx1 - xx0) * np.maximum(0, yy1 - yy0)
        order = order[1:][inter / (area[i] + area[order[1:]] - inter + 1e-9) <= iou]
    return keep


def decode_yolox(out: Any, ratio: float, conf: float = 0.3) -> list[list[float]]:
    """YOLOX output ([boxes, 5 + classes]) -> person boxes [x0, y0, x1, y1, score] in the picture's pixels."""
    import numpy as np
    out = np.array(out, dtype=np.float32)
    if out.ndim == 3:
        out = out[0]
    if out.ndim != 2 or out.shape[1] < 6:
        return []
    if np.abs(out[:, 2:4]).max() < 30:  # raw grid offsets (not decoded inside the model): decode them
        grids, strides = [], []
        n = 0
        for s in (8, 16, 32):
            side = 640 // s
            yv, xv = np.mgrid[0:side, 0:side]
            grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
            strides.append(np.full((side * side, 1), s))
            n += side * side
        if n == out.shape[0]:
            g, st = np.concatenate(grids), np.concatenate(strides)
            out[:, :2] = (out[:, :2] + g) * st
            out[:, 2:4] = np.exp(out[:, 2:4]) * st
    scores = out[:, 4] * out[:, 5]  # class 0 is "person"
    hit = scores > conf
    if not hit.any():
        return []
    cx, cy, bw, bh = out[hit, 0], out[hit, 1], out[hit, 2], out[hit, 3]
    boxes = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], axis=1) / ratio
    sc = scores[hit]
    return [[*map(float, boxes[i]), float(sc[i])] for i in _nms(boxes, sc, 0.45)]


COCO_TO_OPENPOSE = [0, -1, 6, 8, 10, 5, 7, 9, 12, 14, 16, 11, 13, 15, 2, 1, 4, 3]  # -1: neck, between the shoulders


def decode_simcc(simcc_x: Any, simcc_y: Any, center: Any, scale: Any, size: tuple[int, int],
                 conf: float = 0.3) -> Person:
    """DWPose body points for one person (OpenPose order, in the picture's pixels; None where it isn't sure)."""
    import numpy as np
    sx, sy = np.asarray(simcc_x)[0], np.asarray(simcc_y)[0]
    xs, ys = sx.argmax(axis=1) / 2.0, sy.argmax(axis=1) / 2.0
    vals = np.minimum(sx.max(axis=1), sy.max(axis=1))
    pts = np.stack([xs, ys], axis=1) / np.array(size, np.float32) * scale + center - scale / 2
    out: Person = []
    for c in COCO_TO_OPENPOSE:
        if c < 0:
            ok = vals[5] > conf and vals[6] > conf
            out.append(((pts[5][0] + pts[6][0]) / 2, (pts[5][1] + pts[6][1]) / 2) if ok else None)
        else:
            out.append((float(pts[c][0]), float(pts[c][1])) if vals[c] > conf else None)
    return out


def detect(data: bytes, max_people: int = 6) -> tuple[list[Person], list[list[float]], tuple[int, int]]:
    """Find the people in a picture and read their poses: (poses, boxes [x0, y0, x1, y1, score], (width, height)).
    Runs on the CPU. Raises ValueError for a file that isn't a picture."""
    global _last_used
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("That file isn't a picture Burrow can read.")
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w = img.shape[:2]
    with _lock:
        _last_used = time.time()
        det = _session(DETECTOR)
        r = min(640 / h, 640 / w)
        small = cv2.resize(img, (max(1, int(w * r)), max(1, int(h * r))), interpolation=cv2.INTER_LINEAR)
        pad = np.full((640, 640, 3), 114, np.uint8)
        pad[:small.shape[0], :small.shape[1]] = small
        out = det.run(None, {det.get_inputs()[0].name: pad.transpose(2, 0, 1)[None].astype(np.float32)})[0]
        boxes = decode_yolox(out, r)[:max_people]
        reader = _session(READER)
        shape = reader.get_inputs()[0].shape  # [1, 3, 384, 288]
        ih, iw = int(shape[2]) if isinstance(shape[2], int) else 384, int(shape[3]) if isinstance(shape[3], int) else 288
        mean, std = np.array([123.675, 116.28, 103.53]), np.array([58.395, 57.12, 57.375])
        poses = []
        for x0, y0, x1, y1, _ in boxes:
            center = np.array([(x0 + x1) / 2, (y0 + y1) / 2], np.float32)
            bw, bh = (x1 - x0) * 1.25, (y1 - y0) * 1.25
            aspect = iw / ih
            scale = np.array([bw, bw / aspect] if bw > bh * aspect else [bh * aspect, bh], np.float32)
            m = np.array([[iw / scale[0], 0, -(center[0] - scale[0] / 2) * iw / scale[0]],
                          [0, ih / scale[1], -(center[1] - scale[1] / 2) * ih / scale[1]]], np.float32)
            crop = cv2.warpAffine(img, m, (iw, ih), flags=cv2.INTER_LINEAR)
            x = ((crop - mean) / std).astype(np.float32).transpose(2, 0, 1)[None]
            simcc_x, simcc_y = reader.run(None, {reader.get_inputs()[0].name: x})[:2]
            poses.append(decode_simcc(simcc_x, simcc_y, center, scale, (iw, ih)))
        _last_used = time.time()
    return poses, boxes, (w, h)


def to_shares(people: list[Person], w: int, h: int) -> list[list[Any]]:
    return [[(round(pt[0] / w, 4), round(pt[1] / h, 4)) if pt else None for pt in p] for p in people]
