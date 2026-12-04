"""Play a story as a visual novel (v0.38.0).

Export → "Visual novel (.html)" turns a story chat (or every chat of a project, as chapters) into ONE file that plays
like a visual novel game in any browser, with no internet and nothing to install:
- the story's pictures are the backgrounds, changing where each picture was in the story,
- characters stand on the stage, cut out of their portrait or their story pictures (cutout.py, on the processor;
  when that tool is missing they stand in a framed card),
- a name plate shows who speaks (found from the quote marks and names in each paragraph),
- every Retry the story kept becomes a real choice: at the place where the story split, the player picks which way
  to go (the same paths as the Story map),
- optional voices (Kokoro, on the processor) read each line, in each character's own voice,
- music: ``music`` in the file's data ({chapter conv id: data URL}) plays under its chapter.

The player itself is assets/novel_player.html (plain HTML, CSS and JavaScript, no outside files). The story goes in
as JSON, pictures and sounds as data: URLs, so the one file is the whole game.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import config, db

router = APIRouter()

NOVELS_DIR = config.DATA_DIR / "novels"
PLAYER = Path(__file__).parent / "assets" / "novel_player.html"
LINE_MAX = 320
MAX_LINES = 6000
MAX_SPRITES = 16
QUOTES = "\"“”«»「」"
COLORS = ["#f2a65a", "#7fb8e6", "#e57fa6", "#8fd18a", "#c49cf0", "#f0d264", "#6fd3c7", "#f08a7a"]

_jobs: dict[str, dict[str, Any]] = {}


# ---------------- text ----------------

STRIP_BLOCKS = re.compile(r"<(choices|options|artifact|think)\b[\s\S]*?(?:</\1\s*>|$)", re.I)


def clean(text: str) -> str:
    text = STRIP_BLOCKS.sub("", text or "")
    text = re.sub(r"<[^>\n]{1,200}>", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__|\*|_|~~|`|^#+\s*|^>\s*)", "", text, flags=re.M)
    return text


def split_lines(text: str) -> list[str]:
    out = []
    for para in re.split(r"\n\s*\n|\n(?=[\"“])", clean(text)):
        para = re.sub(r"\s+", " ", para).strip()
        if not para or re.fullmatch(r"[-*_=~. ]+", para):
            continue
        while len(para) > LINE_MAX:  # long paragraphs become a few screens, cut at a sentence end
            cut = max((m.end() for m in re.finditer(r"[.!?…][\"”’)]?\s", para[:LINE_MAX])), default=0)
            if cut < LINE_MAX // 3:
                cut = para.rfind(" ", 0, LINE_MAX) + 1 or LINE_MAX
            out.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            out.append(para)
    return out


def speaker(line: str, names: list[str]) -> str:
    """Who says this line: the cast name nearest the first quote mark ('' = narration)."""
    q = next((i for i, ch in enumerate(line) if ch in QUOTES), -1)
    if q < 0 or not names:
        return ""
    best, dist = "", 10_000
    for n in names:
        for m in re.finditer(rf"(?<![\w]){re.escape(n)}(?![\w])", line):
            # inside the quote marks is someone being spoken to, not the speaker
            inside = sum(1 for ch in line[:m.start()] if ch in QUOTES) % 2 == 1
            d = abs(m.start() - q) + (400 if inside else 0)
            if d < dist:
                best, dist = n, d
    return best if dist < 400 else ""


# ---------------- the story as scenes ----------------

def _pictures(cid: str) -> dict[str, dict[int, str]]:
    """{message id: {picture number: first image id}} for finished pictures, also on saved paths."""
    from . import pictures
    out: dict[str, dict[int, str]] = {}
    with db.tx() as conn:
        rows = conn.execute("SELECT * FROM message_pictures WHERE conversation_id = ? ORDER BY created_at, idx",
                            (cid,)).fetchall()
    for r in rows:
        p = pictures._row(r)
        if p["state"] == "done" and p["image_ids"]:
            out.setdefault(p["message_id"], {})[p["idx"]] = p["image_ids"][0]
    return out


def _cast(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """Everyone who can stand on the stage: saved characters in the chat, then people the AI made up."""
    from . import keeper, pictures
    ids: list[str] = []
    if conv.get("character_id"):
        ids.append(conv["character_id"])
    ids += list((conv.get("settings") or {}).get("group") or [])
    if conv.get("project_id"):
        ids += list((db.get_project(conv["project_id"]) or {}).get("character_ids") or [])
    cast = []
    for i in dict.fromkeys(ids):
        c = db.get_character(i)
        if c:
            cast.append({"name": c["name"], "character_id": c["id"], "portrait": c.get("portrait") or ""})
    have = {c["name"].lower() for c in cast}
    for n in list(pictures.chat_looks(conv)) + [p["name"] for p in keeper.sheet(conv)["people"]]:
        if n.lower() not in have and len(n) <= 40:
            cast.append({"name": n, "character_id": "", "portrait": ""})
            have.add(n.lower())
    return cast


def _first_words(text: str, n: int = 90) -> str:
    t = re.sub(r"\s+", " ", clean(text)).strip()
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"


def choice_labels(options: list[list[dict[str, Any]]]) -> list[str]:
    """A button label per way the story can go: the first message where that way differs from the others."""
    out = []
    for k, branch in enumerate(options):
        others = [o for j, o in enumerate(options) if j != k]
        label = ""
        for i, m in enumerate(branch[:8]):
            mine = _first_words(m["content"])
            if mine and all(i >= len(o) or _first_words(o[i]["content"]) != mine for o in others):
                label = mine
                break
        out.append(label or f"Way {k + 1}")
    return out


class Builder:
    def __init__(self, mine: bool) -> None:
        self.mine = mine
        self.nodes: dict[str, dict[str, Any]] = {}
        self.images: dict[str, str] = {}  # image id -> key used in the file
        self.used_names: set[str] = set()
        self.lines = 0

    def _node(self) -> str:
        nid = f"n{len(self.nodes)}"
        self.nodes[nid] = {"lines": [], "next": None, "choices": []}
        return nid

    def _add_message(self, nid: str, m: dict[str, Any], pics: dict[str, dict[int, str]], names: list[str],
                     speakers: dict[str, str]) -> None:
        from .pictures import TAG_RE
        lines = self.nodes[nid]["lines"]
        if self.lines >= MAX_LINES:
            return
        if m["role"] == "user":
            if self.mine:
                for t in split_lines(m["content"]):
                    lines.append({"who": "You", "text": t, "mine": True})
                    self.lines += 1
            return
        mp = pics.get(m["id"], {})
        group_speaker = speakers.get(m.get("speaker") or "", "")
        pos, i = 0, 0
        content = m["content"]
        parts: list[tuple[str, str]] = []
        for tag in TAG_RE.finditer(content):
            parts.append(("text", content[pos:tag.start()]))
            if i in mp:
                parts.append(("bg", mp[i]))
            i += 1
            pos = tag.end()
        parts.append(("text", content[pos:]))
        for kind, val in parts:
            if kind == "bg":
                self.images.setdefault(val, f"i{len(self.images)}")
                lines.append({"bg": self.images[val]})
                continue
            for t in split_lines(val):
                who = speaker(t, names) or (group_speaker if any(q in t for q in QUOTES) else "")
                if who:
                    self.used_names.add(who)
                lines.append({"who": who, "text": t})
                self.lines += 1

    def add_path(self, msgs: list[dict[str, Any]], by_anchor: dict[str, list[dict[str, Any]]],
                 pics: dict[str, dict[int, str]], names: list[str], speakers: dict[str, str], seen: set[str],
                 depth: int = 0) -> str:
        """The messages as linked scenes; where a saved path split off after a message, the scene ends in a choice."""
        start = cur = self._node()
        for k, m in enumerate(msgs):
            self._add_message(cur, m, pics, names, speakers)
            forks = [v for v in by_anchor.get(m["id"], []) if v["id"] not in seen] if depth < 8 else []
            rest = msgs[k + 1:]
            if forks and rest:
                for v in forks:
                    seen.add(v["id"])
                options = [rest] + [v["messages"] for v in forks]
                for branch, label in zip(options, choice_labels(options)):
                    to = self.add_path(branch, by_anchor, pics, names, speakers, seen, depth + 1)
                    self.nodes[cur]["choices"].append({"label": label, "to": to})
                return start
        return start


def story_data(kind: str, oid: str, *, mine: bool = True, branches: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
    """The novel's data (without pictures) and the extras needed to fill them in: image ids and sprite sources."""
    from .comic import _convs
    from .storymap import _versions
    title, convs = _convs(kind, oid)
    b = Builder(mine)
    chapters = []
    cast_all: dict[str, dict[str, Any]] = {}
    for conv in convs:
        cid = conv["id"]
        msgs = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant") and m["content"].strip()]
        if not msgs:
            continue
        versions = _versions(cid) if branches else []
        by_anchor: dict[str, list[dict[str, Any]]] = {}
        for v in versions:
            v["messages"] = [m for m in v["messages"] if (m.get("content") or "").strip()]
            if v["messages"]:
                by_anchor.setdefault(v["anchor"], []).append(v)
        cast = _cast(conv)
        for c in cast:
            cast_all.setdefault(c["name"].lower(), {**c, "conv": cid})
        names = sorted({c["name"] for c in cast}, key=len, reverse=True)
        speakers = {c["character_id"]: c["name"] for c in cast if c["character_id"]}
        start = b.add_path(msgs, by_anchor, _pictures(cid), names, speakers, set())
        chapters.append({"title": conv.get("title") or "Chapter", "start": start, "conv": cid})
    if not chapters:
        raise HTTPException(409, "This story has no messages yet.")
    # chapters follow each other: every scene without a next step or choice goes on to the next chapter
    for a, nxt in zip(chapters, chapters[1:]):
        for nid in _reachable(b.nodes, a["start"]):
            node = b.nodes[nid]
            if not node["choices"] and node["next"] is None:
                node["next"] = nxt["start"]
        b.nodes[nxt["start"]]["lines"].insert(0, {"chapter": nxt["title"]})
    if len(chapters) > 1:
        b.nodes[chapters[0]["start"]]["lines"].insert(0, {"chapter": chapters[0]["title"]})
    cast_out = {}
    for i, (k, c) in enumerate(cast_all.items()):
        if c["name"] in b.used_names:
            cast_out[c["name"]] = {"color": COLORS[i % len(COLORS)], "sprite": ""}
    data = {"title": title, "start": chapters[0]["start"], "nodes": b.nodes, "chapters": chapters,
            "cast": cast_out, "images": {}, "voices": {}, "music": {}, "made": time.strftime("%Y-%m-%d")}
    extras = {"image_ids": dict(b.images), "cast": {n: cast_all[n.lower()] for n in cast_out}}
    return data, extras


