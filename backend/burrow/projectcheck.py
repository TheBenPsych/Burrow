"""v0.91.0 Check project chats (Ben: "I want to see how well the coordinator and threads work together and optimize how
they generate content"). Runs scenarios (assets/projectcheck_bank.json) in temporary test projects with the loaded
model, unattended, and writes what happened to the logs folder for Claude to judge.

Each scenario makes a test project. Its coordinator chat gets the scenario's message through the real chat (like a person
typing), the threads the coordinator starts run to the end, and any question a thread asks is answered with the
scenario's canned answer. Nothing outside the test project changes: the coordinator and its threads are "selfcheck"
chats, so Burrow's tools that would make or save something only pretend (agent.do), no pictures are drawn
(goals._draw), no pop-ups are sent, and threads start straight away instead of waiting for "Start" on their plan. The
test project, its chats, goals and inbox questions are deleted when the scenario ends.

Results: logs/projectcheck-<time>.jsonl (one line per scenario: coordinator turns, every thread's plan, steps, timing,
words and full text, rule results) and logs/projectcheck-latest.md (a summary)."""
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
BANK_PATH = Path(__file__).parent / "assets" / "projectcheck_bank.json"
MARK = "Burrow project check: a test project, deleted when the check ends."
SCENARIO_MINUTES = 20  # one scenario may take this long (threads take turns on the graphics card) before it's cut off
POLL = 3.0
ENDED = ("done", "error", "stopped", "aside", "undone")

state: dict[str, Any] = {"running": False, "started_at": 0.0, "finished_at": 0.0, "done": 0, "total": 0,
                         "current": "", "passed": 0, "checks": 0, "file": "", "summary": "", "error": "", "note": ""}
_task: asyncio.Task | None = None


def bank(everything: bool = False) -> list[dict[str, Any]]:
    """The scenarios to run: retired ones (steady passes, Ben: new questions every round) are kept for the record."""
    sc = json.loads(BANK_PATH.read_text(encoding="utf-8"))["scenarios"]
    return sc if everything else [s for s in sc if not s.get("retired")]


def is_test_project(p: dict[str, Any] | None) -> bool:
    return bool(p and (p.get("description") or "") == MARK)


# ---------------- the test project ----------------

def new_project(sid: str) -> tuple[str, str]:
    from . import threads
    p = db.create_project({"name": f"Project check: {sid}", "icon": "🧪", "description": MARK})
    conv = threads.coordinator(p["id"])
    db.update_conversation(conv["id"], {"settings": {**(conv.get("settings") or {}), "selfcheck": True, "projectcheck": True}})
    return p["id"], conv["id"]


def _goal_ids(pid: str) -> list[str]:
    from . import threads
    return [t["goal_id"] for t in threads.list_threads(pid) if t["goal_id"]]


async def remove_project(pid: str) -> None:
    """Stop its threads, then delete the project, its chats, goals and inbox questions."""
    from . import goals, inbox, threads
    gids = _goal_ids(pid)
    threads.forget_project(pid)
    for _ in range(40):  # a running thread stops at its next step
        if not any((goals.get(g) or {}).get("state") == "running" for g in gids):
            break
        await asyncio.sleep(1.5)
    inbox._db()
    with db.tx() as conn:
        for g in gids:
            conn.execute("DELETE FROM goals WHERE id = ?", (g,))
        for r in conn.execute("SELECT id, ref FROM inbox_items").fetchall():
            if (json.loads(r["ref"] or "{}") or {}).get("goal") in gids:
                conn.execute("DELETE FROM inbox_items WHERE id = ?", (r["id"],))
    db.delete_project(pid, delete_chats=True)


async def clear_leftovers() -> int:
    """Test projects left behind by a run that was cut off (Burrow closed mid-run)."""
    n = 0
    for p in db.list_projects():
        if is_test_project(p):
            await remove_project(p["id"])
            n += 1
    return n


async def _answer_questions(pid: str, answer: str, asked: list[dict[str, Any]]) -> None:
    from . import inbox
    gids = set(_goal_ids(pid))
    for it in inbox.items("open", 200):
        if (it.get("ref") or {}).get("goal") in gids:
            text = answer or (it["options"][0] if it.get("options") else "Your choice.")
            try:
                await inbox.answer(it["id"], text)
                asked.append({"question": it["title"], "options": it.get("options") or [], "answer": text,
                              "at": round(time.time() - state["started_at"], 1)})
            except HTTPException:
                pass


