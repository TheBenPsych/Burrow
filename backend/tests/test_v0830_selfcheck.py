"""v0.83.0 Check chat answers: the everyday-questions bank, its routing (no model needed), the rule checks, and a
short run through the real chat with the fake engine."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


def test_bank_is_well_formed():
    from burrow import selfcheck
    cases = selfcheck.bank(True)
    assert len(cases) >= 100
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    known_rules = set(selfcheck.RULES)
    for c in cases:
        assert c["say"].strip() and c["cat"] and c.get("good"), c["id"]
        for spec in [c, *(c.get("then") or [])]:
            for r in spec.get("expect") or []:
                assert r in known_rules, (c["id"], r)
            for rx in [*(spec.get("mention") or []), *(spec.get("avoid") or []), *([spec["answer"]] if spec.get("answer") else [])]:
                re.compile(rx)
        for t in c.get("then") or []:
            assert ("say" in t) != ("press" in t), c["id"]
        assert set(c.get("route") or {}) <= {"web", "tools", "story", "code", "photos"}, c["id"]


def test_routes_match_the_bank(monkeypatch):
    """What Burrow's own code decides for each everyday question (search, tools, story, code), without a model.
    Cases marked "known" are tracked in docs/TODO.md and skipped here until their fix lands."""
    from burrow import helpful, selfcheck
    # a fresh Burrow: no characters of your own (other tests make one called Ivy, and "show me Ivy" draws her)
    monkeypatch.setattr(helpful.db, "list_characters", lambda *a, **k: [])
    wrong = {}
    fixed = []
    for c in selfcheck.bank(True):
        probs = selfcheck.route_problems(c)
        if c.get("known") and not probs and c.get("route"):
            fixed.append(c["id"])
        if probs and not c.get("known"):
            wrong[c["id"]] = probs
    assert not wrong, wrong
    print("route now right for known cases (remove 'known' if the fix is done):", fixed)


def turn(reply, **kw):
    return {"reply": reply, "searches": [], "pictures": [], "cards": [], "story": False, "error": "", **kw}


def test_rules_catch_what_ben_found():
    from burrow import selfcheck
    case = {"id": "x", "say": "Show me the Eiffel tower", "expect": []}
    # drew an AI picture for a real thing
    r = selfcheck.check(["no_picture"], turn('Here it is! <picture prompt="eiffel tower"/>'), case)
    assert not r["no_picture"]["ok"]
    # hedging / can't browse
    r = selfcheck.check(["no_cutoff", "no_hedge"], turn("As an AI, I don't have real-time access to the internet. "
                                                       "It's always best to consult the store."), case)
    assert not r["no_cutoff"]["ok"] and not r["no_hedge"]["ok"]
    # NHS for a US user
    assert not selfcheck.check(["us"], turn("You can get one free on the NHS at your GP."), case)["us"]["ok"]
    # stale date
    assert not selfcheck.check(["dated"], turn("As of 2024 the newest one is..."), case)["dated"]["ok"]
    # gave up after one search
    assert not selfcheck.check(["retried"], turn("x", searches=["headset"]), case)["retried"]["ok"]
    # a button that searched the literal word "again"
    first = {"say": "What's the newest graphics card from Nvidia?", "reply": "The RTX 5090 is the newest GeForce card."}
    bad = selfcheck.check(["carries_topic"], turn("…", searches=["again"]), case, first, {})
    good = selfcheck.check(["carries_topic"], turn("…", searches=["newest nvidia graphics card 2026"]), case, first, {})
    assert not bad["carries_topic"]["ok"] and good["carries_topic"]["ok"]
    # overrode the user's own word (RAV4 "bar")
    rav = {"id": "car", "say": "...", "mention": [r"\b(bar|crossbar|rail)s?\b"], "avoid": [r"\bspoiler\b"]}
    r = selfcheck.check([], turn("Your spoiler is probably loose."), rav)
    assert not r[r"mention:\b(bar|crossbar|rail)s?\b"]["ok"] and not r[r"avoid:\bspoiler\b"]["ok"]


def test_rules_pass_a_good_answer():
    from burrow import selfcheck
    case = {"id": "x", "say": "Are there any coupons for Home Depot right now?", "answer": r"\$5"}
    reply = ("Yes. Home Depot gives a $5 off coupon when you sign up for emails [1], and veterans get 10% off [2].\n\n"
             "1. Sign up at homedepot.com\n2. Check the Special Buy of the Day\n3. Ask about price matching\n\n"
             "Sources:\n[1] Home Depot coupons - https://www.homedepot.com/c/coupons\n[2] Military discount - "
             "https://www.homedepot.com/c/military")
    r = selfcheck.check(["searched", "sources", "dated", "us", "steps", "short", "no_cutoff", "no_hedge"],
                        turn(reply, searches=["home depot coupons december 2026"]), case)
    assert all(v["ok"] for v in r.values()), {k: v for k, v in r.items() if not v["ok"]}


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Checker-GGUF" / "checker-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        m = next(m for m in c.get("/api/models").json() if m["repo"] == "someone/Checker-GGUF")
        assert c.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
        yield c
        c.post("/api/models/unload")
    import shutil
    from burrow import db
    shutil.rmtree(config.LLM_DIR / "someone__Checker-GGUF", ignore_errors=True)
    db.delete_model(m["id"])


def test_a_run_writes_results_and_changes_nothing(client, monkeypatch):
    import asyncio

    from burrow import config, db, selfcheck
    cases = [{"id": "t-hello", "cat": "chat", "say": "hi there", "expect": ["no_search"], "good": "hello"},
             {"id": "t-char", "cat": "chat", "say": "Please make a character, a sea captain", "expect": [],
              "then": [{"say": "thanks", "expect": ["short"]}], "good": "pretends"}]
    monkeypatch.setattr(selfcheck, "bank", lambda everything=False: cases)
    before = {c["name"] for c in db.list_characters()}
    chats_before = len(db.list_conversations(include_incognito=True))
    r = client.post("/api/selfcheck/start", json={})
    assert r.status_code == 200
    for _ in range(200):
        st = client.get("/api/selfcheck").json()
        if not st["running"]:
            break
        asyncio.run(asyncio.sleep(0.05))
    assert st["done"] == 2 and not st["error"], st
    lines = [json.loads(x) for x in open(st["file"], encoding="utf-8")]
    assert [x["id"] for x in lines] == ["t-hello", "t-char"]
    assert lines[0]["turns"][0]["reply"] and lines[0]["checks"]["no_error"]["ok"]
    assert len(lines[1]["turns"]) == 2
    assert [t["name"] for t in lines[1]["turns"][0]["tools"]] == ["make_character"]
    assert "nothing was really changed" in lines[1]["turns"][0]["tools"][0]["result"]
    assert {c["name"] for c in db.list_characters()} == before  # the character tool only pretended
    assert len(db.list_conversations(include_incognito=True)) == chats_before  # test chats are gone
    assert (config.LOG_DIR / "selfcheck-latest.md").read_text(encoding="utf-8").startswith("# Burrow chat self-check")
    assert client.post("/api/selfcheck/stop").status_code == 200


def test_routing_fixes_from_the_bank():
    """v0.83.1: what the first CI routing check found."""
    from burrow import agent, coding, helpful, modes
    for t in ["what is 7 times 8", "how many ounces in a pound", "what can you do?",
              "Write a short text to my boss saying I'll be late today because of a flat tire",
              "Give me 5 name ideas for a golden retriever puppy"]:
        assert not modes.might_need_web(t, False), t
    assert modes.might_need_web("What is the price of gold today?", False)
    assert modes.might_need_web("write a summary of today's news", False)
    assert not agent.wants("Can you make this sound more professional: hey, we're late")
    assert agent.wants("make it move") and agent.wants("make this sound like a dragon roar")
    for t in ["what does this error mean: TypeError: 'NoneType' object is not subscriptable",
              "write a batch file that backs up my Documents folder", "fix this: for i in range(10) print(i)"]:
        assert coding.wants(t), t
    assert not coding.wants("Write a story about a hacker")
    assert helpful.show_real("Show me what the inside of a Tesla Model Y looks like") == "the inside of a Tesla Model Y"


def test_fixes_from_bens_first_full_check():
    """v0.83.2: the first full run on Ben's PC (Qwen4-35B-A3B): searches named "NEW queries:", sums looked up."""
    from burrow import helpful, modes, websearch
    assert websearch._queries("NEW queries:\nWhat is the formula for fuel use?") == ["What is the formula for fuel use?"]
    assert websearch._queries("NEW searches for 5 feet 9 inches in centimeters.") == ["5 feet 9 inches in centimeters"]
    assert websearch._queries("NEW\nnewest nvidia gpu") == ["newest nvidia gpu"]
    for t in ["What's 15% tip on $86.40?", "Convert 72 Fahrenheit to Celsius", "What's 5 feet 9 inches in centimeters?",
              "I make $22 an hour, about how much is that a year?",
              "My mortgage is $240,000 at 6.5% for 30 years. What's the monthly payment?",
              "If I drive 340 miles and my car gets 28 mpg, how much gas will I use and what will it cost at $3.15 a gallon?"]:
        assert modes.is_calculation(t) and not modes.might_need_web(t, False) and not helpful.asks_numbers(t), t
    assert helpful.asks_numbers("how much does a new set of tires cost for a 2019 rav4")
    assert modes.might_need_web("how much is 100 euros in dollars today", False)