def _reachable(nodes: dict[str, Any], start: str) -> list[str]:
    seen, todo = [], [start]
    while todo:
        n = todo.pop()
        if n in seen or n not in nodes:
            continue
        seen.append(n)
        todo += [c["to"] for c in nodes[n]["choices"]]
        if nodes[n]["next"]:
            todo.append(nodes[n]["next"])
    return seen


# ---------------- pictures, characters, voices ----------------

def _data_url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def _gallery_path(iid: str) -> Path | None:
    im = db.get_image(iid)
    if not im:
        return None
    p = config.GALLERY_DIR / im["file"]
    return p if p.exists() else None


def sprite_source(person: dict[str, Any]) -> str:
    """The picture a character stands in: their portrait, else the newest finished story picture of just them."""
    if person.get("portrait") and _gallery_path(person["portrait"]):
        return person["portrait"]
    from . import pictures
    name = person["name"].lower()
    for p in reversed(pictures.list_for(person.get("conv", ""))):
        if p["state"] == "done" and p["image_ids"] and [n.lower() for n in pictures._names(p["who"])] == [name]:
            return p["image_ids"][0]
    return ""


def sprite(iid: str) -> tuple[str, bool]:
    """(data URL, cut out?) for a character picture: cut out when the tool works, else the picture to frame."""
    from PIL import Image

    from . import cutout
    path = _gallery_path(iid)
    if not path:
        return "", False
    with Image.open(path) as im:
        im.load()
        png = cutout.cut(im)
        if png:
            return _data_url("image/png", png), True
        im = im.convert("RGB")
        im.thumbnail((640, 900))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=86)
        return _data_url("image/jpeg", buf.getvalue()), False


