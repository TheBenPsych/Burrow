"""Picture to 3D models (v0.99.0, batch 20 idea 4; plan in docs/plans/image-to-3d.md).

- **TRELLIS.2** (Microsoft, MIT licence): one picture in, a 3D model with its own colours (textures) out. It runs the
  picture engine's own template (templates.py) with its switch set to TRELLIS.2, so node names and settings always
  match the engine. The background is cut out inside the workflow with BiRefNet v2.
- **Hunyuan3D 2.1** (what Burrow had): shape only, coloured by Burrow from the picture. Its licence doesn't cover the
  EU, UK or South Korea, so TRELLIS.2 is the one Burrow suggests.
- **Detail pass (Direct3D-V3 1.1)**: sharpens the rough shape either model makes, from the same picture. It runs the
  engine's own Direct3D-V3 template when the engine has one (newer engines); its files are the ones that template
  names, fetched from Comfy-Org/Direct3D-v3.

You pick which model to install (like picture models). Each is used only through Burrow's usual memory and RAM checks.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

from . import comfy, config, templates
from .engine_jobs import Context, JobError, Kit, register

TRELLIS_TEMPLATE = "3d_pixal3d_trellis2_image_to_model.json"
DETAIL_REPO = "Comfy-Org/Direct3D-v3"

TRELLIS = register(Kit(
    "trellis2", "TRELLIS.2 (picture to 3D, with colours)",
    {"model": {"repo": "Comfy-Org/TRELLIS.2", "path": "diffusion_models/trellis_2_int8_convrot.safetensors",
               "kind": "diffusion_model", "size_mb": 4300, "label": "TRELLIS.2 (int8)"},
     "shape_vae": {"repo": "Comfy-Org/Pixal3D", "path": "vae/trellis_2_shape_vae_bf16.safetensors", "kind": "vae",
                   "size_mb": 600, "label": "TRELLIS.2 shape decoder"},
     "texture_vae": {"repo": "Comfy-Org/Pixal3D", "path": "vae/trellis_2_texture_vae_bf16.safetensors", "kind": "vae",
                     "size_mb": 600, "label": "TRELLIS.2 colour decoder"},
     "dino": {"repo": "Comfy-Org/Pixal3D", "path": "clip_vision/dino_v3_L_naf_fp32.safetensors", "kind": "clip_vision",
              "size_mb": 1250, "label": "DINOv3 picture reader"},
     "cut": {"repo": "Comfy-Org/BiRefNet-v2", "path": "background_removal/birefnet_v2_dis5k_bf16.safetensors",
             "kind": "background_removal", "size_mb": 625, "label": "BiRefNet v2 cut-out"}},
    licence="TRELLIS.2 is MIT licensed: free for anything, everywhere.",
    need_mb=lambda p: {"need_mb": 16000, "min_mb": 11000}, ram_mb=9000,
    about="Turns one picture into a 3D model with its colours, for spinning around, games and 3D printing."))

MODELS = {
    "trellis2": {"label": "TRELLIS.2", "best": "Best for most: colours included, free licence everywhere."},
    "hunyuan21": {"label": "Hunyuan3D 2.1", "best": "Shape only (Burrow colours it). Not licensed in the EU, UK or South Korea."},
}


def _kit(model: str) -> Kit:
    from .figure import FIGURE
    return TRELLIS if model == "trellis2" else FIGURE


def pick_model(want: str = "") -> str:
    if want in MODELS:
        return want
    if TRELLIS.ready():
        return "trellis2"
    return "hunyuan21"


def models_status() -> list[dict[str, Any]]:
    return [{**_kit(k).status(), **m, "key": k} for k, m in MODELS.items()]


# ---------------- TRELLIS.2 ----------------

def set_page(ui: dict[str, Any], title: str, value: Any) -> bool:
    """Change the first widget value of a page node by its title (e.g. the "Switch to Trellis2" yes/no)."""
    import re
    for n in ui.get("nodes") or []:
        if re.search(title, n.get("title") or "", re.I) and isinstance(n.get("widgets_values"), list) and n["widgets_values"]:
            n["widgets_values"][0] = value
            return True
    return False


def _save_classes(info: dict[str, Any]) -> list[str]:
    return [c for c, v in info.items() if (v or {}).get("output_node") and (c.startswith("Save3D") or c == "SaveGLB")]


def build_trellis(ui: dict[str, Any], info: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    ui = json.loads(json.dumps(ui))
    if not set_page(ui, r"switch to trellis", True):
        raise JobError("The engine's TRELLIS.2 workflow changed. Update Burrow and try again.", "old_engine")
    set_page(ui, r"remove background", True)
    api = templates.to_api(ui, info, keep=_save_classes(info))
    f = s["files"]
    templates.set_input(api, s["image"], "image", cls="LoadImage")
    templates.set_input(api, f["model"], "unet_name", cls="UNETLoader")
    templates.set_input(api, f["cut"], "bg_removal_name", cls="LoadBackgroundRemovalModel")
    for nid in templates.find(api, "VAELoader"):
        cur = str(api[nid]["inputs"].get("vae_name", ""))
        api[nid]["inputs"]["vae_name"] = f["texture_vae"] if "texture" in cur else f["shape_vae"]
    for nid in templates.find(api, "CLIPVisionLoader"):
        api[nid]["inputs"]["clip_name"] = f["dino"]
    for i, nid in enumerate(templates.find(api, "KSampler")):
        api[nid]["inputs"]["seed"] = int(s["seed"]) + i
    for nid in templates.find(api):
        if "filename_prefix" in api[nid]["inputs"] and api[nid]["class_type"] in _save_classes(info):
            api[nid]["inputs"]["filename_prefix"] = s["prefix"]
    return templates.strip_meta(api)


async def trellis_workflow(s: dict[str, Any]) -> dict[str, Any]:
    try:
        ui = await templates.load(TRELLIS_TEMPLATE)
    except templates.TemplateError as e:
        raise JobError(str(e), "old_engine") from e
    return build_trellis(ui, await comfy.manager.object_info_all(), s)


# ---------------- the detail pass (Direct3D-V3) ----------------

def detail_template() -> Path | None:
    for d in templates._template_dirs():
        hits = sorted(d.glob("*direct3d*.json"))
        if hits:
            return hits[0]
    return None


def detail_files(ui: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The model files the detail-pass template loads, as a kit's file list."""
    folder = {"UNETLoader": ("diffusion_model", "diffusion_models"), "CLIPVisionLoader": ("clip_vision", "clip_vision"),
              "VAELoader": ("vae", "vae")}
    out: dict[str, dict[str, Any]] = {}
    def walk(g: dict[str, Any]) -> None:
        for n in g.get("nodes") or []:
            vals = n.get("widgets_values")
            if n.get("type") in folder and isinstance(vals, list) and vals and str(vals[0]).endswith(".safetensors"):
                kind, sub = folder[n["type"]]
                name = Path(str(vals[0])).name
                out[name] = {"repo": DETAIL_REPO, "path": f"{sub}/{name}", "kind": kind, "size_mb": 1600,
                             "label": f"Direct3D-V3 ({name})"}
    walk(ui)
    for sg in (ui.get("definitions") or {}).get("subgraphs") or []:
        walk(sg)
    return out


