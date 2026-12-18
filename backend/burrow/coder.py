"""The coding helper (Stage 8): a local model that works on a project folder in small, checked steps.

How a task goes:
  1. You type what you want. Burrow makes sure a coding model is loaded (through the normal VRAM swapper and fit
     checks, with a bigger memory for long tasks).
  2. The model works with a few tools: update_plan, list_files, read_file, search, edit_file, write_file, run, ask,
     finish. Reading is free. Every file change shows a before/after and waits for Allow (unless you allowed all
     changes for this task). Every command waits for Allow and then runs in the sandbox (sandbox.py), offline unless
     you allowed internet for it.
  3. It reads the output, fixes what failed and tries again. Caps stop it from looping forever: after FAIL_LIMIT
     failed commands in a row, or the same call REPEAT_LIMIT times, or MAX_STEPS steps, it stops and asks you.

Files on disk:
  /data/code/<project id>/          the project's files (the ONLY folder a command can see)
  /data/code-meta/<project id>.json the project's name and starter
  /data/code-meta/tasks/<id>.json   a task: what you said, every step, the model's working memory
Task files live outside the project folder so commands can't change what you were shown.
"""

from __future__ import annotations

import asyncio
import base64
import difflib
import fnmatch
import io
import json
import mimetypes
import re
import shutil
import tempfile
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import coding, config, db, hold, jobswitch, llm, sandbox, websearch
from .vram import swapper

router = APIRouter()

CODE_DIR = sandbox.CODE_DIR
META_DIR = config.DATA_DIR / "code-meta"
TASK_DIR = META_DIR / "tasks"
TASK_DIR.mkdir(parents=True, exist_ok=True)

MAX_STEPS = 60          # model calls in one go before it stops and asks "carry on?"
LONG_ROUNDS = 4         # v0.45.0 long jobs: with the plan moving forward it keeps going up to 4 × MAX_STEPS
PLAN_NUDGE = 10         # v0.45.0: tool calls without a plan update before it's reminded of the plan
FAIL_LIMIT = 4          # failed commands in a row before it stops and asks you
REPEAT_LIMIT = 3        # the exact same call this many times in a row = stuck
READ_LINES = 400        # most lines one read_file returns
MAX_FILE = 2 * 1024 * 1024
OUTPUT_KEEP = 60_000    # characters of a command's output kept for the page
HEAVY_DIRS = {".git", ".gradle", "build", "node_modules", "run", ".idea", "__pycache__", "out", "dist", ".venv"}
ZIP_SKIP = HEAVY_DIRS  # the ZIP is the source: no build output, caches or git history
MAX_UPLOAD = 300 * 1024 * 1024

STARTERS: dict[str, dict[str, str]] = {
    "empty": {"label": "Empty folder", "about": "Start from nothing."},
    "fabric": {"label": "Minecraft mod (Fabric)", "repo": "https://github.com/FabricMC/fabric-example-mod",
               "about": "Fabric's official example mod for the newest Minecraft (downloads from GitHub)."},
    "neoforge": {"label": "Minecraft mod (NeoForge)", "org": "NeoForgeMDKs",
                 "about": "NeoForge's official starter kit for the newest Minecraft (downloads from GitHub)."},
    "web": {"label": "Web page", "about": "An index.html to build a page or a small game in."},
    # v0.73.0 apps, add-ons and bots (files in apps.py)
    "windows": {"label": "Windows app", "about": "A real Windows app: a web page as its screen, Python behind it, built into an .exe."},
    "firefox": {"label": "Firefox add-on", "about": "A Firefox add-on with a toolbar button and popup, packed as an .xpi."},
    "discord": {"label": "Discord bot", "about": "A Discord bot with slash commands. Burrow runs it in the locked sandbox."},
}


# ---------- small helpers ----------

def _now() -> float:
    return time.time()


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def _slug_ok(x: str) -> bool:
    return bool(re.fullmatch(r"[a-f0-9]{12}", x or ""))


def project_root(pid: str) -> Path:
    if not _slug_ok(pid):
        raise HTTPException(404, "No such project.")
    return CODE_DIR / pid


class PathError(ValueError):
    pass


def safe_path(root: Path, rel: str) -> Path:
    """A path inside the project, or PathError. Follows links, so a link pointing outside is refused too."""
    rel = (rel or ".").strip().replace("\\", "/")
    if rel.startswith("/work/"):
        rel = rel[6:]
    elif rel == "/work":
        rel = "."
    if rel.startswith("/") or re.match(r"^[a-zA-Z]:", rel):
        raise PathError(f"'{rel}' is outside the project. Use paths relative to the project folder.")
    p = (root / rel).resolve()
    base = root.resolve()
    if p != base and base not in p.parents:
        raise PathError(f"'{rel}' is outside the project.")
    return p


def _rel(root: Path, p: Path) -> str:
    r = p.resolve().relative_to(root.resolve()).as_posix()
    return r or "."


def _is_text(data: bytes) -> bool:
    return b"\0" not in data[:8192]


# ---------- projects ----------

def _meta_path(pid: str) -> Path:
    return META_DIR / f"{pid}.json"


def get_project(pid: str) -> dict[str, Any]:
    p = _meta_path(pid)
    if not _slug_ok(pid) or not p.exists():
        raise HTTPException(404, "No such project.")
    return json.loads(p.read_text())


def list_projects() -> list[dict[str, Any]]:
    out = []
    for p in META_DIR.glob("*.json"):
        try:
            out.append(json.loads(p.read_text()))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda x: -x.get("updated_at", 0))


def touch_project(pid: str) -> None:
    try:
        meta = get_project(pid)
        meta["updated_at"] = _now()
        _write_json(_meta_path(pid), meta)
    except HTTPException:
        pass


def new_project(name: str, starter: str = "empty", burrow_project: str | None = None) -> dict[str, Any]:
    pid = uuid.uuid4().hex[:12]
    root = CODE_DIR / pid
    root.mkdir(parents=True)
    meta = {"id": pid, "name": (name or "New project").strip()[:80], "starter": starter,
            "created_at": _now(), "updated_at": _now(), "burrow_project": burrow_project or None}
    if starter == "web":
        (root / "index.html").write_text("<!doctype html>\n<html>\n<head>\n  <meta charset=\"utf-8\">\n"
                                         f"  <title>{meta['name']}</title>\n</head>\n<body>\n"
                                         f"  <h1>{meta['name']}</h1>\n</body>\n</html>\n")
    elif starter in ("windows", "firefox", "discord"):
        from . import apps
        apps.write_starter(root, starter, meta["name"])
    _write_json(_meta_path(pid), meta)
    return meta


def tree(root: Path, limit: int = 1500) -> list[dict[str, Any]]:
    """Files and folders for the page's file list. Heavy folders (build output, caches) are listed but not opened."""
    out: list[dict[str, Any]] = []

    def walk(d: Path, depth: int) -> None:
        try:
            items = sorted(d.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        except OSError:
            return
        for p in items:
            if len(out) >= limit:
                return
            if p.is_symlink():
                continue
            rel = _rel(root, p)
            if p.is_dir():
                heavy = p.name in HEAVY_DIRS
                out.append({"path": rel, "dir": True, "depth": depth, "heavy": heavy})
                if not heavy:
                    walk(p, depth + 1)
            else:
                try:
                    size = p.stat().st_size
                except OSError:
                    size = 0
                out.append({"path": rel, "dir": False, "depth": depth, "size": size})

    if root.is_dir():
        walk(root, 0)
    return out


def jars(root: Path) -> list[dict[str, Any]]:
    """Built mod files (build/libs/*.jar, not the -sources / -dev ones)."""
    libs = root / "build" / "libs"
    if not libs.is_dir():
        return []
    out = []
    for p in sorted(libs.glob("*.jar"), key=lambda x: -x.stat().st_mtime):
        if re.search(r"-(sources|dev|javadoc)\.jar$", p.name):
            continue
        out.append({"path": _rel(root, p), "name": p.name, "size": p.stat().st_size, "at": p.stat().st_mtime})
    return out


def zip_project(root: Path, name: str) -> Path:
    tmp = Path(tempfile.mkdtemp(dir=config.DATA_DIR / ".tmp" if (config.DATA_DIR / ".tmp").is_dir() else None))
    zpath = tmp / "project.zip"
    prefix = re.sub(r"[^\w .-]+", "", name).strip() or "project"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in _walk(root):
            for f in files:
                p = Path(base) / f
                if p.is_symlink():
                    continue
                z.write(p, f"{prefix}/{_rel(root, p)}")
    return zpath


def _walk(root: Path):
    import os
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ZIP_SKIP and not (Path(base) / d).is_symlink()]
        yield base, dirs, files


