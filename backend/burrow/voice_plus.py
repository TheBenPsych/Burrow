"""Voices with feeling (v0.36.0): read aloud and audiobooks with emotion, and voices copied from a short clip.

Qwen3-TTS 1.7B (Apache 2.0): "CustomVoice" has 9 voices that follow a style instruction ("whispering softly",
"shouting angrily"); "Base" copies a voice from a 3 to 20 second clip. It runs on the graphics card in a small worker
process (the picture engine's Python, which has PyTorch with CUDA; the extra libraries go in their own folder so the
picture engine is never changed). About 6 GB of VRAM while it's on; it switches itself off after 2 quiet minutes and
before any picture, clip or edit.

- Read aloud: only when it fits beside the chat model right now. Otherwise the normal (Kokoro, CPU) voice reads, so
  reading never pushes the chat model out.
- Audiobooks: the whole story to one MP3. With feeling, the chat model is put away while it records (like pictures);
  with the normal voice, everything stays on the processor.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, db, gpu, hf, host, voice

router = APIRouter()

ROOT = config.MODELS_DIR / "voice" / "qwen3-tts"
LIB_DIR = ROOT / "lib"
REPOS = {"custom": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", "base": "Qwen/Qwen3-TTS-12Hz-1.7B-Base"}
SAMPLES_DIR = config.DATA_DIR / "voice-samples"
BOOKS_DIR = config.DATA_DIR / "audiobooks"
PACKAGE = "qwen-tts"
SPEAKERS = {"Ryan": "English, man", "Aiden": "English, man", "Vivian": "woman", "Serena": "woman",
            "Ono_Anna": "Japanese, woman", "Sohee": "Korean, woman", "Dylan": "man", "Eric": "man", "Uncle_Fu": "older man"}
LABEL = "Voice with feeling"
NEED_MB, MIN_MB = 7000, 5500
IDLE_STOP_S = 120
SIZE_MB = 8200  # both models, about 3.9 GB each, plus the libraries
MAX_SAMPLE = 8 * 1024 * 1024

FEELINGS = [
    (re.compile(r"\bwhisper", re.I), "Whispering softly, close and quiet."),
    (re.compile(r"\b(shout|yell|scream|roar|bellow)", re.I), "Shouting, loud and intense."),
    (re.compile(r"\b(sob|cried|crying|tears|weep)", re.I), "Sad, the voice breaking with tears."),
    (re.compile(r"\b(laugh|giggl|chuckl)", re.I), "Laughing, warm and amused."),
    (re.compile(r"\b(furious|snarl|growl|angr)", re.I), "Angry and tense."),
    (re.compile(r"\b(terrified|trembl|scared|afraid)", re.I), "Frightened, the voice shaking."),
    # v1.2.1 (batch 27, 8) more moods
    (re.compile(r"\b(murmur|mutter|softly|gently|tender)", re.I), "Soft and tender, close and warm."),
    (re.compile(r"\b(snapp|hiss|spat|sneer)", re.I), "Sharp and cold, clipped words."),
    (re.compile(r"\b(stammer|stutter|nervous|hesitat)", re.I), "Nervous and unsure, small pauses."),
    (re.compile(r"\b(grinn|beam|cheer|delight|joy)", re.I), "Happy and bright."),
    (re.compile(r"\b(yawn|sleepy|drows)", re.I), "Sleepy and slow."),
]
MOODS = {  # v1.2.1 a mood word from the chat model -> how the voice reads it
    "calm": "Calm and steady.", "angry": "Angry and tense.", "furious": "Furious, loud and sharp.",
    "whisper": "Whispering softly, close and quiet.", "sad": "Sad, the voice breaking a little.",
    "happy": "Happy and bright.", "excited": "Excited and full of energy.", "scared": "Frightened, the voice shaking.",
    "tender": "Soft and tender, close and warm.", "nervous": "Nervous and unsure, small pauses.",
    "cold": "Cold and flat.", "teasing": "Playful and teasing.", "shout": "Shouting, loud and intense.",
    "tired": "Tired and slow.", "proud": "Proud and confident.", "worried": "Worried, a little tight.",
}
AUTO_VOICES = "auto_character_voices"
WOMEN = ["Vivian", "Serena", "Sohee", "Ono_Anna"]
MEN = ["Ryan", "Aiden", "Dylan", "Eric", "Uncle_Fu"]

WORKER = '"""Voices with feeling: a small worker that runs Qwen3-TTS on the graphics card (v0.36.0).\n\nStarted by voice_plus.py with the picture engine\'s Python (it already has PyTorch with CUDA); the extra libraries live\nin their own folder (argv[1]) so the picture engine itself is never changed. One JSON request per line on stdin, one\nJSON answer per line on stdout:\n\n  {"op": "say", "model": "custom" | "base", "text": ..., "speaker": ..., "instruct": ..., "ref_audio": path,\n   "ref_text": ..., "out": path.wav}  ->  {"ok": true, "seconds": 3.2}  or  {"ok": false, "error": "..."}\n  {"op": "quit"}\n\nModels are loaded the first time they are asked for, from local folders (argv[2] = custom, argv[3] = base).\n"""\n\nfrom __future__ import annotations\n\nimport json\nimport os\nimport sys\n\n\ndef main() -> None:\n    lib, custom_dir, base_dir = sys.argv[1], sys.argv[2], sys.argv[3]\n    sys.path.insert(0, lib)\n    import soundfile as sf  # noqa: E402\n    import torch  # noqa: E402\n    from qwen_tts import Qwen3TTSModel  # noqa: E402\n\n    models: dict[str, object] = {}\n    clones: dict[str, object] = {}\n\n    def model(kind: str):  # noqa: ANN202\n        if kind not in models:\n            for other in list(models):  # one model on the card at a time keeps it small\n                del models[other]\n                clones.clear()\n                torch.cuda.empty_cache()\n            models[kind] = Qwen3TTSModel.from_pretrained(custom_dir if kind == "custom" else base_dir,\n                                                         device_map="cuda:0", dtype=torch.bfloat16)\n        return models[kind]\n\n    print(json.dumps({"ready": True}), flush=True)\n    for line in sys.stdin:\n        try:\n            req = json.loads(line)\n        except ValueError:\n            continue\n        if req.get("op") == "quit":\n            break\n        try:\n            if req.get("model") == "base":\n                m = model("base")\n                key = req["ref_audio"]\n                if key not in clones:\n                    clones[key] = m.create_voice_clone_prompt(ref_audio=req["ref_audio"], ref_text=req.get("ref_text") or None,\n                                                              x_vector_only_mode=not req.get("ref_text"))\n                wavs, sr = m.generate_voice_clone(text=req["text"], language=req.get("language") or "Auto",\n                                                  voice_clone_prompt=clones[key])\n            else:\n                m = model("custom")\n                kw = {"instruct": req["instruct"]} if req.get("instruct") else {}\n                wavs, sr = m.generate_custom_voice(text=req["text"], language=req.get("language") or "Auto",\n                                                   speaker=req.get("speaker") or "Ryan", **kw)\n            sf.write(req["out"], wavs[0], sr)\n            print(json.dumps({"ok": True, "seconds": round(len(wavs[0]) / sr, 2), "rate": sr}), flush=True)\n        except Exception as e:  # noqa: BLE001 - reported back, the worker keeps going\n            print(json.dumps({"ok": False, "error": f"{e.__class__.__name__}: {e}"[:500]}), flush=True)\n\n\nif __name__ == "__main__":\n    main()\n'

