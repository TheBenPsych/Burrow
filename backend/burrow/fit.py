"""Estimate how much VRAM a chat model needs and whether it fits on the GPU."""

from __future__ import annotations

from typing import Any

from . import config

MB = 1024 * 1024

# VRAM to keep for an image model (SDXL-class) so chat and pictures can run together in story mode.
IMAGE_RESERVE_MB = 9 * 1024


def guess_kv_bytes_per_token(file_size: int) -> int:
    """Before download we have no metadata, so guess from file size (≈16 KB per GB of weights)."""
    gb = file_size / (1024 ** 3)
    return int(min(max(gb * 16 * 1024, 64 * 1024), 256 * 1024))


def estimate_mb(file_size: int, ctx: int, kv_bytes_per_token: int | None = None) -> int:
    kv = (kv_bytes_per_token or guess_kv_bytes_per_token(file_size)) * ctx
    overhead = 600 * MB + ctx * 48 * 1024  # compute buffers grow with context
    return int((file_size + kv + overhead) / MB)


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
