"""v0.44.0 Models on autopilot: fit tuner, unused reminder, habits, blind taste test, better model swaps."""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf

CARD = {"available": True, "name": "RTX 3090", "total_mb": 24576, "used_mb": 500, "free_mb": 24076}


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__PilotA-GGUF" / "pilota-Q4_K_M.gguf")
    write_gguf(config.LLM_DIR / "someone__PilotB-GGUF" / "pilotb-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _model(client, repo):
    return next(m for m in client.get("/api/models").json() if m["repo"] == repo)


def test_fit_tuner_measures_without_loading(client, monkeypatch):
    from burrow import autopilot, db, gpu, llm
    monkeypatch.setattr(gpu, "status", lambda *a, **k: CARD)
    m = db.get_model(_model(client, "someone/PilotA-GGUF")["id"])
    rec = autopilot.tune(m)
    assert rec["ctx"] >= rec["ctx_with_pictures"] > 0
    assert llm.manager.status()["state"] != "loading"  # nothing was loaded to measure
    db.set_setting("default_ctx", 8192)
    assert autopilot.tuned_ctx(m["id"]) == min(rec["ctx"], 32768)
    assert autopilot.tuned_ctx("never-measured") == 8192
    autopilot.note_speed(m["id"], {"predicted_per_second": 40.0, "predicted_n": 100})
    autopilot.note_speed(m["id"], {"predicted_per_second": 20.0, "predicted_n": 100})
    assert db.get_setting("model_tuning")[m["id"]]["tok_s"] == 36.0
    over = client.get("/api/autopilot").json()
    assert any(t["id"] == m["id"] for t in over["tuning"])


def test_no_card_no_guessing(client, monkeypatch):
    from burrow import autopilot, db, gpu
    monkeypatch.setattr(gpu, "status", lambda *a, **k: {"available": False})
    m = db.get_model(_model(client, "someone/PilotB-GGUF")["id"])
    assert autopilot.tune(m) is None


def test_unused_models_are_listed_and_removed(client):
    from burrow import autopilot, config, db
    f = config.LLM_DIR / "old__model" / "old.gguf"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x" * 1000)
    db.upsert_model({"id": "old-model", "kind": "llm", "repo": "old/model", "name": "Old Model",
                     "files": ["old__model/old.gguf"], "size_bytes": 1000, "file_oids": {}})
    db.update_model_meta("old-model", {"last_used": time.time() - 40 * 86400})
    db.upsert_model({"id": "fav-model", "kind": "llm", "repo": "fav/model", "name": "Fav",
                     "files": ["fav.gguf"], "size_bytes": 5, "file_oids": {}})
    db.update_model_meta("fav-model", {"last_used": time.time() - 40 * 86400, "favorite": True})
    ids = [u["id"] for u in autopilot.unused()]
    assert "old-model" in ids and "fav-model" not in ids
    r = client.post("/api/autopilot/remove/old-model").json()
    assert r["removed"] == "Old Model" and not f.exists() and db.get_model("old-model") is None
    db.delete_model("fav-model")


def test_learns_that_story_chats_lead_to_pictures(monkeypatch):
    from burrow import autopilot, db
    from burrow.vram import swapper
    calls = []
    monkeypatch.setattr(swapper, "preload_images", lambda: calls.append(1) or True)
    db.set_setting("habits", {})
    story = {"id": "c", "character_id": "someone", "settings": {}}
    for _ in range(6):
        autopilot.after_reply(story)
        autopilot.after_picture_started()
    assert calls  # now the picture model is readied after story replies
    chat = {"id": "d", "settings": {}}
    calls.clear()
    for _ in range(6):
        assert autopilot.after_reply(chat) is False  # plain chats never led to pictures
    assert not calls


def test_blind_taste_test_and_switch_with_undo(client):
    from burrow import db
    a, b = _model(client, "someone/PilotA-GGUF"), _model(client, "someone/PilotB-GGUF")
    assert client.post(f"/api/models/{a['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Tell me about lighthouses please"})
    t = client.post(f"/api/autopilot/taste/{b['id']}", json={"old_id": a["id"]}).json()
    assert t["state"] == "ready" and t["items"]
    assert "a_is_new" not in t["items"][0]  # blind until every pair is picked
    assert client.get("/api/system").json()["llm"]["model_id"] == a["id"]  # your model is put back
    for i in range(len(t["items"])):
        t = client.post(f"/api/autopilot/taste/{b['id']}/vote", json={"index": i, "pick": "a"}).json()
    assert t["state"] == "done" and t["verdict"] in ("new", "old", "tie") and "a_is_new" in t["items"][0]
    assert t["new_wins"] + t["old_wins"] == len(t["items"])
    before = db.get_setting("last_model")
    assert client.post(f"/api/autopilot/switch/{b['id']}").json()["ok"]
    assert db.get_setting("last_model")["model_id"] == b["id"]
    act = next(x for x in client.get("/api/auto/log").json()["items"] if x["text"].startswith("Switched to"))
    client.post(f"/api/auto/log/{act['id']}/undo")
    assert db.get_setting("last_model") == before
    client.post("/api/models/unload")


