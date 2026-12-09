"""One-click updates and shut down.

Burrow can talk to Docker (the socket is shared in docker-compose.yml). To update, it starts a small
helper container that downloads the newest Burrow from GitHub and rebuilds it. Docker builds the new
version first and only swaps it in if the build worked, so a failed update leaves Burrow as it was.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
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
APP="${SELF:-burrow}"; IMG="${IMAGE:-burrow-app:local}"; PREV="${IMG%:*}:previous"
fetch() {  # GitHub downloads sometimes hiccup: try a few times
  i=1
  while [ "$i" -le 5 ]; do
    wget -q -T 60 -O src.zip "https://github.com/$REPO/archive/refs/heads/$BRANCH.zip" && [ -s src.zip ] && return 0
    echo "Download didn't work (try $i of 5). Trying again in $((i * ${RETRY_WAIT:-5})) seconds..."
    sleep $((i * ${RETRY_WAIT:-5}))
    i=$((i + 1))
  done
  return 1
}
healthy() {  # wait for the new Burrow to say it's working (about 4 minutes at most)
  n=0
  while [ "$n" -lt "${HEALTH_TRIES:-48}" ]; do
    st=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$APP" 2>/dev/null)
    case "$st" in
      healthy) return 0 ;;
      unhealthy|exited|dead|"") [ "$n" -ge 2 ] && return 1 ;;
    esac
    sleep "${HEALTH_WAIT:-5}"
    n=$((n + 1))
  done
  return 1
}
run() {
  echo "Update started: $(date)"
  sleep "${START_WAIT:-2}"
  SRC="${SRC:-/tmp/src}"
  rm -rf "$SRC" && mkdir -p "$SRC" && cd "$SRC" || return 1
  echo "== STEP 2/4: Downloading the newest Burrow from github.com/$REPO"
  fetch || { echo "Couldn't download the update from GitHub. Check your internet connection and try again."; return 1; }
  unzip -q src.zip || return 1
  cd "$(find . -mindepth 1 -maxdepth 1 -type d | head -n 1)" || return 1
  echo "== STEP 3/4: Building the new version"
  echo "(This is the long part. The lines below are Docker working; quiet stretches are normal.)"
  HAVE_PREV=""
  if docker image inspect "$IMG" >/dev/null 2>&1 && docker tag "$IMG" "$PREV"; then HAVE_PREV=1; fi
  if ! docker compose -p burrow build; then
    echo "The build didn't work, so nothing was changed: Burrow keeps running the version you had."
    return 1
  fi
  echo "== STEP 4/4: Swapping in the new version"
  if docker compose -p burrow up -d --remove-orphans && healthy; then
    # tidy up: old copies of Burrow left behind by earlier updates can take many GB of disk
    docker image prune -f --filter "label=burrow.app=1" >/dev/null 2>&1
    return 0
  fi
  echo "The new version didn't start properly. Its last messages:"
  docker logs --tail 40 "$APP" 2>&1
  if [ -n "$HAVE_PREV" ]; then
    echo "Going back to the version you had..."
    if docker tag "$PREV" "$IMG" && docker compose -p burrow up -d --no-build --force-recreate --remove-orphans; then
      echo "ROLLED BACK: Burrow is running the version you had before."
    else
      echo "Going back didn't work either. Double-click Start Burrow, or send this log to Claude."
    fi
  fi
  return 1
}
# into Burrow's update log (the update screen reads it) and also Docker Desktop's Logs tab for this container
( if run; then echo "UPDATE OK"; else echo "UPDATE FAILED"; fi ) 2>&1 | tee -a "$LOG"
"""

# Where each step sits on the progress bar (start %, end %). Step 3 is spread out by Docker's own step counts.
STEP_RANGE = {1: (0, 4), 2: (4, 8), 3: (8, 95), 4: (95, 100)}
STEP_RE = re.compile(r"^== STEP (\d)/4: (.+)$", re.M)
BUILD_RE = re.compile(r"^#\d+ \[(?:([\w.-]+)\s+)?(\d+)/(\d+)\]", re.M)
MINUTES_RE = re.compile(r"(\d+)\s*(?:to|-|–)\s*(\d+)\s*minutes", re.I)
DEFAULT_MINUTES = (2, 5)


