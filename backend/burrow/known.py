"""Known characters and tags: a bundled Danbooru tag list, so Burrow can use the exact tag an anime image model
learned for a character ("albedo (overlord)") instead of a made-up description.

Anime models (Illustrious, NoobAI, Pony...) were trained on Danbooru pictures and their tags. They know thousands of
characters, but only by their exact character tag. "Albedo from Overlord" in plain words draws a random dark-haired
woman; "albedo (overlord)" draws her. This module:

- search(q): tag autocomplete for the Images page and the character editor (characters, series, general tags).
- find_in_text(text): the known characters a message names ("Show Albedo from Overlord" -> albedo (overlord)), used to
  give the chat model the exact tag and to add it to a picture if the model forgot it.
- in_tags(text): which tags in an appearance line are known characters (how well the model probably knows them).
- escape(prompt): ComfyUI reads "(word)" as "make this word stronger" and drops the brackets, so a character tag is
  written "albedo \\(overlord\\)" in the final prompt, the way the model saw it in training.

The list is assets/danbooru_tags.csv.gz: tag, category, post count, aliases. It is a filtered copy of
tags/danbooru.csv from DominikDoom/a1111-sd-webui-tagcomplete (MIT licence): characters with 20+ posts, series with
50+, general tags with 50+ and a few common meta tags. Artist tags are left out.
"""

from __future__ import annotations

import csv
import gzip
import io
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

router = APIRouter()

DATA = Path(__file__).parent / "assets" / "danbooru_tags.csv.gz"
KINDS = {0: "general", 3: "series", 4: "character", 5: "meta"}
HINT_MIN = 50  # characters with fewer Danbooru posts than this are rarely drawn right without a LoRA
QUAL_RE = re.compile(r"\s*\(([^()]*)\)\s*$")
# words that also name characters but are far more likely to mean something else in a message
STOP = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "me", "my", "you", "your", "her", "him", "his",
        "she", "he", "it", "is", "are", "was", "be", "show", "draw", "make", "picture", "image", "photo", "girl", "boy",
        "woman", "man", "user", "please", "with", "from", "as", "like", "who", "what", "this", "that", "i", "we", "they",
        "one", "two", "red", "blue", "black", "white", "green", "pink", "night", "day", "love", "rose", "lily", "sky",
        "star", "moon", "sun", "angel", "queen", "king", "princess", "prince", "witch", "maid", "nurse", "doctor"}
GENERIC_QUALS = {"cosplay", "character", "game", "series", "anime", "manga", "novel", "film", "movie", "the", "of",
                 "and", "no", "series", "franchise", "idolmaster", "vtuber"}


@dataclass
class Tag:
    tag: str  # as written in a prompt: spaces, not underscores
    kind: str
    count: int
    aliases: list[str] = field(default_factory=list)


def norm(s: str) -> str:
    """Lowercase words only: "Re:Zero" -> "re zero", "albedo_(overlord)" -> "albedo overlord"."""
    return " ".join(re.findall(r"[a-z0-9]+", s.lower().replace("_", " ")))


def split_quals(tag: str) -> tuple[str, list[str]]:
    """"albedo (sweets paradise) (genshin impact)" -> ("albedo", ["sweets paradise", "genshin impact"])."""
    quals: list[str] = []
    base = tag
    while True:
        m = QUAL_RE.search(base)
        if not m or m.start() == 0:
            break
        quals.insert(0, m.group(1))
        base = base[:m.start()]
    return base.strip(), quals


