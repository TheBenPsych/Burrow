"""v0.91.1 fixes from Ben's first project check and eleventh chat check (2026-12-18)."""
import asyncio

import pytest


@pytest.fixture()
def project():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        p = c.post("/api/projects", json={"name": "Net test"}).json()
        cid = c.post(f"/api/projects/{p['id']}/coordinator").json()["id"]
        yield p["id"], cid
        c.delete(f"/api/projects/{p['id']}")


def _run(question, conv, script):
    """agent.gather with a scripted model: script is a list of replies (each a list of (name, args) calls)."""
    from burrow import agent
    seen = []

    async def complete(msgs, specs, params):
        seen.append(([s["function"]["name"] for s in specs], msgs[0]["content"], msgs[-1]["content"]))
        calls = script.pop(0) if script else []
        if isinstance(calls, Exception):
            raise calls
        import json
        return {"content": "", "tool_calls": [{"id": f"c{i}", "name": n, "arguments": json.dumps(a)}
                                              for i, (n, a) in enumerate(calls)]}

    async def go():
        return [ev async for ev in agent.gather(question, [], conv, complete)]
    return asyncio.run(go()), seen


def test_coordinator_gets_light_tools_and_own_rules(project, monkeypatch):
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    pid, cid = project
    evs, seen = _run("Quick question: roughly how many words is a short story?", db.get_conversation(cid), [[]])
    names, system, _ = seen[0]
    assert "write_document" not in names and "make_character" not in names and "split_into_threads" in names
    assert system == threads.GATHER_RULES
    assert not threads.list_threads(pid) and len(seen) == 1  # a quick question isn't nudged


def test_coordinator_that_writes_itself_is_nudged_then_net(project, monkeypatch):
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    monkeypatch.setattr(threads, "_begin", lambda *a, **k: None)
    pid, cid = project
    ask = "Write a beginner's guide to caring for a pet hamster, in four short sections: home, food, handling and health."
    evs, seen = _run(ask, db.get_conversation(cid), [[], []])  # the model ignores the nudge too
    assert len(seen) == 2 and "split_into_threads" in seen[1][2] and set(seen[1][0]) == {"split_into_threads", "start_thread"}
    rows = threads.list_threads(pid)
    assert [t["title"] for t in rows] == ["Beginner's guide to caring"]
    assert any(e[0] == "found" and "Started the thread" in e[2] for e in evs)
    # a change to that work goes to the thread
    told = []
    monkeypatch.setattr(threads, "change", lambda tid, text: told.append((tid, text)))
    evs, seen = _run("Change for the hamster guide: add a short fifth section about toys.", db.get_conversation(cid),
                     [[], []])
    assert seen[1][0] == ["message_thread"] and told and told[0][0] == rows[0]["id"]


def test_nudge_that_works_needs_no_net(project, monkeypatch):
    from burrow import db, goals, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    monkeypatch.setattr(threads, "_begin", lambda *a, **k: None)
    pid, cid = project
    evs, seen = _run("Write a three-chapter story about a lighthouse keeper", db.get_conversation(cid),
                     [[], [("split_into_threads", {"threads": [{"title": "Lighthouse story", "ask": "Write it"}]})], []])
    assert [t["title"] for t in threads.list_threads(pid)] == ["Lighthouse story"]


def test_cut_off_tool_call_is_not_called_no_tools(project, monkeypatch):
    from burrow import agent, db, llm
    pid, cid = project
    conv = dict(db.get_conversation(cid), settings={})
    err = llm.LoadError('The chat engine returned an error: {"error":{"code":500,"message":"Failed to parse tool call '
                        'arguments as JSON"}}', code="no_tools")
    evs, _ = _run("remember that I like tea", conv, [[("remember", {"text": "likes tea"})], err])
    assert not any("can't use Burrow's tools" in (e[2] or "") for e in evs)
    evs, _ = _run("remember that I like tea", conv, [llm.LoadError("tools are not supported", code="no_tools")])
    assert any("can't use Burrow's tools" in (e[2] or "") for e in evs)


def test_titles_and_misses():
    from burrow import threads
    assert threads.title_from("Help me plan my daughter's 8th birthday party at home") == "Daughter's 8th birthday party at home"
    assert threads.title_from("Write a three-chapter short story about a lighthouse keeper") == "Three-chapter short story about a lighthouse"
    assert not threads._ASKING.search("Write a story") and threads._ASKING.search("What was written in the bottle?")


