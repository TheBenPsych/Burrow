"""Settings → Storage → Clean up: how much room Burrow takes in total, and clearing it out.

Two kinds of things:
- **Safe to clear**: things Burrow can rebuild or download again by itself (Docker's build leftovers from installing
  and updating, old copies of Burrow, pieces of failed downloads, the image engine's temporary files, caches inside
  the app). They go together after one confirm.
- **Your things**: models, LoRAs, pictures, backup copies, voice files. Never pre-selected and never removed by
  themselves: the page lists exactly what will go and how much room it frees, and the server only deletes when the
  request says ``confirm: "delete"``. Locked-look pictures are refused here just like in the gallery.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import backup, config, db, families, faces, host, storage, updater, upkeep, voice

router = APIRouter()

HOUR, DAY = 3600, 86400
docker_transport: httpx.AsyncBaseTransport | None = None  # tests swap in a fake Docker


def _cache_dirs() -> list[Path]:
    """Caches inside the app container (the tests point this somewhere harmless)."""
    env = os.environ.get("BURROW_CACHE_DIRS")
    if env is not None:
        return [Path(p) for p in env.split(os.pathsep) if p]
    if Path("/.dockerenv").exists():  # only inside Burrow's own container, never on someone's own PC
        return [Path("/root/.cache"), Path("/tmp")]
    return []


def _size(p: Path) -> int:
    try:
        return p.lstat().st_size
    except OSError:
        return 0


def _files(root: Path, older_than: float = 0) -> list[Path]:
    out: list[Path] = []
    if not root.is_dir():
        return out
    cutoff = time.time() - older_than
    for dirpath, _dirs, names in os.walk(root):
        for n in names:
            p = Path(dirpath) / n
            try:
                st = p.lstat()
            except OSError:
                continue
            if not older_than or st.st_mtime < cutoff:
                out.append(p)
    return out


def _dir_bytes(p: Path) -> int:
    if p.is_file():
        return _size(p)
    return storage.folder_size(p, limit=15)[0] if p.is_dir() else 0


# ---------------- Docker (build leftovers and old copies of Burrow) ----------------

def _docker() -> httpx.AsyncClient:
    transport = docker_transport or httpx.AsyncHTTPTransport(uds=updater.DOCKER_SOCK)
    return httpx.AsyncClient(transport=transport, base_url="http://docker", timeout=httpx.Timeout(300, connect=5))


def _docker_ok() -> bool:
    return docker_transport is not None or updater.docker_available()


async def docker_usage() -> dict[str, Any]:
    """What Docker holds for Burrow: the running app, old copies of it and build leftovers. Never raises."""
    out: dict[str, Any] = {"available": False, "app_bytes": 0, "old_versions": [], "old_bytes": 0,
                           "build_cache_bytes": 0, "note": ""}
    if not _docker_ok():
        # v0.79.0: the desktop app has no Docker, so there's nothing of Docker's to count or mention
        out["note"] = "" if host.DESKTOP else "Burrow can't reach Docker, so Docker's own leftovers aren't counted."
        return out
    try:
        async with _docker() as d:
            current = ""
            r = await d.get(f"/containers/{updater.SELF_CONTAINER}/json")
            if r.status_code == 200:
                current = r.json().get("Image", "")
            r = await d.get("/system/df", params=[("type", "image"), ("type", "build-cache")])
            r.raise_for_status()
            df = r.json()
    except (httpx.HTTPError, ValueError, OSError) as e:
        out["note"] = f"Couldn't ask Docker how much room it uses ({e.__class__.__name__})."
        return out
    out["available"] = True
    for im in df.get("Images") or []:
        if (im.get("Labels") or {}).get("burrow.app") != "1":
            continue  # not Burrow's: leave other people's Docker things alone
        size = int(im.get("Size") or 0)
        if im.get("Id") == current:
            out["app_bytes"] = size
            continue
        if int(im.get("Containers") or 0) > 0:
            continue  # something still uses it
        shared = int(im.get("SharedSize") or 0)
        unique = size - shared if 0 <= shared <= size else size
        tags = [t for t in im.get("RepoTags") or [] if t and t != "<none>:<none>"]
        label = "The version before your last update" if any(t.endswith(":previous") for t in tags) \
            else "An older copy of Burrow"
        out["old_versions"].append({"id": im["Id"], "label": label, "bytes": unique,
                                    "created": int(im.get("Created") or 0)})
    out["old_bytes"] = sum(v["bytes"] for v in out["old_versions"])
    out["build_cache_bytes"] = sum(int(b.get("Size") or 0) for b in df.get("BuildCache") or [] if not b.get("InUse"))
    return out


async def _prune_build_cache() -> int:
    async with _docker() as d:
        r = await d.post("/build/prune", params={"all": "true"})
        r.raise_for_status()
        return int(r.json().get("SpaceReclaimed") or 0)


async def _remove_old_versions(ids: list[str], sizes: dict[str, int]) -> int:
    freed = 0
    async with _docker() as d:
        for iid in ids:
            # force only drops the extra name tags (e.g. :previous); an image a container uses was filtered out above
            r = await d.delete(f"/images/{iid}", params={"force": "true", "noprune": "false"})
            if r.status_code < 300:
                freed += sizes.get(iid, 0)
    return freed


# ---------------- safe items ----------------

def _engine_temp() -> list[Path]:
    """ComfyUI's temp files, and input/output files older than an hour (finished pictures are moved to the gallery
    straight away, so anything still there is a leftover)."""
    w = config.COMFY_WORK_DIR
    return _files(w / "temp") + _files(w / "input", HOUR) + _files(w / "output", HOUR)


def _cache_files() -> list[Path]:
    out: list[Path] = []
    for d in _cache_dirs():
        out += _files(d, DAY if d == Path("/tmp") else 0)
    return out


SAFE_INFO = {
    "build_cache": ("Docker's build leftovers",
                    "Files Docker kept from installing and updating Burrow. The next update takes a few minutes longer."),
    "old_versions": ("Old copies of Burrow",
                     "Earlier versions kept after updates. The next update makes a fresh safety copy."),
    "leftovers": ("Unfinished downloads", "Pieces of downloads that were cancelled or failed."),
    "engine_temp": ("Image engine temporary files", "Scratch files the picture maker left behind."),
    "caches": ("Caches inside Burrow", "Files Burrow's engines save to start a bit faster. They come back by themselves."),
}


async def safe_items(dk: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    dk = dk or await docker_usage()
    left, temp, caches = await asyncio.to_thread(lambda: (upkeep.leftovers(), _engine_temp(), _cache_files()))
    sizes = {
        "build_cache": dk["build_cache_bytes"],
        "old_versions": dk["old_bytes"],
        "leftovers": sum(f["size_bytes"] for f in left),
        "engine_temp": sum(_size(p) for p in temp),
        "caches": sum(_size(p) for p in caches),
    }
    out = []
    for key, (name, what) in SAFE_INFO.items():
        if key in ("build_cache", "old_versions") and not dk["available"]:
            continue
        out.append({"key": key, "name": name, "what": what, "bytes": sizes[key]})
    return out


# ---------------- your things ----------------

def _in_use_by_looks() -> dict[str, list[str]]:
    """{model id: [character names]} for models and LoRAs that a character's locked look uses."""
    out: dict[str, list[str]] = {}
    for c in db.list_characters():
        r = c.get("look_recipe") or {}
        ids = [r.get("model_id")] + [lo.get("id") for lo in r.get("loras") or []]
        for mid in ids:
            if mid:
                out.setdefault(mid, []).append(c["name"])
    return out


