"""v0.84.0 Test models: the bank, the code grader (with reference answers, run here with plain Python/Node instead of
the sandbox), the format checks, and a short run over two models with the fake engine."""

import asyncio
import json
import re
import shutil
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf

REFERENCE = {
    "code-palindrome": "def is_palindrome(s):\n    t = [c.lower() for c in s if c.isalnum()]\n    return t == t[::-1]\n",
    "code-roman": "def to_roman(n):\n    out = ''\n    for v, s in [(1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),(50,'L'),(40,'XL'),(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')]:\n        while n >= v:\n            out += s; n -= v\n    return out\n",
    "code-brackets": "def is_balanced(s):\n    st = []\n    pairs = {')':'(', ']':'[', '}':'{'}\n    for c in s:\n        if c in '([{': st.append(c)\n        elif c in pairs:\n            if not st or st.pop() != pairs[c]: return False\n    return not st\n",
    "code-versions": "def compare_versions(a, b):\n    x = [int(p) for p in a.split('.')]; y = [int(p) for p in b.split('.')]\n    n = max(len(x), len(y)); x += [0]*(n-len(x)); y += [0]*(n-len(y))\n    return (x > y) - (x < y)\n",
    "code-intervals": "def merge(intervals):\n    out = []\n    for s, e in sorted(intervals):\n        if out and s <= out[-1][1]: out[-1][1] = max(out[-1][1], e)\n        else: out.append([s, e])\n    return out\n",
    "code-topwords": "import re\nfrom collections import Counter\ndef top_words(text, k):\n    c = Counter(re.findall(r\"[a-z']+\", text.lower()))\n    return sorted(c.items(), key=lambda x: (-x[1], x[0]))[:k]\n",
    "code-duration": "import re\ndef parse_duration(text):\n    m = re.fullmatch(r'\\s*(?:(\\d+)d)?\\s*(?:(\\d+)h)?\\s*(?:(\\d+)m)?\\s*(?:(\\d+)s)?\\s*', text)\n    if not text.strip() or not m or not any(m.groups()): raise ValueError(text)\n    d, h, mi, s = (int(g or 0) for g in m.groups())\n    return d*86400 + h*3600 + mi*60 + s\n",
    "code-csv": "def parse_csv_line(line):\n    out, cur, q, i = [], '', False, 0\n    while i < len(line):\n        c = line[i]\n        if q:\n            if c == '\"' and i + 1 < len(line) and line[i+1] == '\"': cur += '\"'; i += 1\n            elif c == '\"': q = False\n            else: cur += c\n        elif c == '\"': q = True\n        elif c == ',': out.append(cur); cur = ''\n        else: cur += c\n        i += 1\n    out.append(cur)\n    return out\n",
    "code-lru": "from collections import OrderedDict\nclass LRUCache:\n    def __init__(self, capacity):\n        self.c = capacity; self.d = OrderedDict()\n    def get(self, key):\n        if key not in self.d: return -1\n        self.d.move_to_end(key); return self.d[key]\n    def put(self, key, value):\n        if key in self.d: self.d.move_to_end(key)\n        self.d[key] = value\n        if len(self.d) > self.c: self.d.popitem(last=False)\n",
    "code-spiral": "def spiral(m):\n    out = []\n    m = [list(r) for r in m]\n    while m:\n        out += m.pop(0)\n        m = [list(r) for r in zip(*m)][::-1]\n    return out\n",
    "code-bugfix": "def binary_search(arr, target):\n    lo, hi = 0, len(arr) - 1\n    while lo <= hi:\n        mid = (lo + hi) // 2\n        if arr[mid] == target: return mid\n        if arr[mid] < target: lo = mid + 1\n        else: hi = mid - 1\n    return -1\n",
    "code-paths": "import heapq\ndef shortest_path(graph, start, end):\n    q = [(0, start, [start])]; seen = set()\n    while q:\n        c, n, p = heapq.heappop(q)\n        if n == end: return (c, p)\n        if n in seen: continue\n        seen.add(n)\n        for m, w in graph.get(n, {}).items():\n            if m not in seen: heapq.heappush(q, (c + w, m, p + [m]))\n    return (None, [])\n",
    "code-calc": "import re\ndef calculate(expr):\n    toks = re.findall(r'\\d+\\.?\\d*|[-+*/()]', expr); i = 0\n    def peek():\n        return toks[i] if i < len(toks) else None\n    def take():\n        nonlocal i; i += 1; return toks[i-1]\n    def atom():\n        t = take()\n        if t == '-': return -atom()\n        if t == '(':\n            v = add(); take(); return v\n        return float(t)\n    def mul():\n        v = atom()\n        while peek() in ('*', '/'):\n            v = v * atom() if take() == '*' else v / atom()\n        return v\n    def add():\n        v = mul()\n        while peek() in ('+', '-'):\n            v = v + mul() if take() == '+' else v - mul()\n        return v\n    return add()\n",
    "code-js-snake": "export function camelToSnake(s) {\n  return s.replace(/([a-z0-9])([A-Z])/g, '$1_$2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1_$2').toLowerCase();\n}\n",
    "code-js-group": "function groupBy(items, keyFn) {\n  const out = {};\n  for (const x of items) { const k = keyFn(x); (out[k] = out[k] || []).push(x); }\n  return out;\n}\n",
}


