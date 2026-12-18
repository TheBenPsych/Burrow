"""Long clips from one picture with FastPAN2 (v0.99.0, batch 20 idea 3).

FastPAN2 (December 2026, Apache 2.0) is a "world model": it plays a scene forward from one picture for 5 to 20 seconds
in one go (1248×704 or 704×1248, 24 frames a second, 8 steps), instead of joining 5-second clips.

How Burrow runs it:
- The workflow is the engine's own template (templates.py), so its node names and settings always match the engine.
- The template writes its long scene description with a 16 GB caption model inside the engine. Burrow writes it with
  the chat model you already have instead, using the template's own instructions, so that download is skipped.
- Its makers haven't said how much graphics memory it needs, and the model is bigger than most cards. So the first
  time, Burrow makes a 2-second test clip and watches the graphics card and the RAM while it runs. If the RAM ran low,
  it stops there and says so (the PC must never freeze). The longest clip it then allows depends on how much RAM was
  left. While any clip runs, the RAM is watched every second and the clip is stopped if it gets too low.
"""

from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import shutil
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import comfy, config, db, memfit, templates, warm
from .engine_jobs import Context, JobError, Kit, manager, output_path, register

router = APIRouter()

TEMPLATE = "video_fastpan2.json"
FPS = 24
TEST_SECONDS = 2
SAFE_KEY = "fastpan2_test"
RAM_STOP_MB = 1500      # stop a running clip below this much free RAM
RAM_OK_MB = 3000        # the test clip must leave at least this much free
SIZES = {"wide": (1248, 704), "tall": (704, 1248)}

KIT = register(Kit(
    "fastpan2", "Long clips (FastPAN2)",
    {"model": {"repo": "Comfy-Org/PAN2", "path": "diffusion_models/fastpan2_int8_convrot.safetensors",
               "kind": "diffusion_model", "size_mb": 27400, "label": "FastPAN2 (int8)"},
     "reader": {"repo": "Comfy-Org/PAN2", "path": "text_encoders/qwen3.5_9b_int8_convrot.safetensors",
                "kind": "text_encoder", "size_mb": 9100, "label": "Qwen3.5 9B reader (int8)"},
     "vae": {"repo": "Comfy-Org/PAN2", "path": "vae/wan2.2_vae.safetensors", "kind": "vae", "size_mb": 1300,
             "label": "Wan 2.2 VAE"}},
    licence="FastPAN2 is Apache 2.0: free for anything.",
    need_mb=lambda p: need_mb(int(p.get("seconds") or 5)), ram_mb=8000,
    about="Plays a scene forward from one picture for 5 to 20 seconds in one go."))


def frames_for(seconds: float) -> int:
    """The template's own rule: 4 * ceil(seconds * 24 / 4) + 1 (5 s = 121 frames)."""
    import math
    return 4 * math.ceil(seconds * FPS / 4) + 1


def need_mb(seconds: int) -> dict[str, int]:
    """Graphics memory: the model's own part that must be on the card plus the frames being drawn. The rest of the
    model waits in RAM (the engine moves it in and out), so `least` is far below the model's size."""
    act = int(900 + 160 * seconds)
    return {"need_mb": KIT.files["model"]["size_mb"] + act, "min_mb": 6000 + act}


def safety() -> dict[str, Any]:
    """What the test clip found: {} (not tested yet), or {ok, ram_low_mb, vram_peak_mb, max_seconds, at}."""
    got = db.get_setting(SAFE_KEY, {}) or {}
    return got if isinstance(got, dict) else {}


def max_seconds(ram_low_mb: int) -> int:
    """Longer clips need more room: the longest allowed from what the 2-second test left free."""
    if ram_low_mb >= 9000:
        return 20
    if ram_low_mb >= 6000:
        return 15
    if ram_low_mb >= 4000:
        return 10
    return 5


def status() -> dict[str, Any]:
    s = KIT.status()
    s.update(template=templates.has(TEMPLATE), safety=safety(), test_seconds=TEST_SECONDS)
    return s


# ---------------- the caption ----------------