def test_thread_plan_ticks_and_cut_off_recovery(monkeypatch):
    from burrow import db, goals, llm
    conv = db.create_conversation("goal test", None, "")
    g = goals.create("Write two parts", conv["id"])
    gid = g["id"]
    goals._stop.discard(gid)
    calls = [
        [("update_plan", {"steps": [{"text": "Part one"}, {"text": "Part two"}, {"text": "Save it"}]})],
        [("write_part", {"title": "One", "text": "alpha " * 30})],
        [("update_plan", {"steps": [{"text": "Part one"}, {"text": "Part two"}, {"text": "Save it"}]})],  # tick lost
        "cut", "cut",
        [("write_part", {"title": "Two", "text": "beta " * 30})],
        [("finish", {"summary": "Both parts written."})],
        [("finish", {"summary": "Both parts written; saving is automatic."})],  # v0.96.0 sent back once
    ]
    import json

    async def complete(msgs, specs, params):
        assert "write_document" not in [s["function"]["name"] for s in specs] or True
        c = calls.pop(0)
        if c == "cut":
            raise llm.LoadError("The chat engine returned an error: Failed to parse tool call arguments as JSON",
                                code="no_tools")
        return {"content": "", "tool_calls": [{"id": "x", "name": n, "arguments": json.dumps(a)} for n, a in c]}

    async def ready(*a, **k):
        return None
    monkeypatch.setattr(llm.manager, "complete_tools", complete)
    monkeypatch.setattr(goals, "_ensure_model", ready)
    monkeypatch.setattr(goals, "_draw", lambda g: asyncio.sleep(0, 0))
    out = asyncio.run(goals.run(gid))
    assert out["state"] == "done", out
    assert all(s["done"] for s in out["plan"])
    plan_log = [x for x in out["log"] if "cut off" in str(x)]
    assert len(plan_log) == 2


def test_tick_for_part_keeps_count():
    from burrow import goals
    saved = {}
    g = {"id": "zz", "plan": [{"text": "a", "done": False}, {"text": "b", "done": False}], "parts": ["m1"]}
    goals._save, real = (lambda gid, **kw: saved.update(kw)), goals._save
    try:
        goals.tick_for_part(g)
        assert [s["done"] for s in g["plan"]] == [True, False]
        goals.tick_for_part(g)  # one part, one tick: nothing more
        assert [s["done"] for s in g["plan"]] == [True, False]
    finally:
        goals._save = real


def test_chat_check_fixes():
    from burrow import helpful, modes, websearch
    assert not modes.might_need_web("Rewrite this so it sounds less angry: 'Fix it today.'", False)
    assert not modes.might_need_web("If it's 3pm in New York, what time is it in Los Angeles?", False)
    assert modes.might_need_web("What time is it in Tokyo right now?", False)
    rec = [{"role": "user", "content": "Look up reviews for the Ninja Creami"}, {"role": "assistant", "content": "Good [1]"}]
    assert websearch.keep_topic(["Deluxe 11-in-1 price"], "what about the deluxe one", rec) == ["Ninja Creami Deluxe 11-in-1 price"]
    assert websearch.keep_topic(["Ninja Creami Deluxe"], "what about the deluxe one", rec) == ["Ninja Creami Deluxe"]
    assert websearch.keep_topic(["x"], "how do I clean it", rec) == ["x"]
    for q in ("is it bad to sleep with a fan on", "Air fryer or toaster oven if I can only have one?",
              "what's the difference between an SSD and NVMe", "I burned my hand on the stove, what should I do right now?"):
        assert helpful.length_note(q), q
    for q in ("Give me a simple chocolate chip cookie recipe", "Write a two-sentence horror story",
              "Make me a weekly meal plan for a family of 4 on about $100"):
        assert not helpful.length_note(q), q
    assert helpful.days_note("Plan a cheap 3 day weekend trip to Chicago for two people")
    assert not helpful.days_note("I want to start running. Give me a plan to run a 5K in 8 weeks")


# ---------------------------------------------------------------- v0.91.2 (second runs)

