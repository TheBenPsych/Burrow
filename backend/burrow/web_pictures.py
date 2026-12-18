"""Image models, finding them, making pictures and the gallery. Moved out of main.py in v0.98.0 (batch 20, 10) so each part is easier to change safely.
main.py includes this router before the web UI's catch-all page."""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import mimetypes
import os
import random
import re
import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import artifacts, civitai, comfy, config, db, downloads, faces, families, fit, gpu, hf, images, jobswitch, llm
from . import pngmeta, pose, recommend, safetensors_info, storage, tagger, updater, warm
from . import archs, desktop, host, lineage, startup
from . import bestmodel, looktune, resume, toolfix, usuals
from . import attachments, autoupdate, calc, chatfirst, helpful, coder, coding, compare, connectors, docmake, helper, importer, meaning, miniapp, modes, prompts, quickopen, skills, styles, openai_api, sampling, tls, video, websearch, writing, you
from . import browse, crashlog, designer, folder, gameart, gameart_more, mctest, sharepack, storypack
from . import backup, backupfolder, colorize, comic, editor, engine_jobs, keeper, music, novel, talk, figure, story_clips, storymap, voice_plus, guard, busy, cards, lettering, cleanup, diag, image_tools, known, lock, phone, pictures, story, training, upkeep, voice
from . import autolog, autopilot, catalog, doctor, fixit, safeupdate, selfheal, selftest
from . import modeltest, projectcheck, selfcheck, selfhelp
from . import agent, goals, inbox, learn, storypilot
from . import smarts
from . import ahead, avstudio, bridges, design, three, mc, mcserver, gamemaker, apps, dupes, everyday, faster, feel, flows, learning, msgbox, notify, recipes, reuse, scanner, speedup, speedwatch, studio, threads, tidy, tuneup
from . import usage
from . import health as healthcheck
from . import context as ctxm
from .vram import RoomError, swapper
from . import watch as _watch
from . import subs as _subs
from . import askall as _askall

from fastapi import APIRouter

router = APIRouter()

from .main import _404  # noqa: E402 - main has these by the time it imports this file
from .web_settings import online_checks  # noqa: E402


def scan_image_models() -> int:
    """Register .safetensors (and GGUF picture model) files copied into the image model folders by hand, and forget
    deleted ones."""
    known = {(m["kind"], m["files"][0]) for kind in config.IMAGE_KINDS for m in db.list_models(kind)}
    added = 0
    for kind in config.IMAGE_KINDS:
        folder = config.kind_dir(kind)
        found = sorted(folder.glob("*.safetensors"))
        if kind in ("diffusion_model", "checkpoint"):
            found += sorted(folder.glob("*.gguf"))  # v0.88: GGUF picture models
        for p in found:
            if (kind, p.name) in known:
                continue
            info = safetensors_info.inspect(p)
            real = kind
            if kind in ("checkpoint", "diffusion_model") and info["kind"] in ("checkpoint", "diffusion_model"):
                real = info["kind"]
            if real != kind:  # wrong folder: ComfyUI needs it in the right one
                target = config.kind_dir(real) / p.name
                if target.exists():
                    continue
                p.rename(target)
                p = target
            meta = {k: v for k, v in info.items() if k != "kind" and v not in ("", None)}
            db.upsert_model({"id": downloads.model_id_for("local", f"{real}/{p.stem}"), "kind": real, "repo": "local",
                             "name": p.stem, "files": [p.name], "size_bytes": p.stat().st_size, "meta": meta})
            added += 1
    for kind in config.IMAGE_KINDS:
        for m in db.list_models(kind):
            if not (config.kind_dir(kind) / m["files"][0]).exists():
                db.delete_model(m["id"])
    return added


def _image_model_out(m: dict[str, Any]) -> dict[str, Any]:
    meta = m.get("meta") or {}
    fam = families.family_info(meta.get("family", ""))
    t = lineage.tree(m)
    out = {**m, "family": meta.get("family", ""), "family_label": fam["label"] if fam else "Unknown type",
           "supported": bool(fam), "tree": t, "tree_label": lineage.label(t)}
    if m["kind"] == "lora":  # v0.51: the model a trained look was made on, so the Images page can say how well it fits
        base = lineage.trained_base(m)
        out["base_id"] = base["id"] if base else ""
    if m["kind"] in ("checkpoint", "diffusion_model") and fam:
        d = families.defaults_for(m)
        missing = images.missing_helpers(meta["family"], m)
        est = families.estimate_mb(meta["family"], m["size_bytes"], 0, 0, d["width"], d["height"], 1)
        if m["kind"] == "diffusion_model":
            te = [images.find_helper(k) for k in fam["helpers"] if families.HELPERS[k]["kind"] == "text_encoder"]
            te_b = max([h["size_bytes"] for h in te if h] or [0])
            est = families.estimate_mb(meta["family"], m["size_bytes"], te_b, 0, d["width"], d["height"], 1)
        out["negative"] = bool(fam["negative"]) or families.variant_of(m) == "base"  # v0.88: full Z-Image
        out.update(defaults=d, presets=families.size_presets(meta["family"]), missing_helpers=missing,
                   helper_labels=[families.HELPERS[k]["label"] for k in missing], **est)
    return out


