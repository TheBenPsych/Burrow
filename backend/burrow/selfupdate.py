"""Updating the desktop app (v0.33.8): Update now downloads the newest Burrow-Setup.exe from Burrow's GitHub
releases, closes Burrow, installs it quietly and opens Burrow again. Chats, models and settings are kept (they live
outside the program folder). The Docker version keeps its own updater (updater.py)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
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
    from . import signed
    sig = next((a for a in rel.get("assets") or [] if a.get("name") == signed.SIG_ASSET), None)
    return {"version": m.group(1), "name": ASSET, "url": asset["browser_download_url"], "size": int(asset.get("size") or 0),
            "sha256": str(asset.get("digest") or "").removeprefix("sha256:"),
            "sig_url": sig["browser_download_url"] if sig else ""}


async def signature_problem(rel: dict[str, Any], setup: Path) -> str:
    """"" when the downloaded installer carries a good signature from Burrow's release key (see signed.py)."""
    import asyncio

    from . import signed
    text = None
    if rel.get("sig_url"):
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as c:
                r = await c.get(rel["sig_url"])
            if r.status_code != 200:
                return "Couldn't read this update's signature from GitHub. Try again in a few minutes."
            text = r.text
        except httpx.HTTPError:
            return "Couldn't read this update's signature from GitHub. Try again in a few minutes."
    return await asyncio.to_thread(signed.check, setup, rel["version"], text)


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


def installer_script(pid: int, setup: Path, app: Path, log: Path | None = None, everyone: bool | None = None,
                     then_open: Path | None = None, marker: Path | None = None) -> str:
    """PowerShell that waits for this Burrow to close, installs the new version quietly and opens it again.
    If Burrow hasn't closed after a minute (something hung while closing), it is ended for sure first: otherwise the
    installer can't replace it and the new copy finds the old one still "open". Each step goes to `log`.

    v0.51.1: Ben saw "Burrow is already open" after every update. Now every Burrow.exe from the program folder is
    waited for (and ended after the minute) before installing, the installer is told not to restart anything itself,
    and Burrow is opened exactly once: only if no copy is running when the installer is done.

    v0.54.0: everyone=True installs for every Windows account (Program Files): Windows asks "Allow this app to make
    changes?" first. Saying No leaves the version you had. everyone=None keeps how Burrow is installed now.
    then_open: the Burrow.exe to open afterwards (the shared one, when sharing is switched on).

    v0.81.1: Ben opened Burrow himself while the quiet install was still running (it took two minutes and showed
    nothing), in the moment the page files were replaced, and got "missing some of its files". Now the installer
    shows its progress window (/SILENT, no questions), and `marker` (host.home()/updating) says an update is
    installing: a Burrow opened meanwhile says "updating, opens by itself" and doesn't start."""
    marker = marker if marker is not None else updating_marker()
    def q(p: object) -> str:
        return "'" + str(p).replace("'", "''") + "'"

    def say(text: str) -> str:
        return f"Add-Content -Path {q(log)} -Value ((Get-Date -Format s) + ' ' + {q(text)}); " if log else ""

    if everyone is None:  # v0.78.1: also when this is a stray "for me only" copy next to the one for everyone
        from . import sharing
        everyone = host.shared_home() is not None or sharing.shared_install() is not None
    flags = "/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS"
    flags += " /ALLUSERS" if everyone else " /CURRENTUSER"
    if log:
        flags += f' "/LOG={log.with_name("installer.log")}"'
    # every Burrow.exe from this program folder (helpers started by Burrow count too), never other programs
    folder = str(app.parent).rstrip("\\/") + "\\"
    mine = (f"(Get-Process -Name {q(app.stem)} -ErrorAction SilentlyContinue | "
            f"Where-Object {{ $_.Path -and $_.Path.StartsWith({q(folder)}, [StringComparison]::OrdinalIgnoreCase) }})")
    return (f"Set-Content -Path {q(marker)} -Value (Get-Date -Format s) -ErrorAction SilentlyContinue; "
            + say("waiting for Burrow to close")
            + f"Wait-Process -Id {pid} -Timeout 60 -ErrorAction SilentlyContinue; "
            + f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ "
            + say("Burrow did not close by itself, ending it")
            + f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }}; "
            + f"$end = (Get-Date).AddSeconds(20); while ({mine} -and (Get-Date) -lt $end) {{ Start-Sleep -Milliseconds 500 }}; "
            + f"if ({mine}) {{ " + say("other Burrow copies still running, ending them")
            + f"{mine} | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }}; "
            + "Start-Sleep -Seconds 1; " + say("installing")
            + (f"try {{ $p = Start-Process -FilePath {q(setup)} -ArgumentList {q(flags)} -Verb RunAs -Wait -PassThru }} "
               f"catch {{ $p = $null; " + say("Windows' permission question was answered No: nothing was installed") + "}; "
               if everyone else f"$p = Start-Process -FilePath {q(setup)} -ArgumentList {q(flags)} -Wait -PassThru; ")
            + (f"if ($p) {{ Add-Content -Path {q(log)} -Value ((Get-Date -Format s) + ' installer exit code ' + $p.ExitCode) }}; "
               if log else "")
            + "Start-Sleep -Seconds 1; "
            + f"Remove-Item -Path {q(marker)} -Force -ErrorAction SilentlyContinue; "
            + f"if ({mine}) {{ " + say("Burrow is already running again, not opening a second copy") + "} else { "
            + (f"if (Test-Path {q(then_open)}) {{ Start-Process -FilePath {q(then_open)} }} else {{ Start-Process -FilePath {q(app)} }}; "
               if then_open else f"Start-Process -FilePath {q(app)}; ")
            + say("opened Burrow") + "}")