def test_show_me_without_photos_never_draws(client, monkeypatch):
    """v0.83.2: Wikimedia unreachable used to mean an AI drawing of the Eiffel tower."""
    import asyncio

    from burrow import helpful, modes, selfcheck

    async def no_photos(what, n=4):
        raise RuntimeError("blocked")
    monkeypatch.setattr(helpful, "find_photos", no_photos)
    monkeypatch.setattr(modes, "web_auto_allowed", lambda: True)
    res = asyncio.run(selfcheck.run_case({"id": "t-show", "cat": "show_me", "say": "Show me the Eiffel tower",
                                          "expect": ["no_picture"], "good": ""}))
    t = res["turns"][0]
    assert any(s["id"] == "photos" and "No real photos found (blocked)" in s["text"] for s in t["steps"]), t["steps"]
    assert "<picture" not in t["reply"]


def test_fixes_from_judging_the_full_answers():
    """v0.83.3: what reading every answer of Ben's first full check found."""
    from burrow import agent, feel, helpful, modes, websearch
    # a bad query's Excel help pages were read first and cited under a RAV4 answer
    hits = [{"title": "Create, load, or edit a query in Excel (Power Query)", "snippet": "", "url": "a"},
            {"title": "How to fix a rattling roof rack crossbar on a RAV4", "snippet": "", "url": "b"}]
    assert [h["url"] for h in websearch.rank(hits, "My 2018 RAV4 has a bar on the roof that rattles")] == ["b"]
    block = "WEB RESULTS\n[1] Manage queries (Power Query) (https://support.microsoft.com/x)\nsnip"
    assert websearch.add_sources("Use Win + Shift + S.", block, "How do I take a screenshot on Windows 11?") == \
        "Use Win + Shift + S."
    # sources numbered 1, 2 in the order cited
    out = websearch.renumber("About $47k [8], see also [7].\n\n**Sources:**\n[7] B - x\n[8] C - y")
    assert out.startswith("About $47k [1], see also [2].") and out.endswith("[1] C - y\n[2] B - x")
    # a raw tool call as the whole reply
    assert helpful.strip_tool_calls("<tool_call>\n<function=web_search>\nx\n</function>\n</tool_call>\n\n**Sources**\n[1] j") \
        == helpful.NO_ANSWER
    # "Make it move" under a list of TV deals
    assert feel.fit_steps(["Make it move", "Compare the TCL models"], "USER: tv deals\n\nASSISTANT: ...") == \
        ["Compare the TCL models"]
    assert agent.wants("write a batch file that backs up my Documents folder to D:\\Backup") is False
    assert not modes.might_need_web("Generate an image of a dragon flying over a castle", False)
    assert not modes.might_need_web("what's today's date?", False)
    assert websearch.ua_for("en.wikipedia.org") == websearch.BOT_UA and websearch.ua_for("example.com") == websearch.UA


