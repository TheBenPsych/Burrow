"""Picture jobs: one at a time, with progress, live previews, cancel, and a saved gallery."""

from __future__ import annotations

import asyncio
import logging
import traceback
import random
import re
import shutil
import struct
import time
import uuid
from pathlib import Path
from typing import Any

from . import comfy, config, db, faces, families, hold, known, pose
from .vram import RoomError, swapper

KEEP_FINISHED = 40  # finished jobs remembered for the "recent" list
MAX_PEOPLE = 3  # people who each get their own part of a picture
COUNT_RE = re.compile(r"^(\d+\+?\s*(girls?|boys?|others?|people)|solo|multiple (girls|boys)|group)$", re.I)


GIRL_RE = re.compile(r"\b(futanari|futa|\d*girls?|woman|women|female|lady|wife|mother|mom|queen|princess|"
                     r"maid|nun|witch|goddess|sister|daughter|her)\b", re.I)
BOY_RE = re.compile(r"\b(\d*boys?|man|men|male|husband|father|dad|king|prince|bishounen|brother|son|him)\b", re.I)
GIRLISH_RE = re.compile(r"\b(dress|skirt|breasts?|bikini|bra|lipstick|ponytail|twintails)\b", re.I)
VALID_COUNT_RE = re.compile(r"^(\d(girls?|boys?|others?)|solo|multiple (girls|boys)|futanari)$", re.I)
# tags that mean someone else is in the picture with them, so a picture of one named person isn't "solo"
PARTNER_RE = re.compile(r"\b(sex|kiss\w*|hug\w*|embrac\w*|cuddl\w*|couple|partner|holding hands|making out|"
                        r"with (him|her|them|a man|a woman|another)|1boy|1girl|penis|paizuri|fellatio|"
                        r"handjob|cunnilingus|riding|straddling|lap pillow|other)\b", re.I)
# close-up contact: two people overlap a lot, so their parts of the picture overlap more too
CLOSE_RE = re.compile(r"\b(sex|kiss\w*|hug\w*|embrac\w*|cuddl\w*|straddl\w*|making out|on top|lap|"
                      r"intimate|holding each other|missionary|cowgirl position|doggystyle)\b", re.I)


def gender_of(look: str) -> str:
    """"girl", "boy" or "" from a person's appearance tags (futanari counts as girl, the way Danbooru tags it)."""
    lk = re.sub(r"\(([^()]*?):[\d.]+\)", r"\1", look or "")  # "(adult teenage boy:1.3)" -> its words
    lk = re.sub(r"\([^)]*\)", " ", lk)  # "albedo (overlord)": the series in brackets says nothing
    g, b = GIRL_RE.search(lk), BOY_RE.search(lk)
    if g and (not b or g.start() < b.start()):
        return "girl"
    if b:
        return "boy"
    return "girl" if GIRLISH_RE.search(lk) else ""


SOFT_BOY_RE = re.compile(r"\b(femboy|trap|otoko no ko|crossdress\w*|androgynous|feminine|girly|frill\w*|blouse|"
                         r"skirt|dress|stockings|thighhighs|curvy|wide hips|big butt|lipstick|makeup|bob cut)\b", re.I)


def soft_boy(look: str) -> bool:
    """A feminine-looking boy. Plain "1boy" in a sex scene draws a big masculine man, so Danbooru's own tag for
    a girly boy ("otoko no ko") goes in with him."""
    lk = re.sub(r"\(([^()]*?):[\d.]+\)", r"\1", look or "")
    hits = {m.lower() for m in SOFT_BOY_RE.findall(lk)}
    return bool(hits & {"femboy", "trap", "otoko no ko"}) or len(hits) >= 2


def split_counts(text: str) -> str:
    """"1girl 1boy" (one tag) -> "1girl, 1boy" (two), so each count is read."""
    return re.sub(r"\b(\d+\s*(?:girls?|boys?|others?|people))\s+(?=\d+\s*(?:girls?|boys?|others?|people)\b)",
                  r"\1, ", text or "", flags=re.I)


def fill_genders(genders: list[str], said: list[str]) -> list[str]:
    """People whose look doesn't say girl or boy get what the written count leaves over ("1girl, 1boy" with one
    girl known -> the other is a boy)."""
    want = {"girl": 0, "boy": 0}
    for t in said:
        m = re.match(r"^(\d+)\s*(girl|boy)s?$", t.strip(), re.I)
        if m:
            want[m.group(2).lower()] += int(m.group(1))
    out = list(genders)
    for i, g in enumerate(out):
        if not g:
            for k in ("girl", "boy"):
                if want[k] > out.count(k):
                    out[i] = k
                    break
    return out


def count_tags(genders: list[str]) -> str:
    """Danbooru people-count tags for a list of genders: ["girl", "boy"] -> "1girl, 1boy"."""
    parts = []
    for g, word in (("girl", "girl"), ("boy", "boy"), ("", "other")):
        n = genders.count(g)
        if n:
            parts.append(f"{n}{word}" + ("s" if n > 1 else ""))
    return ", ".join(parts)


PORTRAIT_TAGS = {"standing", "sitting", "bedroom", "indoors", "outdoors", "soft lighting", "simple background",
                 "white background", "looking at viewer", "portrait", "upper body", "full body", "cowboy shot", "solo"}


