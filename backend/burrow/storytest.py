"""v1.2.1 (batch 27, idea 10) planner + writer blind test (story is paused, so this is a test only: nothing changes).

The question: does a story read better when your chat model plans each chapter and a second model writes the prose
(for example Gemma 4 31B, which has the best published creative-writing score among local picks), than when your chat
model does both? Burrow writes the same short chapters both ways, hides which is which, and you pick the better one.

- Your chat model writes every "alone" chapter and every plan first, then one swap to the writer model, then one swap
  back: two swaps for the whole test.
- The two versions of each chapter are shown in a random order as "Version 1" and "Version 2". Which way made which
  is shown only after you pick.
- Results: logs/storytest-<time>.md (and the picks in this module's state), so they can be judged later.
"""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

KEY = "story_blind_test"
WORDS = 600
PROMPTS = [
    "A lighthouse keeper finds a stranger asleep on the rocks after a storm. The stranger knows the keeper's name.",
    "Two old friends meet again at a train station café, ten years after a falling-out neither of them talks about.",
    "A young mapmaker is hired to chart a forest that the village says moves at night.",
]
PLAN_ASK = ("Plan the first chapter of a story from this idea. Write 6 to 8 short numbered beats: what happens, who "
            "says what that matters, and how the chapter ends. Only the beats, no prose.\n\nIdea: {idea}")
ALONE_ASK = ("Write the first chapter of a story from this idea, about {words} words. Vivid, specific, with dialogue. "
             "Only the chapter.\n\nIdea: {idea}")
WRITE_ASK = ("Write the first chapter of a story, about {words} words, following these beats in order. Vivid, "
             "specific, with dialogue. Only the chapter.\n\nIdea: {idea}\n\nBeats:\n{plan}")
REPLY_TIMEOUT = 600

state: dict[str, Any] = {"running": False, "step": "", "error": "", "done": 0, "total": 0}
_task: asyncio.Task[None] | None = None


def results() -> dict[str, Any]:
    got = db.get_setting(KEY, {}) or {}
    return got if isinstance(got, dict) else {}


def view() -> dict[str, Any]:
    """What the page shows: who made which version stays hidden until that pair is picked."""
    r = results()
    pairs = []
    for p in r.get("pairs") or []:
        shown = {"idea": p["idea"], "versions": [v["text"] for v in p["versions"]], "pick": p.get("pick")}
        if p.get("pick") is not None:
            shown["who"] = [v["who"] for v in p["versions"]]
        pairs.append(shown)
    return {**state, "pairs": pairs, "planner": r.get("planner", ""), "writer": r.get("writer", ""),
            "score": score(r), "at": r.get("at", 0)}


def score(r: dict[str, Any]) -> dict[str, int]:
    out = {"split": 0, "alone": 0, "same": 0}
    for p in r.get("pairs") or []:
        pick = p.get("pick")
        if pick == "same":
            out["same"] += 1
        elif isinstance(pick, int) and 0 <= pick < len(p["versions"]):
            out[p["versions"][pick]["who"]] += 1
    return out


async def write(msgs: list[dict[str, str]], model: dict[str, Any], max_tokens: int) -> str:
    from . import compare, llm
    parts: list[str] = []

    async def read() -> None:
        async for ev in llm.manager.chat_stream(msgs, compare._params(model, True, max_tokens)):
            if ev.get("type") == "content":
                parts.append(ev.get("text") or "")
    await asyncio.wait_for(read(), REPLY_TIMEOUT)
    return "".join(parts).strip()


def pair_up(idea: str, alone: str, split: str, rng: random.Random) -> dict[str, Any]:
    versions = [{"who": "alone", "text": alone}, {"who": "split", "text": split}]
    rng.shuffle(versions)
    return {"idea": idea, "versions": versions, "pick": None}


