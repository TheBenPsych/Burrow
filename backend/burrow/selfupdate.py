"""Updating the desktop app (v0.33.8): Update now downloads the newest Burrow-Setup.exe from Burrow's GitHub
releases, closes Burrow, installs it quietly and opens Burrow again. Chats, models and settings are kept (they live
outside the program folder). The Docker version keeps its own updater (updater.py)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

from . import config, desktop, host, updater

ASSET = "Burrow-Setup.exe"
TAG = re.compile(r"^desktop-v(\d+(?:\.\d+)*)$")
job: dict[str, Any] = {"state": "idle", "step": "", "done_mb": 0, "total_mb": 0, "error": ""}


async def latest_release() -> dict[str, Any] | None:
    """{version, url, size, sha256} of the newest desktop installer, or None."""
    headers = {"Accept": "application/vnd.github+json"}
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as c:
        r = await c.get(f"{desktop.GITHUB_API}/repos/{updater.REPO}/releases/latest", headers=headers)
    if r.status_code != 200:
        return None
    rel = r.json()
    m = TAG.match(str(rel.get("tag_name") or ""))
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == ASSET), None)
    if not m or not asset:
        return None
    return {"version": m.group(1), "name": ASSET, "url": asset["browser_download_url"], "size": int(asset.get("size") or 0),
            "sha256": str(asset.get("digest") or "").removeprefix("sha256:")}


def _desktop_notes(notes: list[dict[str, str]]) -> list[dict[str, str]]:
    """Drop the Docker version's "This update takes about N minutes" line: it isn't true for the installer."""
    out = []
    for n in notes:
        text = re.sub(r"^This update takes[^\n]*(\n(?!\n)[^\n]*)*\n*", "", n["notes"]).strip()
        out.append({**n, "notes": text})
    return out


async def check() -> dict[str, Any]:
    """Like the Docker check, but "latest" is the newest published installer (it appears a few minutes after the
    code, once it has been built and tested on Windows)."""
    result = await updater.check()
    rel = None
    try:
        rel = await latest_release()
    except httpx.HTTPError:
        pass
    result["desktop"] = True
    result["minutes"] = [1, 2]
    if rel:
        result["latest"] = rel["version"]
        result["available"] = updater.parse_version(rel["version"]) > updater.parse_version(config.VERSION)
        result["notes"] = _desktop_notes([n for n in result.get("notes", [])
                                          if updater.parse_version(n["version"]) <= updater.parse_version(rel["version"])])
        result["can_update"] = host.WINDOWS and bool(getattr(sys, "frozen", False))
    else:
        result["available"] = False
        result["can_update"] = False
    return result


def installer_script(pid: int, setup: Path, app: Path) -> str:
    """PowerShell that waits for this Burrow to close, installs the new version quietly and opens it again."""
    q = lambda p: "'" + str(p).replace("'", "''") + "'"  # noqa: E731
    return (f"Wait-Process -Id {pid} -ErrorAction SilentlyContinue; Start-Sleep -Seconds 1; "
            f"Start-Process -FilePath {q(setup)} -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait; "
            f"Start-Process -FilePath {q(app)}")


async def apply() -> dict[str, Any]:
    if not (host.WINDOWS and getattr(sys, "frozen", False)):
        raise RuntimeError("Only the installed desktop app can update itself this way. Get the newest installer from GitHub instead.")
    rel = await latest_release()
    if not rel:
        raise RuntimeError("Couldn't find the newest Burrow installer on GitHub. Try again in a few minutes.")
    job.update(state="working", step="Downloading the new version…", done_mb=0, total_mb=rel["size"] // 2 ** 20,
               error="")
    setup = host.home() / "updates" / f"Burrow-Setup-{rel['version']}.exe"
    try:
        await desktop.download(rel, setup, job)
    except Exception as e:
        job.update(state="error", error=str(e))
        raise RuntimeError(f"Couldn't download the new version: {e}") from e
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    flags = 0x08000000 | host.outside_job().get("creationflags", 0)  # no window; not closed together with Burrow
    subprocess.Popen([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command",
                      installer_script(os.getpid(), setup, Path(sys.executable))], creationflags=flags, close_fds=True)
    job.update(state="installing", step="Burrow closes, installs the new version and opens again by itself.")
    (host.home() / "quit-now").write_text("1")  # the window closes; everything stops; then the installer runs
    return {"ok": True, "desktop": True}