_install: dict[str, Any] = {"state": "idle", "step": "", "done": 0, "total": 0, "error": ""}


def feeling_for(text: str) -> str:
    """A style instruction for one passage, from its own words."""
    for rx, how in FEELINGS:
        if rx.search(text):
            return how
    if text.count("!") >= 2:
        return "Excited and full of energy."
    return ""


ENGINE_NOTE = "engine.txt"  # v1.0.4: which picture engine Python the parts in LIB_DIR were installed for


def engine_python() -> str:
    """The picture engine's Python and PyTorch line, e.g. "python313+cu13". Parts built for another Python don't load,
    so when the picture engine changes (v1.0.4 CUDA 13 build) the voice parts are installed again."""
    folder = Path(config.COMFY_PYTHON).parent
    names = sorted(p.stem.lower() for p in folder.glob("python3*.dll")) or sorted(
        p.name.lower() for p in folder.glob("python3*") if p.is_file())
    from . import desktop
    try:
        cuda = desktop.pictures_cuda(folder.parent)
    except Exception:  # noqa: BLE001
        cuda = ""
    return "+".join(x for x in ((names[-1] if names else ""), (f"cu{cuda}" if cuda else "")) if x)


def libs_ok() -> bool:
    if not (LIB_DIR / "qwen_tts").exists():
        return False
    try:
        note = (LIB_DIR / ENGINE_NOTE).read_text().strip()
    except OSError:
        return True  # installed before v1.0.4: assume it matches
    return not note or note == engine_python()


def installed() -> bool:
    return libs_ok() and all((ROOT / k / "config.json").exists() for k in REPOS)


def status() -> dict[str, Any]:
    return {"installed": installed(), "running": engine.running(), "install": dict(_install),
            "speakers": [{"id": k, "about": v} for k, v in SPEAKERS.items()], "size_mb": SIZE_MB,
            "need_mb": NEED_MB, "picture_engine": Path(config.COMFY_PYTHON).exists()}


# ---------------- install ----------------

def _pip(args: list[str], timeout: float = 1800) -> subprocess.CompletedProcess[str]:
    return subprocess.run([config.COMFY_PYTHON, "-m", "pip", *args], capture_output=True, text=True, timeout=timeout,
                          check=False, **host.no_window())


def _install_libs() -> None:
    """Find what qwen-tts needs beyond what the picture engine already has, and put only that in LIB_DIR. PyTorch
    is pinned to the picture engine's own copy, so it is never downloaded again or changed."""
    frz = _pip(["freeze"], 120)
    pins = [ln for ln in frz.stdout.splitlines() if re.match(r"(?i)^(torch|torchvision|torchaudio)==", ln)]
    with tempfile.TemporaryDirectory() as tmp:
        cons, report = Path(tmp) / "pins.txt", Path(tmp) / "report.json"
        cons.write_text("\n".join(pins) + "\n")
        r = _pip(["install", "--dry-run", "--quiet", "--report", str(report), "-c", str(cons), PACKAGE])
        if r.returncode != 0 or not report.exists():
            raise RuntimeError("Couldn't work out what the voice model needs: " + (r.stderr or r.stdout)[-400:])
        wanted = [f"{i['metadata']['name']}=={i['metadata']['version']}"
                  for i in json.loads(report.read_text()).get("install", [])]
    if not wanted:
        raise RuntimeError("The voice model's package wasn't found.")
    LIB_DIR.mkdir(parents=True, exist_ok=True)
    r = _pip(["install", "--quiet", "--no-deps", "--upgrade", "--target", str(LIB_DIR), *wanted])
    if r.returncode != 0:
        raise RuntimeError("Installing the voice model's parts failed: " + (r.stderr or r.stdout)[-400:])
    (LIB_DIR / ENGINE_NOTE).write_text(engine_python())


