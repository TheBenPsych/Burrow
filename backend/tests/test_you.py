"""v0.13.0: personas, memory across chats, Write my line, one-click replies."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "you__Test-GGUF" / "you-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        m = next(x for x in c.get("/api/models").json() if x["repo"] == "you/Test-GGUF")
        c.post(f"/api/models/{m['id']}/load", json={"ctx": 4096})
        yield c


def _last_body(path):
    return json.loads(path.read_text().splitlines()[-1])


def test_personas_and_memories_reach_the_ai(client, monkeypatch, tmp_path):
    y = client.put("/api/you", json={"personas": [{"name": "Ben", "about": "Likes dragons."},
                                                  {"name": "Kael", "about": "A tired knight."}]}).json()
    ben, kael = y["personas"]
    assert y["persona_default"] == ben["id"]  # the first one becomes the default
    y = client.post("/api/you/memories", json={"texts": ["The user likes slow-burn stories.", "  ", "the user likes slow-burn stories."]}).json()
    assert [m["text"] for m in y["memories"]] == ["The user likes slow-burn stories."]  # blank and duplicate dropped

    from burrow import config  # noqa: F401
    bodies = tmp_path / "b.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    m = next(x for x in client.get("/api/models").json() if x["repo"] == "you/Test-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096})  # reload so the fake engine sees the env
    conv = client.post("/api/conversations", json={}).json()
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hi"})
    system = _last_body(bodies)["messages"][0]["content"]
    assert "called Ben" in system and "Likes dragons" in system and "slow-burn" in system

    story = next(c for c in client.get("/api/characters").json() if c["name"] == "Storyteller")
    sconv = client.post("/api/conversations", json={"character_id": story["id"]}).json()
    client.patch(f"/api/conversations/{sconv['id']}", json={"settings": {"persona": kael["id"], "memory": False}})
    client.post(f"/api/conversations/{sconv['id']}/chat", json={"content": "I draw my sword"})
    system = _last_body(bodies)["messages"][0]["content"]
    assert "called Kael" in system and "never write Kael's" in system and "slow-burn" not in system

    client.patch(f"/api/conversations/{sconv['id']}", json={"settings": {"persona": "none"}})
    client.post(f"/api/conversations/{sconv['id']}/chat", json={"content": "again"})
    assert "THE USER: " not in _last_body(bodies)["messages"][0]["content"]


def test_memory_edit_delete_and_forget(client):
    y = client.post("/api/you/memories", json={"texts": ["A", "B"]}).json()
    a = next(m for m in y["memories"] if m["text"] == "A")
    y = client.put(f"/api/you/memories/{a['id']}", json={"text": "A2"}).json()
    assert any(m["text"] == "A2" for m in y["memories"])
    y = client.delete(f"/api/you/memories/{a['id']}").json()
    assert not any(m["id"] == a["id"] for m in y["memories"])
    assert client.delete("/api/you/memories").json()["memories"] == []


def test_suggest_memories_and_write_my_line(client):
    conv = client.post("/api/conversations", json={}).json()
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "I'm learning to paint"})
    r = client.post(f"/api/conversations/{conv['id']}/memories/suggest")
    assert r.status_code == 200 and isinstance(r.json()["suggestions"], list)
    assert client.get("/api/you").json()["memories"] == []  # nothing saved until you pick
    r = client.post(f"/api/conversations/{conv['id']}/write-my-line", json={"hint": "ask about the weather"})
    assert r.status_code == 200 and r.json()["text"]


def test_quick_replies_settings(client):
    y = client.get("/api/you").json()
    assert y["quick_on"] == "stories" and y["quick_replies"][0]["label"] == "Keep going"
    y = client.put("/api/you", json={"quick_replies": [{"label": "Go", "text": "Go on.", "send": False}, {"label": "", "text": "x"}],
                                    "quick_on": "all"}).json()
    assert y["quick_replies"] == [{"label": "Go", "text": "Go on.", "send": False}] and y["quick_on"] == "all"
    assert client.put("/api/you", json={"quick_on": "sometimes"}).status_code == 422
    assert client.put("/api/you", json={"persona_default": "nope"}).status_code == 400