def _norm_tag(t: str) -> str:
    """A tag without weights or brackets, for comparing ("(red scarf:1.1)" == "red scarf")."""
    return re.sub(r"\s+", " ", re.sub(r"[()\\]|:[\d.]+", "", t)).strip().lower()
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
            loras.append({"file": lm["files"][0], "strength": float(item.get("strength", 0.8)), "name": lm["name"],
                          "id": lm["id"]})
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
        control_file = ""
        if p.get("pose") and family == "sdxl" and not p.get("init_image"):  # the optional pose guide (ControlNet)
            key = pose_helper(model)
            helper = find_helper(key)
            if not helper:
                h_info = families.HELPERS[key]
                raise ImageError(f"The pose guide needs one download first: {h_info['label']} (about "
                                 f"{h_info['size_mb'] / 1024:.1f} GB). Or turn the pose guide off.", "missing_helpers",
                                 {"helpers": [key], "family": family})
            control_file = helper["files"][0]
            lora_bytes += helper["size_bytes"]  # it sits in VRAM next to the model, so the fit check counts it
        est = families.estimate_mb(family, model["size_bytes"], te_bytes, lora_bytes, w, h, batch)
        return {"model": model, "family": family, "loras": loras, "te_files": te_files, "vae_file": vae_file,
                "width": w, "height": h, "batch": batch, "defaults": d, "control_file": control_file, **est}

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
                logging.exception("Picture job %s failed", jid)  # the full trace goes to Burrow's log
                job.update(state="error", status="Failed", error=f"Making the picture failed: {e}", code="failed",
                           details={"where": _where(e)})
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
        if plan.get("control_file"):
            swapper.last_image_files.append(config.kind_dir("controlnet") / plan["control_file"])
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
        prompt, negative, regions, loras = self._prompts(p, plan, model)
        job["left_out_loras"] = p.pop("_left_out_loras", [])
        job["auto_negative"] = p.pop("_auto_negative", [])
        temp: list[str] = []  # pose and mask pictures made for this job, removed when it ends
        try:
            regions, masks, control, front = self._layout(p, plan, regions, temp)
        except Exception as e:  # noqa: BLE001 - a pose that can't be used: draw without it rather than not at all
            job["pose_error"] = str(e)[:300]
            masks, control, front = [], None, -1
            regions = [{k: v for k, v in r.items() if k != "mask_image"} for r in regions]
        try:
            await self._draw(job, p, plan, model, label, seed, init_image, prompt, negative, regions, loras, masks,
                             control, front)
        finally:
            for name in temp:
                (config.COMFY_WORK_DIR / "input" / name).unlink(missing_ok=True)

    async def _draw(self, job: dict[str, Any], p: dict[str, Any], plan: dict[str, Any], model: dict[str, Any],
                    label: str, seed: int, init_image: str | None, prompt: str, negative: str,
                    regions: list[dict[str, Any]], loras: list[dict[str, Any]], masks: list[Any], control: Any,
                    front: int) -> None:
        d = plan["defaults"]
        settings = {
            "family": plan["family"], "variant": (model.get("meta") or {}).get("variant", ""),
            "loader": "checkpoint" if model["kind"] == "checkpoint" else "split",
            "model_file": model["files"][0], "text_encoders": plan["te_files"], "vae_file": plan["vae_file"],
            "loras": loras, "prompt": prompt, "negative": negative, "regions": regions,
            "width": plan["width"], "height": plan["height"], "batch": plan["batch"], "seed": seed,
            "steps": int(p.get("steps") or d["steps"]), "cfg": float(p.get("cfg") if p.get("cfg") is not None else d["cfg"]),
            "sampler": p.get("sampler") or d["sampler"], "scheduler": p.get("scheduler") or d["scheduler"],
            "clip_skip": int(p.get("clip_skip") or d.get("clip_skip") or 1),
            "guidance": float(p.get("guidance") or d.get("guidance") or 3.5),
            "shift": float(p.get("shift") or d.get("shift") or 3.0),
            "init_image": init_image, "denoise": float(p.get("denoise") or 0.6),
            "mask_image": p.get("mask_image") if init_image else None, "mask_grow": int(p.get("mask_grow") or 8),
            "prefix": f"burrow/{job['id']}", "control": control,
            "layout_masks": any(r.get("mask_image") for r in regions),
        }
        workflow = families.build_workflow(settings)
        flat: dict[str, Any] | None = None
        if regions or control:  # if the engine refuses the split drawing, draw it the plain way rather than not at all
            f_prompt, f_negative, _, _ = self._prompts(p, plan, model, split=False)
            flat = {**settings, "prompt": f_prompt, "negative": f_negative, "regions": [], "loras": plan["loras"],
                    "control": None}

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

        try:
            outputs = await comfy.manager.run(workflow, progress, lambda: job["id"] in self._cancel)
        except comfy.ComfyError as e:
            said = str(e).lower()
            if flat is None or self._cancelled(job) or "memory" in said or "minutes" in said or "stopped" in said:
                raise  # out of memory, a crash or a stuck picture: drawing it again the other way won't help
            job["regions_error"] = str(e)[:300]
            settings = flat
            masks, front = [], -1
            outputs = await comfy.manager.run(families.build_workflow(settings), progress,
                                              lambda: job["id"] in self._cancel)
        if self._cancelled(job) and not outputs:
            return
        # Everyone there? With two or three people, count the bodies that were really drawn (on the CPU). If someone
        # is missing or cut off, draw again with a new seed and keep the first picture with everybody in it.
        want = len(settings.get("regions") or [])
        if (want >= 2 and plan["batch"] == 1 and int(p.get("seed", -1)) < 0 and outputs
                and db.get_setting("retry_people", False)):
            if not pose.have_model():
                pose.fetch_in_background()
            else:
                best, best_n, best_seed = outputs, await self._count_people(outputs, want), seed
                tries = 1
                while best_n < want and tries <= PEOPLE_RETRIES and not self._cancelled(job):
                    tries += 1
                    seed += 7919
                    job.update(step=0, status=f"Someone is missing from the picture. Drawing again (try {tries} of "
                                              f"{PEOPLE_RETRIES + 1})…")
                    try:
                        again = await comfy.manager.run(families.build_workflow(
                            {**settings, "seed": seed, "prefix": f"burrow/{job['id']}-try{tries}"}), progress,
                                                        lambda: job["id"] in self._cancel)
                    except comfy.ComfyError:
                        break
                    n_again = await self._count_people(again, want) if again else -1
                    worse = again if n_again <= best_n else best
                    if n_again > best_n:
                        best, best_n, best_seed = again, n_again, seed
                    for o in worse or []:
                        (config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]).unlink(missing_ok=True)
                outputs, seed = best, best_seed
                settings = {**settings, "seed": seed}
                job.update(people_tries=tries, people_found=best_n)
                if self._cancelled(job) and not outputs:
                    return
        job["status"] = "Saving…"
        saved = []
        self._learn_speed(job)
        self.last_model_id = model["id"]
        record = {k: v for k, v in settings.items()
                  if k not in ("prefix", "text_encoders", "model_file", "vae_file", "regions", "control")}
        record.update(model_id=model["id"], model_name=label, user_prompt=p.get("prompt", ""),
                      user_negative=p.get("negative", ""), style=p.get("style") or "",
                      character_ids=p.get("character_ids") or [], people=p.get("people", ""),
                      tamer=bool(p.get("tamer")), layout=p.get("layout") or "", auto_negative=job.get("auto_negative", []),
                      pose=(p.get("pose") or {}).get("preset") or ("picture" if p.get("pose") else "")
                      if settings.get("control") else "",
                      people_split=[r["name"] for r in settings.get("regions") or []], loras=[
            {"id": item.get("id"), "name": lo["name"], "strength": lo["strength"]}
            for item, lo in zip([i for i in (p.get("loras") or []) if i.get("enabled", True)], plan["loras"])])
        fix_faces = not init_image and bool(p.get("face_fix", db.get_setting("face_fix", True)))
        fix_people = (not init_image and len(settings.get("regions") or []) >= 2
                      and bool(p.get("fix_people") if p.get("fix_people") is not None
                               else db.get_setting("fix_people", False)))
        for i, o in enumerate(outputs):
            src = config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]
            if not src.exists():
                continue
            extra: dict[str, Any] = {}
            first_src = src
            bodies = await self._fix_people(job, settings, src, i, masks, front) \
                if fix_people and not self._cancelled(job) else None
            if bodies:
                src = bodies[0]
                extra["people_fixed"] = bodies[1]
            better = await self._touch_up(job, settings, src, i, masks) \
                if fix_faces and not self._cancelled(job) else None
            if better:
                if src != first_src:
                    src.unlink(missing_ok=True)  # the in-between step isn't kept, only the first and last drawing
                src = better[0]
                extra["faces_fixed"] = better[1]
            if src != first_src:  # keep the first drawing too (hidden from the gallery), to compare or undo
                first = self._keep(first_src, plan, settings["prompt"], {**record, "batch_index": i, "superseded": True})
                extra["before_touchup"] = first["id"]
            saved.append(self._keep(src, plan, settings["prompt"], {**record, "batch_index": i, **extra}))
        job.update(state="done", status="Done", images=saved, seed=seed)
        self.previews.pop(job["id"], None)

    async def _count_people(self, outputs: list[dict[str, Any]], want: int) -> int:
        """How many people (with a head in the picture) the first drawn picture shows; `want` if it can't tell."""
        try:
            o = outputs[0]
            data = (config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]).read_bytes()
            found, _, _ = await asyncio.to_thread(pose.detect, data, want + 3)
            return sum(1 for f in found if sum(1 for pt in f if pt) >= 5 and any(f[i] for i in (0, 14, 15, 16, 17)))
        except Exception:  # noqa: BLE001 - never lose a picture over the check
            return want

    # ---------- where each person goes ----------

    def _layout(self, p: dict[str, Any], plan: dict[str, Any], regions: list[dict[str, Any]],
                temp: list[str]) -> tuple[list[dict[str, Any]], list[Any], dict[str, Any] | None, int]:
        """(regions, a body mask per person, pose guide or None, which person is in front or -1).

        Side by side (the usual): each person keeps their strip of the picture. With a pose guide, each person's part
        is their stick figure's body shape instead. "One in front, one behind": the front person gets the middle
        from the chest down and is drawn over the one behind."""
        w, h = plan["width"], plan["height"]
        n = len(regions)
        people: list[pose.Person] | None = None
        preset_layout = ""
        control = None
        want = p.get("pose") or {}
        if plan.get("control_file") and want:
            if want.get("preset") in pose.PRESETS:
                people = pose.preset(want["preset"], w, h)
                preset_layout = pose.PRESETS[want["preset"]]["layout"]
            elif want.get("people"):
                people = pose.from_shares(want["people"], float(want.get("aspect") or 1), w, h)
            if people:
                name = save_upload(pose.draw(people, w, h), "png")
                temp.append(name)
                control = {"file": plan["control_file"], "image": name,
                           "strength": max(0.2, min(float(p.get("pose_strength") or POSE_STRENGTH), 1.5))}
        layout = str(p.get("layout") or "")
        if preset_layout == "front_back" and layout not in ("front0", "front1"):
            layout = "front0"
        front = int(layout[-1]) if n == 2 and layout in ("front0", "front1") else -1
        if not regions:
            return regions, [], control, -1
        masks: list[Any] = []
        if people and len(people) == n:
            if front >= 0:  # a ready-made pose lists the front person first; a read one: the biggest is in front
                big = 0 if want.get("preset") else max(range(n), key=lambda i: pose._size(people[i]))
                order = [big, 1 - big] if front == 0 else [1 - big, big]
            else:
                order = pose.left_to_right(people)
            masks = pose.silhouettes([people[i] for i in order], w, h, front)
        elif front >= 0:
            masks = pose.front_back_masks(w, h, front)
        if masks:
            out = []
            for r, m in zip(regions, masks):
                name = save_upload(pose.mask_png(m), "png")
                temp.append(name)
                out.append({**r, "mask_image": name})
            return out, masks, control, front
        return regions, pose.rect_masks([(int(r["x"]), 0, int(r["w"]), h) for r in regions], w, h), control, -1

    async def _fix_people(self, job: dict[str, Any], settings: dict[str, Any], src: Path, n: int, masks: list[Any],
                          front: int) -> tuple[Path, int] | None:
        """"Fix each person": after the whole picture is drawn, repaint each person's body on its own with only their
        look, words and trained LoRA (one after the other, the person in front last). Bodies are found in the
        finished picture on the CPU when the pose reader is there; otherwise each person's planned part is used.
        Returns (new file, people redrawn), or None to keep the picture. Never raises."""
        regions = settings.get("regions") or []
        if len(regions) < 2 or len(masks) != len(regions):
            return None
        names: list[str] = []
        try:
            import cv2
            import numpy as np
            data = src.read_bytes()
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return None
            H, W = img.shape[:2]
            wanted = [cv2.resize(m, (W, H)) if m.shape[:2] != (H, W) else m for m in masks]
            bodies = None
            if pose.have_model():
                try:
                    found, _, _ = await asyncio.to_thread(pose.detect, data, len(regions) + 3)
                    found = [f for f in found if sum(1 for pt in f if pt) >= 5]
                    pick = pose.match(pose.silhouettes(found, W, H), wanted) if found else None
                    if pick:
                        bodies = pose.silhouettes([found[j] for j in pick], W, H, front)
                        job["bodies_found"] = len(found)
                except Exception as e:  # noqa: BLE001 - the planned parts work too
                    job["pose_error"] = str(e)[:300]
            else:
                pose.fetch_in_background()
            bodies = bodies or wanted
            order = [i for i in range(len(regions)) if i != front] + ([front] if front >= 0 else [])
            long_side = 512 if settings["family"] == "sd15" else 1024
            fixes = []
            for i in order:
                m = bodies[i]
                ys, xs = np.where(m > 0.25)
                if len(xs) < 64:
                    continue
                px, py = int(W * 0.04), int(H * 0.04)
                x0, y0 = max(0, int(xs.min()) - px) // 8 * 8, max(0, int(ys.min()) - py) // 8 * 8
                x1, y1 = min(W, int(xs.max()) + px), min(H, int(ys.max()) + py)
                bw, bh = max(8, (x1 - x0) // 8 * 8), max(8, (y1 - y0) // 8 * 8)
                name = save_upload(pose.mask_png(m[y0:y0 + bh, x0:x0 + bw]), "png")
                names.append(name)
                scale = long_side / max(bw, bh)
                fixes.append({"x": x0, "y": y0, "w": bw, "h": bh, "mask_image": name, "region": i,
                              "draw_w": max(256, round(bw * scale / 64) * 64),
                              "draw_h": max(256, round(bh * scale / 64) * 64)})
            if not fixes:
                return None
            base = f"burrow_{uuid.uuid4().hex[:16]}{src.suffix or '.png'}"
            shutil.copy(src, config.COMFY_WORK_DIR / "input" / base)
            names.append(base)
            what = f"{len(fixes)} people"
            job["status"] = f"Fixing each person ({what})…"
            workflow = families.build_workflow({
                **settings, "init_image": base, "person_fixes": fixes, "denoise": families.FIX_DENOISE, "batch": 1,
                "control": None, "prefix": f"burrow/{job['id']}-people{n}"})

            def progress(ev: dict[str, Any]) -> None:
                if ev.get("steps"):
                    job["status"] = f"Fixing each person ({what})… step {ev['step']} of {ev['steps']}"

            outs = await comfy.manager.run(workflow, progress, lambda: job["id"] in self._cancel)
            if not outs or job["id"] in self._cancel:
                return None
            new = config.COMFY_WORK_DIR / "output" / (outs[0].get("subfolder") or "") / outs[0]["filename"]
            return (new, len(fixes)) if new.exists() else None
        except Exception as e:  # noqa: BLE001 - fixing must never cost you the picture
            job["fix_people_error"] = str(e)[:300]
            return None
        finally:
            for name in names:
                (config.COMFY_WORK_DIR / "input" / name).unlink(missing_ok=True)

    # ---------- prompts ----------

    def _people(self, p: dict[str, Any], model_id: str) -> list[dict[str, Any]]:
        """Everyone pictured, in order (left to right): [{name, look, extra, lora_ids, trigger, dropped}].
        From the chat's per-person parts (p["regions"]), else from two or three picked characters."""
        from . import training  # late import: training uses this module
        regs = p.get("regions") or []
        if not regs and len(p.get("character_ids") or []) >= 2:
            regs = [{"character_id": c} for c in p["character_ids"]]
        out = []
        for r in regs[:MAX_PEOPLE]:
            extra = str(r.get("extra") or "").strip().strip(",")
            # clothes asked for in the chat's line for this person (or, for picked characters, in the whole prompt)
            context = extra if p.get("regions") else p.get("prompt", "")
            ch = db.get_character(r.get("character_id") or "") if r.get("character_id") else None
            if r.get("character_id") and not ch and not str(r.get("look") or "").strip():
                continue  # a character that was deleted (the Images page may still have them picked)
            person = {"name": (ch or {}).get("name") or str(r.get("name") or ""), "extra": extra, "lora_ids": set(),
                      "trigger": "", "dropped": []}
            if ch and (ch.get("look") or "").strip():
                own = training.trained_lora(ch, model_id)
                look = training.look_for(ch["look"], context)
                if look != ch["look"]:
                    person["dropped"] = [t for t in training.split_look(ch["look"])[1].split(",") if t.strip()]
                if own:
                    person["lora_ids"].add(own["id"])
                    person["trigger"] = own["trigger"]
                person["lora_ids"] |= {lo.get("id") for lo in (ch.get("look_recipe") or {}).get("loras") or []
                                       if lo.get("id")}
            else:
                look = str(r.get("look") or "").strip().strip(",")
                trimmed = training.look_for(look, context) if look else look
                if trimmed != look:
                    person["dropped"] = [t for t in training.split_look(look)[1].split(",") if t.strip()]
                look = trimmed
            # where and how they stood in their portrait ("standing, bedroom") isn't part of the person: in a
            # scene with others it fights the scene's own place and pose
            person["look"] = ", ".join(t.strip() for t in look.split(",")
                                       if t.strip() and _norm_tag(t) not in PORTRAIT_TAGS)
            out.append(person)
        return out

    def _prompts(self, p: dict[str, Any], plan: dict[str, Any], model: dict[str, Any],
                 split: bool = True) -> tuple[str, str, list[dict[str, Any]], list[dict[str, Any]]]:
        """(prompt, negative, regions, shared LoRAs) for a job. With two or three people on an SDXL / SD 1.5 model
        each person gets their own part of the picture (see families.region_spans) with only their own look,
        words and trained LoRA; the shared prompt keeps just the scene."""
        from . import training  # late import: training uses this module
        family = plan["family"]
        tagged = family in ("sdxl", "sd15")
        user_prompt, user_negative = p.get("prompt", ""), p.get("negative", "")
        # the "Burrow adds words" switch: off means only your words and your characters' looks (and the adults-only
        # safety words, which are always there), so you can see what the added words do
        adds = bool(p.get("add_words") if p.get("add_words") is not None else db.get_setting("add_words", True))
        preset = pose.PRESETS.get((p.get("pose") or {}).get("preset") or "") if plan.get("control_file") else None
        if preset and tagged and adds:  # a ready-made pose also says what it is ("hug"), or the bodies only stand close
            have = {_norm_tag(t) for t in user_prompt.split(",")}
            more = [t.strip() for t in preset["tags"].split(",") if t.strip() not in have]
            user_prompt = ", ".join(x for x in (user_prompt.strip().strip(","), *more) if x)
        lora_ids = {lo.get("id") for lo in p.get("loras") or [] if lo.get("enabled", True)}
        people = self._people(p, model["id"]) if (p.get("regions") or len(p.get("character_ids") or []) >= 2) else []
        weight = float(p.get("look_weight") or 1.0)
        can_split = (split and tagged and not p.get("init_image") and 2 <= len(people) <= MAX_PEOPLE
                     and db.get_setting("split_people", True) is not False)

        if can_split:
            # a LoRA that belongs to exactly one person is drawn only in their part; anything else stays shared
            owners: dict[str, int] = {}
            for person in people:
                for lid in person["lora_ids"] & lora_ids:
                    owners[lid] = owners.get(lid, 0) + 1
            # another character's trained look, ticked under LoRAs but not in this picture, would pull every person
            # towards that one character (it was trained on pictures of them alone): it's left out
            others = {(c.get("trained") or {}).get("lora_id") for c in db.list_characters()} - {None, ""}
            others -= {lid for person in people for lid in person["lora_ids"]}
            shared = [lo for lo in plan["loras"] if owners.get(lo.get("id"), 0) != 1 and lo.get("id") not in others]
            left_out = [lo["name"] for lo in plan["loras"] if lo.get("id") in others]
            looks_tags = {_norm_tag(t) for person in people for t in person["look"].split(",") if t.strip()}
            # names ("yuna, em") mean nothing to the image model and can pull in someone else: each person is drawn
            # from their look instead
            looks_tags |= {_norm_tag(n) for person in people for n in (person["name"], (person["name"].split() or [""])[0])
                           if n.strip()}
            written = split_counts(", ".join(x for x in (p.get("people", ""), user_prompt) if x.strip()))
            scene = ", ".join(t.strip() for t in written.split(",")
                              if t.strip() and _norm_tag(t) not in looks_tags)  # each look goes in its own part only
            scene_no_count = ", ".join(t.strip() for t in scene.split(",") if t.strip() and not COUNT_RE.match(t.strip()))
            # the people count comes from who is really in it ("1girl, 1boy"), not a guess: a made-up count like
            # "2people" means nothing to the image model, and it fills the gap with extra strangers
            said = list(dict.fromkeys(t.strip().lower() for t in scene.split(",")
                                      if t.strip() and COUNT_RE.match(t.strip())))
            genders = fill_genders([gender_of(person["look"]) for person in people], said)
            soft = any(g == "boy" and soft_boy(person["look"]) for g, person in zip(genders, people))
            if adds:
                scene = ", ".join(x for x in (count_tags(genders), "otoko no ko" if soft else "", scene_no_count) if x)
            prompt, negative = families.compose_prompt(p.get("style"), scene, user_negative, [], "",
                                                       bool(p.get("tamer")), quality=adds)
            close = bool(CLOSE_RE.search(f"{scene} {' '.join(person['extra'] for person in people)}"))
            spans = families.region_spans(len(people), plan["width"], close)
            regions = []
            for person, gender, (x, w) in zip(people, genders, spans):
                mine = [lo for lo in plan["loras"] if owners.get(lo.get("id"), 0) == 1 and lo.get("id") in person["lora_ids"]]
                look = person["look"]
                if person["trigger"] and any(lo.get("id") for lo in mine):
                    look = training.with_trigger(look, person["trigger"])
                extra = person["extra"]
                if extra:  # asked-for clothes in their own words win over their usual outfit
                    extra, _ = known.change_wins(extra, person["dropped"], bool(known.in_tags(look)))
                # one person in this part ("1girl"), so a "having sex" scene doesn't draw a whole couple in each half
                text, _ = families.compose_prompt(p.get("style"), ", ".join(x for x in (extra, scene_no_count) if x),
                                                  "", [look] if look else [], ", ".join(
                                                      x for x in (count_tags([gender]) if gender else "",
                                                                  "otoko no ko" if gender == "boy" and soft_boy(look)
                                                                  else "") if x) if adds else "",
                                                  False, weight, quality=adds)
                regions.append({"name": person["name"], "prompt": known.escape(text), "x": x, "w": w,
                                "loras": [{"file": lo["file"], "strength": round(lo["strength"] * GROUP_LORA_SCALE, 3)}
                                          for lo in mine]})
            if adds:
                negative = self._auto_negative(p, negative, genders, False, soft)
            p["_left_out_loras"] = left_out
            return known.escape(prompt), negative, regions, shared

        # one person (or a model that reads sentences): everything in one prompt, as before
        looks: list[str] = []
        dropped: list[str] = [t for t in (p.get("outfit_was") or "").split(",") if t.strip()]  # chat-made people
        if people:
            extras = []
            for person in people:
                if person["look"]:
                    looks.append(training.with_trigger(person["look"], person["trigger"])
                                 if person["trigger"] and person["lora_ids"] & lora_ids else person["look"])
                dropped += person["dropped"]
                if person["extra"]:
                    extras.append(person["extra"])
            user_prompt = ", ".join(x for x in (user_prompt.strip().strip(","), *extras) if x)
        else:
            for cid in p.get("character_ids") or []:
                ch = db.get_character(cid)
                if ch and (ch.get("look") or "").strip():
                    own = training.trained_lora(ch, model["id"])
                    # other clothes (or none) asked for: draw the person without their usual outfit, so they don't fight
                    look = training.look_for(ch["look"], p.get("prompt", ""))
                    if look != ch["look"]:
                        dropped += [t for t in training.split_look(ch["look"])[1].split(",") if t.strip()]
                    # a trained look is called up by its trigger word, next to the appearance tags it was trained with
                    looks.append(training.with_trigger(look, own["trigger"]) if own and own["id"] in lora_ids else look)
        count = p.get("people", "")
        if tagged:  # one prompt for everyone (four or more people, or the split is off): still a count the model knows
            user_prompt, count = split_counts(user_prompt), split_counts(count)
            tags_ = [t.strip() for t in user_prompt.split(",") if t.strip()]
            bad = [t for t in tags_ if COUNT_RE.match(t) and not VALID_COUNT_RE.match(t)]
            count = ", ".join(t.strip() for t in count.split(",") if t.strip() and (
                not COUNT_RE.match(t.strip()) or VALID_COUNT_RE.match(t.strip())))
            if bad:
                user_prompt = ", ".join(t for t in tags_ if t not in bad)
            if adds and len(looks) >= 2 and not count and not any(VALID_COUNT_RE.match(t) for t in tags_):
                count = count_tags([gender_of(lk) for lk in looks])
        if adds and tagged and len(looks) == 1 and not count and not any(
                COUNT_RE.match(t.strip()) for t in user_prompt.split(",") if t.strip()):
            # one person and no people count: say so ("1girl, solo"), or the model may add strangers,
            # especially in uncensored pictures. Not "solo" when the picture has someone else in it.
            g = gender_of(looks[0])
            mine = count_tags([g]) + (", otoko no ko" if g == "boy" and soft_boy(looks[0]) else "")
            count = mine if PARTNER_RE.search(user_prompt) else f"{mine}, solo"
        if tagged:
            # asked for other clothes (or none): they win over the usual outfit of a saved or known character
            has_known = bool(known.in_tags(user_prompt) or any(known.in_tags(lk) for lk in looks))
            user_prompt, avoid = known.change_wins(user_prompt, dropped, has_known)
            have = {t.strip().lower() for t in user_negative.split(",")}
            avoid = [a for a in avoid if a.lower() not in have] if adds else []
            if avoid:
                user_negative = ", ".join([user_negative.strip().strip(","), *avoid]).strip(", ")
        if tagged and adds:  # who's in it, for the automatic "things to avoid"
            said = [t.strip().lower() for t in split_counts(f"{count}, {user_prompt}").split(",") if t.strip()]
            if looks:
                genders = fill_genders([gender_of(lk) for lk in looks], said)
            else:
                genders = []
                for t in said:
                    m = re.match(r"^(\d)\s*(girl|boy)s?$", t)
                    if m:
                        genders += [m.group(2)] * int(m.group(1))
            user_negative = self._auto_negative(p, user_negative, genders, bool(PARTNER_RE.search(user_prompt)),
                                                any(g == "boy" and soft_boy(lk) for g, lk in zip(genders, looks)))
        prompt, negative = families.compose_prompt(p.get("style"), user_prompt, user_negative, looks,
                                                   count, bool(p.get("tamer")), weight, quality=adds)
        if tagged:  # "albedo (overlord)" keeps its brackets instead of becoming a weight
            prompt = known.escape(prompt)
        return prompt, negative, [], plan["loras"]

    @staticmethod
    def _auto_negative(p: dict[str, Any], negative: str, genders: list[str], partner: bool, soft: bool = False) -> str:
        """Add the automatic "things to avoid" for who's in the picture (Settings > Pictures in chat can switch it
        off). The added words are remembered with the picture (auto_negative)."""
        if not db.get_setting("auto_negative", True):
            return negative
        have = {t.strip().lower() for t in negative.split(",")}
        # never avoid something the description asks for ("pov" stays out of the list when you wrote pov)
        asked = {_norm_tag(t) for t in ", ".join([p.get("prompt", ""), *(str(r.get("extra") or "") for r in
                                                                         p.get("regions") or [])]).split(",")}
        more = [t for t in auto_negative(genders, partner, soft) if t not in have and t not in asked]
        p["_auto_negative"] = more
        return ", ".join([*more, negative.strip().strip(",")] if negative.strip() else more)

    def _keep(self, src: Path, plan: dict[str, Any], prompt: str, record: dict[str, Any]) -> dict[str, Any]:
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{src.suffix or '.png'}"
        dest = config.GALLERY_DIR / name
        shutil.move(str(src), dest)
        w, h = png_size(dest)
        return db.add_image(name, w or plan["width"], h or plan["height"], prompt, record)

    async def _touch_up(self, job: dict[str, Any], settings: dict[str, Any], src: Path, n: int,
                        masks: list[Any] | None = None) -> tuple[Path, int] | None:
        """Face touch-up: find faces that came out small and redraw each one at full size with the same model, then
        blend it back. Returns (new file, faces redrawn), or None to keep the picture as it is. Never raises: if
        anything goes wrong the first drawing simply stays."""
        try:
            regions = settings.get("regions") or []
            if regions:  # two or three people: every face that isn't a close-up, each redrawn as its own person
                boxes = await asyncio.to_thread(faces.touch_up_boxes, src, None, faces.GROUP_SMALL, len(regions) + 1)
            else:
                boxes = await asyncio.to_thread(faces.touch_up_boxes, src)
            if not boxes:
                return None
            if regions and masks and len(masks) == len(regions) and settings.get("layout_masks"):
                owners = await asyncio.to_thread(owners_by_mask, boxes, masks, src)
            else:
                owners = face_owners(boxes, int(settings["width"]), len(regions)) if regions else []
            name = f"burrow_{uuid.uuid4().hex[:16]}{src.suffix or '.png'}"
            shutil.copy(src, config.COMFY_WORK_DIR / "input" / name)
            what = "the face" if len(boxes) == 1 else f"{len(boxes)} faces"
            job["status"] = f"Touching up {what}…"
            tags = "detailed face, detailed eyes, sharp focus"
            workflow = families.build_workflow({
                **settings, "init_image": name, "detail_boxes": boxes, "denoise": 0.4, "batch": 1,
                "detail_size": 512 if settings["family"] == "sd15" else 1024,
                "prompt": f"{tags}, {settings['prompt']}" if settings["prompt"] else tags,
                "regions": [{**r, "prompt": f"{tags}, {r['prompt']}"} for r in regions], "detail_regions": owners,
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


GROUP_LORA_SCALE = 1.0  # a trained look keeps its full strength in its own part (0.85 lost the likeness, v0.7.20)
# with two or three people (a setting): not one person, not melted together, and nobody cut off by the picture's edge
GROUP_NEGATIVE = ["solo", "fused bodies", "merged bodies", "extra limbs", "out of frame", "head out of frame",
                  "pov", "cropped"]
MALE_NEGATIVE = ["1boy", "male focus", "faceless male", "muscular male"]  # nobody in it is a man
AUTO_NEGATIVE_ABOUT = ("Two or three people: solo, fused bodies, merged bodies, extra limbs, out of frame, head out of frame, pov, "
                       "cropped (never a word you asked for). "
                       "Fewer than two girls or boys: multiple girls / multiple boys. "
                       "No man in it (and nobody else asked for): 1boy, male focus, faceless male, muscular male. "
                       "One girly boy: bara, muscular male, faceless male.")


def auto_negative(genders: list[str], partner: bool, soft: bool = False) -> list[str]:
    """Words for "things to avoid" from who's in the picture: ["girl", "boy"] -> no fused bodies, no third person.
    Image models trained on lots of one-person and couple pictures add strangers or melt two people together
    unless told not to. partner: one person drawn with someone unnamed (then a second person is wanted)."""
    n, girls, boys = len(genders), genders.count("girl"), genders.count("boy")
    if not n or (n == 1 and partner):
        return []
    out = list(GROUP_NEGATIVE) if n >= 2 else []
    if girls < 2:
        out.append("multiple girls")
    if boys < 2:
        out.append("multiple boys")
    if boys == 0 and "" not in genders:
        out += MALE_NEGATIVE
    elif soft:  # a girly boy: keep a big masculine man from showing up instead of (or next to) him
        out += ["bara", "muscular male", "faceless male"]
    return out
PEOPLE_RETRIES = 2  # extra tries when someone is missing from a two- or three-person picture
POSE_STRENGTH = 0.8  # how firmly the pose guide holds the bodies in place


def pose_helper(model: dict[str, Any]) -> str:
    """Which pose guide fits a model: the NoobAI one for Illustrious / NoobAI models (JANKU too), else plain SDXL."""
    meta = model.get("meta") or {}
    words = f"{meta.get('base_model', '')} {model.get('name', '')}".lower()
    return "openpose_noob" if any(w in words for w in ("illustrious", "noob", "janku")) else "openpose_sdxl"


def owners_by_mask(boxes: list[list[int]], masks: list[Any], src: Path) -> list[int]:
    """Whose face each square is when people have body-shaped parts (a pose, or one in front of the other): the
    person whose part covers most of the square."""
    import cv2
    import numpy as np
    img = cv2.imread(str(src), cv2.IMREAD_GRAYSCALE)
    H, W = img.shape[:2] if img is not None else masks[0].shape[:2]
    ms = [cv2.resize(m, (W, H)) if m.shape[:2] != (H, W) else m for m in masks]
    out = []
    for x, y, bw, bh in boxes:
        cover = [float(np.asarray(m[max(0, y):y + bh, max(0, x):x + bw]).sum()) for m in ms]
        out.append(int(np.argmax(cover)) if max(cover) > 0 else -1)
    return out


def face_owners(boxes: list[list[int]], width: int, n: int) -> list[int]:
    """Whose face each square is (the index of their part of the picture, left to right). When there are exactly as
    many faces as people, they're matched in left-to-right order (someone may lean over the middle); otherwise each
    face goes to the part its middle is in."""
    if not n:
        return [-1] * len(boxes)
    if len(boxes) == n:
        order = sorted(range(n), key=lambda i: boxes[i][0] + boxes[i][2] / 2)
        out = [0] * n
        for who, i in enumerate(order):
            out[i] = who
        return out
    return [families.region_of(b[0] + b[2] / 2, width, n) for b in boxes]


def _where(e: BaseException) -> str:
    """The last few lines of Burrow's own code an error went through ("images.py:507 in _prompts"), so a problem
    report says where it happened."""
    frames = [f for f in traceback.extract_tb(e.__traceback__) if "/burrow/" in f.filename.replace("\\", "/")]
    return " <- ".join(f"{Path(f.filename).name}:{f.lineno} in {f.name}" for f in reversed(frames[-3:]))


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
