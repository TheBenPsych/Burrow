"""'Copy for Claude': a plain-text report of what Burrow was doing when something went wrong.

The report has the version, the graphics card, what's loaded, memory and disk, the last errors Burrow logged and the
ends of the engine logs. It never includes tokens, your PIN, chats or prompts. Your user name in folder paths and e-mail addresses are hidden.
"""

from __future__ import annotations

import collections
import logging
import re
import shutil
import time
import traceback
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import comfy, config, db, gpu, images, llm, warm

router = APIRouter()

_recent: collections.deque[str] = collections.deque(maxlen=30)
SECRETS = re.compile(
    r"(hf_[A-Za-z0-9]{8,}"                                                    # Hugging Face tokens
    r"|(?:token|key|pin|password|secret|auth\w*)[\"']?\s*[:=]\s*[\"']?[^\s\"',}&]+"  # key=..., "token": "..."
    r"|Bearer\s+[A-Za-z0-9._~+/=-]+"                                            # Authorization headers
    r"|\b[0-9a-f]{32}\b"                                                       # Civitai API keys (32 hex)
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})",                         # e-mail addresses
    re.I)
# Your Windows / Linux user name inside paths (C:\Users\Ben\..., /home/ben/..., /mnt/c/Users/ben/...)
USER_PATHS = re.compile(r"(?i)((?:[a-z]:)?[\\/](?:users|home|root)[\\/])[^\\/\s\"']+")


class _Ring(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.WARNING:
            return
        try:
            text = f"{time.strftime('%H:%M:%S', time.localtime(record.created))} {record.levelname} {record.getMessage()}"
            if record.exc_info:
                text += "\n" + "".join(traceback.format_exception(*record.exc_info)[-6:])
            _recent.append(text[-3000:])
        except Exception:  # noqa: BLE001 - logging must never break anything
            pass


_handler = _Ring()
for name in ("", "uvicorn.error", "burrow"):
    logging.getLogger(name).addHandler(_handler)


def scrub(text: str) -> str:
    """Hide tokens, keys, e-mail addresses and your user name in folder paths."""
    return USER_PATHS.sub(r"\1~", SECRETS.sub("[hidden]", text))


def _tail(path: Any, n: int) -> str:
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return "(no log yet)"
    return "\n".join(lines[-n:]) or "(empty)"


SAFE_SETTINGS = ("default_ctx", "auto_swap", "auto_compact", "keep_warm", "artifacts", "job_switch", "builder_model",
                 "civitai_nsfw", "blur_images", "phone_access")


class ReportIn(BaseModel):
    error: str = Field("", max_length=8000)       # the message you saw
    where: str = Field("", max_length=200)        # which page
    client_errors: list[str] = Field([], max_length=20)  # recent errors the page itself saw


def report(body: ReportIn) -> str:
    g = gpu.status()
    st = llm.manager.status()
    ram = warm.ram()
    du = shutil.disk_usage(config.MODELS_DIR)
    settings = {k: db.get_setting(k) for k in SAFE_SETTINGS if db.get_setting(k) is not None}
    jobs = [f"{j['state']} {j.get('error', '')[:200]}".strip() for j in images.manager.list()[:5]]
    parts = [
        "Burrow problem report (made with the Copy for Claude button)",
        f"Version: {config.VERSION}   Time: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Page: {body.where or '?'}",
        "",
        "## What I saw",
        body.error.strip() or "(no message)",
        "",
        "## Computer",
        f"GPU: {g.get('name', 'not detected')} · VRAM used {g.get('used_mb', '?')} of {g.get('total_mb', '?')} MB"
        + ("" if g.get("available") else f" · {g.get('reason', '')}"),
        f"RAM available {ram['available_mb']} of {ram['total_mb']} MB · Disk free {du.free // 1024 ** 3} GB",
        "",
        "## What was loaded",
        f"Chat: {st['state']} {st.get('model_name') or ''} ctx={st.get('ctx')} layers={st.get('gpu_layers')}"
        + (f"\nChat error: {st['error']}" if st.get("error") else ""),
        f"Image engine: {comfy.manager.status()}",
        *([_pic] if (_pic := _picture_note()) else []),
        "Recent picture jobs: " + ("; ".join(jobs) if jobs else "none"),
        f"Settings: {settings}",
    ]
    try:  # v0.43.0: what the health check found, what Burrow fixed by itself, and settings worth changing
        from . import autolog, doctor, health
        probs = health.last.get("problems") or []
        parts += ["", "## Health check", *(f"- {p['level']}: {p['title']}" for p in probs)] if probs else \
            ["", "## Health check", "- nothing wrong found" if health.last.get("checked_at") else "- not run yet"]
        acts = autolog.recent(10)
        if acts:
            parts += ["", "## What Burrow did by itself (newest first)",
                      *(f"- {time.strftime('%m-%d %H:%M', time.localtime(a['at']))} {a['text']}" for a in acts)]
        tips = doctor.findings()
        if tips:
            parts += ["", "## Settings doctor", *(f"- {t['title']}" for t in tips)]
    except Exception:  # noqa: BLE001 - the report is still useful without these
        pass
    if body.client_errors:
        parts += ["", "## Recent errors on the page", *body.client_errors[-10:]]
    if _recent:
        parts += ["", "## Recent errors in Burrow", *list(_recent)[-10:]]
    parts += ["", "## Chat engine log (end)", _tail(config.LOG_DIR / "llama-server.log", 25),
              "", "## Image engine log (end)", _tail(config.LOG_DIR / "comfyui.log", 25),
              "", "## LoRA trainer log (end)", _tail(config.LOG_DIR / "training.log", 25)]
    if (config.LOG_DIR / "backup-folder.log").exists():
        parts += ["", "## Backup folder (last time it couldn't be found)", _tail(config.LOG_DIR / "backup-folder.log", 12)]
    text = "\n".join(parts)
    return scrub(text)[-30000:]


@router.post("/api/diagnostics")
def diagnostics(body: ReportIn) -> dict[str, str]:
    return {"text": "```\n" + report(body) + "\n```"}


def _picture_note() -> str:
    try:
        from . import desktop
        return desktop.pictures_note()
    except Exception:  # noqa: BLE001 - the report is made when something is already wrong
        return ""
