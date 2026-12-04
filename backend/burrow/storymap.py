"""Story map and world map (v0.37.0).

One screen per story chat with four views:
- Paths: the story's branches as a tree. Every Retry or edited message keeps the old path as another version
  (db.message_versions); here they are shown where they split off, and any of them can be opened, even a path that
  split off inside another saved path (``jump`` opens the outer one first).
- Timeline: what happened, in story order. Each line points at the message it came from, so a click opens it.
- People: how the characters feel about each other, drawn as a web (warm lines for liking, red for not).
- World: the places of the story on a map Burrow draws with the picture engine. The places are pins placed on top
  (image models can't write readable names), and clicking one shows what happened there.

Reading the story is a small text job like the story keeper: the helper model on the processor when one is picked,
else the chat model. It reads only what is new since last time, in pieces small enough for a small model. Drawing
the map is one ordinary picture job (it goes through the picture queue and its memory checks like any picture).
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

KEY = "storymap"
CHUNK_TOKENS = 2400
MAX_EVENTS = 200
MAX_RELATIONS = 60
MAX_PLACES = 24
PREVIEW = 140

READ_SYSTEM = (
    "You map a story. You get the names already known and a numbered part of the story (each message starts with "
    "#number). Write exactly this format, nothing else:\n"
    "EVENTS\n- #number | one short line about an important thing that happened | the place it happened (or -)\n"
    "FEELINGS\n- Name -> Name | how the first feels about the second, a few words | a score: -2 hates, -1 dislikes, "
    "0 neutral, 1 likes, 2 loves\n"
    "PLACES\n- Place name | what it is, a few words | where it is compared with other places (or -)\n"
    "Only list things in this part of the story. Use the known names when it's the same person or place. Use the "
    "message number where the event happens. Keep every line short. It is the user's private fiction: record what "
    "is there without judging or softening it."
)

LAYOUT_SYSTEM = (
    "You plan a drawn map of a story's world. You get the places with what they are and where they are. Write "
    "exactly this format, nothing else:\n"
    "STYLE: a comma-separated description of the map picture (art style, land, water, terrain that fits the story, "
    "for example: hand-drawn fantasy map, parchment, coastline, forests, mountains, rivers)\n"
    "PLACES\n- Place name | x | y\n"
    "x and y are numbers from 5 to 95 (x: west to east, y: north to south). Keep places that are near each other "
    "close together and spread the rest out over the map. A place inside another (a room in a castle) sits on top "
    "of it."
)

MAP_TAGS = "map, top-down view, bird's eye view, no humans, scenery, detailed terrain"
MAP_NEGATIVE = ("text, letters, words, writing, labels, signature, watermark, logo, people, person, character, "
                "frame, border, compass rose text")

_jobs: dict[str, dict[str, Any]] = {}
_locks: dict[str, asyncio.Lock] = {}

StreamFn = Callable[[list[dict[str, Any]], dict[str, Any]], AsyncIterator[dict[str, Any]]]


# ---------------- the saved map ----------------

def blank() -> dict[str, Any]:
    return {"events": [], "relations": [], "places": [], "upto": "", "style": "", "map": {}, "updated_at": 0}


def get(conv: dict[str, Any]) -> dict[str, Any]:
    s = (conv.get("settings") or {}).get(KEY) or {}
    out = blank()
    out.update({k: s[k] for k in out if k in s})
    return out


def _save(cid: str, data: dict[str, Any]) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    settings = dict(conv.get("settings") or {})
    settings[KEY] = {k: data.get(k) for k in blank()}
    db.update_conversation(cid, {"settings": settings})
    return settings[KEY]


# ---------------- paths (branches) ----------------

def _preview(text: str) -> str:
    from .pictures import strip_tags
    t = re.sub(r"\s+", " ", strip_tags(text or "")).strip()
    t = re.sub(r"[*_#>`~]+", "", t)
    return t[:PREVIEW - 1] + "…" if len(t) > PREVIEW else t


def _step(m: dict[str, Any]) -> dict[str, Any]:
    return {"id": m["id"], "role": m["role"], "text": _preview(m.get("content", ""))}


def _versions(cid: str) -> list[dict[str, Any]]:
    with db.tx() as conn:
        rows = conn.execute("SELECT id, anchor, messages, first_at FROM message_versions WHERE conversation_id = ?"
                            " ORDER BY first_at", (cid,)).fetchall()
    out = []
    for r in rows:
        try:
            msgs = [m for m in json.loads(r["messages"]) or [] if m.get("role") in ("user", "assistant")]
        except (TypeError, ValueError):
            continue
        out.append({"id": r["id"], "anchor": r["anchor"], "messages": msgs})
    return out


def paths(cid: str) -> dict[str, Any]:
    """The story as a tree: the current path, with the other saved paths hung on the message they split off after.

    Each branch is {id, steps: [{id, role, text, forks: [branch, ...]}], forks_at_start: [...]}. A fork on a step
    means "after this message, the story could also have gone like this"."""
    current = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant")]
    versions = _versions(cid)
    by_anchor: dict[str, list[dict[str, Any]]] = {}
    for v in versions:
        by_anchor.setdefault(v["anchor"], []).append(v)
    seen: set[str] = set()

    def branch(bid: str, msgs: list[dict[str, Any]], depth: int) -> dict[str, Any]:
        steps = []
        for m in msgs:
            st = _step(m)
            st["forks"] = forks(m["id"], depth)
            steps.append(st)
        return {"id": bid, "steps": steps, "size": len(msgs)}

    def forks(anchor: str, depth: int) -> list[dict[str, Any]]:
        out = []
        for v in by_anchor.get(anchor, []):
            if v["id"] in seen or depth > 12:
                continue
            seen.add(v["id"])
            out.append(branch(v["id"], v["messages"], depth + 1))
        return out

    root = branch("current", current, 0)
    return {"current": root, "start_forks": forks("", 0), "count": len(versions) + 1}


def jump(cid: str, vid: str, _depth: int = 0) -> None:
    """Open a saved path. When it split off inside another saved path, that path is opened first."""
    if _depth > 12:
        raise HTTPException(409, "That path is too deep to open.")
    versions = {v["id"]: v for v in _versions(cid)}
    v = versions.get(vid)
    if not v:
        raise HTTPException(404, "That path is gone.")
    anchor = v["anchor"]
    if anchor and not any(m["id"] == anchor for m in db.list_messages(cid)):
        outer = next((o for o in versions.values() if any(m.get("id") == anchor for m in o["messages"])), None)
        if not outer:
            raise HTTPException(404, "The place this path split off is gone.")
        jump(cid, outer["id"], _depth + 1)
        # opening the outer path saved the old one under a new id; this path's own id is unchanged
    if not db.switch_version(cid, vid):
        raise HTTPException(404, "That path is gone.")


# ---------------- reading the story ----------------

def _numbered(msgs: list[dict[str, Any]], ai: str, start: int) -> tuple[str, dict[int, str]]:
    from .pictures import strip_tags
    lines, index = [], {}
    for i, m in enumerate(msgs, start):
        who = "User" if m["role"] == "user" else ai
        index[i] = m["id"]
        lines.append(f"#{i} [{who}]: {strip_tags(m['content']).strip()}")
    return "\n\n".join(lines), index


def _chunks(msgs: list[dict[str, Any]], limit: int = CHUNK_TOKENS) -> list[list[dict[str, Any]]]:
    from .context import approx_tokens
    out: list[list[dict[str, Any]]] = [[]]
    used = 0
    for m in msgs:
        t = min(approx_tokens(m["content"]) + 6, limit)
        if out[-1] and used + t > limit:
            out.append([])
            used = 0
        out[-1].append(m)
        used += t
    return [c for c in out if c]


def _clean(s: str, n: int) -> str:
    s = s.strip().strip("*").strip()
    return "" if s.lower().rstrip(".") in ("-", "none", "unknown", "n/a", "nowhere") else s[:n]


def parse_read(text: str, index: dict[int, str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]],
                                                           list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    rels: list[dict[str, Any]] = []
    places: list[dict[str, Any]] = []
    part = ""
    first = min(index) if index else 0
    for raw in text.splitlines():
        line = raw.strip().strip("*").strip()
        head = line.rstrip(":").upper()
        if head in ("EVENTS", "FEELINGS", "PLACES"):
            part = head
            continue
        if not line.startswith(("-", "•", "*")):
            continue
        item = line.lstrip("-•* ").strip()
        if not item or item.lower().rstrip(".") in ("none", "nothing", "nothing new"):
            continue
        bits = [b.strip() for b in item.split("|")]
        if part == "EVENTS":
            num = re.match(r"#?\s*(\d+)", bits[0])
            text_ = bits[1] if num and len(bits) > 1 else (bits[0] if not num else "")
            text_ = _clean(text_, 240)
            if not text_:
                continue
            n = int(num.group(1)) if num else first
            mid = index.get(n) or index.get(min(index, key=lambda k: abs(k - n))) if index else ""
            place = _clean(bits[2], 60) if len(bits) > 2 and num else (_clean(bits[1], 60) if len(bits) > 1 and not num else "")
            events.append({"msg": mid or "", "text": text_, "place": place})
        elif part == "FEELINGS":
            m = re.match(r"(.+?)\s*(?:->|→|=>|to)\s*(.+)", bits[0])
            if not m:
                continue
            a, b = _clean(m.group(1), 60), _clean(m.group(2), 60)
            if not a or not b or a.lower() == b.lower():
                continue
            feeling = _clean(bits[1], 80) if len(bits) > 1 else ""
            score = 0
            if len(bits) > 2:
                sm = re.search(r"[-+−]?\s*\d", bits[2])
                if sm:
                    score = max(-2, min(2, int(sm.group(0).replace("−", "-").replace(" ", ""))))
            rels.append({"a": a, "b": b, "feeling": feeling, "score": score})
        elif part == "PLACES":
            name = _clean(bits[0], 60)
            if not name:
                continue
            places.append({"name": name, "about": _clean(bits[1], 120) if len(bits) > 1 else "",
                           "where": _clean(bits[2], 120) if len(bits) > 2 else ""})
    return events, rels, places


def merge(old: dict[str, Any], events: list[dict[str, Any]], rels: list[dict[str, Any]],
          places: list[dict[str, Any]]) -> dict[str, Any]:
    ev = list(old["events"])
    have = {(e["msg"], e["text"].lower()) for e in ev}
    for e in events:
        if (e["msg"], e["text"].lower()) not in have:
            ev.append(e)
            have.add((e["msg"], e["text"].lower()))
    rel = {(r["a"].lower(), r["b"].lower()): dict(r) for r in old["relations"]}
    for r in rels:
        k = (r["a"].lower(), r["b"].lower())
        if k in rel and not r["feeling"]:
            continue
        rel[k] = {**rel.get(k, {}), **r}
    pl = {p["name"].lower(): dict(p) for p in old["places"]}
    order = [p["name"].lower() for p in old["places"]]
    for p in places:
        k = p["name"].lower()
        if k in pl:
            pl[k].update({f: p[f] for f in ("about", "where") if p.get(f)})
        else:
            pl[k] = p
            order.append(k)
    # places named by events also go on the map
    for e in ev:
        k = (e.get("place") or "").lower()
        if k and k not in pl and len(pl) < MAX_PLACES:
            pl[k] = {"name": e["place"], "about": "", "where": ""}
            order.append(k)
    return {**old, "events": ev[-MAX_EVENTS:], "relations": list(rel.values())[-MAX_RELATIONS:],
            "places": [pl[k] for k in order][:MAX_PLACES]}


async def _ask(stream: StreamFn, system: str, prompt: str, max_tokens: int) -> str:
    got: list[str] = []
    params = {"think": False, "temperature": 0.2, "max_tokens": max_tokens,
              "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
    async for ev in stream([{"role": "system", "content": system}, {"role": "user", "content": prompt}], params):
        if ev.get("type") == "content":
            got.append(ev["text"])
    return "".join(got)


def _ai_name(conv: dict[str, Any]) -> str:
    c = db.get_character(conv["character_id"]) if conv.get("character_id") else None
    return c["name"] if c else "Narrator"


async def read(cid: str, stream: StreamFn, *, fresh: bool = False,
               progress: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    """Read the story since last time (all of it when `fresh`, or when the saved spot is no longer on this path)."""
    lock = _locks.setdefault(cid, asyncio.Lock())
    async with lock:
        conv = db.get_conversation(cid)
        if not conv:
            raise HTTPException(404, "Conversation not found")
        data = get(conv)
        msgs = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant") and m["content"].strip()]
        ids = [m["id"] for m in msgs]
        if fresh or (data["upto"] and data["upto"] not in ids):
            keep = {"map": data["map"], "style": data["style"]}
            data = {**blank(), **keep, "places": [p for p in data["places"] if p.get("x") is not None]}
        start = ids.index(data["upto"]) + 1 if data["upto"] in ids else 0
        todo = msgs[start:]
        if not todo:
            return data
        ai = _ai_name(conv)
        parts = _chunks(todo)
        n = start + 1
        for i, part in enumerate(parts):
            if progress:
                progress(i, len(parts))
            text, index = _numbered(part, ai, n)
            n += len(part)
            known_people = sorted({r["a"] for r in data["relations"]} | {r["b"] for r in data["relations"]})[:30]
            known = ("Known people: " + (", ".join(known_people) or "none yet") + "\nKnown places: "
                     + (", ".join(p["name"] for p in data["places"]) or "none yet"))
            answer = await _ask(stream, READ_SYSTEM, f"{known}\n\nStory part:\n{text}\n\nWrite the map lines.", 900)
            events, rels, places = parse_read(answer, index)
            data = merge(data, events, rels, places)
            data["upto"] = part[-1]["id"]
            data["updated_at"] = time.time()
            _save(cid, data)  # each piece is kept, so a stop halfway loses nothing
        if progress:
            progress(len(parts), len(parts))
        return data


def parse_layout(text: str) -> tuple[str, dict[str, tuple[float, float]]]:
    style = ""
    spots: dict[str, tuple[float, float]] = {}
    for raw in text.splitlines():
        line = raw.strip().strip("*").strip()
        if line.upper().startswith("STYLE:"):
            style = line.split(":", 1)[1].strip()[:300]
            continue
        if not line.startswith(("-", "•", "*")):
            continue
        bits = [b.strip() for b in line.lstrip("-•* ").split("|")]
        if len(bits) < 3:
            continue
        try:
            x, y = float(re.sub(r"[^\d.]", "", bits[1]) or "x"), float(re.sub(r"[^\d.]", "", bits[2]) or "x")
        except ValueError:
            continue
        spots[bits[0].lower()] = (max(4.0, min(96.0, x)), max(4.0, min(96.0, y)))
    return style, spots


def _spread(places: list[dict[str, Any]]) -> None:
    """Places the model didn't place go on a loose ring, and pins that sit on top of each other are nudged apart."""
    import math
    loose = [p for p in places if p.get("x") is None]
    for i, p in enumerate(loose):
        a = 2 * math.pi * i / max(1, len(loose))
        p["x"], p["y"] = round(50 + 32 * math.cos(a), 1), round(50 + 28 * math.sin(a), 1)
    for _ in range(3):
        for i, p in enumerate(places):
            for q in places[i + 1:]:
                if abs(p["x"] - q["x"]) < 6 and abs(p["y"] - q["y"]) < 4:
                    q["x"] = round(min(95.0, q["x"] + 7), 1)
                    q["y"] = round(min(95.0, q["y"] + 3), 1)


