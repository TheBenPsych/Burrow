"""Batch 4: free memory now, download pause/resume, disk cleanup, speed test and favourites."""

import asyncio
import os
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf, docker_only


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Upkeep-GGUF" / "upkeep-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    from burrow import downloads
    monkeypatch.setattr(downloads, "backoff", lambda attempt: 0)


def job_of(client, jid):
    return next(x for x in client.get("/api/downloads").json() if x["id"] == jid)


def wait_state(client, jid, states, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        j = job_of(client, jid)
        if j["state"] in states:
            return j
        time.sleep(0.05)
    raise AssertionError(f"download never reached {states}: {job_of(client, jid)}")


def chat_model(client):
    return next(m for m in client.get("/api/models").json() if "upkeep-Q4" in m["files"][0])


def test_pause_keeps_progress_and_resume_finishes(client, monkeypatch):
    from burrow import config, hf
    payload = b"GGUF" + os.urandom(6000 - 4)  # real header: random bytes can look like a program to the safety check
    gate = {"slow": True}

    async def handler(req: httpx.Request) -> httpx.Response:
        rng = req.headers.get("range")
        if rng == "bytes=0-0":
            return httpx.Response(200, content=payload)  # no ranges on the probe → single stream
        if gate["slow"]:
            await asyncio.sleep(5)
        start = int(rng.removeprefix("bytes=").rstrip("-")) if rng else 0
        status = 206 if rng else 200
        hdr = {"Content-Range": f"bytes {start}-{len(payload) - 1}/{len(payload)}"} if rng else {}
        return httpx.Response(status, content=payload[start:], headers=hdr)

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    job = client.post("/api/downloads", json={"repo": "acme/Pause-GGUF", "key": "pause-Q4_K_M", "files":
                                              ["pause-Q4_K_M.gguf"], "size_bytes": len(payload)}).json()
    wait_state(client, job["id"], ("downloading",))
    r = client.post(f"/api/downloads/{job['id']}/pause")
    assert r.status_code == 200 and r.json()["state"] == "paused"
    time.sleep(0.2)
    assert job_of(client, job["id"])["state"] == "paused"  # the stopped task must not flip it to "cancelled"
    gate["slow"] = False
    r = client.post(f"/api/downloads/{job['id']}/resume")
    assert r.json()["state"] in ("queued", "downloading", "done")
    done = wait_state(client, job["id"], ("done", "error", "cancelled"))
    assert done["state"] == "done", done
    assert (config.LLM_DIR / "acme__Pause-GGUF" / "pause-Q4_K_M.gguf").read_bytes() == payload
    client.delete(f"/api/models/{job['model_id']}")


def test_pause_all_and_queue_positions(client):
    from burrow import downloads
    m = downloads.manager
    a = {"id": "a", "state": "queued", "created_at": 1.0, "kind": "llm", "items": []}
    b = {"id": "b", "state": "queued", "created_at": 2.0, "kind": "llm", "items": []}
    m.jobs.update(a=a, b=b)
    try:
        assert m.positions() == {"a": 1, "b": 2}
        assert m.pause_all() == 2
        assert a["state"] == b["state"] == "paused"
        assert m.positions() == {}
    finally:
        m.jobs.pop("a"), m.jobs.pop("b")


@docker_only
def test_cleanup_lists_only_abandoned_pieces(client):
    from burrow import config, downloads
    junk = config.LLM_DIR / "old__Gone-GGUF" / "gone.gguf.part"
    junk.parent.mkdir(parents=True, exist_ok=True)
    junk.write_bytes(b"x" * 1234)
    (junk.parent / "gone.gguf.part.json").write_text("{}")
    leftover = downloads.INCOMING_DIR / "stray.safetensors"
    leftover.parent.mkdir(parents=True, exist_ok=True)
    leftover.write_bytes(b"y" * 99)
    # a paused download's pieces must be kept
    keep = config.LLM_DIR / "acme__Keep-GGUF" / "keep.gguf"
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.with_name("keep.gguf.part").write_bytes(b"z" * 10)
    downloads.manager.jobs["keep"] = {"id": "keep", "state": "paused", "created_at": 1.0, "kind": "llm",
                                      "items": [{"url": "", "dest": "acme__Keep-GGUF/keep.gguf"}]}
    try:
        info = client.get("/api/cleanup").json()
        names = {f["name"] for f in info["leftovers"]}
        assert {"gone.gguf.part", "gone.gguf.part.json", "stray.safetensors"} <= names
        assert "keep.gguf.part" not in names
        assert info["leftover_bytes"] >= 1234 + 99
        assert any(m["kind"] == "llm" for m in info["models"])
        paths = [f["path"] for f in info["leftovers"]] + ["/etc/passwd", str(keep.with_name("keep.gguf.part"))]
        r = client.post("/api/cleanup", json={"paths": paths}).json()
        assert r["removed"] >= 3 and r["freed_bytes"] >= 1234 + 99
        assert not junk.exists() and not leftover.exists()
        assert keep.with_name("keep.gguf.part").exists()  # not on the list, so untouched
        assert os.path.exists("/etc/passwd")
    finally:
        downloads.manager.jobs.pop("keep", None)


def test_favorite_and_speed_test(client):
    m = chat_model(client)
    assert client.put(f"/api/models/{m['id']}/favorite", json={"favorite": True}).status_code == 200
    assert chat_model(client)["meta"]["favorite"] is True
    assert client.post(f"/api/models/{m['id']}/speed-test").status_code == 409  # not loaded yet
    assert client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).status_code == 200
    assert chat_model(client)["meta"]["last_used"] > 0
    r = client.post(f"/api/models/{m['id']}/speed-test")
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["tok_s"] > 0 and s["tokens"] > 0 and s["rating"]
    meta = chat_model(client)["meta"]
    assert meta["speed"]["tok_s"] == s["tok_s"] and meta["favorite"] is True
    client.put(f"/api/models/{m['id']}/favorite", json={"favorite": False})
    assert "favorite" not in chat_model(client)["meta"]


def test_free_memory_unloads_everything(client):
    m = chat_model(client)
    if client.get("/api/system").json()["llm"]["state"] != "ready":
        client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096})
    r = client.post("/api/memory/free")
    assert r.status_code == 200, r.text
    body = r.json()
    assert "chat model" in body["freed"] and "ram" in body
    assert client.get("/api/system").json()["llm"]["state"] == "idle"
    assert client.post("/api/memory/free").json()["message"] == "Nothing was loaded."
