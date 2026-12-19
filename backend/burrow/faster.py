"""v0.57.0 Faster swaps, loading and app.

- Instant return to long chats: when the chat model is put away (for pictures, or a different model), what it had
  already read of the chat is saved to the drive. The first reply after it comes back loads that instead of reading
  the whole chat again. Old saves are cleared so they never take more than a few GB.
- Swap while you type: typing in a chat while the chat model is resting brings it back straight away, and words
  about a picture get the picture model ready in spare RAM.
- You always go first: background writing (summaries, the story keeper, titles, drafts) waits while you are
  waiting for a reply.
- Fresh engines: an engine that has slowed down after hours of use is restarted quietly, only when nothing is
  running.
- Windows speed check: the Windows and NVIDIA settings that quietly slow AI down, each explained, with a fix where
  Burrow can safely make one (and undo it).
- Fastest drive: measures each drive and says where models load fastest.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import os
import re
import shutil
import string
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db, host

router = APIRouter()

# ---------------------------------------------------------------------------------------------- instant return

KV_DIR = config.DATA_DIR / "kv"
KV_SAVES = "kv_saves"  # {conv_id: {"file", "model_id", "ctx", "kv_cache", "mb", "at"}}
KV_CAP_MB = 6144  # never more than this on the drive, oldest go first
KV_MIN_TOKENS = 2000  # short chats are read again in a moment anyway
KV_KEEP = 6


def kv_on() -> bool:
    return bool(db.get_setting("kv_save", True))


def kv_args(help_text: str) -> list[str]:
    """The engine switch that lets it save and load what it has read (only if this engine build has it)."""
    if not kv_on() or "--slot-save-path" not in (help_text or ""):
        return []
    KV_DIR.mkdir(parents=True, exist_ok=True)
    return ["--slot-save-path", str(KV_DIR)]


class _Chat:
    """Which chat the loaded model read last, and whether a saved copy can be loaded for the next reply."""
    conv = ""
    tokens = 0
    fresh = False  # the model was just loaded: the next reply may load a save


state = _Chat()


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", name)[:64]


def saves() -> dict[str, Any]:
    return db.get_setting(KV_SAVES, {}) or {}


def _trim(all_s: dict[str, Any]) -> dict[str, Any]:
    """Keep the newest few, under the size cap; delete the rest from the drive."""
    keep: dict[str, Any] = {}
    total = 0
    for cid, s in sorted(all_s.items(), key=lambda kv: -float(kv[1].get("at") or 0)):
        mb = int(s.get("mb") or 0)
        if len(keep) < KV_KEEP and total + mb <= KV_CAP_MB and (KV_DIR / s["file"]).exists():
            keep[cid] = s
            total += mb
        else:
            with contextlib.suppress(OSError):
                (KV_DIR / s["file"]).unlink(missing_ok=True)
    return keep


def note_reply(conv_id: str, timings: dict[str, Any] | None) -> None:
    """After a reply: which chat the engine now holds, and how long it is."""
    if not conv_id:
        return
    state.conv = conv_id
    t = timings or {}
    state.tokens = int(t.get("prompt_n") or 0) + int(t.get("cache_n") or 0) + int(t.get("predicted_n") or 0)


async def save_before_stop(base_url: str, model_id: str | None, ctx: int, kv_cache: str) -> bool:
    """Called just before the chat engine is stopped. Saves what it read of the last chat, when that's worth it."""
    cid = state.conv
    state.conv, state.fresh = "", False
    if not (kv_on() and cid and model_id and state.tokens >= KV_MIN_TOKENS):
        return False
    name = f"{_safe(cid)}.bin"
    try:
        async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=30) as c:
            r = await c.post(f"{base_url}/slots/0", params={"action": "save"}, json={"filename": name})
        if r.status_code != 200:
            return False
    except httpx.HTTPError:
        return False
    f = KV_DIR / name
    if not f.exists():
        return False
    all_s = saves()
    all_s[cid] = {"file": name, "model_id": model_id, "ctx": ctx, "kv_cache": kv_cache,
                  "mb": max(1, f.stat().st_size // (1024 * 1024)), "at": time.time(), "tokens": state.tokens}
    db.set_setting(KV_SAVES, _trim(all_s))
    return True


def loaded() -> None:
    """The chat engine just finished loading."""
    state.fresh, state.conv, state.tokens = True, "", 0


async def before_reply(conv_id: str, base_url: str, model_id: str | None, ctx: int, kv_cache: str) -> bool:
    """Before the first reply after a load: load the saved copy for this chat if it was made by the same model with
    the same memory settings. Anything else just reads the chat as usual."""
    fresh, state.fresh = state.fresh, False
    if not (fresh and kv_on() and conv_id):
        return False
    s = saves().get(conv_id)
    if not s or s.get("model_id") != model_id or int(s.get("ctx") or 0) != ctx or s.get("kv_cache") != kv_cache:
        return False
    if not (KV_DIR / s["file"]).exists():
        return False
    try:
        async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=60) as c:
            r = await c.post(f"{base_url}/slots/0", params={"action": "restore"}, json={"filename": s["file"]})
        return r.status_code == 200
    except httpx.HTTPError:
        return False


def forget_chat(conv_id: str) -> None:
    all_s = saves()
    s = all_s.pop(conv_id, None)
    if s:
        with contextlib.suppress(OSError):
            (KV_DIR / s["file"]).unlink(missing_ok=True)
        db.set_setting(KV_SAVES, all_s)


# ---------------------------------------------------------------------------------------------- you go first

class _Turns:
    waiting = 0  # replies you are waiting for right now


turns = _Turns()
_mine: contextvars.ContextVar[bool] = contextvars.ContextVar("burrow_your_turn", default=False)


def start_turn() -> contextvars.Token[bool]:
    """A reply you are waiting for starts. Everything it does (summaries for it included) goes ahead; any other
    writing waits until end_turn."""
    turns.waiting += 1
    return _mine.set(True)


def end_turn(token: contextvars.Token[bool] | None) -> None:
    turns.waiting = max(0, turns.waiting - 1)
    if token is not None:
        with contextlib.suppress(ValueError):
            _mine.reset(token)


async def wait_your_turn(limit_s: float = 300) -> None:
    """Every request to the chat engine calls this first: anything that isn't part of a reply you are waiting for
    waits while one is being written."""
    if _mine.get():
        return
    waited = 0.0
    while turns.waiting > 0 and waited < limit_s:
        await asyncio.sleep(0.25)
        waited += 0.25


# ---------------------------------------------------------------------------------------------- fresh engines

FRESH_AFTER_S = 2 * 3600  # only engines that have been running a while
SLOW_RATIO = 0.6  # replies at under 60% of the speed right after loading
SLOW_IN_A_ROW = 3


class _Speed:
    model = ""
    first: list[float] = []
    slow = 0
    restart_due = False


speed = _Speed()


def note_speed(model_id: str | None, timings: dict[str, Any], started_at: float) -> bool:
    """Watch the chat engine's writing speed. True when it has slowed down enough to be worth a restart."""
    tps = float(timings.get("predicted_per_second") or 0)
    if not model_id or tps <= 0 or int(timings.get("predicted_n") or 0) < 40:
        return False
    if speed.model != model_id:
        speed.model, speed.first, speed.slow, speed.restart_due = model_id, [], 0, False
    if len(speed.first) < 3:
        speed.first.append(tps)
        return False
    base = sorted(speed.first)[1]
    if tps < base * SLOW_RATIO and time.time() - started_at > FRESH_AFTER_S:
        speed.slow += 1
    else:
        speed.slow = 0
    speed.restart_due = speed.slow >= SLOW_IN_A_ROW
    return speed.restart_due


def work_waiting() -> bool:
    """v0.91.2 (Ben's project check: a restart between the coordinator's tools and its reply cut off a thread):
    never restart while a check or test run is going, or a thread/goal is queued or working."""
    from . import goals, modeltest, projectcheck, selfcheck
    if any(m.state.get("running") for m in (selfcheck, projectcheck, modeltest)):
        return True
    return any(g.get("state") in ("queued", "running", "planning") for g in goals.all_goals(50))


async def refresh_if_slow() -> bool:
    """Restart the chat engine (same model, same settings) when it slowed down and nothing is running."""
    from . import autolog, busy, llm
    if not speed.restart_due or not db.get_setting("fresh_engines", True):
        return False
    st = llm.manager.status()
    if st["state"] != "ready" or llm.manager.active or turns.waiting or busy.gpu_jobs() or work_waiting():
        return False
    from .vram import swapper
    if swapper.activity:  # a swap to pictures is on its way: that restarts the engine anyway
        return False
    speed.restart_due, speed.slow, speed.first = False, 0, []
    # Load it the way it was asked for: the chat memory you picked (not the squeezed-in size, which load() would
    # then remember as your choice) and with its picture reader if it had one.
    last = db.get_setting("last_model", {}) or {}
    ctx = int(last.get("ctx") or 0) if last.get("model_id") == st["model_id"] else 0
    try:
        await llm.manager.load(st["model_id"], max(ctx, int(st["ctx"] or 0)),
                               None if st["gpu_layers"] == -1 else st["gpu_layers"], vision=bool(st.get("vision")))
    except llm.LoadError:
        return False
    autolog.record("heal", f"{st['model_name']} had slowed down after hours of use, so Burrow restarted it while "
                           "nothing was running.")
    return True


# ---------------------------------------------------------------------------------------------- swap while you type

PICTURE_WORDS = re.compile(r"\b(draw|picture|image|photo|pic|show me|illustrat|paint|portrait|sketch|clip|video|"
                           r"animate)\w*", re.I)


class EarlyIn(BaseModel):
    text: str = Field("", max_length=4000)


@router.post("/api/swap/early")
async def swap_early(body: EarlyIn) -> dict[str, Any]:
    """The message box calls this while you type. Never waits, never interrupts a running job."""
    from . import busy, hold, images
    from .vram import swapper
    if not db.get_setting("swap_early", True):
        return {"started": ""}
    if PICTURE_WORDS.search(body.text or "") and db.get_setting("pictures", True):
        swapper.preload_images()  # spare RAM only: nothing leaves the graphics card yet
    if swapper.swapped_out and not swapper.activity and not images.manager.busy() and not busy.gpu_jobs() \
            and not hold.busy():
        asyncio.get_running_loop().create_task(_bring_back())
        return {"started": "chat"}
    return {"started": ""}


async def _bring_back() -> None:
    from . import images
    from .vram import swapper
    try:
        await swapper.ensure_chat(images_busy=images.manager.busy)
    except Exception:  # noqa: BLE001 - the message itself will try again and show what's wrong
        logging.info("Early swap back didn't work; the message will try again")


# ---------------------------------------------------------------------------------------------- Windows speed check

HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"


def _run(args: list[str], timeout: float = 15) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, errors="replace", **host.no_window())
        return (r.stdout or "") + (r.stderr or "")
    except Exception:  # noqa: BLE001
        return ""