def stuck_behind(t: dict[str, Any], ts: list[dict[str, Any]]) -> bool:
    """v0.91.2 a thread waiting for one that stopped with a problem will never start: don't wait 20 minutes for it."""
    by = {x["id"]: x for x in ts}
    seen = set()
    while t and t["state"] == "after" and t.get("after_id") and t["id"] not in seen:
        seen.add(t["id"])
        t = by.get(t["after_id"])
    return bool(t) and t["state"] in ("error", "stopped")


async def settle(pid: str, answer: str, deadline: float, asked: list[dict[str, Any]], until: str = "done") -> str:
    """Wait for the threads: until="done" (all ended) or "started" (one is working). Returns "" or "timeout"."""
    from . import threads
    while time.time() < deadline:
        await _answer_questions(pid, answer, asked)
        ts = threads.list_threads(pid)
        if until == "started":
            if not ts or any(t["state"] in ("running", *ENDED) for t in ts):
                return ""
        elif all(t["state"] in ENDED or stuck_behind(t, ts) for t in ts):
            return ""
        await asyncio.sleep(POLL)
    return "timeout"


# ---------------- what happened ----------------

def _plain(text: str) -> str:
    return re.sub(r"[*_#>`]", "", text or "")


def thread_report(t: dict[str, Any]) -> dict[str, Any]:
    from . import goals
    g = goals.get(t["goal_id"]) if t["goal_id"] else None
    log = (g or {}).get("log") or []
    texts = []
    for mid in (g or {}).get("parts") or []:
        m = db.get_message(mid)
        if m:
            texts.append(m.get("content") or "")
    text = "\n\n".join(texts)
    start = next((e["at"] for e in log if e["text"] == "Working on it"), 0.0)
    end = (g or {}).get("updated_at", 0.0)
    tools: dict[str, int] = {}
    for e in log:
        k = e["text"].split(":", 1)[0] if ":" in e["text"] else e["text"]
        if k.startswith(("Wrote", "Plan")):
            k = k.split(" ", 1)[0]
        tools[k] = tools.get(k, 0) + 1
    # v1.0.1: a repeat is the same part written twice, or a part with its heading twice on top; a "## Ingredients"
    # under each of three recipes is not one (Ben's fourth check flagged the booklet for that)
    titles, doubled = [], 0
    for tx in texts:
        heads = []
        for ln in tx.splitlines():
            if not ln.strip():
                continue
            if not ln.lstrip().startswith("#"):
                break
            heads.append(" ".join(re.findall(r"[a-z0-9]+", ln.lower())))
        if heads:
            titles.append(heads[0])
            doubled += len(heads) > 1 and (heads[0] in heads[1] or heads[1] in heads[0])
    return {"title": t["title"], "ask": t["ask"], "state": t["state"], "after_id": t.get("after_id", ""),
            "id": t["id"], "summary": t["summary"], "error": t["error"],
            "plan": [s.get("text", "") for s in t["plan"]], "plan_done": t["done"], "plan_total": t["total"],
            "parts": len(texts), "words": len(_plain(text).split()), "repeated_parts": len(titles) - len(set(titles)) + doubled,
            "steps": len(log), "tools": tools, "questions": sum(1 for e in log if e["text"].startswith("Asked you")),
            "max_steps": "most steps" in (t["summary"] or ""),
            "waited_s": round(start - (g or {}).get("created_at", start), 1) if g and start else 0.0,
            "work_s": round(end - start, 1) if start else 0.0,
            "start_at": start, "end_at": end if start else 0.0,
            # v1.2.3 (Ben's Pocket Tavern test): steps ticked off one shared part or with nothing to show, and pages
            "shared_proof": _shared_proof(g or {}),
            "pages": len(_pages_of(texts)), "pixel": any(goals._PIXELS.search(p) for p in _pages_of(texts)),
            "last_page": (_pages_of(texts) or [""])[-1][:60000],
            "handed_over": any(m["role"] == "assistant" and m["content"].startswith("**Handed over")
                               for m in db.list_messages(t["conversation_id"])) if t.get("conversation_id") else False,
            "text": text[:12000]}


