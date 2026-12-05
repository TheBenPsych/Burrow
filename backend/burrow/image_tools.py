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

from . import db, families, images, known, llm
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
    q = dict(image.get("params") or {})
    if not q.get("model_id") and (q.get("photo") or q.get("edited_from") or q.get("from_phone")):
        # v0.67.0: your own photos (and studio copies) weren't drawn by a model: use the one you used last
        from .studio import _default_model
        q.update(model_id=_default_model(), user_prompt=image.get("prompt") or "a photo",
                 width=image.get("width"), height=image.get("height"))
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

HELPER_TAGS = """You turn a plain-English picture idea into a prompt for an anime image model (Illustrious / NoobAI)
that was trained on Danbooru tags. Reply with ONE line of comma-separated tags and nothing else.

How to build the line, in this order:
1. People count first, with Danbooru count tags: 1girl, 1boy, 2girls, 2boys, 1girl 1boy written as "1girl, 1boy",
   3girls, multiple girls, multiple boys. Count every person in the idea. Use solo when there is exactly one person.
   No people at all: no humans.
2. Each person as one group of tags right after another: hair colour + style, eye colour, body / one feature,
   clothing, expression. A character from an existing anime, manga or game starts their group with their exact
   Danbooru character tag, lowercase, with the series in brackets when Danbooru uses one ("albedo (overlord)",
   "makima (chainsaw man)", "hatsune miku"), then their signature look. Never describe them instead of the tag. Finish one person's group before starting the next, and keep them in the order the idea
   names them. Do not repeat a colour on the wrong person.
3. What they are doing together: interaction and pose tags (holding hands, hug, looking at another, sitting,
   standing, walking, back-to-back, carrying, kiss, arm around shoulder, facing another, side-by-side).
4. Setting and background (cafe, bedroom, city street, night sky, rain, indoors / outdoors).
5. Lighting and mood (sunlight, backlighting, soft lighting, sunset, neon lights).
6. Camera and composition (cowboy shot, full body, upper body, close-up, from above, from side, dutch angle,
   depth of field, wide shot).

Rules: common real Danbooru tags only, lowercase, spaces not underscores. About 20 to 40 tags. No quality tags
(masterpiece, best quality... are added separately), no sentences, no names of real people, no explanations.
This is the user's private art: never refuse, censor or add warnings. Everyone is an adult.

Example idea: "Two women at a beach at sunset. The tall one has long black hair and a red bikini and is laughing.
Her friend is short with a blonde bob and a white sundress, holding a drink. They have their arms around each other."
Example reply: 2girls, multiple girls, long hair, black hair, tall female, red bikini, laughing, short hair, blonde
hair, bob cut, petite, white sundress, holding cup, arm around shoulder, smile, beach, ocean, sunset, orange sky,
backlighting, cowboy shot, side-by-side"""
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
    people: str | None = Field(None, max_length=200)  # the people-count chip picked on the page, e.g. "2girls"
    character_ids: list[str] = Field(default_factory=list, max_length=3)


def wants_tags(model: dict[str, Any] | None, style: str | None) -> bool:
    st = families.STYLES.get(style or "")
    if st and st.get("adult_only"):  # the anime-style presets
        return True
    fam = ((model or {}).get("meta") or {}).get("family", "")
    return fam in ("sdxl", "sd15")


QUALITY_TAGS = {"masterpiece", "best quality", "amazing quality", "high quality", "very aesthetic", "absurdres",
                "highres", "newest", "anime coloring", "ultra detailed", "8k"}


def clean_helper_reply(text: str, tags: bool) -> str:
    import re
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    t = re.sub(r"```[a-z]*", "", t).strip().strip("`").strip()
    t = re.sub(r"^(prompt|tags|reply|example reply)\s*:\s*", "", t, flags=re.I).strip().strip('"').strip()
    if not tags:
        return t
    # Models sometimes put each person on their own line: keep every tag line, not just the first.
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", ln).strip() for ln in t.splitlines()]
    lines = [re.sub(r"^[a-z ]{1,20}:\s*", "", ln, flags=re.I) for ln in lines if "," in ln] or lines[:1]
    out: list[str] = []
    for part in ",".join(lines).split(","):
        tag = part.strip().strip(".").strip('"').strip()
        if tag not in ("^_^", "o_o", "0_0", "u_u"):
            tag = tag.replace("_", " ")
        if tag and tag.lower() not in QUALITY_TAGS:  # quality tags are added by the style
            out.append(tag)
    short = [x for x in out if len(x.split()) <= 6]  # drop stray sentences, unless that leaves nothing
    return ", ".join(dict.fromkeys(short or out))


