import base64

import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_project_from_folder(client, tmp_path):
    from burrow import db
    d = tmp_path / "My Notes"
    d.mkdir()
    (d / "a.md").write_text("The dragon sleeps under the hill.")
    (d / "b.txt").write_text("Bring a lantern.")
    r = client.post("/api/projects/from-folder", json={"path": str(d)}).json()
    p = r["project"]
    try:
        assert p["name"] == "My Notes" and "2 files" in p["instructions"]
        assert db.get_setting(f"folder_link:{p['id']}") == str(d)
    finally:
        client.delete(f"/api/projects/{p['id']}")
    assert client.post("/api/projects/from-folder", json={"path": str(tmp_path / "nope")}).status_code == 400


def test_handoff_text(client):
    from burrow import db
    c = db.create_conversation("Trip", None, "Be brief.")
    db.add_message(c["id"], "user", "Plan a trip to the coast")
    db.add_message(c["id"], "assistant", "<think>hmm</think>Sure: day one, the harbour.")
    t = client.get(f"/api/conversations/{c['id']}/handoff").json()["text"]
    assert "Be brief." in t and "**Me:** Plan a trip" in t and "the harbour" in t and "<think>" not in t
    assert t.strip().endswith("Carry on from here.")
    client.delete(f"/api/conversations/{c['id']}")


def test_addons_roundtrip(client):
    from burrow import db, inbox, prompts
    client.post("/api/skills", json={"name": "Pirate talk", "when": "pirates", "text": "Talk like a pirate."})
    pack = client.get("/api/addons/export").json()
    assert any(s["name"] == "Pirate talk" for s in pack["skills"])
    pack["prompts"] = [{"title": "Haiku", "text": "Write a haiku about {topic}"}]
    pack["my_tools"] = [{"name": "dice", "description": "Rolls dice", "code": "print(4)"}]
    look = client.post("/api/addons/import", json={"pack": pack}).json()
    assert look["inside"]["prompts"] == ["Haiku"] and look["warning"]
    r = client.post("/api/addons/import", json={"pack": pack, "pick": {"prompts": [0], "my_tools": [0]}}).json()
    assert r["added"] == 1 and r["tools_waiting"] == 1
    assert any(p["title"] == "Haiku" for p in prompts.all_prompts())
    item = next(i for i in inbox.items("open") if "dice" in i["title"])
    assert item["ref"]["action"] == "make_tool"
    inbox.close(item["id"])
    assert client.post("/api/addons/import", json={"pack": {"x": 1}}).status_code == 400
    db.set_setting("skills", [s for s in db.get_setting("skills", []) if s.get("name") != "Pirate talk"])
    db.set_setting("prompts", [p for p in prompts.all_prompts() if p["title"] != "Haiku"])


def test_phone_send(client):
    from burrow import db, inbox
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "PNG")
    data = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    assert client.post("/api/phone/send", json={"text": "look at this https://example.com", "image": data}).json()["ok"]
    item = next(i for i in inbox.items("open") if i["title"].startswith("From your phone"))
    assert item["ref"]["image_id"]
    r = client.post(f"/api/inbox/{item['id']}", json={"answer": "Start a chat with it"}).json()
    assert "Started a chat" in r["note"]
    cid = db.get_setting("phone_last_chat")
    assert "example.com" in db.list_messages(cid)[0]["content"]
    client.delete(f"/api/conversations/{cid}")
    im = db.get_image(item["ref"]["image_id"])
    from burrow import config
    (config.GALLERY_DIR / im["file"]).unlink(missing_ok=True)
    db.delete_image(im["id"])
    assert client.post("/api/phone/send", json={}).status_code == 400


def test_github_parse_and_fit():
    from burrow import bridges
    assert bridges._parse_gh("https://github.com/foo/bar.git") == ("foo", "bar")
    assert bridges._fit_guess("Needs at least 16 GB VRAM")["needs_gb"] == 16


def test_continue_in_new_chat(client):
    """v0.75.0: a fresh chat that carries a short summary of the old one (no model loaded: the last messages)."""
    from burrow import db
    c = db.create_conversation("Garden", None, "Be kind.")
    db.add_message(c["id"], "user", "What should I plant in spring?")
    db.add_message(c["id"], "assistant", "Peas and lettuce do well.")
    r = client.post(f"/api/conversations/{c['id']}/continue-new").json()
    new = r["conversation"]
    try:
        assert new["id"] != c["id"] and new["title"].startswith("Garden")
        assert "Be kind." in new["system_prompt"] and "Where we left off" in new["system_prompt"]
        assert "Peas and lettuce" in new["system_prompt"]
    finally:
        client.delete(f"/api/conversations/{c['id']}")
        client.delete(f"/api/conversations/{new['id']}")


def test_continued_chats_show_as_one(client):
    """A continued chat shows its earlier parts (oldest first); the old part points to the newest one; the AI's
    own history (the new chat's messages) stays empty, so it works from the summary only."""
    from burrow import db
    a = db.create_conversation("Quest", None, "")
    db.add_message(a["id"], "user", "Start the quest.")
    db.add_message(a["id"], "assistant", "You stand at the gate.")
    b = client.post(f"/api/conversations/{a['id']}/continue-new").json()["conversation"]
    db.add_message(b["id"], "user", "Open the gate.")
    c = client.post(f"/api/conversations/{b['id']}/continue-new").json()["conversation"]
    try:
        assert c["settings"]["continued_from"] == b["id"] and db.list_messages(c["id"]) == []
        r = client.get(f"/api/conversations/{c['id']}/parts").json()
        assert [p["id"] for p in r["earlier"]] == [a["id"], b["id"]] and r["newest"] is None
        assert r["earlier"][0]["messages"][1]["content"] == "You stand at the gate."
        assert client.get(f"/api/conversations/{a['id']}/parts").json()["newest"] == c["id"]
        client.delete(f"/api/conversations/{c['id']}")  # the newest part in the Trash: the one before is newest again
        assert client.get(f"/api/conversations/{a['id']}/parts").json()["newest"] == b["id"]
        assert client.get("/api/conversations/nope/parts").status_code == 404
    finally:
        for x in (a, b, c):
            client.delete(f"/api/conversations/{x['id']}")


def test_retry_notes():
    from burrow.main import RETRY_NOTES, ChatIn
    assert ChatIn(regenerate=True, retry="shorter").retry == "shorter"
    assert set(RETRY_NOTES) == {"shorter", "longer", "detail", "simpler"}


def test_restore_artifact_version(client):
    from burrow import db
    c = db.create_conversation("Page", None, "")
    try:
        r = client.post(f"/api/conversations/{c['id']}/artifact-restore",
                        json={"id": "todo", "type": "html", "title": "To-do", "content": "<p>old</p>", "n": 1})
        last = r.json()["messages"][-1]
        assert last["role"] == "assistant" and '<artifact id="todo" type="html" title="To-do">' in last["content"]
        assert "<p>old</p>" in last["content"]
        bad = client.post(f"/api/conversations/{c['id']}/artifact-restore",
                          json={"id": "x", "type": "html", "title": "x", "content": "a</artifact>b"})
        assert bad.status_code == 400
        assert client.post(f"/api/conversations/{c['id']}/artifact-restore",
                           json={"id": "bad id", "type": "html", "content": "x"}).status_code == 422
    finally:
        client.delete(f"/api/conversations/{c['id']}")
