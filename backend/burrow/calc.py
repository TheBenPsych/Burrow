"""Run code for answers (v0.28.0), like Claude's analysis tool.

When a message asks for something that is easier to work out than to guess (sums, percentages, dates, statistics,
or anything about an attached spreadsheet or CSV), the chat model may write a short Python program. Burrow runs it in
the same locked sandbox the Code page uses (a throwaway container: offline, no graphics card, capped memory and time,
sees only its own scratch folder), and the model then answers from the real output.

It only happens when the sandbox is set up (Code page → Set up), and never in stories or role-play."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from collections.abc import AsyncIterator
from typing import Any

from . import attachments, sandbox

FOLDER = "_answers"
MAX_RUNS = 3
RUN_SECONDS = 90
MAX_OUTPUT = 6000

CALC_RE = re.compile(
    r"\b(calculat\w*|comput\w*|how (many|much|long|far|old)|average|mean|median|percent\w*|%|sum|total|"
    r"statistic\w*|probabilit\w*|odds|convert|conversion|days (between|until|since)|weeks (between|until)|"
    r"interest|compound|budget|split the bill|per (day|week|month|hour)|ratio|simulate|simulation|"
    r"analy[sz]e (this|the|my) (data|file|spreadsheet|csv|numbers)|spreadsheet|csv|column|rows?|chart|"
    r"square root|factorial|prime|solve|equation|\d+\s*[-+*/^x×÷]\s*\d+)", re.I)
DATA_EXT = {"csv", "tsv", "json", "jsonl", "xlsx", "txt", "xml"}

TOOL = {"type": "function", "function": {
    "name": "run_python",
    "description": "Run a short Python 3 program and get what it prints. Use it for maths, dates, statistics and "
                   "reading the attached data files (they are in the current folder by their names; .xlsx files are "
                   "already turned into CSV text with '## Sheet:' lines). Python's standard library and numpy are "
                   "available. No internet. Always print() the results you need.",
    "parameters": {"type": "object", "properties": {"code": {"type": "string", "description": "The Python program"}},
                   "required": ["code"]}}}

RULES = ("You can run Python code before you answer. If the user's message needs exact numbers (maths, dates, "
         "statistics, counting, or reading an attached data file), call run_python with a short program that prints the "
         "answer. If it doesn't need that, reply with just the word SKIP and call nothing. Keep programs short.")

RULES += (" If the user wants a chart or graph, also print the exact labels and numbers the chart needs (keep it to "
          "at most 40 points: group or sum when there are more).")

# v0.42.0: charts in chat. The reply draws one with a ```chart block (drawn by Burrow, no code needed).
CHART_RE = re.compile(r"\b(charts?|graphs?|plot(ted|ting)?|visuali[sz]\w*|diagram of (the )?(numbers|data)|"
                      r"bar chart|pie chart|line chart|trend|over time|compare (the )?(numbers|columns|months|years))\b", re.I)
CHART_RULES = (
    "CHARTS: you can show a real chart in your reply. Write a fenced code block with the language chart and JSON "
    "inside, like this:\n```chart\n{\"type\": \"bar\", \"title\": \"Sales by month\", \"x\": \"Month\", "
    "\"y\": \"Sales ($)\", \"labels\": [\"Jan\", \"Feb\", \"Mar\"], \"series\": [{\"name\": \"2025\", "
    "\"values\": [120, 95, 140]}]}\n```\n"
    "type is bar, line, pie or scatter (for scatter, each value is an [x, y] pair and labels are not needed). Use "
    "line for things over time, bar to compare groups, pie only for parts of one whole (one series). Up to 8 series "
    "and 40 labels. Use only real numbers from the data or the code output, never made-up ones. Put the chart where "
    "it helps, then say in a sentence or two what it shows.")


def wants_chart(text: str, files: list[dict[str, Any]]) -> bool:
    """A chart when asked for one, or when a data file is attached and the message is about the data."""
    return bool(CHART_RE.search(text or "")) or (bool(files) and bool(CALC_RE.search(text or "")))


_ready: tuple[float, bool] = (0.0, False)


async def sandbox_ready() -> bool:
    global _ready
    if time.monotonic() - _ready[0] < 60:
        return _ready[1]
    try:
        ok = bool((await sandbox.status()).get("ready"))
    except Exception:  # noqa: BLE001
        ok = False
    _ready = (time.monotonic(), ok)
    return ok


def data_files(cid: str, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in history[-12:]:
        for a in attachments.of(m):
            if a.get("kind") == "file" and attachments.ext_of(a.get("name", "")) in DATA_EXT:
                out.append(a)
    return out


def wanted(text: str, files: list[dict[str, Any]]) -> bool:
    return bool(files) or bool(CALC_RE.search(text or ""))


def _safe_name(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(". ") or "data.txt"
    if n.lower().endswith(".xlsx"):
        n = n[:-5] + ".csv"
    return n[:80]


def prepare(cid: str, files: list[dict[str, Any]], code: str) -> None:
    root = sandbox.CODE_DIR / FOLDER
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    for a in files:
        (root / _safe_name(a["name"])).write_text(attachments.text_of(cid, a["id"]), encoding="utf-8")
    (root / "answer.py").write_text(code, encoding="utf-8")


CALC_MEM_MB = 1024  # v0.91.3 a quick sum or a short script; the coding sandbox's 7-8 GB cap refused when RAM was tight


async def run_code(cid: str, files: list[dict[str, Any]], code: str) -> tuple[str, float, bool]:
    """(output, seconds, ok)."""
    await asyncio.to_thread(prepare, cid, files, code)
    out: list[str] = []
    handle = sandbox.Run()

    def grab(chunk: str) -> None:
        if sum(len(x) for x in out) < MAX_OUTPUT * 2:
            out.append(chunk)

    try:
        res = await asyncio.wait_for(sandbox.run(FOLDER, "python3 answer.py", internet=False, on_output=grab,
                                                 handle=handle, mem_mb=CALC_MEM_MB), RUN_SECONDS)
    except asyncio.TimeoutError:
        await handle.stop()
        return sandbox.clean("".join(out))[-MAX_OUTPUT:] + f"\n[stopped: took longer than {RUN_SECONDS} seconds]", RUN_SECONDS, False
    text = sandbox.clean("".join(out)).strip()
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT // 2] + "\n…\n" + text[-MAX_OUTPUT // 2:]
    ok = res.get("exit") == 0
    if res.get("oom"):
        text += "\n[stopped: ran out of memory]"
    return text or "(it printed nothing)", float(res.get("seconds") or 0), ok


async def work_out(cid: str, question: str, history: list[dict[str, Any]], files: list[dict[str, Any]],
                   complete_tools: Any) -> AsyncIterator[tuple[str, str, str, str]]:
    """Let the model run code, then hand back what ran. Yields ("step", id, text, state) and finally
    ("found", "", block for the system prompt, "")."""
    msgs: list[dict[str, Any]] = [{"role": "system", "content": RULES}]
    msgs += [{"role": m["role"], "content": m["content"]} for m in history[-6:]
             if m["role"] in ("user", "assistant") and isinstance(m.get("content"), str)]
    if files:
        msgs.append({"role": "system", "content": "Attached data files in the current folder: "
                     + ", ".join(_safe_name(a["name"]) for a in files)})
    if not msgs[-1:] or msgs[-1]["role"] != "user" or msgs[-1]["content"] != question:
        msgs.append({"role": "user", "content": question})
    ran: list[str] = []
    for n in range(MAX_RUNS):
        try:
            reply = await complete_tools(msgs, [TOOL], {"think": False, "max_tokens": 900, "temperature": 0.2})
        except Exception as e:  # noqa: BLE001 - the chat reply still goes ahead
            if n == 0 and ("no_tools" in str(getattr(e, "code", "")) or "tool" in str(e).lower()):
                yield ("step", "calc", "This chat model can't run code, so it answers without it.", "error")
            break
        calls = [c for c in reply.get("tool_calls") or [] if c.get("name") == "run_python"]
        if not calls:
            break
        call = calls[0]
        try:
            code = str(json.loads(call.get("arguments") or "{}").get("code") or "")
        except json.JSONDecodeError:
            code = ""
        msgs.append({"role": "assistant", "content": reply.get("content") or "",
                     "tool_calls": [{"id": call["id"], "type": "function",
                                     "function": {"name": "run_python", "arguments": call.get("arguments") or "{}"}}]})
        if not code.strip():
            msgs.append({"role": "tool", "tool_call_id": call["id"], "content": "No code was given."})
            continue
        sid = f"calc{n}"
        yield ("step", sid, "Running code to work it out", "active")
        try:
            out, secs, ok = await run_code(cid, files, code)
        except sandbox.SandboxError as e:
            # v0.91.3 (Ben's chat check: "How many r's in strawberry" showed a red memory error, though the answer
            # was right): a sum that can't run is worked out without code, not shown as a failure
            if getattr(e, "code", "") == "low_ram":
                yield ("step", sid, "Worked it out without running code (not enough free memory right now)", "done")
            else:
                yield ("step", sid, f"Couldn't run code ({e})", "error")
            break
        yield ("step", sid, f"Ran code ({secs:.1f} s)" if ok else "The code hit an error", "done" if ok else "error")
        msgs.append({"role": "tool", "tool_call_id": call["id"], "content": out})
        ran.append(f"```python\n{code.strip()}\n```\nOutput:\n```\n{out}\n```")
        if ok:
            break
    if ran:
        yield ("found", "", "CODE YOU RAN FOR THIS MESSAGE in Burrow's sandbox, with its real output. Answer from this "
                            "output (trust it over guessing), give the key numbers, and say briefly that you worked "
                            "it out with code:\n\n" + "\n\n".join(ran), "")

