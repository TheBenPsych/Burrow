"""v0.58.0 See your speed.

- "Why was that slow?": every reply and picture keeps how long each step took. The slowest step is marked, and when
  something can be done about it there is a Fix it button.
- Real speed on every model: words a second, seconds a picture and how long loading takes, timed on this PC as you
  use them (the model menu shows them).
- Slowdown alarm: speeds are kept per Burrow version. A few uses after an update, if something got clearly slower
  than on the version before, the Inbox says so and offers to go back, send a report, or keep it.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter

from . import config, db

router = APIRouter()

REAL = "real_speed"  # {model_id: {"tok_s", "load_s", "pic_s", "n"}}
BY_VERSION = "speed_by_version"  # {version: {model_id: {"tok_s": avg, "pic_s": avg, "n": count}}}
ALARM_AFTER = 5  # uses on the new version before comparing
SLOWER = 0.75  # under 75% of the old speed (or 1/0.75 the time) counts as slower
WORDS_PER_TOKEN = 0.75


def _avg(old: float | None, new: float, n: int) -> float:
    return round(new if not old else (old * min(n, 10) + new) / (min(n, 10) + 1), 2)


# ---------------------------------------------------------------------------------------------- real speed

def setup_of(status: dict[str, Any] | None) -> dict[str, Any]:
    """v0.89.1: how the chat model was loaded when a speed was timed. A model with some experts in normal RAM, or a
    much longer chat memory, is slower for that reason, not because of an update."""
    st = status or {}
    return {"ctx": int(st.get("ctx") or 0), "ram": bool(int(st.get("cpu_moe") or 0) > 0
                                                         or int(st.get("gpu_layers", -1) if st.get("gpu_layers") is not None else -1) >= 0)}


def note_chat(model_id: str | None, timings: dict[str, Any], status: dict[str, Any] | None = None) -> None:
    tps = float(timings.get("predicted_per_second") or 0)
    if not model_id or tps <= 0 or int(timings.get("predicted_n") or 0) < 20:
        return
    _note(model_id, "tok_s", tps, setup_of(status) if status is not None else None)


def note_load(model_id: str | None, seconds: float) -> None:
    if model_id and seconds > 0:
        r = db.get_setting(REAL, {}) or {}
        rec = dict(r.get(model_id) or {})
        rec["load_s"] = _avg(rec.get("load_s"), seconds, int(rec.get("loads") or 0))
        rec["loads"] = int(rec.get("loads") or 0) + 1
        # v0.91.5: the menu shows the last three loads, so a faster update shows up at once (the long average kept
        # slow loads from weeks ago and read 32 s while Qwen4 loaded in about 24)
        # v0.96.2: start the list again once (it held a load slowed by an engine download)
        old = [float(x) for x in rec.get("load_recent") or []] if rec.get("recent_v") == 2 else []
        rec["load_recent"], rec["recent_v"] = (old + [round(seconds, 1)])[-3:], 2
        r[model_id] = rec
        db.set_setting(REAL, r)


def note_picture(job: dict[str, Any]) -> None:
    """Seconds for one 1024x1024 picture at the job's steps (bigger and batched jobs are scaled down to that)."""
    p = job["params"]
    secs = float(job.get("drew_seconds") or 0)
    mp = int(p.get("width") or 1024) * int(p.get("height") or 1024) / (1024 * 1024)
    n = max(1, int(job.get("batch") or 1))
    if secs <= 0 or not p.get("model_id"):
        return
    _note(p["model_id"], "pic_s", secs / n / max(mp, 0.25))


def _note(model_id: str, key: str, value: float, setup: dict[str, Any] | None = None) -> None:
    r = db.get_setting(REAL, {}) or {}
    rec = dict(r.get(model_id) or {})
    n = int(rec.get(f"{key}_n") or 0)
    rec[key] = _avg(rec.get(key), value, n)
    rec[f"{key}_n"] = n + 1
    r[model_id] = rec
    db.set_setting(REAL, r)
    _note_version(model_id, key, value, setup)


def real_speed() -> dict[str, Any]:
    """{model_id: {"words_s", "tok_s", "load_s", "pic_s"}} for the model menu."""
    out = {}
    for mid, rec in (db.get_setting(REAL, {}) or {}).items():
        row: dict[str, Any] = {}
        if rec.get("tok_s"):
            row["tok_s"] = rec["tok_s"]
            row["words_s"] = round(rec["tok_s"] * WORDS_PER_TOKEN)
        recent = rec.get("load_recent") or []
        if recent:
            row["load_s"] = round(sum(recent) / len(recent))
        elif rec.get("load_s"):
            row["load_s"] = round(rec["load_s"])
        if rec.get("pic_s"):
            row["pic_s"] = round(rec["pic_s"], 1)
        if row:
            out[mid] = row
    return out


