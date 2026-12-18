"""The sandbox: where the coding helper's commands run (Stage 8).

In the Windows desktop app (no Docker) commands run in Burrow's Windows sandbox instead: see winsandbox.py.

In the Docker version every command runs in a brand-new, throwaway Docker container next to Burrow (made through the same Docker socket
the Update button uses) and is removed right after. That container:
  * sees ONE folder: the project's own files, mounted at /work. Nothing else of Burrow's (no chats, models, settings)
    and nothing of your PC.
  * has a cache folder (/cache) for downloaded build tools (Gradle, Minecraft files, npm), shared by all projects so
    the first big download only happens once.
  * is OFFLINE unless you allowed internet for that one command.
  * has no graphics card, no Docker socket, no extra Linux powers (all capabilities dropped, no-new-privileges, not
    root, read-only system files), a memory cap, a CPU cap, a process cap and a time limit.
The sandbox image (Java 25 + 21, git, Python with Pillow, Node, zip) is built once, when you press "Set up" on the
Code page: that is the only time it downloads anything on its own, and only because you asked.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import tarfile
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from . import config, host, updater, warm

IMAGE = "burrow-sandbox:1"
MIN_API = (1, 45)  # volume sub-folders (VolumeOptions.Subpath) arrived in Docker Engine 26 / API 1.45
SANDBOX_UID = 1000
CODE_DIR = config.DATA_DIR / "code"          # one folder per project: the only thing a command can see
CACHE_DIR = config.DATA_DIR / "code-cache"   # Gradle / npm / pip downloads, shared by projects
CODE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

DOCKERFILE = """\
FROM eclipse-temurin:21-jdk-noble AS jdk21
FROM eclipse-temurin:25-jdk-noble
COPY --from=jdk21 /opt/java/openjdk /opt/jdk21
RUN ln -s /opt/java/openjdk /opt/jdk25 \\
 && apt-get update \\
 && apt-get install -y --no-install-recommends git zip unzip python3 python3-pil python3-numpy nodejs npm \\
      ripgrep curl ca-certificates \\
 && rm -rf /var/lib/apt/lists/*
LABEL burrow.sandbox="1"
"""

GRADLE_PROPS = """\
# Written by Burrow for its sandbox. Both Java versions in the sandbox, no background Gradle (each command's
# container is removed when it ends).
org.gradle.java.installations.paths=/opt/jdk21,/opt/jdk25
org.gradle.daemon=false
"""

docker_transport: httpx.AsyncBaseTransport | None = None  # tests swap in a fake Docker


class SandboxError(RuntimeError):
    def __init__(self, message: str, code: str = "sandbox"):
        super().__init__(message)
        self.code = code


def _docker(timeout: float | None = 60) -> httpx.AsyncClient:
    transport = docker_transport or httpx.AsyncHTTPTransport(uds=updater.DOCKER_SOCK)
    return httpx.AsyncClient(transport=transport, base_url="http://docker",
                             timeout=httpx.Timeout(timeout, connect=5))


def docker_ok() -> bool:
    return docker_transport is not None or updater.docker_available()


def native() -> bool:
    """v0.79.0: the Windows desktop app has no Docker, so commands run in Burrow's Windows sandbox (winsandbox.py)."""
    if docker_transport is not None:
        return False
    return host.DESKTOP or os.environ.get("BURROW_SANDBOX") == "native"


def can_setup() -> bool:
    return native() or docker_ok()


def _api_tuple(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.split(".")[:2])
    except ValueError:
        return (0, 0)


# ---------- setup ----------

class Setup:
    """Building the sandbox image (once). Progress lines for the Code page."""

    def __init__(self) -> None:
        self.running = False
        self.log: list[str] = []
        self.error = ""
        self.started = 0.0

    def status(self) -> dict[str, Any]:
        return {"running": self.running, "log": "\n".join(self.log[-40:]), "error": self.error,
                "elapsed_s": int(time.time() - self.started) if self.running else 0}

    async def build(self) -> None:
        self.running, self.error, self.log, self.started = True, "", ["Getting the sandbox ready (one time, about 1 GB)…"], time.time()
        try:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as t:
                data = DOCKERFILE.encode()
                info = tarfile.TarInfo("Dockerfile")
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
            async with _docker(timeout=None) as d:
                async with d.stream("POST", "/build", params={"t": IMAGE, "rm": "1", "forcerm": "1", "pull": "1"},
                                    content=buf.getvalue(), headers={"Content-Type": "application/x-tar"}) as r:
                    if r.status_code != 200:
                        raise SandboxError(f"Docker couldn't build the sandbox ({r.status_code}).")
                    async for line in r.aiter_lines():
                        try:
                            msg = json.loads(line)
                        except ValueError:
                            continue
                        if msg.get("error"):
                            raise SandboxError(f"Docker couldn't build the sandbox: {msg['error'][:400]}")
                        text = (msg.get("stream") or msg.get("status") or "").strip()
                        if text and not text.startswith(("Downloading", "Extracting", "Waiting", "Verifying")):
                            self.log.append(text[:300])
            self.log.append("Sandbox ready.")
        except SandboxError as e:
            self.error = str(e)
        except (httpx.HTTPError, OSError) as e:
            self.error = f"Couldn't reach Docker ({e.__class__.__name__}). Is Docker Desktop running?"
        finally:
            self.running = False


docker_setup = Setup()


class _PickSetup:
    """`setup` is the Windows sandbox's in the desktop app, the Docker one everywhere else."""

    def __getattr__(self, name: str) -> Any:
        if native():
            from . import winsandbox
            return getattr(winsandbox.setup, name)
        return getattr(docker_setup, name)


setup: Any = _PickSetup()


async def status() -> dict[str, Any]:
    """Can commands run? {ready, docker, api_ok, image, setup, note, can_setup, windows}."""
    if native():
        from . import winsandbox
        return await winsandbox.status()
    out: dict[str, Any] = {"ready": False, "docker": docker_ok(), "api_ok": False, "image": False,
                           "setup": setup.status(), "note": "", "can_setup": False, "windows": False}
    if not out["docker"]:
        out["note"] = "Burrow can't reach Docker from here, so commands can't run. Start Burrow with Start Burrow.bat."
        return out
    try:
        async with _docker(timeout=10) as d:
            v = (await d.get("/version")).json()
            out["api_ok"] = _api_tuple(str(v.get("ApiVersion", "0.0"))) >= MIN_API
            out["image"] = (await d.get(f"/images/{IMAGE}/json")).status_code == 200
    except (httpx.HTTPError, OSError, ValueError):
        out["note"] = "Docker didn't answer. Is Docker Desktop running?"
        return out
    out["can_setup"] = out["api_ok"]
    if not out["api_ok"]:
        out["note"] = "Docker Desktop is too old for the sandbox. Update Docker Desktop (its menu → Check for updates)."
    elif not out["image"]:
        out["note"] = "The sandbox isn't set up yet. Press Set up (one download of about 1 GB)."
    out["ready"] = out["api_ok"] and out["image"]
    return out


# ---------- running a command ----------

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")


def clean(text: str) -> str:
    """Terminal output -> plain lines: no colour codes, and progress lines that redraw themselves keep their last state."""
    text = _ANSI.sub("", text)
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        out.append(line.split("\r")[-1] if "\r" in line else line)
    return "\n".join(out)


async def _data_volume(d: httpx.AsyncClient) -> str:
    """The Docker volume that holds Burrow's /data (compose calls it burrow_burrow-data)."""
    r = await d.get(f"/containers/{updater.SELF_CONTAINER}/json")
    if r.status_code == 200:
        for m in r.json().get("Mounts", []):
            if m.get("Destination") == str(config.DATA_DIR) and m.get("Type") == "volume" and m.get("Name"):
                return str(m["Name"])
    raise SandboxError("Couldn't find Burrow's data folder in Docker, so the sandbox can't see the project. "
                       "Start Burrow with Start Burrow.bat and try again.")


def _own(root: Path) -> None:
    """Hand the project's files to the sandbox user (Burrow itself runs as root; the sandbox doesn't)."""
    if not hasattr(os, "chown"):  # Windows: there are no Linux owners to hand over
        return
    for base, dirs, files in os.walk(root):
        for name in [*dirs, *files]:
            p = os.path.join(base, name)
            try:
                st = os.lstat(p)
                if st.st_uid != SANDBOX_UID:
                    os.lchown(p, SANDBOX_UID, SANDBOX_UID)
            except OSError:
                pass
    try:
        os.chown(root, SANDBOX_UID, SANDBOX_UID)
    except OSError:
        pass


def _prepare_cache() -> None:
    gradle = CACHE_DIR / "gradle"
    gradle.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / "home").mkdir(exist_ok=True)
    props = gradle / "gradle.properties"
    if not props.exists() or "/opt/jdk21" not in props.read_text():  # (the Windows sandbox writes its own)
        props.write_text(GRADLE_PROPS)
    if not (CACHE_DIR / ".owned").exists():  # once: later files are made by the sandbox user itself
        _own(CACHE_DIR)
        try:
            (CACHE_DIR / ".owned").touch()
        except OSError:
            pass


def limits() -> dict[str, int]:
    """Memory (MB) and CPU cores for one command: settings, else a quarter of the RAM (max 8 GB), half the cores."""
    from . import db
    total = warm.ram()["total_mb"] or 16384
    mem = int(db.get_setting("code_mem_mb", 0) or 0) or max(2048, min(8192, total // 4))
    cores = int(db.get_setting("code_cpus", 0) or 0) or max(1, (os.cpu_count() or 4) // 2)
    timeout = int(db.get_setting("code_timeout_min", 20) or 20)
    return {"mem_mb": mem, "cpus": cores, "timeout_min": max(1, min(120, timeout))}


def container_spec(project_id: str, command: str, internet: bool, volume: str, lim: dict[str, int]) -> dict[str, Any]:
    """The locked-down container for one command (kept separate so tests can check every lock is on)."""
    mem = lim["mem_mb"] * 1024 * 1024
    return {
        "Image": IMAGE,
        "Cmd": ["bash", "-lc", command],
        "WorkingDir": "/work",
        "User": f"{SANDBOX_UID}:{SANDBOX_UID}",
        "Env": ["HOME=/cache/home", "GRADLE_USER_HOME=/cache/gradle", "npm_config_cache=/cache/npm",
                "PIP_CACHE_DIR=/cache/pip", "TERM=dumb", "CI=true", "JAVA_TOOL_OPTIONS=-Dfile.encoding=UTF-8",
                "GIT_AUTHOR_NAME=Burrow helper", "GIT_AUTHOR_EMAIL=helper@burrow.local",
                "GIT_COMMITTER_NAME=Burrow helper", "GIT_COMMITTER_EMAIL=helper@burrow.local",
                *[f"{k}={v}" for k, v in config.NO_TELEMETRY.items()]],
        "Tty": True,
        "OpenStdin": False,
        "NetworkDisabled": not internet,
        "Labels": {"burrow.sandbox": "1", "burrow.project": project_id},
        "HostConfig": {
            "Mounts": [
                {"Type": "volume", "Source": volume, "Target": "/work",
                 "VolumeOptions": {"Subpath": f"{CODE_DIR.name}/{project_id}"}},
                {"Type": "volume", "Source": volume, "Target": "/cache",
                 "VolumeOptions": {"Subpath": CACHE_DIR.name}},
            ],
            "NetworkMode": "bridge" if internet else "none",
            "Memory": mem, "MemorySwap": mem,
            "NanoCpus": lim["cpus"] * 1_000_000_000,
            "PidsLimit": 1024,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges"],
            "ReadonlyRootfs": True,
            "Tmpfs": {"/tmp": "rw,exec,nosuid,size=1g"},
            "Privileged": False,
            "Init": True,
            "AutoRemove": False,
        },
    }


class Run:
    """One command. `stop()` kills it."""

    def __init__(self) -> None:
        self.cid: str | None = None
        self.proc: Any = None  # the Windows sandbox: the shell, and the Windows job around it
        self.job: Any = None
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True
        if self.proc is not None or self.job is not None:
            from . import winsandbox
            winsandbox.stop(self)
        if self.cid:
            try:
                async with _docker(timeout=15) as d:
                    await d.post(f"/containers/{self.cid}/kill")
            except (httpx.HTTPError, OSError):
                pass


async def run(project_id: str, command: str, *, internet: bool, on_output: Callable[[str], Awaitable[None] | None],
              handle: Run | None = None, timeout_min: int | None = None, mem_mb: int | None = None) -> dict[str, Any]:
    """Run `command` in a fresh sandbox; streams output to on_output. Returns {exit, seconds, timed_out, oom}.
    mem_mb (v0.91.3): a smaller memory cap for tiny jobs (a quick sum needs far less than a build)."""
    handle = handle or Run()
    if native():
        from . import winsandbox
        return await winsandbox.run(project_id, command, internet=internet, on_output=on_output, handle=handle,
                                    timeout_min=timeout_min, mem_mb=mem_mb)
    root = CODE_DIR / project_id
    if not root.is_dir():
        raise SandboxError("This project's folder is missing.")
    lim = limits()
    if mem_mb:
        lim["mem_mb"] = min(lim["mem_mb"], mem_mb)
    r = warm.ram()
    if r["total_mb"] and r["available_mb"] - lim["mem_mb"] < config.RAM_FLOOR_MB:
        raise SandboxError(f"Not enough free memory to run this safely (the sandbox may use up to {lim['mem_mb'] // 1024} "
                           f"GB and only {r['available_mb'] // 1024} GB is free). Close other programs or lower "
                           "the sandbox memory in Settings, then try again.", "low_ram")
    await asyncio.to_thread(_own, root)
    await asyncio.to_thread(_prepare_cache)
    started = time.time()
    timed_out = False
    async with _docker(timeout=None) as d:
        volume = await _data_volume(d)
        spec = container_spec(project_id, command, internet, volume, lim)
        resp = await d.post("/containers/create", params={"name": f"burrow-sandbox-{uuid.uuid4().hex[:10]}"}, json=spec)
        if resp.status_code >= 300:
            text = resp.text[:300]
            if "Subpath" in text or "subpath" in text:
                raise SandboxError("Docker Desktop is too old for the sandbox. Update Docker Desktop and try again.")
            raise SandboxError(f"Couldn't start the sandbox: {text}")
        handle.cid = resp.json()["Id"]
        try:
            if handle.stopped:
                return {"exit": None, "seconds": 0, "timed_out": False, "oom": False, "stopped": True}
            resp = await d.post(f"/containers/{handle.cid}/start")
            if resp.status_code >= 300:
                raise SandboxError(f"Couldn't start the sandbox: {resp.text[:300]}")

            async def follow() -> None:
                async with d.stream("GET", f"/containers/{handle.cid}/logs",
                                    params={"follow": "1", "stdout": "1", "stderr": "1"}) as lr:
                    async for chunk in lr.aiter_text():
                        res = on_output(chunk)
                        if asyncio.iscoroutine(res):
                            await res

            try:
                await asyncio.wait_for(follow(), timeout=(timeout_min or lim["timeout_min"]) * 60)
            except asyncio.TimeoutError:
                timed_out = True
                await handle.stop()
            w = await d.post(f"/containers/{handle.cid}/wait", timeout=60)
            code = w.json().get("StatusCode") if w.status_code == 200 else None
            info = await d.get(f"/containers/{handle.cid}/json")
            oom = bool(info.json().get("State", {}).get("OOMKilled")) if info.status_code == 200 else False
        finally:
            try:
                await d.delete(f"/containers/{handle.cid}", params={"force": "true"})
            except (httpx.HTTPError, OSError):
                pass
    return {"exit": code, "seconds": round(time.time() - started, 1), "timed_out": timed_out, "oom": oom,
            "stopped": handle.stopped and not timed_out}
