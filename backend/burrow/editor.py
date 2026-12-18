"""Edit pictures with words, and keep a face the same from reference pictures (v0.35.0).

Uses Qwen-Image-2.1 (one 7B model that both draws and edits, up to 10 reference pictures in one pass), through the
same hidden picture engine (ComfyUI, which supports it natively since v0.37). Files: Comfy-Org/Qwen-Image-2.1, the
int8 copies (smaller, fit a 24 GB card with room to spare) and its 8-step Turbo LoRA so an edit takes seconds.

Two ways to use it:
- **Change with words**: a gallery picture + "make her jacket red" -> the same picture with that change.
- **Same person, new scene**: one to ten pictures (usually the characters' portraits) + "the two of them at the
  beach" -> a new picture where the people look like the references.

The weights' licence (Qwen Research License) allows personal, non-commercial use; Burrow says so before downloading.

v0.99.0: a second editor for changing a picture, Ideogram 4.6 Dev (December 2026, 9.3B, int8 copy about 9 GB plus the
same Qwen3-VL reader the Qwen editor uses). It rewrites "make her coat red" into a full description with its Magic
Prompt step, draws the change with the picture as its reference, and then "Snapback" puts back every part of the
picture that wasn't meant to change, so the face, pose and framing stay put. Its node names are read from the engine
(/object_info) by what they're called, so a renamed node in a newer engine still works. The model repo is gated on
Hugging Face (free sign-in + accept the terms + a token in Settings); Burrow says so before the download.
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
IDEO_REPO = "ideogram-ai/Ideogram-4.6-dev-Comfy"
IDEO_FILES: dict[str, dict[str, Any]] = {
    "model": {"kind": "diffusion_model", "repo": IDEO_REPO, "path": "diffusion_models/ideogram_4.6_int8_convrot.safetensors",
              "size_mb": 9100, "label": "Ideogram 4.6 Dev picture model (int8)", "gated": True},
    "reader": {"kind": "text_encoder", "repo": "Comfy-Org/Qwen3-VL", "path": "text_encoders/qwen3vl_8b_int8_convrot.safetensors",
               "size_mb": 9350, "label": "Qwen3-VL 8B reader (int8)"},
    "magic": {"kind": "lora", "repo": IDEO_REPO, "path": "loras/qwen3vl_8b_ideogram_4.6_magic_prompt_lora_bf16.safetensors",
              "size_mb": 820, "label": "Magic Prompt add-on", "gated": True},
    "vae": {"kind": "vae", "repo": "Comfy-Org/flux2-dev", "path": "split_files/vae/flux2-vae.safetensors", "size_mb": 330,
            "label": "FLUX.2 VAE"},
}
for _f in [*FILES.values(), *IDEO_FILES.values()]:
    _f["file"] = _f["path"].rsplit("/", 1)[-1]
    _f.setdefault("repo", REPO)
ENGINES = {"qwen": FILES, "ideogram": IDEO_FILES}
IDEO_LICENCE = ("Ideogram 4.6 Dev is free for personal, non-commercial use (Ideogram 4.6 Non-Commercial licence). "
                "Fine for your own pictures; don't sell what it makes.")
IDEO_STEPS = 12
IDEO_MAX_PIXELS = 2_100_000  # its 2 MP default; 4 MP works but is much slower
IDEO_TERMS = f"https://huggingface.co/{IDEO_REPO}"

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

def file_model_id(key: str, engine: str = "qwen") -> str:
    f = ENGINES[engine][key]
    return downloads.model_id_for(f["repo"], f["path"])


def find_file(key: str, engine: str = "qwen") -> dict[str, Any] | None:
    f = ENGINES[engine][key]
    m = db.get_model(file_model_id(key, engine))
    if m and (config.kind_dir(m["kind"]) / m["files"][0]).exists():
        return m
    for m in db.list_models(f["kind"]):
        if Path(m["files"][0]).name == f["file"] and (config.kind_dir(f["kind"]) / m["files"][0]).exists():
            return m
    return None


def is_edit_model(m: dict[str, Any]) -> bool:
    """The editor's own files stay off the picture pages (they need their own workflow)."""
    meta = m.get("meta") or {}
    return bool(meta.get("editor")) or Path(m["files"][0]).name in {f["file"] for fs in ENGINES.values() for f in fs.values()}


