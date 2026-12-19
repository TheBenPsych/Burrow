"""Ben's Pocket Tavern project test (v1.2.1): a thread title that read "And build a small browser game", one of three
questions asked, steps ticked off one shared part, an ASCII mockup, no pixel art and a game that broke when played."""
import asyncio

import pytest

BROKEN_GAME = ("<!doctype html><html><head><meta name=viewport content='width=device-width'></head><body>"
               "<button onclick='go()'>Start Game</button><div id=seats></div><script>"
               "function go(){setInterval(()=>{document.getElementById('cust3').style.background='red'},200)}"
               "</script></body></html>")


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def project(client):
    p = client.post("/api/projects", json={"name": "Tavern check"}).json()
    yield p
    client.delete(f"/api/projects/{p['id']}")


def test_titles_drop_every_leading_verb():
    from burrow import threads
    t = threads.title_from("Plan and build a small browser game where you run a fantasy tavern: serve customers")
    assert t == "Small browser game where you run"
    assert threads.title_from("Design, then make a poster for the fair") == "Poster for the fair"
    assert threads.clean_title("and build the shop") == "Build the shop"


def test_questions_first_are_asked_before_any_thread(client, project, monkeypatch):
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    cid = client.post(f"/api/projects/{pid}/coordinator").json()["id"]
    ask = "Plan and build a small tavern game. Ask me 3 questions first, then show a mockup."
    assert threads.missed(ask, pid) == "ask" and threads.fallback("ask", pid, ask) == ""
    assert "start_thread" not in threads.coordinator_tools(ask) and "split_into_threads" not in threads.coordinator_tools(ask)
    db.add_message(cid, "user", ask)
    db.add_message(cid, "assistant", "Three questions are on the card.")
    db.add_message(cid, "user", "Cozy pixel art; time-based; 6 upgrades")
    assert threads.missed("Cozy pixel art; time-based; 6 upgrades", pid) == "work"
    assert "Started" in threads.fallback("work", pid, "Cozy pixel art; time-based; 6 upgrades")
    t = threads.list_threads(pid)[0]
    assert "Ask me 3 questions" in t["ask"] and "Cozy pixel art" in t["ask"] and not t["title"].lower().startswith("and")
    assert threads.missed("Cozy pixel art; time-based; 6 upgrades", pid) != "work"  # a thread started since


def test_thread_plan_has_no_coordinator_steps_and_ticks_need_work(client, project, monkeypatch):
    from burrow import goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    client.post(f"/api/projects/{pid}/coordinator")
    t = threads.start(pid, "Tavern", "Build a tavern game", plan_first=False)
    g = goals.get(t["goal_id"])
    steps = ["Ask 3 clarifying questions about style", "Split the build into parallel threads", "Build the core loop",
             "Build the shop", "Draw the pixel art", "Assemble all threads into one page"]
    asyncio.run(goals._tool(g, "update_plan", {"steps": [{"text": s} for s in steps]}, {}))
    assert [s["text"] for s in g["plan"]] == ["Build the core loop", "Build the shop", "Draw the pixel art"]
    asyncio.run(goals._tool(g, "write_part", {"title": "Core loop", "text": "The loop: customers arrive."}, {}))
    out = asyncio.run(goals._tool(g, "update_plan", {"steps": [{"text": s["text"], "done": True} for s in g["plan"]]}, {}))
    assert "not ticked" in out and sum(s["done"] for s in g["plan"]) == 2  # the part's own tick + at most one more


def test_ascii_mockup_and_broken_game_are_sent_back(client, project, monkeypatch):
    from burrow import goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    client.post(f"/api/projects/{pid}/coordinator")
    t = threads.start(pid, "Tavern", "Build a tavern game with pixel art. Show a design mockup first.", plan_first=False)
    g = goals.get(t["goal_id"])
    box = "\n".join(["+------------------------------+", "| [HUD: Coins: 150 | Rep: 50]   |", "+------------------------------+",
                     "| [Shop Panel] [Upgrade 1]     |", "+------------------------------+"])
    out = asyncio.run(goals._tool(g, "write_part", {"title": "Design mockup", "text": box}, {}))
    assert "ASCII" in out
    out = asyncio.run(goals._tool(g, "write_part", {"title": "Game", "text": f'<artifact type="html" title="Tavern">{BROKEN_GAME}</artifact>'}, {}))
    from burrow import pagecheck
    if not asyncio.run(pagecheck.check("<p>x</p>")).get("ran"):
        pytest.skip("no browser here")
    assert "Cannot read properties of null" in out and "after pressing Start Game" in out
    g = goals.get(g["id"])
    fin = asyncio.run(goals._tool(g, "finish", {"summary": "Done."}, {}))
    assert fin.startswith("Not finished yet") and "still has problems" in fin and "No pixel art" in fin


def test_finish_ticks_only_covered_steps_and_counts_shared_proof(client, project, monkeypatch):
    from burrow import db, goals, projectcheck, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    client.post(f"/api/projects/{pid}/coordinator")
    t = threads.start(pid, "Guide", "Write a hamster guide", plan_first=False)
    g = goals.get(t["goal_id"])
    m = db.add_message(t["conversation_id"], "assistant", "## Hamster food\nHamsters eat seeds, fresh vegetables and pellets.")
    g["parts"] = [m["id"]]
    g["plan"] = [{"text": "Write about hamster food and vegetables", "done": False}, {"text": "Write about cage cleaning", "done": False}]
    goals._save(g["id"], parts=g["parts"], plan=g["plan"])
    asyncio.run(goals._finish(g, "Done."))
    plan = goals.get(g["id"])["plan"]
    assert plan[0]["done"] and not plan[1]["done"]
    assert projectcheck._shared_proof({"plan": [{"text": "a", "done": True}, {"text": "b", "done": True}, {"text": "c", "done": True}],
                                       "extra": {"proof": {"a": "wrote part 2", "b": "wrote part 2"}}}) == 2
