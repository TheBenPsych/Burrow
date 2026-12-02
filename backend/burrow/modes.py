"""Automatic modes (v0.18.0): like Claude, the AI decides per message whether to think first or search the web,
instead of you switching things on and off. Each chat can still force a mode: True (always) / False (never) /
"auto" or unset (decide per message).

These are quick word checks (no model call), so they cost nothing. For the web, a "maybe" here is followed by the
chat model's own short "does this need a search?" step in websearch.research, so only real questions go online."""
from __future__ import annotations

import os
import re
from typing import Any

from . import db

Mode = bool | str  # True / False / "auto"


def mode_of(conv: dict[str, Any] | None, key: str) -> Mode:
    v = ((conv or {}).get("settings") or {}).get(key)
    return v if isinstance(v, bool) else "auto"


# ---------------------------------------------------------------- think first

_THINK_WORDS = re.compile(
    r"\b(why|explain|plan|outline|compare|debug|fix|bug|error|calculate|solve|prove|derive|design|analy[sz]e|"
    r"step[- ]by[- ]step|think (hard|carefully|it through)|pros and cons|trade-?offs?|strategy|optimi[sz]e|"
    r"refactor|algorithm|puzzle|riddle|logic|figure out|work out|which is better|should i)\b", re.I)
_STORY_THINK_WORDS = re.compile(
    r"\b(plan|outline|plot|twist|mystery|foreshadow|timeline|continuity|think (hard|carefully|it through)|"
    r"what should happen|story arc|chapter plan)\b", re.I)
_CODE_OR_MATH = re.compile(r"```|Traceback|Exception|\berror:|\w+\(.*\)\s*[{;]|[0-9]\s*[-+*/^=]\s*[0-9(]|\\frac|∫|√")


def needs_thinking(text: str, story: bool) -> bool:
    """Would this message get a better answer if the AI planned first? Simple chat and story turns: no (faster).
    Questions about code, maths, plans, comparisons and "why": yes."""
    t = (text or "").strip()
    if not t:
        return False
    if story:
        return bool(_STORY_THINK_WORDS.search(t))
    if _CODE_OR_MATH.search(t) or _THINK_WORDS.search(t):
        return True
    return len(t) > 700  # a long, detailed request usually deserves a plan


# ---------------------------------------------------------------- web

_WEB_WORDS = re.compile(
    r"\b(latest|newest|current(ly)?|today|tonight|yesterday|this (week|month|year)|right now|recent(ly)?|"
    r"news|price|prices|cost|release[sd]?|version|update[sd]?|weather|score|stock|"
    r"search|look (it )?up|google|online|website|link|source|according to|who won|is .* still|"
    r"20[2-3][0-9])\b", re.I)
_FACT_QUESTION = re.compile(r"^(who|what|when|where|which|how (much|many|old|long|far|do i|does|can i)|is there|are there|"
                            r"does|did|can you find|tell me about)\b", re.I)
_URL = re.compile(r"https?://\S+", re.I)


def might_need_web(text: str, story: bool) -> bool:
    """A cheap first look: could this message need the web? Stories and role-play almost never do (only when
    you ask for it outright); questions about facts, news, prices and versions might."""
    t = (text or "").strip()
    if not t:
        return False
    if re.search(r"\b(search|look (it |this )?up|google|on the web|online)\b", t, re.I) or _URL.search(t):
        return True
    if story:
        return False
    return bool(_WEB_WORDS.search(t)) or (bool(_FACT_QUESTION.search(t)) and t.endswith("?") and len(t) < 400)


def online_allowed() -> bool:
    """Research mode and Web "Always" still respect Settings → Privacy → Going online: Off."""
    return db.get_setting("online_checks", "updates") != "off"


def web_auto_allowed() -> bool:
    """Settings → Privacy: "Let the AI search the web by itself when a question needs it" (on by default).
    Turning off "Going online" (online_checks = off) also stops it."""
    if db.get_setting("online_checks", "updates") == "off":
        return False
    return web_auto_pref()


def web_auto_pref() -> bool:
    """The saved tick box itself. BURROW_WEB_AUTO=0 changes the default (the tests use it so nothing goes online)."""
    return bool(db.get_setting("web_auto", os.environ.get("BURROW_WEB_AUTO", "1") != "0"))


def web_now(conv: dict[str, Any] | None, text: str, story: bool) -> str:
    """"on" = search (the model still decides the words), "maybe" = ask the model whether to search, "off" = don't."""
    m = mode_of(conv, "web")
    if m is True:
        return "on"
    if m is False or not web_auto_allowed():
        return "off"
    return "maybe" if might_need_web(text, story) else "off"
