"""v0.66.0 Learning and reading.

- Language tutor: a chat in the language you're learning, at your level. It gently corrects your mistakes and
  explains them in your own language.
- Teach me: any topic as a short course, one bite-sized lesson at a time, with a little quiz after each.
- Flashcards: turn any chat (a lesson, a tutor chat, a document) into cards, then review them. Cards you know come back
  less often (spaced repetition).
- Read with me: open a PDF beside a chat. Each answer is based on the pages that matter, and says which page.
- Scan to text: photos of paper (letters, book pages, notes, a scanned PDF) become text you can copy or edit. Uses a
  chat model that can see pictures.
- Watch or listen for me: a video or recording becomes a transcript with times, a summary and the key points. Runs
  on the processor (the same speech reader as talk to type).
- PC problem solver: describe what's wrong (or paste the error). Burrow looks at your PC's basic facts (read only,
  nothing is changed) and walks you through fixing it, step by step, in a chat.
"""

from __future__ import annotations

import asyncio
import io
import json
import platform
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
  id TEXT PRIMARY KEY, deck TEXT NOT NULL, front TEXT NOT NULL, back TEXT NOT NULL,
  box INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
"""
_ready = False
BOX_DAYS = [0, 1, 3, 7, 16, 35, 90]
MAX_PDF = 300 * 1024 * 1024
MAX_MEDIA = 4 * 1024 * 1024 * 1024
PAGE_ROOM = 14000  # characters of the document that go next to each question


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


def reading_dir() -> Path:
    d = config.DATA_DIR / "reading"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _new_chat(title: str, system: str, greeting: str, settings: dict[str, Any]) -> dict[str, Any]:
    conv = db.create_conversation(title[:80], None, system, greeting)
    db.update_conversation(conv["id"], {"settings": {**(conv.get("settings") or {}), **settings}})
    return db.get_conversation(conv["id"]) or conv


# ---------------------------------------------------------------------------------------------- language tutor

def tutor_prompt(language: str, level: str, native: str, focus: str) -> str:
    return (f"You are a warm, patient {language} tutor. The learner's level: {level}. Their own language: {native}.\n"
            f"Focus: {focus or 'everyday conversation'}.\n"
            f"- Talk mostly in {language}, using words and grammar that fit their level (beginners: short, simple "
            f"sentences, with the {native} meaning in brackets after new words).\n"
            f"- When they make a mistake, first answer naturally, then add a short '✏️ Fix:' line: what they wrote, the "
            f"correct version, and why, in {native}. Only the most useful fix or two, never a long list.\n"
            "- Keep the conversation going with one question at a time. Now and then, suggest a useful new phrase.\n"
            f"- If they write in {native}, help them say it in {language}.\n"
            "- If they ask for a quiz or a lesson, give one, then go back to chatting.")


class TutorIn(BaseModel):
    language: str = Field(..., min_length=1, max_length=40)
    level: str = Field("beginner", max_length=40)
    native: str = Field("English", max_length=40)
    focus: str = Field("", max_length=300)


@router.post("/api/learn/tutor")
def start_tutor(body: TutorIn) -> dict[str, Any]:
    lang = body.language.strip().title()
    greet = {"spanish": "¡Hola! ¿Cómo estás hoy?", "french": "Bonjour ! Comment ça va aujourd'hui ?",
             "german": "Hallo! Wie geht es dir heute?", "italian": "Ciao! Come stai oggi?",
             "japanese": "こんにちは！今日は元気ですか？ (Hello! How are you today?)",
             "portuguese": "Olá! Como você está hoje?"}.get(lang.lower(), f"Hello! Let's practise {lang}. How are you today?")
    conv = _new_chat(f"Learning {lang}", tutor_prompt(lang, body.level, body.native.strip() or "English", body.focus),
                     greet, {"kind": "tutor", "tutor": {"language": lang, "level": body.level, "native": body.native}})
    return {"conversation": conv}


# ---------------------------------------------------------------------------------------------- teach me

def teach_prompt(topic: str, level: str, goal: str) -> str:
    return (f"You are a friendly teacher. Topic: {topic}. The learner knows: {level or 'nothing yet'}. "
            f"Their goal: {goal or 'understand the basics well'}.\n"
            "- In your first reply, show a short course plan: 5 to 8 lessons, one line each, then teach lesson 1.\n"
            "- Teach one bite-sized lesson per reply: plain words, a concrete example, and a picture-in-words "
            "(an everyday comparison). No walls of text.\n"
            "- End each lesson with a 2 or 3 question quiz. Wait for their answers, say what was right, gently fix "
            "what wasn't, then ask if they're ready for the next lesson.\n"
            "- If they're stuck, explain it another way, simpler. Track which lesson you're on.")


class TeachIn(BaseModel):
    topic: str = Field(..., min_length=1, max_length=300)
    level: str = Field("", max_length=300)
    goal: str = Field("", max_length=300)


@router.post("/api/learn/teach")
def start_teach(body: TeachIn) -> dict[str, Any]:
    conv = _new_chat(f"Learn: {body.topic.strip()[:60]}", teach_prompt(body.topic.strip(), body.level, body.goal), "",
                     {"kind": "teach", "teach": {"topic": body.topic.strip()}})
    return {"conversation": conv, "first": f"Teach me {body.topic.strip()}. Show me the plan and start lesson 1."}


# ---------------------------------------------------------------------------------------------- flashcards

def add_cards(deck: str, pairs: list[tuple[str, str]]) -> int:
    _db()
    have = {(r["front"].lower(), r["deck"]) for r in _rows("SELECT front, deck FROM cards WHERE deck = ?", (deck,))}
    n = 0
    with db.tx() as conn:
        for f, b in pairs[:300]:
            f, b = f.strip()[:400], b.strip()[:1000]
            if f and b and (f.lower(), deck) not in have:
                conn.execute("INSERT INTO cards (id, deck, front, back, created_at) VALUES (?,?,?,?,?)",
                             (uuid.uuid4().hex[:12], deck[:80], f, b, time.time()))
                have.add((f.lower(), deck))
                n += 1
    return n


def _rows(sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def pairs_from(text: str) -> list[tuple[str, str]]:
    """'front :: back' or 'front | back' lines, or JSON [{front, back}]."""
    from .everyday import json_from
    data = json_from(text)
    if isinstance(data, list):
        return [(str(x.get("front") or x.get("q") or ""), str(x.get("back") or x.get("a") or ""))
                for x in data if isinstance(x, dict)]
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:[-*\d.]+\s*)?(.+?)\s*(?:::|\|| = | — | – )\s*(.+)$", line)
        if m:
            out.append((m.group(1).strip("* "), m.group(2).strip("* ")))
    return out


async def cards_from_chat(cid: str) -> dict[str, Any]:
    from .everyday import ask
    conv = db.get_conversation(cid)
    if not conv:
        raise HTTPException(404, "That chat is gone.")
    msgs = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant")][-40:]
    text = "\n\n".join(f"{m['role']}: {m['content'][:3000]}" for m in msgs)[-30000:]
    if not text.strip():
        raise HTTPException(400, "This chat is empty.")
    st = conv.get("settings") or {}
    if st.get("kind") == "tutor":
        how = (f"Make flashcards of the useful {st.get('tutor', {}).get('language', '')} words and phrases in this chat "
               "(including corrected mistakes): front = the phrase, back = its meaning.")
    else:
        how = "Make flashcards of the key facts and ideas taught in this chat: front = a short question, back = the answer."
    out = await ask("You make study flashcards. Reply with JSON only: [{\"front\": str, \"back\": str}], 5 to 25 cards.",
                    how + "\n\n" + text, None, 2500, 0.2)
    deck = conv["title"][:80]
    n = add_cards(deck, pairs_from(out))
    return {"deck": deck, "added": n}


def due(deck: str = "", limit: int = 30) -> list[dict[str, Any]]:
    sql = "SELECT * FROM cards WHERE due <= ?" + (" AND deck = ?" if deck else "") + " ORDER BY due, created_at LIMIT ?"
    args: tuple[Any, ...] = (time.time(), deck, limit) if deck else (time.time(), limit)
    return _rows(sql, args)


def grade(card_id: str, knew: bool) -> dict[str, Any]:
    r = _rows("SELECT * FROM cards WHERE id = ?", (card_id,))
    if not r:
        raise HTTPException(404, "That card is gone.")
    box = min(r[0]["box"] + 1, len(BOX_DAYS) - 1) if knew else 0
    nxt = time.time() + (BOX_DAYS[box] * 86400 if box else 60)
    with db.tx() as conn:
        conn.execute("UPDATE cards SET box = ?, due = ?, seen = seen + 1 WHERE id = ?", (box, nxt, card_id))
    return {"box": box, "due": nxt}


def decks() -> list[dict[str, Any]]:
    now = time.time()
    return _rows("SELECT deck, COUNT(*) AS cards, SUM(CASE WHEN due <= ? THEN 1 ELSE 0 END) AS due, "
                 "SUM(CASE WHEN box >= 4 THEN 1 ELSE 0 END) AS known FROM cards GROUP BY deck ORDER BY deck", (now,))


class CardsIn(BaseModel):
    deck: str = Field(..., min_length=1, max_length=80)
    text: str = Field(..., max_length=200_000)


@router.get("/api/learn/decks")
def api_decks() -> list[dict[str, Any]]:
    return decks()


@router.post("/api/learn/cards")
def api_add_cards(body: CardsIn) -> dict[str, int]:
    return {"added": add_cards(body.deck.strip(), pairs_from(body.text))}


@router.post("/api/learn/cards/from-chat/{cid}")
async def api_cards_from_chat(cid: str) -> dict[str, Any]:
    return await cards_from_chat(cid)


@router.get("/api/learn/review")
def api_review(deck: str = "") -> list[dict[str, Any]]:
    return due(deck)


@router.post("/api/learn/cards/{card_id}/grade")
def api_grade(card_id: str, body: dict[str, bool]) -> dict[str, Any]:
    return grade(card_id, bool(body.get("knew")))


@router.delete("/api/learn/decks/{deck}")
def api_del_deck(deck: str) -> dict[str, bool]:
    _db()
    with db.tx() as conn:
        conn.execute("DELETE FROM cards WHERE deck = ?", (deck,))
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- read with me

def pdf_pages(raw: bytes) -> list[str]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(raw))
    out = []
    for p in reader.pages[:2000]:
        try:
            out.append(re.sub(r"[ \t]+", " ", p.extract_text() or "").strip())
        except Exception:  # noqa: BLE001 - one broken page shouldn't stop the rest
            out.append("")
    return out


def _doc(rid: str) -> dict[str, Any]:
    if not re.fullmatch(r"[a-f0-9]{12}", rid):
        raise HTTPException(404, "No such document.")
    p = reading_dir() / f"{rid}.json"
    if not p.exists():
        raise HTTPException(404, "That document is gone.")
    return json.loads(p.read_text("utf-8"))


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-ZÀ-ÿ0-9]{3,}", s.lower())} - {"the", "and", "what", "does", "this", "that", "with", "for", "about"}


def pick_pages(pages: list[str], question: str, room: int = PAGE_ROOM) -> list[int]:
    """Which pages go next to this question (page numbers from 1)."""
    if sum(len(p) for p in pages) <= room:
        return [i + 1 for i in range(len(pages))]
    asked = [int(n) for n in re.findall(r"\bpages?\s+(\d{1,4})", question.lower())]
    q = _words(question)
    scored = sorted(((len(q & _words(p)), -i) for i, p in enumerate(pages)), reverse=True)
    order = [n for n in asked if 1 <= n <= len(pages)] + [-i + 1 for s, i in scored if s > 0]
    if not order:
        order = [1, 2, 3]
    picked: list[int] = []
    used = 0
    for n in order:
        if n in picked or n > len(pages):
            continue
        if used + len(pages[n - 1]) > room and picked:
            break
        picked.append(n)
        used += len(pages[n - 1])
    return sorted(picked)


def reading_note(conv: dict[str, Any], question: str) -> tuple[str, str]:
    """(note for the model, short step text) for a Read with me chat."""
    rid = (conv.get("settings") or {}).get("reading")
    if not rid:
        return "", ""
    try:
        d = _doc(str(rid))
    except HTTPException:
        return "", ""
    pages = d["pages"]
    nums = pick_pages(pages, question)
    body = "\n\n".join(f"[Page {n}]\n{pages[n - 1][:PAGE_ROOM]}" for n in nums)
    note = (f"THE DOCUMENT OPEN BESIDE THIS CHAT: \"{d['name']}\" ({len(pages)} pages). Answer from it, and say which "
            f"page each answer comes from, like (page 4). If these pages don't answer it, say so and suggest where to "
            f"look.\n\n{body}")
    return note[: PAGE_ROOM + 2000], f"Read page{'s' if len(nums) != 1 else ''} {', '.join(map(str, nums[:8]))}" + \
        ("…" if len(nums) > 8 else "") + f" of {d['name']}"


@router.post("/api/learn/read")
async def api_read(request: Request, name: str = "document.pdf") -> dict[str, Any]:
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_PDF:
            raise HTTPException(413, "That PDF is too big (over 300 MB).")
    raw = bytes(buf)
    if not raw.startswith(b"%PDF"):
        raise HTTPException(400, "That isn't a PDF file.")
    try:
        pages = await asyncio.to_thread(pdf_pages, raw)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Burrow couldn't open that PDF ({e.__class__.__name__}).") from e
    rid = uuid.uuid4().hex[:12]
    nice = re.sub(r"[^\w .()-]", "", Path(name).stem)[:80] or "Document"
    (reading_dir() / f"{rid}.pdf").write_bytes(raw)
    scanned = sum(len(p) for p in pages) < 40 * max(1, len(pages))
    (reading_dir() / f"{rid}.json").write_text(json.dumps({"id": rid, "name": nice, "pages": pages, "scanned": scanned}), "utf-8")
    conv = _new_chat(f"Reading: {nice}", "", "", {"reading": rid})
    return {"conversation": conv, "pages": len(pages), "scanned": scanned}


@router.get("/api/learn/read/{rid}")
def api_read_info(rid: str) -> dict[str, Any]:
    d = _doc(rid)
    return {"id": rid, "name": d["name"], "pages": len(d["pages"]), "scanned": d.get("scanned", False)}


@router.get("/api/learn/read/{rid}/file")
def api_read_file(rid: str) -> FileResponse:
    _doc(rid)
    return FileResponse(reading_dir() / f"{rid}.pdf", media_type="application/pdf",
                        headers={"Content-Disposition": "inline", "X-Frame-Options": "SAMEORIGIN",
                                 # only Burrow's own page may show it; the browser's PDF viewer needs no other limits
                                 "Content-Security-Policy": "frame-ancestors 'self'"})


@router.post("/api/learn/read/{rid}/scan")
async def api_scan_pdf(rid: str) -> dict[str, Any]:
    """A scanned PDF (pictures of pages): read each page's picture into text, so Read with me can use it."""
    from pypdf import PdfReader
    d = _doc(rid)
    reader = PdfReader(str(reading_dir() / f"{rid}.pdf"))
    done = 0
    for i, page in enumerate(reader.pages[:200]):
        if len(d["pages"][i]) > 40:
            continue
        try:
            imgs = list(page.images)
        except Exception:  # noqa: BLE001
            imgs = []
        if not imgs:
            continue
        d["pages"][i] = await scan_image(_data_url(imgs[0].data))
        done += 1
    d["scanned"] = False
    (reading_dir() / f"{rid}.json").write_text(json.dumps(d), "utf-8")
    return {"pages_read": done}


