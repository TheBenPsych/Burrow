"""Estimate how much VRAM a chat model needs and whether it fits on the GPU."""

from __future__ import annotations

import re
from typing import Any

from . import config

MB = 1024 * 1024

# VRAM to keep for an image model (SDXL-class) so chat and pictures can run together in story mode.
IMAGE_RESERVE_MB = 9 * 1024


def guess_kv_bytes_per_token(file_size: int) -> int:
    """Before download we have no metadata, so guess from file size (≈16 KB per GB of weights)."""
    gb = file_size / (1024 ** 3)
    return int(min(max(gb * 16 * 1024, 64 * 1024), 256 * 1024))


# Bytes per value of each KV-cache type, relative to the default f16 (q8_0 stores 32 values in 34 bytes).
KV_CACHE_SCALE = {"f16": 1.0, "q8_0": 34 / 64}


def estimate_mb(file_size: int, ctx: int, kv_bytes_per_token: int | None = None, kv_cache: str = "f16") -> int:
    kv = (kv_bytes_per_token or guess_kv_bytes_per_token(file_size)) * ctx * KV_CACHE_SCALE.get(kv_cache, 1.0)
    overhead = 600 * MB + ctx * 48 * 1024  # compute buffers grow with context
    return int((file_size + kv + overhead) / MB)


# Smallest context Burrow will shrink to on its own to make a model fit. Below this, chats get too forgetful.
AUTO_MIN_CTX = 4096
AUTO_CTX_STEPS = (131072, 98304, 65536, 49152, 32768, 24576, 16384, 12288, 8192, 6144, 4096)


def auto_fit(file_size: int, ctx: int, kv_bytes_per_token: int | None, budget_mb: int) -> dict[str, Any] | None:
    """The gentlest way to make a chat model fit in budget_mb, or None if nothing does.

    First keep your context size and store the KV cache at 8-bit (q8_0: about half the memory, practically no change
    in quality). If that's still too big, shrink the context step by step down to AUTO_MIN_CTX."""
    if budget_mb <= 0:
        return None
    tries = [(ctx, "f16"), (ctx, "q8_0")] + [(c, "q8_0") for c in AUTO_CTX_STEPS if AUTO_MIN_CTX <= c < ctx]
    for c, kv_cache in tries:
        need = estimate_mb(file_size, c, kv_bytes_per_token, kv_cache)
        if classify(need, budget_mb) != "too_big":
            return {"ctx": c, "kv_cache": kv_cache, "need_mb": need}
    return None


def classify(need_mb: int, budget_mb: int) -> str:
    if budget_mb <= 0:
        return "unknown"
    if need_mb <= budget_mb * 0.9:
        return "fits"
    if need_mb <= budget_mb:
        return "tight"
    return "too_big"


def total_budget_mb(gpu: dict[str, Any]) -> int:
    """VRAM Burrow may use when nothing of ours is loaded (whole card minus a safety margin)."""
    if not gpu.get("available"):
        return 0
    return max(gpu["total_mb"] - config.VRAM_SAFETY_MB, 0)


def live_budget_mb(gpu: dict[str, Any], ours_mb: int) -> int:
    """VRAM free right now, counting what our own loaded model would give back."""
    if not gpu.get("available"):
        return 0
    return max(gpu["free_mb"] + ours_mb - config.VRAM_SAFETY_MB, 0)


def describe(level: str) -> str:
    return {
        "fits": "Fits on your GPU",
        "tight": "Tight fit: close other GPU apps first",
        "too_big": "Too big for your GPU at this context size",
        "unknown": "Couldn't read your GPU",
    }[level]


# v0.48.0: Qwen4 models carry a big "n-gram embedding" table that llama.cpp leaves on the disk. Before a download Burrow
# can't read the file, so it guesses that table's size from the name (after the download it reads the real size).
LAZY_MODEL_RE = re.compile(r"qwen4[-_.]?\d+(?:\.\d+)?b[-_]a\d+(?:\.\d+)?b", re.I)
GB = 1000 ** 3


def lazy_guess(key: str, quant: str, file_sizes: list[int]) -> int:
    """Bytes of a not-yet-downloaded model that stay on the disk (0 for ordinary models)."""
    if not LAZY_MODEL_RE.search(key.rsplit("/", 1)[-1]):
        return 0
    total = sum(file_sizes)
    if len(file_sizes) == 2:  # Unsloth's layout: part 2 holds only the table
        return min(file_sizes[-1], total // 2)
    q = quant.upper().removeprefix("UD-")
    # v0.55.0: most IQ sizes (IQ4_XS, IQ3...) keep the table at IQ4_NL or smaller, 11.5 GB (checked on bartowski's,
    # Abiray's and AtomicChat's Qwen4 files). Guessing the smaller table is the safe side. Q4/Q5 sizes: Q5_0, 14.1 GB.
    table = 41 * GB if q in ("BF16", "F16", "F32") else int(21.8 * GB) if q.startswith(("Q6", "Q8")) \
        else int(11.5 * GB) if q.startswith("IQ") else int(14.1 * GB)
    return min(table, int(total * 0.6))
