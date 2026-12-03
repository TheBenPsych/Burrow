"""Character cards: the one-sentence character maker, importing SillyTavern / Chub cards, and locked looks.

A *locked look* is the set of picture settings that made a character's chosen portrait (image model, style, LoRAs,
seed, size). Every later picture of that character reuses the LoRAs (and, from the character page, the whole recipe),
so the character keeps looking like themselves. The appearance tags stay in characters.look, used word for word.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import struct
import time
import uuid
import zlib
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, db, images, known, llm, tagger
from .vram import swapper

router = APIRouter()

# Picture settings copied from a gallery image into a character's locked look.
RECIPE_KEYS = ("model_id", "style", "negative", "seed", "width", "height", "steps", "cfg", "sampler", "scheduler",
               "clip_skip", "guidance", "shift", "people")

# Icons Burrow has a drawn picture for (frontend/src/components/glyphs.tsx CHARACTER_ICONS). The app shows the drawing,
# never the emoji; anything else falls back to the character's first letter.
AVATARS = ["🙂", "🦊", "🐺", "🐱", "🧝", "🧙", "🐉", "🦄", "🤖", "👩‍🚀", "🕵️", "🧛", "👻", "💀", "🛡️", "👑",
           "⚔️", "🌙", "🔥", "❤️", "⭐", "🍃", "🎵", "📖"]

MAKER_SYSTEM = (
    "You design characters for a private, uncensored story-writing app. The user gives a short idea; you expand it "
    "into a complete character card. Be vivid and specific, keep everything consistent with the idea, and never "
    "refuse or water it down: it is the user's own fiction. All characters are adults.\n"
    "Reply with ONE JSON object and nothing else, with these keys:\n"
    '  "name": a fitting name,\n'
    '  "avatar": the one emoji from this list that suits them best: ' + " ".join(AVATARS) + ",\n"
    '  "description": one short sentence summing them up,\n'
    '  "system_prompt": 120-250 words, written to the AI as "You are <name>..." covering who they are, '
    "personality, how they talk (with a sample phrase), what they want, and how to stay in character,\n"
    '  "greeting": their first message to the user, in character, 1-3 sentences,\n'
    '  "look": comma-separated picture tags for an image model, starting with "adult", then gender and build, '
    "hair (colour, length, style), eyes, one or two standout features, and the full outfit. No ages in numbers, "
    "no names, no sentences. Exception: a character from an existing anime, manga or game keeps their real name, "
    "and their look starts (after \"adult\") with their exact Danbooru character tag, lowercase, series in brackets "
    "when Danbooru uses one, e.g. \"adult, albedo (overlord), long black hair, yellow eyes, white horns, black "
    "wings, white dress\"."
)


def _err(msg: str, status: int = 400) -> HTTPException:
    return HTTPException(status, msg)


def _char_or_404(cid: str) -> dict[str, Any]:
    c = db.get_character(cid)
    if not c:
        raise _err("Character not found", 404)
    return c


# ---------------- locked looks ----------------

def recipe_from_image(image: dict[str, Any]) -> dict[str, Any]:
    """The settings that made a gallery picture, in the form a character's locked look keeps."""
    p = image.get("params") or {}
    out: dict[str, Any] = {k: p.get(k) for k in RECIPE_KEYS if p.get(k) not in (None, "")}
    if "user_negative" in p:
        out["negative"] = p.get("user_negative") or ""
    out["loras"] = [{"id": lo["id"], "strength": float(lo.get("strength", 0.8))}
                    for lo in p.get("loras") or [] if lo.get("id")]
    out["image_id"] = image["id"]
    out["locked_at"] = time.time()
    return out


def apply_locked_looks(p: dict[str, Any]) -> dict[str, Any]:
    """Add each pictured character's locked-look LoRAs to a picture job (unless the job already has them)."""
    from .training import trained_lora  # late import: training uses this module
    have = {lo.get("id") for lo in p.get("loras") or []}
    extra = []
    for cid in p.get("character_ids") or []:
        ch = db.get_character(cid)
        own = trained_lora(ch or {}, p.get("model_id"))  # their trained look (Stage 6) comes first
        if own and own["id"] not in have:
            extra.append({"id": own["id"], "strength": own["strength"], "enabled": True})
            have.add(own["id"])
        for lo in ((ch or {}).get("look_recipe") or {}).get("loras") or []:
            if lo.get("id") and lo["id"] not in have and db.get_model(lo["id"]):
                extra.append({"id": lo["id"], "strength": float(lo.get("strength", 0.8)), "enabled": True})
                have.add(lo["id"])
    if extra:
        p = {**p, "loras": [*(p.get("loras") or []), *extra]}
    return p


