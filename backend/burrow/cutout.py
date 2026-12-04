"""Cut a person out of a picture (transparent background), for visual novel characters (v0.38.0).

It uses BiRefNet lite (MIT licence, the ONNX copy in onnx-community/BiRefNet_lite-ONNX on Hugging Face), run with
onnxruntime on the processor, so the graphics card is never touched. The file (about 200 MB) is downloaded once into
models/tools the first time it is needed, opened only while it works and closed a few minutes later.

When the file can't be had (no internet, blocked), callers fall back to the plain picture in a frame.
"""

from __future__ import annotations

import io
import os
import threading
import time
from typing import Any

import httpx

from . import config

REPO = "onnx-community/BiRefNet_lite-ONNX"
FILE = "onnx/model.onnx"
TOOLS_DIR = config.MODELS_DIR / "tools" / "birefnet-lite"
MODEL_FILE = TOOLS_DIR / "model.onnx"
SIZE_MB = 215
SIDE = 1024
IDLE_CLOSE = 180
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)

_lock = threading.Lock()
_fetch_lock = threading.Lock()
_session: Any = None
_last_used = 0.0
state: dict[str, Any] = {"downloading": False, "done_mb": 0, "total_mb": SIZE_MB, "error": ""}
AUTO_FETCH = os.environ.get("BURROW_TAGGER_AUTO", "auto") != "off"  # tests switch downloads off the same way


def have_model() -> bool:
    return MODEL_FILE.exists() and MODEL_FILE.stat().st_size > 1_000_000


def status() -> dict[str, Any]:
    return {"ready": have_model(), **state}


def fetch() -> bool:
    """Download the model once (blocking). True when it's there."""
    if have_model():
        return True
    if not AUTO_FETCH:
        return False
    with _fetch_lock:
        if have_model():
            return True
        state.update(downloading=True, done_mb=0, error="")
        part = MODEL_FILE.with_suffix(".onnx.part")
        try:
            TOOLS_DIR.mkdir(parents=True, exist_ok=True)
            url = f"{config.HF_ENDPOINT}/{REPO}/resolve/main/{FILE}"
            with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(120, connect=15)) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length") or 0)
                if total:
                    state["total_mb"] = max(1, total // (1 << 20))
                with part.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 16):
                        f.write(chunk)
                        state["done_mb"] = part.stat().st_size // (1 << 20)
            if part.stat().st_size < 1_000_000:
                raise ValueError("the file was too small to be the cut-out model")
            part.replace(MODEL_FILE)
            return True
        except Exception as e:  # noqa: BLE001 - no network or blocked host: the frame fallback is used
            part.unlink(missing_ok=True)
            state["error"] = f"Couldn't download the cut-out tool: {e}"
            return False
        finally:
            state["downloading"] = False


def _open() -> Any:
    global _session
    if _session is None:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        _session = ort.InferenceSession(str(MODEL_FILE), opts, providers=["CPUExecutionProvider"])
        threading.Thread(target=_close_when_idle, daemon=True).start()
    return _session


def _close_when_idle() -> None:
    global _session
    while True:
        time.sleep(30)
        with _lock:
            if _session is not None and time.time() - _last_used > IDLE_CLOSE:
                _session = None
                return


def mask(img: Any) -> Any:
    """A greyscale mask (PIL "L", same size as img): white = the person."""
    import numpy as np
    from PIL import Image
    global _last_used
    rgb = img.convert("RGB")
    x = np.asarray(rgb.resize((SIDE, SIDE), Image.BILINEAR), dtype=np.float32) / 255.0
    x = (x - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)
    x = x.transpose(2, 0, 1)[None].astype(np.float32)
    with _lock:
        s = _open()
        out = s.run(None, {s.get_inputs()[0].name: x})[-1]
        _last_used = time.time()
    m = np.asarray(out, dtype=np.float32).reshape(out.shape[-2], out.shape[-1])
    if m.min() < 0 or m.max() > 1:  # logits
        m = 1 / (1 + np.exp(-m))
    m8 = (np.clip(m, 0, 1) * 255).astype("uint8")
    return Image.fromarray(m8, "L").resize(rgb.size, Image.BILINEAR)


def cut(img: Any, height: int = 900) -> bytes | None:
    """The person on a transparent background, trimmed and scaled to `height`, as PNG bytes. None when the tool is
    missing or the picture has no clear person in it."""
    from PIL import Image
    if not fetch():
        return None
    try:
        m = mask(img)
    except Exception:  # noqa: BLE001 - a broken model file: use the frame instead
        return None
    out = img.convert("RGBA")
    out.putalpha(m)
    box = m.point(lambda v: 255 if v > 40 else 0).getbbox()
    if not box:
        return None
    w, h = box[2] - box[0], box[3] - box[1]
    if w * h < img.size[0] * img.size[1] * 0.04:
        return None  # almost nothing found: not a person
    out = out.crop(box)
    if out.height > height:
        out = out.resize((max(1, round(out.width * height / out.height)), height), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
