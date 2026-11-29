"""Automatic model swapping: the piece that lets big models take turns on the GPU instead of fighting over it.

- Making a picture when a chat model is loaded: if both fit, they share the card. If not, Burrow unloads the
  chat model first ("Unloading chat model…"), then loads the image model.
- Sending a chat message after that: Burrow stops the image engine and loads your chat model again
  ("Loading chat model…"), then replies.

Everything it is doing is shown in the app through `activity`, so you can always see what's happening.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from . import comfy, config, db, gpu, llm


class RoomError(RuntimeError):
    def __init__(self, message: str, code: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


class Swapper:
    def __init__(self) -> None:
        self.activity: dict[str, Any] | None = None
        self.swapped_out: dict[str, Any] | None = None  # the chat model we put away to make room
        self.lock = asyncio.Lock()
        self.comfy_mb = 0

    # ---------- what the UI shows ----------

    def say(self, text: str, kind: str = "swap") -> None:
        self.activity = {"text": text, "kind": kind, "since": time.time()}

    def done(self) -> None:
        self.activity = None

    def status(self) -> dict[str, Any]:
        return {"activity": self.activity, "chat_swapped_out": self.swapped_out}

    @staticmethod
    def auto() -> bool:
        return bool(db.get_setting("auto_swap", True))

    # ---------- images ----------

    async def make_room_for_image(self, need_mb: int, min_mb: int, label: str) -> dict[str, Any]:
        """Call before every picture. Unloads the chat model if the picture needs its space."""
        g = await asyncio.to_thread(gpu.status, 0)
        if not g.get("available"):
            return {"level": "unknown", "swapped": False}
        comfy_mb = await comfy.manager.vram_mb()
        st = llm.manager.status()
        chat_mb = st["est_mb"] if st["state"] in ("ready", "loading") else 0
        other = max(g["used_mb"] - comfy_mb - chat_mb, 0)
        whole = max(g["total_mb"] - config.VRAM_SAFETY_MB - other, 0)
        beside_chat = whole - chat_mb
        if need_mb <= beside_chat:
            return {"level": "fits", "swapped": False, "budget_mb": beside_chat}
        if chat_mb and self.auto():
            self.say(f"Unloading chat model {st['model_name']} to make room for {label}…")
            self.swapped_out = db.get_setting("last_model") or {"model_id": st["model_id"], "ctx": st["ctx"]}
            await llm.manager.unload()
            gpu.invalidate()
            beside_chat = whole
            if need_mb <= whole:
                return {"level": "fits", "swapped": True, "budget_mb": whole}
        if min_mb <= beside_chat:
            return {"level": "slow", "swapped": bool(self.swapped_out), "budget_mb": beside_chat}
        details = {"need_mb": need_mb, "min_mb": min_mb, "budget_mb": beside_chat, "chat_mb": chat_mb,
                   "chat_name": st["model_name"]}
        if chat_mb:
            raise RoomError(
                f"{label} needs about {need_mb / 1024:.1f} GB of VRAM, but the chat model is using "
                f"{chat_mb / 1024:.1f} GB. Unload the chat model (or turn on automatic swapping in Settings) "
                "and try again.", "needs_room", details)
        raise RoomError(
            f"{label} needs at least {min_mb / 1024:.1f} GB of free VRAM and only {beside_chat / 1024:.1f} GB is "
            "safely free. Close other programs that use the graphics card (games, video editors) and try again. "
            "Burrow stopped to protect your PC.", "too_big", details)

    # ---------- chat ----------

    async def ensure_chat(self, on_status: Callable[[str], None] | None = None,
                          images_busy: Callable[[], bool] | None = None) -> bool:
        """Before a chat reply: bring back the chat model we put away for pictures. True if it did."""
        if llm.manager.status()["state"] == "ready" or not self.swapped_out:
            return False
        want = self.swapped_out
        model = db.get_model(want.get("model_id") or "")
        if not model:
            self.swapped_out = None
            return False

        def tell(text: str) -> None:
            self.say(text)
            if on_status:
                on_status(text)

        waited = 0.0
        while images_busy and images_busy() and waited < 600:
            if waited == 0:
                tell("Waiting for the current picture to finish…")
            await asyncio.sleep(0.5)
            waited += 0.5
        if images_busy and images_busy():
            self.done()
            raise llm.LoadError("Pictures are still being made, so the chat model can't come back yet. Wait for them "
                                "to finish (or cancel them in Pictures) and send your message again.", code="images_busy")
        async with self.lock:
            try:
                if comfy.manager.running():
                    tell("Freeing the image model…")
                    await comfy.manager.stop()
                tell(f"Loading chat model {model['name']}…")
                await llm.manager.load(model["id"], want.get("ctx") or 8192, want.get("gpu_layers"))
                self.swapped_out = None
            finally:
                self.done()
        return True

    async def load_chat(self, model_id: str, ctx: int, gpu_layers: int | None, force: bool) -> dict[str, Any]:
        """Loading a chat model by hand: if pictures are taking the space, free them first."""
        async with self.lock:
            self.swapped_out = None
            try:
                return await llm.manager.load(model_id, ctx, gpu_layers, force)
            except llm.LoadError as e:
                if e.code != "too_big" or not comfy.manager.running() or comfy.manager.busy:
                    raise
            try:
                self.say("Freeing the image model to make room for chat…")
                await comfy.manager.stop()
                model = db.get_model(model_id)
                self.say(f"Loading chat model {model['name'] if model else ''}…")
                return await llm.manager.load(model_id, ctx, gpu_layers, force)
            finally:
                self.done()

    def forget_chat(self) -> None:
        self.swapped_out = None


swapper = Swapper()