@router.get("/api/image-models")
def list_image_models() -> list[dict[str, Any]]:
    # video models and video LoRAs live on the Video page (they can't draw pictures)
    return [_image_model_out(m) for kind in config.IMAGE_KINDS for m in db.list_models(kind)
            if not video.is_video_model(m) and not editor.is_edit_model(m) and not engine_jobs.is_kit_file(m)
            and not (m.get("meta") or {}).get("save_of")]  # v0.53.0: a training run's saves show on its own page


@router.post("/api/image-models/scan")
def rescan_image_models() -> dict[str, Any]:
    return {"added": scan_image_models(), "models": list_image_models()}


class ImageModelPatch(BaseModel):
    family: str | None = None
    trained_words: list[str] | None = None


@router.patch("/api/image-models/{mid}")
def patch_image_model(mid: str, p: ImageModelPatch) -> dict[str, Any]:
    m = db.get_model(mid)
    if not m or m["kind"] == "llm":
        raise _404("Model not found")
    meta = dict(m.get("meta") or {})
    if p.family is not None:
        if p.family and p.family not in families.FAMILIES:
            raise HTTPException(400, "Unknown model type")
        meta["family"] = p.family
    if p.trained_words is not None:
        meta["trained_words"] = [w.strip() for w in p.trained_words if w.strip()][:30]
    db.update_model_meta(mid, meta)
    return _image_model_out(db.get_model(mid))  # type: ignore[arg-type]


@router.get("/api/image-models/updates")
async def image_model_updates(auto: bool = False) -> dict[str, Any]:
    """Newer versions of your image models on Civitai / Hugging Face, and whether they still fit your GPU."""
    if auto and online_checks() != "all":
        return {}
    budget = fit.total_budget_mb(gpu.status())
    results: dict[str, Any] = {}
    civ_cache: dict[int, Any] = {}
    trees: dict[str, Any] = {}
    for kind in config.IMAGE_KINDS:
        for m in db.list_models(kind):
            meta = m.get("meta") or {}
            try:
                if meta.get("source") == "civitai" and meta.get("civitai_model"):
                    cid = int(meta["civitai_model"])
                    if cid not in civ_cache:
                        civ_cache[cid] = await civitai.model(cid, anonymous=True)
                    item = civ_cache[cid]
                    newest = item["versions"][0] if item["versions"] else None
                    if not newest or newest["id"] == meta.get("civitai_version") or not newest["files"]:
                        results[m["id"]] = {"update": False}
                        continue
                    if any((x.get("meta") or {}).get("civitai_version") == newest["id"]
                           for k2 in config.IMAGE_KINDS for x in db.list_models(k2)):
                        results[m["id"]] = {"update": False, "have_newer": True}
                        continue
                    f = newest["files"][0]
                    fam = meta.get("family") or newest["family"]
                    need = families.estimate_mb(fam, f["size_bytes"], 0, 0, 1024, 1024, 1)["need_mb"] \
                        if kind in ("checkpoint", "diffusion_model") and fam in families.FAMILIES else 0
                    results[m["id"]] = {
                        "update": True, "source": "civitai", "version_name": newest["name"],
                        "base_model": newest["base_model"], "size_bytes": f["size_bytes"], "need_mb": need,
                        "fit": fit.classify(need, budget) if need else "fits",
                        "civitai_model": cid, "civitai_version": newest["id"], "civitai_file": f["id"]}
                elif meta.get("source") == "hf" and m["file_oids"]:
                    if m["repo"] not in trees:
                        trees[m["repo"]] = await hf.repo_tree(m["repo"])
                    remote = {i["path"]: i for i in trees[m["repo"]] if i.get("type") == "file"}
                    path, oid = next(iter(m["file_oids"].items()))
                    r = remote.get(path)
                    if not r:
                        results[m["id"]] = {"update": False}
                        continue
                    roid = (r.get("lfs") or {}).get("oid") or r.get("oid")
                    size = (r.get("lfs") or {}).get("size") or r.get("size") or 0
                    results[m["id"]] = {"update": bool(roid and roid != oid), "source": "hf", "size_bytes": size,
                                        "fit": "fits", "need_mb": 0, "path": path, "oid": roid}
            except (civitai.CivitaiError, hf.HubError) as e:
                results[m["id"]] = {"update": False, "error": str(e)}
    return results