def estimate_minutes(notes: list[dict[str, str]]) -> tuple[int, int]:
    """How long the update will take: the biggest "N to M minutes" any of the new versions' notes mention."""
    best = DEFAULT_MINUTES
    for n in notes:
        for m in MINUTES_RE.finditer(n.get("notes", "")):
            lo, hi = int(m.group(1)), int(m.group(2))
            if hi > best[1]:
                best = (lo, hi)
    return best


def progress(text: str) -> dict[str, Any]:
    """Turn the update log into a step, a label and a rough percentage."""
    steps = STEP_RE.findall(text)
    step, label = (int(steps[-1][0]), steps[-1][1]) if steps else (1, "Getting the update helper ready")
    lo, hi = STEP_RANGE[step]
    frac = 0.0
    if step == 3:
        build = text[text.rfind("== STEP 3/4"):]
        stages: dict[str, tuple[int, int]] = {}
        for stage, k, n in BUILD_RE.findall(build):
            done, total = stages.get(stage, (0, int(n)))
            stages[stage] = (max(done, int(k)), int(n))
        if stages:
            # a step is only finished when the next one starts, so count the current one as half done
            frac = sum(k - 0.5 for k, _ in stages.values()) / sum(n for _, n in stages.values())
    elif step == 1 and "Update started" in text:
        frac = 0.9
    pct = 100 if "UPDATE OK" in text else int(lo + (hi - lo) * max(0.0, min(frac, 1.0)))
    return {"step": step, "steps": 4, "label": label, "percent": pct}


transport: httpx.AsyncBaseTransport | None = None  # tests can swap in a fake GitHub


def parse_version(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def _gh() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url="https://api.github.com", timeout=15, transport=transport, follow_redirects=True,
        headers={"Accept": "application/vnd.github.raw", "User-Agent": f"{config.APP_NAME}/{config.VERSION}"},
    )


def unwrap(notes: str) -> str:
    """CHANGELOG.md wraps long lines at 120 characters; join a bullet's indented follow-on lines back onto it, so the
    notes in the app flow as one paragraph per bullet instead of breaking mid-sentence (v0.83.8)."""
    return re.sub(r"\n[ \t]+(?![-*] |#|\d+\. )(?=\S)", " ", notes)


def changelog_since(text: str, current: str) -> list[dict[str, str]]:
    """Sections of CHANGELOG.md newer than the running version."""
    out = []
    for m in re.finditer(r"^## \[([^\]]+)\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.S | re.M):
        if parse_version(m.group(1)) > parse_version(current):
            out.append({"version": m.group(1), "notes": unwrap(m.group(2).strip())})
    return out


def _bind() -> str:
    """Keep phone access the way it was across an update."""
    from . import phone  # late import: phone uses this module
    return phone.bind_wanted()


def docker_available() -> bool:
    return Path(DOCKER_SOCK).exists()


async def check() -> dict[str, Any]:
    result: dict[str, Any] = {"current": config.VERSION, "latest": None, "available": False, "notes": [],
                              "can_update": docker_available(), "error": "",
                              "minutes": list(DEFAULT_MINUTES)}
    try:
        async with _gh() as c:
            r = await c.get(f"/repos/{REPO}/contents/backend/burrow/config.py", params={"ref": BRANCH})
            if r.status_code == 404:
                result["error"] = ("Couldn't see Burrow on GitHub. If the repository is private, "
                                   "make it public so Burrow can check for updates.")
                return result
            if r.status_code in (403, 429):
                result["error"] = ("GitHub asked Burrow to slow down (it allows about 60 update checks an hour "
                                   "from one internet connection). Try again in an hour.")
                return result
            r.raise_for_status()
            m = re.search(r'VERSION\s*=\s*"([^"]+)"', r.text)
            latest = m.group(1) if m else None
            result["latest"] = latest
            if latest and parse_version(latest) > parse_version(config.VERSION):
                result["available"] = True
                cl = await c.get(f"/repos/{REPO}/contents/CHANGELOG.md", params={"ref": BRANCH})
                if cl.status_code == 200:
                    result["notes"] = changelog_since(cl.content.decode("utf-8", "replace"), config.VERSION)
                lo, hi = estimate_minutes(result["notes"])
                result["minutes"] = [lo, hi]
    except httpx.HTTPError as e:
        result["error"] = f"Couldn't check for updates ({e.__class__.__name__}). Are you online?"
    return result


def _docker() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=DOCKER_SOCK), base_url="http://docker",
                             timeout=httpx.Timeout(600, connect=5))


