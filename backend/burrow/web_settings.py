"""Settings routes. Moved out of main.py in v0.98.0 (batch 20, 10) so each part is easier to change safely.
main.py includes this router before the web UI's catch-all page."""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import mimetypes
import os
import random
import re
import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import artifacts, civitai, comfy, config, db, downloads, faces, families, fit, gpu, hf, images, jobswitch, llm
from . import pngmeta, pose, recommend, safetensors_info, storage, tagger, updater, warm
from . import archs, desktop, host, lineage, startup
from . import bestmodel, looktune, resume, toolfix, usuals
from . import attachments, autoupdate, calc, chatfirst, helpful, coder, coding, compare, connectors, docmake, helper, importer, meaning, miniapp, modes, prompts, quickopen, skills, styles, openai_api, sampling, tls, video, websearch, writing, you
from . import browse, crashlog, designer, folder, gameart, gameart_more, mctest, sharepack, storypack
from . import backup, backupfolder, colorize, comic, editor, engine_jobs, keeper, music, novel, talk, figure, story_clips, storymap, voice_plus, guard, busy, cards, lettering, cleanup, diag, image_tools, known, lock, phone, pictures, story, training, upkeep, voice
from . import autolog, autopilot, catalog, doctor, fixit, safeupdate, selfheal, selftest
from . import modeltest, projectcheck, selfcheck, selfhelp
from . import agent, goals, inbox, learn, storypilot
from . import smarts
from . import ahead, avstudio, bridges, design, three, mc, mcserver, gamemaker, apps, dupes, everyday, faster, feel, flows, learning, msgbox, notify, recipes, reuse, scanner, speedup, speedwatch, studio, threads, tidy, tuneup
from . import usage
from . import health as healthcheck
from . import context as ctxm
from .vram import RoomError, swapper
from . import watch as _watch
from . import subs as _subs
from . import askall as _askall

from fastapi import APIRouter

router = APIRouter()

from .main import DEFAULT_GEN, _sampling_mode  # noqa: E402 - main has these by the time it imports this file




class SettingsIn(BaseModel):
    hf_token: str | None = None
    civitai_token: str | None = None
    civitai_nsfw: bool | None = None
    auto_swap: bool | None = None
    auto_compact: bool | None = None
    auto_continue: bool | None = None
    self_heal: bool | None = None
    auto_tidy: bool | None = None
    gpu_cooldown: bool | None = None
    auto_memory: bool | None = None
    cpu_quick_answers: bool | None = None
    auto_load_on_start: bool | None = None
    keep_warm: bool | None = None
    artifacts: bool | None = None
    pictures: bool | None = None
    face_fix: bool | None = None
    look_check: bool | None = None
    clip_check: bool | None = None
    scene_check: bool | None = None  # v1.1.0 the chat model looks at its pictures
    scene_check_redraw: bool | None = None
    selfcheck_judge: bool | None = None  # v1.1.0 AI judge in Check chat answers
    story_refs: bool | None = None  # v1.1.2 untrained characters drawn from their reference picture
    auto_character_voices: bool | None = None  # v1.2.1 characters get their own voice when read aloud
    voice_moods: bool | None = None  # v1.2.1 read-aloud lines take the mood of the scene
    light_text_reader: bool | None = None  # v0.98.0 a lighter text reader for picture models, after a test
    both_sides: bool | None = None  # v0.97.0: research weighs both sides of a question with more than one answer
    face_match: bool | None = None  # v0.93.0
    learn_usuals: bool | None = None  # v0.94.0
    best_model_auto: bool | None = None  # v0.94.0
    look_tune: bool | None = None  # v0.93.0
    picture_check: bool | None = None
    auto_picture_model: bool | None = None
    story_keeper: bool | None = None
    split_people: bool | None = None
    people_two_pass: bool | None = None
    chat_pick4: bool | None = None
    extra_draws: bool | None = None  # 2026-12-19 draw again when a check misses (off: one picture per ask)
    quick_test: bool | None = None
    fix_people: bool | None = None
    chat_pose: bool | None = None
    auto_negative: bool | None = None
    add_words: bool | None = None
    blank_bubbles: bool | None = None
    retry_people: bool | None = None
    job_switch: bool | None = None
    builder_model: str | None = Field(None, max_length=300)
    default_ctx: int | None = Field(None, ge=512, le=262144)
    generation: dict[str, Any] | None = None
    sampling_mode: str | None = Field(None, pattern="^(model|mine)$")
    no_repeat: str | None = Field(None, pattern="^(stories|all|off)$")
    fast_replies: bool | None = None
    online_checks: str | None = Field(None, pattern="^(updates|off|all)$")
    web_auto: bool | None = None
    auto_update: bool | None = None


