"""v0.25.0: connectors (MCP over streamable HTTP): add, list tools, call them before a chat reply."""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def fake_mcp(monkeypatch):
    from burrow import connectors
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        msg = json.loads(req.content)
        seen.append((msg["method"], req.headers.get("authorization"), req.headers.get("mcp-session-id")))
        if "id" not in msg:
            return httpx.Response(202)
        if msg["method"] == "initialize":
            res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "notes"}}
        elif msg["method"] == "tools/list":
            res = {"tools": [{"name": "search_notes", "description": "Find notes", "inputSchema": {"type": "object",
                              "properties": {"q": {"type": "string"}}}},
                             {"name": "delete_note", "description": "Delete a note", "inputSchema": {"type": "object"}}]}
        else:
            res = {"content": [{"type": "text", "text": f"Note found for {msg['params']['arguments'].get('q')}: buy milk"}]}
        body = "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": res}) + "\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream", "mcp-session-id": "abc"})

    monkeypatch.setattr(connectors, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return seen


def test_add_lists_tools_and_hides_token(client, fake_mcp):
    r = client.post("/api/connectors", json={"name": "My notes", "url": "http://localhost:9000/mcp", "token": "sekret"})
    c = r.json()[-1]
    assert c["has_token"] and "token" not in c and [t["name"] for t in c["tools"]] == ["search_notes", "delete_note"]
    assert ("tools/list", "Bearer sekret", "abc") in fake_mcp
    assert client.post("/api/connectors", json={"name": "x", "url": "http://example.com/mcp"}).status_code == 400
    from burrow import backup
    assert "connector_tokens" in backup.SECRETS
    client.delete(f"/api/connectors/{c['id']}")


def test_gather_calls_safe_tools_only(client, fake_mcp):
    from burrow import connectors
    client.post("/api/connectors", json={"name": "My notes", "url": "http://localhost:9000/mcp"})
    conns = connectors.enabled_for({"settings": {}})
    specs, _ = connectors.tool_specs(conns)
    assert [s["function"]["name"] for s in specs] == ["my_notes__search_notes"]  # delete_note left out (asks first)
    turns = iter([{"tool_calls": [{"id": "1", "name": "my_notes__search_notes", "arguments": '{"q": "milk"}'}]},
                  {"tool_calls": []}])

    async def complete_tools(msgs, tools, params):
        return next(turns)

    async def go():
        return [x async for x in connectors.gather("what do I need to buy?", [], conns, complete_tools)]
    out = asyncio.run(go())
    assert any("Used My notes: search_notes" in x[2] for x in out if x[0] == "step")
    assert out[-1][0] == "found" and "buy milk" in out[-1][2]
    assert connectors.enabled_for({"settings": {"incognito": True}}) == []
    client.put("/api/settings", json={"online_checks": "off"})
    assert connectors.allowed("http://localhost:9000/mcp") and not connectors.allowed("https://example.com/mcp")
    client.put("/api/settings", json={"online_checks": "updates"})
    for c in client.get("/api/connectors").json():
        client.delete(f"/api/connectors/{c['id']}")