def _kind_group(kind: str) -> str:
    return {"llm": "chat", "checkpoint": "picture", "diffusion_model": "picture", "lora": "lora"}.get(kind, "helper")


def model_items() -> list[dict[str, Any]]:
    from . import llm  # late import: keeps this module light for the tests
    looks = _in_use_by_looks()
    loaded = llm.manager.model_id
    out = []
    for m in upkeep.model_rows():
        warn = []
        if m["id"] in looks:
            warn.append(f"{', '.join(looks[m['id']])}'s locked look uses this")
        if m["id"] == loaded:
            warn.append("Loaded right now (it will be unloaded)")
        full = db.get_model(m["id"]) or {}
        out.append({**m, "group": _kind_group(m["kind"]), "favorite": bool((full.get("meta") or {}).get("favorite")),
                    "warnings": warn})
    return out


def picture_items() -> list[dict[str, Any]]:
    """Every gallery picture (also the hidden first drawings kept from face touch-ups), oldest first."""
    from .main import _locked_portraits  # late import: main imports this module
    locked = _locked_portraits()
    in_chat: set[str] = set()
    with db.tx() as conn:
        for (ids,) in conn.execute("SELECT image_ids FROM message_pictures WHERE image_ids != ''"):
            in_chat.update(x for x in ids.split(",") if x)
        rows = conn.execute("SELECT id, file, width, height, favorite, params, created_at FROM images "
                            "ORDER BY created_at").fetchall()
    out = []
    for r in rows:
        hidden = '"superseded": true' in (r["params"] or "")
        out.append({"id": r["id"], "bytes": _size(config.GALLERY_DIR / r["file"]), "width": r["width"],
                    "height": r["height"], "favorite": bool(r["favorite"]), "created_at": r["created_at"],
                    "hidden": hidden, "in_chat": r["id"] in in_chat, "locked_by": locked.get(r["id"], "")})
    return out


