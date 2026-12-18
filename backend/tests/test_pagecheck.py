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
