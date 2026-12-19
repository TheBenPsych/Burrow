"""LoRA training (Stage 6): teach the image model one character's face and outfit, so every picture of them matches.

How it works, start to finish (one character at a time, one training at a time):

1. Practice pictures. Burrow draws about 24 pictures of the character with their locked look (same model, style,
   settings, face touch-up), each with a different pose, angle, expression and place.
2. Picking. You untick the ones that don't look right. 15 to 30 good pictures is best.
3. Captions. Each picture gets booru tags: the trigger word, the character's appearance tags and what the picture
   shows. Burrow knows those because it drew them, so no tagger model is needed.
4. Training. Burrow unloads the chat model and the image engine (training needs the whole graphics card), checks the
   card and RAM really have room, then runs kohya-ss sd-scripts (sdxl_train_network.py) as a hidden child process.
   Progress, time left and the loss come from its progress bar. Cancel stops it at once. If free RAM ever drops
   below the safety floor, Burrow stops it to protect the PC.
5. Done. The LoRA lands in Models → Image models and is attached to the character (character.trained), so every
   picture of them (Characters, Images, chat pictures) adds it with the trigger word automatically.

The trainer lives in its own venv (/opt/train-venv) that borrows ComfyUI's PyTorch, see docker/Dockerfile.
Tests point BURROW_TRAINER_SCRIPT at tests/fake_trainer.py.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import cards, comfy, config, db, downloads, gpu, hold, host, images, lineage, llm, lookbank, sdxltrain, warm
from .vram import swapper

router = APIRouter()

TRAINER_DIR = Path(os.environ.get("BURROW_TRAINER_DIR", str(config.ENGINES_DIR / "sd-scripts") if config._NATIVE
                                  else "/opt/sd-scripts"))
TRAINER_PYTHON = os.environ.get("BURROW_TRAINER_PYTHON", host.venv_python(config.ENGINES_DIR / "train-venv")
                                if config._NATIVE else "/opt/train-venv/bin/python")
TRAINER_SCRIPT = os.environ.get("BURROW_TRAINER_SCRIPT", str(TRAINER_DIR / "sdxl_train_network.py"))
TRAIN_DIR = config.DATA_DIR / "training"
LOG_FILE = config.LOG_DIR / "training.log"

# Image model families the trainer understands (sdxl covers Illustrious, NoobAI, Pony and JANKU).
TRAINABLE = ("sdxl", "zimage")  # v1.1.2 (batch 27, 4): Z-Image through Musubi Tuner (zimagetrain.py)
SAVES = 3  # the run is saved at 1/3 and 2/3 of the way, and at the end
SAVES_DIR = "burrow-saves"
MIN_PICKED, BEST_LOW, BEST_HIGH, MAX_PICKED = 10, 15, 30, 60

# Sensible defaults for an SDXL/Illustrious character LoRA on a 24 GB card (Ben's plan: rank 16, alpha 8).
# How long to train is counted in passes over each picture (steps = pictures x passes / batch), so a small set
# doesn't get drilled for hours. 60 to 100 passes is the usual sweet spot for one character.
PRESETS = {
    "quick": {"label": "Quick", "passes": 50, "hint": "A first try. Good enough to see if the look sticks."},
    "normal": {"label": "Normal", "passes": 90, "hint": "Recommended. The face and outfit stay the same."},
    "thorough": {"label": "Thorough", "passes": 160, "hint": "For tricky looks (scars, tattoos, patterns)."},
}


def preset_steps(preset: str, pictures: int, batch: int) -> int:
    passes = PRESETS.get(preset, PRESETS["normal"])["passes"]
    return max(300, min(4000, -(-max(pictures, 1) * passes // max(batch, 1))))


DEFAULTS: dict[str, Any] = {"preset": "normal", "steps": 900, "rank": 16, "alpha": 8, "learning_rate": 1.2e-4,
                            "batch": 2, "resolution": 1024, "strength": 0.8, "optimizer": "AdamW8bit"}
OPTIMIZERS = ("AdamW8bit", "AdamW", "Prodigy")

# VRAM the trainer needs (MB): SDXL UNet in bf16 + LoRA + 8-bit optimizer, gradient checkpointing, cached captions.
VRAM_NEED = {1: 10500, 2: 13000, 3: 15500, 4: 18000}
# Without gradient checkpointing (the "memory saver") each step is about a third faster but needs much more VRAM.
# Burrow turns it off when the card clearly has room, and turns it back on by itself if the card still runs out.
# Windows doesn't say "out of memory" when the card is full: the NVIDIA driver quietly spills into normal RAM and every
# step gets 20 to 100 times slower. So fast mode needs a wide margin, and a spill seen once turns it off on this PC.
VRAM_FAST = {1: 16000, 2: 23000}
SPILL_FACTOR = 3.0  # a step this many times slower than a normal step means the card spilled into RAM
RAM_MIN_MB = 5000   # below this it doesn't start at all
SEC_PER_STEP = 2.8  # first guess for an RTX 3090 at batch 2, 1024 px; learned after each run (even a cancelled one)
PREP_S = 180        # loading the model and studying the pictures before step 1
WATCH_EVERY = 5.0

# Practice-picture ideas: different framing, angle, expression, pose and place, so the LoRA learns the person,
# not one pose or one background.
VARIATIONS = [
    "portrait, upper body, looking at viewer, smile, simple background",
    "close-up, face focus, looking at viewer, white background",
    "full body, standing, white background",
    "cowboy shot, hands on hips, outdoors, park, daylight",
    "upper body, from side, looking away, indoors, soft lighting",
    "sitting, chair, cafe, indoors, warm lighting",
    "full body, walking, city street, evening",
    "upper body, from behind, looking back, simple background",
    "portrait, laughing, closed eyes, simple background",
    "cowboy shot, arms crossed, serious, grey background",
    "upper body, three-quarter view, bedroom, morning light",
    "full body, sitting on bench, outdoors, trees",
    "portrait, surprised, open mouth, simple background",
    "upper body, holding cup, kitchen, sunlight",
    "cowboy shot, waving, beach, blue sky",
    "close-up, sad, looking down, rain",
    "upper body, from above, looking up, library",
    "full body, leaning against wall, alley, night",
    "portrait, blush, smile, sunset",
    "upper body, reading book, window light",
    "cowboy shot, from below, dramatic lighting",
    "full body, running, field, wind",
    "upper body, thinking, hand on own chin, simple background",
    "portrait, profile, from side, dark background",
    "upper body, head tilt, smile, flower field",
    "cowboy shot, standing, hand in pocket, snow, winter",
    "full body, kneeling, wooden floor, indoors",
    "upper body, angry, frown, simple background",
    "portrait, wink, looking at viewer, colorful background",
    "cowboy shot, looking to the side, market, crowd",
]


# Clothing words: appearance tags that mention one of these are the outfit, the rest is the person (face, hair, body,
# scars, accessories like glasses or a ring). Lets a picture or a practice set change clothes without fighting the look.
CLOTHES = ("shirt", "blouse", "overalls", "scarf", "dress", "jacket", "coat", "pants", "trousers", "jeans", "shorts",
           "skirt", "apron", "sweater", "hoodie", "cardigan", "uniform", "armor", "armour", "boots", "shoes", "sneakers",
           "sandals", "gloves", "hat", "cap", "cloak", "cape", "robe", "kimono", "yukata", "suit", "necktie", "vest",
           "bikini", "swimsuit", "underwear", "bra", "panties", "lingerie", "stockings", "thighhighs", "pantyhose",
           "socks", "pajamas", "towel", "corset", "leotard", "bodysuit", "tank top", "t-shirt", "crop top", "outfit",
           "clothes", "clothing", "sleeves", "long-sleeved", "short-sleeved", "sleeveless", "turtleneck", "tunic",
           "nude", "naked", "topless", "bottomless", "undressed", "nipples")
_CLOTHES_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in CLOTHES) + r")s?\b", re.I)

# Practice-picture outfits for "learn the person, not the outfit".
OTHER_OUTFITS = ["black dress", "hoodie, jeans", "white t-shirt, denim shorts", "pajamas", "winter coat, knit hat",
                 "kimono", "business suit", "tank top, cargo pants", "sweater, long skirt", "leather jacket, black pants",
                 "sports jersey, track pants", "sundress"]
# Uncensored practice set (opt-in, adults only): one in four pictures fully undressed, one in four partly, so the LoRA
# learns the same body with or without clothes. Clothing is its own caption tag, so a scene's clothing words win later.
NUDE = "nude, completely nude"
PARTLY = ["underwear", "lingerie", "bath towel", "topless, jeans", "swimsuit", "open shirt, panties"]
OUTFIT_MODES = ("same", "varied", "varied_nsfw")
# Words that make a look read as underage. Such a character never gets undressed practice pictures.
_MINOR_RE = re.compile(r"\b(child|children|kid|kids|toddler|baby face|infant|loli|lolita|shota|shotacon|underage|"
                       r"preteen|pre-teen|teen|teens|teenage|teenager|young (girl|boy)|little (girl|boy)|schoolgirl|"
                       r"schoolboy|school uniform|serafuku|elementary|middle school|high school|aged down|"
                       r"(1[0-7]|[1-9]) ?(years? old|yo|y/o))\b", re.I)


def minor_coded(look: str) -> bool:
    return bool(_MINOR_RE.search(look or ""))


def outfit_for(k: int, outfits: str) -> str:
    """Clothing words for practice batch k ("" = the usual outfit from the look)."""
    if outfits == "varied":
        return OTHER_OUTFITS[k % len(OTHER_OUTFITS)] if k % 3 else ""  # two in three wear something else
    if outfits == "varied_nsfw":
        return ["", OTHER_OUTFITS[k % len(OTHER_OUTFITS)], PARTLY[(k // 4) % len(PARTLY)], NUDE][k % 4]
    return ""


def is_clothing(tag: str) -> bool:
    return bool(_CLOTHES_RE.search(tag))


def split_look(look: str) -> tuple[str, str]:
    """(the person, the outfit) from a character's appearance tags."""
    person, outfit = [], []
    for t in (look or "").split(","):
        t = t.strip()
        if t:
            (outfit if is_clothing(t) else person).append(t)
    return ", ".join(person), ", ".join(outfit)