def extract_caption(text: str) -> str:
    """The template's "Extract Caption JSON" steps: cut after the last }, take refined_prompt, unescape once."""
    t = re.sub(r"(?s)^(.*\}).*$", r"\1", text.strip())
    try:
        d = json.loads(t[t.find("{"):])
        if isinstance(d, dict) and isinstance(d.get("refined_prompt"), (str, dict)):
            rp = d["refined_prompt"]
            return rp if isinstance(rp, str) else json.dumps(rp)
    except ValueError:
        pass
    m = re.search(r'"refined_prompt"\s*:\s*"(.*)"', t, re.S)
    if not m:
        return ""
    return re.sub(r'\\(u[0-9a-fA-F]{4}|["\\/bfnrt])', lambda x: x.group(1) if len(x.group(1)) == 1 else
                  chr(int(x.group(1)[1:], 16)), m.group(1)).strip()


async def write_caption(policy: str, prompt: str, seconds: float, picture: dict[str, Any] | None) -> str:
    """The long scene description, written by Burrow's chat model with the template's own instructions."""
    from . import everyday
    seen = (picture or {}).get("prompt") or ""
    user = f"{prompt.strip()}\n\nduration_sec: {seconds:g}"
    if seen:
        user += f"\n\nThe first frame (the picture) shows: {seen[:1200]}"
    images = []
    if picture and everyday._vision_ok():
        try:
            data = (config.GALLERY_DIR / picture["file"]).read_bytes()
            images = [f"data:image/png;base64,{base64.b64encode(data).decode()}"]
        except OSError:
            images = []
    try:
        out = await everyday.ask(policy or "Describe the video in rich detail as JSON {\"refined_prompt\": \"...\"}.",
                                 user, images=images or None, max_tokens=3000, temp=0.2)
    except HTTPException:
        return ""
    return extract_caption(out)


# ---------------- the job ----------------

