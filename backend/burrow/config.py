"""Settings that come from environment variables (set in docker-compose.yml). In the desktop app (v0.32.0+) the
same settings come from the folders picked on first start, and the engines live in Burrow's own folder."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import host

# No telemetry, usage statistics or "phone home" from any library Burrow or its engines use (Hugging Face libraries,
# the trainer's helpers, Gradio, Weights & Biases...). Set here so every engine Burrow starts inherits them.
NO_TELEMETRY = {
    "HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
    "DO_NOT_TRACK": "1", "DISABLE_TELEMETRY": "1", "ANONYMIZED_TELEMETRY": "False", "GRADIO_ANALYTICS_ENABLED": "False",
    "WANDB_MODE": "disabled", "WANDB_DISABLED": "true", "WANDB_SILENT": "true", "COMET_DISABLE_AUTO_LOGGING": "1",
    "TRANSFORMERS_NO_ADVISORY_WARNINGS": "1", "BITSANDBYTES_NOWELCOME": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
}
for _k, _v in NO_TELEMETRY.items():
    os.environ.setdefault(_k, _v)

APP_NAME = "Burrow"
VERSION = "1.2.2"


def _path(name: str, default: str) -> Path:
    p = Path(os.environ.get(name, default))
    p.mkdir(parents=True, exist_ok=True)
    return p


DATA_DIR = _path("BURROW_DATA_DIR", host.default_dir("BURROW_DATA_DIR", "data", "/data", "data"))
MODELS_DIR = _path("BURROW_MODELS_DIR", host.default_dir("BURROW_MODELS_DIR", "models", "/models", "models"))
# Where the desktop app keeps its engines (chat engine, picture engine, trainer). The Docker version uses /app and /opt.
ENGINES_DIR = host.engines_dir()  # v0.54.0: shared by every Windows account when installed for everyone
_NATIVE = host.DESKTOP or host.WINDOWS
LLM_DIR = MODELS_DIR / "llm"
LLM_DIR.mkdir(parents=True, exist_ok=True)
# Image models live in one folder per kind (the names ComfyUI expects).
IMAGE_DIR = MODELS_DIR / "image"
IMAGE_KINDS = ("checkpoint", "diffusion_model", "lora", "vae", "text_encoder", "controlnet")
KIND_DIRS = {"checkpoint": "checkpoints", "diffusion_model": "diffusion_models", "lora": "loras",
             "vae": "vae", "text_encoder": "text_encoders", "controlnet": "controlnet",
             # v0.39.0: talking characters and 3D figures
             "model_patch": "model_patches", "audio_encoder": "audio_encoders", "clip_vision": "clip_vision",
             # v0.75.1: small stand-in decoders (the light video decoder)
             "vae_approx": "vae_approx",
             # v0.99.0: cut-out models that run inside the picture engine (BiRefNet v2)
             "background_removal": "background_removal",
             # v1.2.1: LTX-2.5's sharpener (clips with sound)
             "latent_upscale_model": "latent_upscale_models"}
for _d in KIND_DIRS.values():
    (IMAGE_DIR / _d).mkdir(parents=True, exist_ok=True)


def kind_dir(kind: str) -> Path:
    """Folder that holds models of this kind (chat models are in models/llm)."""
    return LLM_DIR if kind == "llm" else IMAGE_DIR / KIND_DIRS[kind]


GALLERY_DIR = _path("BURROW_GALLERY_DIR", host.chosen_folders().get("pictures") if _NATIVE and host.chosen_folders().get("pictures")
                    else str(DATA_DIR / "images"))
# Files the AI makes (Word, Excel, PowerPoint, PDF) are also saved here in the desktop app ("" = only downloaded).
FILES_DIR = host.chosen_folders().get("files", "") if _NATIVE else ""
COMFY_WORK_DIR = DATA_DIR / "comfy"   # ComfyUI's input/output/temp/user folders
LOG_DIR = DATA_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "burrow.db"
CHANGELOG_PATH = Path(os.environ.get("BURROW_CHANGELOG", str(Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
                                                              / "CHANGELOG.md")
                                     if _NATIVE else "/opt/burrow/CHANGELOG.md"))  # bundled change list
STATIC_DIR = Path(os.environ.get("BURROW_STATIC_DIR", Path(__file__).parent / "static"))

LLAMA_SERVER_BIN = os.environ.get("LLAMA_SERVER_BIN", str(ENGINES_DIR / "llama" / host.exe("llama-server"))
                                  if _NATIVE else "/app/llama-server")
# Desktop app: the next free port when another program (another ComfyUI, a Windows-reserved range) already has it.
# Otherwise Burrow could talk to that program instead of its own engine.
LLAMA_PORT = int(os.environ.get("BURROW_LLAMA_PORT") or (host.free_port(8081) if host.DESKTOP else 8081))

# The image engine (ComfyUI) is started by Burrow only when you make a picture.
# Desktop app: ComfyUI's own Windows "portable" package (its Python is in python_embeded), see desktop.py.
COMFY_DIR = Path(os.environ.get("BURROW_COMFY_DIR", str(ENGINES_DIR / "comfy-portable" / "ComfyUI") if _NATIVE
                                else "/opt/comfyui"))
COMFY_PYTHON = os.environ.get("BURROW_COMFY_PYTHON", str(ENGINES_DIR / "comfy-portable" / "python_embeded" / host.exe("python"))
                              if _NATIVE else "/opt/comfy-venv/bin/python")
COMFY_PORT = int(os.environ.get("BURROW_COMFY_PORT") or (host.free_port(8188) if host.DESKTOP else 8188))
# Tests point this at a fake ComfyUI script; normally it is ComfyUI's main.py.
COMFY_MAIN = os.environ.get("BURROW_COMFY_MAIN", str(COMFY_DIR / "main.py"))
# v0.88: picture-engine add-ons that ship inside Burrow (backend/comfy_nodes; in the desktop app next to the burrow
# package, in Docker /opt/burrow/comfy_nodes). Only the ones named in COMFY_NODES ever load.
COMFY_NODES_DIR = Path(os.environ.get("BURROW_COMFY_NODES_DIR", str(Path(__file__).resolve().parents[1] / "comfy_nodes")))
COMFY_NODES = ("ComfyUI-GGUF",)  # GGUF image models (UnetLoaderGGUF)

CIVITAI_ENDPOINT = os.environ.get("BURROW_CIVITAI_ENDPOINT", "https://civitai.com").rstrip("/")
# Since April 2026 adult models live on Civitai Red, and civitai.com's API leaves them out (v0.53.0)
CIVITAI_RED_ENDPOINT = os.environ.get("BURROW_CIVITAI_RED_ENDPOINT", "https://civitai.red").rstrip("/")
HF_ENDPOINT = os.environ.get("BURROW_HF_ENDPOINT", "https://huggingface.co").rstrip("/")

# VRAM kept free for Windows, the desktop and the browser, so the PC never locks up.
VRAM_SAFETY_MB = int(os.environ.get("BURROW_VRAM_SAFETY_MB", "1536"))

# System RAM (inside Docker/WSL) that Burrow always leaves free. Keeping models warm in RAM never goes below this.
RAM_FLOOR_MB = int(os.environ.get("BURROW_RAM_FLOOR_MB", "3072"))
# Preload the model you'll probably want next into spare RAM so swaps come from memory instead of disk.
PRELOAD = os.environ.get("BURROW_PRELOAD", "1") != "0"


# v0.33.8: Python only keeps a weak reference to a task made with asyncio.create_task, so a fire-and-forget job
# (a better chat title, a voice install, shut down...) could be garbage-collected halfway. background() holds on to
# each one until it finishes.
_background: set = set()


# v1.2.1: both chat engines only answer callers that know this key (new at every start of Burrow). Without it any web
# page open in a browser on this PC could talk to the engine on its local port. Handed to the engine through its
# environment (LLAMA_API_KEY), so it never shows in a log or a process list.
ENGINE_KEY = os.environ.get("BURROW_ENGINE_KEY") or __import__("secrets").token_urlsafe(32)
ENGINE_AUTH = {"Authorization": "Bearer " + ENGINE_KEY}


def engine_env(extra: dict | None = None) -> dict:
    """The environment for a chat engine process: Burrow's own plus the key the engine must ask callers for."""
    return {**os.environ, **(extra or {}), "LLAMA_API_KEY": ENGINE_KEY}


