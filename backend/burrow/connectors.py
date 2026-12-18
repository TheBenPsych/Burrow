"""Connectors (v0.25.0), like Claude's: let the AI use tools from MCP servers (the Model Context Protocol).

You add a connector by its web address (an MCP server that speaks "streamable HTTP", for example one running on
your own PC). Burrow asks it which tools it has. In a chat where connectors are on, the AI may call those tools before
it answers; every call shows as a step, and the reply is written from the results.

Safety:
- Nothing runs on your PC from here: Burrow only talks to the address you typed.
- An address outside your own PC or home network counts as going online: it's blocked when Settings → Privacy →
  "Going online" is Off.
- A connector's key (token) stays on this PC and is never written into backups.
- Tools whose name sounds like they change or delete things ask first: each connector has "Ask before changes" on
  by default, which leaves those tools out unless you switch it off."""
from __future__ import annotations

import ipaddress
import json
import re
import uuid
from typing import Any, AsyncIterator
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db

router = APIRouter()
PROTOCOL = "2025-06-18"
MAX_CONNECTORS = 20
MAX_CALLS = 4  # tool calls per reply
RESULT_CHARS = 6000
CHANGES = re.compile(r"(^|_|-|\b)(create|delete|remove|update|write|send|post|put|patch|edit|move|rename|set|add|"
                     r"insert|drop|upload|publish|merge|commit|push|pay|buy|order|book)", re.I)


class ConnectorError(RuntimeError):
    pass


# ---------- stored list (tokens kept apart so backups can leave them out) ----------

def all_connectors() -> list[dict[str, Any]]:
    v = db.get_setting("connectors", []) or []
    return [c for c in v if isinstance(c, dict) and c.get("id") and c.get("url")]


def _tokens() -> dict[str, str]:
    v = db.get_setting("connector_tokens", {}) or {}
    return v if isinstance(v, dict) else {}


def _public(c: dict[str, Any]) -> dict[str, Any]:
    return {**{k: v for k, v in c.items() if k != "token"}, "has_token": bool(_tokens().get(c["id"]))}


