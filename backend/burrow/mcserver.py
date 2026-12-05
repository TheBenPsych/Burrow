"""v0.71.0 Minecraft server in one click.

Burrow downloads the official server (vanilla from Mojang, or Fabric), gets the right Java, writes the settings and
starts it without a window. You can send commands, read the log, stop it, and drop in mods, data packs and the
modpacks Burrow makes. Your friends join on your network address (LAN) or, with port forwarding, from outside.

Only one server runs at a time, and Burrow checks free memory before starting so the PC never runs out. The
Minecraft EULA (https://aka.ms/MinecraftEULA) must be accepted by you, in the app, before the first start.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import shutil
import socket
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from . import config, host

router = APIRouter()
SERVERS = config.DATA_DIR / "mc-servers"
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
FABRIC = "https://meta.fabricmc.net/v2"
HEADERS = {"User-Agent": "Burrow/1.0 (local app)"}
NAME_RE = r"^[A-Za-z0-9 _-]{1,40}$"


def _online() -> None:
    from . import modes
    if not modes.online_allowed():
        raise HTTPException(403, "Going online is off (Settings → Privacy). Turn it on to download a server.")


def _dir(sid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{10}", sid):
        raise HTTPException(404, "No such server.")
    d = SERVERS / sid
    if not (d / "burrow-server.json").exists():
        raise HTTPException(404, "No such server.")
    return d


def _meta(sid: str) -> dict[str, Any]:
    return json.loads((_dir(sid) / "burrow-server.json").read_text("utf-8"))


def _save(sid: str, m: dict[str, Any]) -> None:
    (SERVERS / sid / "burrow-server.json").write_text(json.dumps(m, indent=2), "utf-8")


def read_props(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def write_props(d: Path, changes: dict[str, str]) -> None:
    p = d / "server.properties"
    lines = p.read_text("utf-8").splitlines() if p.exists() else []
    left = dict(changes)
    for i, line in enumerate(lines):
        if "=" in line and not line.lstrip().startswith("#"):
            k = line.split("=", 1)[0].strip()
            if k in left:
                lines[i] = f"{k}={left.pop(k)}"
    lines += [f"{k}={v}" for k, v in left.items()]
    p.write_text("\n".join(lines) + "\n", "utf-8")


def lan_address() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the network card
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def ram_plan(want_mb: int) -> tuple[int, str]:
    """How much memory the server may use: what was asked, but never so much that the PC runs short."""
    from .warm import ram
    r = ram()
    if not r["total_mb"]:
        return want_mb, ""
    avail = r["available_mb"]
    room = avail - 3072  # leave 3 GB for Windows and Burrow
    if room < 1024:
        raise HTTPException(409, f"Only {avail // 1024} GB of memory is free. Close a chat model or other apps first.")
    if want_mb > room:
        return max(1024, room // 512 * 512), f"Lowered to {room // 512 * 512 // 1024} GB so the PC doesn't run short."
    return want_mb, ""


# ---------------------------------------------------------------------------------------------- versions and making

@router.get("/api/mc/server/versions")
async def api_versions(snapshots: bool = False) -> dict[str, Any]:
    _online()
    async with httpx.AsyncClient(timeout=20, headers=HEADERS) as c:
        r = await c.get(MANIFEST)
    if r.status_code != 200:
        raise HTTPException(502, "Mojang's version list didn't load. Try again in a minute.")
    data = r.json()
    vs = [v["id"] for v in data["versions"] if v["type"] == "release" or (snapshots and v["type"] == "snapshot")]
    return {"latest": data["latest"]["release"], "versions": vs[:60]}


class ServerIn(BaseModel):
    name: str = Field("My server", pattern=NAME_RE)
    version: str = Field(..., pattern=r"^[0-9a-z.\-]{2,30}$")
    kind: str = Field("vanilla", pattern=r"^(vanilla|fabric)$")
    ram_mb: int = Field(4096, ge=1024, le=16384)
    eula: bool = False
    motd: str = Field("A Burrow server", max_length=60)
    gamemode: str = Field("survival", pattern=r"^(survival|creative|adventure)$")
    difficulty: str = Field("normal", pattern=r"^(peaceful|easy|normal|hard)$")
    max_players: int = Field(8, ge=1, le=100)
    seed: str = Field("", max_length=40)
    online_mode: bool = True  # players need a real Minecraft account
    whitelist: list[str] = Field([], max_length=50)
    port: int = Field(25565, ge=1024, le=65535)
    network: bool = False  # friends on the home network may join (only after Ben's OK in the app)


async def _jar_url(c: httpx.AsyncClient, body: ServerIn) -> tuple[str, str]:
    if body.kind == "fabric":
        lr = await c.get(f"{FABRIC}/versions/loader/{body.version}")
        ir = await c.get(f"{FABRIC}/versions/installer")
        if lr.status_code != 200 or not lr.json():
            raise HTTPException(400, f"Fabric doesn't support Minecraft {body.version} yet.")
        loader = next((x["loader"]["version"] for x in lr.json() if x["loader"].get("stable")), lr.json()[0]["loader"]["version"])
        inst = next((x["version"] for x in ir.json() if x.get("stable")), ir.json()[0]["version"])
        return f"{FABRIC}/versions/loader/{body.version}/{loader}/{inst}/server/jar", ""
    r = await c.get(MANIFEST)
    v = next((x for x in r.json()["versions"] if x["id"] == body.version), None)
    if not v:
        raise HTTPException(400, "Mojang doesn't have that version.")
    vr = await c.get(v["url"])
    srv = (vr.json().get("downloads") or {}).get("server")
    if not srv:
        raise HTTPException(400, "That version has no server download.")
    return srv["url"], srv.get("sha1", "")


MAKING: dict[str, dict[str, Any]] = {}


@router.post("/api/mc/server")
async def api_make(body: ServerIn) -> dict[str, Any]:
    if not body.eula:
        raise HTTPException(400, "Read and accept the Minecraft EULA first (the link is next to the tick box).")
    _online()
    sid = uuid.uuid4().hex[:10]
    d = SERVERS / sid
    d.mkdir(parents=True)
    m = {"id": sid, "name": body.name, "version": body.version, "kind": body.kind, "ram_mb": body.ram_mb,
         "port": body.port, "made": time.time(), "state": "getting"}
    _save(sid, m)
    (d / "eula.txt").write_text(f"# Accepted in Burrow on {time.strftime('%Y-%m-%d')} (https://aka.ms/MinecraftEULA)\neula=true\n", "utf-8")
    write_props(d, {"motd": body.motd, "gamemode": body.gamemode, "difficulty": body.difficulty,
                    "max-players": str(body.max_players), "level-seed": body.seed, "online-mode": str(body.online_mode).lower(),
                    "white-list": str(bool(body.whitelist)).lower(), "enforce-whitelist": str(bool(body.whitelist)).lower(),
                    "server-port": str(body.port), "enable-command-block": "true",
                    "server-ip": "" if body.network else "127.0.0.1"})
    if body.whitelist:
        (d / "burrow-whitelist.txt").write_text("\n".join(body.whitelist), "utf-8")
    MAKING[sid] = {"status": "Starting the download…"}
    asyncio.create_task(_fetch(sid, body))
    return m


async def _fetch(sid: str, body: ServerIn) -> None:
    from . import desktop, mctest
    d = SERVERS / sid
    run = MAKING[sid]
    m = json.loads((d / "burrow-server.json").read_text("utf-8"))
    try:
        async with httpx.AsyncClient(timeout=30, headers=HEADERS, follow_redirects=True) as c:
            url, _sha1 = await _jar_url(c, body)
        run["status"] = "Downloading the server…"
        await desktop.download({"url": url, "size": 0, "sha256": "", "name": "server"}, d / "server.jar", {})
        await mctest.get_java(mctest.java_needed(body.version), run)
        if body.kind == "fabric":
            (d / "mods").mkdir(exist_ok=True)
        m["state"] = "ready"
    except Exception as e:  # noqa: BLE001
        m["state"] = "error"
        m["error"] = str(e)[:300]
    _save(sid, m)
    MAKING.pop(sid, None)


@router.get("/api/mc/servers")
def api_list() -> list[dict[str, Any]]:
    out = []
    if SERVERS.exists():
        for p in SERVERS.glob("*/burrow-server.json"):
            try:
                m = json.loads(p.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            out.append(m | _live(m["id"]))
    return sorted(out, key=lambda m: -m.get("made", 0))


# ---------------------------------------------------------------------------------------------- running

class Running:
    def __init__(self) -> None:
        self.sid: str | None = None
        self.proc: asyncio.subprocess.Process | None = None
        self.log: list[str] = []
        self.players: set[str] = set()
        self.ready = False
        self.note = ""


RUN = Running()


def _live(sid: str) -> dict[str, Any]:
    if sid in MAKING:
        return {"live": "getting", "status": MAKING[sid]["status"]}
    if RUN.sid == sid and RUN.proc and RUN.proc.returncode is None:
        return {"live": "running" if RUN.ready else "starting", "players": sorted(RUN.players), "note": RUN.note}
    return {"live": "stopped"}


async def _reader(proc: asyncio.subprocess.Process, sid: str) -> None:
    assert proc.stdout
    joined = re.compile(r"\]: (\w{3,16}) joined the game")
    left = re.compile(r"\]: (\w{3,16}) left the game")
    with open(SERVERS / sid / "burrow-console.log", "a", encoding="utf-8", errors="replace") as f:
        async for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            RUN.log.append(line)
            del RUN.log[:-800]
            f.write(line + "\n")
            if "Done (" in line and 'For help, type "help"' in line:
                RUN.ready = True
                wl = SERVERS / sid / "burrow-whitelist.txt"
                if wl.exists():
                    for n in wl.read_text("utf-8").split():
                        await send(f"whitelist add {n}")
                    wl.unlink()
            if (mj := joined.search(line)):
                RUN.players.add(mj.group(1))
            if (ml := left.search(line)):
                RUN.players.discard(ml.group(1))


async def send(cmd: str) -> None:
    if not RUN.proc or RUN.proc.returncode is not None or not RUN.proc.stdin:
        raise HTTPException(409, "The server isn't running.")
    RUN.proc.stdin.write((cmd.strip().lstrip("/") + "\n").encode())
    await RUN.proc.stdin.drain()


@router.post("/api/mc/server/{sid}/start")
async def api_start(sid: str) -> dict[str, Any]:
    from . import mctest
    m = _meta(sid)
    if m.get("state") != "ready":
        raise HTTPException(409, "This server isn't downloaded yet.")
    if RUN.proc and RUN.proc.returncode is None:
        raise HTTPException(409, "Another server is running. Stop it first.")
    java = mctest.find_java(mctest.java_needed(m["version"]))
    if not java:
        raise HTTPException(409, "Java is missing. Delete and make the server again.")
    ram, note = ram_plan(int(m["ram_mb"]))
    port = int(read_props((_dir(sid) / "server.properties").read_text("utf-8")).get("server-port", "25565"))
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            raise HTTPException(409, f"Port {port} is already used by another program (maybe another Minecraft server).")
    RUN.sid, RUN.log, RUN.players, RUN.ready, RUN.note = sid, [], set(), False, note
    RUN.proc = await asyncio.create_subprocess_exec(
        str(java), f"-Xmx{ram}M", f"-Xms{min(ram, 1024)}M", "-jar", "server.jar", "nogui", cwd=str(_dir(sid)),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        **host.spawn_kwargs())
    asyncio.create_task(_reader(RUN.proc, sid))
    return {"ok": True, "ram_mb": ram, "note": note, "address": (lan_address() if is_open(_dir(sid)) else "localhost") + (f":{port}" if port != 25565 else "")}


@router.post("/api/mc/server/{sid}/stop")
async def api_stop(sid: str) -> dict[str, Any]:
    if RUN.sid != sid or not RUN.proc or RUN.proc.returncode is not None:
        return {"ok": True}
    try:
        await send("stop")  # saves the world first
        await asyncio.wait_for(RUN.proc.wait(), 60)
    except (asyncio.TimeoutError, HTTPException):
        await host.stop_tree(RUN.proc, 5)
    return {"ok": True}


async def stop_all() -> None:
    """Burrow is closing: save and stop the server."""
    if RUN.sid and RUN.proc and RUN.proc.returncode is None:
        await api_stop(RUN.sid)


class CmdIn(BaseModel):
    command: str = Field(..., min_length=1, max_length=400)


@router.post("/api/mc/server/{sid}/command")
async def api_command(sid: str, body: CmdIn) -> dict[str, Any]:
    if RUN.sid != sid:
        raise HTTPException(409, "That server isn't running.")
    await send(body.command)
    return {"ok": True}


@router.get("/api/mc/server/{sid}/log")
def api_log(sid: str, since: int = 0) -> dict[str, Any]:
    _dir(sid)
    if RUN.sid != sid:
        p = SERVERS / sid / "burrow-console.log"
        lines = p.read_text("utf-8", "replace").splitlines()[-300:] if p.exists() else []
        return {"lines": lines, "next": 0} | _live(sid)
    return {"lines": RUN.log[since:] if since <= len(RUN.log) else RUN.log[-300:], "next": len(RUN.log)} | _live(sid)


@router.get("/api/mc/server/{sid}/settings")
def api_settings(sid: str) -> dict[str, Any]:
    d = _dir(sid)
    props = read_props((d / "server.properties").read_text("utf-8")) if (d / "server.properties").exists() else {}
    return {"meta": _meta(sid), "properties": props, "address": lan_address() if is_open(d) else "127.0.0.1", "open": is_open(d),
            "mods": sorted(p.name for p in (d / "mods").glob("*.jar")) if (d / "mods").exists() else [],
            "datapacks": sorted(p.name for p in (d / "world" / "datapacks").glob("*")) if (d / "world" / "datapacks").exists() else []}


class NetIn(BaseModel):
    open: bool
    confirmed: bool = False


@router.post("/api/mc/server/{sid}/network")
def api_network(sid: str, body: NetIn) -> dict[str, Any]:
    """Only this PC can join until you say so: opening lets others on your home network join (restart to apply)."""
    d = _dir(sid)
    if body.open and not body.confirmed:
        raise HTTPException(400, "Confirm first: other devices on your network will be able to join.")
    write_props(d, {"server-ip": "" if body.open else "127.0.0.1"})
    return {"open": body.open, "restart": RUN.sid == sid}


def is_open(d: Path) -> bool:
    p = d / "server.properties"
    return p.exists() and read_props(p.read_text("utf-8")).get("server-ip", "") != "127.0.0.1"


EDITABLE = {"motd", "gamemode", "difficulty", "max-players", "pvp", "white-list", "enforce-whitelist", "online-mode",
            "spawn-protection", "view-distance", "simulation-distance", "allow-flight", "spawn-monsters", "hardcore",
            "server-port", "enable-command-block"}


@router.put("/api/mc/server/{sid}/settings")
def api_set(sid: str, body: dict[str, Any]) -> dict[str, Any]:
    d = _dir(sid)
    changes = {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in (body.get("properties") or {}).items()
               if k in EDITABLE and re.fullmatch(r"[^\r\n=]{0,80}", str(v))}
    write_props(d, changes)
    m = _meta(sid)
    if "ram_mb" in body:
        m["ram_mb"] = max(1024, min(16384, int(body["ram_mb"])))
    if body.get("name") and re.fullmatch(NAME_RE, str(body["name"])):
        m["name"] = str(body["name"])
    _save(sid, m)
    return api_settings(sid) | {"restart": RUN.sid == sid}


@router.post("/api/mc/server/{sid}/add")
async def api_add(sid: str, request: Request, name: str) -> dict[str, Any]:
    """Drop in a mod (.jar), a data pack (.zip with pack.mcmeta) or a Burrow modpack (.mrpack: its mods are downloaded)."""
    d = _dir(sid)
    if RUN.sid == sid and RUN.proc and RUN.proc.returncode is None:
        raise HTTPException(409, "Stop the server first.")
    data = await request.body()
    if len(data) > 300 * 2**20:
        raise HTTPException(413, "That file is too big.")
    safe = re.sub(r"[^A-Za-z0-9 _.+-]", "_", Path(name).name)[:120]
    low = safe.lower()
    if low.endswith(".jar"):
        (d / "mods").mkdir(exist_ok=True)
        (d / "mods" / safe).write_bytes(data)
        return {"added": [safe], "where": "mods"}
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HTTPException(400, "Add a .jar mod, a data pack .zip or a .mrpack modpack.") from None
    if low.endswith(".mrpack") or "modrinth.index.json" in z.namelist():
        _online()
        idx = json.loads(z.read("modrinth.index.json"))
        added = []
        (d / "mods").mkdir(exist_ok=True)
        async with httpx.AsyncClient(timeout=60, headers=HEADERS, follow_redirects=True) as c:
            for f in idx.get("files", []):
                if (f.get("env") or {}).get("server") == "unsupported":
                    continue
                path = Path(f["path"])
                if path.parts[0] != "mods" or ".." in path.parts:
                    continue
                url = f["downloads"][0]
                if not url.startswith(("https://cdn.modrinth.com/", "https://github.com/", "https://edge.forgecdn.net/")):
                    continue
                r = await c.get(url)
                import hashlib
                if r.status_code == 200 and hashlib.sha1(r.content).hexdigest() == f["hashes"]["sha1"]:
                    (d / "mods" / path.name).write_bytes(r.content)
                    added.append(path.name)
        return {"added": added, "where": "mods", "note": "Client-only mods were skipped."}
    if "pack.mcmeta" in z.namelist():
        (d / "world" / "datapacks").mkdir(parents=True, exist_ok=True)
        (d / "world" / "datapacks" / safe).write_bytes(data)
        return {"added": [safe], "where": "datapacks"}
    raise HTTPException(400, "That ZIP isn't a data pack or a modpack.")


@router.delete("/api/mc/server/{sid}")
async def api_delete(sid: str) -> dict[str, Any]:
    d = _dir(sid)
    if RUN.sid == sid:
        await api_stop(sid)
        RUN.sid = None
    await asyncio.to_thread(shutil.rmtree, d, True)
    return {"ok": True}


@router.get("/api/mc/server/{sid}/backup")
async def api_backup(sid: str) -> Any:
    from fastapi.responses import FileResponse
    d = _dir(sid)
    if RUN.sid == sid and RUN.proc and RUN.proc.returncode is None:
        await send("save-all flush")
        await asyncio.sleep(2)
    out = config.DATA_DIR / ".tmp" / f"{sid}-world"
    out.parent.mkdir(parents=True, exist_ok=True)
    path = await asyncio.to_thread(shutil.make_archive, str(out), "zip", str(d), "world")
    return FileResponse(path, filename=f"{_meta(sid)['name']} world.zip")
