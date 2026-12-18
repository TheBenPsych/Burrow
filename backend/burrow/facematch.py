"""v0.93.0 face match score (idea batch 18, card 1): is the face in a new picture really the same person?

Burrow already checks hair and eye colours with the picture tagger (images._look_check). That can't tell two people
with the same colours apart. This module compares the face itself, on the processor (never the graphics card):

- Drawn and anime characters: CCIP from deepghs (deepghs/ccip_onnx, "ccip-caformer-24-randaug-pruned", about
  150 MB). It was made to tell anime characters apart, and gives a "difference" where below about 0.18 means
  "the same character".
- Real-looking people: OpenCV's YuNet face finder (about 230 KB) and SFace face recogniser (about 37 MB) from the
  OpenCV model zoo. Cosine similarity of 0.363 or more means "the same person".

Both become one 0-100 "match" so the rest of Burrow doesn't care which one ran: the model's own "same person" line
is 70, a perfect match is 100.

The reference faces are the character's portrait, their locked look and the best pictures in their look bank
(lookbank.py). Everything fails soft: no download, no face found or any error gives None ("not scored"), never a
lost picture.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from . import config, db

TOOLS_DIR = config.MODELS_DIR / "tools"
CCIP_REPO, CCIP_NAME = "deepghs/ccip_onnx", "ccip-caformer-24-randaug-pruned"
CCIP_THRESHOLD = 0.17847511429108218  # metrics.json of that model; read from the file when it's there
SFACE_THRESHOLD = 0.363  # OpenCV's own cosine line for SFace

# name -> (Hugging Face repo, file in the repo, file here, smallest believable size)
FILES: dict[str, tuple[str, str, str, int]] = {
    "ccip_feat": (CCIP_REPO, f"{CCIP_NAME}/model_feat.onnx", "ccip_feat.onnx", 50_000_000),
    "ccip_metrics": (CCIP_REPO, f"{CCIP_NAME}/model_metrics.onnx", "ccip_metrics.onnx", 500),
    "ccip_json": (CCIP_REPO, f"{CCIP_NAME}/metrics.json", "ccip_metrics.json", 20),
    "yunet": ("opencv/face_detection_yunet", "face_detection_yunet_2023mar.onnx", "yunet_2023mar.onnx", 100_000),
    "sface": ("opencv/face_recognition_sface", "face_recognition_sface_2021dec.onnx", "sface_2021dec.onnx", 10_000_000),
}
KIND_FILES = {"anime": ("ccip_feat", "ccip_metrics", "ccip_json"), "real": ("yunet", "sface")}

PASS = 75  # below this the face is touched up again (and the picture redrawn when that's cheap)
GOOD = 85  # this and above: good enough for the look bank
REDRAWS = 2  # big faces that miss are drawn again at most this often; after that, you're asked
MAX_REFS = 6

_lock = threading.Lock()
_fetching: set[str] = set()
_last_try: dict[str, float] = {}
_sessions: dict[str, Any] = {}
_refs: dict[str, tuple[tuple[str, ...], list[Any]]] = {}  # (character, kind) -> (reference picture ids, features)
_kinds: dict[str, str] = {}  # "character|first reference picture" -> "real" or "anime"
state: dict[str, Any] = {"error": ""}


def _auto_fetch() -> bool:
    return (os.environ.get("BURROW_FACE_MATCH", "auto") != "off"
            and os.environ.get("BURROW_FACE_FINDER", "auto") != "off")


def path(name: str) -> Path:
    return TOOLS_DIR / FILES[name][2]


def have(kind: str) -> bool:
    return all(path(n).exists() and path(n).stat().st_size >= FILES[n][3] for n in KIND_FILES[kind])


def _fetch(name: str, timeout: float = 600) -> bool:
    repo, inside, _, least = FILES[name]
    dest = path(name)
    if dest.exists() and dest.stat().st_size >= least:
        return True
    with _lock:
        if name in _fetching:
            return False
        _fetching.add(name)
    try:
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part")
        url = f"{config.HF_ENDPOINT}/{repo}/resolve/main/{inside}"
        with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(timeout, connect=15)) as r:
            r.raise_for_status()
            with part.open("wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
        if part.stat().st_size < least:
            part.unlink(missing_ok=True)
            raise ValueError("the file was too small (an error page, not the model)")
        part.replace(dest)
        return True
    except Exception as e:  # noqa: BLE001 - offline, blocked, disk full: pictures just aren't scored
        state["error"] = f"Couldn't download the face matcher ({name}): {e}"
        return False
    finally:
        _fetching.discard(name)


def fetch_in_background(kind: str) -> None:
    """Start the one-time download of one matcher (at most one try every ten minutes)."""
    if not _auto_fetch() or have(kind) or time.time() - _last_try.get(kind, 0) < 600:
        return
    _last_try[kind] = time.time()

    def run() -> None:
        for n in KIND_FILES[kind]:
            if not _fetch(n):
                return
    threading.Thread(target=run, daemon=True).start()


def status() -> dict[str, Any]:
    return {"anime": have("anime"), "real": have("real"), "error": state["error"]}


# ---------------- the two matchers ----------------

def _session(name: str) -> Any:
    if name not in _sessions:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        _sessions[name] = ort.InferenceSession(str(path(name)), opts, providers=["CPUExecutionProvider"])
    return _sessions[name]


def ccip_threshold() -> float:
    try:
        return float(json.loads(path("ccip_json").read_text())["threshold"])
    except (OSError, ValueError, KeyError, TypeError):
        return CCIP_THRESHOLD


MEAN = (0.48145466, 0.4578275, 0.40821073)
STD = (0.26862954, 0.26130258, 0.27577711)


def ccip_input(rgb: Any, size: int = 384) -> Any:
    """A picture (RGB array) as CCIP wants it: size x size, 0-1, CLIP mean and spread, channels first."""
    import cv2
    import numpy as np
    small = cv2.resize(rgb, (size, size), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    small = (small - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)
    return np.ascontiguousarray(small.transpose(2, 0, 1), dtype=np.float32)


def _ccip_features(crops: list[Any]) -> list[Any]:
    import numpy as np
    if not crops:
        return []
    sess = _session("ccip_feat")
    with _lock:
        out = sess.run(None, {sess.get_inputs()[0].name: np.stack([ccip_input(c) for c in crops])})[0]
    return [np.asarray(f, dtype=np.float32) for f in out]


def ccip_difference(a: Any, b: Any) -> float:
    import numpy as np
    try:
        sess = _session("ccip_metrics")
        with _lock:
            m = sess.run(None, {sess.get_inputs()[0].name: np.stack([a, b]).astype(np.float32)})[0]
        return float(m[0][1])
    except Exception:  # noqa: BLE001 - no metrics file: a plain cosine distance is close enough
        cos = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        return max(0.0, (1 - cos) / 2)


def anime_score(diff: float, threshold: float | None = None) -> int:
    """CCIP difference -> 0-100: 0 is 100, the "same character" line is 70, three times that line is 0."""
    thr = threshold or ccip_threshold()
    if diff <= thr:
        s = 100 - 30 * diff / thr
    else:
        s = 70 - 70 * (diff - thr) / (2 * thr)
    return int(round(max(0.0, min(100.0, s))))


def real_score(cos: float) -> int:
    """SFace cosine -> 0-100: 1 is 100, the "same person" line (0.363) is 70, 0 or less is 0."""
    if cos >= SFACE_THRESHOLD:
        s = 70 + 30 * (cos - SFACE_THRESHOLD) / (1 - SFACE_THRESHOLD)
    else:
        s = 70 * max(0.0, cos) / SFACE_THRESHOLD
    return int(round(max(0.0, min(100.0, s))))


def head_crop(img: Any, box: tuple[int, int, int, int, float] | list[int], grow: float = 2.2) -> Any:
    """A square around a face, grown so hair and the top of the shoulders are in it (CCIP knows a character by
    those too)."""
    x, y, w, h = (int(v) for v in list(box)[:4])
    H, W = img.shape[:2]
    side = int(max(w, h) * grow)
    cx, cy = x + w // 2, y + h // 2 + int(h * 0.1)
    x0, y0 = max(0, cx - side // 2), max(0, cy - side // 2)
    x1, y1 = min(W, x0 + side), min(H, y0 + side)
    return img[y0:y1, x0:x1]


def _read(src: Path) -> Any:
    import cv2
    return cv2.imread(str(src), cv2.IMREAD_COLOR)


def _yunet(img: Any) -> Any:
    import cv2
    h, w = img.shape[:2]
    det = cv2.FaceDetectorYN.create(str(path("yunet")), "", (w, h), 0.8, 0.3, 20)
    det.setInputSize((w, h))
    _, found = det.detect(img)
    return [] if found is None else sorted(found, key=lambda f: -float(f[2] * f[3]))


def has_real_face(src: Path) -> bool | None:
    """Does a picture show a real-looking face (YuNet finds one it's sure of)? None when it can't tell."""
    if not have("real"):
        return None
    try:
        img = _read(src)
        return None if img is None else bool(_yunet(img))
    except Exception:  # noqa: BLE001
        return None


def features(src: Path, kind: str, limit: int = 3) -> list[Any]:
    """The face features of each face in a picture (biggest first). [] when none, or the matcher isn't there."""
    if not have(kind):
        fetch_in_background(kind)
        return []
    try:
        img = _read(src)
        if img is None:
            return []
        if kind == "real":
            import cv2
            rec = cv2.FaceRecognizerSF.create(str(path("sface")), "")
            out = []
            for f in _yunet(img)[:limit]:
                v = rec.feature(rec.alignCrop(img, f))
                out.append(v.flatten())
            return out
        from . import faces
        import cv2
        boxes = sorted(faces.detect(src), key=lambda f: -f[2] * f[3])[:limit]
        crops = [cv2.cvtColor(head_crop(img, b), cv2.COLOR_BGR2RGB) for b in boxes]
        return _ccip_features([c for c in crops if c.size])
    except Exception as e:  # noqa: BLE001
        state["error"] = f"Face match didn't run: {e}"
        return []


def compare(a: Any, b: Any, kind: str) -> int:
    import numpy as np
    if kind == "real":
        cos = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        return real_score(cos)
    return anime_score(ccip_difference(a, b))


# ---------------- characters ----------------

def reference_ids(c: dict[str, Any]) -> list[str]:
    """The pictures that show what a character really looks like: portrait, locked look, then their look bank."""
    from . import lookbank
    ids = [c.get("portrait") or "", (c.get("look_recipe") or {}).get("image_id") or ""]
    ids += lookbank.best(c["id"], MAX_REFS)
    out: list[str] = []
    for i in ids:
        if i and i not in out and db.get_image(i):
            out.append(i)
    return out[:MAX_REFS]


def kind_for(c: dict[str, Any], model: dict[str, Any] | None = None, style: str | None = None) -> str:
    """"real" or "anime": the character's own portrait decides (a real face finder sure of it means real), else
    the picture model (a tag model or an anime style means anime)."""
    for i in reference_ids(c)[:1]:
        k = f"{c['id']}|{i}"
        if k in _kinds:
            return _kinds[k]
        im = db.get_image(i)
        if im:
            real = has_real_face(config.GALLERY_DIR / im["file"])
            if real is not None:
                _kinds[k] = "real" if real else "anime"
                return _kinds[k]
        if not have("real"):
            fetch_in_background("real")  # the small real-face finder decides; until it's here, the model does
    try:
        from .image_tools import wants_tags
        return "anime" if wants_tags(model, style) else "real"
    except Exception:  # noqa: BLE001
        return "anime"


def references(c: dict[str, Any], kind: str) -> list[Any]:
    ids = tuple(reference_ids(c))
    key = f"{c['id']}|{kind}"
    have_ = _refs.get(key)
    if have_ and have_[0] == ids:
        return have_[1]
    feats = []
    for i in ids:
        im = db.get_image(i)
        if im:
            got = features(config.GALLERY_DIR / im["file"], kind, 1)
            feats += got[:1]
    if feats:
        _refs[key] = (ids, feats)
    return feats


def score(src: Path, c: dict[str, Any], kind: str | None = None, model: dict[str, Any] | None = None) -> int | None:
    """How well the best face in a picture matches a character, 0-100. None: not scored (no reference, no face,
    no matcher yet)."""
    kind = kind or kind_for(c, model)
    refs = references(c, kind)
    if not refs:
        return None
    found = features(src, kind)
    if not found:
        return None
    best = 0
    for f in found:
        got = sorted((compare(f, r, kind) for r in refs), reverse=True)
        top = got[:2]
        best = max(best, int(round(sum(top) / len(top))))
    return best


def score_people(src: Path, character_ids: list[str], model: dict[str, Any] | None = None) -> dict[str, int]:
    """Each pictured character's best face match (several people: each face can only be the best for one)."""
    out = {}
    for cid in character_ids[:3]:
        c = db.get_character(cid)
        if c:
            s = score(src, c, None, model)
            if s is not None:
                out[cid] = s
    return out


def forget(cid: str = "") -> None:
    for d in (_refs, _kinds):
        for k in list(d):
            if not cid or k.startswith(f"{cid}|"):
                d.pop(k, None)
