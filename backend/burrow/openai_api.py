"""Let other apps use Burrow's chat model (v0.15.0). Off until you turn it on in Settings.

Apps that speak the common "OpenAI-compatible" language (SillyTavern, writing tools, editor plugins, scripts) can then
send chat requests to http://localhost:7700/v1 with Burrow's key. They get whichever chat model Burrow has loaded, so
Burrow stays in charge of the graphics card: an app can never load a model that doesn't fit or freeze the PC.

- Off by default. Turning it on makes a random key; apps must send it ("Authorization: Bearer <key>").
- Port 7700 only listens to this PC unless you turned on phone access, so normally only apps on this PC can reach it.
- Requests from web pages in a browser are refused (they carry an Origin header), so a website can't use it.
- Nothing here talks to the internet.
"""

from __future__ import annotations

import hmac
import json
import secrets
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from . import config, db, llm

router = APIRouter()

# fields an app may set; everything else (like a different model, grammar files or slot tricks) is dropped
PASS = {"messages", "stream", "temperature", "top_p", "top_k", "min_p", "max_tokens", "max_completion_tokens", "stop",
        "presence_penalty", "frequency_penalty", "repeat_penalty", "seed", "n_probs", "logit_bias", "response_format",
        "tools", "tool_choice", "parallel_tool_calls", "stream_options", "dry_multiplier", "dry_base",
        "dry_allowed_length", "dry_penalty_last_n", "dry_sequence_breakers", "xtc_probability", "xtc_threshold",
        "typical_p", "chat_template_kwargs", "reasoning_format"}
MAX_TOKENS = 8192


def enabled() -> bool:
    return bool(db.get_setting("api_on", False))


def key() -> str:
    return db.get_setting("api_key", "") or ""


def _err(status: int, message: str, kind: str = "invalid_request_error") -> JSONResponse:
    return JSONResponse({"error": {"message": message, "type": kind}}, status_code=status)


def _gate(request: Request) -> JSONResponse | None:
    if not enabled():
        return _err(403, "Burrow's app connection is off. Turn it on in Burrow: Settings → Privacy → Let other apps use "
                    "Burrow.", "permission_error")
    if request.headers.get("origin"):
        return _err(403, "Web pages can't use Burrow's app connection.", "permission_error")
    auth = request.headers.get("authorization", "")
    given = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("x-api-key", "")
    if not key() or not hmac.compare_digest(given.encode(), key().encode()):
        return _err(401, "Wrong or missing key. Copy it from Burrow: Settings → Privacy → Let other apps use Burrow.",
                    "authentication_error")
    return None


def _model_name(m: dict[str, Any] | None) -> str:
    return (m or {}).get("name") or "burrow"


@router.get("/v1/models")
async def models(request: Request) -> Any:
    if (bad := _gate(request)) is not None:
        return bad
    st = llm.manager.status()
    m = db.get_model(st["model_id"]) if st.get("model_id") else None
    data = []
    if m:
        data.append({"id": _model_name(m), "object": "model", "created": int(m.get("installed_at") or time.time()),
                     "owned_by": "burrow", "loaded": st["state"] == "ready"})
    return {"object": "list", "data": data}


@router.post("/v1/chat/completions")
async def chat(request: Request) -> Any:
    from . import images
    from .vram import swapper

    if (bad := _gate(request)) is not None:
        return bad
    try:
        raw = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _err(400, "The request body isn't valid JSON.")
    if not isinstance(raw, dict) or not isinstance(raw.get("messages"), list) or not raw["messages"]:
        return _err(400, "Send a list of messages.")
    if llm.manager.status()["state"] != "ready":
        if swapper.swapped_out:  # resting while pictures were made: bring it back, the same way a chat does
            try:
                await swapper.ensure_chat(images_busy=images.manager.busy)
            except llm.LoadError as e:
                return _err(503, str(e), "server_error")
        if llm.manager.status()["state"] != "ready":
            return _err(503, "No chat model is loaded in Burrow. Load one there first (top of any chat).", "server_error")
    body = {k: v for k, v in raw.items() if k in PASS}
    for k in ("max_tokens", "max_completion_tokens"):
        if isinstance(body.get(k), int):
            body[k] = max(1, min(body[k], MAX_TOKENS))
    if "max_tokens" not in body and "max_completion_tokens" not in body:
        body["max_tokens"] = 2048
    model = db.get_model(llm.manager.model_id or "")
    body["model"] = _model_name(model)
    stream = bool(body.get("stream"))
    url = llm.manager.base_url + "/v1/chat/completions"

    if not stream:
        llm.manager.active += 1  # a reply is being written: the swapper waits before it unloads the model
        try:
            async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=httpx.Timeout(600, connect=5)) as client:
                r = await client.post(url, json=body)
            try:
                out = r.json()
            except ValueError:
                return _err(502, "The chat engine sent back something unexpected.", "server_error")
            if isinstance(out, dict):
                out["model"] = body["model"]
            return JSONResponse(out, status_code=r.status_code)
        except httpx.TransportError:
            return _err(502, "Lost the connection to Burrow's chat engine. Try again.", "server_error")
        finally:
            llm.manager.active -= 1

    async def relay() -> AsyncIterator[bytes]:
        llm.manager.active += 1
        try:
            async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=httpx.Timeout(None, connect=5)) as client:
                async with client.stream("POST", url, json=body) as r:
                    if r.status_code != 200:
                        text = (await r.aread()).decode(errors="replace")[:500]
                        yield f"data: {json.dumps({'error': {'message': text, 'type': 'server_error'}})}\n\n".encode()
                        return
                    async for chunk in r.aiter_raw():
                        yield chunk
        except httpx.TransportError:
            yield b'data: {"error": {"message": "Lost the connection to Burrow\'s chat engine.", "type": "server_error"}}\n\n'
        finally:
            llm.manager.active -= 1

    return StreamingResponse(relay(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# ---------- the switch in Settings ----------

class ApiIn(BaseModel):
    on: bool | None = None
    new_key: bool = False


def state() -> dict[str, Any]:
    return {"on": enabled(), "key": key() if enabled() else "", "path": "/v1"}


@router.get("/api/apps")
def get_state() -> dict[str, Any]:
    return state()


@router.put("/api/apps")
def set_state(body: ApiIn) -> dict[str, Any]:
    if body.on is not None:
        db.set_setting("api_on", body.on)
    if (body.on and not key()) or body.new_key:
        db.set_setting("api_key", "burrow-" + secrets.token_urlsafe(24))
    return state()
