"""v0.46.0 The AI does the work: Burrow's own tools in chat, ask levels, the Inbox, big goals, learning."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Worker-GGUF" / "worker-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        m = next(m for m in c.get("/api/models").json() if m["repo"] == "someone/Worker-GGUF")
        assert c.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
        yield c
        c.post("/api/models/unload")
    import shutil
    from burrow import db
    db.set_setting("memories", [])  # leave the next test files as they were
    db.set_setting("corrections", [])
    shutil.rmtree(config.LLM_DIR / "someone__Worker-GGUF", ignore_errors=True)
    db.delete_model(m["id"])


def test_wants_is_a_cheap_guess():
    from burrow import agent
    assert agent.wants("Can you make a character for my story?")
    assert agent.wants("remember that I live in Leeds")
    assert not agent.wants("What is the capital of France?")


def test_chat_makes_a_character_with_undo(client):
    from burrow import db
    client.put("/api/assistant", json={"ask_level": "big"})
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Please make a character, a sea captain"})
    assert "Making a character" in r.text
    gull = [c for c in db.list_characters() if c["name"] == "Captain Gull"]
    assert gull
    act = next(x for x in client.get("/api/auto/log").json()["items"] if "Captain Gull" in x["text"])
    client.post(f"/api/auto/log/{act['id']}/undo")
    assert not [c for c in db.list_characters() if c["name"] == "Captain Gull"]


def test_big_actions_wait_in_the_inbox(client):
    from burrow import agent
    client.put("/api/assistant", json={"ask_level": "big"})
    conv = client.post("/api/conversations", json={}).json()
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Make a tool that rolls dice"})
    assert not agent.my_tools()  # making a tool is a big step: it waits for your OK
    box = client.get("/api/inbox").json()
    item = next(i for i in box["items"] if i["kind"] == "approval" and i["state"] == "open")
    assert box["open"] >= 1
    done = client.post(f"/api/inbox/{item['id']}", json={"answer": "Yes, do it"}).json()
    assert done["state"] == "answered" and [t["name"] for t in agent.my_tools()] == ["dice"]
    assert client.post(f"/api/inbox/{item['id']}", json={"answer": "Yes"}).status_code == 409
    client.delete("/api/assistant/tools/dice")
    assert not agent.my_tools()


def test_ask_level_never_and_off(client):
    from burrow import agent
    client.put("/api/assistant", json={"ask_level": "never"})
    assert not agent.needs_ok("make_tool")
    client.put("/api/assistant", json={"ask_level": "always"})
    assert agent.needs_ok("make_character") and not agent.needs_ok("search_web")
    client.put("/api/assistant", json={"ask_level": "big", "on": False})
    assert not agent.on()
    client.put("/api/assistant", json={"on": True})


def test_big_goal_runs_to_the_end(client):
    from burrow import db, goals, inbox
    g = client.post("/api/goals", json={"goal": "Write a short lighthouse story"}).json()
    for _ in range(100):
        g = client.get(f"/api/goals/{g['id']}").json()
        if g["state"] in ("done", "error"):
            break
        asyncio.run(asyncio.sleep(0.1))
    assert g["state"] == "done", g
    assert len(g["plan"]) == 3 and len(g["parts"]) == 1
    texts = [m["content"] for m in db.list_messages(g["conversation_id"])]
    assert any("lighthouse keeper" in t for t in texts) and any(t.startswith("**Goal done.**") for t in texts)
    q = next(i for i in inbox.items("open") if i["title"] == "Happy or sad ending?")
    assert q["options"] == ["Happy", "Sad"]
    assert "already finished" in client.post(f"/api/inbox/{q['id']}", json={"answer": "Happy"}).json()["note"]
    assert any("lighthouse" in m["text"] for m in client.get("/api/you").json()["memories"])
    assert goals.get(g["id"])["log"]
    assert client.delete(f"/api/goals/{g['id']}").json()["ok"]


def test_away_goal_waits_until_you_are_away(client, monkeypatch):
    from burrow import autopilot, goals
    monkeypatch.setattr(autopilot, "away", lambda: False)
    g = goals.create("Make five fantasy characters", when_away=True)
    assert g["when_away"] and not goals._may_run(g)
    assert client.post(f"/api/goals/{g['id']}/stop").json()["state"] == "stopped"
    assert client.post(f"/api/goals/{g['id']}/resume").json()["state"] == "queued"
    goals._save(g["id"], state="stopped")


def test_facts_and_corrections():
    from burrow import db, inbox, learn
    assert learn.parse_facts("- The user is called Sam\n- The user has a dog named Rex\nsome noise") == [
        "The user is called Sam", "The user has a dog named Rex"]
    assert learn.parse_facts("NONE") == []
    db.set_setting("corrections", [])
    assert learn.note_correction("Shorter answers please, too long") is None
    assert learn.note_correction("What's the weather?") is None  # not a correction
    item = learn.note_correction("Too long again, shorter answers")
    assert item and item["kind"] == "suggestion"
    asyncio.run(inbox.answer(item["id"], "Save it"))
    from burrow import skills
    learned = [s for s in skills.all_skills() if s["text"].startswith("Too long again")]
    assert learned
    skills._save([s for s in skills.all_skills() if s not in learned])


def test_memory_fills_itself(client, monkeypatch):
    from burrow import learn

    async def fake_ask(system, user, max_tokens=300):
        return "- The user grows tomatoes"
    monkeypatch.setattr(learn, "_ask", fake_ask)
    conv = client.post("/api/conversations", json={}).json()
    for i in range(4):
        client.post(f"/api/conversations/{conv['id']}/chat", json={"content": f"Message number {i} about my garden"})
    for _ in range(50):
        if any("tomatoes" in m["text"] for m in client.get("/api/you").json()["memories"]):
            break
        asyncio.run(asyncio.sleep(0.1))
    assert any("tomatoes" in m["text"] for m in client.get("/api/you").json()["memories"])


def test_project_goal(client, monkeypatch):
    from burrow import learn
    p = client.post("/api/projects", json={"name": "Garden book"}).json()
    assert client.put(f"/api/projects/{p['id']}/goal", json={"goal": "Finish a 10-chapter garden book"}).json()["goal"]

    async def fake_ask(system, user, max_tokens=300):
        return '{"progress": "Chapter 1 drafted", "next_step": "Draft chapter 2"}'
    monkeypatch.setattr(learn, "_ask", fake_ask)
    g = asyncio.run(learn.update_goal(p["id"], client.post("/api/conversations", json={}).json()["id"]))
    assert g["next_step"] == "Draft chapter 2"
    assert client.get(f"/api/projects/{p['id']}/goal").json()["progress"] == "Chapter 1 drafted"
    assert client.put(f"/api/projects/{p['id']}/goal", json={"goal": ""}).json() == {}


def test_quick_answer_on_the_processor_while_pictures_draw(client, monkeypatch):
    from burrow import helper, images, llm
    from burrow.vram import swapper
    model_id = llm.manager.status()["model_id"]
    client.post("/api/models/unload")
    monkeypatch.setattr(swapper, "swapped_out", {"model_id": model_id, "ctx": 4096})
    monkeypatch.setattr(images.manager, "busy", lambda: True)
    monkeypatch.setattr(helper, "picked_id", lambda: "small")

    async def ensure():
        return True

    async def stream(msgs, params):
        yield {"type": "content", "text": "Paris."}
    monkeypatch.setattr(helper.helper, "ensure", ensure)
    monkeypatch.setattr(helper.helper, "stream", stream)
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Capital of France?"})
    assert "Answering on the processor" in r.text and "Paris." in r.text
    assert llm.manager.status()["state"] != "ready"  # the big model stayed out: the pictures keep the card
    monkeypatch.setattr(swapper, "swapped_out", None)
    assert client.post(f"/api/models/{model_id}/load", json={"ctx": 4096}).json()["state"] == "ready"
