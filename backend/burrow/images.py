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
from itertools import permutations
from pathlib import Path
from collections.abc import Callable
from typing import Any

from . import autolog, comfy, config, db, faces, families, hold, known, lettering, lineage, pose
from . import selfheal, speedup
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
    # v0.53.0: an SDXL-type file (some Pony and Illustrious ones) without its own VAE needs the SDXL VAE, not Flux's
    need = fam["helpers"] if model["kind"] == "diffusion_model" else (["sdxl_vae"] if family == "sdxl" else ["ae"])
    return [k for k in need if not find_helper(k)]


MAX_PASSED = 3  # v0.57.0: a queued job is moved behind same-model jobs at most this many times


class ImageJobs:
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.previews: dict[str, bytes] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._cancel: set[str] = set()
        self.last_model_id = ""  # the image model the engine used last (switching models adds loading time)
        self.listeners: list[Any] = []  # called with each job when it ends (pictures.py links chat pictures)
        self._trackers: dict[str, Any] = {}  # v0.92.0 memory samplers of running jobs (memfit)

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
        lora_notes: list[str] = []
        for item in p.get("loras") or []:
            if not item.get("enabled", True):
                continue
            lm = db.get_model(item.get("id") or "")
            if not lm or lm["kind"] != "lora":
                raise ImageError("One of the LoRAs isn't installed any more.", "missing_lora")
            # v0.51: a LoRA from another family tree (a Flux LoRA on an SDXL model) is left out with a note, and one
            # that only works weakly here (an Illustrious LoRA on a Pony model) gets a note
            level = lineage.fit(lm, model)
            msg = lineage.note(lm, model, level)
            if msg and msg not in lora_notes:
                lora_notes.append(msg)
            if level == "no":
                item["enabled"] = False
                continue
            loras.append({"file": lm["files"][0], "strength": float(item.get("strength", 0.8)), "name": lm["name"],
                          "id": lm["id"]})
            lora_bytes += lm["size_bytes"]

        te_files: list[str] = []
        te_bytes = 0
        vae_file = None
        if model["kind"] == "diffusion_model":
            from . import lighthelper  # v0.98.0 the lighter text reader once it passed its test
            for key in families.FAMILIES[family]["helpers"]:
                h = find_helper(lighthelper.pick(key, p))
                assert h is not None
                if families.HELPERS[key]["kind"] == "vae":
                    vae_file = h["files"][0]
                else:
                    te_files.append(h["files"][0])
                    te_bytes = max(te_bytes, h["size_bytes"])
        elif not meta.get("has_vae", True):
            vae_file = find_helper("sdxl_vae" if family == "sdxl" else "ae")["files"][0]  # type: ignore[index]

        d = families.defaults_for(model)
        style = families.STYLES.get(p.get("style") or "")
        if style and family in style["families"]:
            d.update(style["settings"])
        w = _snap(int(p.get("width") or d["width"]))
        h = _snap(int(p.get("height") or d["height"]))
        batch = max(1, min(int(p.get("batch") or 1), 8))
        tries = 0
        if batch == 1 and self.two_pass(p, family) and not quick_test(p) and extra_draws():  # two or three people: a few scenes, keep the best
            tries = batch = max(1, min(int(db.get_setting("scene_tries", SCENE_TRIES) or SCENE_TRIES), 8))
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
        group = int(p.get("group") or 0)  # v0.56.0: drawn in smaller groups when all at once didn't fit
        est = families.estimate_mb(family, model["size_bytes"], te_bytes, lora_bytes, w, h,
                                   min(batch, group) if 0 < group < batch else batch)
        return {"model": model, "family": family, "loras": loras, "te_files": te_files, "vae_file": vae_file,
                "width": w, "height": h, "batch": batch, "defaults": d, "control_file": control_file,
                "tries": tries if tries > 1 else 0, "lora_notes": lora_notes, **est}

    # ---------- queue ----------

    @config.on_loop
    def start(self, p: dict[str, Any]) -> dict[str, Any]:
        try:  # v0.49.0: a story draft written ahead gives the graphics card back at once
            from . import ahead
            ahead.cancel_all()
        except Exception:  # noqa: BLE001
            pass
        try:  # v0.47.0: your picture taste (only once you said yes to it in the Inbox)
            from . import storypilot
            p = storypilot.apply_taste(p)
        except Exception:  # noqa: BLE001
            pass
        plan = self.plan(p)
        if p.get("init_image") and not (config.COMFY_WORK_DIR / "input" / p["init_image"]).exists():
            raise ImageError("The starting picture is missing. Add it again.", "missing_init")
        if p.get("mask_image") and not (config.COMFY_WORK_DIR / "input" / p["mask_image"]).exists():
            raise ImageError("The painted area is missing. Paint it again.", "missing_mask")
        jid = uuid.uuid4().hex[:16]
        try:  # v0.44.0: learns which chats are usually followed by pictures
            from . import autopilot
            autopilot.after_picture_started()
        except Exception:  # noqa: BLE001
            pass
        job = {
            "id": jid, "state": "queued", "status": "Waiting…", "params": p, "model_name": plan["model"]["name"],
            "need_mb": plan["need_mb"], "step": 0, "steps": 0, "images": [], "error": "", "code": "",
            "details": {}, "created_at": time.time(), "has_preview": False, "batch": plan["batch"],
            "lora_notes": plan["lora_notes"],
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

    def _pick(self) -> str | None:
        """v0.57.0 job line that saves swaps: the next job to run. Pictures you asked for come before ones Burrow
        makes by itself; then a job for the model that is already loaded goes first, so the card swaps models as
        few times as possible. A job that has been passed over 3 times goes next, so nothing waits for ever."""
        waiting = sorted((j for j in self.jobs.values() if j["state"] == "queued" and j["id"] not in self._cancel),
                         key=lambda j: j["created_at"])
        if not waiting:
            return None
        mine = [j for j in waiting if not j["params"].get("background")] or waiting
        first = mine[0]
        if first.get("passed", 0) >= MAX_PASSED:
            pick = first
        else:
            pick = next((j for j in mine if j["params"].get("model_id") == self.last_model_id), first)
        for j in waiting:
            if j is not pick and j["created_at"] < pick["created_at"]:
                j["passed"] = j.get("passed", 0) + 1
        if pick is not first:
            pick["moved_up"] = True  # shown as "moved up: same model as the one loaded"
        return pick["id"]

    async def _work(self) -> None:
        while True:
            while not self._queue.empty():  # the queue only wakes the worker; _pick decides the order
                self._queue.get_nowait()
            jid = self._pick()
            if jid is None:
                break
            job = self.jobs.get(jid)
            if not job or job["state"] == "cancelled":
                continue
            try:
                try:
                    await self._run(job)
                except (ImageError, comfy.ComfyError, RuntimeError) as e:
                    # v0.43.0: out of graphics memory, or the engine stopped: restart it and try once more (smaller)
                    again = None if isinstance(e, RoomError) or jid in self._cancel else \
                        selfheal.picture_retry(job["params"], str(e))
                    if not again:
                        raise
                    job["params"], why = again
                    job.update(state="running", status="Fixing a problem and trying again…", error="", code="")
                    await comfy.manager.stop()
                    await self._run(job)
                    job["healed"] = why
                    autolog.record("heal", f"A picture {why}.")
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
                tracker = self._trackers.pop(jid, None)
                if tracker:  # v0.92.0 only a picture that really finished teaches the fit check
                    await tracker.stop(keep=job["state"] == "done")
                swapper.done()
                self._cancel.discard(jid)
                try:  # v0.58.0: each step's time, the slowest marked, and what would help
                    from . import speedwatch
                    job["timeline"] = speedwatch.picture_timeline(job)
                    if job["state"] == "done" and not job["params"].get("scratch"):
                        speedwatch.note_picture(job)
                except Exception:  # noqa: BLE001
                    pass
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
        job.setdefault("marks", {})["picked"] = time.time()  # v0.58.0: "why was that slow?"
        from . import editor, engine_jobs  # late import: editor imports this module
        waited = 0.0
        while (editor.manager.in_engine() or engine_jobs.manager.in_engine()) and waited < 900 \
                and job["id"] not in self._cancel:
            # v0.36.1: one picture job at a time in the engine, so each one's VRAM check is right
            job["status"] = "Waiting for the picture change to finish…"
            await asyncio.sleep(0.5)
            waited += 0.5
        from . import gpu  # v0.50: cool-down mode
        await gpu.cool_down(lambda m: job.update(status=m), lambda: job["id"] in self._cancel)
        job.update(state="preparing", status="Checking your graphics card…")
        plan = self.plan(p)  # again: files may have changed while it waited
        model = plan["model"]
        label = model["name"]
        swapper.last_image_files = [model_path(model)] + [config.kind_dir("text_encoder") / f for f in plan["te_files"]] + (
            [config.kind_dir("vae") / plan["vae_file"]] if plan["vae_file"] else [])
        if plan.get("control_file"):
            swapper.last_image_files.append(config.kind_dir("controlnet") / plan["control_file"])
        db.set_setting("last_image_files", [str(f) for f in swapper.last_image_files])  # v0.31.0: preloaded at start
        swapper.begin("image")
        from_ram = comfy.manager.parked and not comfy.manager.emptied
        if from_ram:
            swapper.mark_warm()
        job["marks"]["ready_to_room"] = time.time()
        from . import memfit  # v0.92.0 (batch 18, 7): what this setup really used last time, when it's known
        mkey = memfit.picture_key(plan)
        plan["need_mb"], plan["min_mb"], job["need_from"] = memfit.adjust(mkey, plan["need_mb"], plan["min_mb"])
        job["need_mb"] = plan["need_mb"]
        room = await swapper.make_room_for_image(plan["need_mb"], plan["min_mb"], label)
        self._trackers[job["id"]] = memfit.Tracker(mkey).start()
        job["marks"]["room"] = time.time()
        job["vram_level"] = room["level"]
        if self._cancelled(job):
            return
        if comfy.manager.status()["state"] != "ready":
            msg = f"Starting the image engine ({comfy.start_hint()})…"
            job["status"] = msg
            swapper.say(msg, "image")
            await comfy.manager.ensure_started()
        job["marks"]["engine"] = time.time()
        if self._cancelled(job):
            return
        msg = f"Loading image model {label}{' from RAM' if from_ram else ''}…"
        job.update(state="running", status=msg, started_at=time.time())
        swapper.say(msg, "image")

        seed = int(p.get("seed", -1))
        if seed < 0:
            seed = random.randint(0, 2**48)
        init_image = p.get("init_image") or None
        people: list[dict[str, Any]] = []
        if self.two_pass(p, plan["family"]):
            # the way people who make AI comics do it: 1) draw the whole scene with no one's trained look in it (a
            # trained look pulls EVERY face towards that person), 2) then repaint each person on their own with only
            # their own look and trained look. `people` are those per-person parts, used only in step 2.
            _, _, people, shared = self._prompts(p, plan, model, force_split=True)
            if len(people) < 2:
                people = []
        if people:
            prompt, negative, _, _ = self._prompts(p, plan, model, split=False, scene=True)
            loras = shared
            regions: list[dict[str, Any]] = []
        else:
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
                             control, front, people)
        finally:
            for name in temp:
                (config.COMFY_WORK_DIR / "input" / name).unlink(missing_ok=True)

    async def _draw(self, job: dict[str, Any], p: dict[str, Any], plan: dict[str, Any], model: dict[str, Any],
                    label: str, seed: int, init_image: str | None, prompt: str, negative: str,
                    regions: list[dict[str, Any]], loras: list[dict[str, Any]], masks: list[Any], control: Any,
                    front: int, people: list[dict[str, Any]] | None = None) -> None:
        d = plan["defaults"]
        settings = {
            "family": plan["family"], "variant": families.variant_of(model),
            "vpred": lineage.is_vpred(model),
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
        quick = speedup.quick_draw(settings, p)  # v0.75.1 Quick draw: SDXL-type models in 8 steps
        settings.update(quick)
        quick_loras = settings["loras"][:1] if quick else []
        job["quick_draw"] = bool(quick)
        # v0.56.0: the speed-ups this PC's speed test kept for this model (or the test's own choice)
        settings.update(speedup.picture_opts(settings["model_file"], settings["steps"], p.get("speed_override")))
        workflow = families.build_workflow(settings)
        flat: dict[str, Any] | None = None
        if regions or control:  # if the engine refuses the split drawing, draw it the plain way rather than not at all
            f_prompt, f_negative, _, _ = self._prompts(p, plan, model, split=False, scene=bool(people))
            flat = {**settings, "prompt": f_prompt, "negative": f_negative, "regions": [],
                    "loras": quick_loras + list(loras if people else plan["loras"]),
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
            group = int(p.get("group") or 0)
            if 0 < group < int(settings["batch"]):
                # v0.56.0: all of them at once didn't fit the graphics card, so they're drawn a few at a time
                outputs = []
                for k in range(0, int(settings["batch"]), group):
                    if self._cancelled(job):
                        break
                    part = {**settings, "batch": min(group, int(settings["batch"]) - k), "seed": int(seed) + k * 1009}
                    outputs += await comfy.manager.run(families.build_workflow(part), progress,
                                                       lambda: job["id"] in self._cancel)
            else:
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
        if job.get("first_step_at"):
            job["drew_seconds"] = round(time.time() - job["first_step_at"], 2)
        job.setdefault("marks", {})["drawn"] = time.time()
        if p.get("scratch"):  # v0.56.0: a speed test picture: not kept, not checked, just handed back
            job.update(state="done", status="Done", images=[], seed=seed,
                       scratch=[str(config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"])
                                for o in outputs])
            return
        if outputs and not self._cancelled(job):
            # v0.75.1: faster maths can go wrong on some models and give a black picture. Then it is switched off
            # and the picture is drawn once more the normal way.
            files_out = [config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"] for o in outputs]
            if all(await asyncio.to_thread(lambda: [speedup.came_out_black(f) for f in files_out])) \
                    and speedup.note_black_picture():
                job["status"] = "That came out black with the faster maths, so it's off now. Drawing it again…"
                await comfy.manager.stop()
                await comfy.manager.ensure_started()
                outputs = await comfy.manager.run(families.build_workflow(settings), progress,
                                                  lambda: job["id"] in self._cancel)
        others: list[dict[str, Any]] = []
        if not people and len(outputs) > 1:
            # one person, several asked for: the ones that match "nude" in the description come first
            undressed = await asyncio.to_thread(_undressed_scores, outputs, p)
            outputs = [outputs[i] for i in sorted(range(len(outputs)), key=lambda i: (-undressed[i], i))]
        if not people and outputs and not init_image and not self._cancelled(job):
            outputs = await self._look_check(job, p, model, settings, outputs, progress)
            if not (job.get("look_check") or {}).get("redrawn"):
                outputs = await self._ask_check(job, p, model, settings, outputs, progress)
            outputs = await self._face_check(job, p, model, settings, outputs, progress)
            try:  # v0.47.0: drawings with broken hands or faces go last; a single one is drawn once more
                from . import storypilot
                outputs = await storypilot.best_first(self, job, p, settings, outputs, progress)
            except Exception:  # noqa: BLE001 - a check that fails never loses the picture
                pass
        if people and outputs:
            # several scenes were drawn at once: keep the one with the right number of people in it
            if not plan.get("tries") and len(outputs) > 1 and pose.have_model():
                # several asked for ("Make 4"): all are kept, the ones with everybody in them first
                counts = [await self._count_people(outputs, len(people), i) for i in range(len(outputs))]
                undressed = await asyncio.to_thread(_undressed_scores, outputs, p)
                order = sorted(range(len(outputs)), key=lambda i: (abs(counts[i] - len(people)), counts[i] < len(people),
                                                                   -undressed[i], i))
                outputs = [outputs[i] for i in order]
                job["people_counts"] = [counts[i] for i in order]
            if plan.get("tries") and len(outputs) > 1:
                job["status"] = f"Picking the best of {len(outputs)} drawings…"
                best = await self._pick_scene(job, outputs, len(people))
                others = [o for i, o in enumerate(outputs) if i != best]
                outputs = [outputs[best]]
                job["scene_picked"] = best
            settings = {**settings, "regions": people}  # from here on each person is repainted with their own look
        if self._cancelled(job) and not outputs:
            return
        job["status"] = "Saving…"
        saved = []
        self._learn_speed(job)
        self.last_model_id = model["id"]
        record = {k: v for k, v in settings.items()
                  if k not in ("prefix", "text_encoders", "model_file", "vae_file", "regions", "control")}
        record.update(model_id=model["id"], model_name=label, quick=quick_test(p), two_pass=bool(people), scene_tries=plan.get("tries") or 0,
                      people_found=job.get("people_found"), people_split_how="two_pass" if people else "", user_prompt=p.get("prompt", ""),
                      user_negative=p.get("negative", ""), style=p.get("style") or "",
                      character_ids=p.get("character_ids") or [], people=p.get("people", ""),
                      tamer=bool(p.get("tamer")), layout=p.get("layout") or "", auto_negative=job.get("auto_negative", []),
                      lora_notes=job.get("lora_notes", []),
                      bubbles=lettering.wants_bubbles(p),
                      pose=(p.get("pose") or {}).get("preset") or ("picture" if p.get("pose") else "")
                      if settings.get("control") else "",
                      people_split=[r["name"] for r in settings.get("regions") or []], loras=[
            {"id": item.get("id"), "name": lo["name"], "strength": lo["strength"]}
            for item, lo in zip([i for i in (p.get("loras") or []) if i.get("enabled", True)], plan["loras"])])
        def src_of(o: dict[str, Any]) -> Path:
            return config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]

        quick = quick_test(p)  # "Quick test": just the scene, no repaint or touch-up (much faster)
        job["quick"] = quick
        fix_faces = not init_image and not quick and bool(p.get("face_fix", db.get_setting("face_fix", True)))
        fix_people = (not init_image and len(settings.get("regions") or []) >= 2
                      and (bool(people) or bool(p.get("fix_people") if p.get("fix_people") is not None
                                                else db.get_setting("fix_people", False))))
        for i, o in enumerate(outputs):
            src = config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]
            if not src.exists():
                continue
            job["working_on"] = i  # the chat's chooser shows the live preview on this one's tile
            extra: dict[str, Any] = {}
            first_src = src
            face_settings, face_masks = ({**settings, "match_faces": True} if people else settings), masks
            found = None
            if people and not quick and not self._cancelled(job):
                found = await self._who_is_who(job, src, people)  # each person's body, matched by their colors
                if found:
                    face_masks = found
                    face_settings = {**settings, "layout_masks": True}  # faces go to the body they're on
            if people:  # repaint each person only when everyone was found (a guessed area could add a stranger)
                bodies = await self._fix_people(job, settings, src, i, found, front, given=True) \
                    if found and not self._cancelled(job) else None
            else:
                bodies = await self._fix_people(job, settings, src, i, masks, front) \
                    if fix_people and not quick and not self._cancelled(job) else None
            if bodies:
                src = bodies[0]
                extra["people_fixed"] = bodies[1]
            better = await self._touch_up(job, face_settings, src, i, face_masks) \
                if fix_faces and not self._cancelled(job) else None
            if better:
                if src != first_src:
                    src.unlink(missing_ok=True)  # the in-between step isn't kept, only the first and last drawing
                src = better[0]
                extra["faces_fixed"] = better[1]
            if not quick and not init_image and not self._cancelled(job):
                src = await self._face_match(job, p, model, face_settings, src, first_src, i, face_masks, extra,
                                             fix_faces and not people)
            if src != first_src:  # keep the first drawing too (hidden from the gallery), to compare or undo
                first = self._keep(first_src, plan, settings["prompt"], {**record, "batch_index": i, "superseded": True})
                extra["before_touchup"] = first["id"]
            if others:  # the other scenes stay (hidden), in case you'd rather have one of them
                extra["other_tries"] = [self._keep(src_of(o), plan, settings["prompt"],
                                                   {**record, "batch_index": k + 1, "superseded": True})["id"]
                                        for k, o in enumerate(others) if src_of(o).exists()]
                others = []
            if job.get("look_scores") and i < len(job["look_scores"]):
                extra["look_match"] = job["look_scores"][i]
            saved.append(self._keep(src, plan, settings["prompt"],
                                    {**record, "batch_index": job.get("scene_picked", i), **extra}))
            self._to_look_bank(saved[-1], extra)
        job.update(state="done", status="Done", images=saved, seed=seed)
        self.previews.pop(job["id"], None)
        if saved and not quick and speedup.finish_upscale(p):
            job["finishing"] = self._finish_upscale(saved)

    def _finish_upscale(self, saved: list[dict[str, Any]]) -> list[str]:
        """v0.56.0 finishing in one go: each new picture goes straight on to "twice the size", queued right behind
        it so the same model (still loaded) does it. Each one is its own job, so it gets the normal memory checks."""
        from .image_tools import RedoIn, redo_params  # late import: image_tools imports this module
        started = []
        for img in saved:
            try:
                q = redo_params(img, RedoIn(mode="upscale"))
                started.append(self.start({**q, "no_finish": True, "finish_of": img["id"]})["id"])
            except Exception:  # noqa: BLE001 - the first picture is already saved; a failed extra step costs nothing
                logging.exception("Couldn't start the upscale finish")
        return started

    async def _ask_check(self, job: dict[str, Any], p: dict[str, Any], model: dict[str, Any], settings: dict[str, Any],
                         outputs: list[dict[str, Any]], progress: Callable[[dict[str, Any]], None]) -> list[dict[str, Any]]:
        """v0.60.0 every picture checked against what you asked (see askcheck.py). Never loses a picture."""
        from . import askcheck, tagger
        try:
            from .image_tools import wants_tags
            tags = wants_tags(model, p.get("style"))
        except Exception:  # noqa: BLE001
            tags = False
        if quick_test(p) or not askcheck.worth_checking(p, (model.get("meta") or {}).get("family", ""), tags) or not tagger.have_model():
            return outputs
        wanted = await asyncio.to_thread(askcheck.checkable, p.get("prompt") or "")
        if len(wanted) < 2:
            return outputs

        def src_of(o: dict[str, Any]) -> Path:
            return config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]

        job["status"] = "Checking the picture has what you asked for…"
        pool = [(o, *(await asyncio.to_thread(askcheck.score, src_of(o), wanted))) for o in outputs]
        redrawn = 0
        while max(sc for _, sc, _ in pool) < askcheck.PASS and redrawn < askcheck.MAX_REDRAWS and not self._cancelled(job) \
                and extra_draws():
            best_missing = min(pool, key=lambda x: -x[1])[2]
            job["status"] = f"Something you asked for was missing ({', '.join(best_missing[:3])}): drawing again…"
            try:
                more = await comfy.manager.run(families.build_workflow(
                    {**settings, "seed": int(settings["seed"]) + 7919 * (redrawn + 2)}), progress,
                    lambda: job["id"] in self._cancel)
            except comfy.ComfyError:
                break
            redrawn += 1
            pool += [(o, *(await asyncio.to_thread(askcheck.score, src_of(o), wanted))) for o in more]
        pool.sort(key=lambda x: -x[1])
        keep = pool[:len(outputs)]
        for o, _, _ in pool[len(outputs):]:
            src_of(o).unlink(missing_ok=True)
        job["ask_check"] = {"wanted": wanted, "missing": keep[0][2], "score": round(keep[0][1], 2), "redrawn": redrawn}
        return [o for o, _, _ in keep]

    async def _look_check(self, job: dict[str, Any], p: dict[str, Any], model: dict[str, Any], settings: dict[str, Any],
                          outputs: list[dict[str, Any]], progress: Callable[[dict[str, Any]], None]) -> list[dict[str, Any]]:
        """v0.35.0 automatic look check (one person with a saved look): the picture tagger (CPU) checks each drawing
        for the person's hair and eye colours. The best match goes first; when none match, the picture is drawn
        once more with a new seed and the best of all of them are kept."""
        if not db.get_setting("look_check", True) or quick_test(p):
            return outputs
        from . import tagger
        q = dict(p)
        if not q.get("regions") and len(q.get("character_ids") or []) == 1:
            q["regions"] = [{"character_id": q["character_ids"][0]}]
        who = self._people(q, model["id"]) if q.get("regions") else []
        if not who and isinstance(p.get("check_look"), dict):  # someone the AI made up in this chat
            who = [{"name": str(p["check_look"].get("name") or ""), "look": str(p["check_look"].get("look") or "")}]
        if len(who) != 1:
            return outputs
        wanted = sorted(look_keys(who[0]["look"]))
        if not wanted or not tagger.have_model():
            return outputs

        def src_of(o: dict[str, Any]) -> Path:
            return config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]

        async def scores(outs: list[dict[str, Any]]) -> list[float]:
            return [await asyncio.to_thread(look_match, src_of(o), wanted) for o in outs]
        job["status"] = f"Checking that {who[0]['name'] or 'they'} look right…"
        got = await scores(outputs)
        pool = list(zip(outputs, got))
        redrawn = False
        if max(got) < LOOK_OK and not self._cancelled(job) and extra_draws():
            job["status"] = f"{who[0]['name'] or 'They'} didn't look right: drawing again…"
            try:
                more = await comfy.manager.run(families.build_workflow({**settings, "seed": int(settings["seed"]) + 7919}),
                                               progress, lambda: job["id"] in self._cancel)
                pool += list(zip(more, await scores(more)))
                redrawn = True
            except comfy.ComfyError:
                pass  # keep what we have
        pool.sort(key=lambda x: -x[1])  # stable: the earlier order breaks ties
        keep = pool[:len(outputs)]
        for o, _ in pool[len(outputs):]:
            src_of(o).unlink(missing_ok=True)
        job["look_check"] = {"name": who[0]["name"], "wanted": wanted, "redrawn": redrawn, "best": round(keep[0][1], 2)}
        job["look_scores"] = [round(sc, 2) for _, sc in keep]
        return [o for o, _ in keep]

    @staticmethod
    def two_pass(p: dict[str, Any], family: str) -> bool:
        """Two or three people on a tag model (SDXL / SD 1.5), drawn from nothing: scene first, then each person."""
        ids = p.get("character_ids") or []
        n = len(p.get("regions") or []) or (len(ids) if len(ids) >= 2 else 0)
        return (family in ("sdxl", "sd15") and not p.get("init_image") and 2 <= n <= MAX_PEOPLE
                and db.get_setting("people_two_pass", True) is not False)

    async def _count_people(self, outputs: list[dict[str, Any]], want: int, index: int = 0) -> int:
        """How many people (with a head in the picture) a drawn picture shows; `want` if it can't tell."""
        try:
            o = outputs[index]
            data = (config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]).read_bytes()
            found, _, _ = await asyncio.to_thread(pose.detect, data, want + 3)
            return len(_whole(found))
        except Exception:  # noqa: BLE001 - never lose a picture over the check
            return want

    async def _pick_scene(self, job: dict[str, Any], outputs: list[dict[str, Any]], want: int) -> int:
        """Which of several drawn scenes to keep: the first with exactly the right number of people, else the
        closest. Counted on the CPU; without the body finder (still downloading) the first one is kept."""
        if not pose.have_model():
            pose.fetch_in_background()
            return 0
        counts = [await self._count_people(outputs, want, i) for i in range(len(outputs))]
        best = min(range(len(outputs)), key=lambda i: (abs(counts[i] - want), counts[i] < want, i))
        job.update(people_counts=counts, people_found=counts[best])
        return best

    async def _who_is_who(self, job: dict[str, Any], src: Path, people: list[dict[str, Any]]) -> list[Any] | None:
        """Each person's body in the finished scene, in the same order as `people`, or None if not everyone was
        found. Bodies are found on the CPU (DWPose). Who is who is decided by looking: each body is read by the
        picture tagger (WD, CPU) and matched to the look whose own colors and features it shows most (hair, eyes,
        clothes), so a face is never repainted as the wrong person when they swapped sides. Without the tagger,
        left to right. Never raises."""
        try:
            if not pose.have_model():
                pose.fetch_in_background()
                return None
            import cv2
            import numpy as np
            data = src.read_bytes()
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return None
            H, W = img.shape[:2]
            found, _, _ = await asyncio.to_thread(pose.detect, data, len(people) + 3)
            found = _whole(found)
            job["bodies_found"] = len(found)
            if len(found) < len(people):
                return None  # someone is missing: repainting a guessed area could add a stranger
            found = sorted(found, key=pose._size, reverse=True)[:len(people)]  # the biggest, not someone far away
            order = pose.left_to_right(found)
            bodies = pose.silhouettes([found[i] for i in order], W, H)
            pick, how = list(range(len(people))), "left_to_right"
            seen = await asyncio.to_thread(_look_seen, img, bodies)
            scores = _look_scores_from(seen, bodies, people) if seen is not None else None
            if scores is not None:
                best = max(permutations(range(len(bodies)), len(people)),
                           key=lambda perm: sum(scores[j][b] for j, b in enumerate(perm)))
                if sum(scores[j][b] for j, b in enumerate(best)) > 0:
                    pick, how = list(best), "colors"
            else:
                from . import tagger
                tagger.fetch_auto()
            job["who_is_who"] = how
            if seen is not None:
                # hair drawn in the wrong style (the scene mixed the two people up): that person is repainted harder
                job["strong_people"] = [j for j, b in enumerate(pick) if not _hair_fits(seen[b], people[j])]
            return [bodies[b] for b in pick]
        except Exception as e:  # noqa: BLE001 - the picture still gets its face touch-up
            job["who_is_who_error"] = str(e)[:300]
            return None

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
                          front: int, given: bool = False) -> tuple[Path, int] | None:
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
            if given:  # the bodies were already found (and matched to their people)
                pass
            elif pose.have_model():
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
                              "denoise": STRONG_DENOISE if given and i in job.get("strong_people", []) else 0,
                              "draw_w": max(256, round(bw * scale / 64) * 64),
                              "draw_h": max(256, round(bh * scale / 64) * 64)})
            if not fixes:
                return None
            base = f"burrow_{uuid.uuid4().hex[:16]}{src.suffix or '.png'}"
            shutil.copy(src, config.COMFY_WORK_DIR / "input" / base)
            names.append(base)
            what = f"{len(fixes)} people"
            job["status"] = f"Drawing each person in their own look ({what})…"
            workflow = families.build_workflow({
                **settings, "init_image": base, "person_fixes": fixes, "denoise": families.FIX_DENOISE, "batch": 1,
                "control": None, "prefix": f"burrow/{job['id']}-people{n}"})

            def progress(ev: dict[str, Any]) -> None:
                if ev.get("steps"):
                    job["status"] = f"Drawing each person in their own look ({what})… step {ev['step']} of {ev['steps']}"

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
            # clothes asked for in the chat's line for this person, or in the shared scene ("fully nude" there is
            # about everyone: their usual outfit must not be drawn back on in their own part)
            context = ", ".join(x for x in (extra, p.get("prompt", "")) if x.strip())
            ch = db.get_character(r.get("character_id") or "") if r.get("character_id") else None
            if r.get("character_id") and not ch and not str(r.get("look") or "").strip():
                continue  # a character that was deleted (the Images page may still have them picked)
            names = [str((db.get_character(o.get("character_id") or "") or {}).get("name") or o.get("name") or "")
                     for o in regs[:MAX_PEOPLE]]
            extra = _no_names(extra, names)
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

    def _prompts(self, p: dict[str, Any], plan: dict[str, Any], model: dict[str, Any], split: bool = True,
                 force_split: bool = False, scene: bool = False
                 ) -> tuple[str, str, list[dict[str, Any]], list[dict[str, Any]]]:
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
        if tagged and adds:  # comic pages: empty speech bubbles, for words added afterwards (lettering.py)
            user_prompt, user_negative = lettering.blank_bubbles(p, user_prompt, user_negative)
        preset = pose.PRESETS.get((p.get("pose") or {}).get("preset") or "") if plan.get("control_file") else None
        if preset and tagged and adds:  # a ready-made pose also says what it is ("hug"), or the bodies only stand close
            have = {_norm_tag(t) for t in user_prompt.split(",")}
            more = [t.strip() for t in preset["tags"].split(",") if t.strip() not in have]
            user_prompt = ", ".join(x for x in (user_prompt.strip().strip(","), *more) if x)
        lora_ids = {lo.get("id") for lo in p.get("loras") or [] if lo.get("enabled", True)}
        people = self._people(p, model["id"]) if (p.get("regions") or len(p.get("character_ids") or []) >= 2) else []
        weight = float(p.get("look_weight") or 1.0)
        can_split = (split and tagged and not p.get("init_image") and 2 <= len(people) <= MAX_PEOPLE
                     and (force_split or db.get_setting("split_people", True) is not False))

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
                                "look": person["look"], "gender": gender,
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
                    # the scene of a two-step picture has no trained looks in it, so no trigger words either
                    looks.append(training.with_trigger(person["look"], person["trigger"])
                                 if person["trigger"] and person["lora_ids"] & lora_ids and not scene else person["look"])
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
        from . import tagger
        said = ", ".join([p.get("prompt", ""), *(str(r.get("extra") or "") for r in p.get("regions") or [])])
        # lettering is wanted in manga or comic panels, and only there
        words = auto_negative(genders, partner, soft) + ([] if COMIC_RE.search(said) else TEXT_NEGATIVE)
        if tagger.NUDE_RE.search(said.lower()):
            words += CENSOR_NEGATIVE
        more = [t for t in words if t not in have and t not in asked]
        p["_auto_negative"] = more
        return ", ".join([*more, negative.strip().strip(",")] if negative.strip() else more)

    def _keep(self, src: Path, plan: dict[str, Any], prompt: str, record: dict[str, Any]) -> dict[str, Any]:
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{src.suffix or '.png'}"
        dest = config.GALLERY_DIR / name
        shutil.move(str(src), dest)
        w, h = png_size(dest)
        return db.add_image(name, w or plan["width"], h or plan["height"], prompt, record)

    def _face_who(self, p: dict[str, Any]) -> dict[str, Any] | None:
        """The one saved character a picture is of (face match needs a single known person), or None."""
        ids = p.get("character_ids") or []
        if len(ids) != 1 or len(p.get("regions") or []) > 1 or not db.get_setting("face_match", True):
            return None
        return db.get_character(ids[0])

    async def _face_check(self, job: dict[str, Any], p: dict[str, Any], model: dict[str, Any], settings: dict[str, Any],
                          outputs: list[dict[str, Any]], progress: Callable[[dict[str, Any]], None]) -> list[dict[str, Any]]:
        """v0.93.0 face match before the touch-up: when the face is big enough to judge and doesn't look like the
        character, draw again (at most twice) and keep the best. Small faces are judged after their touch-up."""
        c = self._face_who(p)
        if not c or quick_test(p) or not outputs:
            return outputs
        from . import facematch
        kind = await asyncio.to_thread(facematch.kind_for, c, model, p.get("style"))
        if not facematch.have(kind):
            facematch.fetch_in_background(kind)
            return outputs

        def src_of(o: dict[str, Any]) -> Path:
            return config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]

        def judge(o: dict[str, Any]) -> int | None:
            f = src_of(o)
            found = faces.detect(f)
            if not found:
                return None
            try:
                w, h = png_size(f)
            except Exception:  # noqa: BLE001
                return None
            if max(x[3] for x in found) < faces.SMALL * max(w or 1, h or 1):
                return None  # a small face: the touch-up redraws it first, then it's judged
            return facematch.score(f, c, kind, model)
        try:
            got = [await asyncio.to_thread(judge, o) for o in outputs]
            if all(g is None for g in got):
                return outputs
            pool = [(o, -1 if g is None else g) for o, g in zip(outputs, got)]
            tries = (1 if (job.get("look_check") or {}).get("redrawn") else facematch.REDRAWS) if extra_draws() else 0
            redrawn = 0
            while max(g for _, g in pool) < facematch.PASS and redrawn < tries and not self._cancelled(job):
                best = max(g for _, g in pool)
                job["status"] = f"The face didn't look like {c['name']} ({best}% match): drawing again…"
                try:
                    more = await comfy.manager.run(families.build_workflow(
                        {**settings, "seed": int(settings["seed"]) + 104729 * (redrawn + 1)}), progress,
                        lambda: job["id"] in self._cancel)
                except comfy.ComfyError:
                    break
                redrawn += 1
                pool += [(o, -1 if (g := await asyncio.to_thread(judge, o)) is None else g) for o in more]
            pool.sort(key=lambda x: -x[1])
            keep = pool[:len(outputs)]
            for o, _ in pool[len(outputs):]:
                src_of(o).unlink(missing_ok=True)
            job["face_check"] = {"name": c["name"], "redrawn": redrawn, "best": keep[0][1]}
            return [o for o, _ in keep]
        except Exception as e:  # noqa: BLE001 - a check never loses the picture
            job["face_check_error"] = str(e)[:300]
            return outputs

    async def _face_match(self, job: dict[str, Any], p: dict[str, Any], model: dict[str, Any], settings: dict[str, Any],
                          src: Path, first_src: Path, n: int, masks: list[Any] | None, extra: dict[str, Any],
                          may_touch: bool) -> Path:
        """v0.93.0 the face match score of a finished picture (stored on it). One character: below the pass mark the
        face gets one more, forced touch-up and the better of the two is kept. Several: each one's score."""
        from . import facematch
        try:
            c = self._face_who(p)
            if not c:
                ids = p.get("character_ids") or []
                if len(ids) >= 2 and db.get_setting("face_match", True):
                    got = await asyncio.to_thread(facematch.score_people, src, ids, model)
                    if got:
                        extra["face_matches"] = got
                return src
            kind = await asyncio.to_thread(facematch.kind_for, c, model, p.get("style"))
            score = await asyncio.to_thread(facematch.score, src, c, kind, model)
            if score is None:
                return src
            touched = False
            if score < facematch.PASS and may_touch and not self._cancelled(job) and extra_draws():
                job["status"] = f"Touching up {c['name']}'s face ({score}% match)…"
                better = await self._touch_up(job, settings, src, n, masks, force=True)
                if better:
                    again = await asyncio.to_thread(facematch.score, better[0], c, kind, model)
                    if again is not None and again > score:
                        if src != first_src:
                            src.unlink(missing_ok=True)
                        src, score, touched = better[0], again, True
                        extra["faces_fixed"] = max(int(extra.get("faces_fixed") or 0), better[1])
                    else:
                        better[0].unlink(missing_ok=True)
            extra["face_match"] = {"character_id": c["id"], "score": score, "kind": kind, "touched": touched,
                                   "redrawn": (job.get("face_check") or {}).get("redrawn", 0),
                                   "missed": score < facematch.PASS}
            job.setdefault("face_scores", []).append(score)
        except Exception as e:  # noqa: BLE001 - scoring never costs the picture
            job["face_match_error"] = str(e)[:300]
        return src

    @staticmethod
    def _to_look_bank(image: dict[str, Any], extra: dict[str, Any]) -> None:
        """v0.93.0 a picture whose face matched very well goes into the character's look bank."""
        try:
            from . import lookbank
            fm = extra.get("face_match") or {}
            if fm.get("character_id") and fm.get("score") is not None:
                lookbank.add(fm["character_id"], image, int(fm["score"]))
            for cid, sc in (extra.get("face_matches") or {}).items():
                lookbank.add(cid, image, int(sc))
        except Exception:  # noqa: BLE001
            logging.exception("Couldn't add to the look bank")

    async def _touch_up(self, job: dict[str, Any], settings: dict[str, Any], src: Path, n: int,
                        masks: list[Any] | None = None, force: bool = False) -> tuple[Path, int] | None:
        """Face touch-up: find faces that came out small and redraw each one at full size with the same model, then
        blend it back. Returns (new file, faces redrawn), or None to keep the picture as it is. Never raises: if
        anything goes wrong the first drawing simply stays."""
        try:
            regions = settings.get("regions") or []
            if regions:  # two or three people: every face that isn't a close-up, each redrawn as its own person
                boxes = await asyncio.to_thread(faces.touch_up_boxes, src, None, faces.GROUP_SMALL, len(regions) + 1)
            else:  # force (v0.93.0): the face didn't match the character, so even a big face is redrawn once
                boxes = await asyncio.to_thread(faces.touch_up_boxes, src, None, 1.01, 1) if force else \
                    await asyncio.to_thread(faces.touch_up_boxes, src)
            if not boxes:
                return None
            if regions and masks and len(masks) == len(regions) and settings.get("layout_masks"):
                owners = await asyncio.to_thread(owners_by_mask, boxes, masks, src)
            else:
                owners = face_owners(boxes, int(settings["width"]), len(regions)) if regions else []
                if settings.get("match_faces") and len(boxes) == len(regions) >= 2:
                    # the bodies overlap too much to be found one by one: tell the faces apart by their colors
                    owners = await asyncio.to_thread(_owners_by_colors, src, boxes, regions) or owners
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
                "prefix": f"burrow/{job['id']}-face{n}{'f' if force else ''}"})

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
GROUP_NEGATIVE = ["solo", "fused bodies", "merged bodies", "extra limbs"]  # Ben's own test words (v0.7.19)
MALE_NEGATIVE = ["1boy", "male focus", "faceless male", "muscular male"]  # nobody in it is a man
AUTO_NEGATIVE_ABOUT = ("Unless you ask for manga, comic or panels: text, speech bubble. Two or three people: solo, fused bodies, merged bodies, extra limbs "
                       "(never a word you asked for). Undressed pictures: censored, bar censor, mosaic censoring, light censor, steam censor. "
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
STRONG_DENOISE = 0.68  # a person whose hair came out in the other one's style is repainted this much (normal 0.5)
HAIR_SEEN = 0.3  # how sure the picture tagger must be that it sees a hair tag
TEXT_NEGATIVE = ["text", "speech bubble"]  # scribbled manga lettering
COMIC_RE = re.compile(r"\b(manga|comic|comics|panels?|4koma|speech bubbles?|dialogue|text|onomatopoeia|doujin\w*)\b", re.I)
CENSOR_NEGATIVE = ["censored", "bar censor", "mosaic censoring", "light censor", "steam censor"]  # black bars where the description asks for none
SCENE_TRIES = 4  # two or three people: scenes drawn at once, the one with everybody in it is kept (setting scene_tries)
LOOK_SKIP = re.compile(r"^(adult|young (adult|woman|man)|woman|man|mature \w+|1girl|1boy|1other|solo)$")


def _no_names(text: str, names: list[str]) -> str:
    """People's names mean nothing to the image model (and can call up someone else): "hands on Yuna's hips" ->
    "hands on partner's hips"."""
    for n in sorted({w for name in names for w in (name.strip(), (name.split() or [""])[0]) if len(w) >= 2},
                    key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(n)}\b", "partner", text, flags=re.I)
    return text


def _undressed_scores(outputs: list[dict[str, Any]], p: dict[str, Any]) -> list[float]:
    """When the description asks for no clothes: how sure the picture tagger is that each picture shows that (so
    the matching ones come first). All 0 when it isn't asked for or the tagger isn't there."""
    from . import tagger
    said = ", ".join([p.get("prompt", ""), *(str(r.get("extra") or "") for r in p.get("regions") or [])]).lower()
    if not re.search(r"\b(nude|naked|undress\w*|no clothes)\b", said) or not tagger.have_model():
        return [0.0] * len(outputs)
    out = []
    for o in outputs:
        try:
            data = (config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]).read_bytes()
            general, _ = tagger.raw_tags(data)
            seen = dict(general)
            out.append(max(seen.get("nude", 0.0), seen.get("completely_nude", 0.0), seen.get("completely nude", 0.0)))
        except Exception:  # noqa: BLE001 - never lose a picture over the check
            out.append(0.0)
    return out