class LockIn(BaseModel):
    image_id: str


@router.post("/api/characters/{cid}/lock-look")
def lock_look(cid: str, body: LockIn) -> dict[str, Any]:
    _char_or_404(cid)
    image = db.get_image(body.image_id)
    if not image:
        raise _err("That picture is gone from the gallery.", 404)
    return db.update_character(cid, {"look_recipe": recipe_from_image(image), "portrait": image["id"]})  # type: ignore[return-value]


@router.delete("/api/characters/{cid}/lock-look")
def unlock_look(cid: str) -> dict[str, Any]:
    _char_or_404(cid)
    return db.update_character(cid, {"look_recipe": {}})  # type: ignore[return-value]


class PortraitIn(BaseModel):
    image_id: str = ""


@router.put("/api/characters/{cid}/portrait")
def set_portrait(cid: str, body: PortraitIn) -> dict[str, Any]:
    _char_or_404(cid)
    if body.image_id and not db.get_image(body.image_id):
        raise _err("That picture is gone from the gallery.", 404)
    return db.update_character(cid, {"portrait": body.image_id})  # type: ignore[return-value]


@router.get("/api/characters/{cid}/portrait")
def portrait_file(cid: str) -> FileResponse:
    c = _char_or_404(cid)
    image = db.get_image(c.get("portrait") or "") if c.get("portrait") else None
    path = config.GALLERY_DIR / image["file"] if image else None
    if not path or not path.exists():
        raise _err("No portrait", 404)
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


class PictureIn(BaseModel):
    prompt: str = Field("", max_length=4000)  # what they're doing; empty = a portrait
    model_id: str | None = None  # needed when the look isn't locked yet
    style: str | None = None
    batch: int = Field(1, ge=1, le=4)
    new_seed: bool = False  # True: same look, fresh pose (ignore the locked seed)
    outfit: str = Field("", max_length=80)  # name of a saved outfit
    expression: str = Field("", max_length=80)  # name of a saved expression


def wardrobe_tags(c: dict[str, Any], kind: str, name: str) -> str:
    """Tags of a character's saved outfit / expression, by name ('' when there's none)."""
    if not name:
        return ""
    for item in ((c.get("wardrobe") or {}).get(kind) or []):
        if isinstance(item, dict) and item.get("name") == name:
            return str(item.get("tags") or "").strip()
    return ""


def picture_params(c: dict[str, Any], body: PictureIn) -> dict[str, Any]:
    """Picture-job settings for this character: the locked look when there is one, else the chosen model."""
    r = c.get("look_recipe") or {}
    model_id = body.model_id or r.get("model_id")
    if not model_id or not db.get_model(model_id):
        raise _err("Pick an image model for this character first.")
    prompt = body.prompt.strip() or "portrait, upper body, looking at viewer, simple background"
    extra = ", ".join(t for t in (wardrobe_tags(c, "outfits", body.outfit), wardrobe_tags(c, "expressions", body.expression)) if t)
    if extra:
        prompt = f"{extra}, {prompt}"
    p: dict[str, Any] = {
        "model_id": model_id, "prompt": prompt, "negative": r.get("negative", ""), "batch": body.batch,
        "seed": -1 if body.new_seed or not r.get("seed") or body.prompt.strip() or extra else int(r["seed"]),
        "loras": [{"id": lo["id"], "strength": lo["strength"], "enabled": True}
                  for lo in r.get("loras") or [] if db.get_model(lo["id"])],
        "style": body.style if body.style is not None else r.get("style") or None,
        "character_ids": [c["id"]], "people": r.get("people", ""),
    }
    if model_id == r.get("model_id"):  # same model: reuse the exact size and sampler settings too
        for k in ("width", "height", "steps", "cfg", "sampler", "scheduler", "clip_skip", "guidance", "shift"):
            if r.get(k) is not None:
                p[k] = r[k]
    return apply_locked_looks(p)  # adds their trained look, if they have one


