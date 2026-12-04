"""v0.49.0 Feels like Claude: artifacts changed in place, next steps, chats that file themselves, drafts ahead,
pop-ups and any language."""

import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_artifact_edit_becomes_the_whole_new_version():
    from burrow import artifacts, db, feel
    conv = db.create_conversation("Page", None, "")
    db.add_message(conv["id"], "assistant", '<artifact id="shop" type="html" title="Shop">\n<h1>Bread</h1>\n<p>Open 9</p>\n</artifact>')
    text, problems = feel.apply_edits(conv["id"], 'Done.\n<artifact-edit id="shop">\n<find><p>Open 9</p></find>\n'
                                                  '<replace><p>Open 8</p></replace>\n</artifact-edit>')
    a = artifacts.parse(text)["artifacts"][0]
    assert not problems and a["id"] == "shop" and "<p>Open 8</p>" in a["content"] and "<h1>Bread</h1>" in a["content"]
    same, problems = feel.apply_edits(conv["id"], '<artifact-edit id="shop"><find>nope</find><replace>x</replace></artifact-edit>')
    assert problems and "<artifact-edit" in same  # nothing matched: left as written
    assert "artifact-edit" in artifacts.prompt_for(conv)


def test_next_steps_need_the_helper(client, monkeypatch):
    from burrow import db, feel, helper
    conv = db.create_conversation("Chat", None, "")
    db.add_message(conv["id"], "user", "Make me a page")
    db.add_message(conv["id"], "assistant", "Here it is.")
    assert client.get(f"/api/conversations/{conv['id']}/next-steps").json() == {"steps": []}  # no helper: no buttons
    monkeypatch.setattr(helper, "picked_id", lambda: "small")

    async def ask(system, user, max_tokens=200):
        return "- Make it blue\n- Add a menu\n- Make it blue\n- This one is far too long to be a button for anybody at all really"
    monkeypatch.setattr(feel, "_ask", ask)
    assert client.get(f"/api/conversations/{conv['id']}/next-steps").json()["steps"] == ["Make it blue", "Add a menu"]


def test_chat_files_itself_with_undo(client, monkeypatch):
    from burrow import db, feel, helper
    monkeypatch.setattr(helper, "picked_id", lambda: "small")
    p = db.create_project({"name": "Garden", "description": "Vegetables and flowers"})
    conv = db.create_conversation("New chat", None, "")
    db.add_message(conv["id"], "user", "When should I plant tomatoes outside?")

    async def ask(system, user, max_tokens=200):
        n = [ln for ln in system.splitlines() if "Garden" in ln][0].split(".")[0]
        return n
    monkeypatch.setattr(feel, "_ask", ask)
    assert asyncio.run(feel.file_chat(conv["id"]))["id"] == p["id"]
    assert db.get_conversation(conv["id"])["project_id"] == p["id"]
    act = next(x for x in client.get("/api/auto/log").json()["items"] if "into the project Garden" in x["text"])
    client.post(f"/api/auto/log/{act['id']}/undo")
    assert not db.get_conversation(conv["id"])["project_id"]

    async def unsure(system, user, max_tokens=200):
        return "I think maybe 1"
    monkeypatch.setattr(feel, "_ask", unsure)
    assert asyncio.run(feel.file_chat(conv["id"])) is None  # only a plain number counts


def test_draft_ahead_is_used_for_keep_writing():
    from burrow import ahead

    async def go():
        ahead._drafts["c1"] = {"after": "m1", "text": "The rain stopped.", "done": True}
        assert ahead.take("c1", "other") is None and "c1" not in ahead._drafts  # a different reply: dropped
        ahead._drafts["c1"] = {"after": "m1", "text": "The rain stopped.", "done": True}
        text = ahead.take("c1", "m1")
        return text, [e async for e in ahead.replay(text)]
    text, evs = asyncio.run(go())
    assert text == "The rain stopped." and "".join(e.get("text", "") for e in evs) == text
    assert evs[-1] == {"type": "finish", "reason": "stop"}


def test_popups_only_for_long_jobs(client):
    import time
    from burrow import notify
    t0 = time.time() - 1
    notify._on_picture({"state": "done", "started_at": time.time() - 5, "images": [{}]})
    notify._on_picture({"state": "done", "started_at": time.time() - 120, "images": [{}, {}], "model_name": "M"})
    notes = client.get(f"/api/notify?after={t0}").json()["notes"]
    assert [n["title"] for n in notes] == ["Your pictures are ready"]


def test_language_note_and_translations(client, monkeypatch):
    from burrow import feel
    assert client.put("/api/feel", json={"language": "Spanish"}).json()["language"] == "Spanish"
    assert feel.reply_note() == "Write your reply in Spanish."

    async def ask(system, user, max_tokens=200):
        return "\n".join("ES " + ln for ln in user.splitlines())
    monkeypatch.setattr(feel, "_ask", ask)
    r = client.post("/api/translate", json={"texts": ["Settings", "New chat"]}).json()
    assert r["lang"] == "Spanish" and r["waiting"] == 2
    asyncio.run(feel._translate_pending("Spanish"))
    assert client.post("/api/translate", json={"texts": ["Settings"]}).json()["done"] == {"Settings": "ES Settings"}
    client.put("/api/feel", json={"language": ""})
    assert feel.reply_note() == "" and client.post("/api/translate", json={"texts": ["x"]}).json()["lang"] == ""
