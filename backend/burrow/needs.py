"""v1.0.6 (Ben: "Give them the option, otherwise the model will tell them it will try doing its own of whatever they
want; if it's not capable at all it tells them it cannot do it without that model").

When a message asks for something a model the user doesn't have would do (a picture, a clip, music, a sound effect),
a card under the reply offers models that fit this PC, each with a Get it button. Nothing downloads until one is
pressed. Where Burrow can still try without that model (a picture as a simple code drawing), the card also has
"Try without it", and the reply says so. Where it can't (clips, music, sound effects), the reply says plainly that it
needs the model.
"""

from __future__ import annotations

import re
import time
from typing import Any

TRY_SAY = "Try it your own way with what I have installed"
_TRY = re.compile(r"^\s*try it your own way with what i have installed\b", re.I)

# kind: (the ask, what it needs in plain words, what Burrow can do without it or "")
KINDS: dict[str, tuple[re.Pattern[str], str, str]] = {
    "clip": (re.compile(r"\b(make (it|this|her|him|them) move|animate (it|this|her|him|them)|(make|create|generate) "
                        r"(me )?(a |an )?(\d+ ?s(econd)? |short |quick )?(video|clip|animation))\b", re.I),
             "a video model", ""),
    "music": (re.compile(r"\b(make|create|generate|compose|write|play|give me)\b.{0,40}\b(song|music|loop|melody|beat|"
                         r"jingle|soundtrack|lullaby|tune|instrumental)\b", re.I),
              "a music model", ""),
    "sfx": (re.compile(r"\b(sound ?effects?|sfx|(make|create|generate) (a |the |me a )?(short )?sound (of|for|when)\b)",
                       re.I),
            "a sound-effects model", ""),
    "picture": (re.compile(r"^\s*(please )?(can you |could you )?(draw|paint|sketch|illustrate)\b|\b(make|create|generate) "
                           r"(me )?(a |an )?(picture|image|drawing|illustration|portrait|wallpaper) of\b", re.I),
                "a picture model", "a simple drawing made with code (an SVG picture)"),
}
_NOT = re.compile(r"\b(playlist|recommend|suggest|lyrics? (to|of|for)|how (do|to|can)|what is|explain|code for|script)\b",
                  re.I)
# things the chat model draws itself (as code), so a picture model isn't needed
_DIAGRAM = re.compile(r"\b(flow ?chart|diagram|chart|graph|map|table|tree|timeline|layout|floor ?plan|uml|mind ?map|"
                      r"svg|logo|icon|ascii)\b", re.I)
_OFFERED: dict[str, float] = {}


def which(text: str) -> str:
    """The kind of model this message needs, or ""."""
    t = (text or "").strip()
    if not t or len(t) > 600 or _NOT.search(t):
        return ""
    kind = next((k for k, (rx, _, _) in KINDS.items() if rx.search(t)), "")
    return "" if kind == "picture" and _DIAGRAM.search(t) else kind


def ready(kind: str) -> bool:
    from . import music, pictures, video
    try:
        if kind == "picture":
            return bool(pictures.image_models())
        if kind == "clip":
            return any(e["ready"] for e in video.engines_out())
        if kind == "music":
            return music.any_ready()
        if kind == "sfx":
            return bool(music.SFX.status()["ready"])
    except Exception:  # noqa: BLE001 - can't tell: don't nag
        return True
    return True


def _budget() -> int:
    from . import fit, gpu
    try:
        return int(fit.total_budget_mb(gpu.status()) or 0)
    except Exception:  # noqa: BLE001
        return 0


def options(kind: str) -> list[dict[str, Any]]:
    """Models for this kind that fit this PC, best first, each with a Get it button."""
    from . import chatfirst, music, video
    budget = _budget()
    if kind == "picture":
        return [{"label": o["name"], "detail": f"{o['why'][:140]} {o['size_gb']:g} GB.".strip(),
                 "badge": "Installed" if o["installed"] else "", "do": {"type": "get_model", "value": o["key"]}}
                for o in chatfirst._model_options("image", "") if not o["installed"]][:2]
    if kind == "clip":
        es = [e for e in video.engines_out() if "image" in e["modes"] and e["key"] != "wan22_motion"
              and e.get("fit") != "too_big"]
        es.sort(key=lambda e: not e["recommended"])
        return [{"label": e["label"], "detail": f"{e['about'][:140]} {e['missing_mb'] / 1024:.0f} GB to download.",
                 "do": {"type": "get_video", "value": e["key"]}} for e in es[:2]]
    keys = ("music", "music_long") if kind == "music" else ("sfx",)
    out = []
    for k in keys:
        kit = music.KITS[k]
        if budget and kit.need_mb({}).get("min_mb", 0) > budget:
            continue  # doesn't fit this graphics card
        st = kit.status()
        out.append({"label": st["label"], "detail": f"{st['about'][:140]} {st['missing_mb'] / 1024:.0f} GB to download.",
                    "do": {"type": "get_music", "value": k}})
    return out


def offer(cid: str, kind: str) -> str:
    """Put the Get it card under this reply (once per ask) and return the note for the reply."""
    _, need, without = KINDS[kind]
    if not cid:
        return ""
    fresh = time.time() - _OFFERED.get(f"{cid}:{kind}", 0) > 120
    opts = options(kind)
    if fresh:
        _OFFERED[f"{cid}:{kind}"] = time.time()
        if without:
            opts = [*opts[:3], {"label": "Try without it", "detail": f"Burrow tries {without} with what's installed.",
                                "do": {"type": "send", "value": TRY_SAY}}]
        if opts:
            from . import chatfirst
            chatfirst._card(cid, f"This needs {need}. Get one that fits your PC?", opts, 0, kind="models",
                            context="Nothing downloads until you press Get it.")
    return note(kind, bool(opts))


def note(kind: str, card: bool = True) -> str:
    _, need, without = KINDS[kind]
    where = ("a card under this reply offers ones that fit this PC, with a Get it button" if card
             else "none that fit this PC were found; the Models page lists every one")
    if without:
        return (f"NEEDS A MODEL: this ask needs {need}, and none is installed ({where}). Say that in one line, and say "
                f"that if they'd rather not get one, you can try your own way instead: {without}. Don't make it yet, "
                "and don't write a page or code now.")
    return (f"NEEDS A MODEL: this ask needs {need}, and none is installed ({where}). Say plainly in one or two "
            "sentences that Burrow can't do this without that model. Don't make a web page, code, a player or any "
            "other stand-in.")


def tried_without(text: str) -> str:
    """The note when the user pressed "Try without it"."""
    if not _TRY.search(text or ""):
        return ""
    return ("The user chose to go without the missing model. Say in one short line that you'll try it your own way "
            "with what's installed, then do it now (for a picture: a simple SVG drawing in an artifact).")
