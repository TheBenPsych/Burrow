"""v0.96.0 batch 17 ideas 8, 9, 11, 12, 14: time limits, telling a running goal more, no repeat look-ups, proof for
"done", and rules for each kind of action."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _fake(monkeypatch, calls, seen=None):
    from burrow import goals, llm

    async def complete(msgs, specs, params):
        if seen is not None:
            seen.append([m.get("content") for m in msgs])
        c = calls.pop(0) if calls else [("finish", {"summary": "Out of script."})]
        return {"content": "", "tool_calls": [{"id": f"x{len(calls)}", "name": n, "arguments": json.dumps(a)}
                                              for n, a in c]}

    async def ready(*a, **k):
        return None
    monkeypatch.setattr(llm.manager, "complete_tools", complete)
    monkeypatch.setattr(goals, "_ensure_model", ready)
    monkeypatch.setattr(goals, "_draw", lambda g: asyncio.sleep(0, 0))


def test_time_limit_is_read_from_the_goal():
    from burrow import goals
    assert goals.minutes_in("Write chapters, keep at it for 2 hours") == 120
    assert goals.minutes_in("work on it for 45 minutes") == 45
    assert goals.minutes_in("spend half an hour on it") == 30
    assert goals.minutes_in("for an hour") == 60
    assert goals.minutes_in("a 10-chapter story") == 0
    assert goals.minutes_in("for 99 hours") == goals.MAX_MINUTES


def test_goal_wraps_up_when_time_is_up(monkeypatch):
    from burrow import db, goals
    conv = db.create_conversation("limit", None, "")
    g = goals.create("Write parts for 30 minutes", conv["id"])
    assert g["extra"]["minutes"] == 30
    goals._save(g["id"], extra={"minutes": 30, "used": 30 * 60 + 1})  # the time is already used up
    seen: list = []
    _fake(monkeypatch, [[("write_part", {"text": "last bit " * 10})], [("write_part", {"text": "more " * 5})],
                        [("write_part", {"text": "more " * 5})], [("write_part", {"text": "more " * 5})]], seen)
    out = asyncio.run(goals.run(g["id"]))
    assert out["state"] == "done" and "time limit" in out["summary"]
    assert any("time limit is up" in str(c) for c in seen[0])


def test_finish_with_open_steps_is_sent_back_once_and_proof_is_shown(monkeypatch):
    from burrow import db, goals
    conv = db.create_conversation("proof", None, "")
    gid = goals.create("Two parts", conv["id"])["id"]
    _fake(monkeypatch, [
        [("update_plan", {"steps": [{"text": "Part one"}, {"text": "Part two"}]})],
        [("write_part", {"title": "One", "text": "alpha " * 40})],
        [("finish", {"summary": "Done early."})],
        [("write_part", {"title": "Two", "text": "beta " * 20})],
        [("finish", {"summary": "Both parts written."})],
    ])
    out = asyncio.run(goals.run(gid))
    assert out["state"] == "done" and out["summary"] == "Both parts written."
    assert any("sent back once" in x["text"] for x in out["log"])
    last = db.list_messages(conv["id"])[-1]["content"]
    assert "Part one: wrote One (40 words)" in last and "Part two: wrote Two (20 words)" in last


def test_same_look_up_is_not_done_twice(monkeypatch):
    from burrow import agent, db, goals
    conv = db.create_conversation("lookup", None, "")
    gid = goals.create("Find facts", conv["id"])["id"]
    ran = []

    async def search(args, ctx):
        ran.append(args)
        return "Result: owls sleep by day"
    monkeypatch.setitem(agent.ACTIONS, "search_web", {**agent.ACTIONS["search_web"], "fn": search})
    _fake(monkeypatch, [[("search_web", {"query": "Owls"})], [("search_web", {"query": "owls"})],
                        [("finish", {"summary": "ok"})]])
    out = asyncio.run(goals.run(gid))
    assert len(ran) == 1 and any("repeat look-up" in x["text"] for x in out["log"])
    notes = goals.work_notes(out)["content"]
    assert "owls sleep by day" in notes


def test_tell_a_running_goal_more(client, monkeypatch):
    from burrow import db, goals
    conv = db.create_conversation("tell", None, "")
    gid = goals.create("Write a story", conv["id"])["id"]
    goals._save(gid, state="running")
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Make the hero a fox"})
    assert "passed this to the big goal" in r.text
    assert goals._told(gid) == ["New instruction from the user: Make the hero a fox"]
    assert client.post(f"/api/goals/{gid}/tell", json={"text": "And add a map"}).status_code == 200
    assert goals._told(gid)[0].endswith("And add a map")
    goals._save(gid, state="stopped")


def test_rules_for_each_kind_of_action(client):
    from burrow import agent
    client.put("/api/assistant", json={"ask_level": "big", "rules": {"web": "", "make": "", "code": ""}})
    assert not agent.needs_ok("search_web") and not agent.needs_ok("make_character") and agent.needs_ok("make_tool")
    r = client.put("/api/assistant", json={"rules": {"web": "ask", "code": "do", "bogus": "ask", "make": "nope"}}).json()
    assert r["rules"]["web"] == "ask" and r["rules"]["code"] == "do" and r["rules"]["make"] == ""
    assert {k["key"] for k in r["kinds"]} >= {"web", "code", "make", "gpu"}
    assert agent.needs_ok("search_web") and not agent.needs_ok("make_tool")
    client.put("/api/assistant", json={"rules": {"web": "", "code": ""}})


def test_goal_that_keeps_answering_in_words_wraps_up(monkeypatch):
    """Windows CI: after being sent back, a model that only says "All done." looped, and trimmed steps made it redo
    old ones (a memory saved four times). Three word-only replies in a row now wrap the goal up."""
    from burrow import db, goals, llm
    conv = db.create_conversation("words", None, "")
    gid = goals.create("One part", conv["id"])["id"]
    script = [[("update_plan", {"steps": [{"text": "Part one"}, {"text": "Part two"}]})],
              [("write_part", {"title": "One", "text": "alpha " * 10})],
              [("finish", {"summary": "Done."})]]
    n = {"calls": 0}

    async def complete(msgs, specs, params):
        n["calls"] += 1
        c = script.pop(0) if script else []
        return {"content": "" if c else "All done.",
                "tool_calls": [{"id": f"x{n['calls']}", "name": a, "arguments": json.dumps(b)} for a, b in c]}

    async def ready(*a, **k):
        return None
    monkeypatch.setattr(llm.manager, "complete_tools", complete)
    monkeypatch.setattr(goals, "_ensure_model", ready)
    monkeypatch.setattr(goals, "_draw", lambda g: asyncio.sleep(0, 0))
    out = asyncio.run(goals.run(gid))
    assert out["state"] == "done" and out["summary"] == "All done." and n["calls"] == 6