def _pages_of(texts: list[str]) -> list[str]:
    from . import artifacts
    return [a["content"] for tx in texts for a in artifacts.parse(tx)["artifacts"]
            if a.get("type") == "html" and (a.get("content") or "").strip()]


def _shared_proof(g: dict[str, Any]) -> int:
    """Done steps with nothing of their own to show, or sharing one piece of proof with another step."""
    proof = (g.get("extra") or {}).get("proof") or {}
    done = [st["text"] for st in g.get("plan") or [] if st.get("done")]
    seen: dict[str, int] = {}
    for t in done:
        if proof.get(t):
            seen[proof[t]] = seen.get(proof[t], 0) + 1
    return sum(1 for t in done if not proof.get(t)) + sum(n - 1 for n in seen.values() if n > 1)


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z'-]{3,}", _plain(text).lower())}


def _names(text: str) -> set[str]:
    """Capitalised words used at least twice that aren't everyday words: likely character names."""
    found = re.findall(r"\b([A-Z][a-z]{2,})\b", _plain(text))
    everyday = {w.capitalize() for w in _content_words(" ".join(w for w in re.findall(r"\b[a-z][a-z'-]{2,}\b", text)))}
    common = {"The", "This", "That", "Then", "She", "Her", "His", "They", "Their", "There", "Chapter", "Scene", "When",
              "With", "And", "But", "What", "Where", "Who", "Why", "How", "Name", "Age", "Look", "Role", "Personality",
              "Background", "Appearance", "Part", "Character", "Characters", "One", "Two", "Once", "Not", "Yes", "Now"}
    return {w for w in set(found) if found.count(w) >= 2 and w not in common and w not in everyday}


