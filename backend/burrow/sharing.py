"""v0.54.0 One Burrow for every Windows account on the PC.

Installed "for everyone on this PC" (Program Files), Burrow keeps the things every account can share in one shared
folder (C:\\ProgramData\\Burrow, which the installer lets every account save into):

- the app itself and its updates (one install, one Update now for everyone);
- the engines (chat engine, picture engine, helper programs);
- the models, unless an account picked its own models folder (then that folder is used, as before).

Chats, projects, characters, settings, pictures and logs stay private in each account's own %LOCALAPPDATA%\\Burrow.

When an account opens the shared Burrow for the first time, prepare() tidies up what that account had before:
- its own engines move into the shared folder (or, when the shared folder already has them, its copies are removed);
- its own models (only when it used the default models folder) move in the same way; a file the shared folder already
  has (same name and size) is removed from the account's copy, a different file with the same name is left alone;
- the old "for me only" copy of the program is uninstalled quietly (its chats and settings were never in it).
Nothing in the account's data folder (chats, projects, characters, settings) is ever touched.

This module only uses `host`, so the launcher can run it before the rest of Burrow decides where things are."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from . import host

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" + "\\" + host.APP_ID + "_is1"
SKIP_PARTS = re.compile(r"\.(part|tmp|incomplete|download)$", re.I)
TEMP_ENGINE_DIRS = {".downloads", ".unpack-pictures"}
LOCK_STALE_S = 600


def log(text: str) -> None:
    try:
        d = host.home() / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "sharing.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


# ---------- moving things into the shared folder ----------

def fix_access(path: Path) -> None:
    """A folder moved on the same drive keeps the permissions of where it came from (this account only). Reset it
    to the shared folder's, so every Windows account can use it."""
    if not host.WINDOWS:
        return
    args = ["icacls", str(path), "/reset", "/C", "/Q"] + (["/T"] if path.is_dir() else [])
    try:
        subprocess.run(args, capture_output=True, check=False, timeout=900, **host.no_window())
    except (OSError, subprocess.SubprocessError) as e:
        log(f"couldn't reset permissions of {path}: {e}")


def move(src: Path, dst: Path) -> None:
    """Move a file or folder: instant on the same drive, a copy then delete across drives."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(src, dst)
    except OSError:
        if src.is_dir():
            shutil.copytree(src, dst)
            shutil.rmtree(src, ignore_errors=True)
        else:
            shutil.copy2(src, dst)
            src.unlink()
    fix_access(dst)


def remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def _remove_later(paths: list[Path]) -> None:
    """Removing a few GB of duplicate files takes a while: do it after Burrow has opened."""
    if not paths:
        return

    def work() -> None:
        for p in paths:
            remove(p)
            log(f"removed the duplicate {p}")
    threading.Thread(target=work, name="burrow-tidy-duplicates", daemon=True).start()


def engine_ready(folder: Path) -> bool:
    """An engine folder that is complete (the chat engine's program, the picture engine's Python)."""
    for sub, name in host.ENGINE_MARKS:
        if folder.name == sub:
            return (folder / host.exe(name)).exists()
    try:
        return folder.exists() and any(folder.iterdir())
    except OSError:
        return False


def merge_engines(mine: Path, shared: Path) -> dict[str, list[str]]:
    """This account's engines folder into the shared one. Returns {"moved": [...], "duplicates": [...]}."""
    out: dict[str, list[str]] = {"moved": [], "duplicates": [], "left": []}
    if not mine.is_dir() or mine.resolve() == shared.resolve():
        return out
    later = []
    for unit in sorted(mine.iterdir()):
        target = shared / unit.name
        if unit.name in TEMP_ENGINE_DIRS or unit.name.endswith((".old", ".new")):
            later.append(unit)  # half-finished downloads and swaps: the shared folder makes its own
            continue
        if target.exists():
            if engine_ready(target):
                later.append(unit)
                out["duplicates"].append(unit.name)
            else:
                out["left"].append(unit.name)
            continue
        try:
            move(unit, target)
            out["moved"].append(unit.name)
            log(f"moved engine {unit.name} into {shared}")
        except OSError as e:
            out["left"].append(unit.name)
            log(f"couldn't move engine {unit.name}: {e}")
    _remove_later(later)
    return out


CATALOG = ".burrow-models.json"


def _merge_catalogs(src: Path, dst: Path) -> None:
    try:
        theirs = json.loads(dst.read_text(encoding="utf-8")) if dst.exists() else {}
        mine = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        theirs, mine = {}, {}
    if isinstance(theirs, dict) and isinstance(mine, dict):
        merged = {**mine, **theirs}
        tmp = dst.with_name(dst.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(merged, indent=1), encoding="utf-8")
        os.replace(tmp, dst)
        fix_access(dst)
    src.unlink(missing_ok=True)


