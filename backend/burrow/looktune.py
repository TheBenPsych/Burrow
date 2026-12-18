"""v0.93.0 LoRA strength tuned per character and picture model (idea batch 18, card 2).

A trained look works best at a different strength on each picture model: too low and the face drifts, too high and
pictures go stiff. The first time a character's trained look is used with a picture model, Burrow quietly draws a
few small test pictures (not kept in the gallery) at different strengths, after your picture is done. Each one gets
a face match score (facematch.py) and a "did it follow the request" score (askcheck.py, when the picture reader is
there). The best is remembered for that character and model, and training.trained_lora uses it from then on.

A strength you set by hand on the character always wins: tuning skips that character until you clear it.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from pathlib import Path
from typing import Any

from . import autolog, config, db

STRENGTHS = (0.6, 0.75, 0.9, 1.05)
TEST_PROMPT = "upper body, looking at viewer, smiling, sitting in a cafe, holding a cup"
FOLLOW_WEIGHT = 25  # a 0-1 "followed the request" share is worth up to this many face match points
RETRY_S = 86400  # a tuning that couldn't finish is tried again a day later at the earliest
KEY = "look_tunes"

_running: dict[str, dict[str, Any]] = {}  # job id -> the tuning it belongs to


def key(lora_id: str, model_id: str) -> str:
    return f"{lora_id}|{model_id}"


def tuned(t: dict[str, Any], lora_id: str, model_id: str | None) -> float | None:
    """The strength picked for this trained look on this model, or None (not tuned, or you set one by hand)."""
    if not model_id or t.get("manual"):
        return None
    v = (t.get("by_model") or {}).get(key(lora_id, model_id))
    return float(v) if isinstance(v, (int, float)) else None


def _tries() -> dict[str, float]:
    got = db.get_setting(KEY, {}) or {}
    return got if isinstance(got, dict) else {}


def wanted(job: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str] | None:
    """(character, their trained look, model id) when this finished picture should start a tuning."""
    from . import facematch, training
    p = job.get("params") or {}
    if (job.get("state") != "done" or p.get("scratch") or p.get("quick") or p.get("look_tune")
            or len(p.get("character_ids") or []) != 1 or not db.get_setting("look_tune", True)):
        return None
    c = db.get_character(p["character_ids"][0])
    model_id = p.get("model_id") or ""
    if not c or not model_id:
        return None
    t = c.get("trained") or {}
    own = training.trained_lora(c, model_id)
    if not own or t.get("manual") or t.get("off"):
        return None
    if own["id"] not in {lo.get("id") for lo in p.get("loras") or [] if lo.get("enabled", True)}:
        return None
    k = key(own["id"], model_id)
    if tuned(t, own["id"], model_id) is not None or any(r["key"] == k for r in _running.values()):
        return None
    if time.time() - _tries().get(k, 0) < RETRY_S:
        return None
    kind = facematch.kind_for(c)
    if not facematch.have(kind):
        facematch.fetch_in_background(kind)
        return None
    if not facematch.references(c, kind):
        return None
    return c, own, model_id


def start(c: dict[str, Any], own: dict[str, Any], model_id: str) -> list[str]:
    """Queue the test pictures (one per strength, same seed) behind whatever is drawing now."""
    from . import cards, images
    tries = _tries()
    k = key(own["id"], model_id)
    tries[k] = time.time()
    db.set_setting(KEY, dict(list(tries.items())[-200:]))
    base = cards.picture_params(c, cards.PictureIn(prompt=TEST_PROMPT, model_id=model_id))
    base["model_id"] = model_id
    seed = random.randint(0, 2**40)
    run = {"key": k, "character_id": c["id"], "lora_id": own["id"], "model_id": model_id, "jobs": {}, "at": time.time()}
    for s in STRENGTHS:
        loras = [x for x in base.get("loras") or [] if x.get("id") != own["id"]] + [
            {"id": own["id"], "strength": s, "enabled": True}]
        job = images.manager.start({**base, "seed": seed, "batch": 1, "loras": loras, "face_fix": False,
                                    "scratch": True, "look_tune": True, "no_finish": True})
        run["jobs"][job["id"]] = s
    for jid in run["jobs"]:
        _running[jid] = run
    return list(run["jobs"])


def pick(results: list[tuple[float, int, float]]) -> float | None:
    """results: (strength, face match 0-100, followed 0-1). The best total wins; on a near tie (2 points) the
    lower strength, which leaves the model more freedom for poses and clothes."""
    if not results:
        return None
    scored = [(face + FOLLOW_WEIGHT * follow, s) for s, face, follow in results]
    top = max(t for t, _ in scored)
    return min(s for t, s in scored if t >= top - 2)


def _finish(run: dict[str, Any]) -> None:
    from . import askcheck, facematch, images, tagger
    c = db.get_character(run["character_id"])
    files: list[tuple[float, Path]] = []
    for jid, s in run["jobs"].items():
        for f in (images.manager.jobs.get(jid) or {}).get("scratch") or []:
            files.append((s, Path(f)))
    try:
        if not c:
            return
        kind = facematch.kind_for(c)
        wanted_tags = askcheck.checkable(TEST_PROMPT) if tagger.have_model() else []
        results = []
        for s, f in files:
            face = facematch.score(f, c, kind)
            if face is None:
                continue
            follow = askcheck.score(f, wanted_tags)[0] if wanted_tags else 1.0
            results.append((s, face, follow))
        best = pick(results)
        if best is None:
            return
        c = db.get_character(run["character_id"]) or c
        t = dict(c.get("trained") or {})
        if t.get("manual"):
            return
        before = dict(t)
        t["by_model"] = {**(t.get("by_model") or {}), run["key"]: best}
        db.update_character(c["id"], {"trained": t})
        model = db.get_model(run["model_id"]) or {}
        face = max(r[1] for r in results if r[0] == best)
        autolog.record("pictures", f"Tuned {c['name']}'s trained look on {model.get('name', 'this model')}: strength "
                                   f"{best} matched their face best ({face}%).",
                       {"kind": "look_tune", "id": c["id"], "before": before})
    except Exception:  # noqa: BLE001 - tuning is a nicety; a failure just leaves the usual strength
        logging.exception("Look strength tuning failed")
    finally:
        for _, f in files:
            f.unlink(missing_ok=True)


def on_job(job: dict[str, Any]) -> None:
    """images.manager listener: finish a tuning when its last test picture is done, or start one."""
    from . import images
    run = _running.get(job["id"])
    if run:
        states = [(images.manager.jobs.get(j) or {}).get("state") for j in run["jobs"]]
        if any(s not in ("done", "error", "cancelled", None) for s in states):
            return
        for j in run["jobs"]:
            _running.pop(j, None)
        threading.Thread(target=_finish, args=(run,), daemon=True).start()  # face scores run on the processor
        return
    if _quick_no(job):
        return

    def check() -> None:  # reading the reference faces takes a moment: off the app's loop
        try:
            w = wanted(job)
            if w:
                config.on_loop(start)(*w)  # picture jobs start on the app's loop
        except Exception:  # noqa: BLE001
            logging.exception("Look strength tuning didn't start")
    threading.Thread(target=check, daemon=True).start()


def _quick_no(job: dict[str, Any]) -> bool:
    p = job.get("params") or {}
    return (job.get("state") != "done" or bool(p.get("scratch") or p.get("quick") or p.get("look_tune"))
            or len(p.get("character_ids") or []) != 1)


def _undo(d: dict[str, Any]) -> None:
    db.update_character(d["id"], {"trained": d["before"]})


autolog.on_undo("look_tune", _undo)


def listen() -> None:
    from . import images
    if on_job not in images.manager.listeners:
        images.manager.listeners.append(on_job)