_detail_kit: Kit | None = None


def detail_kit() -> Kit | None:
    global _detail_kit
    p = detail_template()
    if not p:
        return None
    if _detail_kit is None:
        files = detail_files(json.loads(p.read_text("utf-8")))
        if not files:
            return None
        _detail_kit = register(Kit("direct3d", "Detail pass (Direct3D-V3)", files, licence="Direct3D-V3 is MIT licensed.",
                                   need_mb=lambda p: {"need_mb": 9000, "min_mb": 7000}, ram_mb=6000,
                                   about="Sharpens the rough 3D shape so printed models come out cleaner."))
    return _detail_kit


def detail_ready() -> bool:
    k = detail_kit()
    return bool(k and k.ready())


def detail_status() -> dict[str, Any]:
    k = detail_kit()
    if not k:
        return {"available": False, "why": "Needs a newer picture engine (Settings → Updates)."}
    return {"available": True, **k.status()}


async def install_detail() -> list[dict[str, Any]]:
    k = detail_kit()
    if not k:
        raise JobError("The picture engine doesn't have the detail pass yet. Update Burrow's picture engine first.",
                       "old_engine")
    from . import hf
    try:  # the repo's own folders, when it can be reached
        tree = await asyncio.wait_for(hf.repo_tree(DETAIL_REPO), 15)
        paths = {Path(t["path"]).name: t["path"] for t in tree if isinstance(t, dict) and t.get("path")}
        for name, f in k.files.items():
            if name in paths:
                f["path"] = paths[name]
    except Exception:  # noqa: BLE001 - keep the usual folder names
        pass
    return k.install()


async def detail_pass(ctx: Context, glb: Path, s: dict[str, Any]) -> None:
    """Run the Direct3D-V3 template on the rough shape and the picture; the GLB is replaced by the sharper one."""
    k = detail_kit()
    p = detail_template()
    if not k or not p or not k.ready():
        raise JobError("the detail pass isn't installed", "missing_files")
    info = await comfy.manager.object_info_all()
    ui = json.loads(p.read_text("utf-8"))
    api = templates.to_api(ui, info, keep=_save_classes(info))
    inp = config.COMFY_WORK_DIR / "input"
    (inp / "3d").mkdir(parents=True, exist_ok=True)
    mesh_name = f"burrow-{glb.stem}.glb"
    shutil.copy(glb, inp / "3d" / mesh_name)
    pic = f"d3d-{glb.stem}.png"
    from .figure import _picture
    shutil.copy(_picture(s["image_id"])[1], inp / pic)
    try:
        templates.set_input(api, pic, "image", cls="LoadImage")
        files = k.file_names()
        for nid, n in api.items():
            cls = n["class_type"]
            if cls.startswith("Load3D"):
                first = next(iter(n["inputs"]), None)
                if first:
                    n["inputs"][first] = f"3d/{mesh_name}"
            for key in ("unet_name", "clip_name", "vae_name"):
                cur = Path(str(n["inputs"].get(key, ""))).name
                if cur in files:
                    n["inputs"][key] = files[cur]
            if "filename_prefix" in n["inputs"] and cls in _save_classes(info):
                n["inputs"]["filename_prefix"] = f"burrow-3d/{glb.stem}-detail"
        from .engine_jobs import output_path
        outs = await ctx.run(templates.strip_meta(api), "Sharpening the shape")
        got = [o for o in outs if str(o.get("filename", "")).lower().endswith(".glb")]
        if not got or not output_path(got[0]).exists():
            raise JobError("no sharper shape came out", "no_output")
        shutil.move(str(output_path(got[0])), glb)
    finally:
        (inp / "3d" / mesh_name).unlink(missing_ok=True)
        (inp / pic).unlink(missing_ok=True)
