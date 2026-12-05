"""v0.64.0 Import a ComfyUI workflow without nodes.

Someone shares a ComfyUI workflow (a .json file). Drop it on the Pictures page: Burrow reads it and turns it into a
simple form with the parts you'd change (the prompt, things to avoid, size, steps, seed, how strong a LoRA is, a
starting picture), and names any model files you don't have yet. You fill in the form and press Make; you never see
a node.

Runs like every other picture-engine job: one at a time, after the pictures already in line, with the usual graphics
card and RAM checks, so it can't freeze the PC.
"""

from __future__ import annotations

import copy
import json
import random
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import comfy, config, db
from .engine_jobs import Context, JobError, Kit, manager, output_path, register

router = APIRouter()
MAX_RECIPES = 60
MB = 1024 * 1024

# Widget names for common nodes, to read workflows saved the normal way (not "Export (API)").
WIDGETS: dict[str, list[str]] = {
    "CheckpointLoaderSimple": ["ckpt_name"],
    "CLIPTextEncode": ["text"],
    "KSampler": ["seed", "control_after_generate", "steps", "cfg", "sampler_name", "scheduler", "denoise"],
    "KSamplerAdvanced": ["add_noise", "noise_seed", "control_after_generate", "steps", "cfg", "sampler_name", "scheduler",
                         "start_at_step", "end_at_step", "return_with_leftover_noise"],
    "EmptyLatentImage": ["width", "height", "batch_size"],
    "EmptySD3LatentImage": ["width", "height", "batch_size"],
    "VAEDecode": [], "VAEEncode": [], "VAELoader": ["vae_name"], "SaveImage": ["filename_prefix"], "PreviewImage": [],
    "LoraLoader": ["lora_name", "strength_model", "strength_clip"], "LoraLoaderModelOnly": ["lora_name", "strength_model"],
    "LoadImage": ["image", "upload"], "UNETLoader": ["unet_name", "weight_dtype"], "CLIPLoader": ["clip_name", "type"],
    "DualCLIPLoader": ["clip_name1", "clip_name2", "type"], "CLIPSetLastLayer": ["stop_at_clip_layer"],
    "FluxGuidance": ["guidance"], "ImageScale": ["upscale_method", "width", "height", "crop"],
    "LatentUpscaleBy": ["upscale_method", "scale_by"], "ImageScaleBy": ["upscale_method", "scale_by"],
    "UpscaleModelLoader": ["model_name"], "ImageUpscaleWithModel": [], "ConditioningCombine": [],
    "ModelSamplingDiscrete": ["sampling", "zsnr"], "ModelSamplingSD3": ["shift"], "ModelSamplingAuraFlow": ["shift"],
}
FILE_INPUTS = {"ckpt_name": "checkpoint", "lora_name": "lora", "vae_name": "vae", "unet_name": "diffusion_model",
               "clip_name": "text_encoder", "clip_name1": "text_encoder", "clip_name2": "text_encoder",
               "model_name": "checkpoint"}
SAMPLERS = ("KSampler", "KSamplerAdvanced")


class RecipeError(HTTPException):
    def __init__(self, msg: str):
        super().__init__(400, msg)


def to_api(data: dict[str, Any]) -> dict[str, Any]:
    """Either format → the API format ComfyUI runs: {id: {class_type, inputs}}."""
    if all(isinstance(v, dict) and "class_type" in v for v in data.values()) and data:
        return copy.deepcopy(data)
    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        raise RecipeError("That isn't a ComfyUI workflow file.")
    links = {lk[0]: lk for lk in data.get("links") or [] if isinstance(lk, list) and len(lk) >= 5}
    out: dict[str, Any] = {}
    unknown = sorted({n.get("type", "?") for n in nodes if n.get("type") not in WIDGETS and n.get("mode") != 4
                      and n.get("type") not in ("Note", "MarkdownNote", "Reroute", "PrimitiveNode")})
    if unknown:
        raise RecipeError("Burrow can read this workflow if it's saved the other way. In ComfyUI: open the workflow, "
                          "click the menu (Workflow), choose Export (API), and drop that file here instead. "
                          f"(Nodes it couldn't read: {', '.join(unknown[:8])})")
    for n in nodes:
        if n.get("type") in ("Note", "MarkdownNote", "Reroute", "PrimitiveNode") or n.get("mode") == 4:
            continue
        inputs: dict[str, Any] = {}
        names = [w for w in WIDGETS[n["type"]]]
        vals = list(n.get("widgets_values") or [])
        for name, val in zip(names, vals):
            if name not in ("control_after_generate", "upload"):
                inputs[name] = val
        for inp in n.get("inputs") or []:
            lk = links.get(inp.get("link"))
            if lk:
                inputs[inp["name"]] = [str(lk[1]), lk[2]]
        out[str(n["id"])] = {"class_type": n["type"], "inputs": inputs}
    return out


