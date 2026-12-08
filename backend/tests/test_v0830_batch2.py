"""v0.83.0 smarter replies, batch 2, and the base instructions sized to each model."""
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


def test_base_prompt_is_sized_to_the_model(client, monkeypatch):
    from burrow import llm, smarts
    monkeypatch.setattr(llm.manager, "model_id", "qwen3-1.7b")
    monkeypatch.setattr(llm.manager, "model_name", "Qwen3 1.7B Q4")
    monkeypatch.setattr(llm.manager, "ctx", 8192)
    assert smarts.tier() == "small"
    small = smarts.guide({}, False)
    monkeypatch.setattr(llm.manager, "model_name", "Qwen4 35B-A3B")
    monkeypatch.setattr(llm.manager, "ctx", 32768)
    assert smarts.tier() == "large"
    large = smarts.guide({}, False)
    monkeypatch.setattr(llm.manager, "model_name", "Mistral 12B")
    assert smarts.tier() == "medium"
    medium = smarts.guide({}, False)
    assert len(small) < len(medium) < len(large)
    assert "HOW TO ANSWER" in small and "WRITING AND FORMATTING" in large and "WRITING AND FORMATTING" not in medium
    assert "either/or" in medium  # Ben's coupon test: no hedged guesses
    assert len(small) < 2200  # small models get a short core


def test_region_is_told_to_the_model(client, monkeypatch):
    from burrow import context, db
    db.set_setting("region", "the United States")
    try:
        text = context.today_text({}, [])
        assert "the United States" in text and "currency" in text
    finally:
        db.set_setting("region", "")


def test_several_jobs_get_a_plan_card(client):
    from burrow import agent, db, helpful
    jobs = helpful.jobs_in("Draw Mira at the harbor, make it move, and add calm music")
    assert [k for k, _ in jobs] == ["picture", "clip", "music"]
    assert helpful.jobs_in("draw a cat") == []
    assert agent.wants("Draw Mira at the harbor, make it move, and add calm music")
    conv = _conv(client)
    note = helpful.plan_card(conv["id"], "Draw Mira at the harbor, make it move, and add calm music")
    assert "make_clip" in note and "1. Draw" in note
    pend = db.get_conversation(conv["id"])["settings"]["flows_pending"]
    from burrow import flows
    f = flows.get(pend[-1])
    assert f["data"]["card"] == "plan" and len(f["data"]["options"]) == 3


def test_failed_picture_says_why_with_try_again(client):
    from burrow import db, flows, helpful
    conv = _conv(client)
    db.add_message(conv["id"], "user", "draw a cat")
    msg = db.add_message(conv["id"], "assistant", "Here it is.")
    with db.tx() as conn:
        conn.execute("INSERT INTO message_pictures (id, conversation_id, message_id, idx, prompt, who, created_at)"
                     " VALUES ('px1', ?, ?, 0, 'cat', '', 0)", (conv["id"], msg["id"]))
        conn.execute("UPDATE message_pictures SET job_id = 'jobx' WHERE id = 'px1'")
    helpful.on_picture_job({"id": "jobx", "state": "error", "params": {}, "error": "CUDA out of memory"})
    fids = db.get_conversation(conv["id"])["settings"]["flows"][msg["id"]]
    f = flows.get(fids[-1])
    assert "ran out of memory" in f["data"]["question"] and f["data"]["options"][0]["label"] == "Try again"
    helpful.on_picture_job({"id": "jobx", "state": "done", "params": {}, "healed": "ran out of graphics memory, so Burrow made it smaller"})
    f2 = flows.get(db.get_conversation(conv["id"])["settings"]["flows"][msg["id"]][-1])
    assert "tried again" in f2["data"]["question"]


def test_long_writing_goes_in_a_document():
    from burrow import artifacts, helpful
    body = "\n\n".join(f"## Step {i}\n" + "word " * 120 for i in range(8))
    text = "Here's your full plan for the garden.\n\n" + body
    out = helpful.to_document(text)
    parsed = artifacts.parse(out)
    assert parsed["artifacts"] and parsed["artifacts"][0]["type"] == "markdown"
    assert out.startswith("Here's your full plan")
    assert helpful.to_document("short answer") == "short answer"
    code = "```python\nprint(1)\n```\n" + body
    assert helpful.to_document(code) == code