def unzip_into(data: bytes, root: Path) -> int:
    """Safe unpacking of an uploaded ZIP: no paths outside the folder, no links, a size cap. One top folder is
    dropped (most ZIPs wrap everything in one)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise HTTPException(400, "That file isn't a ZIP.") from e
    names = [i for i in z.infolist() if not i.is_dir()]
    if sum(i.file_size for i in names) > MAX_UPLOAD * 3:
        raise HTTPException(413, "That ZIP unpacks to more than 900 MB.")
    tops = {PurePosixPath(i.filename).parts[0] for i in names if PurePosixPath(i.filename).parts}
    strip = len(tops) == 1 and all(len(PurePosixPath(i.filename).parts) > 1 for i in names)
    n = 0
    for i in names:
        if (i.external_attr >> 16) & 0o170000 == 0o120000:
            continue  # a link
        parts = PurePosixPath(i.filename.replace("\\", "/")).parts[1 if strip else 0:]
        if not parts or any(p in ("..", "") for p in parts) or parts[0].startswith("/"):
            continue
        if parts[0] == "__MACOSX":
            continue
        dest = safe_path(root, "/".join(parts))
        dest.parent.mkdir(parents=True, exist_ok=True)
        with z.open(i) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
        n += 1
    return n


def _inline(root: Path, html_path: Path, html: str) -> str:
    """A project's HTML page made self-contained for the preview panel (which has no network): its own pictures
    become data: links, its own .css / .js files are pasted in. Anything outside the project stays a dead link."""
    def resolve(ref: str) -> Path | None:
        if re.match(r"^(?:[a-z]+:|//|#)", ref, re.I):
            return None
        try:
            p = safe_path(root, _rel(root, html_path.parent) + "/" + ref.split("?")[0].split("#")[0])
        except (PathError, ValueError):
            return None
        return p if p.is_file() and p.stat().st_size < 8 * 1024 * 1024 else None

    def data_url(p: Path) -> str:
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"

    def link(m: re.Match[str]) -> str:
        p = resolve(m.group(2))
        if p and p.suffix.lower() == ".css":
            return f"<style>{p.read_text(errors='replace')}</style>"
        return m.group(0)

    def script(m: re.Match[str]) -> str:
        p = resolve(m.group(2))
        if p and p.suffix.lower() in (".js", ".mjs"):
            return f"<script>{p.read_text(errors='replace')}</script>"
        return m.group(0)

    def attr(m: re.Match[str]) -> str:
        p = resolve(m.group(3))
        return f"{m.group(1)}={m.group(2)}{data_url(p)}{m.group(2)}" if p else m.group(0)

    def css_url(m: re.Match[str]) -> str:
        p = resolve(m.group(2))
        return f"url({m.group(1)}{data_url(p)}{m.group(1)})" if p else m.group(0)

    html = re.sub(r"<link\b[^>]*?href=([\"'])([^\"']+)\1[^>]*>", link, html, flags=re.I)
    html = re.sub(r"<script\b[^>]*?src=([\"'])([^\"']+)\1[^>]*>\s*</script>", script, html, flags=re.I)
    html = re.sub(r"\b(src|href)=([\"'])([^\"']+)\2", attr, html, flags=re.I)
    html = re.sub(r"url\(([\"']?)([^)\"']+)\1\)", css_url, html, flags=re.I)
    return html


# ---------- tasks ----------

def _task_path(tid: str) -> Path:
    if not _slug_ok(tid):
        raise HTTPException(404, "No such task.")
    return TASK_DIR / f"{tid}.json"


def load_task(tid: str) -> dict[str, Any]:
    if tid in _live:
        return _live[tid]
    p = _task_path(tid)
    if not p.exists():
        raise HTTPException(404, "No such task.")
    t = json.loads(p.read_text())
    if t.get("state") in ("running", "waiting_ok"):  # Burrow restarted in the middle of it
        t["state"] = "stopped"
        for e in t["events"]:
            if e.get("state") in ("pending", "running"):
                e["state"] = "stopped"
        t["events"].append({"n": len(t["events"]), "t": _now(), "kind": "error",
                            "text": "Burrow was restarted, so this task stopped. Press Pick up where it left off, or type below."})
        _write_json(p, t)
    return t


def save_task(t: dict[str, Any]) -> None:
    t["rev"] = t.get("rev", 0) + 1
    t["updated_at"] = _now()
    _write_json(TASK_DIR / f"{t['id']}.json", t)


def list_tasks(pid: str) -> list[dict[str, Any]]:
    out = []
    for p in TASK_DIR.glob("*.json"):
        try:
            t = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if t.get("project_id") == pid:
            live = _live.get(t["id"])
            t = live or t
            out.append({k: t.get(k) for k in ("id", "title", "state", "created_at", "updated_at")})
    return sorted(out, key=lambda x: -(x["updated_at"] or 0))


def new_task(pid: str, title: str, mode: str = "build") -> dict[str, Any]:
    t = {"id": uuid.uuid4().hex[:12], "project_id": pid, "title": title.strip()[:80] or "Task", "state": "idle",
         "created_at": _now(), "updated_at": _now(), "events": [], "messages": [], "plan": [],
         "allow_edits": False, "allow_runs": False, "rev": 0, "model": "",
         "mode": mode if mode in ("talk", "build") else "build", "allow_web": bool(db.get_setting("code_web_default", False))}
    save_task(t)
    return t


def event(t: dict[str, Any], kind: str, **fields: Any) -> dict[str, Any]:
    e = {"n": len(t["events"]), "t": _now(), "kind": kind, **fields}
    t["events"].append(e)
    save_task(t)
    return e


# ---------- the model's tools ----------

def _fn(name: str, about: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "function", "function": {"name": name, "description": about,
                                             "parameters": {"type": "object", "properties": props, "required": required}}}


S = {"type": "string"}
TOOLS = [
    _fn("update_plan", "Write or update your step-by-step plan (the whole list each time). Call it first, and again "
                       "whenever a step is done. Mark the step you are working on now with doing=true.",
        {"steps": {"type": "array", "items": {"type": "object", "properties": {
            "text": S, "done": {"type": "boolean"}, "doing": {"type": "boolean"}}, "required": ["text"]}}}, ["steps"]),
    _fn("list_files", "List files and folders (build output and caches are skipped).",
        {"path": {**S, "description": "Folder, relative to the project. Default: the whole project."}}, []),
    _fn("read_file", f"Read a text file with line numbers (at most {READ_LINES} lines at a time).",
        {"path": S, "from_line": {"type": "integer"}, "to_line": {"type": "integer"}}, ["path"]),
    _fn("search", "Find text in the project's files (case-insensitive). Returns file:line: text.",
        {"text": S, "path": {**S, "description": "Optional folder or file pattern such as src or *.java"}}, ["text"]),
    _fn("edit_file", "Replace one exact piece of a file with new text. old_text must appear exactly once; copy it "
                     "from read_file without the line numbers. Use small pieces.",
        {"path": S, "old_text": S, "new_text": S}, ["path", "old_text", "new_text"]),
    _fn("write_file", "Create a new file, or replace a whole file. Folders are made as needed.",
        {"path": S, "content": S}, ["path", "content"]),
    _fn("run", "Run a bash command in the project folder inside the sandbox (Ben approves it first). Returns the "
               "exit code and output.",
        {"command": S, "internet": {"type": "boolean", "description": "true only if it must download something"},
         "why": {**S, "description": "One short line for Ben: what this command does"}}, ["command", "why"]),
    _fn("web_search", "Search the web (Burrow's private search box). Returns titles, addresses and short snippets. "
                      "Use it for current versions, docs and examples. Ben may need to allow it.",
        {"query": S}, ["query"]),
    _fn("read_page", "Read a web page as plain text (for docs, READMEs, example code). Ben may need to allow it.",
        {"url": S}, ["url"]),
    _fn("look_into", "Hand a digging question about this project to a side worker (for example: where is X handled, "
                     "how do these files fit together, which files mention Y). It reads the files itself and gives "
                     "you back a short answer with file names and line numbers, so your own notes stay short. Use "
                     "it when answering would mean reading several files.",
        {"question": S}, ["question"]),
    _fn("ask", "Ask Ben a question and stop until he answers. For real choices or when you are stuck.",
        {"question": S}, ["question"]),
    _fn("finish", "The task is done (or can't be done). Tell Ben in 1-3 plain sentences what you did and how to try it.",
        {"summary": S}, ["summary"]),
]

TALK_TOOLS = {"update_plan", "list_files", "read_file", "search", "web_search", "read_page", "look_into"}
# v0.74.2: look-ups that change nothing. Several of these asked for in one reply are all done in that one step.
LOOK_TOOLS = {"list_files", "read_file", "search"}
MANY_LOOKS = 4
DIG_STEPS = 8
DIG_ANSWER = 2400
DIG = """You are a side worker for Burrow's coding helper. Answer ONE question about the project folder by looking at
its files with list_files, read_file and search. You can't change anything. Look at what you need (ask for several
look-ups at once when you can), then answer in at most 200 words: the answer first, then the file names and line
numbers that matter. Say plainly if you could not find it."""

TALK = """You are Burrow's coding helper, in TALK mode: Ben wants to talk the project through with you before you
build anything. Ben is not a programmer: keep answers short, plain and friendly.
- Answer his questions, suggest ideas, and ask him about the choices that matter (what it should do, how it should
  look, which Minecraft version or loader if it's a mod). One or two questions at a time.
- You may look at the project's files (list_files, read_file, search) and, if the web is on, look things up
  (web_search, read_page) to check current versions and how things are done. Say what you found in a sentence.
- You can NOT change files or run commands in this mode. Don't write the code into the chat either.
- When you agree on what to build, write the plan with update_plan (2-8 short steps) and tell Ben to press
  "Start building" when he's happy with it.
- If the project folder is empty, the plan's first step sets the project up (for a Minecraft mod: download the
  official starter with git clone, with internet)."""

SYSTEM = """You are Burrow's coding helper. You work inside ONE project folder for Ben, who is not a programmer:
keep anything you say to him short and plain.

How to work (small, checked steps):
1. Call update_plan first with 2-8 short steps. Mark steps done as you go.
2. Look before you change: list_files, read_file, search. Never guess what a file says.
   For a question that needs several files read (where is X handled, how do these fit together), use look_into:
   a side worker reads them and gives you the short answer.
3. Change files with edit_file (small exact pieces) or write_file (new files). Ben sees and approves each change.
4. After changes, check them: run the build or tests with run. If it fails, read the MAIN ERRORS list, fix the
   cause (one error at a time, top first), and run the build again. Repeat until it passes.
5. Only when the build passes, call finish with a short summary and how Ben can try it. Burrow will not let you
   finish while there are changes the build hasn't checked yet. If you are stuck or need a choice, call ask.