@router.post("/api/characters/{cid}/picture")
async def character_picture(cid: str, body: PictureIn) -> dict[str, Any]:
    c = _char_or_404(cid)
    if not (c.get("look") or "").strip():
        raise _err("Add their appearance tags first (or press \"Write it for me\"), so pictures know what they look like.")
    from .main import start_image_job, ImageJobIn  # late import: main imports this module
    return await start_image_job(ImageJobIn(**picture_params(c, body)))


# ---------------- one-sentence character maker ----------------

class IdeaIn(BaseModel):
    idea: str = Field(..., min_length=2, max_length=2000)


def parse_card_reply(text: str) -> dict[str, Any]:
    """Pull the JSON card out of a model's reply (it may wrap it in ``` fences or add chatter)."""
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    start = t.find("{")
    data: dict[str, Any] = {}
    while start >= 0:
        depth, end, in_str, esc = 0, -1, False, False
        for i in range(start, len(t)):
            ch = t[i]
            if in_str:
                esc = (ch == "\\") and not esc
                if ch == '"' and not esc:
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end < 0:
            break
        try:
            data = json.loads(t[start:end + 1])
            break
        except ValueError:
            start = t.find("{", start + 1)
    if not isinstance(data, dict) or not data:
        raise _err("The chat model didn't write a usable character. Press \"Write it for me\" again, or try a "
                   "bigger chat model.", 502)
    out = {k: str(data.get(k) or "").strip() for k in ("name", "avatar", "description", "system_prompt", "greeting", "look")}
    out["name"] = out["name"][:80] or "New character"
    out["avatar"] = out["avatar"][:8] or "🙂"
    out["look"] = out["look"][:2000]
    if out["look"] and not out["look"].lower().startswith("adult"):
        out["look"] = "adult, " + out["look"]
    return out


def _gpu_jobs() -> bool:
    from . import busy  # late import
    return busy.gpu_jobs()


async def _ensure_chat_model() -> None:
    if llm.manager.status()["state"] == "ready":
        return
    if swapper.swapped_out is not None:
        await swapper.ensure_chat(images_busy=images.manager.busy)
        return
    last = db.get_setting("last_model") or {}
    if last.get("model_id") and db.get_model(last["model_id"]) and llm.manager.status()["state"] != "loading" \
            and not _gpu_jobs():
        # Nothing loaded, but you've used a chat model before: bring it back instead of making you go load it.
        await swapper.load_chat(last["model_id"], int(last.get("ctx") or db.get_setting("default_ctx", 8192)),
                                last.get("gpu_layers"), False)
        return
    raise llm.LoadError("Load a chat model first (model menu at the top of a chat): it writes the character.",
                        code="not_loaded")


@router.post("/api/characters/generate")
async def generate_character(body: IdeaIn) -> dict[str, Any]:
    """Expand a one-line idea into a full character (not saved: the UI shows it for editing first)."""
    await _ensure_chat_model()
    params = {"temperature": 0.9, "top_p": 0.95, "min_p": 0.05, "max_tokens": 1500,
              "extra": {"chat_template_kwargs": {"enable_thinking": False}}}
    text: list[str] = []
    named = known.find_in_text(body.idea)[:1]
    hint = (f"\nThis is {named[0]['name'].title()}, a known character: the image model knows them by the tag "
            f"\"{named[0]['tag']}\"." if named else "")
    msgs = [{"role": "system", "content": MAKER_SYSTEM},
            {"role": "user", "content": f"Character idea: {body.idea.strip()}{hint}"}]
    async for ev in llm.manager.chat_stream(msgs, params):
        if ev["type"] == "content":
            text.append(ev["text"])
    out = parse_card_reply("".join(text))
    if named:  # the exact tag, even if the model described them in its own words
        out["look"] = known.add_tag(out["look"] or "adult", named[0]["tag"])
    return out


# ---------------- importing SillyTavern / Chub cards ----------------

