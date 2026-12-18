"""The sandbox in the Windows desktop app (v0.79.0): where the coding helper's commands run when there's no Docker.

The Docker version runs every command in a throwaway Linux container (sandbox.py). The desktop app has no Docker, so
it runs commands on Windows itself, locked down with what Windows offers without admin rights:

  * Low integrity. The shell (Git for Windows' bash) is marked "low" in Windows' own integrity system, so it and
    everything it starts (Java, Gradle, Python, Node) run at Low. Windows then refuses every write outside the
    folders Burrow marks low too: the project's own folder and the sandbox's cache. Your documents, Burrow's chats,
    settings and models, and Windows itself can't be changed. (This is the same lock Edge and Chrome use for web
    pages.)
  * A Windows job for each command: a memory cap, a process cap, and the whole tree ends when the command is stopped,
    times out, or Burrow closes.
  * Offline unless you allowed internet for that command: downloads are pointed at a closed door (the proxy settings
    every build tool, pip, npm and git follow). Unlike the Docker version this isn't a wall: a program written to
    ignore those settings could still go online, so commands still wait for your Allow.
  * No graphics card work is planned for it, and nothing is installed into Windows: the tools live in Burrow's own
    tools folder.

"Set up" downloads the tools once (about 600 MB): Git for Windows' portable bash (with git, sed, grep, zip and the
other everyday commands), Python 3.12 with Pillow and NumPy, Node.js, and Java 21 and 25. All come from their makers'
own download pages, checked against their fingerprints where the maker publishes one.

Setup ends with a check that the lock really holds (a command tries to write outside the project). If Windows won't
lock it on this PC, the Code page says so plainly.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from . import config, host

WINDOWS = sys.platform == "win32"
TOOLS = config.DATA_DIR / "tools" / "sandbox"
STATE = TOOLS / "state.json"
DEAD_PROXY = "http://127.0.0.1:9"  # nothing listens on port 9 ("discard"): every download fails at once
PY_SERIES = "3.12"

# Inside the shell: the Linux names the coding helper is used to (the Docker sandbox is Linux)
RC = """\
python3() { python "$@"; }
pip() { python -m pip "$@"; }
pip3() { python -m pip "$@"; }
command -v zip >/dev/null 2>&1 || zip() { python "$SANDBOX_TOOLS/zip.py" "$@"; }
command -v unzip >/dev/null 2>&1 || unzip() { python "$SANDBOX_TOOLS/unzip.py" "$@"; }
export -f python3 pip pip3 2>/dev/null
export -f zip unzip 2>/dev/null
"""

# Git for Windows has no zip or unzip: a small stand-in for the usual "zip -r out.zip folder" (and -q, -j)
ZIP_PY = r'''import os, sys, zipfile
args = sys.argv[1:]
if not args or args[0] in ("-v", "--version", "-h"):
    print("zip (Burrow's small stand-in): zip [-r] [-q] [-j] out.zip files...")
    sys.exit(0)
flags = [a for a in args if a.startswith("-")]
rest = [a for a in args if not a.startswith("-")]
recurse, junk, quiet = any("r" in f for f in flags), any("j" in f for f in flags), any("q" in f for f in flags)
if len(rest) < 2:
    sys.exit("zip: name the .zip file and what to put in it")
out, items = rest[0], rest[1:]
if not out.lower().endswith(".zip"):
    out += ".zip"
with zipfile.ZipFile(out, "a" if os.path.exists(out) else "w", zipfile.ZIP_DEFLATED) as z:
    names = set(z.namelist())
    for item in items:
        paths = [item]
        if os.path.isdir(item):
            paths = [os.path.join(b, f) for b, _d, fs in os.walk(item) for f in fs] if recurse else []
        for p in paths:
            name = os.path.basename(p) if junk else os.path.normpath(p).replace(os.sep, "/")
            if os.path.abspath(p) == os.path.abspath(out) or name in names:
                continue
            z.write(p, name)
            names.add(name)
            if not quiet:
                print("  adding: " + name)
'''

GRADLE_PROPS = """\
# Written by Burrow for its Windows sandbox. Both Java versions, no background Gradle (each command ends fully).
org.gradle.java.installations.paths={paths}
org.gradle.daemon=false
"""


from .sandbox import SandboxError  # noqa: E402 - one error type for both kinds of sandbox


# ---------- where things are ----------

def git_root() -> Path:
    return TOOLS / "git"


def bash() -> Path | None:
    """The real bash (usr/bin), not git-bash's launcher: Burrow sets up its own PATH and stays in the project."""
    if not WINDOWS:
        found = shutil.which("bash")
        return Path(found) if found else None
    p = git_root() / "usr" / "bin" / "bash.exe"
    return p if p.exists() else None


