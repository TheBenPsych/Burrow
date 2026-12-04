"""Talking characters (v0.39.0): a picture of a character says a line, with the lips in time.

The line is read aloud first (the character's own voice: with feeling when they have one, else Read aloud), or a
song from Music & sounds is used. InfiniteTalk (an add-on for the Wan 2.1 picture-to-video model) then moves the
face and the lips to the sound. Long lines are made in 3-second pieces, each one carrying on from the last frames of
the piece before. Two people in one picture can talk to each other: the one on the left says the first line and the
one on the right answers.

The clip lands in the Video page's library like any other clip.
"""

from __future__ import annotations

import io
import math
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import config, db, video
from .engine_jobs import Context, Graph, JobError, Kit, manager, output_path, register

router = APIRouter()

FPS = 25
CHUNK = 81          # frames per piece (what the model was trained on)
MOTION = 9          # frames of the piece before that the next one carries on from
MAX_SECONDS = {"one": 20.0, "two": 24.0}
LINE_MAX_SECONDS = 12.0
GAP_S = 0.35        # a breath between the two people's lines
STEPS = 6           # with the speed-up LoRA (the template's setting)
MB = 1024 * 1024

WAN = "Kijai/WanVideo_comfy_fp8_scaled"
REPACK = "Comfy-Org/Wan_2.1_ComfyUI_repackaged"

BASE_FILES: dict[str, dict[str, Any]] = {
    # shared with the Video page's text reader and VAE when those are already there (found by file name)
    "umt5": {"repo": "Comfy-Org/Wan-2.2", "path": "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
             "kind": "text_encoder", "size_mb": 6736, "label": "Text reader (UMT5-XXL, fp8)"},
    "vae": {"repo": "Comfy-Org/Wan-2.2", "path": "split_files/vae/wan_2.1_vae.safetensors", "kind": "vae",
            "size_mb": 254, "label": "Video VAE (Wan 2.1)"},
    "unet": {"repo": WAN, "path": "I2V/Wan2_1-I2V-14B-480p_fp8_e4m3fn_scaled_KJ.safetensors", "kind": "diffusion_model",
             "size_mb": 16400, "label": "Wan 2.1 picture-to-video 14B (480p, fp8)"},
    "fast": {"repo": "Kijai/WanVideo_comfy", "path": "Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
             "kind": "lora", "size_mb": 738, "label": "6-step speed-up"},
    "ears": {"repo": "Kijai/wav2vec2_safetensors", "path": "wav2vec2-chinese-base_fp16.safetensors",
             "kind": "audio_encoder", "size_mb": 190, "label": "Speech listener (wav2vec2)"},
}
ONE_PATCH = {"repo": REPACK, "path": "split_files/model_patches/wan2.1_infiniteTalk_single_fp16.safetensors",
             "kind": "model_patch", "size_mb": 2600, "label": "InfiniteTalk (one person)"}
TWO_PATCH = {"repo": REPACK, "path": "split_files/model_patches/wan2.1_infiniteTalk_multi_fp16.safetensors",
             "kind": "model_patch", "size_mb": 2600, "label": "InfiniteTalk (two people)"}


def _need(params: dict[str, Any]) -> dict[str, int]:
    w, h = params.get("width") or 832, params.get("height") or 480
    act = int(video.ACT_MB_PER_MPF * (w * h / 1e6) * CHUNK)
    need = BASE_FILES["unet"]["size_mb"] + ONE_PATCH["size_mb"] + BASE_FILES["fast"]["size_mb"] + act + 900
    least = int(0.55 * BASE_FILES["unet"]["size_mb"]) + ONE_PATCH["size_mb"] + act + 900
    return {"need_mb": need, "min_mb": min(least, need)}


LICENCE = "Apache 2.0 (Wan 2.1, InfiniteTalk)"
ONE = register(Kit("talk", "Talking characters", {**{k: dict(v) for k, v in BASE_FILES.items()}, "patch": dict(ONE_PATCH)},
                   licence=LICENCE, need_mb=_need, ram_mb=10000,
                   about="A picture of a character says a line in their own voice, lips in time. Up to 20 seconds."))