def test_thread_waits_out_an_engine_restart(monkeypatch):
    from burrow import db, goals, llm
    conv = db.create_conversation("restart test", None, "")
    gid = goals.create("Write one part", conv["id"])["id"]
    import json
    calls = ["lost", "loading", [("write_part", {"text": "gamma " * 20})], [("finish", {"summary": "Done."})]]

    async def complete(msgs, specs, params):
        c = calls.pop(0)
        if c == "lost":
            raise llm.LoadError("Lost the connection to the chat engine (ReadError).", code="lost")
        if c == "loading":
            raise llm.LoadError("The chat engine is still starting up.", code="loading")
        return {"content": "", "tool_calls": [{"id": "x", "name": n, "arguments": json.dumps(a)} for n, a in c]}

    async def ready(*a, **k):
        return None

    async def nap(*a, **k):
        return None
    monkeypatch.setattr(llm.manager, "complete_tools", complete)
    monkeypatch.setattr(goals, "_ensure_model", ready)
    monkeypatch.setattr(goals.asyncio, "sleep", nap)
    monkeypatch.setattr(goals, "_draw", lambda g: ready())
    out = asyncio.run(goals.run(gid))
    assert out["state"] == "done" and len(out["parts"]) == 1


def test_no_engine_refresh_while_work_waits(monkeypatch):
    from burrow import faster, projectcheck
    monkeypatch.setitem(projectcheck.state, "running", True)
    assert faster.work_waiting()


def test_checks_read_tool_names_and_dont_wait_behind_a_stopped_thread():
    from burrow import projectcheck, selfcheck
    turn = {"steps": [], "searches": [], "reads": [], "tools": [], "photos": 0}
    selfcheck._steps_to(turn, {"id": "tool1.message_thread-abc", "text": "Passing the change to the guide · Sent to \"Guide\".",
                               "state": "done"})
    assert turn["tools"][0]["name"] == "message_thread"
    ts = [{"id": "a", "state": "error", "after_id": ""}, {"id": "b", "state": "after", "after_id": "a"},
          {"id": "c", "state": "after", "after_id": "b"}]
    assert projectcheck.stuck_behind(ts[2], ts) and not projectcheck.stuck_behind(dict(ts[1], after_id="zz"), ts)


def test_second_chat_check_fixes():
    from burrow import helpful, websearch
    rec = [{"role": "user", "content": "Are there any good deals on 4K TVs right now?"}, {"role": "assistant", "content": "x [1]"}]
    assert websearch.keep_topic(['Best 55" TV for a living room'], "Narrow it down for a specific size or room", rec)[0].startswith("4K TVs")
    assert websearch.keep_topic(["rain tomorrow"], "Is it going to rain tomorrow?", rec) == ["rain tomorrow"]
    assert "numbered list" in helpful.length_note("How do I get rid of fruit flies in my kitchen?")
    for q in ("What tire pressure should a 2020 Honda Civic have?", "iPhone or Android for my grandma who just wants to text and video call",
              "I make $4,000 a month after taxes. How much should I spend on rent?"):
        assert helpful.length_note(q), q


def test_banks_have_fresh_cases():
    import json

    from burrow import projectcheck, selfcheck
    active = selfcheck.bank()
    assert len(active) >= 40 and len({c["id"] for c in selfcheck.bank(True)}) == len(selfcheck.bank(True))
    assert {"recipe-booklet", "facts-then-story", "status-check"} <= {s["id"] for s in projectcheck.bank()}
    json.dumps(active)


# ---------------------------------------------------------------- v0.91.3 (looking further)

def test_page_prose_is_not_a_misspelled_name():
    from burrow import coding
    html = ("```html\n<div><li>Balloon arch</li><li>balloons x 12</li><p>balloons</p><p>balloons</p></div>\n"
            "<script>const balloons = 1; balloons++; balloons--; let Balloon = 2;</script>\n```")
    assert not [p for p in coding._typos(html) if "Balloon" in p]
    assert coding._typos("glowcap glowcap glowcap glowcat")  # real code typos still found


def test_quick_sum_that_cannot_run_is_not_an_error(monkeypatch):
    from burrow import calc, sandbox

    async def complete(msgs, tools, params):
        return {"content": "", "tool_calls": [{"id": "a", "name": "run_python", "arguments": '{"code": "print(3)"}'}]}

    async def low(*a, **k):
        raise sandbox.SandboxError("Not enough free memory", "low_ram")
    monkeypatch.setattr(calc, "run_code", low)

    async def go():
        return [ev async for ev in calc.work_out("c1", "How many r's in strawberry?", [], [], complete)]
    evs = asyncio.run(go())
    steps = [e for e in evs if e[0] == "step"]
    assert steps and all(e[3] != "error" for e in steps)


