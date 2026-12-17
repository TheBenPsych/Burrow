"""Edit pictures with words, and keep a face the same from reference pictures (v0.35.0).

Uses Qwen-Image-2.1 (one 7B model that both draws and edits, up to 10 reference pictures in one pass), through the
same hidden picture engine (ComfyUI, which supports it natively since v0.37). Files: Comfy-Org/Qwen-Image-2.1, the
int8 copies (smaller, fit a 24 GB card with room to spare) and its 8-step Turbo LoRA so an edit takes seconds.

Two ways to use it:
- **Change with words**: a gallery picture + "make her jacket red" -> the same picture with that change.
- **Same person, new scene**: one to ten pictures (usually the characters' portraits) + "the two of them at the
  beach" -> a new picture where the people look like the references.

The weights' licence (Qwen Research License) allows personal, non-commercial use; Burrow says so before downloading.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from . import comfy, config, db, downloads, fit, gpu, hold, images, warm
from .vram import RoomError, swapper

router = APIRouter()

REPO = "Comfy-Org/Qwen-Image-2.1"
MB = 1024 * 1024
FILES: dict[str, dict[str, Any]] = {
    "model": {"kind": "diffusion_model", "path": "diffusion_models/qwen_image_2.1_int8_convrot.safetensors",
              "size_mb": 7260, "label": "Qwen-Image-2.1 picture model (int8)"},
    "reader": {"kind": "text_encoder", "path": "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
               "size_mb": 9350, "label": "Qwen3-VL 8B reader (int8)"},
    "vae": {"kind": "vae", "path": "vae/qwen_image_2.1_vae_bf16.safetensors", "size_mb": 676,
            "label": "Qwen-Image-2.1 VAE"},
    "turbo": {"kind": "lora", "path": "loras/qwen_image_2.1_turbo_lora_avg_rank_178_bf16.safetensors", "size_mb": 913,
              "label": "8-step speed-up"},
}
for _f in FILES.values():
    _f["file"] = _f["path"].rsplit("/", 1)[-1]

LICENCE = ("Qwen-Image-2.1 is free for personal, non-commercial use (Qwen Research License). Fine for your own "
           "stories and pictures; don't sell what it makes.")
NODE = "TextEncodeQwenImage21"
MAX_REFS = 10
STEPS, CFG = 8, 1.0  # with the Turbo LoRA (the model card's recommendation)
RAM_NEEDED_MB = 5000
JOB_LIMIT = 30
NEW_SIZES = {"square": (1024, 1024), "tall": (832, 1216), "wide": (1216, 832)}


class EditError(RuntimeError):
    def __init__(self, message: str, code: str = "edit_error"):
        super().__init__(message)
        self.code = code


# ---------------- files ----------------

def file_model_id(key: str) -> str:
    return downloads.model_id_for(REPO, FILES[key]["path"])


def find_file(key: str) -> dict[str, Any] | None:
    f = FILES[key]
    m = db.get_model(file_model_id(key))
    if m and (config.kind_dir(m["kind"]) / m["files"][0]).exists():
        return m
    for m in db.list_models(f["kind"]):
        if Path(m["files"][0]).name == f["file"] and (config.kind_dir(f["kind"]) / m["files"][0]).exists():
            return m
    return None


def is_edit_model(m: dict[str, Any]) -> bool:
    """The editor's own files stay off the picture pages (they need their own workflow)."""
    meta = m.get("meta") or {}
    return bool(meta.get("editor")) or Path(m["files"][0]).name in {f["file"] for f in FILES.values()}


def need_mb(width: int = 1024, height: int = 1024, refs: int = 1) -> dict[str, int]:
    act = int(1800 * (width * height / 1e6) * (1 + 0.25 * max(refs - 1, 0)))
    need = FILES["model"]["size_mb"] + FILES["turbo"]["size_mb"] + FILES["reader"]["size_mb"] + act + 700
    least = FILES["model"]["size_mb"] + FILES["turbo"]["size_mb"] + act + 700  # the reader is moved off once it's read
    return {"need_mb": need, "min_mb": least}


