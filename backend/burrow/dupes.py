"""v0.63.0 Duplicate finder and tidy any folder.

- Duplicate finder: finds pictures in your gallery that are the same (the same file, or so alike you can't tell them
  apart), and model files you have twice. You see every group and pick which copies go; the best one (a favourite,
  else the newest) is kept and ticked off. Locked-look pictures are never offered.
- Tidy any folder: point it at a folder (for example Downloads). It shows a plan that sorts the loose files into
  folders by kind (Pictures, Videos, Music, Documents, Archives, Code, Programs, Other). Press Tidy and the files are
  moved, never deleted, and Undo moves every one of them back. System folders and Burrow's own folders are refused.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

NEAR = 3  # bits of difference in the 64-bit picture fingerprint that still count as the same picture
MAX_PICS = 20000
UNDO_FILE = ".burrow-tidy-undo.json"
MAX_FILES = 5000
KINDS = {
    "Pictures": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".avif", ".svg"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v"},
    "Music": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus", ".mid", ".midi"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".epub"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
    "Code": {".py", ".js", ".ts", ".java", ".json", ".html", ".css", ".c", ".cpp", ".cs", ".jar", ".toml", ".yaml", ".yml"},
    "Programs": {".exe", ".msi", ".bat", ".cmd", ".ps1", ".appx", ".msix"},
    "Models": {".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".onnx"},
}


# ---------------------------------------------------------------------------------------------- duplicate pictures

def _fingerprint(path: Path) -> int | None:
    """A 64-bit difference hash: pictures that look the same get (nearly) the same number."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            g = im.convert("L").resize((9, 8))
            px = list(g.getdata())
    except Exception:  # noqa: BLE001
        return None
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | int(px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def _prints() -> dict[str, int]:
    """Fingerprints are kept, so looking again only reads new pictures."""
    return {k: int(v) for k, v in (db.get_setting("pic_prints", {}) or {}).items()}


def picture_groups() -> list[dict[str, Any]]:
    from .main import _locked_portraits  # late import
    locked = _locked_portraits()
    prints = _prints()
    ims = db.list_images(limit=MAX_PICS)
    fresh = False
    for im in ims:
        if im["id"] not in prints:
            fp = _fingerprint(config.GALLERY_DIR / im["file"])
            if fp is not None:
                prints[im["id"]] = fp
                fresh = True
    if fresh:
        keep = {im["id"] for im in ims}
        db.set_setting("pic_prints", {k: v for k, v in prints.items() if k in keep})
    by_id = {im["id"]: im for im in ims}
    ids = [i for i in prints if i in by_id]
    seen: set[str] = set()
    groups = []
    buckets: dict[int, list[str]] = {}
    for i in ids:  # pictures that match in the top bits are compared; the rest can't be the same
        buckets.setdefault(prints[i] >> 48, []).append(i)
    for bucket in buckets.values():
        for a in bucket:
            if a in seen:
                continue
            same = [b for b in bucket if b != a and b not in seen and bin(prints[a] ^ prints[b]).count("1") <= NEAR]
            if not same:
                continue
            members = [a, *same]
            seen.update(members)
            items = sorted((by_id[m] for m in members), key=lambda m: (not m.get("favorite"), -m["created_at"]))
            groups.append({"keep": items[0]["id"], "items": [
                {"id": m["id"], "prompt": (m.get("prompt") or "")[:80], "favorite": bool(m.get("favorite")),
                 "created_at": m["created_at"], "locked": m["id"] in locked, "width": m.get("width"), "height": m.get("height")}
                for m in items]})
    return groups


# ---------------------------------------------------------------------------------------------- duplicate models

def _quick_hash(p: Path) -> str:
    h = hashlib.sha1()
    size = p.stat().st_size
    with open(p, "rb") as f:
        h.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(size - (1 << 20))
            h.update(f.read(1 << 20))
    return f"{size}:{h.hexdigest()}"


def model_groups() -> list[dict[str, Any]]:
    found: dict[str, list[Path]] = {}
    for p in config.MODELS_DIR.rglob("*"):
        if p.is_file() and p.suffix.lower() in KINDS["Models"] and p.stat().st_size > 50 << 20:
            try:
                found.setdefault(_quick_hash(p), []).append(p)
            except OSError:
                continue
    return [{"size": int(k.split(":")[0]), "files": [str(x.relative_to(config.MODELS_DIR)) for x in v]}
            for k, v in found.items() if len(v) > 1]


class RemoveIn(BaseModel):
    ids: list[str] = Field(..., max_length=2000)
    confirm: str = ""


@router.get("/api/duplicates")
def api_dupes(models: bool = False) -> dict[str, Any]:
    return {"pictures": picture_groups(), "models": model_groups() if models else []}


@router.post("/api/duplicates/remove")
def api_remove(body: RemoveIn) -> dict[str, Any]:
    """Delete the extra copies you ticked (never a locked look, never the last copy of a group)."""
    if body.confirm != "delete":
        raise HTTPException(400, "Tick that you understand first.")
    from .main import _locked_portraits, _remove_image  # late import
    locked = _locked_portraits()
    groups = picture_groups()
    allowed = set()
    for g in groups:
        ids = [i["id"] for i in g["items"]]
        pick = [i for i in ids if i in body.ids and i not in locked]
        if len(pick) >= len(ids):  # always keep one
            pick = [i for i in pick if i != g["keep"]]
        allowed.update(pick)
    n = 0
    for iid in allowed:
        im = db.get_image(iid)
        if im:
            _remove_image(im)
            n += 1
    return {"removed": n}


# ---------------------------------------------------------------------------------------------- tidy any folder

def _refused(folder: Path) -> str:
    f = folder.resolve()
    if not f.is_dir():
        return "That folder doesn't exist."
    if len(f.parts) <= 1 or f == Path.home():
        return "That's a whole drive or your home folder. Pick a folder inside it, like Downloads."
    low = str(f).lower().replace("\\", "/")
    for bad in ("/windows", "/program files", "/programdata", "/appdata", "/system32", "/usr", "/bin", "/etc", "/proc",
                "/sys", "/var", "/boot"):
        if bad in low:
            return "That's a system folder. Burrow won't move files there."
    for mine in (config.DATA_DIR, config.MODELS_DIR, config.GALLERY_DIR):
        try:
            m = Path(mine).resolve()
            if f == m or m in f.parents or f in m.parents:
                return "That's one of Burrow's own folders (or holds one). Burrow keeps those tidy itself."
        except OSError:
            continue
    return ""


def folder_plan(path: str) -> dict[str, Any]:
    folder = Path(os.path.expanduser(path.strip().strip('"')))
    why = _refused(folder)
    if why:
        raise HTTPException(400, why)
    moves = []
    files = [p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".") and p.name != UNDO_FILE]
    if len(files) > MAX_FILES:
        raise HTTPException(400, f"That folder has {len(files):,} files. Pick one with fewer than {MAX_FILES:,}.")
    for p in sorted(files):
        kind = next((k for k, exts in KINDS.items() if p.suffix.lower() in exts), "Other")
        moves.append({"name": p.name, "to": kind, "bytes": p.stat().st_size})
    counts: dict[str, int] = {}
    for m in moves:
        counts[m["to"]] = counts.get(m["to"], 0) + 1
    return {"folder": str(folder), "moves": moves, "counts": counts,
            "can_undo": (folder / UNDO_FILE).exists()}


