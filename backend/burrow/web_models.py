"""Installed chat models, Hugging Face, downloads and recommended setups. Moved out of main.py in v0.98.0 (batch 20, 10) so each part is easier to change safely.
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
from .web_pictures import REPO_RE, _safe_repo_path  # noqa: E402
from .web_settings import online_checks  # noqa: E402


def scan_local_models() -> int:
    """Register .gguf files that were copied into the models folder by hand."""
    known = {f for m in db.list_models("llm") for f in m["files"]}
    added = 0
    files = sorted(p for p in config.LLM_DIR.rglob("*.gguf") if "mmproj" not in p.name.lower())
    groups: dict[str, list[Path]] = {}
    for p in files:
        rel = p.relative_to(config.LLM_DIR).as_posix()
        if rel in known:
            continue
        m = hf.SPLIT_RE.match(rel)
        groups.setdefault(m.group("base") if m else rel[:-5], []).append(p)
    for key, paths in groups.items():
        m = hf.SPLIT_RE.match(paths[0].name)
        if m and len(paths) != int(m.group("total")):
            continue  # a split model whose other parts are still downloading (or missing): not usable yet
        rels = [p.relative_to(config.LLM_DIR).as_posix() for p in sorted(paths)]
        first = rels[0]
        parts = first.split("/")
        in_repo_dir = len(parts) > 1 and "__" in parts[0]
        repo = parts[0].replace("__", "/", 1) if in_repo_dir else "local"
        if in_repo_dir:  # same id a download through Burrow would have had
            key = key.split("/", 1)[1]
        db.upsert_model({
            "id": downloads.model_id_for(repo, key), "kind": "llm", "repo": repo,
            "name": Path(key).name, "files": rels,
            "size_bytes": sum(p.stat().st_size for p in paths),
        })
        added += 1
    # forget models whose files were deleted by hand
    for m in db.list_models("llm"):
        if not (config.LLM_DIR / m["files"][0]).exists():
            db.delete_model(m["id"])
    return added


def _model_out(m: dict[str, Any], ctx: int) -> dict[str, Any]:
    info = llm.model_info(m)
    weights = llm.fit_bytes(m)  # v0.48.0: tables that stay on the disk (Qwen4) don't count; v0.51.1: measured size
    need = fit.estimate_mb(weights, ctx, info.get("kv_bytes_per_token") or None)
    budget = fit.total_budget_mb(gpu.status())
    level = fit.classify(need, budget)
    text = fit.describe(level)
    if level == "too_big" and fit.auto_fit(weights, ctx, info.get("kv_bytes_per_token") or None, budget):
        level, text = "tight", "Fits: Burrow will shrink its memory a little when it loads"
    elif level == "too_big" and llm.moe_spill(info, weights, ctx, info.get("kv_bytes_per_token") or None, budget,
                                              warm.ram().get("available_mb", 0)):
        level, text = "tight", "Fits: some of its experts will sit in normal RAM (a little slower)"
    st = llm.manager.status()
    out = {
        **m, "info": info, "need_mb": need, "fit": level, "fit_text": text,
        "loaded": st["model_id"] == m["id"] and st["state"] in ("ready", "loading"),
        "can_see": llm.vision_file(m) is not None,
    }
    archs.mark(out, str(info.get("architecture") or ""))  # v0.83.6: "Won't run" for kinds the engine can't run
    return out


@router.get("/api/models")
def list_models(ctx: int | None = None) -> list[dict[str, Any]]:
    c = ctx or db.get_setting("default_ctx", 8192)
    return [_model_out(m, c) for m in db.list_models("llm")]


@router.post("/api/models/scan")
def scan_models() -> dict[str, Any]:
    return {"added": scan_local_models(), "models": list_models()}


@router.get("/api/models/{mid}/plan")
def plan_model(mid: str, ctx: int = 8192) -> dict[str, Any]:
    m = db.get_model(mid)
    if not m:
        raise _404("Model not found")
    return llm.manager.plan(m, ctx)


class LoadIn(BaseModel):
    ctx: int = Field(8192, ge=512, le=262144)
    gpu_layers: int | None = Field(None, ge=0, le=999)
    force: bool = False


@router.post("/api/models/{mid}/load")
async def load_model(mid: str, body: LoadIn) -> dict[str, Any]:
    out = await swapper.load_chat(mid, body.ctx, body.gpu_layers, body.force)
    upkeep.mark_used(mid)
    db.set_setting("hand_pick", mid)  # you picked it yourself: "switch by itself" leaves it alone
    return out


@router.post("/api/models/unload")
async def unload_model() -> dict[str, Any]:
    swapper.forget_chat()
    return await llm.manager.unload()


@router.delete("/api/models/{mid}")
async def delete_model(mid: str) -> dict[str, bool]:
    m = db.get_model(mid)
    if not m:
        raise _404("Model not found")
    if llm.manager.model_id == mid:
        await llm.manager.unload()
    if (swapper.swapped_out or {}).get("model_id") == mid:
        swapper.forget_chat()
    downloads.delete_files(m)
    db.delete_model(mid)
    llm.forget_model(mid)
    downloads.manager.clear(mid)
    return {"ok": True}


@router.get("/api/models/updates")
async def check_updates(auto: bool = False) -> dict[str, Any]:
    """Compare each downloaded file's fingerprint with the one on Hugging Face right now."""
    if auto and online_checks() != "all":
        return {}  # automatic look-ups would tell Hugging Face which models you have: only when you press Check
    results = {}
    for m in db.list_models("llm"):
        if m["repo"] == "local" or not m["file_oids"]:
            continue
        try:
            tree = await hf.repo_tree(m["repo"])
        except hf.HubError as e:
            results[m["id"]] = {"update": False, "error": str(e)}
            continue
        remote = {i["path"]: ((i.get("lfs") or {}).get("oid") or i.get("oid")) for i in tree if i.get("type") == "file"}
        changed = [p for p, oid in m["file_oids"].items() if p in remote and remote[p] != oid]
        sizes = {i["path"]: ((i.get("lfs") or {}).get("size") or i.get("size") or 0) for i in tree if i.get("type") == "file"}
        new_size = sum(sizes.get(p, 0) for p in m["file_oids"])
        need = fit.estimate_mb(new_size or m["size_bytes"], db.get_setting("default_ctx", 8192))
        results[m["id"]] = {"update": bool(changed), "files": changed, "size_bytes": new_size, "need_mb": need,
                            "fit": fit.classify(need, fit.total_budget_mb(gpu.status())),
                            "oids": {p: remote.get(p, oid) for p, oid in m["file_oids"].items()}}
    return results


