"""v0.14.0: the Writing page (manuscripts with AI help on a selected passage)."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "wr__Test-GGUF" / "wr-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _load(c):
    m = next(x for x in c.get("/api/models").json() if x["repo"] == "wr/Test-GGUF")
    c.post(f"/api/models/{m['id']}/load", json={"ctx": 4096})


def _events(r):
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def test_create_save_list_delete(client):
    m = client.post("/api/writing", json={"title": "My book", "text": "Once upon a time."}).json()
    assert m["title"] == "My book" and m["words"] == 4
    out = client.put(f"/api/writing/{m['id']}", json={"text": "One two three", "title": "  "}).json()
    assert out["title"] == "Untitled story" and out["words"] == 3 and "text" not in out
    listed = client.get("/api/writing").json()
    assert any(x["id"] == m["id"] and x["preview"] == "One two three" and "text" not in x for x in listed)
    assert client.get(f"/api/writing/{m['id']}").json()["text"] == "One two three"
    client.delete(f"/api/writing/{m['id']}")
    assert client.get(f"/api/writing/{m['id']}").status_code == 404
    assert client.post("/api/writing", json={"project_id": "nope"}).status_code == 404


def test_from_chat_keeps_story_drops_tags(client):
    _load(client)
    conv = client.post("/api/conversations", json={}).json()
    from burrow import db
    db.add_message(conv["id"], "user", "hello")
    db.add_message(conv["id"], "assistant", "The door opened. <picture>a door</picture><choices>1. Go</choices>")
    m = client.post("/api/writing", json={"from_chat": conv["id"]}).json()
    assert m["text"] == "The door opened." and m["title"] == conv["title"]


def test_assist_streams_and_builds_prompt(client, monkeypatch, tmp_path):
    bodies = tmp_path / "b.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    _load(client)
    text = "First paragraph here.\n\nSecond paragraph, the one to fix.\n\nThird."
    m = client.post("/api/writing", json={"text": text}).json()
    start = text.index("Second") + 3  # cursor inside the paragraph, no selection
    r = client.post(f"/api/writing/{m['id']}/assist", json={"action": "expand", "text": text, "start": start, "end": start,
                                                            "instruction": "more rain"})
    ev = _events(r)
    assert ev[-1]["type"] == "done" and "".join(e.get("text", "") for e in ev if e["type"] == "content")
    body = json.loads(bodies.read_text().splitlines()[-1])
    prompt = body["messages"][1]["content"]
    assert "THE PASSAGE:\nSecond paragraph, the one to fix.\n\n" in prompt and "more rain" in prompt
    assert "First paragraph" in prompt and "Third." in prompt
    assert "dry_multiplier" in body  # stop-repeating is on for longer writing

    r = client.post(f"/api/writing/{m['id']}/assist", json={"action": "polish", "text": text, "start": 0, "end": 5})
    body = json.loads(bodies.read_text().splitlines()[-1])
    assert body["temperature"] == 0.3 and "THE PASSAGE:\nFirst\n" in body["messages"][1]["content"]

    client.post(f"/api/writing/{m['id']}/assist", json={"action": "continue", "text": text})
    assert "THE STORY SO FAR:\n" + text in json.loads(bodies.read_text().splitlines()[-1])["messages"][1]["content"]

    ev = _events(client.post(f"/api/writing/{m['id']}/assist", json={"action": "custom", "text": text}))
    assert ev[-1]["type"] == "error"
    assert client.post(f"/api/writing/{m['id']}/assist", json={"action": "explode", "text": text}).status_code == 422


def test_assist_needs_a_model(client):
    from burrow import llm
    m = client.post("/api/writing", json={"text": "x"}).json()
    client.post("/api/models/unload")
    if llm.manager.status()["state"] != "ready":
        r = client.post(f"/api/writing/{m['id']}/assist", json={"action": "rewrite", "text": "x y z"})
        assert r.status_code == 409
