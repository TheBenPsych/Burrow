"""2026-12-19: one "memory to use" slider for the Models page (Ben, 2026-12-19). It fills the graphics card first, then adds
normal RAM (experts of expert models move there). The file lists, fit marks and Recommended setups follow it.

It can only make Burrow MORE careful than the automatic plan: the card part never passes the card minus Burrow's safety
margin, and the RAM part never passes the PC's RAM minus what Windows, the browser and Burrow itself need."""

from __future__ import annotations

from typing import Any

from . import config, db, fit, gpu

KEY = "memory_limit_mb"  # 0 = automatic: all the card and all the RAM Burrow can safely use
RAM_KEEP_MB = 8 * 1024   # left for Windows, the browser and Burrow (same as Recommended setups' RAM picks)
MIN_MB = 2 * 1024


def _ram() -> dict[str, int]:
    from . import warm  # here, not at the top: warm imports this module's neighbours
    return warm.ram()


def limits(g: dict[str, Any] | None = None, ram: dict[str, int] | None = None) -> dict[str, Any]:
    g = gpu.status() if g is None else g
    ram = _ram() if ram is None else ram
    card_max = fit.total_budget_mb(g)
    ram_total = int(ram.get("total_mb") or 0)
    ram_max = max(ram_total - RAM_KEEP_MB, 0)
    top = card_max + ram_max
    want = int(db.get_setting(KEY, 0) or 0)
    value = top if want <= 0 else max(min(want, top), min(MIN_MB, top))
    card = min(card_max, value)
    return {"auto": want <= 0, "value_mb": value, "max_mb": top, "min_mb": min(MIN_MB, top),
            "card_max_mb": card_max, "ram_max_mb": ram_max, "card_mb": card, "ram_mb": max(value - card_max, 0),
            "gpu_name": str(g.get("name") or ""), "gpu_total_mb": int(g.get("total_mb") or 0) if g.get("available") else 0,
            "ram_total_mb": ram_total, "safety_mb": config.VRAM_SAFETY_MB}


def set_value(value_mb: int) -> dict[str, Any]:
    """0 (or the top of the slider) = automatic."""
    lim = limits()
    db.set_setting(KEY, 0 if value_mb <= 0 or value_mb >= lim["max_mb"] else int(value_mb))
    return limits()


def card_budget(budget_mb: int) -> int:
    """The card budget the lists use: the automatic one, or less when the slider is lower."""
    want = int(db.get_setting(KEY, 0) or 0)
    return budget_mb if want <= 0 or budget_mb <= 0 else min(budget_mb, max(want, MIN_MB))


def ram_allowed_mb(ram: dict[str, int] | None = None, g: dict[str, Any] | None = None) -> int | None:
    """Normal RAM the slider lets expert models use, or None when it is on automatic."""
    if int(db.get_setting(KEY, 0) or 0) <= 0:
        return None
    return int(limits(g, ram)["ram_mb"])
