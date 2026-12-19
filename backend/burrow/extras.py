"""v1.1.0 Models page → "Tool models": every other kind of model Burrow can use, in one list.

Chat models and picture models have their own tabs. Everything else (video, voices, music and sound, talking
characters, picture editing, 3D, the Manga Colorizer and the small helpers) used to be installed only from the
page that uses it, so the Models page never showed them. This module gathers them, each with its size, whether it
fits the user's graphics card, whether it is installed or downloading, and which page uses it. Installs go through
each tool's own install function, so the fit checks and download manager are the same as on the tool's page.
"""
from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException

router = APIRouter()

GROUPS = [
    {"id": "video", "label": "Video", "about": "Clips from words or a picture, and longer clips."},
    {"id": "sound", "label": "Voices, music and sound", "about": "Reading aloud, talking to Burrow, songs and sound effects."},
    {"id": "edit", "label": "Picture tools", "about": "Change pictures with words, talking pictures and the Manga Colorizer."},
    {"id": "3d", "label": "3D", "about": "Turn pictures and photos into 3D models you can print."},
    {"id": "helpers", "label": "Small helpers", "about": "Tiny models Burrow fetches by itself the first time a tool needs them."},
]


def _kit_item(kit: Any, group: str, page: str, page_label: str, **extra: Any) -> dict[str, Any]:
    s = kit.status()
    done = total = 0
    for f in s.get("files", []):
        d = f.get("download")
        if d and d.get("state") in ("queued", "downloading", "paused"):
            done += d.get("downloaded", 0)
            total += d.get("total", 0)
    item = {"id": "kit:" + kit.key, "group": group, "label": s.get("label") or kit.label, "about": s.get("about") or kit.about,
            "size_mb": s.get("size_mb", 0), "missing_mb": s.get("missing_mb", 0), "ready": bool(s.get("ready")),
            "downloading": bool(s.get("downloading")), "need_mb": s.get("need_mb", 0), "fit": s.get("fit", "unknown"),
            "licence": s.get("licence", ""), "page": page, "page_label": page_label,
            "progress": round(done / total, 3) if total else None,
            "error": next(((f.get("download") or {}).get("error") for f in s.get("files", [])
                           if (f.get("download") or {}).get("state") == "error"), "") or ""}
    item.update(extra)
    return item


def _fit(need_mb: int) -> str:
    from . import fit, gpu
    budget = fit.total_budget_mb(gpu.status())
    return fit.classify(need_mb, budget) if budget else "unknown"


def _video() -> list[dict[str, Any]]:
    from . import longclip, video
    out = []
    for e in video.engines_out():
        out.append({"id": "video:" + e["key"], "group": "video", "label": e["label"], "about": e["about"],
                    "size_mb": e["size_mb"], "missing_mb": e["missing_mb"], "ready": e["ready"],
                    "downloading": e["downloading"], "need_mb": e.get("need_mb", 0), "fit": e["fit"],
                    "recommended": e.get("recommended", False), "page": "video", "page_label": "Video",
                    "progress": None, "error": "", "licence": ""})
    out.append(_kit_item(longclip.KIT, "video", "video", "Video"))
    return out


def _sound() -> list[dict[str, Any]]:
    from . import music, voice, voice_plus
    out = []
    vs = voice.status()
    for part, label, about, size in (
            ("tts", "Read aloud (Kokoro)", "Reads replies and stories out loud in 28 voices. Runs on the processor, "
             "so it never uses the graphics card.", 340),
            ("stt", "Talk to Burrow (Whisper)", "Turns what you say into text, so you can talk instead of typing. "
             "Runs on the processor.", 470)):
        st = vs[part]
        out.append({"id": "voice:" + part, "group": "sound", "label": label, "about": about, "size_mb": size,
                    "missing_mb": 0 if st["installed"] else size, "ready": st["installed"],
                    "downloading": st["state"] == "downloading", "need_mb": 0, "fit": "cpu",
                    "progress": round(st["done"] / st["total"], 3) if st.get("total") else None,
                    "error": st.get("error", ""), "page": "settings", "page_section": "chat",
                    "page_label": "Settings", "licence": ""})
    fs = voice_plus.status()
    ins = fs["install"]
    out.append({"id": "voice:feeling", "group": "sound", "label": "Voices with feeling (Qwen3-TTS)",
                "about": "Story voices that sound happy, scared or angry when the words are, and can copy a voice "
                         "from a short recording. Uses the graphics card.", "size_mb": fs["size_mb"],
                "missing_mb": 0 if fs["installed"] else fs["size_mb"], "ready": fs["installed"],
                "downloading": ins.get("state") == "working", "need_mb": fs["need_mb"], "fit": _fit(fs["need_mb"]),
                "progress": round(ins["done"] / ins["total"], 3) if ins.get("total") else None,
                "status": ins.get("step", ""), "error": ins.get("error", ""),
                "needs": "" if fs["picture_engine"] else "Install the picture engine first (get any picture model).",
                "page": "settings", "page_section": "chat", "page_label": "Settings", "licence": ""})
    for kit in music.KITS.values():
        out.append(_kit_item(kit, "sound", "sounds", "Music and sounds"))
    return out


