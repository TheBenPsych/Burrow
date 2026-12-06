"""A backup folder on the PC (any drive), that works from any browser.

Burrow lives inside Docker and can't see Windows drives by itself. Instead of wiring a drive into Burrow (that needs
a restart, and a wrong path could stop Burrow from starting), each save starts a tiny short-lived helper container
that sees only the chosen folder, copies the finished backup into it and goes away. If anything about the folder is
wrong, the save fails with a message and Burrow itself is untouched.

The folder has to exist already: Burrow never creates folders on the PC.

The Windows desktop app (v0.79.0) sees your drives itself, so there it simply copies to and from the folder: no
helper, no Docker.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import struct
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import backup, busy, config, db, host, updater

router = APIRouter()

HELPER_NAME = "burrow-backup-helper"
NAME_RE = re.compile(r"^Burrow backup [0-9A-Za-z .()_-]{1,60}\.zip$")
WIN_RE = re.compile(r"^([A-Za-z]):[\\/]*(.*)$")
# file systems that mean "this is a folder inside Docker, not on the PC"
INSIDE_DOCKER = {"overlay", "ext4", "tmpfs", "xfs", "btrfs"}
docker_transport: httpx.AsyncBaseTransport | None = None  # tests put a fake Docker here
_lock = asyncio.Lock()


def _docker() -> httpx.AsyncClient:
    if docker_transport is not None:
        return httpx.AsyncClient(transport=docker_transport, base_url="http://docker", timeout=30)
    return httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=updater.DOCKER_SOCK), base_url="http://docker",
                             timeout=httpx.Timeout(3600, connect=5))


def available() -> bool:
    return native() or docker_transport is not None or updater.docker_available()


def native() -> bool:
    """The desktop app reads and writes the folder itself."""
    return host.DESKTOP and docker_transport is None


def _native_find(path: str) -> str:
    folder = Path(path)
    if not folder.is_dir():
        raise HTTPException(400, f"Burrow couldn't find the folder {path}. Check that it exists (make it in File "
                                 "Explorer first), that the drive is plugged in, and that it's spelled the way Windows "
                                 "shows it.")
    probe = folder / ".burrow-test"
    try:
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as e:
        raise HTTPException(400, f"Burrow found {path} but Windows didn't let it save a file there. Pick a folder "
                                 "you can save into yourself (not a read-only or protected one).") from e
    return path


def _native_folder() -> Path:
    s = setting()
    if not s:
        raise HTTPException(400, "Choose a backup folder first.")
    folder = Path(s["path"])
    if not folder.is_dir():
        raise HTTPException(409, f"Burrow can't reach your backup folder {s['path']} right now. Is the drive plugged "
                                 "in? If you moved or renamed the folder, choose it again.")
    return folder


def setting() -> dict[str, str]:
    s = db.get_setting("backup_folder", {}) or {}
    return s if isinstance(s, dict) and s.get("path") and s.get("source") else {}


def clean_path(raw: str) -> str:
    """`D:\\Burrow backups` the way Windows shows it, tidied. Raises a 400 with a plain reason when it can't be used."""
    p = raw.strip().strip('"').strip()
    if p.startswith("\\\\") or p.startswith("//"):
        raise HTTPException(400, "Network folders (\\\\name\\share) can't be used yet. Pick a folder on a drive of this "
                                 "PC, such as D:\\Burrow backups.")
    m = WIN_RE.match(p)
    if not m:
        raise HTTPException(400, "Type the folder the way Windows shows it, starting with the drive letter, for example "
                                 "D:\\Burrow backups.")
    parts = [x for x in re.split(r"[\\/]+", m.group(2)) if x]
    if any(x in (".", "..") or re.search(r'[<>:"|?*\x00-\x1f]', x) for x in parts):
        raise HTTPException(400, "That folder name has characters Windows doesn't allow.")
    if not parts:
        raise HTTPException(400, "Pick a folder on the drive, not the whole drive, for example "
                                 f"{m.group(1).upper()}:\\Burrow backups.")
    return m.group(1).upper() + ":\\" + "\\".join(parts)


def candidates(path: str) -> list[str]:
    """The names Docker Desktop may know a Windows folder by, most likely first."""
    drive, rest = path[0].lower(), path[3:].replace("\\", "/")
    return [f"/run/desktop/mnt/host/{drive}/{rest}", f"/host_mnt/{drive}/{rest}", f"/mnt/host/{drive}/{rest}", path]


def _demux(raw: bytes) -> str:
    """Docker's log stream: 8-byte header (stream, 0, 0, 0, length) then the text, repeated."""
    out, i = [], 0
    while i + 8 <= len(raw) and raw[i] in (0, 1, 2) and raw[i + 1:i + 4] == b"\x00\x00\x00":
        n = struct.unpack(">I", raw[i + 4:i + 8])[0]
        out.append(raw[i + 8:i + 8 + n])
        i += 8 + n
    return (b"".join(out) if out else raw).decode("utf-8", "replace")


