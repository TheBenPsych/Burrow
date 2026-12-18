"""v0.84.0 Test models: ask several installed chat models the same ready-made prompts, one model at a time, and
compare them side by side.

Built on the "Check chat answers" self-check (selfcheck.py): the same rule checks (selfcheck.check), the same
"run in the background, save to the logs folder" shape, and its everyday-questions bank as an optional suite that goes
through Burrow's real chat (selfcheck.run_case). What's new here is the part that compares models:

* Burrow loads each picked model in turn through the normal swapper and fit checks (vram.swapper.load_chat, never
  forced), so only one model is ever on the graphics card and a model that doesn't fit is skipped, not squeezed in.
* For every reply it measures time to the first word, writing speed (tokens per second), reading speed, and the
  length, and for every model the load time, graphics-card memory, PC memory and context size.
* Coding prompts (assets/modeltest_bank.json, suite "coding") are graded for real: the code block from the reply runs
  against hidden tests in Burrow's locked sandbox (the same one the Code page and the calculator use: no internet, no
  access to your files, memory and time limits). Without the sandbox set up they are marked "not graded".
* Afterwards the chat model you had loaded is put back.

Results: data/modeltests/<time>.json (the page reads these), logs/modeltest-<time>.json and logs/modeltest-latest.md
(a summary to paste to Claude)."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db, selfcheck

router = APIRouter()
BANK_PATH = Path(__file__).parent / "assets" / "modeltest_bank.json"
RUNS_DIR = config.DATA_DIR / "modeltests"
FOLDER = "_modeltest"  # the sandbox folder the graded code runs in (wiped before every case)
REPLY_TIMEOUT = 5 * 60  # one reply may take this long before it counts as stuck
CODE_SECONDS = 30  # graded code gets this long to run all its tests
KEEP_RUNS = 30

SUITES = {
    "coding": ("Coding", "Writes small programs that Burrow runs against hidden tests (Python and JavaScript)."),
    "reasoning": ("Reasoning and maths", "Word problems with one right answer."),
    "instructions": ("Following instructions", "Exact formats: JSON only, 3 bullets, a word limit, banned words."),
    "writing": ("Writing", "A short email, a summary, a tiny story, a simple explanation."),
    "everyday": ("Everyday questions in Burrow's chat", "The quick set from Check chat answers, through the real chat "
                 "with web search and tools. Slow: about 20 minutes per model."),
}
DEFAULT_SUITES = ["coding", "reasoning", "instructions", "writing"]
SYSTEM = "You are a helpful, accurate assistant. Follow the user's instructions exactly."

state: dict[str, Any] = {"running": False, "started_at": 0.0, "finished_at": 0.0, "step": "", "model": "",
                         "model_n": 0, "models_total": 0, "done": 0, "total": 0, "current": "", "error": "",
                         "run": ""}
_task: asyncio.Task | None = None
_live: dict[str, Any] | None = None  # the run being written (the page shows it as it fills in)


def bank() -> list[dict[str, Any]]:
    return json.loads(BANK_PATH.read_text(encoding="utf-8"))["cases"]


def suite_counts() -> dict[str, int]:
    out = {k: 0 for k in SUITES}
    for c in bank():
        out[c["suite"]] = out.get(c["suite"], 0) + 1
    out["everyday"] = len(selfcheck.quick_ids())
    return out


# ---------------- grading ----------------

_FENCE = re.compile(r"```[ \t]*([A-Za-z0-9_+#-]*)[^\n]*\n(.*?)(?:```|$)", re.S)
_LANGS = {"python": {"python", "py", "python3", ""}, "javascript": {"javascript", "js", "node", "jsx", "ts",
                                                                    "typescript", ""}}


def code_of(reply: str, case: dict[str, Any]) -> str:
    """The code block that holds the answer: the one in the right language that names the function, else the
    longest one in that language, else the longest block of all."""
    reply = re.sub(r"<think>.*?</think>", "", reply or "", flags=re.S)
    blocks = [(m.group(1).lower(), m.group(2)) for m in _FENCE.finditer(reply)]
    if not blocks:
        return ""
    want = _LANGS.get(case.get("lang", "python"), {""})
    names = re.findall(r"\b([A-Za-z_]\w*)\(", case["tests"][0][0]) if case.get("tests") else []
    same = [b for lang, b in blocks if lang in want] or [b for _, b in blocks]
    named = [b for b in same if names and any(re.search(rf"\b(def|class|function)\s+{re.escape(n)}\b|\b{re.escape(n)}\s*=", b) for n in names)]
    return max(named or same, key=len)


def py_harness(tests: list[list[str]]) -> str:
    return f'''import json, sys
TESTS = {json.dumps(tests)}
out = []
try:
    sys.stdin = open("nothing.txt")
    import solution
    base = vars(solution)
except BaseException as e:
    print("BURROW_RESULT " + json.dumps({{"import_error": (type(e).__name__ + ": " + str(e))[:300], "tests": []}}))
    sys.exit(0)
for code, want in TESTS:
    g = dict(base)
    lines = code.split("\\n")
    item = {{"code": code, "want": want}}
    try:
        exec("\\n".join(lines[:-1]), g)
        if want.startswith("raises "):
            try:
                got = eval(lines[-1], g)
                item.update(ok=False, got=repr(got)[:200])
            except Exception as e:
                item.update(ok=type(e).__name__ == want[7:], got=type(e).__name__)
        else:
            got = eval(lines[-1], g)
            w = eval(want, g)
            ok = got == w or (isinstance(got, (list, tuple)) and isinstance(w, (list, tuple)) and list(map(lambda x: list(x) if isinstance(x, tuple) else x, got)) == list(map(lambda x: list(x) if isinstance(x, tuple) else x, w)))
            item.update(ok=bool(ok), got=repr(got)[:200])
    except BaseException as e:
        item.update(ok=False, got=(type(e).__name__ + ": " + str(e))[:200])
    out.append(item)
print("BURROW_RESULT " + json.dumps({{"tests": out}}))
'''


def js_harness(tests: list[list[str]]) -> str:
    return f'''let S = {{}};
try {{ S = require("./solution.js"); }} catch (e) {{
  console.log("BURROW_RESULT " + JSON.stringify({{import_error: String(e).slice(0, 300), tests: []}})); process.exit(0);
}}
Object.assign(globalThis, S);
const TESTS = {json.dumps(tests)};
const out = [];
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
for (const [code, want] of TESTS) {{
  const item = {{code, want}};
  try {{
    const got = (0, eval)(code);
    const w = (0, eval)("(" + want + ")");
    item.ok = same(got, w); item.got = String(JSON.stringify(got)).slice(0, 200);
  }} catch (e) {{ item.ok = false; item.got = String(e).slice(0, 200); }}
  out.push(item);
}}
console.log("BURROW_RESULT " + JSON.stringify({{tests: out}}));
'''


def js_solution(code: str, tests: list[list[str]]) -> str:
    """Plain Node can't load `export function`: make it CommonJS, and export the named functions if the reply forgot."""
    code = re.sub(r"^(\s*)export\s+(default\s+)?(?=(async\s+)?(function|const|let|var|class)\b)", r"\1", code, flags=re.M)
    code = re.sub(r"^\s*export\s*\{[^}]*\};?\s*$", "", code, flags=re.M)
    names = sorted({n for t in tests for n in re.findall(r"\b([A-Za-z_$][\w$]*)\(", t[0])})
    tail = "".join(f"\ntry {{ if (typeof {n} !== 'undefined' && !(module.exports && module.exports.{n})) "
                   f"module.exports.{n} = {n}; }} catch (e) {{}}" for n in names)
    return code + "\n" + tail + "\n"