def _linked_to(api: dict[str, Any], nid: str) -> list[tuple[str, str]]:
    """(node id, input name) pairs that take this node's output."""
    return [(k, name) for k, v in api.items() for name, val in (v.get("inputs") or {}).items()
            if isinstance(val, list) and len(val) == 2 and str(val[0]) == nid]


def fields(api: dict[str, Any]) -> list[dict[str, Any]]:
    """The parts of a workflow worth changing, as simple form fields."""
    out: list[dict[str, Any]] = []
    for nid, node in sorted(api.items(), key=lambda kv: str(kv[0])):
        c, ins = node.get("class_type"), node.get("inputs") or {}
        if c == "CLIPTextEncode" and isinstance(ins.get("text"), str):
            used = {name for _, name in _linked_to(api, nid)}
            neg = "negative" in used and "positive" not in used
            out.append({"node": nid, "input": "text", "kind": "text", "value": ins["text"],
                        "label": "Things to avoid" if neg else "What to draw"})
        elif c in SAMPLERS:
            seed_key = "seed" if "seed" in ins else "noise_seed"
            for key, label, kind in ((seed_key, "Seed (-1 = new each time)", "seed"), ("steps", "Steps", "int"),
                                     ("cfg", "How closely it follows the words", "float"), ("denoise", "How much it changes the picture", "float")):
                if key in ins and not isinstance(ins[key], list):
                    out.append({"node": nid, "input": key, "kind": kind, "value": ins[key], "label": label})
        elif c in ("EmptyLatentImage", "EmptySD3LatentImage"):
            for key, label in (("width", "Width"), ("height", "Height"), ("batch_size", "How many")):
                if key in ins and not isinstance(ins[key], list):
                    out.append({"node": nid, "input": key, "kind": "int", "value": ins[key], "label": label})
        elif c in ("LoraLoader", "LoraLoaderModelOnly") and "strength_model" in ins:
            out.append({"node": nid, "input": "strength_model", "kind": "float", "value": ins["strength_model"],
                        "label": f"Strength of {Path(str(ins.get('lora_name', 'the LoRA'))).stem}"})
        elif c == "LoadImage":
            out.append({"node": nid, "input": "image", "kind": "image", "value": "", "label": "Starting picture"})
        elif c == "FluxGuidance" and "guidance" in ins:
            out.append({"node": nid, "input": "guidance", "kind": "float", "value": ins["guidance"], "label": "Guidance"})
    return out


def _have(kind: str, name: str) -> Path | None:
    if not name:
        return None
    for k in ([kind] + [x for x in config.KIND_DIRS if x != kind]):
        p = config.kind_dir(k) / name
        if p.exists():
            return p
        hits = list(config.kind_dir(k).rglob(Path(name).name))
        if hits:
            return hits[0]
    return None


