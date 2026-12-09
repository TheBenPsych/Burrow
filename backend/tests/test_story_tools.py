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
    assert client.post(f"/api/conversations/{plain['id']}/facts").json()["in_project"] is False


def test_story_facts_waiting_list(client, loaded):
    """v0.85.1: suggestions stay with the chat until added or dismissed; saved facts can be fixed or removed."""
    from burrow import db
    p = client.post("/api/projects", json={"name": "Waiting world"}).json()
    conv = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    cid = conv["id"]
    st = client.get(f"/api/conversations/{cid}/facts").json()
    assert st["in_project"] and st["pending"] == [] and st["saved"] == [] and st["new_messages"] == 0
    db.add_message(cid, "user", "Tell me about the town")
    db.add_message(cid, "assistant", "- The town is called Vell.")
    assert client.get(f"/api/conversations/{cid}/facts").json()["new_messages"] == 2
    r = client.post(f"/api/conversations/{cid}/facts").json()
    assert r["new_messages"] == 2 and r["pending"] == r["facts"]
    db.set_facts_pending(cid, ["Vell has a river", "The mayor is Oda", "vell has a river"])
    st = client.get(f"/api/conversations/{cid}/facts").json()
    assert st["pending"] == ["Vell has a river", "The mayor is Oda"] and st["new_messages"] == 0
    # closing the window keeps them; adding one and dismissing the other empties the list
    st = client.post(f"/api/conversations/{cid}/facts/save", json={"facts": ["Vell has a big river"], "drop": ["Vell has a river"]}).json()
    assert st["pending"] == ["The mayor is Oda"] and st["saved"] == ["Vell has a big river"]
    st = client.post(f"/api/conversations/{cid}/facts/save", json={"drop": ["The mayor is Oda"]}).json()
    assert st["pending"] == [] and st["saved"] == ["Vell has a big river"]
    # the same fact isn't saved twice
    st = client.post(f"/api/conversations/{cid}/facts/save", json={"facts": ["Vell has a big river", "Oda is old"]}).json()
    assert st["saved"] == ["Vell has a big river", "Oda is old"]
    # fixing and removing saved facts keeps other writing in the note
    note = next(n for n in client.get(f"/api/projects/{p['id']}").json()["notes"] if n["title"] == "Story facts")
    db.update_note(note["id"], {"content": "My own line\n" + note["content"]})
    st = client.put(f"/api/conversations/{cid}/facts/saved", json={"facts": ["Oda is very old"]}).json()
    assert st["saved"] == ["Oda is very old"]
    note = next(n for n in client.get(f"/api/projects/{p['id']}").json()["notes"] if n["title"] == "Story facts")
    assert note["content"] == "My own line\n- Oda is very old"
    plain = client.post("/api/conversations", json={}).json()
    assert client.get(f"/api/conversations/{plain['id']}/facts").json()["in_project"] is False


def test_story_facts_outside_a_project(client, loaded):
    """v0.85.1: a chat that isn't in a project keeps its own Story facts, and the AI reads them."""
    from burrow import db, main
    cid = client.post("/api/conversations", json={}).json()["id"]
    db.set_facts_pending(cid, ["Kai is a pilot", "The ship is red"])
    st = client.post(f"/api/conversations/{cid}/facts/save", json={"facts": ["Kai is a pilot"], "drop": ["The ship is red"]}).json()
    assert st["in_project"] is False and st["pending"] == [] and st["saved"] == ["Kai is a pilot"]
    st = client.post(f"/api/conversations/{cid}/facts/save", json={"facts": ["kai is a pilot", "Kai is 30"]}).json()
    assert st["saved"] == ["Kai is a pilot", "Kai is 30"]
    assert "- Kai is 30" in main.chat_facts_note(db.get_conversation(cid))
    st = client.put(f"/api/conversations/{cid}/facts/saved", json={"facts": ["Kai is 31"]}).json()
    assert st["saved"] == ["Kai is 31"]
    db.add_message(cid, "user", "Go on")
    db.add_message(cid, "assistant", "- Kai lands the ship.")
    r = client.post(f"/api/conversations/{cid}/facts").json()
    assert r["new_messages"] == 2 and r["in_project"] is False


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


def test_selfhelp_note():
    """v0.85.1: questions about Burrow's own buttons get a where-to-click note; story lines don't."""
    from burrow import selfhelp
    n = selfhelp.note_for("How do we see story facts that are recommended for us to add by Burrow?")
    assert "Story facts" in n and "Waiting for you" in n
    assert "Story keeper" in selfhelp.note_for("where is the story keeper?")
    assert selfhelp.note_for("Mira walked into the tavern and ordered a drink.") == ""
    assert selfhelp.note_for("how do I bake bread?") == ""