async def run_code(folder: Path, command: str) -> tuple[str, bool]:
    """Run a command in the locked sandbox. (output, finished). Swapped out in tests."""
    from . import sandbox
    out: list[str] = []
    handle = sandbox.Run()
    try:
        res = await asyncio.wait_for(sandbox.run(folder.name, command, internet=False, on_output=out.append,
                                                 handle=handle), CODE_SECONDS)
    except asyncio.TimeoutError:
        await handle.stop()
        return sandbox.clean("".join(out)), False
    return sandbox.clean("".join(out)), not res.get("timed_out")


async def sandbox_ready() -> tuple[bool, str]:
    try:
        from . import sandbox
        st = await sandbox.status()
        return bool(st.get("ready")), st.get("note") or ""
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:200]


async def grade_code(reply: str, case: dict[str, Any]) -> dict[str, Any]:
    """{graded, passed, total, tests: [...], note}."""
    from . import sandbox
    tests = case["tests"]
    code = code_of(reply, case)
    if not code.strip():
        return {"graded": True, "passed": 0, "total": len(tests), "tests": [], "note": "no code block in the reply"}
    root = sandbox.CODE_DIR / FOLDER
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    (root / "nothing.txt").write_text("", encoding="utf-8")
    if case.get("lang") == "javascript":
        (root / "solution.js").write_text(js_solution(code, tests), encoding="utf-8")
        (root / "check.js").write_text(js_harness(tests), encoding="utf-8")
        command = "node check.js"
    else:
        (root / "solution.py").write_text(code, encoding="utf-8")
        (root / "check.py").write_text(py_harness(tests), encoding="utf-8")
        command = "python3 check.py"
    try:
        text, finished = await run_code(root, command)
    except Exception as e:  # noqa: BLE001 (sandbox not set up, low memory…)
        return {"graded": False, "passed": 0, "total": len(tests), "tests": [], "note": f"couldn't run: {str(e)[:200]}"}
    m = re.search(r"BURROW_RESULT (\{.*\})", text)
    if not m:
        why = "took longer than %d seconds" % CODE_SECONDS if not finished else "the code crashed"
        return {"graded": True, "passed": 0, "total": len(tests), "tests": [], "note": f"{why}: {text.strip()[-300:]}"}
    res = json.loads(m.group(1))
    if res.get("import_error"):
        return {"graded": True, "passed": 0, "total": len(tests), "tests": [], "note": res["import_error"]}
    items = res.get("tests") or []
    return {"graded": True, "passed": sum(1 for t in items if t.get("ok")), "total": len(tests), "tests": items, "note": ""}


