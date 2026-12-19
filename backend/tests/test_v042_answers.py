"""v0.42.0: charts in chat, the AI looking through past chats by itself, and deeper research."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "ap__Test-GGUF" / "ap-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c
        import time

        from burrow import config, llm  # let background jobs (chat titles) finish before the next test file
        deadline = time.time() + 60
        while (llm.manager.active > 0 or any(not t.done() for t in config._background)) and time.time() < deadline:
            time.sleep(0.2)


def _load(client):
    m = next(x for x in client.get("/api/models").json() if x["repo"] == "ap/Test-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192})


def _last_system(path):
    # the newest chat body; tuneup's background think-level check (after a load) can land after it, so skip that one
    lines = [ln for ln in path.read_text().splitlines() if "burrow-level-check" not in ln]
    msgs = json.loads(lines[-1])["messages"]
    last = msgs[-1]["content"]
    if isinstance(last, list):
        last = " ".join(p.get("text", "") for p in last if p.get("type") == "text")
    return msgs[0]["content"] + "\n\n" + (last if msgs[-1]["role"] == "user" else "")


def test_chart_rules_only_when_a_chart_helps(client, monkeypatch, tmp_path):
    from burrow import calc
    assert calc.wants_chart("Make a bar chart of these numbers", [])
    assert calc.wants_chart("plot my sales over time", [])
    assert not calc.wants_chart("Write a poem about the sea", [])
    assert calc.wants_chart("what's the average score?", [{"name": "s.csv"}])
    bodies = tmp_path / "b.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    _load(client)
    conv = client.post("/api/conversations", json={}).json()
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Draw a pie chart: rent 1200, food 400, fun 150"})
    assert "```chart" in _last_system(bodies)
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Tell me a short story about a fox"})
    assert "```chart" not in _last_system(bodies)


def test_ai_looks_in_past_chats_by_itself(client, monkeypatch, tmp_path):
    from burrow import db, meaning
    hit = {"conversation_id": "x", "title": "Garden plans", "updated_at": 1.7e9, "message_id": "m",
           "text": "Tomatoes go in the sunny corner.", "score": 0.81}
    weak = dict(hit, title="Something else", score=0.65)
    monkeypatch.setattr(meaning, "search_chats", lambda q, conv, k=4: [hit, weak])
    monkeypatch.setattr(meaning.Embedder, "on", lambda self: True)
    c = {"settings": {}}
    assert [h["title"] for h in meaning.auto_search("where should the tomatoes go this year", c)] == ["Garden plans"]
    assert meaning.auto_search("thanks!", c) == [] and meaning.auto_search("ok cool", c) == []

    bodies = tmp_path / "b.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    _load(client)
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Where should the tomatoes go this year?"})
    assert "Remembered from your past chats: Garden plans" in r.text
    system = _last_system(bodies)
    assert "POSSIBLY RELATED" in system and "sunny corner" in system and "Something else" not in system
    # Off in Settings: nothing is looked up unless asked.
    assert client.put("/api/meaning", json={"auto": False}).json()["auto"] is False
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Where should the tomatoes go this year?"})
    assert "POSSIBLY RELATED" not in _last_system(bodies)
    client.put("/api/meaning", json={"auto": True})
    # Never in incognito chats.
    hidden = client.post("/api/conversations", json={"incognito": True}).json()
    assert not meaning.auto_recall_on(db.get_conversation(hidden["id"]))


def test_deep_research_reads_pages_together_and_looks_twice(monkeypatch):
    from burrow import websearch
    searched, live, peak = [], [0], [0]

    async def search(q, n=6):
        searched.append(q)
        return [{"title": f"{q} {i}", "url": f"https://s{len(searched)}-{i}.org/", "snippet": "s"} for i in range(3)]

    async def read(url, limit=12000):
        live[0] += 1
        peak[0] = max(peak[0], live[0])
        await asyncio.sleep(0.01)
        live[0] -= 1
        if "s1-0" in url:
            raise websearch.WebError("blocked")
        return {"url": url, "title": "", "text": "page text"}

    gaps = iter(["g1\ng2", "g3"])

    async def stream(msgs, params):
        text = "a\nb" if "planning" in msgs[0]["content"] else next(gaps, "NONE")
        yield {"type": "content", "text": text}

    monkeypatch.setattr(websearch, "search", search)
    monkeypatch.setattr(websearch, "read", read)

    async def go():
        return [x async for x in websearch.deep_research("Which heat pump?", stream, room_chars=30000)]
    out = asyncio.run(go())
    assert searched == ["a", "b", "g1", "g2", "g3"]
    assert peak[0] >= 2  # pages are read side by side
    steps = [o for o in out if o[0] == "step"]
    assert any("Couldn't read s1-0.org" in o[2] for o in steps)
    assert any(o[1] == "gaps1" for o in steps)
    block = out[-1][2]
    assert out[-1][0] == "found" and "# title" in block and "5 searches" in block


def test_crash_log_in_chat_gets_a_digest(client, monkeypatch, tmp_path):
    """v0.43.0 crash log fixer: a pasted log gets Burrow's own reading next to it."""
    bodies = tmp_path / "b.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    _load(client)
    conv = client.post("/api/conversations", json={}).json()
    log = ("[main/ERROR]: Incompatible mods found!\n"
           "\t - Mod 'Glowcap' (glowcap) 1.0.0 requires any version of fabric-api, which is missing!\n"
           "\tat net.fabricmc.loader.impl.FabricLoaderImpl.load(FabricLoaderImpl.java:190)\n"
           "\tat net.fabricmc.loader.impl.launch.knot.Knot.init(Knot.java:146)\n")
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "My game crashed:\n" + log})
    assert "Read the crash log" in r.text
    assert "CRASH LOG CHECK" in _last_system(bodies) and "Install fabric-api" in _last_system(bodies)
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Thanks, what should I build next?"})
    assert "CRASH LOG CHECK" not in _last_system(bodies)
