"""v0.74.1 Chat reuse: keep what the chat engine already read, and measure that it really is reused.

- Notes that stay put: Burrow puts its notes for a reply (memories, the story keeper's sheet, web results...) in front
  of your newest message. Before, the notes came off again on the next message. Hybrid models (Qwen 3.5 and newer,
  Qwen4) can only reuse what they read if nothing earlier changed, so that made them read the whole chat again before
  every reply. Now the notes that were sent with a message stay with it (only in the copy the engine sees).
- Reuse meter: after every reply the engine says how much it read fresh and how much it reused. Burrow keeps a small
  tally per model, shown at /api/reuse and in "Why was that slow?".
- Real token sizes: Burrow guessed 3 letters per token. It now asks the engine for the real size of a piece of each
  chat and uses that ratio, so more of the chat is kept before anything is summarized.
- A second lane: quick side jobs (the tool pass, checks) get their own small lane in the engine, so they no longer
  push your chat out of it.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
from fastapi import APIRouter

from . import config, db

router = APIRouter()

# ---------------------------------------------------------------------------------------------- notes that stay put

SCHEMA = """
CREATE TABLE IF NOT EXISTS sent_notes (
    message_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    notes TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sent_notes_conv ON sent_notes(conversation_id);
"""
STICKY_MAX = 6000  # characters: bigger notes (a whole file, long web pages) would cost more to keep than to read again
_schema_ready = False


def _tx():  # type: ignore[no-untyped-def]
    global _schema_ready
    if not _schema_ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _schema_ready = True
    return db.tx()


def sticky_on(hybrid: bool) -> bool:
    """Setting "sticky_notes": "auto" (only models that need it), "on" or "off"."""
    pick = db.get_setting("sticky_notes", "auto")
    return pick == "on" or (pick == "auto" and hybrid)


def remember_notes(conv_id: str, message_id: str, block: str) -> None:
    """The notes block exactly as it was sent in front of this message ("" forgets it)."""
    with _tx() as conn:
        if block and len(block) <= STICKY_MAX:
            conn.execute("INSERT OR REPLACE INTO sent_notes (message_id, conversation_id, notes) VALUES (?, ?, ?)",
                         (message_id, conv_id, block))
        else:
            conn.execute("DELETE FROM sent_notes WHERE message_id = ?", (message_id,))


def notes_of(conv_id: str) -> dict[str, str]:
    with _tx() as conn:
        return {r[0]: r[1] for r in conn.execute("SELECT message_id, notes FROM sent_notes WHERE conversation_id = ?",
                                                 (conv_id,))}


def forget_chat(conv_id: str) -> None:
    with _tx() as conn:
        conn.execute("DELETE FROM sent_notes WHERE conversation_id = ?", (conv_id,))


def with_sent_notes(conv_id: str, history: list[dict[str, Any]], skip_id: str = "") -> list[dict[str, Any]]:
    """The chat as the engine saw it: every earlier user message gets back the notes that were sent with it.
    `skip_id` is the newest message, which gets this reply's fresh notes instead."""
    notes = notes_of(conv_id)
    if not notes:
        return history
    out = []
    for m in history:
        block = notes.get(m.get("id") or "") if m.get("role") == "user" and m.get("id") != skip_id else None
        out.append({**m, "content": block + str(m.get("content") or "")} if block else m)
    return out


def notes_tokens(conv_id: str, history: list[dict[str, Any]]) -> dict[str, int]:
    """{message id: tokens its kept notes take}, for the sums that decide when to summarize."""
    from . import context
    ids = {m.get("id") for m in history}
    return {mid: context.approx_tokens(text) for mid, text in notes_of(conv_id).items() if mid in ids}


# ---------------------------------------------------------------------------------------------- reuse meter

STATS = "reuse_stats"  # {model_id: {"replies", "followups", "rereads", "read_tokens", "reused_tokens", "last": {...}}}
REREAD_MIN = 1500  # a reply that read fewer fresh tokens than this was quick either way


class _State:
    last_conv = ""  # the chat the engine's main lane holds


state = _State()


def note_timings(conv_id: str, model_id: str | None, timings: dict[str, Any]) -> dict[str, Any] | None:
    """Count how much of this prompt the engine read fresh. A follow-up in the same chat that still read most of
    its prompt fresh is a "re-read": the thing this module is here to stop."""
    if not model_id:
        return None
    fresh = int(timings.get("prompt_n") or 0)
    cached = timings.get("cache_n")
    followup = bool(conv_id) and conv_id == state.last_conv
    state.last_conv = conv_id
    if cached is None:  # an older engine doesn't say
        return None
    cached = int(cached)
    judge_preread(conv_id, model_id, fresh, cached)
    total = fresh + cached
    reread = followup and fresh >= REREAD_MIN and fresh > 0.5 * total
    all_s = db.get_setting(STATS, {}) or {}
    s = all_s.setdefault(model_id, {"replies": 0, "followups": 0, "rereads": 0, "read_tokens": 0, "reused_tokens": 0})
    s["replies"] += 1
    s["followups"] += int(followup)
    s["rereads"] += int(reread)
    s["read_tokens"] += fresh
    s["reused_tokens"] += cached
    s["last"] = {"at": time.time(), "fresh": fresh, "reused": cached, "followup": followup, "reread": reread,
                 "read_seconds": round(float(timings.get("prompt_ms") or 0) / 1000, 1)}
    db.set_setting(STATS, all_s)
    if reread:
        logging.info("chat reuse: read %s of %s tokens again in a follow-up (%s)", fresh, total, model_id)
    return s["last"]


# ---------------------------------------------------------------------------------------------- reading ahead

PREREAD = "preread_stats"  # {model_id: {"runs", "helped", "missed", "off"}}
PREREAD_MISSES = 3         # reading ahead that didn't help this many times in a row is switched off for that model
_pending: dict[str, Any] = {"conv": "", "tokens": 0}


def preread_ok(model_id: str | None) -> bool:
    return bool(model_id) and not ((db.get_setting(PREREAD, {}) or {}).get(model_id) or {}).get("off")


def note_preread(conv_id: str, model_id: str, tokens: int) -> None:
    """A chat was read ahead of the next message. The next reply in it shows whether that helped."""
    _pending.update(conv=conv_id, tokens=int(tokens))
    alls = db.get_setting(PREREAD, {}) or {}
    s = alls.setdefault(model_id, {"runs": 0, "helped": 0, "missed": 0})
    s["runs"] += 1
    db.set_setting(PREREAD, alls)


def judge_preread(conv_id: str, model_id: str, fresh: int, cached: int) -> None:
    """Called with the next reply's numbers. Some models can only reuse a chat from fixed points; if reading ahead
    keeps not helping on this model, it is switched off for it (it would only waste power)."""
    if _pending["conv"] != conv_id or _pending["tokens"] < REREAD_MIN:
        _pending.update(conv="", tokens=0)
        return
    _pending.update(conv="", tokens=0)
    alls = db.get_setting(PREREAD, {}) or {}
    s = alls.setdefault(model_id, {"runs": 0, "helped": 0, "missed": 0})
    if cached >= fresh:
        s["helped"] += 1
        s["missed"] = 0
    else:
        s["missed"] += 1
        if s["missed"] >= PREREAD_MISSES:
            s["off"] = True
    db.set_setting(PREREAD, alls)


def forget_engine() -> None:
    """The engine was restarted or swapped: the next reply reads its chat fresh, and that isn't a re-read."""
    state.last_conv = ""
    _pending.update(conv="", tokens=0)


@router.get("/api/reuse")
async def get_reuse() -> dict[str, Any]:
    from . import llm
    st = llm.manager.status()
    return {"stats": db.get_setting(STATS, {}) or {}, "read_ahead": db.get_setting(PREREAD, {}) or {}, "sticky_notes": db.get_setting("sticky_notes", "auto"),
            "token_ratio": db.get_setting(RATIOS, {}) or {}, "engine": {k: st.get(k) for k in
                                                                        ("model_id", "ctx", "lanes", "bites", "cache_ram_mb")}}


# ---------------------------------------------------------------------------------------------- real token sizes

RATIOS = "token_ratios"  # {model_id: letters per token, measured}
DEFAULT_RATIO = 3.0  # the old guess, kept until a model has been measured
SAFETY = 0.93  # count a little high, so a chat never overflows because of a rounding
SAMPLE = 24000  # characters of the chat to measure at a time
_ratio: dict[str, float] = {}
_current = ""
_real = True


def set_model(model_id: str | None) -> None:
    """The chat model whose measured ratio approx_tokens should use ("" = none loaded: the old guess)."""
    global _current, _real
    _current = model_id or ""
    _real = bool(db.get_setting("real_tokens", True))
    if _current and _current not in _ratio:
        got = (db.get_setting(RATIOS, {}) or {}).get(_current)
        if got:
            _ratio[_current] = float(got)


def chars_per_token() -> float:
    return _ratio.get(_current, DEFAULT_RATIO) if _real else DEFAULT_RATIO


async def measure(base_url: str, model_id: str | None, text: str) -> float | None:
    """Ask the engine how many tokens a piece of this chat really is, and remember the letters-per-token for the
    model (smoothed, and kept inside sane bounds so one odd text can't break the sums)."""
    text = (text or "")[-SAMPLE:]
    if not model_id or len(text) < 2000:
        return None
    try:
        async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=30) as c:
            r = await c.post(f"{base_url}/tokenize", json={"content": text})
        n = len(r.json().get("tokens") or []) if r.status_code == 200 else 0
    except (httpx.HTTPError, ValueError):
        return None
    if n < 200:
        return None
    now = max(2.2, min(4.6, SAFETY * len(text) / n))
    old = _ratio.get(model_id)
    new = round(now if old is None else min(now, 0.7 * old + 0.3 * now), 3)  # quick to count higher, slow to count lower
    _ratio[model_id] = new
    all_r = db.get_setting(RATIOS, {}) or {}
    all_r[model_id] = new
    db.set_setting(RATIOS, all_r)
    return new