def file_items() -> list[dict[str, Any]]:
    """Other things of yours that take room: safety copies made when a backup was restored, and voice files."""
    out = []
    for p in sorted(backup.BACKUP_DIR.iterdir() if backup.BACKUP_DIR.is_dir() else []):
        if not p.is_file():
            continue
        out.append({"key": "backup:" + p.name, "name": p.name, "bytes": _size(p),
                    "what": "Safety copy of your chats from before a backup was restored. Without it you can't go back."})
    if voice.TTS_DIR.is_dir():
        out.append({"key": "voice:tts", "name": "Read-aloud voice", "bytes": _dir_bytes(voice.TTS_DIR),
                    "what": "Lets Burrow read replies out loud. You can download it again in Settings → Voice."})
    if voice.STT_DIR.is_dir():
        out.append({"key": "voice:stt", "name": "Talk-to-type", "bytes": _dir_bytes(voice.STT_DIR),
                    "what": "Lets you talk instead of typing. You can download it again in Settings → Voice."})
    return out


# ---------------- breakdown ----------------

def _folder_breakdown() -> list[dict[str, Any]]:
    k = config.IMAGE_DIR
    gal = picture_items()
    groups = [
        ("chat_models", "Chat models", "yours", [config.LLM_DIR]),
        ("picture_models", "Picture models", "yours", [k / "checkpoints", k / "diffusion_models"]),
        ("loras", "LoRAs", "yours", [k / "loras"]),
        ("helpers", "Picture helper files", "yours", [k / "vae", k / "text_encoders"]),
        ("voice_tools", "Voice and tools", "yours", [voice.VOICE_DIR, faces.TOOLS_DIR]),
        ("backups", "Backup safety copies", "yours", [backup.BACKUP_DIR]),
        ("training", "LoRA training pictures and work files", "yours", [config.DATA_DIR / "training"]),
        ("logs", "Logs", "app", [config.LOG_DIR]),
    ]
    left = upkeep.leftovers()  # counted under "safe to clear", so not inside the model groups too
    out = []
    counted = 0
    for key, name, kind, paths in groups:
        b = sum(_dir_bytes(p) for p in paths)
        roots = [str(p.resolve()) + "/" for p in paths]
        b -= sum(f["size_bytes"] for f in left if any(f["path"].startswith(r) for r in roots))
        counted += b
        out.append({"key": key, "name": name, "kind": kind, "bytes": b})
    pics = sum(p["bytes"] for p in gal if not p["hidden"])
    hidden = sum(p["bytes"] for p in gal if p["hidden"])
    out.append({"key": "pictures", "name": "Pictures", "kind": "yours", "bytes": pics})
    out.append({"key": "hidden_pictures", "name": "Hidden first drawings (before face touch-up)", "kind": "yours",
                "bytes": hidden})
    chats = sum(_size(Path(str(config.DB_PATH) + s)) for s in ("", "-wal", "-shm")) + _dir_bytes(families.USER_RECIPES_DIR)
    out.append({"key": "chats", "name": "Chats, characters and settings", "kind": "yours", "bytes": chats})
    counted += pics + hidden + chats
    # whatever else is in Burrow's two folders, so the total is honest (minus the safe items, counted on their own)
    total = storage.folder_size(config.MODELS_DIR, 15)[0] + storage.folder_size(config.DATA_DIR, 15)[0]
    if config.DATA_DIR not in config.GALLERY_DIR.resolve().parents:
        total += storage.folder_size(config.GALLERY_DIR, 15)[0]
    temp = sum(_size(p) for p in _engine_temp()) + sum(f["size_bytes"] for f in left)
    out.append({"key": "other", "name": "Other Burrow files", "kind": "app", "bytes": max(total - counted - temp, 0)})
    return out


async def breakdown() -> dict[str, Any]:
    dk = await docker_usage()
    groups, safe = await asyncio.gather(asyncio.to_thread(_folder_breakdown), safe_items(dk))
    groups = [g for g in groups if g["bytes"] > 0 or g["key"] in ("chat_models", "pictures", "chats")]
    if dk["app_bytes"]:
        groups.append({"key": "app", "name": "Burrow itself (the app and its engines)", "kind": "app",
                       "bytes": dk["app_bytes"]})
    safe_bytes = sum(s["bytes"] for s in safe)
    total = sum(g["bytes"] for g in groups) + safe_bytes
    return {"total_bytes": total, "groups": groups, "safe": safe, "safe_bytes": safe_bytes,
            "docker": {"available": dk["available"], "note": dk["note"]}, "desktop": host.DESKTOP}


@router.get("/api/storage/breakdown")
async def get_breakdown() -> dict[str, Any]:
    return await breakdown()