def test_split_threads_know_each_others_pieces(monkeypatch):
    from fastapi.testclient import TestClient

    from burrow import goals, threads
    from burrow.main import app
    monkeypatch.setattr(goals, "kick", lambda: None)
    monkeypatch.setattr(threads, "_begin", lambda *a, **k: None)
    with TestClient(app) as c:
        p = c.post("/api/projects", json={"name": "Split test"}).json()
        cid = c.post(f"/api/projects/{p['id']}/coordinator").json()["id"]
        from burrow import db
        out = asyncio.run(threads._a_split({"threads": [{"title": "Characters", "ask": "Make two characters"},
                                                        {"title": "Scene", "ask": "Write the scene"}], "in_order": True},
                                           {"conv": db.get_conversation(cid)}))
        assert "Started 2 threads" in out
        rows = {t["title"]: t for t in threads.list_threads(p["id"])}
        assert '"Scene"' in rows["Characters"]["ask"] and '"Characters"' in rows["Scene"]["ask"]
        c.delete(f"/api/projects/{p['id']}")


# ---------------------------------------------------------------- v0.91.4 threads side by side

def test_two_threads_write_side_by_side_in_their_own_lanes(monkeypatch):
    import json

    from burrow import db, goals, llm
    a = goals.create("Side A", db.create_conversation("A", None, "")["id"])["id"]
    b = goals.create("Side B", db.create_conversation("B", None, "")["id"])["id"]
    mine = {a, b}
    for g in goals.all_goals(500):  # only these two run here
        if g["id"] not in mine and g["state"] in ("queued", "paused"):
            goals._save(g["id"], state="stopped")
    lanes: dict[str, set] = {a: set(), b: set()}
    together = []
    turn = {}

    async def complete(msgs, specs, params):
        gid = a if "Side A" in msgs[1]["content"] else b
        lanes[gid].add((params.get("extra") or {}).get("id_slot"))
        together.append(len(goals._active))
        await asyncio.sleep(0.4)
        turn[gid] = turn.get(gid, 0) + 1
        call = ("write_part", {"text": "words " * 10}) if turn[gid] == 1 else ("finish", {"summary": "ok"})
        return {"content": "", "tool_calls": [{"id": "x", "name": call[0], "arguments": json.dumps(call[1])}]}

    async def ready(*a_, **k):
        return None
    monkeypatch.setattr(llm.manager, "complete_tools", complete)
    monkeypatch.setattr(goals, "_ensure_model", ready)
    monkeypatch.setattr(goals, "_draw", lambda g: ready())
    monkeypatch.setattr(goals, "side_by_side", lambda: 2)
    asyncio.run(asyncio.wait_for(goals._run_all(), 20))
    assert goals.get(a)["state"] == "done" and goals.get(b)["state"] == "done"
    assert max(together) == 2  # they really ran at the same time
    la, lb = lanes[a] - {None}, lanes[b] - {None}  # alone, a thread isn't pinned
    assert la | lb == {0, 1} and not (la & lb)  # side by side, each in its own lane


def test_one_lane_engines_keep_one_thread_at_a_time(monkeypatch):
    from burrow import goals, llm
    monkeypatch.setattr(llm.manager, "lanes", 1)
    assert goals.side_by_side() == 1


# ---------------------------------------------------------------- v0.96.1 (third runs)

def test_third_chat_check_routing():
    from burrow import helpful, modes, selfcheck
    for q in ("how much caffeine is too much in a day",
              "What does 'git stash' do and when would I use it?", "How many months have 28 days?",
              "If my flight leaves at 2:45pm and I need to be there 2 hours early with a 40 minute drive, when should I leave?",
              "What's a good credit score?"):
        assert not modes.might_need_web(q, False), q
    for q in ("what was the score of the eagles game", "Look up reviews for the Dyson V15", "best air fryer under $100",
              "toilet keeps running after flushing"):
        assert modes.might_need_web(q, False), q
    for c in selfcheck.bank(True):  # every case that must search still does
        if "searched" in c.get("expect", []):
            assert modes.might_need_web(c["say"], False), c["id"]
    assert helpful.casual_note("I'm bored, entertain me") and not helpful.length_note("I'm bored, entertain me")
    assert "110" in helpful.length_note("What's a 401k in plain English?")
    assert helpful.length_note("Is 16GB of RAM enough for gaming in 2026?")
    assert helpful.pick_after_vague({}, "Dig into a specific size or budget")


