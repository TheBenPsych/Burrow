"""v0.18.0: automatic modes (think first / web) decided per message, with per-chat overrides."""
import pytest


def _m():
    from burrow import modes  # imported late: the test settings (data folders) must be in place first
    return modes


@pytest.mark.parametrize("text", ["Why does my code crash?", "```py\nprint(1/0)\n```", "Compare Flux and SDXL for anime",
                                  "What is 17 * 23 + 4?", "Plan a 3 day trip to Rome"])
def test_hard_questions_think(text):
    assert _m().needs_thinking(text, story=False)


@pytest.mark.parametrize("text", ["hi!", "Thanks, that's great", "Tell me a joke", ""])
def test_small_talk_is_fast(text):
    assert not _m().needs_thinking(text, story=False)


def test_story_turns_are_fast_unless_planning():
    assert not _m().needs_thinking("She opens the door and steps inside. Why is it so cold?", story=True)
    assert _m().needs_thinking("Let's outline the next three chapters and plan a twist", story=True)


@pytest.mark.parametrize("text", ["What is the latest version of Python?", "news about the RTX 5090 price",
                                  "Who won the match yesterday?", "can you look up the Fabric docs",
                                  "read https://example.org/page"])
def test_maybe_web(text):
    assert _m().might_need_web(text, story=False)


@pytest.mark.parametrize("text", ["hi", "Write me a poem about rain", "thanks, that works",
                                  "Rewrite this paragraph so it sounds friendlier"])
def test_no_web(text):
    assert not _m().might_need_web(text, story=False)


def test_story_only_searches_when_asked():
    assert not _m().might_need_web("What is the latest rumour in the castle?", story=True)
    assert _m().might_need_web("search the web for medieval castle names", story=True)


def test_overrides_and_privacy(monkeypatch):
    store = {"web_auto": True}
    monkeypatch.setattr(_m().db, "get_setting", lambda k, d=None: store.get(k, d))
    q = "What is the newest Minecraft version?"
    assert _m().web_now({"settings": {}}, q, False) == "maybe"
    assert _m().web_now({"settings": {"web": True}}, "hi", False) == "on"
    assert _m().web_now({"settings": {"web": False}}, q, False) == "off"
    store["web_auto"] = False
    assert _m().web_now({"settings": {}}, q, False) == "off"
    assert _m().web_now({"settings": {"web": True}}, q, False) == "on"  # an explicit switch still wins
    store["web_auto"] = True
    store["online_checks"] = "off"
    assert _m().web_now({"settings": {}}, q, False) == "off"


def test_asking_outright_always_searches(monkeypatch):
    store = {"web_auto": False}
    monkeypatch.setattr(_m().db, "get_setting", lambda k, d=None: store.get(k, d))
    q = "Check online for proper tags and designs on how to improve this"
    assert _m().web_now({"settings": {}}, q, False) == "must"  # even with Auto off
    assert _m().web_now({"settings": {}}, q, True) == "must"  # and in stories
    assert _m().web_now({"settings": {"web": False}}, q, False) == "off"  # Web switched off for this chat wins
    assert "Web pill" in _m().web_note({"settings": {"web": False}}, "off")
    store["web_auto"] = True
    assert "Never say you can't browse" in _m().web_note({"settings": {}}, "off")


def test_the_ai_decides_for_most_questions():
    assert _m().might_need_web("Make a Fabric 1.21 block that glows on moss", story=False)
    assert _m().might_need_web("Which LoRA trainer is best for Flux right now?", story=False)
    # v0.89.1: well-known explanations are answered like Claude does, without a search
    assert not _m().might_need_web("Explain how a heat pump works in simple words", story=False)


def test_forced_search_falls_back_to_your_words():
    import asyncio

    from burrow import websearch

    async def says_none(msgs, params):
        yield {"type": "content", "text": "NONE"}

    asked = []

    async def fake_search(q, n):
        asked.append(q)
        return []

    async def go():
        return [e async for e in websearch.research("check online for glowing mushroom mod ideas", [], says_none,
                                                     force=True)]
    orig = websearch.search
    websearch.search = fake_search
    try:
        asyncio.run(go())
    finally:
        websearch.search = orig
    assert asked == ["glowing mushroom mod ideas"]
