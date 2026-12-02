"""Real files from a reply (v0.28.0): Word, Excel, PowerPoint and PDF, like Claude's file creation.

The model writes the file's content inside <file name="Plan.docx"> … </file> in simple Markdown (headings, lists,
tables). The reply shows a file card, and Download turns that text into the real file here, on your PC. Nothing is
stored: the reply itself keeps the content, so the file can be downloaded again at any time."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

router = APIRouter()

FONT_DIR = Path(__file__).parent / "assets" / "fonts"
MIME = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "csv": "text/csv; charset=utf-8", "md": "text/markdown; charset=utf-8", "txt": "text/plain; charset=utf-8",
    "json": "application/json", "html": "text/html; charset=utf-8",
}

FILE_RE = re.compile(r"\b(word (doc|document|file)|docx|excel|spreadsheet|xlsx|powerpoint|power point|slides?|"
                     r"slide ?deck|presentation|pptx|pdf|csv file|downloadable|download(able)? file|make (me )?a file|"
                     r"as a file|printable|worksheet|resume|cv|invoice)\b", re.I)

RULES = """MAKING FILES: the user can download real files from your reply. To make one, write its content inside
<file name="Short name.ext"> and </file>. Use .docx for Word, .xlsx for Excel, .pptx for PowerPoint, .pdf, .csv, .md or
.txt. Inside the tag write plain Markdown:
- .docx and .pdf: # headings, paragraphs, - lists, 1. numbered lists, **bold**, and tables with | pipes |.
- .xlsx: one Markdown table per sheet, each under a "## Sheet name" line. Cells hold text, numbers, or formulas
  such as =SUM(B2:B9).
- .pptx: one slide per "# Slide title" line, with "- " bullet points under it, and optionally a "Notes: ..." line
  for the speaker notes.