def look_for(look: str, prompt: str) -> str:
    """The appearance tags to draw with: the whole look, or only the person when the picture asks for other clothes
    (or none), so the usual outfit doesn't fight the prompt."""
    if not prompt:
        return look
    person, outfit = split_look(look)
    usual = {m.lower().rstrip("s") for m in _CLOTHES_RE.findall(outfit)}
    asked = {m.lower().rstrip("s") for m in _CLOTHES_RE.findall(prompt)}
    if asked - usual:  # something they don't usually wear ("black dress", "nude"), not just "her scarf blowing"
        return person or look
    return look


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return s[:24] or "character"


def default_trigger(name: str) -> str:
    return f"{slug(name)}_burrow"


def with_trigger(look: str, trigger: str) -> str:
    """Put the trigger word into a character's appearance tags (after a leading "adult", which anime styles need first)."""
    look = look.strip().strip(",").strip()
    if not trigger or trigger.lower() in [t.strip().lower() for t in look.split(",")]:
        return look
    if not look:
        return trigger
    head, sep, rest = look.partition(",")
    if head.strip().lower() == "adult":
        return f"adult, {trigger}{', ' + rest.strip() if rest.strip() else ''}"
    return f"{trigger}, {look}"


def trained_looks(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Every trained look of a character that's switched on and installed: the main one first, then the ones for
    other model families (v0.53.0 "one character, two styles", kept in trained["styles"])."""
    t = (c or {}).get("trained") or {}
    if t.get("off"):
        return []
    out = []
    for entry in [t, *(t.get("styles") or [])]:
        lo = db.get_model(entry.get("lora_id") or "") if entry.get("lora_id") else None
        if lo:
            out.append({"lora": lo, "trigger": entry.get("trigger") or t.get("trigger", ""),
                        "strength": float(entry.get("strength", t.get("strength", DEFAULTS["strength"])))})
    return out


RANK = {"exact": 3, "good": 2, "unknown": 1}


def trained_lora(c: dict[str, Any], model_id: str | None = None) -> dict[str, Any] | None:
    """The character's own trained LoRA that fits the image model about to be used best (None if none fits)."""
    looks = trained_looks(c)
    if not looks:
        return None
    m = db.get_model(model_id) if model_id else None
    best, best_rank, level = None, 0, "unknown"
    for look in looks:
        lv = lineage.fit(look["lora"], m) if m else "unknown"
        # v0.51: a look trained on an Illustrious model isn't put on a Pony or realistic model any more (it barely
        # shows there and only muddies the picture); pictures of this character are sent to a model it fits
        if RANK.get(lv, 0) > best_rank:
            best, best_rank, level = look, RANK[lv], lv
    if not best:
        return None
    from .looktune import tuned  # v0.93.0: the strength tuned for this look on this picture model, if there is one
    strength = tuned((c or {}).get("trained") or {}, best["lora"]["id"], model_id)
    return {"id": best["lora"]["id"], "strength": best["strength"] if strength is None else strength,
            "trigger": best["trigger"], "fit": level, "tuned": strength is not None}


def look_model(c: dict[str, Any]) -> dict[str, Any] | None:
    """The image model a character's pictures should use: the model their trained look was made on, else the model
    of their locked look (None when neither is installed)."""
    mid = ((c or {}).get("look_recipe") or {}).get("model_id")
    locked = db.get_model(mid) if mid else None
    looks = trained_looks(c)
    # v0.53.0: a look trained on the family's base model (or any model) also fits the locked look's model: that one
    # draws, since it's the model they were made to look right on
    if locked and (not looks or any(lineage.usable(lineage.fit(lk["lora"], locked)) for lk in looks)):
        return locked
    for lk in looks:
        base = lineage.trained_base(lk["lora"])
        if base and lineage.is_family_base(base):
            # trained on the family's plain base model: a finished model of that family draws nicer pictures
            others = [m for m in db.list_models("checkpoint") if not lineage.is_family_base(m)]
            better = lineage.best_model_for([lk["lora"]], others)
            if better and lineage.fit(lk["lora"], better) in ("exact", "good"):
                return better
        if base:
            return base
    return locked


def installed() -> bool:
    """The SDXL trainer is there: its own venv (Docker), or set up on the picture engine's Python (Windows app)."""
    return Path(TRAINER_SCRIPT).exists() and (Path(TRAINER_PYTHON).exists() or sdxltrain.parts_ok())


def _speed() -> float:
    try:
        # a speed learned from a crawling run (before v0.7.17 those were saved too) would make every estimate hours long
        return min(float(db.get_setting("train_sec_per_step", SEC_PER_STEP)), SPILL_FACTOR * SEC_PER_STEP)
    except (TypeError, ValueError):
        return SEC_PER_STEP


def estimate_s(steps: int, batch: int, resolution: int) -> int:
    per = _speed() * (batch / 2) * (resolution / 1024) ** 2
    return int(PREP_S + steps * per)


def _hms(s: str) -> int | None:
    try:
        parts = [int(x) for x in s.split(":")]
    except ValueError:
        return None
    total = 0
    for p in parts:
        total = total * 60 + p
    return total


STEP_RE = re.compile(r"steps:\s*\d+%.*?(\d+)/(\d+)\s*\[([\d:]+)<([\d:?]+)(?:,\s*([\d.]+)(s/it|it/s))?(?:.*?avr_loss=([\d.]+))?")
PHASES = [
    (re.compile(r"caching latents", re.I), "Studying the pictures (one time)…"),
    (re.compile(r"caching text encoder|text encoder outputs", re.I), "Reading the captions…"),
    (re.compile(r"load(ing)? (stable diffusion|sdxl|checkpoint|model)|building u-?net|loading u-?net", re.I),
     "Loading the image model into the trainer…"),
    (re.compile(r"saving (model|checkpoint)|model saved", re.I), "Saving the LoRA…"),
]


def parse_line(line: str) -> dict[str, Any]:
    """Turn one line of trainer output into progress: {step, steps, eta_s, sec_per_step, loss} or {phase}."""
    m = STEP_RE.search(line)
    if m:
        out: dict[str, Any] = {"step": int(m.group(1)), "steps": int(m.group(2))}
        eta = _hms(m.group(4)) if "?" not in m.group(4) else None
        if eta is not None:
            out["eta_s"] = eta
        if m.group(5):
            v = float(m.group(5))
            out["sec_per_step"] = v if m.group(6) == "s/it" else (1 / v if v else None)
        if m.group(7):
            out["loss"] = float(m.group(7))
        return out
    for rx, text in PHASES:
        if rx.search(line):
            return {"phase": text}
    return {}


# ---------------- sessions ----------------


def _wipe(path: Path) -> None:
    """Delete a folder; Windows can hold a file open for a moment after a process ends, so try a few times."""
    for _ in range(10):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.3)


