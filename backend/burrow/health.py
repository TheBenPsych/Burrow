"""v0.43.0 Health check on open, and auto tidy.

When Burrow opens (and every half hour while it's open) it checks:
- free disk space where models and your things are kept,
- that every installed model's files are still there and the right size,
- that the chat and picture engines are in place,
- that the database (chats, characters, settings) reads back cleanly.
What it can fix by itself it fixes (temporary files when the disk runs low, model rows whose files are gone); the
rest shows up as a short list with a Fix button. Auto tidy never touches models, pictures, chats or characters.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from . import autolog, config, db

router = APIRouter()

GB = 1024 ** 3
LOW_GB = 15       # below this, auto tidy clears temporary files by itself
CRITICAL_GB = 5   # below this, a red warning (downloads and pictures may fail)
EVERY = 30 * 60   # seconds between checks while Burrow is open
last: dict[str, Any] = {"checked_at": 0.0, "problems": [], "fixed": []}


def _free(path: Path) -> int:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return -1


def _drives() -> list[tuple[str, Path]]:
    """The folders worth watching, one per drive (the models folder and the data folder are often on one drive)."""
    out: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for name, p in (("models", config.MODELS_DIR), ("your things", config.DATA_DIR), ("pictures", Path(config.GALLERY_DIR))):
        try:
            dev = str(Path(p).stat().st_dev)
        except OSError:
            continue
        if dev in seen:
            continue
        seen.add(dev)
        out.append((name, Path(p)))
    return out


# ---------------- auto tidy ----------------

def tidy_files() -> int:
    """Clear the safe things (unfinished downloads, the picture engine's scratch files, engine caches). Returns bytes
    freed. Never models, pictures, chats or characters: those are only ever removed by you."""
    from . import cleanup, upkeep  # late import
    freed = 0
    paths = [Path(f["path"]) for f in upkeep.leftovers()] + cleanup._engine_temp() + cleanup._cache_files()
    for p in paths:
        try:
            size = p.stat().st_size
            p.unlink()
            freed += size
        except OSError:
            pass  # in use or already gone: fine
    for log in config.LOG_DIR.glob("*.log"):  # logs over 50 MB keep their last 2 MB
        try:
            if log.stat().st_size > 50 * 2 ** 20:
                with open(log, "rb") as f:
                    f.seek(-2 * 2 ** 20, 2)
                    tail = f.read()
                before = log.stat().st_size
                log.write_bytes(tail)
                freed += before - len(tail)
        except OSError:
            pass
    return freed


def _busy() -> bool:
    from . import busy, downloads  # late import
    return busy.gpu_jobs() or downloads.manager.busy()


async def auto_tidy(force: bool = False) -> int:
    """Tidy by itself when a drive runs low (or when asked). Returns bytes freed."""
    if not force:
        if not db.get_setting("auto_tidy", True):
            return 0
        if not any(0 <= _free(p) < LOW_GB * GB for _, p in _drives()):
            return 0
    if _busy():
        return 0
    freed = await asyncio.to_thread(tidy_files)
    if freed >= 50 * 2 ** 20 or (force and freed):
        autolog.record("tidy", f"Disk space was low, so Burrow cleared {freed / GB:.1f} GB of temporary files "
                       "(unfinished downloads, engine scratch files and caches). Nothing of yours was touched."
                       if not force else f"Cleared {freed / GB:.1f} GB of temporary files.")
    return freed


# ---------------- the checks ----------------

def _problem(key: str, level: str, title: str, detail: str, action: str = "", label: str = "", **extra: Any) -> dict[str, Any]:
    return {"key": key, "level": level, "title": title, "detail": detail,
            "fix": {"action": action, "label": label} if action else None, **extra}


def check_disk() -> list[dict[str, Any]]:
    out = []
    for name, p in _drives():
        free = _free(p)
        if free < 0:
            continue
        if free < CRITICAL_GB * GB:
            out.append(_problem(f"disk:{name}", "bad", f"Almost no disk space left ({free / GB:.1f} GB)",
                                f"The drive with your {name} is nearly full. Downloads and new pictures can fail. "
                                "Burrow has cleared what it safely can; remove models you don't use in "
                                "Settings → Storage.", "tidy", "Clear temporary files"))
        elif free < LOW_GB * GB:
            out.append(_problem(f"disk:{name}", "warn", f"Disk space is getting low ({free / GB:.0f} GB)",
                                f"The drive with your {name} has under {LOW_GB} GB free.", "tidy", "Clear temporary files"))
    return out


def check_models() -> list[dict[str, Any]]:
    out = []
    for m in db.list_models():
        root = config.kind_dir(m["kind"])
        files = [root / f for f in m["files"]]
        missing = [f for f in files if not f.exists()]
        if missing and len(missing) == len(files):
            out.append(_problem(f"gone:{m['id']}", "warn", f"{m['name']}: its files are gone",
                                "The model's files were moved or deleted outside Burrow, so it can't be used.",
                                "forget_model", "Take it off the list", model_id=m["id"]))
            continue
        if missing:
            out.append(_problem(f"missing:{m['id']}", "bad", f"{m['name']}: part of it is missing",
                                f"{len(missing)} of its {len(files)} files are missing. Download it again from Models.",
                                "redownload", "Download it again", model_id=m["id"]))
            continue
        try:
            size = sum(f.stat().st_size for f in files)
        except OSError:
            continue
        if m["kind"] == "llm" and m.get("size_bytes") and size < m["size_bytes"] * 0.98:
            out.append(_problem(f"short:{m['id']}", "bad", f"{m['name']}: the file looks damaged",
                                "It's smaller than when it was installed, so it was probably cut short. "
                                "Download it again from Models.", "redownload", "Download it again", model_id=m["id"]))
    return out


def check_engines() -> list[dict[str, Any]]:
    out = []
    if db.list_models("llm") and not Path(config.LLAMA_SERVER_BIN).exists():
        out.append(_problem("engine:chat", "bad", "The chat engine is missing",
                            "Burrow can't write replies without it. Run the Burrow installer again to put it back."))
    from . import pictures  # late import
    if pictures.image_models() and not Path(config.COMFY_MAIN).exists():
        out.append(_problem("engine:pictures", "warn", "The picture engine is missing",
                            "Pictures can't be made until it's back. Settings → Desktop app sets it up again."))
    return out


def check_database() -> list[dict[str, Any]]:
    try:
        with db.tx() as conn:
            ok = conn.execute("PRAGMA quick_check").fetchone()[0]
    except Exception as e:  # noqa: BLE001
        ok = str(e)
    if ok == "ok":
        return []
    return [_problem("database", "bad", "Your chats file has a problem",
                     f"The database didn't read back cleanly ({str(ok)[:120]}). Make a backup now from Settings → "
                     "Storage and backups, then use Copy for Claude.")]


def forget_missing() -> list[str]:
    """Take models whose files are all gone off the list (nothing is deleted: the files are already gone)."""
    gone = []
    for m in db.list_models():
        folder = config.kind_dir(m["kind"])
        # v0.97.1: a models drive that's unplugged (or a folder that's gone) isn't "files deleted": keep the list
        if not folder.exists() or not Path(folder.anchor or "/").exists() or not any(folder.iterdir()):
            continue
        files = [folder / f for f in m["files"]]
        if files and not any(f.exists() for f in files):
            db.delete_model(m["id"])
            gone.append(m["name"])
    return gone


async def run(auto_fix: bool = True) -> dict[str, Any]:
    fixed: list[str] = []
    if auto_fix:
        freed = await auto_tidy()
        if freed:
            fixed.append(f"Cleared {freed / GB:.1f} GB of temporary files")
    problems: list[dict[str, Any]] = []
    for fn in (check_disk, check_models, check_engines, check_database):
        try:
            problems += await asyncio.to_thread(fn)
        except Exception:  # noqa: BLE001 - one check that can't run never hides the others
            pass
    last.update(checked_at=time.time(), problems=problems, fixed=fixed)
    return dict(last)


async def watch() -> None:
    """Check on open, then every half hour while Burrow is open. Waits a little first so opening stays quick."""
    await asyncio.sleep(20)
    from . import llm  # v0.90.3: never compete with the chat model for the drive while it loads at start-up
    for _ in range(240):
        if llm.manager.state != "loading":
            break
        await asyncio.sleep(0.5)
    while True:
        try:
            await run()
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(EVERY)


@router.get("/api/checkup")
def get_health() -> dict[str, Any]:
    return dict(last)


@router.post("/api/checkup/run")
async def check_now() -> dict[str, Any]:
    return await run()


@router.post("/api/checkup/fix/{key:path}")
async def fix(key: str) -> dict[str, Any]:
    p = next((x for x in last["problems"] if x["key"] == key), None)
    if not p or not p.get("fix"):
        raise HTTPException(404, "That problem is already gone. Press Check again.")
    action = p["fix"]["action"]
    if action == "tidy":
        freed = await auto_tidy(force=True)
        msg = f"Cleared {freed / GB:.1f} GB." if freed else "There were no temporary files left to clear."
    elif action == "forget_model":
        m = db.get_model(p["model_id"])
        if m:
            db.delete_model(m["id"])
            autolog.record("models", f"Took {m['name']} off the models list (its files were already gone).")
        msg = "Taken off the list."
    elif action == "redownload":
        msg = await redownload(p["model_id"])
    else:
        raise HTTPException(400, "Unknown fix.")
    await run(auto_fix=False)
    return {"message": msg, **last}


async def redownload(model_id: str) -> str:
    """Download a damaged chat model again: the same files from the same place (like the model update button)."""
    from . import downloads, hf, llm  # late import
    m = db.get_model(model_id)
    if not m:
        raise HTTPException(404, "That model isn't installed any more.")
    if m["kind"] != "llm" or not m.get("repo") or m["repo"] == "local" or not m.get("file_oids"):
        raise HTTPException(409, "Burrow can't fetch this one again by itself. Find it again in Models and download it.")
    if llm.manager.model_id == model_id:
        await llm.manager.unload()
    files = list(m["file_oids"])
    key = m["files"][0].removeprefix(downloads.repo_dir(m["repo"]) + "/")
    key = hf.SPLIT_RE.match(key).group("base") if hf.SPLIT_RE.match(key) else key[:-5]
    downloads.delete_files(m)
    db.delete_model(model_id)
    llm.forget_model(model_id)
    downloads.manager.clear(model_id)
    job = downloads.manager.start(m["repo"], key, files, m["size_bytes"], m["file_oids"], "")
    job["name"] = m["name"]
    autolog.record("download", f"{m['name']} was damaged, so Burrow is downloading it again.")
    return "Downloading it again. You can follow it on the Models page."