Write one short sentence before the file saying what it is. Don't repeat the file's content outside the tag."""


def wants_file(text: str) -> bool:
    return bool(FILE_RE.search(text or ""))


# ---------- Markdown pieces ----------

def _cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


def _is_rule(line: str) -> bool:
    return bool(re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*", line))


def blocks(md: str) -> list[dict[str, Any]]:
    """Markdown → [{"t": "h", "level", "text"} | {"t": "p"} | {"t": "li", "n": bool} | {"t": "table", "rows"} |
    {"t": "code"} | {"t": "hr"}]."""
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[dict[str, Any]] = []
    i = 0
    para: list[str] = []

    def flush() -> None:
        if para:
            out.append({"t": "p", "text": " ".join(x.strip() for x in para)})
            para.clear()

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            out.append({"t": "code", "text": "\n".join(code)})
            i += 1
            continue
        if "|" in s and i + 1 < len(lines) and _is_rule(lines[i + 1]):
            flush()
            rows = [_cells(s)]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            out.append({"t": "table", "rows": rows})
            continue
        m = re.match(r"(#{1,6})\s+(.*)", s)
        if m:
            flush()
            out.append({"t": "h", "level": len(m.group(1)), "text": m.group(2).strip().rstrip("#").strip()})
        elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", s):
            flush()
            out.append({"t": "hr"})
        elif re.match(r"[-*•]\s+", s):
            flush()
            out.append({"t": "li", "n": False, "text": re.sub(r"^[-*•]\s+", "", s), "indent": len(line) - len(line.lstrip())})
        elif re.match(r"\d+[.)]\s+", s):
            flush()
            out.append({"t": "li", "n": True, "text": re.sub(r"^\d+[.)]\s+", "", s), "indent": len(line) - len(line.lstrip())})
        elif not s:
            flush()
        else:
            para.append(s)
        i += 1
    flush()
    return out


_INLINE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`)")


def runs(text: str) -> list[tuple[str, str]]:
    """Inline Markdown → [(text, style)] with style "", "b", "i" or "code"."""
    out = []
    for part in _INLINE.split(text):
        if not part:
            continue
        if part.startswith(("**", "__")) and part.endswith(("**", "__")) and len(part) > 4:
            out.append((part[2:-2], "b"))
        elif part.startswith("`") and part.endswith("`"):
            out.append((part[1:-1], "code"))
        elif part[0] in "*_" and part[-1] == part[0] and len(part) > 2:
            out.append((part[1:-1], "i"))
        else:
            out.append((part, ""))
    return out


def plain(text: str) -> str:
    return "".join(t for t, _ in runs(text))


# ---------- Word ----------

def make_docx(md: str, title: str) -> bytes:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.core_properties.title = title
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(11)

    def fill(p: Any, text: str) -> None:
        for t, style in runs(text):
            r = p.add_run(t)
            r.bold = style == "b"
            r.italic = style == "i"
            if style == "code":
                r.font.name = "Consolas"

    for b in blocks(md):
        if b["t"] == "h":
            level = min(b["level"], 4)
            if level == 1 and not doc.paragraphs:
                level = 0  # the first big heading is the document's title
            fill(doc.add_heading(level=level), b["text"])
        elif b["t"] == "p":
            fill(doc.add_paragraph(), b["text"])
        elif b["t"] == "li":
            style = "List Number" if b["n"] else "List Bullet"
            if b.get("indent", 0) >= 2:
                style += " 2"
            fill(doc.add_paragraph(style=style), b["text"])
        elif b["t"] == "table":
            rows = b["rows"]
            width = max(len(r) for r in rows)
            t = doc.add_table(rows=len(rows), cols=width)
            t.style = "Table Grid"
            for ri, row in enumerate(rows):
                for ci in range(width):
                    cell = t.cell(ri, ci)
                    p = cell.paragraphs[0]
                    fill(p, row[ci] if ci < len(row) else "")
                    if ri == 0:
                        for r in p.runs:
                            r.bold = True
            doc.add_paragraph()
        elif b["t"] == "code":
            p = doc.add_paragraph()
            r = p.add_run(b["text"])
            r.font.name = "Consolas"
            r.font.size = Pt(9.5)
        elif b["t"] == "hr":
            doc.add_page_break()
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------- Excel ----------

_NUM = re.compile(r"[-+]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")


def cell_value(raw: str) -> Any:
    s = plain(raw).strip()
    if s.startswith("="):
        return s
    t = s.replace("$", "").replace("£", "").replace("€", "").strip()
    pct = t.endswith("%")
    if pct:
        t = t[:-1].strip()
    if _NUM.fullmatch(t):
        n = float(t.replace(",", ""))
        n = n / 100 if pct else n
        return int(n) if n.is_integer() and not pct and "." not in t else n
    return s


def sheets_of(md: str) -> list[tuple[str, list[list[str]]]]:
    out: list[tuple[str, list[list[str]]]] = []
    name = ""
    for b in blocks(md):
        if b["t"] == "h":
            name = re.sub(r"^sheet\s*[:\-]\s*", "", plain(b["text"]), flags=re.I)
        elif b["t"] == "table":
            out.append((name or f"Sheet{len(out) + 1}", b["rows"]))
            name = ""
    if not out:  # plain CSV
        rows = [r for r in csv.reader(io.StringIO(md.strip())) if any(c.strip() for c in r)]
        if rows:
            out.append(("Sheet1", rows))
    return out


def make_xlsx(md: str, title: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    used: set[str] = set()
    sheets = sheets_of(md) or [("Sheet1", [[plain(md)[:30000]]])]
    for name, rows in sheets:
        nm = re.sub(r"[\[\]:*?/\\]", "", name)[:31] or "Sheet"
        base, n = nm, 2
        while nm.lower() in used:
            nm = f"{base[:28]} {n}"
            n += 1
        used.add(nm.lower())
        ws = wb.create_sheet(nm)
        for ri, row in enumerate(rows, 1):
            for ci, raw in enumerate(row, 1):
                c = ws.cell(row=ri, column=ci, value=cell_value(raw) if ri > 1 else plain(raw))
                if ri == 1:
                    c.font = Font(bold=True)
                    c.fill = PatternFill("solid", fgColor="EDE7DF")
                elif isinstance(c.value, float) and "%" in raw:
                    c.number_format = "0.0%"
        for ci in range(1, max((len(r) for r in rows), default=0) + 1):
            longest = max((len(plain(r[ci - 1])) for r in rows if ci - 1 < len(r)), default=8)
            ws.column_dimensions[get_column_letter(ci)].width = max(8, min(60, longest + 2))
        ws.freeze_panes = "A2"
    wb.properties.title = title
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------- PowerPoint ----------

def slides_of(md: str) -> list[dict[str, Any]]:
    slides: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for b in blocks(md):
        if b["t"] == "h" and b["level"] <= 2 or b["t"] == "hr":
            if b["t"] == "hr":
                cur = None
                continue
            cur = {"title": plain(b["text"]), "points": [], "notes": []}
            slides.append(cur)
            continue
        if cur is None:
            cur = {"title": "", "points": [], "notes": []}
            slides.append(cur)
        if b["t"] == "p" and re.match(r"(speaker )?notes?\s*:", b["text"], re.I):
            cur["notes"].append(re.sub(r"^(speaker )?notes?\s*:\s*", "", b["text"], flags=re.I))
        elif b["t"] in ("li", "p"):
            cur["points"].append((plain(b["text"]), 1 if b.get("indent", 0) >= 2 else 0))
        elif b["t"] == "h":
            cur["points"].append((plain(b["text"]), 0))
        elif b["t"] == "table":
            cur["points"].extend((" · ".join(plain(c) for c in r), 0) for r in b["rows"])
        elif b["t"] == "code":
            cur["points"].extend((ln, 0) for ln in b["text"].splitlines()[:12])
    return [s for s in slides if s["title"] or s["points"]]


def make_pptx(md: str, title: str) -> bytes:
    from pptx import Presentation
    from pptx.util import Emu, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Emu(12192000), Emu(6858000)  # 16:9
    slides = slides_of(md) or [{"title": title, "points": [], "notes": []}]
    for i, s in enumerate(slides):
        first = i == 0 and len(s["points"]) <= 1
        layout = deck.slide_layouts[0 if first else 1]
        slide = deck.slides.add_slide(layout)
        slide.shapes.title.text = s["title"] or title
        holders = [p for p in slide.placeholders if p.placeholder_format.idx != 0]
        for ph in [slide.shapes.title, *holders]:  # the template is 4:3: widen every box (all four sides at once)
            top, height = ph.top, ph.height
            ph.left, ph.top, ph.width, ph.height = (Emu(int(deck.slide_width * 0.07)), top,
                                                    Emu(int(deck.slide_width * 0.86)), height)
        if holders:
            tf = holders[0].text_frame
            pts = s["points"] or [("", 0)]
            for j, (text, level) in enumerate(pts):
                p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
                p.text = text
                p.level = level
                if len(pts) > 7:
                    for r in p.runs:
                        r.font.size = Pt(18)
        if s["notes"]:
            slide.notes_slide.notes_text_frame.text = "\n".join(s["notes"])
    deck.core_properties.title = title
    buf = io.BytesIO()
    deck.save(buf)
    return buf.getvalue()


# ---------- PDF ----------

def make_pdf(md: str, title: str) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    pdf = FPDF(format="A4")
    pdf.set_title(title)
    pdf.set_margins(20, 20, 20)
    pdf.set_auto_page_break(True, 20)
    pdf.add_font("Body", "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_font("Body", "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
    pdf.add_font("Body", "I", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_font("Body", "BI", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
    pdf.add_font("Mono", "", str(FONT_DIR / "DejaVuSansMono.ttf"))
    pdf.add_page()
    w = pdf.epw

    def md_inline(text: str) -> str:  # fpdf2's own small Markdown: **bold**, __italic__
        out = []
        for t, style in runs(text):
            t = t.replace("**", "").replace("__", "").replace("--", "–")
            out.append(f"**{t}**" if style == "b" else f"__{t}__" if style == "i" else t)
        return "".join(out)

    sizes = {1: 20, 2: 15, 3: 13}
    number = 0
    for b in blocks(md):
        number = number + 1 if b["t"] == "li" and b["n"] else 0 if b["t"] != "li" else number
        if b["t"] == "h":
            pdf.ln(3)
            pdf.set_font("Body", "B", sizes.get(b["level"], 12))
            pdf.multi_cell(w, sizes.get(b["level"], 12) * 0.5, plain(b["text"]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        elif b["t"] == "p":
            pdf.set_font("Body", "", 11)
            pdf.multi_cell(w, 6, md_inline(b["text"]), markdown=True, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        elif b["t"] == "li":
            pdf.set_font("Body", "", 11)
            ind = 6 + (6 if b.get("indent", 0) >= 2 else 0)
            mark = f"{number}." if b["n"] else "•"
            pdf.set_x(pdf.l_margin + ind - (7 if b["n"] else 5))
            pdf.cell(7 if b["n"] else 5, 6, mark)
            pdf.multi_cell(w - ind, 6, md_inline(b["text"]), markdown=True, new_x="LMARGIN", new_y="NEXT")
        elif b["t"] == "table":
            pdf.set_font("Body", "", 9.5)
            width = max(len(r) for r in b["rows"])
            rows = [[plain(c) for c in r] + [""] * (width - len(r)) for r in b["rows"]]
            with pdf.table(headings_style=FontFace(emphasis="BOLD", fill_color=(237, 231, 223)),
                           line_height=5.5, padding=1.5) as table:
                for r in rows:
                    row = table.row()
                    for c in r:
                        row.cell(c)
            pdf.ln(3)
        elif b["t"] == "code":
            pdf.set_font("Mono", "", 9)
            pdf.set_fill_color(245, 242, 238)
            pdf.multi_cell(w, 4.6, b["text"], fill=True, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        elif b["t"] == "hr":
            pdf.add_page()
    return bytes(pdf.output())


# ---------- API ----------

def safe_name(name: str) -> tuple[str, str]:
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", (name or "").strip())[:100].strip(". ") or "Burrow file.txt"
    ext = n.rsplit(".", 1)[-1].lower() if "." in n else ""
    if ext not in MIME:
        ext = "txt"
        n += ".txt"
    return n, ext


def make(name: str, content: str) -> tuple[bytes, str, str]:
    """(file bytes, media type, file name)."""
    n, ext = safe_name(name)
    title = n.rsplit(".", 1)[0]
    makers = {"docx": make_docx, "xlsx": make_xlsx, "pptx": make_pptx, "pdf": make_pdf}
    if ext in makers:
        data = makers[ext](content, title)
    else:
        data = content.encode("utf-8")
    return data, MIME[ext], n


class FileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=2_000_000)


@router.post("/api/files/make")
def make_file(f: FileIn) -> Response:
    try:
        data, mime, name = make(f.name, f.content)
    except Exception as e:  # noqa: BLE001 - say what went wrong instead of a blank error
        raise HTTPException(400, f"Couldn't make that file: {str(e).splitlines()[0][:200]}") from e
    from urllib.parse import quote
    return Response(data, media_type=mime,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
