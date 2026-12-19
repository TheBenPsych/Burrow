"""v1.3.x: set up the SDXL look trainer (kohya-ss sd-scripts) in the Windows app.

The Docker version bakes sd-scripts and its own Python into the image (docker/Dockerfile, step 4). The Windows app
never had a way to get it, so "Train a look" on SDXL-type models (Illustrious, NoobAI, Pony, JANKU) only said "Update
Burrow", which couldn't help. Found in the proof round on Ben's PC (2026-12-19).

Setup, on one "Get the trainer" press (nothing downloads by itself), the same way zimagetrain.py sets up Musubi Tuner:
- sd-scripts' source for a pinned tag from GitHub (a few MB) into engines/sd-scripts,
- the Python parts it needs beyond what the picture engine already has into engines/sd-scripts/burrow-lib (PyTorch is
  the picture engine's own copy, pinned, never downloaded again).
Training then runs on the picture engine's Python with that folder first on PYTHONPATH.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from . import config

# Same list as SD_SCRIPTS_VERSIONS in docker/Dockerfile: the first one GitHub has wins.
VERSIONS = ("v0.13.1", "v0.13.0", "v0.12.3", "v0.11.1")
ZIP_URL = "https://codeload.github.com/kohya-ss/sd-scripts/zip/refs/tags/{tag}"
NOTE = "engine.txt"
TAG_NOTE = "BURROW_VERSION"
SKIP = re.compile(r"(?i)^(-e\b|torch\b|torchvision\b|torchaudio\b|xformers\b)")

_install: dict[str, Any] = {"state": "idle", "step": "", "error": "", "done": 0, "total": 0}
_task: asyncio.Task[None] | None = None


def root() -> Path:
    from . import training
    return training.TRAINER_DIR


def lib() -> Path:
    return root() / "burrow-lib"


def python() -> str:
    """The trainer's Python: its own venv where one exists (Docker, old setups), else the picture engine's."""
    from . import training
    if Path(training.TRAINER_PYTHON).exists():
        return training.TRAINER_PYTHON
    return os.environ.get("BURROW_SDXL_TRAINER_PYTHON", config.COMFY_PYTHON)


def parts_ok() -> bool:
    """sd-scripts and its parts are set up for the picture engine's Python in use."""
    from . import training
    if not Path(training.TRAINER_SCRIPT).exists() or not lib().exists():
        return False
    try:
        from . import voice_plus
        return (lib() / NOTE).read_text().strip() == voice_plus.engine_python()
    except OSError:
        return False


def env() -> dict[str, str]:
    """Extra environment for a run on the picture engine's Python ({} with the trainer's own venv)."""
    from . import training
    if Path(training.TRAINER_PYTHON).exists() or not lib().exists():
        return {}
    sep = ";" if os.name == "nt" else ":"
    return {"PYTHONPATH": sep.join([str(root()), str(lib()), os.environ.get("PYTHONPATH", "")]).strip(sep)}


def status() -> dict[str, Any]:
    return {**_install, "ready": parts_ok(), "can_install": bool(config._NATIVE)}


# ---------------- setting up ----------------

def _pip(args: list[str], timeout: int = 1800) -> Any:
    import subprocess

    from . import host
    return subprocess.run([python(), "-m", "pip", *args], capture_output=True, text=True, timeout=timeout,
                          check=False, **host.no_window())


def wanted_requirements(text: str) -> list[str]:
    """sd-scripts' requirements.txt without what the picture engine provides: no PyTorch, no editable install, the
    headless OpenCV (no window parts needed), comments and blank lines dropped."""
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or SKIP.match(line):
            continue
        out.append(re.sub(r"(?i)^opencv-python(?=[=<>;\s]|$)", "opencv-python-headless", line))
    return out


