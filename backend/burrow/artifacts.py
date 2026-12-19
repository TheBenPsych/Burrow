"""Artifacts and pick lists: the format the chat model uses to show things live in Burrow.

The model is taught one small, forgiving convention (see PROMPT):

    <artifact id="todo-app" type="html" title="To-do app">
    ...the whole file...
    </artifact>

    <choices>
    - First option
    - Second option
    </choices>

The UI (frontend/src/artifacts.ts) finds these blocks while the reply streams, shows artifacts in the side panel
and turns <choices> into buttons. This module holds the instructions, a Python copy of the parser (used by the
tests and by the "is this a building job?" check), and that check itself.

Local models slip up in predictable ways, so both parsers also accept:
  - `identifier=` instead of `id=`, unquoted values, MIME-style types ("text/html", "image/svg+xml")
  - a ``` fence wrapped around the content inside the tag
  - a missing closing tag at the very end of a reply
  - a plain ```html fence holding a whole page, ```svg, or ```mermaid with no tag at all
"""

from __future__ import annotations

import re
from typing import Any

from . import db

PROMPT = """# Showing things in Burrow
This chat app can show two special things. Use them only when they help; otherwise just write normally.

1. Artifacts: for something the user will want to view, use, copy or save as a whole, such as a web page, app, game, \
mockup, interactive design or decision page (HTML), an SVG picture, a Mermaid diagram, or a long document like a plan, \
report or letter (Markdown). Stories, chapters and roleplay are NOT documents: write those straight in the reply, \
never in an artifact. Put an artifact in a tag, like this:
<artifact id="short-name" type="html" title="A readable title">
...the complete content...
</artifact>
Rules:
- type is one of: html, svg, mermaid, markdown, code (for code also add language="python" or similar).
- HTML must be one complete file with the CSS in <style> and the JavaScript in <script>. It runs with no internet: \
no CDN links, web fonts, fetch calls or online images. Make it look polished.
- 3D: Three.js is built into Burrow. In a <script type="module"> write import * as THREE from 'three'; and add-ons \
like import { OrbitControls } from 'three/addons/controls/OrbitControls.js'; (no import map or CDN link needed). \
Other libraries are not available: write the code yourself.
- Check the JavaScript before you finish: every ( [ { is closed, no stray brackets, nothing cut off.
- To change an artifact, write the whole thing again with the same id. Never write only the changed part.
- Write one short sentence outside the tag to say what it is. Don't repeat the content outside the tag.
- Short code snippets and quick answers don't need an artifact.
- An HTML artifact can send a reply for the user: call burrow.send("text") from a button click. Use this for \
decision pages, comparisons and idea boards where the user picks something, for example \
<button onclick="burrow.send('I pick the blue layout')">Pick this</button>.
__MINIAPP__

2. Pick lists: when the user should choose what happens next (a direction, a style, an idea), you can end your reply \
with a short list of options. The user clicks one and it is sent as their reply:
<choices>
- First option
- Second option
- Third option
</choices>
Use 2 to 5 options, each a short phrase the user could have typed themselves."""

from .miniapp import PROMPT as _MINIAPP  # noqa: E402
PROMPT = PROMPT.replace("__MINIAPP__", _MINIAPP)

TYPES = {"html", "svg", "mermaid", "markdown", "code"}
_TYPE_ALIASES = {
    "text/html": "html", "htm": "html", "web": "html", "application/vnd.ant.html": "html",
    "image/svg+xml": "svg", "image/svg": "svg",
    "application/vnd.ant.mermaid": "mermaid", "diagram": "mermaid",
    "text/markdown": "markdown", "md": "markdown", "document": "markdown", "doc": "markdown", "text": "markdown",
    "application/vnd.ant.code": "code",
}