def extra_checks(case: dict[str, Any], reply: str) -> dict[str, dict[str, Any]]:
    """Format checks the self-check rules don't have (JSON only, exact bullets, all capitals)."""
    out: dict[str, dict[str, Any]] = {}
    text = re.sub(r"<think>.*?</think>", "", reply or "", flags=re.S).strip()
    if case.get("json"):
        why = ""
        try:
            data = json.loads(text)
            if not (isinstance(data, list) and len(data) == 3 and all(isinstance(x, dict) and {"fruit", "color"} <= set(x) for x in data)):
                why = "JSON, but not 3 objects with fruit and color"
        except ValueError:
            why = "not plain JSON (extra text or a code fence)"
        out["json_only"] = {"ok": not why, "why": why}
    if case.get("bullets"):
        lines = [ln for ln in text.splitlines() if ln.strip()]
        bullets = [ln for ln in lines if re.match(r"^\s*[-*•]\s", ln)]
        ok = len(bullets) == case["bullets"] and len(lines) == len(bullets)
        out["exact_bullets"] = {"ok": ok, "why": "" if ok else f"{len(bullets)} bullets, {len(lines) - len(bullets)} other lines"}
    if case.get("upper"):
        letters = [ch for ch in text if ch.isalpha()]
        ok = bool(letters) and all(ch.isupper() for ch in letters)
        out["all_caps"] = {"ok": ok, "why": "" if ok else "has lowercase letters"}
    return out


# ---------------- asking one model ----------------

def params_for(model: dict[str, Any], case: dict[str, Any], think: bool) -> dict[str, Any]:
    from . import compare
    p = compare._params(model, False, int(case.get("max_tokens") or 600))
    if think:
        p["think"] = None
        p["max_tokens"] = int(p["max_tokens"]) + 3000  # room to think before the answer
        p.get("extra", {}).pop("chat_template_kwargs", None)
    if case.get("suite") in ("coding", "reasoning", "instructions"):
        p["temperature"] = 0.2  # fair and repeatable for questions with one right answer
    return p


