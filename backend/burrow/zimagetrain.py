"""v1.1.2 (batch 27, idea 4) train a character's look for Z-Image.

Trained looks used to work only with SDXL-type models (kohya-ss sd-scripts). Z-Image is trained with kohya-ss Musubi
Tuner, the same author's trainer for newer models, run the same way (a hidden child process whose progress lines look
the same), so training.py's room checks, progress, saves and cancel all carry over.

Setup (one "Get it" press on the Train look page; nothing is downloaded by itself):
- Musubi Tuner's source from GitHub (kohya-ss/musubi-tuner, a few MB) into engines/musubi-tuner,
- the Python parts it needs beyond what the picture engine already has into engines/musubi-tuner/lib (PyTorch is the
  picture engine's own copy, pinned, never downloaded again), like the voice parts in voice_plus.py,
- for Z-Image Turbo, Ostris's training adapter (ostris/zimage_turbo_training_adapter, under 1 GB): Turbo is a
  distilled model, and training straight on it breaks its 8-step speed. The adapter is merged in only while
  training, so the look works on plain Turbo.

A run: cache the pictures (VAE) and captions (Qwen3 text reader, 8-bit), then train (8-bit model, adamw8bit, about an
hour on an RTX 3090 per the guides), then convert the LoRA to the format the picture engine reads.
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

from . import config, db

ROOT = Path(os.environ.get("BURROW_MUSUBI_DIR", str(config.ENGINES_DIR / "musubi-tuner")))
SRC = ROOT / "src"
LIB = ROOT / "lib"
ZIP_URL = "https://codeload.github.com/kohya-ss/musubi-tuner/zip/refs/heads/main"
ADAPTER_REPO = "ostris/zimage_turbo_training_adapter"
ADAPTER_FILE = "zimage_turbo_training_adapter_v2.safetensors"
ADAPTER = ROOT / "adapter" / ADAPTER_FILE
SCRIPTS = "musubi_tuner"
NOTE = "engine.txt"
VRAM_NEED = 16000  # MB with the 8-bit model; less room swaps blocks to RAM (slower, still works)
SEC_PER_STEP = 1.6  # first guess for an RTX 3090 at 1024 px, batch 1 (about an hour for 2000 steps)
FAMILY = "zimage"

_install: dict[str, Any] = {"state": "idle", "step": "", "error": "", "done": 0, "total": 0}
_task: asyncio.Task[None] | None = None


def python() -> str:
    return os.environ.get("BURROW_MUSUBI_PYTHON", config.COMFY_PYTHON)


def script(name: str) -> Path:
    return SRC / SCRIPTS / name


def parts_ok() -> bool:
    if not script("zimage_train_network.py").exists() or not LIB.exists():
        return False
    try:
        from . import voice_plus
        return (LIB / NOTE).read_text().strip() == voice_plus.engine_python()
    except OSError:
        return False


def ready(model: dict[str, Any] | None = None) -> bool:
    """Musubi Tuner and its parts are set up (and the Turbo adapter, when the model is Turbo)."""
    if os.environ.get("BURROW_MUSUBI_DIR") and script("zimage_train_network.py").exists():
        return True  # tests: a fake trainer
    if not parts_ok():
        return False
    return ADAPTER.exists() or not (model and is_turbo(model))


def is_turbo(model: dict[str, Any]) -> bool:
    from . import families
    return not families.zimage_base(model)


def trainable(m: dict[str, Any]) -> bool:
    """A Z-Image file the trainer can read: the full-precision safetensors, not a GGUF or 8-bit copy."""
    if (m.get("meta") or {}).get("family") != FAMILY:
        return False
    name = Path((m.get("files") or [""])[0]).name.lower()
    return name.endswith(".safetensors") and not re.search(r"int8|fp8|convrot|nf4|q\d", name)


def status() -> dict[str, Any]:
    return {**_install, "ready": parts_ok(), "adapter": ADAPTER.exists()}


# ---------------- setting up ----------------

def _pip(args: list[str], timeout: int = 1800) -> Any:
    import subprocess

    from . import host
    return subprocess.run([python(), "-m", "pip", *args], capture_output=True, text=True, timeout=timeout,
                          check=False, **host.no_window())


def _get_source(data: bytes) -> None:
    with tempfile.TemporaryDirectory(prefix="burrow-musubi-") as tmp:
        z = Path(tmp) / "src.zip"
        z.write_bytes(data)
        with zipfile.ZipFile(z) as f:
            f.extractall(tmp)
        top = next(p for p in Path(tmp).iterdir() if p.is_dir())
        if (ROOT / "repo").exists():
            shutil.rmtree(ROOT / "repo", ignore_errors=True)
        ROOT.mkdir(parents=True, exist_ok=True)
        shutil.move(str(top), str(ROOT / "repo"))
        if SRC.exists():
            shutil.rmtree(SRC, ignore_errors=True)
        shutil.copytree(ROOT / "repo" / "src", SRC)


def _install_parts() -> None:
    """Only what Musubi Tuner needs beyond the picture engine's own parts, with PyTorch pinned to its copy."""
    from . import voice_plus
    frz = _pip(["freeze"], 120)
    pins = [ln for ln in frz.stdout.splitlines() if re.match(r"(?i)^(torch|torchvision|torchaudio)==", ln)]
    with tempfile.TemporaryDirectory() as tmp:
        cons, report = Path(tmp) / "pins.txt", Path(tmp) / "report.json"
        cons.write_text("\n".join(pins) + "\n")
        r = _pip(["install", "--dry-run", "--quiet", "--report", str(report), "-c", str(cons), str(ROOT / "repo")])
        if r.returncode != 0 or not report.exists():
            raise RuntimeError("Couldn't work out what the trainer needs: " + (r.stderr or r.stdout)[-400:])
        wanted = [f"{i['metadata']['name']}=={i['metadata']['version']}"
                  for i in json.loads(report.read_text()).get("install", [])
                  if i["metadata"]["name"].lower().replace("_", "-") != "musubi-tuner"]
    LIB.mkdir(parents=True, exist_ok=True)
    if wanted:
        r = _pip(["install", "--quiet", "--no-deps", "--upgrade", "--target", str(LIB), *wanted])
        if r.returncode != 0:
            raise RuntimeError("Installing the trainer's parts failed: " + (r.stderr or r.stdout)[-400:])
    (LIB / NOTE).write_text(voice_plus.engine_python())


