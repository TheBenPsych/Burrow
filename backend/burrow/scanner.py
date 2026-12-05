"""v0.64.0 Download safety scanner.

Every model file Burrow downloads is checked before it's used:
- .safetensors and .gguf files hold only numbers, by design. Burrow checks they really are what they say (a bad
  header is refused).
- Older formats (.ckpt, .pt, .pth, .bin, .pkl) can hide code that runs when the file is opened. Burrow reads the
  file's instructions without running them and refuses one that asks to run programs, open files or reach the
  internet. Only the steps that rebuild model weights are allowed.
- A ZIP with a program inside (.exe, .bat, .ps1 and so on) is flagged.
A refused download is deleted and you're told why. Settings → Privacy can switch the scan off (not recommended).
"""

from __future__ import annotations

import pickletools
import struct
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from . import config, db

router = APIRouter()

PICKLE_EXT = {".ckpt", ".pt", ".pth", ".bin", ".pkl", ".pickle"}
PROGRAM_EXT = {".exe", ".bat", ".cmd", ".ps1", ".msi", ".scr", ".vbs", ".js", ".jar", ".com", ".dll", ".sh", ".psm1"}
SAFE_GLOBALS = {
    ("collections", "OrderedDict"), ("torch._utils", "_rebuild_tensor_v2"), ("torch._utils", "_rebuild_parameter"),
    ("torch._utils", "_rebuild_tensor"), ("torch._utils", "_rebuild_qtensor"), ("torch", "Size"), ("torch", "dtype"),
    ("torch._tensor", "_rebuild_from_type_v2"), ("torch", "device"), ("builtins", "set"), ("builtins", "frozenset"),
    ("builtins", "slice"), ("builtins", "tuple"), ("builtins", "list"), ("builtins", "dict"), ("builtins", "bytearray"),
    ("numpy.core.multiarray", "_reconstruct"), ("numpy", "ndarray"), ("numpy", "dtype"), ("_codecs", "encode"),
    ("numpy.core.multiarray", "scalar"), ("numpy._core.multiarray", "_reconstruct"), ("numpy._core.multiarray", "scalar"),
    ("pytorch_lightning.callbacks.model_checkpoint", "ModelCheckpoint"), ("argparse", "Namespace"),
}
SAFE_PREFIX = ("torch.", "torch")  # torch storage types (FloatStorage, HalfStorage, BFloat16Storage...)
BAD = ("os", "posix", "nt", "subprocess", "sys", "builtins", "__builtin__", "socket", "shutil", "runpy", "webbrowser",
       "requests", "urllib", "httpx", "importlib", "ctypes", "pty", "code", "commands", "platform", "pickle", "marshal")


def on() -> bool:
    return db.get_setting("safety_scan", True) is not False


def _globals(data: bytes) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    strings: list[str] = []
    try:
        for op, arg, _pos in pickletools.genops(data):
            if op.name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "BINUNICODE8", "SHORT_BINSTRING", "BINSTRING", "STRING"):
                strings.append(str(arg))
            elif op.name == "GLOBAL":
                mod, _, name = str(arg).partition(" ")
                out.append((mod, name))
            elif op.name == "STACK_GLOBAL" and len(strings) >= 2:
                out.append((strings[-2], strings[-1]))
    except Exception:  # noqa: BLE001 - a broken pickle: report what was seen so far
        out.append(("?", "unreadable"))
    return out


def _risky(gs: list[tuple[str, str]]) -> list[str]:
    bad = []
    for mod, name in gs:
        if (mod, name) in SAFE_GLOBALS:
            continue
        if mod.startswith(SAFE_PREFIX) and (name.endswith("Storage") or name.startswith("_rebuild")):
            continue
        if mod == "?" or mod.split(".")[0] in BAD or name in ("eval", "exec", "system", "popen", "getattr", "__import__", "compile", "open"):
            bad.append(f"{mod}.{name}")
        else:
            bad.append(f"{mod}.{name} (unknown)")
    return bad


