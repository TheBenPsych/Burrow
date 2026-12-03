"""E-book export: a story (or a whole project) as an EPUB 3 file with its pictures, readable on phones and e-readers.

Pictures are re-saved as JPEG (at most 1600 px on the long side), which keeps the file small and drops any
hidden text a PNG might carry. Everything is built in memory with zipfile; no extra library is needed.
"""

from __future__ import annotations

import html
import io
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

MAX_SIDE = 1600
PIC_RE = re.compile(r"<p>@@PIC:([0-9a-zA-Z_-]+)@@</p>")

CSS = """body{font-family:Georgia,serif;line-height:1.6;margin:0 0.6em}
h1,h2{font-weight:normal;text-align:center}h1{margin:2em 0 1.5em}h2{margin:1.5em 0 1em}
p{margin:0 0 0.9em;text-indent:0;text-align:justify}
div.pic{text-align:center;margin:1em 0;page-break-inside:avoid}div.pic img{max-width:100%;max-height:95vh}
blockquote{color:#555;border-left:3px solid #ccc;margin-left:0;padding-left:1em}
.cover{text-align:center;margin:0;padding:0}.cover img{max-width:100%;max-height:100vh}
"""


def _xhtml(fragment: str) -> str:
    """markdown_lite writes HTML; EPUB wants XHTML (self-closed empty tags)."""
    return re.sub(r"<(br|hr)>", r"<\1/>", fragment)


def _page(title: str, body: str) -> str:
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en">'
            f'<head><meta charset="utf-8"/><title>{html.escape(title)}</title>'
            '<link rel="stylesheet" type="text/css" href="style.css"/></head>'
            f"<body>{body}</body></html>")


def picture_jpeg(path: Path) -> bytes | None:
    """A gallery picture as a small JPEG for the book, or None when it can't be read."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=85, optimize=True)
            return out.getvalue()
    except Exception:
        return None


def build(title: str, chapters: list[tuple[str, str]], picture: Callable[[str], bytes | None],
          author: str = "Burrow") -> bytes:
    """chapters: (name, HTML from markdown_lite with <p>@@PIC:id@@</p> markers). picture(id) gives JPEG bytes."""
    pics: dict[str, str] = {}  # picture id -> file name inside the book

    def put_pic(m: re.Match[str]) -> str:
        pid = m.group(1)
        if pid not in pics:
            data = picture(pid)
            if not data:
                return ""
            pics[pid] = f"images/p{len(pics) + 1}.jpg"
            files[pics[pid]] = data
        return f'<div class="pic"><img src="{pics[pid]}" alt=""/></div>'

    files: dict[str, bytes] = {}
    pages: list[tuple[str, str]] = []  # (file, chapter name)
    single = len(chapters) == 1
    for n, (name, body) in enumerate(chapters, 1):
        inner = PIC_RE.sub(put_pic, _xhtml(body))
        head = f"<h1>{html.escape(title)}</h1>" if single else f"<h2>{html.escape(name)}</h2>"
        fname = f"chapter{n}.xhtml"
        files[fname] = _page(name, head + inner).encode("utf-8")
        pages.append((fname, title if single else name))

    cover = next(iter(pics.values()), None)
    if cover:
        files["cover.xhtml"] = _page(title, f'<div class="cover"><img src="{cover}" alt=""/></div>').encode("utf-8")
    book_id = f"urn:uuid:{uuid.uuid4()}"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t = html.escape(title)

    nav_items = "".join(f'<li><a href="{f}">{html.escape(nm)}</a></li>' for f, nm in pages)
    files["nav.xhtml"] = _page("Contents", f'<nav epub:type="toc" id="toc"><h2>Contents</h2><ol>{nav_items}</ol></nav>').encode()
    ncx_points = "".join(f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{html.escape(nm)}</text></navLabel>'
                         f'<content src="{f}"/></navPoint>' for i, (f, nm) in enumerate(pages, 1))
    files["toc.ncx"] = ('<?xml version="1.0" encoding="utf-8"?>'
                        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                        f'<head><meta name="dtb:uid" content="{book_id}"/></head><docTitle><text>{t}</text></docTitle>'
                        f"<navMap>{ncx_points}</navMap></ncx>").encode()
    files["style.css"] = CSS.encode()

    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                '<item id="css" href="style.css" media-type="text/css"/>']
    spine = []
    if cover:
        manifest.append('<item id="coverpage" href="cover.xhtml" media-type="application/xhtml+xml"/>')
        spine.append('<itemref idref="coverpage"/>')
    for i, (f, _) in enumerate(pages, 1):
        manifest.append(f'<item id="c{i}" href="{f}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="c{i}"/>')
    for i, f in enumerate(pics.values(), 1):
        props = ' properties="cover-image"' if f == cover else ""
        manifest.append(f'<item id="img{i}" href="{f}" media-type="image/jpeg"{props}/>')
    cover_meta = '<meta name="cover" content="img1"/>' if cover else ""
    files["content.opf"] = ('<?xml version="1.0" encoding="utf-8"?>'
                            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">'
                            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                            f'<dc:identifier id="bookid">{book_id}</dc:identifier><dc:title>{t}</dc:title>'
                            f'<dc:creator>{html.escape(author)}</dc:creator><dc:language>en</dc:language>'
                            f'<meta property="dcterms:modified">{now}</meta>{cover_meta}</metadata>'
                            f'<manifest>{"".join(manifest)}</manifest>'
                            f'<spine toc="ncx">{"".join(spine)}</spine></package>').encode()

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   "</rootfiles></container>", compress_type=zipfile.ZIP_DEFLATED)
        for name, data in files.items():
            z.writestr("OEBPS/" + name, data,
                       compress_type=zipfile.ZIP_STORED if name.endswith(".jpg") else zipfile.ZIP_DEFLATED)
    return out.getvalue()