def _get_source(data: bytes, tag: str) -> None:
    dest = root()
    with tempfile.TemporaryDirectory(prefix="burrow-sdscripts-") as tmp:
        z = Path(tmp) / "src.zip"
        z.write_bytes(data)
        with zipfile.ZipFile(z) as f:
            f.extractall(tmp)
        top = next(p for p in Path(tmp).iterdir() if p.is_dir())
        if not (top / "sdxl_train_network.py").exists():
            raise RuntimeError("The trainer download didn't look as expected (no sdxl_train_network.py).")
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(top), str(dest))
        (dest / TAG_NOTE).write_text(tag)


def _install_parts() -> None:
    from . import voice_plus
    frz = _pip(["freeze"], 120)
    pins = [ln for ln in frz.stdout.splitlines() if re.match(r"(?i)^(torch|torchvision|torchaudio)==", ln)]
    reqs = wanted_requirements((root() / "requirements.txt").read_text(errors="replace"))
    with tempfile.TemporaryDirectory() as tmp:
        cons, req, report = Path(tmp) / "pins.txt", Path(tmp) / "req.txt", Path(tmp) / "report.json"
        cons.write_text("\n".join(pins) + "\n")
        req.write_text("\n".join(reqs) + "\n")
        r = _pip(["install", "--dry-run", "--quiet", "--report", str(report), "-c", str(cons), "-r", str(req)])
        if r.returncode != 0 or not report.exists():
            raise RuntimeError("Couldn't work out what the trainer needs: " + (r.stderr or r.stdout)[-400:])
        wanted = [f"{i['metadata']['name']}=={i['metadata']['version']}"
                  for i in json.loads(report.read_text()).get("install", [])
                  if not SKIP.match(i["metadata"]["name"])]
    if lib().exists():
        shutil.rmtree(lib(), ignore_errors=True)
    lib().mkdir(parents=True, exist_ok=True)
    if wanted:
        r = _pip(["install", "--quiet", "--no-deps", "--upgrade", "--target", str(lib()), *wanted])
        if r.returncode != 0:
            raise RuntimeError("Installing the trainer's parts failed: " + (r.stderr or r.stdout)[-400:])
    r = _check()
    if r:
        raise RuntimeError("The trainer was set up but doesn't start: " + r[-400:])
    (lib() / NOTE).write_text(voice_plus.engine_python())


def _check() -> str:
    """Import the trainer's own library on the processor, the way a run will. "" = fine."""
    import subprocess

    from . import host
    code = "import torch, accelerate, diffusers, transformers, safetensors, library.train_util; print('ok')"
    r = subprocess.run([python(), "-c", code], capture_output=True, text=True, timeout=300, check=False,
                       cwd=str(root()), env={**os.environ, **env(), "CUDA_VISIBLE_DEVICES": ""}, **host.no_window())
    return "" if r.returncode == 0 and "ok" in r.stdout else (r.stderr or r.stdout or f"exit {r.returncode}")


async def _do_install() -> None:
    import httpx
    _install.update(state="working", step="Getting the look trainer…", error="", done=0, total=0)
    try:
        if not Path(config.COMFY_PYTHON).exists():
            raise RuntimeError("Set up the picture engine first (make one picture): the trainer runs on it.")
        if not parts_ok():
            data, tag = b"", ""
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=20), follow_redirects=True) as c:
                for v in VERSIONS:
                    r = await c.get(ZIP_URL.format(tag=v))
                    if r.status_code == 200:
                        data, tag = r.content, v
                        break
            if not data:
                raise RuntimeError("GitHub didn't have the trainer's download. Check your internet and try again.")
            await asyncio.to_thread(_get_source, data, tag)
            _install["step"] = "Adding the trainer's parts (a few minutes)…"
            await asyncio.to_thread(_install_parts)
        _install.update(state="done", step="Ready")
    except Exception as e:  # noqa: BLE001 - shown next to the button
        logging.exception("SDXL trainer setup failed")
        _install.update(state="error", step="", error=str(e)[:400])


def install() -> dict[str, Any]:
    """Start the setup on the main loop (the route may run in a worker thread: config.on_loop rule)."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(_do_install())
    return status()
