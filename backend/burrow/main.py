"""Burrow's web server: the API the UI talks to, plus the UI itself."""

from __future__ import annotations

import asyncio
import json
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, db, downloads, fit, gpu, hf, llm, updater

DEFAULT_GEN = {"temperature": 0.8, "top_p": 0.95, "min_p": 0.05, "max_tokens": 4096}
CONTINUE_PROMPT = ("[Continue your last reply exactly where it stopped, mid-sentence if needed. Do not repeat anything and do not add any preamble.]")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    db.connect()
    scan_local_models()
    yield
    await llm.manager.shutdown()
    await downloads.manager.shutdown()
    db.close()


app = FastAPI(title=config.APP_NAME, version=config.VERSION, lifespan=lifespan)


@app.exception_handler(llm.LoadError)
async def _load_error(_req: Any, e: llm.LoadError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": e.code, "details": e.details}, status_code=409)


@app.exception_handler(hf.HubError)
async def _hub_error(_req: Any, e: hf.HubError) -> JSONResponse:
    return JSONResponse({"detail": str(e), "code": "hub_error"}, status_code=502)


def _404(what: str = "Not found") -> HTTPException:
    return HTTPException(404, what)


# ---------------- system ----------------

@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "app": config.APP_NAME, "version": config.VERSION}


@app.get("/api/system")
def system() -> dict[str, Any]:
    du = shutil.disk_usage(config.MODELS_DIR)
    return {
        "app": config.APP_NAME,
        "version": config.VERSION,
        "gpu": gpu.status(),
        "llm": llm.manager.status(),
        "safety_mb": config.VRAM_SAFETY_MB,
        "disk": {"free": du.free, "total": du.total},
    }


# ---------------- settings ----------------

class SettingsIn(BaseModel):
    hf_token: str | None = None
    default_ctx: int | None = Field(None, ge=512, le=262144)
    generation: dict[str, Any] | None = None


def _settings() -> dict[str, Any]:
    token = db.get_setting("hf_token", "") or ""
    return {
        "hf_token_set": bool(token),
        "hf_token_hint": (token[:4] + "…" + token[-4:]) if len(token) > 10 else "",
        "default_ctx": db.get_setting("default_ctx", 8192),
        "generation": {**DEFAULT_GEN, **(db.get_setting("generation", {}) or {})},
    }


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return _settings()


@app.put("/api/settings")
def put_settings(s: SettingsIn) -> dict[str, Any]:
    if s.hf_token is not None:
        db.set_setting("hf_token", s.hf_token.strip())
    if s.default_ctx is not None:
        db.set_setting("default_ctx", s.default_ctx)
    if s.generation is not None:
        db.set_setting("generation", {k: v for k, v in s.generation.items() if k in DEFAULT_GEN})
    return _settings()


# ---------------- characters ----------------

class CharacterIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    avatar: str = "🙂"
    description: str = ""
    system_prompt: str = ""
    greeting: str = ""


@app.get("/api/characters")
def list_characters() -> list[dict[str, Any]]:
    return db.list_characters()


@app.post("/api/characters")
def create_character(c: CharacterIn) -> dict[str, Any]:
    return db.create_character(c.model_dump())


@app.put("/api/characters/{cid}")
def update_character(cid: str, c: CharacterIn) -> dict[str, Any]:
    out = db.update_character(cid, c.model_dump())
    if not out:
        raise _404("Character not found")
    return out


@app.delete("/api/characters/{cid}")
def delete_character(cid: str) -> dict[str, bool]:
    db.delete_character(cid)
    return {"ok": True}


# ---------------- conversations ----------------

class ConversationIn(BaseModel):
    title: str | None = None
    character_id: str | None = None
    system_prompt: str | None = None


class ConversationPatch(BaseModel):
    title: str | None = None
    system_prompt: str | None = None
    settings: dict[str, Any] | None = None


@app.get("/api/conversations")
def list_conversations() -> list[dict[str, Any]]:
    return db.list_conversations()


@app.post("/api/conversations")
def create_conversation(c: ConversationIn) -> dict[str, Any]:
    character = db.get_character(c.character_id) if c.character_id else None
    system_prompt = c.system_prompt if c.system_prompt is not None else (character or {}).get("system_prompt", "")
    title = c.title or (f"Chat with {character['name']}" if character else "New chat")
    conv = db.create_conversation(title, character["id"] if character else None, system_prompt,
                                  (character or {}).get("greeting", ""))
    return {**conv, "messages": db.list_messages(conv["id"])}


