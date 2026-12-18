"""v1.1.0 (batch 27, idea 1) Check pictures: a fixed test bank for pictures, like Check chat answers.

Settings → Updates and help → Check pictures draws every case in assets/picturecheck_bank.json with the picture model a
new chat would use (one at a time, through the normal picture queue, so every safety check still applies), then:
- the picture tagger checks tag models for what was asked (askcheck.py, processor only),
- the face match scores cases with your first saved character (facematch.py, processor only),
- the chat model looks at each picture with its picture reader (scenecheck.py): right number of people, main things,
  place and action, and words on signs,
- the step speed of the picture engine is noted (seconds per step), so updates can be compared.
Results: logs/picturecheck-<time>.jsonl (one line per case), picturecheck-latest.md (the summary) and the pictures
themselves in logs/picturecheck-<time>/ (the test pictures are not kept in your gallery).
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import config, db

router = APIRouter()
BANK_PATH = Path(__file__).parent / "assets" / "picturecheck_bank.json"
JOB_TIMEOUT = 15 * 60
FACE_PASS = 70

state: dict[str, Any] = {"running": False, "done": 0, "total": 0, "current": "", "passed": 0, "checks": 0, "file": "",
                         "summary": "", "error": "", "finished_at": 0.0, "started_at": 0.0}
_task: asyncio.Task[None] | None = None


def bank() -> list[dict[str, Any]]:
    return json.loads(BANK_PATH.read_text(encoding="utf-8"))["cases"]


def your_character() -> dict[str, Any] | None:
    """The saved character the "your character" cases use: one with a trained look first, then any with a look."""
    chars = [c for c in db.list_characters() if (c.get("look") or "").strip()]
    chars.sort(key=lambda c: (not (c.get("trained") or {}).get("lora_id"), c.get("name", "")))
    return chars[0] if chars else None


def cases_for(char: dict[str, Any] | None) -> list[dict[str, Any]]:
    out = []
    for c in bank():
        if "{char}" in c["prompt"] or c.get("who") == "{char}":
            if not char:
                continue
            c = {**c, "prompt": c["prompt"].replace("{char}", char["name"]), "who": char["name"],
                 "character_id": char["id"]}
        out.append(c)
    return out


def want_of(case: dict[str, Any]) -> str:
    """What the scene check is told was asked for."""
    want = case["prompt"]
    n = int(case.get("people", -1))
    if n == 0:
        want += ". No people."
    elif n > 0:
        want += f". Exactly {n} {'person' if n == 1 else 'people'}."
    if case.get("text"):
        want += f' The word "{case["text"]}" must be readable.'
    return want


def grade(case: dict[str, Any], r: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each check of one drawn case: ok + why."""
    out: dict[str, dict[str, Any]] = {}
    if r.get("error"):
        return {"drawn": {"ok": False, "why": r["error"][:200]}}
    out["drawn"] = {"ok": True, "why": ""}
    sc = r.get("scene")
    if sc:
        out["scene"] = {"ok": bool(sc["matches"]), "why": ", ".join(sc.get("missing") or [])}
        n = int(case.get("people", -1))
        if n >= 0 and sc.get("people") is not None:
            out["people"] = {"ok": sc["people"] == n, "why": f"{sc['people']} seen, {n} asked"}
    if r.get("tags") is not None:
        out["tags"] = {"ok": r["tags"]["score"] >= r["tags"]["pass"], "why": ", ".join(r["tags"]["missing"][:4])}
    if r.get("face") is not None:
        out["face"] = {"ok": r["face"] >= FACE_PASS, "why": f"{r['face']}% match"}
    return out


