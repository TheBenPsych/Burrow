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
        from . import safeupdate
        if result["available"] and rel["version"] == safeupdate.skipped_version():
            # v0.43.0: this version failed its self-test here and Burrow went back: wait for a newer one
            result["available"] = False
            result["skipped_bad"] = rel["version"]
    else:
        result["available"] = False
        result["can_update"] = False
    return result


def installer_script(pid: int, setup: Path, app: Path, log: Path | None = None) -> str:
    """PowerShell that waits for this Burrow to close, installs the new version quietly and opens it again.
    If Burrow hasn't closed after a minute (something hung while closing), it is ended for sure first: otherwise the
    installer can't replace it and the new copy finds the old one still "open". Each step goes to `log`.

    v0.51.1: Ben saw "Burrow is already open" after every update. Now every Burrow.exe from the program folder is
    waited for (and ended after the minute) before installing, the installer is told not to restart anything itself,
    and Burrow is opened exactly once: only if no copy is running when the installer is done."""
    def q(p: object) -> str:
        return "'" + str(p).replace("'", "''") + "'"

    def say(text: str) -> str:
        return f"Add-Content -Path {q(log)} -Value ((Get-Date -Format s) + ' ' + {q(text)}); " if log else ""

    flags = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS"
    if log:
        flags += f' "/LOG={log.with_name("installer.log")}"'
    # every Burrow.exe from this program folder (helpers started by Burrow count too), never other programs
    folder = str(app.parent).rstrip("\\/") + "\\"
    mine = (f"(Get-Process -Name {q(app.stem)} -ErrorAction SilentlyContinue | "
            f"Where-Object {{ $_.Path -and $_.Path.StartsWith({q(folder)}, [StringComparison]::OrdinalIgnoreCase) }})")
    return (say("waiting for Burrow to close")
            + f"Wait-Process -Id {pid} -Timeout 60 -ErrorAction SilentlyContinue; "
            + f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ "
            + say("Burrow did not close by itself, ending it")
            + f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }}; "
            + f"$end = (Get-Date).AddSeconds(20); while ({mine} -and (Get-Date) -lt $end) {{ Start-Sleep -Milliseconds 500 }}; "
            + f"if ({mine}) {{ " + say("other Burrow copies still running, ending them")
            + f"{mine} | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }}; "
            + "Start-Sleep -Seconds 1; " + say("installing")
            + f"$p = Start-Process -FilePath {q(setup)} -ArgumentList {q(flags)} -Wait -PassThru; "
            + (f"Add-Content -Path {q(log)} -Value ((Get-Date -Format s) + ' installer exit code ' + $p.ExitCode); "
               if log else "")
            + "Start-Sleep -Seconds 1; "
            + f"if ({mine}) {{ " + say("Burrow is already running again, not opening a second copy") + "} else { "
            + f"Start-Process -FilePath {q(app)}; " + say("opened Burrow") + "}")


async def apply() -> dict[str, Any]:
    if not (host.WINDOWS and getattr(sys, "frozen", False)):
        raise RuntimeError("Only the installed desktop app can update itself this way. Get the newest installer from GitHub instead.")
    rel = await latest_release()
    if not rel:
        raise RuntimeError("Couldn't find the newest Burrow installer on GitHub. Try again in a few minutes.")
    from . import safeupdate
    safeupdate.safety_copy("update")  # v0.43.0: your chats, characters and settings, copied first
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
                      installer_script(os.getpid(), setup, Path(sys.executable),
                                       config.LOG_DIR / "desktop-update.log")], creationflags=flags, close_fds=True)
    job.update(state="installing", step="Burrow closes, installs the new version and opens again by itself.")
    (host.home() / "quit-now").write_text("1")  # the window closes; everything stops; then the installer runs
    return {"ok": True, "desktop": True}