async def lay_out(cid: str, stream: StreamFn) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    data = get(conv)
    if not data["places"]:
        raise HTTPException(409, "No places found in the story yet. Press Read the story first.")
    lines = "\n".join(f"- {p['name']} | {p.get('about') or '-'} | {p.get('where') or '-'}" for p in data["places"])
    hint = (conv.get("title") or "")[:80]
    answer = await _ask(stream, LAYOUT_SYSTEM, f"Story: {hint}\nPlaces:\n{lines}\n\nWrite the map plan.", 600)
    style, spots = parse_layout(answer)
    places = [dict(p) for p in data["places"]]
    for p in places:
        xy = spots.get(p["name"].lower())
        p["x"], p["y"] = (xy if xy else (None, None))
    _spread(places)
    data["places"] = places
    data["style"] = style or data["style"] or "hand-drawn fantasy map, parchment, coastline, forests, mountains, rivers"
    return _save(cid, data)


# ---------------- drawing the map ----------------

def map_params(conv: dict[str, Any], style: str) -> dict[str, Any]:
    from . import images, pictures
    model = pictures.pick_model(conv, [], style)
    if not model:
        raise images.ImageError("There's no image model yet. Get one in Models → Image models (or Recommended "
                                "setups), then try again.", "no_model")
    prompt = f"{style}, {MAP_TAGS}"
    p: dict[str, Any] = {"model_id": model["id"], "prompt": prompt, "negative": MAP_NEGATIVE, "batch": 1, "seed": -1,
                         "loras": [], "style": pictures.pick_style(model), "character_ids": [], "people": ""}
    pictures._size(p, model, "wide", wide=True)
    return p


