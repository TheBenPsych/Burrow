"""v0.43.0 Burrow fixes itself.

- Crash recovery: when the chat engine stops in the middle of a reply, Burrow starts it again with safer settings
  (half the chat memory, stored at 8-bit) and carries on writing. Every load still goes through the fit checks.
- Out-of-memory retry: a picture that runs out of graphics memory is made again, smaller, after the picture engine
  is restarted (which gives all of its memory back).
- Repeat catcher: a reply that starts going round in circles (the same sentence again and again, or nonsense like
  "the the the the") is stopped, the repeated part is cut, and the rest is written again with anti-repeat on.
"""

from __future__ import annotations

import re
from typing import Any

from . import autolog, db, llm, sampling

OOM = re.compile(r"out of memory|outofmemory|cuda error|cudaMalloc|failed to allocate|allocation on device|"
                 r"not enough (?:video )?memory|CUBLAS_STATUS_ALLOC_FAILED|torch\.OutOfMemoryError", re.I)
CRASH = re.compile(r"stopped (?:unexpectedly|in the middle)|engine (?:crashed|exited|died)|connection (?:refused|reset)|"
                   r"server disconnected|process exited|isn't running", re.I)
MIN_CTX = 4096
MIN_SIDE = 512


def setting_on() -> bool:
    return bool(db.get_setting("self_heal", True))


def is_oom(text: str) -> bool:
    return bool(OOM.search(text or ""))


def is_crash(text: str) -> bool:
    return bool(CRASH.search(text or ""))


# ---------------- chat engine ----------------

def safer_ctx(ctx: int) -> int:
    """Half the chat memory, never under 4K (or what it had, if that was less): a crash mid-reply is almost always memory."""
    ctx = ctx or 8192
    return max(min(ctx, MIN_CTX), ctx // 2 // 1024 * 1024)


async def recover_chat(model_id: str, ctx: int, why: str = "") -> dict[str, Any]:
    """Start the chat engine again with safer settings. Returns the new status; raises llm.LoadError if it can't."""
    new_ctx = safer_ctx(ctx)
    try:
        st = await llm.manager.load(model_id, new_ctx, shrink=True)
    except llm.LoadError:
        st = await llm.manager.load(model_id, MIN_CTX, shrink=True, fast=False)
        new_ctx = MIN_CTX
    name = st.get("model_name") or "the chat model"
    autolog.record("heal", f"The chat engine stopped mid-reply, so Burrow restarted {name} with "
                   f"{new_ctx // 1024}K chat memory and carried on." + (f" ({why[:120]})" if why else ""))
    return st


# ---------------- pictures ----------------

def _round64(x: float) -> int:
    return max(MIN_SIDE, int(x) // 64 * 64)


def smaller_picture(p: dict[str, Any]) -> dict[str, Any] | None:
    """The same picture at about 3/4 of the size, one at a time. None when it's already as small as it sensibly gets."""
    w, h = int(p.get("width") or 1024), int(p.get("height") or 1024)
    batch = int(p.get("batch") or 1)
    nw, nh = _round64(w * 0.75), _round64(h * 0.75)
    if (nw, nh) == (w, h) and batch <= 1:
        return None
    return {**p, "width": nw, "height": nh, "batch": 1, "_healed": True}


def picture_retry(p: dict[str, Any], error: str) -> tuple[dict[str, Any], str] | None:
    """(new params, what changed) when a failed picture is worth one more automatic try, else None."""
    if not setting_on() or p.get("_healed"):
        return None
    if is_oom(error):
        batch = int(p.get("batch") or 1)
        if batch > 1 and not p.get("group"):  # v0.56.0: keep every picture, just draw them a few at a time
            return ({**p, "group": max(1, batch // 2), "_healed": True},
                    f"ran out of graphics memory drawing {batch} at once, so Burrow restarted the picture engine "
                    f"and drew them {max(1, batch // 2)} at a time")
        q = smaller_picture(p)
        if q:
            return q, (f"ran out of graphics memory, so Burrow restarted the picture engine and made it smaller "
                       f"({q['width']}×{q['height']})")
        return None
    if is_crash(error):
        return {**p, "_healed": True}, "the picture engine stopped, so Burrow restarted it and tried again"
    return None


# ---------------- repeat catcher ----------------

_SENT = re.compile(r"[^.!?\n]+[.!?\n]+")


def loop_cut(text: str) -> int | None:
    """Where a reply started repeating itself, or None. The first copy is kept; only the repeats are cut."""
    if not text or len(text) < 120:
        return None
    if text.count("```") % 2 == 1:  # inside a code block: repeated lines are normal there
        return None
    tail = text[-2400:]
    off = len(text) - len(tail)
    n = len(tail)
    # 1) the same run of characters three or more times in a row at the end (words, phrases, whole sentences)
    for size in range(1, 401):
        need = 3 if size >= 20 else max(6, 60 // size)
        if size * need > n:
            break
        unit = tail[n - size:]
        if not unit.strip():
            continue
        k = 1
        while n - (k + 1) * size >= 0 and tail[n - (k + 1) * size:n - k * size] == unit:
            k += 1
        if k >= need:
            if size < 20 and not re.search(r"\w", unit):
                continue  # "....." or "-----": punctuation runs are left alone
            return off + n - (k - 1) * size
    # 2) the same sentence over and over with a little in between
    sents = [(m.start(), m.group().strip().lower()) for m in _SENT.finditer(tail)]
    sents = [(s, t) for s, t in sents if len(t) >= 25]
    if len(sents) >= 4:
        last = sents[-1][1]
        seen = [s for s, t in sents[-14:] if t == last]
        if len(seen) >= 3:
            return off + seen[1]
    return None


def loop_params(gen: dict[str, Any]) -> dict[str, Any]:
    """Settings for writing the rest after a loop: anti-repeat on, a bit more variety."""
    extra = {**(gen.get("extra") or {}), **sampling.NO_REPEAT}
    out = {**gen, "extra": extra, "think": False}
    out["repeat_penalty"] = max(float(gen.get("repeat_penalty") or 1.0), 1.1)
    return out