def _mp3(wav: bytes) -> bytes:
    import soundfile as sf
    data, rate = sf.read(io.BytesIO(wav), dtype="float32")
    out = io.BytesIO()
    sf.write(out, data, rate, format="MP3")
    return out.getvalue()


def add_voices(data: dict[str, Any], extras: dict[str, Any], job: dict[str, Any]) -> None:
    from . import voice
    if not voice.installed("tts"):
        raise RuntimeError("Voices need Read aloud: install it in Settings → Voice first.")
    narrator = voice.voice_for(None)
    per = {n: voice.voice_for(c.get("character_id") or None) for n, c in extras["cast"].items()}
    lines = [ln for node in data["nodes"].values() for ln in node["lines"] if ln.get("text")]
    for k, ln in enumerate(lines):
        if job.get("cancel"):
            raise RuntimeError("Stopped.")
        job["status"] = f"Recording voices… {k + 1} of {len(lines)}"
        v, speed = per.get(ln.get("who", ""), narrator)
        text = voice.speakable(ln["text"])
        if not text.strip():
            continue
        key = f"v{k}"
        data["voices"][key] = _data_url("audio/mpeg", _mp3(voice.synth(text, v, speed)))
        ln["voice"] = key


def fill(data: dict[str, Any], extras: dict[str, Any], job: dict[str, Any], voices: bool) -> None:
    from . import ebook
    ids = extras["image_ids"]
    for n, (iid, key) in enumerate(ids.items()):
        job["status"] = f"Adding pictures… {n + 1} of {len(ids)}"
        path = _gallery_path(iid)
        jpg = ebook.picture_jpeg(path) if path else None
        if jpg:
            data["images"][key] = _data_url("image/jpeg", jpg)
    for n, (name, person) in enumerate(list(extras["cast"].items())[:MAX_SPRITES]):
        job["status"] = f"Cutting out characters… {n + 1} of {len(extras['cast'])}"
        src = sprite_source(person)
        if src:
            url, cut = sprite(src)
            if url:
                key = f"s{n}"
                data["images"][key] = url
                data["cast"][name].update(sprite=key, framed=not cut)
    try:
        from . import music  # Story music (v0.39.0): plays under its chapter
        music.add_to_novel(data)
    except ImportError:
        pass
    if voices:
        add_voices(data, extras, job)