async def _do_install() -> None:
    _install.update(state="working", step="Getting the voice engine's parts…", done=0, total=0, error="")
    try:
        if not Path(config.COMFY_PYTHON).exists():
            raise RuntimeError("Set up the picture engine first (it brings what the voice model runs on).")
        if not libs_ok():
            if LIB_DIR.exists():  # parts for an older picture engine: start clean
                from .desktop import remove_tree
                await asyncio.to_thread(remove_tree, LIB_DIR)
            await asyncio.to_thread(_install_libs)
        files = []
        for key, repo in REPOS.items():
            tree = await hf.repo_tree(repo)
            files += [(key, repo, f["path"], int(f.get("size") or 0)) for f in tree
                      if f.get("type") == "file" and not f["path"].startswith(".") and f["path"].lower() != "readme.md"]
        _install.update(step="Downloading the voices (about 8 GB)…", total=sum(s for *_, s in files))
        async with hf.client(auth=False, timeout=httpx.Timeout(60, connect=20)) as c:
            for key, repo, path, size in files:
                dest = ROOT / key / path
                if dest.exists():
                    _install["done"] += size
                    continue
                await voice._fetch(c, f"/{repo}/resolve/main/{path}", dest, _install)
        _install.update(state="done", step="Ready")
    except Exception as e:  # noqa: BLE001
        _install.update(state="error", step="", error=f"{e} Press Get it again: downloads carry on where they stopped.")


# ---------------- the worker ----------------

class NoRoom(RuntimeError):
    pass


class Engine:
    def __init__(self) -> None:
        self.proc: asyncio.subprocess.Process | None = None
        self.lock = asyncio.Lock()
        self.last_used = 0.0
        self._idle: asyncio.Task[None] | None = None

    def running(self) -> bool:
        return bool(self.proc and self.proc.returncode is None)

    async def _free_mb(self) -> int:
        g = await asyncio.to_thread(gpu.status, 0)
        if not g.get("available"):
            return 0
        return int(g["total_mb"] - g["used_mb"] - config.VRAM_SAFETY_MB)

    async def ensure(self, swap: bool) -> None:
        if self.running():
            return
        if not installed():
            raise NoRoom("Voices with feeling aren't installed.")
        from . import hold
        if hold.busy():
            raise NoRoom(hold.message("voice"))
        if swap:
            from . import comfy
            from .vram import swapper
            await swapper.make_room_for_image(NEED_MB, MIN_MB, LABEL)
            # make_room_for_image leaves the picture engine's VRAM alone (pictures reuse it); the voice can't, so a
            # picture model still on the card after story pictures is moved to RAM first (v0.36.1)
            if await self._free_mb() < MIN_MB and comfy.manager.running() and not comfy.manager.busy:
                await comfy.manager.park()
            if await self._free_mb() < MIN_MB:
                raise NoRoom("Not enough free VRAM for the voice with feeling right now (the picture engine or "
                             "another program is using it). Try again when pictures are done.")
        elif await self._free_mb() < NEED_MB:
            raise NoRoom("Not enough free VRAM beside the chat model right now.")
        script = ROOT / "worker.py"
        script.parent.mkdir(parents=True, exist_ok=True)
        if not script.exists() or script.read_text(encoding="utf-8") != WORKER:
            script.write_text(WORKER, encoding="utf-8")
        env = {**os.environ, "HF_HOME": str(ROOT / "hf-cache"), "PYTHONIOENCODING": "utf-8"}
        self.proc = await asyncio.create_subprocess_exec(
            config.COMFY_PYTHON, str(script), str(LIB_DIR), str(ROOT / "custom"), str(ROOT / "base"),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env=env, **host.spawn_kwargs())
        try:
            first = await asyncio.wait_for(self._read(), 180)
        except (asyncio.TimeoutError, RuntimeError) as e:
            await self.stop()
            raise NoRoom(f"The voice engine didn't start ({e}).") from e
        if not first.get("ready"):
            await self.stop()
            raise NoRoom("The voice engine didn't start.")
        gpu.invalidate()
        self.last_used = time.monotonic()
        if self._idle is None or self._idle.done():
            self._idle = asyncio.create_task(self._idle_stop())

    async def _read(self) -> dict[str, Any]:
        assert self.proc and self.proc.stdout
        while True:
            line = await self.proc.stdout.readline()
            if not line:
                raise RuntimeError("the voice engine stopped")
            try:
                return json.loads(line)
            except ValueError:
                continue  # a library printing to stdout

    async def say(self, req: dict[str, Any], swap: bool = False) -> dict[str, Any]:
        async with self.lock:
            await self.ensure(swap)
            assert self.proc and self.proc.stdin
            self.proc.stdin.write((json.dumps(req) + "\n").encode())
            await self.proc.stdin.drain()
            try:
                out = await asyncio.wait_for(self._read(), 600)
            except (asyncio.TimeoutError, RuntimeError) as e:
                await self.stop()
                raise RuntimeError(f"The voice engine stopped ({e}).") from e
            self.last_used = time.monotonic()
            if not out.get("ok"):
                raise RuntimeError(out.get("error") or "The voice engine failed.")
            return out

    async def _idle_stop(self) -> None:
        while self.running():
            await asyncio.sleep(15)
            if not self.lock.locked() and time.monotonic() - self.last_used > IDLE_STOP_S:
                await self.stop()

    async def stop(self) -> None:
        p, self.proc = self.proc, None
        if p and p.returncode is None:
            try:
                if p.stdin:
                    p.stdin.write(b'{"op": "quit"}\n')
                    await p.stdin.drain()
                await asyncio.wait_for(p.wait(), 10)
            except Exception:  # noqa: BLE001
                p.kill()
                await p.wait()
            gpu.invalidate()


