"""Compare two chat models (v0.15.0): the same message goes to both, one after the other, and you pick the better reply.

Only one model is in the graphics card at a time (each gets the full card, as always): Burrow loads the first, lets it
reply, swaps to the second through the normal fit checks, and afterwards puts back the model you had loaded. In a
blind test the two replies are shown as "A" and "B" in a random order and the names only appear after you vote.
Votes add up in a small scoreboard.
"""

from __future__ import annotations

import json
import random
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import busy, db, llm, sampling

router = APIRouter()


class CompareIn(BaseModel):
    models: list[str] = Field(..., min_length=2, max_length=2)
    message: str = Field(..., min_length=1, max_length=20000)
    character_id: str = Field("", max_length=64)
    system: str = Field("", max_length=20000)
    blind: bool = True
    ctx: int = Field(8192, ge=1024, le=262144)
    max_tokens: int = Field(700, ge=50, le=4000)


def _sse(obj: dict[str, Any]) -> str:
    return f"data: {json.dumps(obj)}\n\n"


def _messages(body: CompareIn) -> tuple[list[dict[str, str]], bool]:
    """The conversation both models get, and whether it's a story (a character)."""
    msgs: list[dict[str, str]] = []
    system = body.system.strip()
    story = False
    if body.character_id:
        ch = db.get_character(body.character_id)
        if not ch:
            raise HTTPException(404, "Character not found")
        system = "\n\n".join(x for x in [(ch.get("system_prompt") or "").strip(), system] if x)
        story = True
    if system:
        msgs.append({"role": "system", "content": system})
    if body.character_id:
        greet = (db.get_character(body.character_id) or {}).get("greeting") or ""
        if greet.strip():
            msgs.append({"role": "assistant", "content": greet.strip()})
    msgs.append({"role": "user", "content": body.message.strip()})
    return msgs, story


def _params(model: dict[str, Any], story: bool, max_tokens: int) -> dict[str, Any]:
    mode = db.get_setting("sampling_mode", "model") or "model"
    picked = sampling.resolve(model_name=model.get("name", ""), info=llm.model_info(model), think=False, story=story,
                              mode=mode if mode in ("model", "mine") else "model",
                              global_gen=db.get_setting("generation", {}) or {}, chat_gen={},
                              no_repeat=story and (db.get_setting("no_repeat", "stories") or "stories") != "off")
    extra = dict(picked.pop("extra", {}) or {})
    extra["chat_template_kwargs"] = {"enable_thinking": False}  # fair and quick: no thinking step for either
    return {**picked, "max_tokens": max_tokens, "think": False, "extra": extra}


@router.post("/api/compare")
async def compare(body: CompareIn) -> StreamingResponse:
    from .vram import swapper

    if body.models[0] == body.models[1]:
        raise HTTPException(400, "Pick two different models.")
    models = [db.get_model(m) for m in body.models]
    if any(m is None or m["kind"] != "llm" for m in models):
        raise HTTPException(404, "One of those models isn't installed.")
    busy.check(what="start a comparison", with_downloads=False)
    msgs, story = _messages(body)
    order = [0, 1]
    if body.blind:
        random.shuffle(order)  # slot A/B gets a random model
    st = llm.manager.status()
    before = {"model_id": st["model_id"], "ctx": st.get("ctx")} if st["state"] == "ready" else swapper.swapped_out
    # run whichever model is already loaded first: one swap fewer
    run = sorted(range(2), key=lambda slot: 0 if models[order[slot]]["id"] == st.get("model_id") else 1)

    async def stream() -> AsyncIterator[str]:
        try:
            for slot in run:
                m = models[order[slot]]
                label = "A" if slot == 0 else "B"
                name = f"model {label}" if body.blind else m["name"]
                if llm.manager.status().get("model_id") != m["id"] or llm.manager.status()["state"] != "ready":
                    yield _sse({"type": "step", "slot": slot, "text": f"Loading {name}…"})
                    await swapper.load_chat(m["id"], body.ctx, None, False)
                yield _sse({"type": "step", "slot": slot, "text": f"{name.capitalize() if body.blind else name} is writing…"})
                for attempt in range(2):
                    wrote = False
                    try:
                        async for ev in llm.manager.chat_stream(msgs, _params(m, story, body.max_tokens)):
                            if ev["type"] == "content":
                                wrote = True
                                yield _sse({"type": "content", "slot": slot, "text": ev["text"]})
                            elif ev["type"] == "timings":
                                t = ev["timings"]
                                if t.get("predicted_per_second"):
                                    yield _sse({"type": "speed", "slot": slot,
                                                "tps": round(float(t["predicted_per_second"]), 1)})
                        break
                    except llm.LoadError as e:
                        # v0.90.7: the engine's memory was busy (freed by chat_stream): one quiet second try
                        if e.code != "ctx_full" or wrote or attempt or not (e.details or {}).get("busy"):
                            raise
                yield _sse({"type": "slot_done", "slot": slot})
            if before and before.get("model_id") and before["model_id"] != llm.manager.status().get("model_id"):
                yield _sse({"type": "step", "slot": -1, "text": "Putting your chat model back…"})
            yield _sse({"type": "done", "models": [{"id": models[order[s]]["id"], "name": models[order[s]]["name"]}
                                                   for s in range(2)]})
        except llm.LoadError as e:
            yield _sse({"type": "error", "detail": str(e)})
        except Exception as e:  # noqa: BLE001
            yield _sse({"type": "error", "detail": f"The comparison stopped: {e}"})
        finally:
            await put_back()  # (no yield in here: the page may already be gone)

    async def put_back() -> None:
        """Load the model you had before, if the comparison swapped it out."""
        if not before or not before.get("model_id") or not db.get_model(before["model_id"]):
            return
        if llm.manager.status().get("model_id") == before["model_id"] and llm.manager.status()["state"] == "ready":
            return
        try:
            await swapper.load_chat(before["model_id"], int(before.get("ctx") or body.ctx), None, False)
        except Exception:  # noqa: BLE001 - the model menu still works
            pass

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class VoteIn(BaseModel):
    winner: str = Field("", max_length=64)  # "" = a tie
    models: list[str] = Field(..., min_length=2, max_length=2)


def scores() -> list[dict[str, Any]]:
    raw = db.get_setting("compare_scores", {}) or {}
    out = []
    for mid, s in raw.items():
        m = db.get_model(mid)
        if not m:
            continue
        games = s.get("wins", 0) + s.get("losses", 0) + s.get("ties", 0)
        out.append({"id": mid, "name": m["name"], **s, "games": games,
                    "rate": round(100 * (s.get("wins", 0) + 0.5 * s.get("ties", 0)) / games) if games else 0})
    return sorted(out, key=lambda x: (-x["rate"], -x["games"]))


@router.post("/api/compare/vote")
def vote(body: VoteIn) -> dict[str, Any]:
    if body.winner and body.winner not in body.models:
        raise HTTPException(400, "The winner must be one of the two models.")
    raw = db.get_setting("compare_scores", {}) or {}
    for mid in body.models:
        s = raw.setdefault(mid, {"wins": 0, "losses": 0, "ties": 0})
        key = "ties" if not body.winner else "wins" if mid == body.winner else "losses"
        s[key] = s.get(key, 0) + 1
    db.set_setting("compare_scores", raw)
    return {"scores": scores()}


@router.get("/api/compare/scores")
def get_scores() -> dict[str, Any]:
    return {"scores": scores()}


@router.delete("/api/compare/scores")
def clear_scores() -> dict[str, Any]:
    db.set_setting("compare_scores", {})
    return {"scores": []}