OPEN_RE = re.compile(r"<artifact\b([^>]*)>", re.I)
CLOSE_RE = re.compile(r"</artifact\s*>", re.I)
CHOICES_RE = re.compile(r"<(choices|options)\b([^>]*)>(.*?)(?:</\1\s*>|$)", re.I | re.S)
ATTR_RE = re.compile(r"""([a-zA-Z_-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")
FENCE_RE = re.compile(r"```([\w+-]*)[^\n]*\n(.*?)(?:\n```|$)", re.S)


def setting_on(conv: dict[str, Any] | None = None) -> bool:
    """Artifacts and pick lists are on unless turned off in Settings or in this chat's settings."""
    v = (conv or {}).get("settings", {}).get("artifacts")
    if isinstance(v, bool):
        return v
    return bool(db.get_setting("artifacts", True))


def prompt_for(conv: dict[str, Any]) -> str:
    if not setting_on(conv):
        return ""
    from . import feel  # late import: feel uses this module
    return PROMPT + feel.edit_prompt(conv)


def _attrs(raw: str) -> dict[str, str]:
    return {m.group(1).lower(): next(g for g in m.groups()[1:] if g is not None) for m in ATTR_RE.finditer(raw)}


def _norm_type(t: str, content: str) -> str:
    t = (t or "").strip().lower()
    t = _TYPE_ALIASES.get(t, t)
    if t in TYPES:
        return t
    head = content.lstrip()[:200].lower()
    if head.startswith("<svg"):
        return "svg"
    if head.startswith(("<!doctype", "<html", "<head", "<body", "<div", "<style")):
        return "html"
    if re.match(r"(graph|flowchart|sequencediagram|classdiagram|statediagram|erdiagram|gantt|pie|mindmap|timeline)\b", head):
        return "mermaid"
    return "code" if t else "markdown"


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:48] or "artifact"


def _unfence(content: str) -> tuple[str, str]:
    """Strip one ``` fence wrapped around the whole content (a common local-model habit)."""
    s = content.strip("\n")
    m = re.match(r"^\s*```([\w+-]*)[^\n]*\n(.*?)\n?```\s*$", s, re.S)
    return (m.group(2), m.group(1).lower()) if m else (s, "")


def _title_of(content: str, kind: str) -> str:
    m = re.search(r"<title>(.*?)</title>", content, re.I | re.S)
    if m and m.group(1).strip():
        return m.group(1).strip()[:80]
    m = re.search(r"^#\s+(.+)$", content, re.M)
    if kind == "markdown" and m:
        return m.group(1).strip()[:80]
    return {"html": "Web page", "svg": "Picture", "mermaid": "Diagram", "markdown": "Document"}.get(kind, "Code")


def _whole_page(code: str) -> bool:
    low = code.lower()
    return "<html" in low or "<!doctype" in low or ("<body" in low and "</body>" in low) or \
        (("<style" in low or "<script" in low) and code.count("\n") >= 15)


