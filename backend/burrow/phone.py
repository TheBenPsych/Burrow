"""Use Burrow from a phone or tablet on your home Wi-Fi.

Normally Docker only lets this PC open Burrow (port 7700 is bound to 127.0.0.1). Turning phone access on restarts
the Burrow container with the port open to your home network instead. That needs a PIN first, so nobody else on
the Wi-Fi can get in: with a PIN set, every request needs the PIN (see lock.py).

The restart is done by a tiny helper container (the same one the Update button uses), because a container can't
change its own ports. docker-compose.yml reads the address from BURROW_BIND.

The Windows desktop app (v0.79.0) needs no helper: it restarts itself, and on start the launcher asks
`desktop_bind()` which address to listen on (the whole home network only with phone access on AND a PIN set).
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import busy, config, db, host, lock, updater

router = APIRouter()

LOCAL, NETWORK = "127.0.0.1", "0.0.0.0"
HELPER_NAME = "burrow-phone"
LOG = config.LOG_DIR / "phone.log"
COMPOSE_SRC = config.STATIC_DIR.parent / "docker-compose.yml"  # copied into the image next to static/
WORK = config.DATA_DIR / "compose"
REAPPLY_GAP = 600  # don't retry the automatic re-apply more often than every 10 minutes

SCRIPT = r"""
cd /data/compose || exit 1
mkdir -p docker && touch docker/Dockerfile
sleep 2
echo "Restarting Burrow with BURROW_BIND=$BURROW_BIND: $(date)"
docker compose -p burrow up -d --no-build --force-recreate burrow && echo "PHONE OK" || echo "PHONE FAILED"
"""


def current() -> str:
    """How Docker publishes the port right now ("" when not running in Burrow's Docker setup). The desktop app's
    launcher sets it too."""
    return os.environ.get("BURROW_BIND", "" if not host.DESKTOP else LOCAL)


def desktop_bind() -> str:
    """For the desktop launcher: the address Burrow listens on. Never the network without a PIN."""
    try:
        return NETWORK if wanted() and lock.pin_set() else LOCAL
    except Exception:  # noqa: BLE001 - when in doubt, this PC only
        return LOCAL


def port() -> int:
    return int(os.environ.get("BURROW_PORT", "7700") or 7700)


def wanted() -> bool:
    return bool(db.get_setting("phone_access", False))


def bind_wanted() -> str:
    return NETWORK if wanted() else LOCAL


def available() -> bool:
    if host.DESKTOP:
        return True
    return bool(current()) and updater.docker_available() and COMPOSE_SRC.exists()


def status() -> dict[str, Any]:
    on = current() == NETWORK
    return {"available": available(), "wanted": wanted(), "on": on, "pin_set": lock.pin_set(),
            "pending": wanted() != on and available(), "port": port(), "desktop": host.DESKTOP,
            "last_log": LOG.read_text(errors="replace")[-2000:] if LOG.exists() else ""}


async def apply() -> None:
    """Start the helper that recreates the Burrow container with the wanted port binding. The desktop app just
    restarts itself (its launcher picks the address)."""
    if host.DESKTOP:
        db.set_setting("phone_last_apply", time.time())
        host.home().mkdir(parents=True, exist_ok=True)
        (host.home() / "restart-now").write_text("1")
        return
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "docker-compose.yml").write_text(COMPOSE_SRC.read_text())
    db.set_setting("phone_last_apply", time.time())
    image = ":".join(updater.HELPER_IMAGE)
    async with updater._docker() as d:  # noqa: SLF001 - shared Docker client
        if (await d.get(f"/images/{image}/json")).status_code != 200:
            async with d.stream("POST", "/images/create",
                                params={"fromImage": updater.HELPER_IMAGE[0], "tag": updater.HELPER_IMAGE[1]}) as r:
                async for _ in r.aiter_lines():
                    pass
        await d.delete(f"/containers/{HELPER_NAME}", params={"force": "true"})
        r = await d.post("/containers/create", params={"name": HELPER_NAME}, json={
            "Image": image, "Entrypoint": ["sh", "-c"], "Cmd": [SCRIPT + f' >> "/data/logs/{LOG.name}" 2>&1'],
            "Env": [f"BURROW_BIND={bind_wanted()}"],
            "HostConfig": {"VolumesFrom": [updater.SELF_CONTAINER], "AutoRemove": True},
        })
        if r.status_code >= 300:
            raise RuntimeError(f"Couldn't start the helper: {r.text[:300]}")
        r = await d.post(f"/containers/{r.json()['Id']}/start")
        if r.status_code >= 300:
            raise RuntimeError(f"Couldn't start the helper: {r.text[:300]}")


async def on_start() -> None:
    """After an update or a rebuild the port goes back to this-PC-only. Put phone access back if it was on."""
    if host.DESKTOP:
        return  # the desktop launcher already chose the address at start
    if not available() or (current() == NETWORK) == wanted():
        return
    if wanted() and not lock.pin_set():
        return  # never open up without a PIN
    if time.time() - float(db.get_setting("phone_last_apply", 0) or 0) < REAPPLY_GAP:
        return
    await asyncio.sleep(5)
    if busy.reasons():
        return  # never restart under a running job; Settings shows "hasn't taken effect yet"
    try:
        await apply()
    except Exception:  # noqa: BLE001 - best effort; Settings shows the state
        pass


@router.get("/api/phone")
def get_status() -> dict[str, Any]:
    return status()


class PhoneIn(BaseModel):
    on: bool


@router.put("/api/phone")
async def set_phone(body: PhoneIn) -> dict[str, Any]:
    if body.on and not lock.pin_set():
        raise HTTPException(400, "Set a PIN first (Settings → Privacy), so nobody else on your Wi-Fi can open Burrow.")
    if not available():
        raise HTTPException(400, "Phone access only works when Burrow runs in Docker Desktop with Start Burrow.bat.")
    if (current() == NETWORK) != body.on:
        busy.check(what="restart to change phone access")  # the change restarts Burrow
    db.set_setting("phone_access", body.on)
    if (current() == NETWORK) != body.on:
        try:
            await apply()
        except (OSError, RuntimeError) as e:
            raise HTTPException(500, f"Couldn't restart Burrow to change this: {e}") from e
        return {**status(), "restarting": True}
    return {**status(), "restarting": False}
