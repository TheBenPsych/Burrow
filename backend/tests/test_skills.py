"""v0.24.0: skills are picked by the message's words and go into the AI's instructions."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_starters_and_picking(client):
    from burrow import skills
    names = [s["name"] for s in client.get("/api/skills").json()]
    assert "Minecraft mod helper" in names
    assert [s["name"] for s in skills.pick("How do I add a new block to my Fabric Minecraft mod?")][0] == "Minecraft mod helper"
    assert skills.pick("hello, how are you today?") == []
    assert [s["name"] for s in skills.pick("/story-outline a heist")] == ["Story outline"]
    assert skills.pick("Minecraft mod block help", {"settings": {"skills": False}}) == []


def test_add_toggle_import_export(client):
    from burrow import skills
    made = client.post("/api/skills", json={"name": "Recipe card", "when": "recipe cooking ingredients dinner",
                                            "text": "List ingredients first."}).json()
    sid = next(s["id"] for s in made if s["name"] == "Recipe card")
    assert skills.pick("a dinner recipe with these ingredients")[0]["name"] == "Recipe card"
    client.patch(f"/api/skills/{sid}", json={"enabled": False})
    assert all(s["name"] != "Recipe card" for s in skills.pick("a dinner recipe with these ingredients"))
    md = client.get(f"/api/skills/{sid}/md").json()
    assert md["name"] == "recipe-card.md" and "description:" in md["md"] and "List ingredients first." in md["md"]
    client.delete(f"/api/skills/{sid}")
    back = client.post("/api/skills/import", json={"md": md["md"]}).json()
    assert any(s["name"] == "Recipe card" and s["text"] == "List ingredients first." for s in back)
    assert client.post("/api/skills/import", json={"md": "---\nname: x\n---\n"}).status_code == 400