Rules:
- Paths are relative to the project folder. You cannot see or change anything outside it.
- Commands run with bash in a Linux sandbox, in the project folder. It is OFFLINE unless you set internet=true. Only
  ask for internet when the command must download something (the first Gradle build, git clone, npm install).
- In the sandbox: Java 25 (default) and Java 21 (/opt/jdk21: run with JAVA_HOME=/opt/jdk21 if Gradle says the Java
  version is unsupported), git, python3 with Pillow and numpy, node and npm, zip, rg.
- Gradle: ./gradlew build --console=plain . The first build needs internet=true and can take 10+ minutes. Later
  builds can add --offline.
- Never start servers, game clients or anything that keeps running: every command has a time limit.
- Never pretend a command worked. Use the real output.
- Plain build and test commands (./gradlew build --console=plain --offline, npm run build, python3 -m py_compile …)
  run straight away without waiting for Ben, as long as nothing else is chained on with ; && or |.
- Web: web_search and read_page look things up (current versions, docs, examples). Prefer official sources. Ben may
  have to allow each one. To download files into the project, use run with internet=true (git clone, curl).
- A new empty project: set it up yourself (for a Fabric mod: git clone --depth 1
  https://github.com/FabricMC/fabric-example-mod into a temp folder, copy its files in, remove its .git; for
  NeoForge: the newest NeoForgeMDKs/MDK-<version>-ModDevGradle repository). Check versions on the web if it's on.

Minecraft mods: the built mod is build/libs/<name>.jar. Item and block textures are 16x16 PNGs in
src/main/resources/assets/<modid>/textures/item/ and .../block/. Make them with a small python3 Pillow script (pixel
art, a few colours, an outline). Names and models go in assets/<modid>/lang/en_us.json and the models / items folders,
following the files that are already there.
Design previews: write an HTML page in designs/ that shows the items and blocks with their textures (relative paths,
image-rendering: pixelated, big scale). It opens in Burrow's preview panel, which has NO internet: no CDN libraries.
For 3D, draw cubes with CSS 3D transforms using the block textures."""


def _project_snapshot(root: Path) -> str:
    items = [x for x in tree(root, 120) if x["depth"] <= 2]
    lines = [("  " * x["depth"]) + PurePosixPath(x["path"]).name + ("/" if x["dir"] else "") for x in items]
    if not lines:
        return "(empty folder)"
    return "\n".join(lines[:80]) + ("\n…" if len(lines) > 80 else "")


def current_step(plan: list[dict[str, Any]]) -> int:
    """Index of the step being worked on: the one marked doing, else the first one not done (-1: all done)."""
    for i, st in enumerate(plan):
        if st.get("doing") and not st.get("done"):
            return i
    return next((i for i, st in enumerate(plan) if not st.get("done")), -1)


def plan_text(t: dict[str, Any]) -> str:
    plan = t.get("plan") or []
    cur = current_step(plan)
    return "\n".join(f"[{'x' if st.get('done') else '>' if i == cur else ' '}] {i + 1}. {st.get('text', '')}"
                     for i, st in enumerate(plan))


def plan_nudge(t: dict[str, Any]) -> str:
    """A short reminder of the plan for long jobs (small models lose track of where they are)."""
    plan = t.get("plan") or []
    if not plan:
        return ("\n\n(Reminder from Burrow: this is a long job. Write your plan with update_plan, 2-8 steps, so you "
                "don't lose track.)")
    cur = current_step(plan)
    where = f"You should be on step {cur + 1}: {plan[cur]['text']}" if cur >= 0 else "Every step is marked done"
    return (f"\n\n(Reminder from Burrow: your plan is\n{plan_text(t)}\n{where}. When a step is finished, call "
            "update_plan to mark it done and the next one doing.)")


def _system(t: dict[str, Any], root: Path) -> str:
    when = f"\n\nToday's date is {websearch.today()}. Your knowledge is older than that: check current versions on the web "\
        "instead of trusting memory, and never put an old year in a search."
    web = when + "\n\nThe web is ON for this task." if t.get("allow_web") else \
        "\n\nThe web is OFF for this task: web_search / read_page will ask Ben first."
    base = (TALK if t.get("mode") == "talk" else SYSTEM) + web
    plan = plan_text(t) or "(none yet)"
    extra = (db.get_setting("code_instructions", "") or "").strip()
    api = _api_note(root)
    return (base + ("\n\nBen's standing instructions:\n" + extra if extra else "") + ("\n\n" + api if api else "")
            + f"\n\nYour plan right now:\n{plan}\n\nProject folder (top levels):\n{_project_snapshot(root)}")


def _loader(root: Path) -> str:
    if (root / "src/main/resources/fabric.mod.json").is_file():
        return "fabric"
    if (root / "src/main/templates/META-INF/neoforge.mods.toml").is_file() or (root / "src/main/resources/META-INF/neoforge.mods.toml").is_file():
        return "neoforge"
    return ""


def _api_note(root: Path) -> str:
    """v0.41.0: for a Minecraft mod, the current registration code from the official docs (fetched at most once a
    day, see coding.starter), so the model copies today's API instead of one from its memory."""
    loader = _loader(root)
    s = coding.cached(loader) if loader else None
    if not s:
        return ""
    parts = ["CURRENT API (from the official " + s.get("label", loader) + " sources, read recently; trust it over memory)"]
    if s.get("mojang_names"):
        parts.append("This version uses Mojang's official names (net.minecraft.world.level.block.Block, "
                     "net.minecraft.world.item.Item, net.minecraft.core.registries.BuiltInRegistries, "
                     "net.minecraft.resources.Identifier), NOT Yarn names (net.minecraft.block.Block, net.minecraft.util.Identifier).")
    if s.get("snippets"):
        parts.append("How blocks and items are registered in this version:\n" + s["snippets"][:4500])
    parts.append(coding.LAYOUT.get(loader, ""))
    return "\n\n".join(p for p in parts if p)


def _has_build(root: Path) -> bool:
    return any((root / f).is_file() for f in ("gradlew", "build.gradle", "build.gradle.kts", "pom.xml", "package.json",
                                              "Cargo.toml", "go.mod", "tsconfig.json"))


def _short_output(text: str) -> str:
    """What the model sees of a command's output: the start and the end (where errors usually are)."""
    lines = text.rstrip().split("\n")
    lines = [ln for ln in lines if ln.strip()]
    if len(lines) > 190:
        lines = lines[:50] + [f"… ({len(lines) - 190} lines left out) …"] + lines[-140:]
    out = "\n".join(lines)
    if len(out) > 9000:
        out = out[:2500] + "\n…\n" + out[-6000:]
    return out or "(no output)"


