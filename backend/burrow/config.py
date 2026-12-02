"""Settings that come from environment variables (set in docker-compose.yml)."""

from __future__ import annotations

import os
from pathlib import Path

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
VERSION = "0.19.0"


def _path(name: str, default: str) -> Path:
    p = Path(os.environ.get(name, default))
    p.mkdir(parents=True, exist_ok=True)
    return p


DATA_DIR = _path("BURROW_DATA_DIR", "/data")
MODELS_DIR = _path("BURROW_MODELS_DIR", "/models")
LLM_DIR = MODELS_DIR / "llm"
LLM_DIR.mkdir(parents=True, exist_ok=True)
# Image models live in one folder per kind (the names ComfyUI expects).
IMAGE_DIR = MODELS_DIR / "image"
IMAGE_KINDS = ("checkpoint", "diffusion_model", "lora", "vae", "text_encoder", "controlnet")
KIND_DIRS = {"checkpoint": "checkpoints", "diffusion_model": "diffusion_models", "lora": "loras",
             "vae": "vae", "text_encoder": "text_encoders", "controlnet": "controlnet"}
for _d in KIND_DIRS.values():
    (IMAGE_DIR / _d).mkdir(parents=True, exist_ok=True)


def kind_dir(kind: str) -> Path:
    """Folder that holds models of this kind (chat models are in models/llm)."""
    return LLM_DIR if kind == "llm" else IMAGE_DIR / KIND_DIRS[kind]


GALLERY_DIR = _path("BURROW_GALLERY_DIR", str(DATA_DIR / "images"))
COMFY_WORK_DIR = DATA_DIR / "comfy"   # ComfyUI's input/output/temp/user folders
LOG_DIR = DATA_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "burrow.db"
CHANGELOG_PATH = Path(os.environ.get("BURROW_CHANGELOG", "/opt/burrow/CHANGELOG.md"))  # bundled change list
STATIC_DIR = Path(os.environ.get("BURROW_STATIC_DIR", Path(__file__).parent / "static"))

LLAMA_SERVER_BIN = os.environ.get("LLAMA_SERVER_BIN", "/app/llama-server")
LLAMA_PORT = int(os.environ.get("BURROW_LLAMA_PORT", "8081"))

# The image engine (ComfyUI) is started by Burrow only when you make a picture.
COMFY_DIR = Path(os.environ.get("BURROW_COMFY_DIR", "/opt/comfyui"))
COMFY_PYTHON = os.environ.get("BURROW_COMFY_PYTHON", "/opt/comfy-venv/bin/python")
COMFY_PORT = int(os.environ.get("BURROW_COMFY_PORT", "8188"))
# Tests point this at a fake ComfyUI script; normally it is ComfyUI's main.py.
COMFY_MAIN = os.environ.get("BURROW_COMFY_MAIN", str(COMFY_DIR / "main.py"))

CIVITAI_ENDPOINT = os.environ.get("BURROW_CIVITAI_ENDPOINT", "https://civitai.com").rstrip("/")
HF_ENDPOINT = os.environ.get("BURROW_HF_ENDPOINT", "https://huggingface.co").rstrip("/")

# VRAM kept free for Windows, the desktop and the browser, so the PC never locks up.
VRAM_SAFETY_MB = int(os.environ.get("BURROW_VRAM_SAFETY_MB", "1536"))

# System RAM (inside Docker/WSL) that Burrow always leaves free. Keeping models warm in RAM never goes below this.
RAM_FLOOR_MB = int(os.environ.get("BURROW_RAM_FLOOR_MB", "3072"))
# Preload the model you'll probably want next into spare RAM so swaps come from memory instead of disk.
PRELOAD = os.environ.get("BURROW_PRELOAD", "1") != "0"
