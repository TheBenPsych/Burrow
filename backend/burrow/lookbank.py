"""v0.93.0 a look that gets better with use (idea batch 18, card 3).

Every picture of a character that scores high on face match (facematch.GOOD) goes into their look bank. Only
pictures you keep count: one you delete drops out by itself. When the bank holds enough good, varied pictures, an
inbox card offers to retrain their look from them, once (it uses the graphics card for a while, so it asks).

Variety: at most PER_PROMPT pictures from the same request, so thirty copies of one pose don't make a stiff look.
"""

from __future__ import annotations

import time
from typing import Any

from . import db

KEY = "look_bank"
FULL = 30  # pictures in the bank before the offer to retrain a trained look
FIRST = 15  # v1.1.1 (batch 27, 5): a character with no trained look yet is offered training sooner
PER_PROMPT = 3
KEEP = 60  # the most kept per character (the best scores stay)
OFFER_EVERY_S = 30 * 86400


def _all() -> dict[str, list[dict[str, Any]]]:
    got = db.get_setting(KEY, {}) or {}
    return got if isinstance(got, dict) else {}


def entries(cid: str) -> list[dict[str, Any]]:
    """The bank's pictures that are still in the gallery, best first."""
    return sorted((e for e in _all().get(cid) or [] if db.get_image(e.get("id") or "")),
                  key=lambda e: -int(e.get("score") or 0))


def best(cid: str, n: int) -> list[str]:
    return [e["id"] for e in entries(cid)[:n]]


def count(cid: str) -> int:
    return len(entries(cid))


def add(cid: str, image: dict[str, Any], score: int) -> bool:
    """Put a picture in a character's bank if it scored well and the bank doesn't hold enough like it already."""
    from . import facematch
    params = image.get("params") or {}
    if score < facematch.GOOD or params.get("superseded") or params.get("quick") or params.get("scratch"):
        return False
    banks = _all()
    bank = [e for e in banks.get(cid) or [] if db.get_image(e.get("id") or "")]
    if any(e["id"] == image["id"] for e in bank):
        return False
    prompt = str(params.get("user_prompt") or image.get("prompt") or "").strip().lower()[:300]
    if sum(1 for e in bank if e.get("prompt") == prompt) >= PER_PROMPT:
        return False
    bank.append({"id": image["id"], "score": int(score), "prompt": prompt, "at": time.time()})
    bank.sort(key=lambda e: -int(e.get("score") or 0))
    banks[cid] = bank[:KEEP]
    db.set_setting(KEY, banks)
    maybe_offer(cid, image["id"])
    return True


def _offers() -> dict[str, float]:
    got = db.get_setting("look_bank_offers", {}) or {}
    return got if isinstance(got, dict) else {}


def needed(c: dict[str, Any]) -> int:
    """Good pictures before the offer: fewer for a first look than for a retrain."""
    return FULL if (c.get("trained") or {}).get("lora_id") else FIRST


def train_minutes(n: int) -> int:
    """About how long training from n pictures takes on this PC (learned from earlier runs)."""
    from . import training
    batch = 2
    pics = min(n, training.BEST_HIGH)
    return max(5, round(training.estimate_s(training.preset_steps("normal", pics, batch), batch, 1024) / 60))


def chat_of(image_id: str) -> str:
    """The chat a picture was drawn in ("" when it wasn't a chat picture)."""
    with db.tx() as conn:
        r = conn.execute("SELECT conversation_id FROM message_pictures WHERE image_ids LIKE ? ORDER BY created_at DESC",
                         (f"%{image_id}%",)).fetchone()
    return r[0] if r else ""


def maybe_offer(cid: str, image_id: str = "") -> dict[str, Any] | None:
    """Once the bank holds enough: one inbox card, and a card in the chat the picture came from, asking to train (or
    retrain) the look, with how long it takes (again at most once a month)."""
    from . import inbox
    c = db.get_character(cid)
    n = count(cid)
    if not c or n < needed(c) or time.time() - _offers().get(cid, 0) < OFFER_EVERY_S:
        return None
    offers = _offers()
    offers[cid] = time.time()
    db.set_setting("look_bank_offers", offers)
    trained = bool((c.get("trained") or {}).get("lora_id"))
    what = "Retrain" if trained else "Train"
    mins = train_minutes(n)
    body = (f"{n} of your pictures of {c['name']} matched their face very well and show them in different scenes. "
            f"Training a look from them makes {c['name']} steadier in every picture. It takes about {mins} minutes "
            "on the graphics card (pictures and chat wait until it's done), so it's best started when you step away."
            + (" Your current look is kept until the new one is ready." if trained else ""))
    chat = chat_of(image_id) if image_id else ""
    if chat:
        try:
            from . import helpful
            helpful.note_now(chat, f"{what} {c['name']}'s look from your {n} best pictures? About {mins} minutes.",
                             [{"label": f"{what} now", "detail": body, "do": {"type": "lookbank_train", "value": cid}},
                              {"label": "Not now", "detail": "", "do": {"type": "skip", "value": ""}}], kind="open")
        except Exception:  # noqa: BLE001 - the inbox card is still there
            pass
    return inbox.add("approval", f"{what} {c['name']}'s look from your best pictures?", body,
                     [f"{what} now", "Not now"], ref={"handler": "lookbank", "cid": cid})


def _answer(item: dict[str, Any], text: str) -> str:
    from . import inbox
    if not inbox.yes(text) and not text.lower().startswith(("retrain", "train")):
        return "OK. The pictures stay in the bank; you can train from the character's Train look page any time."
    cid = item["ref"].get("cid") or ""
    c = db.get_character(cid)
    if not c:
        return "That character was deleted."
    return start_retrain(c)


def start_retrain(c: dict[str, Any]) -> str:
    from . import training
    tr = training.trainer
    if tr.task and not tr.task.done():
        return "Burrow is training another look right now. Try again from their Train look page when it's done."
    ids = best(c["id"], training.BEST_HIGH)
    if len(ids) < training.MIN_PICKED:
        return "Some of those pictures were deleted, so there aren't enough any more."
    old = tr.get(c["id"])
    if old and old.get("state") == "collecting":
        tr.stop_collecting(old)
    tr.discard(c["id"])
    s = tr.new(c)
    tr.add_from_gallery(s, ids)
    t = c.get("trained") or {}
    lora = db.get_model(t.get("lora_id") or "") if t.get("lora_id") else None
    base = ((lora or {}).get("meta") or {}).get("base_model_id") or ""
    settings: dict[str, Any] = {"preset": "normal"}
    if base and db.get_model(base):
        settings["base_model_id"] = base
    try:
        tr.start(c, settings, t.get("trigger") or "")
    except Exception as e:  # noqa: BLE001 - HTTPException with a readable reason
        detail = getattr(e, "detail", "") or str(e)
        return f"The pictures are ready on {c['name']}'s Train look page, but training didn't start: {detail}"
    return f"Training {c['name']}'s look from {len(ids)} of your best pictures. Follow it on their Train look page."


def view(cid: str) -> dict[str, Any]:
    e = entries(cid)
    c = db.get_character(cid) or {}
    return {"count": len(e), "full": needed(c) if c else FULL, "ids": [x["id"] for x in e]}


def _register() -> None:
    from . import inbox
    inbox.on_answer("lookbank", _answer)


_register()
