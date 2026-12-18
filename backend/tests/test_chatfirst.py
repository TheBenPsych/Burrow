"""v0.80.0 chat-first Burrow: pick-one cards, open a page, find models that fit, make it move."""
import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _new_conv(client):
    return client.post("/api/conversations", json={}).json()["id"]


def _card(cid):
    from burrow import db, flows
    fid = db.get_conversation(cid)["settings"]["flows_pending"][-1]
    return flows.view(flows.get(fid))


def test_new_tools_are_offered_to_the_chat():
    from burrow import agent, chatfirst  # noqa: F401  (registers the tools)
    names = {s["function"]["name"] for s in agent.specs()}
    assert {"ask_choice", "open_tool", "find_models", "make_clip"} <= names
    spec = next(s for s in agent.specs() if s["function"]["name"] == "ask_choice")
    assert spec["function"]["parameters"]["properties"]["options"]["items"]["type"] == "object"
    # everyday asks reach the tools; small talk doesn't
    assert agent.wants("can you make it move?")
    assert agent.wants("get me a faster story model")
    assert agent.wants("make a minecraft mod with copper tools")
    assert agent.wants("Write a 5 chapter adventure story about Rin with one picture per chapter.")
    assert not agent.wants("how was your day")
    assert not agent.wants("What's a good name for a grey kitten?")


def test_pick_one_card_sends_the_pick_back(client):
    from burrow import agent
    cid = _new_conv(client)
    out = _run(agent.do("ask_choice", {"question": "Which style?", "recommended": 1,
                                        "options": [{"label": "Anime", "detail": "Clean lines"}, {"label": "Painted"}]},
                        {"cid": cid}))
    assert "card" in out
    f = _card(cid)
    assert f["kind"] == "choice" and f["choice"]["recommended"] == 1
    assert [o["label"] for o in f["choice"]["options"]] == ["Anime", "Painted"]
    r = client.post(f"/api/flows/{f['id']}/act", json={"action": "pick", "index": 1}).json()
    assert r["send"] == "Painted" and r["state"] == "done" and r["choice"]["picked"] == 1
    assert client.post(f"/api/flows/{f['id']}/act", json={"action": "pick", "index": 0}).status_code == 409
    # one option isn't a choice
    assert "at least two" in _run(agent.do("ask_choice", {"question": "?", "options": ["Only"]}, {"cid": cid}))


def test_open_tool_card(client):
    from burrow import agent
    cid = _new_conv(client)
    assert "No such page" in _run(agent.do("open_tool", {"page": "nowhere"}, {"cid": cid}))
    _run(agent.do("open_tool", {"page": "minecraft", "why": "Resource packs are made there."}, {"cid": cid}))
    f = _card(cid)
    assert f["choice"]["options"][0]["label"] == "Open Minecraft"
    assert client.post(f"/api/flows/{f['id']}/act", json={"action": "pick", "index": 0}).json()["open"] == "minecraft"


def test_find_models_only_offers_what_fits(client, monkeypatch):
    from burrow import agent, gpu, recommend
    monkeypatch.setattr(gpu, "status", lambda: {"available": True, "total_mb": 24576, "used_mb": 0, "free_mb": 24576,
                                                "name": "RTX 3090"})
    cid = _new_conv(client)
    out = _run(agent.do("find_models", {"kind": "story", "want": "faster replies"}, {"cid": cid}))
    f = _card(cid)
    opts = f["choice"]["options"]
    assert 1 <= len(opts) <= 3 and all(o["action"] in ("get_model", "send") for o in opts)
    assert opts[0]["label"] in out
    chat_names = {m["name"] for m in recommend.current()["models"].values() if m["role"] == "chat"}
    assert all(o["label"] in chat_names for o in opts)
    # the Get it button starts the download through the usual path
    called = {}

    async def fake_get(key):
        called["key"] = key
        return {"state": "started", "name": "X", "model": key}
    monkeypatch.setattr(recommend, "get_model", fake_get)
    i = next(i for i, o in enumerate(opts) if o["action"] == "get_model")
    r = client.post(f"/api/flows/{f['id']}/act", json={"action": "pick", "index": i}).json()
    assert called["key"] and "Downloading" in r["choice"]["result"]


