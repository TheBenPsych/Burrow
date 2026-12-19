"""Model teamwork (v0.27.0): a small helper model on the processor, plus Smart / Fast / Writer roles.

The helper is a second, small chat model (about 1 to 3 GB) that runs on the processor (CPU) and in normal RAM, never
on the graphics card, so it can't push the big model out or freeze the PC. It does the small jobs that would
otherwise make the big model stop and think: chat titles, deciding web search wording, and planning research. When no
helper is picked, or it can't start, the big model does those jobs as before.

Roles: you can name a model for Smart (hard questions), Fast (everyday chat) and Writer (stories). With "switch by
itself" on, a story chat uses the Writer and other chats use Smart, loading through the usual fit checks (one big model
at a time on the graphics card, as before)."""
from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import config, db, host, warm

router = APIRouter()

PORT = int(os.environ.get("BURROW_HELPER_PORT", str(config.LLAMA_PORT + 1)))
CTX = 4096
MAX_HELPER_MB = 4096  # bigger models are too slow on a processor for quick jobs
IDLE_STOP_S = 20 * 60  # give the RAM back after 20 quiet minutes
RECOMMENDED = {"repo": "unsloth/Qwen3.5-2B-GGUF", "name": "Qwen3.5 2B", "size_gb": 1.3}  # v0.48.0 (was Qwen3 1.7B)


CARD_SPARE_MB = 1024   # v0.75.2: graphics memory that must still be free after the helper moved onto the card
CARD_EXTRA_MB = 700    # the helper's working space on top of its file


class HelperError(RuntimeError):
    pass


def card_room(file_mb: int) -> bool:
    """v0.75.2: may the helper run on the graphics card right now? Only when its whole size fits in memory that is
    free at this moment with a margin on top of the usual safety margin, and nothing that needs the card (a picture,
    a clip, training, a chat model still loading) is going on. It gives the card back before any of those start."""
    if not db.get_setting("helper_on_card", True):
        return False
    try:
        from . import gpu, hold, images, llm, video
        if hold.busy() or images.manager.busy() or video.manager.busy() or llm.manager.state == "loading":
            return False
        g = gpu.status(0)
        if not g.get("available"):
            return False
        return int(g.get("free_mb") or 0) - (file_mb + CARD_EXTRA_MB) >= config.VRAM_SAFETY_MB + CARD_SPARE_MB
    except Exception:  # noqa: BLE001 - any doubt: the processor, as before
        return False