def draw(cid: str) -> dict[str, Any]:
    from . import images, upkeep
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    data = get(conv)
    if not data["style"]:
        raise HTTPException(409, "Plan the map first.")
    try:
        params = map_params(conv, data["style"])
        job = images.manager.start(params)
    except images.ImageError as e:
        raise HTTPException(409, str(e)) from e
    upkeep.mark_used(params["model_id"])
    data["map"] = {**(data["map"] or {}), "job_id": job["id"], "state": "queued", "error": ""}
    return _save(cid, data)


def on_job_finished(job: dict[str, Any]) -> None:
    """images.manager calls this when any picture job ends: a finished map picture is put on its story map."""
    with db.tx() as conn:
        rows = conn.execute("SELECT id, settings FROM conversations WHERE settings LIKE ?",
                            (f'%"job_id": "{job["id"]}"%',)).fetchall()
    for r in rows:
        conv = db.get_conversation(r["id"])
        if not conv:
            continue
        data = get(conv)
        m = dict(data["map"] or {})
        if m.get("job_id") != job["id"]:
            continue
        st = job.get("state")
        if st == "done" and job.get("images"):
            m.update(state="done", image_id=job["images"][0]["id"], error="")
        elif st in ("error", "cancelled"):
            m.update(state=st, error=job.get("error") or ("Cancelled" if st == "cancelled" else "Failed"))
        else:
            continue
        data["map"] = m
        _save(r["id"], data)