@lru_cache(maxsize=1)
def tags() -> list[Tag]:
    if not DATA.exists():
        return []
    out: list[Tag] = []
    with gzip.open(DATA, "rt", encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if len(row) < 3:
                continue
            try:
                kind = KINDS.get(int(row[1]))
                count = int(row[2])
            except ValueError:
                continue
            if not kind:
                continue
            aliases = [a.replace("_", " ") for a in (row[3].split(",") if len(row) > 3 and row[3] else [])
                       if a and not a.startswith("/")]
            out.append(Tag(row[0].replace("_", " "), kind, count, aliases))
    out.sort(key=lambda t: -t.count)
    return out


@lru_cache(maxsize=1)
def _by_tag() -> dict[str, Tag]:
    d: dict[str, Tag] = {}
    for t in tags():
        d.setdefault(t.tag.lower(), t)
    return d


@lru_cache(maxsize=1)
def _common_words() -> frozenset[str]:
    """Words that are ordinary picture words (they appear in popular general tags): never a character on their own."""
    words: set[str] = set(STOP)
    for t in tags():
        if t.kind == "general" and t.count >= 300:
            words.update(norm(t.tag).split())
    return frozenset(words)


@lru_cache(maxsize=1)
def _names() -> dict[str, list[tuple[Tag, list[str]]]]:
    """Character name (normalized, without the series in brackets) -> [(tag, its qualifiers normalized)]."""
    idx: dict[str, list[tuple[Tag, list[str]]]] = {}
    for t in tags():
        if t.kind != "character" or t.count < HINT_MIN:
            continue
        base, quals = split_quals(t.tag)
        nq = [norm(q) for q in quals]
        keys = {norm(base)}
        words = norm(base).split()
        if len(words) == 2:  # Danbooru writes Japanese names family name first: "hakurei reimu" = "reimu hakurei"
            keys.add(f"{words[1]} {words[0]}")
        for a in t.aliases:
            ab, aq = split_quals(a)
            if ab and len(norm(ab)) >= 3:
                keys.add(norm(ab))
            nq += [norm(q) for q in aq if norm(q) not in nq]  # "yuna (final fantasy)" names the series in words
        for k in keys:
            if k:
                idx.setdefault(k, []).append((t, nq))
    return idx


def known_tag(tag: str) -> Tag | None:
    return _by_tag().get(re.sub(r"\s+", " ", tag.replace("_", " ").replace("\\", "")).strip().lower())


def how_well(count: int) -> str:
    """How likely an anime model is to draw a character from its tag alone, from how many Danbooru pictures it has."""
    if count >= 1000:
        return "well"
    if count >= 200:
        return "probably"
    if count >= HINT_MIN:
        return "maybe"
    return "unlikely"


def _qual_hit(quals: list[str], text: str) -> bool:
    for q in quals:
        if not q:
            continue
        if f" {q} " in text:
            return True
        words = [w for w in q.split() if len(w) >= 4 and w not in GENERIC_QUALS]
        if any(f" {w} " in text for w in words):
            return True
    return False


def find_in_text(text: str, limit: int = 4, skip: Any = ()) -> list[dict[str, Any]]:
    """Known characters a message names: [{name, tag, count, how}] (most likely first).

    A name only counts when it's safe: a series in the text that matches the tag's ("Albedo from Overlord"), or a
    full multi-word name ("hatsune miku"), or a single unusual word that is a character's whole tag ("frieren").
    A bare first name whose tag has a series ("Yuna" -> "yuna (ff10)") needs the series named too, because it's
    usually someone's own character. Ordinary words ("rain", "angel") never count on their own, and nor do the names
    in skip (the user's own saved characters)."""
    own = {norm(x) for x in skip if norm(x)}
    own |= {w.split()[0] for w in own}  # "Yuna Reyes" is also called "Yuna"
    words = norm(text).split()
    if not words:
        return []
    idx = _names()
    common = _common_words()
    taken = [False] * len(words)
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n in range(min(5, len(words)), 0, -1):
        for i in range(len(words) - n + 1):
            if any(taken[i:i + n]):
                continue
            key = " ".join(words[i:i + n])
            cands = idx.get(key)
            if not cands or key in own:
                continue
            single = n == 1
            rest = f" {' '.join(words[:i] + ['|'] + words[i + n:])} "  # the series must be named apart from the name
            hit = [c for c in cands if _qual_hit(c[1], rest)]
            if single and not hit and (key in common or len(key) < 3 or key.isdigit()):
                continue
            # the plain character (one qualifier, or none) before costume variants like "(summer)"
            pool = hit or cands
            pool = sorted(pool, key=lambda c: (len(c[1]) > 1, -c[0].count))
            best = pool[0][0]
            if not hit:
                plain = [c for c in cands if not c[1]]
                if plain:
                    best = plain[0][0]
                    if single and best.count < 300:
                        continue
                elif single:  # a bare first name and no series named: not enough to be sure
                    continue
                else:  # only "name (series)" tags and no series in the text: clear only if one is far more popular
                    top = sorted(cands, key=lambda c: -c[0].count)
                    if len(top) > 1 and top[0][0].count < 3 * top[1][0].count:
                        continue
                    if single and top[0][0].count < 300:
                        continue
                    best = top[0][0]
            if best.tag in seen:
                continue
            seen.add(best.tag)
            for j in range(i, i + n):
                taken[j] = True
            found.append({"name": key, "tag": best.tag, "count": best.count, "how": how_well(best.count)})
    found.sort(key=lambda f: text.lower().find(f["name"].split()[0]))
    return found[:limit]


def in_tags(text: str) -> list[dict[str, Any]]:
    """The known characters written as tags in a comma-separated line: [{tag, count, how}]."""
    out: list[dict[str, Any]] = []
    for part in re.sub(r":[\d.]+\)", ")", (text or "").replace("\\", "")).split(","):
        p = part.strip()
        while p.startswith("(") and p.count("(") > p.count(")"):  # the edge of a "(tags:1.2)" group
            p = p[1:].strip()
        while p.endswith(")") and p.count(")") > p.count("("):
            p = p[:-1].strip()
        t = known_tag(p)
        if t and t.kind == "character" and t.tag not in [o["tag"] for o in out]:
            out.append({"tag": t.tag, "count": t.count, "how": how_well(t.count)})
    return out


def has_tag(text: str, tag: str) -> bool:
    return f" {norm(tag)} " in f" {norm(text)} "


def add_tag(line: str, tag: str) -> str:
    """Put a character tag at the front of an appearance line (after a leading "adult" or people count)."""
    line = (line or "").strip().strip(",").strip()
    if has_tag(line, tag):
        return line
    parts = [p.strip() for p in line.split(",") if p.strip()]
    at = 0
    while at < len(parts) and re.fullmatch(r"adult|solo|\d+(girls?|boys?|others?)|multiple (girls|boys)", parts[at],
                                           re.I):
        at += 1
    parts.insert(at, tag)
    return ", ".join(parts)


ESC_RE = re.compile(r"(?<![\\\w])([A-Za-z0-9][^,()\\]*?)((?:\s\([^()\\:,]+\))+)")


def escape(prompt: str) -> str:
    """Write known "name (series)" tags with escaped brackets so ComfyUI keeps them as part of the name."""
    if "(" not in (prompt or ""):
        return prompt

    def fix(m: re.Match[str]) -> str:
        whole = m.group(0)
        if not known_tag(whole):
            return whole
        return m.group(1) + m.group(2).replace("(", "\\(").replace(")", "\\)")
    return ESC_RE.sub(fix, prompt)


def hint_lines(found: list[dict[str, Any]]) -> str:
    """The note for a chat model: the exact tag for each known character named."""
    return "\n".join(f"  - {f['name'].title()}: {f['tag']}" for f in found)


def search(q: str, kind: str | None = None, limit: int = 12) -> list[dict[str, Any]]:
    """Tag autocomplete: tags (or their aliases) starting with q, then tags with a word starting with q;
    most used first."""
    qn = re.sub(r"\s+", " ", q.replace("_", " ")).strip().lower()
    if len(qn) < 2:
        return []
    first: list[dict[str, Any]] = []
    later: list[dict[str, Any]] = []
    word_q = " " + qn
    for t in tags():
        if kind and t.kind != kind:
            continue
        low = t.tag.lower()
        if low.startswith(qn):
            first.append(_out(t))
        elif any(a.lower().startswith(qn) for a in t.aliases):
            first.append(_out(t, next(a for a in t.aliases if a.lower().startswith(qn))))
        elif len(later) < limit and (word_q in " " + low.replace("(", " ")):
            later.append(_out(t))
        if len(first) >= limit:
            break
    return (first + later)[:limit]


def _out(t: Tag, alias: str = "") -> dict[str, Any]:
    d: dict[str, Any] = {"tag": t.tag, "kind": t.kind, "count": t.count}
    if alias:
        d["alias"] = alias
    if t.kind == "character":
        d["how"] = how_well(t.count)
    return d


# ---------------- API ----------------

@router.get("/api/tags/search")
def api_search(q: str = Query("", max_length=100), kind: str | None = Query(None, pattern="^(general|series|character|meta)$"),
               limit: int = Query(12, ge=1, le=40)) -> list[dict[str, Any]]:
    return search(q, kind, limit)


@router.get("/api/tags/check")
def api_check(text: str = Query("", max_length=4000)) -> dict[str, Any]:
    """Known characters in an appearance line (tags) and the ones a plain sentence names."""
    return {"tags": in_tags(text), "named": find_in_text(text)}


def warm() -> None:
    """Load the list ahead of time (a background thread at startup), so the first search is quick."""
    try:
        _names()
        _common_words()
    except (OSError, EOFError, csv.Error, io.UnsupportedOperation):  # a damaged file only turns the helpers off
        pass


# ---------------- other clothes for a known character ----------------

CHANGE_WEIGHT = 1.2


def _top_level(prompt: str) -> list[str]:
    """Split a prompt on the commas that aren't inside a "(tags:1.2)" group."""
    parts, depth, cur = [], 0, []
    for ch in prompt:
        if ch == "(" :
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur).strip())
    return [p for p in parts if p]