def render(data: dict[str, Any]) -> str:
    page = PLAYER.read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    import html as _html
    return page.replace("{{TITLE}}", _html.escape(data["title"])).replace("/*{{DATA}}*/null", blob)


# ---------------- API ----------------

class NovelIn(BaseModel):
    mine: bool = True       # show the user's own messages as lines
    branches: bool = True   # saved paths become choices
    voices: bool = False    # read every line aloud (Read aloud must be installed)


@router.post("/api/novel/{kind}/{oid}")
async def start(kind: str, oid: str, body: NovelIn) -> dict[str, Any]:
    data, extras = story_data(kind, oid, mine=body.mine, branches=body.branches)
    jid = uuid.uuid4().hex[:12]
    job: dict[str, Any] = {"id": jid, "state": "running", "status": "Getting the story ready…", "error": "",
                           "title": data["title"], "file": ""}
    _jobs[jid] = job

    def work() -> None:
        fill(data, extras, job, body.voices)
        NOVELS_DIR.mkdir(parents=True, exist_ok=True)
        (NOVELS_DIR / f"{jid}.html").write_text(render(data), encoding="utf-8")

    async def run() -> None:
        try:
            await asyncio.to_thread(work)
            job.update(state="done", status="Ready", file=f"{jid}.html")
        except Exception as e:  # noqa: BLE001 - shown to the user
            job.update(state="error", error=str(e) or "Couldn't make the visual novel.")
    config.background(run())
    _tidy()
    return job


def _tidy() -> None:
    """Keep only the 5 newest finished novels on disk (they can be big)."""
    if not NOVELS_DIR.exists():
        return
    files = sorted(NOVELS_DIR.glob("*.html"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[5:]:
        p.unlink(missing_ok=True)


@router.get("/api/novel/jobs/{jid}")
def job_status(jid: str) -> dict[str, Any]:
    job = _jobs.get(jid)
    if not job:
        raise HTTPException(404, "That visual novel is gone. Make it again.")
    return job


@router.post("/api/novel/jobs/{jid}/cancel")
def cancel(jid: str) -> dict[str, Any]:
    job = _jobs.get(jid)
    if job:
        job["cancel"] = True
    return {"ok": bool(job)}


@router.get("/api/novel/jobs/{jid}/file")
def download(jid: str) -> FileResponse:
    job = _jobs.get(jid)
    if not job or job["state"] != "done":
        raise HTTPException(404, "Not ready")
    safe = re.sub(r"[^\w\- ]+", "", job["title"]).strip() or "Story"
    return FileResponse(NOVELS_DIR / job["file"], media_type="text/html", filename=f"{safe[:80]} (visual novel).html")


@router.get("/api/novel/tools")
def tools() -> dict[str, Any]:
    from . import cutout, voice
    return {"cutout": cutout.status(), "voices": voice.installed("tts")}