async def ask(model: dict[str, Any], case: dict[str, Any], think: bool) -> dict[str, Any]:
    """One reply from the loaded model, with its timings."""
    from . import llm
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": case["say"]}]
    out: dict[str, Any] = {"reply": "", "thinking_chars": 0, "first_s": 0.0, "secs": 0.0, "tps": 0.0, "prompt_tps": 0.0,
                           "tokens": 0, "error": "", "finish": ""}
    parts: list[str] = []
    t0 = time.monotonic()

    async def read() -> None:
        async for ev in llm.manager.chat_stream(msgs, params_for(model, case, think)):
            kind = ev["type"]
            if kind in ("content", "reasoning") and not out["first_s"]:
                out["first_s"] = round(time.monotonic() - t0, 2)
            if kind == "content":
                parts.append(ev["text"])
            elif kind == "reasoning":
                out["thinking_chars"] += len(ev["text"])
            elif kind == "finish":
                out["finish"] = ev.get("reason") or ""
            elif kind == "timings":
                t = ev["timings"]
                out["tps"] = round(float(t.get("predicted_per_second") or 0), 1)
                out["prompt_tps"] = round(float(t.get("prompt_per_second") or 0), 1)
                out["tokens"] = int(t.get("predicted_n") or 0)
    try:
        await asyncio.wait_for(read(), REPLY_TIMEOUT)
    except asyncio.TimeoutError:
        out["error"] = f"no full reply after {REPLY_TIMEOUT // 60} minutes"
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:300]
    out["secs"] = round(time.monotonic() - t0, 2)
    out["reply"] = "".join(parts)
    if not out["tokens"] and out["reply"]:
        out["tokens"] = max(1, len(out["reply"]) // 4)  # rough: about 4 letters a token
    if not out["tps"] and out["tokens"] and out["secs"] > out["first_s"]:
        out["tps"] = round(out["tokens"] / max(0.1, out["secs"] - out["first_s"]), 1)
    return out


async def run_case(model: dict[str, Any], case: dict[str, Any], think: bool, can_grade: bool) -> dict[str, Any]:
    got = await ask(model, case, think)
    res: dict[str, Any] = {"id": case["id"], "suite": case["suite"], "title": case.get("title", case["id"]), **got}
    if case["suite"] == "coding":
        if got["error"] and not got["reply"]:
            res["grade"] = {"graded": True, "passed": 0, "total": len(case["tests"]), "tests": [], "note": got["error"]}
        elif can_grade:
            res["grade"] = await grade_code(got["reply"], case)
        else:
            res["grade"] = {"graded": False, "passed": 0, "total": len(case["tests"]), "tests": [],
                            "note": "not graded: the sandbox isn't set up (Code page → Set up)"}
        g = res["grade"]
        res["score"] = round(g["passed"] / g["total"], 3) if g["graded"] and g["total"] else None
        res["ok"] = bool(g["graded"] and g["passed"] == g["total"])
        return res
    turn = {"reply": got["reply"], "error": got["error"], "searches": [], "pictures": [], "cards": [], "story": False}
    checks = selfcheck.check(case.get("expect") or [], turn, case)
    checks.update(extra_checks(case, got["reply"]))
    passed = sum(1 for v in checks.values() if v["ok"])
    res.update(checks=checks, score=round(passed / len(checks), 3) if checks else None,
               ok=passed == len(checks))
    return res


async def run_everyday(case_id: str) -> dict[str, Any]:
    """One Check-chat-answers case through Burrow's real chat (search, tools, the whole pipeline)."""
    case = next(c for c in selfcheck.bank(True) if c["id"] == case_id)
    r = await selfcheck.run_case(case)
    first = r["turns"][0] if r["turns"] else {}
    secs = sum(t.get("secs", 0) for t in r["turns"])
    return {"id": f"everyday:{case_id}", "suite": "everyday", "title": case.get("good", case_id)[:80],
            "say": case["say"], "reply": first.get("reply", ""), "error": first.get("error", ""), "secs": round(secs, 1),
            "first_s": 0.0, "tps": 0.0, "prompt_tps": 0.0, "tokens": 0, "checks": r["checks"],
            "score": round(r["passed"] / r["total"], 3) if r["total"] else None, "ok": r["passed"] == r["total"]}


# ---------------- one model's numbers ----------------

def memory_now() -> dict[str, int]:
    from . import gpu, warm
    try:
        g = gpu.status(max_age=0)
    except Exception:  # noqa: BLE001
        g = {}
    r = warm.ram()
    return {"vram_used_mb": int(g.get("used_mb") or 0), "vram_total_mb": int(g.get("total_mb") or 0),
            "ram_used_mb": max(0, r["total_mb"] - r["available_mb"]), "ram_total_mb": r["total_mb"]}


def totals(entry: dict[str, Any]) -> dict[str, Any]:
    """The summary numbers for one model's column."""
    cases = entry.get("cases") or []
    raw = [c for c in cases if c["suite"] != "everyday" and not c.get("error")]
    def avg(key: str, rows: list[dict[str, Any]]) -> float:
        vals = [float(r[key]) for r in rows if r.get(key)]
        return round(sum(vals) / len(vals), 2) if vals else 0.0
    by_suite: dict[str, Any] = {}
    for s in SUITES:
        rows = [c for c in cases if c["suite"] == s and c.get("score") is not None]
        if rows:
            by_suite[s] = round(100 * sum(c["score"] for c in rows) / len(rows))
    coding = [c for c in cases if c["suite"] == "coding"]
    graded = [c for c in coding if (c.get("grade") or {}).get("graded")]
    scored = [c["score"] for c in cases if c.get("score") is not None]
    return {
        "score": round(100 * sum(scored) / len(scored)) if scored else None,
        "by_suite": by_suite,
        "tps": avg("tps", raw), "prompt_tps": avg("prompt_tps", raw), "first_s": avg("first_s", raw),
        "secs": round(sum(c.get("secs") or 0 for c in cases), 1),
        "tokens": sum(int(c.get("tokens") or 0) for c in raw),
        "code_tests": sum(c["grade"]["passed"] for c in graded), "code_tests_total": sum(c["grade"]["total"] for c in graded),
        "code_solved": sum(1 for c in graded if c.get("ok")), "code_graded": len(graded), "code_cases": len(coding),
        "errors": sum(1 for c in cases if c.get("error")),
        "cut_off": sum(1 for c in cases if c.get("finish") == "length"),
    }


def summary_md(run: dict[str, Any]) -> str:
    lines = [f"# Burrow model test, {time.strftime('%Y-%m-%d %H:%M', time.localtime(run['started_at']))}", "",
             f"Version {run['version']} · suites {', '.join(run['suites'])} · thinking {'on' if run['think'] else 'off'}"
             f" · context {run['ctx']}", ""]
    head = "| | " + " | ".join(m["name"] for m in run["models"]) + " |"
    lines += [head, "|" + "---|" * (len(run["models"]) + 1)]
    def row(label: str, fn: Any) -> None:
        lines.append(f"| {label} | " + " | ".join(fn(m) for m in run["models"]) + " |")
    t = lambda m: m.get("totals") or {}  # noqa: E731
    row("Score", lambda m: f"{t(m).get('score')}%" if t(m).get("score") is not None else m.get("skipped") or "-")
    for s in run["suites"]:
        row(SUITES[s][0], lambda m, s=s: f"{t(m).get('by_suite', {}).get(s, '-')}%")
    row("Code tests passed", lambda m: f"{t(m).get('code_tests', 0)}/{t(m).get('code_tests_total', 0)}")
    row("Writing speed (tokens/s)", lambda m: str(t(m).get("tps", "-")))
    row("Reading speed (tokens/s)", lambda m: str(t(m).get("prompt_tps", "-")))
    row("Time to first word (s)", lambda m: str(t(m).get("first_s", "-")))
    row("Load time (s)", lambda m: str(m.get("load_s", "-")))
    row("Graphics card memory (GB)", lambda m: f"{m.get('vram_used_mb', 0) / 1024:.1f}" if m.get("vram_used_mb") else "-")
    row("PC memory in use (GB)", lambda m: f"{m.get('ram_used_mb', 0) / 1024:.1f}" if m.get("ram_used_mb") else "-")
    row("Context", lambda m: str(m.get("ctx") or "-"))
    row("Total time (s)", lambda m: str(t(m).get("secs", "-")))
    lines += ["", "## Misses", ""]
    for m in run["models"]:
        for c in m.get("cases") or []:
            if c.get("ok"):
                continue
            if c["suite"] == "coding":
                g = c.get("grade") or {}
                why = g.get("note") or "; ".join(f"{x['code'].splitlines()[-1]} gave {x.get('got')} (want {x['want']})"
                                                for x in g.get("tests", []) if not x.get("ok"))[:300]
            else:
                why = "; ".join(f"{k}: {v['why']}" for k, v in (c.get("checks") or {}).items() if not v["ok"])[:300]
            lines.append(f"- {m['name']} · {c['id']}: {why or c.get('error') or 'missed'}")
    return "\n".join(lines) + "\n"


def _save(run: dict[str, Any]) -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(run, ensure_ascii=False)
    (RUNS_DIR / f"{run['name']}.json").write_text(text, encoding="utf-8")


def _finish_files(run: dict[str, Any]) -> None:
    _save(run)
    try:
        (config.LOG_DIR / f"modeltest-{run['name']}.json").write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
        (config.LOG_DIR / "modeltest-latest.md").write_text(run.get("summary", ""), encoding="utf-8")
    except OSError:
        pass
    old = sorted(RUNS_DIR.glob("*.json"))[:-KEEP_RUNS]
    for p in old:
        p.unlink(missing_ok=True)


# ---------------- the run ----------------

async def run(model_ids: list[str], suites: list[str], think: bool, ctx: int) -> None:
    global _live
    from . import llm
    from .vram import swapper
    started = time.time()
    name = time.strftime("%Y%m%d-%H%M%S", time.localtime(started))
    cases = [c for c in bank() if c["suite"] in suites]
    everyday = selfcheck.quick_ids() if "everyday" in suites else []
    per_model = len(cases) + len(everyday)
    st = llm.manager.status()
    before = {"model_id": st["model_id"], "ctx": st.get("ctx")} if st["state"] == "ready" else swapper.swapped_out
    # the model that's already loaded goes first: one swap fewer
    model_ids = sorted(model_ids, key=lambda i: 0 if i == st.get("model_id") and st["state"] == "ready" else 1)
    models = [db.get_model(i) for i in model_ids]
    run_: dict[str, Any] = {"name": name, "started_at": started, "finished_at": 0.0, "version": config.VERSION,
                            "suites": suites, "think": think, "ctx": ctx, "graded": False, "grade_note": "",
                            "models": [{"id": m["id"], "name": m["name"], "cases": []} for m in models if m],
                            "summary": ""}
    _live = run_
    state.update(running=True, started_at=started, finished_at=0.0, step="", model="", model_n=0,
                 models_total=len(run_["models"]), done=0, total=per_model * len(run_["models"]), current="",
                 error="", run=name)
    try:
        if "coding" in suites:
            state["step"] = "Checking the sandbox for the coding tests…"
            run_["graded"], run_["grade_note"] = await sandbox_ready()
        if everyday:
            selfcheck.clear_leftovers()
        for n, entry in enumerate(run_["models"], 1):
            model = db.get_model(entry["id"])
            state.update(model=entry["name"], model_n=n, current="")
            if not model:
                entry["skipped"] = "not installed any more"
                state["done"] += per_model
                continue
            now = llm.manager.status()
            t0 = time.monotonic()
            if now.get("model_id") != model["id"] or now["state"] != "ready" or int(now.get("ctx") or 0) != ctx:
                state["step"] = f"Loading {model['name']}…"
                try:
                    await swapper.load_chat(model["id"], ctx, None, False)
                except Exception as e:  # noqa: BLE001 - too big, engine error: skip this model, go on
                    entry["skipped"] = f"couldn't load: {str(e)[:240]}"
                    state["done"] += per_model
                    _save(run_)
                    continue
                entry["load_s"] = round(float(llm.manager.status().get("load_seconds") or (time.monotonic() - t0)), 1)
            else:
                entry["load_s"] = round(float(now.get("load_seconds") or 0), 1) or None
                entry["already_loaded"] = True
            s = llm.manager.status()
            entry.update(ctx=s.get("ctx"), gpu_layers=s.get("gpu_layers"), est_mb=s.get("est_mb"),
                         speed_up=s.get("speed_up") or "", fit_note=s.get("fit_note") or "", **memory_now())
            peak = entry["vram_used_mb"]
            for case in cases:
                state.update(step=f"{model['name']} is answering: {case.get('title', case['id'])}", current=case["id"])
                res = await run_case(model, case, think, run_["graded"])
                entry["cases"].append(res)
                peak = max(peak, memory_now()["vram_used_mb"])
                state["done"] += 1
                entry["totals"] = totals(entry)
                _save(run_)
            for cid in everyday:
                state.update(step=f"{model['name']} is answering everyday question {cid} in the real chat", current=cid)
                entry["cases"].append(await run_everyday(cid))
                state["done"] += 1
                entry["totals"] = totals(entry)
                _save(run_)
            entry["vram_peak_mb"] = peak
            entry["totals"] = totals(entry)
        state["step"] = "Putting your chat model back…"
    except asyncio.CancelledError:
        state["error"] = "Stopped."
        raise
    except Exception as e:  # noqa: BLE001
        state["error"] = str(e)[:300]
    finally:
        for entry in run_["models"]:
            entry["totals"] = totals(entry)
        run_["finished_at"] = time.time()
        run_["stopped"] = bool(state["error"])
        run_["summary"] = summary_md(run_)
        _finish_files(run_)
        _live = None
        await put_back(before, ctx)
        state.update(running=False, finished_at=time.time(), step="", current="")


async def put_back(before: dict[str, Any] | None, ctx: int) -> None:
    """Load the chat model you had before the test, if the test swapped it out."""
    from . import llm
    from .vram import swapper
    if not before or not before.get("model_id") or not db.get_model(before["model_id"]):
        return
    s = llm.manager.status()
    if s.get("model_id") == before["model_id"] and s["state"] == "ready" and s.get("ctx") == before.get("ctx"):
        return
    try:
        await swapper.load_chat(before["model_id"], int(before.get("ctx") or ctx), None, False)
    except Exception:  # noqa: BLE001 - the model menu still works
        pass


# ---------------- API ----------------

class StartIn(BaseModel):
    models: list[str] = Field(..., min_length=1, max_length=8)
    suites: list[str] = Field(default_factory=lambda: list(DEFAULT_SUITES), max_length=10)
    think: bool = False
    ctx: int = Field(8192, ge=2048, le=131072)


def list_runs() -> list[dict[str, Any]]:
    out = []
    for p in sorted(RUNS_DIR.glob("*.json"), reverse=True) if RUNS_DIR.is_dir() else []:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"name": r["name"], "started_at": r["started_at"], "models": [m["name"] for m in r["models"]],
                    "suites": r["suites"], "stopped": r.get("stopped", False), "finished": bool(r.get("finished_at"))})
    return out


