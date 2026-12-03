"""v0.31.0: ready on open. The chat model loads by itself when Burrow starts, and a message sent meanwhile waits."""
import json
import time

from fastapi.testclient import TestClient

from conftest import write_gguf


def _wait(client, want, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        st = client.get("/api/system").json()["llm"]["state"]
        if st == want:
            return True
        time.sleep(0.1)
    return False


def test_loads_last_model_on_start_and_waits_for_it(_env, monkeypatch):
    from burrow import config, db, main, startup
    write_gguf(config.LLM_DIR / "st__Slow-GGUF" / "slow-start-Q4_K_M.gguf")
    with TestClient(main.app) as c:  # off in tests by default: nothing loads by itself
        time.sleep(1.3)
        assert c.get("/api/system").json()["llm"]["state"] != "loading"
        m = next(x for x in c.get("/api/models").json() if x["repo"] == "st/Slow-GGUF")
        assert c.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).status_code == 200
        c.post("/api/models/unload")
    assert db.get_setting("last_model")["model_id"] == m["id"]

    monkeypatch.setenv("BURROW_AUTO_LOAD", "1")
    with TestClient(main.app) as c:
        assert _wait(c, "loading", 10), "the chat model should start loading by itself"
        assert c.get("/api/startup").json()["state"] == "loading"
        conv = c.post("/api/conversations", json={}).json()
        r = c.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hello"})
        events = [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
        steps = [e["text"] for e in events if e.get("type") == "step"]
        assert any("finish loading" in s for s in steps) and not any(e.get("type") == "error" for e in events)
        assert c.get("/api/system").json()["llm"]["model_id"] == m["id"]
        end = time.time() + 10
        while startup.state["state"] == "loading" and time.time() < end:
            time.sleep(0.1)
        assert startup.state["state"] == "ready"
        c.post("/api/models/unload")

    c2 = TestClient(main.app)
    with c2:
        c2.put("/api/settings", json={"auto_load_on_start": False})
        assert c2.get("/api/settings").json()["auto_load_on_start"] is False
    with TestClient(main.app) as c:  # switched off in Settings: nothing loads
        time.sleep(1.5)
        assert c.get("/api/system").json()["llm"]["state"] not in ("loading", "ready")
        assert c.get("/api/startup").json()["state"] == "off"
        c.put("/api/settings", json={"auto_load_on_start": True})


def test_nothing_to_load_and_missing_file(_env, monkeypatch):
    import asyncio

    from burrow import db, startup
    monkeypatch.setenv("BURROW_AUTO_LOAD", "1")
    old = db.get_setting("last_model")
    db.set_setting("last_model", {"model_id": "gone", "ctx": 4096})
    monkeypatch.setattr(startup, "first_chat_model", lambda: None)  # and no other chat model to fall back on
    try:
        asyncio.run(startup.auto_load(0))
        assert startup.state["state"] == "none"
    finally:
        db.set_setting("last_model", old)


def test_send_loads_your_chat_model_when_none_was_picked_yet(_env, monkeypatch):
    """v0.33.6: a new install with one downloaded model: Send loads it by itself (no "Pick a chat model first")."""
    from burrow import config, db, main, startup
    write_gguf(config.LLM_DIR / "st__First-GGUF" / "first-model-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        c.post("/api/models/scan")
        c.post("/api/models/unload")
    old = db.get_setting("last_model")
    db.set_setting("last_model", {})
    monkeypatch.setenv("BURROW_AUTO_LOAD", "1")
    monkeypatch.setattr(startup, "auto_load", _no_start_load(startup.auto_load))
    try:
        with TestClient(main.app) as c:
            assert c.get("/api/system").json()["chat_autoload"] is True
            conv = c.post("/api/conversations", json={}).json()
            r = c.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hello"})
            events = [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
            assert not any(e.get("type") == "error" for e in events), events
            assert any("finish loading" in e.get("text", "") for e in events if e.get("type") == "step")
            assert c.get("/api/system").json()["llm"]["state"] == "ready"
            c.post("/api/models/unload")
    finally:
        db.set_setting("last_model", old)


def _no_start_load(real):
    """The app's own start-up load is skipped (delay=1.0), so the test sees Send do it."""
    async def wrapped(delay: float = 1.0) -> None:
        if delay == 1.0:
            return
        await real(delay)
    return wrapped


def test_recommended_helper_is_switched_on_when_downloaded(_env):
    from burrow import db, startup
    old = db.get_setting("helper_model", "")
    db.set_setting("helper_model", "")
    try:
        startup.after_download("unsloth/Qwen3-1.7B-GGUF:Q4_K_M", team_helper=True)
        assert db.get_setting("helper_model") == "unsloth/Qwen3-1.7B-GGUF:Q4_K_M"
        startup.after_download("other:x", team_helper=True)  # one already picked: kept
        assert db.get_setting("helper_model") == "unsloth/Qwen3-1.7B-GGUF:Q4_K_M"
    finally:
        db.set_setting("helper_model", old)
