"""The computer Burrow runs on (v0.32.0): the few things that differ between Linux (the Docker version) and
Windows (the desktop app). Everything else in Burrow is the same on both.

- starting engines (llama-server, ComfyUI, the trainer) in their own process group, and stopping them with
  everything they started;
- reading RAM and a process's memory (Linux reads /proc; Windows asks psutil);
- the default folders (Linux: /data and /models inside the container; Windows: your chosen folders, or
  %LOCALAPPDATA%\\Burrow)."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import subprocess
from pathlib import Path
from typing import Any

WINDOWS = os.name == "nt"
# The desktop app sets this. The Docker version never does, so nothing changes there.
DESKTOP = os.environ.get("BURROW_DESKTOP", "") == "1"


# ---------- folders ----------

def home() -> Path:
    """Where the desktop app keeps its own things (engines, the folder choices). Unused by the Docker version."""
    if os.environ.get("BURROW_HOME"):
        return Path(os.environ["BURROW_HOME"])
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Burrow"
    return Path.home() / ".burrow"


# ---------- v0.54.0: one Burrow for every Windows account ----------
# Installed "for everyone on this PC", the installer writes this note next to Burrow.exe, naming the shared folder
# (C:\ProgramData\Burrow) that every Windows account may save into. The app, its updates, the engines and (unless you
# picked your own folder) the models live there once; chats, projects, characters and settings stay in each
# account's own %LOCALAPPDATA%\Burrow.
INSTALL_NOTE = "burrow-install.ini"
APP_ID = "{6B7E1A52-3C0B-4E7C-9C3E-8F1D2B5A9B11}"  # the installer's AppId (desktop/installer.iss)


def install_dir() -> Path | None:
    """The folder Burrow.exe runs from (the installed desktop app only)."""
    import sys
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else None


def shared_note(folder: Path | None) -> Path | None:
    """The shared folder named by the installer's note in `folder`, or None (installed for one account only)."""
    if folder is None:
        return None
    import configparser
    cp = configparser.ConfigParser()
    try:
        cp.read(folder / INSTALL_NOTE, encoding="utf-8")
        got = cp.get("install", "shared", fallback="").strip()
    except (OSError, configparser.Error):
        return None
    return Path(got) if got else None


_shared: list[Path | None] = []


def shared_home() -> Path | None:
    """The folder every Windows account shares, or None. BURROW_SHARED_HOME (tests) wins; "" turns it off.
    A shared folder this account can't save into counts as none, so Burrow keeps working the old way."""
    if _shared:
        return _shared[0]
    if "BURROW_SHARED_HOME" in os.environ:
        got = Path(os.environ["BURROW_SHARED_HOME"]) if os.environ["BURROW_SHARED_HOME"] else None
    else:
        got = shared_note(install_dir()) if WINDOWS else None
    if got is not None:
        try:
            got.mkdir(parents=True, exist_ok=True)
            probe = got / f".write-test-{os.getpid()}"
            probe.write_text("ok")
            probe.unlink()
        except OSError:
            got = None
    _shared.append(got)
    return got


def forget_shared() -> None:
    """Tests: read the shared folder again."""
    _shared.clear()


ENGINE_MARKS = (("llama", "llama-server"), ("comfy-portable", "python_embeded/python"))


def has_engines(folder: Path) -> bool:
    """`folder` (an engines folder) holds at least one usable engine."""
    return any((folder / sub / exe(name)).exists()
               for sub, name in ENGINE_MARKS)


def engines_dir() -> Path:
    """Where the engines live: the shared folder when Burrow is installed for everyone, unless moving this account's
    own engines there didn't work (then this account keeps using its own, so nothing breaks)."""
    shared = shared_home()
    if shared is None:
        return home() / "engines"
    if not has_engines(shared / "engines") and has_engines(home() / "engines"):
        return home() / "engines"
    return shared / "engines"


FOLDERS_FILE = "folders.json"
FOLDER_KEYS = ("data", "models", "pictures", "files")


def chosen_folders() -> dict[str, str]:
    """The folders picked on the desktop app's first start (and later in Settings): data, models, pictures, files."""
    try:
        got = json.loads((home() / FOLDERS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: str(v) for k, v in got.items() if k in FOLDER_KEYS and isinstance(v, str) and v.strip()}


def save_folders(folders: dict[str, str]) -> dict[str, str]:
    now = chosen_folders()
    now.update({k: v for k, v in folders.items() if k in FOLDER_KEYS and v})
    home().mkdir(parents=True, exist_ok=True)
    (home() / FOLDERS_FILE).write_text(json.dumps(now, indent=2), encoding="utf-8")
    return now


def default_dir(env: str, key: str, linux: str, windows_sub: str) -> str:
    """The folder for `key`: the env variable if set (Docker and tests), else the desktop choice, else a default."""
    if os.environ.get(env):
        return os.environ[env]
    if DESKTOP or WINDOWS:
        if chosen_folders().get(key):
            return chosen_folders()[key]
        if key == "models" and shared_home() is not None:  # v0.54.0: models are downloaded once for everyone
            return str(shared_home() / windows_sub)
        return str(home() / windows_sub)
    return linux


def exe(name: str) -> str:
    return name + ".exe" if WINDOWS else name


def venv_python(venv: Path) -> str:
    return str(venv / "Scripts" / "python.exe") if WINDOWS else str(venv / "bin" / "python")


def free_port(start: int, tries: int = 50) -> int:
    """The first port from `start` that nothing else is using. Windows (with Docker/WSL2) also keeps whole ranges
    of ports for itself; those fail the same way and are skipped too."""
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


# ---------- processes ----------

def spawn_kwargs() -> dict[str, Any]:
    """Keyword arguments for asyncio.create_subprocess_exec so the engine and its children can be stopped together,
    and (on Windows) no black console window pops up."""
    if WINDOWS:
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | getattr(subprocess, "CREATE_NO_WINDOW", 0x8000000)
        return {"creationflags": flags}
    return {"start_new_session": True}


def no_window() -> dict[str, Any]:
    """For a quick helper program (nvidia-smi, docker): on Windows, run it without flashing a black window."""
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x8000000)} if WINDOWS else {}


