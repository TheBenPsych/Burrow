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


@pytest.mark.parametrize("text", ["hi", "Write me a poem about rain", "Explain how a LoRA works in simple words",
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
