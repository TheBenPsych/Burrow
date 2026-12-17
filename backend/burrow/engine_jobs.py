"""Shared plumbing for the newer jobs that run in the picture engine (v0.39.0): music and sound effects, talking
characters and 3D figures.

Each of those is a "kit": a few model files from Hugging Face (downloaded with the normal download manager, kept in
the picture engine's model folders, hidden from the picture pages) and a coroutine that builds the job's workflow and
saves what comes out. This module does everything they have in common, the same way the picture editor and the
video page do it:
- install / status of the files, with the usual "will it fit" check,
- one job at a time, after the pictures being made (one picture-engine job at a time keeps the VRAM checks right),
- never while LoRA training holds the graphics card,
- room on the graphics card through the swapper (the chat model is moved off first, the activity banner says so),
- a RAM check before loading anything big, so the PC can't freeze,
- cancel, progress, and the chat model coming back afterwards.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from . import comfy, config, db, downloads, fit, gpu, hold, images, warm
from .vram import RoomError, swapper

MB = 1024 * 1024
JOB_LIMIT = 40


class JobError(RuntimeError):
    def __init__(self, message: str, code: str = "failed"):
        super().__init__(message)
        self.code = code


class Kit:
    """files: {key: {repo, path, kind, size_mb, label}}; run(job, files, ctx) does the work in the engine."""

    def __init__(self, key: str, label: str, files: dict[str, dict[str, Any]], *, licence: str = "",
                 need_mb: Callable[[dict[str, Any]], dict[str, int]] | None = None, ram_mb: int = 6000,
                 about: str = "") -> None:
        self.key, self.label, self.files, self.licence, self.ram_mb, self.about = key, label, files, licence, ram_mb, about
        for f in files.values():
            f.setdefault("file", Path(f["path"]).name)
        self._need = need_mb

    def need_mb(self, params: dict[str, Any] | None = None) -> dict[str, int]:
        if self._need:
            return self._need(params or {})
        total = sum(f["size_mb"] for f in self.files.values()) + 1500
        return {"need_mb": total, "min_mb": total}

    def model_id(self, fk: str) -> str:
        f = self.files[fk]
        return downloads.model_id_for(f["repo"], f["path"])

    def find(self, fk: str) -> dict[str, Any] | None:
        f = self.files[fk]
        m = db.get_model(self.model_id(fk))
        if m and (config.kind_dir(m["kind"]) / m["files"][0]).exists():
            return m
        for m in db.list_models(f["kind"]):
            if Path(m["files"][0]).name == f["file"] and (config.kind_dir(m["kind"]) / m["files"][0]).exists():
                return m
        return None

    def file_names(self) -> dict[str, str]:
        out = {}
        for k in self.files:
            m = self.find(k)
            if not m:
                raise JobError(f"{self.label} isn't fully installed yet ({self.files[k]['label']} is missing). "
                               "Press Get it first.", "missing_files")
            out[k] = m["files"][0]
        return out

    def ready(self) -> bool:
        return all(self.find(k) for k in self.files)

    def status(self) -> dict[str, Any]:
        files = []
        for k, f in self.files.items():
            m = self.find(k)
            files.append({"key": k, "label": f["label"], "size_mb": f["size_mb"], "installed": bool(m),
                          "download": None if m else _downloading(self.model_id(k))})
        missing = [f for f in files if not f["installed"]]
        budget = fit.total_budget_mb(gpu.status())
        est = self.need_mb()
        return {"key": self.key, "label": self.label, "about": self.about, "ready": not missing, "files": files,
                "size_mb": sum(f["size_mb"] for f in files), "missing_mb": sum(f["size_mb"] for f in missing),
                "licence": self.licence,
                "downloading": any(f["download"] and f["download"]["state"] in ("queued", "downloading") for f in files),
                **est, "fit": fit.classify(est["min_mb"], budget) if budget else "unknown"}

    def install(self) -> list[dict[str, Any]]:
        started = []
        for k, f in self.files.items():
            if self.find(k):
                continue
            started.append(downloads.manager.start_image(
                model_id=self.model_id(k), source="hf", repo=f["repo"], name=f["label"],
                items=[{"url": downloads.hf_url(f["repo"], f["path"]), "dest": f["file"]}],
                size_bytes=f["size_mb"] * MB, meta={"source": "hf", "hf_path": f["path"], "kit": self.key},
                kind_hint=f["kind"]))
        return started


KITS: dict[str, Kit] = {}


def register(kit: Kit) -> Kit:
    KITS[kit.key] = kit
    return kit


def is_kit_file(m: dict[str, Any]) -> bool:
    """Files of these kits stay off the picture pages (they can't draw pictures)."""
    if (m.get("meta") or {}).get("kit"):
        return True
    name = Path(m["files"][0]).name
    return any(name == f["file"] for k in KITS.values() for f in k.files.values())


def _downloading(model_id: str) -> dict[str, Any] | None:
    for j in downloads.manager.list():
        if j["model_id"] == model_id and j["state"] in ("queued", "downloading", "paused", "error"):
            return {"state": j["state"], "downloaded": j.get("downloaded", 0), "total": j.get("total", 0),
                    "speed": j.get("speed", 0), "error": j.get("error", ""), "id": j["id"]}
    return None


class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}

    def add(self, cls: str, **inputs: Any) -> str:
        nid = str(len(self.nodes) + 1)
        self.nodes[nid] = {"class_type": cls, "inputs": inputs}
        return nid


