"""Burrow's web server: the API the UI talks to, plus the UI itself."""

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
from . import bestmodel, looktune, resume, toolfix, usuals  # noqa: F401 - v0.92.0 to v0.94.0
from . import attachments, autoupdate, calc, chatfirst, helpful, coder, coding, compare, connectors, docmake, helper, importer, meaning, miniapp, modes, prompts, quickopen, skills, styles, openai_api, sampling, tls, video, websearch, writing, you
from . import browse, crashlog, designer, folder, gameart, gameart_more, mctest, sharepack, storypack
from . import backup, backupfolder, colorize, comic, editor, engine_jobs, keeper, music, novel, talk, figure, story_clips, storymap, voice_plus, guard, busy, cards, lettering, cleanup, diag, image_tools, known, lock, phone, pictures, story, training, upkeep, voice
from . import autolog, autopilot, catalog, doctor, fixit, safeupdate, selfheal, selftest
from . import modeltest, projectcheck, selfcheck, selfhelp
from . import agent, goals, inbox, learn, storypilot
from . import smarts  # noqa: F401  (v0.82.0 picture check listener, blanks)
from . import scenecheck, picturecheck, refpics  # noqa: F401  (v1.1.0 picture checks; v1.1.2 reference pictures)
from . import ahead, avstudio, bridges, design, three, mc, mcserver, gamemaker, apps, dupes, everyday, faster, feel, flows, learning, msgbox, notify, recipes, reuse, scanner, speedup, speedwatch, studio, threads, tidy, tuneup
from . import usage, extras
from . import health as healthcheck
from . import context as ctxm
from .vram import RoomError, swapper

DEFAULT_GEN = {"temperature": 0.8, "top_p": 0.95, "min_p": 0.05, "max_tokens": 4096}
CONTINUE_PROMPT = ("[Continue your last reply exactly where it stopped, mid-sentence if needed. Do not repeat anything and do not add any preamble.]")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    config.MAIN_LOOP = asyncio.get_running_loop()  # v0.90.2: jobs started from helper threads are run here
    db.connect()
    catalog.adopt()  # v0.54.0: models another Windows account downloaded into the shared folder, with their details
    scan_local_models()
    scan_image_models()
    catalog.note_all()
    swapper.start_watchdog()
    backup.cleanup_tmp()
    styles.clear_incognito()  # v0.22.0: incognito chats never outlive a restart
    reapply = asyncio.create_task(phone.on_start())
    secure = asyncio.create_task(tls.on_start())  # the https address for phones (only while phone access is on)
    night = asyncio.create_task(autoupdate.night_watch())  # does nothing unless automatic installs are on
    ready = asyncio.create_task(startup.auto_load())  # v0.31.0: the chat model loads by itself, so it's ready on open
    checked = asyncio.create_task(safeupdate.on_start())  # v0.43.0: a new version tests itself (and can go back)
    healthy = asyncio.create_task(healthcheck.watch())  # v0.43.0: health check on open + auto tidy while open
    piloted = asyncio.create_task(autopilot.watch())  # v0.44.0: models on autopilot (only while you're away)
    notify.watch_pictures()  # v0.49.0: a pop-up when long picture jobs finish (only while Burrow is open)
    reminders = asyncio.create_task(everyday.reminder_watch())  # v0.65.0: calendar pop-ups (only while Burrow is open)
    goaled = asyncio.create_task(goals.resume_waiting())  # v0.46.0: big goals carry on after a restart
    trashed = asyncio.create_task(_trash_watch())  # v0.90.1: chats in the Trash for a day are deleted for good
    from . import modelalerts
    alerts = asyncio.create_task(modelalerts.watch())  # v0.100.0: a weekly Inbox card for new models that fit (online only)
    resume.on_start()  # v0.92.0: jobs left unfinished last time become one "Carry on?" card
    looktune.listen()  # v0.93.0: a trained look gets its strength tuned per picture model
    from . import lighthelper
    lighthelper.listen()  # v0.98.0: a lighter text reader, kept only if pictures look the same
    if db.get_setting("face_match", True) and pictures.image_models() and db.list_characters():
        from . import facematch  # v0.93.0 face match checkers (processor only, once, about 190 MB)
        facematch.fetch_in_background("real")
        facematch.fetch_in_background("anime")
    if db.get_setting("face_fix", True) and pictures.image_models():
        faces.fetch_in_background()  # the small face finder for touch-ups (once, about 40 MB)
    if db.get_setting("look_check", True) and pictures.image_models():
        tagger.fetch_auto()  # v0.35.0: the look check reads pictures with the tagger (CPU, once, about 450 MB)
    if not db.get_setting("one_picture_reset", False):  # 2026-12-19 (Ben): one good picture per ask, for everyone
        db.set_setting("chat_pick4", False)
        db.set_setting("extra_draws", False)
        db.set_setting("one_picture_reset", True)
    if not db.get_setting("people_extras_reset", False):  # v0.7.22: these group-picture extras are now off for everyone
        for key in ("fix_people", "retry_people", "chat_pose"):
            db.set_setting(key, False)
        db.set_setting("people_extras_reset", True)
    if (db.get_setting("people_two_pass", True) or db.get_setting("fix_people", False)) and pictures.image_models():
        pose.fetch_in_background()  # the body finder for group pictures (once, about 335 MB, CPU only)
        if db.get_setting("people_two_pass", True):
            tagger.fetch_auto()  # tells who is who in group pictures by their colors (once, ~470 MB, CPU)
    threading.Thread(target=known.warm, name="known-tags", daemon=True).start()  # the character tag list (~1 s)
    if meaning.embedder.on():  # v0.28.0: catch up on chats written since the last start (processor only)
        threading.Thread(target=meaning.index_all, name="meaning-index", daemon=True).start()
    yield
    resume.stop()  # before the job managers stop, so a normal close still leaves the "Carry on?" list
    reapply.cancel()
    ready.cancel()
    checked.cancel()
    healthy.cancel()
    piloted.cancel()
    goaled.cancel()
    trashed.cancel()
    alerts.cancel()
    reminders.cancel()
    secure.cancel()
    await tls.front.stop()
    night.cancel()
    warm.preloader.cancel(wait=0)
    await websearch.box.stop()
    await mcserver.stop_all()
    await apps.stop_all()
    await training.trainer.shutdown()
    await video.manager.shutdown()
    await editor.manager.shutdown()
    await engine_jobs.manager.shutdown()
    await voice_plus.engine.stop()
    await images.manager.shutdown()
    await comfy.manager.shutdown()
    await helper.helper.stop()
    await llm.manager.shutdown()
    await asyncio.to_thread(faster.put_power_plan_back)  # v0.57.0: the Windows power plan you had before
    await downloads.manager.shutdown()
    db.close()


