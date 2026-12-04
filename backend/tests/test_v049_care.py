"""v0.48: test everything, cool-down mode, and picking up a stopped coding job."""
import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "st__Test-GGUF" / "st-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c
        from burrow import busy, llm
        deadline = time.time() + 60
        while (llm.manager.active > 0 or busy.gpu_jobs() or any(not t.done() for t in config._background)) \
                and time.time() < deadline:
            time.sleep(0.2)


def test_test_everything_runs_each_part_and_writes_a_report(client, monkeypatch):
    from burrow import modes, selftest
    monkeypatch.setattr(modes, "online_allowed", lambda: False)  # no internet in tests: those parts skip
    m = next(x for x in client.get("/api/models").json() if x["repo"] == "st/Test-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192})
    st = client.post("/api/selftest/start", json={"only": ["system", "chat", "web", "browser", "read_aloud"]}).json()
    assert st["running"] and [s["key"] for s in st["steps"]] == ["system", "chat", "read_aloud", "web", "browser"]
    assert client.post("/api/selftest/start", json={}).status_code == 409  # one at a time
    end = time.time() + 60
    while client.get("/api/selftest").json()["running"] and time.time() < end:
        time.sleep(0.2)
    st = client.get("/api/selftest").json()
    by = {s["key"]: s for s in st["steps"]}
    assert by["system"]["state"] == "ok"
    assert by["chat"]["state"] == "ok", by["chat"]
    assert by["web"]["state"] == "skipped" and "online" in by["web"]["note"]
    assert by["read_aloud"]["state"] == "skipped"
    rep = st["report"]
    assert rep.startswith("Burrow test-everything report") and "✓ Chat" in rep and "– Web search" in rep
    # the last report is still there after the page is reopened
    selftest.state["steps"] = []
    assert client.get("/api/selftest").json()["report"] == rep


def test_cool_down_waits_while_hot(monkeypatch):
    from burrow import db, gpu
    temps = iter([88, 86, 84, 80, 76])
    monkeypatch.setattr(gpu, "status", lambda max_age=0: {"available": True, "temp_c": next(temps, 70)})
    real_sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda s: real_sleep(0))
    said = []
    waited = asyncio.run(gpu.cool_down(said.append))
    assert said and "cool down (88°C)" in said[0] and "76" not in said[-1]
    assert waited >= 0
    db.set_setting("gpu_cooldown", False)
    try:
        temps2 = iter([95])
        monkeypatch.setattr(gpu, "status", lambda max_age=0: {"available": True, "temp_c": next(temps2, 95)})
        said.clear()
        asyncio.run(gpu.cool_down(said.append))
        assert said == []
    finally:
        db.set_setting("gpu_cooldown", True)
    monkeypatch.setattr(gpu, "status", lambda max_age=0: {"available": True, "temp_c": 60})
    assert asyncio.run(gpu.cool_down(said.append)) == 0.0


def test_pick_up_a_stopped_coding_job(client, monkeypatch):
    from burrow import coder, llm
    import json as _json

    seen = []

    async def model(messages, tools, params, on_text=None):
        seen.append(messages)
        await asyncio.sleep(0)
        return {"content": "", "reasoning": "", "finish": "tool_calls",
                "tool_calls": [{"id": "c1", "name": "finish", "arguments": _json.dumps({"summary": "Did the rest."})}]}

    async def no_load(t):
        return None
    monkeypatch.setattr(coder, "ensure_model", no_load)
    monkeypatch.setattr(llm.manager, "complete_tools", model)
    pid = client.post("/api/code/projects", json={"name": "Resume", "starter": "web"}).json()["project"]["id"]
    t = coder.new_task(pid, "Three things")
    t["plan"] = [{"text": "One", "done": True}, {"text": "Two"}, {"text": "Three"}]
    t["events"] += [{"n": 0, "t": 0, "kind": "you", "text": "Do three things"},
                    {"n": 1, "t": 0, "kind": "change", "path": "index.html", "state": "allowed"},
                    {"n": 2, "t": 0, "kind": "error", "text": "Stopped."}]
    t["state"] = "stopped"
    coder.save_task(t)
    text = coder.resume_text(t)
    assert "Carry on from step 2: Two" in text and "index.html" in text and "[x] 1. One" in text
    r = client.post(f"/api/code/tasks/{t['id']}/resume").json()
    assert r["ok"] and r["step"] == 2
    end = time.time() + 10
    while client.get(f"/api/code/tasks/{t['id']}").json()["state"] in ("running", "starting") and time.time() < end:
        time.sleep(0.05)
    assert "Pick up where you left off" in seen[0][-1]["content"]
    t2 = coder.new_task(pid, "No plan")
    assert client.post(f"/api/code/tasks/{t2['id']}/resume").status_code == 409