def test_make_clip_waits_for_the_next_picture(client, monkeypatch):
    from burrow import db as _db
    _db.set_setting("heads_up", "off")  # v0.83.0 the Go card is tested in test_v0830_batch2
    from burrow import agent, db, story_clips
    cid = _new_conv(client)
    # no video model: offers one instead
    monkeypatch.setattr(story_clips, "pick_engine", lambda: "")
    _run(agent.do("make_clip", {}, {"cid": cid}))
    assert _card(cid)["choice"]["options"][0]["action"] == "get_video"
    # a video model, but no picture yet: the next picture drawn in this chat starts moving by itself
    monkeypatch.setattr(story_clips, "pick_engine", lambda: "wan22_i2v")
    out = _run(agent.do("make_clip", {"motion": "waves"}, {"cid": cid}))
    assert "picture tag" in out and db.get_conversation(cid)["settings"]["animate_next"] == {"motion": "waves"}
    started = {}
    monkeypatch.setattr(story_clips, "start_clip", lambda pic, prompt="", image_id="": started.update(pic=pic, prompt=prompt))
    with db.tx() as conn:
        conn.execute("INSERT INTO message_pictures (id, conversation_id, message_id, idx, prompt, who, job_id, created_at)"
                     " VALUES ('pcf1', ?, 'm1', 0, 'x', '', 'jobcf1', 0)", (cid,))
    story_clips.on_picture_done({"id": "jobcf1", "state": "done", "images": [{"id": "img1"}]})
    assert started["pic"]["image_ids"] == ["img1"] and started["prompt"] == "waves"
    assert "animate_next" not in db.get_conversation(cid)["settings"]


def test_story_chats_only_reach_tools_for_clear_asks():
    from burrow import chatfirst
    assert chatfirst.story_wants("ok, now make it move")
    assert chatfirst.story_wants("Turn this into a clip please")
    assert chatfirst.story_wants("get me a faster story model")
    assert chatfirst.story_wants("write the next 3 chapters on your own")
    assert not chatfirst.story_wants("She picks the open door and walks to the game room")
    assert not chatfirst.story_wants("The model on the runway turned to look")


def test_tool_log_records_routing(client):
    import json
    from burrow import chatfirst, config
    path = config.LOG_DIR / "chat-tools.log"
    path.unlink(missing_ok=True)
    conv = {"id": "abc123", "title": "Test chat"}
    chatfirst.log_route(conv, "make it move " * 30, True, False)
    chatfirst.log(conv, {"tool": "make_clip", "args": "{}", "result": "Started"})
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    assert lines[0]["tools_offered"] is True and len(lines[0]["msg"]) == 160 and lines[1]["tool"] == "make_clip"


def test_settings_by_asking(client):
    from burrow import agent, db
    assert agent.wants("make the text bigger please")
    assert agent.wants("turn on read aloud")
    cid = _new_conv(client)
    # an app-window setting: the card carries it, the app applies it and reports what it was
    out = _run(agent.do("change_setting", {"setting": "text_size", "value": "large"}, {"cid": cid}))
    assert "Undo" in out
    f = _card(cid)
    assert f["setting"] == {"key": "text_size", "applied": False, "value": "large"}
    f = client.post(f"/api/flows/{f['id']}/act", json={"action": "applied", "old": "normal"}).json()
    assert f["setting"]["applied"] is True
    r = client.post(f"/api/flows/{f['id']}/act", json={"action": "pick", "index": 0}).json()
    assert r["undo_app"] == {"setting": "text_size", "old": "normal"} and r["state"] == "done"
    # a Burrow setting is stored at once, and Undo puts it back
    db.set_setting("voice_auto_read", False)
    _run(agent.do("change_setting", {"setting": "read_aloud", "value": "on"}, {"cid": cid}))
    assert db.get_setting("voice_auto_read") is True
    client.post(f"/api/flows/{_card(cid)['id']}/act", json={"action": "pick", "index": 0})
    assert db.get_setting("voice_auto_read") is False
    # bad values and unknown settings are explained, not stored
    assert "can be" in _run(agent.do("change_setting", {"setting": "zoom", "value": "300%"}, {"cid": cid}))
    assert "can't be changed" in _run(agent.do("change_setting", {"setting": "wifi", "value": "on"}, {"cid": cid}))


