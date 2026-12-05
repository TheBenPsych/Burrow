"""v0.68.0 Reading and writing video and sound files on the processor (PyAV, which brings its own FFmpeg).

Small, plain helpers the video and audio studio is built on: what's in a file, its sound as numbers, its pictures
one by one, and writing an MP4 (H.264 + AAC, plays everywhere), a WebM with see-through parts, a WAV or a GIF.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np


class MediaError(Exception):
    pass


def probe(path: Path) -> dict[str, Any]:
    import av
    try:
        with av.open(str(path)) as c:
            v = next((s for s in c.streams if s.type == "video"), None)
            a = next((s for s in c.streams if s.type == "audio"), None)
            dur = float(c.duration / 1_000_000) if c.duration else 0.0
            out: dict[str, Any] = {"seconds": round(dur, 2), "video": bool(v), "audio": bool(a)}
            if v:
                fps = float(v.average_rate or v.guessed_rate or 24)
                out.update(width=v.codec_context.width, height=v.codec_context.height, fps=round(fps, 3))
            if a:
                out.update(sample_rate=a.codec_context.sample_rate, channels=a.codec_context.channels)
            return out
    except Exception as e:  # noqa: BLE001
        raise MediaError(f"Burrow couldn't open that file ({e.__class__.__name__}).") from e


def read_audio(path: Path, sr: int = 44100, mono: bool = False, start: float = 0, end: float = 0) -> np.ndarray:
    """The sound as float32 numbers, shape (channels, samples), at sample rate `sr`. Empty when there's no sound."""
    import av
    with av.open(str(path)) as c:
        a = next((s for s in c.streams if s.type == "audio"), None)
        if a is None:
            return np.zeros((1 if mono else 2, 0), np.float32)
        rs = av.AudioResampler(format="fltp", layout="mono" if mono else "stereo", rate=sr)
        parts = []
        for frame in c.decode(a):
            for f in rs.resample(frame):
                parts.append(f.to_ndarray())
        for f in rs.resample(None):
            parts.append(f.to_ndarray())
    x = np.concatenate(parts, axis=1).astype(np.float32) if parts else np.zeros((1 if mono else 2, 0), np.float32)
    if start or end:
        x = x[:, int(start * sr): int(end * sr) if end else None]
    return x


def write_wav(path: Path, x: np.ndarray, sr: int) -> None:
    import soundfile as sf
    sf.write(str(path), np.clip(x, -1, 1).T, sr, subtype="PCM_16")


def frames(path: Path, fps: float = 0, max_side: int = 0, start: float = 0, end: float = 0) -> Iterator[Any]:
    """The video's pictures as PIL images (optionally at a steady `fps`, smaller, and only between start and end)."""
    import av
    from PIL import Image
    with av.open(str(path)) as c:
        v = next((s for s in c.streams if s.type == "video"), None)
        if v is None:
            raise MediaError("That file has no video in it.")
        v.thread_type = "AUTO"
        next_t = start
        for f in c.decode(v):
            t = float(f.time or 0)
            if t < start - 1e-3:
                continue
            if end and t > end:
                break
            if fps:
                if t + 1e-6 < next_t:
                    continue
                next_t += 1 / fps
                while next_t <= t:  # a dropped frame: repeat this one so the timing stays right
                    im = f.to_image()
                    if max_side and max(im.size) > max_side:
                        im.thumbnail((max_side, max_side), Image.LANCZOS)
                    yield im
                    next_t += 1 / fps
            im = f.to_image()
            if max_side and max(im.size) > max_side:
                im.thumbnail((max_side, max_side), Image.LANCZOS)
            yield im


def _even(n: int) -> int:
    return max(2, n - n % 2)