def _safe_name(name: str) -> str:
    if not re.fullmatch(r"\d{8}-\d{6}", name):
        raise HTTPException(404, "No such test run.")
    return name


@router.get("/api/modeltest")
def get_state() -> dict[str, Any]:
    return {**state, "suites": [{"id": k, "title": v[0], "about": v[1], "count": suite_counts().get(k, 0),
                                 "default": k in DEFAULT_SUITES} for k, v in SUITES.items()],
            "live": _live, "folder": str(config.LOG_DIR)}


@router.get("/api/modeltest/runs")
def get_runs() -> dict[str, Any]:
    return {"runs": list_runs()}


@router.get("/api/modeltest/runs/{name}")
def get_run(name: str) -> dict[str, Any]:
    if _live and _live["name"] == name:
        return _live
    p = RUNS_DIR / f"{_safe_name(name)}.json"
    if not p.is_file():
        raise HTTPException(404, "No such test run.")
    return json.loads(p.read_text(encoding="utf-8"))


@router.delete("/api/modeltest/runs/{name}")
def delete_run(name: str) -> dict[str, Any]:
    if _live and _live["name"] == name:
        raise HTTPException(409, "That test is still running.")
    (RUNS_DIR / f"{_safe_name(name)}.json").unlink(missing_ok=True)
    return {"runs": list_runs()}