def model_files(api: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for node in api.values():
        for key, val in (node.get("inputs") or {}).items():
            if key in FILE_INPUTS and isinstance(val, str) and val:
                p = _have(FILE_INPUTS[key], val)
                out.append({"file": val, "kind": FILE_INPUTS[key], "have": bool(p),
                            "size_mb": round(p.stat().st_size / MB) if p else 0})
    return out


def _all() -> list[dict[str, Any]]:
    return list(db.get_setting("comfy_workflows", []) or [])


def get(rid: str) -> dict[str, Any]:
    r = next((x for x in _all() if x["id"] == rid), None)
    if not r:
        raise HTTPException(404, "That recipe isn't there any more.")
    return r


def save(name: str, raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise RecipeError("That file isn't readable JSON.") from None
    if not isinstance(raw, dict):
        raise RecipeError("That isn't a ComfyUI workflow file.")
    api = to_api(raw)
    if not any(n.get("class_type") in ("SaveImage", "PreviewImage") for n in api.values()):
        raise RecipeError("This workflow doesn't make a picture (it has no Save Image step), so Burrow can't run it.")
    rec = {"id": uuid.uuid4().hex[:12], "name": (name.strip() or "Imported workflow")[:80], "workflow": api,
           "fields": fields(api), "files": model_files(api), "created_at": time.time()}
    db.set_setting("comfy_workflows", [*_all(), rec][-MAX_RECIPES:])
    return rec


def _fill(rec: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    api = copy.deepcopy(rec["workflow"])
    for f in rec["fields"]:
        key = f"{f['node']}.{f['input']}"
        v = values.get(key, f["value"])
        if f["kind"] == "seed":
            v = random.randint(0, 2**48) if int(v if v not in ("", None) else -1) < 0 else int(v)
        elif f["kind"] == "int":
            v = max(1, min(int(v), 4096))
        elif f["kind"] == "float":
            v = float(v)
        elif f["kind"] == "image":
            if not v:
                raise JobError("This one needs a starting picture. Add one first.", "missing_init")
            if not (config.COMFY_WORK_DIR / "input" / str(v)).exists():
                raise JobError("The starting picture is missing. Add it again.", "missing_init")
        api[f["node"]]["inputs"][f["input"]] = v
    for node in api.values():  # this PC's copy of each model file, wherever it lives
        for key, val in (node.get("inputs") or {}).items():
            if key in FILE_INPUTS and isinstance(val, str):
                p = _have(FILE_INPUTS[key], val)
                if p:
                    try:
                        node["inputs"][key] = str(p.relative_to(config.kind_dir(FILE_INPUTS[key])))
                    except ValueError:
                        node["inputs"][key] = p.name
    return api


def _need(params: dict[str, Any]) -> dict[str, int]:
    rec = params.get("_rec") or {}
    size = sum(f.get("size_mb", 0) for f in model_files(rec.get("workflow") or {}))
    px = 1024 * 1024
    for n in (rec.get("workflow") or {}).values():
        ins = n.get("inputs") or {}
        if n.get("class_type") in ("EmptyLatentImage", "EmptySD3LatentImage"):
            try:
                px = int(ins.get("width", 1024)) * int(ins.get("height", 1024)) * int(ins.get("batch_size", 1))
            except (TypeError, ValueError):
                pass
    need = int(size + 1500 + px / (1024 * 1024) * 1200)
    return {"need_mb": need, "min_mb": need}


KIT = register(Kit("recipe", "Imported workflow", {}, need_mb=_need, ram_mb=6000,
                   about="A ComfyUI workflow you imported, run as a simple form."))


async def _run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
    rec = job["params"]["_rec"]
    api = _fill(rec, job["params"].get("values") or {})
    try:
        outs = await ctx.run(api, "Making it")
    except comfy.ComfyError as e:
        msg = str(e)
        if "not found" in msg.lower() or "does not exist" in msg.lower() or "class_type" in msg:
            raise JobError("This workflow needs add-on nodes or model files the picture engine doesn't have: "
                           f"{msg[:300]}", "missing_nodes") from e
        raise
    saved = []
    for o in outs:
        src = output_path(o)
        if not src.exists() or src.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{src.suffix}"
        dest = config.GALLERY_DIR / name
        shutil.move(str(src), dest)
        from .images import png_size
        w, h = png_size(dest)
        prompt = next((f["value"] for f in rec["fields"] if f["kind"] == "text"), "")
        prompt = (job["params"].get("values") or {}).get(next((f"{f['node']}.{f['input']}" for f in rec["fields"]
                                                                if f["kind"] == "text"), ""), prompt)
        saved.append(db.add_image(name, w or 0, h or 0, str(prompt)[:4000], {"recipe": rec["name"]})["id"])
    if not saved:
        raise JobError("The workflow ran but made no picture.", "no_output")
    job["result"] = {"images": saved}


# ---------------------------------------------------------------------------------------------- API

class ImportIn(BaseModel):
    name: str = Field("", max_length=120)
    workflow: Any


@router.post("/api/recipes")
def api_import(body: ImportIn) -> dict[str, Any]:
    return save(body.name, body.workflow)


@router.get("/api/recipes")
def api_list() -> list[dict[str, Any]]:
    return [{**{k: v for k, v in r.items() if k != "workflow"}, "files": model_files(r["workflow"])} for r in _all()]


@router.delete("/api/recipes/{rid}")
def api_delete(rid: str) -> dict[str, bool]:
    db.set_setting("comfy_workflows", [r for r in _all() if r["id"] != rid])
    return {"ok": True}


class RunIn(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


@router.post("/api/recipes/{rid}/run")
async def api_run(rid: str, body: RunIn) -> dict[str, Any]:
    rec = get(rid)
    missing = [f["file"] for f in model_files(rec["workflow"]) if not f["have"]]
    if missing:
        raise HTTPException(409, "Get these model files first (Models → Image models, or Civitai): " + ", ".join(missing[:6]))
    _fill(rec, body.values)  # check the form before it waits in line
    job = manager.start(KIT, {"_rec": rec, "values": body.values}, _run, label=rec["name"])
    return {k: v for k, v in job.items() if k != "params"}


@router.get("/api/recipes/jobs/{jid}")
def api_job(jid: str) -> dict[str, Any]:
    j = manager.get(jid)
    if not j:
        raise HTTPException(404, "Job not found")
    return {k: v for k, v in j.items() if k != "params"}


@router.post("/api/recipes/jobs/{jid}/cancel")
def api_cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}
