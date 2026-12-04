"""Test everything: runs each big part of Burrow once on this PC and writes a short report to paste to Claude.

One part at a time, through the same fit checks and model swapper as everything else, so it can't freeze the PC.
Parts whose files aren't downloaded are skipped (it never downloads anything big by itself). The report has the
version, the graphics card and how each part went, with timings; never chats, pictures, prompts or keys."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, HTTPException

from . import config, db, diag, llm, modes

router = APIRouter()

state: dict[str, Any] = {"running": False, "started_at": 0.0, "finished_at": 0.0, "steps": [], "report": ""}
_task: asyncio.Task | None = None
PICTURE_TIMEOUT = 15 * 60
CHAT_TIMEOUT = 5 * 60


class Skip(Exception):
    """This part isn't set up on this PC (not a failure)."""


# ---------- the parts ----------

async def t_system() -> str:
    from . import gpu, health
    g = gpu.status()
    res = await health.run(auto_fix=False)
    probs = [p["title"] for p in res.get("problems") or []]
    card = (f"{g.get('name', '?')}, {round(g.get('total_mb', 0) / 1024)} GB, {g.get('used_mb', 0)} MB in use, "
            f"{g.get('temp_c', '?')}°C" if g.get("available") else "no graphics card found")
    from . import host
    mem = host.meminfo_mb()
    if mem:
        card += f"; RAM {round(mem[0] / 1024)} GB, {round(mem[1] / 1024)} GB free"
    return card + (f". Health check: {'; '.join(probs)[:300]}" if probs else ". Health check: all good")


async def t_chat() -> str:
    from . import jobswitch
    from .vram import swapper
    st = llm.manager.status()
    if st.get("state") != "ready":
        m = jobswitch.builder() or next(iter(db.list_models("llm")), None)
        if not m:
            raise Skip("no chat model installed")
        swapper.say(f"Test everything: loading {m['name']}…")
        try:
            await swapper.load_chat(m["id"], 8192, None, False)
        finally:
            swapper.done()
        st = llm.manager.status()
    t0 = time.monotonic()
    text, speed = "", 0.0
    msgs = [{"role": "user", "content": "Reply with exactly: Burrow test OK"}]

    async def run() -> None:
        nonlocal text, speed
        async for ev in llm.manager.chat_stream(msgs, {"temperature": 0.0, "max_tokens": 200, "think": False}):
            if ev["type"] == "content":
                text += ev["text"]
            elif ev["type"] == "timings":
                speed = float(ev["timings"].get("predicted_per_second") or 0)
    await asyncio.wait_for(run(), CHAT_TIMEOUT)
    secs = time.monotonic() - t0
    ok = "ok" in text.lower()
    note = (f"{st.get('model_name') or st.get('model_id')}, {st.get('ctx', 0) // 1024}K memory, "
            f"answered in {secs:.1f} s" + (f", {speed:.0f} tokens/s" if speed else ""))
    if not ok:
        raise RuntimeError(f"{note}, but the answer was odd: {text.strip()[:80]!r}")
    return note


async def t_pictures() -> str:
    from . import images, pictures
    model = pictures.pick_model({}, [], "a red apple on a wooden table")
    if not model:
        raise Skip("no picture model installed")
    p: dict[str, Any] = {"model_id": model["id"], "prompt": "a red apple on a wooden table, simple, still life",
                         "negative": "", "batch": 1, "seed": 1234, "loras": [], "style": None, "character_ids": [],
                         "people": "", "quick": True}
    pictures._size(p, model, "square", False)
    try:
        job = images.manager.start(p)
    except images.ImageError as e:
        raise RuntimeError(str(e)) from e
    t0 = time.monotonic()
    while time.monotonic() - t0 < PICTURE_TIMEOUT:
        j = images.manager.jobs.get(job["id"]) or {}
        if j.get("state") in ("done", "error", "cancelled"):
            break
        await asyncio.sleep(1)
    j = images.manager.jobs.get(job["id"]) or {}
    if j.get("state") != "done":
        if j.get("state") not in ("error", "cancelled"):
            images.manager.cancel(job["id"])
        raise RuntimeError(f"{model['name']}: {j.get('error') or j.get('state') or 'took too long'}")
    return f"{model['name']}, {p.get('width')}×{p.get('height')}, drawn in {time.monotonic() - t0:.0f} s"


_voice_clip: dict[str, bytes] = {}


async def t_read_aloud() -> str:
    from . import voice
    if not voice.installed("tts"):
        raise Skip("read aloud isn't downloaded")
    t0 = time.monotonic()
    wav = await asyncio.to_thread(voice.synth, "Hello. This is a test of Burrow's voice.", voice.voice_for(None)[0], 1.0)
    _voice_clip["wav"] = wav
    return f"spoke a sentence in {time.monotonic() - t0:.1f} s ({len(wav) // 1024} KB)"


async def t_talk_to_type() -> str:
    from . import voice
    if not voice.installed("stt"):
        raise Skip("talk to type isn't downloaded")
    if "wav" not in _voice_clip:
        raise Skip("needs read aloud to make a clip to listen to")
    r = await asyncio.to_thread(voice.transcribe, _voice_clip["wav"], "en")
    heard = r.get("text", "")
    if "test" not in heard.lower() and "burrow" not in heard.lower():
        raise RuntimeError(f"heard {heard[:80]!r}")
    return f"heard the sentence back in {r.get('seconds', 0)} s"