def _diff(path: str, old: str, new: str) -> str:
    d = list(difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{path}", f"b/{path}", lineterm="", n=3))
    if len(d) > 600:
        d = d[:600] + [f"… ({len(d) - 600} more lines)"]
    return "\n".join(d)


# ---------- the runner ----------

_live: dict[str, dict[str, Any]] = {}        # tasks being worked on, by id
_waits: dict[str, asyncio.Future] = {}       # "task:event" -> Future for an Allow / Skip
_runs: dict[str, sandbox.Run] = {}           # task id -> the command running now
_jobs: dict[str, asyncio.Task] = {}          # task id -> its asyncio task


def busy() -> str | None:
    """The task that is running now, if any (only one at a time: one graphics card)."""
    for tid, job in _jobs.items():
        if not job.done():
            return tid
    return None


def gen_params() -> dict[str, Any]:
    return {"temperature": float(db.get_setting("code_temperature", 0.3)), "top_p": 0.95, "min_p": 0.0,
            "max_tokens": int(db.get_setting("code_max_tokens", 6144)),
            "think": bool(db.get_setting("code_think", True))}


def pick_model() -> dict[str, Any] | None:
    pick = db.get_setting("code_model", "auto") or "auto"
    if pick != "auto":
        m = db.get_model(pick)
        if m and m["kind"] == "llm":
            return m
    return jobswitch.builder()


async def ensure_model(t: dict[str, Any]) -> None:
    """A model that can do the task, with room for a long task. Same swapper and fit checks as chat."""
    if hold.busy():
        raise llm.LoadError(hold.message("the coding helper"), code="held")
    want_ctx = int(db.get_setting("code_ctx", 32768))
    st = llm.manager.status()
    m = pick_model()
    target = m["id"] if m else st.get("model_id") or (swapper.swapped_out or {}).get("model_id")
    if not target:
        raise llm.LoadError("No chat model is installed or loaded. Install the recommended Coding setup first "
                            "(Recommended setups → Coding & tech help).", code="no_model")
    if st["state"] == "ready" and st["model_id"] == target and st["ctx"] >= min(want_ctx, 16384):
        return
    model = db.get_model(target)
    name = model["name"] if model else target
    e = event(t, "status", text=f"Loading {name} for coding (longer memory for long tasks)…", state="running")
    waited = 0.0
    from . import busy  # late import
    while busy.gpu_jobs() and waited < 600:
        await asyncio.sleep(0.5)
        waited += 0.5
    if busy.gpu_jobs():
        raise llm.LoadError("Pictures are still being made. Wait for them to finish and try again.", code="images_busy")
    swapper.say(f"Loading {name} for the coding helper…")
    try:
        last: Exception | None = None
        for ctx in dict.fromkeys((want_ctx, 24576, 16384)):
            try:
                await swapper.load_chat(target, ctx, None, False)
                last = None
                break
            except llm.LoadError as err:
                last = err
                if err.code != "too_big":
                    break
        if last:
            raise last
    finally:
        swapper.done()
    e["state"] = "done"
    e["text"] = f"Using {name} ({llm.manager.status()['ctx'] // 1024}K memory)."
    save_task(t)


def _trim(messages: list[dict[str, Any]], ctx_tokens: int) -> list[dict[str, Any]]:
    """Keep the conversation inside the model's memory: old tool results are shortened first (newest kept whole)."""
    budget = int(ctx_tokens * 0.7 * 3.2)  # about 3.2 characters per token, 30% left for the reply and thinking
    size = lambda ms: sum(len(m.get("content") or "") + len(json.dumps(m.get("tool_calls") or "")) for m in ms)
    out = [dict(m) for m in messages]
    i = 0
    while size(out) > budget and i < len(out) - 6:
        m = out[i]
        if m["role"] == "tool" and len(m.get("content") or "") > 300:
            first = (m["content"] or "").split("\n", 1)[0][:160]
            m["content"] = f"[older result shortened to save memory] {first}"
        i += 1
    while size(out) > budget and len(out) > 8:
        out.pop(1)  # the very oldest after the first request; keep tool results paired with their calls
        while len(out) > 1 and out[1]["role"] == "tool":
            out.pop(1)
    return out


async def _wait_ok(t: dict[str, Any], e: dict[str, Any]) -> dict[str, Any]:
    """Wait for Ben's Allow / Skip on event e. Returns the answer dict."""
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _waits[f"{t['id']}:{e['n']}"] = fut
    t["state"] = "waiting_ok"
    save_task(t)
    try:
        return await fut
    finally:
        _waits.pop(f"{t['id']}:{e['n']}", None)
        t["state"] = "running"


async def _look(t: dict[str, Any], root: Path, c: dict[str, Any]) -> str:
    """One look-up (list_files / read_file / search) from a reply that asked for several. Never raises."""
    args = _parse_args(c["arguments"])
    if args is None:
        return f"Error: the arguments for {c['name']} were not valid JSON. Send them again as a JSON object."
    if c.get("problems"):  # v0.92.0
        from . import toolfix
        return toolfix.retry_note(c)
    try:
        return (await _tool(t, root, c["name"], args))[0]
    except (PathError, OSError) as err:
        return f"Error: {err}"


async def _dig(t: dict[str, Any], root: Path, question: str) -> str:
    """v0.74.2 side worker: answers a digging question in its own short chat with the model, so the file contents
    it reads never fill up the main task's memory. Only its answer comes back."""
    tools = [x for x in TOOLS if x["function"]["name"] in LOOK_TOOLS]
    msgs: list[dict[str, Any]] = [{"role": "system", "content": DIG}, {"role": "user", "content": question[:2000]}]
    event(t, "look", text=f"Side worker is looking into: {question[:120]}")
    ctx = llm.manager.status().get("ctx") or 16384
    for _ in range(DIG_STEPS):
        reply = await llm.manager.complete_tools([msgs[0], *_trim(msgs[1:], ctx)], tools, {**gen_params(), "think": False,
                                                                           "max_tokens": 1200, "many": True})
        text = re.sub(r"<think>.*?</think>", "", reply["content"], flags=re.S).strip()
        calls = [c for c in reply["tool_calls"] if c["name"] in LOOK_TOOLS][:MANY_LOOKS]
        if not calls:
            return text[:DIG_ANSWER] or "The side worker found nothing to say. Look yourself with read_file."
        msgs.append({"role": "assistant", "content": text,
                     "tool_calls": [{"id": c["id"], "type": "function",
                                     "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
                                    for c in calls]})
        for c in calls:
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": await _look(t, root, c)})
    msgs.append({"role": "user", "content": "Stop looking now and give your answer from what you have read."})
    reply = await llm.manager.complete_tools([msgs[0], *_trim(msgs[1:], ctx)], tools, {**gen_params(), "think": False,
                                                                       "max_tokens": 1200})
    text = re.sub(r"<think>.*?</think>", "", reply["content"], flags=re.S).strip()
    return text[:DIG_ANSWER] or "The side worker ran out of steps. Look yourself with read_file."


async def _tool(t: dict[str, Any], root: Path, name: str, args: dict[str, Any]) -> tuple[str, str]:
    """Do one tool call. Returns (result for the model, outcome: ok / fail / stop / end)."""
    if name == "look_into":
        question = str(args.get("question") or "").strip()
        if not question:
            return "Error: give the question to look into.", "fail"
        return await _dig(t, root, question), "ok"

    if name == "update_plan":
        steps = [{"text": str(s.get("text", ""))[:200], "done": bool(s.get("done")),
                  "doing": bool(s.get("doing")) and not bool(s.get("done"))}
                 for s in (args.get("steps") or []) if isinstance(s, dict) and str(s.get("text", "")).strip()][:20]
        before = sum(1 for x in t.get("plan") or [] if x.get("done"))
        t["plan"] = steps
        t["since_plan"] = 0
        if sum(1 for x in steps if x["done"]) > before:
            t["plan_moved"] = True  # v0.45.0: progress, so a long job may keep going past MAX_STEPS
        event(t, "plan", steps=steps)
        cur = current_step(steps)
        return ("Plan saved." + (f" Now on step {cur + 1}: {steps[cur]['text']}" if cur >= 0 else
                                 " Every step is done: check the build passes, then call finish.")), "ok"

    if name == "list_files":
        p = safe_path(root, args.get("path") or ".")
        if not p.is_dir():
            return f"Error: '{args.get('path')}' is not a folder.", "fail"
        items = [x for x in tree(root, 2000) if x["path"] == _rel(root, p) or x["path"].startswith(
            ("" if p == root.resolve() else _rel(root, p) + "/"))]
        lines = [("  " * x["depth"]) + x["path"] + ("/" + (" (build output, not listed)" if x.get("heavy") else "")
                                                     if x["dir"] else f"  ({x['size']} bytes)") for x in items[:300]]
        event(t, "look", text=f"Looked at the files in {_rel(root, p) if p != root.resolve() else 'the project'}")
        return ("\n".join(lines) + ("\n… (more files)" if len(items) > 300 else "")) or "(empty)", "ok"

    if name == "read_file":
        p = safe_path(root, args.get("path", ""))
        if not p.is_file():
            return f"Error: there is no file '{args.get('path')}'. Use list_files to see what exists.", "fail"
        data = p.read_bytes()[:MAX_FILE]
        if not _is_text(data):
            return f"'{args.get('path')}' is a binary file ({p.stat().st_size} bytes); it can't be read as text.", "ok"
        lines = data.decode(errors="replace").split("\n")
        a = max(1, int(args.get("from_line") or 1))
        b = min(len(lines), int(args.get("to_line") or (a + READ_LINES - 1)), a + READ_LINES - 1)
        body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(a, b + 1))
        more = f"\n… file has {len(lines)} lines; read more with from_line={b + 1}" if b < len(lines) else ""
        event(t, "look", text=f"Read {_rel(root, p)}" + (f" (lines {a}-{b})" if a > 1 or more else ""))
        return body + more, "ok"

    if name == "search":
        needle = str(args.get("text") or "")
        if not needle:
            return "Error: give some text to search for.", "fail"
        where = str(args.get("path") or "")
        hits: list[str] = []
        low = needle.lower()
        base = root
        pattern = ""
        if where:
            try:
                cand = safe_path(root, where)
                if cand.exists():
                    base = cand
                else:
                    pattern = where
            except PathError:
                pattern = where
        files = [base] if base.is_file() else [Path(b_) / f for b_, _, fs in _walk(base) for f in fs]
        for f in files:
            rel = _rel(root, f)
            if pattern and not fnmatch.fnmatch(rel, pattern) and not fnmatch.fnmatch(f.name, pattern):
                continue
            try:
                if f.stat().st_size > MAX_FILE:
                    continue
                data = f.read_bytes()
            except OSError:
                continue
            if not _is_text(data):
                continue
            for i, line in enumerate(data.decode(errors="replace").split("\n"), 1):
                if low in line.lower():
                    hits.append(f"{rel}:{i}: {line.strip()[:200]}")
                    if len(hits) >= 80:
                        break
            if len(hits) >= 80:
                break
        event(t, "look", text=f"Searched for “{needle[:60]}” ({len(hits)} found)")
        return "\n".join(hits) or "No matches.", "ok"

    if name in ("edit_file", "write_file"):
        rel = str(args.get("path") or "")
        p = safe_path(root, rel)
        rel = _rel(root, p)
        if p.is_dir():
            return f"Error: '{rel}' is a folder.", "fail"
        old = p.read_text(errors="replace") if p.is_file() else None
        if name == "edit_file":
            if old is None:
                return f"Error: there is no file '{rel}'. Use write_file to make a new file.", "fail"
            find = str(args.get("old_text") or "")
            if not find:
                return "Error: old_text is empty. Copy the exact lines to replace from read_file.", "fail"
            count = old.count(find)
            if count == 0:
                # a common small-model slip: line numbers from read_file copied along
                stripped = re.sub(r"(?m)^\s*\d+: ", "", find)
                if stripped != find and old.count(stripped) == 1:
                    find, count = stripped, 1
            if count == 0:
                return (f"Error: old_text was not found in {rel}. Read the file again and copy the lines exactly "
                        "(same spaces, no line numbers)."), "fail"
            if count > 1:
                return f"Error: old_text appears {count} times in {rel}. Include more lines so it is unique.", "fail"
            new = old.replace(find, str(args.get("new_text") or ""), 1)
            action = "edit"
        else:
            new = str(args.get("content") or "")
            action = "create" if old is None else "replace"
        if old == new:
            return "No change: the file already says that.", "ok"
        e = event(t, "change", path=rel, action=action, diff=_diff(rel, old or "", new),
                  state="auto" if t.get("allow_edits") else "pending", note="")
        if e["state"] == "pending":
            ans = await _wait_ok(t, e)
            if not ans.get("allow"):
                e["state"], e["note"] = "skipped", (ans.get("note") or "")[:500]
                save_task(t)
                return ("Ben skipped this change, so the file was NOT changed."
                        + (f" He said: {e['note']}" if e["note"] else " Ask him what he wants if unsure.")), "fail"
            e["state"] = "allowed"
            if ans.get("all_edits"):
                t["allow_edits"] = True
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(new)
        t["dirty"] = True  # v0.41.0: changed since the last passing build
        save_task(t)
        return f"Saved {rel}.", "ok"

    if name == "run":
        command = str(args.get("command") or "").strip()
        if not command:
            return "Error: the command is empty.", "fail"
        internet = bool(args.get("internet"))
        auto = (t.get("allow_runs") or (db.get_setting("code_auto_build", True) and coding.safe_build(command))) \
            and not internet
        e = event(t, "run", command=command[:4000], why=str(args.get("why") or "")[:300], internet=internet,
                  state="running" if auto else "pending", output="", exit=None, seconds=0)
        if not auto:
            ans = await _wait_ok(t, e)
            if not ans.get("allow"):
                e["state"], e["note"] = "skipped", (ans.get("note") or "")[:500]
                save_task(t)
                return ("Ben skipped this command, so it did NOT run."
                        + (f" He said: {e['note']}" if e["note"] else "")), "fail"
            if "internet" in ans:
                e["internet"] = internet = bool(ans["internet"])
            if ans.get("all_runs"):
                t["allow_runs"] = True
            e["state"] = "running"
            save_task(t)
        return await _run_command(t, e, command, internet)

    if name in ("web_search", "read_page"):
        what = str(args.get("query" if name == "web_search" else "url") or "").strip()
        if not what:
            return "Error: empty " + ("query." if name == "web_search" else "address."), "fail"
        e = event(t, "web", what=name, target=what[:500], state="running" if t.get("allow_web") else "pending",
                  results=[], text="")
        if e["state"] == "pending":
            ans = await _wait_ok(t, e)
            if not ans.get("allow"):
                e["state"], e["note"] = "skipped", (ans.get("note") or "")[:500]
                save_task(t)
                return ("Ben said no to this web lookup." + (f" He said: {e['note']}" if e["note"] else "")
                        + " Carry on without it."), "ok"
            if ans.get("all_web"):
                t["allow_web"] = True
            e["state"] = "running"
            save_task(t)
        try:
            if name == "web_search":
                hits = await websearch.search(what)
                e["results"] = hits
                e["state"] = "done"
                save_task(t)
                if not hits:
                    return "No results. Try other words.", "ok"
                return "\n\n".join(f"{i}. {h['title']}\n{h['url']}\n{h['snippet']}" for i, h in enumerate(hits, 1)), "ok"
            page = await websearch.read(what, limit=10000)
            e["text"] = page["title"] or page["url"]
            e["state"] = "done"
            save_task(t)
            return f"{page['title']}\n{page['url']}\n\n{page['text']}", "ok"
        except websearch.WebError as err:
            e["state"], e["note"] = "error", str(err)
            save_task(t)
            return f"Web error: {err}", "ok"

    if name == "ask":
        q = str(args.get("question") or "").strip() or "What should I do next?"
        event(t, "ask", text=q)
        return "Your question is shown to Ben. Wait for his answer.", "stop"

    if name == "finish":
        if t.get("dirty") and t.get("mode") != "talk" and _has_build(root) and int(t.get("gate", 0)) < 2:
            t["gate"] = int(t.get("gate", 0)) + 1  # v0.41.0: build before finishing (asked twice at most)
            event(t, "look", text="It wanted to finish before building, so Burrow asked it to run the build first")
            return coding.BUILD_FIRST, "ok"
        left = [st["text"] for st in t.get("plan") or [] if not st.get("done")]
        if left and t.get("mode") != "talk" and not t.get("plan_gate"):
            t["plan_gate"] = True  # v0.45.0: asked once; a second finish goes through (it may have a good reason)
            event(t, "look", text=f"Its plan still had {len(left)} step{'s' if len(left) > 1 else ''} open, so Burrow asked about them")
            return ("Your plan still has steps that aren't marked done:\n" + "\n".join(f"- {x}" for x in left)
                    + "\nDo them now. If a step isn't needed any more, call update_plan without it (or marked done), "
                    "then call finish again."), "ok"
        event(t, "done", text=str(args.get("summary") or "Done.").strip()[:3000])
        return "Finished.", "end"

    return f"Error: there is no tool called '{name}'. Use one of: " + ", ".join(x["function"]["name"] for x in TOOLS), "fail"


async def _run_command(t: dict[str, Any], e: dict[str, Any], command: str, internet: bool) -> tuple[str, str]:
    handle = sandbox.Run()
    _runs[t["id"]] = handle
    buf: list[str] = []
    last_save = [0.0]

    def on_output(chunk: str) -> None:
        buf.append(chunk)
        if _now() - last_save[0] > 1.0:
            e["output"] = sandbox.clean("".join(buf))[-OUTPUT_KEEP:]
            last_save[0] = _now()
            save_task(t)

    try:
        res = await sandbox.run(t["project_id"], command, internet=internet, on_output=on_output, handle=handle)
    except sandbox.SandboxError as err:
        e["state"], e["output"] = "error", str(err)
        save_task(t)
        return f"The sandbox couldn't run it: {err}", "stop" if err.code != "low_ram" else "stop"
    finally:
        _runs.pop(t["id"], None)
    text = sandbox.clean("".join(buf))
    e.update(output=text[-OUTPUT_KEEP:], exit=res["exit"], seconds=res["seconds"],
             state="stopped" if res.get("stopped") else "done")
    save_task(t)
    if res.get("stopped"):
        return "Ben stopped this command.", "stop"
    note = ""
    if res["timed_out"]:
        note = f"\nThe command hit the {sandbox.limits()['timeout_min']}-minute time limit and was stopped."
    elif res["oom"]:
        note = "\nThe command ran out of memory (the sandbox's memory cap) and was stopped."
    ok = res["exit"] == 0 and not res["timed_out"]
    if coding.is_build(command):
        if ok:
            t["dirty"], t["gate"] = False, 0  # v0.41.0: the build passed, so finishing is allowed
            e["built"] = True
        else:
            digest = coding.error_digest(text)
            if digest:
                e["errors"] = digest.count("\n- ") + 1
                return f"Exit code: {res['exit']}{note}\n{digest}\n\nOutput:\n{_short_output(text)}", "fail"
    return f"Exit code: {res['exit']}{note}\nOutput:\n{_short_output(text)}", "ok" if ok else "fail"


def _parse_args(raw: str) -> dict[str, Any] | None:
    raw = (raw or "").strip() or "{}"
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else None
    except ValueError:
        # some models wrap the JSON in ``` fences or add text after it
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                v = json.loads(m.group(0))
                return v if isinstance(v, dict) else None
            except ValueError:
                return None
    return None


async def work(t: dict[str, Any]) -> None:
    """The agent loop for one turn: runs until the model finishes, asks, gets stuck or is stopped."""
    root = project_root(t["project_id"])
    t["state"] = "running"
    save_task(t)
    fails = 0
    repeats: list[str] = []
    try:
        await ensure_model(t)
        t["model"] = llm.manager.status().get("model_name") or ""
        if _loader(root) and t.get("mode") != "talk":
            try:  # v0.41.0: today's API for this kind of mod (cached for a day; skipped when offline)
                await asyncio.wait_for(coding.starter(_loader(root)), 30)
            except Exception:  # noqa: BLE001
                pass
        t["plan_moved"] = False
        rounds = 1
        step = 0
        while True:
            if step >= MAX_STEPS * rounds:
                # v0.45.0 long jobs: the plan moved forward in this round, so it isn't going in circles: keep going
                if t.get("plan_moved") and rounds < LONG_ROUNDS and db.get_setting("code_long_jobs", True):
                    rounds += 1
                    t["plan_moved"] = False
                    plan = t.get("plan") or []
                    cur = current_step(plan)
                    event(t, "look", text=(f"Long job: still going, on step {cur + 1} of {len(plan)}" if cur >= 0
                                           else "Long job: still going"))
                else:
                    break
            step += 1
            ctx = llm.manager.status().get("ctx") or 16384
            msgs = [{"role": "system", "content": _system(t, root)}] + _trim(t["messages"], ctx)
            thinking = event(t, "thinking", text="Thinking…", chars=0)
            counter = [0, 0.0]

            def on_text(kind: str, text: str) -> None:
                counter[0] += len(text)
                if _now() - counter[1] > 1.0:
                    counter[1] = _now()
                    thinking["chars"] = counter[0]
                    save_task(t)

            if llm.manager.status()["state"] != "ready":
                await ensure_model(t)
            tools = [x for x in TOOLS if x["function"]["name"] in TALK_TOOLS] if t.get("mode") == "talk" else TOOLS
            reply = await llm.manager.complete_tools(msgs, tools, {**gen_params(), "many": True}, on_text=on_text)
            t["events"].remove(thinking)
            for i, ev in enumerate(t["events"]):
                ev["n"] = i
            if reply["reasoning"].strip():
                event(t, "thought", text=reply["reasoning"].strip()[-6000:])
            text = re.sub(r"<think>.*?</think>", "", reply["content"], flags=re.S).strip()
            calls = reply["tool_calls"]
            # One step at a time suits small models best. The exception (v0.74.2): several look-ups that change
            # nothing, asked for together, are all done in this one step instead of one model turn each.
            if len(calls) > 1 and all(c["name"] in LOOK_TOOLS for c in calls):
                calls = calls[:MANY_LOOKS]
            else:
                calls = calls[:1]
            t["messages"].append({"role": "assistant", "content": text,
                                  **({"tool_calls": [{"id": c["id"], "type": "function",
                                                      "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
                                                     for c in calls]} if calls else {})})
            if text:
                event(t, "say", text=text[:6000])
            if not calls:
                if reply["finish"] == "length":
                    event(t, "error", text="The model's answer got too long and was cut off. Type “carry on” to "
                                           "continue, or give it a smaller step.")
                t["state"] = "idle"
                save_task(t)
                return
            c = calls[0]
            args = _parse_args(c["arguments"])
            if t.get("mode") == "talk" and c["name"] not in TALK_TOOLS:
                result, outcome = ("You are in talk mode, so you can't change files or run commands yet. Write the "
                                   "plan with update_plan and ask Ben to press Start building."), "stop"
                event(t, "say", text="I'm ready to do that. Press **Start building** when you're happy with the plan.")
            elif args is None:
                result, outcome = (f"Error: the arguments for {c['name']} were not valid JSON. Send them again as "
                                   "a JSON object."), "fail"
            elif c.get("problems"):  # v0.92.0 (batch 18, 6): tell it what was wrong instead of running with gaps
                from . import toolfix
                result, outcome = toolfix.retry_note(c), "fail"
            else:
                try:
                    result, outcome = await _tool(t, root, c["name"], args)
                except PathError as err:
                    result, outcome = f"Error: {err}", "fail"
                except OSError as err:
                    result, outcome = f"Error: {err}", "fail"
            if c["name"] != "update_plan" and t.get("mode") != "talk":
                t["since_plan"] = int(t.get("since_plan", 0)) + 1
                if t["since_plan"] >= PLAN_NUDGE:  # v0.45.0: remind it where it is in the plan
                    t["since_plan"] = 0
                    result += plan_nudge(t)
            t["messages"].append({"role": "tool", "tool_call_id": c["id"], "content": result})
            for more in calls[1:]:
                t["messages"].append({"role": "tool", "tool_call_id": more["id"], "content": await _look(t, root, more)})
            save_task(t)
            if outcome == "end":
                t["state"] = "done"
                save_task(t)
                return
            if outcome == "stop":
                t["state"] = "idle"
                save_task(t)
                return
            key = c["name"] + (c["arguments"] or "")
            repeats = (repeats + [key])[-REPEAT_LIMIT:]
            fails = fails + 1 if outcome == "fail" and c["name"] in ("run", "edit_file", "write_file") else \
                (0 if outcome == "ok" and c["name"] == "run" else fails)
            if outcome == "fail" and c["name"] == "run" and "MAIN ERRORS" in result:
                # v0.41.0: a build that fails with DIFFERENT errors is progress (fix, build, next error...), not a loop
                sig = result.split("\n\nOutput:", 1)[0]
                if sig != t.get("last_errors"):
                    fails = 1
                t["last_errors"] = sig
            if len(repeats) == REPEAT_LIMIT and len(set(repeats)) == 1:
                event(t, "stuck", text=f"It did the same thing {REPEAT_LIMIT} times in a row, so I stopped it. "
                                       "Tell it what to try instead, or type “carry on”.")
                t["state"] = "idle"
                save_task(t)
                return
            if fails >= int(db.get_setting("code_fail_limit", FAIL_LIMIT)):
                event(t, "stuck", text=f"{fails} tries in a row didn't work, so I stopped it before it loops. Tell it "
                                       "what to try, paste a hint, or type “carry on” to let it keep trying.")
                t["state"] = "idle"
                save_task(t)
                return
        event(t, "stuck", text=f"It has taken {step} steps without finishing" + (" and its plan stopped moving forward"
                               if rounds < LONG_ROUNDS else "") + ". Type “carry on” to let it continue.")
        t["state"] = "idle"
        save_task(t)
    except asyncio.CancelledError:
        for ev in t["events"]:
            if ev.get("state") in ("pending", "running"):
                ev["state"] = "stopped"
        t["events"] = [ev for ev in t["events"] if ev["kind"] != "thinking"]
        for i, ev in enumerate(t["events"]):
            ev["n"] = i
        _close_open_calls(t, "Ben pressed Stop.")
        event(t, "error", text="Stopped.")
        t["state"] = "stopped"
        save_task(t)
    except llm.LoadError as err:
        t["events"] = [ev for ev in t["events"] if ev["kind"] != "thinking"]
        for i, ev in enumerate(t["events"]):
            ev["n"] = i
        msg = str(err)
        if err.code in ("no_tools",):
            msg = ("This model can't use tools, which the coding helper needs. Pick another model in Settings → "
                   "Coding helper (the recommended Coding model can). " + msg[:200])
        _close_open_calls(t, "The model stopped.")
        event(t, "error", text=msg)
        t["state"] = "error"
        save_task(t)
    except Exception as err:  # noqa: BLE001 - never leave a task looking busy forever
        t["events"] = [ev for ev in t["events"] if ev["kind"] != "thinking"]
        for i, ev in enumerate(t["events"]):
            ev["n"] = i
        _close_open_calls(t, "Something went wrong.")
        event(t, "error", text=f"Something went wrong: {err.__class__.__name__}: {str(err)[:300]}")
        t["state"] = "error"
        save_task(t)
    finally:
        _live.pop(t["id"], None)


def _close_open_calls(t: dict[str, Any], why: str) -> None:
    """Every tool call in the model's memory needs a result, or the next turn's prompt is malformed."""
    msgs = t["messages"]
    if msgs and msgs[-1]["role"] == "assistant" and msgs[-1].get("tool_calls"):
        for c in msgs[-1]["tool_calls"]:
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": why})


@config.on_loop
def start(t: dict[str, Any], text: str) -> None:
    running = busy()
    if running:
        raise HTTPException(409, "The coding helper is already working on a task. Stop it or wait for it to finish.")
    text = text.strip()
    if not text:
        raise HTTPException(400, "Type what you want first.")
    _close_open_calls(t, "No result.")
    t["plan_gate"] = False  # v0.45.0: a new message may ask about open plan steps again
    t["messages"].append({"role": "user", "content": text[:20000]})
    event(t, "you", text=text[:20000])
    _live[t["id"]] = t
    _jobs[t["id"]] = asyncio.create_task(work(t))


async def stop(tid: str) -> None:
    h = _runs.get(tid)
    if h:
        await h.stop()
    job = _jobs.get(tid)
    if job and not job.done():
        job.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(job), timeout=10)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
            pass


# ---------- starters (Ben pressed the button, so these may go online once) ----------

async def _newest_neoforge(version: str = "") -> str:
    """The newest NeoForge starter kit repo (NeoForgeMDKs/MDK-<version>-ModDevGradle). v0.84.1: with `version`
    (the Minecraft version the user named), that version's kit, else the closest one at or below it."""
    want = [version] if version else []
    exact: dict[str, str] = {}
    best: tuple[tuple[int, ...], str] | None = None
    async with httpx.AsyncClient(timeout=20, headers={"Accept": "application/vnd.github+json"}) as c:
        for page in (1, 2, 3):
            r = await c.get(f"https://api.github.com/orgs/{STARTERS['neoforge']['org']}/repos",
                            params={"per_page": 100, "page": page})
            if r.status_code != 200:
                break
            data = r.json()
            for repo in data:
                m = re.fullmatch(r"MDK-([\d.]+)-ModDevGradle", repo.get("name", ""))
                if m and not repo.get("archived"):
                    exact[m.group(1)] = repo["clone_url"]
                    v = tuple(int(x) for x in m.group(1).split(".") if x.isdigit())
                    if best is None or v > best[0]:
                        best = (v, repo["clone_url"])
            if len(data) < 100:
                break
    for w in want:
        if w in exact:
            return exact[w]
    if version and exact:
        # v0.84.1 (Ben: 26.1.2 got the 26.4 beta kit): no kit for that exact version, so the closest one at or below
        # it, same line first (26.1.x), never a newer Minecraft than the user's
        def key(v: str) -> tuple[int, ...]:
            return tuple(int(x) for x in v.split(".") if x.isdigit())
        mine = key(version)
        older = [v for v in exact if key(v) <= mine]
        same = [v for v in older if key(v)[:2] == mine[:2]]
        pick = max(same or older, key=key, default="")
        if pick:
            return exact[pick]
    if not best:
        raise sandbox.SandboxError("Couldn't find NeoForge's newest starter kit on GitHub. Are you online?")
    return best[1]


async def setup_starter(t: dict[str, Any], starter: str) -> None:
    """Copy a Minecraft starter into the new project (a command in the sandbox, online for this one command)."""
    try:
        t["state"] = "running"
        save_task(t)
        url = STARTERS[starter].get("repo") or await _newest_neoforge()
        cmd = (f"git clone --depth 1 {url} /tmp/starter && cp -a /tmp/starter/. . && rm -rf .git && "
               "git init -q && git add -A && git commit -qm 'Starter' && echo 'Starter copied.' && ls")
        e = event(t, "run", command=cmd, why=f"Copy the {STARTERS[starter]['label']} starter from GitHub",
                  internet=True, state="running", output="", exit=None, seconds=0)
        result, outcome = await _run_command(t, e, cmd, True)
        if outcome == "ok":
            event(t, "done", text="The starter is ready. Tell me what to build, for example: “Add a ruby item with "
                                  "its own texture, then build the mod.” The first build downloads Minecraft's "
                                  "files, so it asks for internet and takes a while.")
            t["state"] = "done"
        else:
            event(t, "error", text="Copying the starter didn't work. Check your internet and press Try again, or "
                                   "start from an empty folder.")
            t["state"] = "error"
        t["messages"] = [{"role": "user", "content": f"(Burrow set up this project from the {STARTERS[starter]['label']} "
                                                     f"starter.)"},
                         {"role": "assistant", "content": "The starter files are in place."}]
    except (sandbox.SandboxError, httpx.HTTPError) as err:
        event(t, "error", text=str(err))
        t["state"] = "error"
    except asyncio.CancelledError:
        t["state"] = "stopped"
    finally:
        save_task(t)
        _live.pop(t["id"], None)


# ---------- API ----------

class NewProject(BaseModel):
    name: str = Field("", max_length=80)
    starter: str = "empty"


class Rename(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)


class Say(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)
    mode: str = "build"


class StartTalk(BaseModel):
    text: str = Field(..., min_length=1, max_length=20000)
    name: str = Field("", max_length=80)
    burrow_project: str | None = Field(None, max_length=64)
    web: bool | None = None


class FromChat(BaseModel):
    build: bool = False  # v0.41.0: "Build and check": set up, write the files, build and fix until it compiles
    conversation_id: str = Field(..., max_length=64)
    message_id: str | None = Field(None, max_length=64)
    test: bool = False  # v0.52.0: after a passing build, test the mod in Minecraft (desktop app)


class Answer(BaseModel):
    event: int
    allow: bool
    note: str = Field("", max_length=2000)
    internet: bool | None = None
    all_edits: bool = False
    all_web: bool = False
    all_runs: bool = False


@router.get("/api/code/status")
async def code_status() -> dict[str, Any]:
    m = pick_model()
    return {"sandbox": await sandbox.status(), "model": {"id": m["id"], "name": m["name"]} if m else None,
            "busy": busy(), "starters": [{"id": k, "label": v["label"], "about": v["about"]} for k, v in STARTERS.items()],
            "limits": sandbox.limits()}


@router.post("/api/code/sandbox/setup")
async def code_setup() -> dict[str, Any]:
    if not sandbox.can_setup():
        raise HTTPException(409, "Burrow can't reach Docker, so it can't set up the sandbox.")
    if not sandbox.setup.running:
        config.background(sandbox.setup.build())
    return sandbox.setup.status()


@router.get("/api/code/projects")
def code_projects(burrow_project: str = "") -> list[dict[str, Any]]:
    out = list_projects()
    return [p for p in out if p.get("burrow_project") == burrow_project] if burrow_project else out


@router.post("/api/code/projects")
async def code_new_project(body: NewProject) -> dict[str, Any]:
    if body.starter not in STARTERS:
        raise HTTPException(400, "Unknown starter.")
    meta = new_project(body.name or STARTERS[body.starter]["label"], body.starter)
    out: dict[str, Any] = {"project": meta, "task": None}
    if body.starter in ("fabric", "neoforge"):
        st = await sandbox.status()
        if not st["ready"]:
            raise HTTPException(409, st["note"] or "The sandbox isn't ready yet.")
        if busy():
            raise HTTPException(409, "The coding helper is busy with another task. Wait for it or stop it first.")
        t = new_task(meta["id"], f"Set up {STARTERS[body.starter]['label']}")
        _live[t["id"]] = t
        _jobs[t["id"]] = asyncio.create_task(setup_starter(t, body.starter))
        out["task"] = t["id"]
    return out


@router.post("/api/code/projects/upload")
async def code_upload(request: Request, name: str = "Uploaded project") -> dict[str, Any]:
    data = await request.body()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "That ZIP is bigger than 300 MB.")
    meta = new_project(name, "zip")
    try:
        n = await asyncio.to_thread(unzip_into, data, project_root(meta["id"]))
    except Exception:
        shutil.rmtree(project_root(meta["id"]), ignore_errors=True)
        _meta_path(meta["id"]).unlink(missing_ok=True)
        raise
    return {"project": meta, "files": n}