def background(coro):  # noqa: ANN001 - any coroutine; returns its Task
    import asyncio
    import contextvars

    def make():  # noqa: ANN202
        # A fresh context: work started from inside a reply (titles, filing the chat, story notes) is background work,
        # so it waits its turn behind your next reply instead of inheriting the reply's "goes first" pass (v0.57.0).
        task = asyncio.get_running_loop().create_task(coro, context=contextvars.Context())
        _background.add(task)
        task.add_done_callback(_background.discard)
        return task
    try:
        return on_loop(make)()
    except BaseException:
        if getattr(coro, "cr_frame", None) is not None and not getattr(coro, "cr_running", False):
            coro.close()  # never started: no "was never awaited" warning
        raise


# v0.90.2: Burrow's jobs (downloads, pictures, clips, training) live on one event loop. Plain (non-async) web
# handlers run on helper threads, where asyncio.create_task fails with "no running event loop": that is why "Get it"
# for the Manga Colorizer, the picture editor, music, talking clips, figures and 3D scans did nothing. on_loop makes
# a function safe to call from anywhere: on the loop it runs as before, from a helper thread it is run on the loop.
MAIN_LOOP = None  # set when the app starts (main.lifespan)


def on_loop(fn):  # noqa: ANN001, ANN201
    import asyncio
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **kw):  # noqa: ANN002, ANN003, ANN202
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            return fn(*a, **kw)
        loop = MAIN_LOOP
        if loop is None or not loop.is_running():
            raise RuntimeError("no running event loop")

        async def call():  # noqa: ANN202
            return fn(*a, **kw)
        return asyncio.run_coroutine_threadsafe(call(), loop).result(60)
    return wrapper
