"""v0.42.0 Settings doctor: spots settings that slow Burrow down or waste memory, says why in one sentence, and fixes
them with one click (each fix shows up in "What Burrow did by itself" with an Undo button)."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, HTTPException

from . import autolog, db, warm

router = APIRouter()


def _gen() -> dict[str, Any]:
    return dict(db.get_setting("generation", {}) or {})


def _ram_gb() -> float:
    try:
        return warm.ram()["total_mb"] / 1024
    except Exception:  # noqa: BLE001
        return 0.0


# key, title, why, test() -> bool (True = worth fixing), fix() -> {setting: new value}
CHECKS: list[tuple[str, str, str, Callable[[], bool], Callable[[], dict[str, Any]]]] = [
    ("fast_replies", "Turn Faster replies back on",
     "It's off, so replies come out up to twice as slowly. The words are exactly the same either way.",
     lambda: db.get_setting("fast_replies", True) is False, lambda: {"fast_replies": True}),
    ("auto_compact", "Turn on summarizing long chats",
     "It's off, so long chats stop fitting in the AI's memory and it forgets the start.",
     lambda: db.get_setting("auto_compact", True) is False, lambda: {"auto_compact": True}),
    ("auto_continue", "Let long answers finish by themselves",
     "It's off, so long answers get cut off and you have to press Continue.",
     lambda: db.get_setting("auto_continue", True) is False, lambda: {"auto_continue": True}),
    ("auto_swap", "Turn automatic swapping back on",
     "It's off, so pictures can't be made while a chat model is loaded and you have to unload it by hand.",
     lambda: db.get_setting("auto_swap", True) is False, lambda: {"auto_swap": True}),
    ("keep_warm", "Keep models ready in spare memory",
     "You have plenty of RAM, but keeping models ready is off, so every swap reads the model from disk again.",
     lambda: db.get_setting("keep_warm", True) is False and _ram_gb() >= 24, lambda: {"keep_warm": True}),
    ("big_ctx", "Use a smaller chat memory",
     "The chat memory is set very large, which slows every reply and leaves less room for pictures. 16K is plenty "
     "for most stories (long chats are summarized).",
     lambda: int(db.get_setting("default_ctx", 8192) or 8192) > 32768, lambda: {"default_ctx": 16384}),
    ("small_ctx", "Use a bigger chat memory",
     "The chat memory is set very small, so the AI forgets the start of a chat almost straight away.",
     lambda: int(db.get_setting("default_ctx", 8192) or 8192) < 4096, lambda: {"default_ctx": 8192}),
    ("short_replies", "Allow longer replies",
     "The reply length is set very short, so most answers get cut off.",
     lambda: 0 < int(_gen().get("max_tokens") or 1024) < 256, lambda: {"generation": {**_gen(), "max_tokens": 1024}}),
    ("hot", "Calm the creativity setting down",
     "Creativity is set so high that replies often turn into nonsense.",
     lambda: float(_gen().get("temperature") or 0.8) > 1.6, lambda: {"generation": {**_gen(), "temperature": 1.0}}),
    ("self_heal", "Turn Burrow fixing itself back on",
     "It's off, so a crash or a full graphics card stops the job instead of Burrow trying again safely.",
     lambda: db.get_setting("self_heal", True) is False, lambda: {"self_heal": True}),
    ("auto_tidy", "Turn auto tidy back on",
     "It's off, so temporary files pile up when the disk runs low.",
     lambda: db.get_setting("auto_tidy", True) is False, lambda: {"auto_tidy": True}),
]


def findings() -> list[dict[str, Any]]:
    out = []
    for key, title, why, test, _fix in CHECKS:
        try:
            if test():
                out.append({"key": key, "title": title, "why": why})
        except Exception:  # noqa: BLE001
            pass
    return out


def apply(key: str) -> dict[str, Any]:
    check = next((c for c in CHECKS if c[0] == key), None)
    if not check or not check[3]():
        raise HTTPException(404, "That one is already fixed.")
    patch = check[4]()
    before = {k: db.get_setting(k) for k in patch}
    for k, v in patch.items():
        db.set_setting(k, v)
    autolog.record("settings", f"Settings doctor: {check[1].lower()}.", {"kind": "settings", "before": before})
    return {"ok": True, "findings": findings()}


@router.get("/api/doctor")
def get_doctor() -> dict[str, Any]:
    return {"findings": findings()}


@router.post("/api/doctor/{key}")
def post_fix(key: str) -> dict[str, Any]:
    return apply(key)
