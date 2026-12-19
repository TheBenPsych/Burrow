"""v0.74.2 Tune-up for this PC, and thinking levels.

Tune-up: the best engine settings differ per PC and per model, so Burrow measures instead of guessing. While you're
away (the same rule as the autopilot: Burrow open, nothing touched for 10 minutes, nothing running) the loaded chat
model is timed with a short fixed reply, then started again with each setting worth trying:
- how far the "faster replies" trick guesses ahead (models with built-in prediction layers only),
- reading in bigger bites or the normal ones.
The fastest is saved for that model on this PC and used from then on. Every start goes through the normal fit checks,
and the moment you touch Burrow the tune-up stops and keeps what it has.

Thinking levels: some models (Qwen4) can think a little or a lot. Burrow asks the engine how the model's own prompt
changes with the level. Levels are used only when they change something AND only at the very end of the prompt, so
the chat already read is never read again because of them.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException

from . import config, db

router = APIRouter()

TUNE = "engine_tune"      # {model_id: {"draft_n", "bites", "tok_s", "base_tok_s", "tried", "at", "engine"}}
LEVELS = "think_levels"   # {model_id: {"ok": bool, "at": ...}}
DRAFT_FLAG = "--spec-draft-n-max"
DRAFT_TRIES = (1, 2, 3, 4)
GAIN = 1.05               # a setting must be 5% quicker to replace the normal one (timing wobbles a little)
WRITE_TOKENS = 220
MAX_TRIES = 3             # unfinished tune-ups per model and engine build before Burrow stops trying
BACK_S = 45               # "you're back": something was clicked or typed this recently
WRITE_PROMPT = [{"role": "user", "content": "Write a calm, plain description of a walk through a forest in autumn, "
                                            "about 200 words, in full sentences."}]

trial: dict[str, Any] | None = None  # the setting being tried right now: {"model_id", "draft_n"?, "bites"?}
running = {"on": False, "model_id": "", "step": ""}


def _all() -> dict[str, Any]:
    return dict(db.get_setting(TUNE, {}) or {})


def saved(model_id: str) -> dict[str, Any]:
    return dict(_all().get(model_id) or {})


def choice(model_id: str) -> dict[str, Any]:
    """What the next start of this model should use: the setting on trial, else what the tune-up saved."""
    if trial and trial.get("model_id") == model_id:
        return trial
    return saved(model_id)


DEFAULT_DRAFT_N = 2  # v1.0.4: a 3090 test of Qwen4 MTP found 2 best (+12% on long prompts, even on short ones)


def draft_args(model_id: str, spec: str, help_text: str) -> list[str]:
    """How far MTP guesses ahead: the tune-up's measured choice, else 2 (the engine's own default guesses further,
    which was slower in published tests). Nothing when the engine doesn't know the flag."""
    c = choice(model_id)
    n = c.get("draft_n") or (None if c.get("draft_default_off") else DEFAULT_DRAFT_N)
    if spec != "mtp" or not n or DRAFT_FLAG not in help_text:
        return []
    return [DRAFT_FLAG, str(int(n))]


def bites_wanted(model_id: str) -> bool:
    return choice(model_id).get("bites") is not False


def drop_draft(model_id: str) -> None:
    """The engine wouldn't start with this guess-ahead setting: don't use it again."""
    if trial and trial.get("model_id") == model_id:
        trial["draft_n"] = None
    allt = _all()
    entry = dict(allt.get(model_id) or {})
    if entry.get("draft_n") or not entry.get("draft_default_off"):
        entry["draft_n"] = None
        entry["draft_default_off"] = True  # v1.0.4: the default of 2 isn't tried again either
        allt[model_id] = entry
        db.set_setting(TUNE, allt)


def engine_tag() -> str:
    try:
        from . import desktop
        return desktop.engine_tag()
    except Exception:  # noqa: BLE001
        return ""


def due(model_id: str) -> bool:
    """Not tuned yet on this engine build (a new build can change what is fastest)."""
    if not db.get_setting("engine_tuneup", True):
        return False
    s = saved(model_id)
    if s.get("engine", "") == engine_tag():
        return False
    # Stopped early (you came back) or failed: try again later, but not for ever.
    return not (s.get("tries_on") == engine_tag() and int(s.get("tries") or 0) >= MAX_TRIES)