def merge_models(mine: Path, shared: Path, out: dict[str, int] | None = None) -> dict[str, int]:
    """This account's models folder into the shared one, file by file. Same name and size in both = a duplicate,
    removed from this account's copy. Same name but a different size = left where it is (never overwritten)."""
    out = out if out is not None else {"moved": 0, "duplicates": 0, "left": 0, "freed_mb": 0}
    if not mine.is_dir() or mine.resolve() == shared.resolve():
        return out
    for item in sorted(mine.iterdir()):
        target = shared / item.name
        try:
            if item.is_file() and item.name == CATALOG:
                _merge_catalogs(item, target)
            elif item.is_file() and SKIP_PARTS.search(item.name):
                out["left"] += 1  # a download still in progress: Burrow resumes it in this account's folder
            elif not target.exists():
                move(item, target)
                out["moved"] += 1
            elif item.is_dir() and target.is_dir():
                merge_models(item, target, out)
                try:
                    item.rmdir()  # only when it ended up empty
                except OSError:
                    pass
            elif item.is_file() and target.is_file() and item.stat().st_size == target.stat().st_size:
                out["freed_mb"] += item.stat().st_size // 2 ** 20
                item.unlink()
                out["duplicates"] += 1
            else:
                out["left"] += 1
                log(f"left {item} where it is: the shared folder has a different file with that name")
        except OSError as e:
            out["left"] += 1
            log(f"couldn't move {item}: {e}")
    return out


# ---------- the old "for me only" copy ----------

def _read_key(hive: str, name: str) -> str:
    if not host.WINDOWS:
        return ""
    try:
        import winreg
        root = getattr(winreg, hive)
        with winreg.OpenKey(root, UNINSTALL_KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return str(winreg.QueryValueEx(k, name)[0] or "")
    except OSError:
        return ""


def personal_install() -> tuple[Path, str] | None:
    """(folder, uninstall command) of this account's own "for me only" Burrow, if it has one."""
    where = _read_key("HKEY_CURRENT_USER", "InstallLocation")
    cmd = _read_key("HKEY_CURRENT_USER", "UninstallString")
    if not where or not cmd:
        return None
    return Path(where.rstrip("\\/")), cmd


def shared_install() -> Path | None:
    """Burrow.exe of the "for everyone" install, if there is one."""
    where = _read_key("HKEY_LOCAL_MACHINE", "InstallLocation")
    if not where:
        return None
    exe = Path(where.rstrip("\\/")) / "Burrow.exe"
    return exe if exe.exists() and host.shared_note(exe.parent) is not None else None


def _same(a: Path, b: Path | None) -> bool:
    if b is None:
        return False
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return str(a).lower() == str(b).lower()


def shared_copy_elsewhere() -> Path | None:
    """Started from an old "for me only" copy while Burrow is also installed for everyone: the shared one to open
    instead (it then removes this copy). None when this copy is the right one."""
    if host.shared_home() is not None or not host.WINDOWS:
        return None
    exe = shared_install()
    if exe is None or _same(exe.parent, host.install_dir()):
        return None
    # v0.78.1: never hand over to an OLDER shared copy: an update installed "for me only" next to it kept opening
    # the old version, so updating seemed to do nothing until Burrow was deleted
    from . import config, updater
    theirs = _read_key("HKEY_LOCAL_MACHINE", "DisplayVersion")
    if theirs and updater.parse_version(theirs) < updater.parse_version(config.VERSION):
        log(f"the copy for everyone in {exe.parent} is older ({theirs}) than this one ({config.VERSION}): staying here")
        return None
    return exe


def remove_personal_copy() -> str:
    """Uninstall this account's old "for me only" copy quietly (only the program: data lives elsewhere)."""
    got = personal_install()
    if got is None:
        return ""
    folder, cmd = got
    if _same(folder, host.install_dir()):
        return ""
    unins = cmd.strip().strip('"')
    if not Path(unins).exists():
        return ""
    try:
        subprocess.Popen([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], close_fds=True,
                         creationflags=0x08000000 | host.outside_job().get("creationflags", 0))
        log(f"uninstalling the old copy for this account only in {folder}")
        return str(folder)
    except OSError as e:
        log(f"couldn't uninstall the old copy in {folder}: {e}")
        return ""


# ---------- who else has Burrow open ----------

def _me() -> str:
    return re.sub(r"[^\w.-]", "_", os.environ.get("USERNAME") or os.environ.get("USER") or "me") or "me"


def _running_dir() -> Path | None:
    shared = host.shared_home()
    return shared / "running" if shared else None


def register(pid: int | None = None) -> None:
    d = _running_dir()
    if d is None:
        return
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{_me()}.json").write_text(json.dumps({"pid": pid or os.getpid(), "user": os.environ.get("USERNAME", ""),
                                                     "since": time.time()}), encoding="utf-8")
    except OSError:
        pass


def leave() -> None:
    d = _running_dir()
    if d is not None:
        try:
            (d / f"{_me()}.json").unlink(missing_ok=True)
        except OSError:
            pass


def _alive(pid: int) -> bool:
    try:
        import psutil
        if not psutil.pid_exists(pid):
            return False
        try:
            return psutil.Process(pid).name().lower().startswith("burrow")
        except psutil.AccessDenied:
            return True
        except psutil.Error:
            return False
    except ImportError:
        return True