def _edit() -> list[dict[str, Any]]:
    from . import colorize, editor, talk
    out = []
    for eng, label, about in (
            ("qwen", "Change pictures with words (Qwen Image Edit)",
             "Edit a picture by saying what to change: new outfit, new background, add or remove things."),
            ("ideogram", "Sharper picture changes (Ideogram)",
             "A sharper editor for changing one picture, best with words and lettering. Needs a free Hugging Face sign-in.")):
        s = editor.status(eng)
        out.append({"id": "editor:" + eng, "group": "edit", "label": label, "about": about, "size_mb": s["size_mb"],
                    "missing_mb": s["missing_mb"], "ready": s["ready"], "downloading": s["downloading"],
                    "need_mb": s.get("need_mb", 0), "fit": s["fit"], "progress": None, "error": "",
                    "licence": s.get("licence", ""), "page": "image", "page_label": "Pictures",
                    "gated": eng == "ideogram"})
    for kit in talk.KITS.values():
        out.append(_kit_item(kit, "edit", "image", "Pictures"))
    pick = colorize.pick_size()
    for size, kit in colorize.KITS.items():
        out.append(_kit_item(kit, "edit", "colorize", "Manga Colorizer", recommended=size == pick))
    return out


def _three() -> list[dict[str, Any]]:
    from . import figure, shape3d, three
    out = [_kit_item(figure.FIGURE, "3d", "3d", "3D"), _kit_item(shape3d.TRELLIS, "3d", "3d", "3D", recommended=True),
           _kit_item(three.SCAN, "3d", "3d", "3D")]
    k = shape3d.detail_kit()
    if k:
        out.append(_kit_item(k, "3d", "3d", "3D"))
    return out


def _helpers() -> list[dict[str, Any]]:
    from . import cutout, tagger
    out = []
    for mod, mid, label, about, page, page_label in (
            (tagger, "tagger", "Picture reader (WD tagger)",
             "Reads a picture and writes its look as tags, for New character → Start from a picture.", "characters", "Characters"),
            (cutout, "cutout", "Background remover",
             "Cuts a person or thing out of its background, for stickers, 3D and the photo studio.", "studio", "Photo studio")):
        s = mod.status()
        size = getattr(mod, "SIZE_MB", 0)
        out.append({"id": "auto:" + mid, "group": "helpers", "label": label, "about": about, "size_mb": size,
                    "missing_mb": 0 if s.get("ready") else size, "ready": bool(s.get("ready")),
                    "downloading": bool(s.get("downloading")), "need_mb": 0, "fit": "cpu", "auto": True,
                    "progress": round(s["done_mb"] / s["total_mb"], 3) if s.get("downloading") and s.get("total_mb") else None,
                    "error": s.get("error", ""), "page": page, "page_label": page_label, "licence": ""})
    return out


SOURCES: list[Callable[[], list[dict[str, Any]]]] = [_video, _sound, _edit, _three, _helpers]


def items() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for src in SOURCES:
        try:
            out.extend(src())
        except Exception:  # noqa: BLE001 - one tool failing to report must not hide the rest
            logging.warning("Tool models: %s couldn't report", src.__name__, exc_info=True)
    return out


@router.get("/api/models/extras")
def api_extras() -> dict[str, Any]:
    from . import fit, gpu
    g = gpu.status()
    budget = fit.total_budget_mb(g)
    got = items()
    return {"groups": GROUPS, "items": got, "budget_mb": budget,
            "installed": sum(1 for i in got if i["ready"]), "total": len(got)}


async def _install(iid: str) -> Any:
    from . import colorize, editor, figure, longclip, music, shape3d, talk, three, video, voice, voice_plus
    kind, _, key = iid.partition(":")
    if kind == "video":
        return await video.api_install(key)
    if kind == "voice":
        if key == "feeling":
            return await voice_plus.api_install()
        if key in ("tts", "stt"):
            return await voice.install(voice.InstallIn(part=key))
    if kind == "editor":
        return await editor.api_install(key)
    if kind == "kit":
        if key == "fastpan2":
            return longclip.api_install()
        if key in music.KITS:
            return music.install(key)
        for mode, kit in talk.KITS.items():
            if kit.key == key:
                return talk.install(mode)
        for size, kit in colorize.KITS.items():
            if kit.key == key:
                return colorize.install(size)
        if key == "figure":
            return await figure.install("hunyuan21")
        if key == "trellis2":
            return await figure.install("trellis2")
        if key == "direct3d":
            return await figure.install("detail")
        if key == "scan3d":
            return three.api_scan_install()
    if kind == "auto":
        raise HTTPException(400, "This helper downloads by itself the first time a tool needs it.")
    raise HTTPException(404, "Unknown model")


@router.post("/api/models/extras/{iid}/install")
async def api_install(iid: str) -> dict[str, Any]:
    r = await _install(iid)
    if inspect.isawaitable(r):  # pragma: no cover - every branch above already awaits
        await r
    return {"ok": True, "items": items()}