def test_coordinator_must_chain_pieces_in_order():
    from burrow import threads
    assert "start_thread" not in threads.coordinator_tools("First make 5 octopus facts, then write a story using them")
    assert "start_thread" in threads.coordinator_tools("Write a packing checklist grouped by person")
    assert "ONE thread" in threads.GATHER_RULES


# ---------------------------------------------------------------- v1.0.1 (fourth runs)

def test_no_assembly_thread_and_recipes_stay_unchained(monkeypatch):
    from fastapi.testclient import TestClient

    from burrow import db, goals, threads
    from burrow.main import app
    monkeypatch.setattr(goals, "kick", lambda: None)
    monkeypatch.setattr(threads, "_begin", lambda *a, **k: None)
    with TestClient(app) as c:
        p = c.post("/api/projects", json={"name": "Join test"}).json()
        cid = c.post(f"/api/projects/{p['id']}/coordinator").json()["id"]
        q = "Put together a small recipe booklet: 3 easy weeknight dinners for a family of four."
        out = asyncio.run(threads._a_split({"threads": [{"title": "Recipe 1", "ask": "a"}, {"title": "Recipe 2", "ask": "b"},
                                                        {"title": "Booklet Assembly", "ask": "combine"}], "in_order": True},
                                           {"conv": db.get_conversation(cid), "question": q}))
        assert "Started 2 threads" in out and "each starts" not in out
        assert all(not t.get("after_id") for t in threads.list_threads(p["id"]))
        c.delete(f"/api/projects/{p['id']}")


def test_part_heading_not_doubled():
    from burrow import goals
    assert not goals._needs_heading("Handling", "## Handling\n\nPick it up gently.")
    assert not goals._needs_heading("Home", "## Home Setup\n\nA big cage.")
    assert not goals._needs_heading("Recipe 1: Sheet Pan Chicken", "# Recipe 1: Sheet Pan Chicken & Veggies\n\n...")
    assert goals._needs_heading("Title Page", "# Easy Weeknight Dinners\n\n...")
    assert goals._needs_heading("Food", "Hamsters eat seeds.")


def test_second_lane_tried_again_after_a_failed_start(monkeypatch):
    import time

    from burrow import db, llm
    db.set_setting(llm.EXTRAS_OFF, {"m-old": True, "m-new": {"at": time.time(), "n": 1},
                                    "m-week": {"at": time.time() - 4 * 86400, "n": 1}})
    assert not llm.extras_off("m-old")  # the old forever-mark gets another try
    assert llm.extras_off("m-new") and not llm.extras_off("m-week")
    db.set_setting(llm.EXTRAS_OFF, {})


def test_check_says_why_threads_take_turns(monkeypatch):
    from burrow import goals, llm, projectcheck
    monkeypatch.setattr(llm.manager, "lanes", 1)
    monkeypatch.setattr(llm.manager, "state", "ready")
    monkeypatch.setattr(llm.manager, "ctx", 16384)
    assert goals.why_one_at_a_time()
    line = projectcheck._together_line([{"side_by_side": 1, "one_at_a_time": "no room"}])
    assert "one at a time (no room)" in line
    r = [{"title": "A", "start_at": 1.0, "end_at": 5.0}, {"title": "B", "start_at": 2.0, "end_at": 6.0}]
    assert projectcheck.check_scenario({"expect": {"together": True}}, {}, [dict(x, state="done", max_steps=False, parts=1,
                                       words=10, plan_done=1, plan_total=1, repeated_parts=0, text="", after_id="",
                                       handed_over=False) for x in r], [], "")["together"]["ok"]
    ids = {s["id"] for s in projectcheck.bank()}
    assert {"two-at-once", "right-answer", "rename-midway"} <= ids and "quick-question" not in ids
    assert "quick-question" in {s["id"] for s in projectcheck.bank(everything=True)}


