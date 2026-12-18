"""v0.98.0 (batch 20, 6): a faster first picture with a lighter text reader.

A picture model's text reader (Z-Image's Qwen3-4B, 8 GB) is a big part of what loads from the drive before the first
picture. A lighter fp8 copy (5.6 GB) reads in less time. Burrow gets it in the background after you've drawn with that
model, then draws the same test picture with both readers (same prompt, same seed) and only switches to the light one
if the two pictures look the same. Otherwise it keeps the full one and says why. A switch in Settings → Pictures;
the undo puts the full reader back.

Recipes mark a light helper with "light_of": "<full helper key>".
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from . import autolog, db, families

KEY = "light_helpers"           # {light key: {verdict: kept|dropped|testing|getting, diff, at}}
SETTING = "light_text_reader"   # on by default
SAME_MAX = 0.06                 # mean difference (0-1) of the two test pictures that still counts as "the same"
TEST_PROMPT = "a cosy reading nook by a window, warm lamp light, a cat asleep on a blanket, detailed"
RETRY_S = 7 * 86400
_running: dict[str, dict[str, Any]] = {}  # test job id -> the trial it belongs to


def on() -> bool:
    if os.environ.get("BURROW_LIGHT_HELPER") == "off":  # the tests: never download it behind other tests' backs
        return False
    return db.get_setting(SETTING, True) is not False


def pairs() -> dict[str, str]:
    """full helper key -> its light copy's key"""
    return {h["light_of"]: k for k, h in families.HELPERS.items() if h.get("light_of")}


def _state() -> dict[str, dict[str, Any]]:
    v = db.get_setting(KEY, {}) or {}
    return v if isinstance(v, dict) else {}


def _set(light: str, **kw: Any) -> None:
    st = _state()
    st[light] = {**st.get(light, {}), **kw, "at": time.time()}
    db.set_setting(KEY, st)


def verdict(light: str) -> str:
    return str(_state().get(light, {}).get("verdict") or "")


def pick(key: str, p: dict[str, Any] | None = None) -> str:
    """The helper to load for `key`: the light copy once it passed its test (and the switch is on), else `key`.
    A test picture can ask for one of them on purpose (p["helper_override"])."""
    from . import images
    over = ((p or {}).get("helper_override") or {}).get(key)
    if over and over in (key, pairs().get(key)) and images.find_helper(over):
        return over
    light = pairs().get(key)
    if light and on() and verdict(light) == "kept" and images.find_helper(light):
        return light
    return key


def difference(a: Path, b: Path) -> float:
    """How different two pictures look, 0 (same) to 1, on small grey copies (fine detail and noise don't count)."""
    from PIL import Image, ImageChops, ImageStat
    with Image.open(a) as x, Image.open(b) as y:
        x2 = x.convert("L").resize((96, 96), Image.BILINEAR)
        y2 = y.convert("L").resize((96, 96), Image.BILINEAR)
        return round(ImageStat.Stat(ImageChops.difference(x2, y2)).mean[0] / 255, 4)


def _want(job: dict[str, Any]) -> tuple[str, str, dict[str, Any]] | None:
    """After a real picture: (full key, light key, model) when this model's reader has an untested light copy."""
    p = job.get("params") or {}
    if job.get("state") != "done" or p.get("scratch") or not on():
        return None
    model = db.get_model(p.get("model_id") or "") or {}
    fam = families.FAMILIES.get((model.get("meta") or {}).get("family") or "")
    if not fam or model.get("kind") != "diffusion_model":
        return None
    for full in fam.get("helpers") or []:
        light = pairs().get(full)
        if not light:
            continue
        from . import images
        st = _state().get(light, {})
        if st.get("verdict") == "getting" and images.find_helper(light):
            return full, light, model  # the download finished: test it now
        if st.get("verdict") in ("kept", "dropped") or (st.get("verdict") in ("testing", "getting")
                                                         and time.time() - st.get("at", 0) < 3600):
            continue
        if st.get("verdict") == "failed" and time.time() - st.get("at", 0) < RETRY_S:
            continue
        return full, light, model
    return None


