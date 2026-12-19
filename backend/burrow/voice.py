"""Read aloud (Kokoro) and talk to type (Whisper). Both run on the CPU, so they never touch the graphics card and
can't push the chat or image model out of VRAM.

The voice files are downloaded once on request (about 350 MB for read aloud, about 490 MB for talk to type) into
models/voice/. Nothing you say or hear leaves the PC.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import threading
import time
import wave
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db, hf, warm

router = APIRouter()

VOICE_DIR = config.MODELS_DIR / "voice"
TTS_DIR = VOICE_DIR / "kokoro"
STT_DIR = VOICE_DIR / "whisper-small"
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
TTS_FILES = {"kokoro-v1.0.onnx": 325_532_387, "voices-v1.0.bin": 28_214_398}
STT_REPO = "Systran/faster-whisper-small"
TTS_RAM_MB, STT_RAM_MB = 900, 1100
MAX_AUDIO = 25 * 1024 * 1024
DEFAULT_VOICE = "af_heart"

ACCENTS = {"a": "American", "b": "British"}
NICE = {"af_heart": "Heart (warm)", "af_bella": "Bella (bright)", "af_nicole": "Nicole (soft, whispery)",
        "af_sky": "Sky (light)", "af_sarah": "Sarah", "af_nova": "Nova", "af_river": "River", "af_alloy": "Alloy",
        "af_aoede": "Aoede", "af_jessica": "Jessica", "af_kore": "Kore", "am_adam": "Adam (deep)",
        "am_michael": "Michael (calm)", "am_fenrir": "Fenrir (rough)", "am_puck": "Puck (playful)",
        "am_onyx": "Onyx (low)", "am_echo": "Echo", "am_eric": "Eric", "am_liam": "Liam", "am_santa": "Santa (jolly)",
        "bf_emma": "Emma", "bf_isabella": "Isabella", "bf_alice": "Alice", "bf_lily": "Lily",
        "bm_george": "George (storyteller)", "bm_lewis": "Lewis", "bm_daniel": "Daniel", "bm_fable": "Fable"}

_state: dict[str, dict[str, Any]] = {"tts": {"state": "idle", "done": 0, "total": 0, "error": ""},
                                     "stt": {"state": "idle", "done": 0, "total": 0, "error": ""}}
_engines: dict[str, Any] = {}
_load_lock = threading.Lock()
_run_lock = threading.Lock()  # one voice job at a time keeps the CPU free for everything else


# ---------------- install ----------------

def installed(part: str) -> bool:
    if part == "tts":
        return all((TTS_DIR / f).exists() for f in TTS_FILES)
    return (STT_DIR / "model.bin").exists() and (STT_DIR / "config.json").exists()


async def _fetch(c: httpx.AsyncClient, url: str, dest: Path, st: dict[str, Any]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    async with c.stream("GET", url, headers=headers) as r:
        if r.status_code == 416:  # already complete
            part.rename(dest)
            return
        if r.status_code not in (200, 206):
            raise RuntimeError(f"The download server said {r.status_code}.")
        if r.status_code == 200:
            have = 0
        st["done"] += have
        with open(part, "ab" if have else "wb") as f:
            async for chunk in r.aiter_bytes(1024 * 1024):
                f.write(chunk)
                st["done"] += len(chunk)
    part.rename(dest)


async def _install(part: str) -> None:
    st = _state[part]
    st.update(state="downloading", done=0, error="")
    try:
        if part == "tts":
            st["total"] = sum(TTS_FILES.values())
            async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(60, connect=20)) as c:
                for name in TTS_FILES:
                    if not (TTS_DIR / name).exists():
                        await _fetch(c, KOKORO_URL + name, TTS_DIR / name, st)
                    else:
                        st["done"] += TTS_FILES[name]
        else:
            tree = await hf.repo_tree(STT_REPO)
            files = [(f["path"], int(f.get("size") or 0)) for f in tree
                     if f.get("type") == "file" and not f["path"].startswith(".") and f["path"].lower() != "readme.md"]
            st["total"] = sum(s for _, s in files)
            async with hf.client(auth=False, timeout=httpx.Timeout(60, connect=20)) as c:  # public files: no token
                for name, size in files:
                    dest = STT_DIR / name
                    if dest.exists():
                        st["done"] += size
                        continue
                    await _fetch(c, f"/{STT_REPO}/resolve/main/{name}", dest, st)
        st["state"] = "done"
    except Exception as e:  # noqa: BLE001
        st.update(state="error", error=f"The download stopped ({e}). Press Install again: it carries on where it stopped.")


# ---------------- engines ----------------

def _ram_check(need_mb: int) -> None:
    if not warm.ram_ok(need_mb):
        raise HTTPException(409, "Not enough free RAM for the voice right now. Press \"Free memory now\" in the sidebar "
                                 "or close other apps, then try again.")


def _kokoro() -> Any:
    with _load_lock:
        if "tts" not in _engines:
            if not installed("tts"):
                raise HTTPException(409, "Read aloud isn't installed yet. Settings → Voice → Install.")
            _ram_check(TTS_RAM_MB)
            from kokoro_onnx import Kokoro  # heavy import: only when first used
            _engines["tts"] = Kokoro(str(TTS_DIR / "kokoro-v1.0.onnx"), str(TTS_DIR / "voices-v1.0.bin"))
        return _engines["tts"]


def _whisper() -> Any:
    with _load_lock:
        if "stt" not in _engines:
            if not installed("stt"):
                raise HTTPException(409, "Talk to type isn't installed yet. Settings → Voice → Install.")
            _ram_check(STT_RAM_MB)
            from faster_whisper import WhisperModel  # heavy import: only when first used
            _engines["stt"] = WhisperModel(str(STT_DIR), device="cpu", compute_type="int8")
        return _engines["stt"]


def unload() -> list[str]:
    with _load_lock:
        gone = list(_engines)
        _engines.clear()
    return gone


def voices() -> list[dict[str, str]]:
    names = sorted(NICE)
    if "tts" in _engines:
        try:
            names = sorted(v for v in _engines["tts"].get_voices() if v[:1] in ACCENTS)
        except Exception:  # noqa: BLE001
            pass
    return [{"id": v, "name": NICE.get(v, v.split("_", 1)[-1].title()), "accent": ACCENTS.get(v[0], ""),
             "gender": "female" if v[1:2] == "f" else "male"} for v in names]


# ---------------- text to speech ----------------

def speakable(text: str) -> str:
    """Strip what shouldn't be read out: code, markdown symbols, links, emoji-only lines."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"<think>.*?</think>", " ", text, flags=re.S)
    text = re.sub(r"<artifact\b.*?(?:</artifact\s*>|$)", " ", text, flags=re.S | re.I)  # pages and documents
    text = re.sub(r"<picture\b.*?(?:</picture\s*>|$)", " ", text, flags=re.S | re.I)  # pictures the AI asked for
    text = re.sub(r"<file\b.*?(?:</file\s*>|$)", " ", text, flags=re.S | re.I)  # files the AI made (v0.28.0)
    text = re.sub(r"<(choices|options)\b.*?(?:</\1\s*>|$)", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]{1,80}>", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+", "", text, flags=re.M)
    text = re.sub(r"[*_~#|]+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _wav(samples: Any, rate: int) -> bytes:
    import numpy as np
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def synth(text: str, voice: str, speed: float) -> bytes:
    k = _kokoro()
    lang = "en-gb" if voice.startswith("b") else "en-us"
    with _run_lock:
        samples, rate = k.create(text, voice=voice, speed=speed, lang=lang)
    return _wav(samples, rate)


def voice_for(character_id: str | None) -> tuple[str, float]:
    if character_id:
        c = db.get_character(character_id) or {}
        v = c.get("voice") or {}
        if v.get("id"):
            return v["id"], float(v.get("speed") or 1.0)
    d = db.get_setting("voice_default", {}) or {}
    return d.get("id") or DEFAULT_VOICE, float(d.get("speed") or 1.0)


class SpeakIn(BaseModel):
    text: str = Field(..., max_length=4000)
    voice: str = Field("", max_length=40)
    speed: float = Field(0, ge=0, le=2)
    character_id: str = ""
    feeling: dict[str, Any] | None = None  # v0.36.0: try a voice with feeling before it's saved


@router.post("/api/voice/speak")
async def speak(body: SpeakIn) -> Response:
    text = speakable(body.text)
    if not text:
        raise HTTPException(400, "Nothing to read out.")
    voice, speed = voice_for(body.character_id or None)
    voice = body.voice or voice
    speed = body.speed or speed
    if not re.fullmatch(r"[a-z]{2}_[a-z]+", voice):
        raise HTTPException(400, "Unknown voice")
    if (body.character_id and not body.voice) or body.feeling:  # v0.36.0: with feeling, when it fits beside the chat
        from . import voice_plus
        felt = await voice_plus.speak(body.character_id or None, text, body.feeling)
        if felt:
            return Response(felt, media_type="audio/wav", headers={"Cache-Control": "no-store", "X-Voice": "feeling"})
    audio = await asyncio.to_thread(synth, text, voice, max(0.5, min(speed, 2.0)))
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store", "X-Voice": "plain"})


# ---------------- speech to text ----------------

def decode_audio(data: bytes, rate: int = 16000) -> Any:
    """The recording as 16 kHz mono float32, for Whisper. faster-whisper 1.2.1's own decoder passes
    metadata_errors= to av.open, which PyAV 17+ no longer takes (TypeError on every recording; found on Ben's PC,
    v1.3.0). Same steps, without that argument."""
    import av
    import numpy as np
    resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=rate)
    parts: list[Any] = []
    with av.open(io.BytesIO(data), mode="r") as container:
        for frame in container.decode(audio=0):
            try:
                frame.pts = None
                for out in resampler.resample(frame):
                    parts.append(out.to_ndarray().reshape(-1))
            except av.error.InvalidDataError:  # a damaged frame in a browser recording: skip it
                continue
        for out in resampler.resample(None):  # what the resampler still holds
            parts.append(out.to_ndarray().reshape(-1))
    if not parts:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(parts).astype(np.float32) / 32768.0