_starting = False  # True while apply() is still getting the helper ready


async def helper_running() -> bool | None:
    """Is the update helper container running? None if Docker couldn't be asked."""
    try:
        async with _docker() as d:
            r = await d.get(f"/containers/{HELPER_NAME}/json")
        if r.status_code == 404:
            return False
        return bool(r.json().get("State", {}).get("Running")) if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError, OSError):
        return None


async def apply() -> dict[str, Any]:
    global _starting
    if not docker_available():
        raise RuntimeError("Burrow can't reach Docker to update itself. Download the newest version from GitHub "
                           "and double-click Start Burrow once; after that the Update button will work.")
    if _starting or (status()["state"] == "running" and await helper_running()):
        raise RuntimeError("An update is already running. Its progress is on the update screen.")
    _starting = True
    try:
        UPDATE_LOG.write_text("== STEP 1/4: Getting the update helper ready\n")
        return await _apply()
    except Exception as e:
        with open(UPDATE_LOG, "a") as f:
            f.write(f"{e}\nUPDATE FAILED\n")
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError(f"Couldn't start the update: {e}") from e
    finally:
        _starting = False


async def _apply() -> dict[str, Any]:
    async with _docker() as d:
        # get the helper image (a tiny official Docker image with docker + compose)
        async with d.stream("POST", "/images/create", params={"fromImage": HELPER_IMAGE[0], "tag": HELPER_IMAGE[1]}) as r:
            seen: set[str] = set()
            with open(UPDATE_LOG, "a") as f:
                async for line in r.aiter_lines():
                    try:
                        msg = json.loads(line).get("status", "")
                    except ValueError:
                        continue
                    if msg and not msg.startswith(("Downloading", "Extracting", "Waiting")) and msg not in seen:
                        seen.add(msg)
                        f.write(msg + "\n")
                        f.flush()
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
            "Env": [f"REPO={REPO}", f"BRANCH={BRANCH}", f"BURROW_BIND={_bind()}", f"LOG=/data/logs/{UPDATE_LOG.name}", f"SELF={SELF_CONTAINER}",
                    "COMPOSE_PROGRESS=plain", "BUILDKIT_PROGRESS=plain"],  # readable, line-by-line build log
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
        st = UPDATE_LOG.stat()
    except OSError:
        return {"state": "idle", "log": "", "step": 0, "steps": 4, "label": "", "percent": 0, "quiet_s": 0}
    state = "ok" if "UPDATE OK" in text else "failed" if "UPDATE FAILED" in text else "running"
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return {"state": state, "log": "\n".join(lines[-300:]), **progress(text),
            "quiet_s": int(max(0, time.time() - st.st_mtime))}


STALLED = ("The updater stopped before it finished (was the PC restarted, or Docker Desktop closed?). If it stopped "
           "before step 4, nothing was changed. Press Update to try again.")


async def live_status() -> dict[str, Any]:
    """Like status(), but notices an updater that vanished without saying how it went, so the screen never hangs."""
    s = status()
    if s["state"] == "running" and not _starting and s["quiet_s"] > 30 and docker_available():
        if await helper_running() is False:
            with open(UPDATE_LOG, "a") as f:
                f.write(STALLED + "\nUPDATE FAILED\n")
            s = status()
    return s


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