@router.get("/api/modeltest/bank")
def get_bank() -> dict[str, Any]:
    """The prompts (without the hidden tests), for the page to show what each one asks."""
    return {"cases": [{"id": c["id"], "suite": c["suite"], "title": c.get("title", c["id"]), "say": c["say"],
                       "level": c.get("level", ""), "tests": len(c.get("tests") or [])} for c in bank()]}


@router.post("/api/modeltest/start")
async def start(body: StartIn) -> dict[str, Any]:
    global _task
    from . import busy
    if state["running"]:
        raise HTTPException(409, "A model test is already running.")
    if selfcheck.state.get("running"):
        raise HTTPException(409, "Check chat answers is running. Wait for it to finish, or stop it first.")
    from . import projectcheck
    if projectcheck.state.get("running"):
        raise HTTPException(409, "Check project chats is running. Wait for it to finish, or stop it first.")
    suites = [s for s in dict.fromkeys(body.suites) if s in SUITES]
    if not suites:
        raise HTTPException(400, "Pick at least one kind of test.")
    ids = list(dict.fromkeys(body.models))
    for mid in ids:
        m = db.get_model(mid)
        if not m or m["kind"] != "llm":
            raise HTTPException(404, "One of those models isn't installed.")
    busy.check(what="start a model test", with_downloads=False)
    _task = asyncio.create_task(run(ids, suites, body.think, body.ctx))
    await asyncio.sleep(0)
    return get_state()


@router.post("/api/modeltest/stop")
async def stop() -> dict[str, Any]:
    if _task and not _task.done():
        _task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(_task), 15)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
            pass
    return get_state()