@router.get("/api/code/projects/{pid}")
def code_project(pid: str) -> dict[str, Any]:
    meta = get_project(pid)
    root = project_root(pid)
    return {**meta, "tasks": list_tasks(pid), "files": tree(root), "jars": jars(root)}


@router.patch("/api/code/projects/{pid}")
def code_rename(pid: str, body: Rename) -> dict[str, Any]:
    meta = get_project(pid)
    meta["name"] = body.name.strip()
    _write_json(_meta_path(pid), meta)
    return meta


@router.delete("/api/code/projects/{pid}")
async def code_delete(pid: str, confirm: str = "") -> dict[str, bool]:
    get_project(pid)
    if confirm != "delete":
        raise HTTPException(400, "Deleting a project needs confirm=delete.")
    for t in list_tasks(pid):
        await stop(t["id"])
        _task_path(t["id"]).unlink(missing_ok=True)
    await asyncio.to_thread(shutil.rmtree, project_root(pid), True)
    _meta_path(pid).unlink(missing_ok=True)
    return {"ok": True}


@router.get("/api/code/projects/{pid}/file")
def code_file(pid: str, path: str, download: bool = False) -> Response:
    get_project(pid)
    root = project_root(pid)
    try:
        p = safe_path(root, path)
    except PathError as e:
        raise HTTPException(400, str(e)) from e
    if not p.is_file():
        raise HTTPException(404, "No such file.")
    if download:
        return FileResponse(p, filename=p.name, media_type="application/octet-stream")
    data = p.read_bytes()[:MAX_FILE]
    if not _is_text(data):
        mime = mimetypes.guess_type(p.name)[0] or ""
        if mime.startswith("image/") and mime != "image/svg+xml":
            return Response(data, media_type=mime)
        return Response(json.dumps({"binary": True, "size": p.stat().st_size}), media_type="application/json")
    return Response(json.dumps({"text": data.decode(errors="replace"), "size": p.stat().st_size}),
                    media_type="application/json")