def check_scenario(sc: dict[str, Any], first: dict[str, Any], reports: list[dict[str, Any]], coord: list[dict[str, Any]],
                   ending: str) -> dict[str, dict[str, Any]]:
    from .selfcheck import body_words
    ex = sc.get("expect") or {}
    out: dict[str, dict[str, Any]] = {}
    n = len(reports)
    if "threads" in ex:
        lo, hi = ex["threads"]
        out["threads"] = {"ok": lo <= n <= hi, "why": f"{n} thread(s), wanted {lo} to {hi}"}
    if first.get("error"):
        out["coordinator_replied"] = {"ok": False, "why": first["error"]}
    if n:
        out["finished"] = {"ok": not ending and all(r["state"] == "done" and not r["max_steps"] for r in reports),
                           "why": ending or ", ".join(f"{r['title']}: {r['state']}" + (" (hit the step limit)" if r["max_steps"] else "")
                                                      for r in reports)}
        out["wrote"] = {"ok": all(r["parts"] for r in reports), "why": ", ".join(f"{r['title']}: {r['parts']} part(s)" for r in reports)}
        total = sum(r["words"] for r in reports)
        if ex.get("min_words"):
            out["long_enough"] = {"ok": total >= ex["min_words"], "why": f"{total} words in all, wanted {ex['min_words']}+"}
        out["plan_ticked"] = {"ok": all(r["plan_done"] == r["plan_total"] for r in reports if r["state"] == "done"),
                              "why": ", ".join(f"{r['title']}: {r['plan_done']}/{r['plan_total']}" for r in reports)}
        bad_titles = [r["title"] for r in reports if re.match(r"(and|then|also|so)\b", r["title"], re.I)]
        out["titles_read_right"] = {"ok": not bad_titles, "why": ", ".join(bad_titles) or "every title reads as a name"}
        shared = [f"{r['title']}: {r['shared_proof']}" for r in reports if r.get("shared_proof")]
        out["own_work"] = {"ok": not shared, "why": "steps ticked without work of their own: " + "; ".join(shared)
                           if shared else "every done step has its own work"}
        if ex.get("page"):
            probs = [f"{r['title']}: " + " ".join(r.get("page_problems") or []) for r in reports if r.get("page_problems")]
            has = any(r.get("pages") for r in reports)
            out["page_works"] = {"ok": has and not probs, "why": ("; ".join(probs)[:300] if probs else
                                                                   "opened and played with no errors" if has else "no page made")}
        if ex.get("mockup"):
            n_pages = sum(r.get("pages") or 0 for r in reports)
            out["visual_mockup"] = {"ok": n_pages >= 2, "why": f"{n_pages} page(s): a mockup page and the game"}
        if ex.get("pixel"):
            out["pixel_art"] = {"ok": any(r.get("pixel") for r in reports), "why": "a canvas or pixel grid in a page"}
        titles = [r["title"].lower() for r in reports]
        out["no_duplicates"] = {"ok": len(titles) == len(set(titles)) and not any(r["repeated_parts"] for r in reports),
                                "why": "; ".join(f"{r['title']} ({r['repeated_parts']} repeated)" for r in reports
                                                 if r["repeated_parts"]) or "same title twice"}
        done_notes = [m for m in coord if m["role"] == "assistant" and " is done." in m["content"]]
        missing = [r["title"] for r in reports if r["state"] == "done" and not any(f"**{r['title']}**" in m["content"] for m in done_notes)]
        out["done_notes"] = {"ok": not missing, "why": "missing for " + ", ".join(missing) if missing else "every finished thread reported"}
        allt = "\n".join(r["text"] for r in reports)
        for rx in ex.get("mention") or []:
            out[f"mention:{rx}"] = {"ok": bool(re.search(rx, allt, re.I)), "why": "in what the threads wrote"}
        for rx in (sc.get("final") or {}).get("mention") or []:
            out[f"final:{rx}"] = {"ok": bool(re.search(rx, allt, re.I)), "why": "the change made it into the work"}
        if ex.get("in_order"):
            later = [r for r in reports if r["after_id"]]
            out["in_order"] = {"ok": bool(later) and all(r["handed_over"] for r in later),
                               "why": f"{len(later)} thread(s) waited for another; handed over: {sum(r['handed_over'] for r in later)}"}
        if ex.get("together") and n >= 2:  # v1.0.1 two pieces that don't need each other write at the same time
            pairs = [(a, b) for i, a in enumerate(reports) for b in reports[i + 1:]
                     if a.get("start_at") and b.get("start_at") and a["start_at"] < b["end_at"] and b["start_at"] < a["end_at"]]
            out["together"] = {"ok": bool(pairs), "why": (f"{pairs[0][0]['title']} and {pairs[0][1]['title']} wrote at once"
                                                         if pairs else "every thread waited for the one before")}
        if ex.get("same_names") and n >= 2:
            names = set().union(*(_names(r["text"]) for r in reports if not r["after_id"]))
            last = "\n".join(r["text"] for r in reports if r["after_id"]) or reports[-1]["text"]
            used = sorted(w for w in names if w in last)
            out["same_names"] = {"ok": bool(used), "why": f"names carried over: {', '.join(used) or 'none'} of {', '.join(sorted(names)) or 'none'}"}
    if ex.get("short"):
        w = body_words(first.get("reply") or "")
        out["short"] = {"ok": w <= ex["short"], "why": f"{w} words"}
    if ex.get("card_questions"):  # v1.2.3 every question asked first is on the coordinator's card
        got = first.get("card_questions", 0)
        out["all_questions"] = {"ok": got >= ex["card_questions"], "why": f"{got} question(s) on the card, wanted {ex['card_questions']}"}
    if ex.get("no_thread_first"):
        out["asked_before_starting"] = {"ok": first.get("threads_after", 0) == 0,
                                        "why": f"{first.get('threads_after', 0)} thread(s) started before the answers"}
    for rx in ex.get("reply_mentions") or []:
        out[f"reply:{rx}"] = {"ok": bool(re.search(rx, first.get("reply") or "", re.I)), "why": "in the coordinator's reply"}
    return out


