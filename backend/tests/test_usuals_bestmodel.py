"""v0.94.0 batch 18 ideas 4 and 14: usual answers, best model for each job from your own tests."""
import asyncio
import json
import time

import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_three_same_picks_make_a_usual():
    from burrow import db, usuals
    db.set_setting(usuals.KEY, {})
    opts = ["NeoForge", "Fabric", "Forge"]
    assert usuals.kind_key(["Yes", "No"]) == ""  # yes/no cards depend on the moment
    for i in range(2):
        usuals.note("Which loader?", opts, "NeoForge")
        assert usuals.usual_for(opts) == ""
    usuals.note("Which mod loader should I use?", list(reversed(opts)), "NeoForge")
    assert usuals.usual_for(["Forge", "NeoForge", "Fabric"]) == "NeoForge"  # same options, any order or wording
    assert usuals.usual_for(["NeoForge", "Quilt"]) == ""  # another kind of card
    usuals.note("Which loader?", opts, "Fabric")  # picked something else: not usual any more
    assert usuals.usual_for(opts) == ""


def test_choice_card_uses_the_usual_and_change_asks_again(client):
    from burrow import chatfirst, db, flows, usuals
    db.set_setting(usuals.KEY, {})
    conv = client.post("/api/conversations", json={}).json()
    args = {"question": "Which style?", "options": [{"label": "Anime"}, {"label": "Realistic"}, {"label": "Painted"}]}

    def ask():
        return asyncio.run(chatfirst._ask_choice(args, {"cid": conv["id"]}))

    for _ in range(3):
        ask()
        f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
        r = client.post(f"/api/flows/{f['id']}/act", json={"action": "pick", "index": 0}).json()
        assert r["send"] == "Anime"
    out = ask()
    assert "Not shown" in out and "Anime" in out
    f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
    assert f["data"]["card"] == "usual" and "Anime" in f["data"]["question"]
    assert client.get("/api/usuals").json()["items"][0]["usual"] == "Anime"
    r = client.post(f"/api/flows/{f['id']}/act", json={"action": "pick", "index": 0}).json()
    assert r["send"].startswith("Ask me again")
    assert "Showed the choices" in ask()  # the card is back


def test_usuals_can_be_cleared_and_turned_off(client):
    from burrow import db, usuals
    db.set_setting(usuals.KEY, {})
    opts = ["1 hour", "2 hours", "No limit"]
    for _ in range(3):
        usuals.note("How long?", opts, "1 hour")
    k = usuals.kind_key(opts)
    db.set_setting("learn_usuals", False)
    assert usuals.usual_for(opts) == ""
    db.set_setting("learn_usuals", True)
    assert usuals.usual_for(opts) == "1 hour"
    r = client.delete("/api/usuals", params={"key": k}).json()
    assert r["items"] == [] and usuals.usual_for(opts) == ""


def _run(name, models):
    from burrow import modeltest
    modeltest.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (modeltest.RUNS_DIR / f"{name}.json").write_text(json.dumps({"name": name, "started_at": time.time(),
                                                                 "models": models}))


def _llm(mid):
    from burrow import db
    db.upsert_model({"id": mid, "kind": "llm", "repo": "t", "name": mid.upper(), "files": [f"{mid}.gguf"],
                     "size_bytes": 1, "meta": {}})


def test_best_model_per_job_from_test_results(monkeypatch):
    import shutil

    from burrow import bestmodel, db, modeltest
    shutil.rmtree(modeltest.RUNS_DIR, ignore_errors=True)
    for m in ("bm_big", "bm_small", "bm_huge"):
        _llm(m)
    _run("20261201-100000", [{"id": "bm_big", "totals": {"score": 50, "by_suite": {"coding": 40}, "tps": 30}}])
    _run("20261218-100000", [
        {"id": "bm_big", "totals": {"score": 80, "by_suite": {"coding": 84, "writing": 70, "reasoning": 90,
                                                              "instructions": 80}, "tps": 30}},
        {"id": "bm_small", "totals": {"score": 70, "by_suite": {"coding": 60, "writing": 75, "reasoning": 80,
                                                                "instructions": 85}, "tps": 95}},
        {"id": "bm_huge", "skipped": "didn't fit", "totals": {}},
        {"id": "bm_gone", "totals": {"score": 99, "by_suite": {"coding": 99}, "tps": 1}},  # not installed
    ])
    p = bestmodel.picks()
    assert p["coding"]["id"] == "bm_big" and p["coding"]["score"] == 84  # the newest run counts
    assert p["writing"]["id"] == "bm_small"
    assert p["quick"]["id"] == "bm_small"  # 82.5 is within 10 of 85, and three times faster
    assert bestmodel.pick("coding")["why"].startswith("best coder")
    db.set_setting("best_model_auto", False)
    assert bestmodel.pick("coding") is None
    db.set_setting("best_model_auto", True)
    shutil.rmtree(modeltest.RUNS_DIR, ignore_errors=True)
    _run("20261218-110000", [{"id": "bm_big", "totals": {"score": 80, "by_suite": {"coding": 84}, "tps": 30}}])
    assert bestmodel.pick("coding") is None  # one tested model isn't a comparison
    shutil.rmtree(modeltest.RUNS_DIR, ignore_errors=True)


def test_writing_switch_only_at_the_start(monkeypatch):
    from burrow import bestmodel, jobswitch
    monkeypatch.setattr(bestmodel, "pick", lambda job: {"id": "w", "name": "W", "why": "best writer"} if job == "writing" else None)
    conv = {"id": "c1", "settings": {}}
    assert jobswitch.writer(conv, "Write a short story about a lighthouse", [], "Assistant")["id"] == "w"
    assert jobswitch.writer(conv, "Write a short story", [{"role": "assistant", "content": "hi"}], "Assistant") is None
    assert jobswitch.writer(conv, "what's 2+2", [], "Assistant") is None
    assert jobswitch.writer(conv, "Write a chapter", [], "Storyteller") is None