def _downloading(model_id: str) -> dict[str, Any] | None:
    for j in downloads.manager.list():
        if j["model_id"] == model_id and j["state"] in ("queued", "downloading", "paused", "error"):
            return {"state": j["state"], "downloaded": j.get("downloaded", 0), "total": j.get("total", 0),
                    "speed": j.get("speed", 0), "error": j.get("error", ""), "id": j["id"]}
    return None


def status() -> dict[str, Any]:
    files = []
    for k, f in FILES.items():
        m = find_file(k)
        files.append({"key": k, "label": f["label"], "size_mb": f["size_mb"], "installed": bool(m),
                      "download": None if m else _downloading(file_model_id(k))})
    missing = [f for f in files if not f["installed"]]
    budget = fit.total_budget_mb(gpu.status())
    est = need_mb()
    return {"ready": not missing, "files": files, "size_mb": sum(f["size_mb"] for f in files),
            "missing_mb": sum(f["size_mb"] for f in missing), "licence": LICENCE,
            "downloading": any(f["download"] and f["download"]["state"] in ("queued", "downloading") for f in files),
            **est, "fit": fit.classify(est["min_mb"], budget) if budget else "unknown"}


def install() -> list[dict[str, Any]]:
    started = []
    for k, f in FILES.items():
        if find_file(k):
            continue
        started.append(downloads.manager.start_image(
            model_id=file_model_id(k), source="hf", repo=REPO, name=f["label"],
            items=[{"url": downloads.hf_url(REPO, f["path"]), "dest": f["file"]}], size_bytes=f["size_mb"] * MB,
            meta={"source": "hf", "hf_path": f["path"], "editor": k}, kind_hint=f["kind"]))
    return started


# ---------------- the workflow ----------------

class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}

    def add(self, cls: str, **inputs: Any) -> str:
        nid = str(len(self.nodes) + 1)
        self.nodes[nid] = {"class_type": cls, "inputs": inputs}
        return nid


def node_shape(info: dict[str, Any]) -> dict[str, Any]:
    """Read the edit node's inputs and outputs from the engine itself (/object_info), so a renamed input in a newer
    engine doesn't break Burrow. Falls back to the names the ComfyUI templates use."""
    inp = {**(info.get("input", {}).get("required") or {}), **(info.get("input", {}).get("optional") or {})}
    names = list(inp)
    image_slots = [n for n in names if isinstance(inp[n], (list, tuple)) and inp[n] and inp[n][0] == "IMAGE"]
    if not image_slots:  # a growing list of picture inputs ("images" -> images.image_1, images.image_2, ...)
        grow = next((n for n in names if n.startswith("image")), "images")
        image_slots = [f"{grow}.image_{i}" for i in range(1, MAX_REFS + 1)]
    pick = lambda opts, default: next((o for o in opts if o in names), default)  # noqa: E731
    outs = list(info.get("output") or ["CONDITIONING", "CONDITIONING", "LATENT"])
    return {"images": image_slots[:MAX_REFS], "prompt": pick(("prompt", "text"), "prompt"),
            "negative": pick(("negative_prompt", "negative"), "negative_prompt"),
            "resolution": pick(("resolution",), ""), "vae": pick(("vae",), "vae"),
            "pos": outs.index("CONDITIONING") if "CONDITIONING" in outs else 0,
            "neg": (outs.index("CONDITIONING", outs.index("CONDITIONING") + 1)
                    if outs.count("CONDITIONING") > 1 else -1),
            "latent": outs.index("LATENT") if "LATENT" in outs else -1}


