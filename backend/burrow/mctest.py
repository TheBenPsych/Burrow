"""Test the mod in Minecraft (v0.48, desktop app): start the real game with the mod, read its log, and when it
crashes let the coding helper fix it.

It runs the mod project's own Gradle "runClient" (the way mod makers test their mods), so Minecraft opens on your PC
with only this mod (and its loader). The first time, Gradle downloads Minecraft and the loader (about 1 GB, 5-10
minutes); later runs start in about a minute. The right Java comes along by itself (Java 21 for Minecraft 1.20.5 and
newer, Java 17 before that) into Burrow's own tools folder; nothing is installed in Windows.

Before the game opens, Burrow gives back the graphics card memory it holds (chat model and picture engine), so the
game and Burrow never fight over it. If the build or the game crashes, Burrow reads the crash report, names the cause
and starts a coding helper job that fixes it. Then you press Test again."""
from __future__ import annotations

import asyncio
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException

from . import config, crashlog, db, host

router = APIRouter()

TOOLS = config.DATA_DIR / "tools"
LOGS = config.DATA_DIR / "code-meta" / "mctest"
GAME_MB = 3000  # graphics card memory to leave free for Minecraft
KEEP_LINES = 400
READY = re.compile(r"Sound engine started|Created: \d+x\d+x\d+ minecraft:textures/atlas|Narrator library|"
                   r"Backend library: LWJGL", re.I)
BUILD_FAIL = re.compile(r"BUILD FAILED|Compilation failed|error: |Could not resolve|FAILURE: Build failed", re.I)
CRASH = re.compile(r"---- Minecraft Crash Report ----|Game crashed|has crashed|Exception in thread \"Render thread\"|"
                   r"Mixin apply .* failed|Missing or unsupported mandatory dependencies", re.I)

_runs: dict[str, dict[str, Any]] = {}
_procs: dict[str, asyncio.subprocess.Process] = {}
FIX_ASK = """Minecraft {what} when I tested the mod with runClient. Find the cause and fix it, then build it to check.

What Burrow read from the {where}:
{note}

The end of the log:
```
{tail}
```"""


def allowed() -> tuple[bool, str]:
    """Only where there's a screen to show the game on: the Windows desktop app (tests may allow it)."""
    if os.environ.get("BURROW_MCTEST_ANY") == "1":
        return True, ""
    if sys.platform != "win32":
        return False, "Testing in Minecraft needs the Burrow desktop app on Windows (the game opens on your screen)."
    return True, ""


def gradlew(root: Path) -> Path | None:
    for name in (("gradlew.bat", "gradlew") if sys.platform == "win32" else ("gradlew",)):
        if (root / name).exists():
            return root / name
    return None


def mc_version(root: Path) -> str:
    for f in ("gradle.properties", "build.gradle", "build.gradle.kts"):
        p = root / f
        if p.exists():
            m = re.search(r"(?:minecraft_version|minecraftVersion|mc_version)\s*[=:]\s*['\"]?([0-9][0-9.]*)",
                          p.read_text(encoding="utf-8", errors="replace"))
            if m:
                return m.group(1)
    return ""


def java_needed(version: str) -> int:
    parts = [int(x) for x in re.findall(r"\d+", version)[:3]] + [0, 0, 0]
    major, minor, patch = parts[:3]
    if major == 1 and (minor > 20 or (minor == 20 and patch >= 5)):
        return 21
    if major >= 26 or (major == 1 and minor >= 18):  # new-style versions (26.x) also need a modern Java
        return 21 if major >= 26 else 17
    return 17


def _java_home_ok(home: Path, want: int) -> bool:
    rel = home / "release"
    if not rel.exists():
        return False
    m = re.search(r'JAVA_VERSION="(\d+)', rel.read_text(encoding="utf-8", errors="replace"))
    return bool(m and int(m.group(1)) == want)


def find_java(want: int) -> Path | None:
    mine = TOOLS / f"jdk-{want}"
    if mine.exists():
        for home in [mine, *[p for p in mine.iterdir() if p.is_dir()]]:
            if _java_home_ok(home, want):
                return home
    env = os.environ.get("JAVA_HOME")
    if env and _java_home_ok(Path(env), want):
        return Path(env)
    return None