def git_exe() -> Path | None:
    """git.exe in the Git for Windows folder (its place has moved between releases)."""
    g = git_root()
    for p in (g / "mingw64" / "bin" / "git.exe", g / "cmd" / "git.exe", g / "bin" / "git.exe"):
        if p.exists():
            return p
    try:
        return next(iter(g.rglob("git.exe")), None)
    except OSError:
        return None


def python_dir() -> Path | None:
    root = TOOLS / "python"
    for p in (root, root / "python"):
        if (p / ("python.exe" if WINDOWS else "bin/python3")).exists():
            return p
    return None


def node_dir() -> Path | None:
    root = TOOLS / "node"
    if not root.exists():
        return None
    for p in [root, *[x for x in root.iterdir() if x.is_dir()]]:
        if (p / ("node.exe" if WINDOWS else "bin/node")).exists():
            return p
    return None


def java_home(want: int) -> Path | None:
    from . import mctest
    return mctest.find_java(want)


def state() -> dict[str, Any]:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def _save_state(**kw: Any) -> None:
    TOOLS.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({**state(), **kw}))


def ready() -> bool:
    return bool(state().get("ready")) and bash() is not None


# ---------- the Windows lock ----------

def mark_low(path: Path) -> bool:
    """Mark a file or folder "low integrity". On a folder the mark is inherited: Windows passes it on to everything
    already in the folder and everything made there later (files moved in from elsewhere get it the next time this
    runs, which is before every command). True when it worked."""
    if not WINDOWS:
        return True
    args = ["icacls", str(path), "/setintegritylevel", "(OI)(CI)low" if path.is_dir() else "low", "/Q"]
    try:
        r = subprocess.run(args, capture_output=True, timeout=600, check=False, **host.no_window())
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def _code_dir() -> Path:
    from . import sandbox
    return sandbox.CODE_DIR


def _cache() -> Path:
    from . import sandbox
    return sandbox.CACHE_DIR


def prepare_cache() -> None:
    cache = _cache()
    for sub in ("gradle", "home", "tmp", "npm", "npm-global", "pip", "pyuser"):
        (cache / sub).mkdir(parents=True, exist_ok=True)
    j21, j25 = java_home(21), java_home(25)
    props = cache / "gradle" / "gradle.properties"
    want = GRADLE_PROPS.format(paths=",".join(str(j).replace("\\", "/") for j in (j21, j25) if j))
    try:
        if not props.exists() or props.read_text() != want:
            props.write_text(want)
    except OSError:
        pass
    if not (cache / ".low").exists():
        if mark_low(cache):
            try:
                (cache / ".low").touch()
            except OSError:
                pass


# ---------- setup ----------

