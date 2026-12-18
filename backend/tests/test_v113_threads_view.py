"""v1.1.3 (Ben's Minecraft mod test): plans that are documents, threads that speak in their own chat, go-aheads."""

DOC_REPLY = """Researching Minecraft Java Edition 26.1.2 world generation
Now let me research the current state of mods
Here is the comprehensive design document:
# **DEEPHOLLOW** — A Subterranean Expansion
*Version Target:** 26.1.2 (Minecraft Java)
*Document Status:** Blueprint
## Table of Contents
[Mod Identity](#1-mod-identity)
[World Generation Architecture](#2-world-gen)
[Cave & Terrain Features](#3-caves)
[Structures](#4-structures)
[The Dwellers (Custom Mob)](#5-dwellers)
## 1. Mod Identity
### 1.1 Name & Branding
| Field | Value |
| Name | Deephollow |
| Mod ID | deephollow |
| Loader | Fabric |
| Version | 26.1.2 |
| Package | com.example |
| Author | you |
"""


def test_a_document_is_not_a_plan():
    from burrow import goals
    assert goals.clean_plan(DOC_REPLY) == []


def test_a_real_plan_is_kept_and_capped():
    from burrow import goals
    plan = "Set up the mod project\n- Add the deep layer\n2. Make the crystal caves\nWrite the Dweller mob\nTest it"
    assert goals.clean_plan(plan) == ["Set up the mod project", "Add the deep layer", "Make the crystal caves",
                                      "Write the Dweller mob", "Test it"]
    assert len(goals.clean_plan("\n".join(f"Step thing {i}" for i in range(15)))) == goals.MAX_PLAN


def test_plan_from_the_ask_itself():
    from burrow import goals
    ask = ("Create a design document.\n\n1. **Mod Identity**: name, mod ID\n2. **World Generation**: the layer\n"
           "3. **Structures** - ruins\n")
    steps = goals.plan_from_goal(ask)
    assert steps[:3] == ["Write: Mod Identity", "Write: World Generation", "Write: Structures"]
    assert goals.plan_from_goal("just do it")  # never empty


import asyncio  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def project(client):
    p = client.post("/api/projects", json={"name": "v1.1.3 thread test"}).json()
    yield p
    client.delete(f"/api/projects/{p['id']}")


def test_waiting_plan_speaks_in_its_chat_and_a_card_pick_starts_it(client, project, monkeypatch):
    from burrow import chatfirst, db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    cid = client.post(f"/api/projects/{pid}/coordinator").json()["id"]
    t = threads.start(pid, "Mod design doc", "Write a design doc for a cave mod", plan_first=False)
    # a waiting plan, as plan_first leaves it
    goals._save(t["goal_id"], state="draft", plan=[{"text": "Write the layer", "done": False},
                                                    {"text": "Write the mobs", "done": False}])
    goals.say_plan(goals.get(t["goal_id"]), waiting=True)
    last = db.list_messages(t["conversation_id"])[-1]
    assert last["role"] == "assistant" and "1. Write the layer" in last["content"] and "Start" in last["content"]
    assert "waits for the user" in threads.coordinator_note(pid)
    # a short reply that isn't a go-ahead leaves it waiting; a tap on the coordinator's card starts it
    assert threads.missed("thanks", pid) == ""
    chatfirst._card(cid, "What's the scope?", [{"label": "Design document first", "do": {"type": "send", "value": "x"}},
                                                {"label": "Full mod", "do": {"type": "send", "value": "y"}}], 0)
    assert threads.missed("Design document first", pid) == "start"
    assert threads.missed("no, wait", pid) == ""
    assert "plan started" in threads.fallback("start", pid, "Design document first")
    assert goals.get(t["goal_id"])["state"] == "queued"
    goals.say_plan(goals.get(t["goal_id"]))
    assert "Starting now" in db.list_messages(t["conversation_id"])[-1]["content"]


def test_message_thread_on_a_waiting_plan_is_honest(client, project, monkeypatch):
    from burrow import goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    cid = client.post(f"/api/projects/{pid}/coordinator").json()["id"]
    t = threads.start(pid, "Guide", "Write a guide", plan_first=False)
    goals._save(t["goal_id"], state="draft", plan=[{"text": "Write it", "done": False}, {"text": "Check it", "done": False}])
    ctx = {"conv": {"project_id": pid}, "cid": cid}
    out = asyncio.run(threads._a_message({"thread": "Guide", "message": "Add a glossary"}, ctx))
    assert "still waits" in out and goals.get(t["goal_id"])["state"] in ("planning", "draft")
    assert "Add a glossary" in goals.get(t["goal_id"])["goal"]
    goals._save(t["goal_id"], state="draft")
    out = asyncio.run(threads._a_message({"thread": "Guide", "message": "Go", "start": True}, ctx))
    assert "plan started" in out and goals.get(t["goal_id"])["state"] == "queued"


def test_a_question_shows_in_the_thread_and_an_answer_there_closes_it(client, project, monkeypatch):
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    client.post(f"/api/projects/{pid}/coordinator")
    t = threads.start(pid, "Cast", "Make a cast", plan_first=False)
    g = goals.get(t["goal_id"])
    asyncio.run(goals._tool(g, "ask_user", {"question": "Fantasy or sci-fi?", "options": ["Fantasy", "Sci-fi"]}, {}))
    assert "Fantasy or sci-fi?" in db.list_messages(t["conversation_id"])[-1]["content"]
    assert threads.waiting_on_you(pid)
    threads.change(t["id"], "Fantasy")
    assert not threads.waiting_on_you(pid)
