"""v0.44.0 Models on autopilot.

- Better model swaps: when the recommended list gets a better model for a setup you installed, Burrow downloads it
  while you're away (Burrow open, nothing touched for 10 minutes, nothing else running), tests it and offers the
  switch. Your old model stays until you say the new one is fine.
- Taste test: a new chat model gets a quick blind test on a few of your own past messages. You pick the better reply
  each time (you don't know which model wrote which), and Burrow tells you which model you preferred.
- Fit tuner: each chat model is measured for your graphics card once: the longest chat memory that fits on its own and
  with room left for pictures, and (from your real replies) how fast it writes. New models start with that size.
- Unused model reminder: models you haven't used in 30 days, with their size, so you can remove them in one click.
- Learns your habits: when a kind of chat is usually followed by pictures, the picture model is read into spare RAM
  right after a reply in that kind of chat, so the swap is quick. (RAM only, and only RAM that is really spare.)

Everything here goes through the same fit checks as loading by hand; nothing runs while you're using Burrow.
"""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import autolog, autoupdate, db, fit, gpu, llm

router = APIRouter()

AWAY_S = 10 * 60          # "you're away": no clicks or typing in Burrow for this long
TICK_S = 5 * 60           # how often the autopilot looks
UNUSED_DAYS = 30
CTX_STEPS = (131072, 98304, 65536, 49152, 32768, 24576, 16384, 12288, 8192, 4096)
TASTE_PROMPTS = 3
TASTE_TOKENS = 320


def on() -> bool:
    return bool(db.get_setting("model_autopilot", True))


def away() -> bool:
    """You're away and nothing else is running: background work may borrow the graphics card."""
    from . import busy  # late import
    if autoupdate.idle_seconds() < AWAY_S or llm.manager.active > 0:
        return False
    try:
        return not busy.reasons(with_downloads=True)
    except Exception:  # noqa: BLE001
        return False


# ---------------- fit tuner ----------------

def _tuning() -> dict[str, Any]:
    return dict(db.get_setting("model_tuning", {}) or {})