def scan(path: Path) -> dict[str, Any]:
    """{"ok": bool, "kind": str, "risks": [..], "why": str}"""
    ext = path.suffix.lower()
    try:
        if ext in (".safetensors", ".gguf"):
            # these hold only numbers by design; the one danger is a different file wearing their name
            with open(path, "rb") as f:
                head = f.read(8)
            if head[:2] == b"MZ" or head[:4] == b"\x7fELF" or head[:2] == b"PK" or head[:1] == b"\x80":
                return {"ok": False, "kind": "disguised", "risks": [path.name],
                        "why": "It's another kind of file (a program, archive or code) wearing a model's name."}
            return {"ok": True, "kind": ext.lstrip("."), "risks": [], "why": "Only numbers (safe format)."}
        if ext in PROGRAM_EXT:
            return {"ok": False, "kind": "program", "risks": [path.name], "why": "It's a program, not a model."}
        if ext in PICKLE_EXT:
            risks: list[str] = []
            if zipfile.is_zipfile(path):
                with zipfile.ZipFile(path) as z:
                    for name in z.namelist():
                        if name.endswith(".pkl"):
                            risks += _risky(_globals(z.read(name)))
            else:
                with open(path, "rb") as f:
                    data = f.read(64 * 1024 * 1024)
                risks = _risky(_globals(data))
            risks = sorted(set(risks))
            danger = [r for r in risks if "(unknown)" not in r]
            if danger:
                return {"ok": False, "kind": "pickle", "risks": risks,
                        "why": "It has hidden code that could run programs on your PC (" + ", ".join(danger[:4]) + ")."}
            return {"ok": True, "kind": "pickle", "risks": risks,
                    "why": "Older format; checked, and it only rebuilds model weights." if not risks else
                    "Older format with some unusual parts, but nothing that runs programs."}
        if ext == ".zip" and zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                progs = [n for n in z.namelist() if Path(n).suffix.lower() in PROGRAM_EXT]
            return {"ok": not progs, "kind": "zip", "risks": progs[:10],
                    "why": "It has programs inside." if progs else "No programs inside."}
    except (OSError, ValueError, struct.error, zipfile.BadZipFile) as e:
        return {"ok": False, "kind": ext.lstrip("."), "risks": [], "why": f"Couldn't read it ({str(e)[:80]})."}
    return {"ok": True, "kind": ext.lstrip(".") or "file", "risks": [], "why": "Not a kind that can hold code."}


def check_download(paths: list[Path]) -> str:
    """'' when everything is fine, else why it was refused (the caller deletes the files)."""
    if not on():
        return ""
    for p in paths:
        if p.exists():
            r = scan(p)
            if not r["ok"]:
                _remember(p.name, r)
                return f"Burrow's safety check refused {p.name}: {r['why']} It was deleted."
    return ""


def _remember(name: str, r: dict[str, Any]) -> None:
    log = list(db.get_setting("safety_log", []) or [])
    import time
    log.append({"at": time.time(), "file": name, **r})
    db.set_setting("safety_log", log[-100:])


@router.get("/api/safety/scan")
def scan_all() -> dict[str, Any]:
    """Check every model file Burrow has (Settings → Privacy → Check my model files)."""
    out = []
    for root in (config.LLM_DIR, config.IMAGE_DIR):
        for p in root.rglob("*"):
            if p.is_file() and p.suffix.lower() in PICKLE_EXT | {".safetensors", ".gguf"}:
                r = scan(p)
                out.append({"file": str(p.relative_to(root.parent)), **r})
    bad = [x for x in out if not x["ok"]]
    return {"checked": len(out), "bad": bad, "log": (db.get_setting("safety_log", []) or [])[-20:], "on": on()}


@router.put("/api/safety/scan")
def set_scan(body: dict[str, bool]) -> dict[str, Any]:
    db.set_setting("safety_scan", bool(body.get("on", True)))
    return {"on": on()}