engine = Engine()


def auto_voice(c: dict[str, Any]) -> dict[str, Any]:
    """v1.2.1 (batch 27, 8) a character with no voice gets one of their own, saved, so they always sound the same:
    a woman's or man's voice from their description (older, Japanese and Korean voices when it says so), one no other
    character has yet where possible, read in a style that fits their description."""
    text = f"{c.get('description') or ''} {c.get('look') or ''} {c.get('system_prompt') or ''}".lower()
    woman = bool(re.search(r"\b(she|her|woman|girl|female|lady|queen|princess|mother|wife|1girl)\b", text))
    man = bool(re.search(r"\b(he|him|his|man|boy|male|guy|king|prince|father|husband|1boy)\b", text))
    pool = WOMEN if woman and not man or (woman and text.count(" she ") >= text.count(" he ")) else MEN
    if "japan" in text and "Ono_Anna" in pool:
        pool = ["Ono_Anna"] + [x for x in pool if x != "Ono_Anna"]
    elif "korea" in text and "Sohee" in pool:
        pool = ["Sohee"] + [x for x in pool if x != "Sohee"]
    elif re.search(r"\b(old|elderly|grandfather|aged)\b", text) and pool is MEN:
        pool = ["Uncle_Fu"] + [x for x in pool if x != "Uncle_Fu"]
    taken = {((x.get("voice") or {}).get("feeling") or {}).get("speaker") for x in db.list_characters() if x["id"] != c["id"]}
    pick = next((x for x in pool if x not in taken), pool[0])
    words = re.findall(r"\b(calm|gentle|shy|bold|loud|cheerful|grumpy|cold|warm|sarcastic|playful|serious|kind|stern|"
                       r"confident|nervous|quiet|energetic|wise|cocky|soft-spoken|tough)\b", text)
    style = ("A " + ", ".join(dict.fromkeys(words[:3])) + " way of speaking.") if words else ""
    f = {"speaker": pick, "style": style, "auto": True}
    v = dict(c.get("voice") or {})
    v["feeling"] = f
    db.update_character(c["id"], {"voice": v})
    return f


def voice_of(character_id: str | None, feeling: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """A character's voice with feeling (or the one given, for "Try it"), or None (then the normal voice reads)."""
    c = db.get_character(character_id) if character_id and feeling is None else None
    f = feeling if feeling is not None else ((c or {}).get("voice") or {}).get("feeling") or {}
    if c and not f and db.get_setting(AUTO_VOICES, True) is not False:
        f = auto_voice(c)
    if f.get("sample") and not re.fullmatch(r"[0-9a-f]{16}\.wav", str(f["sample"])):
        return None
    if f.get("sample") and (SAMPLES_DIR / f["sample"]).exists():
        return {"model": "base", "ref_audio": str(SAMPLES_DIR / f["sample"]), "ref_text": f.get("sample_text") or ""}
    if f.get("speaker") in SPEAKERS:
        return {"model": "custom", "speaker": f["speaker"], "style": f.get("style") or ""}
    return None


def request_for(v: dict[str, Any], text: str, out: Path, mood: str = "") -> dict[str, Any]:
    req = {"op": "say", "text": text, "out": str(out), **{k: v[k] for k in ("model", "speaker", "ref_audio", "ref_text") if k in v}}
    if v["model"] == "custom":
        req["instruct"] = " ".join(x for x in (v.get("style") or "", mood or feeling_for(text)) if x).strip()
    return req


MOOD_ASK = ("Here are numbered lines from a story. For each line, give the mood it should be read in, as ONE word from "
            "this list: " + ", ".join(MOODS) + ". Reply with one line per number, like '3: angry'. Nothing else.")


def parse_moods(text: str, n: int) -> list[str]:
    out = [""] * n
    for m in re.finditer(r"(?m)^\s*(\d+)\s*[:.)-]\s*([A-Za-z]+)", re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)):
        i, word = int(m.group(1)) - 1, m.group(2).lower()
        if 0 <= i < n and word in MOODS:
            out[i] = MOODS[word]
    return out


async def moods_for(lines: list[str], batch: int = 25) -> list[str]:
    """v1.2.1 (batch 27, 8) how each line should be read, from the story itself (the chat model, or the helper, reads
    them in groups before recording starts). A line it can't place keeps the mood from its own words."""
    from . import helper, llm
    out: list[str] = []
    for k in range(0, len(lines), batch):
        part = lines[k:k + batch]
        msgs = [{"role": "user", "content": MOOD_ASK + "\n\n" + "\n".join(
            f"{i}: {ln.strip()[:300]}" for i, ln in enumerate(part, 1))}]
        got: list[str] = []
        try:
            async for ev in helper.quick(llm.manager.chat_stream)(msgs, {"think": False, "temperature": 0.2,
                                                                         "max_tokens": 12 * len(part)}):
                if ev.get("type") == "token":
                    got.append(ev.get("text") or "")
        except Exception:  # noqa: BLE001 - moods from each line's own words instead
            got = []
        moods = parse_moods("".join(got), len(part))
        out += [m or feeling_for(ln) for m, ln in zip(moods, part)]
    return out


