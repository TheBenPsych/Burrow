"""v1.1.5 (batch 27, idea 11) try Anima Turbo next to your anime model.

Anima (CircleStone Labs and Comfy Org, 2B, built on NVIDIA Cosmos-Predict2) is a small anime model that reads both
Danbooru tags and sentences. Its Turbo copy draws in 8 to 12 steps. Burrow doesn't switch to it: it runs a side-by-side
test against the anime model you use now, with the same prompts, and shows both so you can decide.

- Download on the Get it press only (about 5 GB: the Turbo model, its small Qwen3 0.6B text reader and the Qwen-Image
  VAE). File paths are read from the repo, so a renamed upload still works.
- The workflow is the engine's own Anima template when it has one; otherwise a plain one is built from the engine's
  node list (the text reader's type is the one the engine lists for Anima).
- The test pictures go into the gallery with a "Trial" mark, in pairs. Keep or Remove afterwards; Remove deletes the
  files. Licence: CircleStone Labs Non-Commercial (personal use is fine; pictures you make can be used freely).
"""

from __future__ import annotations

import random
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException

from . import comfy, config, db, templates
from .engine_jobs import Context, JobError, Kit, manager, output_path, register

router = APIRouter()

REPO = "circlestone-labs/Anima"
KEY = "anima_trial"
PROMPTS = [
    "1girl, silver hair, red eyes, school uniform, cherry blossoms, wind, smile, looking at viewer",
    "1boy, black hair, hoodie, city street at night, neon signs, rain, hands in pockets",
    "2girls, sitting on a bench, eating ice cream, summer, park, laughing",
    "1girl, knight armor, long blonde hair, holding sword, castle, sunset, dramatic lighting",
    "a cozy cafe interior, warm light, cat sleeping on a chair, no humans, detailed background",
    "1girl, witch hat, purple robe, casting a spell, glowing magic circle, night forest",
]
WANT = {"model": r"anima[-_]turbo.*\.safetensors$", "reader": r"qwen_3_06b.*\.safetensors$",
        "vae": r"qwen_image_vae.*\.safetensors$"}
DEFAULT_PATHS = {"model": "split_files/diffusion_models/anima-turbo-v1.2b.safetensors",
                 "reader": "split_files/text_encoders/qwen_3_06b_base.safetensors",
                 "vae": "split_files/vae/qwen_image_vae.safetensors"}

KIT = register(Kit(
    "anima", "Anima Turbo (trial)",
    {"model": {"repo": REPO, "path": DEFAULT_PATHS["model"], "kind": "diffusion_model", "size_mb": 4100,
               "label": "Anima Turbo (2B)"},
     "reader": {"repo": REPO, "path": DEFAULT_PATHS["reader"], "kind": "text_encoder", "size_mb": 1200,
                "label": "Qwen3 0.6B reader"},
     "vae": {"repo": REPO, "path": DEFAULT_PATHS["vae"], "kind": "vae", "size_mb": 250, "label": "Qwen-Image VAE"}},
    licence="Anima uses the CircleStone Labs Non-Commercial License: fine for personal use, and the pictures you make "
            "can be used freely.",
    need_mb=lambda p: {"need_mb": 9000, "min_mb": 7000}, ram_mb=6000,
    about="A small, fast anime model, tried next to the one you use now."))


async def resolve_paths() -> None:
    """The real file paths in the repo (an upload may be renamed or versioned)."""
    from . import hf
    from pathlib import Path
    try:
        tree = [f["path"] for f in await hf.repo_tree(REPO) if f.get("type") == "file"]
    except Exception:  # noqa: BLE001 - keep the known paths
        return
    for key, rx in WANT.items():
        hits = sorted(p for p in tree if re.search(rx, p.split("/")[-1], re.I))
        if hits:
            KIT.files[key]["path"] = hits[-1]  # the newest version sorts last
            KIT.files[key]["file"] = Path(hits[-1]).name


def results() -> dict[str, Any]:
    got = db.get_setting(KEY, {}) or {}
    return got if isinstance(got, dict) else {}


def status() -> dict[str, Any]:
    s = KIT.status()
    s.update(results=results(), current=(current_model() or {}).get("name", ""))
    return s


def current_model() -> dict[str, Any] | None:
    """The anime model you draw with now (what a chat would pick for an anime picture)."""
    from . import pictures
    return pictures.pick_model({"settings": {}}, [], "anime girl, 1girl")


def anima_template() -> str:
    """The engine's own Anima template, if it ships one."""
    for d in templates._template_dirs():
        for p in sorted(d.glob("*anima*.json")):
            return p.name
    return ""


