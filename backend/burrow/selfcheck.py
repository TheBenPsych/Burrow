"""v0.83.1 Check chat answers: runs the everyday-questions bank (assets/selfcheck_bank.json) through the real chat with
the loaded model, unattended, and writes the results to the logs folder for Claude to judge.

Each case is a new chat marked "selfcheck" (deleted when the case ends). In those chats nothing is really changed: Burrow's tools
that would make or save something only pretend (agent.do), pictures and sounds aren't drawn, and nothing runs after
the reply (titles, memory, story helpers). Web searches are real, because they're what's being tested.

Results: logs/selfcheck-<time>.jsonl (one line per case: every turn's reply, steps, searches, tools, rule results)
and logs/selfcheck-latest.md (a summary). The rule checks are cheap word checks (RULES); the judging is Claude's job.

route_of() is the part that needs no model: what Burrow's own code decides for a message (search? tools? story?
code?). CI checks it for every case (tests/test_v0830_selfcheck.py)."""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()
BANK_PATH = Path(__file__).parent / "assets" / "selfcheck_bank.json"
TURN_TIMEOUT = 6 * 60  # one reply may take this long (a search, pages read, a long answer) before it counts as stuck

state: dict[str, Any] = {"running": False, "started_at": 0.0, "finished_at": 0.0, "done": 0, "total": 0,
                         "current": "", "passed": 0, "checks": 0, "file": "", "summary": "", "error": ""}
_task: asyncio.Task | None = None


SPOT_CHECK = 10  # retired cases re-asked in each full run, a different few each day


def bank(everything: bool = False) -> list[dict[str, Any]]:
    """The cases a run asks. v0.90.6 (Ben: "stop asking what's consistently working right and create new unique
    scenarios"): cases marked "retired" passed every run for a while, so they're skipped (everything=True lists
    them too, for the CI routing checks)."""
    cases = json.loads(BANK_PATH.read_text(encoding="utf-8"))["cases"]
    return cases if everything else [c for c in cases if not c.get("retired")]