class NoFolder(Exception):
    """Docker doesn't know a folder by this name."""


async def _helper(source: str, script: str, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run a small shell script in a helper that sees the folder as /out (and Burrow's own data, to copy from)."""
    image = ":".join(updater.HELPER_IMAGE)
    async with _lock, _docker() as d:
        if (await d.get(f"/images/{image}/json")).status_code != 200:
            async with d.stream("POST", "/images/create", params={"fromImage": updater.HELPER_IMAGE[0],
                                                                  "tag": updater.HELPER_IMAGE[1]}) as r:
                async for _ in r.aiter_lines():
                    pass
        await d.delete(f"/containers/{HELPER_NAME}", params={"force": "true"})
        r = await d.post("/containers/create", params={"name": HELPER_NAME}, json={
            "Image": image, "Entrypoint": ["sh", "-c"], "Cmd": [script],
            "Env": [f"{k}={v}" for k, v in (env or {}).items()], "NetworkDisabled": True,
            "HostConfig": {"VolumesFrom": [updater.SELF_CONTAINER],
                           # a "bind" mount refuses a folder that doesn't exist (it never creates one)
                           "Mounts": [{"Type": "bind", "Source": source, "Target": "/out"}]},
        })
        if r.status_code >= 300:
            raise NoFolder(r.text[:300])
        cid = r.json()["Id"]
        try:
            r = await d.post(f"/containers/{cid}/start")
            if r.status_code >= 300:
                raise NoFolder(r.text[:300])
            r = await d.post(f"/containers/{cid}/wait")
            code = int((r.json() or {}).get("StatusCode", 1)) if r.status_code == 200 else 1
            logs = await d.get(f"/containers/{cid}/logs", params={"stdout": "true", "stderr": "true"})
            return code, _demux(logs.content)
        finally:
            await d.delete(f"/containers/{cid}", params={"force": "true"})


PROBE = ('fs=$(awk \'$2=="/out"{print $3}\' /proc/mounts | tail -n 1); echo "fs=$fs"; '
         'touch /out/.burrow-test && rm -f /out/.burrow-test && echo writable')


async def find(path: str) -> str:
    """Which of Docker's names for this Windows folder really is the folder on the PC (and can be written to)."""
    seen: list[str] = []
    for source in candidates(path):
        try:
            code, out = await _helper(source, PROBE)
        except NoFolder as e:
            seen.append(f"{source}: {e}")
            continue
        except (httpx.HTTPError, OSError, ValueError) as e:
            raise HTTPException(500, f"Burrow couldn't ask Docker about the folder ({e.__class__.__name__}).") from e
        fs = (re.search(r"fs=(\S*)", out) or [None, ""])[1]
        if fs in INSIDE_DOCKER:
            seen.append(f"{source}: inside Docker ({fs})")
            continue
        if code == 0 and "writable" in out:
            return source
        raise HTTPException(400, f"Burrow found {path} but Windows didn't let it save a file there. Pick a folder "
                                 "you can save into yourself (not a read-only or protected one).")
    try:  # for "Copy for Claude": what Docker said about each name (the typed path itself is left out)
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        (config.LOG_DIR / "backup-folder.log").write_text(
            time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + "\n".join(x.replace(path, "(as typed)") for x in seen) + "\n")
    except OSError:
        pass
    raise HTTPException(400, f"Burrow couldn't find the folder {path}. Check that it exists (make it in File Explorer "
                             "first), that the drive is plugged in, and that it's spelled the way Windows shows it. A "
                             "drive plugged in after Docker started may need Docker Desktop restarted once.")


async def _run(script: str, env: dict[str, str] | None = None) -> str:
    s = setting()
    if not s:
        raise HTTPException(400, "Choose a backup folder first.")
    try:
        code, out = await _helper(s["source"], script, env)
    except NoFolder as e:
        raise HTTPException(409, f"Burrow can't reach your backup folder {s['path']} right now. Is the drive plugged "
                                 "in? If you moved or renamed the folder, choose it again.") from e
    except (httpx.HTTPError, OSError, ValueError) as e:
        raise HTTPException(500, f"Burrow couldn't reach Docker to use the backup folder ({e.__class__.__name__}).") from e
    if code != 0:
        raise HTTPException(500, f"Saving to {s['path']} didn't work. Check that the drive has room. "
                                 f"({out.strip()[-200:] or 'no details'})")
    return out


LIST = ('cd /out && for f in "Burrow backup "*.zip; do [ -f "$f" ] && echo "$(stat -c "%s %Y" "$f") $f"; done; true')


async def list_backups() -> list[dict[str, Any]]:
    if native():
        folder = _native_folder()
        found = []
        for f in folder.glob("Burrow backup *.zip"):
            if f.is_file() and NAME_RE.match(f.name):
                st = f.stat()
                found.append({"name": f.name, "size_bytes": st.st_size, "modified": int(st.st_mtime)})
        return sorted(found, key=lambda b: b["modified"], reverse=True)
    out = []
    for line in (await _run(LIST)).splitlines():
        m = re.match(r"^(\d+) (\d+) (.+)$", line.strip())
        if m and NAME_RE.match(m.group(3)):
            out.append({"name": m.group(3), "size_bytes": int(m.group(1)), "modified": int(m.group(2))})
    return sorted(out, key=lambda b: b["modified"], reverse=True)


# Folders that copy themselves to someone's servers. Backups hold every chat and picture, so Burrow says so.
CLOUD = ("onedrive", "dropbox", "google drive", "googledrive", "my drive", "icloud", "mega", "box sync", "pcloud",
         "sync.com", "nextcloud", "proton drive")


def cloud_synced(path: str) -> bool:
    parts = [p.strip() for p in path.lower().replace("\\", "/").split("/")]
    return any(p == c or p.startswith((c + " ", c + "-", c + "_")) for p in parts for c in CLOUD)


def status() -> dict[str, Any]:
    path = setting().get("path", "")
    return {"available": available(), "path": path, "cloud": cloud_synced(path)}


@router.get("/api/backup/folder")
def get_folder() -> dict[str, Any]:
    return status()


class FolderIn(BaseModel):
    path: str = Field("", max_length=400)


@router.put("/api/backup/folder")
async def set_folder(body: FolderIn) -> dict[str, Any]:
    if not body.path.strip():
        db.set_setting("backup_folder", {})
        return status()
    if not available():
        raise HTTPException(400, "This copy of Burrow can't reach folders on your PC. Use Download backup instead.")
    path = clean_path(body.path)
    source = _native_find(path) if native() else await find(path)
    db.set_setting("backup_folder", {"path": path, "source": source})
    return status()


@router.get("/api/backup/folder/list")
async def folder_list() -> dict[str, Any]:
    return {"path": setting().get("path", ""), "backups": await list_backups()}


class SaveIn(BaseModel):
    name: str = Field("", max_length=90)  # the page names the file with the PC's own clock
    pictures: bool = True
    trained: bool = True


@router.post("/api/backup/folder/save")
async def save(body: SaveIn) -> dict[str, Any]:
    if not setting():
        raise HTTPException(400, "Choose a backup folder first.")
    name = body.name or f"Burrow backup {time.strftime('%Y-%m-%d %H%M')}.zip"
    if not NAME_RE.match(name):
        raise HTTPException(400, "Bad backup name")
    zpath = await asyncio.to_thread(backup.build, body.pictures, body.trained)
    try:
        size = zpath.stat().st_size
        if native():
            folder = _native_folder()
            part = folder / (name + ".part")

            def copy() -> None:
                try:
                    shutil.copyfile(zpath, part)
                    os.replace(part, folder / name)
                except OSError as e:
                    part.unlink(missing_ok=True)
                    raise HTTPException(500, f"Saving to {folder} didn't work. Check that the drive has room. "
                                             f"({e.strerror or e.__class__.__name__})") from e
            await asyncio.to_thread(copy)
            return {"name": name, "size_bytes": size, "path": setting()["path"]}
        await _run('cp "$SRC" "/out/$NAME.part" && mv -f "/out/$NAME.part" "/out/$NAME" || '
                   '{ rm -f "/out/$NAME.part"; exit 1; }', {"SRC": str(zpath), "NAME": name})
    finally:
        shutil.rmtree(zpath.parent, ignore_errors=True)
    return {"name": name, "size_bytes": size, "path": setting()["path"]}


class RestoreIn(BaseModel):
    name: str = Field(..., max_length=90)


@router.post("/api/backup/folder/restore")
async def restore_from_folder(body: RestoreIn) -> dict[str, Any]:
    if not NAME_RE.match(body.name):
        raise HTTPException(400, "Bad backup name")
    busy.check(what="restore the backup", with_downloads=False)
    tmp = Path(tempfile.mkdtemp(dir=backup._tmp_dir()))  # noqa: SLF001 - same scratch folder as uploads
    try:
        zpath = tmp / "upload.zip"
        if native():
            src = _native_folder() / body.name
            if not src.is_file():
                raise HTTPException(404, "That backup isn't in the backup folder any more.")
            await asyncio.to_thread(shutil.copyfile, src, zpath)
        else:
            await _run('cp "/out/$NAME" "$DEST"', {"NAME": body.name, "DEST": str(zpath)})
        if not zpath.is_file():
            raise HTTPException(500, "The backup couldn't be read from the backup folder.")
        return await asyncio.to_thread(backup.restore, zpath)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
