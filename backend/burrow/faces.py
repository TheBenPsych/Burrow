"""Find faces in a finished picture, so small ones can be redrawn in full detail (the "face touch-up").

Image models draw a face badly when it is only a small part of the picture: there are too few pixels for eyes and a
mouth. The cure is to find the face, redraw just that square at full size and blend it back (images.py does that
part). This module only does the finding, on the CPU, so it never touches the graphics card.

Two detectors:
1. A small YOLOv8 face model made for drawn and anime faces (deepghs/anime_face_detection on Hugging Face), run with
   onnxruntime. It is downloaded once (about 40 MB) into models/tools. This is the accurate one.
2. Until that file is there (or if the download fails): OpenCV's classic cascades, including the anime-face cascade
   in assets/lbpcascade_animeface.xml. They make mistakes on their own (flowers, buttons), so a face only counts when
   two of them agree on it.

Everything here fails soft: any error means "no faces found" and the picture is kept as it was drawn.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from . import config

REPO = "deepghs/anime_face_detection"
MODEL = "face_detect_v1.4_s"
TOOLS_DIR = config.MODELS_DIR / "tools"
MODEL_FILE = TOOLS_DIR / f"{MODEL}.onnx"
ANIME_CASCADE = Path(__file__).parent / "assets" / "lbpcascade_animeface.xml"

SMALL = 0.17  # a face shorter than this share of the picture's long side gets a touch-up
TINY = 24  # pixels: smaller than this there is nothing to work from
MAX_FACES = 2

AUTO_FETCH = os.environ.get("BURROW_FACE_FINDER", "auto") != "off"  # "off": never download (tests, offline PCs)
_last_try = 0.0
_lock = threading.Lock()
_session: Any = None
_fetching = False
state: dict[str, Any] = {"detector": "", "error": ""}


# ---------------- the detector file ----------------

def have_model() -> bool:
    return MODEL_FILE.exists() and MODEL_FILE.stat().st_size > 1_000_000


def fetch_model(timeout: float = 120) -> bool:
    """Download the face finder once. Safe to call often; returns True when the file is there."""
    global _fetching
    if have_model():
        return True
    with _lock:
        if _fetching:
            return False
        _fetching = True
    try:
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        part = MODEL_FILE.with_suffix(".part")
        url = f"{config.HF_ENDPOINT}/{REPO}/resolve/main/{MODEL}/model.onnx"
        with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(timeout, connect=15)) as r:
            r.raise_for_status()
            with part.open("wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
        if part.stat().st_size < 1_000_000:  # an error page, not a model
            part.unlink(missing_ok=True)
            raise ValueError("the file was too small to be the face finder")
        part.replace(MODEL_FILE)
        state["error"] = ""
        return True
    except Exception as e:  # noqa: BLE001 - no network, blocked host, disk full...: the cascades take over
        state["error"] = f"Couldn't download the face finder: {e}"
        return False
    finally:
        _fetching = False


def fetch_in_background() -> None:
    """Start the one-time download if it's needed (at most one try every ten minutes)."""
    global _last_try
    if not AUTO_FETCH or have_model() or _fetching or time.time() - _last_try < 600:
        return
    _last_try = time.time()
    threading.Thread(target=fetch_model, daemon=True).start()


# ---------------- detector 1: YOLO ----------------

def _open() -> Any:
    global _session
    if _session is None:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        _session = ort.InferenceSession(str(MODEL_FILE), opts, providers=["CPUExecutionProvider"])
    return _session


def _nms(boxes: Any, scores: Any, iou: float = 0.5) -> list[int]:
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


def decode_yolo(output: Any, size: tuple[int, int], infer: tuple[int, int], conf: float = 0.35) -> list[tuple[int, int, int, int, float]]:
    """Turn a YOLOv8 output ([4 + classes, boxes]: centre x, centre y, width, height, scores) into face boxes in
    the picture's own pixels: [(x, y, w, h, score)], best first."""
    import numpy as np
    out = np.asarray(output, dtype=np.float32)
    if out.ndim != 2 or out.shape[0] < 5:
        return []
    scores = out[4:, :].max(axis=0)
    hit = scores > conf
    if not hit.any():
        return []
    cx, cy, bw, bh = (out[i, hit] for i in range(4))
    scores = scores[hit]
    boxes = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], axis=1)
    sx, sy = size[0] / infer[0], size[1] / infer[1]
    faces = []
    for i in _nms(boxes, scores):
        x0, y0, x1, y1 = boxes[i]
        x, y = max(0, int(round(x0 * sx))), max(0, int(round(y0 * sy)))
        w = min(size[0], int(round(x1 * sx))) - x
        h = min(size[1], int(round(y1 * sy))) - y
        if w > 2 and h > 2:
            faces.append((x, y, w, h, float(scores[i])))
    return sorted(faces, key=lambda f: -f[4])