EXTRA_DRAWS = "extra_draws"  # 2026-12-19 (Ben): one good picture per ask; drawing extras to pick from is a switch


def extra_draws() -> bool:
    """2026-12-19 Ben: "make 1 good one". Off (the default): each picture is drawn once. The checks still run and score
    it (they're quick, on the processor), but nothing is drawn again because of them. On: the older way, where a
    miss is drawn again (look, words, face, hands, scene) and group pictures draw a few scenes to keep the best."""
    return db.get_setting(EXTRA_DRAWS, False) is True


def quick_test(p: dict[str, Any]) -> bool:
    """The "Quick test" switch (Images page and Settings): one drawing, no repaint, no face touch-up."""
    return bool(p.get("quick") if p.get("quick") is not None else db.get_setting("quick_test", False))


def _whole(found: list[Any]) -> list[Any]:
    """Bodies with enough of them in the picture to count as a person, head included."""
    return [f for f in found if sum(1 for pt in f if pt) >= 5 and any(f[i] for i in (0, 14, 15, 16, 17))]


COLORS = ("black", "blonde", "brown", "red", "blue", "green", "pink", "purple", "white", "grey", "silver", "orange",
          "aqua", "yellow", "light brown", "light blue", "light purple", "light green", "light pink", "dark blue")
