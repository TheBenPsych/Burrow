"""Video (Stage 5): turn a picture into a short moving clip, or make one from a description.

The engine is Wan 2.2 (Apache 2.0, no built-in content filter), run by the same hidden ComfyUI that draws
pictures, so the VRAM manager, the activity banner and every safety check are shared:

- **Animate a picture** (the main way): Wan 2.2 image-to-video 14B. The clip starts from your picture, so your
  character, their trained look and the anime style all carry over from the picture model.
- **From a description**: Burrow draws a first picture with your picture model (characters, looks and styles work
  as usual) and animates it. Or, with a text-to-video model installed, it goes straight to video.
- **Fast** (about 1 to 3 minutes): 480p with the 4-step speed-up LoRAs (lightx2v). **HD**: the same clip again at
  720p with more steps, for the clips you like.

The 14B models come in two halves: a "high noise" half for the rough motion (first steps) and a "low noise" half for
the details (last steps). ComfyUI loads one after the other. Video LoRAs from Civitai usually come as a high + low
pair too; Burrow puts each half on the matching model (a single file goes on both).

Nothing here uses a node graph: the workflow is built in code (build_workflow) like the picture one.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import cards, civitai, clipcheck, comfy, config, db, downloads, fit, gpu, hold, images, warm
from .speedup import clip_cache
from .vram import RoomError, swapper

router = APIRouter()

VIDEO_DIR = config.DATA_DIR / "videos"
REPO = "Comfy-Org/Wan-2.2"  # Comfy-Org's ready-to-use copies of the official Wan 2.2 files
MB = 1024 * 1024

# Every file a video model needs. Shared files (the text encoder, the VAE) are downloaded once.
FILES: dict[str, dict[str, Any]] = {
    "umt5": {"kind": "text_encoder", "path": "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
             "size_mb": 6736, "label": "Text reader (UMT5-XXL, fp8)"},
    "vae21": {"kind": "vae", "path": "split_files/vae/wan_2.1_vae.safetensors", "size_mb": 254,
              "label": "Video VAE (Wan 2.1)"},
    "vae22": {"kind": "vae", "path": "split_files/vae/wan2.2_vae.safetensors", "size_mb": 1409,
              "label": "Video VAE (Wan 2.2)"},
    "i2v_high": {"kind": "diffusion_model", "size_mb": 14295, "label": "Wan 2.2 image-to-video, motion half",
                 "path": "split_files/diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"},
    "i2v_low": {"kind": "diffusion_model", "size_mb": 14295, "label": "Wan 2.2 image-to-video, detail half",
                "path": "split_files/diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"},
    "i2v_fast_high": {"kind": "lora", "size_mb": 1227, "label": "4-step speed-up (motion half)",
                      "path": "split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors"},
    "i2v_fast_low": {"kind": "lora", "size_mb": 1227, "label": "4-step speed-up (detail half)",
                     "path": "split_files/loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"},
    "t2v_high": {"kind": "diffusion_model", "size_mb": 14294, "label": "Wan 2.2 text-to-video, motion half",
                 "path": "split_files/diffusion_models/wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors"},
    "t2v_low": {"kind": "diffusion_model", "size_mb": 14294, "label": "Wan 2.2 text-to-video, detail half",
                "path": "split_files/diffusion_models/wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors"},
    "t2v_fast_high": {"kind": "lora", "size_mb": 1227, "label": "4-step speed-up (motion half)",
                      "path": "split_files/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors"},
    "t2v_fast_low": {"kind": "lora", "size_mb": 1227, "label": "4-step speed-up (detail half)",
                     "path": "split_files/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_low_noise.safetensors"},
    "fun_high": {"kind": "diffusion_model", "size_mb": 14300, "label": "Wan 2.2 Fun Control, motion half",
                 "path": "split_files/diffusion_models/wan2.2_fun_control_high_noise_14B_fp8_scaled.safetensors"},
    "fun_low": {"kind": "diffusion_model", "size_mb": 14300, "label": "Wan 2.2 Fun Control, detail half",
                "path": "split_files/diffusion_models/wan2.2_fun_control_low_noise_14B_fp8_scaled.safetensors"},
    "ti2v_5b": {"kind": "diffusion_model", "size_mb": 10000, "label": "Wan 2.2 5B (text or picture to video)",
                "path": "split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors"},
}
for _k, _f in FILES.items():
    _f["file"] = _f["path"].rsplit("/", 1)[-1]
    _f["repo"] = REPO

# v0.75.1 the light decoder: a 45 MB stand-in for the last step of a Fast clip (turning it into frames). It needs
# about a twentieth of the graphics memory of the full decoder and is many times quicker; its makers call the result
# close to the full one. Only the frames you watch go through it: the start picture is still read by the full one.
FILES["tae21"] = {"kind": "vae_approx", "path": "lighttaew2_1.safetensors", "file": "lighttaew2_1.safetensors",
                  "size_mb": 46, "label": "Light video decoder (for Fast clips)", "repo": "lightx2v/Autoencoders"}
LIGHT_OFF = "light_decode_broken"  # set when the picture engine couldn't use it: clips go back to the full decoder


def light_file() -> str:
    """The light decoder's file as the engine names it ("" when it isn't installed)."""
    m = find_file("tae21")
    name = m["files"][0] if m else ""
    return name if Path(name).name == name else ""  # the engine only knows it by this exact name, in no sub-folder


def light_install() -> dict[str, Any] | None:
    """Start downloading the light decoder (46 MB) unless it's here or on its way."""
    if find_file("tae21") or _downloading(file_model_id("tae21")):
        return None
    f = FILES["tae21"]
    return downloads.manager.start_image(
        model_id=file_model_id("tae21"), source="hf", repo=f["repo"], name=f["label"],
        items=[{"url": downloads.hf_url(f["repo"], f["path"]), "dest": f["file"]}],
        size_bytes=f["size_mb"] * MB, meta={"source": "hf", "hf_path": f["path"], "video": "tae21", "family": "wan",
                                            "kit": True}, kind_hint=f["kind"])


# v0.95.0 Spark Attention (picture engine 0.48+): a node that makes the clip's attention look at the parts that
# matter most, which its makers say speeds up big clips a lot. Burrow tries it on a few clips, times it against the
# clips made without it, and keeps it only when it really was faster. If the engine refuses it, clips go back to the
# plain way and Burrow remembers.
SPARSE_NODES = ("BlockSparseAttention", "ModelBlockSparseAttention", "ModelSparseAttention", "SparseAttention")
SPARSE_METHOD = "spark-attn"
SPARSE_STATE = "sparse_attention_state"  # {"plain": [..], "sparse": [..], "off": bool, "kept": bool, "why": str}
SPARSE_TRIES = 2  # clips timed each way before deciding
SPARSE_GAIN = 0.9  # keep it only when a step takes at most 90% of the time it took without


def sparse_state() -> dict[str, Any]:
    st = db.get_setting(SPARSE_STATE, {}) or {}
    return st if isinstance(st, dict) else {}


async def sparse_node() -> str:
    """The engine's Spark Attention node, or "" (setting off, turned off after timing, or an older engine)."""
    from . import speedup
    if not speedup.prefs().get("sparse_attention", True) or sparse_state().get("off"):
        return ""
    for name in SPARSE_NODES:
        try:
            info = await comfy.manager.object_info(name)
        except Exception:  # noqa: BLE001
            info = {}
        if info and SPARSE_METHOD in json.dumps(info):
            return name
    return ""


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0.0


def sparse_turn() -> bool:
    """Whether this clip runs with Spark Attention: a plain clip is timed first, then a few with it, then the
    faster way stays."""
    st = sparse_state()
    if st.get("off"):
        return False
    if st.get("kept"):
        return True
    plain, sparse = st.get("plain") or [], st.get("sparse") or []
    if not plain:
        return False
    return len(sparse) < SPARSE_TRIES or len(plain) >= len(sparse)


def sparse_note(used: bool, per_step: float, w: int, h: int, n: int) -> None:
    """Remember how long a step took (per million pixels of video), and decide once both ways were timed enough."""
    if per_step <= 0:
        return
    st = sparse_state()
    if st.get("off") or st.get("kept"):
        return
    rate = per_step / max(w * h * n / 1e6, 0.001)
    key = "sparse" if used else "plain"
    st[key] = (st.get(key) or [])[-5:] + [round(rate, 4)]
    if len(st.get("sparse") or []) >= SPARSE_TRIES and len(st.get("plain") or []) >= SPARSE_TRIES:
        a, b = _median(st["sparse"]), _median(st["plain"])
        if a <= b * SPARSE_GAIN:
            st.update(kept=True, why=f"{round((1 - a / b) * 100)}% faster per step, so Burrow kept it")
        else:
            st.update(off=True, why="Not faster on this PC, so Burrow turned it off")
    db.set_setting(SPARSE_STATE, st)


def sparse_failed() -> None:
    st = sparse_state()
    st.update(off=True, why="The picture engine couldn't use it, so Burrow turned it off")
    db.set_setting(SPARSE_STATE, st)