@router.post("/api/image-models/{mid}/update")
async def update_image_model(mid: str) -> dict[str, Any]:
    """One click: download the newer version; the old one is removed when the new one is safely in."""
    m = db.get_model(mid)
    if not m or m["kind"] == "llm":
        raise _404("Model not found")
    info = (await image_model_updates()).get(mid) or {}
    if not info.get("update"):
        raise HTTPException(409, "This model is already up to date.")
    if info["source"] == "civitai":
        return await start_image_download(ImageDownloadIn(
            source="civitai", civitai_model=info["civitai_model"], civitai_version=info["civitai_version"],
            civitai_file=info["civitai_file"], replaces=mid))
    # Hugging Face: same file, new contents
    downloads.delete_files(m)
    db.delete_model(mid)
    return downloads.manager.start_image(
        model_id=mid, source="hf", repo=m["repo"], name=m["name"],
        items=[{"url": downloads.hf_url(m["repo"], info["path"]), "dest": m["files"][0]}],
        size_bytes=info["size_bytes"], meta=m.get("meta") or {}, kind_hint=m["kind"], oids={info["path"]: info["oid"]})


@router.get("/api/image-options")
async def image_options() -> dict[str, Any]:
    samplers, schedulers = families.SAMPLERS, families.SCHEDULERS
    if comfy.manager.status()["state"] == "ready":
        try:
            ks = (await comfy.manager.object_info("KSampler")).get("input", {}).get("required", {})
            samplers = ks.get("sampler_name", [samplers])[0] or samplers
            schedulers = ks.get("scheduler", [schedulers])[0] or schedulers
        except Exception:  # noqa: BLE001
            pass
    return {
        "samplers": samplers, "schedulers": schedulers,
        "families": {k: {"label": v["label"], "negative": v["negative"], "presets": families.size_presets(k),
                         "defaults": v["defaults"]} for k, v in families.FAMILIES.items()},
        "helpers": {k: {"label": v["label"], "size_mb": v["size_mb"], "installed": bool(images.find_helper(k))}
                    for k, v in families.HELPERS.items()},
        "styles": families.STYLES,
    }


# ---------------- finding image models: Civitai + Hugging Face ----------------

@router.get("/api/image-hub/civitai")
async def civitai_search(q: str = "", kind: str = "checkpoint", sort: str = "popular", base: str = "",
                         cursor: str = "") -> dict[str, Any]:
    data = await civitai.search(q, kind, sort, base, cursor)
    installed = {m["id"] for kind_ in config.IMAGE_KINDS for m in db.list_models(kind_)}
    for item in data["items"]:
        for v in item["versions"]:
            for f in v["files"]:
                f["model_id"] = _civitai_model_id(item["id"], v["id"], f["id"])
                f["installed"] = f["model_id"] in installed
    return data


@router.get("/api/image-hub/hf")
async def hf_image_search(q: str = "", kind: str = "checkpoint", sort: str = "trending") -> list[dict[str, Any]]:
    return await hf.search_images(q, kind, sort)


@router.get("/api/image-hub/hf/repo")
async def hf_image_repo(repo: str) -> dict[str, Any]:
    data = await hf.image_repo_files(repo)
    installed = {m["id"] for kind_ in config.IMAGE_KINDS for m in db.list_models(kind_)}
    budget = fit.total_budget_mb(await asyncio.to_thread(gpu.status))
    data["budget_mb"] = budget
    for f in data["files"]:
        f["model_id"] = downloads.model_id_for(repo, f["path"])
        f["installed"] = f["model_id"] in installed
        f.update(image_file_fit(f, budget))
    # v0.88: the best file for this computer's graphics card: the biggest (best quality) one that fits, else the
    # smallest one (the least of it has to wait in normal RAM)
    models = [f for f in data["files"] if f["kind"] in ("checkpoint", "diffusion_model") and f.get("fit")]
    fits = [f for f in models if f["fit"] == "fits"]
    if len(models) > 1:
        # nothing fits whole: the text encoder can wait in RAM while the picture model works, so the biggest picture
        # model that fits on its own is next best
        alone = [f for f in models if f.get("alone_fits")]
        best = max(fits or alone, key=lambda f: f["size_bytes"]) if fits or alone \
            else min(models, key=lambda f: f["size_bytes"])
        best["best"] = True
    return data