# ---------------------------------------------------------------------------------------------- slowdown alarm

def _note_version(model_id: str, key: str, value: float, setup: dict[str, Any] | None = None) -> None:
    allv = db.get_setting(BY_VERSION, {}) or {}
    ver = dict(allv.get(config.VERSION) or {})
    rec = dict(ver.get(model_id) or {})
    if setup:
        rec["setup"] = setup
    n = int(rec.get(f"{key}_n") or 0)
    rec[key] = _avg(rec.get(key), value, n)
    rec[f"{key}_n"] = n + 1
    ver[model_id] = rec
    allv[config.VERSION] = ver
    if len(allv) > 6:  # the last few versions are enough
        from .updater import parse_version
        for old in sorted(allv, key=parse_version)[:-6]:
            allv.pop(old, None)
    db.set_setting(BY_VERSION, allv)
    check_slowdown(model_id, key)


def _previous_version() -> str | None:
    from .updater import parse_version
    allv = db.get_setting(BY_VERSION, {}) or {}
    older = [v for v in allv if parse_version(v) < parse_version(config.VERSION)]
    return max(older, key=parse_version) if older else None


def slowdown(model_id: str, key: str) -> dict[str, Any] | None:
    """Compare this version with the one before for one model and one kind of speed."""
    allv = db.get_setting(BY_VERSION, {}) or {}
    prev = _previous_version()
    if not prev:
        return None
    now = (allv.get(config.VERSION) or {}).get(model_id) or {}
    before = (allv.get(prev) or {}).get(model_id) or {}
    if int(now.get(f"{key}_n") or 0) < ALARM_AFTER or int(before.get(f"{key}_n") or 0) < 3:
        return None
    a, b = float(before.get(key) or 0), float(now.get(key) or 0)
    if a <= 0 or b <= 0:
        return None
    # tok_s: higher is better; pic_s: lower is better
    ratio = b / a if key == "tok_s" else a / b
    if ratio >= SLOWER:
        return None
    out = {"model_id": model_id, "key": key, "before": a, "now": b, "from": prev, "to": config.VERSION,
           "slower_pct": round((1 - ratio) * 100)}
    why = setup_change(before.get("setup"), now.get("setup"))
    if why:
        out["why"] = why
    return out


def setup_change(a: dict[str, Any] | None, b: dict[str, Any] | None) -> str:
    """The plain reason two speeds differ when the model was loaded differently ("" when it wasn't)."""
    if not a or not b:
        return ""
    if b.get("ram") and not a.get("ram"):
        return ("The chat model is loaded differently now: part of it sits in normal RAM (to give it a longer chat "
                "memory), which is slower than having it all on the graphics card. That isn't the update itself.")
    if int(b.get("ctx") or 0) >= 2 * int(a.get("ctx") or 1) and int(a.get("ctx") or 0):
        return (f"The chat model now has a longer chat memory ({int(b['ctx']) // 1024}K instead of "
                f"{int(a['ctx']) // 1024}K), which makes long replies a little slower. That isn't the update itself.")
    return ""


def check_slowdown(model_id: str, key: str) -> dict[str, Any] | None:
    s = slowdown(model_id, key)
    if not s:
        return None
    told = db.get_setting("slowdown_told", {}) or {}
    tag = f"{config.VERSION}|{model_id}|{key}"
    if told.get(tag):
        return None
    told[tag] = time.time()
    db.set_setting("slowdown_told", told)
    from . import inbox, safeupdate
    m = db.get_model(model_id) or {}
    what = "Pictures" if key == "pic_s" else "Replies"
    unit = "s a picture" if key == "pic_s" else "tokens a second"
    body = (f"{what} with {m.get('name') or 'this model'} got about {s['slower_pct']}% slower after the update.\n\n"
            f"Before (v{s['from']}): {s['before']} {unit}\nNow (v{s['to']}): {s['now']} {unit}"
            + (f"\n\n{s['why']}" if s.get("why") else ""))
    opts = (["Go back to v" + s["from"]] if safeupdate.can_roll_back() else []) + ["Copy a report for Claude", "Keep it"]
    inbox.add("question", f"{what} got slower after the update", body, opts,
              ref={"handler": "slowdown", **{k: str(v) for k, v in s.items()}})
    return s


async def _on_answer(item: dict[str, Any], text: str) -> str:
    from . import safeupdate
    ref = item["ref"]
    if text.startswith("Go back"):
        if not safeupdate.can_roll_back():
            return "Going back only works in the desktop app."
        db.set_setting("skip_version", config.VERSION)
        return await safeupdate.roll_back(ref["from"])
    if text.startswith("Copy"):
        return (f"Burrow slowdown report: {ref.get('key')} for model {ref.get('model_id')} went from {ref.get('before')} "
                f"(v{ref.get('from')}) to {ref.get('now')} (v{ref.get('to')}), {ref.get('slower_pct')}% slower.")
    return "Kept. Burrow won't mention it again for this version."