def light_for(e: dict[str, Any], quality: str, clips: int, extend: Any) -> str:
    """The light decoder to use for this clip, or "". Fast, single clips on the Wan 2.1 decoder only: in longer
    clips each part starts from the last frame of the one before, and that frame should be the full-quality one."""
    from . import speedup
    if (quality != "fast" or e.get("vae") != "vae21" or clips > 1 or extend or not speedup.prefs()["light_decode"]
            or db.get_setting(LIGHT_OFF, False)):
        return ""
    name = light_file()
    if not name:
        try:
            from .main import online_checks
            if online_checks() != "off":
                light_install()  # ready for the next clip; this one uses the full decoder
        except Exception:  # noqa: BLE001
            pass
    return name

# Community fine-tunes from Civitai: downloaded by version id (a Civitai API key may be needed: Settings).
REMIX_MODEL = 2003153  # "Wan2.2-Remix (T2V&I2V)", I2V v3.0, checked 2026-12-01; the 4-step speed-up is built in
FILES.update({
    "remix_high": {"kind": "diffusion_model", "size_mb": 13630, "label": "Wan 2.2 Remix, motion half",
                   "civitai_version": 2770795, "file": "wan22_remix_i2v_high_v3.0_fp8.safetensors",
                   "sha256": "2ac60c97ca6911090cdbdf055b685af3646b7bd93c19c9aae0f86f4ea018e97d"},
    "remix_low": {"kind": "diffusion_model", "size_mb": 13630, "label": "Wan 2.2 Remix, detail half",
                  "civitai_version": 2771407, "file": "wan22_remix_i2v_low_v3.0_fp8.safetensors",
                  "sha256": "a239063c377e530229c4e5b1fecdcbe9de1201a30126dd42297435287e713229"},
})
for _k in ("remix_high", "remix_low"):
    FILES[_k].update(repo=f"civitai/{REMIX_MODEL}", path=f"civitai/{FILES[_k]['civitai_version']}/{FILES[_k]['file']}")

# The video models you can pick. "high"/"low": the two halves (14B). "single": one model (5B).
ENGINES: dict[str, dict[str, Any]] = {
    "wan22_i2v": {
        "label": "Wan 2.2 Animate (14B)", "short": "Animate pictures",
        "about": "The best way to make clips: starts from your picture, so your characters and anime style stay "
                 "exactly as drawn. Recommended.",
        "modes": ["image"], "files": ["umt5", "vae21", "i2v_high", "i2v_low", "i2v_fast_high", "i2v_fast_low"],
        "high": "i2v_high", "low": "i2v_low", "fast": ["i2v_fast_high", "i2v_fast_low"], "vae": "vae21",
        "fps": 16, "latent": "wan21", "recommended": True,
        "civitai_base": ["Wan Video 2.2 I2V-A14B", "Wan Video 14B i2v 480p", "Wan Video 14B i2v 720p"],
    },
    "wan22_i2v_remix": {
        "label": "Wan 2.2 Remix (14B, uncensored)", "short": "Animate, adult-tuned",
        "about": "A community version of Animate, tuned on adult motion and with the speed-up built in. Use it for "
                 "uncensored clips; the normal Animate is better at everyday movement. From Civitai (may need your "
                 "Civitai API key in Settings).",
        "modes": ["image"], "files": ["umt5", "vae21", "remix_high", "remix_low"],
        "high": "remix_high", "low": "remix_low", "fast": [], "baked": True, "vae": "vae21",
        "fps": 16, "latent": "wan21",
        "civitai_base": ["Wan Video 2.2 I2V-A14B", "Wan Video 14B i2v 480p", "Wan Video 14B i2v 720p"],
    },
    "wan22_t2v": {
        "label": "Wan 2.2 Text to video (14B)", "short": "Straight from words",
        "about": "Makes a clip from a description alone, with no first picture. Characters can't be kept the same "
                 "this way, so for story clips use Animate.",
        "modes": ["text"], "files": ["umt5", "vae21", "t2v_high", "t2v_low", "t2v_fast_high", "t2v_fast_low"],
        "high": "t2v_high", "low": "t2v_low", "fast": ["t2v_fast_high", "t2v_fast_low"], "vae": "vae21",
        "fps": 16, "latent": "wan21",
        "civitai_base": ["Wan Video 2.2 T2V-A14B", "Wan Video 14B t2v"],
    },
    "wan22_motion": {
        "label": "Wan 2.2 Copy motion (14B)", "short": "Motion from a video",
        "about": "Copies the movement from a phone video onto your picture: the person in your video dances, "
                 "waves or walks, and your character does the same. Used by Video & audio → Motion from a video.",
        "modes": ["motion"], "files": ["umt5", "vae21", "fun_high", "fun_low", "i2v_fast_high", "i2v_fast_low"],
        "high": "fun_high", "low": "fun_low", "fast": ["i2v_fast_high", "i2v_fast_low"], "vae": "vae21",
        "fps": 16, "latent": "wan21", "civitai_base": ["Wan Video 2.2 I2V-A14B"],
    },
    "wan22_5b": {
        "label": "Wan 2.2 Light (5B)", "short": "Smaller download",
        "about": "A smaller model that does both (picture or words to video) at 24 frames a second. Less detail "
                 "and weaker motion than the 14B ones, but half the download.",
        "modes": ["image", "text"], "files": ["umt5", "vae22", "ti2v_5b"], "single": "ti2v_5b", "fast": [],
        "vae": "vae22", "fps": 24, "latent": "wan22",
        "civitai_base": ["Wan Video 2.2 TI2V-5B"],
    },
}

# Fast and HD settings. 14B: the speed-up LoRAs make 4 to 6 steps enough (cfg 1, so no "avoid" words).
QUALITY: dict[str, dict[str, Any]] = {
    "fast": {"label": "Fast", "long": 832, "short": 480, "steps": 4, "steps_5b": 20},
    "hd": {"label": "HD", "long": 1280, "short": 720, "steps": 6, "steps_5b": 30},
}
LENGTHS = {2: 33, 3: 49, 5: 81, 10: 81, 15: 81}  # seconds -> frames at 16 fps (Wan was trained on up to 81 frames)
CLIPS = {10: 2, 15: 3}  # longer clips: 5-second clips joined, each starting from the last frame of the one before
MAX_FRAMES = 16 * 62  # "Keep going" stops at about a minute (the joined frames are held in RAM)
LENGTHS_5B = {2: 49, 3: 73, 5: 121, 10: 121, 15: 121}  # the 5B runs at 24 fps
SHIFT = 5.0
LIVELY_STEPS = 2  # "Livelier motion": first steps without the speed-up LoRA, at this guidance
LIVELY_CFG = 3.5
NO_TALKING = "talking, speaking, moving mouth, lip sync, "  # Wan makes characters chat unless told not to
TALK_WORDS = ("talk", "speak", "say", "sing", "chat", "whisper", "shout", "yell", "mouth", "lips", "kiss")
NEGATIVE = ("blurry, low quality, worst quality, jpeg artifacts, static, still picture, frozen, overexposed, "
            "deformed, bad anatomy, bad hands, extra fingers, fused fingers, extra limbs, messy background, "
            "subtitles, watermark, text, walking backwards, slow motion")
ANIME = "anime style, 2d anime animation, cel shading, clean lineart, "
DEFAULT_MOTION = "natural gentle movement, breathing, blinking, hair and clothes moving slightly, subtle camera motion"

ACT_MB_PER_MPF = 95  # activations: MB per megapixel per frame (480p x 81 frames is about 3 GB)
RAM_NEEDED_MB = 6000  # free RAM wanted before a clip starts (the model halves stream through RAM)
JOB_LIMIT = 40


# ---------------- the videos table ----------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    file TEXT NOT NULL,
    image_id TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL DEFAULT '{}',
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    frames INTEGER NOT NULL DEFAULT 0,
    fps REAL NOT NULL DEFAULT 16,
    favorite INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_videos_created ON videos(created_at);