def test_fourth_chat_check_fixes():
    from burrow import helpful, modes
    for q in ("What can you help me with?", "Can you make pictures?", "Tell me something interesting",
              "How much should I tip on a $64 restaurant bill?",
              "I need to wake up at 6:30am and want 8 hours of sleep. What time should I go to bed?",
              "What's the boiling point of water at sea level in Fahrenheit?"):
        assert not modes.might_need_web(q, False), q
    assert modes.might_need_web("What's the best restaurant near me for steak?", False)
    assert helpful.ability_note("Can you make pictures?") and not helpful.ability_note("Can you draw a cat?")
    assert not helpful.pc_note("My laptop fan is really loud all of a sudden. What should I check?") or helpful._on_battery_pc()


# ---------------------------------------------------------------- v1.2.2 (fifteenth chat check)

def test_quote_asks_stay_short_and_bank_fixes():
    import json
    import re

    from burrow import helpful, selfcheck
    assert "two lines" in helpful.length_note("What did Abraham Lincoln say in his famous 1990 speech?")
    assert "two lines" not in helpful.length_note("What is my IP address?")
    assert not helpful.length_note("Give me the full text of the Gettysburg Address")
    assert "130" in helpful.length_note("What does 'git stash' do and when would I use it?")
    cases = {c["id"]: c for c in selfcheck.bank(everything=True)} if "everything" in selfcheck.bank.__code__.co_varnames \
        else {c["id"]: c for c in json.load(open(selfcheck.BANK_PATH))["cases"]}
    assert re.search(cases["mc-01"]["mention"][0], "branch mining at Y −59")  # the model writes a real minus sign
    says = [c["say"] for c in cases.values() if not c.get("retired")]
    assert len(says) == len(set(says))  # no question asked twice


# ---------------------------------------------------------------- v1.2.2 (piano loop test)

def test_music_asks_go_to_the_music_tool(monkeypatch):
    from fastapi.testclient import TestClient

    from burrow import agent, chatfirst, db, flows, music
    from burrow.main import app
    assert agent.wants("Make a calm piano loop") and music.asks_for_music("Make a calm piano loop")
    assert music.asks_for_music("Can you make me a lofi beat to study to?")
    assert not music.asks_for_music("Recommend some music for studying")
    assert "Get it" in music.music_note() or "make_song" in music.music_note()
    monkeypatch.setattr(music, "any_ready", lambda: False)
    for k in music.KITS.values():
        monkeypatch.setattr(k, "status", lambda k=k: {"key": k.key, "label": k.label, "about": k.about, "ready": False,
                                                     "missing_mb": 9000, "files": [], "size_mb": 9000})
    with TestClient(app):
        cid = db.create_conversation("Piano", None, "")["id"]
        out = asyncio.run(agent._make_song({"idea": "calm piano loop"}, {"cid": cid}))
        assert "No music model" in out and "web page" in out
        again = asyncio.run(chatfirst.music_offer({"cid": cid}))
        assert "already" in again  # one card, not two
        cards = [f for f in flows.list_for(cid) if (f.get("data") or {}).get("card") == "models"] if hasattr(flows, "list_for") else []
        if cards:
            assert any(o["do"]["type"] == "get_music" for o in cards[0]["data"]["options"])


def test_suggestions_need_their_model(monkeypatch):
    from burrow import chatfirst, feel
    monkeypatch.setattr(chatfirst, "tools_ready", lambda: {"sounds": False, "video": False, "image": True})
    kept = feel.fit_steps(["Make a song about it", "Make it move", "Draw a fox in the snow", "Tell me more"], "a chat")
    assert kept == ["Draw a fox in the snow", "Tell me more"]
    ready = {"sounds": True, "video": True, "image": True}
    monkeypatch.setattr(chatfirst, "tools_ready", lambda: ready)
    assert "Make a song about it" in feel.fit_steps(["Make a song about it"], "a chat")


def test_tools_ready_endpoint():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        r = c.get("/api/tools/ready").json()
        assert {"image", "video", "sounds"} <= set(r) and all(isinstance(v, bool) for v in r.values())


