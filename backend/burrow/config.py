"""Settings that come from environment variables (set in docker-compose.yml)."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Burrow"
VERSION = "0.2.1"


def _path(name: str, default: str) -> Path:
    p = Path(os.environ.get(name, default))
    p.mkdir(parents=True, exist_ok=True)
    return p


DATA_DIR = _path("BURROW_DATA_DIR", "/data")
MODELS_DIR = _path("BURROW_MODELS_DIR", "/models")
LLM_DIR = MODELS_DIR / "llm"
LLM_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = DATA_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "burrow.db"
STATIC_DIR = Path(os.environ.get("BURROW_STATIC_DIR", Path(__file__).parent / "static"))

LLAMA_SERVER_BIN = os.environ.get("LLAMA_SERVER_BIN", "/app/llama-server")
LLAMA_PORT = int(os.environ.get("BURROW_LLAMA_PORT", "8081"))

HF_ENDPOINT = os.environ.get("BURROW_HF_ENDPOINT", "https://huggingface.co").rstrip("/")

# VRAM kept free for Windows, the desktop and the browser, so the PC never locks up.
VRAM_SAFETY_MB = int(os.environ.get("BURROW_VRAM_SAFETY_MB", "1536"))
