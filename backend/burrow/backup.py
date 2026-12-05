"""One-click backup and restore.

A backup is one .zip file: the database (chats, projects, characters, settings), your gallery pictures, your own
picture recipes and the looks you trained (they take hours to make and can't be downloaded again), plus a list of the
models you had (models themselves are far too big, and can be downloaded again).

Restoring adds the backup's pictures and replaces the database with the backup's, but keeps things that belong to
this PC: the installed-models list (the files are here, not in the backup), your PIN and phone access. A copy of the
database from just before the restore is kept in data/backups/.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import attachments, busy, config, db, families

router = APIRouter()

BACKUP_DIR = config.DATA_DIR / "backups"
KEEP_LOCAL = ("pin_hash", "pin_salt", "pin_sessions", "phone_access", "phone_last_apply", "backup_folder",
              "hf_token", "civitai_token", "api_on", "api_key", "connector_tokens",
              "bot_tokens", "github_token")
# Never written into a backup: a backup may end up on a USB stick or a synced folder, and these unlock your accounts
# (Hugging Face, Civitai) or Burrow itself. After restoring on a new PC you type the keys in Settings again.
SECRETS = ("hf_token", "civitai_token", "pin_hash", "pin_salt", "pin_sessions", "api_key", "connector_tokens",
           "bot_tokens", "github_token")
MAX_UPLOAD = 64 * 1024 ** 3
FORMAT = 1


def _tmp_dir() -> Path:
    d = config.DATA_DIR / ".tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _copy_db(dest: Path, without_secrets: bool = False) -> None:
    """A consistent copy of the live database (safe while Burrow is running)."""
    out = sqlite3.connect(dest)
    try:
        with db.tx() as conn:
            conn.backup(out)
        if without_secrets:
            out.execute(f"DELETE FROM settings WHERE key IN ({','.join('?' * len(SECRETS))})", SECRETS)
            out.commit()
            out.execute("VACUUM")  # so the removed keys don't linger in the file's free space
    finally:
        out.close()


def _files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith("."))


TRAIN_DIR = config.DATA_DIR / "training"  # same folder training.py uses (not imported: backups only read it)
MODEL_KEYS = ("id", "kind", "repo", "name", "files", "size_bytes")


def trained_looks() -> list[dict[str, Any]]:
    """The looks trained on this PC whose file is still here: the model row plus where the file is."""
    out = []
    for m in db.list_models():
        if m["kind"] != "lora" or (m.get("meta") or {}).get("source") != "trained" or not m.get("files"):
            continue
        f = config.kind_dir("lora") / m["files"][0]
        if f.is_file():
            out.append({"model": m, "path": f})
    return out


def _training_notes() -> list[Path]:
    """Each character's training notes (which pictures were picked, the settings), so a restored look can be
    trained further. The big working files of a run are not included."""
    return sorted(TRAIN_DIR.glob("*/session.json")) if TRAIN_DIR.is_dir() else []


def estimate(pictures: bool = True, trained: bool = False) -> dict[str, Any]:
    pics = _files(config.GALLERY_DIR) if pictures else []
    looks = trained_looks() if trained else []
    size = (config.DB_PATH.stat().st_size if config.DB_PATH.exists() else 0) + sum(p.stat().st_size for p in pics) \
        + sum(x["path"].stat().st_size for x in looks) + sum(p.stat().st_size for p in _files(attachments.UPLOADS_DIR))
    return {"pictures": len(pics), "size_bytes": size}


def build(pictures: bool = True, trained: bool = True) -> Path:
    est = estimate(pictures, trained)
    looks = trained_looks() if trained else []
    if shutil.disk_usage(config.DATA_DIR).free < est["size_bytes"] + 512 * 1024 ** 2:
        raise HTTPException(507, "Not enough free disk space to make the backup. Try Disk cleanup first.")
    tmp = Path(tempfile.mkdtemp(dir=_tmp_dir()))
    dbcopy = tmp / "burrow.db"
    _copy_db(dbcopy, without_secrets=True)
    zpath = tmp / "backup.zip"
    manifest = {"app": config.APP_NAME, "version": config.VERSION, "format": FORMAT, "created_at": time.time(),
                "models": [{k: m[k] for k in MODEL_KEYS} for m in db.list_models()],
                "trained": [{**{k: x["model"][k] for k in MODEL_KEYS}, "meta": x["model"].get("meta") or {},
                             "installed_at": x["model"].get("installed_at", 0)} for x in looks]}
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=1))
        z.write(dbcopy, "burrow.db")
        for p in _files(families.USER_RECIPES_DIR):
            z.write(p, "recipes/" + p.relative_to(families.USER_RECIPES_DIR).as_posix())
        for p in (_files(config.GALLERY_DIR) if pictures else []):
            # pictures are already compressed: store them as they are (much faster)
            z.write(p, "images/" + p.relative_to(config.GALLERY_DIR).as_posix(), compress_type=zipfile.ZIP_STORED)
        for p in _files(attachments.UPLOADS_DIR):  # pictures and files sent in chats (part of the chats)
            z.write(p, "uploads/" + p.relative_to(attachments.UPLOADS_DIR).as_posix())
        for x in looks:
            z.write(x["path"], "trained/loras/" + x["path"].name, compress_type=zipfile.ZIP_STORED)
        for p in (_training_notes() if trained else []):
            z.write(p, f"trained/notes/{p.parent.name}/session.json")
    dbcopy.unlink()
    return zpath


@router.get("/api/backup/estimate")
def backup_estimate() -> dict[str, Any]:
    looks = trained_looks()
    return {"with_pictures": estimate(True), "without_pictures": estimate(False),
            "trained": {"count": len(looks), "size_bytes": sum(x["path"].stat().st_size for x in looks)}}


@router.get("/api/backup")
async def download_backup(pictures: bool = True, trained: bool = True) -> FileResponse:
    path = await asyncio.to_thread(build, pictures, trained)
    name = f"Burrow backup {time.strftime('%Y-%m-%d %H%M')}.zip"
    return FileResponse(path, media_type="application/zip", filename=name,
                        background=BackgroundTask(shutil.rmtree, path.parent, True))


def _safe(name: str) -> PurePosixPath | None:
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or not p.parts or "\\" in name:
        return None
    return p


def check(zpath: Path) -> dict[str, Any]:
    try:
        z = zipfile.ZipFile(zpath)
    except zipfile.BadZipFile as e:
        raise HTTPException(400, "That file isn't a Burrow backup (it isn't a .zip file).") from e
    with z:
        names = set(z.namelist())
        if "manifest.json" not in names or "burrow.db" not in names:
            raise HTTPException(400, "That .zip file isn't a Burrow backup.")
        try:
            manifest = json.loads(z.read("manifest.json"))
        except ValueError as e:
            raise HTTPException(400, "The backup's contents list is damaged.") from e
        if int(manifest.get("format", 0)) > FORMAT:
            raise HTTPException(400, "This backup was made by a newer Burrow. Update Burrow first, then restore it.")
        bad = [n for n in names if _safe(n) is None]
        if bad:
            raise HTTPException(400, "The backup contains files in unexpected places, so it wasn't restored.")
    return manifest


def restore(zpath: Path) -> dict[str, Any]:
    manifest = check(zpath)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    before = BACKUP_DIR / f"before-restore-{time.strftime('%Y%m%d-%H%M%S')}.db"
    _copy_db(before)
    keep = {k: db.get_setting(k) for k in KEEP_LOCAL}
    models_here = db.list_models()
    added = 0
    with zipfile.ZipFile(zpath) as z:
        tmp = Path(tempfile.mkdtemp(dir=_tmp_dir()))
        try:
            src_path = tmp / "burrow.db"
            with z.open("burrow.db") as src, open(src_path, "wb") as out:
                shutil.copyfileobj(src, out, 4 * 1024 * 1024)
            src = sqlite3.connect(src_path)
            try:
                if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise HTTPException(400, "The database inside the backup is damaged, so nothing was changed.")
                with db.tx() as conn:
                    src.backup(conn)
                    conn.executescript(db.SCHEMA)  # tables that were added after the backup was made
                    db._migrate(conn)  # noqa: SLF001 - an older backup may lack newer columns
            finally:
                src.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        for info in z.infolist():
            p = _safe(info.filename)
            if p is None or info.is_dir() or len(p.parts) < 2:
                continue
            if p.parts[0] == "trained":  # trained/loras/<file>, trained/notes/<character>/session.json
                if len(p.parts) < 3 or p.parts[1] not in ("loras", "notes"):
                    continue
                root, rest = (config.kind_dir("lora") if p.parts[1] == "loras" else TRAIN_DIR), p.parts[2:]
                ok = len(rest) == 1 and rest[0].endswith(".safetensors") if p.parts[1] == "loras" \
                    else len(rest) == 2 and rest[1] == "session.json"
                if not ok:
                    continue
            elif p.parts[0] in ("images", "recipes"):
                root, rest = (config.GALLERY_DIR if p.parts[0] == "images" else families.USER_RECIPES_DIR), p.parts[1:]
            elif p.parts[0] == "uploads":  # uploads/<chat id>/<file>
                if len(p.parts) != 3:
                    continue
                root, rest = attachments.UPLOADS_DIR, p.parts[1:]
            else:
                continue
            dest = root.joinpath(*rest)
            if dest.exists():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as s, open(dest, "wb") as out:
                shutil.copyfileobj(s, out, 4 * 1024 * 1024)
            added += p.parts[0] == "images"
    # trained looks that came with the backup join this PC's models (a look already here is left alone)
    looks_back = 0
    for m in manifest.get("trained") or []:
        if not isinstance(m, dict) or not m.get("id") or any(x["id"] == m["id"] for x in models_here):
            continue
        files = [f for f in (m.get("files") or []) if isinstance(f, str) and _safe(f) and "/" not in f]
        if not files or not (config.kind_dir("lora") / files[0]).is_file():
            continue
        models_here.append({"id": str(m["id"]), "kind": "lora", "repo": "local", "name": str(m.get("name") or files[0]),
                            "files": files[:1], "size_bytes": (config.kind_dir("lora") / files[0]).stat().st_size,
                            "file_oids": {}, "installed_at": m.get("installed_at") or time.time(),
                            "meta": m.get("meta") if isinstance(m.get("meta"), dict) else {}})
        looks_back += 1
    # things that belong to this PC, not to the backup
    with db.tx() as conn:
        conn.execute("DELETE FROM models")
        for m in models_here:
            conn.execute(
                "INSERT INTO models (id, kind, repo, name, files, size_bytes, file_oids, installed_at, meta)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (m["id"], m["kind"], m["repo"], m["name"], json.dumps(m["files"]), m["size_bytes"],
                 json.dumps(m.get("file_oids") or {}), m["installed_at"], json.dumps(m.get("meta") or {})))
    for k, v in keep.items():
        if v is not None:
            db.set_setting(k, v)
    here = {m["id"] for m in models_here}
    missing = [m["name"] for m in manifest.get("models", []) if m.get("id") not in here]
    return {"ok": True, "pictures_added": added, "trained_added": looks_back, "from_version": manifest.get("version", "?"),
            "created_at": manifest.get("created_at", 0), "missing_models": missing, "saved_before": before.name}


@router.post("/api/restore")
async def upload_restore(request: Request) -> dict[str, Any]:
    """Send the backup .zip as the request body (not a form)."""
    busy.check(what="restore the backup", with_downloads=False)
    tmp = Path(tempfile.mkdtemp(dir=_tmp_dir()))
    zpath = tmp / "upload.zip"
    size = 0
    try:
        with open(zpath, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "That file is too big to be a Burrow backup.")
                f.write(chunk)
        if not size:
            raise HTTPException(400, "No file was received.")
        return await asyncio.to_thread(restore, zpath)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cleanup_tmp() -> None:
    """Remove half-made backups left by a crash."""
    shutil.rmtree(config.DATA_DIR / ".tmp", ignore_errors=True)
    os.makedirs(config.DATA_DIR / ".tmp", exist_ok=True)