async def local_run(folder, command):
    """The grader's run step without the sandbox: plain Python / Node in the folder (test only)."""
    exe = [sys.executable, "check.py"] if command.startswith("python3") else ["node", "check.js"]
    p = await asyncio.to_thread(subprocess.run, exe, cwd=folder, capture_output=True, text=True, timeout=30)
    return p.stdout + p.stderr, True


def test_bank_is_well_formed():
    from burrow import modeltest, selfcheck
    cases = modeltest.bank()
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    assert {c["suite"] for c in cases} == set(modeltest.SUITES) - {"everyday"}
    for c in cases:
        assert c["say"].strip() and c.get("title"), c["id"]
        for r in c.get("expect") or []:
            assert r in selfcheck.RULES, (c["id"], r)
        for rx in [*(c.get("mention") or []), *(c.get("avoid") or []), *([c["answer"]] if c.get("answer") else [])]:
            re.compile(rx)
        if c["suite"] == "coding":
            assert c["lang"] in ("python", "javascript") and len(c["tests"]) >= 3, c["id"]
            assert c["id"] in REFERENCE, f"add a reference answer for {c['id']}"


@pytest.mark.parametrize("case_id", sorted(REFERENCE))
def test_reference_answers_pass_and_wrong_ones_fail(case_id, monkeypatch):
    from burrow import modeltest
    case = next(c for c in modeltest.bank() if c["id"] == case_id)
    if case["lang"] == "javascript" and not shutil.which("node"):
        pytest.skip("no node here")
    monkeypatch.setattr(modeltest, "run_code", local_run)
    fence = "python" if case["lang"] == "python" else "javascript"
    reply = f"Here you go:\n```{fence}\n{REFERENCE[case_id]}```\nThat's it."
    g = asyncio.run(modeltest.grade_code(reply, case))
    assert g["graded"] and g["passed"] == g["total"], g
    bad = "def nothing():\n    pass\n" if fence == "python" else "function nothing() {}\n"
    g = asyncio.run(modeltest.grade_code(f"```{fence}\n{bad}```", case))
    assert g["graded"] and g["passed"] == 0, g


def test_grader_handles_messy_replies(monkeypatch):
    from burrow import modeltest
    monkeypatch.setattr(modeltest, "run_code", local_run)
    case = next(c for c in modeltest.bank() if c["id"] == "code-roman")
    assert asyncio.run(modeltest.grade_code("I can't write code.", case))["note"] == "no code block in the reply"
    # picks the block that defines the function, not the example usage
    reply = ("```python\nprint(to_roman(4))\n```\nand the function:\n```python\n" + REFERENCE["code-roman"] + "```\n"
             "```bash\npython roman.py\n```")
    assert modeltest.code_of(reply, case).startswith("def to_roman")
    # input() at the top doesn't hang: it fails fast and counts as 0
    g = asyncio.run(modeltest.grade_code("```python\nx = input()\n" + REFERENCE["code-roman"] + "```", case))
    assert g["passed"] == 0 and "EOFError" in g["note"]
    # a syntax error is a clean fail
    g = asyncio.run(modeltest.grade_code("```python\ndef to_roman(n)\n    return 'I'\n```", case))
    assert g["passed"] == 0 and "SyntaxError" in g["note"]
    # one test wrong shows what it gave
    g = asyncio.run(modeltest.grade_code("```python\ndef to_roman(n):\n    return 'I' * n\n```", case))
    assert g["passed"] == 1 and any(t["got"] == "'IIII'" for t in g["tests"])


