"""v0.94.0 best model for each job, from your own tests (idea batch 18, card 14).

The Test models tab grades your installed chat models on your own PC. This reads those results (the newest result
for each model that's still installed and wasn't skipped) and picks:

- coding: the best coding score (code really run against hidden tests), ties to the faster writer.
- writing: the best writing score.
- quick: the fastest writer among models whose everyday score (reasoning + following instructions) is within
  QUICK_MARGIN points of the best one.

The picks are used inside the normal fit checks and job switch: building and coding jobs switch to the coding pick
(jobswitch.builder), a long piece of writing switches to the writing pick, and the step line under the reply says
why ("best coder in your tests, 84%"). A model you pick by hand in Settings always wins. A model that was skipped in
a test (it didn't fit) is never picked.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter

from . import db

router = APIRouter()
QUICK_MARGIN = 10
MIN_GAIN = 5  # a pick must beat the recommended model's score by this many points to replace it


def _latest() -> dict[str, dict[str, Any]]:
    """model id -> its newest test entry ({"name", "totals", "at"}), installed and actually tested."""
    from . import modeltest
    out: dict[str, dict[str, Any]] = {}
    if not modeltest.RUNS_DIR.is_dir():
        return out
    for p in sorted(modeltest.RUNS_DIR.glob("*.json"), reverse=True):  # newest first
        try:
            run = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for m in run.get("models") or []:
            mid = m.get("id") or ""
            t = m.get("totals") or {}
            if not mid or mid in out or m.get("skipped") or t.get("score") is None:
                continue
            model = db.get_model(mid)
            if model and model.get("kind") == "llm":
                out[mid] = {"id": mid, "name": model["name"], "totals": t, "at": run.get("started_at", 0)}
    return out


def _suite(t: dict[str, Any], *names: str) -> float | None:
    vals = [t.get("by_suite", {}).get(n) for n in names]
    vals = [float(v) for v in vals if isinstance(v, (int, float))]
    return sum(vals) / len(vals) if vals else None


def picks() -> dict[str, dict[str, Any]]:
    """{"coding"|"writing"|"quick": {"id", "name", "score", "why"}} for the jobs your tests can decide."""
    tested = list(_latest().values())
    out: dict[str, dict[str, Any]] = {}
    for job, suite, what in (("coding", "coding", "coder"), ("writing", "writing", "writer")):
        rows = [(s, float(e["totals"].get("tps") or 0), e) for e in tested if (s := _suite(e["totals"], suite)) is not None]
        if rows:
            s, _, e = max(rows, key=lambda r: (r[0], r[1]))
            out[job] = {"id": e["id"], "name": e["name"], "score": round(s), "why": f"best {what} in your tests, {round(s)}%",
                        "tested": len(rows)}
    rows = [(s, float(e["totals"].get("tps") or 0), e) for e in tested
            if (s := _suite(e["totals"], "reasoning", "instructions")) is not None]
    if rows:
        top = max(r[0] for r in rows)
        s, tps, e = max((r for r in rows if r[0] >= top - QUICK_MARGIN), key=lambda r: r[1])
        out["quick"] = {"id": e["id"], "name": e["name"], "score": round(s), "tps": tps, "tested": len(rows),
                        "why": f"fastest in your tests ({tps:.0f} words a second) with a {round(s)}% grade"}
    return out


def pick(job: str) -> dict[str, Any] | None:
    """The installed model for a job, or None (not enough test results, or turned off)."""
    if not db.get_setting("best_model_auto", True):
        return None
    p = picks().get(job)
    if not p or (p.get("tested") or 0) < 2:  # one tested model isn't a comparison
        return None
    m = db.get_model(p["id"])
    return {**m, "why": p["why"]} if m else None


def score_of(model_id: str, job: str) -> float | None:
    e = _latest().get(model_id)
    if not e:
        return None
    return _suite(e["totals"], *({"quick": ("reasoning", "instructions")}.get(job) or (job,)))


@router.get("/api/best-models")
def get_picks() -> dict[str, Any]:
    return {"on": bool(db.get_setting("best_model_auto", True)), "picks": picks()}