def write_video(path: Path, pics: Iterable[Any], fps: float, audio: np.ndarray | None = None, sr: int = 44100,
                crf: int = 20, alpha: bool = False) -> int:
    """MP4 (H.264 + AAC), or with alpha=True a WebM (VP9) that keeps see-through parts. Returns the frame count."""
    import av
    out = av.open(str(path), "w")
    rate = Fraction(fps).limit_denominator(1001)
    pics = iter(pics)
    try:
        first_im = next(pics)
    except StopIteration:
        out.close()
        raise MediaError("There were no pictures to put in the video.") from None
    if alpha:
        vs = out.add_stream("libvpx-vp9", rate=rate)
        vs.pix_fmt = "yuva420p"
        vs.options = {"crf": str(crf + 10), "b": "0", "auto-alt-ref": "0"}
    else:
        vs = out.add_stream("libx264", rate=rate)
        vs.pix_fmt = "yuv420p"
        vs.options = {"crf": str(crf), "preset": "medium", "movflags": "+faststart"}
    vs.width, vs.height = _even(first_im.width), _even(first_im.height)
    ast = None
    if audio is not None and audio.size:  # every stream must be added before anything is written
        a = audio if audio.ndim == 2 else audio[None, :]
        if a.shape[0] == 1:
            a = np.vstack([a, a])
        asr = 48000 if alpha else sr
        if alpha and sr != 48000:
            a = resample(a, sr, 48000)
        ast = out.add_stream("libopus" if alpha else "aac", rate=asr)
        ast.layout = "stereo"
    n = 0
    import itertools
    for im in itertools.chain([first_im], pics):
        if im.size != (vs.width, vs.height):
            im = im.resize((vs.width, vs.height))
        fr = av.VideoFrame.from_image(im.convert("RGBA" if alpha else "RGB"))
        for p in vs.encode(fr):
            out.mux(p)
        n += 1
    for p in vs.encode():
        out.mux(p)
    if ast is not None:
        step = 1024 if not alpha else 960
        pts = 0
        a = np.clip(a, -1, 1).astype(np.float32)
        for i in range(0, a.shape[1], step):
            chunk = np.ascontiguousarray(a[:, i:i + step])
            fr = av.AudioFrame.from_ndarray(chunk, format="fltp", layout="stereo")
            fr.sample_rate = asr
            fr.pts = pts
            pts += chunk.shape[1]
            for p in ast.encode(fr):
                out.mux(p)
        for p in ast.encode():
            out.mux(p)
    out.close()
    return n


def write_gif(path: Path, pics: list[Any], fps: float, loop: bool = True) -> None:
    from PIL import Image
    if not pics:
        raise MediaError("There were no pictures for the GIF.")
    pal = [p.convert("RGB").quantize(colors=200, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG) for p in pics]
    pal[0].save(str(path), save_all=True, append_images=pal[1:], duration=int(1000 / fps), loop=0 if loop else 1,
                optimize=True, disposal=2)


def resample(x: np.ndarray, sr: int, to: int) -> np.ndarray:
    """Change the sample rate (simple and good enough for speech and music previews)."""
    if sr == to or x.shape[-1] == 0:
        return x
    n = int(round(x.shape[-1] * to / sr))
    t_old = np.linspace(0, 1, x.shape[-1], endpoint=False)
    t_new = np.linspace(0, 1, n, endpoint=False)
    if x.ndim == 1:
        return np.interp(t_new, t_old, x).astype(np.float32)
    return np.stack([np.interp(t_new, t_old, ch) for ch in x]).astype(np.float32)


# ---------------------------------------------------------------------------------------------- sound shaping