try:
    from . import inbox as _inbox
    _inbox.on_answer("slowdown", _on_answer)
except Exception:  # noqa: BLE001
    pass


# ---------------------------------------------------------------------------------------------- why was that slow?

def _parts(pairs: list[tuple[str, float]]) -> list[dict[str, Any]]:
    out = [{"what": w, "seconds": round(max(0.0, s), 1)} for w, s in pairs if s and s >= 0.05]
    if out:
        slow = max(out, key=lambda x: x["seconds"])
        slow["slowest"] = True
    return out


def picture_timeline(job: dict[str, Any]) -> dict[str, Any]:
    m = job.get("marks") or {}
    t0 = job.get("created_at") or 0
    picked = m.get("picked") or t0
    first = job.get("first_step_at")
    drawn = m.get("drawn")
    end = time.time()
    pairs = [("Waiting in line", picked - t0)]
    if m.get("ready_to_room"):
        pairs.append(("Waiting for other jobs and checking the card", m["ready_to_room"] - picked))
    if m.get("room") and m.get("ready_to_room"):
        pairs.append(("Making room on the graphics card", m["room"] - m["ready_to_room"]))
    if m.get("engine") and m.get("room"):
        pairs.append(("Starting the picture engine", m["engine"] - m["room"]))
    if first and job.get("started_at"):
        pairs.append(("Loading the picture model", first - job["started_at"]))
    if first and drawn:
        pairs.append(("Drawing", drawn - first))
    if drawn:
        pairs.append(("Touch-ups and saving", end - drawn))
    parts = _parts(pairs)
    return {"parts": parts, "total": round(end - t0, 1), **_picture_fix(parts, job)}


def _picture_fix(parts: list[dict[str, Any]], job: dict[str, Any]) -> dict[str, Any]:
    slow = next((p for p in parts if p.get("slowest")), None)
    if not slow or slow["seconds"] < 8:
        return {}
    w = slow["what"]
    if w == "Making room on the graphics card":
        return {"why": "The chat model had to leave the graphics card first.",
                "fix": None if db.get_setting("keep_warm", True) else
                {"label": "Keep models ready in spare RAM", "action": "setting", "key": "keep_warm", "value": True}}
    if w == "Loading the picture model":
        return {"why": "The picture model was loaded from the drive.",
                "fix": {"label": "Check where models load fastest", "action": "open", "to": "settings/memory"}}
    if w == "Waiting in line":
        return {"why": "Other pictures were being made first."}
    if w == "Drawing":
        from . import speedup
        if not speedup.profile(job["params"].get("model_file") or "") and not (db.get_setting(speedup.PROFILES, {}) or {}):
            return {"why": "Drawing is the main work. The speed test can find a faster way on your PC.",
                    "fix": {"label": "Run the speed test", "action": "open", "to": "settings/pictures"}}
    return {}


def reply_explain(stats: dict[str, Any], keep_warm: bool | None = None) -> dict[str, Any]:
    """From a reply's saved stats: each part's time, the slowest marked, and what would help."""
    steps = [(s.get("text", ""), float(s.get("secs") or 0)) for s in stats.get("steps") or [] if s.get("secs")]
    read_s = float(stats.get("read_s") or 0)
    write_s = float(stats.get("write_s") or 0)
    pairs = steps + [("Reading the chat", read_s), ("Writing the reply", write_s)]
    parts = _parts(pairs)
    out: dict[str, Any] = {"parts": parts}
    slow = next((p for p in parts if p.get("slowest")), None)
    if not slow or slow["seconds"] < 6:
        return out
    w = slow["what"]
    if w == "Reading the chat" and int(stats.get("read_n") or 0) > 4000:
        out["why"] = (f"It read {int(stats['read_n']):,} tokens of the chat again before answering. Summarizing older "
                      "messages makes that shorter.")
        out["fix"] = {"label": "Summarize older messages now", "action": "compact"}
    elif w.lower().startswith(("swapping back", "loading", "switching")):
        out["why"] = "The chat model had to come back to the graphics card after pictures."
        if not (db.get_setting("keep_warm", True) if keep_warm is None else keep_warm):
            out["fix"] = {"label": "Keep models ready in spare RAM", "action": "setting", "key": "keep_warm", "value": True}
    elif w == "Writing the reply" and 0 < float(stats.get("tps") or 0) < 6:
        out["why"] = ("The model wrote slowly, which usually means part of it doesn't fit on the graphics card and runs "
                      "on the processor. A smaller memory size or a smaller model fixes that.")
        out["fix"] = {"label": "Choose a model that fits better", "action": "open", "to": "models"}
    return out


# ---------------------------------------------------------------------------------------------- API

@router.get("/api/speed/real")
def get_real() -> dict[str, Any]:
    return real_speed()