class Trainer:
    """One training session per character (kept in data/training/<character>/session.json so reloads keep it)."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, Any]] = {}
        self.proc: asyncio.subprocess.Process | None = None
        self.task: asyncio.Task[None] | None = None
        self.running_cid: str | None = None
        self._cancel = False
        images.manager.listeners.append(self._picture_done)

    # ---------- storage ----------

    @staticmethod
    def _file(cid: str) -> Path:
        return TRAIN_DIR / cid / "session.json"

    def get(self, cid: str) -> dict[str, Any] | None:
        if cid not in self.sessions:
            try:
                s = json.loads(self._file(cid).read_text())
            except (OSError, ValueError):
                return None
            if s.get("state") in ("training", "preparing"):  # Burrow was restarted mid-run: that run is gone
                s.update(state="error", error="Burrow was closed while training, so the training stopped. Press "
                                              "Start training to run it again.")
            if s.get("state") == "collecting" and not any(j in images.manager.jobs for j in s.get("job_ids") or []):
                s["state"] = "picking"
            self.sessions[cid] = s
        return self.sessions[cid]

    def save(self, s: dict[str, Any]) -> None:
        self.sessions[s["character_id"]] = s
        f = self._file(s["character_id"])
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: v for k, v in s.items() if not k.startswith("_")}))
        tmp.replace(f)

    def discard(self, cid: str) -> None:
        self.sessions.pop(cid, None)
        shutil.rmtree(TRAIN_DIR / cid, ignore_errors=True)

    def new(self, c: dict[str, Any]) -> dict[str, Any]:
        s = {"id": uuid.uuid4().hex[:12], "character_id": c["id"], "name": c["name"], "state": "new",
             "trigger": ((c.get("trained") or {}).get("trigger") or default_trigger(c["name"])),
             "image_ids": [], "picked": [], "job_ids": [], "want": 0, "progress": {}, "error": "",
             "settings": dict(DEFAULTS), "created_at": time.time()}
        self.save(s)
        return s

    # ---------- 1. practice pictures ----------

    def collect(self, c: dict[str, Any], count: int, outfits: str = "same", model_id: str = "") -> dict[str, Any]:
        r = c.get("look_recipe") or {}
        if not r.get("model_id") and not model_id:
            raise HTTPException(400, f"Lock {c['name']}'s look first (Characters → Edit → Make 4 pictures → Lock this "
                                     "look), or pick a model to draw the practice pictures with. Training copies that look.")
        model = db.get_model(model_id or r["model_id"])
        if not model:
            raise HTTPException(400, "The image model of the locked look isn't installed any more.")
        fam = (model.get("meta") or {}).get("family", "")
        if fam not in TRAINABLE:
            raise HTTPException(400, f"Training works with SDXL-type image models (Illustrious, NoobAI, Pony, SDXL) for "
                                     f"now, and {c['name']}'s look uses {model['name']}. Lock a look made with an SDXL-"
                                     "type model to train.")
        if not (c.get("look") or "").strip():
            raise HTTPException(400, "Add appearance tags first, so every practice picture shows the same person.")
        if outfits == "varied_nsfw" and minor_coded(c.get("look") or ""):
            raise HTTPException(400, f"{c['name']}'s appearance tags read as underage, so Burrow won't make uncensored "
                                     "practice pictures. Untick Uncensored, or change the tags if the character is an adult.")
        if hold.busy():
            raise HTTPException(409, hold.message("practice pictures"))
        s = self.get(c["id"]) or self.new(c)
        if s["state"] in ("training", "preparing"):
            raise HTTPException(409, "This character is training right now.")
        if not s["image_ids"] and r.get("image_id") and db.get_image(r["image_id"]):
            s["image_ids"].append(r["image_id"])  # the locked portrait is the best example there is
            s["picked"].append(r["image_id"])
        first = len(s["image_ids"]) // 2 + len(s["job_ids"])  # "Make more" carries on with new ideas
        jobs = []
        n = 0
        while n < count:
            batch = min(2, count - n)
            k = first + len(jobs)
            idea = VARIATIONS[k % len(VARIATIONS)]
            wear = outfit_for(k, outfits)
            if wear:
                idea = f"adult, {wear}, {idea}" if outfits == "varied_nsfw" else f"{wear}, {idea}"
            p = cards.picture_params(c, cards.PictureIn(prompt=idea, batch=batch, new_seed=True,
                                                        model_id=model["id"] if model_id else None))
            if model_id and model_id != r.get("model_id"):
                # practice pictures for another style (v0.53.0): only add-ons that fit this model, and its own style
                p["loras"] = [lo for lo in p.get("loras") or []
                              if db.get_model(lo["id"]) and lineage.usable(lineage.fit(db.get_model(lo["id"]), model))]
                p["style"] = None
            p["training"] = s["id"]
            try:
                jobs.append(images.manager.start(p))
            except images.ImageError as e:
                if not jobs:
                    raise HTTPException(409, str(e)) from e
                break
            n += batch
        s["job_ids"] = [*[j for j in s["job_ids"] if j in images.manager.jobs and
                          images.manager.jobs[j]["state"] in ("queued", "preparing", "running")], *[j["id"] for j in jobs]]
        s["want"] = s.get("want", 0) + n
        s["outfits"] = outfits
        if model_id:
            s["draw_model_id"] = model["id"]
        s.update(state="collecting", error="")
        self.save(s)
        return self.view(s)

    def _picture_done(self, job: dict[str, Any]) -> None:
        sid = (job.get("params") or {}).get("training")
        if not sid:
            return
        s = next((x for x in self.sessions.values() if x["id"] == sid), None)
        if not s:
            return
        new = [im["id"] for im in job.get("images") or [] if im.get("id") and im["id"] not in s["image_ids"]]
        s["image_ids"].extend(new)
        s["picked"].extend(new)  # picked unless you untick it
        live = [j for j in s["job_ids"] if images.manager.jobs.get(j, {}).get("state") in ("queued", "preparing", "running")
                and j != job["id"]]
        s["job_ids"] = live
        if job.get("state") == "error" and not s.get("error"):
            s["error"] = job.get("error") or "A practice picture failed."
        if not live and s["state"] == "collecting":
            s["state"] = "picking"
        self.save(s)

    def stop_collecting(self, s: dict[str, Any]) -> None:
        for j in s.get("job_ids") or []:
            images.manager.cancel(j)
        s["job_ids"] = []
        if s["state"] == "collecting":
            s["state"] = "picking"
        self.save(s)

    # ---------- 2. picking + 3. captions ----------

    def pick(self, s: dict[str, Any], ids: list[str]) -> dict[str, Any]:
        known = set(s["image_ids"])
        s["picked"] = [i for i in dict.fromkeys(ids) if i in known]
        self.save(s)
        return self.view(s)

    def add_from_gallery(self, s: dict[str, Any], ids: list[str]) -> dict[str, Any]:
        for i in ids:
            if db.get_image(i) and i not in s["image_ids"]:
                s["image_ids"].append(i)
                s["picked"].append(i)
        if s["state"] == "new":
            s["state"] = "picking"
        self.save(s)
        return self.view(s)

    def add_upload(self, s: dict[str, Any], c: dict[str, Any], data: str) -> dict[str, Any]:
        """One of your own pictures: saved to the gallery, read by the picture reader (on the processor) for its
        booru tags, and added (ticked) to the training set. The tags become its caption."""
        import base64
        import binascii
        from . import tagger
        raw = data.split(",", 1)[1] if data.startswith("data:") else data
        try:
            blob = base64.b64decode(raw, validate=False)
        except (ValueError, binascii.Error) as e:
            raise HTTPException(400, "That file couldn't be read.") from e
        try:
            png, w, h = cards._as_png(blob)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, "That file isn't a picture Burrow can read (use PNG, JPG or WebP).") from e
        shows, tagged = "", False
        if tagger.have_model():
            try:
                general, _ = tagger.raw_tags(blob)
                keep = [t for t, _p in general[:40] if not t.startswith("rating")]
                shows, tagged = ", ".join(t.replace("_", " ") for t in keep), True
            except Exception:  # noqa: BLE001 - no tags: the caption is the trigger word and look
                pass
        else:
            tagger.fetch_auto()  # tests turn the download off
        if tagger.NUDE_RE.search(shows) and minor_coded(c.get("look") or ""):
            raise HTTPException(400, f"{c['name']}'s appearance tags read as underage, so Burrow won't train on "
                                     "uncensored pictures of them.")
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.png"
        (config.GALLERY_DIR / name).write_bytes(png)
        im = db.add_image(name, w, h, f"Training picture for {c['name']}",
                          {"uploaded": True, "training_upload": c["id"], "user_prompt": shows,
                           "character_ids": [c["id"]]})
        s["image_ids"].append(im["id"])
        s["picked"].append(im["id"])
        if s["state"] == "new":
            s["state"] = "picking"
        s["uploads"] = s.get("uploads", 0) + 1
        self.save(s)
        out = self.view(s) or {}
        out["tagged"] = tagged
        return out

    @staticmethod
    def caption(c: dict[str, Any], image: dict[str, Any], trigger: str) -> str:
        """Booru tags for one picture: trigger word, the character's appearance tags, then what this picture shows."""
        p = image.get("params") or {}
        shows = (p.get("user_prompt") if p.get("user_prompt") is not None else image.get("prompt") or "").strip()
        tags: list[str] = []
        seen: set[str] = set()
        look = look_for(c.get("look") or "", shows)  # same rule as when it was drawn
        for t in [trigger, *look.split(","), *shows.split(",")]:
            t = re.sub(r"^\((.*):[\d.]+\)$", r"\1", t.strip()).strip()
            while t.startswith("(") and t.count("(") > t.count(")"):  # an edge of a "(tags:1.2)" group, but keep
                t = t[1:].strip()                                     # a known tag like "albedo (overlord)" whole
            while t.endswith(")") and t.count(")") > t.count("("):
                t = t[:-1].strip()
            if t and t.lower() not in seen:
                tags.append(t)
                seen.add(t.lower())
        return ", ".join(tags)

    # ---------- 4. training ----------

    def plan(self, s: dict[str, Any], c: dict[str, Any]) -> dict[str, Any]:
        st = {**DEFAULTS, **(s.get("settings") or {})}
        return {"settings": st, "estimate_s": estimate_s(int(st["steps"]), int(st["batch"]), int(st["resolution"])),
                "vram_need_mb": VRAM_NEED.get(int(st["batch"]), 13000)}

    @config.on_loop
    def start(self, c: dict[str, Any], settings: dict[str, Any], trigger: str) -> dict[str, Any]:
        s = self.get(c["id"])
        if not s:
            raise HTTPException(400, "Make the practice pictures first.")
        if self.task and not self.task.done():
            other = self.sessions.get(self.running_cid or "", {}).get("name", "another character")
            raise HTTPException(409, f"Burrow is already training {other}. One at a time keeps your PC safe.")
        if s["state"] == "collecting":
            raise HTTPException(409, "Wait for the practice pictures to finish (or press Stop making pictures).")
        picked = [i for i in s["picked"] if db.get_image(i)]
        if len(picked) < MIN_PICKED:
            raise HTTPException(400, f"Pick at least {MIN_PICKED} pictures ({BEST_LOW} to {BEST_HIGH} is best). You have "
                                     f"{len(picked)}. Press Make more pictures to get extra.")
        if len(picked) > MAX_PICKED:
            raise HTTPException(400, f"That's a lot of pictures. Pick {MAX_PICKED} or fewer ({BEST_LOW} to {BEST_HIGH} is best).")
        # v0.53.0: train on any installed SDXL-type model: the family's base model makes a look that works on every
        # model of that family; else the model the practice pictures were drawn with, else the locked look's model
        want = settings.get("base_model_id") or s.get("draw_model_id") or (c.get("look_recipe") or {}).get("model_id") or ""
        model = db.get_model(want)
        if not model and want == settings.get("base_model_id"):
            raise HTTPException(400, "That model to train on isn't installed.")
        if not model or not images.model_path(model).exists():
            raise HTTPException(400, "Pick a model to train on (the image model of the locked look isn't installed any "
                                     "more).")
        fam = (model.get("meta") or {}).get("family")
        if fam not in TRAINABLE:
            raise HTTPException(400, f"Training works with SDXL-type models (Illustrious, NoobAI, Pony, SDXL) and Z-Image "
                                     f"for now, and {model['name']} isn't one. Pick another model to train on.")
        if fam == "zimage":
            from . import zimagetrain
            if not zimagetrain.trainable(model):
                raise HTTPException(400, f"{model['name']} is a smaller copy that can't be trained. Train on the full "
                                         "Z-Image file (Get it in Models), and the look works on the smaller copy too.")
            if not zimagetrain.ready(model):
                raise HTTPException(409, "Get the Z-Image trainer first (the Get it button on this page).")
        elif not installed():
            raise HTTPException(409, "Get the look trainer first (the Get the trainer button on this page)."
                                if config._NATIVE else "The trainer isn't installed in this copy of Burrow yet. Update "
                                "Burrow (Settings → Update) and try again.")
        trigger = re.sub(r"[^A-Za-z0-9_]+", "_", (trigger or s["trigger"]).strip()).strip("_")[:40] or default_trigger(c["name"])
        st = {**DEFAULTS, **{k: v for k, v in settings.items() if v is not None and k != "base_model_id"}}
        if st.get("preset") in PRESETS and not settings.get("steps"):
            st["steps"] = preset_steps(st["preset"], len(picked), int(st["batch"]))
        if st["optimizer"] not in OPTIMIZERS:
            st["optimizer"] = DEFAULTS["optimizer"]
        st["steps"] = max(100, min(int(st["steps"]), 6000))
        st["rank"] = max(4, min(int(st["rank"]), 64))
        st["alpha"] = max(1, min(int(st["alpha"]), st["rank"]))
        st["batch"] = max(1, min(int(st["batch"]), 4))
        st["resolution"] = 768 if int(st["resolution"]) < 900 else 1024
        st["learning_rate"] = max(1e-6, min(float(st["learning_rate"]), 1e-2))
        st["strength"] = max(0.1, min(float(st["strength"]), 1.5))
        s.update(trigger=trigger, settings=st, picked=picked, state="preparing", error="", lora_id="",
                 progress={"phase": "Getting ready…", "step": 0, "steps": st["steps"],
                           "eta_s": estimate_s(st["steps"], st["batch"], st["resolution"])},
                 started_at=time.time(), finished_at=None)
        self.save(s)
        self._cancel = False
        self.running_cid = c["id"]
        self.task = asyncio.create_task(self._run(s, model))
        return self.view(s)

    def cancel(self, s: dict[str, Any]) -> dict[str, Any]:
        if s["state"] == "collecting":
            self.stop_collecting(s)
            return self.view(s)
        if self.running_cid == s["character_id"] and self.task and not self.task.done():
            self._cancel = True
            s["progress"] = {**s.get("progress", {}), "phase": "Stopping…"}
            if self.proc and self.proc.returncode is None:
                _kill(self.proc)
        return self.view(s)

    def _say(self, s: dict[str, Any], phase: str) -> None:
        s["progress"] = {**s.get("progress", {}), "phase": phase}
        hold.take("training", f"Burrow is training {s['name']}'s look")

    async def _make_room(self, s: dict[str, Any]) -> None:
        """Training needs the whole card: put the chat model away and close the image engine."""
        self._say(s, "Waiting for pictures to finish…")
        waited = 0.0
        from . import busy  # late import
        while (busy.gpu_jobs() or llm.manager.active) and waited < 900:
            if self._cancel:
                return
            await asyncio.sleep(0.5)
            waited += 0.5
        if busy.gpu_jobs() or llm.manager.active:
            raise TrainError("Pictures or a chat reply were still running after 15 minutes, so training didn't start.")
        warm.preloader.cancel(wait=0.5)
        st = llm.manager.status()
        if st["state"] in ("ready", "loading"):
            self._say(s, f"Unloading chat model {st['model_name']}…")
            swapper.swapped_out = db.get_setting("last_model") or {"model_id": st["model_id"], "ctx": st["ctx"]}
            await llm.manager.unload()
        if comfy.manager.running():
            self._say(s, "Closing the image engine…")
            await comfy.manager.stop()
        gpu.invalidate()

    def _check_room(self, st: dict[str, Any]) -> list[str]:
        """Check the card and RAM really have room. Returns extra trainer flags; raises TrainError if it can't fit.
        Sets st["fast"] when there's room to train without the memory saver."""
        flags: list[str] = []
        st["fast"] = False
        g = gpu.status(0)
        if g.get("available"):
            free = g["total_mb"] - g["used_mb"] - config.VRAM_SAFETY_MB
            st["fast"] = free >= VRAM_FAST.get(st["batch"], 10**9) and not db.get_setting("train_no_fast", False)
            while st["batch"] > 1 and free < VRAM_NEED[st["batch"]]:
                st["batch"] -= 1  # smaller batches need less VRAM (slower, same result)
            if free < VRAM_NEED[st["batch"]]:
                raise TrainError(
                    f"Training needs about {VRAM_NEED[1] / 1024:.1f} GB of free VRAM and only {max(free, 0) / 1024:.1f} GB "
                    "is safely free, even with the chat and image models closed. Close games or other programs that use "
                    "the graphics card and try again. Burrow stopped to protect your PC.", "too_big")
        r = warm.ram()
        if r["total_mb"]:
            if r["available_mb"] < RAM_MIN_MB:
                raise TrainError(
                    f"Only {r['available_mb'] / 1024:.1f} GB of RAM is free{'' if host.DESKTOP else ' inside Docker'}, "
                    f"and training needs at least {RAM_MIN_MB / 1024:.0f} GB. Close other programs"
                    f"{'' if host.DESKTOP else ', or give Docker more memory'}, then try again.", "low_ram")
        # Load the model straight into VRAM instead of building it in RAM first: Docker often gets only half the
        # PC's RAM, and the card has room to spare once chat and pictures are put away.
        flags.append("--lowram")
        return flags

    def _dataset(self, s: dict[str, Any], c: dict[str, Any], model: dict[str, Any], run: Path) -> Path:
        """Pictures + captions + the trainer's dataset file. File names have no spaces (trainers dislike them)."""
        st = s["settings"]
        img_dir = run / "img"
        shutil.rmtree(run, ignore_errors=True)
        img_dir.mkdir(parents=True)
        n = 0
        for iid in s["picked"]:
            im = db.get_image(iid)
            src = config.GALLERY_DIR / im["file"] if im else None
            if not im or not src or not src.exists():
                continue
            n += 1
            dest = img_dir / f"{n:03d}{src.suffix.lower() or '.png'}"
            try:
                os.link(src, dest)
            except OSError:
                shutil.copy2(src, dest)
            if (model.get("meta") or {}).get("family") == "zimage":
                from . import zimagetrain
                dest.with_suffix(".txt").write_text(zimagetrain.caption(c, im, s["trigger"]))
            else:
                dest.with_suffix(".txt").write_text(self.caption(c, im, s["trigger"]))
        if n < MIN_PICKED:
            raise TrainError(f"Only {n} of the picked pictures are still in the gallery. Pick at least {MIN_PICKED}.")
        base = run / "base.safetensors"
        try:
            base.symlink_to(images.model_path(model))
        except OSError:
            base = images.model_path(model)
        res = int(st["resolution"])
        s["image_count"] = n
        if (model.get("meta") or {}).get("family") == "zimage":
            from . import zimagetrain
            (run / "dataset.toml").write_text(zimagetrain.dataset_toml(img_dir, run / "cache", res, int(st["batch"])))
            return base
        toml = (
            "[general]\nenable_bucket = true\ncaption_extension = \".txt\"\nshuffle_caption = false\nkeep_tokens = 1\n\n"
            f"[[datasets]]\nresolution = {res}\nbatch_size = {int(st['batch'])}\nmin_bucket_reso = {res // 2}\n"
            f"max_bucket_reso = {res * 3 // 2}\nbucket_reso_steps = 64\n\n"
            f"  [[datasets.subsets]]\n  image_dir = \"{img_dir}\"\n  num_repeats = 1\n"
        )
        (run / "dataset.toml").write_text(toml)
        s["image_count"] = n
        return base

    def command(self, s: dict[str, Any], run: Path, base: Path, extra: list[str]) -> list[str]:
        st = s["settings"]
        cmd = [
            sdxltrain.python(), TRAINER_SCRIPT,
            f"--pretrained_model_name_or_path={base}",
            f"--dataset_config={run / 'dataset.toml'}",
            f"--output_dir={run / 'out'}", f"--output_name={s['trigger']}", "--save_model_as=safetensors",
            "--save_precision=fp16",
            "--network_module=networks.lora", f"--network_dim={int(st['rank'])}", f"--network_alpha={int(st['alpha'])}",
            "--network_train_unet_only", "--cache_text_encoder_outputs", "--cache_text_encoder_outputs_to_disk",
            "--cache_latents", "--cache_latents_to_disk", "--no_half_vae",
            f"--learning_rate={st['learning_rate']}", f"--unet_lr={st['learning_rate']}",
            f"--max_train_steps={int(st['steps'])}", "--lr_scheduler=cosine", f"--lr_warmup_steps={int(st['steps']) // 20}",
            "--mixed_precision=bf16", "--sdpa", "--min_snr_gamma=5",
            "--max_data_loader_n_workers=1", "--seed=42", "--max_token_length=225",
            f"--training_comment=Burrow character LoRA for {s['name']}, trigger {s['trigger']}",
        ]
        if not st.get("fast"):
            cmd.append("--gradient_checkpointing")
        if s.get("vpred"):  # v0.53.0: a v-prediction base (most NoobAI merges) has to be trained the same way
            cmd += ["--v_parameterization", "--zero_terminal_snr"]
        if int(st["steps"]) >= 300:  # v0.53.0: two saves along the way, so you can pick the one that looks most like them
            cmd.append(f"--save_every_n_steps={int(st['steps']) // SAVES}")
        if st["optimizer"] == "Prodigy":
            cmd += ["--optimizer_type=Prodigy", "--learning_rate=1", "--unet_lr=1",
                    "--optimizer_args", "decouple=True", "weight_decay=0.01", "use_bias_correction=True",
                    "safeguard_warmup=True"]
        else:
            cmd.append(f"--optimizer_type={st['optimizer']}")
        return cmd + extra

    async def _run(self, s: dict[str, Any], model: dict[str, Any]) -> None:
        cid = s["character_id"]
        run = TRAIN_DIR / cid / "run"
        log = None
        try:
            hold.take("training", f"Burrow is training {s['name']}'s look")
            await self._make_room(s)
            if self._cancel:
                raise TrainCancelled()
            c = db.get_character(cid)
            if not c:
                raise TrainError("The character was deleted.")
            self._say(s, "Checking your graphics card…")
            extra = await asyncio.to_thread(self._check_room, s["settings"])
            self._say(s, "Writing captions…")
            base = await asyncio.to_thread(self._dataset, s, c, model, run)
            s["vpred"] = lineage.is_vpred(model)
            s["state"] = "training"
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            log = open(LOG_FILE, "w", buffering=1)
            if (model.get("meta") or {}).get("family") == "zimage":  # v1.1.2 Z-Image: its own trainer, start to end
                await self._run_zimage(s, c, model, run, log)
                return
            while True:
                cmd = self.command(s, run, base, extra)
                self._say(s, "Starting the trainer…")
                s["progress"].update(step=0, steps=s["settings"]["steps"])
                self.save(s)
                log.write(f"Burrow {config.VERSION}: training {s['name']} ({s['trigger']}), {s['image_count']} pictures"
                          f"{', fast (no memory saver)' if s['settings'].get('fast') else ''}\n" + " ".join(cmd) + "\n\n")
                code, tail = await self._launch(s, cmd, run, log, sdxltrain.env())
                if self._cancel:
                    raise TrainCancelled()
                if s.get("_ram_stop"):
                    raise TrainError("Free RAM got too low while training, so Burrow stopped it to keep your PC "
                                     "responsive. Close other programs and try again.", "low_ram")
                out = run / "out" / f"{s['trigger']}.safetensors"
                if s.pop("_spill", False) and s["settings"].get("fast"):
                    s["settings"]["fast"] = False  # the card filled up and slowed to a crawl: again, with the saver
                    s.pop("_learned", None)
                    db.set_setting("train_no_fast", True)  # this PC spills: always use the memory saver from now on
                    log.write("\n== graphics card full in fast mode (steps got very slow), starting again with the "
                              "memory saver\n\n")
                    self._say(s, "The graphics card was too full for fast mode, starting again with the memory saver…")
                    continue
                if code != 0 and s["settings"].get("fast") and _oom(tail):
                    s["settings"]["fast"] = False  # ran out of VRAM without the memory saver: again, with it
                    s.pop("_learned", None)
                    log.write("\n== out of VRAM in fast mode, starting again with the memory saver\n\n")
                    self._say(s, "Not enough room for fast mode, starting again with the memory saver…")
                    continue
                if code != 0 or not out.exists():
                    raise TrainError(_explain(tail, code))
                break
            self._say(s, "Adding the LoRA to the character…")
            self._finish(s, c, model, out)
        except TrainCancelled:
            s.update(state="cancelled", error="", progress={"phase": "Cancelled"})
        except TrainError as e:
            s.update(state="error", error=str(e), code=e.code)
        except Exception as e:  # noqa: BLE001
            s.update(state="error", error=f"Training failed: {e}")
        finally:
            if self.proc and self.proc.returncode is None:
                _kill(self.proc, True)
                try:
                    await asyncio.wait_for(self.proc.wait(), 10)
                except asyncio.TimeoutError:
                    pass
            self.proc = None
            if log:
                log.write(f"\n== {s['state']}: {s.get('error', '')}\n")
                log.close()
            s.pop("_ram_stop", None)
            s.pop("_last_step_at", None)
            s.pop("_spill", None)
            if s.get("_learned") and s["_learned"] > SPILL_FACTOR * self.normal_step_s(s["settings"]):
                s.pop("_learned")  # a crawl (a full card, another program on the GPU) isn't the real speed: don't learn it
            if s.get("_learned"):  # remember the real speed for the next estimate, even if it was cancelled
                st = s["settings"]
                db.set_setting("train_sec_per_step",
                               round(s.pop("_learned") / (st["batch"] / 2) / (st["resolution"] / 1024) ** 2, 3))
            s["finished_at"] = time.time()
            hold.release()
            gpu.invalidate()
            self.running_cid = None
            self.save(s)
            swapper.preload_chat()
            # Last (a cancel can land while it waits): cached latents can be big; the gallery keeps the pictures.
            # In the background, so the app stays responsive while it deletes.
            await asyncio.shield(asyncio.to_thread(_wipe, run))

    async def _run_zimage(self, s: dict[str, Any], c: dict[str, Any], model: dict[str, Any], run: Path,
                          log: Any) -> None:
        """v1.1.2 (batch 27, 4) Z-Image: cache the pictures and captions, train, convert for the picture engine."""
        from . import zimagetrain
        g = gpu.status(0)
        free = (g["total_mb"] - g["used_mb"] - config.VRAM_SAFETY_MB) if g.get("available") else 0
        prep, cmd = zimagetrain.commands(s, run, model, free)
        env = zimagetrain.env()
        log.write(f"Burrow {config.VERSION}: training {s['name']} ({s['trigger']}) for Z-Image, "
                  f"{s['image_count']} pictures\n")
        for i, step in enumerate(prep):
            self._say(s, ["Studying the pictures…", "Reading the captions…"][min(i, 1)])
            log.write(" ".join(step) + "\n\n")
            code, tail = await self._launch(s, step, run, log, env, zimagetrain.SRC)
            if self._cancel:
                raise TrainCancelled()
            if code != 0:
                raise TrainError(_explain(tail, code))
        self._say(s, "Starting the trainer…")
        s["progress"].update(step=0, steps=s["settings"]["steps"])
        self.save(s)
        log.write(" ".join(cmd) + "\n\n")
        code, tail = await self._launch(s, cmd, run, log, env, zimagetrain.SRC)
        if self._cancel:
            raise TrainCancelled()
        if s.get("_ram_stop"):
            raise TrainError("Free RAM got too low while training, so Burrow stopped it to keep your PC "
                             "responsive. Close other programs and try again.", "low_ram")
        raw = run / "out" / f"{s['trigger']}-raw.safetensors"
        if code != 0 or not raw.exists():
            raise TrainError(_explain(tail, code))
        self._say(s, "Getting the look ready for the picture engine…")
        for src in sorted((run / "out").glob(f"{s['trigger']}-raw*.safetensors")):
            dest = src.with_name(src.name.replace("-raw", ""))
            code, tail = await self._launch(s, zimagetrain.convert_command(src, dest), run, log, env, zimagetrain.SRC)
            if code != 0 or not dest.exists():
                raise TrainError(_explain(tail, code))
            src.unlink(missing_ok=True)
        self._say(s, "Adding the LoRA to the character…")
        self._finish(s, c, model, run / "out" / f"{s['trigger']}.safetensors")

    async def _launch(self, s: dict[str, Any], cmd: list[str], run: Path, log: Any,
                      extra_env: dict[str, str] | None = None, cwd: Path | None = None) -> tuple[int, list[str]]:
        self.proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=str(cwd or (TRAINER_DIR if TRAINER_DIR.exists() else run)), stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, **host.spawn_kwargs(),
            env={**os.environ, "PYTHONUNBUFFERED": "1", "TQDM_MININTERVAL": "1", "PYTHONIOENCODING": "utf-8",
                 **(extra_env or {})})
        watch = asyncio.create_task(self._watch(s))
        tail: list[str] = []
        try:
            await self._follow(s, log, tail)
            code = await self.proc.wait()
        finally:
            watch.cancel()
        return code, tail

    async def _follow(self, s: dict[str, Any], log: Any, tail: list[str]) -> None:
        assert self.proc and self.proc.stdout
        buf = ""
        first_step: tuple[float, int] | None = None
        while True:
            chunk = await self.proc.stdout.read(4096)
            if not chunk:
                break
            buf += chunk.decode("utf-8", "replace")
            *lines, buf = re.split(r"[\r\n]", buf)
            for line in lines:
                if not line.strip():
                    continue
                ev = parse_line(line)
                is_step = "step" in ev and line.rstrip().endswith("]")
                if is_step and tail and STEP_RE.search(tail[-1]):
                    tail[-1] = line  # keep only the latest progress bar line, not hundreds of them
                else:
                    tail.append(line)
                    del tail[:-40]
                if not is_step or ev["step"] % 50 == 0:
                    log.write(line + "\n")
                p = s["progress"]
                if "phase" in ev and not p.get("step"):
                    p["phase"] = ev["phase"]
                elif "phase" in ev and ev["phase"].startswith("Saving"):
                    p["phase"] = ev["phase"]
                if "step" in ev:
                    s["_last_step_at"] = time.monotonic()
                    if first_step is None:
                        first_step = (time.monotonic(), ev["step"])
                    elif self._spilling(s, (time.monotonic() - first_step[0]) / max(ev["step"] - first_step[1], 1),
                                        ev["step"] - first_step[1]):
                        return
                    p.update({k: v for k, v in ev.items() if v is not None})
                    p["phase"] = "Training…"
                    hold.take("training", f"Burrow is training {s['name']}'s look (step {ev['step']} of {ev['steps']})")
                    if ev["step"] - first_step[1] >= 20:
                        per = (time.monotonic() - first_step[0]) / (ev["step"] - first_step[1])
                        p["sec_per_step"] = round(per, 2)
                        s["_learned"] = per

    def normal_step_s(self, st: dict[str, Any]) -> float:
        """How long one step should take with these settings (the first guess, not a learned speed that may be slow)."""
        return SEC_PER_STEP * (int(st["batch"]) / 2) * (int(st["resolution"]) / 1024) ** 2

    def _spilling(self, s: dict[str, Any], per_step: float, steps_seen: int) -> bool:
        """In fast mode, steps far slower than normal mean the card is full and spilling into RAM: stop this run so
        it can start again with the memory saver. Returns True when it stopped the trainer."""
        if not s["settings"].get("fast") or steps_seen < 2 or s.get("_spill"):
            return False
        if per_step < SPILL_FACTOR * self.normal_step_s(s["settings"]):
            return False
        s["_spill"] = True
        if self.proc and self.proc.returncode is None:
            _kill(self.proc)
        return True

    async def _watch(self, s: dict[str, Any]) -> None:
        """Never freeze the PC: stop the trainer if free RAM drops below the safety floor. In fast mode, also stop it
        if a step takes far too long (the card spilled into RAM), so it can start again with the memory saver."""
        while True:
            await asyncio.sleep(WATCH_EVERY)
            if not warm.ram_ok() and self.proc and self.proc.returncode is None:
                s["_ram_stop"] = True
                _kill(self.proc)
                return
            last = s.get("_last_step_at")
            pr = s.get("progress") or {}
            if str(pr.get("phase") or "").startswith("Saving") or (
                    pr.get("steps") and int(pr.get("step") or 0) >= int(pr["steps"])):
                continue  # v1.2.2: every step is done and it's saving; a slow save is not a full card
            if last and self._spilling(s, time.monotonic() - last, 2):
                return

    def _finish(self, s: dict[str, Any], c: dict[str, Any], model: dict[str, Any], out: Path) -> None:
        st = s["settings"]
        dest_dir = config.kind_dir("lora")
        dest = dest_dir / out.name
        n = 2
        while dest.exists():
            dest = dest_dir / f"{s['trigger']}-{n}.safetensors"
            n += 1
        shutil.move(str(out), dest)
        lora_id = downloads.model_id_for("local", f"lora/{dest.stem}")
        db.upsert_model({"id": lora_id, "kind": "lora", "repo": "local", "name": f"{c['name']} (trained look)",
                         "files": [dest.name], "size_bytes": dest.stat().st_size,
                         "meta": {"family": (model.get("meta") or {}).get("family", "sdxl"), "source": "trained",
                                  "trained_words": [s["trigger"]], "character_id": c["id"],
                                  "base_model": model["name"], "base_model_id": model["id"],
                                  "tree": lineage.tree(model), "steps": st["steps"], "images": s.get("image_count", 0),
                                  "rank": st["rank"], "trained_at": time.time()}})
        t_old = dict(c.get("trained") or {})
        old = t_old.get("lora_id")
        styles = [x for x in t_old.get("styles") or [] if db.get_model(x.get("lora_id") or "")]
        new_tree = lineage.tree(model)
        old_lora = db.get_model(old) if old else None
        if old_lora and lineage.tree(old_lora) and new_tree and lineage.tree(old_lora) != new_tree:
            # v0.53.0 one character, two styles: a look for another model family is kept next to the new one
            styles = [x for x in styles if x.get("tree") != lineage.tree(old_lora)]
            styles.append({"lora_id": old, "trigger": t_old.get("trigger", s["trigger"]),
                           "strength": t_old.get("strength", st["strength"]), "tree": lineage.tree(old_lora)})
            old = ""
        styles = [x for x in styles if x.get("tree") != new_tree]
        db.update_character(c["id"], {"trained": {"lora_id": lora_id, "trigger": s["trigger"], "strength": st["strength"],
                                                  "at": time.time(), "images": s.get("image_count", 0),
                                                  "steps": st["steps"], "previous": old or "", "tree": new_tree,
                                                  "styles": styles}})
        s["saves"] = self._keep_saves(s, c, model, out.parent, lora_id)
        s.update(state="done", lora_id=lora_id, progress={"phase": "Done", "step": st["steps"], "steps": st["steps"]})

    def _keep_saves(self, s: dict[str, Any], c: dict[str, Any], model: dict[str, Any], out_dir: Path,
                    final_id: str) -> list[dict[str, Any]]:
        """The saves made along the way, as hidden LoRAs (in loras/burrow-saves), plus the final one. Older saves of
        this character are removed (except one a character still uses)."""
        keep_ids = {final_id}
        for x in [c.get("trained") or {}, *((c.get("trained") or {}).get("styles") or [])]:
            keep_ids.add(x.get("lora_id") or "")
        for m in db.list_models("lora"):
            if (m.get("meta") or {}).get("save_of") == c["id"] and m["id"] not in keep_ids:
                (config.kind_dir("lora") / m["files"][0]).unlink(missing_ok=True)
                db.delete_model(m["id"])
        saves = []
        folder = config.kind_dir("lora") / SAVES_DIR
        for p in sorted(out_dir.glob(f"{s['trigger']}-step*.safetensors")):
            m = re.search(r"-step0*(\d+)\.safetensors$", p.name)
            if not m:
                continue
            step = int(m.group(1))
            if step >= int(s["settings"]["steps"]):  # the same as the final one
                p.unlink(missing_ok=True)
                continue
            folder.mkdir(parents=True, exist_ok=True)
            dest = folder / f"{s['trigger']}-{c['id'][:6]}-step{step}.safetensors"
            shutil.move(str(p), dest)
            lid = downloads.model_id_for("local", f"lora/{SAVES_DIR}/{dest.stem}")
            db.upsert_model({"id": lid, "kind": "lora", "repo": "local", "name": f"{c['name']} (step {step})",
                             "files": [f"{SAVES_DIR}/{dest.name}"], "size_bytes": dest.stat().st_size,
                             "meta": {"family": (model.get("meta") or {}).get("family", "sdxl"), "source": "trained",
                                      "save_of": c["id"], "step": step, "trained_words": [s["trigger"]],
                                      "base_model": model["name"], "base_model_id": model["id"],
                                      "tree": lineage.tree(model)}})
            saves.append({"lora_id": lid, "step": step})
        if saves:
            saves.append({"lora_id": final_id, "step": int(s["settings"]["steps"]), "final": True})
        return saves

    def compare_saves(self, s: dict[str, Any], c: dict[str, Any]) -> dict[str, Any]:
        """The same portrait (same seed) drawn with each save, so you can pick the one that looks most like them."""
        saves = [x for x in s.get("saves") or [] if db.get_model(x["lora_id"])]
        if len(saves) < 2:
            raise HTTPException(400, "This training run has no saves to compare (runs shorter than 300 steps keep only "
                                     "the final one).")
        m = look_model(c)
        if not m:
            raise HTTPException(400, "The model to draw with isn't installed any more.")
        base = cards.picture_params(c, cards.PictureIn(model_id=m["id"]))
        seed = random.randint(0, 2**40)
        ids = {x["lora_id"] for x in saves}
        for x in saves:
            loras = [lo for lo in base.get("loras") or [] if lo.get("id") not in ids]
            job = images.manager.start({**base, "seed": seed, "batch": 1,
                                        "loras": [*loras, {"id": x["lora_id"], "strength": float(
                                            (c.get("trained") or {}).get("strength", DEFAULTS["strength"])), "enabled": True}]})
            x["job_id"] = job["id"]
        s["saves"] = saves
        self.save(s)
        return self.view(s)

    def use_save(self, s: dict[str, Any], c: dict[str, Any], lora_id: str) -> dict[str, Any]:
        if lora_id not in {x["lora_id"] for x in s.get("saves") or []} or not db.get_model(lora_id):
            raise HTTPException(404, "That save is gone.")
        t = dict(c.get("trained") or {})
        t["lora_id"] = lora_id
        db.update_character(c["id"], {"trained": t})
        s["lora_id"] = lora_id
        for x in s.get("saves") or []:
            x["picked"] = x["lora_id"] == lora_id
        self.save(s)
        return self.view(s)

    # ---------- what the UI sees ----------

    def view(self, s: dict[str, Any] | None) -> dict[str, Any] | None:
        if not s:
            return None
        out = {k: v for k, v in s.items() if not k.startswith("_")}
        jobs = [images.manager.jobs[j] for j in s.get("job_ids") or [] if j in images.manager.jobs]
        out["pictures_left"] = sum(int(j.get("batch") or 1) for j in jobs)
        out["picture_status"] = next((j["status"] for j in jobs if j["state"] == "running"), "")
        out["image_ids"] = [i for i in s.get("image_ids") or [] if db.get_image(i)]
        out["picked"] = [i for i in s.get("picked") or [] if i in out["image_ids"]]
        if s.get("started_at") and s["state"] in ("preparing", "training"):
            out["elapsed_s"] = round(time.time() - s["started_at"])
        saves = []
        for x in s.get("saves") or []:  # each save's comparison picture, once it's drawn
            job = images.manager.jobs.get(x.get("job_id") or "") or {}
            ims = job.get("images") or []
            saves.append({**x, "job_state": job.get("state", ""), "image_id": ims[0]["id"] if ims else ""})
        out["saves"] = saves
        return out

    def status(self) -> dict[str, Any] | None:
        """For the banner at the top of every page while training runs."""
        if not self.running_cid:
            return None
        s = self.sessions.get(self.running_cid)
        if not s:
            return None
        return {"character_id": s["character_id"], "name": s["name"], "state": s["state"], **(s.get("progress") or {})}

    async def shutdown(self) -> None:
        if self.proc and self.proc.returncode is None:
            _kill(self.proc, True)


