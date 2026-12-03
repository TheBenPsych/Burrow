import asyncio

from fastapi.testclient import TestClient

READ = """EVENTS
- #2 | Mara and Tom escape the castle | Black Castle
- #4 | They reach the village | Oakvale
FEELINGS
- Mara -> Tom | trusts him | 2
- Tom -> Mara | wary | -1
PLACES
- Black Castle | a dark fortress | north of Oakvale
- Oakvale | a small farming village | by the river
"""

LAYOUT = """STYLE: hand-drawn fantasy map, parchment, river, forests
PLACES
- Black Castle | 50 | 15
- Oakvale | 55 | 70
"""


def fake(text, want=""):
    async def run(messages, params):
        if want:
            assert want in messages[-1]["content"]
        yield {"type": "content", "text": text}
    return run


def test_parse_read_and_merge():
    from burrow import storymap
    index = {1: "a", 2: "b", 3: "c", 4: "d"}
    ev, rel, pl = storymap.parse_read(READ, index)
    assert ev[0] == {"msg": "b", "text": "Mara and Tom escape the castle", "place": "Black Castle"}
    assert ev[1]["msg"] == "d"
    assert rel[0] == {"a": "Mara", "b": "Tom", "feeling": "trusts him", "score": 2}
    assert rel[1]["score"] == -1
    assert [p["name"] for p in pl] == ["Black Castle", "Oakvale"]
    data = storymap.merge(storymap.blank(), ev, rel, pl)
    again = storymap.merge(data, ev, [{"a": "tom", "b": "mara", "feeling": "fond of her", "score": 1}],
                           [{"name": "oakvale", "about": "", "where": "east"}])
    assert len(again["events"]) == 2  # no doubles
    assert next(r for r in again["relations"] if r["a"].lower() == "tom")["feeling"] == "fond of her"
    oak = next(p for p in again["places"] if p["name"].lower() == "oakvale")
    assert oak["about"] == "a small farming village" and oak["where"] == "east"


def test_layout_parse_and_spread():
    from burrow import storymap
    style, spots = storymap.parse_layout(LAYOUT)
    assert style.startswith("hand-drawn") and spots["oakvale"] == (55.0, 70.0)
    places = [{"name": "A", "x": 50, "y": 50}, {"name": "B", "x": 51, "y": 50}, {"name": "C", "x": None, "y": None}]
    storymap._spread(places)
    assert places[2]["x"] is not None
    assert abs(places[0]["x"] - places[1]["x"]) >= 6 or abs(places[0]["y"] - places[1]["y"]) >= 4


def test_read_story_and_world(monkeypatch):
    from burrow import db, images, main, storymap
    with TestClient(main.app) as client:
        c = client.post("/api/conversations", json={}).json()
        for role, text in [("user", "Run!"), ("assistant", "They ran from the castle."), ("user", "Go on"),
                           ("assistant", "They reached Oakvale.")]:
            db.add_message(c["id"], role, text)
        data = asyncio.run(storymap.read(c["id"], fake(READ, "#1 [User]: Run!")))
        assert data["upto"] and len(data["events"]) == 2
        # nothing new: no model call
        asyncio.run(storymap.read(c["id"], fake("SHOULD NOT BE CALLED", "nope")))
        data = asyncio.run(storymap.lay_out(c["id"], fake(LAYOUT, "Black Castle")))
        assert data["style"].startswith("hand-drawn")
        castle = next(p for p in data["places"] if p["name"] == "Black Castle")
        assert (castle["x"], castle["y"]) == (50.0, 15.0)

        started = {}

        def start(p):
            started.update(p)
            return {"id": "job123", "state": "queued"}
        monkeypatch.setattr(storymap, "map_params", lambda conv, style: {"model_id": "m", "prompt": style})
        monkeypatch.setattr(images.manager, "start", start)
        storymap.draw(c["id"])
        assert started["prompt"].startswith("hand-drawn")
        storymap.on_job_finished({"id": "job123", "state": "done", "images": [{"id": "img9"}]})
        got = storymap.get(db.get_conversation(c["id"]))
        assert got["map"]["image_id"] == "img9" and got["map"]["state"] == "done"

        r = client.get(f"/api/conversations/{c['id']}/storymap").json()
        assert r["unread"] == 0 and r["paths"]["count"] == 1
        # move a pin by hand
        r = client.put(f"/api/conversations/{c['id']}/storymap",
                       json={"places": [{"name": "Oakvale", "about": "village", "x": 10, "y": 120}]}).json()
        assert r["places"] == [{"name": "Oakvale", "about": "village", "where": "by the river", "x": 10.0, "y": 98.0}]


def test_paths_tree_and_nested_jump():
    from burrow import db, main
    with TestClient(main.app) as client:
        c = client.post("/api/conversations", json={}).json()
        cid = c["id"]
        u1 = db.add_message(cid, "user", "Start")
        a1 = db.add_message(cid, "assistant", "Path A begins")
        db.add_message(cid, "user", "A2")
        db.add_message(cid, "assistant", "A deep")
        # retry the first reply: path A goes aside, path B is shown
        db.archive_tail(cid, a1["id"])
        db.add_message(cid, "assistant", "Path B begins")
        tree = client.get(f"/api/conversations/{cid}/storymap").json()["paths"]
        assert tree["count"] == 2
        first = tree["current"]["steps"][0]
        assert first["id"] == u1["id"] and first["forks"][0]["steps"][0]["text"] == "Path A begins"
        # inside path A, the deep reply was also retried earlier: make that a nested version
        vid_a = first["forks"][0]["id"]
        client.post(f"/api/conversations/{cid}/storymap/jump", json={"version": vid_a})
        msgs = db.list_messages(cid)
        assert msgs[-1]["content"] == "A deep"
        deep = msgs[-1]
        db.archive_tail(cid, deep["id"])
        db.add_message(cid, "assistant", "A other")
        # go back to path B, then jump straight to the nested "A deep" path
        tree = client.get(f"/api/conversations/{cid}/storymap").json()["paths"]
        vid_b = tree["current"]["steps"][0]["forks"][0]["id"]
        client.post(f"/api/conversations/{cid}/storymap/jump", json={"version": vid_b})
        assert db.list_messages(cid)[-1]["content"] == "Path B begins"
        tree = client.get(f"/api/conversations/{cid}/storymap").json()["paths"]
        path_a = tree["current"]["steps"][0]["forks"][0]
        nested = next(f for s in path_a["steps"] for f in s["forks"])
        assert nested["steps"][0]["text"] == "A deep"
        r = client.post(f"/api/conversations/{cid}/storymap/jump", json={"version": nested["id"]})
        assert r.status_code == 200
        assert db.list_messages(cid)[-1]["content"] == "A deep"
