"""Cut a person out of a picture (transparent background), for visual novel characters (v0.38.0).

It uses BiRefNet lite (MIT licence, the ONNX copy in onnx-community/BiRefNet_lite-ONNX on Hugging Face), run with
onnxruntime on the processor, so the graphics card is never touched. The file (about 200 MB) is downloaded once into
models/tools the first time it is needed, opened only while it works and closed a few minutes later.

When the file can't be had (no internet, blocked), callers fall back to the plain picture in a frame.

v0.99.0: sharper cut-outs with BiRefNet v2 (Comfy-Org/BiRefNet-v2, 625 MB), which runs inside the picture engine on
the graphics card (about 3 GB for a moment, through the usual room and RAM checks, as a small engine job). It keeps
fine hair, wires and thin straps that the lite model loses. It's fetched by itself the first time a cut-out is made
(online only) and used from then on; the lite model stays as the fallback (engine busy for too long, no graphics
card, an old engine, or a call from inside the app's own event loop, which can't wait for an engine job).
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


V2_ON = os.environ.get("BURROW_CUTOUT_V2", "auto") != "off"  # tests switch the engine path off
V2_WAIT_S = 150  # longer than this in the engine's queue: use the lite model instead
_v2_asked = False
_v2_kit: Any = None


def v2_kit() -> Any:
    """The BiRefNet v2 kit (one file), registered with the picture-engine jobs the first time it's needed."""
    global _v2_kit
    if _v2_kit is None:
        from . import engine_jobs
        _v2_kit = engine_jobs.KITS.get("cutout_v2") or engine_jobs.register(engine_jobs.Kit(
            "cutout_v2", "Sharper cut-outs (BiRefNet v2)",
            {"model": {"repo": "Comfy-Org/BiRefNet-v2", "path": "background_removal/birefnet_v2_dis5k_bf16.safetensors",
                       "kind": "background_removal", "size_mb": 625, "label": "BiRefNet v2 cut-out model"}},
            licence="BiRefNet is MIT licensed: fine for anything.",
            need_mb=lambda p: {"need_mb": 3300, "min_mb": 3300}, ram_mb=2500,
            about="Cleaner edges on hair, wires and thin things."))
    return _v2_kit


def _v2_fetch() -> None:
    """Ask for the v2 file once per run of Burrow (online only, never in tests)."""
    global _v2_asked
    if _v2_asked or not AUTO_FETCH or not V2_ON:
        return
    _v2_asked = True
    try:
        from . import modes
        if modes.online_allowed() and not v2_kit().ready():
            v2_kit().install()
    except Exception:  # noqa: BLE001 - no room or offline: the lite model does the job
        pass


def _on_event_loop() -> bool:
    import asyncio
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def v2_mask(img: Any) -> Any:
    """The mask from BiRefNet v2 in the picture engine, or None (not installed, no engine, busy, failed)."""
    if not V2_ON or _on_event_loop() or not config.MAIN_LOOP:
        return None
    kit = v2_kit()
    if not kit.ready():
        _v2_fetch()
        return None
    from PIL import Image

    from . import engine_jobs
    rgb = img.convert("RGB")
    name = f"burrow-cut-{os.getpid()}-{int(time.time() * 1000)}.png"
    src = config.COMFY_WORK_DIR / "input" / name
    src.parent.mkdir(parents=True, exist_ok=True)
    rgb.save(src)
    box: dict[str, Any] = {}

    async def run(job: dict[str, Any], files: dict[str, str], ctx: Any) -> None:
        load_info = await _info("LoadBackgroundRemovalModel")
        cut_info = await _info("RemoveBackground")
        if not load_info or not cut_info:
            raise engine_jobs.JobError("The picture engine is too old for sharper cut-outs.", "old_engine")
        g = engine_jobs.Graph()
        loader = g.add("LoadBackgroundRemovalModel", **{_name(load_info, "COMBO", "bg_removal_name", files): files["model"]})
        pic = g.add("LoadImage", image=name)
        cut_in: dict[str, Any] = {}
        for n, spec in _inputs(cut_info).items():
            t = spec[0] if isinstance(spec, (list, tuple)) and spec else ""
            if t == "IMAGE":
                cut_in[n] = [pic, 0]
            elif isinstance(t, str) and "BACKGROUND_REMOVAL" in t:
                cut_in[n] = [loader, 0]
            elif n == "resolution":
                cut_in[n] = 1024
        outs = list(cut_info.get("output") or ["MASK"])
        m_out = outs.index("MASK") if "MASK" in outs else 0
        as_pic = g.add("MaskToImage", mask=[g.add("RemoveBackground", **cut_in), m_out])
        g.add("SaveImage", images=[as_pic, 0], filename_prefix="burrow-cut/m")
        got = await ctx.run(g.nodes, "Cutting out")
        if got:
            box["file"] = engine_jobs.output_path(got[0])

    try:
        job = engine_jobs.manager.start(kit, {}, run, label="Cut-out")
        end = time.time() + V2_WAIT_S
        while job["state"] in ("queued", "preparing", "running") and time.time() < end:
            time.sleep(0.3)
        if job["state"] in ("queued", "preparing", "running"):
            engine_jobs.manager.cancel(job["id"])
            return None
        f = box.get("file")
        if job["state"] != "done" or not f or not f.exists():
            return None
        with Image.open(f) as m:
            out = m.convert("L").resize(rgb.size, Image.BILINEAR)
        f.unlink(missing_ok=True)
        return out
    except Exception:  # noqa: BLE001 - anything wrong: the lite model does it
        return None
    finally:
        src.unlink(missing_ok=True)


async def _info(node: str) -> dict[str, Any]:
    from . import comfy
    try:
        return await comfy.manager.object_info(node)
    except Exception:  # noqa: BLE001
        return {}


def _inputs(info: dict[str, Any]) -> dict[str, Any]:
    i = info.get("input") or {}
    return {**(i.get("required") or {}), **(i.get("optional") or {})}


def _name(info: dict[str, Any], _kind: str, default: str, _files: dict[str, str]) -> str:
    """The loader's file-name input (the first input, whatever a newer engine calls it)."""
    names = list(_inputs(info))
    return default if default in names or not names else names[0]


def mask(img: Any) -> Any:
    """A greyscale mask (PIL "L", same size as img): white = the person. BiRefNet v2 in the picture engine when it's
    there (v0.99.0), otherwise the lite model on the processor."""
    try:
        m = v2_mask(img)
    except Exception:  # noqa: BLE001
        m = None
    if m is not None:
        return m
    _v2_fetch()
    return _lite_mask(img)


def _lite_mask(img: Any) -> Any:
    """A greyscale mask (PIL "L", same size as img) from BiRefNet lite on the processor."""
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
    if not fetch() and not (V2_ON and v2_kit().ready()):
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