class TrainError(RuntimeError):
    def __init__(self, message: str, code: str = "failed"):
        super().__init__(message)
        self.code = code


class TrainCancelled(Exception):
    pass


def _kill(proc: asyncio.subprocess.Process, hard: bool = False) -> None:
    try:
        host.signal_tree(proc.pid, hard=hard)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill() if hard else proc.terminate()
        except ProcessLookupError:
            pass


def _oom(tail: list[str]) -> bool:
    return bool(re.search(r"out of memory|OutOfMemoryError", "\n".join(tail[-15:]), re.I))


def _explain(tail: list[str], code: int | None) -> str:
    if _oom(tail):
        return ("The graphics card ran out of memory while training. Open Advanced and set Pictures at a time to 1 "
                "(or Picture size to 768), then try again.")
    if re.search(r"No module named|ImportError|ModuleNotFoundError", "\n".join(tail[-30:])):
        return "The trainer is missing a part. Update Burrow (Settings → Update) and try again."
    last = next((t for t in reversed(tail) if t.strip() and not STEP_RE.search(t)), "")
    return (f"The trainer stopped (code {code}). Last message: {last[-300:]}" if last else
            f"The trainer stopped (code {code}) without saying why.") + " The whole log is in Settings → Copy for Claude."


trainer = Trainer()


