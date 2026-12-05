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
