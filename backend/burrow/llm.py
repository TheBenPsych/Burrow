"""Runs llama.cpp's llama-server as a child process: one chat model at a time.

Unloading kills the process, which is the only 100% reliable way to give all of
its VRAM back to the GPU. That is the foundation of Burrow's "never freeze" rule.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx

from . import config, db, fit, gguf, gpu, hold, host, warm


_help_cache: dict[str, str] = {}
HELP_SAVED = "engine_help_saved"  # {key: engine path|mtime, text}


def _engine_help() -> str:
    """The chat engine's --help text, read once per engine file (newer builds renamed some switches)."""
    import subprocess
    exe = str(config.LLAMA_SERVER_BIN)
    try:
        key = f"{exe}|{os.path.getmtime(exe)}"
    except OSError:
        return ""
    if key not in _help_cache:
        # v0.90.3: asking the engine for its help text starts it up (graphics libraries and all), which took a second
        # or two of every app start before the chat model could begin loading. Keep the answer per engine file.
        try:
            saved = db.get_setting(HELP_SAVED, {}) or {}
        except Exception:  # noqa: BLE001 - no database yet: just ask the engine
            saved = {}
        if saved.get("key") == key and saved.get("text"):
            _help_cache[key] = str(saved["text"])
            return _help_cache[key]
        try:
            out = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=30,
                                 errors="replace", **host.no_window())
            _help_cache[key] = (out.stdout or "") + (out.stderr or "")
        except Exception:  # noqa: BLE001 - no help text means "add nothing extra"
            _help_cache[key] = ""
        if _help_cache[key]:
            try:
                db.set_setting(HELP_SAVED, {"key": key, "text": _help_cache[key]})
            except Exception:  # noqa: BLE001
                pass
    return _help_cache[key]


def fit_off_args(help_text: str | None = None) -> list[str]:
    """Newer engines run their own fit check before loading: a trial run that opens the model to measure memory and then gives up,
    because Burrow always sets the layers and context itself (its own fit check already ran). Skip it to save time."""
    text = _engine_help() if help_text is None else help_text
    return ["--fit", "off"] if re.search(r"(^|[\s,])--fit\b(?!-)", text, re.M) else []


def no_mmap_args(help_text: str | None = None, read: str = "none") -> list[str]:
    """Switches that read the model into memory once instead of mapping the file. Older engines call it
    --no-mmap, newer ones --load-mode none (or dio, see read_mode). If the engine knows neither, add nothing:
    loading must still work."""
    text = _engine_help() if help_text is None else help_text
    if "--load-mode" in text:
        return ["--load-mode", read]
    if "--no-mmap" in text:
        return ["--no-mmap"]
    return []


LAZY_MAPPED = "lazy_mapped_models"  # {model_id: True}: read-in didn't start for this word-table model: map it whole
DIO_OFF = "direct_read_off_models"  # {model_id: True}: the engine didn't start reading this model straight from the drive
FAST_READ = "fast_model_read"  # setting, default on: read models straight from the drive in big pieces
READ_TIMES = "model_read_seconds_2"  # v0.96.2 new name: drops times taken during an engine update. v0.91.5 {model_id: {"none": s, "dio": s}}: engine start to ready, timed on this PC


def engine_has_dio(help_text: str) -> bool:
    return bool(re.search(r"^\s*-\s*dio\s*:", help_text, re.M))


def read_mode(help_text: str, model_id: str, paths: list[Path], warm_cached: Any = None) -> str:
    """v0.90.3: how a read-in model comes off the drive: "dio" or "none".

    The usual read ("none") goes through Windows' file cache in 1 MB pieces: Ben's Qwen4 (19 GB) took 21 of the
    24 seconds of its start-up that way, about 0.9 GB/s from a drive that can do several times that. The engine's
    direct read ("dio") skips the file cache and reads 64 MB at a time, which is what a fast drive needs. But when
    Burrow has just put the model in spare RAM (preloading, after pictures), the cached read is the quicker one,
    because the direct read would ignore that copy and go back to the drive."""
    if not engine_has_dio(help_text):
        return "none"
    try:
        if not db.get_setting(FAST_READ, True) or model_id in (db.get_setting(DIO_OFF, {}) or {}):
            return "none"
    except Exception:  # noqa: BLE001
        return "none"
    if warm_cached is None:
        from . import warm as warm_mod
        warm_cached = warm_mod.preloader.cached_share
    if paths and warm_cached(paths[0]) >= 0.5:
        return "none"
    # v0.91.5: which read is quicker depends on the drive. On Ben's PC the direct read took 44 s for Qwen4 against
    # about 21 s for the usual one, so start with the usual read, try the direct read once, and keep the faster.
    try:
        times = (db.get_setting(READ_TIMES, {}) or {}).get(model_id) or {}
    except Exception:  # noqa: BLE001
        times = {}
    if not times.get("none"):
        return "none"
    if not times.get("dio"):
        return "dio"
    return "dio" if float(times["dio"]) < float(times["none"]) * 0.9 else "none"


def disk_busy() -> bool:
    """v0.96.2: Burrow itself is reading or writing big files (preloading a model, downloading or unpacking an
    engine). A load timed then says nothing about which read is faster, so it isn't kept."""
    try:
        from . import desktop, warm
        return warm.preloader.busy() or any(j.get("state") == "working" for j in desktop._jobs.values())
    except Exception:  # noqa: BLE001
        return False


def note_read_time(model_id: str, read: str, seconds: float) -> None:
    """v0.91.5: remember how long the engine took to read a model the given way (not when it came from spare RAM)."""
    if read not in ("none", "dio") or seconds <= 0:
        return
    allt = dict(db.get_setting(READ_TIMES, {}) or {})
    rec = dict(allt.get(model_id) or {})
    old = float(rec.get(read) or 0)
    rec[read] = round(seconds if not old else (old + seconds) / 2, 1)
    allt[model_id] = rec
    db.set_setting(READ_TIMES, allt)


def file_args(lazy: int, help_text: str, windows: bool, read_ok: bool = True,
              read: str = "none") -> tuple[list[str], bool, bool]:
    """How the engine reads the model file: (switches, mapped, read_in).

    Windows counts a mapped model file as used RAM for as long as the engine runs (Linux doesn't), so the 19 GB model
    on the graphics card left ~2 GB free. There the model is read in once instead: RAM is freed after loading.
    v0.48.0 Qwen4: its n-gram word table stays on the disk and is read a few rows at a time, which needs the file
    mapped. v0.78.3: engines with --lazy-mode keep that table mapped even when everything else is read in, so on
    Windows Qwen4 is read in too. Mapping the whole 20 GB file made loading crawl (2+ minutes) when RAM was busy,
    and the engine itself warns about it. mapped = Burrow must trim the engine's memory now and then."""
    if not lazy:
        return (no_mmap_args(help_text, read) if windows else []), False, False
    args = ["-ot", "per_layer_token_embd=CPU"]
    if "--lazy-mode" not in help_text:
        return args, windows, False
    args += ["--lazy-mode", "on"]
    if windows and read_ok and "--load-mode" in help_text:
        return args + ["--load-mode", read], False, True
    return args, windows, False