def change_wins(prompt: str, dropped: list[str], has_known: bool) -> tuple[str, list[str]]:
    """Make asked-for clothes (or no clothes) win over a character's usual outfit.

    A character tag like "albedo (overlord)" pulls in her white dress on its own, and a saved look's outfit does the
    same, so "albedo (overlord), nude" still draws the dress. When the picture asks for other clothes: the asked-for
    clothing tags move to the front, a little stronger, and the usual outfit pieces that were left out of the look go
    into "things to avoid". Returns (prompt, tags to avoid)."""
    from .training import is_clothing  # late import: training imports images, which imports this module
    if not dropped and not has_known:
        return prompt, []
    parts = _top_level(prompt)
    asked = [p for p in parts if "(" not in p and is_clothing(p)]
    if not asked:
        return prompt, []
    rest = [p for p in parts if p not in asked]
    lead = 0
    while lead < len(rest) and re.fullmatch(r"adult|solo|\d+(girls?|boys?|others?)|multiple (girls|boys)", rest[lead],
                                            re.I):
        lead += 1
    out = rest[:lead] + [f"({a}:{CHANGE_WEIGHT:g})" for a in asked] + rest[lead:]
    asked_words = {w for a in asked for w in re.findall(r"[a-z]+", a.lower()) if is_clothing(w)}
    avoid = []
    for d in dropped:
        d = d.strip()
        words = {w for w in re.findall(r"[a-z]+", d.lower()) if is_clothing(w)}
        if d and not (words & asked_words) and d.lower() not in [a.lower() for a in avoid]:
            avoid.append(d)  # "white dress" goes, but not when a different dress was asked for
    return ", ".join(out), avoid