def tune(model: dict[str, Any], g: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Work out the longest chat memory that fits this card (on its own, and with room for pictures). Pure sums from
    the model file's own numbers: nothing is loaded. None when the card can't be read."""
    g = g or gpu.status()
    budget = fit.total_budget_mb(g)
    if budget <= 0:
        return None
    info = llm.model_info(model)
    kv = info.get("kv_bytes_per_token") or None
    longest = int(info.get("context_length") or 0) or CTX_STEPS[0]
    alone = with_pics = 0
    for ctx in CTX_STEPS:
        if ctx > longest:
            continue
        # v0.51.1: the real size measured on this PC when there is one, and the 8-bit chat memory Burrow fits with
        need = fit.estimate_mb(llm.fit_bytes(model), ctx, kv, "q8_0")
        if not alone and need <= budget:
            alone = ctx
        if not with_pics and need <= budget - fit.IMAGE_RESERVE_MB:
            with_pics = ctx
    rec = {"ctx": alone, "ctx_with_pictures": with_pics, "budget_mb": budget, "at": time.time()}
    old = _tuning().get(model["id"]) or {}
    rec["tok_s"] = old.get("tok_s")
    t = _tuning()
    t[model["id"]] = rec
    db.set_setting("model_tuning", t)
    if not old and alone:
        autolog.record("models", f"Measured {model['name']} for your graphics card: up to {alone // 1024}K chat "
                       f"memory on its own" + (f", {with_pics // 1024}K with room for pictures." if with_pics else "."))
    return rec


def tuned_ctx(model_id: str) -> int:
    """The chat memory a model starts with the first time (before you pick your own): what fits, capped at 32K so
    loading stays quick, and never less than your usual setting."""
    rec = _tuning().get(model_id) or {}
    usual = int(db.get_setting("default_ctx", 8192) or 8192)
    if not rec.get("ctx"):
        return usual
    # v0.51.1: experts models (Qwen4) read long chats quickly and their chat memory is small: allow up to 64K
    m = db.get_model(model_id)
    cap = 65536 if m and m.get("kind") == "llm" and llm.model_info(m).get("experts") else 32768
    return max(usual, min(int(rec["ctx"]), cap))


def note_speed(model_id: str | None, timings: dict[str, Any]) -> None:
    """How fast a model really writes, from its own replies (an average that moves slowly)."""
    tps = float(timings.get("predicted_per_second") or 0)
    if not model_id or tps <= 0 or int(timings.get("predicted_n") or 0) < 20:
        return
    t = _tuning()
    rec = dict(t.get(model_id) or {})
    rec["tok_s"] = round(tps if not rec.get("tok_s") else rec["tok_s"] * 0.8 + tps * 0.2, 1)
    t[model_id] = rec
    db.set_setting("model_tuning", t)


def tune_all() -> int:
    n = 0
    have = _tuning()
    for m in db.list_models("llm"):
        if not (have.get(m["id"]) or {}).get("ctx") and tune(m):
            n += 1
    return n


# ---------------- unused model reminder ----------------

def unused(days: int = UNUSED_DAYS) -> list[dict[str, Any]]:
    """Models not used for `days` days (never-used ones count from when they were installed). Favorites, the loaded
    model, the helper and models a character's look uses are left out."""
    from . import cleanup, helper  # late import
    cut = time.time() - days * 86400
    looks = cleanup._in_use_by_looks()
    skip = {llm.manager.model_id, helper.picked_id(), (db.get_setting("last_model", {}) or {}).get("model_id")}
    out = []
    for m in db.list_models():
        meta = m.get("meta") or {}
        last = float(meta.get("last_used") or 0)
        if m["id"] in skip or m["id"] in looks or meta.get("favorite"):
            continue
        if (last and last < cut) or (not last and float(m.get("installed_at") or time.time()) < cut):
            out.append({"id": m["id"], "name": m["name"], "kind": m["kind"], "bytes": int(m.get("size_bytes") or 0),
                        "last_used": last or None, "installed_at": m.get("installed_at")})
    return sorted(out, key=lambda x: -x["bytes"])


def remove_model(model_id: str) -> str:
    from . import downloads  # late import
    m = db.get_model(model_id)
    if not m:
        raise HTTPException(404, "That model isn't installed any more.")
    if llm.manager.model_id == model_id:
        raise HTTPException(409, "That model is loaded right now. Unload it first.")
    downloads.delete_files(m)
    db.delete_model(model_id)
    llm.forget_model(model_id)
    t = _tuning()
    if t.pop(model_id, None) is not None:
        db.set_setting("model_tuning", t)
    autolog.record("models", f"Removed {m['name']} ({int(m.get('size_bytes') or 0) / 2 ** 30:.1f} GB), at your request.")
    return m["name"]


# ---------------- learns your habits ----------------

def _kind(conv: dict[str, Any]) -> str:
    if conv.get("character_id") or (conv.get("settings") or {}).get("story"):
        return "story"
    return "project" if conv.get("project_id") else "chat"


_last_reply: dict[str, Any] = {"kind": "", "at": 0.0}


def after_reply(conv: dict[str, Any]) -> bool:
    """A reply just finished. Count it, and if this kind of chat is usually followed by pictures, read the picture
    model into spare RAM now. Returns True when it started a preload."""
    kind = _kind(conv)
    _last_reply.update(kind=kind, at=time.time())
    h = dict(db.get_setting("habits", {}) or {})
    rec = dict(h.get(kind) or {"replies": 0, "pictures": 0})
    rec["replies"] = rec.get("replies", 0) * 0.98 + 1  # older habits fade slowly
    rec["pictures"] = rec.get("pictures", 0) * 0.98
    h[kind] = rec
    db.set_setting("habits", h)
    if not on() or rec["replies"] < 5 or rec["pictures"] / rec["replies"] < 0.25:
        return False
    from .vram import swapper  # late import
    try:
        started = swapper.preload_images()
    except Exception:  # noqa: BLE001
        return False
    if started and not db.get_setting("habit_noted", False):
        db.set_setting("habit_noted", True)
        autolog.record("models", f"You often make pictures after {kind} chats, so Burrow now gets the picture model "
                       "ready in spare RAM after those replies (only RAM that's really spare).")
    return started


def after_picture_started() -> None:
    """A picture was asked for: if a reply finished in the last 15 minutes, that kind of chat leads to pictures."""
    if not _last_reply["kind"] or time.time() - _last_reply["at"] > 15 * 60:
        return
    h = dict(db.get_setting("habits", {}) or {})
    rec = dict(h.get(_last_reply["kind"]) or {"replies": 1, "pictures": 0})
    rec["pictures"] = rec.get("pictures", 0) + 1
    h[_last_reply["kind"]] = rec
    db.set_setting("habits", h)
    _last_reply["kind"] = ""  # one picture session counts once


# ---------------- taste test ----------------

def _tests() -> dict[str, Any]:
    return dict(db.get_setting("taste_tests", {}) or {})


def _save_test(new_id: str, test: dict[str, Any]) -> None:
    t = _tests()
    t[new_id] = test
    db.set_setting("taste_tests", t)


def taste_prompts(n: int = TASTE_PROMPTS) -> list[dict[str, str]]:
    """A few of your own recent messages (not incognito), each with its chat's character, for a fair test."""
    picked: list[dict[str, str]] = []
    for conv in db.list_conversations()[:40]:
        if (conv.get("settings") or {}).get("incognito"):
            continue
        msgs = [m for m in db.list_messages(conv["id"]) if m["role"] == "user" and 15 <= len(m["content"]) <= 800]
        if not msgs:
            continue
        system = ""
        if conv.get("character_id"):
            ch = db.get_character(conv["character_id"]) or {}
            system = ch.get("system_prompt") or ""
        system = system or conv.get("system_prompt") or ""
        picked.append({"prompt": msgs[-1]["content"], "system": system})
        if len(picked) >= n:
            break
    return picked


async def run_taste_test(new_id: str, old_id: str) -> dict[str, Any]:
    """Both models answer the same few messages; the pairs are shuffled so you don't know which is which."""
    from . import compare  # late import
    from .vram import swapper
    new, old = db.get_model(new_id), db.get_model(old_id)
    if not new or not old:
        raise HTTPException(404, "One of those models isn't installed.")
    prompts = taste_prompts()
    if not prompts:
        raise HTTPException(409, "There are no messages of yours to test with yet. Chat a little first.")
    st = llm.manager.status()
    before = {"model_id": st["model_id"], "ctx": st.get("ctx")} if st["state"] == "ready" else swapper.swapped_out
    test: dict[str, Any] = {"new": new_id, "old": old_id, "new_name": new["name"], "old_name": old["name"],
                            "state": "running", "items": [], "at": time.time()}
    _save_test(new_id, test)
    answers: dict[str, list[str]] = {}
    try:
        for m in sorted((new, old), key=lambda x: 0 if x["id"] == st.get("model_id") else 1):  # one swap fewer
            if llm.manager.status().get("model_id") != m["id"] or llm.manager.status()["state"] != "ready":
                await swapper.load_chat(m["id"], 4096, None, False)
                swapper.done()
            outs = []
            for p in prompts:
                msgs = ([{"role": "system", "content": p["system"]}] if p["system"] else []) + \
                    [{"role": "user", "content": p["prompt"]}]
                text = []
                async for ev in llm.manager.chat_stream(msgs, compare._params(m, bool(p["system"]), TASTE_TOKENS)):
                    if ev["type"] == "content":
                        text.append(ev["text"])
                outs.append("".join(text).strip())
            answers[m["id"]] = outs
    except Exception as e:  # noqa: BLE001
        test.update(state="error", error=str(e)[:300])
        _save_test(new_id, test)
        return test
    finally:
        if before and before.get("model_id") and db.get_model(before["model_id"]) \
                and llm.manager.status().get("model_id") != before["model_id"]:
            try:
                await swapper.load_chat(before["model_id"], int(before.get("ctx") or 8192), None, False)
            except Exception:  # noqa: BLE001
                pass
            finally:
                swapper.done()
    for i, p in enumerate(prompts):
        a_is_new = random.random() < 0.5
        a, b = (answers[new_id][i], answers[old_id][i]) if a_is_new else (answers[old_id][i], answers[new_id][i])
        test["items"].append({"prompt": p["prompt"][:800], "a": a, "b": b, "a_is_new": a_is_new, "pick": ""})
    test["state"] = "ready"
    _save_test(new_id, test)
    autolog.record("models", f"Got a blind taste test ready: {new['name']} against {old['name']} on {len(prompts)} of "
                   "your own messages. Pick the better replies in Models.")
    return test


def public(test: dict[str, Any]) -> dict[str, Any]:
    """A test as the page sees it: which model wrote which reply stays hidden until every pair is picked."""
    done = test.get("state") == "done"
    items = [{k: v for k, v in it.items() if done or k != "a_is_new"} for it in test.get("items", [])]
    return {**{k: v for k, v in test.items() if k != "items"}, "items": items}


def vote(new_id: str, index: int, pick: str) -> dict[str, Any]:
    test = _tests().get(new_id)
    if not test or test.get("state") not in ("ready", "done"):
        raise HTTPException(404, "That taste test isn't ready.")
    if not 0 <= index < len(test["items"]) or pick not in ("a", "b", "tie"):
        raise HTTPException(400, "Pick A, B or a tie.")
    test["items"][index]["pick"] = pick
    if all(it["pick"] for it in test["items"]):
        new_w = sum(1 for it in test["items"] if (it["pick"] == "a") == it["a_is_new"] and it["pick"] != "tie")
        old_w = sum(1 for it in test["items"] if it["pick"] != "tie" and (it["pick"] == "a") != it["a_is_new"])
        test.update(state="done", new_wins=new_w, old_wins=old_w,
                    verdict="new" if new_w > old_w else "old" if old_w > new_w else "tie")
        try:
            from . import compare
            for it in test["items"]:
                winner = "" if it["pick"] == "tie" else (test["new"] if (it["pick"] == "a") == it["a_is_new"] else test["old"])
                compare.vote(compare.VoteIn(winner=winner, models=[test["new"], test["old"]]))
        except Exception:  # noqa: BLE001
            pass
    _save_test(new_id, test)
    return public(test)


# ---------------- better model swaps ----------------

def _offers() -> dict[str, Any]:
    return dict(db.get_setting("model_offers", {}) or {})


def _save_offer(sid: str, offer: dict[str, Any] | None) -> None:
    o = _offers()
    if offer is None:
        o.pop(sid, None)
    else:
        o[sid] = offer
    db.set_setting("model_offers", o)


def _chat_pick(sid: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(recommended chat model entry, installed model row) for a setup."""
    from . import recommend  # late import
    s = recommend.find_setup(sid)
    if not s:
        return None, None
    data = recommend.current()
    # v1.2.3 (Ben's "Realistic pictures" offer had only "Not now"): a setup with no chat model offers its picture model
    for role in ("chat", "image"):
        for p in s.get("picks", []):
            m = data["models"].get(p["model"]) or {}
            if m.get("role") == role and m.get("source") != "soon":
                return m, recommend.installed(m)
    return None, None


async def start_better(sid: str, project: str, label: str) -> dict[str, Any]:
    from . import recommend  # late import
    old = (db.get_setting("last_model", {}) or {}).get("model_id") or ""
    out = await recommend.install(sid, apply_settings=False)
    names = [r.get("name", "") for r in out["results"] if r.get("state") in ("started", "installed")]
    offer = {"project": project, "label": label, "state": "downloading" if out["ok"] else "error", "old": old,
             "names": names, "at": time.time(), "error": "" if out["ok"] else
             "; ".join(r.get("error", "") for r in out["results"] if r.get("error"))[:300]}
    _save_offer(sid, offer)
    if out["ok"]:
        autolog.record("models", f"A better model came out for your {label} setup, so Burrow started downloading "
                       f"{', '.join(names)} while you were away. Your current model stays until you switch.")
    return offer


async def check_offers() -> None:
    """Move downloading offers on: downloaded → measured → taste-tested → ready for you."""
    for sid, offer in _offers().items():
        if offer.get("state") not in ("downloading", "testing"):
            continue
        entry, row = _chat_pick(sid)
        if offer["state"] == "downloading":
            if entry and not row:
                continue  # still downloading
            offer.update(state="testing", new=row["id"] if row else "")
            if row:
                tune(row)
            _save_offer(sid, offer)
        if offer["state"] == "testing":
            new, old = offer.get("new") or "", offer.get("old") or ""
            if new and old and old != new and db.get_model(old) and taste_prompts(1):
                if not away():
                    continue  # the test borrows the graphics card: wait until you're away again
                await run_taste_test(new, old)
            offer["state"] = "ready"
            _save_offer(sid, offer)


def switch(new_id: str) -> dict[str, Any]:
    """Use the new model from now on. The old one stays installed (remove it when you're happy)."""
    m = db.get_model(new_id)
    if not m or m["kind"] not in ("llm", "checkpoint", "diffusion_model"):
        raise HTTPException(404, "That model isn't installed.")
    if m["kind"] == "llm":
        key, before = "last_model", db.get_setting("last_model", None)
        db.set_setting("last_model", {"model_id": new_id, "ctx": tuned_ctx(new_id), "gpu_layers": None})
        said = "It loads next time a chat needs the model."
    else:  # v1.2.3 a picture model: new pictures use it (a chat's own pick and a character's trained look still win)
        key, before = "picture_default", db.get_setting("picture_default", "")
        db.set_setting("picture_default", new_id)
        said = "New pictures use it from now on."
    for sid, offer in _offers().items():
        if offer.get("new") == new_id:
            offer["state"] = "switched"
            _save_offer(sid, offer)
    autolog.record("settings", f"Switched to {m['name']}. {said}", {"kind": "settings", "before": {key: before}})
    return {"ok": True, "name": m["name"]}


# ---------------- the watch ----------------

async def tick() -> str:
    """One look. Returns what it did (for tests)."""
    if not on():
        return "off"
    did = []
    if tune_all():
        did.append("tuned")
    await check_offers()
    if away():  # v0.74.2: tune the loaded chat model's engine settings for this PC (once per model)
        from . import tuneup
        if await tuneup.tick_away():
            did.append("tuneup")
    if away() and db.get_setting("auto_model_downloads", True):
        from . import recommend  # late import
        busy_sids = {sid for sid, o in _offers().items() if o.get("state") in ("downloading", "testing")}
        for n in recommend.newer_available():
            if n["id"] in busy_sids or (_offers().get(n["id"]) or {}).get("state") == "error":
                continue
            await start_better(n["id"], n["project"], n["label"])
            did.append("download")
            break  # one at a time
    return ",".join(did) or "nothing"


async def watch() -> None:
    await asyncio.sleep(60)
    while True:
        try:
            await tick()
        except Exception:  # noqa: BLE001 - the autopilot never stops Burrow
            pass
        await asyncio.sleep(TICK_S)


# ---------------- API ----------------

class VoteIn(BaseModel):
    index: int = Field(..., ge=0, le=20)
    pick: str = Field(..., max_length=4)


class TasteIn(BaseModel):
    old_id: str = Field("", max_length=200)


def _fill_new() -> dict[str, Any]:
    """v1.2.3 offers that became ready without the new model's id (picture setups, before this fix) get it now, so
    the card has a Switch now button."""
    offers = _offers()
    for sid, o in offers.items():
        if o.get("state") == "ready" and not o.get("new"):
            try:
                _entry, row = _chat_pick(sid)
            except Exception:  # noqa: BLE001
                row = None
            if row:
                o["new"] = row["id"]
                _save_offer(sid, o)
    return offers


@router.get("/api/autopilot")
def overview() -> dict[str, Any]:
    tuning = _tuning()
    models = {m["id"]: m["name"] for m in db.list_models("llm")}
    return {
        "on": on(), "downloads": bool(db.get_setting("auto_model_downloads", True)),
        "offers": [{"id": sid, **o} for sid, o in _fill_new().items() if o.get("state") != "dismissed"],
        "tests": [public(t) for t in _tests().values()],
        "tuning": [{"id": k, "name": models[k], **v} for k, v in tuning.items() if k in models],
        "unused": unused(),
        "habits": db.get_setting("habits", {}) or {},
    }


@router.put("/api/autopilot")
def set_on(body: dict[str, bool]) -> dict[str, Any]:
    if "on" in body:
        db.set_setting("model_autopilot", bool(body["on"]))
    if "downloads" in body:
        db.set_setting("auto_model_downloads", bool(body["downloads"]))
    return overview()


@router.post("/api/autopilot/taste/{new_id}")
async def start_taste(new_id: str, body: TasteIn) -> dict[str, Any]:
    from . import busy  # late import
    busy.check(what="start a taste test", with_downloads=False)
    old = body.old_id or (db.get_setting("last_model", {}) or {}).get("model_id") or ""
    if not old or old == new_id:
        raise HTTPException(409, "Pick a different model to test against.")
    return public(await run_taste_test(new_id, old))


@router.post("/api/autopilot/taste/{new_id}/vote")
def post_vote(new_id: str, body: VoteIn) -> dict[str, Any]:
    return vote(new_id, body.index, body.pick)


@router.delete("/api/autopilot/taste/{new_id}")
def drop_test(new_id: str) -> dict[str, Any]:
    t = _tests()
    t.pop(new_id, None)
    db.set_setting("taste_tests", t)
    return {"ok": True}


@router.post("/api/autopilot/switch/{new_id}")
def post_switch(new_id: str) -> dict[str, Any]:
    return switch(new_id)


@router.post("/api/autopilot/offers/{sid}/dismiss")
def dismiss(sid: str) -> dict[str, Any]:
    o = _offers().get(sid)
    if o:
        o["state"] = "dismissed"
        _save_offer(sid, o)
    return {"ok": True}


@router.post("/api/autopilot/remove/{model_id}")
def post_remove(model_id: str) -> dict[str, Any]:
    return {"removed": remove_model(model_id), "unused": unused()}


@router.post("/api/autopilot/tune/{model_id}")
def post_tune(model_id: str) -> dict[str, Any]:
    m = db.get_model(model_id)
    if not m or m["kind"] != "llm":
        raise HTTPException(404, "That chat model isn't installed.")
    rec = tune(m)
    if not rec:
        raise HTTPException(409, "Burrow can't read your graphics card right now, so it can't measure.")
    return rec