# ---------------- API ----------------

def _char(cid: str) -> dict[str, Any]:
    c = db.get_character(cid)
    if not c:
        raise HTTPException(404, "Character not found")
    return c


def overview_for(c: dict[str, Any]) -> dict[str, Any]:
    s = trainer.get(c["id"])
    r = c.get("look_recipe") or {}
    model = db.get_model(r.get("model_id") or "") if r.get("model_id") else None
    fam = ((model or {}).get("meta") or {}).get("family", "")
    t = c.get("trained") or {}
    lora = db.get_model(t.get("lora_id") or "") if t.get("lora_id") else None
    reason = ""
    has_pictures = bool(s and [i for i in s.get("image_ids") or [] if db.get_image(i)])
    if not r.get("model_id"):
        reason = "no_lock"
    elif not model:
        reason = "model_missing"
    elif fam not in TRAINABLE:
        reason = "wrong_family"
    if reason and has_pictures:
        reason = ""  # v0.53.0: your own pictures and a model to train on are enough
    return {"character_id": c["id"], "name": c["name"], "session": trainer.view(s), "ready": not reason,
            "not_ready": reason, "model_name": (model or {}).get("name", ""),
            "trained": {**t, "lora_name": lora["name"], "installed": True} if lora else ({**t, "installed": False} if t else {}),
            "default_trigger": default_trigger(c["name"]),
            "styles": [{"lora_id": x.get("lora_id"), "tree": x.get("tree", ""), "tree_label": lineage.label(x.get("tree", "")),
                        "name": (db.get_model(x.get("lora_id") or "") or {}).get("name", "")}
                       for x in t.get("styles") or [] if db.get_model(x.get("lora_id") or "")],
            "tree_label": lineage.label(t.get("tree", "")) if t.get("tree") else "",
            "tuned": _tuned_view(t), "bank": lookbank.view(c["id"])}