# What Burrow may look up online on its own (everything else only happens when you press a button):
#   "updates": new Burrow versions and recommended setups (asks GitHub; nothing about you is sent)
#   "off":     nothing at all
#   "all":     also looks for newer versions of your models (tells Hugging Face / Civitai which models you have)
ONLINE_DEFAULT = "updates"


def online_checks() -> str:
    v = db.get_setting("online_checks", ONLINE_DEFAULT)
    return v if v in ("updates", "off", "all") else ONLINE_DEFAULT


def _hint(token: str) -> str:
    return (token[:4] + "…" + token[-4:]) if len(token) > 10 else ""


def _settings() -> dict[str, Any]:
    token = db.get_setting("hf_token", "") or ""
    ckey = db.get_setting("civitai_token", "") or ""
    return {
        "hf_token_set": bool(token),
        "hf_token_hint": _hint(token),
        "civitai_token_set": bool(ckey),
        "civitai_token_hint": _hint(ckey),
        "civitai_nsfw": bool(db.get_setting("civitai_nsfw", True)),
        "auto_swap": bool(db.get_setting("auto_swap", True)),
        "auto_compact": bool(db.get_setting("auto_compact", True)),
        "auto_continue": bool(db.get_setting("auto_continue", True)),
        "auto_load_on_start": bool(db.get_setting("auto_load_on_start", True)),
        "keep_warm": bool(db.get_setting("keep_warm", True)),
        "artifacts": bool(db.get_setting("artifacts", True)),
        "pictures": bool(db.get_setting("pictures", True)),
        "face_fix": bool(db.get_setting("face_fix", True)),
        "look_check": bool(db.get_setting("look_check", True)),
        "clip_check": db.get_setting("clip_check", True) is not False,
        "scene_check": db.get_setting("scene_check", True) is not False,
        "scene_check_redraw": db.get_setting("scene_check_redraw", True) is not False,
        "selfcheck_judge": db.get_setting("selfcheck_judge", True) is not False,
        "story_refs": db.get_setting("story_refs", True) is not False,
        "auto_character_voices": db.get_setting("auto_character_voices", True) is not False,
        "voice_moods": db.get_setting("voice_moods", True) is not False,
        "both_sides": db.get_setting("both_sides", True) is not False,
        "light_text_reader": db.get_setting("light_text_reader", True) is not False,
        "face_match": bool(db.get_setting("face_match", True)),
        "learn_usuals": bool(db.get_setting("learn_usuals", True)),
        "best_model_auto": bool(db.get_setting("best_model_auto", True)),
        "look_tune": bool(db.get_setting("look_tune", True)),
        "picture_check": bool(db.get_setting("picture_check", True)),
        "auto_picture_model": bool(db.get_setting("auto_picture_model", True)),
        "story_keeper": bool(db.get_setting("story_keeper", True)),
        "split_people": bool(db.get_setting("split_people", True)),
        "people_two_pass": bool(db.get_setting("people_two_pass", True)),
        "chat_pick4": db.get_setting("chat_pick4", False) is True,
        "extra_draws": db.get_setting("extra_draws", False) is True,
        "web_auto": modes.web_auto_pref(),
        "quick_test": bool(db.get_setting("quick_test", False)),
        "fix_people": bool(db.get_setting("fix_people", False)),
        "chat_pose": bool(db.get_setting("chat_pose", False)),
        "auto_negative": bool(db.get_setting("auto_negative", True)),
        "add_words": bool(db.get_setting("add_words", True)),
        "blank_bubbles": bool(db.get_setting("blank_bubbles", True)),
        "retry_people": bool(db.get_setting("retry_people", False)),
        "pose_reader": pose.status(),
        "auto_negative_about": images.AUTO_NEGATIVE_ABOUT,
        "face_finder": {"ready": faces.have_model(), "error": faces.state.get("error", "")},
        "job_switch": bool(db.get_setting("job_switch", True)),
        "builder_model": db.get_setting("builder_model", "auto") or "auto",
        "builder_auto": _builder_auto(),
        "default_ctx": db.get_setting("default_ctx", 8192),
        "generation": {**DEFAULT_GEN, **(db.get_setting("generation", {}) or {})},
        "sampling_mode": _sampling_mode(),
        "sampling_now": _sampling_now(),
        "no_repeat": db.get_setting("no_repeat", "stories"),
        "fast_replies": bool(db.get_setting("fast_replies", True)),
        "self_heal": bool(db.get_setting("self_heal", True)),
        "auto_tidy": bool(db.get_setting("auto_tidy", True)),
        "gpu_cooldown": bool(db.get_setting("gpu_cooldown", True)),
        "auto_memory": bool(db.get_setting("auto_memory", True)),
        "cpu_quick_answers": bool(db.get_setting("cpu_quick_answers", True)),
        "online_checks": online_checks(),
        "auto_update": autoupdate.status(),
    }


