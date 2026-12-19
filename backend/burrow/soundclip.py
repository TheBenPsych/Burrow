"""v1.2.1 (batch 27, idea 7) clips with sound and connected shots: LTX-2.5.

LTX-2.5 (Lightricks, open weights, 22B) makes a clip from one picture with matching sound (voices, footsteps, rain) in
one go, and can join several shots into one connected scene when the description lists them. It sits next to Wan as
another way to make a picture move; Wan stays the default.

How Burrow runs it (like the long clips in longclip.py):
- The workflow is the engine's own template (video_ltx2_5_i2v.json), so node names always match the engine.
- Its files are about 37 GB. The repo is gated on Hugging Face (free sign-in, accept the terms, a token in
  Settings), so Burrow says so before the download. Nothing downloads by itself.
- The model is bigger than most cards, so part of it waits in RAM. The first clip is a short test while the RAM is
  watched every second; if the RAM ran low, Burrow stops there and says so (the PC must never freeze). Every clip is
  watched the same way.
- Shots: a shot list from the chat ("first X, then Y") becomes one description with numbered shots, which the model
  turns into connected shots.
"""

from __future__ import annotations

import asyncio
import random
import shutil
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import comfy, config, db, memfit, templates, warm
from .engine_jobs import Context, JobError, Kit, manager, output_path, register
from .longclip import RAM_OK_MB, _ram_guard

router = APIRouter()

TEMPLATE = "video_ltx2_5_i2v.json"
REPO = "Lightricks/LTX-2.5"
SAFE_KEY = "ltx25_test"
TEST_PROMPT_SUFFIX = " Keep it very short."

KIT = register(Kit(
    "ltx25", "Clips with sound (LTX-2.5)",
    {"model": {"repo": REPO, "path": "diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors",
               "kind": "diffusion_model", "size_mb": 22500, "label": "LTX-2.5 22B distilled (int8)"},
     "reader": {"repo": REPO, "path": "text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors",
                "kind": "text_encoder", "size_mb": 12800, "label": "Gemma 4 12B reader (int8)"},
     "vae": {"repo": REPO, "path": "vae/ltx-2.5-video-vae-bf16.safetensors", "kind": "vae", "size_mb": 1400,
             "label": "LTX-2.5 video VAE"},
     "audio_vae": {"repo": REPO, "path": "vae/ltx-2.5-audio-vae-bf16.safetensors", "kind": "vae", "size_mb": 200,
                   "label": "LTX-2.5 sound VAE"},
     "upscaler": {"repo": REPO, "path": "latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors",
                  "kind": "latent_upscale_model", "size_mb": 1000, "label": "LTX-2.5 sharpener"}},
    licence="LTX-2.5's weights are free for personal use (the LTX-2 Community License). The files are gated on Hugging "
            "Face: sign in there, accept the terms on the LTX-2.5 page, and add your token in Settings first.",
    need_mb=lambda p: {"need_mb": 22500 + 3000, "min_mb": 9000}, ram_mb=12000,
    about="Makes a picture move with matching sound, and can join several shots into one scene."))


def safety() -> dict[str, Any]:
    got = db.get_setting(SAFE_KEY, {}) or {}
    return got if isinstance(got, dict) else {}


def status() -> dict[str, Any]:
    s = KIT.status()
    s.update(template=templates.has(TEMPLATE), safety=safety())
    return s


def shots_prompt(prompt: str, shots: list[str]) -> str:
    """One description with numbered shots (the model makes them connected shots of one scene)."""
    shots = [x.strip() for x in shots if x and x.strip()][:4]
    if len(shots) < 2:
        return prompt.strip()
    return (prompt.strip() + "\n" if prompt.strip() else "") + " ".join(
        f"Shot {i}: {x.rstrip('.')}." for i, x in enumerate(shots, 1))