async def get_java(want: int, run: dict[str, Any]) -> Path:
    """Java `want` in Burrow's tools folder (downloaded once from Adoptium, the free OpenJDK builds)."""
    from . import desktop
    have = find_java(want)
    if have:
        return have
    from . import modes
    if not modes.online_allowed():
        raise RuntimeError(f"Java {want} is needed and going online is off in Settings → Privacy.")
    run["status"] = f"Getting Java {want} (once, about 190 MB)…"
    os_name = "windows" if sys.platform == "win32" else "linux"
    url = (f"https://api.adoptium.net/v3/assets/latest/{want}/hotspot?architecture=x64&image_type=jdk&os={os_name}"
           "&vendor=eclipse")
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
        r = await c.get(url)
        r.raise_for_status()
        pkg = r.json()[0]["binary"]["package"]
    item = {"url": pkg["link"], "size": int(pkg.get("size") or 0), "sha256": pkg.get("checksum") or "",
            "name": f"Java {want}"}
    archive = TOOLS / pkg["name"]
    job: dict[str, Any] = {}
    await desktop.download(item, archive, job)
    run["status"] = f"Unpacking Java {want}…"
    dest = TOOLS / f"jdk-{want}"
    if archive.suffix == ".zip":
        await asyncio.to_thread(desktop.unpack, archive, dest)
    else:
        import tarfile
        def untar() -> None:
            with tarfile.open(archive) as t:
                t.extractall(dest, filter="data")
        await asyncio.to_thread(untar)
    archive.unlink(missing_ok=True)
    have = find_java(want)
    if not have:
        raise RuntimeError(f"Java {want} downloaded, but Burrow couldn't find it in the folder.")
    return have


def status(pid: str) -> dict[str, Any]:
    from . import coder
    ok, why = allowed()
    run = _runs.get(pid) or {"state": "idle"}
    root = coder.project_root(pid)
    can = ok and gradlew(root) is not None
    reason = why or ("" if gradlew(root) else "This project has no Gradle wrapper (gradlew), so it can't run Minecraft.")
    return {**{k: v for k, v in run.items() if k not in ("lines", "task")}, "possible": can, "reason": reason,
            "autofix": bool(db.get_setting("mctest_autofix", True)),
            "tail": "\n".join((run.get("lines") or [])[-40:])}


def _newest_crash(root: Path, since: float) -> Path | None:
    folder = root / "run" / "crash-reports"
    if not folder.exists():
        return None
    files = [p for p in folder.glob("*.txt") if p.stat().st_mtime >= since - 1]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def _fix(pid: str, run: dict[str, Any], text: str, what: str, where: str) -> None:
    """Start a coding helper job that fixes the crash (unless it's busy or this is turned off)."""
    from . import coder
    info = crashlog.read(text) if crashlog.looks_like(text) else {}
    run["crash"] = {k: info.get(k) for k in ("kind", "title", "error", "caused_by", "mods", "fixes")} if info else {}
    if not db.get_setting("mctest_autofix", True):
        return
    if coder.busy():
        run["fix_note"] = "The coding helper is busy, so it didn't start fixing. Press Fix it when it's free."
        return
    note = (crashlog.note(text) if info else "") or "(no crash report; see the log)"
    tail = "\n".join((run.get("lines") or [])[-120:])[-8000:]
    t = coder.new_task(pid, f"Fix the {'build' if what == 'failed to build' else 'crash'} from testing")
    coder.start(t, FIX_ASK.format(what=what, where=where, note=note[:4000], tail=tail))
    run["fix_task"] = t["id"]