def _sampling_now() -> dict[str, Any] | None:
    """The loaded chat model's recommended settings, for the Creativity card in Settings."""
    model = db.get_model(llm.manager.model_id) if llm.manager.model_id else None
    if not model:
        return None
    rec = sampling.recommended(model["name"], llm.model_info(model), think=False)
    return {"model": model["name"], "label": rec["label"], "temperature": rec["temperature"],
            "top_p": rec.get("top_p"), "top_k": rec.get("top_k"), "min_p": rec.get("min_p"),
            "speed_up": llm.manager.spec}


def _builder_auto() -> dict[str, Any] | None:
    """What "Automatic" picks as the building model right now (None = no recommended Coding model installed)."""
    pick = db.get_setting("builder_model", "auto")
    db_pick = pick if pick and pick != "auto" else None
    if db_pick:
        return None
    m = jobswitch.builder()
    return {"id": m["id"], "name": m["name"]} if m else None


@router.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return _settings()


@router.put("/api/settings")
def put_settings(s: SettingsIn) -> dict[str, Any]:
    if s.hf_token is not None:
        db.set_setting("hf_token", s.hf_token.strip())
    if s.civitai_token is not None:
        db.set_setting("civitai_token", s.civitai_token.strip())
    if s.civitai_nsfw is not None:
        db.set_setting("civitai_nsfw", s.civitai_nsfw)
    if s.auto_swap is not None:
        db.set_setting("auto_swap", s.auto_swap)
    if s.auto_compact is not None:
        db.set_setting("auto_compact", s.auto_compact)
    if s.auto_continue is not None:
        db.set_setting("auto_continue", s.auto_continue)
    if s.self_heal is not None:
        db.set_setting("self_heal", s.self_heal)
    if s.auto_tidy is not None:
        db.set_setting("auto_tidy", s.auto_tidy)
    if s.gpu_cooldown is not None:
        db.set_setting("gpu_cooldown", s.gpu_cooldown)
    if s.auto_memory is not None:
        db.set_setting("auto_memory", s.auto_memory)
    if s.cpu_quick_answers is not None:
        db.set_setting("cpu_quick_answers", s.cpu_quick_answers)
    if s.auto_load_on_start is not None:
        db.set_setting("auto_load_on_start", s.auto_load_on_start)
    if s.keep_warm is not None:
        db.set_setting("keep_warm", s.keep_warm)
        if not s.keep_warm:
            warm.preloader.cancel(wait=0)
    if s.artifacts is not None:
        db.set_setting("artifacts", s.artifacts)
    if s.pictures is not None:
        db.set_setting("pictures", s.pictures)
    if s.web_auto is not None:
        db.set_setting("web_auto", s.web_auto)
    if s.face_fix is not None:
        db.set_setting("face_fix", s.face_fix)
        if s.face_fix:
            faces.fetch_in_background()
    if s.clip_check is not None:
        db.set_setting("clip_check", s.clip_check)
    for key in ("scene_check", "scene_check_redraw", "selfcheck_judge", "story_refs", "auto_character_voices", "voice_moods"):
        if getattr(s, key) is not None:
            db.set_setting(key, getattr(s, key))
    if s.both_sides is not None:
        db.set_setting("both_sides", s.both_sides)
    if s.light_text_reader is not None:
        db.set_setting("light_text_reader", s.light_text_reader)
    if s.look_check is not None:
        db.set_setting("look_check", s.look_check)
        if s.look_check:
            tagger.fetch_in_background()
    for key in ("face_match", "look_tune", "learn_usuals", "best_model_auto"):
        if getattr(s, key) is not None:
            db.set_setting(key, getattr(s, key))
    if s.picture_check is not None:
        db.set_setting("picture_check", s.picture_check)
        if s.picture_check:
            tagger.fetch_in_background()
    if s.auto_picture_model is not None:
        db.set_setting("auto_picture_model", s.auto_picture_model)
    if s.story_keeper is not None:
        db.set_setting("story_keeper", s.story_keeper)
    if s.split_people is not None:
        db.set_setting("split_people", s.split_people)
    if s.fix_people is not None:
        db.set_setting("fix_people", s.fix_people)
        if s.fix_people:
            pose.fetch_in_background()  # finds each body in the finished picture (CPU only, one download)
    if s.chat_pose is not None:
        db.set_setting("chat_pose", s.chat_pose)
    if s.quick_test is not None:
        db.set_setting("quick_test", s.quick_test)
    if s.chat_pick4 is not None:
        db.set_setting("chat_pick4", s.chat_pick4)
    if s.extra_draws is not None:
        db.set_setting("extra_draws", s.extra_draws)
    if s.people_two_pass is not None:
        db.set_setting("people_two_pass", s.people_two_pass)
        if s.people_two_pass:
            pose.fetch_in_background()
            tagger.fetch_auto()
    if s.retry_people is not None:
        db.set_setting("retry_people", s.retry_people)
        if s.retry_people:
            pose.fetch_in_background()
    if s.auto_negative is not None:
        db.set_setting("auto_negative", s.auto_negative)
    if s.add_words is not None:
        db.set_setting("add_words", s.add_words)
    if s.blank_bubbles is not None:
        db.set_setting("blank_bubbles", s.blank_bubbles)
    if s.job_switch is not None:
        db.set_setting("job_switch", s.job_switch)
        if not s.job_switch:
            jobswitch.switch.forget()
    if s.builder_model is not None:
        db.set_setting("builder_model", s.builder_model.strip() or "auto")
    if s.default_ctx is not None:
        db.set_setting("default_ctx", s.default_ctx)
    if s.generation is not None:
        db.set_setting("generation", {k: v for k, v in s.generation.items() if k in DEFAULT_GEN})
    if s.sampling_mode is not None:
        db.set_setting("sampling_mode", s.sampling_mode)
    if s.no_repeat is not None:
        db.set_setting("no_repeat", s.no_repeat)
    if s.fast_replies is not None:
        db.set_setting("fast_replies", s.fast_replies)
        if s.fast_replies:
            db.set_setting("spec_off_models", [])  # give every model another try
            db.set_setting("spec_off", {})
    if s.online_checks is not None:
        db.set_setting("online_checks", s.online_checks)
    if s.auto_update is not None:
        db.set_setting("auto_update", s.auto_update)
    return _settings()