@router.post("/api/models/{mid}/update")
async def update_chat_model(mid: str) -> dict[str, Any]:
    """One click: re-download a chat model whose files changed on Hugging Face."""
    m = db.get_model(mid)
    if not m or m["kind"] != "llm" or m["repo"] == "local":
        raise _404("Model not found")
    info = (await check_updates()).get(mid) or {}
    if not info.get("update"):
        raise HTTPException(409, "This model is already up to date.")
    if llm.manager.model_id == mid:
        await llm.manager.unload()
    files = list(m["file_oids"])
    repo_prefix = downloads.repo_dir(m["repo"]) + "/"
    key = m["files"][0].removeprefix(repo_prefix)
    key = hf.SPLIT_RE.match(key).group("base") if hf.SPLIT_RE.match(key) else key[:-5]
    downloads.delete_files(m)
    db.delete_model(mid)
    llm.forget_model(mid)
    downloads.manager.clear(mid)
    job = downloads.manager.start(m["repo"], key, files, info["size_bytes"], info["oids"], "")
    job["name"] = m["name"]
    return job



@router.get("/api/hub/search")
async def hub_search(q: str = "", sort: str = "trending") -> list[dict[str, Any]]:
    return await hf.search(q, sort)


@router.get("/api/hub/repo")
async def hub_repo(repo: str, ctx: int | None = None) -> dict[str, Any]:
    data = await hf.repo_files(repo, ctx or db.get_setting("default_ctx", 8192))
    installed = {m["id"] for m in db.list_models("llm")}
    for g in data["files"]:
        g["model_id"] = downloads.model_id_for(repo, g["key"])
        g["installed"] = g["model_id"] in installed
    return data


# ---------------- downloads ----------------

class DownloadIn(BaseModel):
    repo: str
    key: str
    files: list[str]
    size_bytes: int = 0
    oids: dict[str, str] = {}
    quant: str = ""
    vision_file: str = ""  # the repo's picture reader (mmproj), downloaded next to the model


@router.get("/api/downloads")
def list_downloads() -> list[dict[str, Any]]:
    return downloads.manager.list()


@router.post("/api/downloads")
async def start_download(d: DownloadIn) -> dict[str, Any]:
    if not REPO_RE.match(d.repo) or not d.files or not all(_safe_repo_path(f, (".gguf",)) for f in d.files):
        raise HTTPException(400, "Bad file list")  # chat models are .gguf files only (no runnable code inside)
    if d.vision_file and (not _safe_repo_path(d.vision_file, (".gguf",)) or "mmproj" not in d.vision_file.lower()):
        raise HTTPException(400, "Bad picture reader file")
    return downloads.manager.start(d.repo, d.key, d.files, d.size_bytes, d.oids, d.quant,
                                   extras=[d.vision_file] if d.vision_file else None)