async def speak(character_id: str | None, text: str, feeling: dict[str, Any] | None = None) -> bytes | None:
    """Read aloud with feeling when this character has such a voice and it fits beside the chat model; None = use
    the normal voice."""
    v = voice_of(character_id, feeling)
    if not v or not installed() or not db.get_setting("voice_feeling", True):
        return None
    fd, tmp = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        await engine.say(request_for(v, text[:1500], Path(tmp)))
        return Path(tmp).read_bytes()
    except (NoRoom, RuntimeError) as e:
        logging.info("Voice with feeling skipped: %s", e)
        return None
    finally:
        Path(tmp).unlink(missing_ok=True)


# ---------------- audiobooks ----------------

def chunks(text: str, limit: int = 380) -> list[str]:
    """Paragraphs, with long ones cut at sentence ends, so each piece reads naturally on its own."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = voice.speakable(para)
        if not para:
            continue
        cur = ""
        for sent in re.split(r"(?<=[.!?…])\s+", para):
            if cur and len(cur) + len(sent) + 1 > limit:
                out.append(cur)
                cur = sent
            else:
                cur = f"{cur} {sent}".strip()
        if cur:
            out.append(cur)
    return out


books: dict[str, dict[str, Any]] = {}


def book_on_gpu() -> bool:
    """An audiobook read with feeling is being recorded (it uses the graphics card)."""
    return any(b["state"] == "working" and b.get("feeling") for b in books.values())


docs: dict[str, tuple[str, str]] = {}  # v0.45.0 listen to anything: {id: (title, text)} for this session


CHAPTER_LINE = re.compile(r"^\s*(?:#{1,3}\s*)?((?:chapter|part|book|prologue|epilogue|interlude)\b[^\n]{0,80})\s*$", re.I | re.M)


def _split_chapters(text: str) -> list[tuple[str, str]]:
    """A document's own chapter headings ("Chapter 3", "Part Two", "Prologue") as chapters; else one chapter."""
    marks = list(CHAPTER_LINE.finditer(text))
    if len(marks) < 2:
        return [("", text)]
    out = []
    if text[:marks[0].start()].strip():
        out.append(("Start", text[:marks[0].start()]))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out.append((m.group(1).strip().rstrip(".:"), text[m.end():end]))
    return out


def _story_parts(kind: str, oid: str) -> tuple[str, list[tuple[str, str]], str | None, dict[str, str]]:
    """(title, [(chapter name, text)], the chat's character, {character name: id} of the people in it)."""
    from . import main as m
    if kind == "text":
        if oid not in docs:
            raise HTTPException(404, "That text is gone. Add it again.")
        title, text = docs[oid]
        return title, _split_chapters(text), None, {}
    if kind == "conversations":
        conv = db.get_conversation(oid)
        if not conv:
            raise HTTPException(404, "Conversation not found")
        convs, title, who = [conv], conv["title"], conv.get("character_id")
    else:
        p = db.get_project(oid)
        if not p:
            raise HTTPException(404, "Project not found")
        convs = sorted(db.list_conversations(oid), key=lambda c: c["created_at"])
        title, who = p["name"], None
    cast: dict[str, str] = {}
    for c in convs:
        for cid in [c.get("character_id"), *(((c.get("settings") or {}).get("group")) or [])]:
            ch = db.get_character(cid) if cid else None
            if ch and ch.get("name"):
                cast[ch["name"].strip()] = cid
    chapters = []
    for name, ps in m._export_chapters(convs, "story", "txt"):
        body = "\n\n".join(ps)
        if len(convs) > 1:
            body = name + ".\n\n" + body
        chapters.append((name if len(convs) > 1 else "", body))
    return title, chapters, who, cast


def _story_text(kind: str, oid: str) -> tuple[str, str, str | None]:
    """(title, story text, the chat's character) for a chat or a whole project, without picture tags."""
    title, chapters, who, _ = _story_parts(kind, oid)
    return title, "\n\n".join(t for _, t in chapters), who


QUOTE = re.compile(r"[\"“”]([^\"“”]{1,600})[\"“”]")


def speakers_in(piece: str, names: list[str]) -> list[tuple[str | None, str]]:
    """A piece split into narration (None) and lines spoken by a named person, found from who is named next to the
    quote ("…," Mara said / Mara whispered, "…"). A quote with nobody named stays with the narrator."""
    if not names or not QUOTE.search(piece):
        return [(None, piece)]
    name_re = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")\b", re.I)
    by_low = {n.lower(): n for n in names}
    out: list[tuple[str | None, str]] = []
    pos = 0
    quotes = list(QUOTE.finditer(piece))
    last_speaker: str | None = None
    for i, q in enumerate(quotes):
        before = piece[pos:q.start()]
        if before.strip():
            out.append((None, before.strip()))
        after_end = quotes[i + 1].start() if i + 1 < len(quotes) else len(piece)
        after = piece[q.end():min(after_end, q.end() + 90)]
        near_before = before[-90:]
        m = name_re.search(after) or (list(name_re.finditer(near_before)) or [None])[-1]
        who = by_low[m.group(1).lower()] if m else (last_speaker if not before.strip() else None)
        last_speaker = who
        out.append((who, q.group(1).strip()))
        pos = q.end()
    if piece[pos:].strip():
        out.append((None, piece[pos:].strip()))
    merged: list[tuple[str | None, str]] = []
    for who, t in out:
        if merged and merged[-1][0] == who:
            merged[-1] = (who, merged[-1][1] + " " + t)
        else:
            merged.append((who, t))
    return [x for x in merged if re.search(r"\w", x[1])]