_KEY_RE = re.compile(r"\b(" + "|".join(sorted(COLORS, key=len, reverse=True)) + r")\b[\w\s-]*?\b(hair|eyes)\b")
LOOK_SEEN = 0.3   # the tagger's score that counts as "seen"
LOOK_OK = 0.99    # all of a person's colours must be seen for a drawing to pass


def look_keys(look: str) -> set[str]:
    """The colours that make a person recognisable, in the tagger's words: "long black hair" -> "black hair"."""
    out = set()
    for t in _look_tags(look):
        m = _KEY_RE.search(t.replace("gray", "grey").replace("blond ", "blonde "))
        if m:
            out.add(f"{m.group(1)} {m.group(2)}")
    return out


def look_match(src: Path, wanted: list[str]) -> float:
    """Share of the wanted colours the tagger sees in the picture (1.0 = all). 1.0 when it can't check."""
    from . import tagger
    try:
        general, _ = tagger.raw_tags(src.read_bytes())
    except Exception:  # noqa: BLE001 - no memory right now / unreadable: don't throw a picture away for that
        return 1.0
    seen = {n.replace("_", " "): sc for n, sc in general}
    return sum(1 for w in wanted if seen.get(w, 0.0) >= LOOK_SEEN) / len(wanted) if wanted else 1.0