def test_fixes_from_bens_second_check(monkeypatch):
    """v0.83.4: news, prices and deals got no search (label-only helper output, or NONE), and a reply that was a raw
    web search call said the search "didn't finish"."""
    import asyncio

    from burrow import agent, helpful, modes, selfcheck, websearch
    searched = []

    async def fake_search(q, n):
        searched.append(q)
        return [{"title": "Apple iPhone news", "url": "https://example.com/a", "snippet": "new iPhone"}]

    async def fake_read(url, limit=4500):
        return {"text": "page"}
    monkeypatch.setattr(websearch, "search", fake_search)
    monkeypatch.setattr(websearch, "read", fake_read)

    def run(said, question, recent=(), **kw):
        async def stream(msgs, opts):
            yield {"type": "content", "text": said}

        async def go():
            return [ev async for ev in websearch.research(question, list(recent), stream, **kw)]
        searched.clear()
        return asyncio.new_event_loop().run_until_complete(go())

    # the helper wrote only a label: the question itself is searched
    assert run("NEW queries:", "Is there a new iPhone coming out soon?", auto=True)[-1][0] == "found"
    assert searched and "iphone" in searched[0].lower()
    # the helper said NONE to a plainly current question: still searched
    run("NONE", "how much is bitcoin worth right now", auto=True)
    assert searched
    # ...but NONE stays NONE for a sum or a how-to
    run("NONE", "What's 15% tip on $86.40?", auto=True)
    run("NONE", "Explain how a heat pump works", auto=True)
    assert not searched
    # "are you sure? check online" checks the earlier question, not its own words
    run("NONE", "are you sure? check online", [{"role": "user", "content": "Who is the current CEO of OpenAI?"},
                                                {"role": "assistant", "content": "Sam Altman."}], force=True)
    assert searched and "openai" in searched[0].lower() and "sure" not in searched[0].lower()
    # the place is said before "reply NONE", not after it
    assert websearch.QUERY_PROMPT.index("{where}") < websearch.QUERY_PROMPT.index("reply with exactly: NONE")
    # a reply that is only a web search call: Burrow runs that search
    call = "<tool_call>\n<function=web_search>\n<parameter=query>\nUS passport renewal cost\n</parameter>\n</function>\n</tool_call>"
    assert helpful.search_call(call) == "US passport renewal cost"
    assert helpful.search_call("<tool_call><function=run_command><parameter=command>dir</parameter></function></tool_call>") == ""
    assert helpful.search_call("A normal answer.") == ""
    assert "didn't finish" not in helpful.NO_ANSWER
    # the chat's own search tool numbers its results, so the reply gets Sources; the check counts it as a search
    out = asyncio.new_event_loop().run_until_complete(agent._search_web({"query": "cowboys eagles"}, {}))
    assert websearch.has_hits(out)
    turn = {"steps": [], "searches": [], "reads": [], "tools": []}
    selfcheck._steps_to(turn, {"id": "tool0-x", "text": "Searching the web: [1] Game recap", "state": "done"})
    assert turn["searches"] == ["(search tool)"]
    assert modes.current_facts("who won the game last night") and not modes.current_facts("write a text to my boss today")