def need_mb(width: int = 1024, height: int = 1024, refs: int = 1, engine: str = "qwen") -> dict[str, int]:
    act = int(1800 * (width * height / 1e6) * (1 + 0.25 * max(refs - 1, 0)))
    if engine == "ideogram":
        f = IDEO_FILES
        least = f["model"]["size_mb"] + act + 900  # the reader (and its add-on) are moved off once they've read
        return {"need_mb": least + f["reader"]["size_mb"] + f["magic"]["size_mb"], "min_mb": least}
    need = FILES["model"]["size_mb"] + FILES["turbo"]["size_mb"] + FILES["reader"]["size_mb"] + act + 700
    least = FILES["model"]["size_mb"] + FILES["turbo"]["size_mb"] + act + 700  # the reader is moved off once it's read
    return {"need_mb": need, "min_mb": least}


def _downloading(model_id: str) -> dict[str, Any] | None:
    for j in downloads.manager.list():
        if j["model_id"] == model_id and j["state"] in ("queued", "downloading", "paused", "error"):
            return {"state": j["state"], "downloaded": j.get("downloaded", 0), "total": j.get("total", 0),
                    "speed": j.get("speed", 0), "error": j.get("error", ""), "id": j["id"]}
    return None


def ready(engine: str = "qwen") -> bool:
    return all(find_file(k, engine) for k in ENGINES[engine])


def status(engine: str = "qwen") -> dict[str, Any]:
    files = []
    for k, f in ENGINES[engine].items():
        m = find_file(k, engine)
        files.append({"key": k, "label": f["label"], "size_mb": f["size_mb"], "installed": bool(m),
                      "download": None if m else _downloading(file_model_id(k, engine))})
    missing = [f for f in files if not f["installed"]]
    budget = fit.total_budget_mb(gpu.status())
    est = need_mb(engine=engine)
    out = {"ready": not missing, "files": files, "size_mb": sum(f["size_mb"] for f in files),
           "missing_mb": sum(f["size_mb"] for f in missing), "licence": LICENCE if engine == "qwen" else IDEO_LICENCE,
           "downloading": any(f["download"] and f["download"]["state"] in ("queued", "downloading") for f in files),
           **est, "fit": fit.classify(est["min_mb"], budget) if budget else "unknown"}
    if engine == "qwen":  # v0.99.0: the sharper editor for changing a picture, alongside
        out["ideogram"] = status("ideogram")
    else:
        out.update(terms_url=IDEO_TERMS, hf_token_set=bool((db.get_setting("hf_token", "") or "").strip()),
                   gated_error=any("gated" in ((f["download"] or {}).get("error") or "").lower()
                                   or "refused" in ((f["download"] or {}).get("error") or "").lower() for f in files))
    return out


async def resolve_paths(engine: str) -> None:
    """The gated repo's folder layout isn't public: look the files up by name (keeps the guess when offline)."""
    from . import hf
    for repo in {f["repo"] for f in ENGINES[engine].values() if f.get("gated")}:
        try:
            tree = await asyncio.wait_for(hf.repo_tree(repo), 15)
        except Exception:  # noqa: BLE001 - offline, or no token yet: the download says what's wrong
            continue
        paths = {Path(t.get("path", "")).name: t["path"] for t in tree if isinstance(t, dict) and t.get("path")}
        for f in ENGINES[engine].values():
            if f["repo"] == repo and f["file"] in paths:
                f["path"] = paths[f["file"]]


def install(engine: str = "qwen") -> list[dict[str, Any]]:
    started = []
    for k, f in ENGINES[engine].items():
        if find_file(k, engine):
            continue
        started.append(downloads.manager.start_image(
            model_id=file_model_id(k, engine), source="hf", repo=f["repo"], name=f["label"],
            items=[{"url": downloads.hf_url(f["repo"], f["path"]), "dest": f["file"]}], size_bytes=f["size_mb"] * MB,
            meta={"source": "hf", "hf_path": f["path"], "editor": k, "kit": f"editor_{engine}"}, kind_hint=f["kind"]))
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


# ---------------- Ideogram 4.6 (v0.99.0) ----------------

def pick_engine(p: dict[str, Any]) -> str:
    """Asked-for editor, else Ideogram for changing one picture when it's installed, else Qwen."""
    want = p.get("engine") or ""
    if want in ENGINES:
        return want
    if p.get("image_id") and ready("ideogram"):
        return "ideogram"
    return "qwen"


def ideo_size(width: int, height: int) -> tuple[int, int]:
    """The picture's own shape at about 2 MP at most, on a 32 px grid (what the model wants)."""
    width, height = max(int(width or 1024), 64), max(int(height or 1024), 64)
    scale = min(1.0, (IDEO_MAX_PIXELS / (width * height)) ** 0.5)
    return max(256, round(width * scale / 32) * 32), max(256, round(height * scale / 32) * 32)