@router.get("/api/code/projects/{pid}/preview")
def code_preview(pid: str, path: str) -> dict[str, str]:
    get_project(pid)
    root = project_root(pid)
    try:
        p = safe_path(root, path)
    except PathError as e:
        raise HTTPException(400, str(e)) from e
    if not p.is_file() or p.suffix.lower() not in (".html", ".htm", ".svg"):
        raise HTTPException(400, "Only .html and .svg files can be previewed.")
    return {"html": _inline(root, p, p.read_text(errors="replace")), "kind": "svg" if p.suffix.lower() == ".svg" else "html"}


@router.get("/api/code/projects/{pid}/zip")
async def code_zip(pid: str) -> FileResponse:
    meta = get_project(pid)
    path = await asyncio.to_thread(zip_project, project_root(pid), meta["name"])
    return FileResponse(path, media_type="application/zip", filename=f"{meta['name']}.zip",
                        background=BackgroundTask(shutil.rmtree, path.parent, True))


@router.post("/api/code/projects/{pid}/tasks")
async def code_new_task(pid: str, body: Say) -> dict[str, Any]:
    get_project(pid)
    if busy():
        raise HTTPException(409, "The coding helper is already working on a task. Stop it or wait for it to finish.")
    t = new_task(pid, body.text.split("\n")[0], body.mode)
    start(t, body.text)
    touch_project(pid)
    return {"id": t["id"]}