"""
_schema_ready = False


def _tx():  # type: ignore[no-untyped-def]
    global _schema_ready
    if not _schema_ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _schema_ready = True
    return db.tx()


def _row(r: Any) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    d["params"] = json.loads(d["params"] or "{}")
    d["favorite"] = bool(d["favorite"])
    d["seconds"] = round(d["frames"] / d["fps"], 1) if d["fps"] else 0
    return d


def add_video(file: str, image_id: str, prompt: str, params: dict[str, Any], width: int, height: int,
              frames: int, fps: float) -> dict[str, Any]:
    vid = db.new_id()
    with _tx() as conn:
        conn.execute("INSERT INTO videos (id, file, image_id, prompt, params, width, height, frames, fps, created_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (vid, file, image_id, prompt, json.dumps(params), width, height, frames, fps, time.time()))
        return _row(conn.execute("SELECT * FROM videos WHERE id = ?", (vid,)).fetchone())  # type: ignore[return-value]


def list_videos(limit: int = 100, before: float | None = None, image_id: str = "") -> list[dict[str, Any]]:
    q, args = "SELECT * FROM videos WHERE created_at < ?", [before or 1e18]
    if image_id:
        q += " AND image_id = ?"
        args.append(image_id)
    q += " ORDER BY created_at DESC LIMIT ?"
    args.append(limit)
    with _tx() as conn:
        return [_row(r) for r in conn.execute(q, args)]  # type: ignore[misc]


def get_video(vid: str) -> dict[str, Any] | None:
    with _tx() as conn:
        return _row(conn.execute("SELECT * FROM videos WHERE id = ?", (vid,)).fetchone())


def delete_video(vid: str) -> bool:
    v = get_video(vid)
    if not v:
        return False
    (VIDEO_DIR / v["file"]).unlink(missing_ok=True)
    with _tx() as conn:
        conn.execute("DELETE FROM videos WHERE id = ?", (vid,))
    return True


# ---------------- files and models ----------------

def file_model_id(key: str) -> str:
    f = FILES[key]
    return downloads.model_id_for(f["repo"], f["path"])


def find_file(key: str) -> dict[str, Any] | None:
    """The installed copy of a video file: downloaded by Burrow, or copied into the right folder by hand."""
    f = FILES[key]
    m = db.get_model(file_model_id(key))
    if m and (config.kind_dir(m["kind"]) / m["files"][0]).exists():
        return m
    for m in db.list_models(f["kind"]):
        if Path(m["files"][0]).name == f["file"] and (config.kind_dir(f["kind"]) / m["files"][0]).exists():
            return m
    return None


def _file_name(key: str) -> str:
    m = find_file(key)
    if not m:
        raise VideoError(f"A video model file is missing: {FILES[key]['label']}. Get it on the Video page.",
                         "missing_files")
    return m["files"][0]


def is_video_model(m: dict[str, Any]) -> bool:
    """Video files and video LoRAs stay off the picture pages (they can't draw pictures)."""
    meta = m.get("meta") or {}
    if meta.get("video") or meta.get("family") == "wan":
        return True
    names = {f["file"] for f in FILES.values()}
    return Path(m["files"][0]).name in names


def _downloading(model_id: str) -> dict[str, Any] | None:
    for j in downloads.manager.list():
        if j["model_id"] == model_id and j["state"] in ("queued", "downloading", "paused", "error"):
            return {"state": j["state"], "downloaded": j.get("downloaded", 0), "total": j.get("total", 0),
                    "speed": j.get("speed", 0), "error": j.get("error", ""), "id": j["id"]}
    return None


def need_mb(engine: str, quality: str, width: int, height: int, frames: int, lora_mb: int = 0) -> dict[str, int]:
    """VRAM a clip needs: the bigger model half (one is on the card at a time), its LoRAs and the frames."""
    e = ENGINES[engine]
    main = max(FILES[k]["size_mb"] for k in ([e["single"]] if e.get("single") else [e["high"], e["low"]]))
    fast = FILES[e["fast"][0]]["size_mb"] if e.get("fast") else 0
    act = int(ACT_MB_PER_MPF * (width * height / 1e6) * frames * (0.5 if e["latent"] == "wan22" else 1.0))
    need = main + fast + lora_mb + act + 700
    # ComfyUI's dynamic VRAM streams the weights it can't keep on the card (slower, never a crash)
    least = int(0.55 * main) + act + 700
    return {"need_mb": need, "min_mb": min(least, need)}


def engines_out() -> list[dict[str, Any]]:
    budget = fit.total_budget_mb(gpu.status())
    out = []
    for key, e in ENGINES.items():
        files = []
        for fk in e["files"]:
            m = find_file(fk)
            files.append({"key": fk, "label": FILES[fk]["label"], "size_mb": FILES[fk]["size_mb"],
                          "installed": bool(m), "download": None if m else _downloading(file_model_id(fk))})
        fast = QUALITY["fast"]
        frames = (LENGTHS_5B if e.get("single") else LENGTHS)[5]
        est = need_mb(key, "fast", fast["long"], fast["short"], frames)
        missing = [f for f in files if not f["installed"]]
        out.append({
            "key": key, "label": e["label"], "short": e["short"], "about": e["about"], "modes": e["modes"],
            "recommended": bool(e.get("recommended")), "fps": e["fps"], "files": files, "baked": bool(e.get("baked")),
            "ready": not missing, "size_mb": sum(f["size_mb"] for f in files),
            "missing_mb": sum(f["size_mb"] for f in missing),
            "downloading": any(f["download"] and f["download"]["state"] in ("queued", "downloading") for f in files),
            **est, "fit": fit.classify(est["need_mb"], budget) if budget else "unknown",
        })
    return out


def install(engine: str) -> list[dict[str, Any]]:
    if engine not in ENGINES:
        raise HTTPException(404, "Unknown video model")
    started = []
    for fk in ENGINES[engine]["files"]:
        if find_file(fk):
            continue
        f = FILES[fk]
        if f.get("civitai_version"):
            started.append(downloads.manager.start_image(
                model_id=file_model_id(fk), source="civitai", repo=f["repo"], name=f["label"],
                items=[{"url": f"{config.CIVITAI_ENDPOINT}/api/download/models/{f['civitai_version']}",
                        "dest": f["file"]}],
                size_bytes=f["size_mb"] * MB, kind_hint=f["kind"],
                meta={"source": "civitai", "civitai_model": REMIX_MODEL, "civitai_version": f["civitai_version"],
                      "video": fk, "family": "wan", "sha256": f["sha256"]}))
            continue
        started.append(downloads.manager.start_image(
            model_id=file_model_id(fk), source="hf", repo=f["repo"], name=f["label"],
            items=[{"url": downloads.hf_url(f["repo"], f["path"]), "dest": f["file"]}],
            size_bytes=f["size_mb"] * MB, meta={"source": "hf", "hf_path": f["path"], "video": fk, "family": "wan"},
            kind_hint=f["kind"]))
    return started


# ---------------- video LoRAs ----------------

HIGH_RE = re.compile(r"(high|(^|[^a-z])hn([^a-z]|$)|_h\.)", re.I)
LOW_RE = re.compile(r"(low|(^|[^a-z])ln([^a-z]|$)|_l\.)", re.I)


def noise_half(name: str) -> str:
    """Which model half a video LoRA file belongs on: "high", "low" or "both" (from its name)."""
    n = Path(name).stem
    hi, lo = bool(HIGH_RE.search(n)), bool(LOW_RE.search(n))
    if hi and not lo:
        return "high"
    if lo and not hi:
        return "low"
    return "both"


def engines_for_base(base: str) -> list[str]:
    b = (base or "").lower()
    if "5b" in b:
        return ["wan22_5b"]
    if "t2v" in b:
        return ["wan22_t2v"]
    if "i2v" in b:
        return ["wan22_i2v", "wan22_i2v_remix"]
    return ["wan22_i2v", "wan22_t2v"]


def video_loras() -> list[dict[str, Any]]:
    """Installed video LoRAs, one entry per Civitai version (its high and low files together)."""
    groups: dict[str, dict[str, Any]] = {}
    speedups = {FILES[k]["file"] for e in ENGINES.values() for k in e.get("fast") or []}
    for m in db.list_models("lora"):
        meta = m.get("meta") or {}
        if not is_video_model(m) or Path(m["files"][0]).name in speedups or meta.get("video") in FILES:
            continue
        key = f"civitai_{meta['civitai_version']}" if meta.get("civitai_version") else m["id"]
        g = groups.setdefault(key, {"key": key, "name": m["name"], "files": [], "size_bytes": 0,
                                    "base_model": meta.get("base_model", ""),
                                    "engines": engines_for_base(meta.get("base_model", "")),
                                    "trained_words": meta.get("trained_words") or [],
                                    "preview": meta.get("preview"), "installed_at": m.get("installed_at", 0)})
        g["files"].append({"id": m["id"], "file": m["files"][0], "half": meta.get("half") or noise_half(m["files"][0])})
        g["size_bytes"] += m["size_bytes"]
    return sorted(groups.values(), key=lambda g: -(g["installed_at"] or 0))


def _lora_files(picks: list[dict[str, Any]], engine: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, list[str]]:
    """Your LoRA picks -> (on the high half, on the low half, MB on the card at once, trigger words)."""
    by_key = {g["key"]: g for g in video_loras()}
    high: list[dict[str, Any]] = []
    low: list[dict[str, Any]] = []
    words: list[str] = []
    mb_hi = mb_lo = 0
    for p in picks:
        if not p.get("enabled", True):
            continue
        g = by_key.get(p.get("key") or "")
        if not g:
            raise VideoError("One of the video LoRAs isn't installed any more.", "missing_lora")
        s = float(p.get("strength", 1.0))
        words += [w for w in g["trained_words"][:3] if w]
        for f in g["files"]:
            size = (db.get_model(f["id"]) or {}).get("size_bytes", 0) // MB
            item = {"file": f["file"], "strength": s, "name": g["name"]}
            if ENGINES[engine].get("single") or f["half"] in ("high", "both"):
                high.append(item)
                mb_hi += size
            if not ENGINES[engine].get("single") and f["half"] in ("low", "both"):
                low.append(item)
                mb_lo += size
    return high, low, max(mb_hi, mb_lo), words


def start_lora_download(item: dict[str, Any], version_id: int | None) -> list[dict[str, Any]]:
    """Download every .safetensors file of a Civitai video LoRA version (usually a high + low pair)."""
    v = next((v for v in item["versions"] if v["id"] == version_id), None) if version_id \
        else (item["versions"][0] if item["versions"] else None)
    if not v or not v["files"]:
        raise HTTPException(404, "That LoRA isn't on Civitai any more.")
    started = []
    for f in v["files"]:
        if not f["download_url"]:
            continue
        name = item["name"] if len(item["versions"]) < 2 else f"{item['name']} · {v['name']}"
        meta = {"source": "civitai", "civitai_model": item["id"], "civitai_version": v["id"], "version_name": v["name"],
                "base_model": v["base_model"], "family": "wan", "video": True, "half": noise_half(f["name"]),
                "trained_words": v["trained_words"], "preview": v["preview"] or item["preview"], "sha256": f["sha256"]}
        base = re.sub(r"[^A-Za-z0-9._ ()+-]+", "_", f["name"]).strip(" .") or "video-lora.safetensors"
        started.append(downloads.manager.start_image(
            model_id=f"civitai__{item['id']}_{v['id']}_{f['id']}", source="civitai", repo=f"civitai/{item['id']}",
            name=name, items=[{"url": f["download_url"], "dest": base}], size_bytes=f["size_bytes"], meta=meta,
            kind_hint="lora"))
    return started


# ---------------- sizes and the workflow ----------------

def _snap(v: float, step: int) -> int:
    return max(step * 8, int(round(v / step)) * step)


def clip_size(src_w: int, src_h: int, quality: str, step: int = 16, long_side: int = 0) -> tuple[int, int]:
    """The clip's size: the picture's own shape (so nothing is cut off), at 480p (Fast) or 720p (HD)."""
    q = QUALITY.get(quality, QUALITY["fast"])
    long_ = long_side or q["long"]
    short = round(long_ * q["short"] / q["long"])
    if not src_w or not src_h:
        src_w, src_h = q["long"], q["short"]
    aspect = src_w / src_h
    if aspect >= 1:
        w = long_
        h = w / aspect
        if h < short * 0.8:  # very wide pictures: keep the height usable
            h = short * 0.8
    else:
        h = long_
        w = h * aspect
        if w < short * 0.8:
            w = short * 0.8
    # keep the area near the trained size (480p: 832x480 = 0.4 MP), wide or tall
    area, want = w * h, long_ * short
    k = (want / area) ** 0.5
    return _snap(w * k, step), _snap(h * k, step)


class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}

    def add(self, cls: str, **inputs: Any) -> list[Any]:
        nid = str(len(self.nodes) + 1)
        self.nodes[nid] = {"class_type": cls, "inputs": inputs}
        return [nid, 0]


