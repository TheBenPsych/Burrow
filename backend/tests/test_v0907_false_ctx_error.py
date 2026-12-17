"""v0.90.7 (a Burrow user via Ben, 2026-12-17): replies that came through fine but still showed a "ran out of context
room" error. The engine's "Context size has been exceeded." (its shared memory briefly full, often from the side
lane's leftovers) was shown as a raw error, and the same error part-way through a reply was skipped."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    import shutil
    from burrow import config, db, main
    d = config.LLM_DIR / "someone__Busy-GGUF"
    write_gguf(d / "busy-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c
        for m in c.get("/api/models").json():
            if m["repo"] == "someone/Busy-GGUF":
                db.delete_model(m["id"])
    shutil.rmtree(d, ignore_errors=True)


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def _load(client):
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Busy-GGUF")
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"


def test_busy_memory_is_its_own_kind_of_ctx_full():
    from burrow import llm
    e = llm.ctx_full('{"error": {"code": 500, "message": "Context size has been exceeded.", "type": "server_error"}}')
    assert e is not None and e.code == "ctx_full" and e.details.get("busy")
    assert "busy" in str(e) and "filled up" not in str(e)
    real = llm.ctx_full('{"error": {"type": "exceed_context_size_error", "message": "the request exceeds the available '
                        'context size", "n_prompt_tokens": 9000, "n_ctx": 8192}}')
    assert real is not None and not real.details.get("busy")


def test_busy_engine_is_tried_again_without_an_error(client):
    _load(client)
    conv = client.post("/api/conversations", json={}).json()
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "busy once please"}))
    kinds = [e["type"] for e in events]
    assert "error" not in kinds, events[-1]
    assert kinds[-1] == "done"
    trim = [e for e in events if e["type"] == "step" and e.get("id") == "trim"]
    assert trim and "Made room" in trim[-1]["text"]
    msgs = client.get(f"/api/conversations/{conv['id']}").json()["messages"]
    assert msgs[-1]["role"] == "assistant" and "busy once please" in msgs[-1]["content"]
    client.post("/api/models/unload")


def test_error_part_way_keeps_the_reply_and_shows_no_error(client):
    _load(client)
    conv = client.post("/api/conversations", json={}).json()
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "stop midway please"}))
    kinds = [e["type"] for e in events]
    assert "error" not in kinds, events[-1]
    assert kinds[-1] == "done"
    msgs = client.get(f"/api/conversations/{conv['id']}").json()["messages"]
    assert msgs[-1]["role"] == "assistant" and msgs[-1]["content"].startswith("You said")
    client.post("/api/models/unload")


def test_chat_stream_turns_a_mid_reply_memory_error_into_a_cut_off():
    import asyncio

    import httpx
    from burrow import llm

    lines = ('data: {"choices": [{"delta": {"content": "Hello "}}]}\n\n'
             'data: {"error": {"code": 500, "message": "Context size has been exceeded.", "type": "server_error"}}\n\n')

    def handler(request):
        return httpx.Response(200, text=lines, headers={"Content-Type": "text/event-stream"})

    real = httpx.AsyncClient

    class Fake(real):
        def __init__(self, *a, **k):
            super().__init__(*a, transport=httpx.MockTransport(handler), **{x: y for x, y in k.items() if x != "transport"})

    async def run():
        m = llm.LlamaManager()
        m.state = "ready"
        out = []
        async for ev in m.chat_stream([{"role": "user", "content": "hi"}], {}):
            out.append(ev)
        return out

    llm.httpx.AsyncClient = Fake
    try:
        out = asyncio.run(run())
    finally:
        llm.httpx.AsyncClient = real
    assert {"type": "content", "text": "Hello "} in out
    assert out[-1] == {"type": "finish", "reason": "length"}
