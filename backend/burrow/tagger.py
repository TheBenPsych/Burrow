"""Read a picture and write its "Appearance for pictures" tags (New character → Start from a picture).

It uses a WD tagger (SmilingWolf/wd-swinv2-tagger-v3 on Hugging Face): a small picture-to-Danbooru-tags model, the
same kind of tags anime image models (Illustrious, NoobAI, JANKU) are trained on. It runs with onnxruntime on the
CPU, so it never touches the graphics card and can't get in the way of the chat model or the picture engine.

The model file (about 470 MB) is downloaded once into models/tools the first time someone uses it. It is opened
only while it reads a picture and closed again a few minutes later, so it doesn't sit in RAM.

From the raw tags we keep only what belongs in a character's look (hair, eyes, body features, clothes, accessories)
and leave out what belongs to one picture (pose, mood, background, framing, nudity). Those come back as a second
list, so the person can still add one with a click.
"""

from __future__ import annotations

import csv
import os
import re
import threading
import time
from typing import Any

import httpx

from . import config, known, warm

REPO = "SmilingWolf/wd-swinv2-tagger-v3"
TOOLS_DIR = config.MODELS_DIR / "tools" / "wd-swinv2-tagger-v3"
MODEL_FILE = TOOLS_DIR / "model.onnx"
TAGS_FILE = TOOLS_DIR / "selected_tags.csv"
SIZE_MB = 470
RAM_NEEDED_MB = 1200  # the open model plus one picture, with room to spare

GENERAL_MIN = 0.35
CHARACTER_MIN = 0.80
MAX_LOOK_TAGS = 28
IDLE_CLOSE = 180  # seconds: close the model after this long unused

_lock = threading.Lock()  # one reading at a time
_fetch_lock = threading.Lock()
_session: Any = None
_names: list[tuple[str, int]] | None = None
_last_used = 0.0
state: dict[str, Any] = {"downloading": False, "done_mb": 0, "total_mb": SIZE_MB, "error": ""}

# Danbooru writes emoticons with underscores; every other tag turns "_" into a space.
KAOMOJI = {"0_0", "(o)_(o)", "+_+", "+_-", "._.", "<o>_<o>", "<|>_<|>", "=_=", ">_<", "3_3", "6_9", ">_o", "@_@",
           "^_^", "o_o", "u_u", "x_x", "|_|", "||_||"}


# ---------------- the model files ----------------

def have_model() -> bool:
    return MODEL_FILE.exists() and MODEL_FILE.stat().st_size > 1_000_000 and TAGS_FILE.exists()


def status() -> dict[str, Any]:
    return {"ready": have_model(), **state}


