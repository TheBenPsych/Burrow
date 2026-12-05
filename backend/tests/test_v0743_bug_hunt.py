"""v0.74.3 bug hunt: fixes found while checking everything added from v0.48 to v0.74."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Hunt-GGUF" / "hunt-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _model(client):
    return next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Hunt-GGUF")


def test_no_internet_gives_a_plain_message_not_a_crash(client, monkeypatch):
    from burrow import mcserver

    class Down:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, *a, **k): raise httpx.ConnectError("no route")

    monkeypatch.setattr(mcserver.httpx, "AsyncClient", Down)
    monkeypatch.setattr(mcserver, "_online", lambda: None)
    r = client.get("/api/mc/server/versions")
    assert r.status_code == 502
    assert "internet" in r.json()["detail"]


def test_background_work_from_a_reply_waits_its_turn():
    from burrow import config, faster

    async def main():
        token = faster.start_turn()  # inside a reply you are waiting for
        try:
            seen = await config.background(_mine())
        finally:
            faster.end_turn(token)
        return seen

    async def _mine():
        return faster._mine.get()

    assert asyncio.run(main()) is False, "a title or note started by a reply must not jump the queue"


def test_fresh_engine_restart_keeps_your_chat_memory_and_picture_reading(client, monkeypatch):
    from burrow import db, faster, llm
    m = _model(client)
    assert client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
    db.set_setting("last_model", {"model_id": m["id"], "ctx": 8192, "gpu_layers": None})
    calls = []

    async def fake_load(model_id, ctx=8192, gpu_layers=None, **kw):
        calls.append((model_id, ctx, gpu_layers, kw.get("vision")))
        return {}

    monkeypatch.setattr(llm.manager, "load", fake_load)
    monkeypatch.setattr(llm.manager, "vision", True)
    faster.speed.restart_due = True
    assert asyncio.run(faster.refresh_if_slow())
    assert calls == [(m["id"], 8192, None, True)]


def test_measured_size_can_only_trim_a_little():
    from burrow import llm
    llm.remember_measured("hunt-x", False, 8192, "f16", est_mb=20000, used_mb=14000)  # a reading taken at a bad moment
    assert llm.measured_offset_mb("hunt-x", False) == -2000


def test_chat_does_not_come_back_while_another_account_has_burrow_open(client, monkeypatch):
    from burrow import llm, sharing
    from burrow.vram import swapper
    monkeypatch.setattr(sharing, "card_guard", lambda: "Burrow is also open in another Windows account")
    swapper.swapped_out = {"model_id": _model(client)["id"], "ctx": 4096}
    try:
        monkeypatch.setattr(llm.manager, "state", "idle")
        with pytest.raises(llm.LoadError) as e:
            asyncio.run(swapper.ensure_chat())
        assert e.value.code == "other_account"
    finally:
        swapper.swapped_out = None


def test_video_lora_search_accepts_the_wan_family_list(monkeypatch):
    from burrow import civitai
    sent = {}

    async def fake_get(path, params):
        sent.update(params)
        return {"items": [], "metadata": {}}

    monkeypatch.setattr(civitai, "_get", fake_get)
    try:
        asyncio.run(civitai.search("", "lora", "popular", ["Wan Video 2.2 I2V-A14B", "Wan Video 14B i2v 480p"]))
    except (KeyError, TypeError):
        pass  # only the request matters here
    assert sent["baseModels"] == ["Wan Video 2.2 I2V-A14B", "Wan Video 14B i2v 480p"]