def _yolo(img: Any) -> list[tuple[int, int, int, int, float]]:
    import cv2
    import numpy as np
    sess = _open()
    meta = sess.get_modelmeta().custom_metadata_map or {}
    try:
        side = json.loads(meta.get("imgsz", "[640, 640]"))
        ih, iw = int(side[0]), int(side[1])
    except (ValueError, TypeError, IndexError):
        ih = iw = 640
    h, w = img.shape[:2]
    small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2RGB), (iw, ih), interpolation=cv2.INTER_AREA)
    data = np.ascontiguousarray(small.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
    with _lock:
        out = sess.run(None, {sess.get_inputs()[0].name: data})[0]
    return decode_yolo(out[0], (w, h), (iw, ih))


# ---------------- detector 2: cascades that must agree ----------------

def _iou(a: tuple[int, ...], b: tuple[int, ...]) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    return inter / (a[2] * a[3] + b[2] * b[3] - inter + 1e-9)


def _cascades(img: Any) -> list[tuple[int, int, int, int, float]]:
    import cv2
    gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    least = max(20, int(max(img.shape[:2]) * 0.025))
    found: list[list[tuple[int, int, int, int]]] = []
    for path, neighbours in ((cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml", 3),
                             (str(ANIME_CASCADE), 3),
                             (cv2.data.haarcascades + "haarcascade_frontalface_default.xml", 6)):
        c = cv2.CascadeClassifier(path)
        boxes = [] if c.empty() else c.detectMultiScale(gray, scaleFactor=1.08, minNeighbors=neighbours,
                                                       minSize=(least, least))
        found.append([tuple(int(v) for v in b) for b in boxes])
    faces: list[tuple[int, int, int, int, float]] = []
    for n, boxes in enumerate(found):
        for b in boxes:
            agreed = any(_iou(b, o) > 0.3 for m, other in enumerate(found) if m != n for o in other)
            if agreed and not any(_iou(b, f) > 0.3 for f in faces):
                faces.append((*b, 0.6))
    return faces


# ---------------- what images.py asks ----------------

def detect(path: Path) -> list[tuple[int, int, int, int, float]]:
    """Faces in a picture file as (x, y, w, h, score), best first. Never raises."""
    try:
        import cv2
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            return []
        if have_model():
            try:
                state["detector"] = "yolo"
                return _yolo(img)
            except Exception as e:  # noqa: BLE001 - a bad download or an unexpected model: fall back, try afresh later
                state["error"] = f"The face finder didn't run: {e}"
        fetch_in_background()  # so the accurate finder is there for the next picture
        state["detector"] = "cascades"
        return _cascades(img)
    except Exception as e:  # noqa: BLE001
        state["error"] = f"Looking for faces failed: {e}"
        return []


GROUP_SMALL = 0.34  # with two or three people every face but a real close-up is redrawn, each with its own look


def touch_up_boxes(path: Path, size: tuple[int, int] | None = None, small: float = SMALL,
                   limit: int = MAX_FACES) -> list[list[int]]:
    """The squares to redraw: around each face that is too small to have come out well. [[x, y, side, side]] in
    picture pixels, with room around the face so the new one blends into hair and neck."""
    faces = detect(path)
    if not faces:
        return []
    if size is None:
        import cv2
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            return []
        size = (img.shape[1], img.shape[0])
    return boxes_for(faces, size, small, limit)


def boxes_for(faces: list[tuple[int, int, int, int, float]], size: tuple[int, int], small: float = SMALL,
              limit: int = MAX_FACES) -> list[list[int]]:
    w, h = size
    out: list[list[int]] = []
    for x, y, fw, fh, _score in faces:
        face = max(fw, fh)
        if face < TINY or face >= small * max(w, h):
            continue
        side = min(int(face * 2.0) // 8 * 8, w // 8 * 8, h // 8 * 8)
        if side < 48:
            continue
        bx = min(max(0, x + fw // 2 - side // 2), w - side)
        by = min(max(0, y + fh // 2 - side // 2), h - side)
        if any(abs(bx - o[0]) < o[2] and abs(by - o[1]) < o[2] for o in out):  # overlapping squares would fight
            continue
        out.append([bx, by, side, side])
        if len(out) >= limit:
            break
    return out