KOKORO_POOL = ["am_michael", "af_bella", "bm_george", "af_nicole", "am_fenrir", "bf_emma", "am_puck", "af_sky"]


def cast_voices(cast: dict[str, str], feeling: bool, narrator: Any) -> dict[str, Any]:
    """A different voice for each person: their own if they have one, else the next free one."""
    used = {narrator.get("speaker") if feeling else narrator.get("id")}
    out: dict[str, Any] = {}
    pool = [x for x in (list(SPEAKERS) if feeling else KOKORO_POOL)]
    for name, cid in cast.items():
        mine = voice_of(cid) if feeling else None
        if not feeling:
            ch = db.get_character(cid) or {}
            if (ch.get("voice") or {}).get("id"):
                mine = voice.voice_for(cid)
        if not mine:
            free = [x for x in pool if x not in used] or pool
            pick = free[0]
            mine = {"model": "custom", "speaker": pick, "style": ""} if feeling else (pick, 1.0)
        used.add(mine.get("speaker") if isinstance(mine, dict) else mine[0])
        out[name] = mine
    return out


def _meta_path(bid: str) -> Path:
    return BOOKS_DIR / f"{bid}.json"


def _save_meta(b: dict[str, Any]) -> None:
    try:
        keep = {k: b.get(k) for k in ("id", "title", "state", "status", "done", "total", "error", "feeling", "created_at",
                                      "file", "minutes", "chapters", "position", "voices")}
        _meta_path(b["id"]).write_text(json.dumps(keep), encoding="utf-8")
    except OSError:
        pass


def _load_saved() -> None:
    """Finished recordings from before a restart (v0.50: they stay, with chapters and where you stopped)."""
    if not BOOKS_DIR.exists():
        return
    for f in BOOKS_DIR.glob("*.json"):
        bid = f.stem
        if bid in books or not re.fullmatch(r"[0-9a-f]{16}", bid):
            continue
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if b.get("state") == "done" and (BOOKS_DIR / str(b.get("file") or "")).exists():
            books[bid] = b


async def _make_book(bid: str, kind: str, oid: str, feeling: bool, voices: bool = False) -> None:
    import numpy as np
    import soundfile as sf
    b = books[bid]
    try:
        title, chapters, who, cast = _story_parts(kind, oid)
        plan = [(ci, piece) for ci, (_, text) in enumerate(chapters) for piece in chunks(text)]
        if not plan:
            raise RuntimeError("There's no story text to read yet.")
        b.update(total=len(plan), title=title, chapters=[])
        narrator = (db.get_setting("narrator", {}) or {})
        v = voice_of(who) if feeling else None
        if feeling and not v:
            sp = narrator.get("speaker") if narrator.get("speaker") in SPEAKERS else "Ryan"
            v = {"model": "custom", "speaker": sp, "style": narrator.get("style") or "A calm, warm storyteller."}
        kid, speed = voice.voice_for(who)
        kid = narrator.get("id") if narrator.get("id") and not who else kid
        # v0.50: a voice for each person (the story's character keeps theirs when they're the narrator's voice too)
        people = cast_voices({n: c for n, c in cast.items() if c != who}, feeling,
                             v if feeling else {"id": kid}) if voices and cast else {}
        b["voices"] = {n: (x.get("speaker") or "their own voice") if isinstance(x, dict) else x[0] for n, x in people.items()}
        BOOKS_DIR.mkdir(parents=True, exist_ok=True)
        path = BOOKS_DIR / f"{bid}.mp3"
        # v0.36.1: each part is written to the MP3 as soon as it is read, instead of holding the whole book in RAM
        # (a long project read aloud was several GB of audio before it was saved)
        out_file: Any = None
        samples, rate, finished = 0, 24000, False
        last_chapter = -1
        moods: dict[str, str] = {}
        if feeling and db.get_setting("voice_moods", True) is not False:  # v1.2.1 moods read from the story first
            b["status"] = "Reading the story for moods…"
            segs_all = [seg for _, piece in plan for _, seg in (speakers_in(piece, list(people)) if people else [(None, piece)])]
            moods = dict(zip(segs_all, await moods_for(segs_all)))

        async def read(text: str, speaker: str | None, tmp: str, i: int) -> tuple[Any, int]:
            sv = people.get(speaker) if speaker else None
            if feeling:
                use = sv if isinstance(sv, dict) else v
                out = Path(tmp) / f"{i}.wav"
                try:
                    await engine.say(request_for(use, text, out, moods.get(text, "")), swap=True)
                except RuntimeError:  # the engine was stopped for a picture: start it again once
                    await engine.say(request_for(use, text, out, moods.get(text, "")), swap=True)
                data, got = await asyncio.to_thread(sf.read, str(out), dtype="float32")
                out.unlink(missing_ok=True)
                return data, got
            k_id, k_speed = sv if isinstance(sv, tuple) else (kid, speed)
            k = await asyncio.to_thread(voice._kokoro)
            return await asyncio.to_thread(k.create, text, voice=k_id, speed=k_speed,
                                           lang="en-gb" if k_id.startswith("b") else "en-us")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                for i, (ci, piece) in enumerate(plan):
                    if b.get("cancel"):
                        b.update(state="cancelled", status="Stopped")
                        return
                    b.update(done=i, status=f"Reading part {i + 1} of {len(plan)}…")
                    if ci != last_chapter:
                        last_chapter = ci
                        b["chapters"].append({"title": chapters[ci][0] or (title if ci == 0 else f"Part {ci + 1}"),
                                              "at": round(samples / rate, 2)})
                    segs = speakers_in(piece, list(people)) if people else [(None, piece)]
                    for si, (speaker, seg) in enumerate(segs):
                        data, got_rate = await read(seg, speaker, tmp, i * 100 + si)
                        data = np.asarray(data, dtype="float32")
                        if data.ndim > 1:
                            data = data.mean(axis=1)
                        if out_file is None:
                            rate = int(got_rate)
                            out_file = sf.SoundFile(str(path), "w", samplerate=rate, channels=1, format="MP3")
                        elif int(got_rate) != rate:  # never expected (both voices are 24 kHz): stretch to match
                            idx = np.linspace(0, len(data) - 1, max(1, round(len(data) * rate / int(got_rate))))
                            data = np.interp(idx, np.arange(len(data)), data).astype("float32")
                        gap = 0.45 if si == len(segs) - 1 else 0.2  # a short breath between parts
                        pause = np.zeros(int(rate * gap), dtype="float32")
                        await asyncio.to_thread(out_file.write, np.concatenate([data, pause]))
                        samples += len(data) + len(pause)
            b["status"] = "Saving the MP3…"
            finished = True
        finally:
            if out_file is not None:
                await asyncio.to_thread(out_file.close)
            if not finished:
                path.unlink(missing_ok=True)
        if len(b["chapters"]) < 2:
            b["chapters"] = []
        b.update(state="done", status="Ready", done=len(plan), file=path.name, minutes=round(samples / rate / 60, 1),
                 position=0)
        _save_meta(b)
    except NoRoom as e:
        b.update(state="error", status="Failed", error=str(e))
    except HTTPException as e:
        b.update(state="error", status="Failed", error=str(e.detail))
    except Exception as e:  # noqa: BLE001
        logging.exception("Audiobook %s failed", bid)
        b.update(state="error", status="Failed", error=f"Making the audiobook failed: {e}")
    finally:
        if feeling:
            from .vram import swapper
            swapper.done()
            swapper.preload_chat()


