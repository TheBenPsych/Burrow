"""v0.56.0 faster pictures and clips.

Three speed-ups the picture engine (ComfyUI) already knows, used only after Burrow has checked on this PC that each
one is really faster and the picture still looks the same:

- step caching (the engine's EasyCache node): near-identical steps are skipped, about 1.5-2x faster;
- faster maths (SageAttention, the engine's --use-sage-attention): about 20-30% faster on RTX 30-series cards;
- compiled models (the engine's TorchCompileModel node): a version of the model built for this card, once.

v0.75.1 adds:
- the newer faster maths that is built into the picture engine itself (its --use-ck-attention): nothing to install,
  tried first by the speed test, and the older add-on is only tried when this one isn't kept;
- Quick draw: SDXL-type models (Illustrious, Pony, NoobAI) draw in 8 steps with the DMD2 speed-up file;
- the light decoder for Fast clips: a 45 MB stand-in for the last step of a clip that needs far less memory.

The speed tuner draws the same test picture with and without each one, keeps what is faster and looks the same,
and saves the result per picture model ("speed_profiles"). Nothing here changes how much graphics card memory a
picture needs, so the fit checks stay exactly as they were.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import config, db, host

router = APIRouter()

PREFS = "speed"  # {"cache": bool, "sage": bool, "compile": bool}: the user's switches (all on = let Burrow decide)
PROFILES = "speed_profiles"  # {model file: {"cache": bool, "compile": bool, "tested_at", "results": [...]}}
ENGINE = "speed_engine"  # {"sage": bool | None (untested), "error": str}
DEFAULT_PREFS = {"cache": True, "sage": True, "compile": True, "finish_upscale": False,
                 "quick_draw": False, "light_decode": True, "sparse_attention": True}
CK_FLAG = "--use-ck-attention"
SAGE_FLAG = "--use-sage-attention"
# Quick draw (v0.75.1): the DMD2 speed-up for SDXL-type models, from its makers' own page.
QUICK = {"repo": "tianweiy/DMD2", "path": "dmd2_sdxl_4step_lora_fp16.safetensors",
         "file": "dmd2_sdxl_4step_lora_fp16.safetensors", "size_mb": 394, "label": "Quick draw speed-up (DMD2)"}
QUICK_SETTINGS = {"steps": 8, "cfg": 1.0, "sampler": "lcm", "scheduler": "exponential"}

CACHE_THRESHOLD = 0.2  # the engine's own default: higher skips more steps but drifts further from the plain picture
FEW_STEPS = 12  # Lightning / Turbo / 4-step models: nothing to skip, so step caching stays off
SAME_LOOK = 0.06  # average difference (0-1) between the plain and the faster test picture that still counts as the same
FASTER = 0.9  # a speed-up has to save at least 10% to be kept
SAGE_PKG = "sageattention==1.0.6"  # pure-Triton version: no compiling on the user's PC


def prefs() -> dict[str, bool]:
    got = db.get_setting(PREFS, {}) or {}
    return {k: bool(got.get(k, v)) for k, v in DEFAULT_PREFS.items()}


def profiles() -> dict[str, Any]:
    return db.get_setting(PROFILES, {}) or {}


def profile(model_file: str) -> dict[str, Any]:
    return profiles().get(model_key(model_file)) or {}


def model_key(model_file: str) -> str:
    return os.path.basename(str(model_file or "")).lower()


def engine_state() -> dict[str, Any]:
    return db.get_setting(ENGINE, {}) or {}


def picture_opts(model_file: str, steps: int, override: dict[str, Any] | None = None) -> dict[str, Any]:
    """What build_workflow adds for this model: {"easycache": threshold or 0, "compile": bool}.

    `override` (the speed tuner's test pictures) wins over the saved profile and the switches."""
    if override is not None:
        return {"easycache": float(override.get("cache") or 0), "compile": bool(override.get("compile"))}
    p, prof = prefs(), profile(model_file)
    cache = p["cache"] and prof.get("cache") is True and int(steps or 0) >= FEW_STEPS
    comp = p["compile"] and prof.get("compile") is True and compile_ready()
    return {"easycache": CACHE_THRESHOLD if cache else 0.0, "compile": comp}


def clip_cache(steps: int) -> float:
    """Step caching for clips: the HD clips (20+ steps) gain the most; the 4-step fast clips have nothing to skip.
    Clips have no per-model test yet, so it follows the switch and the saved result of any tested picture model
    (if step caching changed how pictures look on this PC, it stays off for clips too)."""
    if not prefs()["cache"] or int(steps or 0) < 16:
        return 0.0
    tested = [v for v in profiles().values() if "cache" in v]
    return CACHE_THRESHOLD if tested and all(v["cache"] for v in tested) else 0.0


# ---------------------------------------------------------------------------------------------- the engine's flags


def engine_args() -> list[str]:
    """Extra flags for starting the picture engine. SageAttention only once it's installed and the speed test (or a
    test that is running now) found it faster with the same-looking pictures."""
    st = engine_state()
    if not prefs()["sage"]:
        return []
    if st.get("ck") is True and ck_supported():  # v0.75.1: the engine's own newer version, nothing to install
        return [CK_FLAG]
    if st.get("sage") is True and st.get("installed") and extras_ready():
        return [SAGE_FLAG]
    return []


def ck_supported(refresh: bool = False) -> bool:
    """This picture engine knows --use-ck-attention (read from its own list of flags; nothing is run)."""
    if refresh or "ck" not in _ready:
        try:
            text = (Path(config.COMFY_MAIN).parent / "comfy" / "cli_args.py").read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        _ready["ck"] = CK_FLAG in text
    return _ready["ck"]


def note_start_failed(args: list[str], log_tail: str) -> bool:
    """The engine didn't start. If it was started with SageAttention, turn that off and say "try again"."""
    if CK_FLAG in args:
        st = engine_state()
        st.update(ck=False, error=("The newer faster maths didn't work with this picture engine: "
                                   + (log_tail.strip().splitlines() or ["no details"])[-1])[:300])
        db.set_setting(ENGINE, st)
        logging.warning("Picture engine failed with --use-ck-attention: turned it off")
        return True
    if SAGE_FLAG not in args:
        return False
    st = engine_state()
    st.update(sage=False, error=("The faster maths didn't work with this picture engine: "
                                 + (log_tail.strip().splitlines() or ["no details"])[-1])[:300])
    db.set_setting(ENGINE, st)
    logging.warning("Picture engine failed with SageAttention: turned it off")
    return True


_ready: dict[str, bool] = {}


def came_out_black(path: Path) -> bool:
    """A picture that is black (or one flat colour) all over: what faster maths does when it goes wrong."""
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            st = ImageStat.Stat(im.convert("L").resize((64, 64)))
        return st.stddev[0] < 1.0 and st.mean[0] < 8
    except Exception:  # noqa: BLE001
        return False


def note_black_picture() -> bool:
    """A real picture came out black while faster maths was on: switch it off (the engine restarts the normal way
    for the next picture). Returns True when something was switched off."""
    st = engine_state()
    if not prefs()["sage"] or not (st.get("ck") is True or st.get("sage") is True):
        return False
    st.update(ck=False if st.get("ck") is True else st.get("ck"), sage=False if st.get("sage") is True else st.get("sage"),
              error="A picture came out black with the faster maths on, so Burrow switched it off.")
    db.set_setting(ENGINE, st)
    logging.warning("Black picture with faster attention: turned it off")
    return True


# ---------------------------------------------------------------------------------------------- quick draw

def quick_file() -> str | None:
    """The installed DMD2 speed-up file (as the engine names it), or None."""
    from . import downloads
    m = db.get_model(downloads.model_id_for(QUICK["repo"], QUICK["path"]))
    if m and (config.kind_dir("lora") / m["files"][0]).exists():
        return m["files"][0]
    for m in db.list_models("lora"):
        if Path(m["files"][0]).name == QUICK["file"] and (config.kind_dir("lora") / m["files"][0]).exists():
            return m["files"][0]
    return None


def quick_install() -> dict[str, Any] | None:
    """Start downloading the Quick draw file (394 MB) unless it's here or on its way."""
    from . import downloads
    if quick_file():
        return None
    mid = downloads.model_id_for(QUICK["repo"], QUICK["path"])
    for j in downloads.manager.list():
        if j["model_id"] == mid and j["state"] in ("queued", "downloading", "paused"):
            return j
    return downloads.manager.start_image(
        model_id=mid, source="hf", repo=QUICK["repo"], name=QUICK["label"],
        items=[{"url": downloads.hf_url(QUICK["repo"], QUICK["path"]), "dest": QUICK["file"]}],
        size_bytes=QUICK["size_mb"] * 1024 * 1024, meta={"source": "hf", "hf_path": QUICK["path"], "kit": True,
                                                         "base_model": "SDXL 1.0", "speedup": "dmd2"},
        kind_hint="lora")


def quick_draw(settings: dict[str, Any], p: dict[str, Any]) -> dict[str, Any]:
    """What Quick draw changes for this picture ({} = nothing). Only SDXL-type models that draw the normal way,
    only when you didn't set steps or a sampler yourself, and never for the speed test's own pictures."""
    if not prefs()["quick_draw"] or settings.get("family") != "sdxl" or settings.get("vpred"):
        return {}
    if p.get("speed_override") is not None or any(p.get(k) is not None for k in ("steps", "cfg", "sampler", "scheduler")):
        return {}
    if int(settings.get("steps") or 0) <= QUICK_SETTINGS["steps"]:  # already a few-step model (Lightning, Turbo…)
        return {}
    f = quick_file()
    if not f:
        return {}
    return {**QUICK_SETTINGS, "loras": [{"file": f, "strength": 1.0}, *(settings.get("loras") or [])], "quick_draw": True}


def _py_has(code: str) -> bool:
    try:
        r = subprocess.run([config.COMFY_PYTHON, "-c", code], capture_output=True, timeout=60, **host.spawn_kwargs())
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def extras_ready(refresh: bool = False) -> bool:
    """SageAttention and Triton are importable by the picture engine's own Python."""
    if refresh or "sage" not in _ready:
        _ready["sage"] = os.path.exists(config.COMFY_PYTHON) and _py_has("import triton, sageattention")
    return _ready["sage"]


def compile_ready(refresh: bool = False) -> bool:
    """torch.compile needs Triton (on Windows, the triton-windows package)."""
    if refresh or "triton" not in _ready:
        _ready["triton"] = os.path.exists(config.COMFY_PYTHON) and _py_has("import triton")
    return _ready["triton"]


def torch_version() -> str:
    try:
        r = subprocess.run([config.COMFY_PYTHON, "-c", "import torch; print(torch.__version__)"], capture_output=True,
                           text=True, timeout=120, **host.spawn_kwargs())
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def triton_spec(torch_ver: str, windows: bool) -> str | None:
    """The Triton to install next to this torch. Linux torch wheels already bring their own (None = nothing to do).
    triton-windows follows torch: 2.6 -> 3.2, 2.7 -> 3.3, 2.8 -> 3.4, 2.9 -> 3.5, and so on."""
    if not windows:
        return None
    m = re.match(r"(\d+)\.(\d+)", torch_ver or "")
    if not m:
        return "triton-windows"
    major, minor = int(m.group(1)), int(m.group(2))
    if major != 2 or minor < 6:
        return "triton-windows<3.2"
    t = minor - 4  # 2.6 -> 3.2
    return f"triton-windows<3.{t + 1}"


install = {"state": "idle", "status": "", "error": ""}


async def install_extras() -> dict[str, Any]:
    """Put Triton and SageAttention into the picture engine's Python (about 300 MB, once). Never touches torch."""
    from .main import online_checks  # late import: main imports this module
    if install["state"] == "working":
        return install
    if online_checks() == "off":
        install.update(state="error", error="Going online is off (Settings → Privacy and online), so Burrow can't "
                                            "download the speed-up add-ons.")
        return install
    if not os.path.exists(config.COMFY_PYTHON):
        install.update(state="error", error="The picture engine isn't installed yet.")
        return install
    install.update(state="working", status="Checking the picture engine…", error="")
    try:
        tv = await asyncio.to_thread(torch_version)
        pkgs = [p for p in (triton_spec(tv, host.WINDOWS), SAGE_PKG) if p]
        install["status"] = "Downloading the speed-up add-ons (about 300 MB, once)…"
        args = [config.COMFY_PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                "--upgrade-strategy", "only-if-needed", *pkgs]
        r = await asyncio.to_thread(subprocess.run, args, capture_output=True, text=True, timeout=1800,
                                    **host.spawn_kwargs())
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout or "pip failed").strip().splitlines()[-1][:300])
        ok = await asyncio.to_thread(extras_ready, True)
        await asyncio.to_thread(compile_ready, True)
        if not ok:
            raise RuntimeError("The add-ons installed but the picture engine can't load them.")
        db.set_setting(ENGINE, {**engine_state(), "installed": True, "sage": None, "error": "", "torch": tv})
        install.update(state="done", status="Installed. Burrow tests them on the next speed test.")
    except Exception as e:  # noqa: BLE001 - a failed add-on never breaks pictures; they keep their normal speed
        install.update(state="error", error=f"Couldn't install the speed-up add-ons: {e}")
    return install


