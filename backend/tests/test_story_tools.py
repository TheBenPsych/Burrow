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


@pytest.fixture(scope="module")
def loaded(client):
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
    yield
    client.post("/api/models/unload")


def test_regenerate_keeps_versions_and_switch(client, loaded):
    conv = client.post("/api/conversations", json={}).json()
    sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "first"}))
    first_reply = client.get(f"/api/conversations/{conv['id']}").json()["messages"][-1]
    sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"regenerate": True}))
    full = client.get(f"/api/conversations/{conv['id']}").json()
    user = full["messages"][0]
    assert len(full["messages"]) == 2 and full["messages"][-1]["id"] != first_reply["id"]
    vs = full["versions"][user["id"]]
    assert len(vs) == 1
    r = client.post(f"/api/conversations/{conv['id']}/versions/{vs[0]['id']}").json()
    assert r["messages"][-1]["id"] == first_reply["id"]
    assert len(r["versions"][user["id"]]) == 1  # the other reply is now the saved one

    # editing the first message branches the whole chat from the start
    r = client.post(f"/api/conversations/{conv['id']}/messages/{user['id']}/branch").json()
    assert r["messages"] == [] and len(r["versions"][""]) == 1
    sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "second try"}))
    full = client.get(f"/api/conversations/{conv['id']}").json()
    assert full["messages"][0]["content"] == "second try"
    back = client.post(f"/api/conversations/{conv['id']}/versions/{full['versions'][''][0]['id']}").json()
    assert back["messages"][0]["content"] == "first"
    assert user["id"] in back["versions"]  # the nested reply version came back with it


def test_search_and_pins(client):
    from burrow import db
    conv = client.post("/api/conversations", json={}).json()
    db.add_message(conv["id"], "user", "The obsidian lighthouse glows at dusk")
    hits = client.get("/api/search", params={"q": "obsidian LIGHTHOUSE"}).json()
    assert [h["conversation_id"] for h in hits] == [conv["id"]] and "obsidian" in hits[0]["snippet"]
    assert client.get("/api/search", params={"q": "100%_"}).json() == []
    assert client.patch(f"/api/conversations/{conv['id']}", json={"pinned": True}).json()["pinned"] is True
    p = client.post("/api/projects", json={"name": "Pinned world"}).json()
    assert client.patch(f"/api/projects/{p['id']}", json={"pinned": True}).json()["pinned"] is True
    assert client.get("/api/projects").json()[0]["id"] == p["id"]


def test_story_facts(client, loaded):
    from burrow import context, db
    assert context.parse_facts("Sure!\n- Mira has red hair.\n* Teo is her brother\n- none") == ["Mira has red hair.", "Teo is her brother"]
    p = client.post("/api/projects", json={"name": "Facts world"}).json()
    conv = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    db.add_message(conv["id"], "user", "Who guards the gate?")
    db.add_message(conv["id"], "assistant", "- Old Brannoc guards the gate.")
    r = client.post(f"/api/conversations/{conv['id']}/facts").json()
    assert r["new_messages"] == 2 and r["upto"]
    note = client.post(f"/api/conversations/{conv['id']}/facts/save", json={"facts": ["Brannoc guards the gate"], "upto": r["upto"]}).json()["note"]
    assert note["title"] == "Story facts" and note["content"] == "- Brannoc guards the gate"
    client.post(f"/api/conversations/{conv['id']}/facts/save", json={"facts": ["The gate is iron"], "upto": r["upto"]})
    notes = client.get(f"/api/projects/{p['id']}").json()["notes"]
    assert len(notes) == 1 and notes[0]["content"].endswith("- The gate is iron")
    assert client.post(f"/api/conversations/{conv['id']}/facts").json()["new_messages"] == 0
    plain = client.post("/api/conversations", json={}).json()
    assert client.post(f"/api/conversations/{plain['id']}/facts").status_code == 400


def test_export(client):
    from burrow import db
    p = client.post("/api/projects", json={"name": "Saga"}).json()
    c1 = client.post("/api/conversations", json={"project_id": p["id"], "title": "Chapter One"}).json()
    db.add_message(c1["id"], "user", "begin")
    db.add_message(c1["id"], "assistant", "It was a **dark** night.\n\n> a whisper")
    r = client.get(f"/api/conversations/{c1['id']}/export", params={"format": "md"})
    assert r.status_code == 200 and "It was a **dark** night." in r.text and "begin" not in r.text
    assert 'filename="Chapter One.md"' in r.headers["content-disposition"]
    r = client.get(f"/api/conversations/{c1['id']}/export", params={"format": "txt", "mode": "chat"})
    assert "You: begin" in r.text
    r = client.get(f"/api/projects/{p['id']}/export", params={"format": "html"})
    assert "<strong>dark</strong>" in r.text and "<blockquote>" in r.text and "<h2>Chapter One</h2>" in r.text
    assert client.get(f"/api/conversations/{c1['id']}/stats").json()["words_story"] == 7