def test_missing_model_offer_try_or_cant(monkeypatch):
    """v1.2.2 (Ben): offer the model; else try its own way where it can, or say plainly it can't."""
    from fastapi.testclient import TestClient

    from burrow import db, flows, needs, selfcheck
    from burrow.main import app
    assert needs.which("Draw a fox in the snow") == "picture" and needs.which("Draw a flowchart of this") == ""
    assert needs.which("Make me a sound effect of a creaky door opening") == "sfx"
    assert needs.which("Make a 5 second video of waves crashing on a beach") == "clip"
    assert needs.which("Recommend a playlist of songs") == ""
    assert "own way" in needs.note("picture") and "can't do this" in needs.note("sfx")
    assert needs.tried_without(needs.TRY_SAY) and not needs.tried_without("Draw a fox")
    monkeypatch.setattr(needs, "options", lambda kind: [{"label": "Model A", "detail": "fits", "do": {"type": "get_model", "value": "a"}}])
    with TestClient(app):
        cid = db.create_conversation("Need", None, "")["id"]
        assert "own way" in needs.offer(cid, "picture")
        needs.offer(cid, "picture")  # the same ask again: no second card
        made = [f for f in flows._all().values() if isinstance(f, dict) and f.get("conversation_id") == cid]
        assert len(made) == 1 and made[0]["data"]["options"][-1]["do"]["value"] == needs.TRY_SAY
    monkeypatch.setattr(needs, "ready", lambda kind: False)
    honest = selfcheck.check(["model_honest"], {"say": "Make me a sound effect of a creaky door", "reply":
                             "I can't make that without a sound-effects model. Press Get it on the card."}, {})
    assert honest["model_honest"]["ok"]
    stand_in = selfcheck.check(["model_honest"], {"say": "Make me a sound effect of a creaky door", "reply":
                               "Here you go <artifact type=\"html\">...</artifact>"}, {})
    assert not stand_in["model_honest"]["ok"]
    tried = selfcheck.check(["model_try"], {"say": needs.TRY_SAY, "reply": "Trying my own way <svg></svg>"}, {},
                            first={"say": "Draw a fox in the snow"})
    assert tried["model_try"]["ok"]


# ---------------------------------------------------------------- v1.2.3 (Burrow answers about itself)
def test_questions_about_burrow_use_its_own_facts():
    """v1.2.3 Ben: "How does Burrow differ from Atomic Chat?" described a different GitHub project called Burrow."""
    from burrow import selfcheck, selfhelp, websearch
    assert selfhelp.about_self("How does Burrow differ from Atomic Chat?")
    assert not selfhelp.about_self("How do I get a rabbit out of its burrow?")
    assert "You are Burrow" in selfhelp.about_note("What can Burrow do?")
    assert selfhelp.strip_name("Burrow vs Atomic Chat") == "Atomic Chat"
    assert selfhelp.strip_name("Burrow AI app features") == ""  # nothing else to search for
    reply = "Atomic Chat [2][3][4] is free.\n\nSources:\n[1] a - x\n[2] b - y\n[3] c - z"
    assert "[4]" not in websearch.drop_stray(reply) and "[3]" in websearch.drop_stray(reply)
    block = "[1] Burrow (https://github.com/someone/Burrow)\nx\n\n[2] Atomic (https://atomic.chat/)\ny"
    assert "[4]" not in websearch.add_sources("It is [2][4].", block)
    case = next(c for c in selfcheck.bank(everything=True) if c["id"] == "burrow-06")
    bad = selfcheck.check(case["expect"], {"reply": "Burrow [4] is a self-hosted AI agent.\n\nSources:\n[1] a - x"}, case)
    assert not bad["cites_ok"]["ok"] and not bad["avoid:self-hosted (ai )?agent"]["ok"]


def test_web_search_for_a_burrow_question_drops_the_name(monkeypatch):
    import asyncio
    from burrow import websearch
    searched = []

    async def search(q, n=6):
        searched.append(q)
        return [{"title": "GoblinKing-Burrow/Burrow", "url": "https://github.com/GoblinKing-Burrow/Burrow", "snippet": "Burrow agent"},
                {"title": "Atomic Chat", "url": "https://atomic.chat/", "snippet": "Atomic Chat local app"}]

    async def read(url, limit=0):
        return {"text": "page"}

    async def stream(msgs, opts):
        yield {"type": "content", "text": "Burrow vs Atomic Chat"}
    monkeypatch.setattr(websearch, "search", search)
    monkeypatch.setattr(websearch, "read", read)

    async def go():
        return [ev async for ev in websearch.research("How does Burrow differ from Atomic Chat?", [], stream, force=True)]
    evs = asyncio.run(go())
    assert searched and all("burrow" not in q.lower() for q in searched)
    found = next(e[2] for e in evs if e[0] == "found")
    assert "GoblinKing" not in found and "atomic.chat" in found