def hide_console_windows() -> None:
    """Desktop app safety net: every program Burrow or a library starts runs without a console window, unless the
    caller asked for something else. (A windowed app has no console, so Windows would open a new one each time.)"""
    if not WINDOWS or getattr(subprocess.Popen, "_burrow_quiet", False):
        return
    original = subprocess.Popen.__init__

    def init(self: subprocess.Popen, *args: Any, **kw: Any) -> None:  # type: ignore[type-arg]
        if not kw.get("creationflags"):
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x8000000)
        original(self, *args, **kw)
    subprocess.Popen.__init__ = init  # type: ignore[method-assign]
    subprocess.Popen._burrow_quiet = True  # type: ignore[attr-defined]


_job_handle: int | None = None


def stop_children_with_app() -> bool:
    """Desktop app safety net (Windows): put Burrow in a Windows "job" that ends every program it started (chat
    model, picture engine, trainer) the moment Burrow itself ends, even if it crashes or is ended in Task Manager.
    So the graphics card is always freed. Returns False where that isn't possible (and nothing changes)."""
    global _job_handle
    if not WINDOWS or _job_handle:
        return bool(_job_handle)
    try:
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IoCounters(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes",
                                                       "OtherBytes")]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [("Basic", BasicLimits), ("Io", IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return False
        info = ExtendedLimits()
        # 0x2000 kill everything when Burrow's handle closes (Burrow ends); 0x800 Burrow may start its own next copy
        # outside the job (restart)
        info.Basic.LimitFlags = 0x2000 | 0x800
        if not k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
            k32.CloseHandle(wintypes.HANDLE(job))
            return False
        if not k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(k32.GetCurrentProcess())):
            k32.CloseHandle(wintypes.HANDLE(job))
            return False
        _job_handle = job  # kept open on purpose until Burrow ends
        return True
    except Exception:  # noqa: BLE001 - only a safety net
        return False


def outside_job() -> dict[str, Any]:
    """Popen flags for Burrow's own next copy (restart), so it isn't ended together with this one."""
    return {"creationflags": 0x01000000} if WINDOWS and _job_handle else {}  # CREATE_BREAKAWAY_FROM_JOB


def signal_tree(pid: int, hard: bool = False) -> None:
    """Ask a process and everything it started to stop (hard = right now)."""
    if WINDOWS:
        # Engines run without a window, so Windows has no polite "please close" for them: end the whole tree.
        args = ["taskkill", "/PID", str(pid), "/T", "/F"]
        subprocess.run(args, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x8000000),
                       check=False)
        return
    os.killpg(pid, signal.SIGKILL if hard else signal.SIGTERM)


async def stop_tree(proc: asyncio.subprocess.Process | None, grace: float = 10) -> None:
    """Stop an engine politely, then for sure after `grace` seconds."""
    if proc is None or proc.returncode is not None:
        return
    try:
        signal_tree(proc.pid)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        await asyncio.wait_for(proc.wait(), grace)
    except asyncio.TimeoutError:
        try:
            signal_tree(proc.pid, hard=True)
        except (ProcessLookupError, PermissionError, OSError):
            pass
        await proc.wait()


# ---------- memory ----------

def meminfo_mb() -> tuple[int, int] | None:
    """(total, available) RAM in MB from psutil, for Windows (Linux reads /proc/meminfo in warm.py)."""
    try:
        import psutil
    except ImportError:
        return None
    vm = psutil.virtual_memory()
    return int(vm.total // 2 ** 20), int(vm.available // 2 ** 20)


def rss_mb(pid: int) -> int:
    try:
        import psutil
        return int(psutil.Process(pid).memory_info().rss // 2 ** 20)
    except Exception:  # noqa: BLE001
        return 0


def trim_memory(pid: int | None) -> bool:
    """Windows only: hand a process's memory pages back to Windows (EmptyWorkingSet). For an engine that maps its
    model file (Qwen4's lazy word table needs that), the pages it already copied to the graphics card stay counted as
    "in use" until this runs, because Windows can't let go of parts of a mapping the way Linux does. Trimmed file
    pages stay in Windows' file cache, so anything the engine still needs comes straight back without the disk."""
    if not WINDOWS or not pid:
        return False
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k32.OpenProcess(0x0400 | 0x0100, False, int(pid))  # QUERY_INFORMATION | SET_QUOTA
        if not h:
            return False
        try:
            return bool(k32.K32EmptyWorkingSet(h))
        finally:
            k32.CloseHandle(h)
    except Exception:  # noqa: BLE001 - only a speed-up: never break loading over it
        return False


def disks() -> list[tuple[str, str, str]]:
    """(device, mount point, file system) for each drive, like the lines of /proc/mounts."""
    try:
        import psutil
    except ImportError:
        return []
    return [(p.device, p.mountpoint, p.fstype) for p in psutil.disk_partitions(all=False)]
