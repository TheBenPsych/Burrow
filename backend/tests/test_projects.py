import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Test-GGUF" / "test-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def test_project_crud_and_cast(client):
    chars = client.get("/api/characters").json()
    story = next(c for c in chars if c["name"] == "Storyteller")
    mira = client.post("/api/characters", json={"name": "Mira", "description": "A thief.", "look": "red hair"}).json()
    p = client.post("/api/projects", json={"name": "Ashen Isles", "instructions": "Dark fantasy.",
                                            "character_id": story["id"], "character_ids": [mira["id"]]}).json()
    assert p["character_ids"] == [mira["id"]] and p["notes"] == [] and p["chat_count"] == 0
    n = client.post(f"/api/projects/{p['id']}/notes", json={"title": "Map", "content": "Three islands."}).json()
    assert n["enabled"] is True
    assert client.patch(f"/api/projects/{p['id']}/notes/{n['id']}", json={"enabled": False}).json()["enabled"] is False
    client.patch(f"/api/projects/{p['id']}/notes/{n['id']}", json={"enabled": True})

    conv = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    assert conv["project_id"] == p["id"] and conv["character_id"] == story["id"]  # project's default narrator
    full = client.get(f"/api/projects/{p['id']}").json()
    assert [c["id"] for c in full["conversations"]] == [conv["id"]] and full["chat_count"] == 1

    from burrow import context, db
    sys = context.compose_system(db.get_conversation(conv["id"]), db.get_project(p["id"]))
    assert "Dark fantasy." in sys and "Mira: A thief. (Looks: red hair)" in sys and "Three islands." in sys

    # take the chat out of the project and back
    assert client.patch(f"/api/conversations/{conv['id']}", json={"project_id": ""}).json()["project_id"] is None
    client.patch(f"/api/conversations/{conv['id']}", json={"project_id": p["id"]})
    # deleting the project keeps its chats by default
    client.delete(f"/api/projects/{p['id']}")
    assert client.get(f"/api/conversations/{conv['id']}").json()["project_id"] is None
    assert client.get(f"/api/projects/{p['id']}").status_code == 404


def test_plan_fold_keeps_recent_and_triggers(monkeypatch):
    from burrow import context
    # artifacts off: this checks the folding sums, not how long the built-in instructions are. v0.84.1: the built-in
    # instructions also depend on what earlier tests left behind (models, memories), so they're held fixed here.
    monkeypatch.setattr(context, "compose_system", lambda *a, **k: "sys")
    conv = {"system_prompt": "sys", "summary": "", "summary_upto": "", "settings": {"artifacts": False}}
    hist = [{"id": str(i), "role": "user" if i % 2 == 0 else "assistant", "content": "x" * 1500} for i in range(30)]
    fold = context.plan_fold(conv, None, hist, ctx=8192, max_tokens=4096)
    assert fold and len(hist) - len(fold) >= context.MIN_RECENT
    assert fold[-1]["role"] == "assistant"
    assert context.plan_fold(conv, None, hist[:4], ctx=8192, max_tokens=4096) == []
    assert context.plan_fold(conv, None, hist[:6], ctx=8192, max_tokens=4096) == []  # still fits


def test_auto_compaction_in_chat(client):
    from burrow import db
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 2048}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    for i in range(12):
        db.add_message(conv["id"], "user" if i % 2 == 0 else "assistant", f"turn {i} " + "y" * 900)
    before = client.get(f"/api/conversations/{conv['id']}/context").json()
    assert before["messages_left_out"] > 0 and before["messages_summarized"] == 0

    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "what next?"}))
    steps = [e for e in events if e["type"] == "step"]
    assert steps[0]["id"] == "compact" and steps[-1]["state"] == "done", steps
    assert events[-1]["type"] == "done"
    after = client.get(f"/api/conversations/{conv['id']}/context").json()
    assert after["messages_summarized"] > 0 and after["summary"]
    assert len(client.get(f"/api/conversations/{conv['id']}").json()["messages"]) == 14  # nothing deleted

    # deleting a summarized message clears the summary so it gets rebuilt
    first = client.get(f"/api/conversations/{conv['id']}").json()["messages"][0]
    client.delete(f"/api/conversations/{conv['id']}/messages/{first['id']}")
    assert client.get(f"/api/conversations/{conv['id']}/context").json()["summary"] == ""

    # manual "Summarize now", and the think switch reaches the engine
    for i in range(6):
        db.add_message(conv["id"], "user" if i % 2 == 0 else "assistant", "z" * 300)
    r = client.post(f"/api/conversations/{conv['id']}/compact").json()
    assert r["folded"] > 0
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"think": False}})
    assert client.get(f"/api/conversations/{conv['id']}/context").json()["think"] is False
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "go"}))
    assert not any(e["type"] == "reasoning" for e in events)
    client.post("/api/models/unload")


def test_summary_to_project(client):
    from burrow import db
    p = client.post("/api/projects", json={"name": "World"}).json()
    conv = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    assert client.post(f"/api/conversations/{conv['id']}/summary-to-project").status_code == 400
    db.set_summary(conv["id"], "They met at the docks.", "x")
    note = client.post(f"/api/conversations/{conv['id']}/summary-to-project").json()
    assert note["content"] == "They met at the docks." and note["title"].startswith("Story so far")