def test_fixes_from_bens_third_check(monkeypatch):
    """v0.83.6: no buttons when the helper numbered them, "my internet" read as "search the internet", "current CEO"
    not searched, and "What graphics card do I have?" with no answer."""
    from burrow import feel, gpu, helpful, host, modes
    assert feel.parse_steps("1. Compare the TCL models\n2) **Find OLED deals**") == ["Compare the TCL models", "Find OLED deals"]
    assert feel.parse_steps("Compare the TCL models\nFind OLED deals") == ["Compare the TCL models", "Find OLED deals"]
    assert feel.parse_steps("- Compare TCL") == ["Compare TCL"]
    assert not modes.might_need_web("Write a complaint email to Comcast about my internet going out every night", False)
    assert modes.asked_for_web("look it up on the internet")
    assert modes.current_facts("Who is the current CEO of OpenAI?")
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": True, "name": "NVIDIA GeForce RTX 3090",
                                                         "total_mb": 24576})
    monkeypatch.setattr(host, "meminfo_mb", lambda: (32768, 11264))
    note = helpful.pc_note("What graphics card do I have?")
    assert "RTX 3090" in note and "24 GB" in note and "32 GB of RAM" in note
    assert helpful.pc_note("Can my PC run Cyberpunk 2077?")
    assert not helpful.pc_note("tell me a story about a dragon")


def test_named_versions_and_game_looks(monkeypatch):
    """v0.84.1: a friend's NeoForge mod for Minecraft 26.1.2 got "you mean 1.21.x, right?" and three questions; Ben's
    "Show me the texture for a Minecraft grass block" got grey Commons photos and started making a texture."""
    import asyncio

    from burrow import chatfirst, coder, coding, helpful, selfcheck, smarts
    monkeypatch.setattr(helpful.db, "list_characters", lambda: [])
    assert coding.named_mc("make a neoforge block mod for minecraft 26.1.2 with these png files") == "26.1.2"
    assert coding.named_mc("Fabric 1.21.4 mod that adds a ruby") == "1.21.4"
    assert coding.named_mc("make me a minecraft mod") == ""
    assert "never ask whether they meant an older one" in coding.RULES
    assert "Never ask if they meant an older version" in smarts.CORE

    # the starter for the version the user named, when NeoForge has one
    class R:
        status_code = 200

        def json(self):
            return [{"name": f"MDK-{v}-ModDevGradle", "clone_url": f"https://github.com/NeoForgeMDKs/MDK-{v}-ModDevGradle.git"}
                    for v in ("26.1.2", "26.2", "1.21.10")]

    class C:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, *a, **k): return R()
    monkeypatch.setattr(coder.httpx, "AsyncClient", C)
    assert asyncio.run(coder._newest_neoforge("26.1.2")).endswith("MDK-26.1.2-ModDevGradle.git")
    assert asyncio.run(coder._newest_neoforge()).endswith("MDK-26.2-ModDevGradle.git")
    assert asyncio.run(coder._newest_neoforge("1.21.10")).endswith("MDK-1.21.10-ModDevGradle.git")

    text = "Show me the texture for a Minecraft grass block"
    assert helpful.show_real(text) == "" and helpful.show_digital(text)
    assert "page_job" not in (chatfirst.pick_tools(text) or ["page_job"])
    assert "page_job" in chatfirst.pick_tools("make a texture for a grass block")
    assert helpful.show_real("Show me the Eiffel tower") and not helpful.show_digital("Show me the Eiffel tower")
    turn = {"tools": [{"name": "page_job", "result": "x"}], "photos": 4, "reply": "ok"}
    got = selfcheck.check(["no_job", "no_photos"], turn, {"id": "x"})
    assert not got["no_job"]["ok"] and not got["no_photos"]["ok"]


