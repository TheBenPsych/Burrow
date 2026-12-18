"""v0.92.0 Tool calls that never break (batch 18, idea 6).

Small local models sometimes write a tool call with a slip: a missing closing bracket, a trailing comma, 'single
quotes', True instead of true, a number written as "3", a tool name in the wrong case or with a "functions." in
front. Before, such a call either failed ("Failed to parse tool call arguments") or ran with no arguments at all.

Every tool reply now goes through fix_calls() before anything runs:
- the tool name is matched to a real tool (case, prefixes, a close spelling),
- the arguments are repaired into valid JSON when they can be, and
- they're checked against the tool's own parameter list: values are turned into the right type where that's safe
  ("3" -> 3, "yes" -> true, one item -> a list of one), and anything still missing is listed in "problems".

A call with problems isn't run with made-up values: the caller hands the problem back to the model as the tool's
result (retry_note), so it can call again properly. No extra model call happens unless the model got it wrong.
The chat engine itself already keeps the tool-call wrapper valid (lazy grammar with --jinja); this covers the
arguments inside it, which is where Burrow's checks saw the slips.
"""

from __future__ import annotations

import difflib
import json
import re
from typing import Any

_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*|\s*```\s*$")
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_PY_WORDS = re.compile(r"(?<![\"\w])(True|False|None)(?![\"\w])")
_PREFIX = re.compile(r"^(functions?|tools?|tool_call)[.:/]", re.I)


def _close(text: str) -> str:
    """Close strings, brackets and braces a cut-off call left open, in the right order."""
    stack: list[str] = []
    in_str = False
    esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack and stack[-1] == ch:
            stack.pop()
    out = text + ('"' if in_str else "")
    out = re.sub(r",\s*$", "", out.rstrip())
    out = re.sub(r":\s*$", ": null", out)
    return out + "".join(reversed(stack))


def _single_to_double(text: str) -> str:
    """{'a': 'b'} -> {"a": "b"}, only when there are no double quotes at all (so apostrophes in text stay safe)."""
    if '"' in text or "'" not in text:
        return text
    return re.sub(r"'", '"', text)


def parse_args(text: Any) -> dict[str, Any] | None:
    """The arguments of a call as a dict, repaired if needed. None when they can't be read at all."""
    if isinstance(text, dict):
        return text
    raw = str(text or "").strip()
    if not raw:
        return {}
    tries = [raw]
    t = _FENCE.sub("", raw).strip()
    start = t.find("{")
    if start > 0:
        t = t[start:]
    t = _TRAILING_COMMA.sub(r"\1", t)
    tries.append(t)
    t2 = _PY_WORDS.sub(lambda m: {"True": "true", "False": "false", "None": "null"}[m.group(1)], t)
    tries.append(t2)
    tries.append(_TRAILING_COMMA.sub(r"\1", _close(t2)))
    tries.append(_TRAILING_COMMA.sub(r"\1", _close(_single_to_double(t2))))
    for cand in tries:
        try:
            got = json.loads(cand)
        except ValueError:
            continue
        if isinstance(got, dict):
            return got
        if isinstance(got, str):  # a call whose arguments were JSON inside a string
            inner = parse_args(got) if got.strip().startswith("{") else None
            if inner is not None:
                return inner
    return None


def fix_name(name: str, known: list[str]) -> str:
    """The real tool a slightly wrong name means, or the name as it was when nothing is close."""
    n = _PREFIX.sub("", (name or "").strip()).strip()
    if n in known:
        return n
    low = {k.lower(): k for k in known}
    key = n.lower().replace("-", "_").replace(" ", "_")
    if key in low:
        return low[key]
    close = difflib.get_close_matches(key, list(low), n=1, cutoff=0.82)
    return low[close[0]] if close else n


def _coerce(value: Any, spec: dict[str, Any]) -> tuple[Any, bool]:
    """(value in the type the spec wants, ok)."""
    want = spec.get("type") if isinstance(spec, dict) else None
    if isinstance(want, list):
        want = next((w for w in want if w != "null"), None)
    if want is None or value is None:
        return value, True
    if want == "string":
        if isinstance(value, str):
            return value, True
        if isinstance(value, (int, float, bool)):
            return str(value).lower() if isinstance(value, bool) else str(value), True
        if isinstance(value, list) and all(isinstance(v, (str, int, float)) for v in value):
            return ", ".join(str(v) for v in value), True
        return json.dumps(value, ensure_ascii=False), True
    if want in ("integer", "number"):
        if isinstance(value, bool):
            return value, False
        if isinstance(value, (int, float)):
            return (int(value) if want == "integer" and float(value).is_integer() else value), True
        if isinstance(value, str):
            m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[a-zA-Z%]*\s*", value)
            if m:
                num = float(m.group(1))
                return (int(num) if want == "integer" and num.is_integer() else num), True
        return value, False
    if want == "boolean":
        if isinstance(value, bool):
            return value, True
        if isinstance(value, (int, float)):
            return bool(value), True
        if isinstance(value, str) and value.strip().lower() in ("true", "yes", "on", "1", "false", "no", "off", "0"):
            return value.strip().lower() in ("true", "yes", "on", "1"), True
        return value, False
    if want == "array":
        if isinstance(value, str):
            s = value.strip()
            if s.startswith("["):
                parsed = parse_args('{"v": ' + s + "}")
                if parsed and isinstance(parsed.get("v"), list):
                    value = parsed["v"]
            if isinstance(value, str):
                value = [value]
        if not isinstance(value, list):
            value = [value]
        items = spec.get("items") if isinstance(spec.get("items"), dict) else None
        if items:
            out = []
            for v in value:
                cv, ok = _coerce(v, items)
                if not ok:
                    return value, False
                out.append(cv)
            value = out
        return value, True
    if want == "object":
        if isinstance(value, str) and value.strip().startswith("{"):
            parsed = parse_args(value)
            if parsed is not None:
                return parsed, True
        return value, isinstance(value, dict)
    return value, True


def check(args: dict[str, Any], schema: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
    """Arguments turned into the types the tool asks for, plus the problems left (missing or unusable values)."""
    if not isinstance(schema, dict):
        return args, []
    props = schema.get("properties") or {}
    out = dict(args)
    problems: list[str] = []
    lower = {k.lower(): k for k in props}
    for k in list(out):  # "Name" for "name"
        if k not in props and k.lower() in lower and lower[k.lower()] not in out:
            out[lower[k.lower()]] = out.pop(k)
    for k, spec in props.items():
        if k in out:
            cv, ok = _coerce(out[k], spec if isinstance(spec, dict) else {})
            if ok:
                out[k] = cv
            else:
                problems.append(f"'{k}' should be {spec.get('type', 'something else')}, got {str(out[k])[:40]!r}")
            enum = spec.get("enum") if isinstance(spec, dict) else None
            if ok and enum and out[k] not in enum:
                low = {str(e).lower(): e for e in enum}
                if str(out[k]).lower() in low:
                    out[k] = low[str(out[k]).lower()]
                else:
                    problems.append(f"'{k}' must be one of {', '.join(map(str, enum))}")
    for k in schema.get("required") or []:
        if k not in out or out[k] in (None, "", []):
            problems.append(f"'{k}' is missing")
    return out, problems


def fix_calls(calls: list[dict[str, Any]], tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each call with a real tool name, repaired JSON arguments and a "problems" list (empty when it's fine).
    "fixed" says whether anything had to be changed, for the logs."""
    by_name: dict[str, dict[str, Any]] = {}
    for t in tools or []:
        fn = t.get("function") if isinstance(t, dict) else None
        if isinstance(fn, dict) and fn.get("name"):
            by_name[fn["name"]] = fn.get("parameters") or {}
    out = []
    for c in calls:
        c = dict(c)
        problems: list[str] = []
        fixed = False
        if by_name:
            name = fix_name(c.get("name", ""), list(by_name))
            if name != c.get("name"):
                fixed = True
                c["name"] = name
            if name not in by_name:
                problems.append(f"there's no tool called {name!r}; the tools are: {', '.join(by_name)}")
        raw = c.get("arguments") or "{}"
        args = parse_args(raw)
        if args is None:
            problems.append("the arguments weren't valid JSON")
            args = {}
        if c.get("name") in by_name:
            args, more = check(args, by_name[c["name"]])
            problems += more
        new = json.dumps(args, ensure_ascii=False)
        if not fixed:
            try:
                fixed = json.loads(raw) != args
            except ValueError:
                fixed = True
        c["arguments"] = new
        c["problems"] = problems
        c["fixed"] = fixed
        out.append(c)
    return out


def retry_note(call: dict[str, Any]) -> str:
    """What the model is told instead of running a call it got wrong, so it can call again properly."""
    return ("Not run: your call to " + str(call.get("name") or "a tool") + " had a problem: "
            + "; ".join(call.get("problems") or ["unknown"]) + ". Call it again with every required value filled in.")


def is_parse_error(text: str) -> bool:
    """The chat engine refused a reply because the call inside it couldn't be read."""
    low = (text or "").lower()
    return "parse tool call" in low or ("tool call" in low and ("parse" in low or "invalid" in low))