def is_local(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in ("localhost", "host.docker.internal") or host.endswith(".local") or host.endswith(".lan"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def allowed(url: str) -> bool:
    return is_local(url) or db.get_setting("online_checks", "updates") != "off"


# ---------- MCP over streamable HTTP ----------

def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(60, connect=8), follow_redirects=False)


class Session:
    """One short conversation with an MCP server: initialize, then list or call tools."""

    def __init__(self, c: dict[str, Any]):
        self.c = c
        self.sid: str | None = None
        self.n = 0
        self.client = _client()

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "MCP-Protocol-Version": PROTOCOL}
        tok = _tokens().get(self.c["id"])
        if tok:
            h["Authorization"] = f"Bearer {tok}"
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        return h

    async def _send(self, method: str, params: dict[str, Any] | None = None, note: bool = False) -> Any:
        if not allowed(self.c["url"]):
            raise ConnectorError("This connector is on the internet, and going online is off in Settings → Privacy.")
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not note:
            self.n += 1
            msg["id"] = self.n
        try:
            r = await self.client.post(self.c["url"], json=msg, headers=self._headers())
        except httpx.HTTPError as e:
            raise ConnectorError(f"Couldn't reach {self.c['name']} ({e.__class__.__name__}). Is it running?") from e
        if r.headers.get("mcp-session-id"):
            self.sid = r.headers["mcp-session-id"]
        if r.status_code in (401, 403):
            raise ConnectorError(f"{self.c['name']} said no (sign-in needed or the key is wrong).")
        if note:
            return None
        if r.status_code >= 400:
            raise ConnectorError(f"{self.c['name']} answered with an error ({r.status_code}).")
        data = _parse(r.headers.get("content-type", ""), r.text, msg["id"])
        if "error" in data:
            raise ConnectorError(f"{self.c['name']}: {data['error'].get('message', 'error')}")
        return data.get("result")

    async def __aenter__(self) -> "Session":
        await self._send("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                        "clientInfo": {"name": "Burrow", "version": "1"}})
        await self._send("notifications/initialized", note=True)
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.client.aclose()

    async def tools(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        cursor = None
        for _ in range(10):
            res = await self._send("tools/list", {"cursor": cursor} if cursor else {}) or {}
            out.extend(t for t in res.get("tools", []) if isinstance(t, dict) and t.get("name"))
            cursor = res.get("nextCursor")
            if not cursor:
                break
        return out

    async def call(self, name: str, args: dict[str, Any]) -> str:
        res = await self._send("tools/call", {"name": name, "arguments": args}) or {}
        parts = []
        for p in res.get("content", []) or []:
            if p.get("type") == "text":
                parts.append(p.get("text", ""))
            elif p.get("type") == "resource":
                parts.append(json.dumps(p.get("resource", {}))[:2000])
            else:
                parts.append(f"[{p.get('type', 'item')}]")
        if not parts and res.get("structuredContent") is not None:
            parts.append(json.dumps(res["structuredContent"]))
        text = "\n".join(parts).strip() or "(no result)"
        if res.get("isError"):
            text = "The tool reported an error: " + text
        return text[:RESULT_CHARS] + ("…" if len(text) > RESULT_CHARS else "")


def _parse(ctype: str, body: str, want_id: int) -> dict[str, Any]:
    if "text/event-stream" in ctype:
        for block in body.split("\n\n"):
            data = "\n".join(line[5:].strip() for line in block.splitlines() if line.startswith("data:"))
            if not data:
                continue
            try:
                msg = json.loads(data)
            except json.JSONDecodeError:
                continue
            if isinstance(msg, dict) and msg.get("id") == want_id:
                return msg
        raise ConnectorError("The connector's answer couldn't be read.")
    try:
        msg = json.loads(body)
    except json.JSONDecodeError as e:
        raise ConnectorError("The connector's answer couldn't be read (is this an MCP address?).") from e
    if isinstance(msg, list):
        msg = next((m for m in msg if m.get("id") == want_id), {})
    return msg


# ---------- in chats ----------

def enabled_for(conv: dict[str, Any] | None) -> list[dict[str, Any]]:
    s = (conv or {}).get("settings") or {}
    if s.get("connectors") is False or s.get("incognito"):
        return []
    return [c for c in all_connectors() if c.get("enabled", True) and c.get("tools")]


def _fname(c: dict[str, Any], tool: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", f"{c['slug']}__{tool}")[:64]


def tool_specs(conns: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, tuple[dict[str, Any], str]]]:
    specs, index = [], {}
    for c in conns:
        for t in c.get("tools", []):
            if c.get("ask_changes", True) and CHANGES.search(t["name"]):
                continue
            fn = _fname(c, t["name"])
            index[fn] = (c, t["name"])
            specs.append({"type": "function", "function": {
                "name": fn, "description": f"[{c['name']}] {(t.get('description') or '')[:400]}",
                "parameters": t.get("inputSchema") or {"type": "object", "properties": {}}}})
    return specs, index


TOOL_RULES = ("You can use tools from the user's connectors to look things up before answering. Only call a tool "
              "when the user's message needs information or an action from it; otherwise answer without tools. "
              "Call at most a few tools.")


async def gather(question: str, history: list[dict[str, Any]], conns: list[dict[str, Any]],
                 complete_tools: Any) -> AsyncIterator[tuple[str, str, str, str]]:
    """Let the model call connector tools, then hand back what they returned. Yields ("step", id, text, state) and
    finally ("found", "", block for the system prompt, "")."""
    specs, index = tool_specs(conns)
    if not specs:
        return
    msgs: list[dict[str, Any]] = [{"role": "system", "content": TOOL_RULES}]
    msgs += [{"role": m["role"], "content": m["content"]} for m in history[-6:]
             if m["role"] in ("user", "assistant") and isinstance(m.get("content"), str)]
    if not msgs[-1:] or msgs[-1]["role"] != "user" or msgs[-1]["content"] != question:
        msgs.append({"role": "user", "content": question})
    found: list[str] = []
    for n in range(MAX_CALLS):
        try:
            reply = await complete_tools(msgs, specs, {"think": False, "max_tokens": 400, "temperature": 0.2,
                                                      "many": True})
        except Exception as e:  # noqa: BLE001 - the chat reply still goes ahead
            if "no_tools" in str(getattr(e, "code", "")) or "tool" in str(e).lower():
                yield ("step", "conn", "This chat model can't use tools, so connectors were skipped.", "error")
            else:
                yield ("step", "conn", f"Connectors skipped ({str(e).splitlines()[0][:120]})", "error")
            break
        calls = reply.get("tool_calls") or []
        if not calls:
            break
        msgs.append({"role": "assistant", "content": reply.get("content") or "",
                     "tool_calls": [{"id": c["id"], "type": "function",
                                     "function": {"name": c["name"], "arguments": c.get("arguments") or "{}"}} for c in calls]})
        for call in calls:
            target = index.get(call["name"])
            sid = f"conn{n}-{call['id']}"
            if not target:
                text = "No such tool."
            elif call.get("problems"):  # v0.92.0 (batch 18, 6)
                from . import toolfix
                text = toolfix.retry_note(call)
            else:
                conn, tool = target
                yield ("step", sid, f"Using {conn['name']}: {tool}", "active")
                try:
                    args = json.loads(call.get("arguments") or "{}")
                    async with Session(conn) as s:
                        text = await s.call(tool, args if isinstance(args, dict) else {})
                    yield ("step", sid, f"Used {conn['name']}: {tool}", "done")
                    found.append(f"[{conn['name']} · {tool}]\n{text}")
                except (ConnectorError, json.JSONDecodeError) as e:
                    text = f"Failed: {e}"
                    yield ("step", sid, f"{conn['name']}: {tool} failed ({e})", "error")
            msgs.append({"role": "tool", "tool_call_id": call["id"], "content": text})
    if found:
        yield ("found", "", "RESULTS FROM THE USER'S CONNECTORS (tools you just used for this message; answer from "
                            "them and say which connector the facts came from):\n\n" + "\n\n".join(found), "")


# ---------- API ----------

class ConnectorIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=8, max_length=500)
    token: str | None = Field(default=None, max_length=4000)
    enabled: bool = True
    ask_changes: bool = True


class ConnectorPatch(BaseModel):
    enabled: bool | None = None
    ask_changes: bool | None = None


def _check_url(url: str) -> str:
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise HTTPException(400, "Use a plain web address that starts with http:// or https://")
    if u.scheme == "http" and not is_local(url):
        raise HTTPException(400, "Use https:// for connectors outside your own PC or home network.")
    return url.strip()


async def _refresh(c: dict[str, Any]) -> dict[str, Any]:
    try:
        async with Session(c) as s:
            tools = await s.tools()
        return {**c, "tools": [{"name": t["name"], "description": (t.get("description") or "")[:600],
                                "inputSchema": t.get("inputSchema") or {}} for t in tools][:80], "error": ""}
    except ConnectorError as e:
        return {**c, "error": str(e)}


def _store(items: list[dict[str, Any]]) -> None:
    db.set_setting("connectors", items)


@router.get("/api/connectors")
def list_connectors() -> list[dict[str, Any]]:
    return [_public(c) for c in all_connectors()]


@router.post("/api/connectors")
async def add_connector(c: ConnectorIn) -> list[dict[str, Any]]:
    cur = all_connectors()
    if len(cur) >= MAX_CONNECTORS:
        raise HTTPException(400, f"You can add up to {MAX_CONNECTORS} connectors.")
    name = re.sub(r"\s+", " ", c.name).strip()
    new = {"id": "c_" + uuid.uuid4().hex[:10], "name": name, "slug": re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:20] or "conn",
           "url": _check_url(c.url), "enabled": c.enabled, "ask_changes": c.ask_changes, "tools": [], "error": ""}
    if c.token:
        db.set_setting("connector_tokens", {**_tokens(), new["id"]: c.token.strip()})
    new = await _refresh(new)
    _store([*cur, new])
    return list_connectors()


@router.post("/api/connectors/{cid}/refresh")
async def refresh_connector(cid: str) -> list[dict[str, Any]]:
    cur = all_connectors()
    c = next((x for x in cur if x["id"] == cid), None)
    if not c:
        raise HTTPException(404, "No such connector")
    fresh = await _refresh(c)
    _store([fresh if x["id"] == cid else x for x in cur])
    return list_connectors()


@router.patch("/api/connectors/{cid}")
def patch_connector(cid: str, p: ConnectorPatch) -> list[dict[str, Any]]:
    cur = all_connectors()
    if not any(x["id"] == cid for x in cur):
        raise HTTPException(404, "No such connector")
    upd = {k: v for k, v in p.model_dump().items() if v is not None}
    _store([{**x, **upd} if x["id"] == cid else x for x in cur])
    return list_connectors()


@router.delete("/api/connectors/{cid}")
def delete_connector(cid: str) -> list[dict[str, Any]]:
    _store([x for x in all_connectors() if x["id"] != cid])
    db.set_setting("connector_tokens", {k: v for k, v in _tokens().items() if k != cid})
    return list_connectors()