def _name_from(text: str) -> str:
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    name = " ".join(words[:6])
    return (name[:60] + ("…" if len(words) > 6 else "")) or "New project"


def _talk(text: str, name: str, burrow_project: str | None, web: bool | None) -> dict[str, Any]:
    if busy():
        raise HTTPException(409, "The coding helper is already working on a task. Stop it or wait for it to finish.")
    meta = new_project(name or _name_from(text), "empty", burrow_project)
    t = new_task(meta["id"], _name_from(text), "talk")
    if web is not None:
        t["allow_web"] = bool(web)
        save_task(t)
    start(t, text)
    return {"project": meta, "task": t["id"]}


@router.post("/api/code/start")
async def code_start(body: StartTalk) -> dict[str, Any]:
    """Start a new code project with a conversation (talk first, build when you're ready)."""
    return _talk(body.text, body.name, body.burrow_project, body.web)


@router.post("/api/code/from-chat")
async def code_from_chat(body: FromChat) -> dict[str, Any]:
    """"Build this in Code" under a chat reply: a new code project, linked to the chat's Burrow project, that starts
    by talking through what the reply described."""
    conv = db.get_conversation(body.conversation_id)
    if not conv:
        raise HTTPException(404, "No such chat.")
    msgs = [m for m in db.list_messages(conv["id"]) if m["role"] in ("user", "assistant")]
    pick = next((m for m in msgs if m["id"] == body.message_id), None) if body.message_id else None
    if pick:
        context = pick["content"]
        before = [m for m in msgs if m["created_at"] <= pick["created_at"]][-4:-1]
    else:
        context, before = "", msgs[-4:]
    lines = [f"{'Me' if m['role'] == 'user' else 'AI'}: {m['content'][:1500]}" for m in before]
    if body.build:
        return await _build_from_chat(conv, context or "\n\n".join(lines), lines, pick["id"] if pick else "",
                                      body.test)
    text = (f"I'd like to build this. It comes from my chat “{conv['title']}”.\n\n"
            + ("Earlier in the chat:\n" + "\n\n".join(lines) + "\n\n" if lines else "")
            + (f"The part to build:\n{context[:8000]}\n\n" if context else "")
            + "Let's talk it through first: what do you need to know?")
    return _talk(text, conv["title"][:60], conv.get("project_id"), None)


BUILD_ASK = """Build this for real and make sure it compiles. It comes from my chat “{title}”.
{setup}
1. Look at the project first (list_files, read the main files). Keep the starter's versions and build setup.
2. Write the code from the answer below into the project, fixed to fit it: ONE id and ONE Java package used
   everywhere (rename the starter's example id, package and class to the mod's own), today's API (see CURRENT API in
   your instructions), every file in the right folder, everything registered. Make simple 16x16 textures with a
   python3 Pillow script if the answer needs textures.
3. Run the build, read the errors, fix them, and repeat until the build passes.
4. Then finish: say in plain words what you made and where the built file is.
{earlier}The answer to build:
{answer}"""


