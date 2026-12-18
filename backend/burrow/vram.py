"""Automatic model swapping: the piece that lets big models take turns on the GPU instead of fighting over it.

- Making a picture when a chat model is loaded: if both fit, they share the card. If not, Burrow unloads the
  chat model first ("Unloading chat model…"), then loads the image model.
- Sending a chat message after that: Burrow stops the image engine and loads your chat model again
  ("Loading chat model…"), then replies.

Everything it is doing is shown in the app through `activity`, so you can always see what's happening, and every
swap is timed (`last_swap`) so the banner can say how long it really took.

To make swaps fast, the image engine is kept running instead of being shut down: "parked" with its model in RAM
when there's spare RAM for that, otherwise "emptied" (engine running, model let go). Only when RAM is really short
is it closed. The model you'll want next is preloaded into spare RAM (see warm.py).
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable
from typing import Any

from . import comfy, config, db, gpu, llm, warm

EARLY_ENGINE = "start_image_engine_early"  # setting, default on (v0.90.3)
EARLY_ENGINE_VRAM_MB = 512  # what the bare image engine takes on the graphics card (about 300-400 MB), with some room
EARLY_ENGINE_RAM_MB = 4096  # and in RAM (Python, the maths libraries)

# RAM the chat engine itself needs next to its model (prompt cache + buffers), on top of the safety floor.
LLAMA_HOST_MB = 3072
WATCH_EVERY = 5.0
HISTORY = 8  # how many past swaps to remember for troubleshooting


def _chat_mb() -> int:
    st = llm.manager.status()
    return st["est_mb"] if st["state"] in ("ready", "loading") else 0


comfy.manager.chat_mb = _chat_mb



def chat_host_mb(model: dict[str, Any] | None) -> int:
    """v0.81.2 RAM the chat model needs next to the graphics card: the engine itself, plus the part of the model that
    stays in RAM (Qwen4's word table is read into RAM on Windows). Ben's test: parking the image model in RAM without
    counting that made Windows swap to disk, and both swaps took 40 to 150 s."""
    if not model:
        return LLAMA_HOST_MB
    try:
        lazy = int(llm.model_info(model).get("lazy_bytes") or 0)
    except Exception:  # noqa: BLE001 - an unreadable file just means no extra
        lazy = 0
    return LLAMA_HOST_MB + lazy // (1024 * 1024)


def _log_swap(entry: dict[str, Any]) -> None:
    """v0.81.2 every swap, step by step with seconds and free RAM, in logs/swaps.log (stays on this PC)."""
    import json
    try:
        path = config.LOG_DIR / "swaps.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 2_000_000:
            path.replace(path.with_suffix(".old.log"))
        line = {**entry, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "ram_now_mb": warm.ram().get("available_mb", 0)}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except OSError:
        pass

class RoomError(RuntimeError):
    def __init__(self, message: str, code: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def chat_files_to_preload(model: dict[str, Any]) -> list[Any]:
    """The chat model's files worth reading ahead. v0.52.1: skips a file that is mostly Qwen4's word table, which stays
    on the drive and is read a few rows at a time anyway (preloading it filled RAM for nothing)."""
    from . import gguf
    out = []
    for f in model["files"]:
        p = config.LLM_DIR / f
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if f.lower().endswith(".gguf") and size and gguf.lazy_bytes([p]) > size // 2:
            continue
        out.append(p)
    return out


class Swapper:
    def __init__(self) -> None:
        self.activity: dict[str, Any] | None = None
        self.swapped_out: dict[str, Any] | None = None  # the chat model we put away to make room
        self.lock = asyncio.Lock()
        self.comfy_mb = 0
        self.last_swap: dict[str, Any] | None = None
        self.history: list[dict[str, Any]] = []
        self.last_image_files: list[Any] = []  # what the last picture used, for preloading
        self.note = ""  # e.g. why the parked image model was let go
        self._timer: dict[str, Any] | None = None
        self._watch: asyncio.Task[None] | None = None

    # ---------- what the UI shows ----------

    def begin(self, to: str) -> None:
        """Start timing a swap (to "chat" or "image"). Stops any preloading so it doesn't compete for the disk."""
        warm.preloader.cancel(wait=0.5)
        if self._timer is None:
            self._timer = {"to": to, "t0": time.monotonic(), "steps": [], "warm": False}

    def mark_warm(self) -> None:
        if self._timer:
            self._timer["warm"] = True

    def say(self, text: str, kind: str = "swap") -> None:
        self.activity = {"text": text, "kind": kind, "since": time.time()}
        if self._timer is not None:
            # v0.81.2 free RAM at each step goes in the swap log, to see when Windows starts swapping to disk
            self._timer["steps"].append([text, time.monotonic(), warm.ram().get("available_mb", 0)])

    def done(self) -> None:
        self.activity = None
        t, self._timer = self._timer, None
        if not t or not t["steps"]:
            return
        end = time.monotonic()
        steps = []
        for i, (text, start, *ram) in enumerate(t["steps"]):
            stop = t["steps"][i + 1][1] if i + 1 < len(t["steps"]) else end
            steps.append({"text": text.rstrip("…"), "seconds": round(stop - start, 1), **({"ram_free_mb": ram[0]} if ram else {})})
        self.last_swap = {"to": t["to"], "seconds": round(end - t["t0"], 1), "steps": steps, "warm": t["warm"],
                          "at": time.time()}
        self.history = [*self.history, self.last_swap][-HISTORY:]
        _log_swap(self.last_swap)

    def status(self) -> dict[str, Any]:
        parked = comfy.manager.parked and comfy.manager.running()
        return {"activity": self.activity, "chat_swapped_out": self.swapped_out, "last_swap": self.last_swap,
                "swap_history": self.history, "ram": warm.ram(),
                "warm": {"enabled": self.keep_warm(), "image_parked": parked and not comfy.manager.emptied,
                         "image_engine_kept": parked, "preload": warm.preloader.status(), "note": self.note}}

    @staticmethod
    def auto() -> bool:
        return bool(db.get_setting("auto_swap", True))

    @staticmethod
    def keep_warm() -> bool:
        return bool(db.get_setting("keep_warm", True))

    # ---------- keeping things warm ----------

    @staticmethod
    async def stop_voice() -> None:
        """The voice with feeling (about 6 GB) gives its VRAM back before a chat model loads, unless it is reading
        right now. Otherwise the chat model was fitted around it and came back smaller than it should."""
        from . import voice_plus  # late import: voice_plus uses this module
        if voice_plus.engine.running() and not voice_plus.engine.lock.locked() and not voice_plus.book_on_gpu():
            await voice_plus.engine.stop()

    async def free_image_engine(self, tell: Callable[[str], None], gpu_layers: int | None = None,
                                chat_model: dict[str, Any] | None = None) -> None:
        """Make the image engine give its VRAM back, keeping as much ready for the next picture as RAM allows:
        1. spare RAM for the model: park it in RAM (next picture skips the engine start and the read from disk);
        2. RAM only for the engine: empty it but keep it running (next picture skips the engine start);
        3. RAM really short, or a hand-picked GPU split: shut it down completely."""
        if not comfy.manager.running():
            return
        if comfy.manager.busy:  # a job is running in it: closing the engine now would lose that job
            raise llm.LoadError("The picture engine is still busy, so the chat model can't come back yet. Wait for "
                                "it to finish (or cancel it) and try again.", code="images_busy")
        held = await comfy.manager.vram_mb()
        keep = gpu_layers is None and self.keep_warm()
        host = chat_host_mb(chat_model)
        # Parked, the model moves from VRAM into RAM; the engine's own RAM is already counted as used.
        if keep and warm.ram_ok(held + host):
            tell("Moving the image model to RAM…")
            if await comfy.manager.park():
                self.mark_warm()
                self.note = ""
                return
        elif keep and warm.ram_ok(host):
            tell("Putting the image model away…")
            if await comfy.manager.park(empty=True):
                self.note = (f"The image model ({held / 1024:.1f} GB) didn't fit in spare RAM next to chat, so Burrow "
                             "kept only the image engine running. The next picture skips the engine start and "
                             "reads the model again.") if held else ""
                return
        elif keep and held:
            self.note = (f"The image model ({held / 1024:.1f} GB) didn't fit in spare RAM next to chat, so it was "
                         "closed instead of kept warm.")
        tell("Freeing the image model…")
        await comfy.manager.stop()

    async def prestart_images(self) -> bool:
        """v0.90.3: start the image engine in the background once the chat model is ready, with no model in it, so the
        first picture skips the engine start (52 to 86 s on Ben's PC). Only when the graphics card and RAM have room
        for the bare engine next to chat; it is then "kept running" like after a picture, so loading a bigger chat
        model or low RAM closes it as before. Never raises."""
        try:
            from . import hold, pictures
            if not db.get_setting(EARLY_ENGINE, True) or not self.keep_warm():
                return False
            if comfy.manager.running() or hold.busy() or self.lock.locked():
                return False
            if not os.path.exists(config.COMFY_MAIN) or not pictures.image_models():
                return False
            g = await asyncio.to_thread(gpu.status, 0)
            if not g.get("available") or g.get("no_card"):
                return False
            if int(g.get("free_mb") or 0) < EARLY_ENGINE_VRAM_MB + config.VRAM_SAFETY_MB:
                return False
            if not warm.ram_ok(EARLY_ENGINE_RAM_MB):
                return False
            await comfy.manager.ensure_started()
            if comfy.manager.busy or self.lock.locked():
                return True  # a picture started meanwhile: it uses the engine now
            gpu.invalidate()
            g = await asyncio.to_thread(gpu.status, 0)
            if g.get("available") and int(g.get("free_mb") or 0) < config.VRAM_SAFETY_MB:
                await comfy.manager.stop()  # it took more than expected: the chat model keeps its safety room
                return False
            comfy.manager.parked = comfy.manager.emptied = True  # running, holding no model
            return True
        except Exception:  # noqa: BLE001 - only a speed-up
            return False

    def preload_chat(self) -> bool:
        """After pictures: read the put-away chat model into spare RAM so bringing it back is quick."""
        if not self.keep_warm() or not self.swapped_out:
            return False
        model = db.get_model(self.swapped_out.get("model_id") or "")
        if not model:
            return False
        return warm.preloader.start(chat_files_to_preload(model), f"chat model {model['name']}", partial=True)

    def preload_images(self) -> bool:
        """After the image engine was closed: read the last image model into spare RAM for the next picture."""
        holds_model = comfy.manager.running() and not comfy.manager.emptied
        if not self.keep_warm() or not self.last_image_files or holds_model:
            return False
        # v0.90.3: as much as fits (Z-Image with its text reader is ~20 GB, more than spare RAM next to Qwen4)
        return warm.preloader.start(list(self.last_image_files), "image model", partial=True)

    def start_watchdog(self) -> None:
        if self._watch is None or self._watch.done():
            self._watch = asyncio.create_task(self._watchdog())

    async def _watchdog(self) -> None:
        """Never let warm models squeeze the PC: if free RAM drops below the floor, let go of the parked image model."""
        while True:
            await asyncio.sleep(WATCH_EVERY)
            try:
                await self.check_ram()
            except Exception:  # noqa: BLE001 - the watchdog must never die
                pass

    async def check_ram(self) -> bool:
        if not warm.ram_ok() and await asyncio.to_thread(llm.manager.trim_ram):
            if warm.ram_ok():  # the chat engine's unused model pages were enough: keep the image model warm
                return False
        if comfy.manager.parked and comfy.manager.running() and not comfy.manager.busy and not warm.ram_ok():
            warm.preloader.cancel(wait=0)
            await comfy.manager.stop()
            self.note = "Free RAM got low, so Burrow closed the image model it was keeping warm."
            return True
        return False

    # ---------- images ----------

    async def make_room_for_image(self, need_mb: int, min_mb: int, label: str) -> dict[str, Any]:
        """Call before every picture. Unloads the chat model if the picture needs its space."""
        from . import sharing
        why = await asyncio.to_thread(sharing.card_guard)
        if why:  # v0.54.1: another Windows account has Burrow open on the same graphics card
            raise RoomError(why, "other_account")
        from . import helper as helper_mod  # v0.75.2: a helper sitting on the card gives its memory back first
        await helper_mod.helper.leave_card()
        from . import voice_plus  # late import: voice_plus uses this module
        if label != voice_plus.LABEL and voice_plus.engine.running():
            await voice_plus.engine.stop()  # the voice with feeling gives its VRAM back first
        g = await asyncio.to_thread(gpu.status, 0)
        if not g.get("available"):
            return {"level": "unknown", "swapped": False}
        comfy_mb = await comfy.manager.vram_mb()
        st = llm.manager.status()
        chat_mb = _chat_mb()
        other = max(g["used_mb"] - comfy_mb - chat_mb, 0)
        whole = max(g["total_mb"] - config.VRAM_SAFETY_MB - other, 0)
        beside_chat = whole - chat_mb
        if need_mb <= beside_chat:
            return {"level": "fits", "swapped": False, "budget_mb": beside_chat}
        if chat_mb and self.auto():
            self.begin("image")
            waited = 0.0
            while llm.manager.active and waited < 600:  # never pull the chat model out from under a reply
                if waited == 0:
                    self.say("Waiting for the chat reply to finish…")
                await asyncio.sleep(0.25)
                waited += 0.25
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

        from . import busy, hold, sharing
        why = await asyncio.to_thread(sharing.card_guard)
        if why:  # another Windows account opened Burrow while the chat model was put away: don't fill the card twice
            raise llm.LoadError(why, code="other_account")

        def jobs() -> bool:  # pictures, edits, clips and audiobooks with feeling all use the picture engine
            return bool((images_busy and images_busy()) or busy.gpu_jobs())

        waited = 0.0
        while jobs() and waited < 600:
            if waited == 0:
                tell("Waiting for the current picture to finish…")
            await asyncio.sleep(0.5)
            waited += 0.5
        if jobs() or hold.busy():
            self.done()
            if hold.busy():
                raise llm.LoadError(hold.message("the chat model"), code="busy")
            raise llm.LoadError("Pictures are still being made, so the chat model can't come back yet. Wait for them "
                                "to finish (or cancel them in Pictures) and send your message again.", code="images_busy")
        async with self.lock:
            self.begin("chat")
            try:
                await self.stop_voice()
                await self.free_image_engine(tell, want.get("gpu_layers"), model)
                tell(f"Loading chat model {model['name']}…")
                try:
                    from . import scenecheck  # v1.1.0: pictures wait to be checked: come back able to see them
                    await llm.manager.load(model["id"], want.get("ctx") or 8192, want.get("gpu_layers"),
                                           shrink=not comfy.manager.running(),
                                           vision=scenecheck.wants_reader(model))
                except llm.LoadError as e:
                    # The parked image engine still holds a little VRAM; if that's what stops chat, close it fully.
                    if e.code != "too_big" or not comfy.manager.running():
                        raise
                    tell("Freeing the image model…")
                    await comfy.manager.stop()
                    tell(f"Loading chat model {model['name']}…")
                    await llm.manager.load(model["id"], want.get("ctx") or 8192, want.get("gpu_layers"))
                self.swapped_out = None
            finally:
                self.done()
        self.preload_images()
        return True

    async def load_chat(self, model_id: str, ctx: int, gpu_layers: int | None, force: bool) -> dict[str, Any]:
        """Loading a chat model by hand: if pictures are taking the space, free them first."""
        from . import sharing
        why = await asyncio.to_thread(sharing.card_guard)
        if why and not force:  # v0.54.1: another Windows account has Burrow open on the same graphics card
            raise llm.LoadError(why, code="other_account")
        async with self.lock:
            self.swapped_out = None
            await self.stop_voice()
            # While the image engine holds VRAM, don't shrink the chat model yet: freeing pictures comes first.
            try:
                return await llm.manager.load(model_id, ctx, gpu_layers, force,
                                              shrink=not comfy.manager.running() or comfy.manager.busy)
            except llm.LoadError as e:
                if e.code != "too_big" or not comfy.manager.running() or comfy.manager.busy:
                    raise
            self.begin("chat")
            model = db.get_model(model_id)
            name = model["name"] if model else ""
            try:
                await self.free_image_engine(lambda t: self.say(t), gpu_layers, model)
                self.say(f"Loading chat model {name}…")
                try:
                    return await llm.manager.load(model_id, ctx, gpu_layers, force,
                                                  shrink=not comfy.manager.running())
                except llm.LoadError as e:
                    if e.code != "too_big" or not comfy.manager.running() or comfy.manager.busy:
                        raise
                self.say("Freeing the image model to make room for chat…")
                await comfy.manager.stop()
                self.say(f"Loading chat model {name}…")
                return await llm.manager.load(model_id, ctx, gpu_layers, force)
            finally:
                self.done()

    def forget_chat(self) -> None:
        self.swapped_out = None


swapper = Swapper()