@app.get("/api/conversations/{cid}")
def get_conversation(cid: str) -> dict[str, Any]:
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    return {**conv, "messages": db.list_messages(cid)}


@app.patch("/api/conversations/{cid}")
def patch_conversation(cid: str, p: ConversationPatch) -> dict[str, Any]:
    out = db.update_conversation(cid, p.model_dump(exclude_none=True))
    if not out:
        raise _404("Conversation not found")
    return out


@app.delete("/api/conversations/{cid}")
def delete_conversation(cid: str) -> dict[str, bool]:
    db.delete_conversation(cid)
    return {"ok": True}


@app.delete("/api/conversations/{cid}/messages/{mid}")
def delete_messages_from(cid: str, mid: str) -> dict[str, Any]:
    db.delete_messages_from(cid, mid)
    return {"messages": db.list_messages(cid)}


class MessageEdit(BaseModel):
    content: str


@app.patch("/api/conversations/{cid}/messages/{mid}")
def edit_message(cid: str, mid: str, m: MessageEdit) -> dict[str, Any]:
    msg = db.get_message(mid)
    if not msg or msg["conversation_id"] != cid:
        raise _404("Message not found")
    db.update_message(mid, m.content)
    return {"messages": db.list_messages(cid)}


class ChatIn(BaseModel):
    content: str = ""
    regenerate: bool = False  # True: drop the last reply and write a new one
    cont: bool = False  # True: keep writing the last reply where it stopped


def _approx_tokens(text: str) -> int:
    return len(text) // 3 + 4


def build_prompt(conv: dict[str, Any], history: list[dict[str, Any]], ctx: int, reserve: int) -> list[dict[str, str]]:
    """System prompt + as much recent history as fits in the model's context window."""
    system = (conv.get("system_prompt") or "").strip()
    budget = max(ctx - reserve - _approx_tokens(system), 256)
    picked: list[dict[str, str]] = []
    used = 0
    for m in reversed(history):
        if m["role"] not in ("user", "assistant"):
            continue
        t = _approx_tokens(m["content"])
        if picked and used + t > budget:
            break
        picked.append({"role": m["role"], "content": m["content"]})
        used += t
    picked.reverse()
    # Most chat templates expect the first turn after the system prompt to be the user's.
    while picked and picked[0]["role"] == "assistant" and len(picked) > 1 and not system:
        picked.pop(0)
    return ([{"role": "system", "content": system}] if system else []) + picked


def _sse(obj: dict[str, Any]) -> str:
    return f"data: {json.dumps(obj)}\n\n"