def _power_plan() -> tuple[str, str]:
    out = _run(["powercfg", "/getactivescheme"])
    m = re.search(r"([0-9a-f]{8}-[0-9a-f-]{27})\s*\((.+?)\)", out, re.I)
    return (m.group(1).lower(), m.group(2)) if m else ("", "")


def _reg_dword(key: str, name: str) -> int | None:
    out = _run(["reg", "query", key, "/v", name])
    m = re.search(rf"{name}\s+REG_DWORD\s+0x([0-9a-f]+)", out, re.I)
    return int(m.group(1), 16) if m else None


def windows_checks() -> list[dict[str, Any]]:
    """Each check: {key, ok, title, why, fix (Burrow can do it) or steps (you do it)}."""
    out: list[dict[str, Any]] = []
    if not host.WINDOWS:
        return out
    guid, name = _power_plan()
    if guid:
        ok = guid in (HIGH_PERF, ULTIMATE) or "perform" in name.lower()
        out.append({"key": "power", "ok": ok, "title": f'Power plan: "{name}"',
                    "why": "Balanced and power saver plans let the processor and card slow down between bursts, "
                           "which makes loading and writing slower.",
                    "fix": None if ok else "Use High performance while Burrow is open (your plan comes back when "
                                           "Burrow closes)"})
    hags = _reg_dword(r"HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode")
    if hags is not None:
        out.append({"key": "hags", "ok": hags == 2, "title": "Hardware-accelerated GPU scheduling",
                    "why": "Lets the graphics card plan its own work, which helps when pictures and the screen "
                           "share the card.",
                    "steps": ["Open Start and type Graphics settings, press Enter",
                              "Turn on Hardware-accelerated GPU scheduling", "Restart the PC"] if hags != 2 else []})
    exe = shutil.which("nvidia-smi")
    drv = _run([exe, "--query-gpu=driver_version", "--format=csv,noheader"]).strip().splitlines()[0:1] if exe else []
    drv = drv[0].strip() if drv else ""
    if drv:
        try:
            major = int(drv.split(".")[0])
        except ValueError:
            major = 0
        old = 0 < major < 550
        out.append({"key": "driver", "ok": not old, "title": f"Graphics driver {drv}",
                    "why": "Older drivers are slower with the newest picture and chat engines.",
                    "steps": ["Open the NVIDIA app (or GeForce Experience)", "Drivers → Check for updates → "
                              "Download, then Express installation"] if old else []})
    out.append({"key": "sysmem", "ok": None, "title": "CUDA system memory fallback",
                "why": "When this is on, a model that doesn't fit spills into normal memory and runs many times "
                       "slower instead of stopping safely. Burrow's fit checks work best with it off for Burrow's "
                       "engines. Windows doesn't let apps read this setting, so check it once by hand.",
                "steps": ["Right-click the desktop → NVIDIA Control Panel", "Manage 3D settings → Program Settings",
                          "Add → Browse to Burrow's engines folder and pick llama-server.exe and python.exe",
                          'Set "CUDA - Sysmem Fallback Policy" to "Prefer No Sysmem Fallback" → Apply']})
    try:
        import psutil  # type: ignore[import-not-found]
        swap = psutil.swap_memory().total // (1024 ** 3)
    except Exception:  # noqa: BLE001
        swap = -1
    if swap >= 0:
        ok = swap >= 16
        out.append({"key": "pagefile", "ok": ok, "title": f"Page file: {swap} GB",
                    "why": "Loading big models briefly needs room past your RAM. Too small a page file can make "
                           "loading fail or Windows stutter.",
                    "steps": [] if ok else ["Start → type View advanced system settings → Enter",
                                            "Performance → Settings → Advanced → Virtual memory → Change",
                                            "Tick Automatically manage paging file size → OK, then restart"]})
    return out