async def _run(pid: str, root: Path) -> None:
    from . import gpu, upkeep
    run = _runs[pid]
    started = time.time()
    try:
        want = java_needed(mc_version(root))
        home = await get_java(want, run)
        g = gpu.status(0)
        if g.get("available") and g.get("free_mb", 0) < GAME_MB:
            run["status"] = "Giving the graphics card memory back for the game…"
            try:
                await upkeep.free_memory()
            except HTTPException as e:
                raise RuntimeError(str(e.detail)) from e
        run.update(state="building", status="Building the mod and starting Minecraft (the first time Gradle downloads "
                                            "Minecraft: about 5-10 minutes)…")
        LOGS.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "JAVA_HOME": str(home), "GRADLE_OPTS": "-Dorg.gradle.daemon=false"}
        env["PATH"] = str(home / "bin") + os.pathsep + env.get("PATH", "")
        wrapper = gradlew(root)
        if wrapper is None:
            raise RuntimeError("This project has no gradlew.")
        if sys.platform != "win32":
            wrapper.chmod(wrapper.stat().st_mode | 0o111)
        cmd = [str(wrapper), "runClient", "--console=plain"]
        kw = host.spawn_kwargs()
        if sys.platform == "win32":
            kw = {"creationflags": getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0x8000000)}
        proc = await asyncio.create_subprocess_exec(*cmd, cwd=str(root), env=env, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT, **kw)
        _procs[pid] = proc
        lines: list[str] = run["lines"]
        build_failed = crashed = False
        assert proc.stdout is not None
        async for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip()
            lines.append(line)
            del lines[:-KEEP_LINES]
            if run["state"] == "building" and READY.search(line):
                run.update(state="running", status="Minecraft is open. Try the mod, then close the game.")
            if run["state"] == "building" and BUILD_FAIL.search(line):
                build_failed = True
            if CRASH.search(line):
                crashed = True
        code = await proc.wait()
        crash_file = _newest_crash(root, started)
        if crash_file or crashed or (code != 0 and run["state"] == "running"):
            text = crash_file.read_text(encoding="utf-8", errors="replace") if crash_file else "\n".join(lines)
            run.update(state="crashed", status="Minecraft crashed." + (" The coding helper is fixing it."
                                                                      if db.get_setting("mctest_autofix", True) else ""))
            _fix(pid, run, text, "crashed", "crash report" if crash_file else "game log")
        elif code != 0 or build_failed:
            run.update(state="build_failed", status="The mod didn't build." + (" The coding helper is fixing it."
                                                                              if db.get_setting("mctest_autofix", True) else ""))
            _fix(pid, run, "\n".join(lines), "failed to build", "build log")
        else:
            run.update(state="closed", status="It ran, and Minecraft closed normally. No crash.")
        if run.get("fix_note"):
            run["status"] += " " + run["fix_note"]
    except asyncio.CancelledError:
        run.update(state="stopped", status="Stopped.")
        raise
    except Exception as e:  # noqa: BLE001 - show what went wrong
        run.update(state="error", status=f"Couldn't test it: {str(e)[:300]}")
    finally:
        _procs.pop(pid, None)
        run["finished_at"] = time.time()
        try:
            (LOGS / f"{pid}.log").write_text("\n".join(run.get("lines") or []), encoding="utf-8")
        except OSError:
            pass


@router.get("/api/code/projects/{pid}/mctest")
def get_status(pid: str) -> dict[str, Any]:
    from . import coder
    coder.get_project(pid)
    return status(pid)


@router.post("/api/code/projects/{pid}/mctest")
async def start(pid: str) -> dict[str, Any]:
    from . import coder
    coder.get_project(pid)
    ok, why = allowed()
    if not ok:
        raise HTTPException(409, why)
    root = coder.project_root(pid)
    if not gradlew(root):
        raise HTTPException(409, "This project has no Gradle wrapper (gradlew), so it can't run Minecraft.")
    if any(r.get("state") in ("starting", "building", "running") for r in _runs.values()):
        raise HTTPException(409, "Minecraft is already being tested. Close the game (or press Stop) first.")
    if coder.busy():
        raise HTTPException(409, "The coding helper is working on this. Wait for it to finish, then test.")
    _runs[pid] = {"state": "starting", "status": "Getting ready…", "started_at": time.time(), "lines": [],
                  "crash": {}, "fix_task": "", "fix_note": ""}
    _tasks[pid] = config.background(_run(pid, root))
    return status(pid)


_tasks: dict[str, asyncio.Task] = {}


@router.post("/api/code/projects/{pid}/mctest/stop")
async def stop(pid: str) -> dict[str, Any]:
    proc = _procs.get(pid)
    if proc and proc.returncode is None:
        await host.stop_tree(proc, grace=5)
    t = _tasks.get(pid)
    if t and not t.done():
        t.cancel()
    return status(pid)


@router.put("/api/code/mctest/settings")
def settings(body: dict[str, Any]) -> dict[str, Any]:
    if "autofix" in body:
        db.set_setting("mctest_autofix", bool(body["autofix"]))
    return {"autofix": bool(db.get_setting("mctest_autofix", True))}