def finish_upscale(p: dict[str, Any]) -> bool:
    """Make a picture twice the size straight after it's drawn and touched up, while its model is still loaded (no
    swap in between). Off by default; never for quick tests, speed-test pictures or pictures that are already a redo."""
    if p.get("scratch") or p.get("init_image") or p.get("quick") or p.get("no_finish"):
        return False
    want = p.get("finish_upscale")
    return bool(prefs()["finish_upscale"] if want is None else want)


# ---------------------------------------------------------------------------------------------- the speed tuner


def difference(a: Path, b: Path) -> float:
    """How different two pictures look, 0 (the same) to 1: small greyscale copies, average pixel difference."""
    from PIL import Image, ImageChops, ImageStat
    with Image.open(a) as x, Image.open(b) as y:
        x2 = x.convert("L").resize((96, 96))
        y2 = y.convert("L").resize((96, 96))
        return round(ImageStat.Stat(ImageChops.difference(x2, y2)).mean[0] / 255, 4)


def decide(base_s: float, base_img: Path, s: float, img: Path | None) -> dict[str, Any]:
    """Keep a speed-up when it's at least 10% faster and the picture looks the same."""
    if img is None or s <= 0 or base_s <= 0:
        return {"keep": False, "why": "the test picture failed"}
    diff = difference(base_img, img)
    gain = 1 - s / base_s
    keep = s <= base_s * FASTER and diff <= SAME_LOOK
    why = (f"{round(gain * 100)}% faster, looks the same" if keep else
           f"looked different ({round(diff * 100)}% change)" if diff > SAME_LOOK else
           f"only {max(0, round(gain * 100))}% faster")
    return {"keep": keep, "seconds": round(s, 1), "difference": diff, "gain": round(gain, 3), "why": why}


