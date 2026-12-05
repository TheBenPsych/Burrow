"""v0.65.0 Everyday helpers.

- Calendar and to-dos: events with reminders (a Windows pop-up while Burrow is open), to-do lists, a "today" view, and
  .ics files in and out (Google Calendar and Outlook both read them). Any chat can add to them ("remind me...").
- Fridge to meals: type what you have (or a photo, when the chat model can read pictures) and get meals you can make,
  with steps and what's missing, which can go on the shopping list.
- Receipts and spending: a photo of a receipt (or the numbers typed in) becomes a spending line with a category;
  totals per month and category, and a CSV for a spreadsheet.
- Forms and letters, trip planner, shopping helper, job application kit and email helper: a small form, then the
  chat model writes it. Everything is saved under Helpers and can be downloaded as Word or PDF.
- The email helper only writes. It never sends anything: you copy it, or open it in your own email program.
Nothing here goes online unless you tick "Look it up online" (trip planner, shopping helper).
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import db, llm

router = APIRouter()

SCHEMA = """
CREATE TABLE IF NOT EXISTS day_events (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL DEFAULT '',
  all_day INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '', remind_min INTEGER NOT NULL DEFAULT 15,
  reminded INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS day_todos (
  id TEXT PRIMARY KEY, text TEXT NOT NULL, list TEXT NOT NULL DEFAULT 'To-do', due TEXT NOT NULL DEFAULT '',
  done INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS spending (
  id TEXT PRIMARY KEY, day TEXT NOT NULL, shop TEXT NOT NULL DEFAULT '', total REAL NOT NULL DEFAULT 0,
  category TEXT NOT NULL DEFAULT 'Other', items TEXT NOT NULL DEFAULT '[]', note TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL);
"""
_ready = False
CATEGORIES = ["Food", "Eating out", "Home", "Bills", "Transport", "Health", "Fun", "Clothes", "Tech", "Gifts", "Other"]
MAX_DOCS = 300


def _db() -> None:
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True


def _rows(sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    _db()
    with db.tx() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _run(sql: str, args: tuple[Any, ...] = ()) -> None:
    _db()
    with db.tx() as conn:
        conn.execute(sql, args)


# ---------------------------------------------------------------------------------------------- times in plain words

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse_when(text: str, now: datetime | None = None) -> tuple[str, bool]:
    """'2026-12-08 14:30', 'tomorrow 9am', 'friday at 6pm', 'in 2 hours', 'today' -> ('YYYY-MM-DDTHH:MM', all_day)."""
    now = now or datetime.now()
    t = (text or "").strip().lower()
    if not t:
        raise ValueError("When is it?")
    m = re.match(r"^(\d{4}-\d{2}-\d{2})(?:[ t](\d{1,2}):(\d{2}))?$", t)
    if m:
        d = date.fromisoformat(m.group(1))
        if m.group(2):
            return f"{d.isoformat()}T{int(m.group(2)):02d}:{m.group(3)}", False
        return f"{d.isoformat()}T00:00", True
    m = re.match(r"^in (\d+) (minute|minutes|min|hour|hours|day|days)$", t)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        delta = timedelta(minutes=n) if unit.startswith("min") else timedelta(hours=n) if unit.startswith("hour") else timedelta(days=n)
        return (now + delta).strftime("%Y-%m-%dT%H:%M"), False
    day: date | None = None
    rest = t
    for word, add in (("today", 0), ("tonight", 0), ("tomorrow", 1)):
        if rest.startswith(word):
            day, rest = now.date() + timedelta(days=add), rest[len(word):]
            if word == "tonight" and not re.search(r"\d", rest):
                rest = " 8pm"
            break
    if day is None:
        for i, w in enumerate(_WEEKDAYS):
            mm = re.match(rf"^(next )?{w[:3]}\w*", rest)
            if mm:
                ahead = (i - now.weekday()) % 7 or 7
                day, rest = now.date() + timedelta(days=ahead), rest[mm.end():]
                break
    if day is None:
        raise ValueError(f"Burrow couldn't read the time \"{text}\". Try something like \"friday 6pm\" or 2026-12-24 18:00.")
    rest = rest.replace(" at ", " ").strip()
    if not rest:
        return f"{day.isoformat()}T00:00", True
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", rest)
    if not m:
        raise ValueError(f"Burrow couldn't read the time \"{text}\".")
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3) == "pm" and h < 12:
        h += 12
    if m.group(3) == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        raise ValueError(f"\"{text}\" isn't a real time.")
    return f"{day.isoformat()}T{h:02d}:{mi:02d}", False


# ---------------------------------------------------------------------------------------------- calendar and to-dos

def add_event(title: str, start: str, end: str = "", all_day: bool = False, notes: str = "", remind_min: int = 15) -> dict[str, Any]:
    title = title.strip()[:200]
    if not title:
        raise HTTPException(400, "Give it a name.")
    try:
        datetime.fromisoformat(start)
    except ValueError:
        try:
            start, all_day = parse_when(start)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
    eid = uuid.uuid4().hex[:12]
    _run("INSERT INTO day_events (id, title, start, end, all_day, notes, remind_min, created_at) VALUES (?,?,?,?,?,?,?,?)",
         (eid, title, start[:16], (end or "")[:16], int(all_day), notes[:4000], max(-1, min(int(remind_min), 10080)), time.time()))
    return get_event(eid)


def get_event(eid: str) -> dict[str, Any]:
    r = _rows("SELECT * FROM day_events WHERE id = ?", (eid,))
    if not r:
        raise HTTPException(404, "That event is gone.")
    return {**r[0], "all_day": bool(r[0]["all_day"]), "reminded": bool(r[0]["reminded"])}


def events_between(a: str, b: str) -> list[dict[str, Any]]:
    return [{**r, "all_day": bool(r["all_day"]), "reminded": bool(r["reminded"])}
            for r in _rows("SELECT * FROM day_events WHERE start >= ? AND start < ? ORDER BY start", (a, b))]


def add_todo(text: str, lst: str = "To-do", due: str = "") -> dict[str, Any]:
    text = text.strip()[:500]
    if not text:
        raise HTTPException(400, "What needs doing?")
    if due:
        try:
            due = parse_when(due)[0][:10] if not re.match(r"^\d{4}-\d{2}-\d{2}$", due) else due
        except ValueError:
            due = ""
    tid = uuid.uuid4().hex[:12]
    _run("INSERT INTO day_todos (id, text, list, due, created_at) VALUES (?,?,?,?,?)",
         (tid, text, (lst.strip() or "To-do")[:40], due, time.time()))
    return {"id": tid, "text": text, "list": lst or "To-do", "due": due, "done": False}


def todos(include_done: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM day_todos" + ("" if include_done else " WHERE done = 0") + " ORDER BY done, due = '', due, created_at"
    return [{**r, "done": bool(r["done"])} for r in _rows(sql)]


def agenda(days: int = 7) -> dict[str, Any]:
    now = datetime.now()
    start = now.strftime("%Y-%m-%dT00:00")
    end = (now + timedelta(days=days)).strftime("%Y-%m-%dT23:59")
    return {"now": now.strftime("%Y-%m-%dT%H:%M"), "events": events_between(start, end), "todos": todos()}


def agenda_text(days: int = 7) -> str:
    a = agenda(days)
    lines = [f"Now: {a['now'].replace('T', ' ')}"]
    for e in a["events"]:
        lines.append(f"- {e['start'][:10]}{'' if e['all_day'] else ' ' + e['start'][11:]}: {e['title']}")
    for t in a["todos"]:
        lines.append(f"- [{t['list']}] {t['text']}" + (f" (by {t['due']})" if t["due"] else ""))
    return "\n".join(lines) if len(lines) > 1 else lines[0] + "\nNothing planned."


def due_reminders(now: datetime | None = None) -> list[dict[str, Any]]:
    """Events whose reminder time has come (marked so each one only pops up once)."""
    now = now or datetime.now()
    out = []
    for e in _rows("SELECT * FROM day_events WHERE reminded = 0 AND remind_min >= 0 AND start <= ?",
                   ((now + timedelta(days=8)).strftime("%Y-%m-%dT%H:%M"),)):
        at = datetime.fromisoformat(e["start"]) - timedelta(minutes=int(e["remind_min"]))
        if e["all_day"]:
            at = datetime.fromisoformat(e["start"][:10] + "T08:00") - timedelta(minutes=int(e["remind_min"]))
        if at <= now:
            _run("UPDATE day_events SET reminded = 1 WHERE id = ?", (e["id"],))
            if now - at < timedelta(hours=12):  # Burrow was closed for a long time: don't pop up old ones
                out.append(e)
    return out


async def reminder_watch() -> None:
    from . import notify
    while True:
        try:
            for e in due_reminders():
                when = "today" if e["all_day"] else "at " + e["start"][11:]
                notify.send(f"⏰ {e['title']}", f"{when}. {e['notes'][:120]}".strip(), "#helpers")
        except Exception:  # noqa: BLE001 - a reminder must never stop Burrow
            pass
        await asyncio.sleep(30)


def to_ics(events: list[dict[str, Any]]) -> str:
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Burrow//Everyday//EN"]
    for e in events:
        s = e["start"].replace("-", "").replace(":", "")
        out += ["BEGIN:VEVENT", f"UID:{e['id']}@burrow", f"SUMMARY:{esc(e['title'])}"]
        if e["all_day"]:
            out.append(f"DTSTART;VALUE=DATE:{s[:8]}")
        else:
            out.append(f"DTSTART:{s}00")
            if e.get("end"):
                out.append(f"DTEND:{e['end'].replace('-', '').replace(':', '')}00")
        if e.get("notes"):
            out.append(f"DESCRIPTION:{esc(e['notes'])}")
        out.append("END:VEVENT")
    out.append("END:VCALENDAR")
    return "\r\n".join(out) + "\r\n"


def from_ics(text: str) -> int:
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold long lines
    n = 0
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S)[:2000]:
        f: dict[str, str] = {}
        for line in block.strip().splitlines():
            k, _, v = line.partition(":")
            f.setdefault(k.split(";")[0].upper(), v.strip())
            if k.upper().startswith("DTSTART") and "VALUE=DATE" in k.upper():
                f["_allday"] = "1"
        raw = re.sub(r"[^0-9T]", "", f.get("DTSTART", ""))
        if len(raw) < 8:
            continue
        start = f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}T" + (f"{raw[9:11]}:{raw[11:13]}" if len(raw) >= 13 else "00:00")
        title = (f.get("SUMMARY") or "Event").replace(r"\,", ",").replace(r"\;", ";").replace(r"\n", " ")
        add_event(title, start, all_day=bool(f.get("_allday")) or len(raw) < 13,
                  notes=(f.get("DESCRIPTION") or "").replace(r"\n", "\n").replace(r"\,", ",")[:4000], remind_min=-1)
        n += 1
    return n


# ---------------------------------------------------------------------------------------------- spending

def add_spend(day: str, shop: str, total: float, category: str = "Other", items: list[dict[str, Any]] | None = None,
              note: str = "") -> dict[str, Any]:
    try:
        d = date.fromisoformat(day[:10]).isoformat() if day else date.today().isoformat()
    except ValueError:
        d = date.today().isoformat()
    cat = next((c for c in CATEGORIES if c.lower() == (category or "").strip().lower()), "Other")
    sid = uuid.uuid4().hex[:12]
    clean = [{"name": str(i.get("name") or "")[:120], "price": round(float(i.get("price") or 0), 2)}
             for i in (items or [])[:200] if isinstance(i, dict)]
    _run("INSERT INTO spending (id, day, shop, total, category, items, note, created_at) VALUES (?,?,?,?,?,?,?,?)",
         (sid, d, shop.strip()[:120], round(float(total), 2), cat, json.dumps(clean), note[:1000], time.time()))
    return {"id": sid, "day": d, "shop": shop, "total": round(float(total), 2), "category": cat, "items": clean}


def spending(month: str = "") -> dict[str, Any]:
    month = month or date.today().strftime("%Y-%m")
    rows = _rows("SELECT * FROM spending WHERE day LIKE ? ORDER BY day DESC, created_at DESC", (month + "%",))
    for r in rows:
        r["items"] = json.loads(r["items"] or "[]")
    by_cat: dict[str, float] = {}
    for r in rows:
        by_cat[r["category"]] = round(by_cat.get(r["category"], 0) + r["total"], 2)
    months = [r["m"] for r in _rows("SELECT DISTINCT substr(day, 1, 7) AS m FROM spending ORDER BY m DESC LIMIT 36")]
    return {"month": month, "rows": rows, "total": round(sum(r["total"] for r in rows), 2), "by_category": by_cat,
            "months": months, "categories": CATEGORIES}


def spending_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Shop", "Category", "Total", "Note"])
    for r in _rows("SELECT * FROM spending ORDER BY day"):
        w.writerow([r["day"], r["shop"], r["category"], f"{r['total']:.2f}", r["note"]])
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------- the writers

async def _model() -> None:
    from .goals import _ensure_model
    try:
        await _ensure_model()
    except llm.LoadError:
        raise HTTPException(409, "Load a chat model first (Models page). Burrow uses it to write this.") from None


def _vision_ok() -> bool:
    return bool(getattr(llm.manager, "vision", False))


async def ask(system: str, user: str, images: list[str] | None = None, max_tokens: int = 2000, temp: float = 0.5) -> str:
    await _model()
    if images and not _vision_ok():
        raise HTTPException(409, "Your chat model can't read pictures. Type it in instead, or load a model with a "
                                 "picture reader (Models page: the ones marked \"sees pictures\").")
    content: Any = user
    if images:
        content = [*({"type": "image_url", "image_url": {"url": u}} for u in images[:4]), {"type": "text", "text": user}]
    out: list[str] = []
    params = {"temperature": temp, "top_p": 0.95, "min_p": 0.05, "max_tokens": max_tokens,
              "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
    async for ev in llm.manager.chat_stream([{"role": "system", "content": system}, {"role": "user", "content": content}], params):
        if ev["type"] == "content":
            out.append(ev["text"])
    text = re.sub(r"<think>.*?</think>", "", "".join(out), flags=re.S).strip()
    if not text:
        raise HTTPException(502, "The chat model gave an empty answer. Try again.")
    return text


def json_from(text: str) -> Any:
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    raw = m.group(1) if m else text
    start = min([i for i in (raw.find("{"), raw.find("[")) if i >= 0] or [0])
    try:
        return json.loads(raw[start:])
    except ValueError:
        end = max(raw.rfind("}"), raw.rfind("]"))
        try:
            return json.loads(raw[start:end + 1])
        except ValueError:
            return None


def _me() -> str:
    """Facts the user asked Burrow to remember about them (Settings → Chat → About you), for letters and job kits."""
    try:
        from .you import memories
        if not db.get_setting("memory_on", True):
            return ""
        return "\n".join("- " + m["text"] for m in memories())[:2000]
    except Exception:  # noqa: BLE001
        return ""


async def _web(queries: list[str], n: int = 4) -> str:
    from . import websearch
    found = []
    for q in queries[:3]:
        try:
            for r in await websearch.search(q, n):
                found.append(f"- {r['title']} ({r['url']}): {r['snippet']}")
        except Exception:  # noqa: BLE001
            continue
    return "\n".join(found[:12])


STYLE = ("Write in plain, friendly words. Use short headings and lists (Markdown). Today is {today}. Never make up "
         "phone numbers, prices, addresses or opening hours: when you don't know, say to check.")


def _style() -> str:
    return STYLE.format(today=date.today().strftime("%A %d %B %Y"))


async def write(kind: str, f: dict[str, Any]) -> dict[str, Any]:
    """One of the everyday writers. Returns {title, text, extra}."""
    g = lambda k, n=4000: str(f.get(k) or "").strip()[:n]  # noqa: E731
    images = [u for u in (f.get("images") or []) if isinstance(u, str) and u.startswith("data:image/")][:4]
    extra: dict[str, Any] = {}
    if kind == "meals":
        have = g("have")
        if not have and not images:
            raise HTTPException(400, "Type what's in your fridge and cupboards, or add a photo.")
        text = await ask(
            _style() + " You are a home cook helping use up food.",
            f"What I have: {have or '(see the photo)'}\nPeople: {g('people', 20) or '2'}\nTime: {g('time', 40) or 'any'}\n"
            f"Diet or dislikes: {g('diet', 300) or 'none'}\n\nSuggest 3 meals I can make mostly from this. For each: a "
            "name, why it works, the steps (numbered, short), and 'You'd also need:' with only the missing items. End "
            "with a line 'SHOPPING: item, item, item' listing every missing item once.", images)
        m = re.search(r"SHOPPING:\s*(.+)$", text, re.M | re.I)
        extra["shopping"] = [s.strip(" .*") for s in (m.group(1).split(",") if m else []) if s.strip(" .*")][:30]
        text = re.sub(r"\n?.*SHOPPING:.*$", "", text, flags=re.M | re.I).strip()
        return {"title": "Meals from what you have", "text": text, "extra": extra}
    if kind == "receipt":
        if not images and not g("text"):
            raise HTTPException(400, "Add a photo of the receipt, or paste its text.")
        text = await ask("You read shop receipts and reply with JSON only.",
                         "Read this receipt" + (f":\n{g('text', 8000)}" if g("text") else "") +
                         "\nReply with JSON only: {\"shop\": str, \"date\": \"YYYY-MM-DD\" or \"\", \"total\": number, "
                         f"\"category\": one of {CATEGORIES}, \"items\": [{{\"name\": str, \"price\": number}}]}}",
                         images, 1500, 0.1)
        data = json_from(text)
        if not isinstance(data, dict) or not isinstance(data.get("total"), (int, float)):
            raise HTTPException(422, "Burrow couldn't read the total on that receipt. Type it in instead.")
        return {"title": "Receipt", "text": "", "extra": {"receipt": data}}
    if kind == "letter":
        what = g("what")
        if not what:
            raise HTTPException(400, "Say what the letter or form is for.")
        text = await ask(_style() + " You write clear, polite letters and fill in forms.",
                         f"Kind: {g('type', 80) or 'letter'}\nTo: {g('to', 300) or '(not given)'}\nWhat it's about: {what}\n"
                         f"Form questions or the letter I got (if any):\n{g('form', 8000) or '(none)'}\nAbout me:\n{_me() or '(not given)'}\n\n"
                         "Write it ready to send. Put [square brackets] where I must fill something in myself (like an "
                         "account number). If it's a form, answer each question in order under its own heading. After it, "
                         "add a short 'Before you send it' checklist.", None, 2500)
        return {"title": (g("type", 60) or "Letter").capitalize() + ": " + what[:50], "text": text, "extra": extra}
    if kind == "trip":
        where = g("where", 200)
        if not where:
            raise HTTPException(400, "Where are you going?")
        found = await _web([f"{where} things to do", f"{where} travel tips", f"{where} getting around"]) if f.get("online") else ""
        text = await ask(_style() + " You are a careful trip planner.",
                         f"Trip to: {where}\nFrom: {g('from', 200) or '(not given)'}\nDates or days: {g('days', 100) or '3 days'}\n"
                         f"Who: {g('who', 200) or '(not given)'}\nBudget: {g('budget', 100) or '(not given)'}\nLikes: {g('likes', 600) or '(not given)'}\n"
                         + (f"\nFrom a web search (use it, and give the links):\n{found}\n" if found else "") +
                         "\nPlan it day by day (morning, afternoon, evening), with travel between places, a rough cost per "
                         "day, a packing list, and 'Book ahead' items. Put each day's plan under '## Day N'.", None, 3500)
        return {"title": "Trip: " + where, "text": text, "extra": {"days": len(re.findall(r"^## Day", text, re.M))}}
    if kind == "shopping":
        need = g("need", 1000)
        if not need:
            raise HTTPException(400, "What are you looking for?")
        found = await _web([f"best {need} {g('budget', 40)}".strip(), f"{need} review"]) if f.get("online") else ""
        text = await ask(_style() + " You help people choose what to buy, honestly and without hype.",
                         f"Looking for: {need}\nBudget: {g('budget', 100) or '(not given)'}\nMust have: {g('must', 600) or '(not given)'}\n"
                         + (f"\nFrom a web search (use it, and give the links):\n{found}\n" if found else
                            "\n(No web search: say prices may be out of date.)\n") +
                         "\nGive: what matters when choosing this, 3 good choices (a table: name, why, rough price, "
                         "downside), which one you'd pick for me and why, and things to avoid.", None, 2500)
        return {"title": "Shopping: " + need[:60], "text": text, "extra": extra}
    if kind == "job":
        ad = g("ad", 12000)
        if not ad:
            raise HTTPException(400, "Paste the job advert first.")
        cv = g("cv", 12000) or _me()
        text = await ask(_style() + " You are a kind, honest careers coach. Never invent jobs, skills or qualifications "
                                    "the person didn't mention.",
                         f"The job advert:\n{ad}\n\nMy CV or experience:\n{cv or '(not given: ask me to add it)'}\n\n"
                         "Make my application kit: ## What they want (the 5 to 8 key asks, plain words), ## How you match "
                         "(each ask: my matching experience, or 'gap' with how to address it), ## Your CV, tailored "
                         "(rewritten to lead with what fits, only true things), ## Cover letter (under 350 words), "
                         "## Interview questions to practise (8, with a short tip for each).", None, 4000)
        return {"title": "Job kit: " + (g("role", 80) or ad.split("\n", 1)[0][:60]), "text": text, "extra": extra}
    if kind == "email":
        got, want = g("got", 12000), g("want", 2000)
        if not got and not want:
            raise HTTPException(400, "Paste the email you got, or say what you want to write.")
        text = await ask(_style() + " You write emails. Reply with the email only: a first line 'Subject: ...', a blank "
                                    "line, then the body.",
                         (f"The email I got:\n{got}\n\n" if got else "") + f"What I want to say: {want or 'a good reply'}\n"
                         f"Tone: {g('tone', 40) or 'friendly'}\nMy name: {g('name', 80) or '[your name]'}", None, 1500, 0.6)
        m = re.match(r"\s*Subject:\s*(.+?)\n\s*\n?(.*)", text, re.S | re.I)
        subject, body = (m.group(1).strip(), m.group(2).strip()) if m else ("", text)
        return {"title": "Email: " + (subject or want[:50] or "reply"), "text": body,
                "extra": {"subject": subject, "to": g("to", 200)}}
    raise HTTPException(404, "No such helper.")


def _docs() -> list[dict[str, Any]]:
    return list(db.get_setting("everyday_docs", []) or [])


def save_doc(kind: str, out: dict[str, Any]) -> dict[str, Any]:
    d = {"id": uuid.uuid4().hex[:12], "kind": kind, "title": out["title"][:120], "text": out["text"],
         "extra": out.get("extra") or {}, "at": time.time()}
    db.set_setting("everyday_docs", [*_docs(), d][-MAX_DOCS:])
    return d


# ---------------------------------------------------------------------------------------------- chat tools

def _s(a: dict[str, Any], k: str, n: int = 500) -> str:
    return str(a.get(k) or "").strip()[:n]


async def _a_event(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    try:
        start, all_day = parse_when(_s(args, "when", 80))
    except ValueError as e:
        return f"Couldn't add it: {e}"
    e = add_event(_s(args, "title", 200), start, all_day=all_day, notes=_s(args, "notes", 1000),
                  remind_min=int(args.get("remind_minutes_before") or 15))
    return f"Added \"{e['title']}\" on {e['start'][:10]}" + ("" if e["all_day"] else f" at {e['start'][11:]}") + \
        " to the calendar (Helpers page), with a pop-up reminder."


async def _a_todo(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    items = args.get("items") if isinstance(args.get("items"), list) else [args.get("text")]
    added = [add_todo(str(i), _s(args, "list", 40) or "To-do", _s(args, "due", 40)) for i in items[:30] if str(i or "").strip()]
    return f"Added {len(added)} to the {_s(args, 'list', 40) or 'To-do'} list (Helpers page)." if added else "Couldn't add: nothing to add."


async def _a_agenda(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    return agenda_text(int(args.get("days") or 7))


async def _a_spend(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    try:
        total = float(args.get("amount"))
    except (TypeError, ValueError):
        return "Couldn't add it: how much was it?"
    r = add_spend(_s(args, "date", 20), _s(args, "shop", 120), total, _s(args, "category", 40), note=_s(args, "note", 300))
    return f"Added {r['total']:.2f} at {r['shop'] or 'a shop'} ({r['category']}) to spending."


ACTIONS = {
    "add_to_calendar": {"fn": _a_event, "changes": True, "say": "Adding to your calendar",
                        "desc": "Put an event or reminder on the user's calendar (Burrow pops up a reminder).",
                        "params": {"title": "string", "when": "string ('friday 6pm', 'tomorrow 9am', '2026-12-24 18:00', 'in 2 hours')",
                                   "notes": "string", "remind_minutes_before": "number"},
                        "required": ["title", "when"]},
    "add_to_list": {"fn": _a_todo, "changes": True, "say": "Adding to your list",
                    "desc": "Add things to the user's to-do list or shopping list.",
                    "params": {"items": "array (of strings)", "list": "string ('To-do' or 'Shopping')", "due": "string (optional day)"},
                    "required": ["items"]},
    "my_agenda": {"fn": _a_agenda, "changes": False, "say": "Checking your calendar",
                  "desc": "See the user's calendar and open to-dos for the next days.",
                  "params": {"days": "number"}, "required": []},
    "add_spending": {"fn": _a_spend, "changes": True, "say": "Adding to spending",
                     "desc": "Note money the user spent.",
                     "params": {"amount": "number", "shop": "string", "category": f"string (one of {', '.join(CATEGORIES)})",
                                "date": "string (YYYY-MM-DD)", "note": "string"},
                     "required": ["amount"]},
}


# ---------------------------------------------------------------------------------------------- API

class EventIn(BaseModel):
    title: str = Field(..., max_length=200)
    start: str = Field(..., max_length=80)
    end: str = Field("", max_length=20)
    all_day: bool = False
    notes: str = Field("", max_length=4000)
    remind_min: int = 15


@router.get("/api/everyday/calendar")
def api_calendar(month: str = "") -> dict[str, Any]:
    m = month or date.today().strftime("%Y-%m")
    try:
        first = date.fromisoformat(m + "-01")
    except ValueError:
        raise HTTPException(400, "Bad month.") from None
    nxt = (first + timedelta(days=32)).replace(day=1)
    return {"month": m, "events": events_between(first.isoformat(), nxt.isoformat()), "todos": todos(True),
            "today": agenda(1)}


@router.post("/api/everyday/events")
def api_add_event(body: EventIn) -> dict[str, Any]:
    return add_event(body.title, body.start, body.end, body.all_day, body.notes, body.remind_min)


@router.delete("/api/everyday/events/{eid}")
def api_del_event(eid: str) -> dict[str, bool]:
    _run("DELETE FROM day_events WHERE id = ?", (eid,))
    return {"ok": True}


class TodoIn(BaseModel):
    text: str = Field(..., max_length=500)
    list: str = Field("To-do", max_length=40)
    due: str = Field("", max_length=40)


@router.post("/api/everyday/todos")
def api_add_todo(body: TodoIn) -> dict[str, Any]:
    return add_todo(body.text, body.list, body.due)


@router.put("/api/everyday/todos/{tid}")
def api_tick(tid: str, body: dict[str, bool]) -> dict[str, bool]:
    _run("UPDATE day_todos SET done = ? WHERE id = ?", (int(bool(body.get("done"))), tid))
    return {"ok": True}


@router.delete("/api/everyday/todos/{tid}")
def api_del_todo(tid: str) -> dict[str, bool]:
    _run("DELETE FROM day_todos WHERE id = ?", (tid,))
    return {"ok": True}


@router.post("/api/everyday/todos/clear-done")
def api_clear_done() -> dict[str, bool]:
    _run("DELETE FROM day_todos WHERE done = 1")
    return {"ok": True}


@router.get("/api/everyday/calendar.ics")
def api_ics() -> Response:
    return Response(to_ics(_rows("SELECT * FROM day_events ORDER BY start")), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="burrow-calendar.ics"'})


@router.post("/api/everyday/calendar/import")
def api_ics_import(body: dict[str, str]) -> dict[str, int]:
    return {"added": from_ics(str(body.get("text") or "")[:5_000_000])}


class SpendIn(BaseModel):
    day: str = Field("", max_length=20)
    shop: str = Field("", max_length=120)
    total: float
    category: str = Field("Other", max_length=40)
    items: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    note: str = Field("", max_length=1000)


@router.get("/api/everyday/spending")
def api_spending(month: str = "") -> dict[str, Any]:
    return spending(month)


@router.post("/api/everyday/spending")
def api_add_spend(body: SpendIn) -> dict[str, Any]:
    return add_spend(body.day, body.shop, body.total, body.category, body.items, body.note)


@router.delete("/api/everyday/spending/{sid}")
def api_del_spend(sid: str) -> dict[str, bool]:
    _run("DELETE FROM spending WHERE id = ?", (sid,))
    return {"ok": True}


@router.get("/api/everyday/spending.csv")
def api_spend_csv() -> Response:
    return Response(spending_csv(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="spending.csv"'})


class WriteIn(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)


@router.post("/api/everyday/write/{kind}")
async def api_write(kind: str, body: WriteIn) -> dict[str, Any]:
    if sum(len(str(v)) for v in body.fields.values()) > 40_000_000:
        raise HTTPException(413, "That's too much at once.")
    out = await write(kind, body.fields)
    if kind == "receipt":
        return out
    return save_doc(kind, out)


@router.get("/api/everyday/docs")
def api_docs(kind: str = "") -> list[dict[str, Any]]:
    return [d for d in reversed(_docs()) if not kind or d["kind"] == kind]


@router.delete("/api/everyday/docs/{did}")
def api_del_doc(did: str) -> dict[str, bool]:
    db.set_setting("everyday_docs", [d for d in _docs() if d["id"] != did])
    return {"ok": True}


@router.get("/api/everyday/docs/{did}/file")
def api_doc_file(did: str, fmt: str = "docx") -> Response:
    from . import docmake
    d = next((x for x in _docs() if x["id"] == did), None)
    if not d:
        raise HTTPException(404, "That one is gone.")
    if fmt not in ("docx", "pdf", "md"):
        raise HTTPException(400, "Word, PDF or text only.")
    data, mime, name = docmake.make(f"{d['title']}.{fmt}", f"# {d['title']}\n\n{d['text']}")
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/api/everyday/trip-to-calendar")
def api_trip_calendar(body: dict[str, str]) -> dict[str, int]:
    """Put each '## Day N' of a trip plan on the calendar, starting on the day you pick."""
    d = next((x for x in _docs() if x["id"] == body.get("id")), None)
    if not d:
        raise HTTPException(404, "That plan is gone.")
    try:
        first = date.fromisoformat(str(body.get("start") or ""))
    except ValueError:
        raise HTTPException(400, "Pick the first day of the trip.") from None
    parts = re.split(r"^## Day\s*(\d+)[^\n]*\n", d["text"], flags=re.M)
    n = 0
    for i in range(1, len(parts) - 1, 2):
        day = first + timedelta(days=int(parts[i]) - 1)
        add_event(f"{d['title']} · day {parts[i]}", f"{day.isoformat()}T00:00", all_day=True,
                  notes=parts[i + 1].strip()[:4000], remind_min=-1)
        n += 1
    return {"added": n}