def build(ui: dict[str, Any], info: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    api = templates.to_api(ui, info, keep=["SaveVideo"])
    f = s["files"]
    templates.set_input(api, s["image"], "image", cls="LoadImage")
    templates.set_input(api, f["model"], "unet_name", cls="UNETLoader")
    for nid in templates.find(api, "CLIPLoader"):
        if (api[nid]["inputs"].get("type") or "") == "pan2" or len(templates.find(api, "CLIPLoader")) == 1:
            api[nid]["inputs"]["clip_name"] = f["reader"]
    templates.set_input(api, f["vae"], "vae_name", cls="VAELoader")
    if not templates.set_input(api, s["caption"], "text", cls="CLIPTextEncode", title="positive"):
        raise JobError("The engine's FastPAN2 workflow changed. Update Burrow and try again.", "old_engine")
    if not templates.set_input(api, float(s["seconds"]), "value", cls="PrimitiveFloat", title="duration"):
        templates.set_input(api, frames_for(s["seconds"]), "length", cls="Wan22ImageToVideoLatent")
    templates.set_input(api, s["width"], "width", cls="Wan22ImageToVideoLatent")
    templates.set_input(api, s["height"], "height", cls="Wan22ImageToVideoLatent")
    for nid in templates.find(api, "KSampler"):
        api[nid]["inputs"]["seed"] = int(s["seed"])
    templates.set_input(api, s["prefix"], "filename_prefix", cls="SaveVideo")
    return templates.strip_meta(templates.prune(api, templates.find(api, "SaveVideo")))


async def _ram_guard(ctx: Context, low: dict[str, int]) -> None:
    """Every second: note the lowest free RAM; stop the clip before the PC runs out."""
    while True:
        r = warm.ram()
        free = int(r.get("available_mb") or 0)
        if free:
            low["mb"] = min(low.get("mb", free), free)
            if free < RAM_STOP_MB:
                low["stopped"] = 1
                ctx.jobs.cancel(ctx.job["id"])  # the engine run sees it and interrupts the engine
                return
        await asyncio.sleep(1)


def _runner(s: dict[str, Any]):  # type: ignore[no-untyped-def]
    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        ui = await templates.load(TEMPLATE)
        info = await comfy.manager.object_info_all()
        s["files"] = files
        if not s.get("caption"):
            ctx.say("Writing the scene out in full…")
            policy = templates.page_text(ui, r"rewriter policy|policy")
            s["caption"] = await write_caption(policy, s["prompt"], s["seconds"], s.get("picture")) or s["prompt"]
        test = not safety().get("ok")
        runs = ([TEST_SECONDS] if test else []) + [s["seconds"]]
        for i, secs in enumerate(runs):
            is_test = test and i == 0
            if not is_test:
                limit = max_seconds(int(safety().get("ram_low_mb") or 0))
                if secs > limit:
                    ctx.say(f"Your PC has room for up to {limit} seconds: making {limit}.")
                    secs = limit
            s2 = {**s, "seconds": secs, "prefix": f"burrow-long/{job['id']}-{i}", "seed": s["seed"]}
            key = memfit.clip_key("fastpan2", "long", s["width"], s["height"], frames_for(secs))
            tracker = memfit.Tracker(key).start()
            low: dict[str, int] = {}
            guard = asyncio.create_task(_ram_guard(ctx, low))
            try:
                outs = await ctx.run(build(ui, info, s2), "Making a 2-second test clip" if is_test else "Making the clip")
            finally:
                guard.cancel()
                peak = await tracker.stop(keep=not low.get("stopped"))
            if low.get("stopped"):
                if is_test:
                    db.set_setting(SAFE_KEY, {"ok": False, "ram_low_mb": low.get("mb", 0), "vram_peak_mb": peak,
                                              "max_seconds": 0, "at": time.time()})
                raise JobError("Burrow stopped the clip: your PC's RAM was almost full, and going on could freeze it. "
                               "Close other programs and try again, or keep using the 5-second clips.", "low_ram")
            vids = [o for o in outs if str(o.get("filename", "")).lower().endswith((".mp4", ".webm", ".mov"))]
            if is_test:
                ram_low = int(low.get("mb") or warm.ram().get("available_mb") or 0)
                ok = ram_low >= RAM_OK_MB
                db.set_setting(SAFE_KEY, {"ok": ok, "ram_low_mb": ram_low, "vram_peak_mb": peak,
                                          "max_seconds": max_seconds(ram_low) if ok else 0, "at": time.time()})
                for v in vids:
                    output_path(v).unlink(missing_ok=True)
                if not ok:
                    raise JobError(f"The test clip left only {ram_low / 1024:.1f} GB of RAM free, which isn't safe "
                                   "for longer clips on this PC. Burrow keeps using the 5-second clips.", "unsafe")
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
            rec = {"engine": "fastpan2", "seed": s["seed"], "seconds": secs, "user_prompt": s["prompt"],
                   "caption": s["caption"][:4000], "source": "picture", "quality": "long"}
            vid = video.add_video(name, s["image_id"], s["prompt"], rec, s["width"], s["height"], frames_for(secs), FPS)
            job.update(result=vid, video=vid)
        (config.COMFY_WORK_DIR / "input" / s["image"]).unlink(missing_ok=True)
    return run


class LongIn(BaseModel):
    image_id: str = Field(..., min_length=1, max_length=64)
    prompt: str = Field(..., min_length=1, max_length=2000)
    seconds: int = Field(10, ge=3, le=20)
    seed: int = -1


def start(body: LongIn) -> dict[str, Any]:
    from . import images
    pic = db.get_image(body.image_id)
    if not pic:
        raise JobError("That picture is gone.", "no_image")
    s0 = safety()
    if s0 and not s0.get("ok"):
        raise JobError("The test clip showed long clips aren't safe on this PC (the RAM ran too low). Burrow keeps "
                       "using the 5-second clips.", "unsafe")
    w, h = SIZES["tall" if (pic.get("height") or 0) > (pic.get("width") or 0) else "wide"]
    s = {"image": images.from_gallery(pic), "image_id": body.image_id, "prompt": body.prompt.strip(),
         "seconds": body.seconds, "width": w, "height": h, "picture": {"file": pic["file"], "prompt": pic.get("prompt", "")},
         "seed": body.seed if body.seed >= 0 else random.randint(0, 2**31)}
    return manager.start(KIT, s, _runner(s), f"Long clip: {body.prompt.strip()[:40]}")


@router.get("/api/video/long")
def api_status() -> dict[str, Any]:
    return status()


@router.post("/api/video/long/install")
def api_install() -> dict[str, Any]:
    return {"started": KIT.install(), **status()}


@router.post("/api/video/long")
def api_start(body: LongIn) -> dict[str, Any]:
    try:
        return start(body)
    except JobError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/video/long/jobs")
def api_jobs() -> list[dict[str, Any]]:
    return manager.list("fastpan2")


@router.post("/api/video/long/jobs/{jid}/cancel")
def api_cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}