@router.post("/api/models/{mid}/vision")
async def add_vision(mid: str) -> dict[str, Any]:
    """Download the picture reader for a chat model that's already installed (from the same Hugging Face repo)."""
    m = db.get_model(mid)
    if not m or m["kind"] != "llm":
        raise _404("Model not found")
    if llm.vision_file(m):
        return {"ok": True, "already": True}
    if m["repo"] == "local":
        raise HTTPException(400, "This model was copied in by hand, so Burrow doesn't know where it came from. Put "
                                 "its mmproj file in the same folder and it will be used.")
    try:
        pick = hf.vision_choice(await hf.repo_tree(m["repo"]))
    except hf.HubError as e:
        raise HTTPException(502, str(e)) from e
    if not pick:
        raise HTTPException(404, "This model's page has no picture reader, so this model can't see pictures. "
                                 "Models whose page has an mmproj file can.")
    key = m["files"][0].split("/", 1)[1][:-5] if "/" in m["files"][0] else m["files"][0][:-5]
    try:
        job = downloads.manager.start(m["repo"], key, [], pick["size_bytes"], {pick["path"]: pick["oid"]},
                                      extras=[pick["path"]])
    except hf.HubError as e:
        raise HTTPException(507, str(e)) from e
    return {"ok": True, "job": job}


@router.post("/api/downloads/{jid}/cancel")
async def cancel_download(jid: str) -> dict[str, bool]:
    return {"ok": downloads.manager.cancel(jid)}


@router.post("/api/downloads/{jid}/retry")
async def retry_download(jid: str) -> dict[str, Any]:
    job = downloads.manager.retry(jid)
    if not job:
        raise _404("Download not found")
    return job


@router.delete("/api/downloads/{jid}")
async def clear_download(jid: str) -> dict[str, bool]:
    downloads.manager.clear(jid)
    return {"ok": True}


# ---------------- memory slider (2026-12-19) ----------------

@router.get("/api/memory-limit")
def memory_limit() -> dict[str, Any]:
    from . import memlimit
    return memlimit.limits()


class MemoryLimitIn(BaseModel):
    value_mb: int = 0  # 0 = automatic


@router.put("/api/memory-limit")
def set_memory_limit(p: MemoryLimitIn) -> dict[str, Any]:
    from . import memlimit
    return memlimit.set_value(p.value_mb)


# ---------------- recommended setups ----------------



@router.get("/api/recommendations")
async def recommendations(uncensored: bool | None = None, tier: str | None = None,
                          refresh: bool = False) -> dict[str, Any]:
    if refresh or online_checks() != "off":
        await recommend.refresh(force=refresh)
    return recommend.overview(uncensored, tier)


class RecPrefsIn(BaseModel):
    uncensored: bool | None = None
    picks_collapsed: bool | None = None  # v1.2.x: "Recommended for your PC" folded in Chat models (kept in the db)


@router.put("/api/recommendations/prefs")
def recommendation_prefs(p: RecPrefsIn) -> dict[str, Any]:
    if p.uncensored is not None:
        db.set_setting("rec_uncensored", p.uncensored)
    if p.picks_collapsed is not None:
        db.set_setting("rec_picks_collapsed", p.picks_collapsed)
    return {"uncensored": bool(db.get_setting("rec_uncensored", True)),
            "picks_collapsed": bool(db.get_setting("rec_picks_collapsed", False))}


class RecInstallIn(BaseModel):
    apply_settings: bool = True


class CivitaiKeyIn(BaseModel):
    key: str


@router.post("/api/civitai/key")
async def save_civitai_key(body: CivitaiKeyIn) -> dict[str, Any]:
    """v1.2.3: save the Civitai key from the setup window or a refused download, then try every Civitai download that
    was refused again, so nothing else has to be clicked."""
    key = body.key.strip()
    if len(key) < 16 or any(ch.isspace() for ch in key):
        raise HTTPException(400, "That doesn't look like a Civitai API key. Copy the whole key from your Civitai account page.")
    db.set_setting("civitai_token", key)
    retried = []
    for j in list(downloads.manager.jobs.values()):
        if j.get("source") == "civitai" and j.get("state") == "error" and "Civitai refused" in (j.get("error") or ""):
            if downloads.manager.retry(j["id"]):
                retried.append(j["id"])
    return {"ok": True, "retried": len(retried)}


@router.post("/api/recommendations/models/{key}/get")
async def get_recommended_model(key: str) -> dict[str, Any]:
    return await recommend.get_model(key)


@router.post("/api/recommendations/{sid}/install")
async def install_recommendation(sid: str, body: RecInstallIn) -> dict[str, Any]:
    return await recommend.install(sid, body.apply_settings)