def build(ui: dict[str, Any], info: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    """The template with the picture, the words, the seed and where to save. Its file names are the files Burrow
    downloads, so they are left as they are."""
    api = templates.to_api(ui, info, keep=["SaveVideo"])
    if not templates.set_input(api, s["image"], "image", cls="LoadImage"):
        raise JobError("The engine's LTX-2.5 workflow changed. Update Burrow and try again.", "old_engine")
    text = [nid for nid in templates.find(api, "CLIPTextEncode")
            if "neg" not in str(api[nid].get("_meta", {}).get("title", "")).lower()]
    if not text:
        text = [nid for nid in api if "prompt" in api[nid]["inputs"] and isinstance(api[nid]["inputs"]["prompt"], str)]
    if not text:
        raise JobError("The engine's LTX-2.5 workflow changed. Update Burrow and try again.", "old_engine")
    key = "text" if "text" in api[text[0]]["inputs"] else "prompt"
    api[text[0]]["inputs"][key] = s["prompt"]
    for nid, node in api.items():
        for k in ("seed", "noise_seed"):
            if k in node["inputs"] and not isinstance(node["inputs"][k], list):
                node["inputs"][k] = int(s["seed"])
    templates.set_input(api, s["prefix"], "filename_prefix", cls="SaveVideo")
    return templates.strip_meta(templates.prune(api, templates.find(api, "SaveVideo")))


def _runner(s: dict[str, Any]):  # type: ignore[no-untyped-def]
    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        if not templates.has(TEMPLATE):
            raise JobError("This picture engine doesn't have the LTX-2.5 workflow yet. Update Burrow (it brings a "
                           "newer engine) and try again.", "old_engine")
        ui = await templates.load(TEMPLATE)
        info = await comfy.manager.object_info_all()
        test = not safety().get("ok")
        runs = (["test"] if test else []) + ["clip"]
        for kind in runs:
            s2 = {**s, "prefix": f"burrow-ltx/{job['id']}-{kind}",
                  "prompt": s["prompt"] + (TEST_PROMPT_SUFFIX if kind == "test" else "")}
            tracker = memfit.Tracker(memfit.clip_key("ltx25", kind, 0, 0, 0)).start()
            low: dict[str, int] = {}
            guard = asyncio.create_task(_ram_guard(ctx, low))
            try:
                outs = await ctx.run(build(ui, info, s2), "Making a short test clip" if kind == "test"
                                     else "Making the clip with sound")
            finally:
                guard.cancel()
                peak = await tracker.stop(keep=not low.get("stopped"))
            if low.get("stopped"):
                if kind == "test":
                    db.set_setting(SAFE_KEY, {"ok": False, "ram_low_mb": low.get("mb", 0), "vram_peak_mb": peak,
                                              "at": time.time()})
                raise JobError("Burrow stopped the clip: your PC's RAM was almost full, and going on could freeze it. "
                               "Close other programs and try again, or keep using Wan clips.", "low_ram")
            vids = [o for o in outs if str(o.get("filename", "")).lower().endswith((".mp4", ".webm", ".mov"))]
            if kind == "test":
                ram_low = int(low.get("mb") or warm.ram().get("available_mb") or 0)
                ok = ram_low >= RAM_OK_MB
                db.set_setting(SAFE_KEY, {"ok": ok, "ram_low_mb": ram_low, "vram_peak_mb": peak, "at": time.time()})
                for v in vids:
                    output_path(v).unlink(missing_ok=True)
                if not ok:
                    raise JobError(f"The test clip left only {ram_low / 1024:.1f} GB of RAM free, which isn't safe on "
                                   "this PC. Burrow keeps using Wan clips.", "unsafe")
                continue
            if ctx.cancelled():
                return
            if not vids or not output_path(vids[0]).exists():
                raise JobError("The engine finished but no clip came out.", "no_output")
            from . import video
            video.VIDEO_DIR.mkdir(parents=True, exist_ok=True)
            src = output_path(vids[0])
            name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{src.suffix}"
            await asyncio.to_thread(shutil.move, str(src), video.VIDEO_DIR / name)
            rec = {"engine": "ltx25", "seed": s["seed"], "user_prompt": s["prompt"], "source": "picture",
                   "quality": "sound", "sound": True, "shots": s.get("shots") or []}
            vid = video.add_video(name, s["image_id"], s["prompt"], rec, 0, 0, 0, 25)
            job.update(result=vid, video=vid)
        (config.COMFY_WORK_DIR / "input" / s["image"]).unlink(missing_ok=True)
    return run


class SoundIn(BaseModel):
    image_id: str = Field(..., min_length=1, max_length=64)
    prompt: str = Field(..., min_length=1, max_length=2000)
    shots: list[str] = Field(default_factory=list, max_length=4)
    seed: int = -1


def start(body: SoundIn) -> dict[str, Any]:
    from . import images
    pic = db.get_image(body.image_id)
    if not pic:
        raise JobError("That picture is gone.", "no_image")
    s0 = safety()
    if s0 and not s0.get("ok"):
        raise JobError("The test clip showed LTX-2.5 isn't safe on this PC (the RAM ran too low). Burrow keeps using "
                       "Wan clips.", "unsafe")
    s = {"image": images.from_gallery(pic), "image_id": body.image_id, "shots": body.shots,
         "prompt": shots_prompt(body.prompt, body.shots),
         "seed": body.seed if body.seed >= 0 else random.randint(0, 2**31)}
    return manager.start(KIT, s, _runner(s), f"Clip with sound: {body.prompt.strip()[:40]}")


@router.get("/api/video/sound")
def api_status() -> dict[str, Any]:
    return status()


@router.post("/api/video/sound/install")
async def api_install() -> dict[str, Any]:
    return {"started": KIT.install(), **status()}


@router.post("/api/video/sound")
def api_start(body: SoundIn) -> dict[str, Any]:
    try:
        return start(body)
    except JobError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/video/sound/jobs")
def api_jobs() -> list[dict[str, Any]]:
    return manager.list("ltx25")


@router.post("/api/video/sound/jobs/{jid}/cancel")
def api_cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}