@app.post("/api/conversations/{cid}/chat")
async def chat(cid: str, body: ChatIn) -> StreamingResponse:
    conv = db.get_conversation(cid)
    if not conv:
        raise _404("Conversation not found")
    status = llm.manager.status()
    if status["state"] != "ready":
        raise llm.LoadError("No chat model is loaded yet. Pick one from the model menu at the top of the chat.",
                            code="not_loaded")

    history = db.list_messages(cid)
    user_msg = None
    cont_msg = None
    if body.cont:
        if not history or history[-1]["role"] != "assistant":
            raise HTTPException(400, "There's no reply to continue.")
        cont_msg = history[-1]
    elif body.regenerate:
        if history and history[-1]["role"] == "assistant":
            db.delete_messages_from(cid, history[-1]["id"])
            history = history[:-1]
    else:
        if not body.content.strip():
            raise HTTPException(400, "Message is empty")
        user_msg = db.add_message(cid, "user", body.content)
        history.append(user_msg)
        is_default_title = conv["title"] == "New chat" or conv["title"].startswith("Chat with ")
        if is_default_title and sum(1 for m in history if m["role"] == "user") == 1:
            db.update_conversation(cid, {"title": body.content.strip().splitlines()[0][:48]})

    gen = {**DEFAULT_GEN, **(db.get_setting("generation", {}) or {}), **(conv["settings"].get("generation") or {})}
    messages = build_prompt(conv, history, status["ctx"] or 4096, int(gen.get("max_tokens") or 1024))
    if cont_msg:
        messages.append({"role": "user", "content": CONTINUE_PROMPT})

    async def stream() -> AsyncIterator[str]:
        content: list[str] = []
        reasoning: list[str] = []
        finish = {"reason": ""}
        saved = False

        def save() -> dict[str, Any] | None:
            nonlocal saved
            if saved:
                return None
            saved = True
            text = "".join(content)
            truncated = finish["reason"] == "length"
            if cont_msg:
                if not text:
                    return db.set_truncated(cont_msg["id"], truncated)
                old = cont_msg["content"]
                joiner = "" if (not old or old[-1].isspace() or text[0].isspace() or text[0] in ".,;:!?'\"") else " "
                return db.update_message(cont_msg["id"], old + joiner + text, truncated)
            if not text and not reasoning:
                return None
            msg = db.add_message(cid, "assistant", text, "".join(reasoning), status["model_name"] or "")
            return db.set_truncated(msg["id"], truncated) if truncated else msg

        try:
            if user_msg:
                yield _sse({"type": "user", "message": user_msg})
            async for ev in llm.manager.chat_stream(messages, gen):
                if ev["type"] == "content":
                    content.append(ev["text"])
                elif ev["type"] == "reasoning":
                    reasoning.append(ev["text"])
                elif ev["type"] == "finish":
                    finish["reason"] = ev["reason"]
                    continue
                yield _sse(ev)
            msg = save()
            yield _sse({"type": "done", "message": msg, "truncated": finish["reason"] == "length"})
        except llm.LoadError as e:
            save()
            yield _sse({"type": "error", "detail": str(e)})
        except Exception as e:  # noqa: BLE001
            save()
            yield _sse({"type": "error", "detail": f"Chat failed: {e}"})
        finally:
            save()  # the Stop button (or closing the tab) keeps whatever was written so far

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------- installed models ----------------

def scan_local_models() -> int:
    """Register .gguf files that were copied into the models folder by hand."""
    known = {f for m in db.list_models("llm") for f in m["files"]}
    added = 0
    files = sorted(p for p in config.LLM_DIR.rglob("*.gguf") if "mmproj" not in p.name.lower())
    groups: dict[str, list[Path]] = {}
    for p in files:
        rel = str(p.relative_to(config.LLM_DIR))
        if rel in known:
            continue
        m = hf.SPLIT_RE.match(rel)
        groups.setdefault(m.group("base") if m else rel[:-5], []).append(p)
    for key, paths in groups.items():
        rels = [str(p.relative_to(config.LLM_DIR)) for p in sorted(paths)]
        first = rels[0]
        parts = first.split("/")
        in_repo_dir = len(parts) > 1 and "__" in parts[0]
        repo = parts[0].replace("__", "/", 1) if in_repo_dir else "local"
        if in_repo_dir:  # same id a download through Burrow would have had
            key = key.split("/", 1)[1]
        db.upsert_model({
            "id": downloads.model_id_for(repo, key), "kind": "llm", "repo": repo,
            "name": Path(key).name, "files": rels,
            "size_bytes": sum(p.stat().st_size for p in paths),
        })
        added += 1
    # forget models whose files were deleted by hand
    for m in db.list_models("llm"):
        if not (config.LLM_DIR / m["files"][0]).exists():
            db.delete_model(m["id"])
    return added


def _model_out(m: dict[str, Any], ctx: int) -> dict[str, Any]:
    info = llm.model_info(m)
    need = fit.estimate_mb(m["size_bytes"], ctx, info.get("kv_bytes_per_token") or None)
    budget = fit.total_budget_mb(gpu.status())
    level = fit.classify(need, budget)
    st = llm.manager.status()
    return {
        **m, "info": info, "need_mb": need, "fit": level, "fit_text": fit.describe(level),
        "loaded": st["model_id"] == m["id"] and st["state"] in ("ready", "loading"),
    }


@app.get("/api/models")
def list_models(ctx: int | None = None) -> list[dict[str, Any]]:
    c = ctx or db.get_setting("default_ctx", 8192)
    return [_model_out(m, c) for m in db.list_models("llm")]


@app.post("/api/models/scan")
def scan_models() -> dict[str, Any]:
    return {"added": scan_local_models(), "models": list_models()}


@app.get("/api/models/{mid}/plan")
def plan_model(mid: str, ctx: int = 8192) -> dict[str, Any]:
    m = db.get_model(mid)
    if not m:
        raise _404("Model not found")
    return llm.manager.plan(m, ctx)