def transcribe(data: bytes, language: str | None) -> dict[str, Any]:
    model = _whisper()
    audio = decode_audio(data)
    t0 = time.monotonic()
    with _run_lock:
        segments, info = model.transcribe(audio, language=language or None, vad_filter=True, beam_size=1)
        text = " ".join(s.text.strip() for s in segments).strip()
    return {"text": text, "language": getattr(info, "language", ""), "seconds": round(time.monotonic() - t0, 2)}


@router.post("/api/voice/transcribe")
async def listen(request: Request, language: str = "") -> dict[str, Any]:
    """Send the recording (webm/ogg/wav from the browser) as the raw request body."""
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_AUDIO:
            raise HTTPException(413, "That recording is too long. Keep it under about 5 minutes.")
    data = bytes(buf)
    if len(data) < 200:
        raise HTTPException(400, "Nothing was recorded. Check that your browser can use the microphone.")
    if language and not re.fullmatch(r"[a-z]{2}", language):
        raise HTTPException(400, "Unknown language")
    try:
        return await asyncio.to_thread(transcribe, data, language or None)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - a broken recording shouldn't look like a crash
        logging.exception("Talk to type failed")  # v1.3.x: the reason was lost before (only the class name was shown)
        raise HTTPException(400, f"Couldn't understand that recording ({e.__class__.__name__}). Try again.") from e