def build_workflow(s: dict[str, Any], shape: dict[str, Any]) -> dict[str, Any]:
    """s: files {key: file}, refs [input file names, the picture to change first], prompt, seed, width, height
    (a new picture) or 0 (keep the first picture's size), prefix."""
    g = Graph()
    unet = g.add("UNETLoader", unet_name=s["files"]["model"], weight_dtype="default")
    model = g.add("LoraLoaderModelOnly", model=[unet, 0], lora_name=s["files"]["turbo"], strength_model=1.0)
    clip = g.add("CLIPLoader", clip_name=s["files"]["reader"], type="qwen_image", device="default")
    vae = g.add("VAELoader", vae_name=s["files"]["vae"])
    enc_in: dict[str, Any] = {"clip": [clip, 0], shape["vae"]: [vae, 0], shape["prompt"]: s["prompt"],
                              shape["negative"]: ""}
    if shape["resolution"]:
        enc_in[shape["resolution"]] = 0 if not s.get("width") else max(s["width"], s["height"])
    for slot, name in zip(shape["images"], s["refs"]):
        enc_in[slot] = [g.add("LoadImage", image=name), 0]
    enc = g.add(NODE, **enc_in)
    if s.get("width"):
        latent = [g.add("EmptyLatentImage", width=s["width"], height=s["height"], batch_size=1), 0]
    elif shape["latent"] >= 0:
        latent = [enc, shape["latent"]]
    else:
        latent = [g.add("VAEEncode", pixels=[_first_image(g), 0], vae=[vae, 0]), 0]
    negative = [enc, shape["neg"]] if shape["neg"] >= 0 else [g.add("ConditioningZeroOut", conditioning=[enc, shape["pos"]]), 0]
    sampled = g.add("KSampler", model=[model, 0], seed=int(s["seed"]), steps=STEPS, cfg=CFG, sampler_name="euler",
                    scheduler="simple", positive=[enc, shape["pos"]], negative=negative, latent_image=latent, denoise=1.0)
    decoded = g.add("VAEDecode", samples=[sampled, 0], vae=[vae, 0])
    g.add("SaveImage", images=[decoded, 0], filename_prefix=s["prefix"])
    return g.nodes


def _first_image(g: Graph) -> str:
    return next(nid for nid, n in g.nodes.items() if n["class_type"] == "LoadImage")


# ---------------- jobs ----------------