class BookIn(BaseModel):
    kind: str = Field(..., pattern="^(conversations|projects|text)$")
    id: str
    feeling: bool = False
    voices: bool = False  # v0.50: a voice for each person in the story


@router.post("/api/audiobooks")
async def start_book(body: BookIn) -> dict[str, Any]:
    if body.feeling and not installed():
        raise HTTPException(409, "Voices with feeling aren't installed yet. Settings → Voice → Voices with feeling.")
    if not body.feeling and not voice.installed("tts"):
        raise HTTPException(409, "Read aloud isn't installed yet. Settings → Voice → Install.")
    _story_text(body.kind, body.id)  # 404s early
    if any(b["state"] == "working" for b in books.values()):
        raise HTTPException(409, "An audiobook is already being made. Wait for it to finish.")
    bid = uuid.uuid4().hex[:16]
    books[bid] = {"id": bid, "state": "working", "status": "Starting…", "done": 0, "total": 0, "error": "",
                  "feeling": body.feeling, "created_at": time.time(), "file": ""}
    config.background(_make_book(bid, body.kind, body.id, body.feeling, body.voices))
    return books[bid]


def clean_for_listening(text: str) -> str:
    """Text from a page or a document, tidied for reading aloud: no lone page numbers, no hyphen line breaks,
    no link addresses or Markdown marks, paragraphs kept."""
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)  # hy-\nphen
    t = re.sub(r"^\s*(page\s*)?\d{1,4}\s*(of\s*\d{1,4})?\s*$", "", t, flags=re.I | re.M)  # page numbers
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)  # [text](link) -> text
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"^#{1,6}\s*|^\s*[-*•]\s+|\*\*|__|`", "", t, flags=re.M)
    t = re.sub(r"^## (Sheet|Slide):.*$", "", t, flags=re.M)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"(?<![.!?:\n])\n(?!\n)", " ", t)  # lines broken mid-sentence (PDFs) join up
    return re.sub(r"\n{3,}", "\n\n", t).strip()


class ListenIn(BaseModel):
    title: str = Field("", max_length=200)
    text: str = Field("", max_length=3_000_000)
    url: str = Field("", max_length=2000)
    file_name: str = Field("", max_length=300)
    file_b64: str = Field("", max_length=70_000_000)  # up to about 50 MB
    feeling: bool = False


