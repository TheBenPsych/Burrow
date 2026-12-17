"""v0.89.1: fixes from Ben's sixth chat check and his design sheet test."""
import asyncio


def test_well_known_questions_skip_the_web():
    from burrow import modes
    for q in ["what's the difference between an SSD and NVMe", "What's the difference between git pull and git fetch?",
              "how do i boil an egg so the yolk is still a little runny", "make it for 8 people", "simpler",
              "Explain how a heat pump works", "is it bad to sleep with a fan on"]:
        assert not modes.might_need_web(q, False), q
    for q in ["What's a good pizza place near me?", "what's the sales tax in texas", "How do I register a block in NeoForge?",
              "What tire pressure should a 2020 Honda Civic have?", "Are there any good deals on 4K TVs right now?"]:
        assert modes.might_need_web(q, False), q


def test_bigger_memory_only_while_the_model_stays_on_the_card(monkeypatch):
    from burrow import llm, selfcheck, startup
    from burrow.vram import swapper
    loads = []
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "ready", "ctx": 4096, "model_id": "m1"})
    monkeypatch.setattr(startup, "pick", lambda: ({"id": "m1"}, 16384, None))

    async def load_chat(mid, ctx, layers, force):
        loads.append((mid, ctx))
        return {}
    monkeypatch.setattr(swapper, "load_chat", load_chat)
    # 16K would move experts into RAM; the card fits 8K
    monkeypatch.setattr(llm.manager, "plan", lambda m, c: {"level": "too_big", "auto": {"ctx": 8192}})
    asyncio.run(selfcheck.roomy_chat())
    assert loads == [("m1", 8192)]
    loads.clear()
    monkeypatch.setattr(llm.manager, "plan", lambda m, c: {"level": "too_big", "auto": {"ctx": 4096}})
    assert "left it" in asyncio.run(selfcheck.roomy_chat()) and not loads


def test_speed_alarm_says_when_the_setup_changed():
    from burrow import speedwatch
    a = speedwatch.setup_of({"ctx": 4096, "cpu_moe": 0, "gpu_layers": -1})
    b = speedwatch.setup_of({"ctx": 16384, "cpu_moe": 6, "gpu_layers": -1})
    assert "normal RAM" in speedwatch.setup_change(a, b)
    assert speedwatch.setup_change(a, a) == ""


def test_goal_waits_for_a_model_that_is_loading(monkeypatch):
    from burrow import goals, llm
    from burrow.vram import swapper
    states = iter(["loading", "loading", "ready"])
    cur = {"s": "loading"}

    def status():
        return {"state": cur["s"]}
    monkeypatch.setattr(llm.manager, "status", status)
    monkeypatch.setattr(swapper, "swapped_out", None, raising=False)
    real_sleep = asyncio.sleep

    async def fast_sleep(_):
        cur["s"] = next(states)
        await real_sleep(0)
    monkeypatch.setattr(goals.asyncio, "sleep", fast_sleep)
    asyncio.run(goals._ensure_model())  # no error: it waited for the load to finish


def test_block_faces_and_cube():
    from burrow import designer
    n = 16
    side = [[(60, 160, 40, 255) if y < 4 else (110, 75, 40, 255) for x in range(n)] for y in range(n)]
    d = {"id": "0123456789abcdef", "kind": "texture", "tex_kind": "block", "size": n,
         "grid": [[list(c) for c in r] for r in side]}
    f = designer.faces_of(d)
    assert f["top"][5][5][:3] == (60, 160, 40) and f["bottom"][5][5][:3] == (110, 75, 40)
    notes = designer.apply_ops(d, [{"op": "face", "face": "top"},
                                   {"op": "rect", "x": 0, "y": 0, "w": 16, "h": 16, "c": "#44aa22", "filled": True}])
    assert not notes and d["faces"]["top"][0][0][:3] == [68, 170, 34] and d["grid"][10][0][:3] == [110, 75, 40]
    im = designer.render_cube(designer.faces_of(d), 256)
    assert im.getpixel((128, 60))[3] == 255 and im.getpixel((2, 2))[3] == 0
    item = {**d, "tex_kind": "item"}
    assert designer.apply_ops(item, [{"op": "face", "face": "top"}])  # items have no faces