def _tuned_view(t: dict[str, Any]) -> list[dict[str, Any]]:
    """v0.93.0 the strengths Burrow picked for this look, one per picture model."""
    out = []
    for k, v in (t.get("by_model") or {}).items():
        lora_id, _, model_id = k.partition("|")
        m = db.get_model(model_id)
        if m and isinstance(v, (int, float)):
            out.append({"model_id": model_id, "model_name": m["name"], "strength": float(v),
                        "main": lora_id == t.get("lora_id")})
    return out


def train_models() -> list[dict[str, Any]]:
    """Installed models a look can be trained on (SDXL-type), with their family and whether each is a family base."""
    out = []
    from . import zimagetrain
    for m in db.list_models("checkpoint") + [x for x in db.list_models("diffusion_model") if zimagetrain.trainable(x)]:
        if (m.get("meta") or {}).get("family") in TRAINABLE:
            t = lineage.tree(m)
            out.append({"id": m["id"], "name": m["name"], "tree": t, "tree_label": lineage.label(t),
                        "family": (m.get("meta") or {}).get("family", ""),
                        "is_base": lineage.is_family_base(m)})
    return out


@router.post("/api/training/zimage/install")
async def zimage_trainer_install() -> dict[str, Any]:
    """v1.1.2 the Z-Image trainer (Musubi Tuner + the Turbo training adapter), on the user's Get it press."""
    from . import zimagetrain
    return zimagetrain.install(adapter=True)