def threads() -> int:
    n = os.cpu_count() or 4
    return max(2, min(8, n // 2))  # leave half the processor for Windows and the big model's own work


class Helper:
    def __init__(self) -> None:
        self.proc: asyncio.subprocess.Process | None = None
        self.state = "idle"  # idle | loading | ready | error
        self.model_id: str | None = None
        self.error = ""
        self.last_used = 0.0
        self._lock = asyncio.Lock()
        self._log = config.LOG_DIR / "helper-llama.log"
        self.base_url = f"http://127.0.0.1:{PORT}"
        self._idle: asyncio.Task | None = None
        self.on_card = False  # v0.75.2: running on the graphics card (only while there is clearly room)
        self.card_mb = 0      # about how much graphics memory it holds there

    async def leave_card(self) -> None:
        """Something needs the graphics card: a helper that sits on it stops at once (it starts again by itself,
        on the processor or the card, the next time it's needed)."""
        if not self.on_card:
            return
        async with self._lock:
            if self.on_card:
                await self._stop()

    def status(self) -> dict[str, Any]:
        if self.state == "ready" and self.proc and self.proc.returncode is not None:
            self.state, self.error = "error", "The helper model stopped."
        m = db.get_model(self.model_id) if self.model_id else None
        return {"state": self.state, "model_id": self.model_id, "model_name": (m or {}).get("name"), "error": self.error,
                "picked": picked_id(), "on_card": self.on_card and self.state == "ready"}

    async def ensure(self) -> bool:
        """Start the helper if one is picked. False = use the big model instead (no helper, or it can't run)."""
        mid = picked_id()
        if not mid:
            return False
        if self.state == "ready" and self.model_id == mid and self.proc and self.proc.returncode is None:
            self.last_used = time.monotonic()
            return True
        async with self._lock:
            if self.state == "ready" and self.model_id == mid and self.proc and self.proc.returncode is None:
                return True
            m = db.get_model(mid)
            if not m or m["kind"] != "llm":
                self.state, self.error = "error", "The helper model isn't installed any more."
                return False
            path = config.LLM_DIR / m["files"][0]
            need = m["size_bytes"] // (1024 * 1024) + 600
            r = warm.ram()
            if r["total_mb"] and r["available_mb"] - need < config.RAM_FLOOR_MB:
                self.state, self.error = "error", "Not enough free RAM for the helper right now, so the main model helps instead."
                return False
            await self._stop()
            self.state, self.error, self.model_id = "loading", "", mid
            on_card = await asyncio.to_thread(card_room, m["size_bytes"] // (1024 * 1024))
            for on_card in ([True, False] if on_card else [False]):  # the card first when there's room, else as before
                args = [config.LLAMA_SERVER_BIN, "-m", str(path), "--host", "127.0.0.1", "--port", str(PORT),
                        "-c", str(CTX), "-ngl", "99" if on_card else "0", "-t", str(threads()), "--parallel", "1",
                        "--jinja", "--no-webui", "--cache-ram", "256"]
                log = open(self._log, "w")  # noqa: SIM115
                log.write("$ " + " ".join(args) + "\n")
                log.flush()
                try:
                    # on the processor it must never touch the graphics card
                    env = config.engine_env(None if on_card else {"CUDA_VISIBLE_DEVICES": ""})
                    self.proc = await asyncio.create_subprocess_exec(
                        *args, stdout=log, stderr=asyncio.subprocess.STDOUT, **host.spawn_kwargs(), env=env,
                        cwd=os.path.dirname(config.LLAMA_SERVER_BIN) or None)
                except OSError as e:
                    self.state, self.error = "error", f"Couldn't start the helper: {e}"
                    return False
                finally:
                    log.close()
                if await self._wait(self.proc, 180):
                    break
                await self._stop()
                self.state = "loading"
            else:
                self.state, self.error = "error", "The helper model didn't start, so the main model helps instead."
                return False
            self.state = "ready"
            self.on_card = on_card
            self.card_mb = m["size_bytes"] // (1024 * 1024) + CARD_EXTRA_MB if on_card else 0
            self.last_used = time.monotonic()
            if not self._idle or self._idle.done():
                self._idle = asyncio.create_task(self._idle_watch())
            return True

    async def _wait(self, proc: asyncio.subprocess.Process, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=3) as c:
            while time.monotonic() < deadline:
                if proc.returncode is not None:
                    return False
                try:
                    if (await c.get(self.base_url + "/health")).status_code == 200:
                        return True
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.4)
        return False

    async def _idle_watch(self) -> None:
        while self.state == "ready":
            await asyncio.sleep(60)
            if time.monotonic() - self.last_used > IDLE_STOP_S:
                async with self._lock:
                    await self._stop()
                return

    async def _stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc and proc.returncode is None:
            await host.stop_tree(proc, 8)
        self.state = "idle"
        if self.on_card:
            self.on_card, self.card_mb = False, 0
            try:
                from . import gpu
                gpu.invalidate()
            except Exception:  # noqa: BLE001
                pass

    async def stop(self) -> None:
        async with self._lock:
            await self._stop()
            self.model_id = None

    async def stream(self, messages: list[dict[str, Any]], params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        body: dict[str, Any] = {"messages": messages, "stream": True, "max_tokens": params.get("max_tokens") or 200,
                                "temperature": params.get("temperature", 0.3),
                                "chat_template_kwargs": {"enable_thinking": False}}
        self.last_used = time.monotonic()
        try:
            async with httpx.AsyncClient(headers=config.ENGINE_AUTH, timeout=httpx.Timeout(120, connect=3)) as c:
                async with c.stream("POST", self.base_url + "/v1/chat/completions", json=body) as r:
                    if r.status_code != 200:
                        raise HelperError(f"helper error {r.status_code}")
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
                        for ch in chunk.get("choices", []):
                            t = (ch.get("delta") or {}).get("content")
                            if t:
                                yield {"type": "content", "text": t}
        except httpx.HTTPError as e:
            raise HelperError(str(e)) from e
        self.last_used = time.monotonic()


helper = Helper()


HELPER_ON_LANE = "helper_on_lane"  # setting, default on (v1.0.4)


def on_lane() -> bool:
    """Small jobs go to the loaded chat model's second lane instead of the helper."""
    if not db.get_setting(HELPER_ON_LANE, True):
        return False
    from . import llm
    m = llm.manager
    if not (m.state == "ready" and int(getattr(m, "lanes", 1) or 1) >= 2):
        return False
    from . import goals
    return not goals._active  # project threads own both lanes while they write; small jobs use the helper then


def picked_id() -> str:
    return str(db.get_setting("helper_model", "") or "")


def quick(main_stream: Callable[..., AsyncIterator[dict[str, Any]]]) -> Callable[..., AsyncIterator[dict[str, Any]]]:
    """A stream function for small jobs: the helper when there is one, else the big model."""
    async def run(messages: list[dict[str, Any]], params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        if on_lane():
            # v1.0.4: the big model has a free second lane: it does small jobs far better and, on the graphics card,
            # faster than a small helper on the processor (Ben's check-up: a 1.7B helper wrote junk search words).
            p = {**params, "lane": "side"}
            p.setdefault("think", False)
            async for ev in main_stream(messages, p):
                yield ev
            return
        if await helper.ensure():
            sent = False
            try:
                async for ev in helper.stream(messages, params):
                    sent = True
                    yield ev
                return
            except HelperError:
                if sent:
                    return
        async for ev in main_stream(messages, params):
            yield ev
    return run


TITLE_PROMPT = ("Write a short title (2 to 6 words) for a chat that starts with the message below. Plain words, no "
                "quotes, no full stop, no emoji. Reply with the title only.")


async def nice_title(first_message: str, main_stream: Callable[..., AsyncIterator[dict[str, Any]]]) -> str:
    got: list[str] = []
    async for ev in quick(main_stream)([{"role": "system", "content": TITLE_PROMPT},
                                        {"role": "user", "content": first_message[:1500]}],
                                       {"think": False, "max_tokens": 24, "temperature": 0.3}):
        if ev.get("type") == "content":
            got.append(ev["text"])
    t = " ".join("".join(got).split()).strip().strip('"\'“”.').strip()
    t = t.split("\n")[0][:60]
    return t if 2 <= len(t) else ""


# ---------- roles ----------

ROLES = ("smart", "fast", "writer")


def roles() -> dict[str, str]:
    v = db.get_setting("model_roles", {}) or {}
    return {r: str(v.get(r) or "") for r in ROLES}


def role_auto() -> bool:
    return bool(db.get_setting("model_roles_auto", False))


def wanted_model(story: bool) -> str:
    """With "switch by itself" on: the Writer for stories, Smart for everything else ("" = leave the model alone)."""
    if not role_auto():
        return ""
    r = roles()
    return r["writer"] if story else r["smart"]


# ---------- API ----------

class TeamIn(BaseModel):
    helper_model: str | None = None
    roles: dict[str, str] | None = None
    roles_auto: bool | None = None


def _team() -> dict[str, Any]:
    small = [{"id": m["id"], "name": m["name"], "size_bytes": m["size_bytes"]} for m in db.list_models()
             if m["kind"] == "llm" and m["size_bytes"] <= MAX_HELPER_MB * 1024 * 1024]
    return {"helper": helper.status(), "helper_choices": small, "recommended_helper": RECOMMENDED,
            "roles": roles(), "roles_auto": role_auto(), "threads": threads()}


@router.get("/api/team")
def get_team() -> dict[str, Any]:
    return _team()


@router.put("/api/team")
async def put_team(t: TeamIn) -> dict[str, Any]:
    if t.helper_model is not None:
        if t.helper_model:
            m = db.get_model(t.helper_model)
            if not m or m["kind"] != "llm":
                raise HTTPException(404, "That model isn't installed.")
            if m["size_bytes"] > MAX_HELPER_MB * 1024 * 1024:
                raise HTTPException(400, "That model is too big to be a quick helper on the processor. Pick one under 4 GB.")
        db.set_setting("helper_model", t.helper_model)
        await helper.stop()
    if t.roles is not None:
        cur = roles()
        for r, mid in t.roles.items():
            if r in ROLES:
                if mid and not db.get_model(mid):
                    raise HTTPException(404, "That model isn't installed.")
                cur[r] = mid
        db.set_setting("model_roles", cur)
    if t.roles_auto is not None:
        db.set_setting("model_roles_auto", t.roles_auto)
    return _team()


@router.post("/api/team/helper/test")
async def test_helper() -> dict[str, Any]:
    t0 = time.monotonic()
    if not await helper.ensure():
        raise HTTPException(400, helper.error or "Pick a helper model first.")
    title = await nice_title("Can you help me plan a birthday party for my sister?", helper.stream)
    return {"ok": True, "seconds": round(time.monotonic() - t0, 1), "sample": title}