@router.post("/api/audiobooks/listen")
async def listen(body: ListenIn) -> dict[str, Any]:
    """v0.45.0 listen to anything: an article, a web page or a document (PDF, Word, EPUB, text) as an MP3."""
    import base64
    from . import attachments, modes, websearch
    title, text = body.title.strip(), body.text
    if body.url.strip():
        if not modes.online_allowed():
            raise HTTPException(409, "Going online is off in Settings → Privacy, so Burrow can't open web pages.")
        try:
            page = await websearch.read(body.url.strip(), limit=400_000)
        except websearch.WebError as e:
            raise HTTPException(400, f"Couldn't open that page: {e}") from e
        title, text = title or page.get("title") or "Web page", page.get("text") or ""
    elif body.file_b64:
        try:
            raw = base64.b64decode(body.file_b64, validate=False)
            text, _ = await asyncio.to_thread(attachments.extract_text, body.file_name or "file.txt", raw)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"Couldn't read that file: {str(e)[:200]}") from e
        title = title or re.sub(r"\.[A-Za-z0-9]{1,5}$", "", body.file_name or "Document")
    text = clean_for_listening(text)
    if len(text) < 20:
        raise HTTPException(400, "There's no text to read in that. (Scanned PDFs are pictures of pages, which Burrow "
                                 "can't read yet.)")
    did = uuid.uuid4().hex[:16]
    docs[did] = (title or "Reading", text)
    book = await start_book(BookIn(kind="text", id=did, feeling=body.feeling))
    return {**book, "chars": len(text), "minutes_guess": round(len(text) / 900, 1)}


@router.get("/api/audiobooks")
def list_books() -> list[dict[str, Any]]:
    _load_saved()
    return sorted(books.values(), key=lambda b: -b["created_at"])


@router.get("/api/audiobooks/{bid}")
def get_book(bid: str) -> dict[str, Any]:
    _load_saved()
    if bid not in books:
        raise HTTPException(404, "Not found")
    return books[bid]


class PositionIn(BaseModel):
    seconds: float = Field(ge=0, le=60 * 60 * 200)


@router.put("/api/audiobooks/{bid}/position")
def save_position(bid: str, body: PositionIn) -> dict[str, Any]:
    """Where you stopped listening, so it picks up there next time (on any device)."""
    _load_saved()
    b = books.get(bid)
    if not b or b.get("state") != "done":
        raise HTTPException(404, "Not found")
    b["position"] = round(body.seconds, 1)
    _save_meta(b)
    return {"ok": True, "position": b["position"]}


@router.delete("/api/audiobooks/{bid}")
def delete_book(bid: str) -> dict[str, bool]:
    _load_saved()
    b = books.get(bid)
    if not b or b.get("state") == "working":
        raise HTTPException(404, "Not found")
    for f in (BOOKS_DIR / f"{bid}.mp3", _meta_path(bid)):
        f.unlink(missing_ok=True)
    books.pop(bid, None)
    return {"ok": True}


@router.post("/api/audiobooks/{bid}/cancel")
def cancel_book(bid: str) -> dict[str, Any]:
    if bid in books:
        books[bid]["cancel"] = True
    return {"ok": True}


@router.get("/api/audiobooks/{bid}/file")
def book_file(bid: str) -> FileResponse:
    _load_saved()
    b = books.get(bid)
    if not b or not b.get("file") or not (BOOKS_DIR / b["file"]).exists():
        raise HTTPException(404, "Not ready")
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in b.get("title") or "story").strip() or "story"
    return FileResponse(BOOKS_DIR / b["file"], media_type="audio/mpeg", filename=f"{safe[:80]}.mp3")


# ---------------- API ----------------

@router.get("/api/voice/feeling")
def api_status() -> dict[str, Any]:
    return {**status(), "narrator": db.get_setting("narrator", {}) or {},
            "on": bool(db.get_setting("voice_feeling", True))}


@router.post("/api/voice/feeling/install")
async def api_install() -> dict[str, Any]:
    if _install["state"] != "working" and not installed():
        _install.update(state="working", step="Starting…", error="")
        config.background(_do_install())
    return api_status()


class FeelingSettingsIn(BaseModel):
    on: bool | None = None
    narrator: dict[str, Any] | None = None


@router.put("/api/voice/feeling")
def api_settings(body: FeelingSettingsIn) -> dict[str, Any]:
    if body.on is not None:
        db.set_setting("voice_feeling", body.on)
    if body.narrator is not None:
        db.set_setting("narrator", {"id": str(body.narrator.get("id") or "")[:40],
                                    "speaker": str(body.narrator.get("speaker") or "")[:40],
                                    "style": str(body.narrator.get("style") or "")[:200]})
    return api_status()


@router.post("/api/voice/feeling/sample")
async def api_sample(request: Request) -> dict[str, Any]:
    """A short recording (3 to 20 seconds) of the voice to copy. Saved on this PC only; the words in it are written
    down with talk-to-type when that's installed (it makes the copy closer)."""
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_SAMPLE:
            raise HTTPException(413, "That clip is too long. 5 to 20 seconds is plenty.")
    if len(buf) < 2000:
        raise HTTPException(400, "That clip is empty.")
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex[:16]}.wav"
    raw = SAMPLES_DIR / (name + ".in")
    raw.write_bytes(bytes(buf))
    try:
        import soundfile as sf
        data, rate = await asyncio.to_thread(sf.read, str(raw), dtype="float32")
        if getattr(data, "ndim", 1) > 1:
            data = data.mean(axis=1)
        if len(data) / rate > 30:
            data = data[: rate * 30]
        await asyncio.to_thread(sf.write, str(SAMPLES_DIR / name), data, rate)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, "Burrow couldn't read that clip. Use a WAV, MP3, FLAC or OGG file.") from e
    finally:
        raw.unlink(missing_ok=True)
    words = ""
    if voice.installed("stt"):
        try:
            words = (await asyncio.to_thread(voice.transcribe, (SAMPLES_DIR / name).read_bytes(), None))["text"]
        except Exception:  # noqa: BLE001
            words = ""
    return {"sample": name, "sample_text": words}
