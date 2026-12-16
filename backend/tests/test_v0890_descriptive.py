"""v0.89.0 (idea batch 16): answers and thinking more like Claude's."""
import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _conv(client):
    from burrow import db
    return db.get_conversation(client.post("/api/conversations", json={}).json()["id"])


def test_choice_cards_explain_themselves(client):
    from burrow import chatfirst, db, flows
    conv = _conv(client)
    out = asyncio.run(chatfirst._ask_choice({
        "question": "Which loader?", "recommended": 0, "context": "Your modpack already uses NeoForge.",
        "why": "It's the only one your other mods run on.",
        "options": [{"label": "NeoForge", "gain": "works with your pack", "cost": "more setup"},
                    {"label": "Fabric", "gain": "lighter", "cost": "won't load in your pack"}]}, {"cid": conv["id"]}))
    assert "card" in out
    f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
    c = flows.view(f)["choice"]
    assert c["context"].startswith("Your modpack") and c["why"].startswith("It's the only")
    assert c["options"][0]["gain"] == "works with your pack" and c["options"][1]["cost"] == "won't load in your pack"
    schema = chatfirst.agent.ACTIONS["ask_choice"]["schema"]["properties"]
    assert {"context", "why"} <= set(schema) and "gain" in schema["options"]["items"]["properties"]


def test_answer_rules_cover_picks_offers_and_why():
    from burrow import smarts
    assert "name your pick in the first sentence" in smarts.CORE
    assert "at most one offer" in smarts.CORE and "list of questions" in smarts.CORE
    assert "a few words on why" in smarts.STYLE and "guess a guess" in smarts.STYLE
    assert "Checked:" in smarts.CHECKED_NOTE and "Not checked:" in smarts.CHECKED_NOTE
    assert "**" in smarts.THINK_GUIDE and "round in circles" in smarts.THINK_GUIDE


def test_progress_lines_say_why():
    from burrow import agent, modes
    assert agent.progress_line("Asking you to pick", {}) == "Asking you to pick"
    assert agent.progress_line("Asking you to pick", {"progress_note": "since the loader decides the rest."}) == \
        "Asking you to pick, since the loader decides the rest"
    assert agent.progress_line("Searching", {"progress_note": "looking up what changed in 26.1"}) == \
        "Looking up what changed in 26.1"
    for spec in agent.specs():
        assert agent.NOTE_KEY in spec["function"]["parameters"]["properties"], spec["function"]["name"]
    assert modes.web_why("how much is a 3090 now") == "since prices change"
    assert modes.web_why("what changed in Minecraft 26.1.2") == "since it may be newer than what I know"
    assert modes.web_why("who won last night") == "since this changes day to day"
    assert modes.web_why("tell me about owls", asked=True) == "as you asked"


def test_progress_note_is_not_passed_to_the_tool(client, monkeypatch):
    from burrow import agent
    seen = {}

    async def fake(args, ctx):
        seen.update(args)
        return "ok"

    monkeypatch.setitem(agent.ACTIONS, "zz_test", {"fn": fake, "say": "Testing", "desc": "t", "params": {}, "required": []})
    calls = iter([{"tool_calls": [{"id": "1", "name": "zz_test", "arguments": '{"a": 1, "progress_note": "to check it"}'}]},
                  {"tool_calls": []}])

    async def complete(msgs, specs, opts):
        return next(calls)

    async def run():
        return [ev async for ev in agent.gather("hi", [], {"id": "x", "settings": {}}, complete, only=["zz_test"])]
    evs = asyncio.run(run())
    assert seen == {"a": 1}
    assert evs[0][2] == "Testing, to check it" and evs[1][2].startswith("Testing, to check it · ok")


def test_mods_are_not_sent_to_the_minecraft_page(client):
    from burrow import chatfirst
    conv = _conv(client)
    out = asyncio.run(chatfirst._open_tool({"page": "minecraft", "why": "Create a glowing sword mod with a recipe"},
                                           {"cid": conv["id"]}))
    assert out.startswith("Not opened") and "chat" in out
    out = asyncio.run(chatfirst._open_tool({"page": "minecraft", "why": "Make a cozy resource pack"}, {"cid": conv["id"]}))
    assert out.startswith("Put an Open Minecraft button")
    assert "not mods" in chatfirst.PAGES["minecraft"][1]


def test_rules_from_bens_first_test():
    from burrow import agent, smarts
    assert "Great pick" in smarts.CORE and "let me search again" in smarts.CORE
    assert "ask_choice card" in smarts.CORE
    assert "don't start projects" in agent.RULES


def test_deleted_chats_wait_in_the_trash(client):
    """v0.89.2 (Ben's idea): a deleted chat goes to the Trash for 24 hours; restore it or delete it for good."""
    import time
    from burrow import db, main
    a = client.post("/api/conversations", json={}).json()["id"]
    b = client.post("/api/conversations", json={}).json()["id"]
    assert client.delete(f"/api/conversations/{a}").json()["trash"] is True
    listed = [c["id"] for c in client.get("/api/conversations").json()]
    assert a not in listed and b in listed
    t = client.get("/api/trash").json()
    assert t["hours"] == 24 and t["chats"][0]["id"] == a and 0 < t["chats"][0]["left_s"] <= 24 * 3600
    assert client.post(f"/api/trash/{a}/restore").json() == {"ok": True}
    assert a in [c["id"] for c in client.get("/api/conversations").json()]
    assert client.post(f"/api/trash/{a}/restore").status_code == 404
    client.delete(f"/api/conversations/{a}")
    assert client.delete(f"/api/trash/{b}").status_code == 404  # not in the Trash: never deleted from here
    assert client.delete(f"/api/trash/{a}").json() == {"ok": True} and db.get_conversation(a) is None
    # a day later the Trash empties itself
    client.delete(f"/api/conversations/{b}")
    assert b not in db.trash_due()
    assert b in db.trash_due(now=time.time() + 24 * 3600 + 5)
    with db.tx() as conn:
        conn.execute("UPDATE conversations SET settings = json_set(settings, '$.trashed', ?) WHERE id = ?",
                     (time.time() - 25 * 3600, b))
    assert main.empty_old_trash() >= 1 and db.get_conversation(b) is None


def test_incognito_chats_skip_the_trash(client):
    from burrow import db
    cid = client.post("/api/conversations", json={}).json()["id"]
    db.update_conversation(cid, {"settings": {"incognito": True}})
    assert client.delete(f"/api/conversations/{cid}").json() == {"ok": True}
    assert db.get_conversation(cid) is None