def test_page_job_starts_the_page_tool(client, monkeypatch):
    from burrow import agent, chatfirst, gamemaker
    seen = {}

    async def fake_icons(body):
        seen["body"] = body
        return {"id": "b1"}
    monkeypatch.setattr(gamemaker, "api_icons", fake_icons)
    cid = _new_conv(client)
    out = _run(agent.do("page_job", {"job": "icons", "what": "fantasy potions", "items": "red potion, blue potion"},
                        {"cid": cid}))
    assert "Started" in out
    assert seen["body"].theme == "fantasy potions" and seen["body"].names == ["red potion", "blue potion"]
    f = _card(cid)
    # v1.0.4 what it makes shows right under the reply, with the page as an optional extra
    assert f["choice"]["kind"] == "made" and f["made"]["type"] == "batch" and f["made"]["id"] == "b1"
    assert f["choice"]["options"][0]["label"] == "Open in " + chatfirst.PAGES["games"][0]
    # a failure is said plainly, and unknown jobs list the real ones
    async def broken(body):
        raise RuntimeError("no picture model")
    monkeypatch.setattr(gamemaker, "api_icons", broken)
    assert "no picture model" in _run(agent.do("page_job", {"job": "icons", "what": "x y"}, {"cid": cid}))
    assert "logo" in _run(agent.do("page_job", {"job": "spaceship", "what": "x y"}, {"cid": cid}))


def test_tool_picker_offers_only_the_area():
    from burrow import chatfirst
    assert chatfirst.pick_tools("hi there, how are you") is None
    t = chatfirst.pick_tools("make the text bigger")
    assert "change_setting" in t and "find_models" not in t and "ask_choice" in t
    t = chatfirst.pick_tools("put dentist on my calendar for friday")
    assert "add_to_calendar" in t and "change_setting" not in t
    assert "find_models" in chatfirst.pick_tools("get me a faster model")


def test_made_card_follows_the_job_in_the_chat(client, monkeypatch):
    from burrow import agent, gamemaker
    state = {"parts": [{"name": "red potion", "type": "image", "job": "j1"},
                       {"name": "drink", "type": "sfx", "job": "j2"}], "done": 0, "failed": 0, "finished": False}

    async def fake_icons(body):
        return {"id": "b9"}
    monkeypatch.setattr(gamemaker, "api_icons", fake_icons)
    monkeypatch.setattr(gamemaker, "get_batch", lambda bid: state)
    cid = _new_conv(client)
    out = _run(agent.do("page_job", {"job": "icons", "what": "fantasy potions"}, {"cid": cid}))
    assert "right under this reply" in out
    m = _card(cid)["made"]
    assert not m["finished"] and m["status"] == "0 of 2 made" and m["zip"].endswith("/b9/zip")
    state["parts"][0].update(result="img1", state="done")
    state["parts"][1].update(result="trk1", state="done")
    state.update(done=2, finished=True)
    m = _card(cid)["made"]
    assert m["finished"] and m["items"][0]["image"] == "img1" and m["items"][1]["audio"] == "trk1"
    # once finished it's kept on the card, so it still shows after the set is gone
    monkeypatch.setattr(gamemaker, "get_batch", lambda bid: (_ for _ in ()).throw(KeyError(bid)))
    assert _card(cid)["made"]["items"][0]["image"] == "img1"


def test_texture_job_uses_the_pixel_designer(client, monkeypatch):
    from burrow import agent, designer
    started = {}
    monkeypatch.setattr(designer, "check", lambda kind="texture": {"verdict": "chat"})
    monkeypatch.setattr(designer, "_start", lambda did, req, first: started.update(did=did))
    cid = _new_conv(client)
    _run(agent.do("page_job", {"job": "texture", "what": "a minecraft grass block"}, {"cid": cid}))
    m = _card(cid)["made"]
    assert m["type"] == "design" and m["page"] == "designer" and started["did"] == m["id"]
    d = designer.load(m["id"])
    assert d["tex_kind"] == "block" and d["starter"] == "grass block"
    designer.api_delete(m["id"])