tune_state: dict[str, Any] = {"state": "idle", "status": "", "model": "", "results": [], "error": ""}

TEST_PROMPT = "a cozy cottage by a lake at sunset, detailed, soft light"


async def _test_picture(model_id: str, override: dict[str, Any], seed: int) -> tuple[float, Path | None]:
    """Draw one test picture (not kept in the gallery). Returns (seconds spent drawing, picture file)."""
    from . import images
    job = images.manager.start({"model_id": model_id, "prompt": TEST_PROMPT, "negative": "", "batch": 1, "seed": seed,
                                "loras": [], "style": None, "quick": True, "face_fix": False, "scratch": True,
                                "speed_override": override})
    while True:
        j = images.manager.jobs.get(job["id"]) or {}
        if j.get("state") in ("done", "error", "cancelled"):
            break
        await asyncio.sleep(0.5)
    files = [Path(f) for f in j.get("scratch") or []]
    if j.get("state") != "done" or not files:
        return 0.0, None
    took = float(j.get("drew_seconds") or 0)
    return took, files[0]


async def tune(model_id: str, say: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Test each speed-up on this PC for one picture model and save what's worth keeping."""
    from . import comfy
    say = say or (lambda m: None)
    model = db.get_model(model_id) or {}
    model_file = (model.get("files") or [""])[0]
    if not model_file:
        raise ValueError("Pick a picture model first.")
    p = prefs()
    seed = 424242
    made: list[Path] = []
    results: list[dict[str, Any]] = []
    try:
        say("Drawing a test picture the normal way…")
        await _test_picture(model_id, {}, seed)  # warm-up: loading the model shouldn't count against the first one
        base_s, base_img = await _test_picture(model_id, {}, seed)
        if base_img is None:
            raise RuntimeError("The normal test picture didn't work, so there's nothing to compare with.")
        made.append(base_img)
        results.append({"what": "normal", "seconds": round(base_s, 1)})
        prof: dict[str, Any] = {"tested_at": time.time()}
        if p["cache"]:
            say("Trying step caching…")
            s, img = await _test_picture(model_id, {"cache": CACHE_THRESHOLD}, seed)
            made += [img] if img else []
            r = decide(base_s, base_img, s, img)
            prof["cache"] = r["keep"]
            results.append({"what": "cache", **r})
        ck_kept = False
        if p["sage"] and ck_supported(True):  # v0.75.1: the engine's own newer faster maths, nothing to install
            say("Trying the newer faster maths (the picture engine restarts once)…")
            db.set_setting(ENGINE, {**engine_state(), "ck": True})
            await comfy.manager.stop()
            try:
                await _test_picture(model_id, {}, seed)  # warm-up after the restart
                s, img = await _test_picture(model_id, {}, seed)
            except Exception:  # noqa: BLE001
                s, img = 0.0, None
            made += [img] if img else []
            r = decide(base_s, base_img, s, img)
            ck_kept = bool(r["keep"])
            db.set_setting(ENGINE, {**engine_state(), "ck": ck_kept, "error": "" if ck_kept else r["why"]})
            if not ck_kept:
                await comfy.manager.stop()  # back to the normal engine
            results.append({"what": "ck", **r})
        st = engine_state()
        if p["sage"] and not ck_kept and st.get("installed") and extras_ready():
            say("Trying the faster maths (the picture engine restarts once)…")
            db.set_setting(ENGINE, {**st, "sage": True})
            await comfy.manager.stop()
            try:
                await _test_picture(model_id, {}, seed)  # warm-up after the restart
                s, img = await _test_picture(model_id, {}, seed)
            except Exception:  # noqa: BLE001
                s, img = 0.0, None
            made += [img] if img else []
            r = decide(base_s, base_img, s, img)
            db.set_setting(ENGINE, {**engine_state(), "sage": bool(r["keep"]), "error": "" if r["keep"] else r["why"]})
            if not r["keep"]:
                await comfy.manager.stop()  # back to the normal engine
            results.append({"what": "sage", **r})
        if p["compile"] and compile_ready():
            say("Building a version of the model for your card (the first time takes a few minutes)…")
            await _test_picture(model_id, {"compile": True}, seed)  # the build itself
            s, img = await _test_picture(model_id, {"compile": True}, seed)
            made += [img] if img else []
            r = decide(base_s, base_img, s, img)
            prof["compile"] = r["keep"]
            results.append({"what": "compile", **r})
        prof["results"] = results
        all_p = profiles()
        all_p[model_key(model_file)] = prof
        db.set_setting(PROFILES, all_p)
        return {"model": model_file, "results": results, "profile": prof}
    finally:
        for f in made:
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass


async def _run_tune(model_id: str) -> None:
    tune_state.update(state="working", status="Starting…", results=[], error="", model=model_id)
    try:
        out = await tune(model_id, lambda m: tune_state.update(status=m))
        tune_state.update(state="done", status="Done", results=out["results"])
    except Exception as e:  # noqa: BLE001
        logging.exception("Speed test failed")
        tune_state.update(state="error", error=str(e)[:300])


# ---------------------------------------------------------------------------------------------- API


class PrefsIn(BaseModel):
    finish_upscale: bool | None = None
    cache: bool | None = None
    sage: bool | None = None
    compile: bool | None = None
    quick_draw: bool | None = None
    light_decode: bool | None = None
    sparse_attention: bool | None = None


class TuneIn(BaseModel):
    model_id: str = ""


def summary() -> dict[str, Any]:
    st = engine_state()
    return {"prefs": prefs(), "profiles": profiles(), "engine": {
        "installed": bool(st.get("installed")), "sage": st.get("sage"), "ck": st.get("ck"),
        "ck_supported": _ready.get("ck"), "quick_ready": bool(quick_file()), "error": st.get("error", ""),
        "extras_ready": _ready.get("sage"), "compile_ready": _ready.get("triton")},
        "sparse": {k: v for k, v in (db.get_setting("sparse_attention_state", {}) or {}).items() if k in ("off", "kept", "why")},
        "install": install, "tune": tune_state}


@router.get("/api/speed")
async def get_speed() -> dict[str, Any]:
    await asyncio.to_thread(extras_ready)
    await asyncio.to_thread(compile_ready)
    await asyncio.to_thread(ck_supported)
    return summary()


@router.post("/api/speed/prefs")
async def set_prefs(body: PrefsIn) -> dict[str, Any]:
    cur = prefs()
    cur.update({k: v for k, v in body.model_dump().items() if v is not None})
    db.set_setting(PREFS, cur)
    if body.sparse_attention is False:  # switched off by hand: time it afresh if it's switched on again
        db.set_setting("sparse_attention_state", {})
    try:  # the small files these two switches need are fetched by themselves (when going online is allowed)
        from .main import online_checks
        if online_checks() != "off":
            if body.quick_draw:
                quick_install()
            if body.light_decode:
                from . import video
                video.light_install()
    except Exception:  # noqa: BLE001 - the switch is saved either way; the file can be fetched later
        logging.info("Couldn't start a speed-up download", exc_info=True)
    return summary()


@router.post("/api/speed/install")
async def start_install() -> dict[str, Any]:
    if install["state"] != "working":
        install.update(state="working", status="Starting…", error="")
        asyncio.get_running_loop().create_task(_install_task())
    return summary()


async def _install_task() -> None:
    from . import images
    install["state"] = "idle"  # let install_extras take it
    out = await install_extras()
    # fully automatic: once the add-ons are in, test them straight away on the last picture model used
    if out.get("state") == "done" and images.manager.last_model_id and tune_state["state"] != "working":
        await _run_tune(images.manager.last_model_id)


@router.post("/api/speed/tune")
async def start_tune(body: TuneIn) -> dict[str, Any]:
    from . import images
    if tune_state["state"] == "working":
        raise HTTPException(409, "A speed test is already running.")
    mid = body.model_id or images.manager.last_model_id or ""
    if not mid:
        raise HTTPException(400, "Draw one picture first, or pick a picture model, then run the speed test.")
    asyncio.get_running_loop().create_task(_run_tune(mid))
    return summary()


@router.post("/api/speed/forget")
async def forget() -> dict[str, Any]:
    """Back to normal speed: forget every test result (the add-ons stay installed but unused until tested again)."""
    db.set_setting(PROFILES, {})
    db.set_setting(ENGINE, {**engine_state(), "sage": None, "ck": None})
    return summary()
