"""v0.77.0 settings and projects: projects remember style and modes, usage counts, thumbs-down notes, busy list."""
import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_project_remembers_style_and_modes(client):
    p = client.post("/api/projects", json={"name": "Remembers"}).json()
    try:
        c = client.post("/api/conversations", json={"project_id": p["id"]}).json()
        client.patch(f"/api/conversations/{c['id']}", json={"settings": {"think": True, "web": False, "style": "concise"}})
        got = client.get(f"/api/projects/{p['id']}").json()["defaults"]
        assert got["think"] == "on" and got["web"] == "off" and got["style"] == "concise"
        client.patch(f"/api/projects/{p['id']}", json={"defaults": {"model_id": "m1", "nope": "x"}})
        got = client.get(f"/api/projects/{p['id']}").json()["defaults"]
        assert got["model_id"] == "m1" and "nope" not in got and got["style"] == "concise"
        c2 = client.post("/api/conversations", json={"project_id": p["id"]}).json()
        assert c2["settings"]["think"] is True and c2["settings"]["web"] is False and c2["settings"]["style"] == "concise"
        listed = {x["id"]: x for x in client.get("/api/conversations").json()}
        assert listed[c2["id"]]["busy"] is False and listed[c2["id"]]["has_pictures"] is False
    finally:
        client.delete(f"/api/projects/{p['id']}")


def test_usage_counts(client):
    from burrow import db
    c = db.create_conversation("Count me", None, "")
    try:
        db.add_message(c["id"], "user", "hello there")
        db.add_message(c["id"], "assistant", "one two three")
        u = client.get("/api/usage", params={"offset_min": 0}).json()
        assert u["today"]["sent"] >= 1 and u["today"]["replies"] >= 1 and u["today"]["words"] >= 3
        assert u["week"]["chats"] >= u["today"]["chats"] >= 1
    finally:
        client.delete(f"/api/conversations/{c['id']}")


def test_feedback_and_lessons():
    from burrow.main import ChatIn, feedback_note, lessons_note
    assert ChatIn(regenerate=True, feedback="Too long").feedback == "Too long"
    assert "Too long" in feedback_note("Too   long") and "fix exactly that" in feedback_note("x")
    assert lessons_note({"settings": {}}) == ""
    assert "No lists" in lessons_note({"settings": {"lessons": ["No lists", " "]}})