class EditJobs:
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.previews: dict[str, bytes] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._cancel: set[str] = set()

    def busy(self) -> bool:
        return any(j["state"] in ("queued", "preparing", "running") for j in self.jobs.values())

    def in_engine(self) -> bool:
        """A change is past its wait and using the picture engine (picture jobs wait for it; it waits for them)."""
        return any(j["state"] in ("preparing", "running") for j in self.jobs.values())

    def list(self) -> list[dict[str, Any]]:
        return sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)[:20]

    @config.on_loop
    def start(self, p: dict[str, Any]) -> dict[str, Any]:
        missing = [FILES[k]["label"] for k in FILES if not find_file(k)]
        if missing:
            raise EditError("The picture editor isn't installed yet. Press Get it (about 18 GB) first.", "missing_files")
        if not (p.get("prompt") or "").strip():
            raise EditError("Say what to change or what to draw.", "no_prompt")
        ids = [i for i in ([p.get("image_id")] if p.get("image_id") else []) + list(p.get("refs") or []) if i]
        if not ids:
            raise EditError("Pick a picture to change, or at least one reference picture.", "no_picture")
        if len(ids) > MAX_REFS:
            raise EditError(f"Use at most {MAX_REFS} pictures at once.", "too_many")
        for i in ids:
            if not db.get_image(i):
                raise EditError("One of the pictures isn't in the gallery any more.", "missing_image")
        jid = uuid.uuid4().hex[:16]
        job = {"id": jid, "state": "queued", "status": "Waiting…", "params": p, "error": "", "code": "",
               "created_at": time.time(), "step": 0, "steps": STEPS, "image": None, "has_preview": False}
        self.jobs[jid] = job
        done = sorted((j for j in self.jobs.values() if j["state"] in ("done", "error", "cancelled")),
                      key=lambda j: j["created_at"], reverse=True)
        for old in done[JOB_LIMIT:]:
            self.jobs.pop(old["id"], None)
            self.previews.pop(old["id"], None)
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

    def _cancelled(self, job: dict[str, Any]) -> bool:
        if job["id"] in self._cancel:
            job.update(state="cancelled", status="Cancelled")
            return True
        return False

    async def _work(self) -> None:
        while not self._queue.empty():
            jid = await self._queue.get()
            job = self.jobs.get(jid)
            if not job or job["state"] == "cancelled":
                continue
            try:
                await self._run(job)
            except RoomError as e:
                job.update(state="error", status="Not enough VRAM", error=str(e), code=e.code)
            except (EditError, comfy.ComfyError) as e:
                job.update(state="error", status="Failed", error=str(e), code=getattr(e, "code", "failed"))
            except Exception as e:  # noqa: BLE001
                logging.exception("Edit job %s failed", jid)
                job.update(state="error", status="Failed", error=f"Changing the picture failed: {e}", code="failed")
            finally:
                swapper.done()
                self._cancel.discard(jid)
        swapper.preload_chat()

    async def _run(self, job: dict[str, Any]) -> None:
        p = job["params"]
        if hold.busy():
            raise EditError(hold.message("pictures"), "busy")
        waited = 0.0
        from . import engine_jobs
        while (images.manager.busy() or engine_jobs.manager.in_engine()) and waited < 900 and job["id"] not in self._cancel:
            # v0.36.1: one picture job at a time in the engine, so each one's VRAM check is right
            job["status"] = "Waiting for the pictures being made to finish…"
            await asyncio.sleep(0.5)
            waited += 0.5
        if self._cancelled(job):
            return
        files = {k: (find_file(k) or {}).get("files", [""])[0] for k in FILES}
        if not all(files.values()):
            raise EditError("A picture editor file is missing. Press Get it on the Images page.", "missing_files")
        ids = [i for i in ([p.get("image_id")] if p.get("image_id") else []) + list(p.get("refs") or []) if i]
        pics = [db.get_image(i) for i in ids]
        if not all(pics):
            raise EditError("One of the pictures isn't in the gallery any more.", "missing_image")
        width = height = 0
        if not p.get("image_id"):  # a new picture: its own size
            width, height = NEW_SIZES.get(p.get("shape") or "", NEW_SIZES["tall"])
        job.update(state="preparing", status="Checking your graphics card…")
        est = need_mb(width or pics[0]["width"], height or pics[0]["height"], len(pics))
        swapper.last_image_files = [config.kind_dir(FILES[k]["kind"]) / files[k] for k in FILES]
        swapper.begin("image")
        room = await swapper.make_room_for_image(est["need_mb"], est["min_mb"], "Picture editor")
        job["vram_level"] = room["level"]
        if self._cancelled(job):
            return
        r = warm.ram()
        if r.get("available_mb") and r["available_mb"] < RAM_NEEDED_MB and comfy.manager.running():
            await comfy.manager.park(empty=True)
            r = warm.ram()
        if r.get("available_mb") and r["available_mb"] < RAM_NEEDED_MB:
            raise EditError(f"Only {r['available_mb'] / 1024:.1f} GB of RAM is free and the editor needs about "
                            f"{RAM_NEEDED_MB / 1024:.0f} GB. Close other programs and try again. Burrow stopped to "
                            "protect your PC.", "low_ram")
        if comfy.manager.status()["state"] != "ready":
            job["status"] = "Starting the picture engine (the first time takes about a minute)…"
            swapper.say(job["status"], "image")
            await comfy.manager.ensure_started()
        info = await comfy.manager.object_info(NODE)
        if not info:
            raise EditError("The picture engine is too old for the editor. Update Burrow (Settings → Updates).",
                            "old_engine")
        shape = node_shape(info)
        refs = [images.from_gallery(pic) for pic in pics]  # type: ignore[arg-type]
        seed = int(p.get("seed", -1))
        if seed < 0:
            seed = random.randint(0, 2**48)
        prompt = p["prompt"].strip()
        settings = {"files": files, "refs": refs, "prompt": prompt, "seed": seed, "width": width, "height": height,
                    "prefix": f"burrow-edit/{job['id']}"}
        job.update(state="running", status="Loading the picture editor…", started_at=time.time())
        swapper.say(job["status"], "image")

        def progress(ev: dict[str, Any]) -> None:
            if "preview" in ev:
                self.previews[job["id"]] = ev["preview"]
                job["has_preview"] = True
                job["preview_n"] = job.get("preview_n", 0) + 1
            if ev.get("steps"):
                if swapper.activity and swapper.activity.get("kind") == "image":
                    swapper.done()
                job.update(step=ev["step"], steps=ev["steps"], status=f"Changing it… step {ev['step']} of {ev['steps']}")
        try:
            outputs = await comfy.manager.run(build_workflow(settings, shape), progress,
                                              lambda: job["id"] in self._cancel)
        finally:
            for name in refs:
                (config.COMFY_WORK_DIR / "input" / name).unlink(missing_ok=True)
        if self._cancelled(job):
            return
        if not outputs:
            raise EditError("The engine finished but no picture came out.", "no_output")
        o = outputs[0]
        src = config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]
        base = pics[0] if p.get("image_id") else None
        bp = (base or {}).get("params") or {}
        record = {"editor": "qwen_image_2.1", "user_prompt": prompt, "seed": seed, "model_name": "Qwen-Image-2.1",
                  "edited_from": p.get("image_id") or "", "references": list(p.get("refs") or []),
                  "character_ids": list(dict.fromkeys([*(bp.get("character_ids") or []), *(p.get("character_ids") or [])])),
                  "style": bp.get("style", ""), "took_s": round(time.time() - job["started_at"])}
        plan = {"width": width or (base or pics[0])["width"], "height": height or (base or pics[0])["height"]}
        saved = images.manager._keep(src, plan, prompt, record)
        job.update(state="done", status="Done", image=saved)
        self.previews.pop(job["id"], None)

    async def shutdown(self) -> None:
        if self._worker:
            self._worker.cancel()