def output_path(o: dict[str, Any]) -> Path:
    return config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]


RunFn = Callable[[dict[str, Any], dict[str, str], "Context"], Awaitable[None]]


class Context:
    """What a kit's run() gets: progress updates, cancel checks, and running a workflow in the engine."""

    def __init__(self, jobs: "EngineJobs", job: dict[str, Any]) -> None:
        self.jobs, self.job = jobs, job

    def cancelled(self) -> bool:
        return self.job["id"] in self.jobs._cancel

    def say(self, status: str) -> None:
        self.job["status"] = status

    async def run(self, workflow: dict[str, Any], doing: str = "Working") -> list[dict[str, Any]]:
        job = self.job

        def progress(ev: dict[str, Any]) -> None:
            if ev.get("steps"):
                if swapper.activity and swapper.activity.get("kind") == "image":
                    swapper.done()
                job.update(step=ev["step"], steps=ev["steps"], status=f"{doing}… step {ev['step']} of {ev['steps']}")
        return await comfy.manager.run(workflow, progress, self.cancelled)


class EngineJobs:
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self._runs: dict[str, RunFn] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._cancel: set[str] = set()

    def busy(self) -> bool:
        return any(j["state"] in ("queued", "preparing", "running") for j in self.jobs.values())

    def in_engine(self) -> bool:
        return any(j["state"] in ("preparing", "running") for j in self.jobs.values())

    def list(self, kind: str = "") -> list[dict[str, Any]]:
        js = [j for j in self.jobs.values() if not kind or j["kit"] == kind]
        return sorted(js, key=lambda j: j["created_at"], reverse=True)[:20]

    def get(self, jid: str) -> dict[str, Any] | None:
        return self.jobs.get(jid)

    @config.on_loop
    def start(self, kit: Kit, params: dict[str, Any], run: RunFn, label: str = "") -> dict[str, Any]:
        if not kit.ready():
            raise JobError(f"{kit.label} isn't installed yet. Press Get it first.", "missing_files")
        jid = uuid.uuid4().hex[:16]
        job = {"id": jid, "kit": kit.key, "label": label or kit.label, "state": "queued", "status": "Waiting…",
               "params": params, "error": "", "code": "", "created_at": time.time(), "step": 0, "steps": 0,
               "result": None}
        self.jobs[jid] = job
        self._runs[jid] = run
        done = sorted((j for j in self.jobs.values() if j["state"] in ("done", "error", "cancelled")),
                      key=lambda j: j["created_at"], reverse=True)
        for old in done[JOB_LIMIT:]:
            self.jobs.pop(old["id"], None)
            self._runs.pop(old["id"], None)
        self._queue.put_nowait(jid)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._work())
        return job

    def cancel(self, jid: str) -> bool:
        job = self.jobs.get(jid)
        if not job or job["state"] not in ("queued", "preparing", "running"):
            return False
        self._cancel.add(jid)
        if job["state"] == "queued":
            job.update(state="cancelled", status="Cancelled")
        return True

    async def _work(self) -> None:
        while not self._queue.empty():
            jid = await self._queue.get()
            job = self.jobs.get(jid)
            if not job or job["state"] == "cancelled":
                continue
            try:
                await self._run(job)
                if job["id"] in self._cancel and job["state"] != "done":
                    job.update(state="cancelled", status="Cancelled")
            except RoomError as e:
                job.update(state="error", status="Not enough VRAM", error=str(e), code=e.code)
            except (JobError, comfy.ComfyError, images.ImageError) as e:
                job.update(state="error", status="Failed", error=str(e), code=getattr(e, "code", "failed"))
            except Exception as e:  # noqa: BLE001
                logging.exception("%s job %s failed", job["kit"], jid)
                job.update(state="error", status="Failed", error=f"{job['label']} failed: {e}", code="failed")
            finally:
                swapper.done()
                self._cancel.discard(jid)
                self._runs.pop(jid, None)
        swapper.preload_chat()

    async def _run(self, job: dict[str, Any]) -> None:
        from . import editor, video
        kit = KITS[job["kit"]]
        if hold.busy():
            raise JobError(hold.message("pictures"), "busy")
        waited = 0.0
        while (images.manager.busy() or editor.manager.in_engine() or video.manager.busy()) and waited < 1800 \
                and job["id"] not in self._cancel:
            job["status"] = "Waiting for the pictures or clips being made to finish…"
            await asyncio.sleep(0.5)
            waited += 0.5
        if job["id"] in self._cancel:
            return
        files = kit.file_names()
        from . import gpu  # v0.50: cool-down mode
        await gpu.cool_down(lambda m: job.update(status=m), lambda: job["id"] in self._cancel)
        job.update(state="preparing", status="Checking your graphics card…")
        est = kit.need_mb(job["params"])
        swapper.last_image_files = [config.kind_dir(kit.files[k]["kind"]) / files[k] for k in files]
        swapper.begin("image")
        room = await swapper.make_room_for_image(est["need_mb"], est["min_mb"], kit.label)
        job["vram_level"] = room["level"]
        if job["id"] in self._cancel:
            return
        r = warm.ram()
        if r.get("available_mb") and r["available_mb"] < kit.ram_mb and comfy.manager.running():
            await comfy.manager.park(empty=True)
            r = warm.ram()
        if r.get("available_mb") and r["available_mb"] < kit.ram_mb:
            raise JobError(f"Only {r['available_mb'] / 1024:.1f} GB of RAM is free and {kit.label} needs about "
                           f"{kit.ram_mb / 1024:.0f} GB. Close other programs and try again. Burrow stopped to "
                           "protect your PC.", "low_ram")
        if comfy.manager.status()["state"] != "ready":
            job["status"] = "Starting the engine (the first time takes about a minute)…"
            swapper.say(job["status"], "image")
            await comfy.manager.ensure_started()
        if job["id"] in self._cancel:
            return
        job.update(state="running", status=f"Loading {kit.label}…", started_at=time.time())
        swapper.say(job["status"], "image")
        await self._runs[job["id"]](job, files, Context(self, job))
        if job["state"] == "running" and job["id"] not in self._cancel:
            job.update(state="done", status="Done", took_s=round(time.time() - job["started_at"]))

    async def shutdown(self) -> None:
        if self._worker:
            self._worker.cancel()


manager = EngineJobs()