@router.post("/api/training/sdxl/install")
async def sdxl_trainer_install() -> dict[str, Any]:
    """The SDXL look trainer (kohya-ss sd-scripts) for the Windows app, on the user's Get the trainer press."""
    if not config._NATIVE:
        raise HTTPException(400, "This copy of Burrow brings the trainer with it. Update Burrow (Settings → Update).")
    return sdxltrain.install()


@router.get("/api/training")
async def training_overview() -> dict[str, Any]:
    chars = db.list_characters()
    from . import zimagetrain
    return {"installed": installed(), "zimage_trainer": zimagetrain.status(), "sdxl_trainer": sdxltrain.status(),
            "running": trainer.status(), "presets": PRESETS, "defaults": DEFAULTS,
            "optimizers": OPTIMIZERS, "best": [BEST_LOW, BEST_HIGH], "min": MIN_PICKED, "max": MAX_PICKED,
            "sec_per_step": _speed(), "prep_s": PREP_S, "train_models": train_models(),
            "family_bases": lineage.FAMILY_BASES,
            "characters": [overview_for(c) for c in chars]}


@router.get("/api/characters/{cid}/training")
async def char_training(cid: str) -> dict[str, Any]:
    return overview_for(_char(cid))


class CollectIn(BaseModel):
    count: int = Field(24, ge=2, le=40)
    outfits: str = Field("same", pattern="^(same|varied|varied_nsfw)$")  # learn the outfit too, or just the person
    model_id: str = Field("", max_length=300)  # v0.53.0: draw them with another model (a second style)


