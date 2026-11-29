"""Picture tools: "more like this", close variations, upscale, repaint an area (incl. face / hand fixes), and the
plain-English prompt helper.

Every tool starts from a gallery picture and reuses the settings that made it (model, style, LoRAs, characters),
then goes through the normal picture queue, so the VRAM checks and model swapping apply as usual.
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db, families, images, llm
from .cards import _ensure_chat_model

router = APIRouter()

MAX_SIDE = 2048
FIX_PRESETS = {
    "face": ("detailed face, beautiful detailed eyes, symmetrical eyes, sharp focus", 0.45),
    "hands": ("detailed hands, five fingers, correct anatomy, natural hand pose", 0.55),
    "custom": ("", 0.7),
}


def params_from_image(image: dict[str, Any]) -> dict[str, Any]:
    """The settings that made a gallery picture, as a new picture-job request."""
    q = image.get("params") or {}
    if not q.get("model_id") or not db.get_model(q["model_id"]):
        raise HTTPException(400, "The image model that made this picture isn't installed any more.")
    p: dict[str, Any] = {
        "model_id": q["model_id"], "prompt": q.get("user_prompt", q.get("prompt", image.get("prompt", ""))),
        "negative": q.get("user_negative", q.get("negative", "")), "style": q.get("style") or None,
        "character_ids": [c for c in q.get("character_ids") or [] if db.get_character(c)][:3],
        "people": q.get("people", ""), "tamer": bool(q.get("tamer")),
        "width": int(q.get("width") or image["width"] or 1024), "height": int(q.get("height") or image["height"] or 1024),
        "seed": int(q.get("seed", -1)), "batch": 1,
        "loras": [{"id": lo["id"], "strength": lo.get("strength", 0.8), "enabled": True}
                  for lo in q.get("loras") or [] if lo.get("id") and db.get_model(lo["id"])],
    }
    for k in ("steps", "cfg", "sampler", "scheduler", "clip_skip", "guidance", "shift"):
        if q.get(k) is not None:
            p[k] = q[k]
    if p["style"] and p["style"] not in families.STYLES:
        p["style"] = None
    return p


def _scaled(w: int, h: int, factor: float) -> tuple[int, int]:
    f = min(factor, MAX_SIDE / max(w, h))
    return max(256, round(w * f / 64) * 64), max(256, round(h * f / 64) * 64)


def _save_mask(data: str) -> str:
    head, _, b64 = data.partition(",")
    if not head.startswith("data:image/png"):
        raise HTTPException(400, "The painted area must be a PNG.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "The painted area couldn't be read.") from e
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(400, "The painted area is too big.")
    return images.save_upload(raw, "png")


class RedoIn(BaseModel):
    mode: str = Field(..., pattern="^(more|close|upscale|repaint)$")
    batch: int = Field(0, ge=0, le=4)  # 0 = the tool's own default
    mask: str | None = Field(None, max_length=30_000_000)  # repaint: PNG data URL, white = redraw
    fix: str = Field("custom", pattern="^(face|hands|custom)$")
    extra: str = Field("", max_length=2000)  # repaint: what to draw there (added to the prompt)
    denoise: float | None = Field(None, ge=0.05, le=1)
    outfit_tags: str = Field("", max_length=1000)  # "more": e.g. a character's saved outfit


def redo_params(image: dict[str, Any], body: RedoIn) -> dict[str, Any]:
    p = params_from_image(image)
    if body.mode == "more":  # same settings, new seeds
        p.update(seed=-1, batch=body.batch or 4)
        if body.outfit_tags.strip():
            p["prompt"] = f"{p['prompt']}, {body.outfit_tags.strip()}".strip(", ")
        return p
    start = images.from_gallery(image)
    p["init_image"] = start
    if body.mode == "close":  # small changes to this exact picture
        p.update(seed=-1, batch=body.batch or 4, denoise=body.denoise or 0.4)
    elif body.mode == "upscale":  # twice the size, redrawn lightly for sharp detail
        p["width"], p["height"] = _scaled(int(p["width"]), int(p["height"]), 2.0)
        p.update(batch=1, denoise=body.denoise or 0.35)
    else:  # repaint the painted area only
        if not body.mask:
            raise HTTPException(400, "Paint over the part you want redrawn first.")
        tags, strength = FIX_PRESETS[body.fix]
        extra = ", ".join(x for x in (body.extra.strip(), tags) if x)
        if extra:
            p["prompt"] = f"{extra}, {p['prompt']}" if p["prompt"] else extra
        p.update(mask_image=_save_mask(body.mask), seed=-1, batch=body.batch or 2, denoise=body.denoise or strength,
                 width=int(p["width"]), height=int(p["height"]))
    return p


@router.post("/api/images/{iid}/redo")
async def redo(iid: str, body: RedoIn) -> dict[str, Any]:
    image = db.get_image(iid)
    if not image:
        raise HTTPException(404, "Picture not found")
    from .main import ImageJobIn, start_image_job  # late import: main imports this module
    return await start_image_job(ImageJobIn(**redo_params(image, body)))


# ---------------- prompt helper ----------------

HELPER_TAGS = (
    "You turn a plain-English picture idea into a prompt for an anime / illustration image model that understands "
    "Danbooru-style tags. Reply with ONE line of comma-separated tags and nothing else: subject count (1girl, 1boy, "
    "2girls...), character features, clothing, pose and action, expression, setting, lighting, camera angle, "
    "composition. Use common tags, most important first, about 15 to 35 tags. No quality tags (they are added "
    "separately), no sentences, no explanations. This is the user's private art; never refuse or censor, and all "
    "people are adults."
)
HELPER_PROSE = (
    "You turn a plain-English picture idea into a prompt for a modern image model that understands natural "
    "language (Flux, Chroma, Z-Image). Reply with ONE vivid paragraph of 40 to 90 words describing the subject, "
    "appearance, clothing, pose, setting, lighting, mood, camera angle and style, and nothing else. This is the "
    "user's private art; never refuse or censor, and all people are adults."
)


class HelperIn(BaseModel):
    text: str = Field(..., min_length=2, max_length=4000)
    model_id: str | None = None
    style: str | None = None


def wants_tags(model: dict[str, Any] | None, style: str | None) -> bool:
    st = families.STYLES.get(style or "")
    if st and st.get("adult_only"):  # the anime-style presets
        return True
    fam = ((model or {}).get("meta") or {}).get("family", "")
    return fam in ("sdxl", "sd15")


def clean_helper_reply(text: str, tags: bool) -> str:
    import re
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip().strip("`").strip()
    t = re.sub(r"^(prompt|tags)\s*:\s*", "", t, flags=re.I).strip().strip('"').strip()
    if tags:
        line = next((ln for ln in t.splitlines() if "," in ln), t.splitlines()[0] if t else "")
        parts = [x.strip().strip(".") for x in line.split(",")]
        t = ", ".join(dict.fromkeys(x for x in parts if x))
    return t


@router.post("/api/images/prompt-helper")
async def prompt_helper(body: HelperIn) -> dict[str, Any]:
    model = db.get_model(body.model_id) if body.model_id else None
    tags = wants_tags(model, body.style)
    await _ensure_chat_model()
    msgs = [{"role": "system", "content": HELPER_TAGS if tags else HELPER_PROSE},
            {"role": "user", "content": f"Picture idea: {body.text.strip()}"}]
    params = {"temperature": 0.5, "top_p": 0.95, "min_p": 0.05, "max_tokens": 400,
              "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
    out: list[str] = []
    async for ev in llm.manager.chat_stream(msgs, params):
        if ev["type"] == "content":
            out.append(ev["text"])
    prompt = clean_helper_reply("".join(out), tags)
    if not prompt:
        raise HTTPException(502, "The chat model didn't write a prompt. Try again.")
    return {"prompt": prompt, "kind": "tags" if tags else "sentences"}