# ---------------------------------------------------------------------------------------------- a second lane

LANE_ROOM = 6144  # tokens of extra engine memory for the side lane (a tool pass with its tool list and its answer)
LANE_PROMPT = 4096  # side jobs bigger than this use the main lane, as before
LANE_MIN_CTX = 16384  # small setups keep one lane: the extra memory matters more there


def lane_on() -> bool:
    return bool(db.get_setting("side_lane", True))


def lane_args(help_text: str, ctx: int, max_ctx: int) -> list[str]:
    """Engine switches for two lanes that share one memory, only when this engine build has them."""
    if not lane_on() or ctx < LANE_MIN_CTX or "--kv-unified" not in (help_text or ""):
        return []
    if max_ctx and ctx + LANE_ROOM > max_ctx:
        return []
    return ["--parallel", "2", "--kv-unified"]


def slot_for(lanes: int, body: dict[str, Any]) -> int | None:
    """Which lane a request goes to (None = one lane, let the engine decide as before)."""
    if lanes < 2:
        return None
    size = sum(len(str(m.get("content") or "")) for m in body.get("messages") or []) + len(str(body.get("tools") or ""))
    small = size / DEFAULT_RATIO + int(body.get("max_tokens") or 1024) <= LANE_PROMPT + 1024
    return 1 if small else 0
