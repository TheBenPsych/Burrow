"""v0.59.0 The chat does everything: step cards.

Tools that take several stages run inside the chat as a card under the reply. Each stage shows what it is doing, and
where a choice is needed the card asks, with the same choices as the tool's own page:

- "train_look": make a character's look and train it, from one chat. Draw 4 portraits → you pick one (it becomes their
  locked look) → practice pictures → you untick the bad ones → how long to train (Quick / Normal / Thorough) →
  training → a test picture → keep it.
- "goal": a big goal's plan, shown before anything runs, so you can change, add or remove steps, then Start.
- "clip": a video clip, with its progress and the finished clip.

Every stage goes through the same fit checks as its page, one job on the graphics card at a time.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db

router = APIRouter()

KEY = "flows"
KEEP = 60
TRAIN_STAGES = [("look", "Their look"), ("practice", "Practice pictures"), ("pick", "Pick the good ones"),
                ("length", "How long to train"), ("train", "Training"), ("test", "Test picture")]


def _all() -> dict[str, Any]:
    return db.get_setting(KEY, {}) or {}


def get(fid: str) -> dict[str, Any] | None:
    return _all().get(fid)


def save(f: dict[str, Any]) -> dict[str, Any]:
    allf = _all()
    f["updated_at"] = time.time()
    allf[f["id"]] = f
    if len(allf) > KEEP:
        for old in sorted(allf.values(), key=lambda x: x.get("updated_at", 0))[: len(allf) - KEEP]:
            allf.pop(old["id"], None)
    db.set_setting(KEY, allf)
    return f


def create(kind: str, conversation_id: str, attach: bool = True, **data: Any) -> dict[str, Any]:
    f = {"id": uuid.uuid4().hex[:12], "kind": kind, "conversation_id": conversation_id, "state": "working",
         "stage": "", "created_at": time.time(), "data": data, "error": ""}
    save(f)
    if conversation_id and attach:
        _attach_pending(conversation_id, f["id"])
    return f


# ---------------- in the chat: which message a card sits under ----------------

def _attach_pending(cid: str, fid: str) -> None:
    conv = db.get_conversation(cid)
    if not conv:
        return
    s = dict(conv.get("settings") or {})
    s["flows_pending"] = [*(s.get("flows_pending") or []), fid]
    _set_settings(cid, s)


def _set_settings(cid: str, s: dict[str, Any]) -> None:
    db.update_conversation(cid, {"settings": s})


def attach_to_reply(cid: str, msg_id: str) -> None:
    """After a reply is saved: cards started while it was written go under it."""
    conv = db.get_conversation(cid)
    if not conv:
        return
    s = dict(conv.get("settings") or {})
    pend = s.get("flows_pending") or []
    if not pend:
        return
    allf = _all()  # v1.3.1 a plan card's jobs have all been started once its reply is written
    for fid in pend:
        f = allf.get(fid)
        if f and f.get("kind") == "choice" and (f.get("data") or {}).get("card") == "plan" and f.get("state") != "done":
            f["state"] = "done"
            save(f)
    flows = dict(s.get("flows") or {})
    flows[msg_id] = [*(flows.get(msg_id) or []), *pend]
    s["flows"] = flows
    s["flows_pending"] = []
    _set_settings(cid, s)


# ---------------- train a look ----------------

def _char(f: dict[str, Any]) -> dict[str, Any]:
    c = db.get_character(f["data"].get("character_id") or "")
    if not c:
        raise HTTPException(404, "The character is gone.")
    return c


def _jobs_view(ids: list[str]) -> dict[str, Any]:
    from . import images
    jobs = [images.manager.jobs.get(j) or {} for j in ids]
    pics = [im for j in jobs for im in (j.get("images") or [])]
    live = [j for j in jobs if j.get("state") in ("queued", "preparing", "running")]
    err = next((j.get("error") for j in jobs if j.get("state") == "error"), "")
    return {"images": [{"id": im["id"]} for im in pics], "busy": bool(live),
            "status": live[0].get("status", "") if live else "", "error": err or ""}


def view(f: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in f.items() if k != "data"}
    d = f["data"]
    if f["kind"] == "train_look":
        out.update(_train_view(f))
    elif f["kind"] == "goal":
        from . import goals
        g = goals.get(d.get("goal_id") or "") or {}
        out.update(goal={k: g.get(k) for k in ("id", "goal", "plan", "state", "summary", "error")} if g else None)
    elif f["kind"] == "clip":
        from . import video
        j = video.manager.jobs.get(d.get("job_id") or "") or {}
        out.update(clip={k: j.get(k) for k in ("id", "state", "status", "step", "steps", "error", "video", "eta_s")} if j else None)
    elif f["kind"] == "choice":  # v0.80.0 "pick one" cards (chatfirst.py)
        from . import chatfirst
        out.update(chatfirst.view(f))
    out["stages"] = [{"key": k, "label": lab} for k, lab in TRAIN_STAGES] if f["kind"] == "train_look" else []
    return out


def _train_view(f: dict[str, Any]) -> dict[str, Any]:
    from . import training
    d = f["data"]
    try:
        c = _char(f)
    except HTTPException:
        return {"state": "error", "error": "The character is gone."}
    s = training.trainer.view(training.trainer.get(c["id"]))
    stage = f.get("stage") or "look"
    out: dict[str, Any] = {"character": {"id": c["id"], "name": c["name"], "locked": bool((c.get("look_recipe") or {}).get("model_id")),
                                         "trained": bool((c.get("trained") or {}).get("lora_id"))},
                           "presets": training.PRESETS, "best": [training.BEST_LOW, training.BEST_HIGH]}
    if stage == "look":
        out["portraits"] = _jobs_view(d.get("portrait_jobs") or [])
    if stage in ("practice", "pick") and s:
        out["session"] = {k: s.get(k) for k in ("state", "image_ids", "picked", "pictures_left", "picture_status", "error")}
        if s.get("state") == "picking" and stage == "practice":
            f["stage"] = stage = "pick"
            save(f)
    if stage in ("train",) and s:
        out["session"] = {k: s.get(k) for k in ("state", "progress", "error", "elapsed_s")}
        if s.get("state") == "done":
            f["stage"] = stage = "test"
            save(f)
            _draw_test(f)
        elif s.get("state") in ("error", "cancelled"):
            out["error"] = s.get("error") or "Training stopped."
    if stage == "test":
        out["test"] = _jobs_view(d.get("test_jobs") or [])
    out["stage"] = stage
    return out


async def _portraits(f: dict[str, Any], model_id: str | None = None) -> None:
    from . import cards
    from .main import ImageJobIn, start_image_job  # late import: main imports this module
    c = _char(f)
    if not (c.get("look") or "").strip():
        raise HTTPException(400, f"{c['name']} has no appearance tags yet. Describe how they look first.")
    p = cards.picture_params(c, cards.PictureIn(prompt="", batch=4, new_seed=True, model_id=model_id))
    job = await start_image_job(ImageJobIn(**p))
    f["data"]["portrait_jobs"] = [job["id"]]
    f["stage"] = "look"
    save(f)


def _draw_test(f: dict[str, Any]) -> None:
    from . import cards, images
    c = _char(f)
    p = cards.picture_params(c, cards.PictureIn(prompt="standing, looking at viewer, outdoors", batch=2, new_seed=True))
    try:
        f["data"]["test_jobs"] = [images.manager.start(p)["id"]]
    except Exception as e:  # noqa: BLE001
        f["error"] = str(e)[:300]
    save(f)


async def start_train_look(conversation_id: str, character_id: str, model_id: str | None = None) -> dict[str, Any]:
    c = db.get_character(character_id)
    if not c:
        raise HTTPException(404, "Character not found")
    f = create("train_look", conversation_id, attach=False, character_id=character_id)
    if (c.get("look_recipe") or {}).get("model_id"):
        f["stage"] = "practice_ask"  # already has a locked look: ask whether to keep it or draw new portraits
        save(f)
    else:
        try:
            await _portraits(f, model_id)
        except Exception:
            allf = _all()
            allf.pop(f["id"], None)
            db.set_setting(KEY, allf)
            raise
    if conversation_id:
        _attach_pending(conversation_id, f["id"])
    return f


class ActIn(BaseModel):
    action: str = Field(..., max_length=30)
    image_id: str = Field("", max_length=64)
    image_ids: list[str] = Field(default_factory=list, max_length=200)
    preset: str = Field("normal", max_length=20)
    steps: list[str] = Field(default_factory=list, max_length=40)
    model_id: str | None = Field(None, max_length=300)
    index: int = Field(-1, ge=-1, le=10)  # v0.80.0 which option of a "pick one" card
    old: str | None = Field(None, max_length=40)  # v0.81.0 what an app setting was before a card changed it


async def act(f: dict[str, Any], a: ActIn) -> dict[str, Any]:
    from . import cards, training
    if a.action == "cancel":
        f["state"] = "cancelled"
        if f["kind"] == "train_look":
            s = training.trainer.get(f["data"].get("character_id") or "")
            if s and s["state"] in ("collecting",):
                training.trainer.stop_collecting(s)
        save(f)
        return view(f)
    if f["kind"] == "goal":
        return await _goal_act(f, a)
    if f["kind"] == "choice":
        from . import chatfirst
        if a.action == "applied":
            return chatfirst.applied(f, a.old)
        if f["state"] != "working":
            raise HTTPException(409, "This was already picked.")
        f = get(f["id"]) or f
        return await chatfirst.act_choice(f, a.index)
    if f["kind"] != "train_look":
        raise HTTPException(400, "Nothing to do here.")
    c = _char(f)
    if a.action == "draw_again":
        await _portraits(f, a.model_id)
    elif a.action == "keep_look":  # the look that's already locked
        f["stage"] = "practice"
        save(f)
        training.trainer.collect(c, 24, "same")
    elif a.action == "pick_portrait":
        cards.lock_look(c["id"], cards.LockIn(image_id=a.image_id))
        f["stage"] = "practice"
        save(f)
        training.trainer.collect(_char(f), 24, "same")
    elif a.action == "more_practice":
        training.trainer.collect(c, 8, "same")
        f["stage"] = "practice"
        save(f)
    elif a.action == "picked":
        s = training.trainer.get(c["id"])
        if not s:
            raise HTTPException(400, "Make the practice pictures first.")
        training.trainer.pick(s, a.image_ids)
        if len(a.image_ids) < training.MIN_PICKED:
            raise HTTPException(400, f"Keep at least {training.MIN_PICKED} pictures (best is {training.BEST_LOW} to "
                                     f"{training.BEST_HIGH}). Press Make more to add some.")
        f["stage"] = "length"
        save(f)
    elif a.action == "train":
        if a.preset not in training.PRESETS:
            raise HTTPException(400, "Pick Quick, Normal or Thorough.")
        training.trainer.start(c, {"preset": a.preset}, "")
        f["stage"] = "train"
        save(f)
    elif a.action == "keep":
        f["state"] = "done"
        save(f)
    elif a.action == "test_again":
        _draw_test(f)
    else:
        raise HTTPException(400, "Unknown step.")
    return view(get(f["id"]) or f)


# ---------------- edit the plan before it starts ----------------

async def start_goal_draft(conversation_id: str, goal: str, when_away: bool = False) -> dict[str, Any]:
    from . import goals
    g = goals.create(goal, conversation_id, when_away=when_away, draft=True)
    return create("goal", conversation_id, goal_id=g["id"])


async def _goal_act(f: dict[str, Any], a: ActIn) -> dict[str, Any]:
    from . import goals
    gid = f["data"].get("goal_id") or ""
    if a.action == "save_plan":
        goals.set_plan(gid, a.steps)
    elif a.action == "start":
        if a.steps:
            goals.set_plan(gid, a.steps)
        goals.start_draft(gid)
    elif a.action == "stop":
        goals.stop(gid)
    else:
        raise HTTPException(400, "Unknown step.")
    return view(f)


# ---------------- API ----------------

class NewIn(BaseModel):
    kind: str = Field(..., pattern="^(train_look|goal)$")
    conversation_id: str = Field("", max_length=64)
    character_id: str = Field("", max_length=64)
    goal: str = Field("", max_length=4000)
    model_id: str | None = Field(None, max_length=300)  # the picture model for a look that isn't locked yet


@router.post("/api/flows")
async def new_flow(body: NewIn) -> dict[str, Any]:
    if body.kind == "train_look":
        f = await start_train_look(body.conversation_id, body.character_id, body.model_id)
    else:
        f = await start_goal_draft(body.conversation_id, body.goal)
    return view(get(f["id"]) or f)


@router.get("/api/flows/{fid}")
async def one(fid: str) -> dict[str, Any]:
    f = get(fid)
    if not f:
        raise HTTPException(404, "This card is gone.")
    return view(f)


@router.post("/api/flows/{fid}/act")
async def do_act(fid: str, body: ActIn) -> dict[str, Any]:
    f = get(fid)
    if not f:
        raise HTTPException(404, "This card is gone.")
    return await act(f, body)


# ---------------- mini job window ----------------

LIVE = ("queued", "preparing", "running", "working", "starting", "collecting", "training")


@router.get("/api/jobs/now")
def jobs_now() -> dict[str, Any]:
    """Everything running right now, for the small job window that follows you around the app."""
    from . import engine_jobs, goals, images, training, video
    out: list[dict[str, Any]] = []
    for j in images.manager.jobs.values():
        if j["state"] in LIVE:
            p = j.get("params") or {}
            out.append({"kind": "picture", "id": j["id"], "label": (p.get("prompt") or "Picture")[:60],
                        "status": j.get("status", ""), "pct": round(100 * j["step"] / j["steps"]) if j.get("steps") else None,
                        "eta_s": j.get("eta_s"), "page": "image", "cancel": f"/api/images/jobs/{j['id']}/cancel"})
    for j in video.manager.jobs.values():
        if j.get("state") in LIVE:
            out.append({"kind": "clip", "id": j["id"], "label": str((j.get("params") or {}).get("prompt") or "Clip")[:60],
                        "status": j.get("status", ""), "pct": round(100 * j["step"] / j["steps"]) if j.get("steps") else None,
                        "eta_s": j.get("eta_s"), "page": "video", "cancel": f"/api/video/jobs/{j['id']}/cancel"})
    for j in engine_jobs.manager.jobs.values():
        if j.get("state") in LIVE:
            out.append({"kind": j.get("kit", "job"), "id": j["id"], "label": str(j.get("label") or j.get("kit") or "Job")[:60],
                        "status": j.get("status", ""), "pct": None, "page": "sounds"})
    t = training.trainer.status()
    if t:
        out.append({"kind": "training", "id": t["character_id"], "label": f"Training {t['name']}'s look",
                    "status": t.get("phase") or t.get("state", ""),
                    "pct": round(100 * t["step"] / t["steps"]) if t.get("steps") and t.get("step") else None,
                    "eta_s": t.get("eta_s"), "page": "training"})
    for g in goals.all_goals(20):
        if g["state"] in ("running", "queued", "planning"):
            done = sum(1 for s in g["plan"] if s.get("done"))
            out.append({"kind": "goal", "id": g["id"], "label": g["goal"][:60], "status": g["state"],
                        "pct": round(100 * done / len(g["plan"])) if g["plan"] else None,
                        "page": "chat", "page_id": g["conversation_id"]})
    return {"jobs": out}