def _look_tags(look: str) -> set[str]:
    """A look's tags in the picture tagger's words ("(long black hair:1.2)" -> "long black hair")."""
    out = set()
    for t in look.split(","):
        t = re.sub(r":[\d.]+\)?$", "", t.strip().strip("()")).strip("() ").lower().replace("_", " ")
        if t and not LOOK_SKIP.match(t):
            out.add(t)
    return out


def _owners_by_colors(src: Path, boxes: list[list[int]], people: list[dict[str, Any]]) -> list[int] | None:
    """Whose face each square is, by what the tagger sees around it (hair, eyes, collar). None if it can't tell."""
    import cv2
    import numpy as np
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:
        return None
    H, W = img.shape[:2]
    areas = []
    for x, y, bw, bh in boxes:  # the face and a bit around it, so the hair and collar are in it too
        m = np.zeros((H, W), np.float32)
        m[max(0, int(y - bh * 0.4)):min(H, int(y + bh * 1.6)), max(0, int(x - bw * 0.4)):min(W, int(x + bw * 1.4))] = 1
        areas.append(m)
    scores = _look_scores(img, areas, people)
    if not scores:
        return None
    best = max(permutations(range(len(boxes)), len(people)),
               key=lambda perm: sum(scores[j][b] for j, b in enumerate(perm)))
    if sum(scores[j][b] for j, b in enumerate(best)) <= 0:
        return None
    owners = [-1] * len(boxes)
    for j, b in enumerate(best):
        owners[b] = j
    return owners


