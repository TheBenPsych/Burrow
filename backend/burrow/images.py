"""Picture jobs: one at a time, with progress, live previews, cancel, and a saved gallery."""

from __future__ import annotations

import asyncio
import random
import re
import shutil
import struct
import time
import uuid
from pathlib import Path
from typing import Any

from . import comfy, config, db, faces, families, hold, known
from .vram import RoomError, swapper

KEEP_FINISHED = 40  # finished jobs remembered for the "recent" list
INPUT_NAME_RE = re.compile(r"^burrow_[0-9a-f]{16}\.(png|jpg|jpeg|webp)$")


class ImageError(RuntimeError):
    def __init__(self, message: str, code: str = "image_error", details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def png_size(path: Path) -> tuple[int, int]:
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
    except OSError:
        pass
    return (0, 0)


def model_path(m: dict[str, Any]) -> Path:
    return config.kind_dir(m["kind"]) / m["files"][0]


def find_helper(key: str) -> dict[str, Any] | None:
    """An installed helper file (text encoder / VAE), whether Burrow downloaded it or you copied it in."""
    h = families.HELPERS[key]
    for m in db.list_models(h["kind"]):
        if Path(m["files"][0]).name == h["file"]:
            return m
    return None


def missing_helpers(family: str, model: dict[str, Any]) -> list[str]:
    fam = families.FAMILIES[family]
    if model["kind"] == "checkpoint" and (model.get("meta") or {}).get("has_vae", True):
        return []
    need = fam["helpers"] if model["kind"] == "diffusion_model" else ["ae"]
    return [k for k in need if not find_helper(k)]


class ImageJobs:
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.previews: dict[str, bytes] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._cancel: set[str] = set()
        self.last_model_id = ""  # the image model the engine used last (switching models adds loading time)
        self.listeners: list[Any] = []  # called with each job when it ends (pictures.py links chat pictures)

    def busy(self) -> bool:
        return any(j["state"] in ("queued", "preparing", "running") for j in self.jobs.values())

    def list(self) -> list[dict[str, Any]]:
        """Newest first, with time-left estimates: eta_s for the job itself, wait_s until it's done (queue included)."""
        live = sorted((j for j in self.jobs.values() if j["state"] in ("queued", "preparing", "running")),
                      key=lambda j: j["created_at"])
        total: float | None = 0.0
        last_model = self.last_model_id
        for j in live:
            eta = self._eta(j, warm=j["state"] == "running" or j["params"].get("model_id") == last_model)
            j["eta_s"] = round(eta) if eta is not None else None
            total = total + eta if (eta is not None and total is not None) else None
            j["wait_s"] = round(total) if total is not None else None
            last_model = j["params"].get("model_id")
        return sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)[:20]

    # ---------- time estimates ----------

    @staticmethod
    def _work_units(job: dict[str, Any]) -> float:
        """Roughly how much drawing a job is: steps x pictures x megapixels."""
        p = job["params"]
        steps = job.get("steps") or p.get("steps") or 25
        w, h = int(p.get("width") or 1024), int(p.get("height") or 1024)
        return float(steps) * max(int(job.get("batch") or 1), 1) * (w * h / 1e6)

    def _eta(self, job: dict[str, Any], warm: bool) -> float | None:
        if job["state"] == "running" and job.get("steps") and job.get("step") and job.get("first_step_at"):
            rate = (time.time() - job["first_step_at"]) / max(job["step"], 1)
            return rate * (job["steps"] - job["step"]) + 3
        speed = (db.get_setting("image_speed", {}) or {}).get(job["params"].get("model_id") or "")
        if not speed:
            return None
        return speed * self._work_units(job) + (3 if warm else 25)

    def _learn_speed(self, job: dict[str, Any]) -> None:
        """Remember seconds per work unit for this model (averaged), so queued jobs get a time estimate."""
        began = job.get("first_step_at") or job.get("started_at")
        if not began:
            return
        took = time.time() - began
        if not job.get("steps"):
            job["steps"] = int(job["params"].get("steps") or 25)
        units = self._work_units(job) * (job["steps"] - 1) / max(job["steps"], 1)
        if units <= 0 or took <= 0:
            return
        speeds = db.get_setting("image_speed", {}) or {}
        mid = job["params"].get("model_id") or ""
        new = took / units
        speeds[mid] = round(new if mid not in speeds else 0.6 * speeds[mid] + 0.4 * new, 4)
        db.set_setting("image_speed", speeds)

    # ---------- planning ----------

    def plan(self, p: dict[str, Any]) -> dict[str, Any]:
        """Check a request and work out the files, recipe and VRAM it needs."""
        model = db.get_model(p.get("model_id") or "")
        if not model or model["kind"] not in ("checkpoint", "diffusion_model"):
            raise ImageError("Pick an image model first (or download one in Models → Image models).", "no_model")
        if not model_path(model).exists():
            raise ImageError(f"The model file is missing: {model['files'][0]}", "missing_file")
        meta = model.get("meta") or {}
        family = meta.get("family") or ""
        if family not in families.FAMILIES:
            raise ImageError(f"Burrow doesn't know how to use {model['name']} yet "
                             f"({family or 'unknown type'}). It supports SD 1.5, SDXL (incl. Pony and Illustrious), "
                             "Flux.1, Chroma and Z-Image.", "unsupported")
        missing = missing_helpers(family, model)
        if missing:
            labels = ", ".join(families.HELPERS[k]["label"] for k in missing)
            raise ImageError(f"{model['name']} needs a few helper files first: {labels}.", "missing_helpers",
                             {"helpers": missing, "family": family})
        loras = []
        lora_bytes = 0
        for item in p.get("loras") or []:
            if not item.get("enabled", True):
                continue
            lm = db.get_model(item.get("id") or "")
            if not lm or lm["kind"] != "lora":
                raise ImageError("One of the LoRAs isn't installed any more.", "missing_lora")
            loras.append({"file": lm["files"][0], "strength": float(item.get("strength", 0.8)), "name": lm["name"]})
            lora_bytes += lm["size_bytes"]

        te_files: list[str] = []
        te_bytes = 0
        vae_file = None
        if model["kind"] == "diffusion_model":
            for key in families.FAMILIES[family]["helpers"]:
                h = find_helper(key)
                assert h is not None
                if families.HELPERS[key]["kind"] == "vae":
                    vae_file = h["files"][0]
                else:
                    te_files.append(h["files"][0])
                    te_bytes = max(te_bytes, h["size_bytes"])
        elif not meta.get("has_vae", True):
            vae_file = find_helper("ae")["files"][0]  # type: ignore[index]

        d = families.defaults_for(model)
        style = families.STYLES.get(p.get("style") or "")
        if style and family in style["families"]:
            d.update(style["settings"])
        w = _snap(int(p.get("width") or d["width"]))
        h = _snap(int(p.get("height") or d["height"]))
        batch = max(1, min(int(p.get("batch") or 1), 8))
        est = families.estimate_mb(family, model["size_bytes"], te_bytes, lora_bytes, w, h, batch)
        return {"model": model, "family": family, "loras": loras, "te_files": te_files, "vae_file": vae_file,
                "width": w, "height": h, "batch": batch, "defaults": d, **est}

    # ---------- queue ----------

    def start(self, p: dict[str, Any]) -> dict[str, Any]:
        plan = self.plan(p)
        if p.get("init_image") and not (config.COMFY_WORK_DIR / "input" / p["init_image"]).exists():
            raise ImageError("The starting picture is missing. Add it again.", "missing_init")
        if p.get("mask_image") and not (config.COMFY_WORK_DIR / "input" / p["mask_image"]).exists():
            raise ImageError("The painted area is missing. Paint it again.", "missing_mask")
        jid = uuid.uuid4().hex[:16]
        job = {
            "id": jid, "state": "queued", "status": "Waiting…", "params": p, "model_name": plan["model"]["name"],
            "need_mb": plan["need_mb"], "step": 0, "steps": 0, "images": [], "error": "", "code": "",
            "details": {}, "created_at": time.time(), "has_preview": False, "batch": plan["batch"],
        }
        self.jobs[jid] = job
        self._prune()
        self._queue.put_nowait(jid)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._work())
        return job

    def _prune(self) -> None:
        """Forget old finished jobs (the pictures themselves stay in the gallery), so a long session doesn't pile up."""
        done = sorted((j for j in self.jobs.values() if j["state"] not in ("queued", "preparing", "running")),
                      key=lambda j: j["created_at"], reverse=True)
        for j in done[KEEP_FINISHED:]:
            self.jobs.pop(j["id"], None)
            self.previews.pop(j["id"], None)

    def cancel(self, jid: str) -> bool:
        job = self.jobs.get(jid)
        if not job or job["state"] not in ("queued", "preparing", "running"):
            return False
        self._cancel.add(jid)
        if job["state"] == "queued":
            job["state"], job["status"] = "cancelled", "Cancelled"
        return True

    def clear(self, jid: str) -> None:
        job = self.jobs.get(jid)
        if job and job["state"] not in ("queued", "preparing", "running"):
            self.jobs.pop(jid, None)
            self.previews.pop(jid, None)

    async def _work(self) -> None:
        while not self._queue.empty():
            jid = await self._queue.get()
            job = self.jobs.get(jid)
            if not job or job["state"] == "cancelled":
                continue
            try:
                await self._run(job)
            except RoomError as e:
                job.update(state="error", status="Not enough VRAM", error=str(e), code=e.code, details=e.details)
            except (ImageError, comfy.ComfyError, ValueError) as e:
                job.update(state="error", status="Failed", error=str(e), code=getattr(e, "code", "failed"),
                           details=getattr(e, "details", {}))
            except Exception as e:  # noqa: BLE001
                job.update(state="error", status="Failed", error=f"Making the picture failed: {e}", code="failed")
            finally:
                swapper.done()
                self._cancel.discard(jid)
                for fn in self.listeners:
                    try:
                        fn(job)
                    except Exception:  # noqa: BLE001 - a listener must never stop the queue
                        pass
        swapper.preload_chat()  # pictures are done: get the chat model ready in spare RAM for when you reply

    async def _run(self, job: dict[str, Any]) -> None:
        p = job["params"]
        if hold.busy():  # a character's look is training: it has the whole graphics card
            raise ImageError(hold.message("pictures"), "training")
        job.update(state="preparing", status="Checking your graphics card…")
        plan = self.plan(p)  # again: files may have changed while it waited
        model = plan["model"]
        label = model["name"]
        swapper.last_image_files = [model_path(model)] + [config.kind_dir("text_encoder") / f for f in plan["te_files"]] + (
            [config.kind_dir("vae") / plan["vae_file"]] if plan["vae_file"] else [])
        swapper.begin("image")
        from_ram = comfy.manager.parked and not comfy.manager.emptied
        if from_ram:
            swapper.mark_warm()
        room = await swapper.make_room_for_image(plan["need_mb"], plan["min_mb"], label)
        job["vram_level"] = room["level"]
        if self._cancelled(job):
            return
        if comfy.manager.status()["state"] != "ready":
            msg = "Starting the image engine (the first time takes about a minute)…"
            job["status"] = msg
            swapper.say(msg, "image")
            await comfy.manager.ensure_started()
        if self._cancelled(job):
            return
        msg = f"Loading image model {label}{' from RAM' if from_ram else ''}…"
        job.update(state="running", status=msg, started_at=time.time())
        swapper.say(msg, "image")

        d = plan["defaults"]
        seed = int(p.get("seed", -1))
        if seed < 0:
            seed = random.randint(0, 2**48)
        init_image = p.get("init_image") or None
        from . import training  # late import: training uses this module
        looks = []
        dropped: list[str] = [t for t in (p.get("outfit_was") or "").split(",") if t.strip()]  # chat-made people
        lora_ids = {lo.get("id") for lo in p.get("loras") or [] if lo.get("enabled", True)}
        for cid in p.get("character_ids") or []:
            ch = db.get_character(cid)
            if ch and (ch.get("look") or "").strip():
                own = training.trained_lora(ch, model["id"])
                # other clothes (or none) asked for: draw the person without their usual outfit, so the two don't fight
                look = training.look_for(ch["look"], p.get("prompt", ""))
                if look != ch["look"]:
                    dropped += [t for t in training.split_look(ch["look"])[1].split(",") if t.strip()]
                # a trained look is called up by its trigger word, next to the appearance tags it was trained with
                looks.append(training.with_trigger(look, own["trigger"]) if own and own["id"] in lora_ids else look)
        user_prompt, user_negative = p.get("prompt", ""), p.get("negative", "")
        if plan["family"] in ("sdxl", "sd15"):
            # asked for other clothes (or none): they win over the usual outfit of a saved or known character
            has_known = bool(known.in_tags(user_prompt) or any(known.in_tags(lk) for lk in looks))
            user_prompt, avoid = known.change_wins(user_prompt, dropped, has_known)
            have = {t.strip().lower() for t in user_negative.split(",")}
            avoid = [a for a in avoid if a.lower() not in have]
            if avoid:
                user_negative = ", ".join([user_negative.strip().strip(","), *avoid]).strip(", ")
        prompt, negative = families.compose_prompt(p.get("style"), user_prompt, user_negative, looks,
                                                   p.get("people", ""), bool(p.get("tamer")),
                                                   float(p.get("look_weight") or 1.0))
        if plan["family"] in ("sdxl", "sd15"):  # "albedo (overlord)" keeps its brackets instead of becoming a weight
            prompt = known.escape(prompt)
        settings = {
            "family": plan["family"], "variant": (model.get("meta") or {}).get("variant", ""),
            "loader": "checkpoint" if model["kind"] == "checkpoint" else "split",
            "model_file": model["files"][0], "text_encoders": plan["te_files"], "vae_file": plan["vae_file"],
            "loras": plan["loras"], "prompt": prompt, "negative": negative,
            "width": plan["width"], "height": plan["height"], "batch": plan["batch"], "seed": seed,
            "steps": int(p.get("steps") or d["steps"]), "cfg": float(p.get("cfg") if p.get("cfg") is not None else d["cfg"]),
            "sampler": p.get("sampler") or d["sampler"], "scheduler": p.get("scheduler") or d["scheduler"],
            "clip_skip": int(p.get("clip_skip") or d.get("clip_skip") or 1),
            "guidance": float(p.get("guidance") or d.get("guidance") or 3.5),
            "shift": float(p.get("shift") or d.get("shift") or 3.0),
            "init_image": init_image, "denoise": float(p.get("denoise") or 0.6),
            "mask_image": p.get("mask_image") if init_image else None, "mask_grow": int(p.get("mask_grow") or 8),
            "prefix": f"burrow/{job['id']}",
        }
        workflow = families.build_workflow(settings)

        def progress(ev: dict[str, Any]) -> None:
            if "preview" in ev:
                self.previews[job["id"]] = ev["preview"]
                job["has_preview"] = True
                job["preview_n"] = job.get("preview_n", 0) + 1
            if ev.get("steps"):
                if swapper.activity and swapper.activity.get("kind") == "image":
                    swapper.done()
                if not job.get("first_step_at"):
                    job["first_step_at"] = time.time()
                job.update(step=ev["step"], steps=ev["steps"], status=f"Drawing… step {ev['step']} of {ev['steps']}")

        outputs = await comfy.manager.run(workflow, progress, lambda: job["id"] in self._cancel)
        if self._cancelled(job) and not outputs:
            return
        job["status"] = "Saving…"
        saved = []
        self._learn_speed(job)
        self.last_model_id = model["id"]
        record = {k: v for k, v in settings.items() if k not in ("prefix", "text_encoders", "model_file", "vae_file")}
        record.update(model_id=model["id"], model_name=label, user_prompt=p.get("prompt", ""),
                      user_negative=p.get("negative", ""), style=p.get("style") or "",
                      character_ids=p.get("character_ids") or [], people=p.get("people", ""),
                      tamer=bool(p.get("tamer")), loras=[
            {"id": item.get("id"), "name": lo["name"], "strength": lo["strength"]}
            for item, lo in zip([i for i in (p.get("loras") or []) if i.get("enabled", True)], plan["loras"])])
        fix_faces = not init_image and bool(p.get("face_fix", db.get_setting("face_fix", True)))
        for i, o in enumerate(outputs):
            src = config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]
            if not src.exists():
                continue
            extra: dict[str, Any] = {}
            better = await self._touch_up(job, settings, src, i) if fix_faces and not self._cancelled(job) else None
            if better:  # keep the first drawing too (hidden from the gallery), so the touch-up can be compared or undone
                first = self._keep(src, plan, settings["prompt"], {**record, "batch_index": i, "superseded": True})
                extra = {"before_touchup": first["id"], "faces_fixed": better[1]}
                src = better[0]
            saved.append(self._keep(src, plan, settings["prompt"], {**record, "batch_index": i, **extra}))
        job.update(state="done", status="Done", images=saved, seed=seed)
        self.previews.pop(job["id"], None)

    def _keep(self, src: Path, plan: dict[str, Any], prompt: str, record: dict[str, Any]) -> dict[str, Any]:
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{src.suffix or '.png'}"
        dest = config.GALLERY_DIR / name
        shutil.move(str(src), dest)
        w, h = png_size(dest)
        return db.add_image(name, w or plan["width"], h or plan["height"], prompt, record)

    async def _touch_up(self, job: dict[str, Any], settings: dict[str, Any], src: Path, n: int) -> tuple[Path, int] | None:
        """Face touch-up: find faces that came out small and redraw each one at full size with the same model, then
        blend it back. Returns (new file, faces redrawn), or None to keep the picture as it is. Never raises: if
        anything goes wrong the first drawing simply stays."""
        try:
            boxes = await asyncio.to_thread(faces.touch_up_boxes, src)
            if not boxes:
                return None
            name = f"burrow_{uuid.uuid4().hex[:16]}{src.suffix or '.png'}"
            shutil.copy(src, config.COMFY_WORK_DIR / "input" / name)
            what = "the face" if len(boxes) == 1 else f"{len(boxes)} faces"
            job["status"] = f"Touching up {what}…"
            tags = "detailed face, detailed eyes, sharp focus"
            workflow = families.build_workflow({
                **settings, "init_image": name, "detail_boxes": boxes, "denoise": 0.4, "batch": 1,
                "detail_size": 512 if settings["family"] == "sd15" else 1024,
                "prompt": f"{tags}, {settings['prompt']}" if settings["prompt"] else tags,
                "prefix": f"burrow/{job['id']}-face{n}"})

            def progress(ev: dict[str, Any]) -> None:
                if ev.get("steps"):
                    job["status"] = f"Touching up {what}… step {ev['step']} of {ev['steps']}"

            outs = await comfy.manager.run(workflow, progress, lambda: job["id"] in self._cancel)
            (config.COMFY_WORK_DIR / "input" / name).unlink(missing_ok=True)
            if not outs or job["id"] in self._cancel:
                return None
            new = config.COMFY_WORK_DIR / "output" / (outs[0].get("subfolder") or "") / outs[0]["filename"]
            return (new, len(boxes)) if new.exists() else None
        except Exception as e:  # noqa: BLE001 - a touch-up must never cost you the picture
            job["touch_up_error"] = str(e)[:300]
            return None

    def _cancelled(self, job: dict[str, Any]) -> bool:
        if job["id"] in self._cancel:
            job.update(state="cancelled", status="Cancelled")
            return True
        return False

    async def shutdown(self) -> None:
        if self._worker:
            self._worker.cancel()


def _snap(v: int) -> int:
    return max(256, min(2048, round(v / 64) * 64))


def save_upload(data: bytes, ext: str) -> str:
    name = f"burrow_{uuid.uuid4().hex[:16]}.{ext}"
    (config.COMFY_WORK_DIR / "input" / name).write_bytes(data)
    return name


def from_gallery(image: dict[str, Any]) -> str:
    src = config.GALLERY_DIR / image["file"]
    ext = src.suffix.lstrip(".").lower() or "png"
    name = f"burrow_{uuid.uuid4().hex[:16]}.{ext}"
    shutil.copy(src, config.COMFY_WORK_DIR / "input" / name)
    return name


manager = ImageJobs()
