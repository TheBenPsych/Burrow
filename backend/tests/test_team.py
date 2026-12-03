"""v0.27.0: helper model on the processor, better titles, Smart/Fast/Writer roles."""
import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _model(client, repo, file):
    from burrow import config, db, main
    from conftest import write_gguf
    write_gguf(config.LLM_DIR / repo.replace("/", "__") / file)
    main.scan_local_models()
    return next(x for x in db.list_models() if x["repo"] == repo)


def test_helper_runs_on_the_processor_and_writes_titles(client):
    from burrow import helper
    small = _model(client, "tiny/Helper-GGUF", "helper-Q4_K_M.gguf")
    t = client.put("/api/team", json={"helper_model": small["id"]}).json()
    assert t["helper"]["picked"] == small["id"] and any(m["id"] == small["id"] for m in t["helper_choices"])
    r = client.post("/api/team/helper/test").json()
    assert r["ok"] and r["sample"]
    argv = (helper.config.LOG_DIR / "helper-llama.log").read_text().splitlines()[0]
    assert "-ngl 0" in argv and f"--port {helper.PORT}" in argv
    assert client.get("/api/team").json()["helper"]["state"] == "ready"
    assert client.put("/api/team", json={"helper_model": ""}).json()["helper"]["state"] == "idle"  # stopped


def test_quick_falls_back_to_main_model_without_helper():
    from burrow import helper

    async def main_stream(msgs, params):
        yield {"type": "content", "text": "From main"}

    async def go():
        return [e async for e in helper.quick(main_stream)([{"role": "user", "content": "x"}], {})]
    assert asyncio.run(go()) == [{"type": "content", "text": "From main"}]


def test_roles_pick_writer_for_stories(client):
    from burrow import helper
    w = _model(client, "w/Writer2-GGUF", "writer2-Q4_K_M.gguf")
    s = _model(client, "s/Smart2-GGUF", "smart2-Q4_K_M.gguf")
    client.put("/api/team", json={"roles": {"writer": w["id"], "smart": s["id"]}})
    assert helper.wanted_model(True) == ""  # "switch by itself" is off until you turn it on
    client.put("/api/team", json={"roles_auto": True})
    assert helper.wanted_model(True) == w["id"] and helper.wanted_model(False) == s["id"]
    client.put("/api/team", json={"roles_auto": False, "roles": {"writer": "", "smart": ""}})


def test_hand_picked_model_wins_over_switch_by_itself(client):
    from burrow import db, main
    s = _model(client, "s/Smart3-GGUF", "smart3-Q4_K_M.gguf")
    small = _model(client, "m/Mini3-GGUF", "mini3-Q4_K_M.gguf")
    client.put("/api/team", json={"roles": {"smart": s["id"]}, "roles_auto": True})
    db.set_setting("hand_pick", small["id"])  # what loading from the menu next to Send records

    async def go():
        status = {"model_id": small["id"], "state": "ready"}
        return [e async for e in main._role_switch({"id": "x", "settings": {}}, status)]
    try:
        assert asyncio.run(go()) == []  # your pick stays
    finally:
        db.set_setting("hand_pick", "")
        client.put("/api/team", json={"roles_auto": False, "roles": {"smart": ""}})
