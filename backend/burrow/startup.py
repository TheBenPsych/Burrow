"""Ready on open (v0.31.0).

When Burrow starts, it loads your chat model by itself in the background, so it's ready by the time you've typed
your first message (the model you last used, or your Smart model when "switch by itself" is on). It goes through
the same fit checks as loading by hand, so it never squeezes the graphics card. Once it's loaded, Burrow sends
it one tiny warm-up message so your first real reply starts straight away, and then reads the image model you last
used into spare RAM (only if there's room) so the first picture starts quicker too.

You can type and send while it loads: your message waits for the model and then goes. Turn it off in
Settings → Models ("Load my chat model when Burrow starts")."""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from . import config, db, helper, hold, llm
from .vram import swapper

router = APIRouter()
WARMUP_SECONDS = 30
state: dict[str, Any] = {"state": "idle", "model_name": "", "note": "", "at": 0.0}


def enabled() -> bool:
    if os.environ.get("BURROW_AUTO_LOAD", "1") == "0":  # tests switch it off unless they ask for it
        return False
    return bool(db.get_setting("auto_load_on_start", True))


def pick() -> tuple[dict[str, Any] | None, int, int | None]:
    """(model, ctx, gpu_layers) to load, or (None, …) when there's nothing to load."""
    last = db.get_setting("last_model", {}) or {}
    want = helper.wanted_model(False) or last.get("model_id") or ""
    model = db.get_model(want) if want else None
    if not model or model.get("kind") != "llm" or not (config.LLM_DIR / model["files"][0]).exists():
        model = first_chat_model()  # never loaded one yet (a new install): the biggest chat model you have
        if not model:
            return None, 0, None
    same = last.get("model_id") == model["id"]
    from . import autopilot  # v0.44.0: a model's first load uses the size measured for your graphics card
    ctx = int((last.get("ctx") if same else None) or autopilot.tuned_ctx(model["id"]))
    return model, ctx, last.get("gpu_layers") if same else None


def first_chat_model() -> dict[str, Any] | None:
    """The chat model to use when none was picked yet: the biggest one installed, never the small helper."""
    skip = helper.picked_id()
    got = [m for m in db.list_models("llm") if m["id"] != skip and m.get("files")
           and (config.LLM_DIR / m["files"][0]).exists()]
    return max(got, key=lambda m: int(m.get("size_bytes") or 0), default=None)


def can_auto_load() -> bool:
    """Nothing is loaded, but there's a chat model Burrow can load by itself (at start-up, or when you press Send)."""
    try:
        return (enabled() and llm.manager.status()["state"] not in ("loading", "ready")
                and Path(config.LLAMA_SERVER_BIN).exists() and pick()[0] is not None)
    except Exception:  # noqa: BLE001
        return False


def after_download(model_id: str, team_helper: bool = False) -> None:
    """A chat model just finished downloading. The recommended small helper is switched on in Model teamwork; a
    first chat model is loaded straight away (through the usual fit checks), like it would be at start-up."""
    if team_helper:
        if not helper.picked_id():
            db.set_setting("helper_model", model_id)
        return
    if not enabled() or (db.get_setting("last_model", {}) or {}).get("model_id"):
        return  # you've loaded a model before: leave your choice alone
    if llm.manager.status()["state"] in ("loading", "ready"):
        return
    config.background(auto_load(delay=0.5))


def _set(st: str, name: str = "", note: str = "") -> None:
    state.update({"state": st, "model_name": name, "note": note, "at": time.time()})


_background: list[asyncio.Task[bool]] = []  # kept so the task isn't collected mid-run


async def auto_load(delay: float = 0.25) -> None:
    """Started by the app at launch. Never raises."""
    try:
        await _auto_load(delay)
    finally:
        _picture_update_later()


def _picture_update_later() -> None:
    """v0.95.0 the newer picture engine downloads in the background (about 2 GB). v0.96.2: only once the chat model is
    ready (or wasn't loaded): unpacking it while Qwen4 was read from the same drive made loading take 75 s, not 44."""
    try:
        from . import desktop
        if desktop.pictures_outdated():
            _background.append(asyncio.get_running_loop().create_task(desktop.update_picture_engine()))
    except Exception:  # noqa: BLE001 - only an update
        pass


async def _auto_load(delay: float) -> None:
    try:
        await asyncio.sleep(delay)  # let the page and the other start-up jobs go first (v0.90.3: 1 s -> 0.25 s)
        from . import desktop
        if desktop.engine_outdated():  # v0.48.0: a newer chat engine first (Qwen4 needs it); the old one stays on failure
            swapper.say("Updating the chat engine so newer models (like Qwen4) can run…")
            await desktop.update_chat_engine()
        if not enabled():
            _set("off")
            return
        model, ctx, layers = pick()
        if not Path(config.LLAMA_SERVER_BIN).exists():  # desktop app before its first-start setup
            _set("none")
            return
        if not model:
            _set("none")
            return
        from . import sharing
        why = await asyncio.to_thread(sharing.card_guard)
        if why:  # v0.54.1: never load by itself while another Windows account has Burrow open
            _set("skipped", model["name"], why)
            return
        if llm.manager.status()["state"] in ("loading", "ready") or hold.busy() or swapper.lock.locked():
            _set("skipped", model["name"], "Something else is using the graphics card.")
            return
        _set("loading", model["name"])
        swapper.say(f"Getting {model['name']} ready…")
        try:
            db.set_setting("hand_pick", "")  # Burrow picked this one: "switch by itself" may change it
            await swapper.load_chat(model["id"], ctx, layers, False)  # same fit checks as loading by hand
        except llm.LoadError as e:
            _set("skipped", model["name"], str(e).splitlines()[0])
            return
        finally:
            swapper.done()
        _set("ready", model["name"])
        await warm_up()
        await swapper.prestart_images()  # v0.90.3: the first picture skips the engine start, when there's room
        restore_image_files()
        swapper.preload_images()  # only reads into RAM that's really spare; stops the moment anything needs it
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 - starting up must never fail because of this
        _set("skipped", state.get("model_name", ""), f"Couldn't load the chat model by itself ({e}).")


async def warm_up() -> None:
    """One tiny reply, so the engine has done its first-run setup before your real message."""
    async def go() -> None:
        async for _ in llm.manager.chat_stream([{"role": "user", "content": "Hi"}],
                                               {"max_tokens": 1, "temperature": 0.0, "think": False}):
            pass
    try:
        await asyncio.wait_for(go(), WARMUP_SECONDS)
    except Exception:  # noqa: BLE001 - only a speed-up
        pass


def remember_image_files(files: list[Any]) -> None:
    db.set_setting("last_image_files", [str(f) for f in files])


def restore_image_files() -> None:
    if swapper.last_image_files:
        return
    files = [Path(p) for p in db.get_setting("last_image_files", []) or []]
    if files and all(f.exists() for f in files):
        swapper.last_image_files = files


async def wait_loaded(timeout: float = 900) -> dict[str, Any]:
    """While a chat model is loading: wait for it to finish (a message sent during start-up waits here)."""
    end = time.monotonic() + timeout
    while llm.manager.status()["state"] == "loading" and time.monotonic() < end:
        await asyncio.sleep(0.25)
    return llm.manager.status()


@router.get("/api/startup")
def startup_status() -> dict[str, Any]:
    return {**state, "auto_load": bool(db.get_setting("auto_load_on_start", True))}