def _free_name(dest: Path) -> Path:
    if not dest.exists():
        return dest
    for i in range(2, 1000):
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
    raise HTTPException(409, f"Too many files called {dest.name}.")


def folder_apply(path: str) -> dict[str, Any]:
    plan = folder_plan(path)
    folder = Path(plan["folder"])
    done = []
    for m in plan["moves"]:
        src = folder / m["name"]
        if not src.exists():
            continue
        (folder / m["to"]).mkdir(exist_ok=True)
        dest = _free_name(folder / m["to"] / m["name"])
        shutil.move(str(src), str(dest))
        done.append({"from": m["name"], "to": str(dest.relative_to(folder))})
    old = []
    try:
        old = json.loads((folder / UNDO_FILE).read_text("utf-8")).get("moves", [])
    except (OSError, ValueError):
        pass
    (folder / UNDO_FILE).write_text(json.dumps({"at": time.time(), "moves": old + done}), "utf-8")
    return {"moved": len(done), "counts": plan["counts"]}


def folder_undo(path: str) -> dict[str, Any]:
    folder = Path(os.path.expanduser(path.strip().strip('"')))
    why = _refused(folder)
    if why:
        raise HTTPException(400, why)
    try:
        log = json.loads((folder / UNDO_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "There's nothing to undo in that folder.") from None
    back = 0
    for m in reversed(log.get("moves", [])):
        src, dest = folder / m["to"], folder / m["from"]
        if src.exists() and not dest.exists() and folder in src.resolve().parents:
            shutil.move(str(src), str(dest))
            back += 1
    for k in KINDS.keys() | {"Other"}:  # folders it made and left empty
        d = folder / k
        try:
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
    (folder / UNDO_FILE).unlink(missing_ok=True)
    return {"moved_back": back}


class FolderIn(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000)


@router.post("/api/tidy-folder/plan")
def api_folder_plan(body: FolderIn) -> dict[str, Any]:
    return folder_plan(body.path)


@router.post("/api/tidy-folder/apply")
def api_folder_apply(body: FolderIn) -> dict[str, Any]:
    return folder_apply(body.path)


@router.post("/api/tidy-folder/undo")
def api_folder_undo(body: FolderIn) -> dict[str, Any]:
    return folder_undo(body.path)
