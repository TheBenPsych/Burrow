import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Story2-GGUF" / "story2-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        mid = next(m["id"] for m in c.get("/api/models").json() if "Story2" in m["repo"])
        assert c.post(f"/api/models/{mid}/load", json={"ctx": 4096}).status_code == 200
        yield c
        c.post("/api/models/unload")


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def test_lore_entries_only_when_keyword_comes_up(client):
    from burrow import context, db
    p = client.post("/api/projects", json={"name": "Lore world"}).json()
    client.post(f"/api/projects/{p['id']}/notes", json={"title": "Always", "content": "Magic is rare."})
    n = client.post(f"/api/projects/{p['id']}/notes", json={"title": "Glade", "content": "The glade is warded.",
                                                          "keys": "glade, Silver Wood ,glade"}).json()
    assert n["keys"] == "glade, Silver Wood"
    proj = db.get_project(p["id"])
    conv = {"system_prompt": "", "settings": {}}
    quiet = context.compose_system(conv, proj, "", [{"role": "user", "content": "Hello there"}])
    assert "Magic is rare." in quiet and "warded" not in quiet
    hit = context.compose_system(conv, proj, "", [{"role": "user", "content": "We walk into the silver wood."}])
    assert "warded" in hit
    assert "warded" not in context.compose_system(conv, proj, "", [{"role": "user", "content": "gladesman"}])
    assert client.patch(f"/api/projects/{p['id']}/notes/{n['id']}", json={"keys": ""}).json()["keys"] == ""


def test_group_scene_picks_speakers_and_labels(client):
    from burrow import context, db
    a = client.post("/api/characters", json={"name": "Mira", "system_prompt": "You are Mira."}).json()
    b = client.post("/api/characters", json={"name": "Rex", "system_prompt": "You are Rex."}).json()
    conv = client.post("/api/conversations", json={"character_id": a["id"]}).json()
    g = client.put(f"/api/conversations/{conv['id']}/group", json={"character_ids": [a["id"], b["id"], "nope"]}).json()
    assert g["settings"]["group"] == [a["id"], b["id"]]
    ev = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Hi all"}))
    assert next(e for e in ev if e["type"] == "speaker")["name"] == "Mira"
    assert next(e for e in ev if e["type"] == "done")["message"]["speaker"] == a["id"]
    ev = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "And you?"}))
    assert next(e for e in ev if e["type"] == "speaker")["name"] == "Rex"  # takes turns
    ev = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Rex, again please"}))
    assert next(e for e in ev if e["type"] == "speaker")["name"] == "Rex"  # named in the message
    ev = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "", "speaker": a["id"], "regenerate": True}))
    assert next(e for e in ev if e["type"] == "speaker")["name"] == "Mira"
    ev = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"nudge": True}))
    assert next(e for e in ev if e["type"] == "done")["message"]["speaker"] == b["id"]  # Rex's turn, no user message
    lone = client.post("/api/conversations", json={}).json()
    assert client.post(f"/api/conversations/{lone['id']}/chat", json={"nudge": True}).status_code == 400
    from burrow.main import build_prompt
    two = build_prompt({"system_prompt": "s"}, [{"role": "assistant", "content": "a"}, {"role": "assistant", "content": "b"}], 4096, 512)
    assert two[1:] == [{"role": "assistant", "content": "a\n\nb"}]
    c = db.get_conversation(conv["id"])
    sys = context.compose_system(c, None, "", [], db.get_character(b["id"]))
    assert sys.startswith("You are Rex.") and "Also present:\n- Mira" in sys and "ONLY Rex's" in sys
    labelled = context.label_turns(c, db.list_messages(conv["id"]))
    assert any(m["content"].startswith("Mira: ") for m in labelled)
    assert context.strip_name("**Rex:** Hello", "Rex") == "Hello"
    # fewer than two characters turns it back into a normal chat
    assert "group" not in client.put(f"/api/conversations/{conv['id']}/group", json={"character_ids": [a["id"]]}).json()["settings"]


def test_next_chapter_writes_recap_and_opens_new_chat(client):
    p = client.post("/api/projects", json={"name": "Saga"}).json()
    c1 = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    sse(client.post(f"/api/conversations/{c1['id']}/chat", json={"content": "The hero sets out."}))
    out = client.post(f"/api/conversations/{c1['id']}/next-chapter", json={}).json()
    assert out["number"] == 2 and out["conversation"]["title"] == "Chapter 2"
    assert out["recap"]["title"].startswith("Chapter 1 recap") and out["recap"]["content"]
    chs = client.get(f"/api/projects/{p['id']}/chapters").json()
    assert [c["number"] for c in chs] == [1, 2] and chs[1]["id"] == out["conversation"]["id"]
    lone = client.post("/api/conversations", json={}).json()
    assert client.post(f"/api/conversations/{lone['id']}/next-chapter", json={}).status_code == 400