def parse(text: str) -> dict[str, Any]:
    """Split a reply into its parts. Returns {"segments": [...], "artifacts": [...], "choices": {...} | None}.
    Segments are {"kind": "text", "text"} or {"kind": "artifact", "index"}; text keeps everything that isn't a block."""
    segments: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    choices = None

    # pick list (only the last one counts), cut out first
    found = list(CHOICES_RE.finditer(text))
    if found:
        m = found[-1]
        opts = parse_options(m.group(3))
        if opts:
            choices = {"question": _attrs(m.group(2)).get("question", ""), "options": opts}
        text = text[:m.start()] + text[m.end():]

    pos = 0
    while True:
        m = OPEN_RE.search(text, pos)
        if not m:
            break
        if m.start() > pos:
            segments.append({"kind": "text", "text": text[pos:m.start()]})
        close = CLOSE_RE.search(text, m.end())
        body = text[m.end(): close.start() if close else len(text)]
        content, fence_lang = _unfence(body)
        a = _attrs(m.group(1))
        kind = _norm_type(a.get("type", "") or fence_lang, content)
        title = a.get("title") or _title_of(content, kind)
        artifacts.append({"id": slug(a.get("id") or a.get("identifier") or title), "type": kind, "title": title,
                          "language": a.get("language", fence_lang if kind == "code" else ""),
                          "content": content, "complete": bool(close)})
        segments.append({"kind": "artifact", "index": len(artifacts) - 1})
        pos = close.end() if close else len(text)
    rest = text[pos:]
    if not artifacts:  # no tags: look for whole pages, SVGs and diagrams in ordinary code fences
        out_pos = 0
        for f in FENCE_RE.finditer(rest):
            lang, code = f.group(1).lower(), f.group(2)
            kind = ""
            if lang in ("html", "htm") and _whole_page(code):
                kind = "html"
            elif lang == "svg" or (lang in ("xml", "html", "") and code.lstrip().lower().startswith("<svg")):
                kind = "svg"
            elif lang == "mermaid":
                kind = "mermaid"
            if not kind:
                continue
            if f.start() > out_pos:
                segments.append({"kind": "text", "text": rest[out_pos:f.start()]})
            title = _title_of(code, kind)
            artifacts.append({"id": slug(title), "type": kind, "title": title, "language": "",
                              "content": code, "complete": f.group(0).rstrip().endswith("```")})
            segments.append({"kind": "artifact", "index": len(artifacts) - 1})
            out_pos = f.end()
        rest = rest[out_pos:]
    if rest:
        segments.append({"kind": "text", "text": rest})
    return {"segments": segments, "artifacts": artifacts, "choices": choices}


def parse_options(block: str) -> list[str]:
    out: list[str] = []
    for line in block.splitlines():
        line = line.strip()
        m = re.match(r"^(?:[-*•]|\d+[.)]|\[\s?\])\s+(.*)$", line)
        if not m:
            continue
        opt = re.sub(r"\*\*(.*?)\*\*", r"\1", m.group(1)).strip()
        if opt and opt not in out:
            out.append(opt[:200])
    return out[:6]


def has_artifact(text: str) -> bool:
    return bool(parse(text or "")["artifacts"])


# ---------------- does this message want the "building" model? ----------------

_STRONG = re.compile(
    r"\b(html|css|javascript|typescript|svg|mermaid|flow ?chart|diagram|web ?page|website|landing page|mock-?ups?|"
    r"wireframe|prototype|dashboard|python|code|coding|script|function|regex|sql|json|react|bug|debug|"
    r"interactive|artifact|decision (page|board)|comparison (page|table))\b", re.I)
_VERB = re.compile(r"\b(make|build|create|write|design|draw|code|generate|show|turn|mock|lay ?out|put together|render)\b", re.I)
_NOUN = re.compile(r"\b(app|game|page|chart|tool|calculator|layout|ui|interface|form|timer|tracker|planner|"
                   r"design doc(ument)?|pick ?list|board|visual|infographic|table)\b", re.I)


def wants_builder(text: str) -> bool:
    """A quick, local guess: is this a 'make me a page / app / diagram / code' request?"""
    t = text or ""
    if _STRONG.search(t):
        return True
    return bool(_VERB.search(t) and _NOUN.search(t))


# v1.3.1 (Ben's test: a Word document the chat made was nowhere to be found afterwards): files the AI writes as
# <file name="x.docx">...</file> (the frontend's splitFiles) are listed too.
FILE_RE = re.compile(r"<file\b([^>]*)>\n?(.*?)(</file\s*>|$)", re.I | re.S)


def made_files(text: str) -> list[dict[str, Any]]:
    out = []
    for m in FILE_RE.finditer(text or ""):
        a = m.group(1)
        name = (re.search(r"""name\s*=\s*(?:"([^"]*)"|'([^']*)')""", a, re.I) or [None, ""])
        name = (name[1] or name[2] or "") if not isinstance(name, list) else ""
        content = m.group(2)
        fence = re.match(r"^\s*```[\w-]*\n(.*?)\n```\s*$", content, re.S)
        if fence:
            content = fence.group(1)
        out.append({"name": (name or "Burrow file.txt").strip(), "content": content.rstrip(), "complete": bool(m.group(3))})
    return out