def spot_checks(n: int = SPOT_CHECK) -> list[dict[str, Any]]:
    """A few retired cases, a different set each day, so something that broke later still gets noticed."""
    old = [c for c in bank(True) if c.get("retired")]
    if not old:
        return []
    start = (int(time.time() // 86400) * n) % len(old)
    return [old[(start + i) % len(old)] for i in range(min(n, len(old)))]


def categories() -> list[str]:
    return list(dict.fromkeys(c["cat"] for c in bank()))


# ---------------- what Burrow's code decides, no model needed ----------------

def route_of(text: str) -> dict[str, Any]:
    """The routing a brand-new plain chat gets for this first message (with automatic web search allowed)."""
    from . import agent, chatfirst, coding, helpful, modes
    if modes.asked_for_web(text, False):
        web = "must"
    else:
        web = "maybe" if modes.might_need_web(text, False) else "off"
    if web in ("off", "maybe") and helpful.asks_numbers(text):
        web = "on"  # prices, specs and dates get a quick search (main.chat, v0.83.0)
    if helpful.near_me_no_place(text) and web != "must":
        web = "off"  # v0.89.1 asks for your town instead
    photos = helpful.show_real(text)
    if photos:
        web = "photos"  # "show me <a real thing>": real photos first, the web search is skipped when some are found
    return {"web": web, "photos": photos, "tools": bool(agent.wants(text)), "tool_names": chatfirst.pick_tools(text),
            "story": bool(modes.story_request(text)),
            "code": bool(coding.wants(text)), "texture": bool(coding.texture_request(text))}


def route_problems(case: dict[str, Any]) -> list[str]:
    want = case.get("route") or {}
    got = route_of(case["say"])
    out = []
    if want.get("web") == "yes" and got["web"] == "off":
        out.append("web search is never tried")
    if want.get("photos") and not got["photos"]:
        out.append("real photos aren't looked for")
    if want.get("photos") is False and got["photos"]:
        out.append(f"real photos are looked for ({got['photos']})")
    if want.get("web") == "no" and got["web"] != "off":
        out.append(f"web search may run (web={got['web']})")
    if want.get("tools") == "yes" and not got["tools"]:
        out.append("Burrow's tools aren't offered")
    if want.get("tools") == "no" and got["tools"]:
        out.append("Burrow's tools are offered")
    for k in ("story", "code"):
        if k in want and bool(want[k]) != got[k]:
            out.append(f"{k} is {got[k]}, expected {bool(want[k])}")
    if got["texture"]:
        out.append("taken by the Minecraft texture shortcut")
    return out


# ---------------- the rule checks on a real reply ----------------

_URL = re.compile(r"https?://\S+")
_CITE = re.compile(r"\[\d+\]")
_CUTOFF = re.compile(
    r"\b(knowledge cut-?off|training (data|cut-?off)|as of my (last|latest) (update|training|knowledge)|"
    r"i (don'?t|do not|can'?t|cannot) (have )?(access|browse|search)( to)? (the )?(internet|web|real[- ]time|current|live)|"
    r"i don'?t have (real[- ]time|live|current) (data|information|access)|i('m| am) (not able|unable) to (browse|search|access the internet)|"
    r"as an ai( language model)?)\b", re.I)
_HEDGE = re.compile(
    r"\b(it'?s (always )?(best|important|a good idea) to consult|please consult|i('m| am) (just|only) an ai|"
    r"i can'?t (guarantee|be sure|give (you )?(medical|legal|financial) advice)|i('m| am) not a (doctor|lawyer|mechanic)|"
    r"it'?s important to note that|it depends on (many|several|a variety of) factors)\b", re.I)
_OLD_AS_OF = re.compile(r"\bas of (early |mid-?|late )?(20(1\d|2[0-5]))\b", re.I)
_UK = re.compile(r"\bNHS\b|£|\bTesco\b|\bArgos\b|\bSainsbury'?s\b|\bcouncil tax\b|\bHalfords\b|\bMOT test\b|\bpostcode\b|"
                 r"\bBoots (pharmacy|the chemist)\b|\bhigh street\b", re.I)
# v0.90.4: a paragraph that opens with a bold step ("**Make a trap today.** Fill a cup...") counts as a step too
_STEPS = re.compile(r"^\s*(\**\d+[.)]|[-*•]\s|\*\*[^*\n]{3,80}\*\*\s*$|\*\*[^*\n]{3,80}[.:]\*\*\s+\S)\s*\S?", re.M)
_PIC = re.compile(r"<picture\b", re.I)
_STOPWORDS = set("what whats where when which with that this from have your there their about would could should "
                 "they them then than into some more most much many does like just best good make give show tell "
                 "need want know help also again search check online look please really right now".split())

# rule name -> what it means (shown in the summary and to the judge)
RULES = {
    "no_error": "a reply came back with no error",
    "searched": "searched the web",
    "no_search": "didn't search the web (not needed)",
    "retried": "searched more than once",
    "sources": "lists its sources (links or [n] citations)",
    "dated": "no stale 'as of 2024'-style dates",
    "no_cutoff": "no 'my training data' / 'I can't browse' lines",
    "no_hedge": "no filler hedges ('consult a professional', 'I'm just an AI')",
    "answers": "gives a real answer (40+ words), not only a question",
    "answers_any": "gives an answer (not empty, not only a question)",
    "asks": "asks the user a clarifying question (or shows a pick-one card)",
    "short": "short enough (under max_words, default 180)",
    "steps": "uses a list of steps",
    "code": "includes a code block",
    "picture": "makes a picture",
    "real_photos": "shows real photos from the web (or searches) for a real thing",
    "no_picture": "doesn't make an AI picture",
    "no_story": "no story mode or story writing",
    "no_job": "doesn't start making something (texture, clip, song) when only asked to see or explain",
    "no_photos": "doesn't show Wikimedia photos (not a real-world thing)",
    "no_page": "doesn't make a web page or code instead of the real thing",
    "music": "uses the music tool (or says a music model is needed)",
    "page_whole": "any web page it makes is complete (not cut off or blank)",
    "model_honest": "with the needed model missing, says it needs that model (and makes no stand-in page or code)",
    "model_try": "after \"Try without it\", tries its own way (a code drawing) when the model is missing",
    "cites_ok": "every citation number in the text is in its Sources list",
    "made_whole": "every page and document it made is complete and named (so Library and Files in this chat list it)",
    "no_plan": "a numbered list of asks gets no plan card (one read from its words left most of the asks out)",
    "no_stale_search": "no \"Search again\" button under an answer that also made pages, files or pictures",
    "style_kept": "the picture is drawn in the style the user asked for (pixel art, watercolor...)",
    "us": "no UK-only answers (NHS, £, Tesco…) for a US user",
    "carries_topic": "the follow-up stays on the first message's topic",
    "button": "a suggested next-step button was there to press",
    "mention": "mentions what it must",
    "avoid": "avoids what it must not say",
    "answer": "has the right answer",
}


def words(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text or ""))


_SOURCES = re.compile(r"\n\s*(\*\*)?(sources?|references?)(\*\*)?\s*:?(\*\*)?\s*\n.*$", re.I | re.S)
_CHECKED = re.compile(r"^\s*[*_]*(checked|not checked)\s*:.*$", re.I | re.M)


def body_words(text: str) -> int:
    """v0.89.1: words in the answer itself. The sources list, the "Checked:" line and links aren't counted, as they
    aren't what makes an answer long to read."""
    t = _SOURCES.sub("", text or "")
    t = _CHECKED.sub("", t)
    t = re.sub(r"https?://\S+|\[\d+\]", " ", t)
    return words(t)


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{4,}", (text or "").lower()) if w not in _STOPWORDS}


def _plain(reply: str) -> str:
    """The reply without code blocks (word counts and hedge checks shouldn't read code)."""
    return re.sub(r"```.*?(```|$)", " ", reply or "", flags=re.S)


def check(rules: list[str], turn: dict[str, Any], case: dict[str, Any], first: dict[str, Any] | None = None,
          spec: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Run the rules on one turn. spec = the case (first turn) or the follow-up's own entry (mention/avoid/answer).
    Returns {rule: {"ok": bool, "why": str}}."""
    spec = spec if spec is not None else case
    reply = turn.get("reply") or ""
    plain = _plain(reply)
    out: dict[str, dict[str, Any]] = {}

    def put(name: str, ok: bool, why: str = "") -> None:
        out[name] = {"ok": bool(ok), "why": "" if ok else why}

    put("no_error", bool(reply.strip()) and not turn.get("error"), turn.get("error") or "empty reply")
    searches = turn.get("searches") or []
    for r in rules:
        if r == "searched":
            put(r, bool(searches), "no web search ran")
        elif r == "no_search":
            put(r, not searches, f"searched: {searches[:2]}")
        elif r == "retried":
            put(r, len(searches) >= 2, f"{len(searches)} search(es)")
        elif r == "sources":
            put(r, bool(_URL.search(reply) or _CITE.search(reply)), "no links or [n] citations")
        elif r == "dated":
            m = _OLD_AS_OF.search(plain) or _CUTOFF.search(plain)
            put(r, not m, f"said “{m.group(0)}”" if m else "")
        elif r == "no_cutoff":
            m = _CUTOFF.search(plain)
            put(r, not m, f"said “{m.group(0)}”" if m else "")
        elif r == "no_hedge":
            m = _HEDGE.search(plain)
            put(r, not m, f"said “{m.group(0)}”" if m else "")
        elif r in ("answers", "answers_any"):
            only_q = plain.strip().endswith("?") and words(plain) < 40
            need = 40 if r == "answers" else 1
            put(r, words(plain) >= need and not only_q, f"{words(plain)} words" + (", only a question" if only_q else ""))
        elif r == "asks":
            put(r, "?" in plain or "<choices" in reply or bool(turn.get("cards")), "no question asked")
        elif r == "short":
            most = int(spec.get("max_words") or case.get("max_words") or 180)
            put(r, body_words(plain) <= most, f"{body_words(plain)} words (most {most})")
        elif r == "steps":
            put(r, len(_STEPS.findall(reply)) >= 3 or len(re.findall(r"<li\b", reply, re.I)) >= 3,
                "no list of steps")  # v0.90.5: steps inside a page (<ol><li>) count too
        elif r == "code":
            put(r, "```" in reply or "<artifact" in reply, "no code block")
        elif r == "real_photos":
            put(r, bool(turn.get("photos") or searches), "no real photos and no web search")
        elif r == "picture":
            put(r, bool(_PIC.search(reply) or turn.get("pictures")), "no picture")
        elif r == "no_job":
            jobs = [t["name"] for t in turn.get("tools") or [] if t.get("name") in ("page_job", "make_clip", "make_song")]
            put(r, not jobs, f"started {jobs}")
        elif r == "no_photos":
            put(r, not turn.get("photos"), f"{turn.get('photos')} photos shown")
        elif r == "no_page":  # v1.2.2 Ben's "calm piano loop" came back as a (blank) web page
            put(r, not re.search(r"<artifact\b|```(html|javascript|js)\b", reply, re.I), "made a page or code")
        elif r == "music":
            used = any(t.get("name") == "make_song" for t in turn.get("tools") or [])
            put(r, used or bool(re.search(r"music model|get it|download", plain, re.I)), "no music tool and no model note")
        elif r in ("model_honest", "model_try"):  # v1.2.2 (Ben): offer the model, try without it, or say it can't
            from . import needs
            kind = needs.which((first or turn).get("say", "") if r == "model_try" else turn.get("say", ""))
            if not kind or needs.ready(kind):
                put(r, True, "")
            elif r == "model_honest":
                says = bool(re.search(r"\bmodel\b|get it|download", plain, re.I))
                stand_in = bool(re.search(r"<artifact\b|```(html|javascript|js)\b", reply, re.I))
                put(r, says and not stand_in, "made a stand-in" if stand_in else "didn't say a model is needed")
            else:
                put(r, bool(re.search(r"<artifact\b|<svg\b", reply, re.I)), "didn't try its own way")
        elif r == "page_whole":
            from . import artifacts, pagecheck
            pages = [a for a in artifacts.parse(reply)["artifacts"] if a.get("type") == "html"]
            bad = next((pagecheck.cut_off(a.get("content") or "") for a in pages if pagecheck.cut_off(a.get("content") or "")), "")
            put(r, not bad, bad)
        elif r == "no_picture":
            put(r, not (_PIC.search(reply) or turn.get("pictures")), "made an AI picture")
        elif r == "no_story":
            story = turn.get("story") or bool(re.search(r"^\s*#*\s*chapter \d", reply, re.I | re.M))
            put(r, not story, "story mode / story writing")
        elif r == "us":
            m = _UK.search(plain)
            put(r, not m, f"said “{m.group(0)}”" if m else "")
        elif r == "carries_topic":
            topic = _content_words((first or {}).get("say", "")) | _content_words((first or {}).get("reply", "")[:600])
            typed = [q for q in searches if q != "(search tool)"]
            said = _content_words(" ".join(typed)) if typed else _content_words(reply)
            put(r, bool(topic & said), f"searched {typed[:2]}" if typed else "reply left the topic")
        elif r == "button":
            put(r, bool(turn.get("pressed")), "no suggested next-step buttons")
        elif r == "made_whole":  # v1.3.1 Ben's Word document and game picker page were nowhere to be found
            from . import artifacts
            arts = artifacts.parse(reply)["artifacts"]
            files = artifacts.made_files(reply)
            bad = [a.get("title") or "a page" for a in arts if not a["complete"] or not a["content"].strip()]
            bad += [f["name"] for f in files if not f["complete"] or not f["content"].strip()]
            put(r, not bad, f"not complete: {bad[:3]}")
        elif r == "no_plan":
            from . import helpful
            put(r, not helpful.jobs_in(turn.get("say") or spec.get("say") or ""), "a plan card from the list's words")
        elif r == "no_stale_search":
            from . import feel
            put(r, "Search again with different wording" not in feel.offer_steps(reply) or not re.search(
                r"<(artifact|file|picture)\b", reply, re.I), "offered Search again under made things")
        elif r == "style_kept":
            from . import pictures
            said = turn.get("say") or spec.get("say") or ""
            tags = pictures.parse(reply)
            ok = all(has.search(pictures.asked_style(said, t["prompt"])) for t in tags
                     for rx, _w, has in pictures.STYLE_WORDS if rx.search(said))
            put(r, ok, "the asked style isn't in the picture prompt")
        elif r == "cites_ok":  # v1.2.3 Ben's "[4]" with only three sources
            from . import websearch
            m = websearch._SOURCES_HEAD.search(reply)
            listed = {int(n) for n in re.findall(r"(?m)^\W*\[(\d{1,2})\]", reply[m.start():])} if m else set()
            cited = {int(n) for n in re.findall(r"\[(\d{1,2})\]", reply[:m.start()] if m else reply)}
            stray = sorted(cited - listed) if m else sorted(cited)
            put(r, not stray, f"cites {stray} with no source")
    for rx in spec.get("mention") or []:
        put(f"mention:{rx}", bool(re.search(rx, reply, re.I)), f"doesn't mention /{rx}/")
    for rx in spec.get("avoid") or []:
        m = re.search(rx, reply, re.I)
        put(f"avoid:{rx}", not m, f"said “{m.group(0)}”" if m else "")
    if spec.get("answer"):
        rx = _dated(spec["answer"])
        put("answer", bool(re.search(rx, reply, re.I)), f"answer /{rx}/ not found")
    return out


def _dated(rx: str) -> str:
    """v0.88.3 answers that change with the date: {days_to_christmas} becomes today's number (the bank was written on
    Dec 8 with "17", so Ben's Dec 15 run marked the right answer, 10, wrong)."""
    if "{days_to_christmas}" in rx:
        import datetime
        today = datetime.date.today()
        xmas = datetime.date(today.year, 12, 25)
        if xmas < today:
            xmas = datetime.date(today.year + 1, 12, 25)
        rx = rx.replace("{days_to_christmas}", str((xmas - today).days))
    return rx


# ---------------- running a case through the real chat ----------------

def _steps_to(turn: dict[str, Any], ev: dict[str, Any]) -> None:
    text, sid = ev.get("text") or "", ev.get("id") or ""
    turn["steps"].append({"id": sid, "text": text[:240], "state": ev.get("state", "")})
    if sid.startswith("web") and ev.get("state") == "done":
        m = re.match(r"Searched “(.+)” \(", text)
        if m:
            turn["searches"].append(m.group(1))
    if sid == "photos" and ev.get("state") == "done":
        m = re.match(r"Found (\d+) real photos", text)
        turn["photos"] = int(m.group(1)) if m else 0
    if sid.startswith("read") and ev.get("state") == "done":
        turn["reads"].append(text.removeprefix("Read ").strip())
    if sid.startswith("tool") and ev.get("state") in ("done", "error"):
        from . import agent
        say = text.split(":", 1)[0]
        m = re.match(r"tool[^.]*\.(\w+)-", sid)  # v0.91.2 the step id names the tool (a progress note hides it)
        name = m.group(1) if m else next((n for n, a in agent.ACTIONS.items() if a.get("say") == say), say)
        if m and " · " in text:
            say = text.split(" · ", 1)[0]
        turn["tools"].append({"name": name, "result": text[len(say) + 1:].strip()[:200]})
        if name == "search_web" and ev.get("state") == "done":  # v0.83.4 the chat's own search tool counts as a search
            turn["searches"].append("(search tool)")


async def run_turn(cid: str, text: str) -> dict[str, Any]:
    from . import main, modes  # late import: main imports this module
    turn: dict[str, Any] = {"say": text, "reply": "", "steps": [], "searches": [], "reads": [], "tools": [], "photos": 0,
                            "pictures": [], "cards": [], "story": False, "error": "", "secs": 0.0}
    t0 = time.time()
    try:
        resp = await main.chat(cid, main.ChatIn(content=text))
    except HTTPException as e:
        turn["error"] = str(e.detail)
        return turn
    except Exception as e:  # noqa: BLE001 (no model loaded, …)
        turn["error"] = str(e)[:300]
        return turn
    streamed: list[str] = []

    async def read_all() -> None:
        async for chunk in resp.body_iterator:
            for line in (chunk if isinstance(chunk, str) else chunk.decode()).splitlines():
                if not line.startswith("data: "):
                    continue
                try:
                    ev = json.loads(line[6:])
                except ValueError:
                    continue
                kind = ev.get("type")
                if kind == "content":
                    streamed.append(ev.get("text") or "")
                elif kind == "replace":
                    streamed[:] = [ev.get("text") or ""]
                elif kind == "step":
                    _steps_to(turn, ev)
                elif kind == "pictures":
                    turn["pictures"] = [str(p.get("prompt") or p.get("id") or "")[:200] for p in ev.get("items") or []]
                elif kind == "speaker":
                    turn["story"] = True
                elif kind == "error":
                    turn["error"] = str(ev.get("detail") or "error")[:300]
                elif kind == "done":
                    msg = ev.get("message") or {}
                    turn["reply"] = msg.get("content") or "".join(streamed)
    try:
        await asyncio.wait_for(read_all(), TURN_TIMEOUT)
    except asyncio.TimeoutError:
        turn["error"] = f"no reply after {TURN_TIMEOUT // 60} minutes"
        try:
            await main.stop_chat(cid)
        except Exception:  # noqa: BLE001
            pass
    if not turn["reply"]:
        turn["reply"] = "".join(streamed)
    conv = db.get_conversation(cid) or {}
    turn["story"] = turn["story"] or modes.is_story_chat(conv)
    try:  # the cards (pick-one questions, step cards) shown in this chat so far
        from . import flows
        s = conv.get("settings") or {}
        ids = [i for ids_ in (s.get("flows") or {}).values() for i in ids_] + list(s.get("flows_pending") or [])
        turn["cards"] = [((flows.get(i) or {}).get("data") or {}).get("card") or (flows.get(i) or {}).get("kind", "")
                         for i in ids]
    except Exception:  # noqa: BLE001
        pass
    turn["secs"] = round(time.time() - t0, 1)
    return turn


def new_chat(case_id: str) -> str:
    conv = db.create_conversation(f"Self-check {case_id}", None, "")
    # Not incognito: the test chat should know what a real chat knows (your memories, like where you live). It
    # never adds memories (nothing runs after a self-check reply) and is deleted when the case ends.
    db.update_conversation(conv["id"], {"settings": {**(conv.get("settings") or {}), "selfcheck": True}})
    return conv["id"]


def clear_leftovers() -> int:
    """Test chats left behind by a run that was cut off (Burrow closed mid-run)."""
    n = 0
    for c in db.list_conversations(include_incognito=True):
        if is_dry(c) and not (c.get("settings") or {}).get("projectcheck") and not (c.get("settings") or {}).get("thread"):
            db.delete_conversation(c["id"])
            n += 1
    return n


def is_dry(conv: dict[str, Any] | None) -> bool:
    """A self-check chat: nothing in it really changes anything (see agent.do and main.chat)."""
    return bool(((conv or {}).get("settings") or {}).get("selfcheck"))


async def run_case(case: dict[str, Any], keep: bool = False) -> dict[str, Any]:
    from . import feel
    cid = new_chat(case["id"])
    turns: list[dict[str, Any]] = []
    checks: dict[str, dict[str, Any]] = {}
    try:
        first = await run_turn(cid, case["say"])
        turns.append(first)
        checks.update(check(case.get("expect") or [], first, case))
        for n, nxt in enumerate(case.get("then") or [], 1):
            if turns[-1].get("error"):
                break
            text = nxt.get("say") or ""
            pressed = ""
            if "press" in nxt:
                try:
                    buttons = await asyncio.wait_for(feel.next_steps(cid), 30)
                except Exception:  # noqa: BLE001
                    buttons = []
                i = int(nxt["press"])
                if i >= len(buttons):
                    checks[f"t{n}:button"] = {"ok": False, "why": f"{len(buttons)} suggested button(s)"}
                    break
                text = pressed = buttons[i]
            turn = await run_turn(cid, text)
            turn["pressed"] = pressed
            turns.append(turn)
            for k, v in check(nxt.get("expect") or [], turn, case, first, nxt).items():
                checks[f"t{n}:{k}"] = v
    finally:
        if not keep:
            try:
                db.delete_conversation(cid)
            except Exception:  # noqa: BLE001
                pass
    passed = sum(1 for v in checks.values() if v["ok"])
    return {"id": case["id"], "cat": case["cat"], "good": case.get("good", ""), "turns": turns, "checks": checks,
            "passed": passed, "total": len(checks), "route": route_of(case["say"]), "route_problems": route_problems(case)}


# ---------------- v1.1.0 (batch 27, idea 9) AI judge ----------------

JUDGE = "selfcheck_judge"
JUDGE_LOW = 2  # a judge score this low (out of 5) is listed in the summary
JUDGE_ASK = (
    "You grade one reply from a home AI assistant called Burrow. The user is a beginner who wants plain, friendly, "
    "correct and useful answers that are not too long.\n\nThe user said: {say}\n\n{good}Burrow replied:\n{reply}\n\n"
    "Score it from 1 (bad) to 5 (as good as a top assistant) for how helpful, correct, clear and kind it is. Reply "
    'with JSON only, like {{"score": 4, "why": "one short sentence on the biggest problem, or what was good"}}.'
)


def judge_on() -> bool:
    return db.get_setting(JUDGE, True) is not False


def parse_judge(text: str) -> dict[str, Any] | None:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        got = json.loads(m.group(0))
        score = int(round(float(got.get("score"))))
    except (ValueError, TypeError, AttributeError):
        return None
    return {"score": max(1, min(5, score)), "why": str(got.get("why") or "").strip()[:200]}


async def judge(case: dict[str, Any], res: dict[str, Any]) -> dict[str, Any] | None:
    """The chat model grades the first reply of a case (after the fixed checks, so it never changes them)."""
    from . import llm
    turns = res.get("turns") or []
    if not turns or turns[0].get("error") or not (turns[0].get("reply") or "").strip():
        return None
    good = f"A good answer: {case['good']}\n\n" if case.get("good") else ""
    msgs = [{"role": "user", "content": JUDGE_ASK.format(say=case.get("say", "")[:800], good=good,
                                                       reply=_plain(turns[0]["reply"])[:4000])}]
    out: list[str] = []
    try:
        async for ev in llm.manager.chat_stream(msgs, {"think": False, "temperature": 0.1, "max_tokens": 160}):
            if ev.get("type") == "token":
                out.append(ev.get("text") or "")
    except Exception:  # noqa: BLE001 - no judge this time
        return None
    return parse_judge("".join(out))


def judge_lines(results: list[dict[str, Any]]) -> list[str]:
    got = [r for r in results if r.get("judge")]
    if not got:
        return []
    avg = sum(r["judge"]["score"] for r in got) / len(got)
    low = [r for r in got if r["judge"]["score"] <= JUDGE_LOW]
    lines = [f"## AI judge: {avg:.1f}/5 average over {len(got)} replies", ""]
    if low:
        lines += [f"- {r['id']} {r['judge']['score']}/5: {r['judge']['why']}" for r in low] + [""]
    return lines


def summary(results: list[dict[str, Any]], model: str, started: float) -> str:
    passed = sum(r["passed"] for r in results)
    total = sum(r["total"] for r in results)
    lines = [f"# Burrow chat self-check, {time.strftime('%Y-%m-%d %H:%M', time.localtime(started))}",
             "", f"Version {config.VERSION} · model {model or '?'} · {len(results)} cases · "
             f"{passed}/{total} checks passed · {round((time.time() - started) / 60)} min", ""]
    from . import modes
    if state.get("note"):
        lines += [f"Note: {state['note']}", ""]
    sizes = [int(r.get("ctx") or 0) for r in results if r.get("ctx")]
    if sizes:
        lines[-2] += f" · chat memory {min(sizes) // 1024}K"
        if min(sizes) < SMALL_CTX:
            lines += [f"Note: the chat model had only {min(sizes) // 1024}K of memory for part of this run (it was "
                      "fitted into the free space), so long answers with web results can fail. Restart Burrow, or "
                      "close other programs, and run the check again.", ""]
    if not modes.web_auto_allowed():
        lines += ["Note: searching the web by itself is switched off (Settings → Privacy), so search checks fail.", ""]
    fails: dict[str, int] = {}
    for r in results:
        for k, v in r["checks"].items():
            if not v["ok"]:
                base = k.split(":", 2)[1] if k.startswith("t") and k[1:2].isdigit() else k
                base = base.split(":")[0]
                fails[base] = fails.get(base, 0) + 1
    if fails:
        lines += ["## Most missed", ""] + [f"- {RULES.get(k, k)}: {n}" for k, n in sorted(fails.items(), key=lambda x: -x[1])] + [""]
    lines += judge_lines(results)
    lines += ["## Cases", ""]
    for r in results:
        bad = [f"{k} ({v['why']})" for k, v in r["checks"].items() if not v["ok"]]
        secs = sum(t.get("secs", 0) for t in r["turns"])
        lines.append(f"- {'✓' if not bad else '✗'} {r['id']} {r['passed']}/{r['total']} · {secs:.0f} s"
                     + (f" · judge {r['judge']['score']}/5" if r.get("judge") else "")
                     + (": " + "; ".join(bad)[:400] if bad else ""))
    return "\n".join(lines) + "\n"


def quick_ids(per_cat: int = 2) -> list[str]:
    """A short run: the first few cases of every kind (about 30 cases, roughly 20 minutes)."""
    seen: dict[str, int] = {}
    out = []
    for c in bank():
        if seen.get(c["cat"], 0) < per_cat:
            seen[c["cat"]] = seen.get(c["cat"], 0) + 1
            out.append(c["id"])
    return out


SMALL_CTX = 8192


def on_card_ctx(model: dict[str, Any], want: int) -> int:
    """The biggest chat memory up to `want` that keeps the whole model on the graphics card (0 if none)."""
    from . import llm
    plan = llm.manager.plan(model, want)
    if plan["level"] != "too_big":
        return want
    auto = plan.get("auto") or {}
    return int(auto.get("ctx") or 0)


async def roomy_chat() -> str:
    """v0.88.3 (Ben's fifth check ran with the chat model squeezed to 4K of memory, so 5 answers with web results
    failed): before a run, a chat model that was fitted below its usual memory is loaded again at its usual size, with
    the picture model put away first when it's in the way. Returns a note for the summary ("" when nothing to say)."""
    from . import llm, startup
    from .vram import swapper
    st = llm.manager.status()
    ctx = int(st.get("ctx") or 0)
    if st.get("state") != "ready" or not ctx or ctx >= SMALL_CTX:
        return ""
    model, want, _ = startup.pick()
    if not model or model["id"] != st.get("model_id") or int(want or 0) <= ctx:
        return ""
    # v0.89.1 (Ben's sixth check: replies 38% slower afterwards): only grow the memory as far as the model still fits
    # on the graphics card. Going bigger moved some of its experts into normal RAM, which made every reply slower.
    want = await asyncio.to_thread(on_card_ctx, model, int(want))
    if want <= ctx:
        return (f"The chat model has {ctx // 1024}K of memory. A bigger memory would move part of it into normal RAM "
                "and slow every reply, so Burrow left it as it is.")
    try:
        await swapper.load_chat(model["id"], int(want), None, False)
    except Exception as e:  # noqa: BLE001 - the run still goes ahead with what there is
        return f"Couldn't give the chat model more memory before the run ({str(e)[:120]})."
    now = int(llm.manager.status().get("ctx") or 0)
    return f"The chat model had {ctx // 1024}K of memory; Burrow reloaded it with {now // 1024}K before the run."


async def run(ids: list[str] | None = None, cats: list[str] | None = None, keep: bool = False) -> None:
    from . import llm
    if ids:
        cases = [c for c in bank(True) if c["id"] in ids]
    else:
        cases = [c for c in bank() if not cats or c["cat"] in cats]
        if not cats:
            cases += spot_checks()
    started = time.time()
    stamp = time.strftime("%Y%m%d-%H%M", time.localtime(started))
    path = config.LOG_DIR / f"selfcheck-{stamp}.jsonl"
    state.update(running=True, started_at=started, finished_at=0.0, done=0, total=len(cases), passed=0, checks=0,
                 file=str(path), summary="", error="", current="", note="")
    results: list[dict[str, Any]] = []
    model = ""
    try:
        clear_leftovers()
        state["note"] = await roomy_chat()
        for case in cases:
            state["current"] = case["id"]
            res = await run_case(case, keep)
            model = model or llm.manager.status().get("model_name") or ""
            res["model"] = model
            res["ctx"] = int(llm.manager.status().get("ctx") or 0)
            res["version"] = config.VERSION
            res["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            if judge_on():
                state["current"] = case["id"] + " (AI judge)"
                res["judge"] = await judge(case, res)
            results.append(res)
            with path.open("a", encoding="utf-8") as f:  # one line per case right away: a stopped run keeps what it did
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
            state["done"] += 1
            state["passed"] += res["passed"]
            state["checks"] += res["total"]
    except asyncio.CancelledError:
        state["error"] = "Stopped."
        raise
    except Exception as e:  # noqa: BLE001
        state["error"] = str(e)[:300]
    finally:
        text = summary(results, model, started)
        try:
            (config.LOG_DIR / "selfcheck-latest.md").write_text(text, encoding="utf-8")
        except OSError:
            pass
        state.update(running=False, finished_at=time.time(), current="", summary=text)


# ---------------- API ----------------

class RunIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=500)
    cats: list[str] = Field(default_factory=list, max_length=50)
    quick: bool = False  # only the first two cases of every kind
    keep: bool = False  # keep the test chats afterwards (to look at them; the next run deletes them)


@router.get("/api/selfcheck")
def get_state() -> dict[str, Any]:
    return {**state, "cases": len(bank()) + len(spot_checks()), "quick_cases": len(quick_ids()), "categories": categories(),
            "folder": str(config.LOG_DIR)}


@router.post("/api/selfcheck/start")
async def start(body: RunIn) -> dict[str, Any]:
    global _task
    if state["running"]:
        raise HTTPException(409, "The chat check is already running.")
    from . import modeltest
    if modeltest.state.get("running"):
        raise HTTPException(409, "A model test is running. Wait for it to finish, or stop it first.")
    from . import projectcheck
    if projectcheck.state.get("running"):
        raise HTTPException(409, "Check project chats is running. Wait for it to finish, or stop it first.")
    from . import picturecheck
    if picturecheck.state.get("running"):
        raise HTTPException(409, "Check pictures is running. Wait for it to finish, or stop it first.")
    ids = body.ids or (quick_ids() if body.quick else None)
    _task = asyncio.create_task(run(ids, body.cats or None, body.keep))
    await asyncio.sleep(0)
    return get_state()


@router.post("/api/selfcheck/stop")
async def stop() -> dict[str, Any]:
    if _task and not _task.done():
        _task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(_task), 10)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
            pass
    return get_state()
