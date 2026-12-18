"""v0.68.0 Video and audio studio.

On the processor (the graphics card stays free):
- Video studio: put clips one after another, trim each, speed up or slow down, crop for phones (9:16) or square,
  a title at the start, and music under it. Saves an MP4 that plays everywhere.
- Video background remover: the person on their own, with a see-through, green, blurred, plain or picture
  background.
- Subtitles: the speech in a video written out with times (.srt and .vtt files), optionally translated, and
  optionally burned into the picture.
- Dub into another language: the speech is written out, translated by your chat model, read aloud in the new
  language, and laid over the video with the original sound turned down.
- Audio cleaner: less hiss and hum, an even volume.
- Voice changer: deeper, higher, robot, radio, echo, cave and more.
- Split any song: vocals, drums, bass and the rest as separate files, plus a karaoke version (no vocals).
- Song to sheet music: the notes of a tune as a MIDI file and MusicXML (opens in MuseScore, free).
- Smoother and sharper clips: twice the frames (smoother motion) and twice the size.
- GIF and meme maker: a GIF from any clip, and memes with the classic top and bottom words.

Everything long runs as a job you can watch and cancel; the results land on the Video page's studio list.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import textwrap
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, db, media

router = APIRouter()

MAX_UPLOAD = 4 * 1024 * 1024 * 1024
SR = 44100
KOKORO_LANG = {  # voices that speak each language (Kokoro v1.0)
    "english": "af_heart", "spanish": "ef_dora", "french": "ff_siwis", "italian": "if_sara", "portuguese": "pf_dora",
    "hindi": "hf_alpha", "japanese": "jf_alpha", "chinese": "zf_xiaobei", "british english": "bf_emma",
}
KOKORO_CODE = {"english": "en-us", "british english": "en-gb", "spanish": "es", "french": "fr-fr", "italian": "it",
               "portuguese": "pt-br", "hindi": "hi", "japanese": "ja", "chinese": "cmn"}


def work_dir() -> Path:
    d = config.DATA_DIR / "avstudio"
    (d / "in").mkdir(parents=True, exist_ok=True)
    (d / "out").mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------------------------- files in and out

def _items() -> list[dict[str, Any]]:
    return list(db.get_setting("av_items", []) or [])


def _remember(kind: str, label: str, files: list[Path], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    it = {"id": uuid.uuid4().hex[:12], "kind": kind, "label": label[:120], "at": time.time(),
          "files": [f.name for f in files], **(extra or {})}
    db.set_setting("av_items", [*_items(), it][-300:])
    return it


def _in(fid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}\.[a-z0-9]{1,5}", fid):
        raise HTTPException(404, "No such file.")
    p = work_dir() / "in" / fid
    if not p.exists():
        raise HTTPException(404, "That file is gone. Add it again.")
    return p


def _out(name: str) -> Path:
    return work_dir() / "out" / name


def source(ref: str) -> Path:
    """An uploaded file id, a Video page clip ("clip:<id>"), or a music track ("track:<id>")."""
    if ref.startswith("clip:"):
        from . import video
        v = video.get_video(ref[5:])
        if not v or not (video.VIDEO_DIR / v["file"]).exists():
            raise HTTPException(404, "That clip is gone.")
        return video.VIDEO_DIR / v["file"]
    if ref.startswith("out:"):
        p = _out(Path(ref[4:]).name)
        if not p.exists():
            raise HTTPException(404, "That file is gone.")
        return p
    return _in(ref)


@router.post("/api/av/upload")
async def upload(request: Request, name: str = "file") -> dict[str, Any]:
    ext = (Path(name).suffix.lower().lstrip(".") or "bin")[:5]
    if not re.fullmatch(r"[a-z0-9]{1,5}", ext):
        ext = "bin"
    fid = f"{uuid.uuid4().hex[:12]}.{ext}"
    path = work_dir() / "in" / fid
    if shutil.disk_usage(path.parent).free < 3 * 1024 ** 3:
        raise HTTPException(507, "Your drive is almost full. Free some space first.")
    size = 0
    with open(path, "wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD:
                f.close()
                path.unlink(missing_ok=True)
                raise HTTPException(413, "That file is too big (over 4 GB).")
            f.write(chunk)
    try:
        info = await asyncio.to_thread(media.probe, path)
    except media.MediaError as e:
        path.unlink(missing_ok=True)
        raise HTTPException(400, str(e)) from None
    return {"id": fid, "name": Path(name).name[:120], **info}


@router.get("/api/av/items")
def items() -> list[dict[str, Any]]:
    return list(reversed(_items()))


@router.get("/api/av/files/{name}")
def get_file(name: str, download: bool = False) -> FileResponse:
    p = _out(Path(name).name)
    if not p.exists():
        raise HTTPException(404, "That file is gone.")
    return FileResponse(p, filename=p.name if download else None)


@router.delete("/api/av/items/{iid}")
def delete_item(iid: str) -> dict[str, bool]:
    keep = []
    for it in _items():
        if it["id"] == iid:
            for f in it["files"]:
                _out(f).unlink(missing_ok=True)
        else:
            keep.append(it)
    db.set_setting("av_items", keep)
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- jobs

_jobs: dict[str, dict[str, Any]] = {}


def _job(label: str) -> dict[str, Any]:
    if sum(1 for j in _jobs.values() if j["state"] == "running") >= 1:
        raise HTTPException(409, "The studio is busy with another job. Wait for it to finish (or stop it).")
    j = {"id": uuid.uuid4().hex[:12], "label": label, "state": "running", "status": "Starting…", "progress": 0.0,
         "at": time.time(), "result": None, "error": ""}
    _jobs[j["id"]] = j
    # v0.97.1: keep the 40 newest finished jobs, so the list doesn't grow for as long as Burrow stays open
    done = sorted((x for x in _jobs.values() if x["state"] != "running"), key=lambda x: x["at"])
    for old in done[:max(0, len(done) - 40)]:
        _jobs.pop(old["id"], None)
    return j


def _cancelled(j: dict[str, Any]) -> bool:
    return bool(j.get("cancel"))


class Cancelled(Exception):
    pass


def _check(j: dict[str, Any]) -> None:
    if _cancelled(j):
        raise Cancelled()


_loop: dict[str, Any] = {}


def _run(j: dict[str, Any], fn: Any, *args: Any) -> None:
    _loop["main"] = asyncio.get_running_loop()

    async def go() -> None:
        try:
            j["result"] = await asyncio.to_thread(fn, j, *args)
            j.update(state="done", status="Done", progress=1.0)
        except Cancelled:
            j.update(state="cancelled", status="Stopped")
        except HTTPException as e:
            j.update(state="error", status="Failed", error=str(e.detail))
        except media.MediaError as e:
            j.update(state="error", status="Failed", error=str(e))
        except Exception as e:  # noqa: BLE001
            j.update(state="error", status="Failed", error=f"{e.__class__.__name__}: {e}"[:300])
    config.background(go())


@router.get("/api/av/jobs/{jid}")
def job(jid: str) -> dict[str, Any]:
    j = _jobs.get(jid)
    if not j:
        raise HTTPException(404, "No such job.")
    return {k: v for k, v in j.items() if k != "cancel"}


@router.post("/api/av/jobs/{jid}/cancel")
def cancel(jid: str) -> dict[str, bool]:
    if jid in _jobs:
        _jobs[jid]["cancel"] = True
    return {"ok": True}


def _sync(coro: Any) -> Any:
    """Run one of Burrow's async helpers (the chat model) from a studio worker thread."""
    return asyncio.run_coroutine_threadsafe(coro, _loop["main"]).result()