def use_high_performance() -> dict[str, Any]:
    if not host.WINDOWS:
        raise ValueError("This is only for Windows.")
    guid, _ = _power_plan()
    if guid and guid not in (HIGH_PERF, ULTIMATE):
        db.set_setting("power_plan_before", guid)
    _run(["powercfg", "/setactive", HIGH_PERF])
    if _power_plan()[0] != HIGH_PERF:  # some PCs hide it: make a copy of it first
        out = _run(["powercfg", "-duplicatescheme", HIGH_PERF])
        m = re.search(r"([0-9a-f]{8}-[0-9a-f-]{27})", out, re.I)
        if m:
            _run(["powercfg", "/setactive", m.group(1)])
    return {"checks": windows_checks()}


def put_power_plan_back() -> None:
    """When Burrow closes: the plan you had before."""
    before = db.get_setting("power_plan_before", "")
    if before and host.WINDOWS:
        _run(["powercfg", "/setactive", before])
        db.set_setting("power_plan_before", "")


# ---------------------------------------------------------------------------------------------- fastest drive

def _drives() -> list[Path]:
    if host.WINDOWS:
        out = []
        for letter in string.ascii_uppercase[2:]:
            p = Path(f"{letter}:\\")
            if p.exists():
                out.append(p)
        return out
    return [config.MODELS_DIR] if config.MODELS_DIR.exists() else []