class Setup:
    """Downloading the tools (once). Progress lines for the Code page, like the Docker version's."""

    def __init__(self) -> None:
        self.running = False
        self.log: list[str] = []
        self.error = ""
        self.started = 0.0

    def status(self) -> dict[str, Any]:
        return {"running": self.running, "log": "\n".join(self.log[-40:]), "error": self.error,
                "elapsed_s": int(time.time() - self.started) if self.running else 0}

    def say(self, line: str) -> None:
        self.log.append(line)

    async def build(self) -> None:
        self.running, self.error, self.started = True, "", time.time()
        self.log = ["Getting the sandbox ready (one time, about 600 MB)…"]
        try:
            from . import modes
            if not modes.online_allowed():
                raise SandboxError("Setting up downloads the sandbox's tools, and going online is off in "
                                   "Settings → Privacy.")
            TOOLS.mkdir(parents=True, exist_ok=True)
            await self._git()
            await self._python()
            await self._node()
            await self._java()
            self.say("Locking the sandbox…")
            await asyncio.to_thread(self._lock)
            self.say("Checking that the lock holds…")
            locked = await probe()
            _save_state(ready=True, locked=locked, at=time.time())
            self.say("Sandbox ready." if locked else
                     "Sandbox ready, but Windows wouldn't lock it on this PC: commands run with your own rights.")
        except SandboxError as e:
            self.error = str(e)
        except (httpx.HTTPError, OSError, RuntimeError) as e:
            self.error = f"Setting up the sandbox stopped: {e}"
        finally:
            self.running = False

    async def _git(self) -> None:
        if bash() is not None:
            return
        from . import desktop
        self.say("Getting Git for Windows (bash, git and the everyday commands)…")
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
            assets = await desktop.release_assets(c, "git-for-windows/git", "latest")
        hits = sorted((a for a in assets if re.match(r"^PortableGit-[\d.]+-64-bit\.7z\.exe$", a.get("name", ""))),
                      key=lambda a: a["name"])
        if not hits:
            raise SandboxError("Couldn't find Git for Windows' portable download on GitHub.")
        a = hits[-1]
        item = {"name": a["name"], "url": a["browser_download_url"], "size": int(a.get("size") or 0),
                "sha256": str(a.get("digest") or "").removeprefix("sha256:")}
        archive = TOOLS / a["name"]
        await desktop.download(item, archive, {})
        self.say("Unpacking Git for Windows…")
        dest = git_root()
        desktop.remove_tree(dest)
        dest.mkdir(parents=True, exist_ok=True)
        seven = await desktop.get_tool("7zr", {})
        ok = False
        if seven:
            r = await asyncio.to_thread(subprocess.run, [seven, "x", str(archive), f"-o{dest}", "-y", "-bso0", "-bsp0"],
                                        capture_output=True, check=False, **host.no_window())
            ok = r.returncode == 0 and bash() is not None
        if not ok:  # it is a self-extracting 7-Zip file: it can unpack itself
            desktop.remove_tree(dest)
            dest.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(subprocess.run, [str(archive), "-y", f"-o{dest}"], capture_output=True,
                                    check=False, timeout=1800, **host.no_window())
        archive.unlink(missing_ok=True)
        if bash() is None:
            raise SandboxError("Git for Windows downloaded, but Burrow couldn't unpack it.")

    async def _python(self) -> None:
        if python_dir() is not None:
            return
        from . import desktop
        self.say(f"Getting Python {PY_SERIES}…")
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
            assets = await desktop.release_assets(c, "astral-sh/python-build-standalone", "latest")
        pat = rf"^cpython-{re.escape(PY_SERIES)}\.\d+\+\d+-x86_64-pc-windows-msvc-install_only\.tar\.gz$"
        hits = sorted((a for a in assets if re.match(pat, a.get("name", ""))), key=lambda a: a["name"])
        if not hits:
            raise SandboxError("Couldn't find the Python download on GitHub.")
        a = hits[-1]
        item = {"name": a["name"], "url": a["browser_download_url"], "size": int(a.get("size") or 0),
                "sha256": str(a.get("digest") or "").removeprefix("sha256:")}
        archive = TOOLS / a["name"]
        await desktop.download(item, archive, {})
        self.say("Unpacking Python…")
        dest = TOOLS / "python"
        desktop.remove_tree(dest)

        def untar() -> None:
            import tarfile
            with tarfile.open(archive) as t:
                t.extractall(TOOLS / "python-unpack", filter="data")
            inner = TOOLS / "python-unpack" / "python"
            os.replace(inner if inner.exists() else TOOLS / "python-unpack", dest)
            shutil.rmtree(TOOLS / "python-unpack", ignore_errors=True)
        await asyncio.to_thread(untar)
        archive.unlink(missing_ok=True)
        py = python_dir()
        if py is None:
            raise SandboxError("Python downloaded, but Burrow couldn't find it in the folder.")
        self.say("Adding Pillow and NumPy to Python…")
        r = await asyncio.to_thread(subprocess.run, [str(py / "python.exe"), "-m", "pip", "install", "--no-warn-script-location",
                                                     "pillow", "numpy"], capture_output=True, text=True,
                                    timeout=1800, check=False, **host.no_window())
        if r.returncode != 0:
            self.say("Pillow and NumPy didn't install (" + (r.stderr or r.stdout or "").strip()[-200:] + "). "
                     "Python still works without them.")

    async def _node(self) -> None:
        if node_dir() is not None:
            return
        from . import desktop
        self.say("Getting Node.js…")
        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
                index = (await c.get("https://nodejs.org/dist/index.json")).json()
                rel = next(r for r in index if r.get("lts") and "win-x64-zip" in r.get("files", []))
                v = rel["version"]
                name = f"node-{v}-win-x64.zip"
                sums = (await c.get(f"https://nodejs.org/dist/{v}/SHASUMS256.txt")).text
            sha = next((ln.split()[0] for ln in sums.splitlines() if ln.strip().endswith(name)), "")
            archive = TOOLS / name
            await desktop.download({"name": name, "url": f"https://nodejs.org/dist/{v}/{name}", "size": 0,
                                    "sha256": sha}, archive, {})
            self.say("Unpacking Node.js…")
            await asyncio.to_thread(desktop.unpack, archive, TOOLS / "node")
            archive.unlink(missing_ok=True)
        except (httpx.HTTPError, OSError, RuntimeError, StopIteration, ValueError) as e:
            self.say(f"Node.js couldn't be fetched ({e.__class__.__name__}). Everything else works; press Set up "
                     "again later to add it.")

    async def _java(self) -> None:
        from . import mctest
        for want in (21, 25):
            if java_home(want):
                continue
            run: dict[str, Any] = {}
            self.say(f"Getting Java {want} (about 190 MB)…")
            await mctest.get_java(want, run)

    def _lock(self) -> None:
        b = bash()
        if b is None:
            return
        ok = mark_low(b)
        for f in ("sh.exe", "env.exe"):  # other ways in, in case anything calls them directly
            p = b.parent / f
            if p.exists():
                ok = mark_low(p) and ok
        ok = mark_low(_code_dir()) and ok
        (_cache() / ".low").unlink(missing_ok=True)
        prepare_cache()
        _save_state(labels=ok)