def _register() -> None:
    from . import images
    if on_job_finished not in images.manager.listeners:
        images.manager.listeners.append(on_job_finished)


_register()


# ---------------- API ----------------

def _stream() -> StreamFn:
    from . import helper, llm
    if not helper.picked_id() and llm.manager.state != "ready":
        raise HTTPException(409, "Pick a chat model first (the button next to Send): it reads the story for you.")
    return helper.quick(llm.manager.chat_stream)


def _status(cid: str) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    data = get(conv)
    m = dict(data["map"] or {})
    if m.get("state") in ("queued", "preparing", "running") and m.get("job_id"):
        from . import images
        job = images.manager.jobs.get(m["job_id"])
        if job:
            m["state"] = job["state"]
            m["status"] = job.get("status", "")
        else:
            m["state"] = "error"
            m["error"] = "The map picture was lost (Burrow restarted). Draw it again."
        data["map"] = m
    msgs = [x for x in db.list_messages(cid) if x["role"] in ("user", "assistant") and x["content"].strip()]
    ids = [x["id"] for x in msgs]
    new = len(ids) - (ids.index(data["upto"]) + 1) if data["upto"] in ids else len(ids)
    return {**data, "job": _jobs.get(cid) or {"state": "idle"}, "unread": new, "paths": paths(cid)}