def test_near_me_asks_for_the_town():
    from burrow import helpful, selfcheck
    assert helpful.near_me_no_place("What's a good pizza place near me?")
    assert not helpful.near_me_no_place("good pizza near me", ["I live in Austin"])
    assert not helpful.near_me_no_place("pizza near me 78701")
    assert selfcheck.route_of("What's a good pizza place near me?")["web"] == "off"


def test_length_check_skips_sources_and_buttons_read_the_answer():
    from burrow import feel, selfcheck
    reply = "Short answer here.\n\nChecked: [1]\n\nSources:\n[1] A long title - https://example.com/a/b/c\n"
    assert selfcheck.body_words(reply) == 3
    assert "http" not in feel._for_steps(reply) and "Short answer" in feel._for_steps(reply)


def test_seventh_check_story_buttons_and_bold_steps():
    """v0.90.4: no "Draw this scene from the story" under TV deals; bold-led paragraphs count as steps."""
    from burrow import feel, selfcheck
    assert feel.fit_steps(["Draw this scene from the story", "Compare 65-inch models"], "USER: tv deals") == \
        ["Compare 65-inch models"]
    assert feel.fit_steps(["Write the next chapter"], "USER: tell me a story about a fox") == ["Write the next chapter"]
    reply = "**Make a trap.** Fill a cup.\n\n**Find the source.** Check fruit.\n\n**Clean up.** Wipe counters."
    assert selfcheck.check(["steps"], {"reply": reply}, {"id": "x"})["steps"]["ok"]


def test_eighth_check_offer_buttons_and_page_steps():
    """v0.90.5: a sourced answer always gets a next-step button; steps inside a page count."""
    from burrow import feel, selfcheck
    assert feel.offer_steps("Deals.\n\nWant me to narrow these down by size?\n\nSources:\n[1] a - https://a") == \
        ["Narrow these down by size"]
    assert feel.offer_steps("Fares.\n\nSources:\n[1] a - https://a") == ["Search again with different wording"]
    page = '<artifact id="t" type="html"><ol><li>Cook</li><li>Chop</li><li>Serve</li></ol></artifact>'
    assert selfcheck.check(["steps"], {"reply": page}, {"id": "x"})["steps"]["ok"]


def test_ninth_check_retired_cases_and_follow_on_search():
    """v0.90.6: steady cases are retired (spot-checked), new scenarios run; "what about X" after a sourced answer
    searches again."""
    from burrow import selfcheck, websearch
    active, every = selfcheck.bank(), selfcheck.bank(True)
    assert len(every) > len(active) >= 50 and not any(c.get("retired") for c in active)
    spots = selfcheck.spot_checks()
    assert len(spots) == selfcheck.SPOT_CHECK and all(c.get("retired") for c in spots)
    assert {"tricky", "pushback", "pick", "plan"} <= {c["cat"] for c in active}
    recent = [{"role": "user", "content": "Look up reviews for the Ninja Creami"},
              {"role": "assistant", "content": "Good.\n\nSources:\n[1] a - https://a"}]
    assert "Ninja Creami" in websearch.follow_on("what about the deluxe one", recent)
    assert websearch.follow_on("what about the deluxe one", recent[:1] + [{"role": "assistant", "content": "Hi"}]) == ""


def test_tenth_check_no_needless_search_pushback_and_no_goal_for_plans():
    """v0.90.8: well-known asks skip the web; a wrong correction gets a check-first note; plans aren't big goals."""
    from burrow import chatfirst, modes
    for q in ["How many r's are in the word strawberry?", "Is a tomato a fruit or a vegetable?",
              "Make me a weekly meal plan for a family of 4 on about $100", "how long does a cold usually last",
              "What's the 50/30/20 budget rule?", "I don't have brown sugar", "How many days until New Year's Day?",
              "I burned my hand on the stove, what should I do right now?"]:
        assert not modes.might_need_web(q, False), q
    for q in ["Give me the latest news on Artemis", "how much is a PS5 right now", "Make a NeoForge mod for Minecraft 26.1.2"]:
        assert modes.might_need_web(q, False), q
    assert modes.pushback("No, it's Sydney") and modes.pushback("that's wrong, my teacher said vegetable")
    assert not modes.pushback("No, I meant a cup of flour by weight") and not modes.pushback("Thanks!")
    assert "start_goal" not in (chatfirst.pick_tools("Make me a weekly meal plan for a family of 4") or [])
