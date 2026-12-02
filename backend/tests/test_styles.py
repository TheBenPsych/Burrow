"""v0.22.0: reply styles, profile, incognito chats."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_styles_builtin_custom_and_default(client):
    r = client.get("/api/styles").json()
    assert r["default"] == "normal" and {s["id"] for s in r["styles"]} >= {"normal", "concise", "explanatory", "formal"}
    assert client.post("/api/styles", json={"name": "Pirate", "text": ""}).status_code == 400
    made = client.post("/api/styles", json={"name": "Pirate", "text": "Talk like a pirate."}).json()["made"]
    assert client.put("/api/styles", json={"default": made}).json()["default"] == made
    from burrow import context, db
    conv = db.create_conversation("x", None, "")
    assert "Talk like a pirate." in context.compose_system(db.get_conversation(conv["id"]), None)
    db.update_conversation(conv["id"], {"settings": {"style": "concise"}})
    sys_text = context.compose_system(db.get_conversation(conv["id"]), None)
    assert "REPLY STYLE (Concise)" in sys_text and "pirate" not in sys_text
    assert client.delete(f"/api/styles/{made}").json()["default"] == "normal"


def test_profile_goes_into_every_chat(client):
    assert client.put("/api/profile", json={"work": "I build Minecraft mods", "prefs": "Use short paragraphs."}).json()["work"]
    from burrow import context, db
    conv = db.create_conversation("y", None, "")
    t = context.compose_system(db.get_conversation(conv["id"]), None)
    assert "Minecraft mods" in t and "short paragraphs" in t
    client.put("/api/profile", json={"work": "", "prefs": ""})


def test_incognito_hidden_and_cleared(client):
    from burrow import db, styles, you
    c = client.post("/api/conversations", json={"incognito": True}).json()
    db.add_message(c["id"], "user", "secret zebra words")
    db.add_message(c["id"], "assistant", '<artifact id="a" type="html" title="Hidden">\n<html></html>\n</artifact>')
    assert c["settings"]["incognito"] is True
    assert all(x["id"] != c["id"] for x in client.get("/api/conversations").json())
    assert not client.get("/api/search", params={"q": "zebra"}).json() or all(
        h["conversation_id"] != c["id"] for h in client.get("/api/search", params={"q": "zebra"}).json())
    assert all(a["conversation_id"] != c["id"] for a in client.get("/api/artifacts").json())
    assert you.memory_on(db.get_conversation(c["id"])) is False
    assert client.get(f"/api/conversations/{c['id']}").status_code == 200  # the open chat itself still works
    assert styles.clear_incognito() >= 1 and db.get_conversation(c["id"]) is None