TWO = register(Kit("talk2", "Two people talking", {**{k: dict(v) for k, v in BASE_FILES.items()}, "patch": dict(TWO_PATCH)},
                   licence=LICENCE, need_mb=_need, ram_mb=10000,
                   about="Two people in one picture talk to each other: the left one speaks, the right one answers."))
KITS = {"one": ONE, "two": TWO}


# ---------------- sound ----------------

def read_audio(data: bytes) -> tuple[Any, int]:
    """Any WAV/MP3/OGG → mono float32 samples and the sample rate."""
    import numpy as np
    import soundfile as sf
    samples, rate = sf.read(io.BytesIO(data), dtype="float32")
    if getattr(samples, "ndim", 1) > 1:
        samples = samples.mean(axis=1)
    return np.asarray(samples, dtype="float32"), int(rate)


def resample(samples: Any, rate: int, to: int) -> Any:
    import numpy as np
    if rate == to or len(samples) == 0:
        return samples
    n = int(round(len(samples) * to / rate))
    return np.interp(np.linspace(0, len(samples) - 1, n), np.arange(len(samples)), samples).astype("float32")


def wav_bytes(samples: Any, rate: int) -> bytes:
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, samples, rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def frames_for(seconds: float) -> tuple[int, int]:
    """(pieces, frames): the first piece is CHUNK frames, every next one adds CHUNK - MOTION."""
    need = math.ceil(seconds * FPS) + 1
    pieces = 1 + max(0, math.ceil((need - CHUNK) / (CHUNK - MOTION)))
    return pieces, CHUNK + (pieces - 1) * (CHUNK - MOTION)


def lay_out(parts: list[tuple[Any, int]], limit: float) -> dict[str, Any]:
    """Speakers' sounds → one rate, the first one followed by a breath, cut to the limit, and the whole thing padded
    with quiet to the clip's last frame (so the last piece has sound under it)."""
    import numpy as np
    rate = max(r for _, r in parts)
    tracks = [resample(s, r, rate) for s, r in parts]
    if len(tracks) > 1:
        tracks[0] = np.concatenate([tracks[0], np.zeros(int(GAP_S * rate), dtype="float32")])
    total = sum(len(t) for t in tracks)
    if total > limit * rate:
        raise JobError(f"That's {total / rate:.0f} seconds of talking; the most is {limit:.0f}. Use a shorter line.",
                       "too_long")
    pieces, frames = frames_for(total / rate)
    pad = int(math.ceil(frames / FPS * rate)) - total
    whole = np.concatenate([*tracks, np.zeros(max(0, pad), dtype="float32")])
    return {"rate": rate, "tracks": tracks, "whole": whole, "pieces": pieces, "frames": frames,
            "seconds": round(total / rate, 2)}


async def speech(character_id: str, text: str) -> tuple[Any, int]:
    from . import voice, voice_plus
    text = voice.speakable(text)
    if not text:
        raise JobError("There are no words to say.", "no_text")
    wav = await voice_plus.speak(character_id or None, text)
    if wav is None:
        if not voice.installed("tts"):
            raise JobError("Talking needs a voice: install Read aloud in Settings → Voice first.", "no_voice")
        v, speed = voice.voice_for(character_id or None)
        import asyncio
        wav = await asyncio.to_thread(voice.synth, text, v, speed)
    return read_audio(wav)


def song_audio(track_id: str) -> tuple[Any, int]:
    from . import music
    t = music.get_track(track_id)
    if not t or not (music.AUDIO_DIR / t["file"]).exists():
        raise JobError("That song is gone.", "no_track")
    return read_audio((music.AUDIO_DIR / t["file"]).read_bytes())


# ---------------- the clip ----------------

def clip_size(w: int, h: int) -> tuple[int, int]:
    if w > h * 1.15:
        return 832, 480
    if h > w * 1.15:
        return 480, 832
    return 640, 640