# what each Ideogram node is called on screen, and the class name it had when it came out (December 2026)
IDEO_NODES = {
    "magic": (r"magic\s*prompt", "Ideogram46MagicPrompt"),
    "sched": (r"ideogram\s*4\S*\s*scheduler", "Ideogram4Scheduler"),
    "ref": (r"set\s*reference\s*multi\s*latent", "SetReferenceMultiLatent"),
    "snap": (r"snapback", "Ideogram46Snapback"),
}


def _inputs(info: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    i = info.get("input") or {}
    req = i.get("required") or {}
    return {**req, **(i.get("optional") or {})}, set(req)


def ideo_nodes(all_info: dict[str, Any]) -> dict[str, Any]:
    """Find the Ideogram nodes in the engine's node list by their names, so a renamed class still works."""
    import re
    found: dict[str, Any] = {}
    for key, (pattern, cls) in IDEO_NODES.items():
        if cls in all_info:
            found[key] = {"cls": cls, "info": all_info[cls]}
            continue
        for name, info in all_info.items():
            shown = f"{name} {(info or {}).get('display_name', '')}"
            if re.search(pattern, shown, re.I) and (key != "magic" or "ideogram" in shown.lower()):
                found[key] = {"cls": name, "info": info}
                break
    missing = [k for k in IDEO_NODES if k not in found]
    if missing:
        raise EditError("The picture engine is too old for Ideogram 4.6 (it needs ComfyUI 0.48 or newer). Update "
                        "Burrow's picture engine (Settings → Updates) and try again.", "old_engine")
    return found


def _fill(node: dict[str, Any], *, links: dict[str, Any], values: dict[str, Any], images: list[Any] | None = None,
          image: Any = None, reference: Any = None, prefer: str = "keep") -> dict[str, Any]:
    """Inputs for a node from its /object_info: by name first, then by type; picture lists go into the growing
    list slots (images.image_1, ...). Raises when a required input can't be filled."""
    spec, required = _inputs(node["info"])
    out: dict[str, Any] = {}
    for name, sp in spec.items():
        t = sp[0] if isinstance(sp, (list, tuple)) and sp else ""
        low = name.lower()
        if name in values:
            out[name] = values[name]
        elif t == "IMAGE":
            pic = reference if ("ref" in low or "orig" in low or "source" in low) and reference is not None else image
            if pic is None and images:
                pic = images[0]
            if pic is not None:
                out[name] = pic
        elif isinstance(t, str) and t in links:
            out[name] = links[t]
        elif images is not None and (low.startswith("image") or "AUTOGROW" in str(t).upper()):
            for n, pic in enumerate(images[:MAX_REFS], 1):
                out[f"{name}.image_{n}"] = pic
        elif isinstance(t, list) and t and name in required:  # a choice: the "keep ..." one if there is one
            out[name] = next((o for o in t if prefer in str(o).lower()), t[0])
    lost = [n for n in required if n not in out and not any(k.startswith(n + ".") for k in out)]
    if lost:
        raise EditError(f"The picture engine's {node['cls']} wants something Burrow doesn't know ({', '.join(lost)}). "
                        "Update Burrow and try again.", "old_engine")
    return out


def build_ideogram(s: dict[str, Any], nodes: dict[str, Any]) -> dict[str, Any]:
    """Edit one picture: Magic Prompt (reader + its add-on) writes the full description from the sentence, the
    picture is the reference, 12 steps, then Snapback keeps everything that wasn't meant to change."""
    g = Graph()
    f, w, h = s["files"], s["width"], s["height"]
    unet = g.add("UNETLoader", unet_name=f["model"], weight_dtype="default")
    clip = g.add("CLIPLoader", clip_name=f["reader"], type="ideogram4", device="default")
    vae = g.add("VAELoader", vae_name=f["vae"])
    magic_clip = g.add("LoraLoader", model=[unet, 0], clip=[clip, 0], lora_name=f["magic"], strength_model=0.0,
                       strength_clip=1.0)
    pics = [[g.add("LoadImage", image=name), 0] for name in s["refs"]]
    caption = g.add(nodes["magic"]["cls"], **_fill(nodes["magic"], links={"CLIP": [magic_clip, 1]}, images=pics,
                    values={"prompt": s["prompt"], "width": w, "height": h, "seed": int(s["seed"])}))
    cond = g.add("CLIPTextEncode", clip=[clip, 0], text=[caption, 0])
    ref = g.add(nodes["ref"]["cls"], **_fill(nodes["ref"], links={"CONDITIONING": [cond, 0], "VAE": [vae, 0]},
                images=pics, values={}))
    outs = list(nodes["ref"]["info"].get("output") or ["CONDITIONING", "LATENT"])
    ref_cond = [ref, outs.index("CONDITIONING") if "CONDITIONING" in outs else 0]
    latent = ([ref, outs.index("LATENT")] if "LATENT" in outs
              else [g.add("EmptyLatentImage", width=w, height=h, batch_size=1), 0])
    sigmas = g.add(nodes["sched"]["cls"], **_fill(nodes["sched"], links={}, values={
        "steps": IDEO_STEPS, "width": w, "height": h, "mu": 1.25, "std": 2.25, "alpha": 0.25}))
    sampled = g.add("SamplerCustomAdvanced", noise=[g.add("RandomNoise", noise_seed=int(s["seed"])), 0],
                    guider=[g.add("BasicGuider", model=[unet, 0], conditioning=ref_cond), 0],
                    sampler=[g.add("KSamplerSelect", sampler_name="euler"), 0], sigmas=[sigmas, 0], latent_image=latent)
    decoded = g.add("VAEDecode", samples=[sampled, 0], vae=[vae, 0])
    snap = g.add(nodes["snap"]["cls"], **_fill(nodes["snap"], links={}, image=[decoded, 0], reference=pics[0], values={
        "change_threshold": 15, "blur": 8, "feather": 60, "shade_match": True, "match_shade": True}))
    g.add("SaveImage", images=[snap, 0], filename_prefix=s["prefix"])
    return g.nodes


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

    def tell(self, job: dict[str, Any]) -> None:
        """v1.1.1 a job ended: picture listeners (chat pictures, scene check) hear it like a picture job."""
        if not job["params"].get("from_chat"):
            return
        same = {**job, "images": [job["image"]] if job.get("image") else []}
        for fn in list(images.manager.listeners):
            try:
                fn(same)
            except Exception:  # noqa: BLE001 - a listener must never stop the queue
                pass

    def in_engine(self) -> bool:
        """A change is past its wait and using the picture engine (picture jobs wait for it; it waits for them)."""
        return any(j["state"] in ("preparing", "running") for j in self.jobs.values())

    def list(self) -> list[dict[str, Any]]:
        return sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)[:20]

    @config.on_loop
    def start(self, p: dict[str, Any]) -> dict[str, Any]:
        p["engine"] = pick_engine(p)
        if not ready(p["engine"]):
            raise EditError("The picture editor isn't installed yet. Press Get it first.", "missing_files")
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
               "created_at": time.time(), "step": 0, "steps": IDEO_STEPS if p["engine"] == "ideogram" else STEPS,
               "image": None, "has_preview": False, "engine": p["engine"]}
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
                self.tell(job)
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
        engine = p.get("engine") or "qwen"
        kit = ENGINES[engine]
        files = {k: (find_file(k, engine) or {}).get("files", [""])[0] for k in kit}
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
        if engine == "ideogram":
            width, height = ideo_size(pics[0]["width"], pics[0]["height"])
        est = need_mb(width or pics[0]["width"], height or pics[0]["height"], len(pics), engine)
        swapper.last_image_files = [config.kind_dir(kit[k]["kind"]) / files[k] for k in kit]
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
            job["status"] = f"Starting the picture engine ({comfy.start_hint()})…"
            swapper.say(job["status"], "image")
            await comfy.manager.ensure_started()
        if engine == "ideogram":
            shape = ideo_nodes(await comfy.manager.object_info_all())
        else:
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
            wf = build_ideogram(settings, shape) if engine == "ideogram" else build_workflow(settings, shape)
            outputs = await comfy.manager.run(wf, progress,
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
        record = {"editor": "ideogram_4.6" if engine == "ideogram" else "qwen_image_2.1", "user_prompt": prompt,
                  "seed": seed, "model_name": "Ideogram 4.6 Dev" if engine == "ideogram" else "Qwen-Image-2.1",
                  "edited_from": p.get("image_id") or "", "references": list(p.get("refs") or []),
                  "character_ids": list(dict.fromkeys([*(bp.get("character_ids") or []), *(p.get("character_ids") or [])])),
                  "style": bp.get("style", ""), "took_s": round(time.time() - job["started_at"])}
        plan = {"width": width or (base or pics[0])["width"], "height": height or (base or pics[0])["height"]}
        if engine == "ideogram":  # it keeps the picture's shape at about 2 MP
            plan = {"width": width, "height": height}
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
    engine: str = ""  # v0.99.0: "ideogram" or "qwen"; "" = the best one installed
    image_id: str = ""
    refs: list[str] = []
    character_ids: list[str] = []
    shape: str = ""
    seed: int = -1


@router.get("/api/editor")
def api_status() -> dict[str, Any]:
    return status()


@router.post("/api/editor/install")
async def api_install(engine: str = "qwen") -> dict[str, Any]:
    if engine not in ENGINES:
        raise HTTPException(400, "Unknown editor")
    if engine == "ideogram":
        await resolve_paths(engine)
    return {"started": install(engine), **status()}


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