def png_text_chunks(data: bytes) -> dict[str, str]:
    """tEXt / zTXt / iTXt chunks of a PNG, keyword -> text."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    out: dict[str, str] = {}
    i = 8
    while i + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + n]
        i += 12 + n
        try:
            if kind == b"tEXt":
                k, _, v = body.partition(b"\0")
                out[k.decode("latin-1")] = v.decode("latin-1")
            elif kind == b"zTXt":
                k, _, v = body.partition(b"\0")
                out[k.decode("latin-1")] = zlib.decompress(v[1:]).decode("latin-1")
            elif kind == b"iTXt":
                k, _, rest = body.partition(b"\0")
                comp, _method, rest = rest[0], rest[1], rest[2:]
                _lang, _, rest = rest.partition(b"\0")
                _tk, _, v = rest.partition(b"\0")
                out[k.decode("latin-1")] = (zlib.decompress(v) if comp else v).decode("utf-8")
        except (ValueError, IndexError, zlib.error, UnicodeDecodeError):
            continue
        if kind == b"IEND":
            break
    return out


def card_from_png(data: bytes) -> dict[str, Any]:
    chunks = png_text_chunks(data)
    for key in ("ccv3", "chara"):  # v3 cards also keep a v2 copy in "chara"
        if key in chunks:
            try:
                return json.loads(base64.b64decode(chunks[key]).decode("utf-8"))
            except (ValueError, binascii.Error, UnicodeDecodeError):
                continue
    raise ValueError("no character data")


def card_to_character(card: dict[str, Any]) -> dict[str, Any]:
    """Turn a Character Card (V1 / V2 / V3, as used by SillyTavern and Chub) into a Burrow character."""
    d = card.get("data") if isinstance(card.get("data"), dict) else card
    name = str(d.get("name") or d.get("char_name") or "Imported character").strip()[:80]

    def f(*keys: str) -> str:
        for k in keys:
            v = d.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip().replace("{{char}}", name).replace("<BOT>", name) \
                    .replace("{{user}}", "the user").replace("<USER>", "the user")
        return ""

    desc, personality, scenario = f("description", "char_persona"), f("personality"), f("scenario", "world_scenario")
    examples, sys_extra = f("mes_example", "example_dialogue"), f("system_prompt")
    post = f("post_history_instructions")
    parts = [sys_extra or f"You are {name}. Stay in character at all times and write as {name}."]
    if desc:
        parts.append(f"# About {name}\n{desc}")
    if personality:
        parts.append(f"# Personality\n{personality}")
    if scenario:
        parts.append(f"# Scenario\n{scenario}")
    if examples:
        parts.append(f"# Example dialogue (style guide only)\n{examples}")
    if post:
        parts.append(post)
    short = f("creator_notes", "creatorcomment") or desc
    short = re.sub(r"\s+", " ", short)
    lore = []
    book = d.get("character_book") if isinstance(d.get("character_book"), dict) else None
    for e in (book or {}).get("entries") or []:
        if isinstance(e, dict) and str(e.get("content") or "").strip() and e.get("enabled", True):
            keys = e.get("keys") or e.get("key") or []
            if isinstance(keys, str):
                keys = [k.strip() for k in keys.split(",")]
            lore.append({"title": str(e.get("name") or e.get("comment") or ", ".join(keys[:3]) or "Lore")[:120],
                         "keys": [str(k).strip() for k in keys if str(k).strip()][:20],
                         "content": str(e["content"]).strip()})
    return {"name": name, "avatar": "🙂", "description": short[:160] + ("…" if len(short) > 160 else ""),
            "system_prompt": "\n\n".join(parts), "greeting": f("first_mes", "char_greeting"), "look": "", "lore": lore}


class ImportIn(BaseModel):
    filename: str = Field("", max_length=300)
    data: str = Field(..., max_length=40_000_000)  # base64 (or a data: URL) of a .png or .json card


@router.post("/api/characters/import")
def import_character(body: ImportIn) -> dict[str, Any]:
    raw = body.data.split(",", 1)[1] if body.data.startswith("data:") else body.data
    try:
        data = base64.b64decode(raw, validate=False)
    except (ValueError, binascii.Error) as e:
        raise _err("That file couldn't be read.") from e
    is_png = data.startswith(b"\x89PNG")
    try:
        card = card_from_png(data) if is_png else json.loads(data.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as e:
        raise _err("That file has no character card inside. Use a character card .png or .json from SillyTavern, "
                   "Chub or a similar site.") from e
    if not isinstance(card, dict):
        raise _err("That file has no character card inside.")
    c = card_to_character(card)
    lore = c.pop("lore")
    out = db.create_character(c)
    if is_png:  # keep the card art as their portrait
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.png"
        (config.GALLERY_DIR / name).write_bytes(data)
        w, h = images.png_size(config.GALLERY_DIR / name)
        img = db.add_image(name, w or 0, h or 0, f"Card art for {c['name']}",
                           {"imported_card": True, "character_ids": [out["id"]]})
        changes: dict[str, Any] = {"portrait": img["id"]}
        if tagger.have_model():  # the picture reader is there: read their look from the card art too
            try:
                changes["look"] = tagger.describe(data)["look"]
            except Exception:  # noqa: BLE001 - the look stays empty, as before; "Read their portrait" can try again
                pass
        out = db.update_character(out["id"], changes) or out
    return {**out, "lore": lore}


# ---------------- a character from a picture ----------------

@router.get("/api/tagger")
def tagger_status() -> dict[str, Any]:
    """Is the picture reader (for "Start from a picture") downloaded, or downloading?"""
    return tagger.status()


@router.post("/api/tagger/fetch")
def tagger_fetch() -> dict[str, Any]:
    tagger.fetch_in_background()
    return tagger.status()


class DescribeIn(BaseModel):
    data: str = Field("", max_length=40_000_000)  # base64 (or a data: URL) of a picture file
    image_id: str = Field("", max_length=64)  # or a picture already in the gallery (e.g. a character's portrait)
    keep: bool = True  # save an uploaded picture to the gallery, so it can be the character's portrait


def _as_png(data: bytes) -> tuple[bytes, int, int]:
    """Any picture file → PNG bytes (no bigger than 2048 on the long side), width, height."""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise _err("That file isn't a picture Burrow can read. Use a PNG, JPG or WEBP.")
    h, w = img.shape[:2]
    if max(h, w) > 2048:
        f = 2048 / max(h, w)
        img = cv2.resize(img, (round(w * f), round(h * f)), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise _err("That picture couldn't be saved.")
    return buf.tobytes(), w, h


@router.post("/api/characters/describe-picture")
def describe_picture(body: DescribeIn) -> dict[str, Any]:
    """Read a picture and suggest "Appearance for pictures" tags (and a name, for a character the tagger knows).
    Runs on the CPU, never on the graphics card. Nothing about the character is saved here."""
    if body.image_id:
        img = db.get_image(body.image_id)
        if not img or not (config.GALLERY_DIR / img["file"]).exists():
            raise _err("That picture isn't in the gallery any more.", 404)
        data = (config.GALLERY_DIR / img["file"]).read_bytes()
    elif body.data:
        raw = body.data.split(",", 1)[1] if body.data.startswith("data:") else body.data
        try:
            data = base64.b64decode(raw, validate=False)
        except (ValueError, binascii.Error) as e:
            raise _err("That file couldn't be read.") from e
        img = None
    else:
        raise _err("Pick a picture first.")
    if not tagger.have_model():
        tagger.fetch_in_background()
        raise _err("The picture reader is still downloading (one time only). Try again when it's done.", 409)
    try:
        out = tagger.describe(data)
    except MemoryError as e:
        raise _err(str(e), 503) from e
    except ValueError as e:
        raise _err(str(e)) from e
    except Exception as e:  # noqa: BLE001 - a broken download: fetch it again next time
        tagger.MODEL_FILE.unlink(missing_ok=True)
        raise _err(f"The picture reader didn't work ({e}). Press the button again to download it afresh.", 500) from e
    if img is None and body.keep:
        png, w, h = _as_png(data)
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.png"
        (config.GALLERY_DIR / name).write_bytes(png)
        img = db.add_image(name, w, h, "Uploaded picture for a new character", {"uploaded": True})
    out["image_id"] = img["id"] if img else ""
    return out