@router.get("/api/conversations/{cid}/storymap")
def get_map(cid: str) -> dict[str, Any]:
    return _status(cid)


class BuildIn(BaseModel):
    fresh: bool = False
    world: bool = False  # also plan and draw the world map afterwards


@router.post("/api/conversations/{cid}/storymap/read")
async def build(cid: str, body: BuildIn) -> dict[str, Any]:
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    if (_jobs.get(cid) or {}).get("state") == "running":
        return _status(cid)
    stream = _stream()
    job: dict[str, Any] = {"state": "running", "step": 0, "steps": 0, "status": "Reading the story…", "error": ""}
    _jobs[cid] = job

    def progress(i: int, n: int) -> None:
        job.update(step=i, steps=n, status=f"Reading the story… part {min(i + 1, n)} of {n}")

    async def run() -> None:
        try:
            data = await read(cid, stream, fresh=body.fresh, progress=progress)
            if body.world and data["places"]:
                job["status"] = "Planning the map…"
                await lay_out(cid, stream)
                draw(cid)
            job.update(state="done", status="Done")
        except HTTPException as e:
            job.update(state="error", error=str(e.detail))
        except Exception as e:  # noqa: BLE001 - shown to the user, never crashes Burrow
            job.update(state="error", error=f"Couldn't read the story: {e}")
    config.background(run())
    return _status(cid)


