"""A "the graphics card is taken" flag, for long jobs that need the whole card (training a character's look).

While it is set, chat models and the image engine refuse to load with a clear message instead of fighting the job
for VRAM (which is what used to freeze the PC). Kept in its own tiny module so llm.py and images.py can check it
without importing the training code.
"""

from __future__ import annotations

from typing import Any

holder: dict[str, Any] | None = None


def take(what: str, text: str, where: str = "LoRA training") -> None:
    global holder
    holder = {"what": what, "text": text, "where": where}


def release() -> None:
    global holder
    holder = None


def busy() -> bool:
    return holder is not None


def message(doing: str) -> str:
    """Why `doing` (e.g. "Pictures") has to wait."""
    text = (holder or {}).get("text") or "Burrow is busy with a job that needs the whole graphics card"
    where = (holder or {}).get("where") or "LoRA training"
    return f"{text}, so {doing} can't use the graphics card right now. It's all yours again when that's done (or " \
           f"cancel it in {where})."