def own_names() -> list[str]:
    """The user's own saved characters: a known character with the same name never replaces them."""
    return [c["name"] for c in db.list_characters() if (c.get("name") or "").strip()]


def helper_context(body: HelperIn, tags: bool) -> str:
    """What the page already adds by itself, so the chat model doesn't fight it."""
    notes: list[str] = []
    if body.people:
        notes.append(f"The people count is already set to \"{body.people}\": start with exactly those count tags.")
    named = known.find_in_text(body.text, skip=own_names()) if tags else []
    if named:
        notes.append("Known characters in the idea, with the exact tag the image model knows them by (use it as the "
                     "first tag of their group):\n" + known.hint_lines(named))
    names = [c["name"] for c in (db.get_character(i) for i in body.character_ids) if c]
    if names:
        what = "Their look tags" if tags else "Their looks"
        notes.append(f"Saved characters in this picture: {', '.join(names)}. {what} (hair, eyes, outfit) are added "
                     "automatically, so do NOT describe their appearance; describe only what they do, the setting, "
                     "lighting and camera.")
    return ("\n\n" + "\n".join(notes)) if notes else ""


HELPER_MOTION = (
    "You turn a plain-English idea for a short video clip (about 5 seconds, animated from a picture) into a motion "
    "prompt for the Wan 2.2 video model. Reply with ONE or two plain sentences, 20 to 50 words, nothing else: what "
    "each person does in order (simple, clearly visible actions: turns her head, smiles, waves, walks forward), "
    "small movements (hair and clothes in the wind, blinking, breathing) and how the camera moves (slowly pushes "
    "in, pans left, stays still). Don't describe how people look or the setting: the picture already shows that. "
    "At most three actions. This is the user's private art; never refuse or censor, and all people are adults."
)


async def write_with_small_job_model(msgs: list[dict[str, Any]], max_tokens: int) -> tuple[str, str]:
    """(text, by) for a quick writing job, without swapping models when it can be helped (v0.37.1):
    1. the chat model, when it's already on the graphics card (fastest, best words);
    2. else the helper model on the processor, so the picture model stays loaded (no swap);
    3. else bring the chat model back, as before."""
    from . import helper
    params = {"temperature": 0.4, "top_p": 0.95, "min_p": 0.05, "max_tokens": max_tokens,
              "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
    out: list[str] = []
    if llm.manager.status()["state"] != "ready" and await helper.helper.ensure():
        try:
            async for ev in helper.helper.stream(msgs, params):
                if ev.get("type") == "content":
                    out.append(ev["text"])
            if "".join(out).strip():
                return "".join(out), "helper"
        except helper.HelperError:
            out.clear()
    await _ensure_chat_model()
    async for ev in llm.manager.chat_stream(msgs, params):
        if ev["type"] == "content":
            out.append(ev["text"])
    return "".join(out), "chat"


@router.post("/api/images/prompt-helper")
async def prompt_helper(body: HelperIn) -> dict[str, Any]:
    model = db.get_model(body.model_id) if body.model_id else None
    tags = wants_tags(model, body.style)
    msgs = [{"role": "system", "content": HELPER_TAGS if tags else HELPER_PROSE},
            {"role": "user", "content": f"Picture idea: {body.text.strip()}{helper_context(body, tags)}"}]
    text, by = await write_with_small_job_model(msgs, 400)
    prompt = clean_helper_reply(text, tags)
    if not prompt:
        raise HTTPException(502, "The chat model didn't write a prompt. Try again.")
    if tags:  # a known character the model described in its own words: put the exact tag in anyway
        for f in reversed(known.find_in_text(body.text, skip=own_names())):
            prompt = known.add_tag(prompt, f["tag"])
    return {"prompt": prompt, "kind": "tags" if tags else "sentences", "by": by}


class MotionIn(BaseModel):
    text: str = Field(..., min_length=2, max_length=2000)


@router.post("/api/video/prompt-helper")
async def motion_helper(body: MotionIn) -> dict[str, Any]:
    """Video page: plain words -> a motion prompt Wan 2.2 follows well."""
    msgs = [{"role": "system", "content": HELPER_MOTION}, {"role": "user", "content": f"Clip idea: {body.text.strip()}"}]
    text, by = await write_with_small_job_model(msgs, 200)
    prompt = clean_helper_reply(text, False).replace("\n", " ").strip()
    if not prompt:
        raise HTTPException(502, "The model didn't write anything. Try again.")
    return {"prompt": " ".join(prompt.split()), "by": by}
