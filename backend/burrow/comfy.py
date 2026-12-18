"""Runs ComfyUI (the image engine) as a hidden child process and talks to its API.

Like the chat engine, Burrow only starts it when you make a picture and stops it to give all of its VRAM back.
Nobody ever sees ComfyUI's node editor: Burrow sends it ready-made workflows (see families.py).
"""

from __future__ import annotations

import asyncio
import json
import os
import struct
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx

from . import config, gpu, host

EXTRA_PATHS = """\
burrow:
  base_path: '{base}'
  checkpoints: checkpoints
  diffusion_models: diffusion_models
  unet: diffusion_models
  loras: loras
  vae: vae
  text_encoders: text_encoders
  clip: text_encoders
  controlnet: controlnet
  model_patches: model_patches
  audio_encoders: audio_encoders
  clip_vision: clip_vision
  vae_approx: vae_approx
  background_removal: background_removal
burrow_addons:
  custom_nodes: '{nodes}'
"""


def paths_yaml() -> str:
    """The engine's folder list: Burrow's model folders, and the folder of add-ons bundled with Burrow."""
    def q(p: object) -> str:
        return str(p).replace("'", "''")  # quoted (a ' or # in a folder name)
    return EXTRA_PATHS.format(base=q(config.IMAGE_DIR), nodes=q(config.COMFY_NODES_DIR))


def gguf_ready() -> bool:
    """The bundled GGUF loader is where the engine will look for it (it ships with Burrow)."""
    return (config.COMFY_NODES_DIR / "ComfyUI-GGUF" / "nodes.py").is_file()


def addon_check(timeout: float = 600, python: str = "", main: str = "") -> str:
    """Load the picture engine on the processor just far enough to import its add-ons, then quit (ComfyUI's own
    --quick-test-for-ci). "" when the bundled GGUF loader loaded, otherwise what went wrong. Used by the desktop
    build's self-test, so a broken copy never ships."""
    import subprocess
    import tempfile
    python, main = python or config.COMFY_PYTHON, main or config.COMFY_MAIN  # v0.95.0: or a new engine's copy
    if not os.path.exists(main):
        return "the picture engine isn't installed"
    with tempfile.TemporaryDirectory(prefix="burrow-addons-") as tmp:
        paths = os.path.join(tmp, "extra_model_paths.yaml")
        with open(paths, "w", encoding="utf-8") as f:
            f.write(paths_yaml())
        for sub in ("user", "temp", "out", "in"):  # the engine refuses folders that don't exist yet
            os.makedirs(os.path.join(tmp, sub), exist_ok=True)
        args = [python, main, "--cpu", "--quick-test-for-ci", "--offline",
                "--disable-all-custom-nodes", "--whitelist-custom-nodes", *config.COMFY_NODES,
                "--extra-model-paths-config", paths, "--user-directory", os.path.join(tmp, "user"),
                "--temp-directory", os.path.join(tmp, "temp"), "--output-directory", os.path.join(tmp, "out"),
                "--input-directory", os.path.join(tmp, "in")]
        try:
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, cwd=os.path.dirname(main) or None, **host.no_window())
        except (OSError, subprocess.TimeoutExpired) as e:
            return f"couldn't run the picture engine: {e}"
    log = (r.stdout or "") + (r.stderr or "")
    lines = [ln for ln in log.splitlines() if "ComfyUI-GGUF" in ln]
    if any("IMPORT FAILED" in ln for ln in lines):
        return "the GGUF add-on failed to load:\n" + log[-3000:]
    if not any("seconds" in ln for ln in lines):
        return "the GGUF add-on didn't load:\n" + log[-3000:]
    return ""


class ComfyError(RuntimeError):
    pass


JOB_TIMEOUT = 45 * 60  # a picture that takes longer than this is stuck, not slow
PARKED_MB = 1536  # the engine counts as "parked" once it holds less VRAM than this (an idle engine keeps a little)