# ---------------- status / install / settings ----------------

@router.get("/api/voice")
def status() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for part in ("tts", "stt"):
        st = dict(_state[part])
        st["installed"] = installed(part)
        st["loaded"] = part in _engines
        out[part] = st
    out["voices"] = voices()
    out["default"] = db.get_setting("voice_default", {}) or {"id": DEFAULT_VOICE, "speed": 1.0}
    out["auto_read"] = bool(db.get_setting("voice_auto_read", False))
    return out


class InstallIn(BaseModel):
    part: str = Field(..., pattern="^(tts|stt)$")


@router.post("/api/voice/install")
async def install(body: InstallIn) -> dict[str, Any]:
    if _state[body.part]["state"] != "downloading" and not installed(body.part):
        config.background(_install(body.part))
        _state[body.part].update(state="downloading", done=0, error="")
    return status()


class VoiceSettingsIn(BaseModel):
    default: dict[str, Any] | None = None
    auto_read: bool | None = None


@router.put("/api/voice/settings")
def save_settings(body: VoiceSettingsIn) -> dict[str, Any]:
    if body.default is not None:
        db.set_setting("voice_default", {"id": str(body.default.get("id") or DEFAULT_VOICE)[:40],
                                         "speed": float(body.default.get("speed") or 1.0)})
    if body.auto_read is not None:
        db.set_setting("voice_auto_read", body.auto_read)
    return status()


@router.post("/api/voice/unload")
def unload_voice() -> dict[str, Any]:
    return {"unloaded": unload()}