# No /docs, /redoc or /openapi.json: a full map of the API helps nobody but someone poking at it.
app = FastAPI(title=config.APP_NAME, version=config.VERSION, lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(cards.router)
app.include_router(resume.router)
app.include_router(usuals.router)  # v0.94.0
app.include_router(bestmodel.router)  # v0.94.0
app.include_router(styles.router)
app.include_router(skills.router)
app.include_router(connectors.router)
app.include_router(meaning.router)
app.include_router(speedup.router)
app.include_router(faster.router)
app.include_router(speedwatch.router)
app.include_router(msgbox.router)
app.include_router(threads.router)
app.include_router(tidy.router)
app.include_router(dupes.router)
app.include_router(recipes.router)
app.include_router(scanner.router)
app.include_router(bridges.router)
app.include_router(usage.router)  # v0.77.0
app.include_router(extras.router)  # v1.1.0 every other kind of model on the Models page
app.include_router(everyday.router)
app.include_router(learning.router)
app.include_router(studio.router)
app.include_router(avstudio.router)
app.include_router(design.router)
app.include_router(three.router)
app.include_router(mc.router)
app.include_router(mcserver.router)
app.include_router(gamemaker.router)
app.include_router(apps.router)
app.include_router(flows.router)
app.include_router(docmake.router)
app.include_router(miniapp.router)
app.include_router(importer.router)
app.include_router(desktop.router)
app.include_router(startup.router)
app.include_router(prompts.router)
app.include_router(quickopen.router)
app.include_router(helper.router)
app.include_router(coder.router)
app.include_router(autoupdate.router)
app.include_router(you.router)
app.include_router(writing.router)
app.include_router(compare.router)
app.include_router(openai_api.router)
app.include_router(tls.router)
app.include_router(story.router)
app.include_router(image_tools.router)
app.include_router(upkeep.router)
app.include_router(cleanup.router)
app.include_router(lock.router)
app.include_router(phone.router)
app.include_router(backup.router)
app.include_router(backupfolder.router)
app.include_router(diag.router)
app.include_router(video.router)
app.include_router(voice.router)
app.include_router(pictures.router)
app.include_router(training.router)
app.include_router(busy.router)
app.include_router(known.router)
app.include_router(lettering.router)
app.include_router(keeper.router)
app.include_router(editor.router)
app.include_router(voice_plus.router)
app.include_router(comic.router)
app.include_router(storymap.router)
app.include_router(novel.router)
app.include_router(music.router)
app.include_router(talk.router)
app.include_router(figure.router)
app.include_router(colorize.router)  # v0.90.0 Manga Colorizer
app.include_router(story_clips.router)
app.include_router(crashlog.router)
app.include_router(gameart_more.router)
app.include_router(mctest.router)
app.include_router(gameart.router)
app.include_router(designer.router)
app.include_router(browse.router)
app.include_router(sharepack.router)
app.include_router(storypack.router)
app.include_router(folder.router)
app.include_router(autolog.router)
app.include_router(healthcheck.router)
app.include_router(fixit.router)
app.include_router(doctor.router)
app.include_router(safeupdate.router)
app.include_router(autopilot.router)
app.include_router(selftest.router)
app.include_router(selfcheck.router)  # v0.83.1 Check chat answers
app.include_router(projectcheck.router)  # v0.91.0 Check project chats
app.include_router(picturecheck.router)  # v1.1.0 Check pictures
app.include_router(modeltest.router)  # v0.84.0 Test models
app.include_router(inbox.router)
app.include_router(agent.router)
app.include_router(goals.router)
from . import watch as _watch  # noqa: E402 - v0.96.0 videos and recordings in chats
app.include_router(_watch.router)
from . import subs as _subs  # noqa: E402 - v0.97.0 forgotten subscriptions
app.include_router(_subs.router)
from . import askall as _askall  # noqa: E402 - v0.97.0 one question across all your things
app.include_router(_askall.router)
from . import longclip as _longclip  # noqa: E402 - v0.99.0 long clips from one picture (FastPAN2)
app.include_router(_longclip.router)
from . import soundclip as _soundclip  # noqa: E402 - v1.2.1 clips with sound (LTX-2.5)
app.include_router(_soundclip.router)
from . import animatrial as _animatrial  # noqa: E402 - v1.2.1 Anima Turbo side-by-side trial
app.include_router(_animatrial.router)
from . import storytest as _storytest  # noqa: E402 - v1.2.1 planner + writer blind test
app.include_router(_storytest.router)
from . import library as _library  # noqa: E402 - v0.100.0 one Library page for everything made
app.include_router(_library.router)
app.include_router(learn.router)
app.include_router(storypilot.router)
app.include_router(feel.router)
app.include_router(notify.router)
app.include_router(reuse.router)
app.include_router(tuneup.router)
app.middleware("http")(autoupdate.middleware)  # notes when someone last used Burrow (night-time updates wait for quiet)
app.middleware("http")(lock.middleware)
app.middleware("http")(guard.middleware)  # added last = runs first: bad Host refused, safety headers on everything


@app.exception_handler(llm.LoadError)
async def _load_error(_req: Any, e: llm.LoadError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": e.code, "details": e.details}, status_code=409)


@app.exception_handler(images.ImageError)
async def _image_error(_req: Any, e: images.ImageError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": e.code, "details": e.details}, status_code=409)


@app.exception_handler(video.VideoError)
async def _video_error(_req: Any, e: video.VideoError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": e.code, "details": e.details}, status_code=409)


@app.exception_handler(RoomError)
async def _room_error(_req: Any, e: RoomError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": e.code, "details": e.details}, status_code=409)


@app.exception_handler(civitai.CivitaiError)
async def _civitai_error(_req: Any, e: civitai.CivitaiError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": "civitai_error", "details": e.details}, status_code=502)


@app.exception_handler(hf.HubError)
async def _hub_error(_req: Any, e: hf.HubError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": "hub_error"}, status_code=502)


@app.exception_handler(httpx.HTTPError)
async def _net_error(_req: Any, e: httpx.HTTPError) -> JSONResponse:
    """A website Burrow asked (Mojang, Modrinth, GitHub...) didn't answer: a plain message instead of a bare 500."""
    return JSONResponse({"detail": "Couldn't reach the website this needs. Check the internet connection and try again "
                                   f"in a minute. ({e.__class__.__name__})", "code": "offline"}, status_code=502)


def _404(what: str = "Not found") -> HTTPException:
    return HTTPException(404, what)


# ---------------- system ----------------

@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "app": config.APP_NAME, "version": config.VERSION}


@app.get("/api/gpu/watch")
async def gpu_watch() -> dict[str, Any]:
    """v0.45.0 graphics card watcher: heat, power, memory and how busy it is, now and over the last minutes."""
    return await asyncio.to_thread(gpu.watch)


@app.get("/api/tools/ready")
def tools_ready() -> dict[str, bool]:
    """2026-12-19 which tool pages have their model (All tools shows Ask examples only for those)."""
    return chatfirst.tools_ready()


@app.get("/api/system")
async def system() -> dict[str, Any]:
    du = shutil.disk_usage(config.MODELS_DIR)
    return {
        "app": config.APP_NAME, "desktop": host.DESKTOP,
        "version": config.VERSION,
        "gpu": await asyncio.to_thread(gpu.status),  # nvidia-smi can take a moment; keep replies streaming meanwhile
        "llm": llm.manager.status(),
        "image": {**comfy.manager.status(), "vram_mb": await comfy.manager.vram_mb(),
                  "ram_mb": warm.rss_mb(comfy.manager.pid()),
                  "jobs_busy": busy.gpu_jobs()},
        **swapper.status(),
        "chat_autoload": startup.can_auto_load(),  # Send loads your chat model by itself
        "helper_picked": bool(helper.picked_id()),  # v0.37.1: picture and clip prompts are written by it, no swap
        "job_switch": jobswitch.switch.status(),
        "training": training.trainer.status(),
        "safety_mb": config.VRAM_SAFETY_MB,
        "ram_floor_mb": config.RAM_FLOOR_MB,
        "disk": {"free": du.free, "total": du.total},
        "updating": _updating(),  # an update started elsewhere (or at night): open tabs show it
    }


def _updating() -> bool:
    u = updater.status()
    return u["state"] == "running" and u["quiet_s"] < 900


# ---------------- storage ----------------

@app.get("/api/storage")
async def storage_overview() -> dict[str, Any]:
    return await asyncio.to_thread(storage.overview)


@app.post("/api/storage/{key}/speed-test")
async def storage_speed_test(key: str) -> dict[str, Any]:
    if swapper.lock.locked() or busy.gpu_jobs() or llm.manager.status()["state"] == "loading" \
            or downloads.manager.busy():
        raise HTTPException(409, "Burrow is busy loading a model, making pictures or downloading. Try again when "
                                 "it's done, so the test doesn't slow anything down (or get slowed down itself).")
    warm.preloader.cancel(wait=1)
    try:
        return await asyncio.to_thread(storage.speed_test, key)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


# ---------------- settings ----------------
class AttachIn(BaseModel):
    name: str = Field(..., max_length=300)
    data: str = Field(..., max_length=36 * 1024 * 1024)  # base64 (25 MB of file)
    mime: str = Field("", max_length=200)
# ---------------- characters ----------------
# ---------------- conversations ----------------

class ConversationIn(BaseModel):
    title: str | None = None
    incognito: bool = False
    character_id: str | None = None
    system_prompt: str | None = None
    project_id: str | None = None


class ConversationPatch(BaseModel):
    title: str | None = None
    system_prompt: str | None = None
    settings: dict[str, Any] | None = None
    project_id: str | None = None  # "" takes the chat out of its project
    pinned: bool | None = None


@app.get("/api/conversations")
def list_conversations(project_id: str | None = None) -> list[dict[str, Any]]:
    convs = db.list_conversations(project_id)
    with db.tx() as conn:  # v0.77.0 filter chats with pictures
        pics = {r[0] for r in conn.execute("SELECT DISTINCT conversation_id FROM message_pictures")}
    for c in convs:  # v0.77.0 a spinner on chats still replying
        task = _chat_tasks.get(c["id"])
        c["busy"] = bool(task and not task.done())
        c["has_pictures"] = c["id"] in pics
    return convs


PREVIEW_MAX = 150_000  # characters: bigger pages show an icon instead of a little preview


@app.get("/api/artifacts")
def list_artifacts() -> list[dict[str, Any]]:
    """Every page, picture, diagram, document and code file the AI has made, across all chats (newest version of
    each, like Claude's Artifacts page)."""
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for m in db.artifact_messages():
        try:
            found = artifacts.parse(m["content"] or "")["artifacts"]
        except Exception:  # noqa: BLE001 - one odd reply must not hide every other artifact
            continue
        for a in found:
            if not a["complete"] or not a["content"].strip():
                continue
            key = (m["conversation_id"], a["id"])
            if key in seen:  # an older copy of one we already have: count it as a version
                seen[key]["versions"] += 1
                continue
            seen[key] = {"id": a["id"], "title": a["title"], "type": a["type"], "language": a["language"],
                         "conversation_id": m["conversation_id"], "chat_title": m["chat_title"], "project_id": m["project_id"],
                         "message_id": m["id"], "updated_at": m["created_at"], "versions": 1,
                         "preview": a["content"] if a["type"] in ("html", "svg") and len(a["content"]) <= PREVIEW_MAX else ""}
    return sorted(seen.values(), key=lambda x: -x["updated_at"])


@app.post("/api/conversations")
def create_conversation(c: ConversationIn) -> dict[str, Any]:
    project = db.get_project(c.project_id) if c.project_id else None
    if c.project_id and not project:
        raise _404("Project not found")
    char_id = c.character_id or (project or {}).get("character_id")
    character = db.get_character(char_id) if char_id else None
    system_prompt = c.system_prompt if c.system_prompt is not None else (character or {}).get("system_prompt", "")
    title = c.title or (f"Chat with {character['name']}" if character else "New chat")
    conv = db.create_conversation(title, character["id"] if character else None, system_prompt,
                                  (character or {}).get("greeting", ""), project["id"] if project else None)
    if project:
        db.touch_project(project["id"])
    if c.incognito:  # v0.22.0: not listed, not searched, no memories, deleted when you leave it
        conv = db.update_conversation(conv["id"], {"settings": {**(conv.get("settings") or {}), "incognito": True}}) or conv
    elif project and project.get("defaults"):  # v0.77.0 a project remembers its style and modes
        conv = db.update_conversation(conv["id"], {"settings": project_settings(conv.get("settings") or {}, project["defaults"])}) or conv
    return {**conv, "messages": db.list_messages(conv["id"])}


def project_settings(settings: dict[str, Any], d: dict[str, Any]) -> dict[str, Any]:
    """v0.77.0 a new chat in a project starts with the style and modes the project's chats used last."""
    out = dict(settings)
    for k in ("think", "web"):
        v = d.get(k)
        if v in ("on", "off"):
            out[k] = v == "on"
    if d.get("style"):
        out["style"] = d["style"]
    return out


def _tri(v: Any) -> str:
    return "auto" if v is None else "on" if v else "off"


@app.get("/api/conversations/{cid}")
def get_conversation(cid: str) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    task = _chat_tasks.get(cid)
    return {**conv, "messages": db.list_messages(cid), "versions": db.list_versions(cid),
            "busy": bool(task and not task.done()), "story": _is_story(conv)}


@app.patch("/api/conversations/{cid}")
def patch_conversation(cid: str, p: ConversationPatch) -> dict[str, Any]:
    data = p.model_dump(exclude_none=True)
    if "project_id" in data:
        if data["project_id"] == "":
            data["project_id"] = None
        elif not db.get_project(data["project_id"]):
            raise _404("Project not found")
    out = db.update_conversation(cid, data)
    if not out:
        raise _404("Conversation not found")
    if "settings" in data and out.get("project_id") and not (out.get("settings") or {}).get("incognito"):
        st = out.get("settings") or {}  # v0.77.0 the project remembers this chat's style and modes
        db.update_project(out["project_id"], {"defaults": {"think": _tri(st.get("think")), "web": _tri(st.get("web")),
                                                           "style": str(st.get("style") or "")}})
    return out


@app.delete("/api/conversations/{cid}")
@app.post("/api/conversations/{cid}/delete")  # v0.21.0: sent when the tab closes during the Undo wait
def delete_conversation(cid: str) -> dict[str, bool]:
    conv = db.get_conversation(cid)
    if conv and not (conv.get("settings") or {}).get("incognito"):
        db.trash_conversation(cid)  # v0.90.1 to the Trash for a day; incognito chats still go at once
        return {"ok": True, "trash": True}
    _delete_for_good(cid)
    return {"ok": True}


def _delete_for_good(cid: str) -> None:
    db.delete_conversation(cid)
    pictures.tidy(cid)
    attachments.delete_chat(cid)


def empty_old_trash() -> int:
    """Chats that have been in the Trash for a day are deleted for good (on open, then every half hour)."""
    due = db.trash_due()
    for cid in due:
        try:
            _delete_for_good(cid)
        except Exception:  # noqa: BLE001 - try again next time
            pass
    return len(due)


async def _trash_watch() -> None:
    while True:
        try:
            await asyncio.to_thread(empty_old_trash)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(1800)


@app.get("/api/trash")
def get_trash() -> dict[str, Any]:
    now = time.time()
    return {"hours": db.TRASH_HOURS, "chats": [
        {"id": c["id"], "title": c["title"], "project_id": c.get("project_id"), "updated_at": c["updated_at"],
         "trashed": c["settings"].get("trashed"),
         "left_s": max(0, int(db.TRASH_HOURS * 3600 - (now - float(c["settings"].get("trashed") or now))))}
        for c in db.list_trash()]}


@app.post("/api/trash/{cid}/restore")
def restore_from_trash(cid: str) -> dict[str, bool]:
    if not db.restore_conversation(cid):
        raise _404("That chat isn't in the Trash")
    return {"ok": True}


@app.delete("/api/trash/{cid}")
def delete_from_trash(cid: str) -> dict[str, bool]:
    conv = db.get_conversation(cid)
    if not conv or not (conv.get("settings") or {}).get("trashed"):
        raise _404("That chat isn't in the Trash")
    _delete_for_good(cid)
    return {"ok": True}


@app.delete("/api/trash")
def empty_trash() -> dict[str, int]:
    ids = [c["id"] for c in db.list_trash()]
    for cid in ids:
        _delete_for_good(cid)
    return {"deleted": len(ids)}


@app.post("/api/conversations/{cid}/attachments")
def add_attachment(cid: str, body: AttachIn) -> dict[str, Any]:
    """Upload a picture or file for the message you're writing (sent with it when you press Send)."""
    if not db.get_conversation(cid):
        raise _404("Conversation not found")
    try:
        return attachments.save(cid, body.name, body.data, body.mime)
    except attachments.AttachmentError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/conversations/{cid}/attachments/{aid}")
def get_attachment(cid: str, aid: str) -> Response:
    """A picture (PNG) or the text Burrow read from a file."""
    if not db.get_conversation(cid):
        raise _404("Conversation not found")
    try:
        p = attachments.image_path(cid, aid)
        if p:
            return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})
        text = attachments.text_of(cid, aid)
    except attachments.AttachmentError:
        text = ""
    if not text:
        raise _404("Attachment not found")
    return PlainTextResponse(text)


def _check_summary(cid: str, edited_id: str | None = None) -> None:
    """Forget the summary if a message it covers was edited or deleted (it is rebuilt on the next send)."""
    conv = db.get_conversation(cid)
    if not conv or not conv.get("summary_upto"):
        return
    done, _recent, valid = ctxm.split_history(conv, db.list_messages(cid))
    if not valid or (edited_id and any(m["id"] == edited_id for m in done)):
        db.set_summary(cid, "", "")


@app.delete("/api/conversations/{cid}/messages/{mid}")
def delete_messages_from(cid: str, mid: str) -> dict[str, Any]:
    db.delete_messages_from(cid, mid)
    db.prune_versions(cid)
    pictures.tidy(cid)
    _check_summary(cid)
    return {"messages": db.list_messages(cid), "versions": db.list_versions(cid)}


@app.post("/api/conversations/{cid}/messages/{mid}/branch")
def branch_from(cid: str, mid: str) -> dict[str, Any]:
    """Put this message and everything after it aside as another version (used before resending an edit)."""
    msg = db.get_message(mid)
    if not msg or msg["conversation_id"] != cid:
        raise _404("Message not found")
    db.archive_tail(cid, mid)
    pictures.tidy(cid)
    _check_summary(cid)
    return {"messages": db.list_messages(cid), "versions": db.list_versions(cid)}


@app.post("/api/conversations/{cid}/messages/{mid}/rewind")
def rewind_to(cid: str, mid: str) -> dict[str, Any]:
    """v0.59.0 rewind to here: everything after this message is put aside (kept as another version, so Undo brings it
    back), and the chat carries on from here as if the rest never happened."""
    msgs = db.list_messages(cid)
    idx = next((i for i, m in enumerate(msgs) if m["id"] == mid), None)
    if idx is None:
        raise _404("Message not found")
    if idx == len(msgs) - 1:
        return {"messages": msgs, "versions": db.list_versions(cid), "undo": ""}
    anchor = db.archive_tail(cid, msgs[idx + 1]["id"])
    pictures.tidy(cid)
    _check_summary(cid)
    conv = db.get_conversation(cid) or {}
    st = dict(conv.get("settings") or {})
    if (st.get("keeper") or {}).get("upto") and st["keeper"]["upto"] not in {m["id"] for m in msgs[: idx + 1]}:
        st["keeper"] = {**st["keeper"], "upto": ""}  # the story keeper reads the story again from what's left
        db.update_conversation(cid, {"settings": st})
    vers = db.list_versions(cid).get(anchor or "", []) if anchor is not None else []
    return {"messages": db.list_messages(cid), "versions": db.list_versions(cid), "undo": vers[-1]["id"] if vers else ""}


@app.post("/api/conversations/{cid}/versions/{vid}")
def switch_version(cid: str, vid: str) -> dict[str, Any]:
    if not db.switch_version(cid, vid):
        raise _404("That version is gone")
    pictures.tidy(cid)
    _check_summary(cid)
    return {"messages": db.list_messages(cid), "versions": db.list_versions(cid)}


class MessageEdit(BaseModel):
    content: str


@app.patch("/api/conversations/{cid}/messages/{mid}")
def edit_message(cid: str, mid: str, m: MessageEdit) -> dict[str, Any]:
    msg = db.get_message(mid)
    if not msg or msg["conversation_id"] != cid:
        raise _404("Message not found")
    db.update_message(mid, m.content)
    _check_summary(cid, mid)
    return {"messages": db.list_messages(cid)}


class ChatIn(BaseModel):
    content: str = ""
    regenerate: bool = False  # True: drop the last reply and write a new one
    cont: bool = False  # True: keep writing the last reply where it stopped
    speaker: str | None = None  # group scenes: which character answers (None = Burrow picks)
    nudge: bool = False  # group scenes: the next character talks without a new message from you
    research: bool = False  # v0.23.0 Research mode: many searches and pages, then a report with sources
    browser: bool = False  # v0.50 Browser in chat: the locked browser does the job first
    attachments: list[str] = Field(default_factory=list, max_length=20)  # uploaded pictures / files to send with it
    retry: str = ""  # v0.75.0 retry with options: "shorter" | "longer" | "detail" | "simpler" (with regenerate)
    feedback: str = Field("", max_length=400)  # v0.77.0 thumbs down: what went wrong (with regenerate)


def _approx_tokens(text: str) -> int:
    return ctxm.approx_tokens(text)


RETRY_NOTES = {
    "shorter": "Write this reply again, clearly shorter than before: keep only what matters most.",
    "longer": "Write this reply again, longer and fuller than before.",
    "detail": "Write this reply again with more detail: add specifics, examples and steps.",
    "simpler": "Write this reply again in simpler words, as if for a beginner.",
}

def feedback_note(text: str) -> str:
    """v0.77.0 the user marked the last version of this reply as bad and said why."""
    return ("The user didn't like the last version of this reply. What was wrong: "
            f"{' '.join(text.split())[:400]}. Write it again and fix exactly that.")


def lessons_note(conv: dict[str, Any]) -> str:
    """v0.77.0 what the user asked to be remembered from thumbs-down notes in this chat."""
    ls = [str(x).strip()[:200] for x in ((conv.get("settings") or {}).get("lessons") or []) if str(x).strip()][-5:]
    return ("In this chat the user asked you to keep these in mind: " + "; ".join(ls) + ".") if ls else ""


LATE_HEAD = "[Burrow's notes for this reply (the user doesn't see them; don't mention them)]"


def late_block(notes: str) -> str:
    return f"{LATE_HEAD}\n{notes}\n[End of notes]\n\n"


def with_late_notes(messages: list[dict[str, Any]], notes: str) -> list[dict[str, Any]]:
    """Put the notes that change from message to message (see context.compose_system) in front of the newest user
    message. Only the copy sent to the engine changes; the saved chat stays as it is."""
    block = late_block(notes)
    out = list(messages)
    for i in range(len(out) - 1, -1, -1):
        m = out[i]
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, list):  # pictures stay first, the notes go just before the words
            at = next((k for k, part in enumerate(c) if part.get("type") == "text"), len(c))
            out[i] = {**m, "content": [*c[:at], {"type": "text", "text": block.rstrip()}, *c[at:]]}
        else:
            out[i] = {**m, "content": block + str(c or "")}
        return out
    if out and out[0].get("role") == "system":  # no user message to carry them: the instructions get them
        out[0] = {**out[0], "content": (str(out[0]["content"]) + "\n\n" + notes).strip()}
    else:
        out.insert(0, {"role": "system", "content": notes})
    return out


def build_prompt(conv: dict[str, Any], history: list[dict[str, Any]], ctx: int, reserve: int,
                 system: str | None = None, see: bool = False) -> list[dict[str, Any]]:
    """System prompt + as much recent history as fits in the model's context window.

    Pictures attached to the last few messages go along as real pictures when `see` is on (the model's picture
    reader is loaded); otherwise, and for older ones, the AI reads "[picture: name]"."""
    system = (conv.get("system_prompt") or "" if system is None else system).strip()
    budget = max(ctx - reserve - _approx_tokens(system), 256)
    picked: list[dict[str, Any]] = []
    used = 0
    shown_msgs = 0
    for m in reversed(history):
        if m["role"] not in ("user", "assistant"):
            continue
        content = m["content"]
        images: list[dict[str, Any]] = []
        notes = []
        for a in attachments.of(m):
            if a.get("kind") == "image":
                if see and shown_msgs < attachments.RECENT_PICTURE_MESSAGES:
                    images.append(a)
                else:
                    notes.append(f"[picture: {a.get('name', 'picture')}]")
            elif a.get("kind") == "file":
                notes.append(f"[attached file: {a.get('name', 'file')} (its text is under FILES above)]")
        if images:
            shown_msgs += 1
        if notes:
            content = (content + "\n\n" if content else "") + " ".join(notes)
        t = _approx_tokens(content) + attachments.PICTURE_TOKENS * len(images)
        if picked and used + t > budget:
            break
        picked.append({"role": m["role"], "content": content, "_images": images})
        used += t
    picked.reverse()
    # Some chat templates refuse two turns in a row from the same side (group scenes make that common): join them.
    merged: list[dict[str, Any]] = []
    for m in picked:
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1] = {"role": m["role"], "content": merged[-1]["content"] + "\n\n" + m["content"],
                          "_images": merged[-1]["_images"] + m["_images"]}
        else:
            merged.append(m)
    picked = merged
    # Most chat templates expect the first turn after the system prompt to be the user's.
    while picked and picked[0]["role"] == "assistant" and len(picked) > 1 and not system:
        picked.pop(0)
    out: list[dict[str, Any]] = []
    for m in picked:
        imgs = m.pop("_images")
        urls = [u for u in (attachments.data_url(conv.get("id", ""), a["id"]) for a in imgs) if u] if imgs else []
        if urls and m["role"] == "user":
            m["content"] = [*({"type": "image_url", "image_url": {"url": u}} for u in urls),
                            {"type": "text", "text": m["content"] or "(see the picture)"}]
        out.append(m)
    return ([{"role": "system", "content": system}] if system else []) + out


# Part of the AI's memory that attached files may use (the rest is for the chat itself and the reply).
FILES_SHARE = 0.4
AUTO_CONTINUE = 3  # v0.29.0: times a long answer may keep going by itself
PROJECT_SHARE = 0.3  # v0.28.0: most of the memory a project's always-on knowledge may fill


async def _picture_reader() -> AsyncIterator[Any]:
    """Make sure the loaded chat model can see pictures: reload it with its picture reader if it has one.
    Yields progress steps (SSE strings) and finally True (it can see) or False (it reads "[picture: name]")."""
    st = llm.manager.status()
    if st.get("vision"):
        yield True
        return
    model = db.get_model(st.get("model_id") or "")
    if not model or not llm.vision_file(model):
        yield _sse({"type": "step", "id": "see", "state": "error",
                    "text": "This chat model can't see pictures, so it only reads their names. Get its picture "
                            "reader in Models (Add picture reading), or use a model that can see."})
        yield False
        return
    yield _sse({"type": "step", "id": "see", "text": "Turning on picture reading (reloading the chat model)"})
    last = db.get_setting("last_model", {}) or {}
    ctx = int(last.get("ctx") or st.get("ctx") or 8192) if last.get("model_id") == model["id"] else int(st["ctx"] or 8192)
    try:
        await llm.manager.load(model["id"], ctx, last.get("gpu_layers") if last.get("model_id") == model["id"] else None,
                               vision=True)
    except llm.LoadError as e:
        yield _sse({"type": "step", "id": "see", "state": "error",
                    "text": f"Couldn't turn on picture reading ({str(e).splitlines()[0]}). Loading the model again."})
        try:
            await llm.manager.load(model["id"], ctx)
        except llm.LoadError:
            pass
        yield False
        return
    yield _sse({"type": "step", "id": "see", "text": "Picture reading is on", "state": "done"})
    yield True


def _sse(obj: dict[str, Any]) -> str:
    return f"data: {json.dumps(obj)}\n\n"


def _gen(conv: dict[str, Any], text: str | None = None) -> dict[str, Any]:
    global_gen = {**DEFAULT_GEN, **(db.get_setting("generation", {}) or {})}
    chat_gen = sampling.old_chat_custom(conv["settings"].get("generation") or {})
    gen = {**global_gen, **{k: v for k, v in chat_gen.items() if k in ("max_tokens",)}}
    # v0.39.1: code, a mod or a lookup asked in a story chat is answered like any assistant chat: no "warmed up"
    # story temperature and no "stop repeating phrases" (it made names in code come out misspelled, because code
    # has to repeat the same names), and careful settings for exact work.
    technical = bool(text) and modes.real_task(text or "")
    story = _is_story(conv) and not technical
    gen["think"] = _think(conv, text, story)
    # v0.74.2: on automatic, a simple "why" gets a short think and hard work a long one (models with levels only)
    auto_think = not isinstance(conv["settings"].get("think"), bool)
    gen["think_level"] = modes.think_level(text, story) if text and gen["think"] and auto_think else None
    model = db.get_model(llm.manager.model_id) if llm.manager.model_id else None
    no_repeat = False if technical else _no_repeat(conv, story)
    picked = sampling.resolve(
        model_name=(model or {}).get("name", ""), info=llm.model_info(model) if model else {},
        think=gen["think"], story=story, mode=_sampling_mode(), global_gen=global_gen, chat_gen=chat_gen,
        no_repeat=no_repeat)
    gen.update(picked)
    if technical and picked.get("source") != "chat" and float(gen.get("temperature") or 0.8) > TECH_TEMP:
        gen["temperature"] = TECH_TEMP
        gen["label"] = f"{gen.get('label', '')} (steadier for exact work)".strip()
    return gen


TECH_TEMP = 0.6  # code and facts: the makers' own "precise" setting for most current models


async def _texture_reply(conv: dict[str, Any], said: str, art: dict[str, str]) -> StreamingResponse:
    """v0.52.0: a texture asked for in a chat: the Game art texture maker paints 4 real pictures and turns each into a
    16×16 texture. The chat shows them under the reply (no chat model needed)."""
    from . import gameart
    t0 = time.time()
    user_msg = db.add_message(conv["id"], "user", said)
    if conv["title"] == "New chat":
        db.update_conversation(conv["id"], {"title": said.strip().splitlines()[0][:48]})
    try:
        a = await gameart.start_texture(gameart.TextureIn(what=art["what"], kind=art["kind"]))
        text = (f"I'm drawing **{art['what']}** as a Minecraft {art['kind']} texture with the Game art texture maker. "
                "It paints 4 real pictures and turns each one into a 16×16 texture, so you get 4 versions to pick from "
                "below. Then download the one you like, or open it in Game art to edit the pixels or put it into a mod.")
        step = {"text": "Sent to the Game art texture maker (4 versions)", "state": "done"}
    except HTTPException as e:
        a = None
        text = f"I'd draw this with the Game art texture maker, but it can't start: {e.detail}"
        step = {"text": "The Game art texture maker couldn't start", "state": "error"}
    msg = db.add_message(conv["id"], "assistant", text)
    msg = db.set_stats(msg["id"], {"secs": round(time.time() - t0, 1), "tokens": 0, "tps": 0, "steps": [step]}) or msg
    if a:
        conv = db.get_conversation(conv["id"]) or conv
        s = conv.get("settings") or {}
        db.update_conversation(conv["id"], {"settings": {**s, "art": {**(s.get("art") or {}), msg["id"]: a["id"]}}})
    if conv.get("project_id"):
        db.touch_project(conv["project_id"])

    async def events() -> AsyncIterator[str]:
        yield _sse({"type": "user", "message": user_msg})
        yield _sse({"type": "step", "id": "art", **step})
        yield _sse({"type": "content", "text": text})
        yield _sse({"type": "done", "message": msg, "truncated": False})
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def _told_goal(conv: dict[str, Any], said: str, g: dict[str, Any]) -> StreamingResponse:
    user_msg = db.add_message(conv["id"], "user", said)
    goals.tell(g["id"], said)
    text = ("Got it. I've passed this to the big goal that's working in this chat: it reads it at its next step and "
            "carries on without starting over. Stop it from the Inbox if you'd rather it stopped.")
    msg = db.add_message(conv["id"], "assistant", text)
    step = {"text": "Added to the running goal", "state": "done"}
    msg = db.set_stats(msg["id"], {"secs": 0, "tokens": 0, "tps": 0, "steps": [step]}) or msg

    async def events() -> AsyncIterator[str]:
        yield _sse({"type": "user", "message": user_msg})
        yield _sse({"type": "step", "id": "goal", **step})
        yield _sse({"type": "content", "text": text})
        yield _sse({"type": "done", "message": msg, "truncated": False})
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


async def _design_reply(conv: dict[str, Any], said: str, want: dict[str, Any]) -> StreamingResponse:
    """v0.87.0: a Minecraft look asked for in a chat: the Pixel Designer makes a design sheet (or a 3D model / building)
    and the chat shows it under the reply as it fills in. With no chat model that can run, a texture ask falls back
    to the Game art texture maker (it needs only the picture model)."""
    t0 = time.time()
    plan = await asyncio.to_thread(designer.check, "texture" if want["kind"] == "sheet" else want["kind"])
    if plan["verdict"] == "none" and want["kind"] in ("sheet", "texture"):
        what = want.get("name") or (coding.texture_request(said) or {}).get("what") or said[:120]
        return await _texture_reply(conv, said, {"what": what, "kind": want.get("tex_kind") or "item"})
    user_msg = db.add_message(conv["id"], "user", said)
    if conv["title"] == "New chat":
        db.update_conversation(conv["id"], {"title": said.strip().splitlines()[0][:48]})
    name = want.get("name") or ""
    how = (f"Your picture model ({plan['image']['name']}) draws first drafts, then {plan['chat']['name']} fixes the "
           "real pixels" + (" and looks at each one." if plan["chat"].get("sees") else ".")) if plan["verdict"] == "both" \
        else f"{plan['chat'].get('name') or 'Your chat model'} designs them pixel by pixel."
    did = ""
    try:
        if plan["verdict"] == "none":
            raise HTTPException(409, plan["chat"].get("reason") or "No chat model can run on this PC.")
        if want["kind"] == "sheet":
            d = designer.start_sheet(want["what"], want.get("tex_kind") or "item", int(want.get("count") or 4),
                                     conv["id"], name)
            text = (f"I'm designing {d['count']} Minecraft-style versions of **{name or 'it'}** as a design sheet of real "
                    f"{d['size']}×{d['size']} {d['tex_kind']} textures in the Pixel Designer. {how} The sheet fills in "
                    "below as each version is finished. Open any version to change it in plain words, or download it.")
            step = {"text": f"Design sheet started ({d['count']} versions)", "state": "done"}
        elif want["kind"] == "texture":  # v1.1.3 one whole block (side, top and bottom), shown as a cube
            d = designer.chat_job("texture", want["what"], want.get("tex_kind") or "block")
            start = f" It starts from a real Minecraft {d['starter']}, then gets your changes." if d.get("starter") else ""
            text = (f"I'm designing this Minecraft {d['tex_kind']} pixel by pixel in the Pixel Designer, with its "
                    f"side, top and bottom faces.{start} {how} It shows below as a 3D block when it's ready; ask "
                    "me for changes right here, or download it for a mod.")
            step = {"text": "Pixel Designer started (a whole block)", "state": "done"}
        else:
            d = designer.chat_job(want["kind"], want["what"])
            label = "building" if want["kind"] == "build" else "3D block model"
            text = (f"I'm designing this as a Minecraft {label} in the Pixel Designer, made of real "
                    f"{'blocks' if want['kind'] == 'build' else 'boxes'}. {how.replace('pixels', 'design')} It shows "
                    "below when it's ready, and you can ask for changes there.")
            step = {"text": f"Pixel Designer started ({label})", "state": "done"}
        did = d["id"]
    except HTTPException as e:
        text = f"I'd design this in the Pixel Designer, but it can't start: {e.detail}"
        step = {"text": "The Pixel Designer couldn't start", "state": "error"}
    msg = db.add_message(conv["id"], "assistant", text)
    msg = db.set_stats(msg["id"], {"secs": round(time.time() - t0, 1), "tokens": 0, "tps": 0, "steps": [step]}) or msg
    if did:
        conv = db.get_conversation(conv["id"]) or conv
        s = conv.get("settings") or {}
        db.update_conversation(conv["id"], {"settings": {**s, "designs": {**(s.get("designs") or {}), msg["id"]: did}}})
    if conv.get("project_id"):
        db.touch_project(conv["project_id"])

    async def events() -> AsyncIterator[str]:
        yield _sse({"type": "user", "message": user_msg})
        yield _sse({"type": "step", "id": "design", **step})
        yield _sse({"type": "content", "text": text})
        yield _sse({"type": "done", "message": msg, "truncated": False})
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def _pick_kind(conv: dict[str, Any], user_msg: dict[str, Any] | None, history: list[dict[str, Any]]) -> dict[str, Any]:
    """v0.45.1: in a project where Burrow decides, the first message picks the chat: a clear story or role-play ask
    gets the Storyteller, anything else the normal assistant. Decided once per chat."""
    s = conv.get("settings") or {}
    if (not user_msg or s.get("kind") or conv.get("character_id") or (s.get("group") or [])
            or db.project_kind(conv["project_id"]) != "auto"
            or sum(1 for m in history if m["role"] == "user") != 1):
        return conv
    kind = "story" if modes.story_request(user_msg["content"]) else "assistant"
    data: dict[str, Any] = {"settings": {**s, "kind": kind}}
    if kind == "story":
        teller = next((c for c in db.list_characters() if c["name"] == "Storyteller"), None)
        if teller:
            data.update(character_id=teller["id"], system_prompt=teller.get("system_prompt", ""))
    return db.update_conversation(conv["id"], data) or conv


def _is_story(conv: dict[str, Any]) -> bool:
    """Story or character chats (v0.45.1: not assistant projects, or project chats Burrow decided aren't stories)."""
    return modes.is_story_chat(conv)


def _sampling_mode() -> str:
    """"model" = each model's recommended settings (default), "mine" = the Creativity slider in Settings.
    Before v0.11.0 there was only the slider: if you had moved it away from 0.8, keep using your setting."""
    mode = db.get_setting("sampling_mode", None)
    if mode in ("model", "mine"):
        return mode
    t = (db.get_setting("generation", {}) or {}).get("temperature")
    return "mine" if t is not None and abs(float(t) - 0.8) > 1e-6 else "model"


def _no_repeat(conv: dict[str, Any], story: bool) -> bool:
    """"Stop repeating phrases": per chat on/off, else Settings (stories = story and character chats only)."""
    v = conv["settings"].get("no_repeat")
    if isinstance(v, bool):
        return v
    pick = db.get_setting("no_repeat", "stories")
    return pick == "all" or (pick == "stories" and story)


def _think(conv: dict[str, Any], text: str | None = None, story: bool | None = None) -> bool:
    """'Think first' per chat: True / False, or automatic (the default since v0.18.0): decided per message by
    modes.needs_thinking. Without a message (estimates), guess as before: off for Storyteller, on otherwise."""
    v = conv["settings"].get("think")
    if isinstance(v, bool):
        return v
    if text is None:
        return _ai_name(conv) != "Storyteller"
    return modes.needs_thinking(text, _is_story(conv) if story is None else story)


def _ctx_now() -> tuple[int, str]:
    st = llm.manager.status()
    if st["state"] == "ready" and st.get("ctx"):
        return int(st["ctx"]), "loaded"
    swapped = (swapper.swapped_out or {}).get("ctx")
    if swapped:
        return int(swapped), "resting"
    return int(db.get_setting("default_ctx", 8192)), "default"


def _ai_name(conv: dict[str, Any]) -> str:
    c = db.get_character(conv["character_id"]) if conv.get("character_id") else None
    return c["name"] if c else "Assistant"


@app.get("/api/conversations/{cid}/context")
def conversation_context(cid: str) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    ctx, source = _ctx_now()
    gen = _gen(conv)
    msgs = db.list_messages(cid)
    if project:  # v0.28.0: big project knowledge only sends the parts that match the latest message
        last = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
        project, _ = meaning.fit_project(project, last, int(ctx * PROJECT_SHARE))
    out = ctxm.usage(conv, project, msgs, ctx, int(gen.get("max_tokens") or 1024))
    return {**out, "ctx_source": source, "auto_compact": bool(db.get_setting("auto_compact", True)),
            "think": gen["think"], "think_mode": modes.mode_of(conv, "think"), "web_mode": modes.mode_of(conv, "web"),
            "web_auto": modes.web_auto_allowed()}


async def _compact(conv: dict[str, Any], project: dict[str, Any] | None, history: list[dict[str, Any]],
                   ctx: int, max_tokens: int, force: bool,
                   on_progress: Any = None) -> int:
    """Fold old messages into the summary. Returns how many messages were folded (0 = nothing to do)."""
    if conv["id"] in _folding and not force:
        return 0  # the helper is already folding these in the background; the chat still fits meanwhile
    fold = ctxm.plan_fold(conv, project, history, ctx, max_tokens, force)
    if not fold:
        return 0
    done, _recent, _ = ctxm.split_history(conv, history)
    old = conv.get("summary", "") if done else ""
    summary = await ctxm.summarize(old, fold, ctx, llm.manager.chat_stream, _ai_name(conv), on_progress)
    db.set_summary(conv["id"], summary, fold[-1]["id"])
    conv["summary"], conv["summary_upto"] = summary, fold[-1]["id"]
    return len([m for m in fold if m["role"] in ("user", "assistant")])


_folding: set[str] = set()  # chats whose older messages are being summarized in the background right now


async def _early_compact(cid: str) -> None:
    """v0.39.1: after a reply, when the chat has passed EARLY_AT of its memory and a helper model is picked, the helper
    summarizes the older messages on the processor in the background. The newest messages stay word for word; the
    character, the project's notes and the story keeper's sheet are separate and always kept. Without a helper,
    nothing happens here (the chat model still folds at 80%, just before a reply, as before)."""
    from . import helper as helper_mod
    if cid in _folding or not db.get_setting("auto_compact", True):
        return
    conv = db.get_conversation(cid)
    if not conv or (conv.get("settings") or {}).get("incognito"):
        return
    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    history = db.list_messages(cid)
    ctx, _ = _ctx_now()
    max_tokens = int(_gen(conv).get("max_tokens") or 1024)
    fold = ctxm.plan_fold(conv, project, history, ctx, max_tokens, early=True)
    if not fold or not await helper_mod.helper.ensure():
        return
    _folding.add(cid)
    try:
        done, _recent, _ = ctxm.split_history(conv, history)
        upto = conv.get("summary_upto", "")
        old = conv.get("summary", "") if done else ""
        out_max = min(900, max(300, ctx // 8), helper_mod.CTX // 4)
        summary = await ctxm.summarize(old, fold, helper_mod.CTX, helper_mod.helper.stream, _ai_name(conv),
                                       out_max=out_max)
        now = db.get_conversation(cid)
        if not now or now.get("summary_upto", "") != upto or not db.get_message(fold[-1]["id"]):
            return  # the chat changed meanwhile (summary edited, messages deleted): try again after the next reply
        db.set_summary(cid, summary, fold[-1]["id"])
    except Exception:  # noqa: BLE001 - a background tidy-up never bothers the chat
        return
    finally:
        _folding.discard(cid)
    _start_preread(cid)


# v0.74.2 Ready before Send. Summarizing older messages changes the start of the chat, so the engine would have to
# read the whole chat again before the next reply. That reading is done now, in the background, while you read or
# type. Sending cancels it at once (what was read so far still counts).
_pre: dict[str, dict[str, Any]] = {}   # per chat: what the last reply's prompt was built with
_preread_task: dict[str, Any] = {"task": None}


def _cancel_preread() -> None:
    t = _preread_task.get("task")
    if t and not t.done():
        t.cancel()
    _preread_task["task"] = None


def _preread_messages(cid: str) -> list[dict[str, Any]] | None:
    p = _pre.get(cid)
    conv = db.get_conversation(cid)
    if not p or not conv:
        return None
    done, recent, valid = ctxm.split_history(conv, db.list_messages(cid))
    if not valid or not recent or recent[-1]["role"] != "assistant":
        return None
    system = ctxm.compose_system(conv, p["project"], conv.get("summary", "") if done else "", recent, p["speaker"], [])
    seen = reuse.with_sent_notes(cid, recent, "") if p["sticky"] else recent
    return build_prompt(conv, ctxm.label_turns(conv, seen), p["ctx"], ctxm.reply_reserve(p["max_tokens"], p["ctx"]),
                        system, see=p["see"])


def _start_preread(cid: str) -> None:
    st = llm.manager.status()
    if (not db.get_setting("read_ahead", True) or st["state"] != "ready" or st["model_id"] != (_pre.get(cid) or {}).get("model")
            or not reuse.preread_ok(st["model_id"])):
        return
    _cancel_preread()
    _preread_task["task"] = config.background(_preread(cid, st["model_id"]))


async def _preread(cid: str, model_id: str) -> None:
    try:
        for _ in range(180):  # the story keeper or a draft is writing: wait for the engine to be free
            if llm.manager.active <= 0:
                break
            await asyncio.sleep(1)
        else:
            return
        msgs = _preread_messages(cid)
        if not msgs or llm.manager.status()["model_id"] != model_id:
            return
        read = 0
        async for ev in llm.manager.chat_stream(msgs, {"max_tokens": 1, "temperature": 0.0, "think": False,
                                                       "lane": "main"}):
            if ev["type"] == "timings":
                read = int(ev["timings"].get("prompt_n") or 0)
        reuse.note_preread(cid, model_id, read)
    except Exception:  # noqa: BLE001 - reading ahead is a bonus: it never bothers the chat
        return


@app.post("/api/conversations/{cid}/compact")
async def compact_now(cid: str) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    if llm.manager.status()["state"] != "ready":
        raise llm.LoadError("Load a chat model first: it writes the summary.", code="not_loaded")
    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    ctx, _ = _ctx_now()
    try:
        n = await _compact(conv, project, db.list_messages(cid), ctx, int(_gen(conv).get("max_tokens") or 1024), True)
    except RuntimeError as e:
        raise HTTPException(502, str(e)) from e
    return {"folded": n, **conversation_context(cid)}


class SummaryIn(BaseModel):
    summary: str = Field(..., max_length=200_000)


@app.put("/api/conversations/{cid}/summary")
def edit_summary(cid: str, s: SummaryIn) -> dict[str, Any]:
    """Let the user fix the summary by hand (or clear it to rebuild it)."""
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    db.set_summary(cid, s.summary.strip(), conv.get("summary_upto", "") if s.summary.strip() else "")
    return conversation_context(cid)


@app.post("/api/conversations/{cid}/summary-to-project")
def summary_to_project(cid: str) -> dict[str, Any]:
    """Save this chat's summary as a project note, so new chats in the project know what happened."""
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    if not conv.get("project_id"):
        raise HTTPException(400, "This chat isn't in a project.")
    if not (conv.get("summary") or "").strip():
        raise HTTPException(400, "This chat has no summary yet. Press \"Summarize now\" first.")
    return db.add_note(conv["project_id"], f"Story so far: {conv['title']}", conv["summary"].strip())


# ---------------- search, story facts, export ----------------

@app.get("/api/search")
def search(q: str = "") -> list[dict[str, Any]]:
    return db.search(q[:200])


def _require_ready() -> None:
    if llm.manager.status()["state"] != "ready":
        raise llm.LoadError("Load a chat model first: it reads the chat for you.", code="not_loaded")


FACTS_NOTE = "Story facts"


def _facts_note(project: dict[str, Any]) -> dict[str, Any] | None:
    return next((n for n in project.get("notes", []) if n["title"] == FACTS_NOTE), None)


def _fact_lines(note: dict[str, Any] | None) -> list[str]:
    """The saved facts: each "- " line of the project's Story facts note."""
    if not note:
        return []
    return [ln.strip()[2:].strip() for ln in note["content"].splitlines() if ln.strip().startswith("- ") and ln.strip()[2:].strip()]


def _new_since_facts(conv: dict[str, Any], history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    upto = conv.get("facts_upto") or ""
    idx = next((i for i, m in enumerate(history) if m["id"] == upto), -1)
    return history[idx + 1:]


CHAT_FACTS = "story_facts"  # v0.85.1 a chat outside a project keeps its saved facts in its own settings


def _chat_facts(conv: dict[str, Any]) -> list[str]:
    return [str(x).strip() for x in (conv.get("settings") or {}).get(CHAT_FACTS) or [] if str(x).strip()]


def _set_chat_facts(conv: dict[str, Any], facts: list[str]) -> None:
    settings = dict(conv.get("settings") or {})
    settings[CHAT_FACTS] = [" ".join(x.split())[:500] for x in facts if x.strip()][:300]
    db.update_conversation(conv["id"], {"settings": settings})


def chat_facts_note(conv: dict[str, Any]) -> str:
    """v0.85.1 the saved story facts of a chat that isn't in a project (a project's facts are in its notes)."""
    if conv.get("project_id"):
        return ""
    facts = _chat_facts(conv)[-80:]
    return ("Story facts for this chat (keep the story true to them):\n" + "\n".join(f"- {x}" for x in facts)) if facts else ""


def _facts_state(conv: dict[str, Any]) -> dict[str, Any]:
    """v0.85.1: everything the Story facts window shows for one chat."""
    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    note = _facts_note(project) if project else None
    history = [m for m in db.list_messages(conv["id"]) if m["role"] in ("user", "assistant")]
    return {"in_project": bool(project), "project_name": (project or {}).get("name", ""),
            "pending": conv.get("facts_pending") or [], "saved": _fact_lines(note) if project else _chat_facts(conv),
            "note_id": note["id"] if note else "", "new_messages": len(_new_since_facts(conv, history)),
            "upto": conv.get("facts_upto") or ""}


@app.get("/api/conversations/{cid}/facts")
def facts_list(cid: str) -> dict[str, Any]:
    """The chat's story facts: the ones waiting for you, and the ones already saved in the project."""
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    return _facts_state(conv)


@app.post("/api/conversations/{cid}/facts")
async def suggest_facts(cid: str) -> dict[str, Any]:
    """Ask the loaded model which new facts from this chat belong in the project's notes. v0.85.1: the
    suggestions are kept with the chat ("waiting for you") until you add or dismiss them."""
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    _require_ready()
    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    history = [m for m in db.list_messages(cid) if m["role"] in ("user", "assistant")]
    new = _new_since_facts(conv, history)
    if not new:
        return {**_facts_state(conv), "facts": [], "found": 0}
    if project:
        notes = "\n\n".join(f"{n['title']}\n{n['content']}" for n in project.get("notes", []) if n.get("enabled"))
        have = _fact_lines(_facts_note(project))
    else:  # v0.85.1 chats outside a project keep their own list
        have = _chat_facts(conv)
        notes = (FACTS_NOTE + "\n" + "\n".join(f"- {x}" for x in have)) if have else ""
    ctx, _ = _ctx_now()
    facts = await ctxm.suggest_facts(notes, new, ctx, llm.manager.chat_stream, _ai_name(conv))
    saved = {x.lower() for x in have}
    fresh = [f for f in facts if f.strip() and f.strip().lower() not in saved]
    db.set_facts_pending(cid, [*(conv.get("facts_pending") or []), *fresh])
    db.update_conversation(cid, {"facts_upto": new[-1]["id"]})
    conv = db.get_conversation(cid) or conv
    return {**_facts_state(conv), "facts": fresh, "found": len(fresh), "new_messages": len(new)}


class FactsIn(BaseModel):
    facts: list[str] = Field(default_factory=list, max_length=100)  # add these to the project's Story facts
    drop: list[str] = Field(default_factory=list, max_length=100)  # take these off the waiting list
    upto: str = ""


@app.post("/api/conversations/{cid}/facts/save")
def save_facts(cid: str, f: FactsIn) -> dict[str, Any]:
    """Add the picked facts to the project's "Story facts" note (made if missing) and take the handled ones off
    the chat's waiting list."""
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    if f.upto:
        db.update_conversation(cid, {"facts_upto": f.upto})
    facts = [" ".join(x.split()) for x in f.facts if x.strip()]
    gone = {" ".join(x.split()).lower() for x in [*f.drop, *f.facts]}
    db.set_facts_pending(cid, [x for x in conv.get("facts_pending") or [] if x.lower() not in gone])
    note = None
    if facts and not conv.get("project_id"):  # v0.85.1 kept with the chat itself
        conv = db.get_conversation(cid) or conv
        have = _chat_facts(conv)
        low = {x.lower() for x in have}
        _set_chat_facts(conv, [*have, *[x for x in facts if x.lower() not in low]])
    elif facts:
        project = db.get_project(conv["project_id"]) or {}
        note = _facts_note(project)
        have = {x.lower() for x in _fact_lines(note)}
        lines = "\n".join(f"- {x}" for x in facts if x.lower() not in have)
        if note and lines:
            note = db.update_note(note["id"], {"content": (note["content"].rstrip() + "\n" + lines).strip()})
        elif lines:
            note = db.add_note(conv["project_id"], FACTS_NOTE, lines)
    return {"note": note, **_facts_state(db.get_conversation(cid) or conv)}


class SavedFactsIn(BaseModel):
    facts: list[str] = Field(default_factory=list, max_length=2000)


@app.put("/api/conversations/{cid}/facts/saved")
def set_saved_facts(cid: str, f: SavedFactsIn) -> dict[str, Any]:
    """Fix or remove saved facts. Any other writing in the Story facts note (not a "- " line) is kept."""
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    if not conv.get("project_id"):  # v0.85.1 a chat's own list
        _set_chat_facts(conv, f.facts)
        return _facts_state(db.get_conversation(cid) or conv)
    project = db.get_project(conv["project_id"]) or {}
    note = _facts_note(project)
    if not note:
        raise _404("This project has no Story facts note yet")
    other = [ln for ln in note["content"].splitlines() if not ln.strip().startswith("- ")]
    lines = [f"- {' '.join(x.split())}" for x in f.facts if x.strip()]
    db.update_note(note["id"], {"content": "\n".join([*other, *lines]).strip()})
    return _facts_state(conv)


def _words(text: str) -> int:
    import re
    return len(re.findall(r"[\w'’-]+", text))


def _export_pictures(m: dict[str, Any], cid: str, fmt: str) -> str:
    """Picture tags in an exported reply: the finished pictures in the book page, nothing in Markdown / text."""
    if "<picture" not in m["content"] or m["role"] != "assistant":
        return m["content"]
    done = {p["idx"]: p["image_ids"] for p in pictures.list_for(cid) if p["message_id"] == m["id"] and p["state"] == "done"}
    n = iter(range(10_000))

    def put(_: Any) -> str:
        ids = done.get(next(n)) or []
        return "".join(f"\n\n@@PIC:{i}@@\n\n" for i in ids) if fmt in ("html", "epub") else ""
    return re.sub(r"\n{3,}", "\n\n", pictures.TAG_RE.sub(put, m["content"])).strip()


def _export_chapters(convs: list[dict[str, Any]], mode: str, fmt: str) -> list[tuple[str, list[str]]]:
    chapters = []
    for conv in convs:
        msgs = [m for m in db.list_messages(conv["id"]) if m["role"] in ("user", "assistant") and m["content"].strip()]
        msgs = [{**m, "content": _export_pictures(m, conv["id"], fmt)} for m in msgs]
        ai = _ai_name(conv)
        if mode == "story":
            parts = [m["content"].strip() for m in msgs if m["role"] == "assistant"]
        else:
            parts = [f"**{'You' if m['role'] == 'user' else ai}:** {m['content'].strip()}" if fmt != "txt"
                     else f"{'You' if m['role'] == 'user' else ai}: {m['content'].strip()}" for m in msgs]
        chapters.append((conv["title"], parts))
    return chapters


def _export_epub(convs: list[dict[str, Any]], mode: str, title: str) -> bytes:
    from . import ebook
    from .markdown_lite import to_html

    def picture(iid: str) -> bytes | None:
        im = db.get_image(iid)
        return ebook.picture_jpeg(config.GALLERY_DIR / im["file"]) if im else None
    chapters = [(name, "\n".join(to_html(p) for p in parts)) for name, parts in _export_chapters(convs, mode, "epub")]
    return ebook.build(title, chapters, picture)


def _export_body(convs: list[dict[str, Any]], mode: str, fmt: str, title: str, chapters_on: bool) -> str:
    import html as _html
    chapters = _export_chapters(convs, mode, fmt)
    single = not chapters_on
    if fmt == "html":
        from .markdown_lite import to_html
        body = []
        for name, parts in chapters:
            if not single:
                body.append(f"<h2>{_html.escape(name)}</h2>")
            body.extend(re.sub(r"<p>@@PIC:([0-9a-f]+)@@</p>",
                               lambda m: f'<p class="pic"><img src="/api/images/{m.group(1)}/file" alt=""></p>', to_html(p))
                        for p in parts)
        return EXPORT_HTML.replace("{title}", _html.escape(title)).replace("{body}", "\n".join(body))
    out = [title if fmt == "txt" else f"# {title}", ""]
    for name, parts in chapters:
        if not single:
            out += [name if fmt == "txt" else f"## {name}", ""]
        for p in parts:
            out += [p, ""]
    return "\n".join(out)


EXPORT_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{max-width:40em;margin:3em auto;padding:0 1.2em;font:19px/1.7 Georgia,'Times New Roman',serif;color:#222;background:#fdfbf7}
h1{font-weight:normal;text-align:center;margin-bottom:2em}h2{font-weight:normal;margin-top:3em;page-break-before:always}
p{margin:0 0 1em;text-align:justify}p.pic{text-align:center}p.pic img{max-width:100%;border-radius:6px}blockquote{color:#555;border-left:3px solid #ccc;margin-left:0;padding-left:1em}
@media print{body{background:none;margin:0 auto}}</style></head>
<body><h1>{title}</h1>
{body}
</body></html>"""


def _export_response(convs: list[dict[str, Any]], mode: str, fmt: str, title: str, chapters_on: bool = False) -> Response:
    fmt = fmt if fmt in ("md", "txt", "html", "epub") else "md"
    mode = mode if mode in ("story", "chat") else "story"
    safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in title).strip() or "story"
    if fmt == "epub":
        return Response(_export_epub(convs, mode, title), media_type="application/epub+zip",
                        headers={"Content-Disposition": f'attachment; filename="{safe[:80]}.epub"'})
    text = _export_body(convs, mode, fmt, title, chapters_on)
    media = {"md": "text/markdown", "txt": "text/plain", "html": "text/html"}[fmt]
    disp = "inline" if fmt == "html" else "attachment"
    return Response(text, media_type=media + "; charset=utf-8",
                    headers={"Content-Disposition": f'{disp}; filename="{safe[:80]}.{fmt}"'})


@app.get("/api/conversations/{cid}/export")
def export_chat(cid: str, format: str = "md", mode: str = "story") -> Response:
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    return _export_response([conv], mode, format, conv["title"])


@app.get("/api/projects/{pid}/export")
def export_project(pid: str, format: str = "md", mode: str = "story") -> Response:
    p = _project_or_404(pid)
    convs = sorted(db.list_conversations(pid), key=lambda c: c["created_at"])
    return _export_response(convs, mode, format, p["name"], True)


@app.get("/api/conversations/{cid}/stats")
def chat_stats(cid: str) -> dict[str, Any]:
    msgs = db.list_messages(cid)
    return {"words_story": sum(_words(m["content"]) for m in msgs if m["role"] == "assistant"),
            "words_total": sum(_words(m["content"]) for m in msgs if m["role"] in ("user", "assistant"))}


async def _load_for_job(model_id: str, ctx: int, gpu_layers: int | None) -> None:
    waited = 0.0
    while busy.gpu_jobs() and waited < 600:  # let the current picture (or clip, or edit) finish first
        await asyncio.sleep(0.5)
        waited += 0.5
    if busy.gpu_jobs():
        raise llm.LoadError("pictures are still being made.", code="images_busy")
    await swapper.load_chat(model_id, ctx, gpu_layers, False)  # frees the image engine if it needs the room


async def _job_switch(conv: dict[str, Any], text: str, history: list[dict[str, Any]],
                      status: dict[str, Any]) -> AsyncIterator[str]:
    """Before a reply: switch to the building model (or back to the usual one) if that's turned on and needed."""
    plan = jobswitch.switch.plan(conv, text, history, _ai_name(conv))
    if not plan:
        return

    def step(text_: str, state: str = "active") -> str:
        return _sse({"type": "step", "id": "job", "text": text_, "state": state})

    back = db.get_setting("last_model") or {}
    if swapper.swapped_out:
        back = swapper.swapped_out
    ctx = int(status.get("ctx") or back.get("ctx") or db.get_setting("default_ctx", 8192))
    if plan["do"] == "to":
        b = plan["model"]
        why = f" ({plan['why']})" if plan.get("why") else ""  # v0.94.0: "best coder in your tests, 84%"
        yield step(f"Switching to {b['name']} for this job{why} (Settings → Building)")
        swapper.say(f"Switching to {b['name']}, the better model for "
                    f"{'writing' if plan.get('job') == 'writing' else 'building things'}…")
        try:
            await _load_for_job(b["id"], ctx, None)
            jobswitch.switch.remember({k: back.get(k) for k in ("model_id", "ctx", "gpu_layers")}, b["id"], conv["id"],
                                      plan.get("job") or "building")
            yield step(f"Using {b['name']} for this job{why}", "done")
        except llm.LoadError as e:
            yield step(f"Couldn't switch to {b['name']}: {e} Using your current model instead.", "error")
            if llm.manager.status()["state"] != "ready" and back.get("model_id"):
                await swapper.load_chat(back["model_id"], int(back.get("ctx") or ctx), back.get("gpu_layers"), False)
        finally:
            swapper.done()
    else:
        m = db.get_model(plan.get("model_id") or "")
        jobswitch.switch.forget()
        if not m:
            return
        yield step(f"Switching back to your usual model {m['name']}")
        swapper.say(f"Switching back to {m['name']}…")
        try:
            await _load_for_job(m["id"], int(plan.get("ctx") or ctx), plan.get("gpu_layers"))
            yield step(f"Back on {m['name']}", "done")
        except llm.LoadError as e:
            yield step(f"Couldn't switch back to {m['name']}: {e}", "error")
        finally:
            swapper.done()
    status.update(llm.manager.status())


async def _better_title(cid: str, stand_in: str, first: str) -> None:
    """v0.27.0: a short, Claude-like chat title written by the helper model (or the main one), after the first reply."""
    try:
        t = await helper.nice_title(first, llm.manager.chat_stream)
    except Exception:  # noqa: BLE001 - the stand-in title stays
        return
    c = db.get_conversation(cid)
    if t and c and c["title"] == stand_in:
        db.update_conversation(cid, {"title": t})


async def _role_switch(conv: dict[str, Any], status: dict[str, Any], code: bool = False) -> AsyncIterator[str]:
    """v0.27.0 roles: with "switch by itself" on, stories use the Writer and other chats use Smart (v0.41.0: and a
    coding question in a story uses Smart too)."""
    story = _is_story(conv) and not code
    want = helper.wanted_model(story)
    if not want or jobswitch.switch.active or status.get("model_id") == want or status.get("state") not in ("ready", "idle"):
        return
    if status.get("model_id") and status.get("model_id") == db.get_setting("hand_pick"):
        return  # a model you picked from the menu yourself always wins over switching by itself
    m = db.get_model(want)
    if not m:
        return
    role = "Writer" if story else "Smart"
    yield _sse({"type": "step", "id": "role", "text": f"Switching to {m['name']} (your {role} model)", "state": "active"})
    swapper.say(f"Switching to {m['name']}, your {role} model…")
    back = db.get_setting("last_model") or {}
    ctx = int(status.get("ctx") or back.get("ctx") or db.get_setting("default_ctx", 8192))
    try:
        await _load_for_job(m["id"], ctx, None)
        yield _sse({"type": "step", "id": "role", "state": "done",
                    "text": f"Using {m['name']} (your {role} model). To keep another one, pick it in the menu next "
                            "to Send: a model you pick yourself is never switched away."})
    except llm.LoadError as e:
        yield _sse({"type": "step", "id": "role", "text": f"Couldn't switch to {m['name']}: {e}", "state": "error"})
        if llm.manager.status()["state"] != "ready" and back.get("model_id"):
            await swapper.load_chat(back["model_id"], int(back.get("ctx") or ctx), back.get("gpu_layers"), False)
    finally:
        swapper.done()
    status.update(llm.manager.status())


async def _page_check(cid: str, text: str) -> AsyncIterator[str]:
    from . import chatfirst, pagecheck
    page = next((a for a in artifacts.parse(text)["artifacts"] if a.get("type") == "html"), None)
    if not page or not (page.get("content") or "").strip():
        return
    yield _sse({"type": "step", "id": "pagecheck", "text": "Checking the page at phone and PC size", "state": "active"})
    r = await pagecheck.check(page["content"])
    if not r.get("ran"):
        yield _sse({"type": "step", "id": "pagecheck", "text": "Couldn't open a browser to check the page", "state": "done"})
        return
    probs = r["problems"]
    if not probs:
        yield _sse({"type": "step", "id": "pagecheck", "text": "Checked at phone and PC size: looks right", "state": "done"})
        return
    yield _sse({"type": "step", "id": "pagecheck", "state": "done",
                "text": f"Checked at phone and PC size: {len(probs)} thing{'s' if len(probs) > 1 else ''} to fix"})
    chatfirst._card(cid, "The page check found: " + " ".join(probs)[:180], [
        {"label": "Fix them", "detail": " ".join(probs)[:200],
         "do": {"type": "send", "value": "Fix these problems the page check found, and change nothing else: "
                + " ".join(probs)[:900]}},
        {"label": "Leave it", "do": {"type": "skip", "value": ""}}], kind="go")


async def _self_check(content: list[str], notes: str, about: str, gen: dict[str, Any]) -> AsyncIterator[str]:
    """v0.41.0: before a coding reply is final, a quick checker and then the model re-read the code and fix mismatched
    names, wrong folders, old APIs and things never registered. The fixed answer replaces the draft on screen."""
    def step(text: str, state: str = "active") -> str:
        return _sse({"type": "step", "id": "check", "text": text, "state": state})

    text = "".join(content)
    loader = coding.minecraft(about)
    info = coding.cached(loader) if loader else None
    problems = coding.lint(text, info)
    yield step("Checking the code for mistakes" + (f" ({len(problems)} to look at)" if problems else ""))
    try:
        fixed, n, summary = await coding.review(text, problems, notes, llm.manager.chat_stream, gen)
    except Exception as e:  # noqa: BLE001 - the draft stays; never lose the answer over the check
        yield step(f"Couldn't finish checking the code ({str(e)[:120]})", "error")
        return
    left = coding.lint(fixed, info) if problems else []
    if n:
        content[:] = [fixed]
        yield _sse({"type": "replace", "text": fixed})
    if n and not left:
        yield step(f"Checked the code and fixed {n} {'thing' if n == 1 else 'things'}" + (f": {summary}" if summary else ""), "done")
    elif left:
        yield step((f"Fixed {n}, but " if n else "") + f"{len(left)} possible {'problem' if len(left) == 1 else 'problems'} "
                   f"left, for example: {left[0]}. “Build and check” under the reply tests it for real.", "error")
    else:
        yield step("Checked the code: no mistakes found", "done")


async def _fresh_later() -> None:
    """v0.57.0 fresh engines: the chat engine slowed down; restart it once nothing is running (checks for 10 min)."""
    for _ in range(60):
        await asyncio.sleep(10)
        if await faster.refresh_if_slow() or not faster.speed.restart_due:
            return


@app.post("/api/jobswitch/back")
async def job_switch_back() -> dict[str, Any]:
    """The "Switch back now" button."""
    a = jobswitch.switch.active
    if not a:
        return {"switched": False}
    jobswitch.switch.forget()
    back = a["back"]
    if back.get("model_id") and db.get_model(back["model_id"]):
        swapper.say("Switching back to your usual model…")
        try:
            await _load_for_job(back["model_id"], int(back.get("ctx") or 8192), back.get("gpu_layers"))
        finally:
            swapper.done()
    return {"switched": True, **llm.manager.status()}


_chat_tasks: dict[str, asyncio.Task[None]] = {}  # chat id -> the task writing its reply right now


def _think_budget(max_tokens: int) -> int:
    """How many tokens "Think first" may use before Burrow asks for the reply itself: half the reply length,
    but at least 600 and at most 1500."""
    return max(600, min(int(max_tokens or 1024) // 2, 1500))


@app.post("/api/conversations/{cid}/stop")
async def stop_chat(cid: str) -> dict[str, bool]:
    """The Stop button: end the reply being written (what's written so far is kept)."""
    task = _chat_tasks.get(cid)
    if not task or task.done():
        return {"ok": False}
    task.cancel()
    try:
        await asyncio.wait_for(asyncio.shield(task), 5)
    except (asyncio.CancelledError, asyncio.TimeoutError, Exception):  # noqa: BLE001
        pass
    return {"ok": True}


@app.post("/api/conversations/{cid}/chat")
async def chat(cid: str, body: ChatIn) -> StreamingResponse:
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    running = _chat_tasks.get(cid)
    if running and not running.done():
        raise HTTPException(409, "Burrow is still writing the last reply in this chat. Wait for it, or press Stop.")
    # v0.96.0 (batch 17, 9): a message in a chat where a big goal is working goes to the goal (read at its next step)
    # instead of starting a second job beside it
    working = (goals.running_in(cid) if body.content.strip() and not (body.cont or body.regenerate or body.nudge
               or body.attachments or body.research or body.browser) else None)
    if working:
        return _told_goal(conv, body.content, working)
    # v0.87.0: "what could my Minecraft item look like?" / "build me a castle in Minecraft" goes to the Pixel Designer
    # (a design sheet of real 16x16 textures, a 3D block model or a building), whichever chat model is loaded
    want = (designer.design_request(body.content) if body.content.strip() and not (body.cont or body.regenerate or
            body.nudge or body.attachments or body.research or body.browser) else None)
    if want and not ctxm.group_members(conv):
        return await _design_reply(conv, body.content, want)
    # v0.52.0: "make a Minecraft texture for…" is drawn by the Game art texture maker, not typed out by the chat model
    art = (coding.texture_request(body.content) if body.content.strip() and not (body.cont or body.regenerate or
           body.nudge or body.attachments or body.research or body.browser) else None)
    if art and not ctxm.group_members(conv):
        return await _texture_reply(conv, body.content, art)
    status = llm.manager.status()
    needs_swap = status["state"] != "ready" and swapper.swapped_out is not None
    loading = status["state"] == "loading"  # v0.31.0: sent while the model is still loading: it waits, then goes
    auto: asyncio.Task[None] | None = None
    if status["state"] != "ready" and not needs_swap and not loading and startup.can_auto_load():
        # v0.33.6: nothing loaded yet, but you have a chat model: load it now (same fit checks), then send
        auto = asyncio.create_task(startup.auto_load(delay=0))
        loading = True
        status = {**status, "model_name": (startup.pick()[0] or {}).get("name", "")}
    if status["state"] != "ready" and not needs_swap and not loading:
        raise llm.LoadError("No chat model is loaded yet. Pick one from the model menu at the top of the chat.",
                            code="not_loaded")
    swap_ctx = (swapper.swapped_out or {}).get("ctx") or 0

    history = db.list_messages(cid)
    user_msg = None
    cont_msg = None
    auto_title: tuple[str, str] | None = None  # (stand-in title, first message): a better title is written after the reply
    members = ctxm.group_members(conv)
    wanted = body.speaker
    if body.cont:
        if not history or history[-1]["role"] != "assistant":
            raise HTTPException(400, "There's no reply to continue.")
        cont_msg = history[-1]
    elif body.regenerate:
        if history and history[-1]["role"] == "assistant":
            wanted = wanted or history[-1].get("speaker") or None  # a new version comes from the same character
            db.archive_tail(cid, history[-1]["id"])  # the old reply stays as another version
            pictures.tidy(cid)  # its unfinished pictures are no longer wanted
            history = history[:-1]
    elif body.nudge:
        if not members:
            raise HTTPException(400, "Only group scenes can carry on without a message from you.")
    else:
        try:
            atts = attachments.pending(cid, body.attachments)
        except attachments.AttachmentError as e:
            raise HTTPException(400, str(e)) from e
        if any(a.get("kind") in ("video", "audio") for a in atts):  # v0.96.0 the reply needs what Burrow saw and heard
            from . import watch
            await watch.wait_ready(cid, [a["id"] for a in atts])
            atts = attachments.pending(cid, body.attachments)
        if not body.content.strip() and not atts:
            raise HTTPException(400, "Message is empty")
        last = history[-1] if history else None
        if (last and last["role"] == "user" and not atts and not attachments.of(last)
                and last["content"].strip() == body.content.strip()):
            # v0.83.6: the same message sent again after it got no reply (an error, a model that wasn't ready):
            # answer the one already there instead of showing it twice
            user_msg = last
        else:
            user_msg = db.add_message(cid, "user", body.content, attachments=atts)
            history.append(user_msg)
        is_default_title = conv["title"] == "New chat" or conv["title"].startswith("Chat with ")
        if is_default_title and sum(1 for m in history if m["role"] == "user") == 1:
            first = body.content.strip().splitlines()[0][:48] if body.content.strip() else atts[0]["name"][:48]
            db.update_conversation(cid, {"title": first})
            if body.content.strip():
                auto_title = (first, body.content.strip())
    if conv.get("project_id"):
        db.touch_project(conv["project_id"])
        conv = _pick_kind(conv, user_msg, history)

    project = db.get_project(conv["project_id"]) if conv.get("project_id") else None
    said = user_msg["content"] if user_msg else next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    gen = _gen(conv, "" if cont_msg else said)
    last_reply = next((m["content"] for m in reversed(history) if m["role"] == "assistant"), "")
    # v0.41.0 coding mode: a coding question gets calm settings, the coding model and a self-check, and never goes
    # through a story character
    code_mode = bool(said) and not cont_msg and not body.nudge and coding.wants_in(conv, said, last_reply)
    if code_mode:
        gen = coding.tune(gen, sampling.old_chat_custom(conv["settings"].get("generation") or {}))
        if conv["settings"].get("think") is not False:
            gen["think"] = True
    speaker = None
    if members and not code_mode:
        if cont_msg:
            wanted = cont_msg.get("speaker") or wanted
        speaker = ctxm.pick_speaker(members, history, wanted)

    steps_log: dict[str, dict[str, Any]] = {}  # v0.52.0: id -> the step's newest event (filled by pump below)

    async def stream() -> AsyncIterator[str]:
        nonlocal project
        content: list[str] = []
        reasoning: list[str] = []
        finish = {"reason": ""}
        saved = False
        photos_shown = [False]  # v0.83.0 real photos found for "show me …"
        choice_card = [False]  # v0.89.1 a choice card was made this turn: no second set of buttons in the text
        web_found = [""]  # v0.82.0 the web results block, so the saved reply always lists its sources
        t0 = time.time()
        speed = {"n": 0, "ms": 0.0, "read_ms": 0.0, "read_n": 0}  # v0.52.0: tokens written and time spent (engine)

        def stamp(m: dict[str, Any] | None) -> dict[str, Any] | None:
            """v0.52.0: remember how long the reply took and how fast it was written."""
            if not m:
                return m
            try:
                old = json.loads(m.get("stats") or "{}") if cont_msg else {}
            except ValueError:
                old = {}
            n = speed["n"] or max(1, len("".join(content)) // 4)
            secs = round(time.time() - t0 + (old.get("secs") or 0), 1)
            tps = round(speed["n"] / (speed["ms"] / 1000), 1) if speed["n"] and speed["ms"] > 0 else 0
            # the steps Burrow took for this reply (searches, starter, self-check…), kept so they can be read later
            done_steps = [{"text": v["text"], "state": v["state"], **({"secs": v["secs"]} if v.get("secs") else {})}
                          for v in steps_log.values() if v.get("text") and v["state"] in ("done", "error")]
            st = {"secs": secs, "tokens": n + (old.get("tokens") or 0), "tps": tps,
                  "steps": (old.get("steps") or []) + done_steps}
            if speed["read_ms"] or speed["ms"]:  # v0.58.0: "why was that slow?"
                st.update(read_s=round(speed["read_ms"] / 1000, 1), read_n=speed["read_n"],
                          write_s=round(speed["ms"] / 1000, 1))
            try:
                why = speedwatch.reply_explain(st)
                if why.get("why"):
                    st["why"] = why
            except Exception:  # noqa: BLE001
                pass
            return db.set_stats(m["id"], st) or m

        def save() -> dict[str, Any] | None:
            m = _save()
            if m and m.get("role") == "assistant":
                try:
                    flows.attach_to_reply(cid, m["id"])  # v0.59.0: step cards started for this reply sit under it
                except Exception:  # noqa: BLE001
                    pass
            return stamp(m) if m and m.get("role") == "assistant" else m

        def _save() -> dict[str, Any] | None:
            nonlocal saved
            if saved:
                return None
            saved = True
            text = "".join(content)
            # v0.52.0: a model that writes its thinking into the reply itself (<think>…</think>, or only the closing
            # tag when the template opened it): the thinking goes to "Thought process", not into the answer
            tm = re.match(r"\s*(?:<think>)?(.*?)</think>\s*", text, re.S) if "</think>" in text else None
            if tm and not cont_msg and "<artifact" not in tm.group(1):
                reasoning.append(tm.group(1).strip())
                text = text[tm.end():]
            if "<artifact-edit" in text:  # v0.49.0: only the change was written: save the whole updated artifact
                text = feel.apply_edits(cid, text, cont_msg["id"] if cont_msg else "")[0]
            truncated = finish["reason"] == "length"
            if cont_msg:
                if not text:
                    return db.set_truncated(cont_msg["id"], truncated)
                old = cont_msg["content"]
                # v0.45.1: inside a page or code block the rest is glued on exactly (no space, no repeated lines)
                return db.update_message(cont_msg["id"], coding.join_continuation(old, text), truncated)
            if not text and not reasoning:
                return None
            if speaker:
                text = ctxm.strip_name(text, speaker["name"])
            if not code_mode:  # v0.83.3 a raw tool call written as the reply can't run: take it out
                text = helpful.strip_tool_calls(text)
            if web_found[0]:
                text = websearch.add_sources(text, web_found[0], said)
            if choice_card[0]:  # v0.89.1 Ben's test: the card AND a row of the same kind of buttons in the text
                text = artifacts.CHOICES_RE.sub("", text).strip() or text
            if photos_shown[0]:  # v0.83.0 real photos are shown: no AI drawing of the same thing
                text = pictures.TAG_RE.sub("", text).strip() or text
            if not speaker and not _is_story(conv):  # v0.83.0 long writing in a document; unbacked prices said rough
                text = helpful.rough_numbers(helpful.to_document(text), bool(web_found[0]))
            msg = db.add_message(cid, "assistant", text, "".join(reasoning), status["model_name"] or "",
                                 speaker["id"] if speaker else "")
            return db.set_truncated(msg["id"], truncated) if truncated else msg

        def step(sid: str, text: str, state: str = "active") -> str:
            return _sse({"type": "step", "id": sid, "text": text, "state": state})

        try:
            if user_msg:
                yield _sse({"type": "user", "message": user_msg})
            if speaker:
                yield _sse({"type": "speaker", "id": speaker["id"], "name": speaker["name"], "avatar": speaker["avatar"]})
            if loading:
                yield step("load", f"Waiting for {status['model_name'] or 'your chat model'} to finish loading")
                if auto is not None:
                    await auto
                status.update(await startup.wait_loaded())
                if status["state"] != "ready":
                    raise llm.LoadError(status.get("error") or "The chat model didn't finish loading. Pick one from "
                                        "the model menu next to Send.", code="not_loaded")
                yield step("load", f"{status['model_name']} is ready", "done")
            async for ev in _job_switch(conv, user_msg["content"] if user_msg else "", history, status):
                yield ev
            if not needs_swap:
                async for ev in _role_switch(conv, status, code_mode):
                    yield ev
            coord_cpu = (threads.is_coordinator(conv) and needs_swap and llm.manager.status()["state"] != "ready"
                         and user_msg and helper.picked_id())  # v0.62.0 the coordinator never waits for the card
            if coord_cpu or (needs_swap and llm.manager.status()["state"] != "ready" and user_msg and not code_mode
                    and images.manager.busy() and db.get_setting("cpu_quick_answers", True) and helper.picked_id()
                    and not _is_story(conv) and len(user_msg["content"]) <= 300):
                # v0.46.0: pictures are being drawn, so a short question is answered by the small helper model on the
                # processor instead of swapping the big model back (the pictures keep the graphics card)
                quick_text = []
                if await helper.helper.ensure():
                    yield step("cpu", "The coordinator answers on the processor while the graphics card is busy"
                               if coord_cpu else "Answering on the processor while your pictures finish")
                    msgs_q = [{"role": "system", "content": threads.cpu_rules(conv["project_id"]) if coord_cpu
                               else "Answer briefly, plainly and kindly."}] + [
                        {"role": m["role"], "content": m["content"]} for m in history[-6:]
                        if m["role"] in ("user", "assistant") and isinstance(m.get("content"), str)]
                    try:
                        async for ev in helper.helper.stream(msgs_q, {"think": False, "max_tokens": 500,
                                                                      "temperature": 0.5}):
                            if ev.get("type") == "content":
                                quick_text.append(ev["text"])
                                yield _sse({"type": "content", "text": ev["text"]})
                    except helper.HelperError:
                        pass
                if quick_text:
                    said_q = "".join(quick_text)
                    if coord_cpu:  # START THREAD lines become real threads
                        said_q = threads.apply_cpu_reply(conv["project_id"], said_q)
                    qmsg = db.add_message(cid, "assistant", said_q, "", "Helper (processor)")
                    yield step("cpu", "Answered on the processor", "done")
                    yield _sse({"type": "done", "message": qmsg, "truncated": False})
                    return
            if needs_swap and llm.manager.status()["state"] != "ready":
                name = (db.get_model((swapper.swapped_out or {}).get("model_id") or "") or {}).get("name", "")
                yield step("swap", f"Swapping back to your chat model {name}".strip())
                await swapper.ensure_chat(images_busy=images.manager.busy)
                status.update(llm.manager.status())
                yield step("swap", "Chat model is back", "done")
            ctx = status["ctx"] or swap_ctx or 4096
            max_tokens = int(gen.get("max_tokens") or 1024)
            if code_mode:  # v0.45.1: a whole page in one go, but never more than a third of the memory
                max_tokens = gen["max_tokens"] = min(max_tokens, max(2048, ctx // 3))
            if project:  # v0.28.0: knowledge too big for the AI's memory → the parts that match this message
                project, cut = await asyncio.to_thread(meaning.fit_project, project, said, int(ctx * PROJECT_SHARE))
                if cut:
                    yield step("knowledge", "Picked the parts of the project's knowledge that match your message", "done")
            mems = you.memories() if said and you.memory_on(conv) else []
            if mems and sum(len(m["text"]) // 3 + 3 for m in mems) > you.MEMORY_TOKENS:
                await asyncio.to_thread(meaning.warm_memories, mems)
                conv["_query"] = said
            if body.research:  # a report needs room: up to a quarter of the memory, at least the usual length
                max_tokens = max(max_tokens, min(3000, ctx // 4))
            done, recent, valid = ctxm.split_history(conv, history)
            if not valid:  # the summary's last message is gone: start the summary again
                db.set_summary(cid, "", "")
                conv["summary"], conv["summary_upto"] = "", ""
            if db.get_setting("auto_compact", True) and ctxm.plan_fold(conv, project, history, ctx, max_tokens):
                yield step("compact", "Summarizing older messages to free up memory")
                try:
                    n = await _compact(conv, project, history, ctx, max_tokens, False)
                    yield step("compact", f"Summarized {n} older messages", "done")
                except Exception as e:  # noqa: BLE001 - fall back to leaving the oldest messages out
                    yield step("compact", f"Couldn't summarize ({e}); leaving the oldest messages out instead", "error")
            if llm.manager.status()["state"] != "ready" and swapper.swapped_out is not None:
                # a picture job took the chat model's place while this message was being prepared
                yield step("swap", "Swapping back to your chat model")
                await swapper.ensure_chat(images_busy=images.manager.busy)
                status.update(llm.manager.status())
                yield step("swap", "Chat model is back", "done")
            done, recent, _ = ctxm.split_history(conv, history)
            late: list[str] = []  # v0.37.1: what changes per message goes next to the newest message, not up here
            if feel.reply_note():  # v0.49.0: any language
                late.append(feel.reply_note())
            if body.regenerate and RETRY_NOTES.get(body.retry):  # v0.75.0 retry with options
                late.append(RETRY_NOTES[body.retry])
            if body.regenerate and body.feedback.strip():  # v0.77.0 thumbs down teaches
                late.append(feedback_note(body.feedback))
            if lessons_note(conv):
                late.append(lessons_note(conv))
            if chat_facts_note(conv):  # v0.85.1 saved story facts of a chat outside a project
                late.append(chat_facts_note(conv))
            system = ctxm.compose_system(conv, project, conv.get("summary", "") if done else "", recent, speaker, late)
            if code_mode and _is_story(conv):  # v0.41.0: the story character steps aside for a coding question
                system = coding.system_for_story(f"Today's date is {websearch.today()}.", ctxm.project_about(project))
                late = []
                recent = recent[-coding.STORY_KEEP:]
            elif code_mode:
                late.append(coding.RULES)
            if gen.get("think") and not cont_msg:  # v0.89.0 (batch 16, 5) how to think, like Claude
                late.append(smarts.THINK_GUIDE)
            fixed_len = len(system)
            ask_text = user_msg["content"] if user_msg else (
                history[-1]["content"] if body.regenerate and history and history[-1]["role"] == "user" else "")
            if ask_text and not cont_msg and selfhelp.note_for(ask_text):
                late.append(selfhelp.note_for(ask_text))  # v0.85.1 "where do I see...?" about Burrow itself
            if ask_text and not cont_msg and selfhelp.about_self(ask_text):
                late.append(selfhelp.ABOUT_ME)  # v1.2.3 "How does Burrow differ from X?" is about this app
            if ask_text and not cont_msg and not _is_story(conv) and history and modes.pushback(ask_text):
                late.append(modes.PUSHBACK_NOTE)  # v0.90.8 don't cave to a wrong correction
            web = modes.web_now(conv, ask_text, _is_story(conv)) if ask_text and not cont_msg else "off"
            web_ok = modes.mode_of(conv, "web") is not False and modes.web_auto_allowed()  # searches it starts itself
            if web in ("off", "maybe") and web_ok and not _is_story(conv) and helpful.asks_numbers(ask_text) \
                    and not cont_msg:
                web = "on"  # v0.83.0 prices, specs and dates are checked with a quick search, not guessed
            if ask_text and not cont_msg and not _is_story(conv) and web != "must" \
                    and helpful.near_me_no_place(ask_text, [m["content"] for m in recent if m["role"] == "user"]):
                web = "off"  # v0.89.1 "pizza near me": Burrow doesn't know your town, so it asks instead of guessing one
                late.append(helpful.NEAR_ME_NOTE)
            real = helpful.show_real(ask_text) if ask_text and not cont_msg and not _is_story(conv) and web_ok else ""
            if not real and ask_text and not cont_msg and not _is_story(conv) and helpful.show_digital(ask_text):
                late.append(helpful.DIGITAL_NOTE)  # v0.84.1 a game texture: link where to see it, don't make one
                photos_shown[0] = True  # no AI drawing of it either
                if web_ok:
                    web = "on" if web in ("off", "maybe") else web
            if real:  # v0.83.0 "show me the Eiffel tower": real photos, not four AI drawings
                yield step("photos", f"Finding real photos of {real}")
                why = ""
                try:
                    shots = await helpful.find_photos(real)
                except Exception as e:  # noqa: BLE001 - no photos: search the web instead (v0.83.2)
                    shots, why = [], f" ({str(e)[:80] or type(e).__name__})"
                photos_shown[0] = True  # a real thing: never an AI drawing of it, photos or not (v0.83.2)
                if shots:
                    helpful.photos_card(cid, real, shots)
                    late.append(helpful.PHOTOS_NOTE)
                    web = "off"
                else:  # v0.83.2 Ben's check: no photos used to mean an AI drawing; now it looks it up and links photos
                    late.append(helpful.NO_PHOTOS_NOTE)
                    web = "on" if web in ("off", "maybe") else web
                yield step("photos", f"Found {len(shots)} real photos" if shots else f"No real photos found{why}",
                           "done" if shots else "error")
            photo_q = ""
            photo_imgs = [a for a in attachments.of(user_msg or {}) if a.get("kind") == "image"]
            if photo_imgs and not cont_msg and not _is_story(conv) and helpful.photo_ask(ask_text):
                saw = False  # v0.83.0 look at the photo first, so the search is about what's in it
                async for ev in _picture_reader():
                    if isinstance(ev, bool):
                        saw = ev
                    else:
                        yield ev
                if saw:
                    yield step("photo", "Looking at your photo")
                    try:
                        photo_q = await helpful.describe_photo(
                            [u for u in (attachments.data_url(cid, a["id"]) for a in photo_imgs) if u])
                    except Exception:  # noqa: BLE001 - the reply still sees the photo itself
                        photo_q = ""
                    yield step("photo", f"In the photo: {photo_q}" if photo_q else "Looked at your photo",
                               "done" if photo_q else "error")
                    if photo_q and web_ok:
                        web = "must"
            if body.research and ask_text and not cont_msg:
                if not modes.online_allowed():
                    yield step("research", "Research needs the web, and going online is off in Settings → Privacy.", "error")
                else:
                    found = ""
                    room = max(6000, int((ctx - ctxm.reply_reserve(max_tokens, ctx)) * 0.55) * 3)
                    async for kind, sid, text_, state in websearch.deep_research(ask_text, helper.quick(llm.manager.chat_stream), room):
                        if kind == "step":
                            yield step(sid, text_, state)
                        else:
                            found = text_
                    if found:
                        system = (system + "\n\n" if system else "") + found
                web = "off"
            if body.browser and ask_text and not cont_msg and not body.research:
                found = ""
                async for kind, sid, text_, state in browse.in_chat(ask_text, cid):
                    if kind == "step":
                        yield step(sid, text_, state)
                    else:
                        found = text_
                if found:
                    system = (system + "\n\n" if system else "") + found
                    web_found[0] = found
                web = "off"
            if not body.research and (web != "off" or not _is_story(conv)):  # v0.35.1: the AI knows if it can search
                system = (system + "\n\n" if system else "") + modes.web_note(conv, web)
            if ask_text and not cont_msg and music.asks_for_sound(ask_text):  # v0.39.1: real sounds, not scripts
                system = (system + "\n\n" if system else "") + music.chat_note()
            # 2026-12-19 (Ben): an ask for something a model you don't have would do gets a Get it card (models that fit
            # this PC, nothing downloads without a press) and a reply that says so: "I can try my own way" where
            # Burrow can, "this needs that model" where it can't
            from . import needs
            need = needs.which(ask_text) if ask_text and not cont_msg and not _is_story(conv) else ""
            if need and not needs.ready(need):
                extra = (needs.note(need) if selfcheck.is_dry(conv) else needs.offer(cid, need))
                system = (system + "\n\n" if system else "") + extra
            elif need == "music":
                system = (system + "\n\n" if system else "") + music.music_note()
            tried = needs.tried_without(ask_text) if ask_text and not cont_msg else ""
            if tried:
                system = (system + "\n\n" if system else "") + tried
            if _is_story(conv) and ask_text and not cont_msg and not code_mode and modes.real_task(ask_text):
                # v0.39.1: "check online … build this mod" in a Storyteller chat gets a real answer, not a scene
                system = (system + "\n\n" if system else "") + modes.REAL_TASK_NOTE
            if web == "maybe" and ask_text and not cont_msg and threads.is_coordinator(conv) and \
                    threads.missed(ask_text, conv.get("project_id") or ""):
                web = "off"  # v0.91.3 the coordinator hands this work to threads; they search if they need to
            if web != "off":
                found = ""
                web_q = f"{ask_text}\n(The user's photo shows: {photo_q})" if photo_q else ask_text
                async for kind, sid, text_, state in websearch.research(web_q, recent, helper.quick(llm.manager.chat_stream),
                                                                        auto=web == "maybe", force=web == "must"):
                    if kind == "step":
                        yield step(sid, text_, state)
                    else:
                        found = text_
                if found:
                    system = (system + "\n\n" if system else "") + found
                    web_found[0] = found
            used_skills = skills.pick(ask_text, conv) if ask_text and not cont_msg else []
            if used_skills:  # v0.24.0: instruction packs picked by the message's words
                names = ", ".join(s["name"] for s in used_skills)
                yield step("skills", f"Using {'skills' if len(used_skills) > 1 else 'skill'}: {names}", "done")
                system = (system + "\n\n" if system else "") + skills.block(used_skills)
            conns = connectors.enabled_for(conv) if ask_text and not cont_msg and not _is_story(conv) else []
            if conns:  # v0.25.0: the AI may use tools from your connectors (MCP servers) first
                async for kind, sid, text_, state in connectors.gather(ask_text, recent, conns, llm.manager.complete_tools):
                    if kind == "step":
                        yield step(sid, text_, state)
                    else:
                        system = (system + "\n\n" if system else "") + text_
            if ask_text and not cont_msg and folder.has_files(conv.get("project_id")):  # v0.45.0 ask your folder
                yield step("folder", "Looking through your folder")
                try:
                    synced = await asyncio.wait_for(folder.maybe_sync(conv["project_id"]), 30)  # v0.50 linked folder
                    if synced and (synced.get("added") or synced.get("changed") or synced.get("removed")):
                        yield step("folder", f"Read {synced['added'] + synced['changed']} new or changed files, "
                                             f"{synced['removed']} gone")
                except Exception:  # noqa: BLE001 - the copy Burrow already has still works
                    pass
                try:
                    hits = await asyncio.wait_for(asyncio.to_thread(
                        folder.search, conv["project_id"], ask_text, int(ctx * folder.SHARE)), 20)
                except Exception as e:  # noqa: BLE001
                    hits = []
                    yield step("folder", f"Couldn't search the folder ({str(e)[:100] or 'it took too long'})", "error")
                else:
                    names = list(dict.fromkeys(h["path"].rsplit("/", 1)[-1] for h in hits))
                    yield step("folder", ("Found it in: " + ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else ""))
                               if hits else "Nothing about that in your folder", "done")
                if hits:
                    system = (system + "\n\n" if system else "") + folder.block(hits)
            if threads.is_coordinator(conv) and conv.get("project_id"):  # v0.61.0 the coordinator knows its threads
                system = (system + "\n\n" if system else "") + threads.coordinator_note(conv["project_id"])
            story_now = _is_story(conv)
            use_tools = bool(ask_text and not cont_msg and agent.on() and (threads.is_coordinator(conv) or (
                chatfirst.story_wants(ask_text) if story_now else agent.wants(ask_text))))
            if ask_text and not cont_msg:
                chatfirst.log_route(conv, ask_text, use_tools, story_now)  # v0.80.1 the tool log, for checking routing
            if use_tools:
                async for kind, sid, text_, state in agent.gather(ask_text, recent, conv, llm.manager.complete_tools,
                                                                  chatfirst.STORY_TOOLS if story_now and not threads.is_coordinator(conv) else None):
                    if kind == "step":  # v0.46.0: the AI uses Burrow's own tools (characters, memory, projects...)
                        yield step(sid, text_, state)
                    else:
                        system = (system + "\n\n" if system else "") + text_
                        choice_card[0] = choice_card[0] or "[ask_choice]" in text_
                        if not web_found[0] and websearch.has_hits(text_):  # v0.83.4 its own web search lists sources too
                            web_found[0] = text_
            if ask_text and not cont_msg and meaning.recall_on(conv) and meaning.wants_recall(ask_text):
                yield step("recall", "Looking through your past chats")  # v0.28.0
                try:
                    hits = await asyncio.to_thread(meaning.search_chats, ask_text, conv)
                except Exception as e:  # noqa: BLE001
                    hits = []
                    yield step("recall", f"Couldn't search past chats ({str(e)[:100]})", "error")
                else:
                    names = list(dict.fromkeys(h["title"] for h in hits))
                    yield step("recall", ("Found it in: " + ", ".join(names[:3])) if hits
                               else "Nothing about that in your past chats", "done")
                if hits:
                    system = (system + "\n\n" if system else "") + meaning.recall_block(hits)
            elif ask_text and not cont_msg and not _is_story(conv) and meaning.auto_recall_on(conv):
                try:  # v0.42.0: the AI checks past chats by itself and only uses close matches
                    hits = await asyncio.wait_for(asyncio.to_thread(meaning.auto_search, ask_text, conv), 6)
                except Exception:  # noqa: BLE001 - a quiet extra, never in the way
                    hits = []
                if hits:
                    names = list(dict.fromkeys(h["title"] for h in hits))
                    yield step("recall", "Remembered from your past chats: " + ", ".join(names[:2]), "done")
                    system = (system + "\n\n" if system else "") + meaning.recall_block(hits, quiet=True)
            if ask_text and not cont_msg and not _is_story(conv):
                data = calc.data_files(cid, history)
                if calc.wanted(ask_text, data) and await calc.sandbox_ready():  # v0.28.0: work it out with code
                    async for kind, sid, text_, state in calc.work_out(cid, ask_text, recent, data, llm.manager.complete_tools):
                        if kind == "step":
                            yield step(sid, text_, state)
                        else:
                            system = (system + "\n\n" if system else "") + text_
                if calc.wants_chart(ask_text, data):  # v0.42.0: charts in chat
                    system = (system + "\n\n" if system else "") + calc.CHART_RULES
                crash_src = ask_text
                last_user = next((m for m in reversed(history) if m["role"] == "user"), None)
                for a in attachments.of(last_user or {}):
                    if a.get("kind") == "file" and a.get("id"):
                        crash_src += "\n" + attachments.text_of(cid, a["id"])[:400_000]
                if crashlog.looks_like(crash_src):  # v0.43.0: crash log fixer
                    yield step("crash", "Read the crash log", "done")
                    system = (system + "\n\n" if system else "") + crashlog.note(crash_src)
                if docmake.wants_file(ask_text):  # v0.28.0: Word, Excel, PowerPoint and PDF files
                    system = (system + "\n\n" if system else "") + docmake.RULES
            if ask_text and "@" in ask_text and not cont_msg:  # v0.60.0: @ mentions
                m_note, m_names = msgbox.note(ask_text)
                if m_note:
                    yield step("mention", "Read " + ", ".join("@" + n for n in m_names), "done")
                    system = (system + "\n\n" if system else "") + m_note
            if (conv.get("settings") or {}).get("reading") and ask_text and not cont_msg:  # v0.66.0: Read with me
                r_note, r_step = learning.reading_note(conv, ask_text)
                if r_note:
                    yield step("reading", r_step, "done")
                    late.append(r_note)
            code_notes = ""
            about = said
            if code_mode and _is_story(conv):
                yield step("code", "Coding question: answering as a coding assistant, not as the story's character", "done")
            if code_mode:  # v0.41.0: the official starter for Minecraft mods, fresh (cached for a day)
                about = " ".join([ask_text, *(m["content"] for m in recent[-6:] if m["role"] == "user")])
                if coding.minecraft(about):
                    yield step("starter", "Reading the official starter for this kind of mod")
                    st_text, code_notes = await coding.starter_note(about)
                    yield step("starter", st_text, "done" if "Couldn't" not in st_text else "error")
                    system = (system + "\n\n" if system else "") + code_notes
            see = False
            if any(a.get("kind") == "image" for m in recent[-12:] for a in attachments.of(m)):
                async for ev in _picture_reader():
                    if isinstance(ev, bool):
                        see = ev
                    else:
                        yield ev
                status.update(llm.manager.status())
            question = ask_text or next((m["content"] for m in reversed(recent) if m["role"] == "user"), "")
            files = attachments.files_block(cid, history, question, int(ctx * FILES_SHARE))
            if files:
                system = (system + "\n\n" if system else "") + files
            # Everything added to the instructions since compose_system (search results, skills, files, notes...)
            # changes with each message too. It all rides along with the newest message, so the engine can reuse what
            # it already read of this chat (before, a long story was read again from the start before every reply).
            extra = system[fixed_len:].strip()
            system = system[:fixed_len]
            if ask_text and not cont_msg and not _is_story(conv) and (web_found[0] or files or (
                    "WHAT YOU JUST DID" in extra and not threads.is_coordinator(conv))):  # v0.91.3 no "Checked:" on status
                late.append(smarts.CHECKED_NOTE)  # v0.89.0 (batch 16, 3) what it checked, and what's a guess
            late_text = "\n\n".join([*late, extra] if extra else late).strip()
            # v0.83.6: web pages and files read for this turn never take more than half the model's memory (they
            # could fill it on their own, and the engine then refused the whole turn)
            late_text = ctxm.fit_system(late_text, ctx, 0.5) or ""
            # v0.74.1: on models that can't reuse a chat once anything earlier in it changed, the notes sent with
            # each earlier message stay with it (in the engine's copy only), so only the new words are read.
            loaded_model = db.get_model(status.get("model_id") or "") if status.get("model_id") else None
            sticky = reuse.sticky_on(bool(loaded_model and llm.model_info(loaded_model).get("hybrid")))
            newest_user = next((m for m in reversed(recent) if m["role"] in ("user", "assistant")), None)
            newest_id = newest_user["id"] if newest_user and newest_user["role"] == "user" else ""
            def make_messages(room: int) -> list[dict[str, Any]]:
                seen = reuse.with_sent_notes(cid, recent, newest_id) if sticky else recent
                msgs = build_prompt(conv, ctxm.label_turns(conv, seen), room,
                                    ctxm.reply_reserve(max_tokens, room) + _approx_tokens(late_text), system, see=see)
                if cont_msg:  # v0.45.1: a cut-off page is carried on from its last characters, inside the same file
                    msgs.append({"role": "user", "content": coding.continue_prompt(cont_msg["content"], CONTINUE_PROMPT)})
                elif body.nudge and speaker:
                    msgs.append({"role": "user", "content": f"[Carry on the scene. {speaker['name']} speaks next.]"})
                return with_late_notes(msgs, late_text) if late_text else msgs

            messages = make_messages(ctx)
            _pre[cid] = {"project": project, "speaker": speaker, "see": see, "max_tokens": max_tokens, "ctx": ctx,
                         "sticky": sticky, "model": None if code_mode else status.get("model_id")}
            if sticky and newest_id and not cont_msg and not (body.nudge and speaker):
                reuse.remember_notes(cid, newest_id, late_block(late_text) if late_text else "")
            # "Think first" shares the reply length with the reply itself. A model that keeps planning could use all
            # of it and write nothing, so thinking gets a budget: past it, Burrow stops the planning and asks for the
            # reply itself, handing the notes so far back to the model.
            think_room = _think_budget(max_tokens) * 3  # in characters (about 3 per token)
            thought = 0
            ran_long = False
            # v0.43.0: Burrow fixes itself. A chat engine that stops mid-reply is restarted with safer settings and
            # carries on; a reply that starts repeating itself is cut and the rest written again with anti-repeat on.
            heal = selfheal.setting_on()
            catch_loops = heal and not code_mode and not cont_msg
            healed, looped, checked = False, 0, 0
            trimmed = 0
            waited_engine = False
            stream_msgs, stream_gen = messages, gen
            draft = ahead.take(cid, cont_msg["id"]) if cont_msg and not body.nudge else None
            ahead.cancel_all()
            _cancel_preread()
            if draft:  # v0.49.0: written while you were reading
                yield step("ahead", "Already written while you were reading", "done")
            elif await faster.before_reply(cid, llm.manager.base_url, status.get("model_id"), int(status.get("ctx") or 0),
                                           str(status.get("kv_cache") or "f16")):
                yield step("kv", "Picked up where this chat left off (no need to read it all again)", "done")
            while True:
                cut: int | None = None
                agen = ahead.replay(draft) if draft else llm.manager.chat_stream(stream_msgs, {**stream_gen, "lane": "main"})
                draft = None
                try:
                    async for ev in agen:
                        if ev["type"] == "content":
                            content.append(ev["text"])
                            if catch_loops and looped < 2:
                                size = sum(len(c) for c in content)
                                if size - checked >= 300:
                                    checked = size
                                    cut = selfheal.loop_cut("".join(content))
                                    if cut is not None:
                                        break
                        elif ev["type"] == "reasoning":
                            reasoning.append(ev["text"])
                            thought += len(ev["text"])
                            if not content and thought > think_room:
                                ran_long = True
                                yield _sse(ev)
                                break
                        elif ev["type"] == "finish":
                            finish["reason"] = ev["reason"]
                            continue
                        elif ev["type"] == "timings":  # v0.44.0: how fast this model really writes on this PC
                            autopilot.note_speed(status.get("model_id"), ev["timings"])
                            faster.note_reply(cid, ev["timings"])  # v0.57.0: which chat the engine holds now
                            reuse.note_timings(cid, status.get("model_id"), ev["timings"])  # v0.74.1: was it reused?
                            config.background(reuse.measure(  # v0.74.1: this model's real letters per token
                                llm.manager.base_url, status.get("model_id"),
                                "\n\n".join(str(m.get("content") or "") for m in recent[-40:])))
                            if faster.note_speed(status.get("model_id"), ev["timings"], llm.manager.started_at):
                                config.background(_fresh_later())
                            speed["n"] += int(ev["timings"].get("predicted_n") or 0)
                            speed["ms"] += float(ev["timings"].get("predicted_ms") or 0)
                            speed["read_ms"] += float(ev["timings"].get("prompt_ms") or 0)
                            speed["read_n"] += int(ev["timings"].get("prompt_n") or 0)
                            if not selfcheck.is_dry(conv):  # v0.89.1: test chats (long web answers) don't count
                                speedwatch.note_chat(status.get("model_id"), ev["timings"], status)  # v0.58.0
                        yield _sse(ev)
                except llm.LoadError as e:
                    if e.code == "ctx_full" and trimmed < 2 and not "".join(content).strip():
                        # v0.83.6: Burrow's count of the chat was short of the engine's real one (web pages read for
                        # this turn, a big file): cut the extras and the oldest messages to the real size, try again.
                        # v0.88.3 (Ben's fifth check: still 28 tokens over at 4K): a second, tighter try.
                        # v0.90.7: Continue gets the same retry (it used to stop with an error card), and when the
                        # engine's memory was only busy (the side lane's leftovers), the first retry keeps the chat
                        # whole: the side lane was cleared, so the same turn fits.
                        trimmed += 1
                        if (e.details or {}).get("busy") and trimmed == 1:
                            finish["reason"] = ""
                            reasoning.clear()
                            yield step("trim", "Made room in the model's memory and started the reply again", "done")
                            continue
                        room = int((e.details or {}).get("n_ctx") or ctx)
                        ctx = min(ctx, room)
                        share = 0.3 if trimmed == 1 else 0.2
                        system = ctxm.fit_system(system, ctx, share)
                        late_text = ctxm.fit_system(late_text, ctx, share) or ""
                        messages = make_messages(int(ctx * (0.8 if trimmed == 1 else 0.6)))
                        stream_msgs, stream_gen = messages, gen
                        finish["reason"] = ""
                        reasoning.clear()
                        yield step("trim", "Left out the oldest parts of this chat so the reply fits in the model's "
                                   "memory", "done")
                        continue
                    if e.code in ("loading", "lost") and not waited_engine and await llm.manager.wait_ready():
                        # v0.91.2 (Ben's project check: "Loading model" 503): the engine was restarting under this
                        # reply. Wait for it and carry on instead of ending the reply with an error.
                        waited_engine = True
                        so_far = "".join(content)
                        stream_msgs = [*messages, {"role": "assistant", "content": so_far},
                                       {"role": "user", "content": CONTINUE_PROMPT}] if so_far.strip() else messages
                        finish["reason"] = ""
                        yield step("heal", "The chat engine was restarting; carried on once it was ready", "done")
                        continue
                    if e.code != "engine_crashed" or healed or not heal or not status.get("model_id"):
                        raise
                    healed = True
                    yield step("heal", "The chat engine stopped. Burrow is starting it again with safer settings")
                    status.update(await selfheal.recover_chat(status["model_id"], ctx, "mid-reply"))
                    ctx = status.get("ctx") or selfheal.MIN_CTX
                    messages = make_messages(ctx)
                    so_far = "".join(content)
                    stream_msgs = [*messages, {"role": "assistant", "content": so_far},
                                   {"role": "user", "content": CONTINUE_PROMPT}] if so_far.strip() else messages
                    stream_gen = {**gen, "think": False} if so_far.strip() else gen
                    finish["reason"] = ""
                    yield step("heal", f"Chat engine restarted with {ctx // 1024}K memory, carrying on", "done")
                    continue
                finally:
                    await agen.aclose()
                if cut is None:
                    break
                looped += 1
                kept = "".join(content)[:cut].rstrip()
                content.clear()
                content.append(kept)
                yield _sse({"type": "replace", "text": kept})
                yield step(f"loop{looped}", "The reply started repeating itself, so Burrow cut the repeat and is "
                           "writing the rest again", "done")
                autolog.record("heal", "A reply started repeating itself; Burrow cut the repeat and wrote the rest again.")
                checked = len(kept)
                finish["reason"] = ""
                stream_msgs = [*messages, {"role": "assistant", "content": kept},
                               {"role": "user", "content": CONTINUE_PROMPT}]
                stream_gen = selfheal.loop_params(gen)
            if reasoning and not "".join(content).strip() and (ran_long or finish["reason"] == "length"):
                yield step("thinklong", "The thinking ran long, so Burrow moved on to writing the reply")
                finish["reason"] = ""
                content.clear()
                notes = "".join(reasoning).strip()[-4500:]
                again = [dict(m) for m in messages]
                tail = ("\n\n[Your own planning notes so far, which the user can't see:\n" + notes +
                        "\nStop planning now and write the reply itself.]")
                if again and again[-1]["role"] == "user" and isinstance(again[-1]["content"], list):
                    again[-1]["content"] = [*again[-1]["content"], {"type": "text", "text": tail}]
                elif again and again[-1]["role"] == "user":
                    again[-1]["content"] = str(again[-1]["content"]) + tail
                else:
                    again.append({"role": "user", "content": tail.strip()})
                agen = llm.manager.chat_stream(again, {**gen, "think": False, "lane": "main"})
                try:
                    async for ev in agen:
                        if ev["type"] == "content":
                            content.append(ev["text"])
                        elif ev["type"] == "reasoning":
                            continue  # a model that can't skip thinking: don't count it twice
                        elif ev["type"] == "finish":
                            finish["reason"] = ev["reason"]
                            continue
                        yield _sse(ev)
                finally:
                    await agen.aclose()
                yield step("thinklong", "Moved on from thinking to writing", "done")
            # v0.83.4 (Ben's second check): a reply that was only a raw web search call ("<tool_call>…web_search…")
            # gets that search for real, then the reply is written again from the results (it used to say the search
            # "didn't finish" when none had run).
            want_q = helpful.search_call("".join(content)) if (not code_mode and not cont_msg and web_ok
                                                                and modes.online_allowed()) else ""
            if want_q:
                content.clear()
                yield _sse({"type": "replace", "text": ""})
                found = ""
                async for kind, sid, text_, state in websearch.research(
                        f"{want_q}\n(The user asked: {ask_text[:1500]})", [], helper.quick(llm.manager.chat_stream),
                        force=True):
                    if kind == "step":
                        yield step(f"again-{sid}", text_, state)
                    else:
                        found = text_
                if found:
                    system = ctxm.fit_system((system + "\n\n" if system else "") + found, ctx, 0.5)
                    web_found[0] = found
                    messages = make_messages(ctx)
                finish["reason"] = ""
                agen = llm.manager.chat_stream(messages, {**gen, "think": False, "lane": "main"})
                try:
                    async for ev in agen:
                        if ev["type"] == "content":
                            content.append(ev["text"])
                        elif ev["type"] == "reasoning":
                            continue
                        elif ev["type"] == "finish":
                            finish["reason"] = ev["reason"]
                            continue
                        yield _sse(ev)
                finally:
                    await agen.aclose()
            # v0.29.0: replies never cut off. A long answer that hit the length limit keeps going by itself (a few
            # times, while the chat's memory has room). Stories keep their set length: "Continue" is there for them.
            more = 0
            # v0.45.1: a page or code cut off mid-file keeps going in story chats too (a half page is no use)
            while (finish["reason"] == "length" and more < AUTO_CONTINUE
                   and (not _is_story(conv) or code_mode or coding.open_block("".join(content)))
                   and db.get_setting("auto_continue", True) and "".join(content).strip()):
                so_far = "".join(content)
                used = sum(ctxm.approx_tokens(m["content"] if isinstance(m["content"], str) else json.dumps(m["content"]))
                           for m in messages) + ctxm.approx_tokens(so_far)
                if used + min(max_tokens, 2000) + 200 > ctx:
                    break  # no room left: the Continue button stays for this one
                more += 1
                yield step("more", "Long answer: Burrow is letting it keep going")
                finish["reason"] = ""
                in_code = bool(coding.open_block(so_far))
                again = [*messages, {"role": "assistant", "content": so_far},
                         {"role": "user", "content": coding.continue_prompt(so_far, CONTINUE_PROMPT)}]
                first_bit = not in_code
                agen = llm.manager.chat_stream(again, {**gen, "think": False, "lane": "main"})
                full_now = False
                try:
                    async for ev in agen:
                        if ev["type"] == "content":
                            text_ = ev["text"]
                            if first_bit:
                                first_bit = False
                                if so_far and not so_far[-1].isspace() and text_ and not text_[0].isspace() \
                                        and text_[0] not in ".,;:!?'\")" and so_far[-1].isalnum() and text_[0].isupper():
                                    text_ = " " + text_
                            content.append(text_)
                            yield _sse({"type": "content", "text": text_})
                        elif ev["type"] == "finish":
                            finish["reason"] = ev["reason"]
                except llm.LoadError as e:
                    # v0.90.7: keeping a long answer going is extra; if that part doesn't fit, the answer so far is
                    # kept as a normal reply with Continue (it used to skip pictures and show a "memory is full" note)
                    if e.code != "ctx_full":
                        raise
                    finish["reason"] = "length"
                    full_now = True
                finally:
                    await agen.aclose()
                if full_now:
                    yield step("more", "Kept the answer so far. Continue writes the rest", "done")
                    break
                if in_code:  # glue the rest of the file on exactly, and show the joined version
                    joined = coding.join_continuation(so_far, "".join(content)[len(so_far):])
                    content[:] = [joined]
                    yield _sse({"type": "replace", "text": joined})
                yield step("more", "Kept going so the answer isn't cut off", "done")
            page = not code_mode and not cont_msg and bool(re.search(r'<artifact\b[^>]*type\s*=\s*["\']?html', "".join(content), re.I))
            if (code_mode or page) and coding.self_check_on() and coding.has_code("".join(content)):
                async for ev in _self_check(content, code_notes, about if code_mode else said, gen):
                    yield ev
            if page:  # v0.96.0 (batch 17, 5) the page is opened at phone and PC size before you see it
                from . import pagecheck
                if pagecheck.on() and not selfcheck.is_dry(conv):
                    async for ev in _page_check(cid, "".join(content)):
                        yield ev
            if not "".join(content).strip() and not cont_msg:
                save()
                yield _sse({"type": "error", "detail": "The chat model answered with nothing. Press \"Get a reply\" "
                            "under your message to try again." + (" Turning off Think (under the message box) "
                            "also helps: the thinking used up the reply." if reasoning else "")})
                return
            msg = save()
            if selfcheck.is_dry(conv):  # v0.83.1 Check chat answers: no pictures, sounds or after-reply helpers
                yield _sse({"type": "done", "message": msg, "truncated": finish["reason"] == "length"})
                return
            if pictures.setting_on(conv):  # draw the reply's <picture> tags now that the writing is done
                pics = pictures.start_for_message(conv, msg or (db.get_message(cont_msg["id"]) if cont_msg else None))
                if pics:
                    yield _sse({"type": "pictures", "items": pics})
            try:  # v0.39.1: <sound> tags become real sound effects
                if music.start_for_message(conv, msg or (db.get_message(cont_msg["id"]) if cont_msg else None)):
                    yield _sse({"type": "sounds"})
            except Exception:  # noqa: BLE001 - a sound that can't start never breaks the reply
                pass
            yield _sse({"type": "done", "message": msg, "truncated": finish["reason"] == "length"})
            if keeper.enabled(conv) and not code_mode:  # v0.34: the story keeper catches up quietly every few replies
                config.background(keeper.after_reply(cid, llm.manager.chat_stream))
            config.background(_early_compact(cid))  # v0.39.1: fold older messages early with the helper model
            try:  # v0.44.0: learns your habits (the picture model is readied in spare RAM after "picture" chats)
                autopilot.after_reply(conv)
            except Exception:  # noqa: BLE001
                pass
            try:  # v0.46.0: memory fills itself, repeated corrections become skill offers, project goals move on
                learn.after_reply(db.get_conversation(cid) or conv, "" if cont_msg else (ask_text or ""))
            except Exception:  # noqa: BLE001
                pass
            if _is_story(conv) and not code_mode:
                try:  # v0.47.0: character cards, lore, look training offers and add-ons, by themselves
                    storypilot.after_story_reply(db.get_conversation(cid) or conv)
                except Exception:  # noqa: BLE001
                    pass
                try:  # v0.49.0: "keep writing" is written ahead while you read
                    after = db.get_message(cont_msg["id"]) if cont_msg else msg
                    if after and finish["reason"] != "length":
                        base = [dict(m) for m in messages]
                        if cont_msg:
                            base = base[:-1]
                            if base and base[-1]["role"] == "assistant":
                                base[-1]["content"] = after["content"]
                        else:
                            base.append({"role": "assistant", "content": after["content"]})
                        ahead.start(cid, after["id"], [*base, {"role": "user", "content": CONTINUE_PROMPT}], gen)
                except Exception:  # noqa: BLE001
                    pass
            if auto_title and db.get_setting("nice_titles", os.environ.get("BURROW_NICE_TITLES", "1") != "0") \
                    and not (conv.get("settings") or {}).get("incognito"):
                config.background(_better_title(cid, *auto_title))
            if auto_title and not _is_story(conv):  # v0.49.0: a new chat that clearly belongs to a project goes there
                config.background(feel.file_chat(cid))
        except llm.LoadError as e:
            if e.code == "ctx_full" and "".join(content).strip():
                # v0.83.6: the reply was written and only a later step (keeping a long answer going, a second
                # search) ran out of room: keep the reply, offer Continue, and don't show it as an error
                finish["reason"] = "length"
                msg = save()
                yield step("full", "The reply stops here for now. Continue writes the rest", "done")
                yield _sse({"type": "done", "message": msg, "truncated": True})
                return
            save()
            yield _sse({"type": "error", "detail": str(e)})
        except Exception as e:  # noqa: BLE001
            save()
            yield _sse({"type": "error", "detail": f"Chat failed: {e}"})
        finally:
            save()  # the Stop button (or closing the tab) keeps whatever was written so far

    # The reply is written by a task of its own, not by the browser's connection: if the page reloads or the
    # connection drops, the reply still gets finished and saved (the chat shows "still writing" and picks it up).
    # Only the Stop button (POST .../stop) ends it early.
    q: asyncio.Queue[str | None] = asyncio.Queue()

    async def pump() -> None:
        turn = faster.start_turn()  # v0.57.0: you go first: other writing waits until this reply is done
        try:
            async for chunk in stream():
                if chunk.startswith('data: {"type": "step"'):  # v0.52.0: remember each step's last word
                    try:
                        ev = json.loads(chunk[6:])
                        key = ev.get("id") or ev.get("text", "")
                        began = (steps_log.get(key) or {}).get("_t0") or time.time()  # v0.58.0: how long it took
                        ev["_t0"] = began
                        if ev.get("state") in ("done", "error"):
                            ev["secs"] = round(time.time() - began, 1)
                        steps_log[key] = ev
                    except ValueError:
                        pass
                q.put_nowait(chunk)
        finally:
            faster.end_turn(turn)
            if _chat_tasks.get(cid) is asyncio.current_task():
                _chat_tasks.pop(cid, None)
            q.put_nowait(None)

    _chat_tasks[cid] = asyncio.create_task(pump())

    async def relay() -> AsyncIterator[str]:
        while True:
            item = await q.get()
            if item is None:
                return
            yield item

    return StreamingResponse(relay(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------- installed models ----------------
# ---------------- image models (Stage 2) ----------------
# ---------------- Hugging Face ----------------
@app.exception_handler(recommend.RecError)
async def _rec_error(_req: Any, e: recommend.RecError) -> JSONResponse:
    return JSONResponse({"detail": str(e)}, status_code=400)
# ---------------- updates and shut down ----------------

@app.get("/api/update")
async def update_check(auto: bool = False) -> dict[str, Any]:
    if auto and online_checks() == "off":  # the page's own hourly look: not allowed to go online by itself
        return {"current": config.VERSION, "latest": None, "available": False, "notes": [], "error": "",
                "can_update": host.DESKTOP or updater.docker_available(), "minutes": list(updater.DEFAULT_MINUTES),
                "skipped": True}
    if host.DESKTOP:
        from . import selfupdate
        return await selfupdate.check()
    return await updater.check()


@app.post("/api/update")
async def update_apply(force: bool = False) -> dict[str, Any]:
    busy.check(force, what="update")
    if host.DESKTOP:  # v0.33.8: the desktop app downloads its new installer, closes, installs and opens again
        from . import selfupdate
        await comfy.manager.stop()
        await llm.manager.unload()
        try:
            return await selfupdate.apply()
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from e
    safeupdate.safety_copy("update")  # v0.43.0
    try:
        return await updater.apply()
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


@app.get("/api/update/status")
async def update_status() -> dict[str, Any]:
    return await updater.live_status()


@app.post("/api/shutdown")
async def shutdown(force: bool = False) -> dict[str, bool]:
    busy.check(force, what="shut down")
    await comfy.manager.stop()
    await llm.manager.unload()
    if host.DESKTOP:  # the desktop app closes its window, which stops everything
        host.home().mkdir(parents=True, exist_ok=True)
        (host.home() / "quit-now").write_text("1")
        return {"ok": True}
    config.background(updater.shutdown())
    return {"ok": True}


# ---------------- route groups in their own files (v0.98.0) ----------------

from .web_settings import router as _web_settings_router, online_checks  # noqa: E402,F401
app.include_router(_web_settings_router)
from .web_library import router as _web_library_router, _project_or_404  # noqa: E402,F401
app.include_router(_web_library_router)
from .web_pictures import router as _web_pictures_router, THUMB_DIR, _locked_portraits, _remove_image, scan_image_models, ImageJobIn, start_image_job, ImageDownloadIn, start_image_download, HelpersIn, start_helpers  # noqa: E402,F401
app.include_router(_web_pictures_router)
from .web_models import router as _web_models_router, delete_model, scan_local_models  # noqa: E402,F401
app.include_router(_web_models_router)


# ---------------- the web UI ----------------

mimetypes.add_type("application/manifest+json", ".webmanifest")  # v0.29.0: Burrow as an app

def page_file(f: Path) -> FileResponse:
    """v0.51.2: the page itself is always asked for again, so an update is seen at once (the desktop window and
    browsers kept an old page from before the update, with old menus). The /assets files get new names each build,
    so those may stay cached."""
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


if (config.STATIC_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=config.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise _404()
        f = config.STATIC_DIR / path
        if path and f.is_file() and config.STATIC_DIR.resolve() in f.resolve().parents:  # (a relative or linked folder too)
            return page_file(f)
        return page_file(config.STATIC_DIR / "index.html")


def run() -> None:
    import os

    import uvicorn

    # 0.0.0.0 inside the container only; Docker publishes the port on 127.0.0.1 of your PC (see docker-compose.yml)
    uvicorn.run("burrow.main:app", host="0.0.0.0", port=int(os.environ.get("BURROW_PORT", "7700")),
                server_header=False)


if __name__ == "__main__":
    run()