async def _write_speed() -> float:
    from . import llm
    params = {"max_tokens": WRITE_TOKENS, "temperature": 0.0, "think": False}
    tok_s = 0.0
    async for ev in llm.manager.chat_stream(WRITE_PROMPT, params):
        if ev["type"] == "timings":
            tok_s = float(ev["timings"].get("predicted_per_second") or 0)
    return tok_s


async def _read_speed() -> float:
    """Tokens read per second on a text the engine has never seen (so nothing can be reused)."""
    from . import llm
    rnd = random.Random(time.time())
    words = ["river", "stone", "window", "paper", "orange", "quiet", "market", "engine", "garden", "letter", "winter",
             "bridge", "copper", "signal", "harbor", "candle", "meadow", "ladder", "pocket", "thunder"]
    text = " ".join(rnd.choice(words) + ("." if i % 13 == 12 else "") for i in range(2600))
    msgs = [{"role": "user", "content": text + "\n\nAnswer with the single word: ok"}]
    speed = 0.0
    async for ev in llm.manager.chat_stream(msgs, {"max_tokens": 1, "temperature": 0.0, "think": False, "lane": "main"}):
        if ev["type"] == "timings":
            speed = float(ev["timings"].get("prompt_per_second") or 0)
    return speed


def _back() -> bool:
    from . import autoupdate, llm
    try:
        return autoupdate.idle_seconds() < BACK_S or llm.manager.active > 0
    except Exception:  # noqa: BLE001
        return True


async def _restart(model_id: str) -> bool:
    from . import llm
    last = dict(llm.manager.last_load or {})
    try:
        await llm.manager.load(model_id, **last)
    except llm.LoadError:
        return False
    st = llm.manager.status()
    return st["state"] == "ready" and st["model_id"] == model_id


async def run(model_id: str, watch_user: bool = True) -> dict[str, Any]:
    """Time the loaded model with each setting worth trying and keep the fastest. Returns what was saved."""
    global trial
    from . import llm
    st = llm.manager.status()
    if st["state"] != "ready" or st["model_id"] != model_id or running["on"]:
        return {"ok": False, "why": "The model must be loaded and idle."}
    if not llm.manager.last_load or llm.manager.last_load.get("gpu_layers") is not None:
        return {"ok": False, "why": "Models with a hand-set split are left alone."}
    running.update(on=True, model_id=model_id, step="Timing the normal settings")
    was = saved(model_id)
    result: dict[str, Any] = {"at": time.time(), "engine": engine_tag(), "tried": {}}
    stopped = False
    try:
        base_write = await _write_speed()
        result["base_tok_s"] = round(base_write, 1)
        best_write, best_n = base_write, was.get("draft_n")
        spec, has_bites = llm.manager.spec, bool(llm.manager.bites)
        help_text = llm._engine_help()
        if has_bites and base_write > 0:
            base_read = await _read_speed()
            running["step"] = "Trying normal reading bites"
            trial = {"model_id": model_id, "draft_n": was.get("draft_n"), "bites": False}
            if not (watch_user and _back()) and await _restart(model_id):
                small_read = await _read_speed()
                result["tried"]["bites"] = {"big": round(base_read), "normal": round(small_read)}
                # Bigger bites cost graphics memory, so they must earn it.
                result["bites"] = bool(base_read >= small_read * GAIN)
            else:
                stopped = True
        keep_bites = result.get("bites", was.get("bites"))
        if spec == "mtp" and DRAFT_FLAG in help_text and base_write > 0 and not stopped:
            for n in DRAFT_TRIES:
                if watch_user and _back():
                    stopped = True
                    break
                running["step"] = f"Trying guessing {n} ahead"
                trial = {"model_id": model_id, "draft_n": n, "bites": keep_bites}
                if not await _restart(model_id):
                    result["tried"][f"draft_{n}"] = "did not start"
                    continue
                speed = await _write_speed()
                result["tried"][f"draft_{n}"] = round(speed, 1)
                if speed > best_write * GAIN:
                    best_write, best_n = speed, n
        result["draft_n"] = best_n
        result["tok_s"] = round(best_write, 1)
        result["finished"] = not stopped
    except Exception as e:  # noqa: BLE001 - a tune-up never breaks anything: keep what was there
        logging.info("tune-up stopped: %s", e)
        result = {**was, "at": time.time(), "engine": engine_tag(), "error": str(e)[:200], "finished": False}
    finally:
        trial = None
        running.update(on=False, step="")
    allt = _all()
    if result.get("finished"):
        allt[model_id] = {**was, **result, "tries": 0}
    else:  # stopped early: keep what was there and try again another time
        again = int(was.get("tries") or 0) + 1 if was.get("tries_on") == engine_tag() else 1
        allt[model_id] = {**was, "tries": again, "tries_on": engine_tag()}
    db.set_setting(TUNE, allt)
    # Leave the model running with what was chosen (only when the last thing tried was something else).
    want = saved(model_id)
    st = llm.manager.status()
    differs = (st["state"] != "ready" or llm.manager.draft_n != want.get("draft_n")
               or (bool(llm.manager.bites) and want.get("bites") is False))
    if differs and st.get("model_id") in (model_id, None, "") and not (watch_user and _back()):
        await _restart(model_id)
    if result.get("finished") and result.get("base_tok_s") and result.get("tok_s", 0) > result["base_tok_s"] * GAIN:
        try:
            from . import autolog
            gain = round((result["tok_s"] / result["base_tok_s"] - 1) * 100)
            autolog.record("tuneup", f"Tune-up: {llm.manager.model_name or 'the chat model'} now writes about {gain}% "
                                  "faster on this PC")
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, **saved(model_id)}


