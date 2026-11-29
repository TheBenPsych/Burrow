"""One-click updates and shut down.

Burrow can talk to Docker (the socket is shared in docker-compose.yml). To update, it starts a small
helper container that downloads the newest Burrow from GitHub and rebuilds it. Docker builds the new
version first and only swaps it in if the build worked, so a failed update leaves Burrow as it was.
"""

from __future__ import annotations

import asyncio
import os
import re
import signal
from pathlib import Path
from typing import Any

import httpx

from . import config

REPO = os.environ.get("BURROW_REPO", "TheBenPsych/Burrow")
BRANCH = os.environ.get("BURROW_BRANCH", "main")
DOCKER_SOCK = os.environ.get("BURROW_DOCKER_SOCK", "/var/run/docker.sock")
SELF_CONTAINER = os.environ.get("BURROW_CONTAINER", "burrow")
HELPER_IMAGE = ("docker", "cli")
HELPER_NAME = "burrow-updater"
UPDATE_LOG = config.LOG_DIR / "update.log"

HELPER_SCRIPT = r"""
run() {
  echo "Update started: $(date)"
  sleep 2
  rm -rf /tmp/src && mkdir -p /tmp/src && cd /tmp/src || return 1
  echo "Downloading the newest Burrow from github.com/$REPO ..."
  wget -q -O src.zip "https://github.com/$REPO/archive/refs/heads/$BRANCH.zip" || return 1
  unzip -q src.zip || return 1
  cd "$(find . -mindepth 1 -maxdepth 1 -type d | head -n 1)" || return 1
  echo "Building (this takes a few minutes) ..."
  docker compose -p burrow up -d --build --remove-orphans || return 1
}
if run >> "$LOG" 2>&1; then echo "UPDATE OK" >> "$LOG"; else echo "UPDATE FAILED" >> "$LOG"; fi
"""

transport: httpx.AsyncBaseTransport | None = None  # tests can swap in a fake GitHub


def parse_version(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def _gh() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url="https://api.github.com", timeout=15, transport=transport, follow_redirects=True,
        headers={"Accept": "application/vnd.github.raw", "User-Agent": f"{config.APP_NAME}/{config.VERSION}"},
    )


def changelog_since(text: str, current: str) -> list[dict[str, str]]:
    """Sections of CHANGELOG.md newer than the running version."""
    out = []
    for m in re.finditer(r"^## \[([^\]]+)\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.S | re.M):
        if parse_version(m.group(1)) > parse_version(current):
            out.append({"version": m.group(1), "notes": m.group(2).strip()})
    return out


def docker_available() -> bool:
    return Path(DOCKER_SOCK).exists()


async def check() -> dict[str, Any]:
    result: dict[str, Any] = {"current": config.VERSION, "latest": None, "available": False, "notes": [],
                              "can_update": docker_available(), "error": ""}
    try:
        async with _gh() as c:
            r = await c.get(f"/repos/{REPO}/contents/backend/burrow/config.py", params={"ref": BRANCH})
            if r.status_code == 404:
                result["error"] = ("Couldn't see Burrow on GitHub. If the repository is private, "
                                   "make it public so Burrow can check for updates.")
                return result
            r.raise_for_status()
            m = re.search(r'VERSION\s*=\s*"([^"]+)"', r.text)
            latest = m.group(1) if m else None
            result["latest"] = latest
            if latest and parse_version(latest) > parse_version(config.VERSION):
                result["available"] = True
                cl = await c.get(f"/repos/{REPO}/contents/CHANGELOG.md", params={"ref": BRANCH})
                if cl.status_code == 200:
                    result["notes"] = changelog_since(cl.text, config.VERSION)
    except httpx.HTTPError as e:
        result["error"] = f"Couldn't check for updates ({e.__class__.__name__}). Are you online?"
    return result


def _docker() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=DOCKER_SOCK), base_url="http://docker",
                             timeout=httpx.Timeout(600, connect=5))


async def apply() -> dict[str, Any]:
    if not docker_available():
        raise RuntimeError("Burrow can't reach Docker to update itself. Download the newest version from GitHub "
                           "and double-click Start Burrow once; after that the Update button will work.")
    UPDATE_LOG.write_text("Preparing update...\n")
    try:
        return await _apply()
    except Exception as e:
        with open(UPDATE_LOG, "a") as f:
            f.write(f"{e}\nUPDATE FAILED\n")
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError(f"Couldn't start the update: {e}") from e


async def _apply() -> dict[str, Any]:
    async with _docker() as d:
        # get the helper image (a tiny official Docker image with docker + compose)
        async with d.stream("POST", "/images/create", params={"fromImage": HELPER_IMAGE[0], "tag": HELPER_IMAGE[1]}) as r:
            async for _ in r.aiter_bytes():
                pass
        if r.status_code != 200:
            have = await d.get(f"/images/{':'.join(HELPER_IMAGE)}/json")
            if have.status_code != 200:  # no copy we could use instead
                raise RuntimeError(f"Couldn't download the update helper (Docker said {r.status_code}). "
                                   "Check your internet connection and try again.")
        await d.delete(f"/containers/{HELPER_NAME}", params={"force": "true"})
        r = await d.post("/containers/create", params={"name": HELPER_NAME}, json={
            "Image": ":".join(HELPER_IMAGE),
            "Entrypoint": ["sh", "-c"],
            "Cmd": [HELPER_SCRIPT],
            "Env": [f"REPO={REPO}", f"BRANCH={BRANCH}", f"LOG=/data/logs/{UPDATE_LOG.name}"],
            "HostConfig": {"VolumesFrom": [SELF_CONTAINER], "AutoRemove": True},
        })
        if r.status_code >= 300:
            raise RuntimeError(f"Couldn't start the updater: {r.text[:300]}")
        cid = r.json()["Id"]
        r = await d.post(f"/containers/{cid}/start")
        if r.status_code >= 300:
            raise RuntimeError(f"Couldn't start the updater: {r.text[:300]}")
    return status()


def status() -> dict[str, Any]:
    try:
        text = UPDATE_LOG.read_text(errors="replace")
    except OSError:
        return {"state": "idle", "log": ""}
    state = "ok" if "UPDATE OK" in text else "failed" if "UPDATE FAILED" in text else "running"
    return {"state": state, "log": "\n".join(text.splitlines()[-25:])}


async def shutdown() -> None:
    """Stop all of Burrow's containers (this one last). Falls back to just stopping this process."""
    await asyncio.sleep(0.5)  # let the HTTP response reach the browser first
    if docker_available():
        try:
            async with _docker() as d:
                r = await d.get("/containers/json",
                                params={"filters": '{"label":["com.docker.compose.project=burrow"]}'})
                containers = r.json() if r.status_code == 200 else []
                me = [c for c in containers if f"/{SELF_CONTAINER}" in c.get("Names", [])]
                others = [c for c in containers if c not in me]
                for c in others + me:
                    await d.post(f"/containers/{c['Id']}/stop", params={"t": "20"})
                return
        except httpx.HTTPError:
            pass
    os.kill(os.getpid(), signal.SIGTERM)