def test_starter_never_newer_than_the_users_version(monkeypatch):
    """v0.84.1 (Ben): Minecraft 26.1.2 got NeoForge's 26.4 beta kit and the reply asked which one he was building on,
    then promised to "start a cleanup thread"."""
    import asyncio

    from burrow import coder, smarts

    def kits(*names):
        class R:
            status_code = 200

            def json(self):
                return [{"name": f"MDK-{v}-ModDevGradle", "clone_url": f"https://x/MDK-{v}.git"} for v in names]

        class C:
            def __init__(self, *a, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def get(self, *a, **k): return R()
        monkeypatch.setattr(coder.httpx, "AsyncClient", C)

    kits("26.4", "26.1", "26.1.1", "1.21.10")
    assert asyncio.run(coder._newest_neoforge("26.1.2")) == "https://x/MDK-26.1.1.git"  # same line, at or below
    kits("26.4", "1.21.10")
    assert asyncio.run(coder._newest_neoforge("26.1.2")) == "https://x/MDK-1.21.10.git"  # never newer than theirs
    assert asyncio.run(coder._newest_neoforge()) == "https://x/MDK-26.4.git"
    assert "I'll start a thread" in smarts.CORE


def test_fixes_from_bens_fifth_check(monkeypatch):
    """v0.88.3: the run's chat model had 4K of memory (5 answers failed), the Christmas answer was fixed to Dec 8,
    and the design sheet was too small to read in a chat card."""
    import asyncio
    import datetime

    from burrow import designer, llm, selfcheck, startup
    want = (datetime.date(datetime.date.today().year, 12, 25) - datetime.date.today()).days
    if want >= 0:
        got = selfcheck.check([], {"reply": f"There are {want} days until Christmas."}, {"id": "x"},
                              spec={"answer": "\\b{days_to_christmas}\\b"})
        assert got["answer"]["ok"]
    # a chat model squeezed to 4K is loaded again at its usual size before the run
    loads = []
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "ready", "ctx": 4096, "model_id": "m1"})
    monkeypatch.setattr(startup, "pick", lambda: ({"id": "m1"}, 16384, None))

    async def load_chat(mid, ctx, layers, force):
        loads.append((mid, ctx))
        return {}
    from burrow.vram import swapper
    monkeypatch.setattr(swapper, "load_chat", load_chat)
    monkeypatch.setattr(selfcheck, "on_card_ctx", lambda model, want: want)
    assert "4K" in asyncio.run(selfcheck.roomy_chat()) and loads == [("m1", 16384)]
    text = selfcheck.summary([{"id": "a", "passed": 1, "total": 1, "checks": {}, "ctx": 4096, "turns": [{"secs": 1}]}], "m", 0)
    assert "chat memory 4K" in text and "only 4K" in text
    # the sheet: two columns for four versions, clean pixels
    g = [[(10, 200, 10, 255)] * 16 for _ in range(16)]
    kids = {f"k{i}": {"id": f"k{i}", "kind": "texture", "name": f"Grass: v{i}", "state": "done", "grid": g, "size": 16}
            for i in range(4)}
    monkeypatch.setattr(designer, "load", lambda cid: kids[cid])
    monkeypatch.setattr(designer, "grid_of", lambda k: k["grid"])
    im = designer.sheet_image({"name": "Grass", "children": list(kids), "count": 4})
    assert im.size[0] < 700 and im.size[1] > 700
    assert designer.render_texture(g, 256, lines=False).getpixel((16, 16)) == (10, 200, 10, 255)