def test_better_model_is_downloaded_while_away_then_offered(client, monkeypatch):
    from burrow import autopilot, db, recommend
    monkeypatch.setattr(autopilot, "away", lambda: True)
    monkeypatch.setattr(recommend, "newer_available", lambda: [{"project": "story", "label": "Story", "id": "s1"}])
    installs = []

    async def install(sid, apply_settings=True):
        installs.append((sid, apply_settings))
        return {"ok": True, "results": [{"state": "started", "name": "Shiny 30B"}]}
    monkeypatch.setattr(recommend, "install", install)
    state = {"row": None}
    monkeypatch.setattr(autopilot, "_chat_pick", lambda sid: ({"name": "Shiny"}, state["row"]))
    tested = []

    async def taste(new, old):
        tested.append((new, old))
        return {}
    monkeypatch.setattr(autopilot, "run_taste_test", taste)
    db.set_setting("model_offers", {})
    assert "download" in asyncio.run(autopilot.tick())
    assert installs == [("s1", False)]  # your settings aren't changed by the download
    assert autopilot._offers()["s1"]["state"] == "downloading"
    asyncio.run(autopilot.tick())  # still downloading: nothing new is started for it
    assert installs == [("s1", False)]
    state["row"] = db.get_model(_model(client, "someone/PilotB-GGUF")["id"])
    old = _model(client, "someone/PilotA-GGUF")["id"]
    o = autopilot._offers()
    o["s1"]["old"] = old
    db.set_setting("model_offers", o)
    asyncio.run(autopilot.check_offers())
    assert autopilot._offers()["s1"]["state"] == "ready" and tested == [(state["row"]["id"], old)]
    assert client.post("/api/autopilot/offers/s1/dismiss").json()["ok"]
    assert not client.get("/api/autopilot").json()["offers"]


def test_picture_offer_has_a_switch_now_button(client, monkeypatch):
    """v1.2.2 (Ben: "a quick way to press yes"): a better picture model offer could only be dismissed."""
    from burrow import autopilot, db, pictures
    db.upsert_model({"id": "ckpt__pilot_old", "kind": "checkpoint", "repo": "o", "name": "Old real", "files": ["o.safetensors"],
                     "size_bytes": 1})
    db.upsert_model({"id": "ckpt__pilot_new", "kind": "checkpoint", "repo": "z", "name": "Z-Image Turbo",
                     "files": ["z.safetensors"], "size_bytes": 1})
    row = db.get_model("ckpt__pilot_new")
    monkeypatch.setattr(autopilot, "_chat_pick", lambda sid: ({"name": "Z-Image Turbo"}, row))
    db.set_setting("model_offers", {"real1": {"project": "realistic", "label": "Realistic pictures", "state": "ready",
                                              "old": "", "names": ["Z-Image Turbo"], "at": 0}})
    offer = client.get("/api/autopilot").json()["offers"][0]
    assert offer["new"] == "ckpt__pilot_new"  # an offer saved before the fix gets its model too
    monkeypatch.setattr(pictures, "image_models", lambda: [db.get_model("ckpt__pilot_old"), row])
    assert client.post("/api/autopilot/switch/ckpt__pilot_new").json()["ok"]
    assert db.get_setting("picture_default") == "ckpt__pilot_new"
    assert autopilot._offers()["real1"]["state"] == "switched"
    conv = client.post("/api/conversations", json={}).json()
    assert pictures.pick_model(conv)["id"] == "ckpt__pilot_new"
    db.set_setting("picture_default", "")
    db.set_setting("model_offers", {})