async def _do_install(adapter: bool) -> None:
    import httpx

    from . import hf, voice
    _install.update(state="working", step="Getting the Z-Image trainer…", error="", done=0, total=0)
    try:
        if not Path(config.COMFY_PYTHON).exists():
            raise RuntimeError("Set up the picture engine first (make one picture): the trainer runs on it.")
        if not parts_ok():
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=20), follow_redirects=True) as c:
                r = await c.get(ZIP_URL)
                r.raise_for_status()
            await asyncio.to_thread(_get_source, r.content)
            _install["step"] = "Adding the trainer's parts (a few minutes)…"
            if LIB.exists():
                shutil.rmtree(LIB, ignore_errors=True)
            await asyncio.to_thread(_install_parts)
        if adapter and not ADAPTER.exists():
            _install["step"] = "Downloading the Turbo training adapter…"
            async with hf.client(auth=False, timeout=httpx.Timeout(60, connect=20)) as c:
                await voice._fetch(c, f"/{ADAPTER_REPO}/resolve/main/{ADAPTER_FILE}", ADAPTER, _install)
        _install.update(state="done", step="Ready")
    except Exception as e:  # noqa: BLE001
        logging.exception("Z-Image trainer setup failed")
        _install.update(state="error", step="", error=str(e)[:400])


def install(adapter: bool = True) -> dict[str, Any]:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_do_install(adapter))
    return status()


# ---------------- a run ----------------

