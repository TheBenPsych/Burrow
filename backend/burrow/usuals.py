"""v0.94.0 stops asking what you always answer the same (idea batch 18, card 4).

When you pick the same option on the same kind of choice card three times in a row (NeoForge, anime style, a 1 hour
limit), Burrow uses it by itself next time: the chat model is told your usual answer instead of a card being shown,
and one line under the reply says "Using your usual: NeoForge" with a Change button. Change forgets that usual and
asks again. Settings → Chat lists every usual, each one can be cleared.

"The same kind of card" is the same set of options (the question's wording changes from reply to reply, the options
much less). Cards whose options are only yes/no-type words never become usuals: those depend on the moment.
"""

from __future__ import annotations

import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException

from . import db

router = APIRouter()
KEY = "usual_answers"
STREAK = 3
KEEP = 200
GENERIC = {"yes", "no", "ok", "okay", "cancel", "not now", "later", "skip", "go", "stop", "continue", "sure",
           "yes please", "no thanks", "do it", "keep", "keep it", "change it", "try again", "other", "something else"}


def norm(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(label).lower()).strip()


def kind_key(labels: list[str]) -> str:
    """The key of a kind of card: its options, normalised and sorted. "" for cards that never become usuals."""
    words = sorted({norm(x) for x in labels if norm(x)})
    if len(words) < 2 or all(w in GENERIC for w in words):
        return ""
    return "|".join(words)[:300]


def _all() -> dict[str, dict[str, Any]]:
    got = db.get_setting(KEY, {}) or {}
    return got if isinstance(got, dict) else {}


def enabled() -> bool:
    return bool(db.get_setting("learn_usuals", True))


def note(question: str, labels: list[str], picked: str) -> dict[str, Any] | None:
    """A pick on a choice card. Returns the entry (with "usual" set once the streak is reached)."""
    k = kind_key(labels)
    if not k or not picked:
        return None
    every = _all()
    e = every.get(k) or {"picks": []}
    picks = [*(e.get("picks") or []), str(picked)[:60]][-STREAK:]
    e.update(picks=picks, question=str(question)[:200], options=[str(x)[:60] for x in labels][:4], at=time.time())
    if len(picks) >= STREAK and len({norm(p) for p in picks}) == 1:
        e["usual"] = picks[-1]
    elif e.get("usual") and norm(e["usual"]) != norm(picked):
        e.pop("usual", None)
    every[k] = e
    if len(every) > KEEP:
        every = dict(sorted(every.items(), key=lambda kv: kv[1].get("at", 0))[-KEEP:])
    db.set_setting(KEY, every)
    return e


def usual_for(labels: list[str]) -> str:
    """The option you always pick on this kind of card, if there is one (and it's still one of the options)."""
    if not enabled():
        return ""
    k = kind_key(labels)
    e = _all().get(k) if k else None
    u = (e or {}).get("usual") or ""
    return next((x for x in labels if norm(x) == norm(u)), "") if u else ""


def forget(k: str) -> bool:
    every = _all()
    if k not in every:
        return False
    every[k].pop("usual", None)
    every[k]["picks"] = []
    db.set_setting(KEY, every)
    return True


def listing() -> list[dict[str, Any]]:
    return [{"key": k, "question": e.get("question", ""), "usual": e["usual"], "options": e.get("options", []),
             "at": e.get("at", 0)} for k, e in sorted(_all().items(), key=lambda kv: -kv[1].get("at", 0))
            if e.get("usual")]


@router.get("/api/usuals")
def get_usuals() -> dict[str, Any]:
    return {"on": enabled(), "items": listing()}


@router.delete("/api/usuals")
def clear_usual(key: str) -> dict[str, Any]:
    if not forget(key):
        raise HTTPException(404, "That usual answer is already gone.")
    return get_usuals()