class ComfyManager:
    def __init__(self) -> None:
        self.proc: asyncio.subprocess.Process | None = None
        self.state = "off"  # off | starting | ready | error
        self.error = ""
        self.busy = False
        self._step_times: list[float] = []  # v1.0.4 when each drawing step finished (for the engine speed check)
        self.started_fast_disk = False  # started with disk-backed model loading (see fast_disk())
        self.parked = False  # model moved out of VRAM, engine still running (fast to bring back)
        self.emptied = False  # parked with nothing kept in RAM either: only the engine start is saved next time
        # ComfyUI's own numbers only count what PyTorch holds. Its "dynamic VRAM" loader keeps models outside
        # PyTorch, so a loaded 8 GB model can show as a few MB. The graphics card's own count is the truth:
        # what's used now, minus the chat model, minus what was already used before the engine started.
        self.idle_mb: int | None = None
        self.chat_mb: Callable[[], int] = lambda: 0  # set by vram.py: VRAM the chat model holds right now
        self.base_url = f"http://127.0.0.1:{config.COMFY_PORT}"
        self.client_id = uuid.uuid4().hex
        self._lock = asyncio.Lock()
        self._log_path = config.LOG_DIR / "comfyui.log"
        self.work = config.COMFY_WORK_DIR
        for sub in ("input", "output", "temp", "user"):
            (self.work / sub).mkdir(parents=True, exist_ok=True)

    # ---------- status ----------

    def running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    def status(self) -> dict[str, Any]:
        if self.state == "ready" and not self.running():
            self.state = "error"
            self.error = "The image engine stopped unexpectedly.\n" + self.log_tail()
        return {"state": self.state, "busy": self.busy, "error": self.error, "parked": self.parked and self.running(),
                "emptied": self.emptied and self.running()}

    def log_tail(self, n: int = 15) -> str:
        try:
            lines = self._log_path.read_text(errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(lines[-n:])

    # ---------- start / stop ----------

    async def ensure_started(self, timeout: float = 300) -> None:
        async with self._lock:
            if self.running() and self.state == "ready":
                return
            t0 = time.monotonic()
            await self._stop()
            if host.DESKTOP:  # v0.95.0 a newer, already checked picture engine is waiting: put it in place now
                from . import desktop
                if desktop.pictures_slower_on_trial():  # v1.0.4 the new engine drew slower here: back to the old
                    await asyncio.to_thread(desktop.pictures_roll_back)
                await asyncio.to_thread(desktop.swap_in_new_pictures)
            if not os.path.exists(config.COMFY_MAIN):
                self.state, self.error = "error", "The image engine isn't installed in this copy of Burrow."
                raise ComfyError(self.error)
            paths = self.work / "extra_model_paths.yaml"
            # quoted (a ' or # in a folder name) and UTF-8 (a Windows user name with letters like é)
            paths.write_text(paths_yaml(), encoding="utf-8")
            safety_gb = config.VRAM_SAFETY_MB / 1024
            args = [
                config.COMFY_PYTHON, config.COMFY_MAIN,
                "--listen", "127.0.0.1", "--port", str(config.COMFY_PORT),
                "--disable-auto-launch", "--disable-partner-nodes", "--preview-method", "auto",
                # privacy: no internet from the engine's own page or paid "partner" nodes, no add-on nodes, and no
                # prompt or settings written into the picture files (they'd travel along when you share a picture)
                "--offline", "--disable-metadata", "--disable-all-custom-nodes", "--disable-product-tips",
                # v0.88: the one exception, Burrow's own bundled copy of the GGUF loader (GGUF image models)
                "--whitelist-custom-nodes", *config.COMFY_NODES,
                "--extra-model-paths-config", str(paths),
                "--input-directory", str(self.work / "input"),
                "--output-directory", str(self.work / "output"),
                "--temp-directory", str(self.work / "temp"),
                "--user-directory", str(self.work / "user"),
                "--reserve-vram", f"{safety_gb:.1f}",  # keep room for Windows so the PC never locks up
            ]
            from . import speedup  # late import: speedup reads the settings database
            fast = speedup.engine_args()  # v0.56.0: faster maths, once tested on this PC
            ok = await self._spawn(args + fast, timeout)
            if not ok and fast and speedup.note_start_failed(args + fast, self.log_tail()):
                await self._stop()  # the faster maths broke it: it's turned off now, start the normal way
                ok = await self._spawn(args, timeout)
            if not ok and host.DESKTOP:
                from . import desktop
                if desktop.pictures_on_trial():  # v0.95.0 the new engine won't start here: back to the old one
                    await self._stop()
                    if await asyncio.to_thread(desktop.pictures_roll_back):
                        ok = await self._spawn(args, timeout)
            if not ok:
                tail = self.log_tail()
                await self._stop()
                self.state, self.error = "error", "The image engine failed to start.\n" + tail
                raise ComfyError(self.error)
            self.state = "ready"
            note_start_seconds(time.monotonic() - t0)

    async def _spawn(self, args: list[str], timeout: float) -> bool:
        """Start the engine program with these flags and wait until it answers."""
        self.started_fast_disk = fast_disk()
        if self.started_fast_disk:
            # Without this ComfyUI keeps a "pinned" copy of each model in RAM that Linux can't hand back. With
            # 24 GB for Docker and a 14 GB video model that left 3 GB free (v0.8.1, Ben's PC). Disk-backed, the
            # copy sits in the file cache instead, which is given back the moment anything else needs it.
            args = [*args, "--fast-disk"]
        self.state, self.error = "starting", ""
        g = await asyncio.to_thread(gpu.status, 0)
        self.idle_mb = max(g["used_mb"] - self.chat_mb(), 0) if g.get("available") else None
        log = open(self._log_path, "w")  # noqa: SIM115 - handed to the child process
        log.write("$ " + " ".join(args) + "\n")
        log.flush()
        try:
            self.proc = await asyncio.create_subprocess_exec(
                *args, stdout=log, stderr=asyncio.subprocess.STDOUT, **host.spawn_kwargs(),
                cwd=os.path.dirname(config.COMFY_MAIN) or None,
            )
        except OSError as e:
            self.state, self.error = "error", f"Couldn't start the image engine: {e}"
            raise ComfyError(self.error) from e
        finally:
            log.close()
        ok = await self._wait_ready(timeout)
        gpu.invalidate()
        return ok

    async def _wait_ready(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        async with httpx.AsyncClient(timeout=3) as c:
            while time.monotonic() < deadline:
                if not self.running():
                    return False
                try:
                    if (await c.get(self.base_url + "/system_stats")).status_code == 200:
                        return True
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.5)
        return False

    async def _stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc and proc.returncode is None:
            await host.stop_tree(proc, 15)
        self.state = "off"
        self.busy = False
        self.parked = self.emptied = False
        gpu.invalidate()

    async def stop(self) -> None:
        async with self._lock:
            await self._stop()
            self.error = ""

    async def park(self, empty: bool = False, timeout: float = 20) -> bool:
        """Make the engine give its VRAM back but keep it running, so the next picture skips the engine start.
        Normally the model stays in RAM (the next picture loads from there). With `empty` the engine drops the
        model from RAM too, for when RAM is needed for the chat model. True once the VRAM is really free."""
        if not self.running() or self.state != "ready" or self.busy:
            return False
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.post(self.base_url + "/free", json={"unload_models": True, "free_memory": empty})
                if r.status_code != 200:
                    return False
            deadline = time.monotonic() + timeout
            await asyncio.sleep(0.5)  # ComfyUI frees it between jobs, a moment later
            while time.monotonic() < deadline:
                gpu.invalidate()
                if await self.vram_mb(strict=True) < PARKED_MB:
                    self.parked, self.emptied = True, empty
                    gpu.invalidate()
                    return True
                await asyncio.sleep(0.4)
        except (httpx.HTTPError, ValueError, IndexError):
            pass
        return False

    def pid(self) -> int | None:
        return self.proc.pid if self.running() and self.proc else None

    # ---------- API ----------

    async def vram_mb(self, strict: bool = False) -> int:
        """VRAM the image engine is holding right now (0 if it's off). `strict` raises when the engine can't be
        asked, instead of answering 0."""
        if not self.running() or self.state != "ready":
            return 0
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                r = await c.get(self.base_url + "/system_stats")
            dev = (r.json().get("devices") or [{}])[0]
            torch_mb = int((dev.get("torch_vram_total") or 0) / (1024 * 1024))
        except (httpx.HTTPError, ValueError, IndexError):
            if strict:
                raise
            return 0
        if self.idle_mb is None:
            return torch_mb
        g = await asyncio.to_thread(gpu.status)
        if not g.get("available"):
            return torch_mb
        return max(torch_mb, g["used_mb"] - self.chat_mb() - self.idle_mb, 0)

    async def object_info_all(self) -> dict[str, Any]:
        """Every node the engine has, by class name (v0.99.0: to find nodes by their shown names)."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{self.base_url}/object_info")
        return r.json() if r.status_code == 200 else {}

    async def object_info(self, node: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(f"{self.base_url}/object_info/{node}")
        return r.json().get(node, {}) if r.status_code == 200 else {}

    async def run(self, workflow: dict[str, Any], on_progress: Callable[[dict[str, Any]], None],
                  cancelled: Callable[[], bool], timeout: int = JOB_TIMEOUT) -> list[dict[str, Any]]:
        """Queue a workflow and wait for it. Returns the saved images [{filename, subfolder, type}]."""
        prompt_id = str(uuid.uuid4())
        self._step_times = []
        ws_task = asyncio.create_task(self._watch(prompt_id, on_progress))
        self.busy = True
        self.parked = self.emptied = False
        try:
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.post(self.base_url + "/prompt", json={
                    "prompt": workflow, "client_id": self.client_id, "prompt_id": prompt_id})
                if r.status_code != 200:
                    raise ComfyError(_explain_rejection(r))
                interrupted = False
                deadline = time.monotonic() + timeout
                while True:
                    if not self.running():
                        raise ComfyError(_explain_crash(self.log_tail()))
                    if time.monotonic() > deadline and not interrupted:
                        await self._interrupt(c, prompt_id)
                        raise ComfyError(f"The picture took over {timeout // 60} minutes, so Burrow stopped it. "
                                         "Try a smaller size or fewer steps. If it keeps happening, press "
                                         "Unload image model (top of the Images page) and try again.")
                    if cancelled() and not interrupted:
                        interrupted = True
                        await self._interrupt(c, prompt_id)
                    try:
                        h = await c.get(f"{self.base_url}/history/{prompt_id}")
                        item = (h.json() or {}).get(prompt_id) if h.status_code == 200 else None
                    except (httpx.HTTPError, ValueError):
                        item = None  # a hiccup (or the engine is going down: checked at the top of the loop)
                    if item:
                        st = item.get("status") or {}
                        if st.get("status_str") == "error":
                            if interrupted:
                                return []
                            raise ComfyError(_explain_history_error(st))
                        if st.get("completed") or st.get("status_str") == "success":
                            images: list[dict[str, Any]] = []
                            for node_out in (item.get("outputs") or {}).values():
                                for key in ("images", "videos", "video", "gifs", "audio", "3d"):  # SaveVideo answers under images
                                    images.extend(i for i in node_out.get(key, []) or []
                                                  if isinstance(i, dict) and i.get("type") == "output")
                                for key, got in node_out.items():  # v0.99.0 newer save nodes (3D) use other names
                                    if key not in ("images", "videos", "video", "gifs", "audio", "3d") and isinstance(got, list):
                                        images.extend(i for i in got if isinstance(i, dict) and i.get("filename")
                                                      and i.get("type", "output") == "output")
                            if host.DESKTOP and images:  # v0.95.0 a new picture engine made something: it's kept
                                from . import desktop
                                model, per_step = workflow_model(workflow), step_seconds(self._step_times)
                                if desktop.pictures_on_trial():
                                    await asyncio.to_thread(desktop.pictures_trial_passed, model, per_step)
                                elif model and per_step:  # v1.0.4 remembered, to compare a new engine against
                                    await asyncio.to_thread(desktop.note_step_speed, model, per_step)
                            return images
                        if interrupted:
                            return []
                    await asyncio.sleep(0.4)
        finally:
            self.busy = False
            ws_task.cancel()
            gpu.invalidate()

    async def _interrupt(self, c: httpx.AsyncClient, prompt_id: str) -> None:
        try:
            await c.post(self.base_url + "/interrupt", json={"prompt_id": prompt_id})
            await c.post(self.base_url + "/queue", json={"delete": [prompt_id]})
        except httpx.HTTPError:
            pass

    async def _watch(self, prompt_id: str, on_progress: Callable[[dict[str, Any]], None]) -> None:
        """Follow ComfyUI's live messages for step progress and preview pictures (nice to have, never required)."""
        try:
            from websockets.asyncio.client import connect
        except ImportError:  # pragma: no cover
            return
        url = self.base_url.replace("http://", "ws://") + f"/ws?clientId={self.client_id}"
        try:
            async with connect(url, max_size=32 * 1024 * 1024, open_timeout=5) as ws:
                async for msg in ws:
                    if isinstance(msg, bytes):
                        if len(msg) > 8:
                            (event,) = struct.unpack(">I", msg[:4])
                            if event == 1:
                                on_progress({"preview": bytes(msg[8:])})
                        continue
                    try:
                        data = json.loads(msg)
                    except ValueError:
                        continue
                    d = data.get("data") or {}
                    if d.get("prompt_id") not in (None, prompt_id):
                        continue
                    if data.get("type") == "progress":
                        self._step_times.append(time.monotonic())
                        on_progress({"step": d.get("value", 0), "steps": d.get("max", 0)})
                    elif data.get("type") == "executing" and d.get("node"):
                        on_progress({"node": d["node"]})
        except Exception:  # noqa: BLE001 - progress is optional
            return

    async def shutdown(self) -> None:
        await self._stop()


def step_seconds(times: list[float]) -> float:
    """Typical seconds per drawing step from the times progress messages arrived. The first steps are left out (they
    include loading the model), and the middle value is used so one slow step doesn't count. 0 = too few steps."""
    gaps = [b - a for a, b in zip(times, times[1:])][2:]
    if len(gaps) < 3:
        return 0.0
    gaps.sort()
    return round(gaps[len(gaps) // 2], 3)


MODEL_INPUTS = ("unet_name", "ckpt_name", "model_name")


def workflow_model(workflow: dict[str, Any]) -> str:
    """The main picture model file a workflow loads (the first loader by node id), "" if none."""
    for _, node in sorted(workflow.items(), key=lambda kv: str(kv[0])):
        inputs = (node or {}).get("inputs") or {} if isinstance(node, dict) else {}
        for key in MODEL_INPUTS:
            if isinstance(inputs.get(key), str):
                return inputs[key]
    return ""


FAST_DISK_BELOW_MB = 48 * 1024  # PCs (or WSL setups) with less RAM than this load models disk-backed


def fast_disk() -> bool:
    """Disk-backed model loading: setting comfy_fast_disk "on" / "off", or "auto" (on when RAM is under 48 GB)."""
    from . import db, warm  # late import: warm imports this module
    mode = db.get_setting("comfy_fast_disk", "auto")
    if mode in ("on", "off"):
        return mode == "on"
    total = warm.ram().get("total_mb") or 0
    return 0 < total < FAST_DISK_BELOW_MB


def _explain_rejection(r: httpx.Response) -> str:
    try:
        data = r.json()
    except ValueError:
        return f"The image engine refused the job (HTTP {r.status_code})."
    err = data.get("error") or {}
    parts = [err.get("message") or "The image engine refused the job."]
    for node in (data.get("node_errors") or {}).values():
        for e in node.get("errors", []):
            parts.append(f"{e.get('message', '')}: {e.get('details', '')}".strip(": "))
    return "\n".join(parts)


def _explain_crash(tail: str) -> str:
    low = tail.lower()
    if "out of memory" in low or "outofmemory" in low or "killed" in low:
        return ("The image engine ran out of memory and stopped. Try a smaller size or fewer pictures at once, "
                "or unload the chat model first.\n" + tail)
    return "The image engine stopped while making your picture.\n" + tail


def _explain_history_error(st: dict[str, Any]) -> str:
    for kind, data in st.get("messages") or []:
        if kind == "execution_error":
            msg = data.get("exception_message", "").strip()
            if "out of memory" in msg.lower() or "OutOfMemory" in data.get("exception_type", ""):
                return ("Your graphics card ran out of memory for this picture. Try a smaller size, fewer pictures "
                        "at once, or unload the chat model.")
            return f"Making the picture failed: {msg or data.get('exception_type', 'unknown error')}"
    return "Making the picture failed."


manager = ComfyManager()


START_S = "image_engine_start_s"  # v0.90.3: how long the image engine took to start on this PC, last few times


def note_start_seconds(seconds: float) -> None:
    from . import db  # late import: the database isn't needed to run the engine
    try:
        old = float(db.get_setting(START_S, 0) or 0)
        db.set_setting(START_S, round(seconds if not old else old * 0.5 + seconds * 0.5, 1))
    except Exception:  # noqa: BLE001 - only used for the waiting message
        pass


def start_hint() -> str:
    """The words in brackets after "Starting the image engine": the real time on this PC once Burrow has seen one."""
    from . import db
    try:
        s = float(db.get_setting(START_S, 0) or 0)
    except Exception:  # noqa: BLE001
        s = 0.0
    if s <= 0:
        return "the first time takes about a minute"
    if s < 90:
        return f"about {max(5, int(round(s / 5.0)) * 5)} seconds"
    return f"about {round(s / 60)} minutes"