@router.post("/api/conversations/{cid}/storymap/world")
async def world(cid: str) -> dict[str, Any]:
    """Plan (where each place sits, and the map's look) and draw the world map."""
    await lay_out(cid, _stream())
    draw(cid)
    return _status(cid)


@router.post("/api/conversations/{cid}/storymap/redraw")
def redraw(cid: str) -> dict[str, Any]:
    draw(cid)
    return _status(cid)


class JumpIn(BaseModel):
    version: str = Field(min_length=1, max_length=64)


@router.post("/api/conversations/{cid}/storymap/jump")
def jump_to(cid: str, body: JumpIn) -> dict[str, Any]:
    from . import pictures
    if not db.get_conversation(cid):
        raise HTTPException(404, "Conversation not found")
    jump(cid, body.version)
    pictures.tidy(cid)
    return _status(cid)


class PlaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    about: str = Field("", max_length=120)
    x: float | None = None
    y: float | None = None


class EditIn(BaseModel):
    places: list[PlaceIn] | None = None
    style: str | None = Field(None, max_length=300)


@router.put("/api/conversations/{cid}/storymap")
def edit(cid: str, body: EditIn) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    data = get(conv)
    if body.places is not None:
        old = {p["name"].lower(): p for p in data["places"]}
        data["places"] = [{**old.get(p.name.lower(), {}), "name": p.name.strip(), "about": p.about.strip(),
                           "x": None if p.x is None else max(2.0, min(98.0, p.x)),
                           "y": None if p.y is None else max(2.0, min(98.0, p.y))}
                          for p in body.places][:MAX_PLACES]
    if body.style is not None:
        data["style"] = body.style.strip()
    _save(cid, data)
    return _status(cid)
