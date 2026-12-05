"""v0.60.0 Every picture checked against what you asked.

After a picture is drawn on a tag model (Illustrious, Pony, SDXL anime), the picture tagger (on the processor) reads
what is really in it and ticks off what you asked for: how many people, clothes, things in their hands, the place.
If something clearly asked for is missing, the picture is drawn again with a new seed (up to twice), and the best
drawing is kept. Natural-language models (Flux, Chroma, Z-Image) are left alone: the tagger can't read their prompts.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import db

SEEN = 0.35
PASS = 0.6  # share of the checkable tags that must be seen
MAX_REDRAWS = 2
COUNT_TAGS = {"1girl", "2girls", "3girls", "1boy", "2boys", "3boys", "solo", "no humans", "multiple girls", "multiple boys"}
SKIP = re.compile(r"^(masterpiece|best quality|high quality|absurdres|highres|newest|very aesthetic|amazing quality|"
                  r"score_\d.*|source_.*|rating_.*|safe|sensitive|nsfw|explicit|questionable|general|ultra detailed|"
                  r"detailed.*|sharp focus|depth of field|lighting|soft lighting|cinematic.*|8k|4k|"
                  r"looking at viewer|smile|.*expression|.*shot|close-up|from (above|below|side|behind)|upper body|"
                  r"full body|cowboy shot|portrait|.* style|anime|realistic|photorealistic)$")


def on() -> bool:
    return bool(db.get_setting("picture_check", True))


def checkable(prompt: str) -> list[str]:
    """The asked-for tags the tagger can see: things, clothes, places and how many people. Weights and quality tags are
    dropped; only tags the tagger knows are kept."""
    from . import tagger
    try:
        known = {n for n, _cat in tagger._load_names()}
    except Exception:  # noqa: BLE001 - no tagger: nothing to check
        return []
    out: list[str] = []
    for raw in (prompt or "").split(","):
        t = re.sub(r":[\d.]+\)?$", "", raw.strip().strip("()")).strip("() ").lower().replace("_", " ")
        if not t or SKIP.match(t) or t in out:
            continue
        if t in known or t in COUNT_TAGS:
            out.append(t)
    return out[:24]


def score(src: Path, wanted: list[str]) -> tuple[float, list[str]]:
    """(share of wanted tags seen, the ones missing). How many people must match exactly."""
    from . import tagger
    if not wanted:
        return 1.0, []
    try:
        general, _ = tagger.raw_tags(src.read_bytes())
    except Exception:  # noqa: BLE001
        return 1.0, []
    seen = {n.replace("_", " "): sc for n, sc in general}
    missing = [w for w in wanted if seen.get(w, 0.0) < SEEN]
    counts = [w for w in wanted if w in COUNT_TAGS and w not in ("solo", "multiple girls", "multiple boys")]
    for c in counts:  # 2girls asked, 1girl seen: wrong, however the rest looks
        others = [k for k in COUNT_TAGS if k != c and k[0].isdigit() and _kind(k) == _kind(c) and seen.get(k, 0) > seen.get(c, 0)]
        if others and c not in missing:
            missing.append(c)
    return (len(wanted) - len(missing)) / len(wanted), missing


def _kind(t: str) -> str:
    return re.sub(r"s$", "", t[1:])


def worth_checking(p: dict[str, Any], family: str, uses_tags: bool) -> bool:
    return on() and uses_tags and family in ("sdxl", "sd15") and not p.get("init_image") and not p.get("scratch")