async def draw(conv: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    from . import images, pictures
    t0 = time.time()
    res: dict[str, Any] = {"id": case["id"], "cat": case["cat"], "prompt": case["prompt"], "error": ""}
    try:
        params = pictures.job_params(conv, case["prompt"], case.get("who", ""))
        job = images.manager.start({**params, "batch": 1})
    except Exception as e:  # noqa: BLE001 (no picture model, …)
        res["error"] = str(e)[:300]
        return res
    res["model"] = job.get("model_name", "")
    while job["state"] in pictures.PENDING and time.time() - t0 < JOB_TIMEOUT:
        await asyncio.sleep(1)
    if job["state"] in pictures.PENDING:
        images.manager.cancel(job["id"])
        res["error"] = f"not drawn after {JOB_TIMEOUT // 60} minutes"
    elif job["state"] != "done" or not job.get("images"):
        res["error"] = job.get("error") or job["state"]
    else:
        res["image"] = job["images"][0]
        res["file"] = str(config.GALLERY_DIR / job["images"][0]["file"])
        res["extra_images"] = [im["id"] for im in job["images"][1:]]
        res["redrawn"] = (job.get("ask_check") or {}).get("redrawn", 0)
    try:  # seconds per drawing step of this picture's last run in the engine
        from . import comfy
        res["step_s"] = round(comfy.step_seconds(list(comfy.manager._step_times)), 2) or None
    except Exception:  # noqa: BLE001
        res["step_s"] = None
    res["secs"] = round(time.time() - t0, 1)
    return res


def processor_checks(case: dict[str, Any], res: dict[str, Any]) -> None:
    """Tagger and face match (both on the processor)."""
    path = Path(res["file"])
    try:
        from . import askcheck, tagger
        wanted = askcheck.checkable(case["prompt"]) if tagger.have_model() else []
        if len(wanted) >= 2:
            score, missing = askcheck.score(path, wanted)
            res["tags"] = {"score": round(score, 2), "missing": missing[:6], "pass": askcheck.PASS}
    except Exception:  # noqa: BLE001
        pass
    if case.get("character_id"):
        try:
            from . import facematch
            c = db.get_character(case["character_id"])
            res["face"] = facematch.score(path, c) if c else None
        except Exception:  # noqa: BLE001
            res["face"] = None


def summary(results: list[dict[str, Any]], started: float, note: str) -> str:
    passed = sum(sum(1 for v in r["checks"].values() if v["ok"]) for r in results)
    total = sum(len(r["checks"]) for r in results)
    models = sorted({r.get("model") or "?" for r in results})
    steps = [r["step_s"] for r in results if r.get("step_s")]
    lines = [f"# Burrow picture check, {time.strftime('%Y-%m-%d %H:%M', time.localtime(started))}", "",
             f"Version {config.VERSION} · picture model {', '.join(models)} · {len(results)} cases · "
             f"{passed}/{total} checks passed · {round((time.time() - started) / 60)} min"
             + (f" · {steps[-1]:.2f} s per step" if steps else ""), ""]
    if note:
        lines += [f"Note: {note}", ""]
    fails: dict[str, int] = {}
    for r in results:
        for k, v in r["checks"].items():
            if not v["ok"]:
                fails[k] = fails.get(k, 0) + 1
    if fails:
        lines += ["## Most missed", ""] + [f"- {k}: {n}" for k, n in sorted(fails.items(), key=lambda x: -x[1])] + [""]
    lines += ["## Cases", ""]
    for r in results:
        bad = [f"{k} ({v['why']})" for k, v in r["checks"].items() if not v["ok"]]
        lines.append(f"- {'✓' if not bad else '✗'} {r['id']} · {r.get('secs', 0):.0f} s"
                     + (": " + "; ".join(bad)[:300] if bad else ""))
    return "\n".join(lines) + "\n"


async def run(ids: list[str] | None = None) -> None:
    from . import llm, scenecheck
    started = time.time()
    stamp = time.strftime("%Y%m%d-%H%M", time.localtime(started))
    path = config.LOG_DIR / f"picturecheck-{stamp}.jsonl"
    folder = config.LOG_DIR / f"picturecheck-{stamp}"
    char = your_character()
    cases = [c for c in cases_for(char) if not ids or c["id"] in ids]
    note = "" if char else "You have no saved character with a look, so the face cases were skipped."
    state.update(running=True, started_at=started, finished_at=0.0, done=0, total=len(cases), passed=0, checks=0,
                 file=str(path), summary="", error="", current="")
    conv = db.create_conversation("Picture check", None, "")
    db.update_conversation(conv["id"], {"settings": {**(conv.get("settings") or {}), "selfcheck": True}})
    conv = db.get_conversation(conv["id"]) or conv
    drawn: list[tuple[dict[str, Any], dict[str, Any]]] = []
    results: list[dict[str, Any]] = []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        for case in cases:  # 1) draw everything (the picture engine stays loaded: no swaps in between)
            state["current"] = f"drawing {case['id']}"
            res = await draw(conv, case)
            if res.get("file"):
                await asyncio.to_thread(processor_checks, case, res)
                try:
                    shutil.copy2(res["file"], folder / f"{case['id']}{Path(res['file']).suffix}")
                except OSError:
                    pass
            drawn.append((case, res))
            state["done"] += 1
        state["current"] = "the chat model looks at the pictures"
        sees = await scenecheck.ensure_reader()  # 2) one swap back to chat, with its picture reader
        if not sees:
            note = (note + " " if note else "") + ("The chat model has no picture reader, so the scene checks were "
                                                    "skipped. Get its picture reader in Models (Add picture reading).")
        for case, res in drawn:
            if sees and res.get("file"):
                state["current"] = f"looking at {case['id']}"
                res["scene"] = await scenecheck.look(Path(res["file"]), want_of(case))
            res["checks"] = grade(case, res)
            res["version"] = config.VERSION
            res["chat_model"] = llm.manager.status().get("model_name") or ""
            results.append(res)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
            state["passed"] += sum(1 for v in res["checks"].values() if v["ok"])
            state["checks"] += len(res["checks"])
    except asyncio.CancelledError:
        state["error"] = "Stopped."
        raise
    except Exception as e:  # noqa: BLE001
        state["error"] = str(e)[:300]
    finally:
        for _case, res in drawn:  # the test pictures live in the logs folder, not in your gallery
            for iid in [(res.get("image") or {}).get("id"), *(res.get("extra_images") or [])]:
                if iid:
                    try:
                        img = db.get_image(iid)
                        db.delete_image(iid)
                        if img:
                            (config.GALLERY_DIR / img["file"]).unlink(missing_ok=True)
                    except Exception:  # noqa: BLE001
                        pass
        try:
            db.delete_conversation(conv["id"])
        except Exception:  # noqa: BLE001
            pass
        text = summary(results, started, note)
        try:
            (config.LOG_DIR / "picturecheck-latest.md").write_text(text, encoding="utf-8")
        except OSError:
            pass
        state.update(running=False, finished_at=time.time(), current="", summary=text)


# ---------------- API ----------------

class RunIn(BaseModel):
    ids: list[str] = []


@router.get("/api/picturecheck")
def get_state() -> dict[str, Any]:
    return {**state, "cases": len(cases_for(your_character())), "folder": str(config.LOG_DIR)}


@router.post("/api/picturecheck/start")
async def start(body: RunIn) -> dict[str, Any]:
    global _task
    if state["running"]:
        raise HTTPException(409, "The picture check is already running.")
    from . import modeltest, projectcheck, selfcheck
    for name, mod in (("The chat check", selfcheck), ("A model test", modeltest), ("Check project chats", projectcheck)):
        if mod.state.get("running"):
            raise HTTPException(409, f"{name} is running. Wait for it to finish, or stop it first.")
    _task = asyncio.create_task(run(body.ids or None))
    await asyncio.sleep(0)
    return get_state()


@router.post("/api/picturecheck/stop")
async def stop() -> dict[str, Any]:
    if _task and not _task.done():
        _task.cancel()
        try:
            await asyncio.wait_for(asyncio.shield(_task), 10)
        except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
            pass
    return get_state()