# ---------------------------------------------------------------------------------------------- scan to text

def _data_url(raw: bytes) -> str:
    import base64
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    im.thumbnail((1800, 1800))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


async def scan_image(url: str) -> str:
    from .everyday import ask
    return await ask("You copy text from pictures exactly. Reply with the text only, keeping paragraphs, lists and "
                     "tables (as Markdown tables). Write [unclear] for words you can't read. Don't add anything.",
                     "Copy all the text in this picture.", [url], 4000, 0.1)


class ScanIn(BaseModel):
    images: list[str] = Field(..., min_length=1, max_length=20)


@router.post("/api/learn/scan")
async def api_scan(body: ScanIn) -> dict[str, Any]:
    parts = []
    for u in body.images:
        if not u.startswith("data:image/"):
            raise HTTPException(400, "Only pictures can be scanned.")
        parts.append(await scan_image(u))
    return {"text": "\n\n---\n\n".join(parts)}


# ---------------------------------------------------------------------------------------------- watch or listen for me

_jobs: dict[str, dict[str, Any]] = {}


def _stamp(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def transcribe_file(path: Path, job: dict[str, Any]) -> list[dict[str, Any]]:
    from . import voice
    model = voice._whisper()
    segs = []
    with voice._run_lock:
        it, info = model.transcribe(str(path), vad_filter=True, beam_size=1)
        total = float(getattr(info, "duration", 0) or 0)
        job["language"] = getattr(info, "language", "")
        for s in it:
            segs.append({"start": round(s.start, 1), "end": round(s.end, 1), "text": s.text.strip()})
            if total:
                job["status"] = f"Listening… {int(min(s.end / total, 1) * 100)}%"
            if job.get("cancel"):
                break
    return segs


async def _listen(jid: str, path: Path, name: str) -> None:
    job = _jobs[jid]
    try:
        from . import voice
        if not voice.installed("stt"):
            job["status"] = "Getting the speech reader (once, about 500 MB)…"
            await voice._install("stt")
            if not voice.installed("stt"):
                raise HTTPException(503, "Couldn't get the speech reader. Check the internet, then Settings → Voice → Install.")
        job["status"] = "Listening…"
        segs = await asyncio.to_thread(transcribe_file, path, job)
        if not segs:
            raise HTTPException(400, "Burrow couldn't hear any speech in that file.")
        lines = [f"[{_stamp(s['start'])}] {s['text']}" for s in segs]
        transcript = "\n".join(lines)
        job["transcript"] = transcript
        job["status"] = "Writing the summary…"
        from .everyday import ask
        body = transcript if len(transcript) < 60000 else transcript[:30000] + "\n…\n" + transcript[-30000:]
        job["summary"] = await ask(
            "You summarise recordings and videos for someone who hasn't time to watch. Plain words, Markdown.",
            f"Recording: {name}\n\nTranscript with times:\n{body}\n\nWrite: ## In one line, ## Key points (5 to 10 "
            "bullets), ## Parts (a list of 'time – what happens', so they can jump there), ## Worth watching? (one or "
            "two lines). Use the times from the transcript.", None, 2500, 0.3)
        job.update(state="done", status="Done")
        saved = list(db.get_setting("listen_results", []) or [])
        db.set_setting("listen_results", [*saved, {k: job[k] for k in ("id", "name", "summary", "transcript", "at")}][-50:])
    except HTTPException as e:
        job.update(state="error", status="Failed", error=str(e.detail))
    except Exception as e:  # noqa: BLE001
        job.update(state="error", status="Failed", error=f"Couldn't do it: {e}"[:300])
    finally:
        path.unlink(missing_ok=True)


@router.post("/api/learn/listen")
async def api_listen(request: Request, name: str = "recording") -> dict[str, Any]:
    if any(j["state"] == "running" for j in _jobs.values()):
        raise HTTPException(409, "Burrow is already listening to one. Wait for it to finish.")
    tmp = config.DATA_DIR / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(tmp).free < 2 * 1024**3:
        raise HTTPException(507, "Your drive is almost full. Free some space first.")
    jid = uuid.uuid4().hex[:12]
    path = tmp / f"listen-{jid}{Path(name).suffix.lower()[:6] or '.bin'}"
    size = 0
    with open(path, "wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_MEDIA:
                f.close()
                path.unlink(missing_ok=True)
                raise HTTPException(413, "That file is too big (over 4 GB).")
            f.write(chunk)
    if size < 1000:
        path.unlink(missing_ok=True)
        raise HTTPException(400, "That file is empty.")
    _jobs[jid] = {"id": jid, "name": Path(name).name[:120], "state": "running", "status": "Starting…", "at": time.time(),
                  "summary": "", "transcript": ""}
    config.background(_listen(jid, path, name))
    return _jobs[jid]


@router.get("/api/learn/listen/{jid}")
def api_listen_job(jid: str) -> dict[str, Any]:
    j = _jobs.get(jid) or next((x for x in db.get_setting("listen_results", []) or [] if x.get("id") == jid), None)
    if not j:
        raise HTTPException(404, "Not found.")
    return {"state": "done", "status": "Done", **j}


@router.post("/api/learn/listen/{jid}/cancel")
def api_listen_cancel(jid: str) -> dict[str, bool]:
    if jid in _jobs:
        _jobs[jid]["cancel"] = True
    return {"ok": True}


@router.get("/api/learn/listened")
def api_listened() -> list[dict[str, Any]]:
    return [{k: x.get(k) for k in ("id", "name", "at")} for x in reversed(db.get_setting("listen_results", []) or [])]


# ---------------------------------------------------------------------------------------------- PC problem solver

def pc_facts() -> str:
    import psutil
    facts = [f"Windows/OS: {platform.system()} {platform.release()} ({platform.version()[:40]})",
             f"Processor: {platform.processor()[:80] or 'unknown'}, {psutil.cpu_count(logical=True)} threads, "
             f"busy {psutil.cpu_percent(interval=0.3):.0f}%"]
    vm = psutil.virtual_memory()
    facts.append(f"Memory: {vm.total / 1024**3:.0f} GB, {vm.percent:.0f}% in use")
    for part in psutil.disk_partitions(all=False)[:6]:
        try:
            du = psutil.disk_usage(part.mountpoint)
            facts.append(f"Drive {part.mountpoint}: {du.total / 1024**3:.0f} GB, {du.free / 1024**3:.0f} GB free")
        except OSError:
            continue
    try:
        from . import gpu
        g = gpu.status()
        if g.get("name"):
            facts.append(f"Graphics card: {g['name']}, {g.get('total_mb', 0) // 1024} GB, {g.get('used_mb', 0) // 1024} GB in use"
                         + (f", {g['temp_c']}°C" if g.get("temp_c") else ""))
    except Exception:  # noqa: BLE001
        pass
    try:
        facts.append(f"Up for {(time.time() - psutil.boot_time()) / 3600:.0f} hours since the last restart")
        top = sorted(psutil.process_iter(["name", "memory_info"]), key=lambda p: -(p.info["memory_info"].rss if p.info.get("memory_info") else 0))[:5]
        facts.append("Using the most memory: " + ", ".join(f"{p.info['name']} ({p.info['memory_info'].rss / 1024**3:.1f} GB)" for p in top if p.info.get("memory_info")))
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(facts)


PC_RULES = ("You are a patient PC helper for someone who isn't technical. Their PC's facts are below (read only; "
            "nothing was changed).\n- Ask at most one or two questions at a time.\n- Give numbered, click-by-click steps "
            "(say exactly which button or menu), one fix at a time, easiest and safest first, and ask them to say what "
            "happened.\n- Never suggest anything risky (registry edits, deleting system files, turning off security) "
            "without a clear warning and a safer option first. Say when it's time to get a repair shop.\n"
            "- When an error message is pasted, explain it in plain words first.")


class PcIn(BaseModel):
    problem: str = Field(..., min_length=1, max_length=4000)
    error: str = Field("", max_length=40000)


@router.post("/api/learn/pc-help")
async def api_pc_help(body: PcIn) -> dict[str, Any]:
    facts = await asyncio.to_thread(pc_facts)
    conv = _new_chat("PC help: " + body.problem.strip()[:50], PC_RULES + "\n\nTHE PC:\n" + facts, "", {"kind": "pc-help"})
    first = body.problem.strip() + (f"\n\nThe error says:\n```\n{body.error.strip()}\n```" if body.error.strip() else "")
    return {"conversation": conv, "facts": facts, "first": first}