UPDATING_FRESH = 15 * 60  # an update never takes this long: an older marker was left by a script that died


def updating_marker() -> Path:
    return host.home() / "updating"


def update_installing() -> bool:
    """v0.81.1: an update is being installed right now (see installer_script)."""
    try:
        return time.time() - updating_marker().stat().st_mtime < UPDATING_FRESH
    except OSError:
        return False


async def apply() -> dict[str, Any]:
    if not (host.WINDOWS and getattr(sys, "frozen", False)):
        raise RuntimeError("Only the installed desktop app can update itself this way. Get the newest installer from GitHub instead.")
    rel = await latest_release()
    if not rel:
        raise RuntimeError("Couldn't find the newest Burrow installer on GitHub. Try again in a few minutes.")
    if updater.parse_version(rel["version"]) < updater.parse_version(config.VERSION):
        raise RuntimeError(f"GitHub offers version {rel['version']}, which is older than the one you have "
                           f"({config.VERSION}). Burrow never goes back to an older version by itself.")
    from . import safeupdate, sharing
    others = sharing.others_open()
    if others:  # v0.54.0: one program for everyone: it can't be replaced while another account has it open
        raise RuntimeError(f"Burrow is open in another Windows account on this PC ({', '.join(others)}). Close it "
                           "there first (or sign that account out), then press Update now again.")
    safeupdate.safety_copy("update")  # v0.43.0: your chats, characters and settings, copied first
    job.update(state="working", step="Downloading the new version…", done_mb=0, total_mb=rel["size"] // 2 ** 20,
               error="")
    setup = host.home() / "updates" / f"Burrow-Setup-{rel['version']}.exe"
    try:
        await desktop.download(rel, setup, job)
    except Exception as e:
        job.update(state="error", error=str(e))
        raise RuntimeError(f"Couldn't download the new version: {e}") from e
    problem = await signature_problem(rel, setup)
    if problem:
        setup.unlink(missing_ok=True)
        job.update(state="error", error=problem)
        raise RuntimeError(problem)
    from . import sharing
    shared = host.shared_home() is not None or sharing.shared_install() is not None
    job.update(state="installing", step=("Windows asks to allow changes: click Yes. " if shared else "")
               + "Burrow closes, installs the new version and opens again by itself.")
    run_installer(setup)
    return {"ok": True, "desktop": True}


def run_installer(setup: Path, everyone: bool | None = None, then_open: Path | None = None) -> None:
    """Close Burrow, run the installer quietly (in the background), open Burrow again."""
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    flags = 0x08000000 | host.outside_job().get("creationflags", 0)  # no window; not closed together with Burrow
    subprocess.Popen([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command",
                      installer_script(os.getpid(), setup, Path(sys.executable), config.LOG_DIR / "desktop-update.log",
                                       everyone, then_open)], creationflags=flags, close_fds=True)
    (host.home() / "quit-now").write_text("1")  # the window closes; everything stops; then the installer runs


async def share_with_everyone() -> dict[str, Any]:
    """v0.54.0 Settings → Storage → Share Burrow with every Windows account: install the newest version for everyone
    (Program Files). The shared copy then moves this account's engines (and models) into the shared folder and
    removes the old "for me only" copy. Chats, projects, characters and settings stay where they are."""
    if not (host.WINDOWS and getattr(sys, "frozen", False)):
        raise RuntimeError("Only the installed desktop app on Windows can do this.")
    if host.shared_home() is not None:
        return {"ok": True, "already": True}
    rel = await latest_release()
    if not rel:
        raise RuntimeError("Couldn't find the newest Burrow installer on GitHub. Try again in a few minutes.")
    from . import safeupdate
    safeupdate.safety_copy("switch to one Burrow for everyone")
    job.update(state="working", step="Downloading Burrow…", done_mb=0, total_mb=rel["size"] // 2 ** 20, error="")
    setup = host.home() / "updates" / f"Burrow-Setup-{rel['version']}.exe"
    try:
        await desktop.download(rel, setup, job)
    except Exception as e:
        job.update(state="error", error=str(e))
        raise RuntimeError(f"Couldn't download Burrow: {e}") from e
    problem = await signature_problem(rel, setup)
    if problem:
        setup.unlink(missing_ok=True)
        job.update(state="error", error=problem)
        raise RuntimeError(problem)
    pf = Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files")
    job.update(state="installing", step="Windows asks to allow changes: click Yes. Burrow closes and opens again.")
    run_installer(setup, everyone=True, then_open=pf / "Burrow" / "Burrow.exe")
    return {"ok": True, "desktop": True}