class LoadError(RuntimeError):
    def __init__(self, message: str, *, code: str = "load_failed", details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def ctx_full(text: str) -> LoadError | None:
    """v0.83.6: the engine's "this request is bigger than the memory I was started with" answer, as a plain error
    with the real numbers (code ctx_full), so the chat can trim and try again instead of showing a raw message."""
    low = text.lower()
    # v0.90.7: "Context size has been exceeded." is the engine running out of free memory cells while it works
    # (two lanes share one memory, so the side lane's leftovers can fill it): not a sign that the chat is too long
    busy = "context size has been exceeded" in low
    if "exceed_context_size" not in low and "exceeds the available context" not in low and not busy:
        return None
    got: dict[str, Any] = {}
    try:
        err = json.loads(text).get("error") or {}
        got = {"n_prompt_tokens": int(err.get("n_prompt_tokens") or 0), "n_ctx": int(err.get("n_ctx") or 0)}
    except (ValueError, AttributeError, TypeError):
        pass
    if busy and not got.get("n_prompt_tokens"):
        got["busy"] = True
    sizes = (f" (it needed about {got['n_prompt_tokens']:,} tokens; the model was loaded with room for {got['n_ctx']:,})"
             if got.get("n_prompt_tokens") and got.get("n_ctx") else "")
    if got.get("busy"):
        return LoadError("The model's memory was busy with another job for a moment. Try again: it has been cleared.",
                         code="ctx_full", details=got)
    return LoadError("The model's memory filled up before it could answer" + sizes + ".", code="ctx_full", details=got)


def load_reason(name: str, tail: str) -> tuple[str, str]:
    """One plain sentence for why the chat engine didn't start, from the last lines of its log."""
    low = tail.lower()
    from . import archs
    kind = archs.arch_from_tail(tail)
    if kind and kind.lower() in archs.KNOWN:  # Burrow's engine knows it, so this PC still has an older engine
        return (f"{name} needs a newer chat engine. Close Burrow and open it again: it updates the chat engine by "
                "itself when it starts (it needs the internet for about a minute).", "engine_old")
    if kind:
        archs.learn(kind)  # search and the model list mark this kind from now on
        return f"{name} can't run in Burrow. " + archs.why_not(kind), "unsupported"
    if "out of memory" in low or "failed to allocate" in low or "cudamalloc" in low:
        return (f"{name} ran out of graphics memory while loading. Pick a smaller size or a smaller memory size "
                "in the model menu.", "load_failed")
    if "no such file" in low or "failed to open" in low:
        return f"Burrow couldn't open the file for {name}. Delete it in Models and download it again.", "load_failed"
    if "invalid magic" in low or "corrupt" in low or "tensor data is not within" in low:
        return f"The file for {name} looks broken or unfinished. Delete it in Models and download it again.", "load_failed"
    return f"{name} didn't start. The details below say what the chat engine reported.", "load_failed"


CRASHED = ("The chat engine stopped in the middle of the reply. This usually means it ran out of memory: try a "
           "smaller context size or a smaller model, then load it again.\n")

_meta_cache: dict[str, dict[str, Any]] = {}
_see_cache: dict[str, tuple[float, bool]] = {}


def model_info(model: dict[str, Any]) -> dict[str, Any]:
    """GGUF summary for an installed model (cached)."""
    if model["id"] not in _meta_cache:
        path = config.LLM_DIR / model["files"][0]
        try:
            info = gguf.summarize(gguf.read_metadata(path))
            # v0.48.0: Qwen4's n-gram table stays on the disk (read a few rows at a time), never on the graphics card
            info["lazy_bytes"] = gguf.lazy_bytes([config.LLM_DIR / f for f in model["files"] if f.lower().endswith(".gguf")])
            _meta_cache[model["id"]] = info
        except (OSError, gguf.GGUFError):
            _meta_cache[model["id"]] = {"kv_bytes_per_token": 0, "context_length": 0, "layers": 0}
    return _meta_cache[model["id"]]


MEASURED_KEY = "fit_measured"


def measured_offset_mb(model_id: str, vision: bool) -> int:
    """v0.51.1: how far Burrow's sums were off for this model on this PC, from its last real load (graphics card memory
    really used minus the estimate). Negative = the sums were too careful. 0 before the first load."""
    got = db.get_setting(MEASURED_KEY, {}) or {}
    rec = got.get(f"{model_id}|{int(bool(vision))}") or got.get(f"{model_id}|{int(not vision)}")
    if not rec:
        return 0
    off = int(rec.get("used_mb", 0)) - int(rec.get("est_mb", 0))
    # Never trust a measurement to remove more than a tenth of the estimate. A reading taken while something else let
    # go of graphics card memory (another program closing, Burrow closing in another Windows account) looks far too
    # small, and trusting half of it could fill the card on the next load and freeze the screens.
    return max(off, -int(rec.get("est_mb", 0)) // 10)


def remember_measured(model_id: str, vision: bool, ctx: int, kv_cache: str, est_mb: int, used_mb: int) -> None:
    got = dict(db.get_setting(MEASURED_KEY, {}) or {})
    got[f"{model_id}|{int(bool(vision))}"] = {"ctx": ctx, "kv_cache": kv_cache, "est_mb": est_mb, "used_mb": used_mb,
                                               "at": int(time.time())}
    db.set_setting(MEASURED_KEY, got)


def fit_bytes(model: dict[str, Any], vision: bool = False) -> int:
    """card_bytes corrected by the last real measurement on this PC: what all the fit sums start from."""
    return max(card_bytes(model) + measured_offset_mb(model["id"], vision) * fit.MB, 0)


def card_bytes(model: dict[str, Any]) -> int:
    """What the model puts on the graphics card: its files minus the tables that stay on the disk."""
    return max(int(model["size_bytes"]) - int(model_info(model).get("lazy_bytes") or 0), 0)


# Share of a mixture-of-experts model's weights that are experts (the part that can sit in normal RAM).
MOE_EXPERT_SHARE = 0.85
# Normal RAM to leave for Windows and the rest of Burrow when experts move into RAM.
MOE_RAM_FLOOR_MB = 6 * 1024
TRIM_EVERY = 2.0  # seconds between memory trims while a mapped model loads on Windows


def ram_for_layers(weights_mb: float, layers: int, gpu_layers: int) -> int:
    """Normal RAM the layers left off the graphics card take."""
    if not layers:
        return int(weights_mb)
    return int(weights_mb * max(layers - gpu_layers, 0) / layers)


def moe_spill(info: dict[str, Any], weights: int, ctx: int, kv: int | None, budget_mb: int,
              ram_free_mb: int) -> dict[str, Any] | None:
    """For mixture-of-experts models (Qwen4, Qwen3.5-35B-A3B...): keep the experts of the first N layers in normal RAM
    instead of shrinking the chat memory. Only a few experts work per word, so it stays quick. None = can't help."""
    layers = int(info.get("layers") or 0)
    if not info.get("experts") or not layers or budget_mb <= 0:
        return None
    need = fit.estimate_mb(weights, ctx, kv, "q8_0")
    over = need - int(budget_mb * 0.9)
    if over <= 0:
        return None
    per_layer_mb = weights * MOE_EXPERT_SHARE / layers / fit.MB
    n = min(math.ceil(over / per_layer_mb) + 1, layers)
    ram_mb = int(n * per_layer_mb)
    if ram_mb > ram_free_mb - MOE_RAM_FLOOR_MB:
        return None
    gpu_need = int(need - n * per_layer_mb)
    if gpu_need > budget_mb:
        return None
    # v0.92.0 (batch 18, 9): newer engines can keep the most-used of those experts on the card in a small cache.
    # It only gets the room the fit check already left spare (inside the same 90%), never more.
    cache = min(int(budget_mb * 0.9) - gpu_need - MOE_CACHE_SPARE_MB, ram_mb, MOE_CACHE_MAX_MB)
    return {"n_cpu_moe": n, "ctx": ctx, "kv_cache": "q8_0", "need_mb": gpu_need, "ram_mb": ram_mb,
            "cache_mb": cache if cache >= MOE_CACHE_MIN_MB else 0}


MOE_CACHE_SPARE_MB = 256
MOE_CACHE_MIN_MB = 512
MOE_CACHE_MAX_MB = 8192


def moe_cache_args(cache_mb: int, help_text: str) -> list[str]:
    """--moe-cache-mib for engines that have it (llama.cpp, October 2026 on), only when there's room for it."""
    if cache_mb < MOE_CACHE_MIN_MB or "--moe-cache-mib" not in help_text or not db.get_setting("moe_cache", True):
        return []
    return ["--moe-cache-mib", str(int(cache_mb))]


# "Faster replies" (speculative decoding): the model guesses a few words ahead and checks them all in one go, so the
# reply is exactly the same, only quicker. MTP uses prediction layers built into some models (Qwen 3.5+, GLM,
# DeepSeek); n-gram reuses word runs that already appeared (thinking repeated in the answer, rewrites, code) and needs
# no extra memory to speak of (about 16 MB).
# Memory the picture reader needs on top of its file (its working space for one picture).
VISION_EXTRA_MB = 512

SPEC_ARGS = {
    "mtp": ["--spec-type", "draft-mtp"],
    "ngram": ["--spec-type", "ngram-mod"],
}


SPEC_OFF = "spec_off"  # v1.0.4: {model_id: {"at", "n"}}: this model's engine didn't start with the speed-up


def spec_off(model_id: str) -> bool:
    """v1.0.4 (methods check-up: Qwen4 ran without its MTP speed-up for weeks): one failed start used to switch the
    speed-up off for good ("spec_off_models"). Now it is tried again after a few days, 3 then 6, 9..., like the second
    lane. The old for-good list gets one more try."""
    v = (db.get_setting(SPEC_OFF, {}) or {}).get(model_id)
    if not isinstance(v, dict):
        return False
    return time.time() - float(v.get("at") or 0) < 3 * 86400 * max(1, int(v.get("n") or 1))


KV_8BIT = "kv_8bit_experts"  # setting, default on (v1.0.4)


def eight_bit_memory(info: dict[str, Any]) -> bool:
    """v1.0.4: expert models (Qwen4 and the like) store their chat memory at 8-bit from the start. About half the
    graphics memory for the same chat length, practically the same answers; the room it frees goes to a longer chat
    memory, the second lane for threads, or bigger reading bites. Other models keep full size unless they don't fit."""
    return bool(info.get("experts")) and bool(db.get_setting(KV_8BIT, True))


def speed_mode(model: dict[str, Any]) -> str:
    """Which speed-up to use for this model ("" = none)."""
    if not db.get_setting("fast_replies", True):
        return ""
    if spec_off(model["id"]):
        return ""
    return "mtp" if (model_info(model).get("mtp_layers") or 0) > 0 else "ngram"


def vision_file(model: dict[str, Any]) -> Path | None:
    """The model's "picture reader" (mmproj GGUF) when one sits next to it. Models downloaded through Burrow live in
    their own folder; for loose files in the main folder the reader's name must start like the model's."""
    first = config.LLM_DIR / model["files"][0]
    in_repo = "/" in model["files"][0]
    folder = config.LLM_DIR / model["files"][0].split("/", 1)[0] if in_repo else config.LLM_DIR
    try:
        found = sorted(p for p in (folder.rglob("*.gguf") if in_repo else folder.glob("*.gguf"))
                       if "mmproj" in p.name.lower())
    except OSError:
        return None
    if not in_repo:
        stem = re.split(r"[-_.](?:Q\d|IQ\d|F16|BF16|UD-)", first.name, maxsplit=1, flags=re.I)[0].lower()
        found = [p for p in found if stem and stem in p.name.lower()]
    if not found:
        return None
    # Prefer the full-precision reader (F16/BF16): it's small either way and reads pictures best.
    found.sort(key=lambda p: (not re.search(r"b?f16", p.name, re.I), p.stat().st_size))
    return found[0]


def forget_model(model_id: str) -> None:
    _meta_cache.pop(model_id, None)
    _see_cache.pop(model_id, None)


CACHE_RAM_MB = 2048  # the old fixed size, and the size on PCs with 24 to 40 GB of RAM unless RAM is plentiful
BITES = 2048  # tokens read at a time when there is room (the engine's own default is 512)
BITES_MB = 768  # extra graphics memory bigger bites may take (working space), counted in the fit check
EXTRAS_MARGIN_MB = 1024  # graphics memory that must stay free after an extra is switched on
def extras_off(model_id: str) -> bool:
    """v1.0.1 (Ben's fourth project check: threads still took turns): one engine start that failed with the extras
    used to switch off the second lane for that model for good, so two threads could never write at once. Now it is
    tried again after a few days (3, then 6, 9 ...: longer each time it fails), and after an engine update sooner
    or later anyway. The old mark (True) gets one more try."""
    v = (db.get_setting(EXTRAS_OFF, {}) or {}).get(model_id)
    if not isinstance(v, dict):
        return False
    return time.time() - float(v.get("at") or 0) < 3 * 86400 * max(1, int(v.get("n") or 1))


EXTRAS_OFF = "engine_extras_off"  # {model_id: True}: this model's engine didn't start with the extras, so skip them


def cache_ram_mb(ram: dict[str, int] | None = None) -> int:
    """v0.74.1: how much normal RAM the engine may use to keep chats it read lately (so jumping between chats, or
    a side job in between, doesn't mean reading a chat again). Sized to the PC: small on 16 GB, more when RAM is
    plentiful, and never more than a quarter of what is free right now beyond the safety floor."""
    r = ram if ram is not None else warm.ram()
    total, free = int(r.get("total_mb") or 0), int(r.get("available_mb") or 0)
    if not total:
        return CACHE_RAM_MB
    want = 1024 if total < 20000 else 2048 if total < 28000 else 4096 if total < 56000 else 8192
    spare = max(free - config.RAM_FLOOR_MB, 0)
    return int(max(512, min(want, spare // 4 // 512 * 512 or 512)))


class LlamaManager:
    def __init__(self) -> None:
        self.proc: asyncio.subprocess.Process | None = None
        self.state = "idle"  # idle | loading | ready | error
        self.active = 0  # replies being written right now (chat_stream calls in flight)
        self.model_id: str | None = None
        self.model_name: str | None = None
        self.ctx = 0
        self.gpu_layers = -1
        self.est_mb = 0
        self.kv_cache = "f16"
        self.cpu_moe = 0  # v0.89.1: experts kept in normal RAM (slower replies), shown in status
        self.spec = ""  # "mtp" / "ngram" / "": the "faster replies" trick in use
        self.vision = False  # loaded with its picture reader (mmproj)
        self.fit_note = ""  # e.g. "Loaded with 12K memory instead of 16K so it fits"
        self.error = ""
        self.started_at = 0.0
        self.lanes = 1  # 2 = quick side jobs have their own lane in the engine (reuse.py)
        self.lane_why = ""  # v1.0.4: why the last load has one lane ("" = two lanes, or not loaded yet)
        self.bites = 0  # how many tokens the engine reads at a time when Burrow raised it (0 = the engine's own 512)
        self.draft_n: int | None = None  # how far "faster replies" guesses ahead when the tune-up picked it
        self.last_load: dict[str, Any] = {}  # how the running model was asked for (the tune-up starts it again)
        self.cache_ram_mb = CACHE_RAM_MB  # normal RAM the engine may use to keep chats it read lately
        self.mapped = False  # the engine maps its model file (Qwen4): Windows needs its memory trimmed now and then
        self.read_in = False  # v0.78.3: a word-table model read in once instead of mapped (see file_args)
        self.direct = False  # v0.90.3: the model was read straight from the drive (read_mode "dio")
        self.disk_shared = False  # v0.96.2: other big disk work ran when this load started
        self.read_kind = ""  # v0.91.5: "none"/"dio" when this load read the model from the drive (timed per way)
        self.load_seconds = 0.0  # how long the last load took, start to ready (shown next to "Ready")
        self._lock = asyncio.Lock()
        self._log_path = config.LOG_DIR / "llama-server.log"
        self.base_url = f"http://127.0.0.1:{config.LLAMA_PORT}"

    # ---------- status ----------

    def status(self) -> dict[str, Any]:
        if self.state == "ready" and self.proc and self.proc.returncode is not None:
            self.state = "error"
            self.error = "The chat engine stopped unexpectedly. " + self._log_tail()
        return {
            "state": self.state,
            "model_id": self.model_id,
            "model_name": self.model_name,
            "ctx": self.ctx,
            "gpu_layers": self.gpu_layers,
            "est_mb": self.est_mb if self.state in ("loading", "ready") else 0,
            "kv_cache": self.kv_cache,
            "cpu_moe": self.cpu_moe if self.state in ("loading", "ready") else 0,
            "fit_note": self.fit_note if self.state in ("loading", "ready") else "",
            "error": self.error,
            "speed_up": self.spec if self.state in ("loading", "ready") else "",
            "vision": self.vision if self.state in ("loading", "ready") else False,
            "can_see": self.can_see(),
            "load_seconds": self.load_seconds if self.state == "ready" else 0,
            "lanes": self.lanes if self.state in ("loading", "ready") else 1,
            "lane_why": self.lane_why if self.state in ("loading", "ready") and self.lanes < 2 else "",
            "bites": self.bites if self.state in ("loading", "ready") else 0,
            "cache_ram_mb": self.cache_ram_mb,
            "direct_read": self.direct if self.state in ("loading", "ready") else False,
        }

    def can_see(self) -> bool:
        """The loaded model has a picture reader next to it (it may not be switched on yet)."""
        if not self.model_id or self.state not in ("loading", "ready"):
            return False
        hit = _see_cache.get(self.model_id)
        if hit and time.monotonic() - hit[0] < 20:
            return hit[1]
        m = db.get_model(self.model_id)
        ok = bool(m and vision_file(m))
        _see_cache[self.model_id] = (time.monotonic(), ok)
        return ok

    def _log_tail(self, n: int = 12) -> str:
        try:
            lines = self._log_path.read_text(errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(lines[-n:])

    # ---------- planning ----------

    def plan(self, model: dict[str, Any], ctx: int) -> dict[str, Any]:
        info = model_info(model)
        kv = info.get("kv_bytes_per_token") or None
        weights = fit_bytes(model, bool(model.get("_vision")))
        kv_type = "q8_0" if eight_bit_memory(info) else "f16"
        need = fit.estimate_mb(weights, ctx, kv, kv_type)
        g = gpu.status()
        ours = self.est_mb if self.state in ("loading", "ready") else 0
        budget = fit.live_budget_mb(g, ours)
        level = fit.classify(need, budget)
        plan: dict[str, Any] = {
            "need_mb": need, "budget_mb": budget, "level": level, "message": fit.describe(level),
            "max_context": info.get("context_length") or 0, "suggested_ctx": None, "partial_layers": None,
            "auto": fit.auto_fit(weights, ctx, kv, budget) if level == "too_big" else None,
            "moe": None, "kv_cache": kv_type,
        }
        if level == "too_big" and info.get("experts") and "--n-cpu-moe" in _engine_help():
            plan["moe"] = moe_spill(info, weights, ctx, kv, budget, warm.ram().get("available_mb", 0))
        if level == "too_big" and budget > 0:
            for c in (16384, 8192, 4096, 2048):
                if c < ctx and fit.estimate_mb(weights, c, kv) <= budget:
                    plan["suggested_ctx"] = c
                    break
            layers = info.get("layers") or 0
            weights_mb = weights / fit.MB
            room = budget - (need - weights_mb)
            if layers and room > 0:
                plan["partial_layers"] = max(int(layers * room / weights_mb) - 1, 0)
                # v0.48.0: only offer "Load partly on CPU" when the rest really fits in normal RAM (never freeze the PC)
                plan["ram_needed_mb"] = ram_for_layers(weights_mb, layers, plan["partial_layers"])
                if plan["ram_needed_mb"] > warm.ram().get("available_mb", 0) - MOE_RAM_FLOOR_MB:
                    plan["partial_layers"] = None
                    plan["ram_short"] = True
        return plan

    # ---------- load / unload ----------

    async def load(self, model_id: str, ctx: int = 8192, gpu_layers: int | None = None,
                   force: bool = False, shrink: bool = True, fast: bool = True,
                   vision: bool = False, extras: bool = True) -> dict[str, Any]:
        """Load a chat model. If it doesn't quite fit and `shrink` is on, Burrow fits it by itself (8-bit KV cache,
        then a smaller context) instead of refusing. Callers that can free VRAM another way (closing the image
        engine) pass shrink=False first so they get the chance to do that before anything is cut."""
        t0 = time.time()
        if hold.busy():  # a character's look is training: it has the whole graphics card
            raise LoadError(hold.message("the chat model"), code="training")
        from . import helper as helper_mod  # v0.75.2: a helper sitting on the card gives its memory back first
        await helper_mod.helper.leave_card()
        model = db.get_model(model_id)
        if not model or model["kind"] != "llm":
            raise LoadError("That model isn't installed.", code="not_found")
        path = config.LLM_DIR / model["files"][0]
        if not path.exists():
            raise LoadError(f"Model file is missing: {model['files'][0]}", code="missing_file")
        from . import archs  # v0.83.6: a kind of model the engine can't run is refused before anything is closed
        kind = str(model_info(model).get("architecture") or "")
        if archs.runs(kind) is False:
            raise LoadError(f"{model['name']} can't run in Burrow. " + archs.why_not(kind), code="unsupported",
                            details={"arch": kind})
        mmproj = vision_file(model) if vision else None
        if mmproj:  # the picture reader takes its own memory on the graphics card: count it in the fit check
            model = {**model, "size_bytes": model["size_bytes"] + mmproj.stat().st_size + VISION_EXTRA_MB * fit.MB,
                     "_vision": True}

        async with self._lock:
            plan = await asyncio.to_thread(self.plan, model, ctx)  # nvidia-smi can be slow: don't freeze the app
            asked_ctx, kv_cache, note, cpu_moe = ctx, plan.get("kv_cache") or "f16", "", 0
            moe_cache = 0
            auto_same_ctx = bool(plan["auto"] and plan["auto"]["ctx"] == ctx)
            if (gpu_layers is None and plan["level"] == "too_big" and not force and shrink and plan.get("moe")
                    and not auto_same_ctx):
                # v0.48.0: a mixture-of-experts model keeps some experts in RAM instead of losing chat memory
                cpu_moe, kv_cache = plan["moe"]["n_cpu_moe"], plan["moe"]["kv_cache"]
                moe_cache = int(plan["moe"].get("cache_mb") or 0)
                plan = {**plan, "need_mb": plan["moe"]["need_mb"], "level": "tight"}
                note = (f"Fitted to your graphics card: {plan['moe']['ram_mb'] / 1024:.1f} GB of the model's experts "
                        "sit in normal RAM (a little slower), and the chat memory is stored at 8-bit.")
            if gpu_layers is None and plan["level"] == "too_big" and not force and shrink and plan["auto"]:
                ctx, kv_cache = plan["auto"]["ctx"], plan["auto"]["kv_cache"]
                plan = {**plan, "need_mb": plan["auto"]["need_mb"], "level": "tight"}
                note = "Fitted to your graphics card: " + (
                    "the chat memory is stored at 8-bit (no noticeable change)" if ctx == asked_ctx else
                    f"chat memory is {ctx // 1024}K instead of {asked_ctx // 1024}K, stored at 8-bit") + "."
            if gpu_layers is not None and not force:  # part of the model in normal RAM: only if RAM has room
                info = model_info(model)
                ram_need = ram_for_layers(card_bytes(model) / fit.MB, int(info.get("layers") or 0), gpu_layers)
                free = warm.ram().get("available_mb", 0)
                if free and ram_need > free - MOE_RAM_FLOOR_MB:
                    raise LoadError(
                        f"Putting part of {model['name']} in normal RAM needs about {ram_need / 1024:.1f} GB, but only "
                        f"{max(free - MOE_RAM_FLOOR_MB, 0) / 1024:.1f} GB can be spared without slowing Windows to a "
                        "crawl. Burrow stopped to protect your PC. Close other programs or pick a smaller size.",
                        code="ram_short", details=plan)
            if gpu_layers is None and not force and (await asyncio.to_thread(gpu.status)).get("no_card"):
                # v0.75.2: no separate graphics card. The model runs on the processor, so it has to fit in the RAM
                # that is free right now with room left for Windows; a long chat memory is cut down before refusing.
                info = model_info(model)
                kvb = info.get("kv_bytes_per_token") or None
                free = warm.ram().get("available_mb", 0)
                fits = lambda c: fit.estimate_mb(card_bytes(model), c, kvb) <= free - MOE_RAM_FLOOR_MB  # noqa: E731
                if free and not fits(ctx):
                    smaller = next((c for c in (16384, 8192, 4096) if c < ctx and fits(c)), None)
                    if not smaller:
                        raise LoadError(
                            f"{model['name']} needs about {fit.estimate_mb(card_bytes(model), 4096, kvb) / 1024:.1f} GB "
                            f"of RAM, but only {max(free - MOE_RAM_FLOOR_MB, 0) / 1024:.1f} GB can be spared without "
                            "slowing Windows to a crawl. Burrow stopped to protect your PC. Close other programs or "
                            "pick a smaller model.", code="ram_short", details=plan)
                    note = (f"Loaded with {smaller // 1024}K chat memory instead of {ctx // 1024}K so it fits in "
                            "your RAM.")
                    ctx = smaller
                note = (note + " " if note else "") + "Running on the processor (no graphics card), so replies are slower."
            if gpu_layers is None and plan["level"] == "too_big" and not force:
                raise LoadError(
                    f"{model['name']} needs about {plan['need_mb'] / 1024:.1f} GB of VRAM at this context size, "
                    f"but only {plan['budget_mb'] / 1024:.1f} GB is safely free. Burrow stopped to protect your PC.",
                    code="too_big", details=plan,
                )
            await self._stop()
            if host.DESKTOP:  # a newer chat engine is waiting: put it in place while nothing runs
                from . import desktop
                await asyncio.to_thread(desktop.swap_in_new_engine)
            self.state, self.error = "loading", ""
            self.model_id, self.model_name, self.ctx = model_id, model["name"], ctx
            self.kv_cache, self.fit_note = kv_cache, note
            self.gpu_layers = -1 if gpu_layers is None else gpu_layers
            self.cpu_moe = cpu_moe
            self.est_mb = plan["need_mb"] if gpu_layers is None else min(plan["need_mb"], plan["budget_mb"])

            # v0.74.1: two extras that cost a little graphics memory, so each is only switched on when the fit check
            # still leaves room after it. A second lane for quick side jobs, and reading in bigger bites.
            from . import reuse, tuneup
            help_text = await asyncio.to_thread(_engine_help)
            lane: list[str] = []
            self.lanes, self.bites = 1, 0
            extras_ok = (extras and gpu_layers is None and not cpu_moe and not force and plan["budget_mb"] > 0
                         and not extras_off(model_id))
            # v1.0.4: why there is no second lane, in plain words, for the project check and the speed card
            self.lane_why = ("this model's engine failed to start with the second lane lately (tried again later)"
                             if extras_off(model_id) else
                             "it was switched off for this load" if not extras else
                             "the model is loaded partly by hand" if gpu_layers is not None or force else
                             "part of the model sits in normal memory" if cpu_moe else
                             "couldn't read the graphics card's free memory" if plan["budget_mb"] <= 0 else "")
            if extras_ok:
                info = model_info(model)
                room = plan["budget_mb"] - plan["need_mb"]
                kvb = info.get("kv_bytes_per_token") or None
                lane_mb = (fit.estimate_mb(0, ctx + reuse.LANE_ROOM, kvb, kv_cache)
                           - fit.estimate_mb(0, ctx, kvb, kv_cache)) if kvb else 10 ** 9
                lane = reuse.lane_args(help_text, ctx, int(info.get("context_length") or 0))
                if lane and room - lane_mb >= EXTRAS_MARGIN_MB:
                    self.lanes, room = 2, room - lane_mb
                    self.est_mb += lane_mb
                else:
                    if not lane:
                        self.lane_why = ("the side lane setting is off, the chat memory is too small, or the engine "
                                         "can't run two lanes")
                    elif not kvb:
                        self.lane_why = "the model's file doesn't say how much memory a second lane needs"
                    else:
                        self.lane_why = (f"no room on the graphics card: the second lane needs about {lane_mb} MB "
                                         f"plus {EXTRAS_MARGIN_MB} MB spare, {max(room, 0)} MB was left")
                    lane = []
                if (db.get_setting("big_bites", True) and tuneup.bites_wanted(model_id)
                        and room - BITES_MB >= EXTRAS_MARGIN_MB):
                    self.bites = BITES
                    self.est_mb += BITES_MB
            self.extras_mb = self.est_mb - plan["need_mb"] if gpu_layers is None else 0
            self.cache_ram_mb = await asyncio.to_thread(cache_ram_mb)
            args = [
                config.LLAMA_SERVER_BIN, "-m", str(path),
                "--host", "127.0.0.1", "--port", str(config.LLAMA_PORT),
                "-c", str(ctx + (reuse.LANE_ROOM if self.lanes == 2 else 0)),
                "-ngl", str(999 if gpu_layers is None else gpu_layers),
                *(lane or ["--parallel", "1"]), "--jinja", "--no-webui",
                "--cache-ram", str(self.cache_ram_mb),  # cap the prompt cache in system RAM so Windows stays snappy
            ]
            if self.bites:
                args += ["-b", str(self.bites), "-ub", str(self.bites)]
            args += await asyncio.to_thread(fit_off_args)
            lazy = int(model_info(model).get("lazy_bytes") or 0)
            read_ok = model_id not in (db.get_setting(LAZY_MAPPED, {}) or {})
            read = read_mode(help_text, model_id, [path]) if host.WINDOWS else "none"
            from . import warm as warm_mod
            cold = not (host.WINDOWS and warm_mod.preloader.cached_share(path) >= 0.5)
            load_args, self.mapped, self.read_in = file_args(lazy, help_text, host.WINDOWS, read_ok, read)
            args += load_args
            self.direct = "dio" in load_args
            self.read_kind = read if (self.read_in or not lazy) and host.WINDOWS and cold and "--load-mode" in args else ""
            if cpu_moe:
                args += ["--n-cpu-moe", str(cpu_moe)]
                args += moe_cache_args(moe_cache, help_text)
            if kv_cache != "f16":  # a quantized V cache needs flash attention
                args += ["-ctk", kv_cache, "-ctv", kv_cache, "-fa", "on"]
            # Pictures and the speed-up don't mix in every engine build, so a model that reads pictures runs without it.
            self.spec = speed_mode(model) if fast and not mmproj else ""
            args += SPEC_ARGS.get(self.spec, [])
            draft = tuneup.draft_args(model_id, self.spec, help_text)  # v0.74.2: measured on this PC by the tune-up
            self.draft_n = int(draft[1]) if draft else None
            args += draft
            self.vision = bool(mmproj)
            if mmproj:
                args += ["--mmproj", str(mmproj)]
            from . import faster  # v0.57.0: lets a long chat's reading be saved and loaded again after a swap
            args += faster.kv_args(await asyncio.to_thread(_engine_help))
            # v0.51.1: what the card holds before the engine starts, to measure what this model really uses
            g0 = await asyncio.to_thread(gpu.status, 0)
            used_before = int(g0.get("used_mb") or 0) if g0.get("available") else -1
            log = open(self._log_path, "w")  # noqa: SIM115 - handed to the child process
            log.write("$ " + " ".join(args) + "\n")
            log.flush()
            try:
                self.proc = await asyncio.create_subprocess_exec(
                    *args, stdout=log, stderr=asyncio.subprocess.STDOUT, **host.spawn_kwargs(),
                    cwd=os.path.dirname(config.LLAMA_SERVER_BIN) or None, env=config.engine_env(),
                )
            except OSError as e:
                self.state, self.error = "error", f"Couldn't start the chat engine: {e}"
                raise LoadError(self.error) from e
            finally:
                log.close()
            self.started_at = time.time()
            self.disk_shared = disk_busy()
            proc = self.proc

        trimmer = asyncio.create_task(self._trim_while_loading(proc)) if self.mapped else None
        try:
            ok = await self._wait_ready(proc, timeout=900)
        finally:
            if trimmer:
                trimmer.cancel()
        if ok and self.mapped:
            await asyncio.to_thread(host.trim_memory, proc.pid)
        gpu.invalidate()
        if self.proc is not proc:
            # Another model was picked, or Unload was pressed, while this one was still loading. Leave that alone.
            raise LoadError(f"Stopped loading {model['name']} because something else was asked for.",
                            code="superseded")
        if not ok and self.draft_n and self.proc is proc:
            # v0.74.2: the engine didn't start with the tune-up's guess-ahead setting: forget it and start normally.
            from . import tuneup
            tuneup.drop_draft(model_id)
            return await self.load(model_id, asked_ctx, gpu_layers, force, shrink, fast=fast, vision=vision,
                                   extras=extras)
        if not ok and (self.lanes == 2 or self.bites) and self.proc is proc:
            # v0.74.1: the engine didn't start with the second lane or the bigger bites: load it the plain way and
            # remember, so this model doesn't try them again.
            off = dict(db.get_setting(EXTRAS_OFF, {}) or {})
            was = off.get(model_id)
            off[model_id] = {"at": time.time(), "n": (int(was.get("n") or 0) if isinstance(was, dict) else 0) + 1}
            db.set_setting(EXTRAS_OFF, off)
            return await self.load(model_id, asked_ctx, gpu_layers, force, shrink, fast=fast, vision=vision,
                                   extras=False)
        if not ok and self.spec and self.proc is proc:
            # The speed-up isn't supported for this model (or this engine build): load it the normal way and
            # remember, so the next load doesn't try again.
            off = set(db.get_setting("spec_off_models", []) or [])
            off.add(model_id)
            db.set_setting("spec_off_models", sorted(off))  # kept for older versions and the Settings reset
            timed = dict(db.get_setting(SPEC_OFF, {}) or {})
            was = timed.get(model_id)
            timed[model_id] = {"at": time.time(), "n": (int(was.get("n") or 0) if isinstance(was, dict) else 0) + 1}
            db.set_setting(SPEC_OFF, timed)
            return await self.load(model_id, asked_ctx, gpu_layers, force, shrink, fast=False, vision=vision,
                                   extras=extras)
        if not ok and self.direct and self.proc is proc:
            # v0.90.3: the engine didn't start reading straight from the drive: use the usual read, and remember.
            off = dict(db.get_setting(DIO_OFF, {}) or {})
            off[model_id] = True
            db.set_setting(DIO_OFF, off)
            return await self.load(model_id, asked_ctx, gpu_layers, force, shrink, fast=fast, vision=vision,
                                   extras=extras)
        if not ok and self.read_in and self.proc is proc:
            # v0.78.3: the engine didn't start with the model read in: map the whole file like before, and remember.
            off = dict(db.get_setting(LAZY_MAPPED, {}) or {})
            off[model_id] = True
            db.set_setting(LAZY_MAPPED, off)
            return await self.load(model_id, asked_ctx, gpu_layers, force, shrink, fast=fast, vision=vision,
                                   extras=extras)
        if not ok and host.DESKTOP and self.proc is proc:
            # v0.92.0 (batch 18, 9): a new chat engine on trial couldn't load the model: put the one that worked back
            # and load again with it
            from . import desktop
            if desktop.on_trial():
                await self.unload()
                if await asyncio.to_thread(desktop.roll_back):
                    return await self.load(model_id, asked_ctx, gpu_layers, force, shrink, fast=fast, vision=vision,
                                           extras=extras)
        if not ok:
            tail = self._log_tail()
            await self.unload()
            self.state = "error"
            # v0.83.6: a short reason on top; the engine's own log goes in "details" (a scrollable box you can copy)
            reason, code = load_reason(model["name"], tail)
            self.error = reason + "\n" + tail
            raise LoadError(reason, code=code, details={"log": tail})
        self.state = "ready"
        if host.DESKTOP:  # v0.92.0 a model loaded with a new chat engine: it passed its trial
            from . import desktop
            if desktop.on_trial():
                await asyncio.to_thread(desktop.trial_passed)
        if self.read_kind and self.started_at and not self.disk_shared and not disk_busy():
            note_read_time(model_id, self.read_kind, time.time() - self.started_at)
        from . import faster
        faster.loaded()  # v0.57.0: the first reply may pick up a saved long chat
        self.load_seconds = round(time.time() - t0, 1)  # includes closing the old model
        from . import speedwatch
        if not self.disk_shared:  # v0.96.2: a load slowed by Burrow's own downloads doesn't count
            speedwatch.note_load(model_id, self.load_seconds)  # v0.58.0: real load time on this PC
        # Remember what you asked for, not what was squeezed in, so a roomier GPU next time gets the full size.
        db.set_setting("last_model", {"model_id": model_id, "ctx": asked_ctx, "gpu_layers": gpu_layers})
        reuse.forget_engine()
        reuse.set_model(model_id)
        self.last_load = {"ctx": asked_ctx, "gpu_layers": gpu_layers, "force": force, "shrink": shrink, "fast": fast,
                          "vision": vision, "extras": extras}
        from . import tuneup
        config.background(tuneup.check_levels(self.base_url, model_id))  # v0.74.2: can this model think a little?
        if used_before >= 0 and gpu_layers is None and not cpu_moe:
            await self._measure(model, used_before, ctx, kv_cache, asked_ctx)
        return self.status()

    async def _trim_while_loading(self, proc: asyncio.subprocess.Process) -> None:
        """v0.52.1: while a mapped model loads on Windows, give the pages already copied to the graphics card back every
        couple of seconds. Without this, Qwen4 filled almost all 32 GB of RAM while loading and took 47 s."""
        while self.proc is proc and proc.returncode is None:
            await asyncio.sleep(TRIM_EVERY)
            await asyncio.to_thread(host.trim_memory, proc.pid)

    def trim_ram(self) -> bool:
        """The RAM watchdog calls this when free RAM runs low: give back the mapped model pages nothing is using."""
        if not self.mapped or not self.proc or self.proc.returncode is not None or self.state not in ("loading", "ready"):
            return False
        return host.trim_memory(self.proc.pid)

    async def _measure(self, model: dict[str, Any], used_before: int, ctx: int, kv_cache: str, asked_ctx: int) -> None:
        """v0.51.1: Burrow's sums are careful guesses. After a load, read what the model really takes on the graphics
        card, so the next fit check (and the chat memory size) uses the real number instead. Never raises."""
        try:
            await asyncio.sleep(1.0)  # let the engine finish setting up its working memory
            g = await asyncio.to_thread(gpu.status, 0)
            if not g.get("available"):
                return
            used = int(g.get("used_mb") or 0) - used_before - int(getattr(self, "extras_mb", 0) or 0)
            info = model_info(model)
            est = fit.estimate_mb(card_bytes(model), ctx, info.get("kv_bytes_per_token") or None, kv_cache)
            if used <= 0 or used > est * 2:
                return  # something else changed on the card at the same time: not a trustworthy reading
            vision = bool(model.get("_vision"))
            remember_measured(model["id"], vision, ctx, kv_cache, est, used)
            if ctx < asked_ctx and used < est:
                self.fit_note = (self.fit_note + " " if self.fit_note else "") + (
                    f"It really uses less than Burrow guessed, so the next time it loads it gets more chat memory.")
            from . import autopilot  # late import: autopilot imports this module
            await asyncio.to_thread(autopilot.tune, {k: v for k, v in model.items() if not k.startswith("_")})
        except Exception:  # noqa: BLE001 - a missed reading only means the careful guess is used
            return

    async def _wait_ready(self, proc: asyncio.subprocess.Process | None, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=3) as client:
            while time.monotonic() < deadline:
                if proc is None or self.proc is not proc or proc.returncode is not None:
                    return False
                try:
                    r = await client.get(self.base_url + "/health")
                    if r.status_code == 200:
                        return True
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.5)
        return False

    async def _stop(self) -> None:
        if self.state == "ready" and self.proc and self.proc.returncode is None:
            from . import faster  # v0.57.0: keep what it read of the last long chat, for an instant return
            try:
                await faster.save_before_stop(self.base_url, self.model_id, self.ctx, self.kv_cache)
            except Exception:  # noqa: BLE001 - a save is only a nice-to-have
                pass
        proc, self.proc = self.proc, None
        if proc and proc.returncode is None:
            await host.stop_tree(proc, 10)
        self.state, self.model_id, self.model_name, self.est_mb = "idle", None, None, 0
        self.kv_cache, self.fit_note = "f16", ""
        self.spec, self.vision, self.mapped, self.read_in, self.direct = "", False, False, False, False
        self.lanes, self.bites, self.draft_n = 1, 0, None
        from . import reuse
        reuse.forget_engine()
        reuse.set_model(None)
        gpu.invalidate()

    async def unload(self) -> dict[str, Any]:
        async with self._lock:
            await self._stop()
            self.error = ""
        return self.status()

    # ---------- chat ----------

    async def chat_stream(self, messages: list[dict[str, str]], params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        from . import faster
        if not (params.get("lane") == "side" and self.lanes == 2):  # v1.0.4: the side lane runs beside your reply
            await faster.wait_your_turn()  # v0.57.0: you go first: background writing waits for your reply
        self.active += 1  # a reply is being written: the swapper waits for 0 before it unloads the model
        try:
            if self.state != "ready":
                raise LoadError("No chat model is loaded. Pick one from the menu at the top.", code="not_loaded")
            body: dict[str, Any] = {"messages": messages, "stream": True}
            for key in ("temperature", "top_p", "max_tokens", "min_p", "repeat_penalty", "top_k", "presence_penalty"):
                if params.get(key) is not None:
                    body[key] = params[key]
            if params.get("think") is False:  # "Think first" off: ask the chat template to skip the thinking step
                body["chat_template_kwargs"] = {"enable_thinking": False}
            elif params.get("think_level"):  # v0.74.2: think a little or a lot (only models checked as safe)
                from . import tuneup
                if tuneup.levels_ok(self.model_id):
                    body["chat_template_kwargs"] = {"reasoning_effort": params["think_level"]}
            for k, v in (params.get("extra") or {}).items():
                body[k] = v
            from . import reuse
            slot = (0 if params.get("lane") == "main" and self.lanes == 2 else
                    1 if params.get("lane") == "side" and self.lanes == 2 else reuse.slot_for(self.lanes, body))
            if slot is not None and "id_slot" not in body:
                body["id_slot"] = slot
            finished = wrote = False
            try:
                async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=httpx.Timeout(None, connect=5)) as client:
                    async with client.stream("POST", self.base_url + "/v1/chat/completions", json=body) as r:
                        if r.status_code != 200:
                            text = (await r.aread()).decode(errors="replace")
                            full = ctx_full(text)
                            if full:
                                if full.details.get("busy"):
                                    await self.free_side_lane()
                                raise full
                            if r.status_code == 503 and "loading" in text.lower():  # v0.91.2 restarting right now
                                raise LoadError("The chat engine is still starting up.", code="loading")
                            raise LoadError(f"The chat engine returned an error: {text[:500]}", code="engine_error")
                        async for line in r.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                finished = True
                                break
                            try:
                                chunk = json.loads(data)
                            except json.JSONDecodeError:
                                continue
                            if isinstance(chunk, dict) and chunk.get("error"):
                                # v0.90.7: the engine stopped this reply part-way with an error. It used to be
                                # skipped, so the reply just ended (or a later step showed a raw error).
                                text = json.dumps(chunk)
                                full = ctx_full(text)
                                await self.free_side_lane()
                                if full and wrote:
                                    finished = True  # keep what was written; the chat offers Continue
                                    yield {"type": "finish", "reason": "length"}
                                    break
                                if full:
                                    raise full
                                raise LoadError(f"The chat engine returned an error: {text[:500]}", code="engine_error")
                            for choice in chunk.get("choices", []):
                                if choice.get("finish_reason"):
                                    finished = True
                                    yield {"type": "finish", "reason": choice["finish_reason"]}
                                delta = choice.get("delta") or {}
                                if delta.get("reasoning_content"):
                                    yield {"type": "reasoning", "text": delta["reasoning_content"]}
                                if delta.get("content"):
                                    wrote = True
                                    yield {"type": "content", "text": delta["content"]}
                            if chunk.get("timings"):
                                yield {"type": "timings", "timings": chunk["timings"]}
            except httpx.TransportError as e:
                if await self._crashed():
                    raise LoadError(CRASHED + self._log_tail(6), code="engine_crashed") from e
                raise LoadError(f"Lost the connection to the chat engine ({e.__class__.__name__}). Try again.",
                                code="lost") from e
            if not finished and await self._crashed():
                raise LoadError(CRASHED + self._log_tail(6), code="engine_crashed")
        finally:
            self.active -= 1

    async def complete_tools(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], params: dict[str, Any],
                             on_text: Any = None) -> dict[str, Any]:
        """One reply that may call tools (the coding helper). Streams, so Stop cancels it at once; returns
        {"content", "reasoning", "tool_calls": [{"id", "name", "arguments", "problems", "fixed"}], "finish"}.
        v0.92.0 (batch 18, 6): every call is repaired and checked against its tool (toolfix), and a reply the engine
        refused because a call couldn't be read is tried once more, steadier (one call, low temperature)."""
        from . import toolfix
        try:
            reply = await self._complete_tools_once(messages, tools, params, on_text)
        except LoadError as e:
            if not toolfix.is_parse_error(str(e)):
                raise
            steady = {**params, "many": False, "temperature": min(float(params.get("temperature") or 0.2), 0.1)}
            reply = await self._complete_tools_once(messages, tools, steady, on_text)
            reply["retried"] = True
        reply["tool_calls"] = toolfix.fix_calls(reply.get("tool_calls") or [], tools)
        return reply

    async def _complete_tools_once(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                                   params: dict[str, Any], on_text: Any = None) -> dict[str, Any]:
        # v0.74.2: callers that can handle several steps in one reply ask for them with "many"
        params = {**params, "extra": {**(params.get("extra") or {}), "tools": tools,
                                      "parallel_tool_calls": bool(params.get("many"))}}
        content: list[str] = []
        reasoning: list[str] = []
        finish = ""
        calls: dict[int, dict[str, Any]] = {}
        self.active += 1
        try:
            if self.state != "ready":
                raise LoadError("No chat model is loaded.", code="not_loaded")
            body: dict[str, Any] = {"messages": messages, "stream": True}
            for key in ("temperature", "top_p", "max_tokens", "min_p", "top_k", "repeat_penalty", "presence_penalty"):
                if params.get(key) is not None:
                    body[key] = params[key]
            if params.get("think") is False:
                body["chat_template_kwargs"] = {"enable_thinking": False}
            body.update(params["extra"])
            from . import reuse
            slot = reuse.slot_for(self.lanes, body)
            if slot is not None and "id_slot" not in body:
                body["id_slot"] = slot
            try:
                async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=httpx.Timeout(None, connect=5)) as client:
                    async with client.stream("POST", self.base_url + "/v1/chat/completions", json=body) as r:
                        if r.status_code != 200:
                            text = (await r.aread()).decode(errors="replace")
                            full = ctx_full(text)
                            if full:
                                if full.details.get("busy"):
                                    await self.free_side_lane()
                                raise full
                            if r.status_code == 503 and "loading" in text.lower():  # v0.91.2 restarting right now
                                raise LoadError("The chat engine is still starting up.", code="loading")
                            code = "no_tools" if "tool" in text.lower() else "engine_error"
                            raise LoadError(f"The chat engine returned an error: {text[:500]}", code=code)
                        async for line in r.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                            except json.JSONDecodeError:
                                continue
                            if isinstance(chunk, dict) and chunk.get("error"):  # v0.90.7: stopped part-way
                                text = json.dumps(chunk)
                                full = ctx_full(text)
                                await self.free_side_lane()
                                if full and (content or calls):
                                    finish = "length"
                                    break
                                if full:
                                    raise full
                                raise LoadError(f"The chat engine returned an error: {text[:500]}", code="engine_error")
                            for choice in chunk.get("choices", []):
                                if choice.get("finish_reason"):
                                    finish = choice["finish_reason"]
                                delta = choice.get("delta") or {}
                                if delta.get("reasoning_content"):
                                    reasoning.append(delta["reasoning_content"])
                                    if on_text:
                                        on_text("reasoning", delta["reasoning_content"])
                                if delta.get("content"):
                                    content.append(delta["content"])
                                    if on_text:
                                        on_text("content", delta["content"])
                                for tc in delta.get("tool_calls") or []:
                                    slot = calls.setdefault(int(tc.get("index", len(calls))),
                                                            {"id": "", "name": "", "arguments": ""})
                                    slot["id"] = tc.get("id") or slot["id"]
                                    fn = tc.get("function") or {}
                                    slot["name"] += fn.get("name") or ""
                                    slot["arguments"] += fn.get("arguments") or ""
                                    if on_text:
                                        on_text("tool", fn.get("arguments") or "")
            except httpx.TransportError as e:
                if await self._crashed():
                    raise LoadError(CRASHED + self._log_tail(6), code="engine_crashed") from e
                raise LoadError(f"Lost the connection to the chat engine ({e.__class__.__name__}).",
                                code="lost") from e
        finally:
            self.active -= 1
        out_calls = []
        for i in sorted(calls):
            c = calls[i]
            out_calls.append({"id": c["id"] or f"call_{i}_{int(time.time() * 1000) % 100000}", "name": c["name"].strip(),
                              "arguments": c["arguments"]})
        return {"content": "".join(content), "reasoning": "".join(reasoning), "tool_calls": out_calls, "finish": finish}

    async def free_side_lane(self) -> None:
        """v0.90.7: with two lanes the engine's memory is shared, and the side lane keeps its last job's text there.
        When a reply runs out of free memory, clear that lane (best effort) so trying again has the full room."""
        if self.lanes < 2 or self.state != "ready":
            return
        from . import goals  # late import
        if 1 in goals._active.values():  # v0.91.4 a thread is writing in that lane: never wipe its work mid-step
            return
        try:
            async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=5) as c:
                await c.post(self.base_url + "/slots/1", params={"action": "erase"})
        except Exception:  # noqa: BLE001 - an engine without the slots endpoint just tries again as it is
            pass

    async def wait_ready(self, wait: float = 300.0) -> bool:
        """v0.91.2 the engine was restarting (503 "Loading model", or the connection dropped as it stopped): wait for
        it to be ready again. True when it is."""
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if self.state == "ready" and self.proc is not None and self.proc.returncode is None:
                return True
            if self.state not in ("loading", "ready"):
                return False
            await asyncio.sleep(0.5)
        return False

    async def _crashed(self) -> bool:
        """Did the engine die? (Waits a moment, so a crash that just happened shows up with its log.)"""
        for _ in range(10):
            if self.proc is None:  # unloaded on purpose
                return False
            if self.proc.returncode is not None:
                return True
            await asyncio.sleep(0.1)
        return False

    async def shutdown(self) -> None:
        await self._stop()


manager = LlamaManager()