def _get(url: str, dest: Any, count: bool) -> None:
    part = dest.with_suffix(dest.suffix + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(120, connect=15)) as r:
        r.raise_for_status()
        if count:
            total = int(r.headers.get("content-length") or 0)
            if total:
                state["total_mb"] = max(1, total // (1 << 20))
        with part.open("wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
                if count:
                    state["done_mb"] = part.stat().st_size // (1 << 20)
    part.replace(dest)


def fetch() -> bool:
    """Download the tagger once (blocking). True when it's there."""
    if have_model():
        return True
    if not _fetch_lock.acquire(blocking=False):
        return False  # someone else is already downloading it
    try:
        state.update(downloading=True, done_mb=0, error="")
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        base = f"{config.HF_ENDPOINT}/{REPO}/resolve/main"
        if not TAGS_FILE.exists():
            _get(f"{base}/selected_tags.csv", TAGS_FILE, False)
        if not (MODEL_FILE.exists() and MODEL_FILE.stat().st_size > 1_000_000):
            _get(f"{base}/model.onnx", MODEL_FILE, True)
        if MODEL_FILE.stat().st_size < 1_000_000:  # an error page, not a model
            MODEL_FILE.unlink(missing_ok=True)
            raise ValueError("the file was too small to be the picture reader")
        return True
    except Exception as e:  # noqa: BLE001 - no network, blocked host, disk full: say so, try again next time
        state["error"] = f"Couldn't download the picture reader: {e}"
        return False
    finally:
        state["downloading"] = False
        _fetch_lock.release()


AUTO_FETCH = os.environ.get("BURROW_TAGGER_AUTO", "auto") != "off"  # "off": no download unless asked (tests)


def fetch_auto() -> None:
    """Download in the background without being asked (group pictures use it to tell people apart)."""
    if AUTO_FETCH:
        fetch_in_background()


def fetch_in_background() -> None:
    if have_model() or state["downloading"]:
        return
    state["downloading"] = True  # shown at once, before the thread gets going
    threading.Thread(target=fetch, daemon=True).start()


# ---------------- reading a picture ----------------

def _load_names() -> list[tuple[str, int]]:
    global _names
    if _names is None:
        with TAGS_FILE.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        _names = [(r["name"] if r["name"] in KAOMOJI else r["name"].replace("_", " "), int(r.get("category") or 0))
                  for r in rows]
    return _names


def _open() -> Any:
    global _session
    if _session is None:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4  # leaves the rest of the CPU for everything else
        _session = ort.InferenceSession(str(MODEL_FILE), opts, providers=["CPUExecutionProvider"])
        threading.Thread(target=_close_when_idle, daemon=True).start()
    return _session


def _close_when_idle() -> None:
    global _session
    while True:
        time.sleep(30)
        with _lock:
            if _session is None:
                return
            if time.time() - _last_used > IDLE_CLOSE:
                _session = None
                return


def prepare(data: bytes, side: int) -> Any:
    """A picture file's bytes as the tagger's input: on white, padded to a square, side x side, BGR, 0-255."""
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("That file isn't a picture Burrow can read. Use a PNG, JPG or WEBP.")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:  # see-through parts become white, like the pictures the tagger learned from
        alpha = img[:, :, 3:4].astype(np.float32) / 255.0
        img = (img[:, :, :3].astype(np.float32) * alpha + 255.0 * (1 - alpha)).astype(np.uint8)
    h, w = img.shape[:2]
    n = max(h, w)
    square = np.full((n, n, 3), 255, dtype=np.uint8)
    square[(n - h) // 2:(n - h) // 2 + h, (n - w) // 2:(n - w) // 2 + w] = img
    square = cv2.resize(square, (side, side), interpolation=cv2.INTER_AREA if n > side else cv2.INTER_CUBIC)
    return np.ascontiguousarray(square[None], dtype=np.float32)


def raw_tags(data: bytes) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    """(general tags, character tags) with their scores, best first."""
    global _last_used
    if not have_model():
        raise RuntimeError("not downloaded")
    names = _load_names()
    with _lock:
        if _session is None and not warm.ram_ok(RAM_NEEDED_MB):
            raise MemoryError("There isn't enough free memory to read the picture right now. Close a chat model "
                              "or wait for a picture to finish, then try again.")
        sess = _open()
        inp = sess.get_inputs()[0]
        side = inp.shape[1] if isinstance(inp.shape[1], int) else 448
        probs = sess.run(None, {inp.name: prepare(data, side)})[0][0]
        _last_used = time.time()
    general, chars = [], []
    for (name, cat), p in zip(names, probs):
        p = float(p)
        if cat == 0 and p >= GENERAL_MIN:
            general.append((name, p))
        elif cat == 4 and p >= CHARACTER_MIN:
            chars.append((name, p))
    return sorted(general, key=lambda t: -t[1]), sorted(chars, key=lambda t: -t[1])


# ---------------- from raw tags to a look ----------------

COUNT_RE = re.compile(r"^(\d\+?|six\+)(girls?|boys?|others?)$|^(solo|solo focus|multiple girls|multiple boys|"
                      r"male focus|female focus|no humans|everyone)$")
BAD_RE = re.compile(r"\b(" + "|".join((
    r"\w* ?background", r"looking \w+.*", r"from (above|below|behind|side)", r"facing \w+", r"holding.*",
    r"sitting", r"standing", r"lying", r"kneeling", r"squatting", r"leaning.*", r"walking", r"running", r"jumping",
    r"on (back|stomach|side)", r"arms?", r"hands?", r"fingers?", r"\w+ pose", r"pose", r"spread \w+", r"pov",
    r"\w+ shot", r"(upper|lower|full) body", r"close-up", r"portrait", r"profile", r"dutch angle", r"signature",
    r"watermark", r"artist \w+", r"dated", r"(english |chinese |japanese |korean )?text", r"logo", r"username", r"web address", r"copyright",
    r"border", r"letterboxed", r"monochrome", r"greyscale", r"sketch", r"lineart", r"blurry.*", r"depth of field",
    r"lens flare", r"light (rays|particles)", r"\w+ light", r"light", r"shadow", r"sunlight", r"outdoors", r"indoors", r"sky",
    r"clouds?", r"trees?", r"water", r"night", r"day", r"bed", r"chair", r"window", r"room", r"smile", r"grin",
    r"blush", r"open mouth", r"closed mouth", r"parted lips", r"tongue.*", r"teeth", r"closed eyes",
    r"one eye closed", r"half-closed eyes", r"tears", r"crying", r"frown", r"embarrassed", r"angry", r"sad",
    r"surprised", r"expressionless", r"sweat", r"sweatdrop", r"sweating", r"steam", r"sleeping", r"wink", r"kiss", r"heart", r"speech bubble",
    r"motion lines", r"simple", r"gradient", r"frame", r"cropped (legs|torso|arms|head|shoulders)", r"\w+ out of frame", r"eyes visible through hair",
    r"head tilt", r"leg up", r"legs?", r"knees? up", r"crossed \w+", r"v", r"peace sign", r"thumbs up", r"salute",
    r"waving", r"pointing.*", r"reaching.*", r"stretching", r"selfie", r"cosplay", r"blood", r"injury")) + r")\b")
KEEP_ANYWAY = {"hair over one eye", "armlet", "arm tattoo", "arm warmers", "armband", "armor", "armored dress",
               "hand tattoo", "body markings", "bodysuit", "bodystocking", "light brown hair", "light blue hair",
               "light purple hair", "light green hair", "light pink hair", "heart-shaped pupils", "body fur",
               "upper teeth only"}
NUDE_RE = re.compile(r"\b(nude|naked|topless|bottomless|nipples?|areolae?|pussy|penis|testicles|anus|sex|cum|"
                     r"pubic|cameltoe|censored|uncensored|bar censor|mosaic|no bra|no panties|undressing|"
                     r"clothes lift|shirt lift|skirt lift|panties|underwear only|lingerie|bdsm|bondage|nsfw)\b")
HAIR_RE = re.compile(r"\b(hair|bangs|ponytail|twintails|braid|bun|sidelocks|ahoge|bob cut|hime cut|drill|"
                     r"hair intakes|forehead|undercut|mohawk|afro|dreadlocks|bald)\b")
EYES_RE = re.compile(r"\b(eyes|pupils|heterochromia|eyelashes|eyeshadow|eyeliner|sclera|eyepatch|glasses|eyewear)\b")
BODY_RE = re.compile(r"\b(skin|breasts|ears|horns|tail|wings|halo|fang|scar|mole|freckles|tattoo|muscular|abs|"
                     r"facial hair|beard|mustache|stubble|makeup|lipstick|nails?|tan|tanlines|curvy|plump|thick|"
                     r"slim|tall|petite|elf|demon|dark-skinned|pale|body fur|markings|antennae|third eye)\b")


def is_look(tag: str) -> bool:
    t = tag.lower()
    if t in KEEP_ANYWAY:
        return True
    if COUNT_RE.match(t) or NUDE_RE.search(t):
        return False
    return not BAD_RE.search(t) and not re.search(r"[:;]", t)


def _group(tag: str) -> int:
    t = tag.lower()
    if HAIR_RE.search(t) and "hair ornament" not in t and "hairband" not in t and "hairclip" not in t:
        return 1
    if EYES_RE.search(t):
        return 2
    if BODY_RE.search(t):
        return 3
    return 4  # clothes and everything worn or carried


def build_look(general: list[tuple[str, float]], chars: list[tuple[str, float]]) -> dict[str, Any]:
    """Raw tags → {look, dropped, known_tag, name}. The look starts with "adult", like every Burrow look."""
    tags = [t for t, _ in general]
    lower = {t.lower() for t in tags}
    who = "woman" if "1girl" in lower else "man" if "1boy" in lower else ""
    kept, dropped = [], []
    for t in tags:
        if is_look(t) and len(kept) < MAX_LOOK_TAGS:
            # "very long hair" already says "long hair", "white dress" says "dress": keep the more exact one
            if any(o != t and o.endswith(" " + t) and is_look(o) for o in tags):
                continue
            kept.append(t)
        elif not COUNT_RE.match(t.lower()):
            dropped.append(t)
    kept.sort(key=_group)  # stable: best-scored first within hair, eyes, body, clothes
    known_tag, name = "", ""
    if chars:
        hit = known.known_tag(chars[0][0])
        known_tag = hit.tag if hit else chars[0][0]
        base = re.sub(r"\s*\([^()]*\)\s*$", "", known_tag)
        name = base.title()
    head = ["adult"] + ([known_tag] if known_tag else []) + ([who] if who else [])
    return {"look": ", ".join(head + kept), "dropped": dropped[:30], "known_tag": known_tag, "name": name,
            "tags": tags}


def describe(data: bytes) -> dict[str, Any]:
    general, chars = raw_tags(data)
    if not general:
        raise ValueError("The picture reader didn't find anything to describe. Try a clearer picture of one person.")
    return build_look(general, chars)