def test_format_checks():
    from burrow import modeltest
    j = {"json": True}
    assert modeltest.extra_checks(j, '[{"fruit":"a","color":"b"},{"fruit":"c","color":"d"},{"fruit":"e","color":"f"}]')["json_only"]["ok"]
    assert not modeltest.extra_checks(j, 'Sure!\n```json\n[]\n```')["json_only"]["ok"]
    b = {"bullets": 3}
    assert modeltest.extra_checks(b, "- a\n- b\n- c")["exact_bullets"]["ok"]
    assert not modeltest.extra_checks(b, "Here are tips:\n- a\n- b\n- c")["exact_bullets"]["ok"]
    u = {"upper": True}
    assert modeltest.extra_checks(u, "HAVE A NICE DAY!")["all_caps"]["ok"]
    assert not modeltest.extra_checks(u, "Have a nice day!")["all_caps"]["ok"]


def test_totals_and_summary():
    from burrow import modeltest
    entry = {"name": "M", "cases": [
        {"id": "a", "suite": "coding", "score": 1.0, "ok": True, "tps": 40, "first_s": 0.5, "secs": 3, "tokens": 100,
         "grade": {"graded": True, "passed": 5, "total": 5, "tests": []}},
        {"id": "b", "suite": "coding", "score": 0.5, "ok": False, "tps": 20, "first_s": 1.5, "secs": 5, "tokens": 50,
         "grade": {"graded": True, "passed": 2, "total": 4, "tests": [{"code": "f(1)", "want": "2", "got": "3", "ok": False}]}},
        {"id": "c", "suite": "writing", "score": 0.0, "ok": False, "tps": 30, "first_s": 1.0, "secs": 2, "tokens": 10,
         "checks": {"short": {"ok": False, "why": "300 words"}}},
    ]}
    t = modeltest.totals(entry)
    assert t["score"] == 50 and t["by_suite"] == {"coding": 75, "writing": 0}
    assert t["code_tests"] == 7 and t["code_tests_total"] == 9 and t["code_solved"] == 1
    assert t["tps"] == 30 and t["first_s"] == 1.0
    entry["totals"] = t
    run = {"started_at": 0, "version": "x", "suites": ["coding", "writing"], "think": False, "ctx": 8192,
           "models": [entry, {"name": "Big", "skipped": "couldn't load: too big", "cases": []}]}
    md = modeltest.summary_md(run)
    assert "| Score | 50% | couldn't load: too big |" in md
    assert "f(1) gave 3 (want 2)" in md and "short: 300 words" in md


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__TesterA-GGUF" / "testera-Q4_K_M.gguf")
    write_gguf(config.LLM_DIR / "someone__TesterB-GGUF" / "testerb-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        ms = [m for m in c.get("/api/models").json() if m["repo"] in ("someone/TesterA-GGUF", "someone/TesterB-GGUF")]
        assert len(ms) == 2
        assert c.post(f"/api/models/{ms[0]['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
        yield c, ms
        c.post("/api/models/unload")
    from burrow import db
    for name in ("someone__TesterA-GGUF", "someone__TesterB-GGUF"):
        shutil.rmtree(config.LLM_DIR / name, ignore_errors=True)
    for m in ms:
        db.delete_model(m["id"])


def test_a_run_over_two_models(client, monkeypatch):
    from burrow import config, llm, modeltest
    c, ms = client
    cases = [next(x for x in modeltest.bank() if x["id"] == "code-roman"),
             next(x for x in modeltest.bank() if x["id"] == "follow-words")]
    monkeypatch.setattr(modeltest, "bank", lambda: cases)
    monkeypatch.setattr(modeltest, "run_code", local_run)

    async def ready():
        return True, ""
    monkeypatch.setattr(modeltest, "sandbox_ready", ready)
    st = c.get("/api/modeltest").json()
    assert {s["id"] for s in st["suites"]} == set(modeltest.SUITES)
    assert c.post("/api/modeltest/start", json={"models": [], "suites": ["coding"]}).status_code == 422
    assert c.post("/api/modeltest/start", json={"models": [ms[0]["id"]], "suites": ["nope"]}).status_code == 400
    r = c.post("/api/modeltest/start", json={"models": [ms[1]["id"], ms[0]["id"]], "suites": ["coding", "instructions"],
                                             "ctx": 4096})
    assert r.status_code == 200, r.text
    assert c.post("/api/selfcheck/start", json={}).status_code == 409  # one test at a time
    for _ in range(400):
        st = c.get("/api/modeltest").json()
        if not st["running"]:
            break
        asyncio.run(asyncio.sleep(0.05))
    assert not st["running"] and not st["error"], st
    assert st["done"] == 4
    run = c.get(f"/api/modeltest/runs/{st['run']}").json()
    # the loaded model went first (one swap fewer), then the other was loaded
    assert [m["id"] for m in run["models"]] == [ms[0]["id"], ms[1]["id"]]
    a, b = run["models"]
    assert a.get("already_loaded") and b["load_s"] is not None and b["ctx"] == 4096
    for m in run["models"]:
        assert [x["id"] for x in m["cases"]] == ["code-roman", "follow-words"]
        code = m["cases"][0]
        assert code["grade"]["graded"] and code["grade"]["passed"] == 0  # the fake engine can't code
        assert m["cases"][1]["reply"] and m["cases"][1]["checks"]["no_error"]["ok"]
        assert m["totals"]["code_tests_total"] == len(cases[0]["tests"]) and m["totals"]["tps"] >= 0
    # your model is back
    assert llm.manager.status()["model_id"] == ms[0]["id"]
    assert (config.LOG_DIR / "modeltest-latest.md").read_text(encoding="utf-8").startswith("# Burrow model test")
    runs = c.get("/api/modeltest/runs").json()["runs"]
    assert runs[0]["name"] == st["run"]
    assert c.get("/api/modeltest/runs/../../x").status_code == 404
    assert c.delete(f"/api/modeltest/runs/{st['run']}").status_code == 200
    assert c.get(f"/api/modeltest/runs/{st['run']}").status_code == 404
    bank = c.get("/api/modeltest/bank").json()["cases"]
    assert "tests" in bank[0] and not isinstance(bank[0]["tests"], list)  # hidden tests stay hidden


def test_too_big_model_is_skipped_not_forced(client, monkeypatch):
    from burrow import llm, modeltest
    from burrow.vram import swapper
    c, ms = client
    monkeypatch.setattr(modeltest, "bank", lambda: [next(x for x in json.loads(modeltest.BANK_PATH.read_text())["cases"]
                                                         if x["id"] == "follow-upper")])
    real = swapper.load_chat
    forced = []

    async def load_chat(mid, ctx, layers, force):
        forced.append(force)
        if mid == ms[1]["id"]:
            raise llm.LoadError("This model is too big for your graphics card.", code="too_big")
        return await real(mid, ctx, layers, force)
    monkeypatch.setattr(swapper, "load_chat", load_chat)
    assert c.post("/api/modeltest/start", json={"models": [ms[1]["id"]], "suites": ["instructions"], "ctx": 4096}).status_code == 200
    for _ in range(400):
        st = c.get("/api/modeltest").json()
        if not st["running"]:
            break
        asyncio.run(asyncio.sleep(0.05))
    run = c.get(f"/api/modeltest/runs/{st['run']}").json()
    assert run["models"][0]["skipped"].startswith("couldn't load: This model is too big")
    assert forced and not any(forced)