# ---------------------------------------------------------------------------------------------- video studio

class Clip(BaseModel):
    src: str
    start: float = Field(0, ge=0)
    end: float = Field(0, ge=0)  # 0 = to the end
    speed: float = Field(1, ge=0.25, le=4)
    mute: bool = False


class EditIn(BaseModel):
    clips: list[Clip] = Field(..., min_length=1, max_length=40)
    shape: str = Field("", pattern=r"^(|9:16|1:1|16:9|4:5)$")
    title: str = Field("", max_length=120)
    music: str = ""  # an uploaded file id or "track:<id>"
    music_volume: float = Field(0.35, ge=0, le=1)
    fps: float = Field(0, ge=0, le=60)
    max_side: int = Field(1920, ge=320, le=3840)
    name: str = Field("My video", max_length=80)


def _fit(im: Any, w: int, h: int) -> Any:
    from PIL import ImageOps
    return ImageOps.fit(im.convert("RGB"), (w, h))


def _title(im: Any, text: str, alpha: float) -> Any:
    from PIL import Image, ImageDraw, ImageFont
    over = Image.new("RGBA", im.size, (0, 0, 0, int(110 * alpha)))
    d = ImageDraw.Draw(over)
    size = max(18, im.width // 14)
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:
        font = ImageFont.load_default()
    lines = textwrap.wrap(text, max(10, int(im.width / (size * 0.55))))
    y = im.height / 2 - len(lines) * size * 0.6
    for ln in lines:
        w = d.textlength(ln, font=font)
        d.text(((im.width - w) / 2, y), ln, font=font, fill=(255, 255, 255, int(255 * alpha)), stroke_width=max(1, size // 18),
               stroke_fill=(0, 0, 0, int(200 * alpha)))
        y += size * 1.2
    base = im.convert("RGBA")
    base.alpha_composite(over)
    return base.convert("RGB")


def _music(ref: str) -> np.ndarray:
    if ref.startswith("track:"):
        from . import music
        t = music.get_track(ref[6:])
        if not t or not (music.AUDIO_DIR / t["file"]).exists():
            raise HTTPException(404, "That music track is gone.")
        return media.read_audio(music.AUDIO_DIR / t["file"], SR)
    return media.read_audio(source(ref), SR)


def edit(j: dict[str, Any], body: EditIn) -> dict[str, Any]:
    infos = [media.probe(source(c.src)) for c in body.clips]
    first = next((i for i in infos if i.get("video")), None)
    if not first:
        raise HTTPException(400, "Add at least one video clip.")
    fps = body.fps or min(30.0, max(12.0, float(first.get("fps") or 24)))
    W, H = first["width"], first["height"]
    if body.shape:
        a, b = (int(x) for x in body.shape.split(":"))
        H = int(W * b / a) if W / H < a / b else H
        W = int(H * a / b)
    scale = min(1.0, body.max_side / max(W, H))
    W, H = int(W * scale) // 2 * 2, int(H * scale) // 2 * 2
    total = sum(((c.end or inf["seconds"]) - c.start) / c.speed for c, inf in zip(body.clips, infos, strict=True))
    audio_parts: list[np.ndarray] = []
    done = [0]

    def pics() -> Any:
        for c, inf in zip(body.clips, infos, strict=True):
            end = c.end or inf["seconds"]
            src = source(c.src)
            n_before = done[0]
            if inf.get("video"):
                for im in media.frames(src, fps=fps / c.speed, start=c.start, end=end):
                    _check(j)
                    frame = _fit(im, W, H)
                    t = done[0] / fps
                    if body.title and t < 3.0:
                        frame = _title(frame, body.title, 1.0 if t < 2.2 else max(0.0, (3.0 - t) / 0.8))
                    done[0] += 1
                    if done[0] % 10 == 0:
                        j.update(progress=min(0.95, done[0] / fps / max(total, 0.1)), status=f"Putting it together… {int(done[0] / fps)} s")
                    yield frame
            seconds = (done[0] - n_before) / fps
            if inf.get("audio") and not c.mute:
                a = media.read_audio(src, SR, start=c.start, end=end)
                if c.speed != 1:
                    a = np.stack([media.stretch(ch, c.speed) for ch in a])
            else:
                a = np.zeros((2, 0), np.float32)
            want = int(seconds * SR)
            a = a[:, :want] if a.shape[1] >= want else np.pad(a, ((0, 0), (0, want - a.shape[1])))
            audio_parts.append(a)

    out = _out(f"{uuid.uuid4().hex[:12]}.mp4")
    tmp = out.with_suffix(".silent.mp4")
    media.write_video(tmp, pics(), fps, None, SR, crf=20)
    sound = np.concatenate(audio_parts, axis=1) if audio_parts else np.zeros((2, 0), np.float32)
    if body.music:
        m = _music(body.music)
        n = sound.shape[1]
        if m.shape[1]:
            m = np.tile(m, (1, int(np.ceil(n / m.shape[1])) or 1))[:, :n]
            fade = min(n, SR * 2)
            m[:, n - fade:] *= np.linspace(1, 0, fade)
            sound = sound + m * body.music_volume
    j["status"] = "Adding the sound…"
    media.write_video(out, media.frames(tmp), fps, np.clip(sound, -1, 1), SR, crf=18)
    tmp.unlink(missing_ok=True)
    return _remember("video", body.name or "My video", [out], {"seconds": round(sound.shape[1] / SR, 1)})


@router.post("/api/av/edit")
async def api_edit(body: EditIn) -> dict[str, Any]:
    j = _job("Video studio")
    _run(j, edit, body)
    return j


# ---------------------------------------------------------------------------------------------- background remover

class BgIn(BaseModel):
    src: str
    background: str = Field("transparent", max_length=40)  # transparent | green | blur | #rrggbb | image:<gallery id>
    max_side: int = Field(1280, ge=256, le=1920)


def remove_bg(j: dict[str, Any], body: BgIn) -> dict[str, Any]:
    from PIL import Image, ImageFilter

    from . import cutout
    if not cutout.fetch():
        raise HTTPException(503, "Burrow couldn't get the cut-out tool (about 200 MB, once). Check the internet.")
    src = source(body.src)
    info = media.probe(src)
    fps = min(30.0, float(info.get("fps") or 24))
    total = max(1, int(info["seconds"] * fps))
    back_pic = None
    if body.background.startswith("image:"):
        im = db.get_image(body.background[6:])
        if not im:
            raise HTTPException(404, "That background picture is gone.")
        back_pic = Image.open(config.GALLERY_DIR / im["file"]).convert("RGB")
    alpha = body.background == "transparent"
    n = [0]
    prev_mask: list[Any] = [None]

    def pics() -> Any:
        for im in media.frames(src, fps=fps, max_side=body.max_side):
            _check(j)
            m = cutout.mask(im)
            if prev_mask[0] is not None and prev_mask[0].size == m.size:  # steadier edges from frame to frame
                m = Image.blend(prev_mask[0], m, 0.7)
            prev_mask[0] = m
            rgba = im.convert("RGBA")
            rgba.putalpha(m)
            if alpha:
                out = rgba
            else:
                if body.background == "green":
                    back = Image.new("RGB", im.size, (0, 177, 64))
                elif body.background == "blur":
                    back = im.filter(ImageFilter.GaussianBlur(max(im.size) / 50))
                elif back_pic is not None:
                    from PIL import ImageOps
                    back = ImageOps.fit(back_pic, im.size)
                else:
                    c = body.background.lstrip("#")
                    back = Image.new("RGB", im.size, tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if re.fullmatch(r"[0-9a-fA-F]{6}", c) else (255, 255, 255))
                back = back.convert("RGBA")
                back.alpha_composite(rgba)
                out = back.convert("RGB")
            n[0] += 1
            j.update(progress=min(0.97, n[0] / total), status=f"Cutting out… frame {n[0]} of about {total}")
            yield out

    out = _out(f"{uuid.uuid4().hex[:12]}.{'webm' if alpha else 'mp4'}")
    sound = media.read_audio(src, SR) if info.get("audio") else None
    media.write_video(out, pics(), fps, sound, SR, alpha=alpha)
    return _remember("video", "Background removed", [out], {"see_through": alpha})


@router.post("/api/av/background")
async def api_bg(body: BgIn) -> dict[str, Any]:
    j = _job("Background remover")
    _run(j, remove_bg, body)
    return j


# ---------------------------------------------------------------------------------------------- subtitles and dubbing

def _segments(j: dict[str, Any], src: Path) -> tuple[list[dict[str, Any]], str]:
    from . import voice
    if not voice.installed("stt"):
        j["status"] = "Getting the speech reader (once, about 500 MB)…"
        _sync(voice._install("stt"))
        if not voice.installed("stt"):
            raise HTTPException(503, "Couldn't get the speech reader. Check the internet, then Settings → Voice → Install.")
    j["status"] = "Listening…"
    wav = work_dir() / "in" / f"tmp-{uuid.uuid4().hex[:8]}.wav"
    media.write_wav(wav, media.read_audio(src, 16000, mono=True), 16000)
    try:
        model = voice._whisper()
        segs = []
        with voice._run_lock:
            it, info = model.transcribe(str(wav), vad_filter=True, beam_size=1)
            total = float(getattr(info, "duration", 0) or 0)
            for s in it:
                _check(j)
                segs.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
                if total:
                    j.update(progress=min(0.6, 0.6 * s.end / total), status=f"Listening… {int(100 * s.end / total)}%")
        return segs, getattr(info, "language", "")
    finally:
        wav.unlink(missing_ok=True)


def _stamp(t: float, sep: str = ",") -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def to_srt(segs: list[dict[str, Any]]) -> str:
    return "\n".join(f"{i}\n{_stamp(s['start'])} --> {_stamp(s['end'])}\n{s['text']}\n" for i, s in enumerate(segs, 1))


def to_vtt(segs: list[dict[str, Any]]) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{_stamp(s['start'], '.')} --> {_stamp(s['end'], '.')}\n{s['text']}\n" for s in segs)


def translate(segs: list[dict[str, Any]], language: str, j: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    from .everyday import ask
    out = []
    for i in range(0, len(segs), 25):
        part = segs[i:i + 25]
        if j:
            _check(j)
            j["status"] = f"Translating… {i + len(part)} of {len(segs)} lines"
        numbered = "\n".join(f"{k + 1}. {s['text']}" for k, s in enumerate(part))
        reply = _sync(ask(f"You translate subtitles into {language}. Keep the meaning and tone, keep each line short "
                          "enough to say in the same time. Reply with the same numbered lines and nothing else.",
                          numbered, None, 3000, 0.2))
        got = {int(m.group(1)): m.group(2).strip() for m in re.finditer(r"^\s*(\d+)[.)]\s*(.+)$", reply, re.M)}
        out += [{**s, "text": got.get(k + 1, s["text"])} for k, s in enumerate(part)]
    return out


def _burn(im: Any, text: str) -> Any:
    from PIL import ImageDraw, ImageFont
    if not text:
        return im
    d = ImageDraw.Draw(im)
    size = max(16, im.height // 18)
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:
        font = ImageFont.load_default()
    lines = textwrap.wrap(text, max(12, int(im.width / (size * 0.55))))[:3]
    y = im.height - size * 1.3 * len(lines) - size * 0.8
    for ln in lines:
        w = d.textlength(ln, font=font)
        d.text(((im.width - w) / 2, y), ln, font=font, fill=(255, 255, 255), stroke_width=max(2, size // 12), stroke_fill=(0, 0, 0))
        y += size * 1.3
    return im


class SubsIn(BaseModel):
    src: str
    translate_to: str = Field("", max_length=40)
    burn: bool = False


def subtitles(j: dict[str, Any], body: SubsIn) -> dict[str, Any]:
    src = source(body.src)
    segs, lang = _segments(j, src)
    if not segs:
        raise HTTPException(400, "Burrow couldn't hear any speech in that file.")
    if body.translate_to.strip():
        segs = translate(segs, body.translate_to.strip(), j)
    base = uuid.uuid4().hex[:12]
    srt, vtt = _out(f"{base}.srt"), _out(f"{base}.vtt")
    srt.write_text(to_srt(segs), "utf-8")
    vtt.write_text(to_vtt(segs), "utf-8")
    files = [srt, vtt]
    info = media.probe(src)
    if body.burn and info.get("video"):
        fps = min(30.0, float(info.get("fps") or 24))
        total = max(1, int(info["seconds"] * fps))

        def pics() -> Any:
            for n, im in enumerate(media.frames(src, fps=fps)):
                _check(j)
                t = n / fps
                line = next((s["text"] for s in segs if s["start"] <= t <= s["end"]), "")
                if n % 15 == 0:
                    j.update(progress=0.6 + 0.4 * min(1, n / total), status="Writing the words onto the video…")
                yield _burn(im.convert("RGB"), line)
        out = _out(f"{base}.mp4")
        media.write_video(out, pics(), fps, media.read_audio(src, SR) if info.get("audio") else None, SR)
        files.insert(0, out)
    return _remember("subtitles", f"Subtitles ({body.translate_to or lang or 'original'})", files,
                     {"lines": len(segs), "preview": "\n".join(s["text"] for s in segs[:6])})


@router.post("/api/av/subtitles")
async def api_subs(body: SubsIn) -> dict[str, Any]:
    j = _job("Subtitles")
    _run(j, subtitles, body)
    return j


class DubIn(BaseModel):
    src: str
    language: str = Field(..., min_length=2, max_length=40)
    voice: str = Field("", max_length=40)
    keep_original: float = Field(0.15, ge=0, le=1)


def dub(j: dict[str, Any], body: DubIn) -> dict[str, Any]:
    from . import voice
    lang = body.language.strip().lower()
    if lang not in KOKORO_LANG:
        raise HTTPException(400, "The reading voice speaks: " + ", ".join(k.title() for k in KOKORO_LANG) + ".")
    src = source(body.src)
    segs, _ = _segments(j, src)
    if not segs:
        raise HTTPException(400, "Burrow couldn't hear any speech in that file.")
    segs = translate(segs, body.language, j)
    if not voice.installed("tts"):
        j["status"] = "Getting the reading voice (once)…"
        _sync(voice._install("tts"))
    tts = voice._kokoro()
    info = media.probe(src)
    orig = media.read_audio(src, SR) if info.get("audio") else np.zeros((2, int(info["seconds"] * SR)), np.float32)
    track = np.zeros(orig.shape[1] + SR * 5, np.float32)
    for k, s in enumerate(segs):
        _check(j)
        j.update(progress=0.7 + 0.25 * k / len(segs), status=f"Speaking line {k + 1} of {len(segs)}…")
        samples, rate = tts.create(s["text"], voice=body.voice or KOKORO_LANG[lang], speed=1.0, lang=KOKORO_CODE[lang])
        y = media.resample(np.asarray(samples, np.float32), rate, SR)
        room = max(0.3, (segs[k + 1]["start"] if k + 1 < len(segs) else s["end"] + 1.5) - s["start"])
        if len(y) / SR > room * 1.02:  # too long for its slot: speed it up (up to 1.6x) without changing the voice
            y = media.stretch(y, min(1.6, len(y) / SR / room))
        at = int(s["start"] * SR)
        track[at:at + len(y)] += y[: len(track) - at]
    track = track[: orig.shape[1]]
    mix = orig * body.keep_original + np.vstack([track, track])
    mix /= max(1.0, float(np.max(np.abs(mix))))
    base = uuid.uuid4().hex[:12]
    files: list[Path] = []
    if info.get("video"):
        out = _out(f"{base}.mp4")
        j["status"] = "Putting the new voice on the video…"
        media.write_video(out, media.frames(src), float(info.get("fps") or 24), mix, SR)
        files.append(out)
    wav = _out(f"{base}.wav")
    media.write_wav(wav, mix, SR)
    srt = _out(f"{base}.srt")
    srt.write_text(to_srt(segs), "utf-8")
    return _remember("dub", f"Dubbed into {body.language.title()}", [*files, wav, srt])


@router.post("/api/av/dub")
async def api_dub(body: DubIn) -> dict[str, Any]:
    j = _job("Dub")
    _run(j, dub, body)
    return j


# ---------------------------------------------------------------------------------------------- audio cleaner and voice changer

class CleanIn(BaseModel):
    src: str
    hiss: float = Field(0.7, ge=0, le=1)
    hum: str = Field("", pattern=r"^(|50|60)$")
    even: bool = True


def clean(j: dict[str, Any], body: CleanIn) -> dict[str, Any]:
    src = source(body.src)
    x = media.read_audio(src, SR)
    if not x.shape[1]:
        raise HTTPException(400, "That file has no sound.")
    out = []
    for i, ch in enumerate(x):
        _check(j)
        j.update(progress=i / len(x), status="Cleaning…")
        y = ch
        if body.hum:
            y = media.notch(y, SR, float(body.hum))
        if body.hiss:
            y = media.denoise(y, SR, body.hiss)
        out.append(y)
    y = np.stack(out)
    if body.even:
        y = media.loudness(y)
    return _save_audio(j, src, y, "Cleaned sound")


def _save_audio(j: dict[str, Any], src: Path, y: np.ndarray, label: str) -> dict[str, Any]:
    info = media.probe(src)
    base = uuid.uuid4().hex[:12]
    files = []
    if info.get("video"):
        out = _out(f"{base}.mp4")
        j["status"] = "Putting the sound back on the video…"
        media.write_video(out, media.frames(src), float(info.get("fps") or 24), y, SR)
        files.append(out)
    wav = _out(f"{base}.wav")
    media.write_wav(wav, y, SR)
    files.append(wav)
    return _remember("audio", label, files)


@router.post("/api/av/clean")
async def api_clean(body: CleanIn) -> dict[str, Any]:
    j = _job("Audio cleaner")
    _run(j, clean, body)
    return j


VOICES = {"deeper": "Deeper", "higher": "Higher", "giant": "Giant", "chipmunk": "Chipmunk", "robot": "Robot",
          "radio": "Old radio", "phone": "Phone call", "echo": "Echo", "cave": "Big cave", "whisper": "Ghostly"}


class VoiceIn(BaseModel):
    src: str
    effect: str
    amount: float = Field(1.0, ge=0.2, le=2)


def change_voice(j: dict[str, Any], body: VoiceIn) -> dict[str, Any]:
    if body.effect not in VOICES:
        raise HTTPException(400, "Unknown effect.")
    src = source(body.src)
    x = media.read_audio(src, SR)
    mono = x.mean(0)
    a, e = body.amount, body.effect
    j["status"] = "Changing the voice…"
    if e in ("deeper", "higher", "giant", "chipmunk"):
        st = {"deeper": -4, "higher": 4, "giant": -9, "chipmunk": 9}[e] * a
        y = media.pitch(mono, st)
    elif e == "robot":
        t = np.arange(len(mono)) / SR
        y = media.pitch(mono, -1) * np.sin(2 * np.pi * 50 * a * t)
        y = media.echo(y, SR, 0.03, 0.4, 3)
    elif e == "radio":
        y = np.tanh(media.band(mono, SR, 500, 3000) * 3) * 0.6
    elif e == "phone":
        y = media.band(mono, SR, 300, 3400)
    elif e == "echo":
        y = media.echo(mono, SR, 0.3 * a, 0.45)
    elif e == "cave":
        y = media.reverb(mono, SR, 2.5 * a, 0.45)
    else:
        y = media.reverb(media.pitch(mono, 2) * 0.7, SR, 3.0, 0.6)
    y = media.loudness(np.asarray(y, np.float32))
    return _save_audio(j, src, np.vstack([y, y]), f"Voice: {VOICES[e]}")


@router.post("/api/av/voice")
async def api_voice(body: VoiceIn) -> dict[str, Any]:
    j = _job("Voice changer")
    _run(j, change_voice, body)
    return j


# ---------------------------------------------------------------------------------------------- split any song

SPLIT_SCRIPT = r'''
import sys, numpy as np, torch
src, out, device = sys.argv[1], sys.argv[2], sys.argv[3]
from torchaudio.pipelines import HDEMUCS_HIGH_MUSDB_PLUS as B
model = B.get_model().to(device).eval()
x = torch.from_numpy(np.load(src)).to(device)  # (2, n) at 44100
ref = x.mean(0)
x = (x - ref.mean()) / (ref.std() + 1e-8)
seg, ov = 44100 * 10, 44100
n = x.shape[1]
outs = torch.zeros(4, 2, n, device=device)
weight = torch.zeros(n, device=device)
with torch.no_grad():
    s = 0
    while s < n:
        e = min(n, s + seg)
        chunk = x[:, s:e]
        pad = seg - chunk.shape[1]
        if pad:
            chunk = torch.nn.functional.pad(chunk, (0, pad))
        y = model(chunk[None])[0][:, :, :e - s]
        fade = torch.ones(e - s, device=device)
        k = min(ov, e - s)
        if s:
            fade[:k] = torch.linspace(0, 1, k, device=device)
        outs[:, :, s:e] += y * fade
        weight[s:e] += fade
        print("PROGRESS", e / n, flush=True)
        if e == n:
            break
        s = e - ov
outs = outs / weight.clamp(min=1e-6) * (ref.std() + 1e-8) + ref.mean()
np.save(out, outs.cpu().numpy().astype("float32"))
print("NAMES", ",".join(B.sources), flush=True)
'''


def split(j: dict[str, Any], body: SplitIn) -> dict[str, Any]:
    src = source(body.src)
    x = media.read_audio(src, SR)
    if not x.shape[1]:
        raise HTTPException(400, "That file has no sound.")
    if x.shape[1] > SR * 60 * 15:
        raise HTTPException(400, "That's over 15 minutes. Split songs one at a time.")
    py = config.COMFY_PYTHON
    if not Path(py).exists():
        raise HTTPException(409, "The song splitter uses the picture engine's tools. Set up pictures first (Models → Get image models).")
    tmp = work_dir() / "in" / f"split-{uuid.uuid4().hex[:8]}"
    np.save(f"{tmp}.npy", x)
    script = Path(f"{tmp}.py")
    script.write_text(SPLIT_SCRIPT, "utf-8")
    j["status"] = "Getting the song splitter ready (the first time downloads about 330 MB)…"
    from .host import no_window
    errlog = open(f"{tmp}.log", "w+", encoding="utf-8", errors="replace")  # a file, so a chatty download can't block it
    proc = subprocess.Popen([py, str(script), f"{tmp}.npy", f"{tmp}-out.npy", "cpu"], stdout=subprocess.PIPE,
                            stderr=errlog, text=True, **no_window())
    names: list[str] = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            if _cancelled(j):
                proc.kill()
                raise Cancelled()
            if line.startswith("PROGRESS"):
                p = float(line.split()[1])
                j.update(progress=0.9 * p, status=f"Splitting (on the processor)… {int(p * 100)}%")
            elif line.startswith("NAMES"):
                names = line.split(None, 1)[1].strip().split(",")
        proc.wait()
        if proc.returncode != 0:
            errlog.seek(0)
            err = errlog.read()[-400:]
            raise HTTPException(500, f"The song splitter stopped: {err.strip().splitlines()[-1] if err.strip() else 'unknown error'}")
        stems = np.load(f"{tmp}-out.npy")
    finally:
        errlog.close()
        for f in (f"{tmp}.npy", f"{tmp}-out.npy", f"{tmp}.py", f"{tmp}.log"):
            Path(f).unlink(missing_ok=True)
    names = names or ["drums", "bass", "other", "vocals"]
    base = uuid.uuid4().hex[:8]
    files = []
    for name, st in zip(names, stems, strict=False):
        p = _out(f"{base}-{name}.wav")
        media.write_wav(p, st, SR)
        files.append(p)
    karaoke = sum(st for name, st in zip(names, stems, strict=False) if name != "vocals")
    p = _out(f"{base}-karaoke.wav")
    media.write_wav(p, karaoke, SR)
    files.append(p)
    return _remember("stems", "Song split", files)


class SplitIn(BaseModel):
    src: str


@router.post("/api/av/split")
async def api_split(body: SplitIn) -> dict[str, Any]:
    j = _job("Split a song")
    _run(j, split, body)
    return j


# ---------------------------------------------------------------------------------------------- song to sheet music

BP_URL = "https://raw.githubusercontent.com/spotify/basic-pitch/main/basic_pitch/saved_models/icassp_2022/nmp.onnx"
BP_FILE = config.MODELS_DIR / "tools" / "basic-pitch" / "nmp.onnx"
BP_SR, BP_HOP, BP_WIN, BP_OLAP = 22050, 256, 43844, 30


def _bp_model() -> Any:
    import httpx
    import onnxruntime as ort
    if not BP_FILE.exists():
        BP_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = httpx.get(BP_URL, follow_redirects=True, timeout=60)
        if r.status_code != 200 or len(r.content) < 10000:
            raise HTTPException(503, "Couldn't get the note reader (a small file from GitHub). Check the internet.")
        BP_FILE.write_bytes(r.content)
    return ort.InferenceSession(str(BP_FILE), providers=["CPUExecutionProvider"])


def note_frames(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(note, onset) activations, each (frames, 88), for mono audio at 22050 Hz."""
    sess = _bp_model()
    olap = BP_OLAP * BP_HOP
    hop = BP_WIN - olap
    a = np.concatenate([np.zeros(olap // 2, np.float32), x.astype(np.float32)])
    wins = [a[i:i + BP_WIN] for i in range(0, len(a), hop)]
    wins = [np.pad(w, (0, BP_WIN - len(w))) for w in wins]
    inp = sess.get_inputs()[0].name
    outs: dict[str, list[np.ndarray]] = {}
    for w in wins:
        res = sess.run(None, {inp: w[None, :, None]})
        for k, r in enumerate(res):
            outs.setdefault(str(k), []).append(r[0][BP_OLAP // 2: -BP_OLAP // 2])
    joined = {k: np.concatenate(v) for k, v in outs.items()}
    n_frames = int(len(x) / BP_SR * (BP_SR / BP_HOP))
    eighty = [v[:n_frames] for v in joined.values() if v.shape[1] == 88]
    if len(eighty) < 2:
        raise HTTPException(500, "The note reader gave an unexpected answer.")
    eighty.sort(key=lambda v: float(v.mean()), reverse=True)  # held notes light up longer than their starts
    return eighty[0], eighty[1]


def to_notes(note: np.ndarray, onset: np.ndarray, on_th: float = 0.5, frame_th: float = 0.3, min_len: int = 11) -> list[tuple[float, float, int, float]]:
    """[(start s, end s, midi pitch, strength)]"""
    fps = BP_SR / BP_HOP
    out = []
    used = np.zeros_like(note, dtype=bool)
    peaks = (onset > on_th) & (onset >= np.roll(onset, 1, 0)) & (onset >= np.roll(onset, -1, 0))
    for t, p in sorted(zip(*np.nonzero(peaks), strict=True)):
        if used[t, p]:
            continue
        e = t
        while e + 1 < len(note) and note[e + 1, p] > frame_th:
            e += 1
        if e - t >= min_len:
            used[t:e + 1, p] = True
            out.append((t / fps, (e + 1) / fps, int(p) + 21, float(note[t:e + 1, p].mean())))
    return out


def midi_bytes(notes: list[tuple[float, float, int, float]], bpm: float = 120) -> bytes:
    tpq = 480
    ev = []
    for s, e, p, v in notes:
        ev.append((int(s * bpm / 60 * tpq), 0x90, p, max(30, min(127, int(v * 127)))))
        ev.append((int(e * bpm / 60 * tpq), 0x80, p, 0))
    ev.sort(key=lambda x: (x[0], x[1]))

    def var(n: int) -> bytes:
        b = [n & 0x7F]
        n >>= 7
        while n:
            b.insert(0, (n & 0x7F) | 0x80)
            n >>= 7
        return bytes(b)
    trk = bytearray(var(0) + b"\xff\x51\x03" + int(60_000_000 / bpm).to_bytes(3, "big"))
    last = 0
    for t, kind, p, v in ev:
        trk += var(t - last) + bytes([kind, p, v])
        last = t
    trk += var(0) + b"\xff\x2f\x00"
    return b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") + tpq.to_bytes(2, "big") + \
        b"MTrk" + len(trk).to_bytes(4, "big") + bytes(trk)


STEPS = ["C", "C", "D", "D", "E", "F", "F", "G", "G", "A", "A", "B"]
ALTER = [0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0]


def musicxml(notes: list[tuple[float, float, int, float]], bpm: float = 120, title: str = "Melody") -> str:
    """A simple one-line score of the main tune (the highest note at each moment), in sixteenth-note steps."""
    q = 60 / bpm / 4  # one sixteenth
    top: dict[int, tuple[int, int]] = {}
    for s, e, p, _v in notes:
        a, b = int(round(s / q)), max(int(round(s / q)) + 1, int(round(e / q)))
        if a not in top or top[a][0] < p:
            top[a] = (p, b)
    seq: list[tuple[int, int, int | None]] = []  # (start, length, pitch|None for rest)
    t = 0
    for a in sorted(top):
        p, b = top[a]
        if a < t:
            continue
        if a > t:
            seq.append((t, a - t, None))
        nxt = min([k for k in top if k > a] or [b])
        end = min(b, nxt)
        seq.append((a, end - a, p))
        t = end
    measures: list[list[str]] = [[]]
    room = 16
    types = {1: "16th", 2: "eighth", 3: "eighth", 4: "quarter", 6: "quarter", 8: "half", 12: "half", 16: "whole"}
    for _s, length, p in seq:
        while length > 0:
            take = min(length, room)
            for d in (16, 12, 8, 6, 4, 3, 2, 1):
                if d <= take:
                    take = d
                    break
            dot = "<dot/>" if take in (3, 6, 12) else ""
            if p is None:
                body = "<rest/>"
            else:
                body = (f"<pitch><step>{STEPS[p % 12]}</step>" + (f"<alter>{ALTER[p % 12]}</alter>" if ALTER[p % 12] else "")
                        + f"<octave>{p // 12 - 1}</octave></pitch>")
            measures[-1].append(f"<note>{body}<duration>{take}</duration><type>{types[take]}</type>{dot}</note>")
            length -= take
            room -= take
            if room == 0:
                measures.append([])
                room = 16
    if not measures[-1]:
        measures.pop()
    parts = []
    for i, m in enumerate(measures, 1):
        attrs = ("<attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4"
                 "</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
                 f"<direction placement=\"above\"><sound tempo=\"{int(bpm)}\"/></direction>") if i == 1 else ""
        parts.append(f"<measure number=\"{i}\">{attrs}{''.join(m)}</measure>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 '
            'Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n<score-partwise version="4.0">'
            f"<work><work-title>{title}</work-title></work><part-list><score-part id=\"P1\"><part-name>Melody</part-name>"
            f"</score-part></part-list><part id=\"P1\">{''.join(parts)}</part></score-partwise>")


def tempo(x: np.ndarray, sr: int) -> float:
    """A rough beats-per-minute guess from how the loudness pulses."""
    hop = 512
    env = np.array([np.sqrt(np.mean(x[i:i + hop] ** 2)) for i in range(0, len(x) - hop, hop)])
    if len(env) < 64:
        return 120.0
    d = np.maximum(np.diff(env), 0)
    d -= d.mean()
    ac = np.correlate(d, d, "full")[len(d) - 1:]
    fps = sr / hop
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 70)
    lag = lo + int(np.argmax(ac[lo:hi])) if hi > lo else int(fps / 2)
    return round(60 * fps / max(lag, 1))


class SheetIn(BaseModel):
    src: str
    title: str = Field("My tune", max_length=80)


def sheet(j: dict[str, Any], body: SheetIn) -> dict[str, Any]:
    src = source(body.src)
    x = media.read_audio(src, BP_SR, mono=True)[0]
    if not len(x):
        raise HTTPException(400, "That file has no sound.")
    j["status"] = "Listening for notes…"
    note, onset = note_frames(x)
    notes = to_notes(note, onset)
    if not notes:
        raise HTTPException(400, "Burrow couldn't hear clear notes. A tune played or sung on its own works best.")
    bpm = tempo(x, BP_SR)
    base = uuid.uuid4().hex[:10]
    mid, xml = _out(f"{base}.mid"), _out(f"{base}.musicxml")
    mid.write_bytes(midi_bytes(notes, bpm))
    xml.write_text(musicxml(notes, bpm, body.title), "utf-8")
    roll = [[round(s, 3), round(e, 3), p] for s, e, p, _ in notes[:4000]]
    (_out(f"{base}.json")).write_text(json.dumps({"bpm": bpm, "notes": roll}), "utf-8")
    return _remember("sheet", body.title or "My tune", [xml, mid, _out(f"{base}.json")], {"notes": len(notes), "bpm": bpm})


@router.post("/api/av/sheet")
async def api_sheet(body: SheetIn) -> dict[str, Any]:
    j = _job("Song to sheet music")
    _run(j, sheet, body)
    return j


# ---------------------------------------------------------------------------------------------- smoother and sharper

class SmoothIn(BaseModel):
    src: str
    smoother: bool = True
    sharper: bool = True


def smooth(j: dict[str, Any], body: SmoothIn) -> dict[str, Any]:
    import cv2
    from PIL import Image, ImageFilter
    src = source(body.src)
    info = media.probe(src)
    if not info.get("video"):
        raise HTTPException(400, "That file has no video.")
    fps = float(info.get("fps") or 16)
    big = body.sharper and max(info["width"], info["height"]) <= 1280
    total = max(1, int(info["seconds"] * fps))
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    def up(im: Any) -> Any:
        if not big:
            return im
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
        return im.filter(ImageFilter.UnsharpMask(radius=1.4, percent=90, threshold=2))

    def middle(a: Any, b: Any) -> Any:
        ga = cv2.cvtColor(np.asarray(a), cv2.COLOR_RGB2GRAY)
        gb = cv2.cvtColor(np.asarray(b), cv2.COLOR_RGB2GRAY)
        flow = dis.calc(ga, gb, None)
        h, w = ga.shape
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        # the middle frame at x came from x - flow/2 in the first frame and x + flow/2 in the second
        wa = cv2.remap(np.asarray(a), gx - flow[..., 0] * 0.5, gy - flow[..., 1] * 0.5, cv2.INTER_LINEAR)
        wb = cv2.remap(np.asarray(b), gx + flow[..., 0] * 0.5, gy + flow[..., 1] * 0.5, cv2.INTER_LINEAR)
        return Image.fromarray(((wa.astype(np.float32) + wb.astype(np.float32)) / 2).astype("uint8"))

    def pics() -> Any:
        prev = None
        for n, im in enumerate(media.frames(src)):
            _check(j)
            im = im.convert("RGB")
            if body.smoother and prev is not None:
                yield up(middle(prev, im))
            yield up(im)
            prev = im
            j.update(progress=min(0.97, n / total), status=f"Frame {n + 1} of about {total}…")

    out = _out(f"{uuid.uuid4().hex[:12]}.mp4")
    media.write_video(out, pics(), fps * (2 if body.smoother else 1),
                      media.read_audio(src, SR) if info.get("audio") else None, SR, crf=17)
    return _remember("video", "Smoother and sharper", [out])


@router.post("/api/av/smooth")
async def api_smooth(body: SmoothIn) -> dict[str, Any]:
    j = _job("Smoother and sharper")
    _run(j, smooth, body)
    return j


# ---------------------------------------------------------------------------------------------- GIFs and memes

class GifIn(BaseModel):
    src: str
    start: float = Field(0, ge=0)
    end: float = Field(0, ge=0)
    fps: float = Field(12, ge=4, le=30)
    width: int = Field(480, ge=120, le=1080)
    text: str = Field("", max_length=120)


def _meme_text(im: Any, top: str, bottom: str) -> Any:
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(im)
    for text, at_top in ((top, True), (bottom, False)):
        if not text.strip():
            continue
        text = text.upper()
        size = max(18, im.width // 10)
        while size > 14:
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:
                font = ImageFont.load_default()
            lines = textwrap.wrap(text, max(6, int(im.width / (size * 0.6))))
            if len(lines) <= 3:
                break
            size -= 4
        y = size * 0.3 if at_top else im.height - size * 1.15 * len(lines) - size * 0.3
        for ln in lines:
            w = d.textlength(ln, font=font)
            d.text(((im.width - w) / 2, y), ln, font=font, fill=(255, 255, 255), stroke_width=max(2, size // 10), stroke_fill=(0, 0, 0))
            y += size * 1.15
    return im


def gif(j: dict[str, Any], body: GifIn) -> dict[str, Any]:
    from PIL import Image
    src = source(body.src)
    info = media.probe(src)
    end = body.end or min(info["seconds"], body.start + 8)
    if end - body.start > 20:
        raise HTTPException(400, "Keep GIFs under 20 seconds (they get very big).")
    pics = []
    for im in media.frames(src, fps=body.fps, start=body.start, end=end):
        _check(j)
        im = im.convert("RGB")
        im = im.resize((body.width, int(im.height * body.width / im.width)), Image.LANCZOS)
        pics.append(_meme_text(im, "", body.text) if body.text else im)
        j["status"] = f"{len(pics)} frames…"
    out = _out(f"{uuid.uuid4().hex[:12]}.gif")
    media.write_gif(out, pics, body.fps)
    return _remember("gif", body.text or "GIF", [out])


@router.post("/api/av/gif")
async def api_gif(body: GifIn) -> dict[str, Any]:
    j = _job("GIF maker")
    _run(j, gif, body)
    return j


class MemeIn(BaseModel):
    image_id: str
    top: str = Field("", max_length=160)
    bottom: str = Field("", max_length=160)


@router.post("/api/av/meme")
def api_meme(body: MemeIn) -> dict[str, Any]:
    from PIL import Image
    im = db.get_image(body.image_id)
    if not im:
        raise HTTPException(404, "Picture not found.")
    pic = Image.open(config.GALLERY_DIR / im["file"]).convert("RGB")
    if max(pic.size) > 1600:
        pic.thumbnail((1600, 1600))
    from .studio import _save
    return _save(_meme_text(pic, body.top, body.bottom), f"Meme: {body.top} {body.bottom}".strip(), {"meme": True}, "jpg")


# ---------------------------------------------------------------------------------------------- clips with sound

def clip_sound_on() -> bool:
    return db.get_setting("clip_sound", True) is not False


@router.get("/api/av/settings")
def get_settings() -> dict[str, Any]:
    return {"clip_sound": clip_sound_on(), "voices": VOICES, "dub_languages": [k.title() for k in KOKORO_LANG]}


@router.put("/api/av/settings")
def put_settings(body: dict[str, Any]) -> dict[str, Any]:
    if "clip_sound" in body:
        db.set_setting("clip_sound", bool(body["clip_sound"]))
    return get_settings()


def add_sound(video: Path, audio: Path, out: Path) -> None:
    """Put a sound file under a silent clip (the sound is trimmed or faded to fit)."""
    info = media.probe(video)
    a = media.read_audio(audio, SR)
    n = int(info["seconds"] * SR)
    a = a[:, :n] if a.shape[1] >= n else np.pad(a, ((0, 0), (0, n - a.shape[1])))
    fade = min(n, SR // 2)
    if fade:
        a[:, n - fade:] *= np.linspace(1, 0, fade)
    media.write_video(out, media.frames(video), float(info.get("fps") or 16), a, SR, crf=17)


_sound_jobs: dict[str, dict[str, Any]] = {}


def queue_clip_sound(v: dict[str, Any], forced: bool = False) -> dict[str, Any] | None:
    """Make a matching sound effect for a finished clip and put it under the clip (when "Clips with sound" is on).
    The sound model only loads after the video model is done, through the usual one-at-a-time swap and fit checks."""
    if not (forced or clip_sound_on()) or not v:
        return None
    from . import music, video
    path = video.VIDEO_DIR / v["file"]
    if not path.exists():
        return None
    prompt = (v.get("params") or {}).get("user_prompt") or v.get("prompt") or ""
    try:
        seconds = max(3.0, min(30.0, media.probe(path)["seconds"]))
        mj = music.start("sfx", {"prompt": f"Sound effects and ambience for: {prompt[:300]}", "seconds": seconds,
                                 "title": f"Sound for clip {v['id']}"})
    except Exception:  # noqa: BLE001 - no sound kit installed yet: the clip stays silent, nothing breaks
        return None
    st = {"video": v["id"], "music_job": mj["id"], "state": "running"}
    _sound_jobs[v["id"]] = st
    while len(_sound_jobs) > 60:  # v0.97.1 the oldest first (dicts keep their order)
        _sound_jobs.pop(next(iter(_sound_jobs)))

    async def watch() -> None:
        for _ in range(1800):
            await asyncio.sleep(2)
            mjob = music.manager.get(mj["id"])
            if not mjob or mjob.get("state") in ("error", "cancelled"):
                st["state"] = "failed"
                return
            if mjob.get("state") == "done" and mjob.get("result"):
                t = mjob["result"]
                tmp = path.with_name(path.stem + ".sound.mp4")
                try:
                    await asyncio.to_thread(add_sound, path, music.AUDIO_DIR / t["file"], tmp)
                    tmp.replace(path)
                    st["state"] = "done"
                except Exception:  # noqa: BLE001
                    tmp.unlink(missing_ok=True)
                    st["state"] = "failed"
                return
        st["state"] = "failed"
    try:
        asyncio.get_running_loop().create_task(watch())
    except RuntimeError:
        return None
    return st


@router.post("/api/av/clip-sound/{vid}")
async def api_clip_sound(vid: str) -> dict[str, Any]:
    from . import video
    v = video.get_video(vid)
    if not v:
        raise HTTPException(404, "Clip not found.")
    st = queue_clip_sound(v, forced=True)
    if not st:
        raise HTTPException(409, "Burrow couldn't start the sound. Get the sound effects model first (Music page).")
    return st


@router.get("/api/av/clip-sound/{vid}")
def api_clip_sound_state(vid: str) -> dict[str, Any]:
    return _sound_jobs.get(vid) or {"state": "none"}


# ---------------------------------------------------------------------------------------------- motion from a video

class MotionIn(BaseModel):
    src: str
    image_id: str
    start: float = Field(0, ge=0)
    prompt: str = Field("", max_length=1000)
    quality: str = Field("fast", pattern=r"^(fast|hd)$")


def control_video(j: dict[str, Any], body: MotionIn) -> str:
    """The movement in a phone video as a stick-figure video (16 frames a second, 5 seconds), shaped like the
    picture, ready for the Copy motion model. Pose finding runs on the processor."""
    import io

    from PIL import Image

    from PIL import ImageOps

    from . import pose, video
    im = db.get_image(body.image_id)
    if not im:
        raise HTTPException(404, "That picture isn't in the gallery any more.")
    pw, ph = im.get("width") or 0, im.get("height") or 0
    if not (pw and ph):
        with Image.open(config.GALLERY_DIR / im["file"]) as p:
            pw, ph = p.size
    w, h = video.clip_size(pw, ph, body.quality)
    src = source(body.src)
    pics = []
    for n, frame in enumerate(media.frames(src, fps=16, start=body.start, end=body.start + 81 / 16 + 0.1)):
        _check(j)
        if n >= 81:
            break
        frame = ImageOps.fit(frame.convert("RGB"), (w, h))
        b = io.BytesIO()
        frame.save(b, "JPEG", quality=90)
        people, _scores, _size = pose.detect(b.getvalue(), max_people=2)
        pics.append(Image.open(io.BytesIO(pose.draw(people, w, h))).convert("RGB"))
        j.update(progress=0.8 * n / 81, status=f"Finding the movement… frame {n + 1} of 81")
    if len(pics) < 17:
        raise HTTPException(400, "That video is too short. Use one with at least a second of movement.")
    while len(pics) < 81:  # short videos: hold the last pose
        pics.append(pics[-1])
    name = f"burrow_ctrl_{uuid.uuid4().hex[:16]}.mp4"
    (config.COMFY_WORK_DIR / "input").mkdir(parents=True, exist_ok=True)
    media.write_video(config.COMFY_WORK_DIR / "input" / name, pics, 16, None, SR, crf=18)
    return name


def motion(j: dict[str, Any], body: MotionIn) -> dict[str, Any]:
    name = control_video(j, body)
    j["status"] = "Movement found. Starting the clip (it waits its turn on the graphics card)…"
    try:
        vj = _sync(_start_video({"engine": "wan22_motion", "quality": body.quality, "image_id": body.image_id,
                                 "control_video": name, "prompt": body.prompt, "seconds": 5}))
    except Exception:
        (config.COMFY_WORK_DIR / "input" / name).unlink(missing_ok=True)
        raise
    return {"video_job": vj["id"], "label": "Motion from a video"}


async def _start_video(p: dict[str, Any]) -> dict[str, Any]:
    from . import video
    try:
        return video.manager.start(p)
    except video.VideoError as e:
        raise HTTPException(409, str(e)) from None


@router.post("/api/av/motion")
async def api_motion(body: MotionIn) -> dict[str, Any]:
    j = _job("Motion from a video")
    _run(j, motion, body)
    return j
