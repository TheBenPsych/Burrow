"""v0.97.0 (batch 17, 16) one question across all your things."""
import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_one_question_finds_things_everywhere(client):
    from burrow import askall, db, everyday
    everyday.add_event("Dentist appointment checkup", "2026-12-22T09:30")
    everyday.add_spend("2026-12-02", "Garage Motors", 120.0, "Transport", note="new tyres for the van")
    p = db.create_project({"name": "Garden"})
    db.add_note(p["id"], "Seeds", "Plant the tomato seeds in March under the window.")
    hidden = db.create_conversation("secret", None, "")
    s = dict(hidden.get("settings") or {}); s["incognito"] = True
    db.update_conversation(hidden["id"], {"settings": s})
    hits = askall.search("when is the dentist appointment")
    assert hits and hits[0]["where"] == "Calendar" and "Dentist" in hits[0]["title"]
    assert any(h["where"] == "Spending" and "Garage" in h["title"] for h in askall.search("what did I pay for tyres"))
    note = askall.search("tomato seeds")
    assert note[0]["where"] == "Project note" and note[0]["open"]["href"].startswith("#/project/")
    out = asyncio.run(askall._a_ask({"question": "tomato seeds"}, {}))
    assert "FOUND ACROSS THE USER'S THINGS" in out and "[Project note: Seeds" in out
    assert "Nothing about that" in asyncio.run(askall._a_ask({"question": "zebra xylophone quantum"}, {}))
    r = client.get("/api/ask-all", params={"q": "dentist"}).json()
    assert r and r[0]["open"]["href"] == "#/helpers"
    from burrow import agent
    assert agent.wants("when did I last pay the garage?") and "search_my_things" in agent.ACTIONS