def _get(light: str) -> None:
    """Download the light copy in the background (online only, with the usual space check)."""
    from . import downloads, modes
    if not modes.online_allowed():
        return
    h = families.HELPERS[light]
    try:
        downloads.manager.start_image(
            model_id=downloads.model_id_for(h["repo"], h["path"]), source="hf", repo=h["repo"], name=h["label"],
            items=[{"url": downloads.hf_url(h["repo"], h["path"]), "dest": h["file"]}],
            size_bytes=h["size_mb"] * 1024 * 1024, meta={"helper": light}, kind_hint=h["kind"])
        _set(light, verdict="getting")
    except Exception as e:  # noqa: BLE001 - no room or offline: try again another day
        _set(light, verdict="failed", why=str(e)[:200])


def start_test(full: str, light: str, model: dict[str, Any]) -> list[str]:
    """Two test pictures, same prompt and seed, one with each reader, queued behind whatever is drawing."""
    from . import images
    base = {"prompt": TEST_PROMPT, "model_id": model["id"], "batch": 1, "seed": 424242, "face_fix": False,
            "scratch": True, "no_finish": True, "light_test": True}
    trial = {"full": full, "light": light, "model": model["id"], "jobs": {}}
    for which in (full, light):
        job = images.manager.start({**base, "helper_override": {full: which}})
        trial["jobs"][job["id"]] = which
    for jid in trial["jobs"]:
        _running[jid] = trial
    _set(light, verdict="testing")
    return list(trial["jobs"])


def _finish(trial: dict[str, Any]) -> None:
    from . import images
    files: dict[str, Path] = {}
    for jid, which in trial["jobs"].items():
        out = (images.manager.jobs.get(jid) or {}).get("scratch") or []
        if out:
            files[which] = Path(out[0])
    full, light = trial["full"], trial["light"]
    try:
        if len(files) < 2:
            _set(light, verdict="failed", why="a test picture didn't finish")
            return
        diff = difference(files[full], files[light])
        keep = diff <= SAME_MAX
        _set(light, verdict="kept" if keep else "dropped", diff=diff)
        label = families.HELPERS[light]["label"]
        if keep:
            autolog.record("pictures", f"Switched to the {label}: the test pictures looked the same "
                           f"({round((1 - diff) * 100)}% alike), and it loads faster.",
                           {"kind": "light_helper", "light": light})
        else:
            autolog.record("pictures", f"Kept the full text reader: the lighter copy changed the test picture too much "
                           f"({round((1 - diff) * 100)}% alike).")
    except Exception:  # noqa: BLE001
        logging.exception("Light text reader test failed")
        _set(light, verdict="failed", why="the comparison failed")
    finally:
        for f in files.values():
            f.unlink(missing_ok=True)


def on_job(job: dict[str, Any]) -> None:
    """images.manager listener: finish a test, or start the next step (get the light copy, then test it)."""
    from . import images
    trial = _running.get(job["id"])
    if trial:
        states = [(images.manager.jobs.get(j) or {}).get("state") for j in trial["jobs"]]
        if any(s not in ("done", "error", "cancelled", None) for s in states):
            return
        for j in trial["jobs"]:
            _running.pop(j, None)
        threading.Thread(target=_finish, args=(trial,), daemon=True).start()
        return
    w = _want(job)
    if not w:
        return
    full, light, model = w
    if not images.find_helper(light):
        _get(light)
    else:
        start_test(full, light, model)


def _undo(d: dict[str, Any]) -> None:
    _set(str(d.get("light") or ""), verdict="dropped", why="you put the full reader back")


autolog.on_undo("light_helper", _undo)


def listen() -> None:
    from . import images
    if on_job not in images.manager.listeners:
        images.manager.listeners.append(on_job)
