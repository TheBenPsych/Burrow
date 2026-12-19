"""v0.96.0 batch 17 idea 5: web pages checked at phone and PC size."""
import asyncio

import pytest


def test_problem_lines():
    from burrow import pagecheck
    p = pagecheck.problems_of("phone", {"wide": 510, "past": ["div.hero"], "tiny": 4, "small_taps": 3, "broken": 1}, ["x is not defined"])
    assert "510 px wider" in p[0] and "div.hero" in p[0] and any("12 px" in x for x in p) and any("tap" in x for x in p)
    assert any("don't load" in x for x in p) and p[-1] == "Script error: x is not defined"
    assert pagecheck.problems_of("PC", {"wide": 0, "past": [], "tiny": 9, "small_taps": 9}, []) == []


def test_real_browser_finds_a_too_wide_page():
    from burrow import pagecheck
    bad = asyncio.run(pagecheck.check('<!doctype html><html><head><meta name="viewport" content="width=device-width">'
                                      '</head><body><div style="width:900px">wide</div>'
                                      '<script>missing()</script></body></html>'))
    if not bad.get("ran"):
        pytest.skip("no browser here: " + bad.get("error", ""))
    assert any("wider than the screen" in p for p in bad["problems"]) and any("Script error" in p for p in bad["problems"])
    good = asyncio.run(pagecheck.check('<!doctype html><html><head><meta name="viewport" content="width=device-width">'
                                       '</head><body><p style="font-size:16px">Hello</p></body></html>'))
    assert good["problems"] == []
    shrunk = asyncio.run(pagecheck.check("<p>no viewport line</p>"))
    assert "viewport line" in shrunk["problems"][0]


def test_three_looks_card():
    from burrow import chatfirst, db, flows
    conv = db.create_conversation("looks", None, "")
    out = asyncio.run(chatfirst._three_looks({"what": "a bakery site", "looks": [
        {"name": "Warm crust", "colors": ["#7a3e1d", "#f4e1c1", "#d98b3a"], "font": "Georgia", "feel": "cosy"},
        {"name": "Clean white", "colors": ["#ffffff", "#222222", "#e63946", "bad"], "font": "Inter", "feel": "modern"},
        {"name": "Night", "colors": ["#0b132b", "#5bc0be"], "font": "Lexend", "feel": "bold"}]}, {"cid": conv["id"]}))
    assert "Don't write the page yet" in out
    f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
    v = flows.view(f)["choice"]
    assert v["kind"] == "looks" and len(v["options"]) == 3 and v["options"][0]["image"].startswith("data:image/svg+xml")
    r = asyncio.run(chatfirst.act_choice(f, 1))
    assert 'Use the look "Clean white"' in r["send"] and "#e63946" in r["send"] and "bad" not in r["send"]
    db.set_setting("three_looks", False)
    assert "switched off" in asyncio.run(chatfirst._three_looks({"looks": []}, {"cid": conv["id"]}))
    db.set_setting("three_looks", True)


def test_cut_off_and_blank_pages_are_found():
    """v1.2.1 Ben's "calm piano loop" page came out as only its background."""
    from burrow import pagecheck
    cut = "<!DOCTYPE html><html><head><style>body{background:purple} .bar{width:4px;background:rgba(255,255,255"
    assert "stops partway" in pagecheck.cut_off(cut)
    assert "unfinished rule" in pagecheck.cut_off("<style>.a{color:red</style><p>hi</p>")
    assert pagecheck.cut_off("<!doctype html><html><body><p>Hi</p></body></html>") == ""
    r = asyncio.run(pagecheck.check(cut))
    assert r["ran"] and "stops partway" in r["problems"][0]  # found from the code, browser or not
    assert any("nothing but its background" in p for p in pagecheck.problems_of("PC", {"words": 0, "shown": 0}, []))