async def run(planner_id: str, writer_id: str, ctx: int = 16384) -> None:
    from . import llm, modeltest
    from .vram import swapper
    st = llm.manager.status()
    before = {"model_id": st["model_id"], "ctx": st.get("ctx")} if st["state"] == "ready" else swapper.swapped_out
    planner, writer = db.get_model(planner_id), db.get_model(writer_id)
    state.update(running=True, error="", done=0, total=len(PROMPTS) * 3, step="")
    rng = random.Random()
    tokens = int(WORDS * 2.2)
    try:
        if not planner or not writer:
            raise RuntimeError("One of the models isn't installed any more.")
        now = llm.manager.status()
        if now.get("model_id") != planner["id"] or now["state"] != "ready":
            state["step"] = f"Loading {planner['name']}…"
            await swapper.load_chat(planner["id"], ctx, None, False)
        alone, plans = [], []
        for idea in PROMPTS:
            state["step"] = f"{planner['name']} is writing a chapter on its own…"
            alone.append(await write([{"role": "user", "content": ALONE_ASK.format(words=WORDS, idea=idea)}],
                                     planner, tokens))
            state["done"] += 1
            state["step"] = f"{planner['name']} is planning a chapter…"
            plans.append(await write([{"role": "user", "content": PLAN_ASK.format(idea=idea)}], planner, 500))
            state["done"] += 1
        state["step"] = f"Loading {writer['name']}…"
        await swapper.load_chat(writer["id"], ctx, None, False)
        pairs = []
        for idea, solo, plan in zip(PROMPTS, alone, plans):
            state["step"] = f"{writer['name']} is writing from the plan…"
            prose = await write([{"role": "user", "content": WRITE_ASK.format(words=WORDS, idea=idea, plan=plan)}],
                                writer, tokens)
            state["done"] += 1
            pairs.append({**pair_up(idea, solo, prose, rng), "plan": plan})
        db.set_setting(KEY, {"planner": planner["name"], "writer": writer["name"], "pairs": pairs, "at": time.time()})
        state["step"] = "Putting your chat model back…"
    except asyncio.CancelledError:
        state["error"] = "Stopped."
        raise
    except Exception as e:  # noqa: BLE001
        state["error"] = str(e)[:300]
    finally:
        await modeltest.put_back(before, ctx)
        state.update(running=False, step="")


def report_md(r: dict[str, Any]) -> str:
    s = score(r)
    lines = [f"# Planner + writer blind test ({time.strftime('%Y-%m-%d %H:%M', time.localtime(r.get('at') or 0))})", "",
             f"Planner (and 'alone' writer): {r.get('planner')}. Writer: {r.get('writer')}. Burrow {config.VERSION}.", "",
             f"Picked: planner + writer {s['split']}, one model alone {s['alone']}, about the same {s['same']}.", ""]
    for i, p in enumerate(r.get("pairs") or [], 1):
        pick = p.get("pick")
        won = "about the same" if pick == "same" else (p["versions"][pick]["who"] if isinstance(pick, int) else "not picked")
        lines += [f"## {i}. {p['idea']}", "", f"Picked: {won}", "", "### Plan", "", p.get("plan", ""), ""]
        for v in p["versions"]:
            lines += [f"### {'Planner + writer' if v['who'] == 'split' else 'One model alone'}", "", v["text"], ""]
    return "\n".join(lines)


def pick(i: int, choice: Any) -> dict[str, Any]:
    r = results()
    pairs = r.get("pairs") or []
    if not 0 <= i < len(pairs) or choice not in (0, 1, "same"):
        raise HTTPException(400, "Pick version 1, version 2 or about the same.")
    pairs[i]["pick"] = choice
    db.set_setting(KEY, r)
    if all(p.get("pick") is not None for p in pairs):
        out = config.LOG_DIR / f"storytest-{time.strftime('%Y%m%d-%H%M%S', time.localtime(r.get('at') or time.time()))}.md"
        out.write_text(report_md(r), "utf-8")
        (config.LOG_DIR / "storytest-latest.md").write_text(report_md(r), "utf-8")
    return view()


# ---------------- API ----------------

class StartIn(BaseModel):
    writer: str = Field(..., min_length=1, max_length=200)


class PickIn(BaseModel):
    index: int = Field(..., ge=0, le=20)
    choice: int | str


@router.get("/api/storytest")
def api_view() -> dict[str, Any]:
    return view()


@router.post("/api/storytest/start")
async def api_start(body: StartIn) -> dict[str, Any]:
    global _task
    from . import busy, llm, modeltest, picturecheck, projectcheck, selfcheck
    if state["running"]:
        raise HTTPException(409, "The blind test is already running.")
    for other, name in ((selfcheck, "Check chat answers"), (modeltest, "A model test"),
                        (projectcheck, "Check project chats"), (picturecheck, "Check pictures")):
        if other.state.get("running"):
            raise HTTPException(409, f"{name} is running. Wait for it to finish, or stop it first.")
    st = llm.manager.status()
    from .vram import swapper
    planner = st.get("model_id") if st["state"] == "ready" else ((swapper.swapped_out or {}).get("model_id") or "")
    writer = db.get_model(body.writer)
    if not planner or not db.get_model(planner):
        raise HTTPException(400, "Load your usual chat model first: it's the planner.")
    if not writer or writer["kind"] != "llm":
        raise HTTPException(404, "That writer model isn't installed.")
    if writer["id"] == planner:
        raise HTTPException(400, "Pick a different model as the writer: the test compares two models.")
    busy.check(what="start the blind test", with_downloads=False)
    _task = asyncio.create_task(run(planner, writer["id"]))
    await asyncio.sleep(0)
    return view()


@router.post("/api/storytest/stop")
async def api_stop() -> dict[str, Any]:
    if _task and not _task.done():
        _task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(_task), 15)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
            pass
    return view()


@router.post("/api/storytest/pick")
def api_pick(body: PickIn) -> dict[str, Any]:
    return pick(body.index, body.choice)