def image_file_fit(f: dict[str, Any], budget: int) -> dict[str, Any]:
    """How a picture model file would run on this computer's graphics card: "fits", "slow" (only with part of it
    in normal RAM) or "too_big", with the VRAM it needs. Helpers and LoRAs get nothing."""
    fam_name = f.get("family") or ""
    fam = families.family_info(fam_name)
    if f.get("kind") not in ("checkpoint", "diffusion_model") or not fam or budget <= 0:
        return {}
    te = 0
    if f["kind"] == "diffusion_model":
        te = max([families.HELPERS[k]["size_mb"] * 1024 * 1024 for k in fam["helpers"]
                  if families.HELPERS[k]["kind"] == "text_encoder"] or [0])
    est = families.estimate_mb(fam_name, int(f.get("size_bytes") or 0), te, 0, fam["base"], fam["base"], 1)
    label = fit.classify(est["need_mb"], budget)
    if label == "too_big" and est["min_mb"] <= budget:
        label = "slow"
    alone = families.estimate_mb(fam_name, int(f.get("size_bytes") or 0), 0, 0, fam["base"], fam["base"], 1)
    return {"need_mb": est["need_mb"], "fit": "fits" if label == "tight" else label,
            "alone_fits": alone["need_mb"] <= budget}


def _civitai_model_id(model_id: Any, version_id: Any, file_id: Any) -> str:
    return f"civitai__{model_id}_{version_id}_{file_id}"


REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")  # owner/name on Hugging Face


def _safe_repo_path(path: str, endings: tuple[str, ...]) -> bool:
    """A file inside a Hugging Face repo that can't climb out of Burrow's model folder."""
    parts = path.split("/")
    return (bool(path) and len(path) < 400 and path.lower().endswith(endings) and "\\" not in path
            and not path.startswith("/") and all(p not in ("", ".", "..") for p in parts))


class ImageDownloadIn(BaseModel):
    source: str  # civitai | hf | helper
    civitai_model: int | None = None
    civitai_version: int | None = None
    civitai_file: int | None = None
    repo: str = ""
    path: str = ""
    size_bytes: int = 0
    family: str = ""
    kind: str = ""
    helper: str = ""
    oid: str = ""
    replaces: str = ""  # an older installed version this download should replace once it's done


def _safe_name(name: str) -> str:
    import re
    base = re.sub(r"[^A-Za-z0-9._ ()+-]+", "_", name.rsplit("/", 1)[-1]).strip(" .") or "model.safetensors"
    return base if base.lower().endswith((".safetensors", ".gguf")) else base + ".safetensors"


def _start_helper(key: str) -> dict[str, Any]:
    h = families.HELPERS.get(key)
    if not h:
        raise HTTPException(400, "Unknown helper")
    return downloads.manager.start_image(
        model_id=downloads.model_id_for(h["repo"], h["path"]), source="hf", repo=h["repo"], name=h["label"],
        items=[{"url": downloads.hf_url(h["repo"], h["path"]), "dest": h["file"]}],
        size_bytes=h["size_mb"] * 1024 * 1024, meta={"helper": key}, kind_hint=h["kind"])