setup = Setup()


async def probe() -> bool:
    """Does Windows really stop a sandbox command from writing outside its folders?"""
    if not WINDOWS:
        return False
    target = config.DATA_DIR / "code-meta" / "sandbox-probe.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    pid = "_probe"
    root = _code_dir() / pid
    root.mkdir(parents=True, exist_ok=True)
    out: list[str] = []
    try:
        res = await run(pid, f'echo inside > ok.txt; echo outside > "{target.as_posix()}"; true', internet=False,
                        on_output=out.append, timeout_min=2, check_ram=False)
    except SandboxError:
        return False
    wrote_inside = (root / "ok.txt").exists()
    wrote_outside = target.exists()
    target.unlink(missing_ok=True)
    shutil.rmtree(root, ignore_errors=True)
    _save_state(probe={"inside": wrote_inside, "outside": wrote_outside, "exit": res.get("exit")})
    return wrote_inside and not wrote_outside


async def status() -> dict[str, Any]:
    """The same shape as the Docker version's, plus what's special about Windows."""
    st = state()
    out: dict[str, Any] = {"ready": ready(), "docker": False, "api_ok": True, "image": ready(), "can_setup": True,
                           "windows": True, "locked": bool(st.get("locked")), "setup": setup.status(), "note": ""}
    if not out["ready"]:
        out["note"] = "The sandbox isn't set up yet. Press Set up (one download of about 600 MB)."
    elif not out["locked"]:
        out["note"] = ("Windows wouldn't lock the sandbox on this PC, so commands run with your own Windows rights. "
                       "Read each command before you press Allow.")
    return out


# ---------- running a command ----------