def _look_scores(img: Any, bodies: list[Any], people: list[dict[str, Any]]) -> list[list[float]] | None:
    """scores[person][body]: how much each body shows what only that person's look has (the tags the people
    share don't help tell them apart). None when the tagger isn't there or can't run right now."""
    seen = _look_seen(img, bodies)
    return _look_scores_from(seen, bodies, people) if seen is not None else None


def _hair_fits(seen: dict[str, float], person: dict[str, Any]) -> bool:
    """Does the body show this person's own hair (style and colour)? True when it can't tell."""
    from . import tagger
    hair = [t for t in _look_tags(str(person.get("look") or "")) if tagger.HAIR_RE.search(t)]
    if not hair or not seen:
        return True
    return sum(1 for t in hair if seen.get(t, 0.0) >= HAIR_SEEN) * 2 >= len(hair)


def _look_scores_from(seen: list[dict[str, float]], bodies: list[Any],
                      people: list[dict[str, Any]]) -> list[list[float]]:
    tags = [_look_tags(str(person.get("look") or "")) for person in people]
    own = [t - set().union(*(o for k, o in enumerate(tags) if k != j)) for j, t in enumerate(tags)]
    out = []
    for j, person in enumerate(people):
        g = person.get("gender") or ""
        row = []
        for b in range(len(bodies)):
            s = sum(seen[b].get(t, 0.0) for t in own[j])
            if g in ("girl", "boy"):
                s += 0.5 * seen[b].get(f"1{g}", 0.0)
            row.append(s)
        out.append(row)
    return out


def _look_seen(img: Any, bodies: list[Any]) -> list[dict[str, float]] | None:
    """What the picture tagger sees on each body (tag -> score). None when it isn't there or can't run now."""
    from . import tagger
    if not tagger.have_model():
        return None
    import cv2
    import numpy as np
    H, W = img.shape[:2]
    seen: list[dict[str, float]] = []
    try:
        for m in bodies:
            ys, xs = np.where(m > 0.25)
            if len(xs) < 64:
                seen.append({})
                continue
            px, py = int(W * 0.03), int(H * 0.03)
            crop = img[max(0, int(ys.min()) - py):int(ys.max()) + py, max(0, int(xs.min()) - px):int(xs.max()) + px]
            ok, png = cv2.imencode(".png", crop)
            general, _ = tagger.raw_tags(png.tobytes()) if ok else ([], [])
            seen.append({name.replace("_", " "): p for name, p in general})
    except Exception:  # noqa: BLE001 - not enough memory right now: left to right instead
        return None
    return seen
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
