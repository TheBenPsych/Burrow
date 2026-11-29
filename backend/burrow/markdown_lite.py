"""A very small Markdown-to-HTML converter for story exports (paragraphs, headings, quotes, bold, italic, lists)."""

from __future__ import annotations

import html
import re

_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITAL = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])")


def _inline(text: str) -> str:
    t = html.escape(text)
    t = _BOLD.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", t)
    t = _ITAL.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", t)
    return t


def to_html(md: str) -> str:
    out: list[str] = []
    for block in re.split(r"\n\s*\n", md.strip()):
        lines = [ln.rstrip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        first = lines[0].lstrip()
        if re.match(r"#{1,6}\s", first) and len(lines) == 1:
            level = min(len(first) - len(first.lstrip("#")) + 1, 6)
            out.append(f"<h{level}>{_inline(first.lstrip('#').strip())}</h{level}>")
        elif all(ln.lstrip().startswith(">") for ln in lines):
            out.append("<blockquote><p>" + "<br>".join(_inline(ln.lstrip()[1:].strip()) for ln in lines) + "</p></blockquote>")
        elif all(re.match(r"\s*([-*•]|\d+[.)])\s", ln) for ln in lines):
            tag = "ol" if re.match(r"\s*\d", lines[0]) else "ul"
            items = "".join(f"<li>{_inline(re.sub(r'^\s*([-*•]|\d+[.)])\s+', '', ln))}</li>" for ln in lines)
            out.append(f"<{tag}>{items}</{tag}>")
        elif all(set(ln.strip()) <= set("-*_ ") and len(ln.strip()) >= 3 for ln in lines):
            out.append("<hr>")
        else:
            out.append("<p>" + "<br>".join(_inline(ln) for ln in lines) + "</p>")
    return "\n".join(out)