_made: list[Path] = []


def _test_dir(drive: Path) -> Path | None:
    """A folder on that drive Burrow may write a test file in."""
    if config.MODELS_DIR.anchor and Path(config.MODELS_DIR.anchor) == drive:
        return config.MODELS_DIR
    for cand in (drive / "Burrow", drive):
        try:
            if not cand.exists():
                cand.mkdir()
                _made.append(cand)  # removed again after the test if it's still empty
            probe = cand / ".burrow-probe"
            probe.write_bytes(b"x")
            probe.unlink()
            return cand
        except OSError:
            continue
    return None


def drive_speed(folder: Path, mb: int = 256) -> float:
    tmp = folder / f".burrow-speedtest-{os.getpid()}"
    block = os.urandom(4 * 1024 * 1024)
    try:
        with open(tmp, "wb", buffering=0) as f:
            for _ in range(mb // 4):
                f.write(block)
            os.fsync(f.fileno())
        fd = os.open(tmp, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        try:
            if hasattr(os, "posix_fadvise"):
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            t0 = time.monotonic()
            while os.read(fd, 4 * 1024 * 1024):
                pass
            return mb / max(time.monotonic() - t0, 1e-3)
        finally:
            os.close(fd)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


def fastest_drive() -> dict[str, Any]:
    """Measure every drive with room and say whether models would load faster somewhere else.

    Windows keeps a file it just wrote in RAM, so the numbers are only a guide; a drive has to be clearly faster
    (half again) before Burrow suggests a move."""
    from . import storage
    used = sum(f.stat().st_size for f in config.MODELS_DIR.rglob("*") if f.is_file()) if config.MODELS_DIR.exists() else 0
    here = Path(config.MODELS_DIR.anchor or "/")
    rows = []
    for d in _drives():
        folder = _test_dir(d)
        if not folder:
            continue
        try:
            free = shutil.disk_usage(folder).free
            if free < 2 * 1024 ** 3:
                continue
            mb_s = drive_speed(folder)
        except OSError:
            continue
        rows.append({"drive": str(d), "read_mb_s": round(mb_s), "rating": storage.rate(mb_s),
                     "free_gb": round(free / 1024 ** 3), "models_here": d == here,
                     "fits_models": free > used + 10 * 1024 ** 3})
    for d in _made:
        with contextlib.suppress(OSError):
            d.rmdir()
    _made.clear()
    cur = next((r for r in rows if r["models_here"]), None)
    best = max((r for r in rows if r["fits_models"] and not r["models_here"]), key=lambda r: r["read_mb_s"], default=None)
    tip = None
    if cur and best and best["read_mb_s"] >= cur["read_mb_s"] * 1.5:
        tip = {"drive": best["drive"], "times": round(best["read_mb_s"] / max(cur["read_mb_s"], 1), 1),
               "folder": str(Path(best["drive"]) / "Burrow" / "models")}
    out = {"drives": rows, "models_gb": round(used / 1024 ** 3, 1), "tip": tip, "at": time.time()}
    db.set_setting("drive_check", out)
    return out


move = {"state": "idle", "done_gb": 0.0, "total_gb": 0.0, "to": "", "error": ""}


def _files(root: Path) -> list[Path]:
    return [f for f in root.rglob("*") if f.is_file() and not f.name.startswith(".burrow-")]


async def move_models(to: str) -> None:
    """Copy every model to the faster drive, check each copy, then point Burrow there (used after a restart). The old
    copy is only deleted later, by "Delete the old copy", once Burrow runs from the new place and every file is there."""
    from . import desktop
    src = config.MODELS_DIR
    dst = Path(to)
    try:
        if not host.DESKTOP:
            raise ValueError("Moving models is only for the Burrow desktop app.")
        if ((desktop.status().get("sharing") or {}).get("on")):
            raise ValueError("Models are shared with your other Windows accounts, so they stay in the shared folder.")
        if dst.resolve() == src.resolve() or src.resolve() in dst.resolve().parents:
            raise ValueError("That is where the models already are.")
        dst.mkdir(parents=True, exist_ok=True)
        files = await asyncio.to_thread(_files, src)
        total = sum(f.stat().st_size for f in files)
        if shutil.disk_usage(dst).free < total + 5 * 1024 ** 3:
            raise ValueError("Not enough free space on that drive for all your models.")
        move.update(state="working", done_gb=0.0, total_gb=round(total / 1024 ** 3, 1), to=str(dst), error="")
        done = 0
        for f in files:
            target = dst / f.relative_to(src)
            size = f.stat().st_size
            if not (target.exists() and target.stat().st_size == size):
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_name(target.name + ".burrow-part")
                await asyncio.to_thread(shutil.copyfile, f, part)
                if part.stat().st_size != size:
                    raise OSError(f"The copy of {f.name} came out the wrong size.")
                os.replace(part, target)
            done += size
            move["done_gb"] = round(done / 1024 ** 3, 1)
        host.save_folders({"models": str(dst)})
        (host.home() / "restart-needed").write_text("folders")
        db.set_setting("models_old_copy", str(src))
        move.update(state="done")
    except Exception as e:  # noqa: BLE001 - nothing was switched over, so Burrow keeps using the old place
        move.update(state="error", error=str(e)[:300])


def old_copy() -> dict[str, Any] | None:
    """After a move and a restart: the old models folder, when every file in it is also in the new one."""
    old = db.get_setting("models_old_copy", "")
    if not old or not Path(old).exists() or Path(old).resolve() == config.MODELS_DIR.resolve():
        return None
    return {"folder": old}


def delete_old_copy() -> dict[str, Any]:
    info = old_copy()
    if not info:
        raise ValueError("There is no old copy to delete.")
    old = Path(info["folder"])
    for f in _files(old):
        new = config.MODELS_DIR / f.relative_to(old)
        if not (new.exists() and new.stat().st_size == f.stat().st_size):
            raise ValueError(f"{f.name} isn't in the new place yet, so the old copy was kept.")
    shutil.rmtree(old, ignore_errors=True)
    db.set_setting("models_old_copy", "")
    return {"deleted": str(old)}


# ---------------------------------------------------------------------------------------------- API

@router.get("/api/faster")
def faster_status() -> dict[str, Any]:
    all_s = saves()
    return {"kv_save": kv_on(), "kv_saves": len(all_s), "kv_mb": sum(int(s.get("mb") or 0) for s in all_s.values()),
            "swap_early": bool(db.get_setting("swap_early", True)),
            "fresh_engines": bool(db.get_setting("fresh_engines", True)),
            "drive_check": db.get_setting("drive_check", None), "windows": host.WINDOWS, "desktop": host.DESKTOP,
            "move": move, "old_copy": old_copy()}


class FasterIn(BaseModel):
    kv_save: bool | None = None
    swap_early: bool | None = None
    fresh_engines: bool | None = None


@router.post("/api/faster")
def faster_set(body: FasterIn) -> dict[str, Any]:
    for k, v in body.model_dump().items():
        if v is not None:
            db.set_setting(k, v)
    if body.kv_save is False:
        for cid in list(saves()):
            forget_chat(cid)
    return faster_status()


@router.get("/api/faster/windows")
async def get_windows_checks() -> dict[str, Any]:
    return {"checks": await asyncio.to_thread(windows_checks)}


@router.post("/api/faster/windows/power")
async def fix_power() -> dict[str, Any]:
    try:
        return await asyncio.to_thread(use_high_performance)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/faster/drives")
async def check_drives() -> dict[str, Any]:
    return await asyncio.to_thread(fastest_drive)


class MoveIn(BaseModel):
    to: str = Field(..., min_length=3, max_length=500)


@router.post("/api/faster/move-models")
async def start_move(body: MoveIn) -> dict[str, Any]:
    if move["state"] == "working":
        raise HTTPException(409, "Already moving.")
    move.update(state="working", error="", done_gb=0.0)
    asyncio.get_running_loop().create_task(move_models(body.to))
    return faster_status()


@router.post("/api/faster/delete-old-models")
async def delete_old() -> dict[str, Any]:
    try:
        await asyncio.to_thread(delete_old_copy)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return faster_status()