async def tick_away() -> str:
    """Called by the autopilot while you're away."""
    from . import llm
    st = llm.manager.status()
    mid = st.get("model_id") or ""
    if st["state"] != "ready" or not mid or not due(mid) or running["on"]:
        return ""
    await run(mid)
    return "tuneup"


# ---------------------------------------------------------------------------------------------- thinking levels

def levels_ok(model_id: str | None) -> bool:
    if not model_id or not db.get_setting("think_levels_on", True):
        return False
    return bool((db.get_setting(LEVELS, {}) or {}).get(model_id, {}).get("ok"))


def safe_levels(low: str, high: str, last_user: str) -> bool:
    """The two prompts must differ, and only after the newest message (so nothing already read changes)."""
    if not low or not high or low == high:
        return False
    pos = low.rfind(last_user)
    if pos < 0:
        return False
    at = next((i for i, (a, b) in enumerate(zip(low, high)) if a != b), min(len(low), len(high)))
    return at >= pos + len(last_user)


async def check_levels(base_url: str, model_id: str) -> bool | None:
    """Ask the engine to lay out one small chat at two thinking levels and compare. Saved per model."""
    known = db.get_setting(LEVELS, {}) or {}
    if model_id in known and known[model_id].get("engine", "") == engine_tag():
        return bool(known[model_id].get("ok"))
    marker = "What is the capital of France? (burrow-level-check)"
    msgs = [{"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Hi! How can I help?"},
            {"role": "user", "content": marker}]
    out: dict[str, str] = {}
    try:
        async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=20) as client:
            for level in ("low", "high"):
                r = await client.post(base_url + "/apply-template",
                                      json={"messages": msgs, "chat_template_kwargs": {"reasoning_effort": level}})
                if r.status_code != 200:
                    return None
                out[level] = str(r.json().get("prompt") or "")
    except (httpx.HTTPError, ValueError):
        return None
    ok = safe_levels(out["low"], out["high"], marker)
    known = dict(db.get_setting(LEVELS, {}) or {})
    known[model_id] = {"ok": ok, "at": time.time(), "engine": engine_tag()}
    db.set_setting(LEVELS, known)
    return ok


# ---------------------------------------------------------------------------------------------- API

@router.get("/api/tuneup")
def get_tuneup() -> dict[str, Any]:
    return {"on": bool(db.get_setting("engine_tuneup", True)), "running": dict(running), "models": _all(),
            "think_levels": db.get_setting(LEVELS, {}) or {}}


@router.post("/api/tuneup/run")
async def run_now() -> dict[str, Any]:
    from . import llm
    st = llm.manager.status()
    if st["state"] != "ready" or not st.get("model_id"):
        raise HTTPException(409, "Load a chat model first.")
    if llm.manager.active > 0 or running["on"]:
        raise HTTPException(409, "The chat model is busy. Try again when it has finished.")
    return await run(st["model_id"], watch_user=False)