def stop(handle: Any) -> None:
    """End a running command and everything it started (sandbox.Run.stop calls this)."""
    if handle.job is not None:
        _job_kill(handle.job)
    elif handle.proc is not None and handle.proc.returncode is None:
        try:
            host.signal_tree(handle.proc.pid, hard=True)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def env_for(internet: bool) -> dict[str, str]:
    cache = _cache()
    keep = ("SystemRoot", "SYSTEMROOT", "windir", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
            "OS", "SystemDrive", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "LANG", "USERNAME")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    paths: list[str] = []
    if WINDOWS:
        g = git_root()
        paths += [str(g / "usr" / "bin"), str(g / "mingw64" / "bin"), str(g / "cmd")]
        found = git_exe()
        if found and str(found.parent) not in paths:
            paths.append(str(found.parent))
    py = python_dir()
    if py:
        paths += [str(py), str(py / "Scripts")] if WINDOWS else [str(py / "bin")]
    paths.append(str(cache / "pyuser" / ("Python312" if WINDOWS else "") / "Scripts"))
    nd = node_dir()
    if nd:
        paths.append(str(nd) if WINDOWS else str(nd / "bin"))
    paths.append(str(cache / "npm-global"))
    j21, j25 = java_home(21), java_home(25)
    jh = j25 or j21
    if jh:
        paths.append(str(jh / "bin"))
        env["JAVA_HOME"] = str(jh)
    if WINDOWS:
        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        paths += [str(Path(sysroot) / "System32"), sysroot, str(Path(sysroot) / "System32" / "Wbem")]
    else:
        paths += ["/usr/local/bin", "/usr/bin", "/bin"]
    tmp = str(cache / "tmp")
    env.update({
        "PATH": os.pathsep.join(paths), "HOME": str(cache / "home"), "USERPROFILE": str(cache / "home"),
        "TEMP": tmp, "TMP": tmp, "TMPDIR": tmp,
        "GRADLE_USER_HOME": str(cache / "gradle"), "npm_config_cache": str(cache / "npm"),
        "npm_config_prefix": str(cache / "npm-global"), "PIP_CACHE_DIR": str(cache / "pip"),
        "PYTHONUSERBASE": str(cache / "pyuser"), "PIP_USER": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
        "TERM": "dumb", "CI": "true", "CHERE_INVOKING": "1", "MSYS": "winsymlinks:lnk", "MSYS2_ARG_CONV_EXCL": "",
        "BASH_ENV": str(TOOLS / "rc.sh"), "SANDBOX_TOOLS": str(TOOLS),
        "GIT_AUTHOR_NAME": "Burrow helper", "GIT_AUTHOR_EMAIL": "helper@burrow.local",
        "GIT_COMMITTER_NAME": "Burrow helper", "GIT_COMMITTER_EMAIL": "helper@burrow.local",
        "GIT_CONFIG_NOSYSTEM": "1",
        **config.NO_TELEMETRY,
    })
    if not internet:
        env.update({"HTTP_PROXY": DEAD_PROXY, "HTTPS_PROXY": DEAD_PROXY, "ALL_PROXY": DEAD_PROXY,
                    "http_proxy": DEAD_PROXY, "https_proxy": DEAD_PROXY, "all_proxy": DEAD_PROXY, "NO_PROXY": "",
                    "no_proxy": "", "PIP_NO_INDEX": "1", "npm_config_offline": "true"})
        # (Java prints a "Picked up" note when this is set, so it's only set when it's needed)
        env["JAVA_TOOL_OPTIONS"] = ("-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=9 -Dhttps.proxyHost=127.0.0.1 "
                                    "-Dhttps.proxyPort=9 -Dhttp.nonProxyHosts=")
    return env


UNZIP_PY = r'''import os, sys, zipfile
args = sys.argv[1:]
dest, listing, files = ".", False, []
i = 0
while i < len(args):
    a = args[i]
    if a == "-d" and i + 1 < len(args):
        dest = args[i + 1]
        i += 1
    elif a == "-l":
        listing = True
    elif not a.startswith("-"):
        files.append(a)
    i += 1
if not files:
    sys.exit("unzip (Burrow's small stand-in): unzip [-l] [-o] [-q] file.zip [-d folder]")
with zipfile.ZipFile(files[0]) as z:
    if listing:
        for info in z.infolist():
            print(f"{info.file_size:>10}  {info.filename}")
    else:
        root = os.path.abspath(dest)
        for name in z.namelist():
            if not os.path.abspath(os.path.join(root, name)).startswith(root):
                sys.exit("unzip: a file in it points outside the folder: " + name)
        z.extractall(dest)
'''


def _write_rc() -> None:
    TOOLS.mkdir(parents=True, exist_ok=True)
    for name, text in (("rc.sh", RC), ("zip.py", ZIP_PY), ("unzip.py", UNZIP_PY)):
        f = TOOLS / name
        try:
            if not f.exists() or f.read_text() != text:
                f.write_text(text, newline="\n")
        except OSError:
            pass


# Windows jobs (kernel32), only touched on Windows
def _job_new(mem_mb: int) -> Any:
    if not WINDOWS:
        return None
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
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = ExtendedLimits()
    # 0x2000 end everything when the job closes, 0x200 job memory cap, 0x8 process cap
    info.Basic.LimitFlags = 0x2000 | 0x200 | 0x8
    info.Basic.ActiveProcessLimit = 512
    info.JobMemoryLimit = mem_mb * 1024 * 1024
    if not k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
        k32.CloseHandle(wintypes.HANDLE(job))
        return None
    return {"h": job, "k32": k32, "cls": ExtendedLimits}


def _job_add(job: Any, pid: int) -> bool:
    if not job:
        return False
    import ctypes
    from ctypes import wintypes
    k32 = job["k32"]
    k32.OpenProcess.restype = wintypes.HANDLE
    # SET_QUOTA | TERMINATE | SUSPEND_RESUME
    h = k32.OpenProcess(0x0100 | 0x0001 | 0x0800, False, pid)
    if not h:
        return False
    try:
        ok = bool(k32.AssignProcessToJobObject(wintypes.HANDLE(job["h"]), wintypes.HANDLE(h)))
        ctypes.WinDLL("ntdll").NtResumeProcess(wintypes.HANDLE(h))
        return ok
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))