def check_then(nxt: dict[str, Any], turn: dict[str, Any], before: int, after: int, reports: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    from .selfcheck import body_words
    ex = nxt.get("expect") or {}
    out: dict[str, dict[str, Any]] = {}
    if turn.get("error"):
        out["replied"] = {"ok": False, "why": turn["error"]}
    if ex.get("no_new_threads"):
        out["no_new_threads"] = {"ok": after == before, "why": f"{before} → {after} threads"}
    if ex.get("tool"):
        used = [t["name"] for t in turn.get("tools") or []]
        out[f"tool:{ex['tool']}"] = {"ok": ex["tool"] in used, "why": "used: " + (", ".join(used) or "no tools")}
    if ex.get("short"):
        w = body_words(turn.get("reply") or "")
        out["short"] = {"ok": w <= ex["short"], "why": f"{w} words"}
    for rx in ex.get("mention") or []:  # v1.0.1 the answer itself is right ("quickest" picked the slower dinner)
        out[f"mention:{rx}"] = {"ok": bool(re.search(rx, turn.get("reply") or "", re.I)), "why": "in the reply"}
    if ex.get("answer_from_threads"):
        made = _content_words("\n".join(r["text"] for r in reports)) - _content_words(nxt["say"])
        shared = sorted(_content_words(turn.get("reply") or "") & made)
        out["answer_from_threads"] = {"ok": len(shared) >= 3, "why": f"{len(shared)} words from the threads' work: {', '.join(shared[:8])}"}
    return out


async def run_scenario(sc: dict[str, Any], keep: bool = False) -> dict[str, Any]:
    from . import selfcheck, threads
    pid, cid = new_project(sc["id"])
    deadline = time.time() + 60 * int(sc.get("minutes") or SCENARIO_MINUTES)
    asked: list[dict[str, Any]] = []
    turns: list[dict[str, Any]] = []
    checks: dict[str, dict[str, Any]] = {}
    reports: list[dict[str, Any]] = []
    ending = ""
    t0 = time.time()
    first_thread_s = 0.0
    notes: list[str] = []
    try:
        first = await selfcheck.run_turn(cid, sc["say"])
        turns.append(first)
        ts = threads.list_threads(pid)
        first["threads_after"] = len(ts)
        first["card_questions"] = _card_questions(cid)
        first_thread_s = round(min((t["created_at"] for t in ts), default=t0) - t0, 1) if ts else 0.0
        pending = list(sc.get("then") or [])
        then_checks: list[tuple[dict[str, Any], dict[str, Any], int, int]] = []
        for nxt in pending:
            ending = await settle(pid, sc.get("answer", ""), deadline, asked, nxt.get("when", "done"))
            if ending:
                break
            before = len(threads.list_threads(pid))
            turn = await selfcheck.run_turn(cid, nxt["say"])
            turn["when"] = nxt.get("when", "done")
            turns.append(turn)
            then_checks.append((nxt, turn, before, len(threads.list_threads(pid))))
        if not ending:
            ending = await settle(pid, sc.get("answer", ""), deadline, asked)
        reports = [thread_report(t) for t in reversed(threads.list_threads(pid))]  # oldest first
        if (sc.get("expect") or {}).get("page"):
            from . import pagecheck
            for r in reports:
                if r.get("last_page"):
                    res = await pagecheck.check(r["last_page"])
                    r["page_problems"] = [p for p in res.get("problems") or [] if p.startswith(("Script error", "The page"))]
        for r in reports:
            r.pop("last_page", None)
        coord = db.list_messages(cid)
        checks.update(check_scenario(sc, first, reports, coord, ending))
        for n, (nxt, turn, before, after) in enumerate(then_checks, 1):
            for k, v in check_then(nxt, turn, before, after, reports).items():
                checks[f"t{n}:{k}"] = v
        notes = [m["content"][:600] for m in coord if m["role"] == "assistant"]
    finally:
        if not keep:
            try:
                await remove_project(pid)
            except Exception:  # noqa: BLE001
                pass
    passed = sum(1 for v in checks.values() if v["ok"])
    return {"id": sc["id"], "kind": sc.get("kind", ""), "say": sc["say"], "turns": turns, "threads": reports,
            "questions": asked, "coordinator_messages": notes, "checks": checks, "passed": passed, "total": len(checks),
            "secs": round(time.time() - t0, 1), "first_thread_s": first_thread_s, "ending": ending}


def _card_questions(cid: str) -> int:
    """How many questions the coordinator's choice cards in this chat asked (a card can hold up to 3)."""
    from . import flows
    best = 0
    for f in flows._all().values():
        if f.get("conversation_id") == cid and f.get("kind") == "choice":
            best = max(best, 1 + len((f.get("data") or {}).get("groups") or []))
    return best


def _together_line(results: list[dict[str, Any]]) -> str:
    """v1.0.1: say whether two threads could write at once, and if not, why (Ben's fourth check: waits added up)."""
    why = next((r.get("one_at_a_time") for r in results if r.get("one_at_a_time")), "")
    if any(r.get("side_by_side") == 2 for r in results):
        return "Threads: two at once" + (f" (not always: {why})" if why else "")
    return f"Threads: one at a time ({why or 'unknown reason'})"


def summary(results: list[dict[str, Any]], model: str, started: float) -> str:
    passed = sum(r["passed"] for r in results)
    total = sum(r["total"] for r in results)
    mins = (time.time() - started) / 60
    lines = [f"# Burrow project check, v{config.VERSION}", "",
             f"Model: {model or 'unknown'} · {len(results)} scenarios · {passed}/{total} checks passed · {mins:.0f} min",
             _together_line(results), ""]
    for r in results:
        bad = [f"{k} ({v['why']})" for k, v in r["checks"].items() if not v["ok"]]
        lines.append(f"## {r['id']}: {r['passed']}/{r['total']} · {r['secs'] / 60:.1f} min" + (f" · {r['ending']}" if r["ending"] else ""))
        for t in r["threads"]:
            lines.append(f"- **{t['title']}**: {t['state']}, {t['parts']} part(s), {t['words']} words, {t['steps']} steps, "
                         f"waited {t['waited_s']:.0f} s, worked {t['work_s']:.0f} s, plan {t['plan_done']}/{t['plan_total']}"
                         + (f", asked {t['questions']}" if t["questions"] else ""))
        if not r["threads"]:
            lines.append("- No threads started.")
        for k in bad:
            lines.append(f"- ✗ {k}")
        lines.append("")
    lines.append("Give Claude the projectcheck-*.jsonl file from the logs folder for the full story.")
    return "\n".join(lines)


async def run(ids: list[str] | None = None, keep: bool = False) -> None:
    from . import goals, llm
    scenarios = [s for s in (bank(everything=True) if ids else bank()) if not ids or s["id"] in ids]
    started = time.time()
    stamp = time.strftime("%Y%m%d-%H%M", time.localtime(started))
    path = config.LOG_DIR / f"projectcheck-{stamp}.jsonl"
    state.update(running=True, started_at=started, finished_at=0.0, done=0, total=len(scenarios), passed=0, checks=0,
                 file=str(path), summary="", error="", current="", note="")
    results: list[dict[str, Any]] = []
    model = ""
    try:
        await clear_leftovers()
        for sc in scenarios:
            state["current"] = sc["id"]
            res = await run_scenario(sc, keep)
            model = model or llm.manager.status().get("model_name") or ""
            res.update(model=model, ctx=int(llm.manager.status().get("ctx") or 0), version=config.VERSION,
                       side_by_side=goals.side_by_side(), one_at_a_time=goals.why_one_at_a_time(),
                       at=time.strftime("%Y-%m-%d %H:%M:%S"))
            results.append(res)
            with path.open("a", encoding="utf-8") as f:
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
            (config.LOG_DIR / "projectcheck-latest.md").write_text(text, encoding="utf-8")
        except OSError:
            pass
        state.update(running=False, finished_at=time.time(), current="", summary=text)


# ---------------- API ----------------

class RunIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=50)
    keep: bool = False  # keep the test projects afterwards (to look at them; the next run deletes them)


@router.get("/api/projectcheck")
def get_state() -> dict[str, Any]:
    return {**state, "scenarios": len(bank()), "folder": str(config.LOG_DIR)}


@router.post("/api/projectcheck/start")
async def start(body: RunIn) -> dict[str, Any]:
    global _task
    if state["running"]:
        raise HTTPException(409, "The project check is already running.")
    from . import modeltest, selfcheck
    if selfcheck.state.get("running"):
        raise HTTPException(409, "The chat answers check is running. Wait for it to finish, or stop it first.")
    if modeltest.state.get("running"):
        raise HTTPException(409, "A model test is running. Wait for it to finish, or stop it first.")
    _task = asyncio.create_task(run(body.ids or None, body.keep))
    await asyncio.sleep(0)
    return get_state()


@router.post("/api/projectcheck/stop")
async def stop() -> dict[str, Any]:
    if _task and not _task.done():
        _task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(_task), 10)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
            pass
    return get_state()
