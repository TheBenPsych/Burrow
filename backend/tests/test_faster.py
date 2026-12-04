"""v0.57.0 faster swaps, loading and app: instant return, you go first, job line, fresh engines, swap while typing."""
import asyncio
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Fast-GGUF" / "fast-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _model(client):
    return next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Fast-GGUF")


def test_long_chat_is_saved_on_swap_and_loaded_on_return(client, tmp_path):
    from burrow import db, faster, llm
    log = tmp_path / "slots.txt"
    os.environ["FAKE_LLAMA_SLOTS"] = str(log)
    try:
        m = _model(client)
        assert client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
        assert "--slot-save-path" in open(llm.manager._log_path).readline()
        conv = client.post("/api/conversations", json={}).json()
        faster.note_reply(conv["id"], {"prompt_n": 3000, "cache_n": 0, "predicted_n": 200})
        client.post("/api/models/unload")
        assert conv["id"] in faster.saves(), "the long chat's reading was saved when the model was put away"
        assert "save" in log.read_text()
        assert client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
        st = llm.manager.status()
        ok = asyncio.run(faster.before_reply(conv["id"], llm.manager.base_url, st["model_id"], st["ctx"], st["kv_cache"]))
        assert ok and "restore" in log.read_text()
        # only the first reply after a load, and only for a save made with the same settings
        assert not asyncio.run(faster.before_reply(conv["id"], llm.manager.base_url, st["model_id"], st["ctx"], st["kv_cache"]))
        faster.loaded()
        assert not asyncio.run(faster.before_reply(conv["id"], llm.manager.base_url, st["model_id"], 8192, st["kv_cache"]))
        # a short chat isn't saved
        faster.note_reply("short", {"prompt_n": 100})
        client.post("/api/models/unload")
        assert "short" not in faster.saves()
        # the switch off clears every save
        client.post("/api/faster", json={"kv_save": False})
        assert faster.saves() == {}
        client.post("/api/faster", json={"kv_save": True})
    finally:
        os.environ.pop("FAKE_LLAMA_SLOTS", None)
        db.set_setting(faster.KV_SAVES, {})


def test_old_saves_are_cleared(tmp_path, monkeypatch):
    from burrow import faster
    monkeypatch.setattr(faster, "KV_DIR", tmp_path)
    all_s = {}
    for i in range(9):
        (tmp_path / f"c{i}.bin").write_bytes(b"x")
        all_s[f"c{i}"] = {"file": f"c{i}.bin", "mb": 1000, "at": i}
    kept = faster._trim(all_s)
    assert set(kept) == {"c8", "c7", "c6", "c5", "c4", "c3"}  # newest 6, under the size cap
    assert not (tmp_path / "c0.bin").exists()


def test_background_writing_waits_for_your_reply():
    from burrow import faster

    async def go():
        order = []

        async def background():
            await faster.wait_your_turn()
            order.append("background")

        async def yours():
            tok = faster.start_turn()
            try:
                await faster.wait_your_turn()  # your own reply never waits for itself
                await asyncio.sleep(0.6)
                order.append("yours")
            finally:
                faster.end_turn(tok)

        t = asyncio.create_task(yours())
        await asyncio.sleep(0.05)
        await background()
        await t
        return order

    assert asyncio.run(go()) == ["yours", "background"]


def test_job_line_keeps_the_loaded_model_going(client):
    from burrow import images
    mgr = images.ImageJobs()
    now = time.time()

    def job(jid, model, t, **p):
        mgr.jobs[jid] = {"id": jid, "state": "queued", "params": {"model_id": model, **p}, "created_at": now + t}
    mgr.last_model_id = "anime"
    job("a", "real", 0)
    job("b", "anime", 1)
    job("c", "real", 2)
    assert mgr._pick() == "b"  # same model as loaded jumps ahead (no swap)
    mgr.jobs["b"]["state"] = "done"
    assert mgr._pick() == "a"
    # pictures you asked for come before ones Burrow makes by itself
    mgr.jobs.clear()
    job("x", "anime", 0, background=True)
    job("y", "real", 1)
    assert mgr._pick() == "y"
    # nothing waits for ever
    mgr.jobs.clear()
    job("old", "real", 0)
    for i in range(images.MAX_PASSED + 1):
        job(f"n{i}", "anime", 1 + i)
    picks = []
    for _ in range(images.MAX_PASSED + 1):
        jid = mgr._pick()
        picks.append(jid)
        mgr.jobs[jid]["state"] = "done"
    assert "old" in picks