def test_big_jobs_ask_first(client, monkeypatch):
    from burrow import agent, db, flows, helpful, story_clips
    monkeypatch.setattr(story_clips, "pick_engine", lambda: "wan")
    db.set_setting("heads_up", "on")
    conv = _conv(client)
    out = asyncio.run(agent.do("make_clip", {"motion": "waves"}, {"cid": conv["id"]}))
    assert "Not started yet" in out
    f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
    assert f["data"]["card"] == "go" and [o["label"] for o in f["data"]["options"]][0] == "Go"
    # several jobs at once: the plan card says it instead, no extra question
    assert helpful.heads_up("make_clip", {}, {"cid": conv["id"], "plan": True}) is None
    db.set_setting("heads_up", "off")
    try:
        assert helpful.heads_up("make_clip", {}, {"cid": conv["id"]}) is None
    finally:
        db.set_setting("heads_up", "on")


def test_corrections_are_learned(client):
    from burrow import context, db, helpful
    assert helpful.correction("no, it's AWD") == "it's AWD"
    assert helpful.correction("Actually her hair is silver") == "her hair is silver"
    assert helpful.correction("no thanks") == ""
    assert helpful.correction("Nobody asked") == ""
    conv = _conv(client)
    late: list[str] = []
    context.compose_system(conv, None, recent=[{"role": "user", "content": "no, it's AWD"}], late=late)
    assert any("it's AWD" in n and "CORRECTIONS" in n for n in late)
    late2: list[str] = []
    context.compose_system(db.get_conversation(conv["id"]), None, recent=[{"role": "user", "content": "thanks"}], late=late2)
    assert any("it's AWD" in n for n in late2)  # remembered on later messages too


def test_photo_and_number_questions():
    from burrow import helpful
    assert helpful.photo_ask("what is this part?") and helpful.photo_ask("") and helpful.photo_ask("how do I fix this error")
    assert not helpful.photo_ask("make it brighter")
    assert helpful.asks_numbers("how much is a 2024 RAV4?") and helpful.asks_numbers("when does it come out")
    assert not helpful.asks_numbers("write me a poem")
    assert "rough" in helpful.rough_numbers("It costs about $300.", searched=False)
    assert helpful.rough_numbers("It costs about $300.", searched=True) == "It costs about $300."


def test_vague_big_ask_gets_one_card(client):
    from burrow import chatfirst, context, db, flows
    assert chatfirst_vague("make me a game") == "game"
    assert chatfirst_vague("make me a game about frogs who run a bakery in space") == ""
    conv = _conv(client)
    late: list[str] = []
    context.compose_system(conv, None, recent=[{"role": "user", "content": "Make me a game"}], late=late)
    assert any("ask_choice" in n and "more" in n for n in late)
    out = asyncio.run(chatfirst._ask_choice({"question": "What kind of game?", "options": [{"label": "Puzzle"}, {"label": "Platformer"}],
                                            "more": [{"question": "How long?", "options": ["Short", "Long"]},
                                                     {"question": "Look?", "options": ["Pixel", "3D"]}]},
                                           {"cid": conv["id"]}))
    assert "Start button" in out
    f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
    assert f["data"]["card"] == "form" and len(f["data"]["groups"]) == 2
    view = flows.view(f)
    assert view["choice"]["groups"][0]["question"] == "How long?"


def chatfirst_vague(text):
    from burrow import helpful
    return helpful.vague_big(text)


def test_show_me_a_real_thing_finds_real_photos(monkeypatch):
    import httpx
    from burrow import helpful
    assert helpful.show_real("Show me the Eiffel tower") == "the Eiffel tower"
    assert helpful.show_real("what does a 2024 RAV4 look like?") == "a 2024 RAV4"
    assert helpful.show_real("show me a dragon princess in anime style") == ""
    assert helpful.show_real("draw the Eiffel tower") == ""
    assert helpful.show_real("show me how to fix it") == ""
    assert helpful.show_real("what does this error mean") == ""

    class R:
        def json(self):
            return {"query": {"pages": {
                "1": {"index": 2, "title": "File:Tour Eiffel.jpg", "imageinfo": [{"mime": "image/jpeg", "thumburl": "https://u/t.jpg", "descriptionurl": "https://c/File:T"}]},
                "2": {"index": 1, "title": "File:Plan.svg", "imageinfo": [{"mime": "image/svg+xml", "thumburl": "https://u/p.png"}]}}}}

    class C:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url, params=None): return R()

    monkeypatch.setattr(httpx, "AsyncClient", C)
    got = asyncio.run(helpful.find_photos("the Eiffel tower"))
    assert got == [{"title": "Tour Eiffel", "image": "https://u/t.jpg", "page": "https://c/File:T"}]