async def _build_from_chat(conv: dict[str, Any], answer: str, lines: list[str], mid: str = "",
                           test: bool = False) -> dict[str, Any]:
    """"Build and check" under a chat reply (v0.41.0): a new code project from the right starter, then the helper
    writes the reply's files, runs the real build and fixes the errors until it compiles. v0.52.0: it stays in the
    chat (a card under the reply shows its checklist), file changes in the new project need no OK, and with `test`
    a Minecraft mod is opened in the game after it builds."""
    if busy():
        raise HTTPException(409, "The coding helper is already working on a task. Stop it or wait for it to finish.")
    starter = coding.minecraft(answer + " " + " ".join(lines))
    st = await sandbox.status()
    if not st["ready"]:
        raise HTTPException(409, st["note"] or "The sandbox isn't ready yet. Open the Code page and press Set up.")
    meta = new_project(conv["title"][:60] or "From chat", starter or "empty", conv.get("project_id"))
    t = new_task(meta["id"], "Build and check", "build")
    t["allow_edits"] = True  # a brand-new project made for this: writing its files needs no OK
    t["from_chat"] = {"conversation_id": conv["id"], "message_id": mid}
    t["test_after"] = bool(test and starter)
    save_task(t)
    if mid:  # the chat remembers which reply was built, so its card shows up again later
        s = conv.get("settings") or {}
        builds = {**(s.get("builds") or {}), mid: {"task": t["id"], "project": meta["id"], "test": t["test_after"]}}
        db.update_conversation(conv["id"], {"settings": {**s, "builds": builds}})
    setup = (f"The project folder has the official {STARTERS[starter]['label']} starter in it." if starter else
             "The project folder is empty: set it up first (the official starter for this kind of project if there is one).")
    text = BUILD_ASK.format(title=conv["title"], setup=setup, answer=answer[:12000],
                            earlier=("Earlier in the chat:\n" + "\n\n".join(lines) + "\n\n") if lines else "")
    _live[t["id"]] = t
    _jobs[t["id"]] = asyncio.create_task(_starter_then_build(t, starter, text))
    return {"project": meta, "task": t["id"]}


async def _starter_then_build(t: dict[str, Any], starter: str, text: str) -> None:
    if starter:
        await setup_starter(t, starter)
        if t.get("state") in ("error", "stopped"):
            return
    _close_open_calls(t, "No result.")
    t["mode"] = "build"
    t["messages"].append({"role": "user", "content": text})
    event(t, "you", text="Build the answer from the chat and fix it until it compiles.")
    _live[t["id"]] = t
    await work(t)
    if t.get("test_after") and t.get("state") == "done" and not t.get("dirty"):
        _after[t["id"]] = asyncio.create_task(_test_in_game(t))  # runs once this job has ended (one job at a time)


_after: dict[str, asyncio.Task] = {}


async def _test_in_game(t: dict[str, Any]) -> None:
    """v0.52.0: the build passed, so open Minecraft with the mod (mctest reads the log and fixes a crash)."""
    from . import mctest
    ok, why = mctest.allowed()
    if not ok:
        event(t, "look", text=why)
        return
    for _ in range(40):  # wait for this job itself to end
        if not busy():
            break
        await asyncio.sleep(0.25)
    try:
        await mctest.start(t["project_id"])
        t["tested"] = True
        event(t, "look", text="Built. Now opening Minecraft with the mod to test it.")
    except HTTPException as e:
        event(t, "look", text=f"Built, but couldn't open Minecraft: {e.detail}")


@router.post("/api/code/tasks/{tid}/build")
async def code_build(tid: str) -> dict[str, Any]:
    """"Start building": the talk turns into work, carrying on from the conversation and its plan."""
    t = load_task(tid)
    if t["state"] in ("running", "waiting_ok") and tid in _live:
        raise HTTPException(409, "It's still answering. Wait for it, or press Stop first.")
    t["mode"] = "build"
    save_task(t)
    start(t, "Good, let's build it. Follow the plan, one step at a time.")
    return {"ok": True}


@router.get("/api/code/tasks/{tid}")
def code_task(tid: str, rev: int = -1) -> dict[str, Any]:
    t = load_task(tid)
    if rev == t.get("rev"):
        return {"changed": False, "rev": rev}
    return {"changed": True, **{k: v for k, v in t.items() if k != "messages"}}


@router.post("/api/code/tasks/{tid}/say")
async def code_say(tid: str, body: Say) -> dict[str, Any]:
    t = load_task(tid)
    if t["state"] in ("running", "waiting_ok") and tid in _live:
        raise HTTPException(409, "It's still working. Wait for it, or press Stop first.")
    start(t, body.text)
    touch_project(t["project_id"])
    return {"ok": True}


def resume_text(t: dict[str, Any]) -> str:
    """v0.50: the message that picks a stopped job up from its checklist (after a restart, Stop, or running out of
    steps). The files are the truth, so it looks again instead of trusting what it remembers."""
    plan = t.get("plan") or []
    cur = current_step(plan)
    changed = list(dict.fromkeys(e["path"] for e in t.get("events") or [] if e.get("kind") == "change" and e.get("path")
                                 and e.get("state") in ("allowed", "auto", "done")))[-15:]
    lines = ["Pick up where you left off. This job was stopped before it was finished.", "", "Your plan:", plan_text(t)]
    if changed:
        lines += ["", "Files you already changed: " + ", ".join(changed)]
    if cur >= 0:
        lines += ["", f"Carry on from step {cur + 1}: {plan[cur]['text']}. Don't redo the steps marked done. Look at the "
                  "files you need again first (they are the truth, your memory of them may be out of date), then keep "
                  "going and mark each step done with update_plan."]
    else:
        lines += ["", "Every step is marked done. Check that the work really is finished (build it if it can be built), "
                  "then call finish."]
    return "\n".join(lines)


@router.post("/api/code/tasks/{tid}/resume")
async def code_resume(tid: str) -> dict[str, Any]:
    t = load_task(tid)
    if t["state"] in ("running", "waiting_ok") and tid in _live:
        raise HTTPException(409, "It's still working.")
    if not t.get("plan"):
        raise HTTPException(409, "This job has no checklist to pick up from. Type what to do next instead.")
    if t.get("mode") == "talk":
        raise HTTPException(409, "This is still a talk. Press Start building first.")
    cur = current_step(t["plan"])
    for i, st in enumerate(t["plan"]):
        st["doing"] = i == cur
    start(t, resume_text(t))
    touch_project(t["project_id"])
    return {"ok": True, "step": cur + 1}


@router.post("/api/code/tasks/{tid}/answer")
async def code_answer(tid: str, body: Answer) -> dict[str, Any]:
    fut = _waits.get(f"{tid}:{body.event}")
    if not fut or fut.done():
        raise HTTPException(409, "That step isn't waiting for an answer any more.")
    fut.set_result(body.model_dump())
    return {"ok": True}


@router.post("/api/code/tasks/{tid}/stop")
async def code_stop(tid: str) -> dict[str, Any]:
    load_task(tid)
    await stop(tid)
    return {"ok": True}


@router.post("/api/code/tasks/{tid}/trust")
def code_trust(tid: str, body: dict[str, bool]) -> dict[str, Any]:
    """The "allow all changes / commands for this task" switches."""
    t = load_task(tid)
    for k in ("allow_edits", "allow_runs", "allow_web"):
        if k in body:
            t[k] = bool(body[k])
    save_task(t)
    return {k: t.get(k, False) for k in ("allow_edits", "allow_runs", "allow_web")}


@router.delete("/api/code/tasks/{tid}")
async def code_delete_task(tid: str) -> dict[str, bool]:
    load_task(tid)
    await stop(tid)
    _task_path(tid).unlink(missing_ok=True)
    return {"ok": True}


# ---------- the helper's own settings (Code page → Helper settings) ----------

SETTINGS = {"code_model": "auto", "code_ctx": 32768, "code_mem_mb": 0, "code_timeout_min": 20,
            "code_fail_limit": FAIL_LIMIT, "code_think": True, "code_instructions": "",
            "code_web_default": False, "coding_mode": True, "code_self_check": True, "code_auto_build": True,
            "code_long_jobs": True, "page_check": True, "three_looks": True}


class CodeSettings(BaseModel):
    code_model: str | None = Field(None, max_length=200)
    code_ctx: int | None = Field(None, ge=8192, le=131072)
    code_mem_mb: int | None = Field(None, ge=0, le=65536)
    code_timeout_min: int | None = Field(None, ge=1, le=120)
    code_fail_limit: int | None = Field(None, ge=1, le=20)
    code_think: bool | None = None
    code_web_default: bool | None = None
    coding_mode: bool | None = None       # v0.41.0: coding mode in chats
    code_self_check: bool | None = None   # v0.41.0: re-read code before it's shown
    code_auto_build: bool | None = None   # v0.41.0: plain build commands run without asking
    code_long_jobs: bool | None = None    # v0.45.0: keep going past the step limit while the plan moves forward
    page_check: bool | None = None        # v0.96.0: web pages checked at phone and PC size
    three_looks: bool | None = None       # v0.97.0: three looks to pick from before a new page
    code_instructions: str | None = Field(None, max_length=4000)


@router.get("/api/code/settings")
def code_settings() -> dict[str, Any]:
    out = {k: db.get_setting(k, v) for k, v in SETTINGS.items()}
    out["models"] = [{"id": m["id"], "name": m["name"]} for m in db.list_models() if m["kind"] == "llm"]
    b = jobswitch.builder()
    out["auto_name"] = b["name"] if b else ""
    from . import mctest
    out["test_in_game"] = mctest.allowed()[0]  # v0.52.0: Minecraft can be opened on this computer
    return out


@router.put("/api/code/settings")
def put_code_settings(s: CodeSettings) -> dict[str, Any]:
    for k, v in s.model_dump(exclude_none=True).items():
        if k == "code_model" and v != "auto":
            m = db.get_model(v)
            if not m or m["kind"] != "llm":
                raise HTTPException(400, "That model isn't installed.")
        db.set_setting(k, v)
    return code_settings()