async def t_meaning() -> str:
    from . import meaning
    if not meaning.embedder.on():
        raise Skip("meaning search is off")
    t0 = time.monotonic()
    await asyncio.to_thread(meaning.vectors, [("selftest:a", "a dragon guards the castle")])
    return f"worked in {time.monotonic() - t0:.1f} s"


async def t_web() -> str:
    from . import websearch
    if not modes.online_allowed():
        raise Skip("going online is turned off")
    hits = await asyncio.wait_for(websearch.search("Minecraft", 3), 90)
    if not hits:
        raise RuntimeError("the search came back empty")
    return f"{len(hits)} results"


async def t_browser() -> str:
    from . import browse
    if not modes.online_allowed():
        raise Skip("going online is turned off")
    if not browse.available()["available"]:
        raise RuntimeError(browse.available()["note"])
    if browse.busy():
        raise Skip("a browser job is running")
    d = browse.make_driver()
    t0 = time.monotonic()
    try:
        await d.start()
        await d.open("https://example.com/")
        snap = await d.snapshot()
    finally:
        await d.close()
    if "Example" not in (snap.get("title") or ""):
        raise RuntimeError(f"opened a page called {snap.get('title')!r}")
    return f"opened a page in {time.monotonic() - t0:.1f} s"


async def t_sandbox() -> str:
    from . import sandbox
    st = await sandbox.status()
    if not st.get("ready"):
        raise Skip(st.get("note") or "not set up")
    return "ready"


PARTS: list[tuple[str, str, Callable[[], Awaitable[str]]]] = [
    ("system", "Your PC", t_system),
    ("chat", "Chat", t_chat),
    ("pictures", "Pictures", t_pictures),
    ("read_aloud", "Read aloud", t_read_aloud),
    ("talk_to_type", "Talk to type", t_talk_to_type),
    ("meaning", "Meaning search", t_meaning),
    ("web", "Web search", t_web),
    ("browser", "Browser", t_browser),
    ("sandbox", "Coding sandbox", t_sandbox),
]


def _report() -> str:
    mark = {"ok": "✓", "failed": "✗", "skipped": "–", "waiting": "·", "running": "…"}
    lines = [f"Burrow test-everything report, version {config.VERSION}",
             time.strftime("%Y-%m-%d %H:%M", time.localtime(state["started_at"] or time.time())), ""]
    for s in state["steps"]:
        lines.append(f"{mark.get(s['state'], '?')} {s['name']}: {s['note'] or s['state']}"
                     + (f" ({s['secs']:.1f} s)" if s.get("secs") else ""))
    return diag.scrub("\n".join(lines))


async def run(only: list[str] | None = None) -> None:
    from . import busy
    state.update(running=True, started_at=time.time(), finished_at=0.0, report="",
                 steps=[{"key": k, "name": n, "state": "waiting", "note": "", "secs": 0.0}
                        for k, n, _ in PARTS if not only or k in only])
    _voice_clip.clear()
    try:
        for s in state["steps"]:
            fn = next(f for k, _, f in PARTS if k == s["key"])
            s["state"] = "running"
            t0 = time.monotonic()
            try:
                s["note"] = await fn()
                s["state"] = "ok"
            except Skip as e:
                s["state"], s["note"] = "skipped", str(e)
            except asyncio.CancelledError:
                s["state"], s["note"] = "skipped", "stopped"
                raise
            except Exception as e:  # noqa: BLE001 - a failing part is the point of the test: note it and go on
                s["state"], s["note"] = "failed", (str(e) or e.__class__.__name__)[:400]
            s["secs"] = round(time.monotonic() - t0, 1)
            while busy.gpu_jobs() and s["key"] == "pictures":
                await asyncio.sleep(0.5)  # let the picture engine settle before the next part
    finally:
        for s in state["steps"]:
            if s["state"] in ("waiting", "running"):
                s["state"], s["note"] = "skipped", s["note"] or "stopped"
        state["running"] = False
        state["finished_at"] = time.time()
        state["report"] = _report()
        db.set_setting("selftest_last", {"at": state["finished_at"], "report": state["report"],
                                         "steps": state["steps"]})


@router.get("/api/selftest")
def get_state() -> dict[str, Any]:
    if not state["steps"]:
        last = db.get_setting("selftest_last", None)
        if isinstance(last, dict):
            return {"running": False, "steps": last.get("steps") or [], "report": last.get("report") or "",
                    "finished_at": last.get("at") or 0, "parts": [{"key": k, "name": n} for k, n, _ in PARTS]}
    out = dict(state)
    if state["running"]:
        out["report"] = _report()
    return {**out, "parts": [{"key": k, "name": n} for k, n, _ in PARTS]}


@router.post("/api/selftest/start")
async def start(body: dict[str, Any] | None = None) -> dict[str, Any]:
    global _task
    from . import busy
    if state["running"]:
        raise HTTPException(409, "The test is already running.")
    if busy.gpu_jobs():
        raise HTTPException(409, "Pictures or a video are being made. Wait for them to finish, then test.")
    only = [str(x) for x in (body or {}).get("only") or []] or None
    _task = config.background(run(only))
    await asyncio.sleep(0)
    return get_state()


@router.post("/api/selftest/stop")
async def stop() -> dict[str, Any]:
    if _task and not _task.done():
        _task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(_task), 10)
        except BaseException:  # noqa: BLE001
            pass
    return get_state()
