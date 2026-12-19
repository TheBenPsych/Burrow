"""v0.82.0 smarter replies, like Claude."""
import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_every_chat_knows_what_burrow_can_do(client):
    from burrow import context, db
    conv = db.get_conversation(client.post("/api/conversations", json={}).json()["id"])
    system = context.compose_system(conv, None, late=[])
    assert "WHAT BURROW CAN DO" in system and "HOW TO ANSWER" in system
    assert "make_clip" not in system and "clip" in system.lower()  # plain words, not tool names
    # characters keep their own voice: the list, no answering style
    story = context.compose_system({**conv, "character_id": "x"}, None, late=[])
    assert "WHAT BURROW CAN DO" in story and "HOW TO ANSWER" not in story


def test_blanks_get_a_question_first(client):
    from burrow import agent, chatfirst, context, db, smarts
    assert smarts.blanks("chat with NAME. We're at the harbor") == ["NAME"]
    assert smarts.blanks("my name is Ben and this is a normal message") == []
    assert smarts.blanks("write a poem about [topic]") == ["[topic]"]
    assert agent.wants("chat with NAME. We're at the harbor") and chatfirst.story_wants("chat with NAME now")
    conv = db.get_conversation(client.post("/api/conversations", json={}).json()["id"])
    late: list[str] = []
    context.compose_system(conv, None, recent=[{"role": "user", "content": "chat with NAME please"}], late=late)
    assert any("blank" in n and "NAME" in n for n in late)


def test_picture_check_puts_the_best_match_first(client, monkeypatch):
    from burrow import pictures, smarts, tagger
    vocab = {"waving", "sunset", "long hair", "boots", "pier", "ocean"}
    assert set(smarts.checkable("a woman waves on a pier at sunset, long hair, boots", vocab)) >= {"waving", "sunset", "pier", "boots"}
    tags = {"a": [("ocean", .9)], "b": [("waving", .9), ("sunset", .8), ("pier", .7), ("boots", .6)]}
    monkeypatch.setattr(tagger, "have_model", lambda: True)
    monkeypatch.setattr(smarts, "_tag_words", lambda: vocab)
    monkeypatch.setattr(smarts, "_image_bytes", lambda iid: iid.encode())
    monkeypatch.setattr(tagger, "raw_tags", lambda data: (tags[data.decode()], []))
    store = {"image_ids": ["a", "b"]}
    monkeypatch.setattr(pictures, "get", lambda pid: store)
    monkeypatch.setattr(pictures, "_update", lambda pid, **f: store.update(f))
    res = smarts.check_picture("p1", "a woman waves on a pier at sunset, long hair, boots", ["a", "b"])
    assert store["image_ids"][0] == "b" and res["score"] >= 0.8


def test_missed_picture_is_said_once(client):
    from burrow import db, smarts
    cid = client.post("/api/conversations", json={}).json()["id"]
    smarts._remember(cid, {"pid": "p", "score": 0.0, "missing": ["waving", "sunset"], "wanted": []})
    notes = smarts.late_notes(db.get_conversation(cid), "nice")
    assert any("waving" in n for n in notes)
    assert not smarts.late_notes(db.get_conversation(cid), "nice")


def test_thinking_only_when_worth_it():
    from burrow import modes
    assert modes.needs_thinking("Make me a Minecraft mod for 1.21 Fabric that adds copper tools", False)
    assert modes.think_level("Make me a Minecraft mod for 1.21 Fabric that adds copper tools", False) == "high"
    assert not modes.needs_thinking("Design a logo for my Twitch channel called Burrow Bunker.", False)
    assert not modes.needs_thinking("how was your day", False)


def test_tool_results_are_the_truth():
    import inspect
    from burrow import agent
    assert "Never say you can't do something a tool just did" in inspect.getsource(agent.gather)


def test_next_steps_offer_real_actions(client, monkeypatch):
    from burrow import db, feel, helper, pictures
    cid = client.post("/api/conversations", json={}).json()["id"]
    db.add_message(cid, "user", "draw a cabin")
    m = db.add_message(cid, "assistant", "Here it is.")
    monkeypatch.setattr(pictures, "list_for", lambda c: [{"message_id": m["id"], "state": "done"}])
    monkeypatch.setattr(helper, "picked_id", lambda: "")
    from burrow import chatfirst
    # v1.2.2 "Make it move" only shows when a video model is installed
    monkeypatch.setattr(chatfirst, "tools_ready", lambda: {"video": True})
    assert asyncio.new_event_loop().run_until_complete(feel.next_steps(cid)) == ["Make it move"]
    monkeypatch.setattr(chatfirst, "tools_ready", lambda: {"video": False})
    assert asyncio.new_event_loop().run_until_complete(feel.next_steps(cid)) == []


def test_web_search_tries_again_by_itself(monkeypatch):
    from burrow import websearch
    calls = []

    async def fake_search(q, n):
        calls.append(q)
        return [] if len(calls) == 1 else [{"title": "Democrats 2027 agenda", "url": f"https://x/{len(calls)}", "snippet": "plan"}]

    async def fake_read(url, limit=4500):
        return {"text": "page"}

    async def stream(msgs, opts):
        if "found little" in msgs[0]["content"]:
            yield {"type": "content", "text": "Democratic House agenda 2027\nJeffries priorities"}
        else:
            yield {"type": "content", "text": "democrats strategy"}
    monkeypatch.setattr(websearch, "search", fake_search)
    monkeypatch.setattr(websearch, "read", fake_read)

    async def run():
        return [ev async for ev in websearch.research("Does the US democratic party have a strategy for 2027?", [], stream)]
    evs = asyncio.new_event_loop().run_until_complete(run())
    assert len(calls) >= 2 and evs[-1][0] == "found"
    assert any("Searching again" in e[2] for e in evs if e[0] == "step")


def test_search_again_button_searches_the_earlier_question(monkeypatch):
    from burrow import websearch
    seen = []

    async def stream(msgs, opts):
        seen.append(msgs[-1]["content"])
        yield {"type": "content", "text": "NONE"}

    async def fake_search(q, n):
        seen.append("Q:" + q)
        return []
    monkeypatch.setattr(websearch, "search", fake_search)
    recent = [{"role": "user", "content": "Does the US democratic party have a strategy for 2027?"},
              {"role": "assistant", "content": "I couldn't find much."}]

    async def run():
        return [ev async for ev in websearch.research("Search again with different wording", recent, stream, force=True)]
    asyncio.new_event_loop().run_until_complete(run())
    assert "democratic party" in seen[0].lower()
    assert any(s.startswith("Q:") and "democratic" in s.lower() and "again" not in s.lower() for s in seen)


def test_web_answers_always_list_sources():
    from burrow import websearch
    block = "WEB RESULTS...\n\n[1] Minecraft.net news (https://minecraft.net/a)\nsnip\n\n[2] Leak site (https://leak.example/b)\nsnip"
    out = websearch.add_sources("Drop 4 is Ice Caves [1].", block)
    assert out.endswith("[1] [Minecraft.net news](https://minecraft.net/a)") and "[2]" not in out.split("Sources")[1]
    assert "[2] [Leak site]" in websearch.add_sources("No citations here.", block)
    already = "Answer [1].\n\n**Sources**\n[1] x"
    assert websearch.add_sources(already, block) == already