@router.post("/api/characters/{cid}/training/collect")
async def collect(cid: str, body: CollectIn) -> dict[str, Any]:
    return trainer.collect(_char(cid), body.count, body.outfits, body.model_id)  # type: ignore[return-value]


class UploadIn(BaseModel):
    data: str = Field(..., max_length=40_000_000)  # one picture, as a data URL or base64


@router.post("/api/characters/{cid}/training/upload")
async def upload_picture(cid: str, body: UploadIn) -> dict[str, Any]:
    """v0.53.0 train from your own pictures: one picture from anywhere, tagged automatically, added to the set."""
    c = _char(cid)
    s = trainer.get(cid) or trainer.new(c)
    if s["state"] in ("training", "preparing"):
        raise HTTPException(409, "This character is training right now.")
    return await asyncio.to_thread(trainer.add_upload, s, c, body.data)  # type: ignore[return-value]


class SaveIn(BaseModel):
    lora_id: str = ""


@router.post("/api/characters/{cid}/training/compare")
async def compare_saves(cid: str) -> dict[str, Any]:
    c = _char(cid)
    s = trainer.get(cid)
    if not s:
        raise HTTPException(400, "Train a look first.")
    return trainer.compare_saves(s, c)  # type: ignore[return-value]


@router.post("/api/characters/{cid}/training/use-save")
async def use_save(cid: str, body: SaveIn) -> dict[str, Any]:
    c = _char(cid)
    s = trainer.get(cid)
    if not s:
        raise HTTPException(400, "Train a look first.")
    return trainer.use_save(s, c, body.lora_id)  # type: ignore[return-value]


class PickIn(BaseModel):
    image_ids: list[str] = Field(default_factory=list, max_length=200)


@router.put("/api/characters/{cid}/training/pick")
async def pick(cid: str, body: PickIn) -> dict[str, Any]:
    s = trainer.get(_char(cid)["id"])
    if not s:
        raise HTTPException(400, "Make the practice pictures first.")
    return trainer.pick(s, body.image_ids)  # type: ignore[return-value]


@router.post("/api/characters/{cid}/training/add")
async def add_pictures(cid: str, body: PickIn) -> dict[str, Any]:
    c = _char(cid)
    s = trainer.get(cid) or trainer.new(c)
    return trainer.add_from_gallery(s, body.image_ids)  # type: ignore[return-value]


class StartIn(BaseModel):
    trigger: str = Field("", max_length=60)
    preset: str = "normal"
    steps: int | None = Field(None, ge=100, le=6000)
    rank: int | None = Field(None, ge=4, le=64)
    alpha: int | None = Field(None, ge=1, le=64)
    learning_rate: float | None = Field(None, gt=0, le=0.01)
    batch: int | None = Field(None, ge=1, le=4)
    resolution: int | None = Field(None, ge=512, le=1024)
    strength: float | None = Field(None, ge=0.1, le=1.5)
    optimizer: str | None = None
    base_model_id: str | None = Field(None, max_length=300)  # v0.53.0: the model to train on


@router.post("/api/characters/{cid}/training/start")
async def start(cid: str, body: StartIn) -> dict[str, Any]:
    c = _char(cid)
    return trainer.start(c, body.model_dump(exclude={"trigger"}), body.trigger)  # type: ignore[return-value]


@router.post("/api/characters/{cid}/training/cancel")
async def cancel(cid: str) -> dict[str, Any]:
    s = trainer.get(_char(cid)["id"])
    if not s:
        raise HTTPException(404, "Nothing to cancel.")
    return trainer.cancel(s)  # type: ignore[return-value]


@router.delete("/api/characters/{cid}/training")
async def discard(cid: str) -> dict[str, bool]:
    _char(cid)
    if trainer.running_cid == cid:
        raise HTTPException(409, "Cancel the training first.")
    s = trainer.get(cid)
    if s:
        trainer.stop_collecting(s)
    trainer.discard(cid)
    return {"ok": True}


@router.post("/api/characters/{cid}/look-bank/retrain")
async def retrain_from_bank(cid: str) -> dict[str, Any]:
    """v0.93.0 train (or retrain) the look from the look bank's best pictures."""
    return {"message": lookbank.start_retrain(_char(cid)), **overview_for(_char(cid))}


class TrainedIn(BaseModel):
    strength: float | None = Field(None, ge=0.1, le=1.5)
    off: bool | None = None
    auto: bool | None = None  # v0.93.0: True lets Burrow tune the strength per picture model again


@router.put("/api/characters/{cid}/trained")
async def set_trained(cid: str, body: TrainedIn) -> dict[str, Any]:
    c = _char(cid)
    t = dict(c.get("trained") or {})
    if not t.get("lora_id"):
        raise HTTPException(400, f"{c['name']} has no trained look yet.")
    if body.strength is not None:
        t["strength"] = round(body.strength, 2)
        t["manual"] = True  # your strength wins over the tuned ones (v0.93.0)
    if body.auto:
        t["manual"] = False
        t["by_model"] = {}
    if body.off is not None:
        t["off"] = body.off
    db.update_character(cid, {"trained": t})
    return overview_for(_char(cid))


@router.delete("/api/characters/{cid}/trained")
async def forget_trained(cid: str) -> dict[str, Any]:
    """Stop using the trained look. The LoRA file stays in Models → Image models (delete it there if you like)."""
    _char(cid)
    db.update_character(cid, {"trained": {}})
    return overview_for(_char(cid))


@router.get("/api/training/log")
async def training_log() -> dict[str, str]:
    try:
        text = LOG_FILE.read_text(errors="replace")
    except OSError:
        text = ""
    return {"log": text[-20000:]}
