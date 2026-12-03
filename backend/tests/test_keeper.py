import asyncio

from fastapi.testclient import TestClient

REPLY = """PEOPLE
- Mara | wearing: red cloak, leather boots | condition: cut on left arm, in the forest | feelings: trusts Tom
- Tom | wearing: grey coat | condition: tired
EVENTS
- Mara and Tom escaped the castle
- none
"""


def fake_stream(text):
    async def run(messages, params):
        assert "Newest part of the story" in messages[-1]["content"]
        yield {"type": "content", "text": text}
    return run


def test_parse_and_merge():
    from burrow import keeper
    people, events = keeper.parse(REPLY)
    assert people[0] == {"name": "Mara", "wearing": "red cloak, leather boots",
                         "condition": "cut on left arm, in the forest", "feelings": "trusts Tom"}
    assert events == ["Mara and Tom escaped the castle"]
    old = {"people": [{"name": "Tom", "wearing": "armor", "feelings": "fond of Mara"}], "events": ["They met"]}
    new = keeper.merge(old, people, events)
    tom = next(p for p in new["people"] if p["name"] == "Tom")
    assert tom == {"name": "Tom", "wearing": "grey coat", "condition": "tired", "feelings": "fond of Mara"}
    assert new["events"] == ["They met", "Mara and Tom escaped the castle"]


def test_update_flow_and_prompt():
    from burrow import context, db, keeper, main
    with TestClient(main.app) as client:
        p = client.post("/api/projects", json={"name": "Saga"}).json()
        c = client.post("/api/conversations", json={"project_id": p["id"]}).json()
        conv = db.get_conversation(c["id"])
        assert keeper.enabled(conv) and not keeper.due(conv)
        db.add_message(c["id"], "user", "Run!")
        db.add_message(c["id"], "assistant", "They ran.")
        assert not keeper.due(db.get_conversation(c["id"]))
        db.add_message(c["id"], "assistant", "They hid.")
        assert keeper.due(db.get_conversation(c["id"]))
        s = asyncio.run(keeper.update(c["id"], fake_stream(REPLY)))
        assert s["people"][0]["name"] == "Mara" and s["upto"]
        conv = db.get_conversation(c["id"])
        assert not keeper.due(conv)
        sysmsg = context.compose_system(conv, None)
        assert "STORY KEEPER" in sysmsg and "red cloak" in sysmsg and "escaped the castle" in sysmsg
        # edit by hand and switch off
        r = client.put(f"/api/conversations/{c['id']}/keeper", json={"people": [{"name": "Mara", "wearing": "blue dress"}],
                                                                    "events": [], "on": False}).json()
        assert r["people"] == [{"name": "Mara", "wearing": "blue dress", "condition": "", "feelings": ""}]
        assert r["enabled"] is False
        assert "STORY KEEPER" not in context.compose_system(db.get_conversation(c["id"]), None)


def test_plain_chat_is_off_by_default():
    from burrow import db, keeper, main
    with TestClient(main.app) as client:
        c = client.post("/api/conversations", json={}).json()
        assert not keeper.enabled(db.get_conversation(c["id"]))
        assert client.get(f"/api/conversations/{c['id']}/keeper").json()["story"] is False