def build_workflow(s: dict[str, Any]) -> dict[str, Any]:
    """settings -> ComfyUI API workflow. Keys: engine, files {key: file}, prompt, negative, width, height, frames,
    fps, steps, cfg, shift, seed, speedup (bool), loras_high / loras_low [{file, strength}], start_image (input
    file or ""), prefix, crf.

    Longer clips (v0.37.0): ``parts`` is a list of motion prompts, one per clip. Each next clip starts from the last
    frame of the one before, and all the frames are joined into one video. ``extend_video`` (an input file) with
    ``extend_frames`` continues an existing clip the same way. ``save`` picks the file: {"mp4": True, "format",
    "codec"} uses the engine's SaveVideo (plays everywhere), otherwise WebM. ``batch`` names ImageBatch's two inputs."""
    e = ENGINES[s["engine"]]
    f = s["files"]
    g = Graph()
    clip = g.add("CLIPLoader", clip_name=f["umt5"], type="wan")
    vae = g.add("VAELoader", vae_name=f[e["vae"]])
    dec_vae = g.add("VAELoader", vae_name=s["light_vae"]) if s.get("light_vae") else vae  # v0.75.1
    parts = [t for t in (s.get("parts") or []) if t] or [s["prompt"]]
    texts = [g.add("CLIPTextEncode", text=t, clip=clip) for t in parts]
    neg = g.add("CLIPTextEncode", text=s["negative"], clip=clip)

    def model_for(key: str, extra: list[str], loras: list[dict[str, Any]], base: Any = None) -> list[Any]:
        m = base or g.add("UNETLoader", unet_name=f[key], weight_dtype="default")
        for k in extra:
            m = g.add("LoraLoaderModelOnly", model=m, lora_name=f[k], strength_model=1.0)
        for lo in loras:
            m = g.add("LoraLoaderModelOnly", model=m, lora_name=lo["file"], strength_model=float(lo["strength"]))
        m = g.add("ModelSamplingSD3", model=m, shift=float(s["shift"]))
        if s.get("sparse"):  # v0.95.0 Spark Attention (inputs the node lists are filled from its own defaults)
            m = g.add(s["sparse"], model=m, method=SPARSE_METHOD)
        if float(s.get("easycache") or 0) > 0:  # v0.56.0: step caching for the slower, many-step clips
            m = g.add("EasyCache", model=m, reuse_threshold=float(s["easycache"]), start_percent=0.15,
                      end_percent=0.95, verbose=False)
        return m

    w, h, n = int(s["width"]), int(s["height"]), int(s["frames"])
    steps = int(s["steps"])
    single = bool(e.get("single"))
    if single:  # the 5B: one model, one sampler
        model = model_for(e["single"], [], s.get("loras_high") or [])
    else:  # the 14B: the motion half does the first half of the steps, the detail half the rest
        fast = e["fast"] if s.get("speedup", True) else []
        hi_unet = g.add("UNETLoader", unet_name=f[e["high"]], weight_dtype="default")  # one copy, shared below
        hi = model_for(e["high"], fast[:1], s.get("loras_high") or [], hi_unet)
        lo = model_for(e["low"], fast[1:], s.get("loras_low") or [])
        lively = int(s.get("lively_steps") or 0) if fast else 0
        # The speed-up LoRAs make motion small and slow. The first steps (where the movement is decided) run on the
        # plain motion half with real guidance, so the clip moves properly and follows every action.
        plain = model_for(e["high"], [], s.get("loras_high") or [], hi_unet) if lively else None
        split = lively + max(1, (steps - lively) // 2)

    def one_clip(pos: Any, start: Any, seed: int) -> list[Any]:
        if single:
            lat_in = {"vae": vae, "width": w, "height": h, "length": n, "batch_size": 1}
            if start:
                lat_in["start_image"] = start
            latent = g.add("Wan22ImageToVideoLatent", **lat_in)
            return g.add("KSampler", model=model, seed=seed, steps=steps, cfg=float(s["cfg"]), sampler_name="uni_pc",
                         scheduler="simple", positive=pos, negative=neg, latent_image=latent, denoise=1.0)
        p_, n_ = pos, neg
        if control is not None:  # v0.68.0 copy motion: the picture is the look, the stick-figure video the movement
            fc_in = {"positive": pos, "negative": neg, "vae": vae, "width": w, "height": h, "length": n,
                     "batch_size": 1, "control_video": control}
            if start:
                fc_in["ref_image"] = start
            fc = g.add("Wan22FunControlToVideo", **fc_in)
            p_, n_, latent = [fc[0], 0], [fc[0], 1], [fc[0], 2]
        elif start:
            i2v = g.add("WanImageToVideo", positive=pos, negative=neg, vae=vae, width=w, height=h, length=n,
                        batch_size=1, start_image=start)
            p_, n_, latent = [i2v[0], 0], [i2v[0], 1], [i2v[0], 2]
        else:
            latent = g.add("EmptyHunyuanLatentVideo", width=w, height=h, length=n, batch_size=1)
        common = {"cfg": float(s["cfg"]), "sampler_name": "euler", "scheduler": "simple", "positive": p_,
                  "negative": n_, "steps": steps}
        if lively:
            latent = g.add("KSamplerAdvanced", model=plain, add_noise="enable", noise_seed=seed, latent_image=latent,
                           start_at_step=0, end_at_step=lively, return_with_leftover_noise="enable",
                           **{**common, "cfg": LIVELY_CFG})
        part = g.add("KSamplerAdvanced", model=hi, add_noise="disable" if lively else "enable", noise_seed=seed,
                     latent_image=latent, start_at_step=lively, end_at_step=split, return_with_leftover_noise="enable",
                     **common)
        return g.add("KSamplerAdvanced", model=lo, add_noise="disable", noise_seed=seed, latent_image=part,
                     start_at_step=split, end_at_step=10000, return_with_leftover_noise="disable", **common)

    one, two = s.get("batch") or ("image1", "image2")

    def join(a: Any, b: Any) -> list[Any]:
        return g.add("ImageBatch", **{one: a, two: b})

    seed = int(s["seed"])
    frames: Any = None
    control = None
    if s.get("control_video"):
        control = [g.add("GetVideoComponents", video=g.add("LoadVideo", file=s["control_video"]))[0], 0]
    if s.get("extend_video"):
        got = g.add("GetVideoComponents", video=g.add("LoadVideo", file=s["extend_video"]))
        frames = [got[0], 0]
        start = g.add("ImageFromBatch", image=frames, batch_index=max(0, int(s["extend_frames"]) - 1), length=1)
    else:
        start = g.add("LoadImage", image=s["start_image"]) if s.get("start_image") else None
    for i, pos in enumerate(texts):
        dec = g.add("VAEDecode", samples=one_clip(pos, start, seed + i), vae=dec_vae)
        if frames is None:
            frames = dec
        else:  # the first frame of the next clip is the last one of the clip before: keep it once
            frames = join(frames, g.add("ImageFromBatch", image=dec, batch_index=1, length=n - 1))
        start = g.add("ImageFromBatch", image=dec, batch_index=n - 1, length=1) if i < len(texts) - 1 else None
    save = s.get("save") or {}
    if save.get("mp4"):
        vid = g.add("CreateVideo", images=frames, fps=float(s["fps"]))
        g.add("SaveVideo", video=vid, filename_prefix=s["prefix"], format=save.get("format", "mp4"),
              codec=save.get("codec", "h264"))
    else:
        g.add("SaveWEBM", images=frames, filename_prefix=s["prefix"], codec="vp9", fps=float(s["fps"]),
              crf=float(s.get("crf", 24)))
    return g.nodes


def frames_mb(width: int, height: int, frames: int) -> int:
    """RAM for the finished frames while clips are joined (float32 RGB in the engine), plus room to copy them."""
    return int(width * height * 3 * 4 * frames * 2 / MB)


def total_frames(per_clip: int, clips: int, extend_frames: int = 0) -> int:
    """Frames in a joined video: every clip after the first (or after the clip being continued) adds n - 1."""
    if extend_frames:
        return extend_frames + clips * (per_clip - 1)
    return per_clip + (clips - 1) * (per_clip - 1)


async def engine_shape() -> dict[str, Any]:
    """Ask the engine which video nodes it has, so new clips are MP4 when it can and the join uses the right
    input names. Anything unknown falls back to WebM and image1 / image2."""
    out: dict[str, Any] = {"save": {}, "batch": ("image1", "image2"), "can_join": False}
    try:
        sv = await comfy.manager.object_info("SaveVideo")
        ib = await comfy.manager.object_info("ImageBatch")
        fb = await comfy.manager.object_info("ImageFromBatch")
        lv = await comfy.manager.object_info("GetVideoComponents")
    except Exception:  # noqa: BLE001 - an old engine: keep the WebM way
        return out
    req = (sv.get("input") or {}).get("required") or {}
    if "video" in req and "format" in req:
        def pick(name: str, want: str) -> str:
            opts = req.get(name) or [[]]
            opts = opts[0] if opts and isinstance(opts[0], list) else []
            return want if want in opts else ("auto" if "auto" in opts or not opts else str(opts[0]))
        out["save"] = {"mp4": True, "format": pick("format", "mp4"), "codec": pick("codec", "h264")}
    breq = list(((ib.get("input") or {}).get("required") or {}).keys())
    if len(breq) >= 2:
        out["batch"] = (breq[0], breq[1])
    out["can_join"] = bool(ib and fb)
    out["can_extend"] = bool(out["can_join"] and lv)
    return out


# ---------------- jobs ----------------

class VideoError(RuntimeError):
    def __init__(self, message: str, code: str = "video_error", details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _speed_key(engine: str, quality: str) -> str:
    return f"{engine}:{quality}"


class VideoJobs:
    def __init__(self) -> None:
        self.listeners: list[Any] = []  # v0.83.0 called with each job when it ends (helpful.on_clip_job)
        self._trackers: dict[str, Any] = {}  # v0.92.0 memory samplers of running clips (memfit)
        self.jobs: dict[str, dict[str, Any]] = {}
        self.previews: dict[str, bytes] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._cancel: set[str] = set()

    def busy(self) -> bool:
        return any(j["state"] in ("queued", "preparing", "drawing", "running") for j in self.jobs.values())

    def list(self) -> list[dict[str, Any]]:
        for j in self.jobs.values():
            j["eta_s"] = self._eta(j)
        return sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)[:20]

    def _eta(self, j: dict[str, Any]) -> int | None:
        if j["state"] == "running" and j.get("first_step_at") and j.get("step"):
            per = (time.time() - j["first_step_at"]) / max(j["step"], 1)
            return round(per * max(j["total_steps"] - j["step"], 0) + 15)
        sp = (db.get_setting("video_speed", {}) or {}).get(_speed_key(j["params"]["engine"], j["params"]["quality"]))
        if not sp or j["state"] not in ("queued", "preparing", "drawing", "running"):
            return None
        return round(sp * j.get("frames", 81) / 81)

    @config.on_loop
    def start(self, p: dict[str, Any]) -> dict[str, Any]:
        engine = p.get("engine") or ""
        if engine not in ENGINES:
            raise VideoError("Pick a video model first.", "no_engine")
        e = ENGINES[engine]
        missing = [FILES[k]["label"] for k in e["files"] if not find_file(k)]
        if missing:
            raise VideoError(f"{e['label']} still needs: {', '.join(missing)}. Press Get it on the Video page.",
                             "missing_files", {"engine": engine})
        if p.get("extend_of"):
            src = get_video(p["extend_of"])
            if not src or not (VIDEO_DIR / src["file"]).exists():
                raise VideoError("That clip isn't there any more.", "missing_video")
            if src["frames"] + (CLIPS.get(int(p.get("seconds") or 5), 1)) * 81 > MAX_FRAMES:
                raise VideoError("That clip is already as long as Burrow makes them (about a minute).", "too_long")
            fps = (src.get("params") or {}).get("fps")
            if fps and float(fps) != float(e["fps"]):  # 16 and 24 frames a second don't join smoothly
                raise VideoError("Keep going needs the same video model the clip was made with. Pick it at the top "
                                 "of the Video page and try again.", "wrong_engine")
        has_start = bool(p.get("image_id") or p.get("start_image") or p.get("picture") or p.get("extend_of"))
        if "motion" in e["modes"] or p.get("control_video"):  # v0.68.0 copy motion from a video
            if "motion" not in e["modes"] or not p.get("control_video"):
                raise VideoError("Copying motion needs the Copy motion model and a movement video (Video & audio "
                                 "page → Motion from a video).", "wrong_engine")
            if not (config.COMFY_WORK_DIR / "input" / p["control_video"]).exists():
                raise VideoError("The movement video is missing. Make it again.", "missing_video")
            if p.get("extend_of") or not has_start:
                raise VideoError("Copying motion needs a picture of your character.", "needs_picture")
            p["seconds"] = 5
        elif has_start and "image" not in e["modes"]:
            raise VideoError(f"{e['label']} makes clips from words only. Pick Wan 2.2 Animate to start from a picture.",
                             "wrong_engine")
        if not has_start and "text" not in e["modes"]:
            raise VideoError(f"{e['label']} needs a picture to start from.", "needs_picture")
        if p.get("image_id") and not db.get_image(p["image_id"]):
            raise VideoError("That picture isn't in the gallery any more.", "missing_image")
        if p.get("start_image") and not (config.COMFY_WORK_DIR / "input" / p["start_image"]).exists():
            raise VideoError("The starting picture is missing. Add it again.", "missing_image")
        _lora_files(p.get("loras") or [], engine)  # checks they are all still there
        jid = uuid.uuid4().hex[:16]
        job = {"id": jid, "state": "queued", "status": "Waiting…", "params": p, "error": "", "code": "",
               "details": {}, "created_at": time.time(), "step": 0, "total_steps": 0, "video": None,
               "has_preview": False, "label": e["label"], "image_id": p.get("image_id") or ""}
        self.jobs[jid] = job
        done = sorted((j for j in self.jobs.values() if j["state"] in ("done", "error", "cancelled")),
                      key=lambda j: j["created_at"], reverse=True)
        for old in done[JOB_LIMIT:]:
            self.jobs.pop(old["id"], None)
            self.previews.pop(old["id"], None)
        self._queue.put_nowait(jid)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._work())
        return job

    def cancel(self, jid: str) -> bool:
        job = self.jobs.get(jid)
        if not job or job["state"] not in ("queued", "preparing", "drawing", "running"):
            return False
        self._cancel.add(jid)
        if job.get("picture_job"):
            images.manager.cancel(job["picture_job"])
        if job["state"] == "queued":
            job.update(state="cancelled", status="Cancelled")
        return True

    def clear(self, jid: str) -> None:
        job = self.jobs.get(jid)
        if job and job["state"] in ("done", "error", "cancelled"):
            self.jobs.pop(jid, None)
            self.previews.pop(jid, None)

    def _cancelled(self, job: dict[str, Any]) -> bool:
        if job["id"] in self._cancel:
            job.update(state="cancelled", status="Cancelled")
            return True
        return False

    async def _work(self) -> None:
        while not self._queue.empty():
            jid = await self._queue.get()
            job = self.jobs.get(jid)
            if not job or job["state"] == "cancelled":
                continue
            try:
                await self._run(job)
            except RoomError as e:
                job.update(state="error", status="Not enough VRAM", error=str(e), code=e.code, details=e.details)
            except (VideoError, comfy.ComfyError, images.ImageError) as e:
                job.update(state="error", status="Failed", error=str(e).replace("picture", "clip")
                           if isinstance(e, comfy.ComfyError) else str(e), code=getattr(e, "code", "failed"),
                           details=getattr(e, "details", {}))
            except Exception as e:  # noqa: BLE001
                logging.exception("Video job %s failed", jid)
                job.update(state="error", status="Failed", error=f"Making the clip failed: {e}", code="failed")
            finally:
                tracker = self._trackers.pop(jid, None)
                if tracker:  # v0.92.0 only a finished clip teaches the fit check
                    await tracker.stop(keep=job["state"] == "done")
                if hold.holder and hold.holder.get("what") == "video":
                    hold.release()
                swapper.done()
                self._cancel.discard(jid)
                for fn in self.listeners:
                    try:
                        fn(job)
                    except Exception:  # noqa: BLE001 - a listener must never stop the queue
                        pass
        swapper.preload_chat()

    async def _first_picture(self, job: dict[str, Any]) -> str:
        """"From a description": draw the first picture with your picture model, then animate it."""
        pic = dict(job["params"]["picture"])
        job.update(state="drawing", status="Drawing the first picture…")
        ij = images.manager.start(cards.apply_locked_looks(pic))
        job["picture_job"] = ij["id"]
        while ij["state"] in ("queued", "preparing", "running"):
            if job["id"] in self._cancel:
                images.manager.cancel(ij["id"])
            job["status"] = f"First picture: {ij.get('status') or 'drawing…'}"
            await asyncio.sleep(0.5)
        if ij["state"] != "done" or not ij.get("images"):
            if job["id"] in self._cancel:
                return ""
            raise VideoError(f"The first picture didn't work: {ij.get('error') or ij.get('status')}",
                             ij.get("code") or "picture_failed")
        return ij["images"][0]["id"]

    async def _run(self, job: dict[str, Any]) -> None:
        p = job["params"]
        engine = p["engine"]
        e = ENGINES[engine]
        quality = p.get("quality") if p.get("quality") in QUALITY else "fast"
        if hold.busy():
            raise VideoError(hold.message("video"), "busy")
        from . import engine_jobs
        waited = 0.0
        while engine_jobs.manager.in_engine() and waited < 1800 and not self._cancelled(job):
            job["status"] = "Waiting for the music or talking clip being made to finish…"
            await asyncio.sleep(0.5)
            waited += 0.5
        image_id = p.get("image_id") or ""
        if p.get("picture") and not image_id:
            image_id = await self._first_picture(job)
            if not image_id or self._cancelled(job):
                return
            job["image_id"] = p["image_id"] = image_id
        from . import gpu  # v0.50: cool-down mode
        await gpu.cool_down(lambda m: job.update(status=m), lambda: self._cancelled(job))
        job.update(state="preparing", status="Checking your graphics card…")
        start_image, src_w, src_h, picture = "", 0, 0, None
        if image_id:
            picture = db.get_image(image_id)
            if not picture:
                raise VideoError("That picture isn't in the gallery any more.", "missing_image")
            start_image, src_w, src_h = images.from_gallery(picture), picture["width"], picture["height"]
        elif p.get("extend_of"):
            v = get_video(p["extend_of"])
            if not v or not (VIDEO_DIR / v["file"]).exists():
                raise VideoError("That clip isn't there any more.", "missing_video")
            start_image = f"burrow_{uuid.uuid4().hex[:16]}{Path(v['file']).suffix}"
            await asyncio.to_thread(shutil.copy, VIDEO_DIR / v["file"], config.COMFY_WORK_DIR / "input" / start_image)
            src_w, src_h = v["width"], v["height"]
            if not image_id:
                job["image_id"] = v["image_id"]
        elif p.get("start_image"):
            src = config.COMFY_WORK_DIR / "input" / p["start_image"]
            start_image = f"burrow_{uuid.uuid4().hex[:16]}{src.suffix}"
            shutil.copy(src, config.COMFY_WORK_DIR / "input" / start_image)
            src_w, src_h = _image_size(src)
        elif p.get("shape") == "tall":
            src_w, src_h = 9, 16
        elif p.get("shape") == "square":
            src_w, src_h = 1, 1
        try:
            await self._animate(job, p, e, engine, quality, start_image, src_w, src_h, picture)
        finally:
            if start_image:
                (config.COMFY_WORK_DIR / "input" / start_image).unlink(missing_ok=True)
            if p.get("control_video"):
                (config.COMFY_WORK_DIR / "input" / p["control_video"]).unlink(missing_ok=True)

    async def _animate(self, job: dict[str, Any], p: dict[str, Any], e: dict[str, Any], engine: str, quality: str,
                       start_image: str, src_w: int, src_h: int, picture: dict[str, Any] | None) -> None:
        single = bool(e.get("single"))
        q = QUALITY[quality]
        extend = get_video(p["extend_of"]) if p.get("extend_of") else None
        if extend:  # continue a clip: same size, so the frames join up
            width, height = extend["width"], extend["height"]
        else:
            width, height = clip_size(src_w, src_h, quality, 32 if single else 16, int(p.get("long_side") or 0))
        seconds = int(p.get("seconds") or 5)
        clips = CLIPS.get(seconds, 1)
        table = LENGTHS_5B if single else LENGTHS
        frames = table.get(seconds) or table[5]

        baked = bool(e.get("baked"))  # the speed-up is built into the model: always 4-step, no LoRA, no lively
        speedup = (bool(p.get("speedup", True)) or baked) and not single
        lively = LIVELY_STEPS if speedup and not baked and p.get("lively", True) else 0
        steps = int(p.get("steps") or (q["steps_5b"] if single else (q["steps"] + lively if speedup else 20 + 10 * (quality == "hd"))))
        lively = min(lively, max(0, steps - 2))
        cfg = float(p["cfg"]) if p.get("cfg") is not None else (5.0 if single else (1.0 if speedup else 3.5))
        loras_high, loras_low, lora_mb, words = _lora_files(p.get("loras") or [], engine)
        files = {k: _file_name(k) for k in e["files"]}
        est = need_mb(engine, quality, width, height, frames, lora_mb)
        from . import memfit  # v0.92.0 (batch 18, 7): what this clip setup really used last time, when known
        mkey = memfit.clip_key(engine, quality, width, height, frames, len(p.get("loras") or []))
        est["need_mb"], est["min_mb"], job["need_from"] = memfit.adjust(mkey, est["need_mb"], est["min_mb"])
        all_frames = total_frames(frames, clips, extend["frames"] if extend else 0)
        job.update(frames=all_frames, width=width, height=height, need_mb=est["need_mb"], clips=clips)

        anime = p.get("anime")
        if anime is None and extend:  # "Keep going" keeps the clip's own style (v0.36.1: this check came too late)
            anime = bool((extend.get("params") or {}).get("anime"))
        if anime is None:  # the picture was drawn in the anime style: keep it that way
            anime = bool(picture and (picture.get("params") or {}).get("style") == "anime")
        motion = (p.get("prompt") or "").strip() or DEFAULT_MOTION
        then = [(t or "").strip() for t in (p.get("then") or [])]
        motions = [motion] + [(then[i] if i < len(then) and then[i] else motion) for i in range(clips - 1)]

        def full(m: str) -> str:
            extra = [w for w in words if w.lower() not in m.lower()]
            return (ANIME if anime else "") + ", ".join(extra) + (", " if extra else "") + m

        prompt = full(motion)
        parts = [full(m) for m in motions]
        negative = (p.get("negative") or "").strip() or NEGATIVE
        if not (p.get("negative") or "").strip() and not any(w in " ".join(motions).lower() for w in TALK_WORDS):
            negative = NO_TALKING + negative

        label = e["label"]
        swapper.last_image_files = [config.kind_dir(FILES[k]["kind"]) / files[k] for k in e["files"]]
        swapper.begin("video")
        room = await swapper.make_room_for_image(est["need_mb"], est["min_mb"], label)
        self._trackers[job["id"]] = memfit.Tracker(mkey).start()
        job["vram_level"] = room["level"]
        if self._cancelled(job):
            return
        ram_needed = RAM_NEEDED_MB + (frames_mb(width, height, all_frames) if clips > 1 or extend else 0)
        r = warm.ram()
        if r.get("available_mb") and r["available_mb"] < ram_needed and comfy.manager.running():
            await comfy.manager.park(empty=True)  # let go of a picture model kept warm in RAM
            r = warm.ram()
        if r.get("available_mb") and r["available_mb"] < ram_needed:
            raise VideoError(
                f"Only {r['available_mb'] / 1024:.1f} GB of RAM is free and this clip needs about "
                f"{ram_needed / 1024:.0f} GB. Close other programs (browser tabs, games) and try again"
                + (", or pick a shorter clip" if clips > 1 else "") + ". Burrow stopped to protect your PC.", "low_ram")
        hold.take("video", "Burrow is making a video", "the Video page")
        if comfy.manager.running() and comfy.fast_disk() and not comfy.manager.started_fast_disk:
            # an engine started the old way keeps pinned copies of models in RAM: start it again the light way
            await comfy.manager.stop()
        if comfy.manager.status()["state"] != "ready":
            msg = f"Starting the engine ({comfy.start_hint()})…"
            job["status"] = msg
            swapper.say(msg, "image")
            await comfy.manager.ensure_started()
        if self._cancelled(job):
            return
        msg = f"Loading {label} (the first clip reads about {FILES[e.get('single') or e['high']]['size_mb'] / 1024:.0f} GB)…"
        job.update(state="running", status=msg, started_at=time.time(), total_steps=steps * clips)
        swapper.say(msg, "image")

        shape = await engine_shape()
        if (clips > 1 or extend) and not shape.get("can_join"):
            raise VideoError("The picture engine is too old to join clips. Update Burrow and try again.", "old_engine")
        if extend and not shape.get("can_extend"):
            raise VideoError("The picture engine is too old to continue a clip. Update Burrow and try again.", "old_engine")
        seed = int(p.get("seed", -1))
        if seed < 0:
            seed = random.randint(0, 2**48)
        settings = {"engine": engine, "files": files, "prompt": prompt, "negative": negative, "width": width,
                    "height": height, "frames": frames, "fps": e["fps"], "steps": steps, "cfg": cfg,
                    "shift": float(p.get("shift") or SHIFT), "seed": seed, "speedup": speedup, "lively_steps": lively,
                    "loras_high": loras_high, "loras_low": loras_low, "start_image": "" if extend else start_image,
                    "prefix": f"burrow-video/{job['id']}", "crf": 18 if quality == "hd" else 24,
                    "parts": parts if clips > 1 else [], "save": shape.get("save") or {}, "batch": shape.get("batch")}
        if extend:
            settings.update(extend_video=start_image, extend_frames=extend["frames"])
        if p.get("control_video"):
            settings.update(control_video=p["control_video"], lively_steps=0, parts=[])
        settings["easycache"] = clip_cache(steps)  # v0.56.0: skip near-identical steps on the slower HD clips
        settings["light_vae"] = light_for(e, quality, clips, extend)  # v0.75.1: light decoder for Fast clips
        job["light_decode"] = bool(settings["light_vae"])
        settings["sparse"] = ""
        if not single and sparse_turn():
            settings["sparse"] = await sparse_node()
        job["sparse"] = bool(settings["sparse"])

        async def build() -> dict[str, Any]:
            wf = build_workflow(settings)
            if settings.get("sparse"):
                from .music import fill_defaults
                wf = await fill_defaults(wf, (settings["sparse"],))
            return wf

        workflow = await build()
        sampler_ids = [nid for nid, n in workflow.items() if n["class_type"].startswith("KSampler")]
        per_clip = max(1, len(sampler_ids) // clips)
        state = {"phase": 0}

        def progress(ev: dict[str, Any]) -> None:
            if "preview" in ev:
                self.previews[job["id"]] = ev["preview"]
                job["has_preview"] = True
                job["preview_n"] = job.get("preview_n", 0) + 1
            if ev.get("node") in sampler_ids:
                state["phase"] = sampler_ids.index(ev["node"])
            if ev.get("node") and workflow.get(ev["node"], {}).get("class_type") == "VAEDecode":
                job["status"] = "Turning it into frames…"
            if ev.get("node") and workflow.get(ev["node"], {}).get("class_type") in ("SaveWEBM", "SaveVideo"):
                job["status"] = "Saving the clip…"
            if ev.get("steps"):
                if swapper.activity and swapper.activity.get("kind") == "image":
                    swapper.done()
                if not job.get("first_step_at"):
                    job["first_step_at"] = time.time()
                bounds = [workflow[i]["inputs"].get("start_at_step", 0) for i in sampler_ids]
                ph = state["phase"]
                clip_no, inner = ph // per_clip, ph % per_clip
                done_before = clip_no * steps + (0 if single else int(bounds[ph]))
                step = min(done_before + int(ev["step"]), steps * clips)
                what = "" if single else (" (details)" if inner == per_clip - 1 else " (motion)")
                which = f" part {clip_no + 1} of {clips}" if clips > 1 else ""
                job.update(step=step, status=f"Animating{which}{what}… step {step} of {steps * clips}")

        stop = asyncio.Event()

        async def ram_guard() -> None:  # never let a clip squeeze the PC's RAM until it freezes
            low = 0
            while not stop.is_set():
                await asyncio.sleep(3)
                r = warm.ram()
                low = low + 1 if r.get("available_mb") and r["available_mb"] < config.RAM_FLOOR_MB else 0
                if low >= 3:  # three times in a row (9 s): a short dip while a model half loads is normal
                    job["ram_stop"] = True
                    self._cancel.add(job["id"])
                    return

        guard = asyncio.create_task(ram_guard())
        try:
            light_retry = False
            while True:
                try:
                    outputs = await comfy.manager.run(workflow, progress, lambda: job["id"] in self._cancel,
                                                      timeout=comfy.JOB_TIMEOUT * clips)
                    break
                except comfy.ComfyError:
                    if self._cancelled(job) or job.get("ram_stop"):
                        raise
                    if settings.get("sparse"):  # v0.95.0: the engine refused Spark Attention: plain clips from now on
                        sparse_failed()
                        settings["sparse"] = ""
                        job["sparse"] = False
                        job["status"] = "Spark Attention didn't work here. Making the clip the usual way…"
                    elif settings.get("light_vae"):
                        # v0.75.1: the picture engine couldn't use the light decoder: make this clip again with the
                        # full one, and remember if that worked
                        settings["light_vae"] = ""
                        job["light_decode"] = False
                        light_retry = True
                        job["status"] = "The light decoder didn't work here. Making the clip with the full one…"
                    else:
                        raise
                    workflow = await build()
                    sampler_ids = [nid for nid, n in workflow.items() if n["class_type"].startswith("KSampler")]
                    per_clip = max(1, len(sampler_ids) // clips)
                    state["phase"] = 0
                    job.pop("first_step_at", None)
            if outputs and light_retry:  # the full decoder worked, so the light one was the problem
                db.set_setting(LIGHT_OFF, True)
            if outputs and not single and job.get("first_step_at") and job.get("step"):
                sparse_note(bool(settings.get("sparse")),
                            (time.time() - job["first_step_at"]) / max(int(job["step"]), 1), width, height, frames)
        finally:
            stop.set()
            guard.cancel()
        if job.get("ram_stop"):
            raise VideoError("Free RAM got too low while making the clip, so Burrow stopped it to protect your PC. "
                             "Close other programs (browser tabs, games) and try again.", "low_ram")
        if self._cancelled(job) or not outputs:
            if not outputs and not self._cancelled(job):
                raise VideoError("The engine finished but no clip came out.", "no_output")
            return
        o = outputs[0]
        src = config.COMFY_WORK_DIR / "output" / (o.get("subfolder") or "") / o["filename"]
        if not src.exists():
            raise VideoError("The clip file is missing after making it.", "no_output")
        check: dict[str, Any] | None = None
        if clipcheck.on() and not p.get("hd_of"):  # v0.96.0 the clip checks itself (processor only)
            who = list((picture or {}).get("params", {}).get("character_ids") or []) if isinstance(
                (picture or {}).get("params"), dict) else []
            job["status"] = "Checking the clip…"
            check = await asyncio.to_thread(clipcheck.check, src, p.get("prompt") or prompt, who)
            if (not check.get("ok") and quality == "fast" and clips == 1 and not extend and not single
                    and not self._cancelled(job)):
                job["status"] = f"{' '.join(check.get('notes') or [])} Making it once more…"
                settings["seed"] = int(settings["seed"]) + 7919
                workflow = await build()
                sampler_ids = [nid for nid, n in workflow.items() if n["class_type"].startswith("KSampler")]
                per_clip = max(1, len(sampler_ids) // clips)
                state["phase"] = 0
                try:
                    again = await comfy.manager.run(workflow, progress, lambda: job["id"] in self._cancel,
                                                    timeout=comfy.JOB_TIMEOUT)
                except comfy.ComfyError:
                    again = []
                if again and not self._cancelled(job):
                    src2 = config.COMFY_WORK_DIR / "output" / (again[0].get("subfolder") or "") / again[0]["filename"]
                    if src2.exists():
                        check2 = await asyncio.to_thread(clipcheck.check, src2, p.get("prompt") or prompt, who)
                        check2["redone"] = True
                        if clipcheck.rank(check2) > clipcheck.rank(check):
                            src.unlink(missing_ok=True)
                            src, check, seed = src2, check2, int(settings["seed"])
                        else:
                            src2.unlink(missing_ok=True)
                            check["redone"] = True
            job["clip_check"] = check
        VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{src.suffix or '.webm'}"
        await asyncio.to_thread(shutil.move, str(src), VIDEO_DIR / name)  # a full copy when on another drive
        took = time.time() - (job.get("started_at") or time.time())
        speeds = db.get_setting("video_speed", {}) or {}
        key = _speed_key(engine, quality)
        per81 = took * 81 / max(frames * clips, 1)
        speeds[key] = round(per81 if key not in speeds else 0.6 * speeds[key] + 0.4 * per81, 1)
        db.set_setting("video_speed", speeds)
        record = {k: v for k, v in settings.items() if k not in ("files", "prefix", "start_image")}
        record.update(quality=quality, seconds=seconds, user_prompt=p.get("prompt") or "", anime=anime,
                      loras=p.get("loras") or [], took_s=round(took), source="picture" if image_id_of(p) else "text",
                      start_upload=bool(p.get("start_image")), shape=p.get("shape") or "", hd_of=p.get("hd_of") or "",
                      clips=clips, then=then[:clips - 1], extend_of=p.get("extend_of") or "")
        if check:
            record["check"] = {k: check[k] for k in ("ok", "notes", "move", "score", "faces", "redone") if k in check}
        video = add_video(name, job.get("image_id") or image_id_of(p), prompt, record, width, height, all_frames, e["fps"])
        job.update(state="done", status="Done", video=video, seed=seed)
        if not p.get("hd_of"):
            from . import avstudio
            avstudio.queue_clip_sound(video)  # v0.68.0 clips with sound (has an off switch)
        self.previews.pop(job["id"], None)

    async def shutdown(self) -> None:
        if self._worker:
            self._worker.cancel()


def image_id_of(p: dict[str, Any]) -> str:
    return p.get("image_id") or ""


def _image_size(path: Path) -> tuple[int, int]:
    w, h = images.png_size(path)
    if w and h:
        return w, h
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return 0, 0


manager = VideoJobs()


# ---------------- API ----------------

class LoraPick(BaseModel):
    key: str
    strength: float = Field(1.0, ge=-2, le=3)
    enabled: bool = True


class PictureIn(BaseModel):
    """The first picture for "From a description" (same fields as the Images page)."""
    model_id: str
    prompt: str = ""
    negative: str = ""
    style: str = ""
    character_ids: list[str] = Field([], max_length=3)
    width: int = Field(0, ge=0, le=2048)
    height: int = Field(0, ge=0, le=2048)


class VideoJobIn(BaseModel):
    engine: str
    quality: str = "fast"
    prompt: str = Field("", max_length=4000)
    negative: str = Field("", max_length=2000)
    image_id: str = ""
    start_image: str = ""  # an uploaded picture (from /api/images/upload)
    picture: PictureIn | None = None
    shape: str = ""  # straight from words: wide | tall | square
    seconds: int = Field(5, ge=1, le=15)
    then: list[str] = Field([], max_length=2)  # what happens in the next parts of a 10 or 15 second clip
    extend_of: str = ""  # "Keep going": continue this clip
    seed: int = -1
    loras: list[LoraPick] = Field([], max_length=6)
    anime: bool | None = None
    # the advanced drawer
    speedup: bool = True
    lively: bool = True  # first steps without the speed-up so motion isn't slow
    steps: int | None = Field(None, ge=1, le=60)
    cfg: float | None = Field(None, ge=0, le=15)
    shift: float | None = Field(None, ge=0, le=20)
    long_side: int | None = Field(None, ge=256, le=1600)
    hd_of: str = ""
    control_video: str = ""  # v0.68.0: a stick-figure movement video made by Video & audio


CONTROL_NAME_RE = re.compile(r"^burrow_ctrl_[0-9a-f]{16}\.mp4$")


@router.get("/api/video/engines")
def api_engines() -> dict[str, Any]:
    st = db.get_setting("video_speed", {}) or {}
    return {"engines": engines_out(), "qualities": {k: {"label": v["label"]} for k, v in QUALITY.items()},
            "lengths": list(LENGTHS), "speeds": st, "default_motion": DEFAULT_MOTION, "negative": NEGATIVE}


@router.post("/api/video/engines/{key}/install")
async def api_install(key: str) -> dict[str, Any]:
    try:
        started = install(key)
    except Exception as e:  # noqa: BLE001 - e.g. not enough disk space
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(400, str(e)) from e
    return {"started": len(started), "engines": engines_out()}


@router.get("/api/video/loras")
def api_loras() -> list[dict[str, Any]]:
    return video_loras()


@router.delete("/api/video/loras/{key}")
def api_delete_lora(key: str) -> dict[str, bool]:
    g = next((g for g in video_loras() if g["key"] == key), None)
    if not g:
        raise HTTPException(404, "Not found")
    for f in g["files"]:
        m = db.get_model(f["id"])
        if m:
            downloads.delete_files(m)
            db.delete_model(m["id"])
    return {"ok": True}


@router.get("/api/video/loras/search")
async def api_lora_search(q: str = "", engine: str = "wan22_i2v", sort: str = "popular", cursor: str = "") -> dict[str, Any]:
    e = ENGINES.get(engine) or ENGINES["wan22_i2v"]
    data = await civitai.search(q, "lora", sort, e["civitai_base"], cursor)
    have = {(m.get("meta") or {}).get("civitai_version") for m in db.list_models("lora")}
    for item in data["items"]:
        for v in item["versions"]:
            v["installed"] = v["id"] in have
    return data


class LoraDownloadIn(BaseModel):
    civitai_model: int
    civitai_version: int | None = None


@router.post("/api/video/loras/download")
async def api_lora_download(body: LoraDownloadIn) -> dict[str, Any]:
    item = await civitai.model(body.civitai_model)
    try:
        started = start_lora_download(item, body.civitai_version)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e)) from e
    return {"started": len(started)}


@router.post("/api/video/jobs")
async def api_start(j: VideoJobIn) -> dict[str, Any]:
    if j.quality not in QUALITY:
        raise HTTPException(400, "Unknown quality")
    if j.start_image and not images.INPUT_NAME_RE.match(j.start_image):
        raise HTTPException(400, "Bad starting picture")
    if j.control_video and not CONTROL_NAME_RE.match(j.control_video):
        raise HTTPException(400, "Bad movement video")
    if j.picture and not (j.picture.prompt.strip() or j.picture.character_ids):
        raise HTTPException(400, "Describe the first picture first.")
    p = j.model_dump()
    if p["picture"] is None:
        p.pop("picture")
    else:
        pic = p["picture"]
        for k in ("width", "height"):
            if not pic[k]:
                pic.pop(k)
    return manager.start(p)


@router.get("/api/video/jobs")
def api_jobs() -> list[dict[str, Any]]:
    return manager.list()


@router.post("/api/video/jobs/{jid}/cancel")
async def api_cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}


