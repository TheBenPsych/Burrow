import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def project(client):
    from burrow import db
    p = client.post("/api/projects", json={"name": "Thread test"}).json()
    yield p
    for c in db.list_conversations(p["id"]):
        db.delete_conversation(c["id"]) if hasattr(db, "delete_conversation") else None
    client.delete(f"/api/projects/{p['id']}")


def test_coordinator_made_once_and_not_a_story(client, project):
    from burrow import db, modes
    a = client.post(f"/api/projects/{project['id']}/coordinator").json()
    b = client.post(f"/api/projects/{project['id']}/coordinator").json()
    assert a["id"] == b["id"]
    assert not modes.is_story_chat(db.get_conversation(a["id"]))


def test_thread_start_pause_change_stop(client, project, monkeypatch):
    from burrow import goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    cid = client.post(f"/api/projects/{pid}/coordinator").json()["id"]
    t = client.post(f"/api/projects/{pid}/threads", json={"ask": "Write three short poems", "title": "Poems", "plan_first": False}).json()
    assert t["title"] == "Poems" and t["state"] in ("queued", "running")
    from burrow import db
    assert any("Started a thread" in m["content"] for m in db.list_messages(cid))
    r = client.get(f"/api/projects/{pid}/threads").json()
    assert r["coordinator_id"] == cid and [x["id"] for x in r["threads"]] == [t["id"]]
    assert client.post(f"/api/threads/{t['id']}/act", json={"action": "pause"}).json()["state"] == "paused"
    assert client.post(f"/api/threads/{t['id']}/act", json={"action": "resume"}).json()["state"] == "queued"
    client.post(f"/api/threads/{t['id']}/act", json={"action": "change", "text": "Make them rhyme"})
    assert goals._told(t["goal_id"]) == ["New instruction from the user: Make them rhyme"]
    assert client.post(f"/api/threads/{t['id']}/act", json={"action": "stop"}).json()["state"] == "stopped"
    # the coordinator's thread tools find it by name
    assert threads.find(pid, "poem")["id"] == t["id"]
    assert "Poems" in threads.coordinator_note(pid)


def test_waiting_on_you_and_result_card(client, project, monkeypatch):
    from burrow import db, goals, inbox, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    cid = client.post(f"/api/projects/{pid}/coordinator").json()["id"]
    t = threads.start(pid, "Cast", "Make a cast of four", plan_first=False)
    item = inbox.add("question", "Fantasy or sci-fi?", "", ["Fantasy", "Sci-fi"], ref={"handler": "goal_answer", "goal": t["goal_id"]})
    w = client.get(f"/api/projects/{pid}/threads").json()
    assert w["waiting"][0]["id"] == item["id"] and w["threads"][0]["state_label"] == "Waiting on you"
    inbox.close(item["id"])
    threads.on_goal_done(goals.get(t["goal_id"]), "Four characters made.")
    assert any("Four characters made." in m["content"] for m in db.list_messages(cid))


def test_coordinator_tools_only_in_coordinator(client):
    from burrow import agent
    names = lambda s: {x["function"]["name"] for x in s}  # noqa: E731
    assert "start_thread" not in names(agent.specs())
    assert "start_thread" in names(agent.specs(coordinator=True))


def test_handoff_waits_then_starts_with_result(client, project, monkeypatch):
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    a = threads.start(pid, "Outline", "Write an outline", plan_first=False)
    b = threads.start(pid, "Chapter 1", "Write chapter 1 from the outline", after=a["id"], plan_first=False)
    assert b["state"] == "after" and not b["goal_id"]
    part = db.add_message(a["conversation_id"], "assistant", "## Outline\n\nThe ship leaves at dawn.")
    goals._save(a["goal_id"], state="done", summary="Outline written.", parts=[part["id"]])
    threads.on_goal_done(goals.get(a["goal_id"]), "Outline written.")
    b2 = threads.get(b["id"])
    assert b2["goal_id"] and "ship leaves at dawn" in goals.get(b2["goal_id"])["goal"]
    lib = client.get(f"/api/projects/{pid}/library").json()
    assert any(i["kind"] == "writing" and i["thread"] == "Outline" for i in lib["items"])


def test_aside_comes_back_and_two_ways(client, project, monkeypatch):
    import time
    from burrow import goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    t = threads.start(pid, "Side", "Something", plan_first=False)
    assert client.post(f"/api/threads/{t['id']}/act", json={"action": "aside", "days": 1}).json()["state"] == "aside"
    threads._set(t["id"], aside_until=time.time() - 1)
    assert threads.get(t["id"])["state"] == "aside"  # only list_threads wakes it
    assert next(x for x in threads.list_threads(pid) if x["id"] == t["id"])["state"] == "paused"
    r = client.post(f"/api/projects/{pid}/threads/two-ways", json={"title": "Logo", "ask": "Draw a logo", "way_a": "round", "way_b": "square"}).json()
    a, b = r["threads"]
    assert a["pair"] and a["pair"] == b["pair"] and a["way"] == "round"
    client.post(f"/api/threads/{a['id']}/act", json={"action": "keep"})
    assert threads.get(b["id"])["state"] == "aside" and not threads.get(a["id"])["pair"]


def test_cpu_coordinator_lines_start_threads(client, project, monkeypatch):
    from burrow import goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    out = threads.apply_cpu_reply(pid, "Sure, on it.\nSTART THREAD: Map | Draw a map of the town")
    assert "START THREAD" not in out and "**Map**" in out
    assert threads.find(pid, "map")
    assert "START THREAD:" in threads.cpu_rules(pid)


def test_goal_tools_save_to_project(client, project, monkeypatch):
    import asyncio
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid = project["id"]
    t = threads.start(pid, "Lore", "Make lore", plan_first=False)
    out = asyncio.new_event_loop().run_until_complete(
        threads.goal_tool("save_to_project", {"title": "Capital", "fact": "The capital is Vell."}, goals.get(t["goal_id"])))
    assert "Saved" in out
    assert any(n["content"] == "The capital is Vell." for n in db.get_project(pid)["notes"])
    assert "The capital is Vell." in threads.project_context(pid)
    assert {"save_to_project", "ask_thread", "ask_project"} <= {x["function"]["name"] for x in goals._specs(True)}