def files_for(model: dict[str, Any]) -> dict[str, Path]:
    """The model, its VAE and its text reader, as the picture engine uses them."""
    from . import images
    plan = images.manager.plan({"model_id": model["id"], "prompt": "x", "batch": 1})
    if not plan.get("te_files") or not plan.get("vae_file"):
        raise RuntimeError("Z-Image's text reader or VAE is missing. Draw one Z-Image picture first (Burrow gets them).")
    return {"dit": images.model_path(model), "vae": config.kind_dir("vae") / plan["vae_file"],
            "te": config.kind_dir("text_encoder") / plan["te_files"][0]}


def dataset_toml(img_dir: Path, cache: Path, res: int, batch: int) -> str:
    return (f"[general]\nresolution = [{res}, {res}]\ncaption_extension = \".txt\"\nbatch_size = {batch}\n"
            "enable_bucket = true\nbucket_no_upscale = false\n\n"
            f"[[datasets]]\nimage_directory = \"{img_dir.as_posix()}\"\ncache_directory = \"{cache.as_posix()}\"\n"
            "num_repeats = 1\n")


def env() -> dict[str, str]:
    sep = ";" if os.name == "nt" else ":"
    return {"PYTHONPATH": sep.join([str(SRC), str(LIB), os.environ.get("PYTHONPATH", "")]).strip(sep)}


def commands(s: dict[str, Any], run: Path, model: dict[str, Any], free_mb: int) -> tuple[list[list[str]], list[str]]:
    """(preparing steps, the training command). Lines print like sd-scripts', so training.py follows them."""
    st = s["settings"]
    f = files_for(model)
    toml = run / "dataset.toml"
    py = python()
    prep = [
        [py, str(script("zimage_cache_latents.py")), f"--dataset_config={toml}", f"--vae={f['vae']}"],
        [py, str(script("zimage_cache_text_encoder_outputs.py")), f"--dataset_config={toml}",
         f"--text_encoder={f['te']}", "--batch_size=4", "--fp8_llm"],
    ]
    steps = int(st["steps"])
    cmd = [
        py, str(script("zimage_train_network.py")),
        f"--dit={f['dit']}", f"--vae={f['vae']}", f"--text_encoder={f['te']}", f"--dataset_config={toml}",
        "--sdpa", "--mixed_precision=bf16", "--fp8_base", "--fp8_scaled",
        "--timestep_sampling=shift", "--weighting_scheme=none", "--discrete_flow_shift=2.0",
        "--optimizer_type=adamw8bit", f"--learning_rate={st['learning_rate']}", "--gradient_checkpointing",
        "--max_data_loader_n_workers=1", "--persistent_data_loader_workers",
        "--network_module=networks.lora_zimage", f"--network_dim={int(st['rank'])}",
        f"--network_alpha={int(st['alpha'])}", f"--max_train_steps={steps}", "--seed=42",
        f"--output_dir={run / 'out'}", f"--output_name={s['trigger']}-raw",
    ]
    if steps >= 300:
        from . import training
        cmd.append(f"--save_every_n_steps={steps // training.SAVES}")
    if is_turbo(model) and ADAPTER.exists():
        cmd.append(f"--base_weights={ADAPTER}")
    if free_mb and free_mb < VRAM_NEED:  # a smaller card: park part of the model in RAM (slower, but it fits)
        cmd.append(f"--blocks_to_swap={min(28, max(8, (VRAM_NEED - free_mb) // 400))}")
    return prep, cmd


def convert_command(src: Path, dest: Path) -> list[str]:
    """Musubi's LoRA -> the layout the picture engine (ComfyUI) reads."""
    return [python(), str(script("networks/convert_lora.py")), f"--input={src}", f"--output={dest}", "--target=other"]


def caption(c: dict[str, Any], image: dict[str, Any], trigger: str) -> str:
    """Z-Image reads sentences: the trigger, then what the picture was asked for."""
    what = str(((image.get("params") or {}).get("user_prompt") or image.get("prompt") or "")).strip()
    what = re.sub(r"\([^()]*:\s*[\d.]+\)", "", what)  # weights from tag prompts
    return f"a photo of {trigger}, {what[:400]}".strip().rstrip(",")