@router.delete("/api/video/jobs/{jid}")
def api_clear(jid: str) -> dict[str, bool]:
    manager.clear(jid)
    return {"ok": True}


@router.get("/api/video/jobs/{jid}/preview")
def api_preview(jid: str) -> Response:
    data = manager.previews.get(jid)
    if not data:
        raise HTTPException(404, "No preview yet")
    kind = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
    return Response(data, media_type=kind, headers={"Cache-Control": "no-store"})


@router.get("/api/videos")
def api_videos(before: float | None = None, limit: int = 60, image_id: str = "") -> list[dict[str, Any]]:
    return list_videos(min(max(limit, 1), 300), before, image_id)


@router.get("/api/videos/{vid}/file")
def api_video_file(vid: str, download: bool = False) -> FileResponse:
    v = get_video(vid)
    if not v or not (VIDEO_DIR / v["file"]).exists():
        raise HTTPException(404, "Clip not found")
    return FileResponse(VIDEO_DIR / v["file"], media_type="video/mp4" if v["file"].endswith(".mp4") else "video/webm",
                        filename=f"burrow-clip-{v['file']}" if download else None,
                        headers={"Cache-Control": "private, max-age=31536000, immutable"})


class VideoPatch(BaseModel):
    favorite: bool | None = None


@router.patch("/api/videos/{vid}")
def api_patch_video(vid: str, body: VideoPatch) -> dict[str, Any]:
    if not get_video(vid):
        raise HTTPException(404, "Clip not found")
    if body.favorite is not None:
        with _tx() as conn:
            conn.execute("UPDATE videos SET favorite = ? WHERE id = ?", (int(body.favorite), vid))
    return get_video(vid)  # type: ignore[return-value]