def _other_account_processes() -> list[str]:
    """v0.54.1: Burrow.exe running in another Windows account, found from the process list (works whether or not
    Burrow is installed for everyone). Another account's processes hide their owner from us; that's how we tell."""
    if not host.WINDOWS:
        return []
    try:
        import psutil
    except ImportError:
        return []
    me = os.getpid()
    try:
        mine = {me, *(c.pid for c in psutil.Process(me).children(recursive=True))}
        my_user = psutil.Process(me).username()
    except psutil.Error:
        return []
    out = []
    for p in psutil.process_iter(["name", "pid"]):
        try:
            if (p.info["name"] or "").lower() != "burrow.exe" or p.info["pid"] in mine:
                continue
            try:
                user = p.username()
            except psutil.AccessDenied:
                user = "another account"
            if user != my_user:
                out.append(user.split("\\")[-1])
        except psutil.Error:
            continue
    return out


def others_open() -> list[str]:
    """Other Windows accounts that have Burrow open right now (they share the program and the graphics card)."""
    found = set(_other_account_processes())
    d = _running_dir()
    if d is None or not d.is_dir():
        return sorted(found)
    out = []
    for f in d.glob("*.json"):
        if f.stem == _me():
            continue
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if _alive(int(info.get("pid") or 0)):
            out.append(str(info.get("user") or f.stem))
        else:
            try:
                f.unlink()
            except OSError:
                pass
    if out:
        found.discard("another account")  # the note names them better
    return sorted(found | set(out))


def card_guard() -> str:
    """v0.54.1: a message when Burrow is open in another Windows account ("" = fine). Two copies of Burrow filling
    one graphics card made Ben's screens go black: never load anything big while the other one is open."""
    others = others_open()
    if not others:
        return ""
    return (f"Burrow is also open in another Windows account on this PC ({', '.join(others)}). You share one graphics "
            "card, so Burrow won't load models here until it is closed there (or that account is signed out).")


# ---------- on start ----------

def _lock(shared: Path) -> Path | None:
    lock = shared / ".moving-in"
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime > LOCK_STALE_S:
            lock.unlink()
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, _me().encode())
        os.close(fd)
        return lock
    except OSError:
        return None


def prepare() -> dict[str, Any]:
    """Run by the launcher before Burrow starts. Does nothing unless Burrow is installed for everyone. Never raises."""
    shared = host.shared_home()
    if shared is None:
        return {}
    summary: dict[str, Any] = {"shared": str(shared), "at": time.time()}
    lock = _lock(shared)
    try:
        if lock is None:
            log("another account is moving its things in right now: trying again next start")
            return summary
        summary["engines"] = merge_engines(host.home() / "engines", shared / "engines")
        if not host.chosen_folders().get("models"):
            summary["models"] = merge_models(host.home() / "models", shared / "models")
        summary["old_copy"] = remove_personal_copy()
    except Exception as e:  # noqa: BLE001 - starting Burrow matters more than tidying up
        log(f"moving in stopped: {e!r}")
        summary["error"] = str(e)
    finally:
        if lock is not None:
            lock.unlink(missing_ok=True)
    register()
    if any([(summary.get("engines") or {}).get("moved"), (summary.get("engines") or {}).get("duplicates"),
            (summary.get("models") or {}).get("moved"), (summary.get("models") or {}).get("duplicates"),
            summary.get("old_copy")]):
        try:
            (host.home() / "sharing.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        except OSError:
            pass
    return summary


def status() -> dict[str, Any]:
    """For Settings → Storage: is Burrow shared, where, who else has it open, what moving in did."""
    shared = host.shared_home()
    import sys
    last: dict[str, Any] = {}
    try:
        last = json.loads((host.home() / "sharing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {"on": shared is not None, "folder": str(shared or ""), "others_open": others_open(),
            "can_share": shared is None and host.WINDOWS and bool(getattr(sys, "frozen", False)), "moved_in": last}


# ---------- v0.54.1: one chats folder, one Burrow at a time ----------
IN_USE = ".open-by.json"


def data_dir() -> Path:
    return Path(host.default_dir("BURROW_DATA_DIR", "data", "/data", "data"))


def data_in_use_by() -> str:
    """Another Windows account has Burrow open on this same chats folder (both accounts picked the same folder):
    its name, or "". Two copies writing one database at once can damage it."""
    try:
        info = json.loads((data_dir() / IN_USE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    pid, user = int(info.get("pid") or 0), str(info.get("user") or "")
    if pid == os.getpid() or user == os.environ.get("USERNAME", "") or not _alive(pid):
        return ""
    return user or "another account"


def claim_data() -> None:
    try:
        d = data_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / IN_USE).write_text(json.dumps({"pid": os.getpid(), "user": os.environ.get("USERNAME", ""),
                                            "since": time.time()}), encoding="utf-8")
    except OSError:
        pass


def release_data() -> None:
    try:
        f = data_dir() / IN_USE
        info = json.loads(f.read_text(encoding="utf-8"))
        if int(info.get("pid") or 0) == os.getpid():
            f.unlink()
    except (OSError, ValueError):
        pass