manager = EditJobs()


# ---------------- API ----------------

class EditIn(BaseModel):
    prompt: str
    image_id: str = ""
    refs: list[str] = []
    character_ids: list[str] = []
    shape: str = ""
    seed: int = -1


@router.get("/api/editor")
def api_status() -> dict[str, Any]:
    return status()


@router.post("/api/editor/install")
def api_install() -> dict[str, Any]:
    return {"started": install(), **status()}


@router.post("/api/editor/jobs")
async def api_start(body: EditIn) -> dict[str, Any]:
    p = body.model_dump()
    for cid in body.character_ids:  # a character's portrait becomes a reference picture
        ch = db.get_character(cid)
        if ch and ch.get("portrait") and ch["portrait"] not in p["refs"] and ch["portrait"] != p["image_id"]:
            p["refs"].append(ch["portrait"])
    try:
        return manager.start(p)
    except EditError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/editor/jobs")
def api_jobs() -> list[dict[str, Any]]:
    return manager.list()


@router.get("/api/editor/jobs/{jid}")
def api_job(jid: str) -> dict[str, Any]:
    job = manager.jobs.get(jid)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.post("/api/editor/jobs/{jid}/cancel")
def api_cancel(jid: str) -> dict[str, bool]:
    return {"cancelled": manager.cancel(jid)}


@router.get("/api/editor/jobs/{jid}/preview")
def api_preview(jid: str) -> Response:
    data = manager.previews.get(jid)
    if not data:
        raise HTTPException(404, "No preview yet")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
