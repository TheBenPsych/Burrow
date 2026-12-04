"""v0.43.0 Burrow fixes itself: repeat catcher, picture retries, health check, auto tidy, plain errors with Fix it,
settings doctor with Undo, safety copies and the self-test after updates, downloads that try again by themselves."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Heal-GGUF" / "heal-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _events(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


# ---------------- repeat catcher ----------------

def test_loop_cut_finds_a_repeated_sentence():
    from burrow import selfheal
    text = "Intro line here. " + "She looked at the old lighthouse again. " * 6
    cut = selfheal.loop_cut(text)
    assert cut is not None
    kept = text[:cut]
    assert kept.count("She looked at the old lighthouse again.") == 1


def test_loop_cut_finds_stuck_words_but_leaves_normal_text_alone():
    from burrow import selfheal
    assert selfheal.loop_cut("I went " + "the " * 40) is not None
    normal = ("The rain kept falling on the roof. Mira counted the drops and thought about the sea. "
              "Then she stood up, took her coat and walked out into the night, humming an old song. ") * 1
    assert selfheal.loop_cut(normal) is None
    assert selfheal.loop_cut("Here:\n```\n" + "    x += 1;\n" * 30) is None  # repeated code lines are fine
    assert selfheal.loop_cut("Loading" + "." * 200 + " done, and the next part of the reply continues normally.") is None


def test_repeating_reply_is_cut_and_finished(client):
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Heal-GGUF")
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "loop please"})
    ev = _events(r)
    assert ev[-1]["type"] == "done", ev[-1]
    assert any(e["type"] == "replace" for e in ev)
    assert any(e["type"] == "step" and e["id"].startswith("loop") for e in ev)
    text = ev[-1]["message"]["content"]
    assert text.count("She looked at the old lighthouse again.") == 1
    assert text.strip().endswith("how the story ends.")
    client.post("/api/models/unload")


# ---------------- pictures ----------------

def test_picture_retry_makes_it_smaller_once():
    from burrow import selfheal
    p = {"width": 1216, "height": 832, "batch": 1}
    again, why = selfheal.picture_retry(p, "CUDA error: out of memory")
    assert again["width"] == 896 and again["height"] == 576 and again["batch"] == 1 and "smaller" in why
    assert selfheal.picture_retry(again, "CUDA error: out of memory") is None  # only once
    # v0.56.0: four at once that don't fit are drawn two at a time, same size, none lost
    again, why = selfheal.picture_retry({**p, "batch": 4}, "CUDA error: out of memory")
    assert again["batch"] == 4 and again["group"] == 2 and again["width"] == 1216 and "2 at a time" in why
    p = {**p, "batch": 4}
    assert selfheal.picture_retry(p, "Unknown model file") is None  # not a memory or crash problem
    again, why = selfheal.picture_retry(p, "The image engine stopped unexpectedly.")
    assert again["width"] == 1216 and "restarted" in why


# ---------------- health check and auto tidy ----------------

def test_health_check_finds_gone_models_and_takes_them_off(client):
    from burrow import config, db
    db.upsert_model({"id": "gone-model", "kind": "llm", "repo": "x/y", "name": "Gone Model",
                     "files": ["x__y/gone.gguf"], "size_bytes": 10, "file_oids": {}})
    out = client.post("/api/checkup/run").json()
    p = next(x for x in out["problems"] if x["key"] == "gone:gone-model")
    assert p["fix"]["action"] == "forget_model"
    r = client.post("/api/checkup/fix/gone:gone-model").json()
    assert "Taken off" in r["message"]
    assert db.get_model("gone-model") is None
    assert not any(x["key"] == "gone:gone-model" for x in r["problems"])
    assert config.LLM_DIR.exists()


def test_damaged_model_file_is_spotted(client):
    from burrow import config, db
    f = config.LLM_DIR / "a__short" / "short.gguf"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x" * 100)
    db.upsert_model({"id": "short-model", "kind": "llm", "repo": "a/short", "name": "Short Model",
                     "files": ["a__short/short.gguf"], "size_bytes": 1000, "file_oids": {}})
    out = client.post("/api/checkup/run").json()
    assert any(x["key"] == "short:short-model" and x["level"] == "bad" for x in out["problems"])
    db.delete_model("short-model")


def test_low_disk_tidies_temp_files_but_never_your_things(client, monkeypatch):
    from burrow import config, health
    temp = config.COMFY_WORK_DIR / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    junk = temp / "scratch.png"
    junk.write_bytes(b"x" * (60 * 2 ** 20))
    mine = config.GALLERY_DIR / "keep-me.png"
    mine.parent.mkdir(parents=True, exist_ok=True)
    mine.write_bytes(b"mine")
    monkeypatch.setattr(health, "_free", lambda p: 3 * health.GB)  # nearly full
    out = client.post("/api/checkup/run").json()
    assert not junk.exists() and mine.exists()
    assert out["fixed"] and "temporary" in out["fixed"][0]
    assert any(p["key"].startswith("disk:") and p["level"] == "bad" for p in out["problems"])
    log = client.get("/api/auto/log?kind=tidy").json()["items"]
    assert log and "Nothing of yours" in log[0]["text"]


# ---------------- plain errors with Fix it ----------------

def test_errors_get_a_plain_sentence_and_a_fix(client):
    r = client.post("/api/fixit/suggest", json={"text": "Qwen needs about 22.1 GB of VRAM at this context size, but only "
                                                        "9.0 GB is safely free. Burrow stopped to protect your PC."}).json()
    assert r["action"] == "free_memory" and "graphics card is full" in r["plain"]
    r = client.post("/api/fixit/suggest", json={"text": "Your disk is full, so the download stopped."}).json()
    assert r["action"] == "tidy"
    assert client.post("/api/fixit/suggest", json={"text": "Something nobody has seen before"}).json() == {}
    r = client.post("/api/fixit/run", json={"action": "tidy"}).json()
    assert "temporary" in r["message"]
    assert client.post("/api/fixit/run", json={"action": "nope"}).status_code == 400


# ---------------- settings doctor with Undo ----------------

def test_settings_doctor_fixes_and_undo_puts_it_back(client):
    client.put("/api/settings", json={"fast_replies": False})
    found = client.get("/api/doctor").json()["findings"]
    assert any(f["key"] == "fast_replies" for f in found)
    r = client.post("/api/doctor/fast_replies").json()
    assert not any(f["key"] == "fast_replies" for f in r["findings"])
    assert client.get("/api/settings").json()["fast_replies"] is True
    act = next(a for a in client.get("/api/auto/log").json()["items"] if "Faster replies" in a["text"] or "faster replies" in a["text"])
    assert act["can_undo"]
    assert client.post(f"/api/auto/log/{act['id']}/undo").json()["ok"]
    assert client.get("/api/settings").json()["fast_replies"] is False
    assert client.post(f"/api/auto/log/{act['id']}/undo").status_code == 409  # only once
    client.put("/api/settings", json={"fast_replies": True})
    assert client.post("/api/doctor/fast_replies").status_code == 404  # nothing to fix now


# ---------------- safe updates ----------------

def test_safety_copy_keeps_three(client):
    from burrow import safeupdate
    for _ in range(5):
        assert safeupdate.safety_copy("update")
        time.sleep(0.01)
    assert len(safeupdate.copies()) == 3
    import sqlite3
    newest = safeupdate.safety_dir() / safeupdate.copies()[0]["name"]
    with sqlite3.connect(newest) as c:
        assert c.execute("SELECT count(*) FROM settings").fetchone()[0] > 0


def test_new_version_tests_itself(client, monkeypatch):
    import asyncio

    from burrow import config, db, safeupdate
    db.set_setting("ran_version", "0.1.0")
    out = asyncio.run(safeupdate.on_start())
    assert out and out["ok"] and out["from"] == "0.1.0" and out["to"] == config.VERSION
    assert asyncio.run(safeupdate.on_start()) is None  # only the first start of a version
    # a broken install: the self-test says what's wrong (it only goes back by itself in the Windows app)
    db.set_setting("ran_version", "0.1.0")
    monkeypatch.setattr(safeupdate, "self_test", lambda: ["the chat engine is missing"])
    out = asyncio.run(safeupdate.on_start())
    assert not out["ok"] and "rolled_back" not in out
    assert client.get("/api/update/safety").json()["selftest"]["problems"] == ["the chat engine is missing"]


def test_bad_version_is_not_offered_again(monkeypatch):
    import asyncio

    from burrow import db, selfupdate, updater

    async def check():
        return {"current": "0.42.0", "notes": []}

    async def latest():
        return {"version": "9.9.9", "url": "x", "size": 1, "sha256": ""}
    monkeypatch.setattr(updater, "check", check)
    monkeypatch.setattr(selfupdate, "latest_release", latest)
    db.set_setting("skip_version", "9.9.9")
    out = asyncio.run(selfupdate.check())
    assert out["available"] is False and out["skipped_bad"] == "9.9.9"
    db.set_setting("skip_version", "")
    assert asyncio.run(selfupdate.check())["available"] is True


# ---------------- downloads that try again by themselves ----------------

def test_dropped_download_tries_again_by_itself(monkeypatch):
    import asyncio

    from burrow import downloads
    monkeypatch.setattr(downloads, "backoff", lambda attempt: 0)
    mgr = downloads.DownloadManager()
    started = []

    def fake_add(job, keep_order=False):
        started.append(job["id"])
        job["state"] = "queued"
        return job
    monkeypatch.setattr(mgr, "_add", fake_add)

    async def go():
        job = {"id": "j1", "state": "error", "error": "The connection kept dropping.", "name": "Some model"}
        mgr.jobs["j1"] = job
        mgr._heal(job, "picked it up again")
        assert "try again by itself" in job["error"]
        await asyncio.sleep(0.05)
        return job
    job = asyncio.run(go())
    assert started == ["j1"] and job["auto_tries"] == 1
    job.update(state="error", auto_tries=downloads.AUTO_TRIES, error="x")
    asyncio.run(_heal_once(mgr, job))
    assert started == ["j1"]  # gave up after AUTO_TRIES: waits for Try again


async def _heal_once(mgr, job):
    import asyncio
    mgr._heal(job, "again")
    await asyncio.sleep(0.02)


def test_report_has_health_and_what_burrow_did(client):
    text = client.post("/api/diagnostics", json={"error": "boom"}).json()["text"]
    assert "## Health check" in text and "## What Burrow did by itself" in text
    import re
    assert not re.search(r"(?i)[\\/](users|home)[\\/](?!~)[^\\/\s]", text)  # user names in paths are hidden