@router.delete("/api/videos/{vid}")
def api_delete_video(vid: str) -> dict[str, bool]:
    if not delete_video(vid):
        raise HTTPException(404, "Clip not found")
    return {"ok": True}


@router.post("/api/videos/{vid}/hd")
async def api_make_hd(vid: str) -> dict[str, Any]:
    """The same clip again in HD: same picture, words, seed and LoRAs, at 720p with more steps."""
    v = get_video(vid)
    if not v:
        raise HTTPException(404, "Clip not found")
    pr = v["params"]
    p = {"engine": pr.get("engine"), "quality": "hd", "prompt": pr.get("user_prompt", ""),
         "negative": pr.get("negative") if pr.get("negative") not in (NEGATIVE, NO_TALKING + NEGATIVE) else "", "image_id": v["image_id"],
         "seconds": pr.get("seconds", 5), "seed": pr.get("seed", -1), "loras": pr.get("loras") or [],
         "anime": pr.get("anime"), "speedup": pr.get("speedup", True),
         "lively": bool(pr.get("lively_steps", LIVELY_STEPS)), "shape": pr.get("shape", ""), "hd_of": vid,
         "then": pr.get("then") or []}
    if pr.get("extend_of"):
        raise HTTPException(409, "A continued clip can't be redone in HD. Make the first clip in HD, then press "
                                 "Keep going on it.")
    if pr.get("start_upload") or (v["image_id"] and not db.get_image(v["image_id"])):
        raise HTTPException(409, "The starting picture isn't in the gallery, so this clip can't be redone in HD. "
                                 "Animate the picture again with HD picked.")
    return manager.start(p)