@router.post("/api/image-downloads")
async def start_image_download(d: ImageDownloadIn) -> dict[str, Any]:
    if d.source == "helper":
        return _start_helper(d.helper)
    if d.source == "civitai":
        if not d.civitai_model:
            raise HTTPException(400, "Missing Civitai ids")
        item = await civitai.model(d.civitai_model)
        # no version/file given (one-click picks): the newest version's main file
        v = next((v for v in item["versions"] if v["id"] == d.civitai_version), None) if d.civitai_version \
            else (item["versions"][0] if item["versions"] else None)
        f = next((f for f in (v or {}).get("files", []) if f["id"] == d.civitai_file), None) if d.civitai_file \
            else ((v or {}).get("files") or [None])[0]
        if not v or not f or not f["download_url"]:
            raise HTTPException(404, "That file isn't on Civitai any more.")
        meta = {"source": "civitai", "civitai_model": item["id"], "civitai_version": v["id"],
                "version_name": v["name"], "base_model": v["base_model"], "family": v["family"],
                "trained_words": v["trained_words"], "preview": v["preview"] or item["preview"], "sha256": f["sha256"],
                "replaces": d.replaces, "maker_settings": v.get("maker_settings"),
                "suggested_strength": v.get("suggested_strength"), "adult": bool(item.get("nsfw"))}
        name = item["name"] if len(item["versions"]) < 2 else f"{item['name']} · {v['name']}"
        return downloads.manager.start_image(
            model_id=_civitai_model_id(item["id"], v["id"], f["id"]), source="civitai",
            repo=f"civitai/{item['id']}", name=name, items=[{"url": f["download_url"], "dest": _safe_name(f["name"])}],
            size_bytes=f["size_bytes"], meta=meta, kind_hint="lora" if item["type"] == "lora" else "")
    if d.source == "hf":
        if not REPO_RE.match(d.repo) or not _safe_repo_path(d.path, (".safetensors", ".gguf")):
            raise HTTPException(400, "Bad file")  # .safetensors and .gguf only: never older formats that can run code
        gguf_file = d.path.lower().endswith(".gguf")
        stem = d.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if gguf_file:  # v0.88: GGUF picture models are always the diffusion part on its own
            d.kind = "diffusion_model"
        return downloads.manager.start_image(
            model_id=downloads.model_id_for(d.repo, d.path), source="hf", repo=d.repo,
            name=f"{d.repo.split('/')[-1]} · {stem}" if stem.lower() not in d.repo.lower() else stem,
            items=[{"url": downloads.hf_url(d.repo, d.path), "dest": _safe_name(d.path)}],
            size_bytes=d.size_bytes, meta={"source": "hf", "family": d.family, "hf_path": d.path},
            kind_hint=d.kind if d.kind in config.IMAGE_KINDS else "", oids={d.path: d.oid} if d.oid else {})
    raise HTTPException(400, "Unknown source")


class HelpersIn(BaseModel):
    keys: list[str]


@router.post("/api/image-downloads/helpers")
async def start_helpers(h: HelpersIn) -> list[dict[str, Any]]:
    return [_start_helper(k) for k in h.keys if not images.find_helper(k)]


# ---------------- making pictures ----------------

class LoraIn(BaseModel):
    id: str
    strength: float = Field(0.8, ge=-4, le=4)
    enabled: bool = True


class PoseIn(BaseModel):
    """A ready-made pose (preset) or one read from a picture (people: 18 [x, y] shares or null each; aspect: w/h)."""
    preset: str = ""
    people: list[list[list[float] | None]] = Field([], max_length=6)
    aspect: float = Field(1.0, ge=0.2, le=5)


class ImageJobIn(BaseModel):
    model_id: str
    prompt: str = Field("", max_length=8000)
    negative: str = Field("", max_length=8000)
    width: int = Field(1024, ge=256, le=2048)
    height: int = Field(1024, ge=256, le=2048)
    batch: int = Field(1, ge=1, le=8)
    steps: int | None = Field(None, ge=1, le=150)
    cfg: float | None = Field(None, ge=0, le=30)
    sampler: str | None = None
    scheduler: str | None = None
    seed: int = Field(-1, ge=-1, le=2**53)
    clip_skip: int | None = Field(None, ge=1, le=12)
    guidance: float | None = Field(None, ge=0, le=30)
    shift: float | None = Field(None, ge=0, le=20)
    loras: list[LoraIn] = []
    init_image: str | None = None
    denoise: float | None = Field(None, ge=0.05, le=1)
    mask_image: str | None = None  # repaint only the white part of this mask (needs init_image)
    mask_grow: int = Field(8, ge=0, le=128)
    style: str | None = None
    character_ids: list[str] = Field([], max_length=3)
    people: str = Field("", max_length=60)
    tamer: bool = False
    # two or three people: "side" (left to right), "front0" / "front1" (that person in front of the other)
    layout: str = Field("", pattern=r"^(|side|front0|front1)$")
    pose: PoseIn | None = None  # the optional pose guide
    pose_strength: float | None = Field(None, ge=0.2, le=1.5)
    fix_people: bool | None = None  # repaint each person on their own after drawing (None: the setting)


@router.post("/api/images/jobs")
async def start_image_job(j: ImageJobIn) -> dict[str, Any]:
    if not j.prompt.strip() and not j.character_ids:
        raise HTTPException(400, "Describe the picture you want first.")
    if j.style and j.style not in families.STYLES:
        raise HTTPException(400, "Unknown style")
    if j.init_image and not images.INPUT_NAME_RE.match(j.init_image):
        raise HTTPException(400, "Bad starting picture")
    if j.mask_image and (not j.init_image or not images.INPUT_NAME_RE.match(j.mask_image)):
        raise HTTPException(400, "Bad painted area")
    allowed_s = set(families.SAMPLERS) | {"euler_cfg_pp", "dpmpp_2m_sde_gpu", "dpmpp_sde_gpu", "uni_pc_bh2", "ddpm",
                                           "lms", "dpm_2", "dpm_2_ancestral", "deis", "er_sde", "ipndm"}
    if j.sampler and j.sampler not in allowed_s:
        raise HTTPException(400, "Unknown sampler")
    if j.scheduler and j.scheduler not in families.SCHEDULERS + ["linear_quadratic", "kl_optimal"]:
        raise HTTPException(400, "Unknown scheduler")
    job = images.manager.start(cards.apply_locked_looks(j.model_dump()))
    upkeep.mark_used(j.model_id)
    return job