def _job_peak_mb(job: Any) -> int:
    if not job:
        return 0
    import ctypes
    from ctypes import wintypes
    info = job["cls"]()
    if not job["k32"].QueryInformationJobObject(wintypes.HANDLE(job["h"]), 9, ctypes.byref(info), ctypes.sizeof(info),
                                                None):
        return 0
    return int(info.PeakJobMemoryUsed // 2 ** 20)


def _job_kill(job: Any) -> None:
    if job:
        from ctypes import wintypes
        job["k32"].TerminateJobObject(wintypes.HANDLE(job["h"]), 1)


def _job_close(job: Any) -> None:
    if job:
        from ctypes import wintypes
        job["k32"].CloseHandle(wintypes.HANDLE(job["h"]))


async def run(project_id: str, command: str, *, internet: bool, on_output: Callable[[str], Awaitable[None] | None],
              handle: Any = None, timeout_min: int | None = None, check_ram: bool = True,
              mem_mb: int | None = None) -> dict[str, Any]:
    """Run `command` in the project's folder, locked down; streams output to on_output.
    Returns {exit, seconds, timed_out, oom, stopped} like the Docker version."""
    from . import sandbox, warm
    handle = handle or sandbox.Run()
    root = _code_dir() / project_id
    if not root.is_dir():
        raise SandboxError("This project's folder is missing.")
    sh = bash()
    if sh is None or (WINDOWS and not state().get("ready") and project_id != "_probe"):
        raise SandboxError("The sandbox isn't set up yet. Press Set up on the Code page first.", "not_ready")
    lim = sandbox.limits()
    if mem_mb:  # v0.91.3 tiny jobs (a quick sum) get a small cap, so they still run when RAM is tight
        lim["mem_mb"] = min(lim["mem_mb"], mem_mb)
    r = warm.ram()
    if check_ram and r["total_mb"] and r["available_mb"] - lim["mem_mb"] < config.RAM_FLOOR_MB:
        raise SandboxError(f"Not enough free memory to run this safely (the sandbox may use up to {lim['mem_mb'] // 1024} "
                           f"GB and only {r['available_mb'] // 1024} GB is free). Close other programs or lower "
                           "the sandbox memory in Settings, then try again.", "low_ram")
    _write_rc()
    await asyncio.to_thread(prepare_cache)
    await asyncio.to_thread(mark_low, root)  # files Burrow wrote since the last command can be changed too
    started = time.time()
    timed_out = False
    job = _job_new(lim["mem_mb"])
    handle.job = job
    flags: dict[str, Any] = {}
    if WINDOWS:
        # no window; start paused so it joins its job before it can start anything else
        flags = {"creationflags": 0x08000000 | (0x4 if job else 0)}
    else:
        flags = {"start_new_session": True}
    try:
        if handle.stopped:
            return {"exit": None, "seconds": 0, "timed_out": False, "oom": False, "stopped": True}
        proc = await asyncio.create_subprocess_exec(str(sh), "-c", command, cwd=str(root), env=env_for(internet),
                                                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT, **flags)  # creationflags: no window
        handle.proc = proc
        if job and not _job_add(job, proc.pid):
            proc.kill()
            await proc.wait()
            raise SandboxError("Windows wouldn't put the command in its locked box, so Burrow didn't run it.")
        if handle.stopped:
            await handle.stop()

        async def follow() -> None:
            assert proc.stdout is not None
            while True:
                chunk = await proc.stdout.read(8192)
                if not chunk:
                    break
                res = on_output(chunk.decode("utf-8", "replace"))
                if asyncio.iscoroutine(res):
                    await res
            await proc.wait()

        try:
            await asyncio.wait_for(follow(), timeout=(timeout_min or lim["timeout_min"]) * 60)
        except asyncio.TimeoutError:
            timed_out = True
            await handle.stop()
            try:
                await asyncio.wait_for(proc.wait(), 30)
            except asyncio.TimeoutError:
                pass
        code = proc.returncode
        oom = bool(code not in (0, None) and job and _job_peak_mb(job) >= lim["mem_mb"] * 0.95)
    finally:
        _job_close(job)
        handle.job = None
    return {"exit": code, "seconds": round(time.time() - started, 1), "timed_out": timed_out, "oom": oom,
            "stopped": handle.stopped and not timed_out}