def build_plain(info: dict[str, Any], files: dict[str, str], prompt: str, seed: int, prefix: str) -> dict[str, Any]:
    """A plain text-to-picture workflow from the engine's own node list."""
    types = ((info.get("CLIPLoader") or {}).get("input", {}).get("required", {}).get("type") or [[]])[0]
    kind = next((t for t in types if "anima" in str(t).lower()), "") or next(
        (t for t in types if "cosmos" in str(t).lower()), "")
    if not kind:
        raise JobError("This picture engine can't run Anima yet. Update Burrow (it brings a newer engine).", "old_engine")
    latent_cls = "EmptySD3LatentImage" if "EmptySD3LatentImage" in info else "EmptyLatentImage"
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": files["model"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": files["reader"], "type": kind}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": files["vae"]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "worst quality, low quality, blurry"}},
        "6": {"class_type": latent_cls, "inputs": {"width": 896, "height": 1152, "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0],
                                                   "latent_image": ["6", 0], "seed": seed, "steps": 10, "cfg": 1.0,
                                                   "sampler_name": "er_sde" if "er_sde" in str(info.get("KSampler"))
                                                   else "euler_ancestral", "scheduler": "simple", "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def build(ui: dict[str, Any] | None, info: dict[str, Any], files: dict[str, str], prompt: str, seed: int,
          prefix: str) -> dict[str, Any]:
    if not ui:
        return build_plain(info, files, prompt, seed, prefix)
    api = templates.to_api(ui, info, keep=["SaveImage"])
    templates.set_input(api, files["model"], "unet_name", cls="UNETLoader")
    templates.set_input(api, files["reader"], "clip_name", cls="CLIPLoader")
    templates.set_input(api, files["vae"], "vae_name", cls="VAELoader")
    pos = [n for n in templates.find(api, "CLIPTextEncode")
           if "neg" not in str(api[n].get("_meta", {}).get("title", "")).lower()]
    if not pos:
        return build_plain(info, files, prompt, seed, prefix)
    api[pos[0]]["inputs"]["text"] = prompt
    for node in api.values():
        for k in ("seed", "noise_seed"):
            if k in node["inputs"] and not isinstance(node["inputs"][k], list):
                node["inputs"][k] = seed
    templates.set_input(api, prefix, "filename_prefix", cls="SaveImage")
    return templates.strip_meta(templates.prune(api, templates.find(api, "SaveImage")))


def _save(out: dict[str, Any], prompt: str, record: dict[str, Any]) -> dict[str, Any]:
    from . import images
    src = output_path(out)
    return images.manager._keep(src, {"width": 896, "height": 1152}, prompt, record)


def _runner(s: dict[str, Any]):  # type: ignore[no-untyped-def]
    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        name = anima_template()
        ui = await templates.load(name) if name else None
        info = await comfy.manager.object_info_all()
        pairs = []
        for i, prompt in enumerate(s["prompts"]):
            if ctx.cancelled():
                return
            t0 = time.time()
            outs = await ctx.run(build(ui, info, files, prompt, s["seed"] + i, f"burrow-anima/{job['id']}-{i}"),
                                 f"Anima Turbo: picture {i + 1} of {len(s['prompts'])}")
            pics = [o for o in outs if str(o.get("filename", "")).lower().endswith((".png", ".jpg", ".webp"))]
            if not pics:
                raise JobError("The engine finished but no picture came out.", "no_output")
            img = _save(pics[0], prompt, {"trial": "anima", "model_name": "Anima Turbo", "seed": s["seed"] + i,
                                          "took_s": round(time.time() - t0, 1)})
            pairs.append({"prompt": prompt, "anima": img["id"], "anima_s": round(time.time() - t0, 1)})
        got = {**results(), "pairs": pairs, "at": time.time(), "job": job["id"]}
        db.set_setting(KEY, got)
        job.update(result=got)
        _draw_current(pairs)
    return run


def _draw_current(pairs: list[dict[str, Any]]) -> None:
    """The same prompts with your current anime model, through the normal picture queue (after the trial)."""
    from . import images
    m = current_model()
    if not m:
        return
    from . import pictures
    for i, pair in enumerate(pairs):
        try:
            p = pictures.job_params({"settings": {"picture_model": m["id"]}}, pair["prompt"], "")
            job = images.manager.start({**p, "batch": 1, "anima_pair": i})
            pair["current_job"] = job["id"]
        except Exception as e:  # noqa: BLE001
            pair["current_error"] = str(e)[:200]
    db.set_setting(KEY, {**results(), "pairs": pairs, "current_name": m["name"]})


def on_picture_job(job: dict[str, Any]) -> None:
    """A picture of the trial with your current model finished: put it next to Anima's."""
    i = job.get("params", {}).get("anima_pair")
    if i is None or job.get("state") != "done" or not job.get("images"):
        return
    r = results()
    pairs = r.get("pairs") or []
    if 0 <= int(i) < len(pairs) and pairs[int(i)].get("current_job") == job["id"]:
        pairs[int(i)]["current"] = job["images"][0]["id"]
        db.set_setting(KEY, {**r, "pairs": pairs})


def start() -> dict[str, Any]:
    s = {"prompts": PROMPTS, "seed": random.randint(0, 2**31)}
    job = manager.start(KIT, s, _runner(s), "Anima Turbo trial")
    db.set_setting(KEY, {"pairs": [], "at": time.time()})
    return job


def remove() -> dict[str, Any]:
    """Remove the trial's files (and say so in the picks)."""
    removed = 0
    for k in KIT.files:
        m = KIT.find(k)
        if m and not (k == "vae" and any("qwen_image_vae" in str(x.get("files")) for x in db.list_models("vae")
                                         if x["id"] != m["id"])):
            (config.kind_dir(m["kind"]) / m["files"][0]).unlink(missing_ok=True)
            db.delete_model(m["id"])
            removed += 1
    db.set_setting(KEY, {**results(), "decision": "removed", "decided_at": time.time()})
    return {"removed": removed, **status()}


def _register() -> None:
    from . import images
    if on_picture_job not in images.manager.listeners:
        images.manager.listeners.append(on_picture_job)


_register()


@router.get("/api/anima")
def api_status() -> dict[str, Any]:
    return status()


@router.post("/api/anima/install")
async def api_install() -> dict[str, Any]:
    await resolve_paths()
    return {"started": KIT.install(), **status()}


@router.post("/api/anima/start")
def api_start() -> dict[str, Any]:
    try:
        return start()
    except JobError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/anima/keep")
def api_keep() -> dict[str, Any]:
    db.set_setting(KEY, {**results(), "decision": "kept", "decided_at": time.time()})
    return status()


@router.post("/api/anima/remove")
def api_remove() -> dict[str, Any]:
    return remove()


@router.get("/api/anima/jobs")
def api_jobs() -> list[dict[str, Any]]:
    return manager.list("anima")

