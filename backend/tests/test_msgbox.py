import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_mentions_find_and_note(client):
    from burrow import db, msgbox
    ch = db.create_character({"name": "Mira Vale", "description": "A ship's navigator who hums."})
    try:
        got = client.get("/api/mentions", params={"q": "mira"}).json()
        assert any(t["id"] == ch["id"] and t["kind"] == "character" for t in got)
        block, names = msgbox.note("What would @Mira Vale say about this?")
        assert names == ["Mira Vale"] and "navigator" in block
        assert msgbox.note("no mention here") == ("", [])
    finally:
        db.delete_character(ch["id"])


def test_save_note_to_memory_and_project(client):
    from burrow import db, you
    cid = client.post("/api/conversations", json={"title": "t"}).json()["id"]
    r = client.post(f"/api/conversations/{cid}/save-note", json={"text": "Likes tea in the morning"}).json()
    assert r["saved"] == "memory"
    assert any(m["text"] == "Likes tea in the morning" for m in you.memories())
    db.set_setting("memories", [m for m in you.memories() if m["text"] != "Likes tea in the morning"])
    client.delete(f"/api/conversations/{cid}")


def test_explain_without_model_uses_help(client):
    r = client.post("/api/settings/explain", json={"label": "Keep models ready", "hint": "Keeps a copy in RAM.", "value": "On"}).json()
    assert r["by"] == "help" and "RAM" in r["text"] and "On" in r["text"]
