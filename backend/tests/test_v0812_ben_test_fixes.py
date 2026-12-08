"""v0.81.2 fixes from Ben's first chat-first test run."""
import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_chat_model_ram_counts_qwen4_word_table(monkeypatch):
    from burrow import llm, vram
    assert vram.chat_host_mb(None) == vram.LLAMA_HOST_MB
    monkeypatch.setattr(llm, "model_info", lambda m: {"lazy_bytes": 18 * 1024 ** 3})
    assert vram.chat_host_mb({"id": "q4"}) == vram.LLAMA_HOST_MB + 18 * 1024


def test_parking_skips_when_chat_needs_the_ram(monkeypatch):
    from burrow import comfy, llm, vram, warm
    calls = []

    class FakeComfy:
        busy = False
        def running(self): return True
        async def vram_mb(self): return 12000
        async def park(self, empty=False): calls.append(("park", empty)); return True
        async def stop(self): calls.append(("stop",))
    monkeypatch.setattr(comfy, "manager", FakeComfy())
    monkeypatch.setattr(llm, "model_info", lambda m: {"lazy_bytes": 18 * 1024 ** 3})
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 32768, "available_mb": 26000})
    sw = vram.Swapper() if hasattr(vram, "Swapper") else type(vram.swapper)()
    monkeypatch.setattr(sw, "keep_warm", lambda: True)
    asyncio.new_event_loop().run_until_complete(sw.free_image_engine(lambda t: None, None, {"id": "q4"}))
    # 12 GB image model + 21 GB chat doesn't fit 26 GB free: only the engine stays, the model isn't parked in RAM
    assert calls == [("park", True)]


def test_mod_request_is_not_one_texture():
    from burrow import coding
    assert coding.texture_request("Make me a Minecraft mod for 1.21 Fabric that adds copper tools with their own "
                                  "textures and crafting recipes.") is None


def test_make_clip_shows_a_note_when_waiting(client, monkeypatch):
    from burrow import agent, db, flows, story_clips
    db.set_setting("heads_up", "off")  # v0.83.0 the Go card is tested in test_v0830_batch2
    monkeypatch.setattr(story_clips, "pick_engine", lambda: "wan")
    cid = client.post("/api/conversations", json={}).json()["id"]
    out = asyncio.new_event_loop().run_until_complete(agent.do("make_clip", {"motion": "she waves"}, {"cid": cid}))
    assert "Never say" in out
    f = flows.view(flows.get(db.get_conversation(cid)["settings"]["flows_pending"][-1]))
    assert f["choice"]["kind"] == "note" and "starts moving" in f["choice"]["question"]