def test_fresh_engine_only_after_a_real_slowdown():
    from burrow import faster
    long_ago = time.time() - faster.FRESH_AFTER_S - 10
    t = lambda tps: {"predicted_per_second": tps, "predicted_n": 100}  # noqa: E731
    for v in (30, 31, 29):
        assert not faster.note_speed("m1", t(v), long_ago)
    assert not faster.note_speed("m1", t(15), long_ago)
    assert not faster.note_speed("m1", t(30), long_ago)  # back to normal: start counting again
    assert not faster.note_speed("m1", t(15), long_ago)
    assert not faster.note_speed("m1", t(15), long_ago)
    assert faster.note_speed("m1", t(15), long_ago)
    # a freshly started engine is never restarted for being slow
    for v in (30, 31, 29):
        faster.note_speed("m2", t(v), time.time())
    for _ in range(5):
        assert not faster.note_speed("m2", t(10), time.time())


def test_swap_early_and_settings(client):
    from burrow.vram import swapper
    assert client.post("/api/swap/early", json={"text": "hi"}).json()["started"] == ""  # nothing resting
    swapper.swapped_out = {"model_id": _model(client)["id"], "ctx": 4096}
    try:
        assert client.post("/api/swap/early", json={"text": "hello"}).json()["started"] == "chat"
    finally:
        for _ in range(100):
            if not swapper.activity and swapper.swapped_out is None:
                break
            time.sleep(0.1)
        swapper.swapped_out = None
    r = client.get("/api/faster").json()
    assert r["kv_save"] and r["swap_early"] and r["fresh_engines"]
    assert client.post("/api/faster", json={"swap_early": False}).json()["swap_early"] is False
    assert client.post("/api/swap/early", json={"text": "x"}).json()["started"] == ""
    client.post("/api/faster", json={"swap_early": True})
    checks = client.get("/api/faster/windows").json()["checks"]
    if os.name == "nt":  # the Windows test machine reads its real settings
        assert {"sysmem", "power"} <= {c["key"] for c in checks}
    else:
        assert checks == []


def test_move_models_copies_checks_and_switches(client, tmp_path, monkeypatch):
    from burrow import config, db, desktop, faster, host
    src = tmp_path / "models"
    (src / "llm").mkdir(parents=True)
    (src / "llm" / "a.gguf").write_bytes(b"a" * 1000)
    (src / "b.safetensors").write_bytes(b"b" * 500)
    monkeypatch.setattr(config, "MODELS_DIR", src)
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.setattr(host, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(desktop, "status", lambda: {"sharing": {"on": False}})
    dst = tmp_path / "fast" / "models"
    asyncio.run(faster.move_models(str(dst)))
    assert faster.move["state"] == "done", faster.move
    assert (dst / "llm" / "a.gguf").read_bytes() == b"a" * 1000
    assert host.chosen_folders()["models"] == str(dst)
    assert (src / "b.safetensors").exists()  # the old copy stays until Burrow runs from the new place
    assert faster.old_copy() is None  # still running from the old place until the restart
    monkeypatch.setattr(config, "MODELS_DIR", dst)  # after the restart
    assert faster.old_copy() == {"folder": str(src)}
    (dst / "b.safetensors").unlink()
    with pytest.raises(ValueError):
        faster.delete_old_copy()  # a file is missing in the new place: keep the old one
    (dst / "b.safetensors").write_bytes(b"b" * 500)
    faster.delete_old_copy()
    assert not src.exists() and faster.old_copy() is None
    db.set_setting("models_old_copy", "")
