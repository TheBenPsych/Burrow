"""The desktop app (v0.33.0): first-start setup and bringing your things over from the Docker version.

On the first start the app asks where your things should live (models, chats and settings, pictures, files the AI
makes), then downloads the two engines Burrow runs:

- the chat engine (llama.cpp's own Windows build for NVIDIA cards, the same version the Docker version uses);
- the picture engine (ComfyUI's own Windows "portable" package, with its Python and graphics card libraries inside).

Both come straight from their makers' release pages on GitHub. A download picks up where it stopped if the
internet drops, and is checked against GitHub's fingerprint (SHA-256) when GitHub gives one.

"Bring my stuff from Docker" copies the Docker version's chats, characters, settings, pictures, trained looks and
models into the desktop app's folders, using Docker's own copy command. The Docker version keeps its things, but is
left switched off afterwards, so the two never fill the graphics card together."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import config, host, sharing

router = APIRouter()

GITHUB_API = os.environ.get("BURROW_GITHUB_API", "https://api.github.com").rstrip("/")
LLAMA_BUILD = "b12973"  # keep in step with docker/Dockerfile (LLAMA_IMAGE). b12973: first builds that run Qwen4
COMFY_VERSION = "0.49.2"  # keep in step with docker/Dockerfile (COMFY_VERSION). 0.49: ACE Music V1 Flash, sparse attention

ENGINES: dict[str, dict[str, Any]] = {
    "chat": {
        "label": "Chat engine", "repo": "ggml-org/llama.cpp", "tag": LLAMA_BUILD, "about_gb": 0.6,
        # the engine itself, and the NVIDIA runtime files it needs (the second is optional in some releases)
        "assets": [(r"^llama-.*-bin-win-cuda-12[\d.]*-x64\.zip$", True), (r"^cudart-llama-bin-win-cuda-12[\d.]*-x64\.zip$", False)],
    },
    "pictures": {
        "label": "Picture engine", "repo": "Comfy-Org/ComfyUI", "tag": "v" + COMFY_VERSION, "about_gb": 2.0,
        "assets": [(r"^ComfyUI_windows_portable_nvidia(_cu12\d*)?\.7z$", True)],
    },
}

# v1.0.4: which ComfyUI portable package to take. The default package ("..._nvidia.7z") is built for CUDA 13 and runs
# ComfyUI's fast maths; "..._nvidia_cu126.7z" is ComfyUI's package for 10-series and older cards, where the fast maths
# is switched off ("Performance will be terrible", in ComfyUI's own log). Before v1.0.4 Burrow took the file whose name
# sorts last, which is the cu126 one. CUDA 13 needs an RTX 20-series or newer (Turing, compute 7.5+) and driver 580+.
PICTURE_ASSETS = {
    "13": [(r"^ComfyUI_windows_portable_nvidia\.7z$", True)],
    "12": [(r"^ComfyUI_windows_portable_nvidia(_cu12\d*)?\.7z$", True)],
}
CUDA13_DRIVER = 580
CUDA13_COMPUTE = 7.5


# Helper programs Burrow downloads for itself (not shown on the setup screen).
TOOLS: dict[str, dict[str, Any]] = {
    # 7-Zip's small command-line program, from 7-Zip's own GitHub: the picture engine's .7z uses a packing method
    # (BCJ2) that Python's unpacker can't read.
    "7zr": {"label": "7-Zip", "repo": "ip7z/7zip", "tag": "latest", "assets": [(r"^7zr\.exe$", True)]},
}


def llama_dir() -> Path:
    return Path(config.LLAMA_SERVER_BIN).parent


def comfy_root() -> Path:
    """The folder that holds python_embeded and ComfyUI (the portable package)."""
    return config.ENGINES_DIR / "comfy-portable"


ENGINE_MARK = "burrow-engine.txt"  # which llama.cpp build sits in the chat engine folder

# v0.75.2: the chat engine build for this PC's graphics card. NVIDIA is the CUDA build, as always. AMD and Intel Arc
# cards get the Vulkan build, and a PC with no separate card gets the processor-only build.
CHAT_ASSETS: dict[str, list[tuple[str, bool]]] = {
    "vulkan": [(r"^llama-.*-bin-win-vulkan-x64\.zip$", True)],
    "cpu": [(r"^llama-.*-bin-win-cpu-x64\.zip$", True)],
}


def card_kind() -> str:
    from . import gpu
    try:
        return gpu.card_kind()
    except Exception:  # noqa: BLE001
        return "nvidia"


_cuda_line: str | None = None


def _driver_and_compute() -> tuple[float, float]:
    """The NVIDIA driver version (e.g. 591.44) and the card's compute level (e.g. 8.6). (0, 0) when unknown."""
    import shutil
    import subprocess
    exe = shutil.which("nvidia-smi")
    if not exe:
        return 0.0, 0.0
    try:
        out = subprocess.run([exe, "--query-gpu=driver_version,compute_cap", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10, check=True, **host.no_window()).stdout
        return parse_driver_line(out)
    except Exception:  # noqa: BLE001 - an old driver that doesn't know compute_cap: treat as unknown
        return 0.0, 0.0


def parse_driver_line(out: str) -> tuple[float, float]:
    first = (out or "").strip().splitlines()[0] if (out or "").strip() else ""
    parts = [p.strip() for p in first.split(",")]
    try:
        driver = float(".".join(parts[0].split(".")[:2])) if parts and parts[0] else 0.0
        compute = float(parts[1]) if len(parts) > 1 and parts[1] else 0.0
    except ValueError:
        return 0.0, 0.0
    return driver, compute


def cuda_line(driver: float | None = None, compute: float | None = None) -> str:
    """"13" when this PC's card and driver can run the CUDA 13 picture engine, else "12" (the safe one). Env
    BURROW_PICTURE_CUDA=12|13 forces it."""
    global _cuda_line
    forced = os.environ.get("BURROW_PICTURE_CUDA", "")
    if forced in ("12", "13"):
        return forced
    if driver is None and compute is None and _cuda_line is not None:
        return _cuda_line
    if driver is None or compute is None:
        if card_kind() != "nvidia":
            _cuda_line = "12"
            return _cuda_line
        driver, compute = _driver_and_compute()
        _cuda_line = "13" if driver >= CUDA13_DRIVER and compute >= CUDA13_COMPUTE else "12"
        return _cuda_line
    return "13" if driver >= CUDA13_DRIVER and compute >= CUDA13_COMPUTE else "12"


def wanted_tag() -> str:
    """What the note in the chat engine folder should say for this PC."""
    kind = card_kind()
    return LLAMA_BUILD if kind == "nvidia" else f"{LLAMA_BUILD}+{kind}"


def engine_tag(folder: Path | None = None) -> str:
    """The llama.cpp build in the chat engine folder. Folders from before v0.48.0 have no note: they hold b12843."""
    try:
        return ((folder or llama_dir()) / ENGINE_MARK).read_text().strip() or "b12843"
    except OSError:
        return "b12843"


def engine_outdated() -> bool:
    """The desktop app's chat engine is older than the one this version of Burrow needs (new model families).
    v0.92.0: a build that failed its trial on this PC isn't fetched again."""
    from . import db
    return (host.DESKTOP and installed("chat") and engine_tag() != wanted_tag()
            and db.get_setting("engine_refused", "") != wanted_tag())


_engine_update_tried = False


def _new_llama_dir() -> Path:
    return llama_dir().with_name(llama_dir().name + ".new")


TRIAL_KEY = "engine_trial"  # v0.92.0: a new chat engine on trial: {"tag", "old_tag", "at"}
CHECK_TIMEOUT_S = 30


def engine_runs(folder: Path) -> bool:
    """v0.92.0 (batch 18, 9): the engine program in `folder` starts and answers --version. Uses no graphics memory
    worth speaking of, so it can run while nothing else is loaded. False = it crashed, hung or is missing pieces."""
    exe = folder / host.exe("llama-server")
    if not exe.exists():
        return False
    import subprocess
    try:
        r = subprocess.run([str(exe), "--version"], cwd=str(folder), capture_output=True, timeout=CHECK_TIMEOUT_S,
                           **host.no_window())
    except (OSError, subprocess.TimeoutExpired):
        return False
    text = (r.stdout + r.stderr).decode(errors="replace").lower()
    return r.returncode == 0 and ("version" in text or "build" in text)


def swap_in_new_engine() -> bool:
    """Put a downloaded newer chat engine in place. Only works while no engine program runs (Windows keeps a running
    program's folder locked), so callers try it just before starting one. False = nothing swapped (old one stays).
    v0.92.0: the new engine must start (--version) before it's swapped in, and the old one is kept next to it until a
    model has really loaded with the new one (trial_passed); if that load fails, roll_back() puts the old one back."""
    new, cur = _new_llama_dir(), llama_dir()
    if not (new / host.exe("llama-server")).exists() or engine_tag(new) != wanted_tag():
        return False
    if not engine_runs(new):
        remove_tree(new)  # broken download or a build this PC can't run: the old engine stays, try again next start
        from . import autolog
        autolog.record("engine", "A newer chat engine didn't start on this PC, so Burrow kept the one you had.")
        return False
    old = cur.with_name(cur.name + ".old")
    old_tag = engine_tag(cur) if cur.exists() else ""
    try:
        remove_tree(old)
        if cur.exists():
            os.replace(cur, old)
        try:
            os.replace(new, cur)
        except OSError:
            if old.exists() and not cur.exists():
                os.replace(old, cur)  # put the old one back: a working engine beats a half-swapped one
            return False
    except OSError:
        return False
    from . import db
    db.set_setting(TRIAL_KEY, {"tag": wanted_tag(), "old_tag": old_tag, "at": time.time()} if old.exists() else None)
    if not old.exists():
        remove_tree(old)
    return True


def on_trial() -> bool:
    from . import db
    return bool(db.get_setting(TRIAL_KEY, None)) and llama_dir().with_name(llama_dir().name + ".old").exists()


def trial_passed() -> None:
    """A model loaded with the new engine: it's kept, and the old copy is removed."""
    from . import autolog, db
    trial = db.get_setting(TRIAL_KEY, None)
    if not trial:
        return
    db.set_setting(TRIAL_KEY, None)
    remove_tree(llama_dir().with_name(llama_dir().name + ".old"))
    autolog.record("engine", f"Updated the chat engine to {trial.get('tag')} and checked it loads your model.")


def roll_back() -> bool:
    """The new engine couldn't load a model that loaded before: put the old one back (nothing may be running).
    The new build isn't tried again until Burrow names a newer one."""
    from . import autolog, db
    trial = db.get_setting(TRIAL_KEY, None) or {}
    cur = llama_dir()
    old = cur.with_name(cur.name + ".old")
    if not old.exists():
        return False
    bad = cur.with_name(cur.name + ".bad")
    try:
        remove_tree(bad)
        if cur.exists():
            os.replace(cur, bad)
        os.replace(old, cur)
    except OSError:
        return False
    remove_tree(bad)
    db.set_setting(TRIAL_KEY, None)
    db.set_setting("engine_refused", trial.get("tag") or wanted_tag())
    autolog.record("engine", f"The new chat engine ({trial.get('tag') or 'update'}) couldn't load your model, so Burrow "
                             "went back to the one that worked.")
    return True


async def update_chat_engine() -> bool:
    """v0.48.0: bring an existing desktop install's chat engine up to LLAMA_BUILD (needed for Qwen4). Downloads next to
    the old engine and swaps it in when nothing is running. Never raises: on any problem the old engine keeps working
    and the next start tries again."""
    global _engine_update_tried
    if not engine_outdated() or _engine_update_tried:
        return False
    _engine_update_tried = True  # once per start: no internet shouldn't slow every Send
    job = _job("chat")
    if job["state"] == "working":
        return False
    if not (_new_llama_dir() / host.exe("llama-server")).exists() or engine_tag(_new_llama_dir()) != wanted_tag():
        await install_engine("chat", dest=_new_llama_dir())
        if job["state"] != "done":
            return False
    return swap_in_new_engine()


# ---------- v0.95.0 the picture engine is updated too, tested first and kept on trial ----------

PIC_TRIAL_KEY = "picture_engine_trial"  # {"tag", "old_tag", "at"}
_pictures_update_tried = False


def pictures_tag(root: Path | None = None) -> str:
    """The ComfyUI version in a picture engine folder. Folders from before v0.95.0 have no note: they hold 0.46.0."""
    try:
        return ((root or comfy_root()) / ENGINE_MARK).read_text().strip() or "0.46.0"
    except OSError:
        return "0.46.0"


def pictures_cuda(root: Path | None = None) -> str:
    """The CUDA line ("12", "13") of the PyTorch inside a picture engine folder, "" when it can't be read."""
    base = (root or comfy_root()) / "python_embeded"
    for f in (base / "Lib" / "site-packages" / "torch" / "version.py", *base.glob("lib/python3*/site-packages/torch/version.py")):
        try:
            m = re.search(r"^cuda\s*(?::\s*\S+\s*)?=\s*['\"](\d+)\.", f.read_text(errors="replace"), re.M)
        except OSError:
            continue
        if m:
            return m.group(1)
    return ""


def pictures_build(root: Path | None = None) -> str:
    """Version plus CUDA line, e.g. "0.49.1+cu13": what a refusal or a speed note is about."""
    cuda = pictures_cuda(root)
    return pictures_tag(root) + (f"+cu{cuda}" if cuda else "")


def pictures_cuda_upgrade(root: Path | None = None) -> bool:
    """The engine in use runs on CUDA 12 while this PC can run the faster CUDA 13 one."""
    have = pictures_cuda(root)
    return bool(have) and have != "13" and cuda_line() == "13"


def pictures_note() -> str:
    """One line for the problem report: which picture engine is in use and why it is or isn't the fast one."""
    if not host.DESKTOP or not installed("pictures"):
        return ""
    from . import db
    try:
        driver, compute = _driver_and_compute() if card_kind() == "nvidia" else (0.0, 0.0)
    except Exception:  # noqa: BLE001 - a report line must never break the report
        driver, compute = 0.0, 0.0
    return (f"Picture engine build: {pictures_build()} · wanted {pictures_wanted()} · this PC can run CUDA "
            f"{cuda_line()} (driver {driver:g}, needs {CUDA13_DRIVER}; compute {compute:g}) · "
            f"refused: {db.get_setting('picture_engine_refused', '') or 'none'} · "
            f"waiting to swap in: {'yes' if pictures_ready(_new_comfy_root()) else 'no'}")


def _newer(new: Path, cur: Path) -> bool:
    """The engine in `new` is worth swapping in: a newer ComfyUI, or the same one on a faster CUDA line."""
    if _ver(pictures_tag(new)) > _ver(pictures_tag(cur)):
        return True
    return (_ver(pictures_tag(new)) == _ver(pictures_tag(cur)) and pictures_cuda(new) == "13"
            and pictures_cuda(cur) not in ("", "13"))


def _new_comfy_root() -> Path:
    return comfy_root().with_name(comfy_root().name + ".new")


def pictures_ready(root: Path) -> bool:
    return (root / "python_embeded" / host.exe("python")).exists() and (root / "ComfyUI" / "main.py").exists()


PIC_FOUND_KEY = "picture_engine_found"  # {"tag", "at"}: the newest download GitHub really had (see resolve)
PIC_FOUND_DAYS = 7


def _ver(tag: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", tag or "")[:3]) or (0,)


def pictures_wanted() -> str:
    """The picture engine version to have: COMFY_VERSION, or the newest one GitHub really offers a download for when
    COMFY_VERSION has none (looked at again after a week)."""
    from . import db
    found = db.get_setting(PIC_FOUND_KEY, None) or {}
    if found.get("tag") and time.time() - float(found.get("at") or 0) < PIC_FOUND_DAYS * 86400:
        return str(found["tag"])
    return COMFY_VERSION


def pictures_outdated() -> bool:
    from . import db
    want = pictures_wanted()
    refused = db.get_setting("picture_engine_refused", "")
    newer = _ver(pictures_tag()) < _ver(want) and str(refused).split("+")[0] != want
    # The faster CUDA line used to wait until a picture was timed on the engine in use, so the two could be compared.
    # On a PC that rarely draws that never happened and the slow engine stayed for good. Now it's fetched straight
    # away: with a timing the trial still compares, without one the new engine only has to start and draw.
    faster = pictures_cuda_upgrade() and refused not in (f"{want}+cu13", f"{pictures_tag()}+cu13")
    return (host.DESKTOP and installed("pictures") and (newer or faster)
            and Path(config.COMFY_MAIN).resolve().is_relative_to(comfy_root().resolve()))


def pictures_check(root: Path) -> str:
    """The new engine imports and loads Burrow's bundled add-ons on the processor (no graphics memory). "" = fine."""
    from . import comfy
    return comfy.addon_check(python=str(root / "python_embeded" / host.exe("python")),
                             main=str(root / "ComfyUI" / "main.py"))


async def update_picture_engine() -> bool:
    """Download the newer picture engine next to the one in use and check it starts. It's put in place later, the
    next time the engine starts (swap_in_new_pictures). Never raises; on any problem the old engine keeps working."""
    global _pictures_update_tried
    if not pictures_outdated() or _pictures_update_tried:
        return False
    _pictures_update_tried = True
    job = _job("pictures")
    if job["state"] == "working":
        return False
    new = _new_comfy_root()
    if not (pictures_ready(new) and pictures_tag(new) == pictures_wanted()
            and (pictures_cuda(new) == "13" or cuda_line() != "13")):
        await install_engine("pictures", dest=new)
        if job["state"] != "done" or not pictures_ready(new):
            return False
        if not _newer(new, comfy_root()):  # GitHub had nothing newer or faster than what's in use
            await asyncio.to_thread(remove_tree, new)
            return False
    problem = await asyncio.to_thread(pictures_check, new)
    if problem:
        tag = pictures_build(new)
        await asyncio.to_thread(remove_tree, new)
        from . import autolog, db
        db.set_setting("picture_engine_refused", tag)
        autolog.record("engine", "A newer picture engine didn't start on this PC, so Burrow kept the one you had.",
                       {"why": problem[-500:]})
        return False
    return True


def swap_in_new_pictures() -> bool:
    """Put a downloaded, checked picture engine in place. Only while the engine isn't running. The old one is kept
    until a picture is made with the new one (pictures_trial_passed); if the new one won't start, roll back."""
    new, cur = _new_comfy_root(), comfy_root()
    if not pictures_ready(new) or not _newer(new, cur):
        return False
    old = cur.with_name(cur.name + ".old")
    old_tag = pictures_build(cur) if cur.exists() else ""
    try:
        remove_tree(old)
        if cur.exists():
            os.replace(cur, old)
        try:
            os.replace(new, cur)
        except OSError:
            if old.exists() and not cur.exists():
                os.replace(old, cur)
            return False
    except OSError:
        return False
    from . import db
    db.set_setting(PIC_TRIAL_KEY, {"tag": pictures_build(cur), "old_tag": old_tag, "at": time.time()} if old.exists() else None)
    return True


def pictures_on_trial() -> bool:
    from . import db
    return bool(db.get_setting(PIC_TRIAL_KEY, None)) and comfy_root().with_name(comfy_root().name + ".old").exists()


STEP_KEY = "picture_step_speed"  # v1.0.4: {build: {model: seconds per step}} measured on this PC
SLOWER_BY = 1.25  # a new engine more than 25% slower per step on the same model is rolled back


def note_step_speed(model: str, seconds: float, build: str | None = None) -> None:
    """Remember how long one step took with this model on the engine in use (the latest wins)."""
    if not model or not seconds or seconds <= 0:
        return
    from . import db
    speeds = dict(db.get_setting(STEP_KEY, {}) or {})
    b = build or pictures_build()
    per = dict(speeds.get(b) or {})
    per[model] = round(float(seconds), 3)
    speeds[b] = dict(list(per.items())[-20:])
    db.set_setting(STEP_KEY, dict(list(speeds.items())[-4:]))


def step_speed(build: str, model: str) -> float:
    from . import db
    return float(((db.get_setting(STEP_KEY, {}) or {}).get(build) or {}).get(model) or 0)


def pictures_trial_passed(model: str = "", seconds: float = 0.0) -> None:
    """A picture came out of the engine on trial. Keep it, unless the same model is clearly slower per step than on
    the old engine: then mark it so the next engine start goes back (the engine can't be swapped while running)."""
    from . import autolog, db
    trial = db.get_setting(PIC_TRIAL_KEY, None)
    if not trial or trial.get("slower"):
        return
    before = step_speed(str(trial.get("old_tag") or ""), model) if model else 0.0
    if before and seconds and seconds > before * SLOWER_BY:
        db.set_setting(PIC_TRIAL_KEY, {**trial, "slower": {"model": model, "before": before, "after": seconds}})
        autolog.record("engine", f"The new picture engine ({trial.get('tag')}) drew {seconds:.2f} s per step against "
                                 f"{before:.2f} s before, so Burrow goes back to the old one at the next start.")
        return
    db.set_setting(PIC_TRIAL_KEY, None)
    remove_tree(comfy_root().with_name(comfy_root().name + ".old"))
    speed = f" ({before:.2f} s per step before, {seconds:.2f} s now)" if before and seconds else ""
    autolog.record("engine", f"Updated the picture engine to {trial.get('tag')} and checked it makes your pictures"
                             f"{speed}.")


def pictures_slower_on_trial() -> bool:
    from . import db
    return pictures_on_trial() and bool((db.get_setting(PIC_TRIAL_KEY, None) or {}).get("slower"))


def pictures_roll_back() -> bool:
    """The new picture engine failed: put the old one back (the engine must not be running). Not tried again until
    Burrow names a newer version."""
    from . import autolog, db
    trial = db.get_setting(PIC_TRIAL_KEY, None) or {}
    cur = comfy_root()
    old = cur.with_name(cur.name + ".old")
    if not old.exists():
        return False
    bad = cur.with_name(cur.name + ".bad")
    try:
        remove_tree(bad)
        if cur.exists():
            os.replace(cur, bad)
        os.replace(old, cur)
    except OSError:
        return False
    remove_tree(bad)
    db.set_setting(PIC_TRIAL_KEY, None)
    db.set_setting("picture_engine_refused", trial.get("tag") or pictures_wanted())
    if trial.get("slower"):
        autolog.record("engine", f"The new picture engine ({trial.get('tag')}) was slower on this PC, so Burrow went "
                                 "back to the one you had.")
    else:
        autolog.record("engine", f"The new picture engine ({trial.get('tag') or 'update'}) didn't work on this PC, so "
                                 "Burrow went back to the one that worked.")
    return True


def installed(name: str) -> bool:
    if name == "chat":
        return Path(config.LLAMA_SERVER_BIN).exists()
    return Path(config.COMFY_PYTHON).exists() and Path(config.COMFY_MAIN).exists()


# ---------- state shown on the setup screen ----------

_jobs: dict[str, dict[str, Any]] = {}
_tasks: dict[str, asyncio.Task[Any]] = {}


def _job(name: str) -> dict[str, Any]:
    return _jobs.setdefault(name, {"state": "idle", "step": "", "done_mb": 0, "total_mb": 0, "error": ""})


def setup_done() -> bool:
    return (host.home() / "setup-done").exists()


def status() -> dict[str, Any]:
    folders = {"data": str(config.DATA_DIR), "models": str(config.MODELS_DIR), "pictures": str(config.GALLERY_DIR),
               "files": config.FILES_DIR or str(Path.home() / "Documents" / "Burrow")}
    engines = {}
    for name, e in ENGINES.items():
        j = dict(_job(name))
        if installed(name) and j["state"] in ("idle", "done"):
            j["state"] = "done"
        engines[name] = {**j, "label": e["label"], "about_gb": e["about_gb"]}
    return {"desktop": host.DESKTOP, "windows": host.WINDOWS, "setup_done": setup_done(), "folders": folders,
            "chosen": host.chosen_folders(), "engines": engines, "docker": docker_status(),
            "import": dict(_job("import")), "restart_needed": (host.home() / "restart-needed").exists(),
            "sharing": sharing.status()}


# ---------- engine downloads ----------

async def release_assets(client: httpx.AsyncClient, repo: str, tag: str) -> list[dict[str, Any]]:
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):  # only on GitHub's own build machines (shared, rate-limited addresses)
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    where = "latest" if tag == "latest" else f"tags/{tag}"
    r = await client.get(f"{GITHUB_API}/repos/{repo}/releases/{where}", headers=headers)
    if r.status_code == 404:
        raise RuntimeError(f"GitHub has no release {tag} of {repo}.")
    r.raise_for_status()
    return list(r.json().get("assets") or [])


def pick_assets(engine: dict[str, Any], assets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for pattern, needed in engine["assets"]:
        hits = sorted((a for a in assets if re.match(pattern, a.get("name", ""), re.I)), key=lambda a: a["name"])
        if hits:
            out.append(hits[-1])  # the newest CUDA 12 build when there are several
        elif needed:
            raise RuntimeError(f"Couldn't find the {engine['label'].lower()} download for Windows in "
                               f"{engine['repo']} {engine['tag']}.")
    return out


_pictures_got = ""  # the picture engine version resolve() found a download for


async def _picture_release(client: httpx.AsyncClient, e: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """v0.95.0: ComfyUI publishes some versions without a Windows download on GitHub. Take COMFY_VERSION when it has
    one, otherwise the newest release up to it that does (never older than the one Burrow shipped with before)."""
    global _pictures_got
    from . import db
    want = pictures_wanted()
    try:
        assets = await release_assets(client, e["repo"], "v" + want)
        if pick_assets({**e, "tag": "v" + want}, assets):
            _pictures_got = want
            return {**e, "tag": "v" + want}, assets
    except RuntimeError:
        pass
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    r = await client.get(f"{GITHUB_API}/repos/{e['repo']}/releases?per_page=30", headers=headers)
    r.raise_for_status()
    for rel in sorted(r.json() or [], key=lambda x: _ver(str(x.get("tag_name") or "")), reverse=True):
        tag = str(rel.get("tag_name") or "")
        if rel.get("draft") or rel.get("prerelease") or not (_ver("0.46.0") <= _ver(tag) <= _ver(COMFY_VERSION)):
            continue
        assets = list(rel.get("assets") or [])
        try:
            if not pick_assets({**e, "tag": tag}, assets):
                continue
        except RuntimeError:
            continue
        _pictures_got = tag.lstrip("v")
        db.set_setting(PIC_FOUND_KEY, {"tag": _pictures_got, "at": time.time()})
        return {**e, "tag": tag}, assets
    raise RuntimeError(f"GitHub has no Windows download of the picture engine ({e['repo']}).")


async def resolve(name: str) -> list[dict[str, Any]]:
    """The files to download for an engine: [{name, url, size, sha256}]."""
    e = ENGINES.get(name) or TOOLS[name]
    if name == "chat" and card_kind() in CHAT_ASSETS:
        e = {**e, "assets": CHAT_ASSETS[card_kind()]}
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        if name == "pictures":
            e = {**e, "assets": PICTURE_ASSETS[cuda_line()] if card_kind() == "nvidia" else e["assets"]}
            e, assets = await _picture_release(client, e)
        else:
            assets = await release_assets(client, e["repo"], e["tag"])
    picked = pick_assets(e, assets)
    return [{"name": a["name"], "url": a["browser_download_url"], "size": int(a.get("size") or 0),
             "sha256": str(a.get("digest") or "").removeprefix("sha256:")} for a in picked]


async def download(item: dict[str, Any], dest: Path, job: dict[str, Any]) -> None:
    """Download with resume; check the SHA-256 when GitHub gave one."""
    part = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    base_mb = job.get("done_mb", 0)  # what earlier files of this engine already added to the bar
    if dest.exists() and (not item["size"] or dest.stat().st_size == item["size"]):
        job["done_mb"] = base_mb + item["size"] // 2 ** 20
        return
    for attempt in range(6):
        have = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=True) as client:
                async with client.stream("GET", item["url"], headers=headers) as r:
                    if r.status_code == 416:  # already complete
                        break
                    r.raise_for_status()
                    if have and r.status_code != 206:  # the server ignored the resume: start again
                        have = 0
                        part.unlink(missing_ok=True)
                    with open(part, "ab") as f:
                        async for chunk in r.aiter_bytes(1 << 20):
                            f.write(chunk)
                            have += len(chunk)
                            job["done_mb"] = base_mb + have // 2 ** 20  # counts a resumed part too, never twice
            break
        except (httpx.HTTPError, OSError) as err:
            if attempt == 5:
                raise RuntimeError(f"The download of {item['name']} kept stopping ({err}). Check your internet "
                                   "and press Try again: it picks up where it stopped.") from err
            job["step"] = f"The internet dropped. Trying again ({attempt + 2} of 6)…"
            await asyncio.sleep(min(5 * (attempt + 1), 30))
    if item["sha256"]:
        job["step"] = f"Checking {item['name']}…"
        # v0.37.1: in the background, so the setup screen keeps moving while a big download is checked
        if (await asyncio.to_thread(_sha256, part)) != item["sha256"].lower():
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{item['name']} didn't match GitHub's fingerprint, so Burrow threw it away. Press "
                               "Try again to download it fresh.")
    await asyncio.to_thread(_patiently, os.replace, part, dest)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest().lower()


def _patiently(fn: Any, *args: Any) -> Any:
    """Antivirus programs open a new download to scan it, and Windows then refuses to move it for a few seconds."""
    for attempt in range(10):
        try:
            return fn(*args)
        except PermissionError:
            if attempt == 9:
                raise RuntimeError("Windows wouldn't let Burrow move a downloaded file (an antivirus program may be "
                                   "checking it). Wait a minute and press Try again.") from None
            time.sleep(1.5)
    return None


def _flatten(root: Path, marker: str) -> None:
    """Some zips put everything in one folder: move it up so `marker` sits directly in `root`."""
    if (root / marker).exists():
        return
    for found in root.rglob(marker):
        inner = found.parent
        for child in inner.iterdir():
            target = root / child.name
            if not target.exists():
                shutil.move(str(child), str(target))
        return


def _folder_mb(folder: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(folder):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total // 2 ** 20


def remove_tree(path: Path) -> None:
    """Delete a folder, including read-only files (ComfyUI's .git files are read-only, which stops Python's own
    delete on Windows)."""
    def unlock(fn: Any, p: str, _exc: Any) -> None:
        try:
            os.chmod(p, 0o700)
            fn(p)
        except OSError:
            pass
    if path.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=unlock)
        else:
            shutil.rmtree(path, onerror=unlock)


def _windows_tar() -> str | None:
    """Windows' own tar (built in since Windows 10): unpacks .7z far faster than Python can."""
    if not host.WINDOWS:
        return None
    tar = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
    return str(tar) if tar.exists() else None


def unpack(archive: Path, dest: Path, job: dict[str, Any] | None = None, sevenzip: str | None = None) -> None:
    """Unpack a .zip or .7z into dest, refusing any file that points outside it. With `job`, shows how far it got."""
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                target = (dest / info.filename).resolve()
                if not target.is_relative_to(dest.resolve()):
                    raise RuntimeError("That download had a file pointing outside its folder, so Burrow stopped.")
            z.extractall(dest)
        return
    import py7zr  # only in the desktop app
    total_mb = 0
    try:  # the file list and unpacked size come from the archive's header
        with py7zr.SevenZipFile(archive, "r") as z:
            names = z.getnames()
            total_mb = int(z.archiveinfo().uncompressed // 2 ** 20)
    except Exception:  # noqa: BLE001 - a header Python can't read: 7-Zip itself still refuses unsafe paths
        names = []
    for name in names:
        target = (dest / name).resolve()
        if not target.is_relative_to(dest.resolve()):
            raise RuntimeError("That download had a file pointing outside its folder, so Burrow stopped.")
    stop = threading.Event()

    def progress() -> None:  # the unpacked size so far, every 2 seconds
        while not stop.wait(2):
            if job is not None:
                done = _folder_mb(dest)
                job["step"] = (f"Unpacking… {min(done, total_mb) / 1024:.1f} of {total_mb / 1024:.1f} GB" if total_mb
                               else f"Unpacking… {done / 1024:.1f} GB so far")
    watcher = threading.Thread(target=progress, daemon=True)
    watcher.start()
    tried: list[str] = []
    try:
        # 7-Zip first (reads every packing method), then Windows' own tar, then Python's unpacker
        for prog, args in ((sevenzip, ["x", str(archive), f"-o{dest}", "-y", "-bso0", "-bsp0"]),
                           (_windows_tar(), ["-xf", str(archive), "-C", str(dest)])):
            if not prog:
                continue
            got = subprocess.run([prog, *args], capture_output=True, check=False, **host.no_window())
            if got.returncode == 0:
                return
            tried.append(f"{Path(prog).name}: {(got.stderr or got.stdout or b'').decode(errors='replace').strip()[-300:]}")
            shutil.rmtree(dest, ignore_errors=True)
            dest.mkdir(parents=True, exist_ok=True)
        try:
            with py7zr.SevenZipFile(archive, "r") as z:
                z.extractall(dest)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError("Couldn't unpack " + archive.name + ". " + " | ".join(tried + [str(e)])) from e
    finally:
        stop.set()
        watcher.join(10)  # its folder walk holds folders open, and Windows won't move a folder that's open


async def get_tool(name: str, job: dict[str, Any]) -> str | None:
    """Download a helper program (once). None if it can't be had: the caller has other ways."""
    exe = config.ENGINES_DIR / "tools" / (name + ".exe")
    if exe.exists():
        return str(exe)
    try:
        items = await resolve(name)
        await download(items[0], exe, dict(job))  # a copy: its few hundred KB shouldn't move the engine's bar
        return str(exe)
    except Exception:  # noqa: BLE001
        return None


async def install_engine(name: str, dest: Path | None = None) -> None:
    job = _job(name)
    job.update(state="working", step="Finding the download…", done_mb=0, total_mb=0, error="")
    try:
        items = await resolve(name)
        job["total_mb"] = sum(i["size"] for i in items) // 2 ** 20
        cache = config.ENGINES_DIR / ".downloads"
        for i, item in enumerate(items, 1):
            job["step"] = f"Downloading {item['name']} ({i} of {len(items)})"
            await download(item, cache / item["name"], job)
        job["step"] = "Unpacking…"
        if name == "chat":
            dest = dest or llama_dir()
            if dest != llama_dir():
                await asyncio.to_thread(remove_tree, dest)  # a half-unpacked earlier try
            for item in items:
                await asyncio.to_thread(unpack, cache / item["name"], dest)
            await asyncio.to_thread(_flatten, dest, host.exe("llama-server"))
            if not (dest / host.exe("llama-server")).exists():
                raise RuntimeError("The chat engine was unpacked but its program wasn't found.")
            (dest / ENGINE_MARK).write_text(wanted_tag())
        else:
            tmp = config.ENGINES_DIR / ".unpack-pictures"
            await asyncio.to_thread(remove_tree, tmp)
            sevenzip = await get_tool("7zr", job) if host.WINDOWS else None
            job["step"] = "Unpacking…"
            await asyncio.to_thread(unpack, cache / items[0]["name"], tmp, job, sevenzip)
            inner = await asyncio.to_thread(lambda: next((p.parent for p in tmp.rglob("python_embeded")), None))
            if inner is None:
                raise RuntimeError("The picture engine download didn't look as expected (no python_embeded folder).")

            target = dest or comfy_root()  # v0.95.0: an update unpacks next to the engine in use

            def swap_in() -> None:  # big folders: done off the main loop so the setup screen stays responsive
                remove_tree(target)
                try:  # a quick rename (same drive); antivirus may hold a new file for a moment
                    _patiently(os.replace, str(inner), str(target))
                except (RuntimeError, OSError):
                    shutil.move(str(inner), str(target), copy_function=shutil.copy2)
                remove_tree(tmp)
                (target / ENGINE_MARK).write_text(_pictures_got or COMFY_VERSION)
            await asyncio.to_thread(swap_in)
            if dest is not None and dest != comfy_root():
                if not pictures_ready(dest):
                    raise RuntimeError("The new picture engine was unpacked but its program wasn't found.")
                for item in items:
                    (cache / item["name"]).unlink(missing_ok=True)
                job.update(state="done", step="Ready")
                return
        if not installed(name):
            raise RuntimeError(f"The {ENGINES[name]['label'].lower()} was unpacked but its program wasn't found.")
        for item in items:
            (cache / item["name"]).unlink(missing_ok=True)
        job.update(state="done", step="Ready")
    except Exception as e:  # noqa: BLE001 - shown on the setup screen with a Try again button
        job.update(state="error", step="", error=str(e))


# ---------- the Docker version ----------

def docker_cli() -> str | None:
    return shutil.which("docker")


def _docker(*args: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run([docker_cli() or "docker", *args], capture_output=True, text=True, timeout=timeout,
                          check=False, **host.no_window())


def docker_status() -> dict[str, Any]:
    """Is the Docker version on this PC? (Only asked in the desktop app.)"""
    if not host.DESKTOP or not docker_cli():
        return {"found": False, "running": False}
    try:
        r = _docker("inspect", "-f", "{{.State.Running}}", "burrow", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return {"found": False, "running": False, "note": "Docker Desktop isn't running."}
    if r.returncode != 0:
        return {"found": False, "running": False,
                "note": "Docker Desktop isn't running." if "daemon" in (r.stderr or "").lower() else ""}
    return {"found": True, "running": r.stdout.strip() == "true"}


async def bring_from_docker() -> None:
    """Copy the Docker version's /data and /models into the desktop folders. /data is staged and swapped in on the
    next start (the chats database is open while the app runs)."""
    job = _job("import")
    job.update(state="working", step="Checking Docker…", done_mb=0, total_mb=0, error="")
    try:
        st = docker_status()
        if not st["found"]:
            raise RuntimeError("Burrow's Docker version wasn't found. Open Docker Desktop, wait for it to start, and "
                               "try again.")
        was_running = st["running"]
        if was_running:
            job["step"] = "Pausing the Docker version so nothing changes while it copies…"
            await asyncio.to_thread(_docker, "stop", "-t", "20", "burrow", timeout=90)
        stage = host.home() / "import-data"
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        job["step"] = "Copying chats, characters, settings and pictures…"
        r = await asyncio.to_thread(_docker, "cp", "burrow:/data/.", str(stage), timeout=6 * 3600)
        if r.returncode != 0:
            raise RuntimeError("Copying your chats failed: " + (r.stderr or r.stdout).strip()[:300])
        job["step"] = "Copying models (this is the big part)…"
        before = _folder_mb(config.MODELS_DIR)

        async def watch() -> None:
            while True:
                job["done_mb"] = max(_folder_mb(config.MODELS_DIR) - before, 0)
                await asyncio.sleep(3)
        w = asyncio.create_task(watch())
        try:
            r = await asyncio.to_thread(_docker, "cp", "burrow:/models/.", str(config.MODELS_DIR), timeout=24 * 3600)
        finally:
            w.cancel()
        if r.returncode != 0:
            raise RuntimeError("Copying your models failed: " + (r.stderr or r.stdout).strip()[:300])
        (host.home() / "pending-import.json").write_text(json.dumps({"from": str(stage), "at": time.time()}))
        (host.home() / "restart-needed").write_text("import")
        # The Docker version stays off: two Burrows loading models at once could overfill the graphics card.
        job.update(state="done", step="Copied. Burrow restarts to finish. The Docker version is left switched off "
                                      "(its things are still there).")
    except Exception as e:  # noqa: BLE001
        job.update(state="error", step="", error=str(e))


def finish_pending_import() -> bool | str:
    """Run by the app before Burrow starts: put the copied chats in place, keeping the old folder just in case.

    The copy goes next to the data folder first and is only swapped in once it's complete, so a full disk or a
    problem halfway (the data folder can be on another drive) leaves your current things exactly as they were.
    Returns a message for Ben if that happened."""
    note = host.home() / "pending-import.json"
    if not note.exists():
        return False
    data = Path(host.default_dir("BURROW_DATA_DIR", "data", "/data", "data"))
    ready = data.with_name(data.name + "-importing")
    try:
        stage = Path(json.loads(note.read_text())["from"])
        if stage.exists():
            data.parent.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(ready, ignore_errors=True)
            shutil.move(str(stage), str(ready))  # a quick rename on the same drive, a full copy to another drive
            if data.exists() and any(data.iterdir()):
                _patiently(data.rename, data.with_name(data.name + time.strftime("-before-import-%Y%m%d-%H%M%S")))
            elif data.exists():
                data.rmdir()
            _patiently(ready.rename, data)
    except Exception as e:  # noqa: BLE001 - Burrow still opens, with your things as they were
        shutil.rmtree(ready, ignore_errors=True)
        return ("Burrow couldn't finish bringing your things from Docker, so it kept your current ones. "
                f"({e}) Check there's enough free space, then try Bring my stuff from Docker again in Settings.")
    finally:
        note.unlink(missing_ok=True)
        (host.home() / "restart-needed").unlink(missing_ok=True)
    return True


# ---------- API ----------

class FoldersIn(BaseModel):
    data: str | None = None
    models: str | None = None
    pictures: str | None = None
    files: str | None = None


def _check_folder(p: str) -> str:
    path = Path(p).expanduser()
    if not path.is_absolute():
        raise HTTPException(400, f"{p} isn't a full folder path (like D:\\Burrow\\models).")
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".burrow-write-test"
        probe.write_text("ok")
        probe.unlink()
    except OSError as e:
        raise HTTPException(400, f"Burrow can't save into {path}. Pick a folder you can save into yourself.") from e
    return str(path)


def _needs_desktop() -> None:
    if not host.DESKTOP:
        raise HTTPException(400, "This is only for the Burrow desktop app.")


@router.get("/api/desktop")
def desktop_status() -> dict[str, Any]:
    return status()


@router.put("/api/desktop/folders")
def set_folders(body: FoldersIn) -> dict[str, Any]:
    _needs_desktop()
    picked = {k: _check_folder(v) for k, v in body.model_dump().items() if v}
    before = host.chosen_folders()
    host.save_folders(picked)
    moved = [k for k in ("data", "models", "pictures") if k in picked and picked[k] != before.get(k)
             and picked[k] != status()["folders"].get(k)]
    if moved:
        (host.home() / "restart-needed").write_text("folders")
    return status()


@router.post("/api/desktop/engines/{name}")
async def start_engine(name: str) -> dict[str, Any]:
    _needs_desktop()
    if name not in ENGINES:
        raise HTTPException(404, "Unknown engine")
    t = _tasks.get(name)
    if not (t and not t.done()):
        # A running engine's files are locked by Windows: stop it before its folder is replaced (Try again,
        # or Settings → Change folders or engines).
        if name == "chat":
            from . import llm
            await llm.manager.unload()
        else:
            from . import comfy
            await comfy.manager.stop()
        _tasks[name] = asyncio.create_task(install_engine(name))
    return status()


@router.post("/api/desktop/import")
async def start_import() -> dict[str, Any]:
    _needs_desktop()
    t = _tasks.get("import")
    if not (t and not t.done()):
        _tasks["import"] = asyncio.create_task(bring_from_docker())
    return status()


@router.post("/api/desktop/finish")
def finish_setup() -> dict[str, Any]:
    _needs_desktop()
    host.home().mkdir(parents=True, exist_ok=True)
    (host.home() / "setup-done").write_text(time.strftime("%Y-%m-%d %H:%M:%S"))
    return status()


# The window asks for a restart (after moving folders or bringing things from Docker): the app watches for this file.


@router.post("/api/desktop/setup-again")
def setup_again() -> dict[str, Any]:
    """Settings → Desktop app → Change folders or engines: show the first-start screen again."""
    _needs_desktop()
    (host.home() / "setup-done").unlink(missing_ok=True)
    return status()


@router.post("/api/desktop/share")
async def share_with_everyone() -> dict[str, Any]:
    """v0.54.0: install Burrow for every Windows account on this PC (one app, engines and models for all)."""
    _needs_desktop()
    from . import busy, comfy, llm, selfupdate
    busy.check(False, what="update")
    await comfy.manager.stop()
    await llm.manager.unload()
    try:
        return await selfupdate.share_with_everyone()
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/api/desktop/restart")
def restart() -> dict[str, Any]:
    _needs_desktop()
    (host.home() / "restart-now").write_text("1")
    return {"ok": True}
