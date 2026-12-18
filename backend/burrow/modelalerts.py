"""v0.100.0 (batch 20, idea 5): new model alerts.

Once a week, while Burrow is open, it fetches the recommended-models list (from GitHub, the same place updates come
from: nothing about you is sent) and looks for models that are new since last time, fit this PC's graphics card, and
aren't installed. Each one becomes an Inbox card: what it's for, how big it is, and how well it fits. Nothing ever
downloads by itself: "Show me" points to the Models page, where Get it asks as usual.

Off when Settings → Privacy → "What Burrow looks up online" is Nothing, or when the model_alerts setting is off.
The first look only learns the list, so a new install doesn't get a pile of cards.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from . import db, inbox

WEEK = 7 * 86400
TICK_S = 6 * 3600
MOST = 3  # cards in one week at most
ROLE_WORDS = {"chat": "chat and stories", "image": "pictures", "lora": "a picture add-on (LoRA)", "video": "video clips",
              "3d": "3D models", "music": "music"}


def allowed() -> bool:
    return (db.get_setting("online_checks", "updates") != "off" and bool(db.get_setting("model_alerts", True))
            and os.environ.get("BURROW_MODEL_ALERTS", "on") != "off")


def _budget() -> tuple[int, str]:
    from . import fit, gpu
    g = gpu.status()
    return (fit.total_budget_mb(g) if g.get("available") else 0), str(g.get("name") or "")


def fresh(data: dict[str, Any], seen: set[str], budget_mb: int) -> list[dict[str, Any]]:
    """Models in the list that are new since `seen`, fit this card and aren't installed: best fits first."""
    from . import recommend
    out = []
    for key, m in (data.get("models") or {}).items():
        if key in seen or m.get("source") == "soon":
            continue
        try:
            if recommend.installed(m):
                continue
            how = recommend._fit(m, 8192, budget_mb) if budget_mb else "unknown"
        except Exception:  # noqa: BLE001 - a model the list describes in a newer way: skip it, don't stop
            continue
        if how in ("too_big", "soon"):
            continue
        out.append({"key": key, "name": m.get("name", key), "role": m.get("role", ""), "why": m.get("why", ""),
                    "size_gb": m.get("size_gb", 0), "fit": how, "uncensored": bool(m.get("uncensored"))})
    order = {"fits": 0, "good": 0, "ok": 1, "tight": 2}
    out.sort(key=lambda x: order.get(x["fit"], 3))
    return out


def card(m: dict[str, Any], gpu_name: str) -> dict[str, Any]:
    fit_words = {"tight": "fits, just about", "unknown": "couldn't check the graphics card"}.get(m["fit"], "fits well")
    body = (f"{m['why']}\n\nFor: {ROLE_WORDS.get(m['role'], m['role'] or 'Burrow')}. Download: about {m['size_gb']} GB. "
            f"On your {gpu_name or 'graphics card'}: {fit_words}.\n\nNothing downloads by itself. Show me opens the Models "
            "page, where Get it asks first.")
    return inbox.add("suggestion", f"New model that fits your PC: {m['name']}", body, ["Show me", "No thanks"],
                     {"handler": "model_alert", "key": m["key"], "href": "#/setups"})


async def check(force: bool = False) -> list[dict[str, Any]]:
    """One weekly look. Returns the cards it made."""
    if not allowed():
        return []
    state = dict(db.get_setting("model_alerts_state", {}) or {})
    if not force and time.time() - float(state.get("at") or 0) < WEEK:
        return []
    from . import recommend
    data = await recommend.refresh()
    keys = set((data.get("models") or {}).keys())
    state["at"] = time.time()
    if "seen" not in state:  # the first look learns what's there already
        state["seen"] = sorted(keys)
        db.set_setting("model_alerts_state", state)
        return []
    seen = set(state["seen"])
    budget, name = await asyncio.to_thread(_budget)
    made = [card(m, name) for m in fresh(data, seen, budget)[:MOST]]
    state["seen"] = sorted(seen | keys)  # each model is offered once; the rest of a big batch is on the Models page
    db.set_setting("model_alerts_state", state)
    return made


def _on_answer(item: dict[str, Any], text: str) -> str:
    if inbox.yes(text) or text.lower().startswith("show"):
        return "Open All tools → Recommended setups (or Models) to get it. Get it asks before anything downloads."
    return "OK, no download."


inbox.on_answer("model_alert", _on_answer)


async def watch() -> None:
    await asyncio.sleep(180)
    while True:
        try:
            await check()
        except Exception:  # noqa: BLE001 - alerts never stop Burrow
            pass
        await asyncio.sleep(TICK_S)