@router.get("/api/storage/yours")
async def get_yours() -> dict[str, Any]:
    models, pictures, files = await asyncio.to_thread(lambda: (model_items(), picture_items(), file_items()))
    return {"models": models, "pictures": pictures, "files": files}


# ---------------- clearing ----------------

def _busy_reason() -> str:
    from . import busy  # late import
    if busy.gpu_jobs():
        return "Pictures are being made right now. Try again when they're done."
    if updater.status()["state"] == "running":
        return "An update is running. Try again when it's finished."
    return ""


class SafeIn(BaseModel):
    keys: list[str] = Field(..., min_length=1, max_length=10)


@router.post("/api/storage/clean-safe")
async def clean_safe(body: SafeIn) -> dict[str, Any]:
    """Clear the chosen safe items. Never touches models, pictures, chats or characters."""
    unknown = [k for k in body.keys if k not in SAFE_INFO]
    if unknown:
        raise HTTPException(400, f"Unknown item: {unknown[0]}")
    why = _busy_reason()
    if why:
        raise HTTPException(409, why)
    freed: dict[str, int] = {}
    problems: list[str] = []
    keys = set(body.keys)
    if keys & {"build_cache", "old_versions"}:
        dk = await docker_usage()
        if not dk["available"]:
            problems.append(dk["note"] or "Burrow can't reach Docker.")
        else:
            try:
                if "old_versions" in keys:
                    freed["old_versions"] = await _remove_old_versions(
                        [v["id"] for v in dk["old_versions"]], {v["id"]: v["bytes"] for v in dk["old_versions"]})
                if "build_cache" in keys:
                    freed["build_cache"] = await _prune_build_cache()
            except (httpx.HTTPError, ValueError, OSError) as e:
                problems.append(f"Docker didn't finish clearing its leftovers ({e.__class__.__name__}).")

    def files() -> None:
        if "leftovers" in keys:
            n = 0
            for f in upkeep.leftovers():
                try:
                    Path(f["path"]).unlink()
                    n += f["size_bytes"]
                except OSError:
                    pass
            freed["leftovers"] = n
        for key, found in (("engine_temp", _engine_temp), ("caches", _cache_files)):
            if key in keys:
                n = 0
                for p in found():
                    s = _size(p)
                    try:
                        p.unlink()
                        n += s
                    except OSError:
                        pass  # in use or already gone: fine
                freed[key] = n

    await asyncio.to_thread(files)
    return {"freed": freed, "freed_bytes": sum(freed.values()), "problems": problems}


class YoursIn(BaseModel):
    model_ids: list[str] = Field([], max_length=500)
    image_ids: list[str] = Field([], max_length=20000)
    file_keys: list[str] = Field([], max_length=200)
    confirm: str = ""  # must be "delete": the page only sends it after the person ticked "I understand"


@router.post("/api/storage/clean-yours")
async def clean_yours(body: YoursIn) -> dict[str, Any]:
    """Delete exactly the models, pictures and files that were picked. Locked-look pictures are skipped."""
    if body.confirm != "delete":
        raise HTTPException(400, "Nothing was deleted: the delete wasn't confirmed.")
    if not (body.model_ids or body.image_ids or body.file_keys):
        raise HTTPException(400, "Nothing was picked.")
    why = _busy_reason()
    if why:
        raise HTTPException(409, why)
    from . import main  # late import: main imports this module
    freed = removed = 0
    skipped: list[str] = []
    for mid in dict.fromkeys(body.model_ids):
        m = db.get_model(mid)
        if not m:
            continue
        await main.delete_model(mid)
        freed += int(m.get("size_bytes") or 0)
        removed += 1
    if body.image_ids:
        locked = main._locked_portraits()
        for iid in dict.fromkeys(body.image_ids):
            im = db.get_image(iid)
            if not im:
                continue
            if iid in locked:
                skipped.append(f"A picture that is {locked[iid]}'s locked look (unlock it in Characters first)")
                continue
            first = db.get_image((im.get("params") or {}).get("before_touchup") or "")
            freed += _size(config.GALLERY_DIR / im["file"]) + (_size(config.GALLERY_DIR / first["file"]) if first else 0)
            main._remove_image(im)
            removed += 1
    if body.file_keys:
        allowed = {f["key"]: f for f in file_items()}
        for key in dict.fromkeys(body.file_keys):
            f = allowed.get(key)
            if not f:
                continue
            if key.startswith("voice:"):
                voice.unload()
                shutil.rmtree(voice.TTS_DIR if key == "voice:tts" else voice.STT_DIR, ignore_errors=True)
            else:
                (backup.BACKUP_DIR / key.split(":", 1)[1]).unlink(missing_ok=True)
            freed += f["bytes"]
            removed += 1
    return {"removed": removed, "freed_bytes": freed, "skipped": skipped}