def mask_png(width: int, height: int, left: bool) -> bytes:
    """White over one person's half of the picture (with a small gap in the middle)."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (width, height), "black")
    gap = width // 20
    box = (0, 0, width // 2 - gap, height) if left else (width // 2 + gap, 0, width, height)
    ImageDraw.Draw(im).rectangle(box, fill="white")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def talk_workflow(s: dict[str, Any]) -> dict[str, Any]:
    f = s["files"]
    two = s["mode"] == "two"
    g = Graph()
    model = g.add("LoraLoaderModelOnly", model=[g.add("UNETLoader", unet_name=f["unet"], weight_dtype="default"), 0],
                  lora_name=f["fast"], strength_model=1.0)
    clip = g.add("CLIPLoader", clip_name=f["umt5"], type="wan")
    pos = g.add("CLIPTextEncode", clip=[clip, 0], text=s["prompt"])
    neg = g.add("ConditioningZeroOut", conditioning=[pos, 0])
    vae = g.add("VAELoader", vae_name=f["vae"])
    patch = g.add("ModelPatchLoader", name=f["patch"])
    ears = g.add("AudioEncoderLoader", audio_encoder_name=f["ears"])
    heard = [g.add("AudioEncoderEncode", audio_encoder=[ears, 0], audio=[g.add("LoadAudio", audio=a), 0])
             for a in s["audio_parts"]]
    start = g.add("LoadImage", image=s["start_image"])
    extra: dict[str, Any] = {"mode": "single_speaker"}
    if two:
        extra = {"mode": "two_speakers", "mode.audio_encoder_output_2": [heard[1], 0],
                 "mode.mask_1": [g.add("LoadImageMask", image=s["masks"][0], channel="red"), 0],
                 "mode.mask_2": [g.add("LoadImageMask", image=s["masks"][1], channel="red"), 0]}
    frames: Any = None
    for i in range(s["pieces"]):
        prev = {"previous_frames": frames} if frames is not None else {}
        t = g.add("WanInfiniteTalkToVideo", model=[model, 0], model_patch=[patch, 0], positive=[pos, 0],
                  negative=[neg, 0], vae=[vae, 0], width=s["width"], height=s["height"], length=CHUNK,
                  start_image=[start, 0], audio_encoder_output_1=[heard[0], 0], motion_frame_count=MOTION,
                  audio_scale=1.0, **extra, **prev)
        sampled = g.add("SamplerCustomAdvanced", noise=[g.add("RandomNoise", noise_seed=s["seed"] + i), 0],
                        guider=[g.add("CFGGuider", model=[t, 0], positive=[t, 1], negative=[t, 2], cfg=1.0), 0],
                        sampler=[g.add("KSamplerSelect", sampler_name="euler"), 0],
                        sigmas=[g.add("BasicScheduler", model=[t, 0], scheduler="normal", steps=STEPS, denoise=1.0), 0],
                        latent_image=[t, 3])
        dec = g.add("VAEDecode", samples=[sampled, 0], vae=[vae, 0])
        if frames is None:
            frames = [dec, 0]
        else:  # the first frames of a later piece repeat the end of the one before: keep them once
            new = g.add("ImageFromBatch", image=[dec, 0], batch_index=MOTION, length=CHUNK - MOTION)
            frames = [g.add("ImageBatch", image1=frames, image2=[new, 0]), 0]
    clip_out = g.add("CreateVideo", images=frames, fps=float(FPS), audio=[g.add("LoadAudio", audio=s["audio_all"]), 0])
    g.add("SaveVideo", video=[clip_out, 0], filename_prefix=s["prefix"], format="mp4", codec="h264")
    return g.nodes


def prompt_for(mode: str, extra: str) -> str:
    base = ("Two people are talking to each other, natural facial expressions, blinking, small head movements."
            if mode == "two" else
            "A person is talking, natural facial expressions, blinking, small head and shoulder movements.")
    return f"{base} {extra.strip()}".strip()


def _runner(s: dict[str, Any]):  # type: ignore[no-untyped-def]
    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        inp = config.COMFY_WORK_DIR / "input"
        made = [inp / n for n in [s["start_image"], *s["audio_parts"], s["audio_all"], *s.get("masks", [])]]
        s["files"] = files
        s["prefix"] = f"burrow-talk/{job['id']}"
        try:
            outs = await ctx.run(talk_workflow(s), "Making the clip")
        finally:
            for p in made:
                p.unlink(missing_ok=True)
        if ctx.cancelled():
            return
        vids = [o for o in outs if Path(o["filename"]).suffix.lower() in (".mp4", ".webm")]
        if not vids or not output_path(vids[0]).exists():
            raise JobError("The engine finished but no clip came out.", "no_output")
        src = output_path(vids[0])
        video.VIDEO_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}{src.suffix}"
        shutil.move(str(src), video.VIDEO_DIR / name)
        record = {"source": "talk", "talk_mode": s["mode"], "lines": s["lines"], "track_id": s.get("track_id") or "",
                  "character_ids": s["character_ids"], "seed": s["seed"], "pieces": s["pieces"],
                  "talk_seconds": s["seconds"], "conversation_id": s.get("conversation_id") or "",
                  "message_id": s.get("message_id") or ""}
        clip = video.add_video(name, s["image_id"], s["prompt"], record, s["width"], s["height"], s["frames"], FPS)
        job.update(result=clip, video=clip)
    return run


class TalkIn(BaseModel):
    image_id: str = Field(..., min_length=1, max_length=64)
    mode: str = Field("one", pattern="^(one|two)$")
    line: str = Field("", max_length=1200)
    character_id: str = Field("", max_length=64)
    line2: str = Field("", max_length=1200)
    character_id2: str = Field("", max_length=64)
    track_id: str = Field("", max_length=64)  # sing a song from Music & sounds instead of a line
    prompt: str = Field("", max_length=400)
    seed: int = -1
    conversation_id: str = Field("", max_length=64)
    message_id: str = Field("", max_length=64)


async def start(body: TalkIn) -> dict[str, Any]:
    import random
    kit = KITS[body.mode]
    if not kit.ready():
        raise JobError(f"{kit.label} isn't installed yet. Press Get it first.", "missing_files")
    im = db.get_image(body.image_id)
    path = config.GALLERY_DIR / im["file"] if im else None
    if not path or not path.exists():
        raise JobError("That picture is gone.", "no_image")
    if body.track_id:
        parts = [song_audio(body.track_id)]
        lines = []
    else:
        if not body.line.strip() or (body.mode == "two" and not body.line2.strip()):
            raise JobError("Type what they say first." if body.mode == "one" else "Type both people's lines first.",
                           "no_text")
        parts = [await speech(body.character_id, body.line)]
        lines = [body.line.strip()]
        if body.mode == "two":
            parts.append(await speech(body.character_id2, body.line2))
            lines.append(body.line2.strip())
        for (smp, rate), ln in zip(parts, lines):
            if len(smp) / rate > LINE_MAX_SECONDS:
                raise JobError(f"\"{ln[:40]}…\" is {len(smp) / rate:.0f} seconds long when read aloud; the most for "
                               f"one line is {LINE_MAX_SECONDS:.0f}. Split it up.", "too_long")
    if body.mode == "two" and body.track_id:
        raise JobError("A song is sung by one person. Pick One person.", "bad_mode")
    laid = lay_out(parts, MAX_SECONDS[body.mode])
    if laid["seconds"] > MAX_SECONDS[body.mode]:
        raise JobError("That's too long.", "too_long")
    from PIL import Image
    with Image.open(path) as pic:
        width, height = clip_size(*pic.size)
    inp = config.COMFY_WORK_DIR / "input"
    inp.mkdir(parents=True, exist_ok=True)
    tag = uuid.uuid4().hex[:10]
    start_image = f"talk-{tag}{path.suffix.lower() or '.png'}"
    shutil.copy(path, inp / start_image)
    audio_parts = []
    for i, t in enumerate(laid["tracks"]):
        audio_parts.append(f"talk-{tag}-{i + 1}.wav")
        (inp / audio_parts[-1]).write_bytes(wav_bytes(t, laid["rate"]))
    audio_all = f"talk-{tag}-all.wav"
    (inp / audio_all).write_bytes(wav_bytes(laid["whole"], laid["rate"]))
    masks: list[str] = []
    if body.mode == "two":
        for side, left in (("l", True), ("r", False)):
            masks.append(f"talk-{tag}-{side}.png")
            (inp / masks[-1]).write_bytes(mask_png(width, height, left))
    s = {"mode": body.mode, "image_id": body.image_id, "start_image": start_image, "audio_parts": audio_parts,
         "audio_all": audio_all, "masks": masks, "width": width, "height": height, "pieces": laid["pieces"],
         "frames": laid["frames"], "seconds": laid["seconds"], "lines": lines, "track_id": body.track_id,
         "character_ids": [c for c in (body.character_id, body.character_id2) if c],
         "prompt": prompt_for(body.mode, body.prompt), "conversation_id": body.conversation_id,
         "message_id": body.message_id,
         "seed": body.seed if body.seed >= 0 else random.randint(0, 2**31)}
    title = (lines[0] if lines else "Singing")[:60]
    return manager.start(kit, s, _runner(s), f"Talking clip: {title}")


def _err(e: JobError) -> HTTPException:
    return HTTPException(409 if e.code in ("missing_files", "busy") else 400, str(e))


# ---------------- what the chat offers ----------------

QUOTE_RE = re.compile(r"[\"“]([^\"”]{2,600})[\"”]")


def lines_of(text: str, name: str) -> list[str]:
    """What a character says in a reply: the quoted bits in paragraphs that name them (or every quote when the
    reply has just one speaker), joined per paragraph."""
    from . import voice
    out = []
    text = re.sub(r"<(picture|artifact|file|choices|options|think)\b.*?(?:</\1\s*>|$)", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]{0,200}>", " ", text)
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    for p in paras:
        quotes = QUOTE_RE.findall(p)
        if not quotes:
            continue
        if name and not re.search(rf"\b{re.escape(name.split()[0])}\b", p, re.I) and len(paras) > 1:
            continue
        out.append(voice.speakable(" ".join(q.strip() for q in quotes)))
    return [x for x in out if x][:6]


# ---------------- endpoints ----------------

@router.get("/api/talk/status")
def status() -> dict[str, Any]:
    from . import voice, voice_plus
    return {"kits": {k: kit.status() for k, kit in KITS.items()}, "voice": voice.installed("tts"),
            "feeling": voice_plus.installed(), "max_seconds": MAX_SECONDS, "line_max_seconds": LINE_MAX_SECONDS}


@router.post("/api/talk/install/{mode}")
def install(mode: str) -> dict[str, Any]:
    if mode not in KITS:
        raise HTTPException(404, "Unknown kind")
    return {"started": KITS[mode].install()}


@router.post("/api/talk")
async def make(body: TalkIn) -> dict[str, Any]:
    try:
        return await start(body)
    except JobError as e:
        raise _err(e) from e


@router.get("/api/talk/jobs")
def jobs() -> list[dict[str, Any]]:
    return [j for j in manager.list() if j["kit"] in ("talk", "talk2")]


@router.post("/api/talk/jobs/{jid}/cancel")
def cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}


@router.get("/api/talk/lines")
def suggest(message_id: str, character_id: str = "") -> dict[str, Any]:
    """The lines a character says in a chat reply, to fill the Talk box."""
    m = db.get_message(message_id)
    if not m:
        raise HTTPException(404, "Message not found")
    c = db.get_character(character_id) if character_id else None
    return {"lines": lines_of(m.get("content") or "", (c or {}).get("name") or "")}