class LoadIn(BaseModel):
    ctx: int = Field(8192, ge=512, le=262144)
    gpu_layers: int | None = Field(None, ge=0, le=999)
    force: bool = False


@app.post("/api/models/{mid}/load")
async def load_model(mid: str, body: LoadIn) -> dict[str, Any]:
    return await llm.manager.load(mid, body.ctx, body.gpu_layers, body.force)


@app.post("/api/models/unload")
async def unload_model() -> dict[str, Any]:
    return await llm.manager.unload()


@app.delete("/api/models/{mid}")
async def delete_model(mid: str) -> dict[str, bool]:
    m = db.get_model(mid)
    if not m:
        raise _404("Model not found")
    if llm.manager.model_id == mid:
        await llm.manager.unload()
    downloads.delete_files(m)
    db.delete_model(mid)
    llm.forget_model(mid)
    downloads.manager.clear(mid)
    return {"ok": True}


@app.get("/api/models/updates")
async def check_updates() -> dict[str, Any]:
    """Compare each downloaded file's fingerprint with the one on Hugging Face right now."""
    results = {}
    for m in db.list_models("llm"):
        if m["repo"] == "local" or not m["file_oids"]:
            continue
        try:
            tree = await hf.repo_tree(m["repo"])
        except hf.HubError as e:
            results[m["id"]] = {"update": False, "error": str(e)}
            continue
        remote = {i["path"]: ((i.get("lfs") or {}).get("oid") or i.get("oid")) for i in tree if i.get("type") == "file"}
        changed = [p for p, oid in m["file_oids"].items() if p in remote and remote[p] != oid]
        results[m["id"]] = {"update": bool(changed), "files": changed}
    return results


# ---------------- Hugging Face ----------------

@app.get("/api/hub/search")
async def hub_search(q: str = "", sort: str = "trending") -> list[dict[str, Any]]:
    return await hf.search(q, sort)


@app.get("/api/hub/repo")
async def hub_repo(repo: str, ctx: int | None = None) -> dict[str, Any]:
    data = await hf.repo_files(repo, ctx or db.get_setting("default_ctx", 8192))
    installed = {m["id"] for m in db.list_models("llm")}
    for g in data["files"]:
        g["model_id"] = downloads.model_id_for(repo, g["key"])
        g["installed"] = g["model_id"] in installed
    return data


# ---------------- downloads ----------------

class DownloadIn(BaseModel):
    repo: str
    key: str
    files: list[str]
    size_bytes: int = 0
    oids: dict[str, str] = {}
    quant: str = ""


@app.get("/api/downloads")
def list_downloads() -> list[dict[str, Any]]:
    return downloads.manager.list()


@app.post("/api/downloads")
async def start_download(d: DownloadIn) -> dict[str, Any]:
    if not d.files or any(".." in f or f.startswith("/") for f in d.files):
        raise HTTPException(400, "Bad file list")
    return downloads.manager.start(d.repo, d.key, d.files, d.size_bytes, d.oids, d.quant)


@app.post("/api/downloads/{jid}/cancel")
def cancel_download(jid: str) -> dict[str, bool]:
    return {"ok": downloads.manager.cancel(jid)}


@app.delete("/api/downloads/{jid}")
def clear_download(jid: str) -> dict[str, bool]:
    downloads.manager.clear(jid)
    return {"ok": True}


# ---------------- updates and shut down ----------------

@app.get("/api/update")
async def update_check() -> dict[str, Any]:
    return await updater.check()


@app.post("/api/update")
async def update_apply() -> dict[str, Any]:
    try:
        return await updater.apply()
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e


@app.get("/api/update/status")
def update_status() -> dict[str, Any]:
    return updater.status()


@app.post("/api/shutdown")
async def shutdown() -> dict[str, bool]:
    await llm.manager.unload()
    asyncio.create_task(updater.shutdown())
    return {"ok": True}


# ---------------- the web UI ----------------

if (config.STATIC_DIR / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=config.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise _404()
        f = config.STATIC_DIR / path
        if path and f.is_file() and config.STATIC_DIR in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(config.STATIC_DIR / "index.html")


def run() -> None:
    import os

    import uvicorn

    uvicorn.run("burrow.main:app", host="0.0.0.0", port=int(os.environ.get("BURROW_PORT", "7700")))


if __name__ == "__main__":
    run()
