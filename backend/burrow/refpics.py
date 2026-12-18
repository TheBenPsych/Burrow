"""v1.1.1 (batch 27, idea 2) reference pictures keep untrained characters looking the same.

Ben said Yes to this on 2026-12-04 ("reference picture for untrained characters"). A character with no trained look
for the chat's picture model is drawn from a reference picture instead of from words alone:

- The reference is the character's portrait (the picture shown as their face). A character with none gets one by
  itself: the first chat picture with them alone in it becomes their portrait, and a note says so (setting
  "story_refs_auto").
- Later chat and story pictures of them go through the picture editor's "same person, new scene" mode
  (Qwen-Image-2.1, up to 10 reference pictures in one pass, editor.py) with every pictured character's reference.
- Only for word-prompted picture models (Z-Image, Flux and the like): tag models (SDXL anime) keep their own style
  and have trained looks for this.
- Only when the editor is installed: nothing is downloaded by itself (new downloads always ask first).
Setting "story_refs" turns it off.
"""

from __future__ import annotations

import logging
from typing import Any

from . import db

SETTING = "story_refs"
AUTO = "story_refs_auto"
MAX_PEOPLE = 4


def on() -> bool:
    return db.get_setting(SETTING, True) is not False


def ref_of(c: dict[str, Any]) -> str:
    """The character's reference picture (a gallery image id), or ""."""
    rid = c.get("portrait") or ""
    if rid and db.get_image(rid):
        return rid
    try:
        from . import lookbank
        best = lookbank.best(c["id"], 1)
        return best[0] if best else ""
    except Exception:  # noqa: BLE001
        return ""


def plan(conv: dict[str, Any], who: str, prompt: str) -> dict[str, Any] | None:
    """How to draw a chat picture from references: {refs, character_ids, prompt}, or None to draw it as usual."""
    if not on() or not (who or "").strip():
        return None
    from . import editor, pictures, training
    ids = pictures.resolve_who(conv, who)
    if not ids or len(ids) > MAX_PEOPLE:
        return None
    model = pictures.pick_model(conv, ids, prompt)
    if not model or pictures.wants_tags(model) or not editor.ready("qwen"):
        return None
    refs, names = [], []
    for cid in ids:
        c = db.get_character(cid)
        if not c:
            return None
        if training.trained_lora(c, model["id"]):
            return None  # a trained look draws them better with the chat's own model
        r = ref_of(c)
        if not r:
            return None
        refs.append(r)
        names.append(c["name"])
    lines = [f"Picture {i} shows {n}." for i, n in enumerate(names, 1)]
    text = (f"{prompt.strip()}. " + " ".join(lines) + " Keep each person's face, hair and body exactly as in their "
            "picture; new pose, place and clothes as described.")
    return {"refs": refs, "character_ids": ids, "prompt": text}


def start(pic: dict[str, Any], conv: dict[str, Any], shape: str = "") -> dict[str, Any] | None:
    """Start a reference picture for a chat picture. The editor job, or None when it isn't used."""
    p = plan(conv, pic.get("who") or "", pic.get("prompt") or "")
    if not p:
        return None
    from . import editor
    try:
        return editor.manager.start({"prompt": p["prompt"], "refs": p["refs"], "character_ids": p["character_ids"],
                                     "engine": "qwen", "shape": shape or ("wide" if len(p["refs"]) >= 2 else "tall"),
                                     "seed": -1, "image_id": "", "from_chat": True})
    except Exception:  # noqa: BLE001 - draw it the usual way instead
        logging.exception("Reference picture couldn't start")
        return None


def on_picture_job(job: dict[str, Any]) -> None:
    """A chat picture of one character with no reference yet: it becomes their reference (their portrait)."""
    if not on() or db.get_setting(AUTO, True) is False or job.get("state") != "done" or not job.get("images"):
        return
    p = job.get("params") or {}
    ids = list(p.get("character_ids") or [])
    if len(ids) != 1 or p.get("scratch") or p.get("quick"):
        return
    c = db.get_character(ids[0])
    if not c or (c.get("portrait") and db.get_image(c["portrait"])):
        return
    img = job["images"][0]
    db.update_character(c["id"], {"portrait": img["id"]})
    with db.tx() as conn:
        r = conn.execute("SELECT conversation_id FROM message_pictures WHERE job_id = ?", (job["id"],)).fetchone()
    if r:
        try:
            from . import helpful
            helpful.note_now(r[0], f"I saved this picture as {c['name']}'s reference, so later pictures keep their face. "
                                   "You can pick another on their character page.", [], kind="note")
        except Exception:  # noqa: BLE001
            pass


def _register() -> None:
    from . import images
    if on_picture_job not in images.manager.listeners:
        images.manager.listeners.append(on_picture_job)


_register()