class StrengthTestIn(BaseModel):
    job: ImageJobIn
    lora_id: str
    strengths: list[float] = Field([0.5, 0.7, 0.9, 1.1], min_length=2, max_length=6)


@router.post("/api/images/strength-test")
async def strength_test(t: StrengthTestIn) -> dict[str, Any]:
    """v0.53.0 strength tester: the same picture (same seed) with one LoRA at a few strengths, side by side."""
    lora = db.get_model(t.lora_id)
    if not lora or lora["kind"] != "lora":
        raise HTTPException(404, "That LoRA isn't installed.")
    seed = t.job.seed if t.job.seed >= 0 else random.randint(0, 2**48)
    jobs = []
    for s in t.strengths:
        s = round(max(-2.0, min(float(s), 2.0)), 2)
        others = [lo for lo in t.job.loras if lo.id != t.lora_id]
        j = t.job.model_copy(update={"seed": seed, "batch": 1,
                                     "loras": [*others, LoraIn(id=t.lora_id, strength=s, enabled=True)]})
        job = await start_image_job(j)
        job["strength_test"] = {"lora_id": t.lora_id, "strength": s}
        jobs.append({"id": job["id"], "strength": s})
    return {"lora_id": t.lora_id, "name": lora["name"], "seed": seed, "jobs": jobs}


@router.get("/api/poses")
def list_poses(w: int = 1216, h: int = 832) -> dict[str, Any]:
    """Ready-made poses (points as shares of a w x h picture, for previews) and whether the pose reader is there."""
    w, h = max(256, min(w, 2048)), max(256, min(h, 2048))
    return {"presets": pose.presets_for(w, h), "reader": pose.status()}


class PoseReadIn(BaseModel):
    image: str = ""  # an uploaded picture (from /api/images/upload)
    image_id: str = ""  # or one from the gallery


@router.post("/api/poses/read")
def read_pose(body: PoseReadIn) -> dict[str, Any]:
    """Find the people in a picture and read their poses (on the CPU). The picture itself isn't kept."""
    if body.image:
        if not images.INPUT_NAME_RE.match(body.image):
            raise HTTPException(400, "Bad picture")
        path = config.COMFY_WORK_DIR / "input" / body.image
    elif body.image_id:
        img = db.get_image(body.image_id)
        path = config.GALLERY_DIR / img["file"] if img else None
    else:
        raise HTTPException(400, "Pick a picture first.")
    if not path or not path.exists():
        raise HTTPException(404, "That picture is missing. Add it again.")
    if not pose.have_model():
        pose.fetch_in_background()
        st = pose.status()
        raise HTTPException(409, st["error"] or "The pose reader is downloading (one time only, about "
                                 f"{pose.SIZE_MB} MB). Try again in a minute.")
    try:
        people, _, (w, h) = pose.detect(path.read_bytes())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001 - a broken download: fetch it again next time
        for f in (pose.DETECTOR, pose.READER):
            f.unlink(missing_ok=True)
        raise HTTPException(500, f"The pose reader didn't work ({e}). Press the button again to download it afresh.") from e
    people = [p for p in people if sum(1 for pt in p if pt) >= 5][:3]
    if body.image:
        path.unlink(missing_ok=True)
    if not people:
        raise HTTPException(400, "No people found in that picture. Try one where the bodies are clearer.")
    order = pose.left_to_right(people)
    return {"people": pose.to_shares([people[i] for i in order], w, h), "aspect": round(w / h, 4), "count": len(people)}


@router.get("/api/images/jobs")
def list_image_jobs() -> list[dict[str, Any]]:
    return images.manager.list()


@router.post("/api/images/jobs/{jid}/cancel")
async def cancel_image_job(jid: str) -> dict[str, bool]:
    return {"ok": images.manager.cancel(jid)}


@router.delete("/api/images/jobs/{jid}")
async def clear_image_job(jid: str) -> dict[str, bool]:
    images.manager.clear(jid)
    return {"ok": True}


