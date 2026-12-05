"""v0.73.0 Apps, bots and websites.

Three new starters on the Code page, and the last step for each:
- Windows app: the app's screen is a web page (HTML, CSS, JavaScript) shown in its own window by pywebview. Burrow
  builds the .exe with PyInstaller when Python is on the PC, or gives the one-click build.bat.
- Firefox add-on: a Manifest V3 add-on. Burrow checks it and packs the .xpi; loading it for testing and sending it to
  Mozilla for signing stay with you.
- Discord bot: a discord.py bot. Burrow runs it in the locked sandbox (internet on, nothing else on your PC reachable)
  until you stop it. The bot's token is kept in Burrow's settings, never in the project or in backups.
- Publish a website: a Code project's web page to GitHub Pages, only after you confirm it goes public. Or a ZIP for
  Netlify Drop.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db, host

router = APIRouter()

# ---------------------------------------------------------------------------------------------- starters

WINDOWS_APP = {
    "index.html": """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>{name}</title>
  <style>
    body {{ font-family: "Segoe UI", sans-serif; margin: 0; padding: 24px; background: #1e1f24; color: #eee; }}
    button {{ font: inherit; padding: 8px 16px; border-radius: 8px; border: 0; background: #e8a33d; color: #222; cursor: pointer; }}
  </style>
</head>
<body>
  <h1>{name}</h1>
  <p>Your app's screen. Ask the coding helper to build what it should do.</p>
  <button id="hello">Say hello from Python</button>
  <p id="out"></p>
  <script>
    // window.pywebview.api calls the Python functions in app.py (class Api)
    document.getElementById("hello").onclick = async () => {{
      const msg = window.pywebview ? await window.pywebview.api.hello("you") : "Open it with app.py to talk to Python.";
      document.getElementById("out").textContent = msg;
    }};
  </script>
</body>
</html>
""",
    "app.py": '''"""{name}: a Windows app. The window shows index.html; the Api class is what the page can call."""
import os
import sys

import webview


class Api:
    def hello(self, who):
        return f"Hello, {{who}}! This came from Python."


def here(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


if __name__ == "__main__":
    webview.create_window("{name}", here("index.html"), js_api=Api(), width=1000, height=700)
    webview.start()
''',
    "requirements.txt": "pywebview>=5.0\npyinstaller>=6.0\n",
    "build.bat": """@echo off
rem Builds dist\\{exe}.exe. Needs Python from python.org (tick "Add python.exe to PATH" when installing).
py -m pip install -r requirements.txt || python -m pip install -r requirements.txt
py -m PyInstaller --noconfirm --onefile --windowed --name "{exe}" --add-data "index.html;." app.py || python -m PyInstaller --noconfirm --onefile --windowed --name "{exe}" --add-data "index.html;." app.py
echo.
echo Done: the app is dist\\{exe}.exe
pause
""",
    "README.md": "# {name}\n\nA Windows app: `index.html` is the screen, `app.py` opens it in a window.\n\n"
                 "- Try it: `py app.py`\n- Make the .exe: double-click `build.bat` (or Build .exe in Burrow).\n",
}

FIREFOX = {
    "manifest.json": """{{
  "manifest_version": 3,
  "name": "{name}",
  "version": "1.0",
  "description": "Made with Burrow.",
  "icons": {{ "48": "icons/icon-48.png", "96": "icons/icon-96.png" }},
  "action": {{ "default_popup": "popup.html", "default_icon": {{ "48": "icons/icon-48.png" }} }},
  "background": {{ "scripts": ["background.js"] }},
  "permissions": ["storage"],
  "browser_specific_settings": {{ "gecko": {{ "id": "{gecko_id}", "strict_min_version": "121.0" }} }}
}}
""",
    "popup.html": """<!doctype html>
<html><head><meta charset="utf-8"><style>body {{ font-family: sans-serif; width: 260px; padding: 10px; }}</style></head>
<body><h3>{name}</h3><p id="count">…</p><button id="add">Count +1</button><script src="popup.js"></script></body></html>
""",
    "popup.js": """const show = async () => {{
  const {{ n = 0 }} = await browser.storage.local.get("n");
  document.getElementById("count").textContent = `Clicked ${{n}} times`;
}};
document.getElementById("add").onclick = async () => {{
  const {{ n = 0 }} = await browser.storage.local.get("n");
  await browser.storage.local.set({{ n: n + 1 }});
  show();
}};
show();
""",
    "background.js": "// Runs in the background. browser.runtime.onInstalled fires once when the add-on is added.\n"
                     "browser.runtime.onInstalled.addListener(() => console.log(\"{name} installed\"));\n",
    "README.md": "# {name}\n\nA Firefox add-on (Manifest V3).\n\n- Try it: Firefox → `about:debugging` → This Firefox → Load Temporary "
                 "Add-on → pick `manifest.json`.\n- Pack it: Make .xpi in Burrow.\n- To keep it installed, send the .xpi to "
                 "addons.mozilla.org for signing (you can choose 'On your own' so it isn't listed).\n",
}

DISCORD = {
    "bot.py": '''"""{name}: a Discord bot. Burrow passes the token in DISCORD_TOKEN; never write it in this file."""
import os

import discord
from discord import app_commands

intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)


@tree.command(name="hello", description="Say hello")
async def hello(interaction: discord.Interaction):
    await interaction.response.send_message(f"Hello, {{interaction.user.display_name}}!")


@tree.command(name="roll", description="Roll a dice")
@app_commands.describe(sides="How many sides")
async def roll(interaction: discord.Interaction, sides: int = 6):
    import random
    await interaction.response.send_message(f"🎲 {{random.randint(1, max(2, sides))}}")


@client.event
async def on_ready():
    await tree.sync()
    print(f"Online as {{client.user}}. Slash commands are ready (they can take a minute to show up).", flush=True)


client.run(os.environ["DISCORD_TOKEN"])
''',
    "requirements.txt": "discord.py>=2.4\n",
    "README.md": "# {name}\n\nA Discord bot with slash commands (/hello, /roll). Ask the coding helper for more.\n\n"
                 "Burrow runs it with Run bot on the Apps page, in the locked sandbox.\n",
}

TEMPLATES = {"windows": WINDOWS_APP, "firefox": FIREFOX, "discord": DISCORD}
STARTERS = {
    "windows": {"label": "Windows app", "about": "A real Windows app: a web page as its screen, Python behind it, built into an .exe."},
    "firefox": {"label": "Firefox add-on", "about": "A Firefox add-on with a toolbar button and popup, packed as an .xpi."},
    "discord": {"label": "Discord bot", "about": "A Discord bot with slash commands. Burrow runs it in the locked sandbox."},
}


def _icon(size: int, name: str) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, size - 1, size - 1), size // 5, fill=(232, 163, 61, 255))
    letter = (name.strip()[:1] or "B").upper()
    try:
        from PIL import ImageFont
        f = ImageFont.truetype("DejaVuSans-Bold.ttf", int(size * 0.6))
    except OSError:
        from PIL import ImageFont
        f = ImageFont.load_default()
    d.text((size / 2, size / 2), letter, fill=(34, 34, 34, 255), font=f, anchor="mm")
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def write_starter(root: Path, starter: str, name: str) -> None:
    """Called by the Code page when a project starts from one of these."""
    clean = re.sub(r'["\\\r\n{}]', "", name).strip()[:60] or "My app"
    exe = re.sub(r"[^A-Za-z0-9_-]", "", clean.replace(" ", "")) or "MyApp"
    gecko = f"{re.sub(r'[^a-z0-9-]', '', clean.lower().replace(' ', '-'))[:30] or 'addon'}@burrow.local"
    for rel, text in TEMPLATES[starter].items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text.format(name=clean, exe=exe, gecko_id=gecko), "utf-8", newline="\r\n" if rel.endswith(".bat") else "\n")
    if starter == "firefox":
        (root / "icons").mkdir(exist_ok=True)
        for s in (48, 96):
            (root / "icons" / f"icon-{s}.png").write_bytes(_icon(s, clean))


def _root(pid: str) -> Path:
    from . import coder
    coder.get_project(pid)
    return coder.project_root(pid)


def _files(root: Path) -> list[Path]:
    skip = {".git", "node_modules", "dist", "build", "__pycache__", ".venv"}
    return sorted(p for p in root.rglob("*") if p.is_file() and not any(part in skip or part.startswith(".") for part in p.relative_to(root).parts))


# ---------------------------------------------------------------------------------------------- Firefox add-on

def check_addon(root: Path) -> list[str]:
    """Problems that would stop Firefox loading the add-on."""
    mf = root / "manifest.json"
    if not mf.exists():
        return ["There's no manifest.json at the top of the project."]
    try:
        m = json.loads(mf.read_text("utf-8"))
    except ValueError as e:
        return [f"manifest.json isn't valid JSON: {e}"]
    out = []
    for k in ("manifest_version", "name", "version"):
        if k not in m:
            out.append(f"manifest.json needs \"{k}\".")
    if m.get("manifest_version") == 3 and not (m.get("browser_specific_settings") or {}).get("gecko", {}).get("id"):
        out.append("Manifest V3 add-ons need browser_specific_settings.gecko.id for Firefox.")
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(m.get("version", ""))):
        out.append("The version must be numbers with dots, like 1.0 or 1.2.3.")
    def refs(x: Any) -> list[str]:
        if isinstance(x, dict):
            return [r for v in x.values() for r in refs(v)]
        if isinstance(x, list):
            return [r for v in x for r in refs(v)]
        return [x] if isinstance(x, str) and re.search(r"\.(png|svg|html|js|css|json)$", x) and "://" not in x else []
    for ref in refs({k: v for k, v in m.items() if k not in ("browser_specific_settings", "web_accessible_resources")}):
        if not (root / ref.lstrip("/")).exists():
            out.append(f"manifest.json points to {ref}, which isn't in the project.")
    return out


@router.get("/api/apps/{pid}/xpi")
def api_xpi(pid: str) -> Response:
    root = _root(pid)
    problems = check_addon(root)
    if problems:
        raise HTTPException(400, " ".join(problems))
    m = json.loads((root / "manifest.json").read_text("utf-8"))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for p in _files(root):
            if p.suffix.lower() not in (".md", ".xpi"):
                z.write(p, p.relative_to(root).as_posix())
    name = re.sub(r"[^A-Za-z0-9 _.-]", "", f"{m.get('name', 'addon')}-{m.get('version', '1.0')}") or "addon"
    return Response(b.getvalue(), media_type="application/x-xpinstall", headers={"Content-Disposition": f'attachment; filename="{name}.xpi"'})


@router.get("/api/apps/{pid}/check")
def api_check(pid: str) -> dict[str, Any]:
    from . import coder
    root = _root(pid)
    starter = coder.get_project(pid).get("starter", "")
    problems = check_addon(root) if (root / "manifest.json").exists() else []
    return {"starter": starter, "problems": problems, "python": bool(find_python()), "windows": host.WINDOWS,
            "token": bool(_tokens().get(pid)), "bot": BOTS.get(pid, {}).get("state", "stopped"), "has_index": (root / "index.html").exists()}


# ---------------------------------------------------------------------------------------------- Windows app

def find_python() -> str | None:
    """A normal Python on this PC (python.org's py launcher, or python on the PATH). Not Burrow's own engines."""
    if not host.WINDOWS:
        return None
    for name in ("py", "python"):
        p = shutil.which(name)
        if p and "WindowsApps" not in p:  # the Microsoft Store stub only opens the Store
            return p
    return None


BUILDS: dict[str, dict[str, Any]] = {}


def _build(pid: str, root: Path, py: str) -> None:
    job = BUILDS[pid]
    work = config.DATA_DIR / ".tmp" / f"appbuild-{pid}"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(root, work, ignore=shutil.ignore_patterns(".git", "dist", "build", "__pycache__"))
    log = open(work / "burrow-build.log", "w", encoding="utf-8", errors="replace")  # noqa: SIM115
    try:
        exe = next((ln.split('--name "')[1].split('"')[0] for ln in (root / "build.bat").read_text("utf-8").splitlines()
                    if '--name "' in ln), "App") if (root / "build.bat").exists() else "App"
        job["status"] = "Getting the build tools (once)…"
        r = subprocess.run([py, "-m", "pip", "install", "--user", "-q", "-r", "requirements.txt"], cwd=work, stdout=log,
                           stderr=subprocess.STDOUT, timeout=900, **host.no_window())
        if r.returncode:
            raise RuntimeError("Installing the build tools failed (see the log).")
        job["status"] = "Building the .exe (a minute or two)…"
        data = [a for p in ("index.html", "assets", "static") if (work / p).exists() for a in ("--add-data", f"{p};{'.' if p == 'index.html' else p}")]
        r = subprocess.run([py, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed", "--name", exe, *data, "app.py"],
                           cwd=work, stdout=log, stderr=subprocess.STDOUT, timeout=1800, **host.no_window())
        if r.returncode or not (work / "dist" / f"{exe}.exe").exists():
            raise RuntimeError("PyInstaller couldn't build it (see the log).")
        (root / "dist").mkdir(exist_ok=True)
        shutil.copy2(work / "dist" / f"{exe}.exe", root / "dist" / f"{exe}.exe")
        job.update(state="done", status=f"Built dist\\{exe}.exe", file=f"dist/{exe}.exe")
    except Exception as e:  # noqa: BLE001
        job.update(state="error", status=str(e)[:300])
    finally:
        log.close()
        try:
            job["log"] = (work / "burrow-build.log").read_text("utf-8", "replace")[-4000:]
        except OSError:
            pass


@router.post("/api/apps/{pid}/exe")
async def api_exe(pid: str) -> dict[str, Any]:
    root = _root(pid)
    if not (root / "app.py").exists():
        raise HTTPException(400, "This project has no app.py. Start from the Windows app starter.")
    py = find_python()
    if not py:
        raise HTTPException(409, "Building an .exe needs Python on this PC: install it from python.org (tick 'Add python.exe "
                                 "to PATH'), then try again. Or download the project and double-click build.bat.")
    if BUILDS.get(pid, {}).get("state") == "running":
        return BUILDS[pid]
    BUILDS[pid] = {"state": "running", "status": "Starting…", "at": time.time()}
    asyncio.get_running_loop().run_in_executor(None, _build, pid, root, py)
    return BUILDS[pid]


@router.get("/api/apps/{pid}/exe")
def api_exe_state(pid: str) -> dict[str, Any]:
    return BUILDS.get(pid) or {"state": "none"}


@router.get("/api/apps/{pid}/exe/file")
def api_exe_file(pid: str) -> Any:
    from fastapi.responses import FileResponse
    j = BUILDS.get(pid) or {}
    p = _root(pid) / j.get("file", "-")
    if j.get("state") != "done" or not p.exists():
        raise HTTPException(404, "Build it first.")
    return FileResponse(p, filename=p.name)


# ---------------------------------------------------------------------------------------------- Discord bot

def _tokens() -> dict[str, str]:
    return dict(db.get_setting("bot_tokens", {}) or {})


class TokenIn(BaseModel):
    token: str = Field("", max_length=200)


@router.put("/api/apps/{pid}/token")
def api_token(pid: str, body: TokenIn) -> dict[str, Any]:
    _root(pid)
    t = body.token.strip()
    if t and not re.fullmatch(r"[A-Za-z0-9._-]{50,100}", t):
        raise HTTPException(400, "That doesn't look like a bot token. Copy it from the Discord Developer Portal → your app → Bot → Reset Token.")
    toks = _tokens()
    if t:
        toks[pid] = t
    else:
        toks.pop(pid, None)
    db.set_setting("bot_tokens", toks)
    return {"token": bool(t)}


BOTS: dict[str, dict[str, Any]] = {}


async def _run_bot(pid: str, token: str) -> None:
    from . import sandbox
    bot = BOTS[pid]

    def out(chunk: str) -> None:
        clean = chunk.replace(token, "••••")
        bot["log"] = (bot.get("log", "") + clean)[-20000:]
        if "Online as" in clean:
            bot["state"] = "online"
    try:
        cmd = ("pip install --user -q --disable-pip-version-check -r requirements.txt && "
               f"DISCORD_TOKEN='{token}' python3 -u bot.py")
        res = await sandbox.run(pid, cmd, internet=True, on_output=out, handle=bot["handle"], timeout_min=7 * 24 * 60)
        bot["state"] = "stopped" if res.get("stopped") else "crashed"
        if res.get("oom"):
            bot["log"] += "\n(The bot ran out of memory.)"
    except Exception as e:  # noqa: BLE001
        bot["state"] = "crashed"
        bot["log"] = bot.get("log", "") + f"\n{str(e).replace(token, '••••')[:300]}"


@router.post("/api/apps/{pid}/bot/start")
async def api_bot_start(pid: str) -> dict[str, Any]:
    from . import sandbox
    root = _root(pid)
    if not (root / "bot.py").exists():
        raise HTTPException(400, "This project has no bot.py. Start from the Discord bot starter.")
    token = _tokens().get(pid)
    if not token:
        raise HTTPException(400, "Paste the bot's token first.")
    if BOTS.get(pid, {}).get("state") in ("starting", "online"):
        return {"state": BOTS[pid]["state"]}
    st = await sandbox.status()
    if not st["ready"]:
        raise HTTPException(409, st["note"] or "The sandbox isn't ready yet (Code page → set it up).")
    BOTS[pid] = {"state": "starting", "log": "", "handle": sandbox.Run(), "at": time.time()}
    BOTS[pid]["task"] = asyncio.create_task(_run_bot(pid, token))
    return {"state": "starting"}


@router.post("/api/apps/{pid}/bot/stop")
async def api_bot_stop(pid: str) -> dict[str, Any]:
    bot = BOTS.get(pid)
    if bot and bot.get("handle"):
        await bot["handle"].stop()
        bot["state"] = "stopped"
    return {"state": "stopped"}


@router.get("/api/apps/{pid}/bot")
def api_bot(pid: str) -> dict[str, Any]:
    bot = BOTS.get(pid) or {}
    return {"state": bot.get("state", "stopped"), "log": bot.get("log", "")[-6000:], "token": bool(_tokens().get(pid))}


async def stop_all() -> None:
    for pid in list(BOTS):
        await api_bot_stop(pid)


# ---------------------------------------------------------------------------------------------- publish a website

GH = "https://api.github.com"


def _gh_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "Burrow",
            "X-GitHub-Api-Version": "2022-11-28"}


class GhTokenIn(BaseModel):
    token: str = Field("", max_length=300)


@router.put("/api/apps/github-token")
async def api_gh_token(body: GhTokenIn) -> dict[str, Any]:
    t = body.token.strip()
    if not t:
        db.set_setting("github_token", "")
        return {"login": ""}
    from . import modes
    if not modes.online_allowed():
        raise HTTPException(403, "Going online is off (Settings → Privacy).")
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f"{GH}/user", headers=_gh_headers(t))
    if r.status_code != 200:
        raise HTTPException(400, "GitHub didn't accept that token. Make a new one (steps on the page) and paste it again.")
    db.set_setting("github_token", t)
    db.set_setting("github_login", r.json().get("login", ""))
    return {"login": r.json().get("login", "")}


@router.get("/api/apps/github")
def api_gh() -> dict[str, Any]:
    return {"login": db.get_setting("github_login", "") if db.get_setting("github_token", "") else "",
            "sites": db.get_setting("published_sites", {}) or {}}


class PublishIn(BaseModel):
    repo: str = Field(..., pattern=r"^[A-Za-z0-9._-]{1,90}$")
    confirmed: bool = False  # Ben said yes to "this goes public on the internet"


def site_files(root: Path) -> dict[str, bytes]:
    if not (root / "index.html").exists():
        raise HTTPException(400, "A website needs an index.html at the top of the project.")
    out = {}
    total = 0
    for p in _files(root):
        rel = p.relative_to(root).as_posix()
        if p.suffix.lower() in (".py", ".bat", ".exe", ".env", ".key", ".pem") or rel.startswith("dist/"):
            continue
        data = p.read_bytes()
        total += len(data)
        if total > 200 * 2**20:
            raise HTTPException(400, "The site is over 200 MB. Make the pictures and videos smaller first.")
        out[rel] = data
    out[".nojekyll"] = b""
    return out


@router.post("/api/apps/{pid}/publish")
async def api_publish(pid: str, body: PublishIn) -> dict[str, Any]:
    """Upload the project's web page to a public GitHub repository and turn on GitHub Pages. Only with confirmed=true."""
    from . import modes
    if not body.confirmed:
        raise HTTPException(400, "Confirm first: the site and its files will be public on the internet.")
    if not modes.online_allowed():
        raise HTTPException(403, "Going online is off (Settings → Privacy).")
    token = db.get_setting("github_token", "")
    if not token:
        raise HTTPException(400, "Connect GitHub first (paste a token).")
    files = site_files(_root(pid))
    h = _gh_headers(token)
    async with httpx.AsyncClient(timeout=60, headers=h) as c:
        me = (await c.get(f"{GH}/user")).json().get("login")
        if not me:
            raise HTTPException(400, "GitHub didn't accept the saved token. Paste a new one.")
        full = f"{me}/{body.repo}"
        r = await c.get(f"{GH}/repos/{full}")
        if r.status_code == 404:
            r = await c.post(f"{GH}/user/repos", json={"name": body.repo, "description": "Made with Burrow", "private": False,
                                                        "auto_init": True, "has_issues": False, "has_wiki": False})
            if r.status_code >= 300:
                raise HTTPException(400, f"GitHub couldn't make the repository: {r.json().get('message', r.status_code)}")
            await asyncio.sleep(2)
        elif r.json().get("private"):
            raise HTTPException(400, "That repository is private; free GitHub Pages needs a public one. Pick another name.")
        branch = (await c.get(f"{GH}/repos/{full}")).json().get("default_branch", "main")
        ref = await c.get(f"{GH}/repos/{full}/git/ref/heads/{branch}")
        parent = ref.json()["object"]["sha"] if ref.status_code == 200 else None
        tree = []
        for path, data in files.items():
            b = await c.post(f"{GH}/repos/{full}/git/blobs", json={"content": base64.b64encode(data).decode(), "encoding": "base64"})
            if b.status_code >= 300:
                raise HTTPException(502, f"Uploading {path} failed: {b.json().get('message', b.status_code)}")
            tree.append({"path": path, "mode": "100644", "type": "blob", "sha": b.json()["sha"]})
        t = await c.post(f"{GH}/repos/{full}/git/trees", json={"tree": tree})
        cm = await c.post(f"{GH}/repos/{full}/git/commits", json={"message": "Update site from Burrow", "tree": t.json()["sha"],
                                                                  "parents": [parent] if parent else []})
        if parent:
            u = await c.patch(f"{GH}/repos/{full}/git/refs/heads/{branch}", json={"sha": cm.json()["sha"], "force": True})
        else:
            u = await c.post(f"{GH}/repos/{full}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": cm.json()["sha"]})
        if u.status_code >= 300:
            raise HTTPException(502, f"GitHub didn't take the update: {u.json().get('message', u.status_code)}")
        pg = await c.get(f"{GH}/repos/{full}/pages")
        if pg.status_code == 404:
            pg = await c.post(f"{GH}/repos/{full}/pages", json={"source": {"branch": branch, "path": "/"}})
        url = pg.json().get("html_url") or f"https://{me}.github.io/{body.repo}/"
    sites = dict(db.get_setting("published_sites", {}) or {})
    sites[pid] = {"repo": full, "url": url, "at": time.time()}
    db.set_setting("published_sites", sites)
    return {"url": url, "repo": f"https://github.com/{full}", "note": "GitHub takes a minute or two to put the site up the first time."}


@router.get("/api/apps/{pid}/site.zip")
def api_site_zip(pid: str) -> Response:
    files = site_files(_root(pid))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return Response(b.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="website.zip"'})


# ---------------------------------------------------------------------------------------------- new projects

class NewAppIn(BaseModel):
    kind: str = Field(..., pattern=r"^(windows|firefox|discord)$")
    name: str = Field(..., min_length=1, max_length=60)
    idea: str = Field("", max_length=4000)  # what it should do: the coding helper starts building it


@router.post("/api/apps/new")
async def api_new(body: NewAppIn) -> dict[str, Any]:
    from . import coder
    meta = coder.new_project(body.name, body.kind)
    out: dict[str, Any] = {"project": meta, "task": None}
    if body.idea.strip():
        t = coder.new_task(meta["id"], body.idea.split("\n")[0][:80], "build")
        how = {"windows": "This is a Windows app: index.html is the screen, app.py opens it with pywebview and its Api class "
                          "is what the page calls (window.pywebview.api). Keep build.bat working.",
               "firefox": "This is a Firefox Manifest V3 add-on. Keep manifest.json valid, ask only for the permissions it needs.",
               "discord": "This is a discord.py bot with slash commands. The token comes from DISCORD_TOKEN; never write it in a "
                          "file. Add any new packages to requirements.txt."}[body.kind]
        coder.start(t, f"{body.idea.strip()}\n\n({how})")
        out["task"] = t["id"]
    return out
