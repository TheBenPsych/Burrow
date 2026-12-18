"""v0.91.0 Check project chats: test projects run through the coordinator and its threads, change nothing outside the
test project, answer the threads' questions, and are deleted afterwards."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from test_v0830_selfcheck import write_gguf


def test_bank_is_well_formed():
    from burrow import projectcheck
    ids = set()
    for s in projectcheck.bank():
        assert s["id"] not in ids and s["say"] and "expect" in s
        ids.add(s["id"])
        for nxt in s.get("then") or []:
            assert nxt["when"] in ("started", "done") and nxt["say"]


def test_rules():
    from burrow import projectcheck
    sc = {"say": "x", "expect": {"threads": [1, 2], "min_words": 10, "mention": ["dragon"], "short": 20}}
    rep = {"title": "Tale", "state": "done", "max_steps": False, "parts": 1, "words": 12, "plan_done": 2, "plan_total": 2,
           "repeated_parts": 0, "after_id": "", "handed_over": False, "text": "A dragon flew over twelve quiet hills today."}
    coord = [{"role": "assistant", "content": "**Tale** is done. Wrote it."}]
    r = projectcheck.check_scenario(sc, {"reply": "Started a thread."}, [rep], coord, "")
    assert all(v["ok"] for v in r.values()), r
    r = projectcheck.check_scenario(sc, {"reply": "word " * 40}, [dict(rep, parts=0, words=0, text="")], [], "timeout")
    assert {k for k, v in r.items() if not v["ok"]} >= {"finished", "wrote", "long_enough", "done_notes", "mention:dragon", "short"}
    t = projectcheck.check_then({"say": "Which games?", "expect": {"no_new_threads": True, "tool": "message_thread",
                                                                    "answer_from_threads": True}},
                                {"reply": "Musical chairs, freeze dance and treasure hunt.", "tools": []}, 2, 3,
                                [dict(rep, text="Games: musical chairs, freeze dance, treasure hunt.")])
    assert not t["no_new_threads"]["ok"] and not t["tool:message_thread"]["ok"] and t["answer_from_threads"]["ok"]
    assert projectcheck._names("Mira drew a map. Then Mira and Ember flew. Ember slept.") == {"Mira", "Ember"}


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


def test_a_run_uses_a_test_project_and_leaves_nothing(client, monkeypatch):
    from burrow import config, db, goals, inbox, projectcheck
    sc = [{"id": "t-light", "kind": "story", "say": "Start the lighthouse project please", "answer": "Happy",
           "expect": {"threads": [1, 1], "mention": ["lighthouse"]},
           "then": [{"when": "done", "say": "thanks", "expect": {"no_new_threads": True}}]}]
    monkeypatch.setattr(projectcheck, "bank", lambda: sc)
    monkeypatch.setattr(projectcheck, "POLL", 0.2)
    from burrow import you
    facts = you.memories()
    projects = len(db.list_projects())
    chats = len(db.list_conversations(include_incognito=True))
    goals_before = len(goals.all_goals(500))
    inbox_before = len(inbox.items("", 500))
    assert client.post("/api/projectcheck/start", json={}).status_code == 200
    assert client.post("/api/selfcheck/start", json={}).status_code == 409  # never both at once
    for _ in range(600):
        st = client.get("/api/projectcheck").json()
        if not st["running"]:
            break
        asyncio.run(asyncio.sleep(0.1))
    assert st["done"] == 1 and not st["error"], st
    res = [json.loads(x) for x in open(st["file"], encoding="utf-8")][0]
    assert [t["name"] for t in res["turns"][0]["tools"]] == ["start_thread"]
    th = res["threads"][0]
    assert th["title"] == "Lighthouse tale" and th["state"] == "done" and th["parts"] == 1
    assert "lighthouse" in th["text"].lower()
    assert res["questions"] and res["questions"][0]["answer"] == "Happy"  # the thread's question got the canned answer
    assert res["checks"]["threads"]["ok"] and res["checks"]["done_notes"]["ok"] and res["checks"]["t1:no_new_threads"]["ok"]
    assert th["tools"].get("Saving to memory") == 1  # it tried to remember something ...
    # nothing left behind, nothing really changed
    assert len(db.list_projects()) == projects
    assert len(db.list_conversations(include_incognito=True)) == chats
    assert len(goals.all_goals(500)) == goals_before
    assert len(inbox.items("", 500)) == inbox_before
    assert you.memories() == facts  # ... which only pretended
    assert (config.LOG_DIR / "projectcheck-latest.md").read_text(encoding="utf-8").startswith("# Burrow project check")


def test_test_threads_start_without_a_plan_check_and_draw_nothing(client, monkeypatch):
    from burrow import db, goals, projectcheck, threads
    monkeypatch.setattr(goals, "kick", lambda: None)
    monkeypatch.setattr(db, "get_setting", lambda k, d=None: True if k == "plan_first" else d)
    pid, cid = projectcheck.new_project("unit")
    try:
        t = threads.start(pid, "Pics", "Draw a castle")
        assert t["state"] == "queued"  # no plan to press Start on
        conv = db.get_conversation(t["conversation_id"])
        assert conv["settings"].get("selfcheck") and conv["settings"].get("thread") == t["id"]
        assert asyncio.run(goals._draw(goals.get(t["goal_id"]))) == 0
    finally:
        asyncio.run(projectcheck.remove_project(pid))
    assert not db.get_project(pid)