@router.get("/api/images/jobs/{jid}/preview")
def image_job_preview(jid: str) -> Response:
    data = images.manager.previews.get(jid)
    if not data:
        raise _404()
    kind = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    return Response(data, media_type=kind, headers={"Cache-Control": "no-store"})


class PrepareIn(BaseModel):
    model_id: str | None = None


ENGINE_START_MB = 2048  # VRAM the image engine needs just to be running, before any model


@router.post("/api/images/prepare")
async def prepare_images(body: PrepareIn) -> dict[str, Any]:
    """The Images page is open: quietly get ready so the first picture starts sooner. Starts the image engine if
    there's room for it next to the chat model, and preloads the picked model into spare RAM. Never swaps anything."""
    out = {"engine": "skipped", "preload": False}
    if not swapper.keep_warm() or busy.gpu_jobs() or swapper.lock.locked() \
            or llm.manager.status()["state"] == "loading":
        return out
    if body.model_id:
        m = db.get_model(body.model_id)
        if m and m["kind"] in ("checkpoint", "diffusion_model") and (not comfy.manager.parked or comfy.manager.emptied):
            out["preload"] = warm.preloader.start([images.model_path(m)], f"image model {m['name']}")
    if comfy.manager.running():
        out["engine"] = "running"
        return out
    g = await asyncio.to_thread(gpu.status)
    if g.get("available") and g["free_mb"] - config.VRAM_SAFETY_MB >= ENGINE_START_MB and warm.ram_ok(2048):
        async def start() -> None:
            try:
                await comfy.manager.ensure_started()
            except comfy.ComfyError:
                pass  # shown on the Images page if it happens again when you make a picture
        config.background(start())
        out["engine"] = "starting"
    return out


@router.post("/api/images/stop-engine")
async def stop_image_engine() -> dict[str, Any]:
    if busy.gpu_jobs():
        raise HTTPException(409, "Pictures, clips or a picture change are still being made. Cancel them first.")
    await comfy.manager.stop()
    return comfy.manager.status()


# ---------------- gallery ----------------

@router.get("/api/images")
def gallery(before: float | None = None, favorites: bool = False, limit: int = 120, character: str = "",
            q: str = "") -> list[dict[str, Any]]:
    return db.list_images(min(max(limit, 1), 500), before, favorites, character, q)


@router.get("/api/images/{iid}/file")
def gallery_file(iid: str) -> FileResponse:
    im = db.get_image(iid)
    if not im or not (config.GALLERY_DIR / im["file"]).exists():
        raise _404("Picture not found")
    path = config.GALLERY_DIR / im["file"]
    cache = {"Cache-Control": "private, max-age=31536000, immutable"}
    if path.suffix.lower() == ".png":
        data = path.read_bytes()
        if pngmeta.has_text(data):  # an older picture with the prompt hidden inside: never let that leave
            return Response(pngmeta.strip(data), media_type="image/png", headers=cache)
    return FileResponse(path, headers=cache)


THUMB_DIR = config.DATA_DIR / "thumbs"
THUMB_SIDE = 512


def _make_thumb(src: Path, dest: Path) -> bool:
    import cv2  # late import: only needed the first time a picture is shown small

    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:
        return False
    h, w = img.shape[:2]
    k = THUMB_SIDE / max(h, w)
    if k < 1:
        img = cv2.resize(img, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".webp", img, [cv2.IMWRITE_WEBP_QUALITY, 82])
    if not ok:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(buf.tobytes())
    tmp.replace(dest)
    return True


@router.get("/api/images/{iid}/thumb")
def gallery_thumb(iid: str) -> FileResponse:
    """A small copy of a gallery picture for grids (made once, then kept). Full-size PNGs are several MB each, and
    a gallery page shows 120 of them."""
    im = db.get_image(iid)
    src = config.GALLERY_DIR / im["file"] if im else None
    if not src or not src.exists():
        raise _404("Picture not found")
    cache = {"Cache-Control": "private, max-age=31536000, immutable"}
    dest = THUMB_DIR / f"{im['id']}.webp"
    try:
        if dest.exists() or _make_thumb(src, dest):
            return FileResponse(dest, media_type="image/webp", headers=cache)
    except Exception:  # noqa: BLE001 - a small copy is a nicety; fall back to the real picture
        pass
    return FileResponse(src, headers=cache)


class FavoriteIn(BaseModel):
    favorite: bool


@router.patch("/api/images/{iid}")
def patch_image(iid: str, f: FavoriteIn) -> dict[str, Any]:
    out = db.set_image_favorite(iid, f.favorite)
    if not out:
        raise _404("Picture not found")
    if f.favorite:
        storypilot.note_picture(out, True)  # v0.47.0: learns your picture taste
    return out