def stft(x: np.ndarray, n: int = 2048, hop: int = 512) -> np.ndarray:
    win = np.hanning(n).astype(np.float32)
    pad = np.pad(x, (n // 2, n // 2), mode="reflect") if len(x) > n else np.pad(x, (n // 2, n // 2))
    count = 1 + max(0, (len(pad) - n) // hop)
    idx = np.arange(n)[None, :] + hop * np.arange(count)[:, None]
    return np.fft.rfft(pad[idx] * win, axis=1)


def istft(spec: np.ndarray, length: int, n: int = 2048, hop: int = 512) -> np.ndarray:
    win = np.hanning(n).astype(np.float32)
    frames_ = np.fft.irfft(spec, n=n, axis=1) * win
    out = np.zeros(n + hop * (len(frames_) - 1), np.float32)
    norm = np.zeros_like(out)
    for i, f in enumerate(frames_):
        out[i * hop: i * hop + n] += f
        norm[i * hop: i * hop + n] += win ** 2
    out /= np.maximum(norm, 1e-6)
    return out[n // 2: n // 2 + length]


def stretch(x: np.ndarray, rate: float, n: int = 2048, hop: int = 512) -> np.ndarray:
    """Faster (rate > 1) or slower without changing the pitch (a phase vocoder)."""
    if abs(rate - 1) < 1e-3 or len(x) < n:
        return x
    s = stft(x, n, hop)
    steps = np.arange(0, len(s) - 1, rate)
    phase = np.angle(s[0])
    expected = 2 * np.pi * hop * np.arange(s.shape[1]) / n
    out = np.zeros((len(steps), s.shape[1]), np.complex64)
    for i, t in enumerate(steps):
        a, b = s[int(t)], s[int(t) + 1]
        frac = t - int(t)
        mag = (1 - frac) * np.abs(a) + frac * np.abs(b)
        out[i] = mag * np.exp(1j * phase)
        d = np.angle(b) - np.angle(a) - expected
        d -= 2 * np.pi * np.round(d / (2 * np.pi))
        phase += expected + d
    return istft(out, int(len(x) / rate), n, hop)


def pitch(x: np.ndarray, semitones: float) -> np.ndarray:
    """Higher or lower voice, same length."""
    if not semitones:
        return x
    f = 2 ** (semitones / 12)
    y = stretch(x, 1 / f)
    return np.interp(np.linspace(0, len(y) - 1, len(x)), np.arange(len(y)), y).astype(np.float32)


def denoise(x: np.ndarray, sr: int, amount: float = 0.8) -> np.ndarray:
    """Spectral gating: learns the steady background hiss from the quietest moments and turns it down."""
    s = stft(x)
    mag = np.abs(s)
    energy = mag.mean(1)
    quiet = mag[energy <= np.percentile(energy, 15)] if len(mag) > 10 else mag
    floor = np.percentile(quiet, 75, axis=0) * (1.5 + 2 * amount)
    gain = np.clip((mag - floor) / np.maximum(mag, 1e-9), 0, 1) ** 0.6
    gain = np.maximum(gain, 1 - amount)
    k = np.ones(5, np.float32) / 5  # smooth the gain over time, so the leftover hiss doesn't "twinkle"
    gain = np.apply_along_axis(lambda g: np.convolve(g, k, mode="same"), 0, gain)
    return istft(s * gain, len(x))


def loudness(x: np.ndarray, target_db: float = -16) -> np.ndarray:
    """Even out the overall volume (aims at about -16 LUFS, the usual level for voice and podcasts)."""
    rms = float(np.sqrt(np.mean(x ** 2))) if x.size else 0
    if rms < 1e-5:
        return x
    g = 10 ** (target_db / 20) / rms
    y = x * g
    peak = float(np.max(np.abs(y)))
    return y / peak * 0.97 if peak > 0.97 else y


def notch(x: np.ndarray, sr: int, hz: float, harmonics: int = 6) -> np.ndarray:
    """Remove mains hum (50 or 60 Hz and its overtones)."""
    s = stft(x)
    bins = np.fft.rfftfreq(2048, 1 / sr)
    for k in range(1, harmonics + 1):
        s[:, np.abs(bins - hz * k) < 4] *= 0.05
    return istft(s, len(x))


def band(x: np.ndarray, sr: int, lo: float, hi: float) -> np.ndarray:
    s = stft(x)
    bins = np.fft.rfftfreq(2048, 1 / sr)
    s[:, (bins < lo) | (bins > hi)] *= 0.02
    return istft(s, len(x))


def echo(x: np.ndarray, sr: int, delay: float = 0.28, decay: float = 0.4, times: int = 4) -> np.ndarray:
    y = x.copy()
    d = int(delay * sr)
    for k in range(1, times + 1):
        if d * k >= len(x):
            break
        y[d * k:] += x[:-d * k] * decay ** k
    return y / max(1.0, float(np.max(np.abs(y))))


def reverb(x: np.ndarray, sr: int, seconds: float = 1.6, wet: float = 0.35) -> np.ndarray:
    rng = np.random.default_rng(7)
    n = int(seconds * sr)
    ir = rng.standard_normal(n).astype(np.float32) * np.exp(-np.linspace(0, 6, n)).astype(np.float32)
    ir /= np.sqrt(np.sum(ir ** 2))
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    wet_sig = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)].astype(np.float32)
    y = (1 - wet) * x + wet * wet_sig
    return y / max(1.0, float(np.max(np.abs(y))))