@router.delete("/api/images/{iid}")
def delete_image(iid: str) -> dict[str, bool]:
    im = db.get_image(iid)
    who = _locked_portraits().get(iid)
    if who:
        raise HTTPException(409, f"This picture is {who}'s locked look. Open Characters, open {who} and press Unlock "
                                 "first, then you can delete it.")
    if im:
        storypilot.note_picture(im, False)  # v0.47.0: learns your picture taste
        _remove_image(im)
    return {"ok": True}


def _remove_image(im: dict[str, Any]) -> None:
    """Delete a gallery picture's file and row, and the hidden first drawing kept from its face touch-up."""
    first = db.get_image((im.get("params") or {}).get("before_touchup") or "")
    for x in (im, first):
        if x:
            (config.GALLERY_DIR / x["file"]).unlink(missing_ok=True)
            (THUMB_DIR / f"{x['id']}.webp").unlink(missing_ok=True)
            db.delete_image(x["id"])


def _locked_portraits() -> dict[str, str]:
    """Gallery pictures that are a character's locked look: {image id: character name}. They can't be deleted until
    the look is unlocked, because the character's face and picture settings come from them."""
    return {c["portrait"]: c["name"] for c in db.list_characters() if c.get("portrait") and c.get("look_recipe")}


class BulkIn(BaseModel):
    ids: list[str] = Field(..., min_length=1, max_length=2000)
    action: str  # delete | favorite | unfavorite | tag | untag
    character_id: str = ""


@router.post("/api/images/bulk")
def bulk_images(b: BulkIn) -> dict[str, int]:
    """Do one thing to many gallery pictures at once (the gallery's Select mode)."""
    if b.action not in ("delete", "favorite", "unfavorite", "tag", "untag"):
        raise HTTPException(400, "Unknown action.")
    if b.action in ("tag", "untag") and not db.get_character(b.character_id):
        raise _404("Character not found")
    n = 0
    locked = _locked_portraits() if b.action == "delete" else {}
    for iid in dict.fromkeys(b.ids):
        im = db.get_image(iid)
        if not im or iid in locked:
            continue
        if b.action == "delete":
            _remove_image(im)
        elif b.action in ("favorite", "unfavorite"):
            db.set_image_favorite(iid, b.action == "favorite")
        else:
            db.tag_image(iid, b.character_id, b.action == "tag")
        n += 1
    return {"count": n}


class ZipIn(BaseModel):
    ids: list[str] = Field(..., min_length=1, max_length=2000)


@router.post("/api/images/zip")
def zip_images(z: ZipIn) -> Response:
    """The picked pictures as one .zip (pictures are already compressed, so they're only stored)."""
    import io
    import zipfile
    buf = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        for iid in dict.fromkeys(z.ids):
            im = db.get_image(iid)
            if not im or not (config.GALLERY_DIR / im["file"]).exists():
                continue
            name = Path(im["file"]).name
            if name in used:
                name = f"{iid}-{name}"
            used.add(name)
            src = config.GALLERY_DIR / im["file"]
            if src.suffix.lower() == ".png":
                zf.writestr(name, pngmeta.strip(src.read_bytes()))  # no hidden prompt text in shared pictures
            else:
                zf.write(src, name)
    if not used:
        raise _404("None of those pictures were found")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="burrow-pictures.zip"'})


class UploadIn(BaseModel):
    data: str  # a data: URL from the browser


@router.post("/api/images/upload")
def upload_init_image(u: UploadIn) -> dict[str, str]:
    head, _, b64 = u.data.partition(",")
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(head[5:].split(";")[0], "")
    if not ext or not head.startswith("data:"):
        raise HTTPException(400, "Please use a PNG, JPG or WebP picture.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "That picture couldn't be read.") from e
    if len(raw) > 30 * 1024 * 1024:
        raise HTTPException(400, "That picture is too big (30 MB max).")
    return {"name": images.save_upload(raw, ext)}


@router.post("/api/images/{iid}/as-start")
def gallery_as_start(iid: str) -> dict[str, str]:
    im = db.get_image(iid)
    if not im or not (config.GALLERY_DIR / im["file"]).exists():
        raise _404("Picture not found")
    return {"name": images.from_gallery(im)}


@router.get("/api/images/input/{name}")
def input_image(name: str) -> FileResponse:
    if not images.INPUT_NAME_RE.match(name):
        raise _404()
    p = config.COMFY_WORK_DIR / "input" / name
    if not p.exists():
        raise _404()
    return FileResponse(p)


