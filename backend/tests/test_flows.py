"""v0.59.0 the chat does everything: step cards (train a look from one chat), edit the plan before it starts,
rewind to here, the mini job window."""
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf, write_safetensors
from test_images import SDXL


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "flow-base.safetensors", SDXL)
    write_gguf(config.LLM_DIR / "someone__Flow-GGUF" / "flow-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def _wait(client, fid, cond, timeout=90):
    deadline = time.time() + timeout
    f = None
    while time.time() < deadline:
        f = client.get(f"/api/flows/{fid}").json()
        if cond(f):
            return f
        time.sleep(0.2)
    raise AssertionError(f"flow stuck: {f}")


def test_train_a_look_from_one_chat(client):
    from burrow import db
    m = next(x for x in client.get("/api/image-models").json() if x["files"][0].startswith("flow-base"))
    ch = client.post("/api/characters", json={"name": "Ilsa", "look": "adult, woman, red hair, green eyes"}).json()
    conv = client.post("/api/conversations", json={}).json()
    # not locked yet: four portraits are drawn first
    r = client.post("/api/flows", json={"kind": "train_look", "conversation_id": conv["id"], "character_id": ch["id"]})
    assert r.status_code == 400  # no picture model on the look yet and none given
    from burrow import flows
    f = client.post("/api/flows", json={"kind": "train_look", "conversation_id": conv["id"], "character_id": ch["id"],
                                        "model_id": m["id"]}).json()
    f = _wait(client, f["id"], lambda x: x.get("portraits") and not x["portraits"]["busy"] and x["portraits"]["images"])
    assert f["stage"] == "look" and len(f["portraits"]["images"]) == 4
    # picking one locks the look and starts the practice pictures
    f = client.post(f"/api/flows/{f['id']}/act", json={"action": "pick_portrait", "image_id": f["portraits"]["images"][0]["id"]}).json()
    assert db.get_character(ch["id"])["look_recipe"]["model_id"] == m["id"]
    f = _wait(client, f["id"], lambda x: x["stage"] == "pick")
    ids = f["session"]["image_ids"]
    assert len(ids) >= 20
    # too few kept
    r = client.post(f"/api/flows/{f['id']}/act", json={"action": "picked", "image_ids": ids[:3]})
    assert r.status_code == 400 and "at least" in r.json()["detail"]
    f = client.post(f"/api/flows/{f['id']}/act", json={"action": "picked", "image_ids": ids[:-2]}).json()
    assert f["stage"] == "length" and "quick" in f["presets"]
    f = client.post(f"/api/flows/{f['id']}/act", json={"action": "train", "preset": "quick"}).json()
    assert f["stage"] == "train"
    f = _wait(client, f["id"], lambda x: x["stage"] == "test" and x.get("test") and x["test"]["images"], timeout=120)
    assert db.get_character(ch["id"])["trained"]["lora_id"]
    f = client.post(f"/api/flows/{f['id']}/act", json={"action": "keep"}).json()
    assert f["state"] == "done"
    # the card sits under the next reply
    flows.attach_to_reply(conv["id"], "msg1")
    st = db.get_conversation(conv["id"])["settings"]
    assert st["flows"]["msg1"] == [f["id"]] and st["flows_pending"] == []
    # tidy up: other tests count trained looks and training sessions
    from burrow import config
    client.delete(f"/api/characters/{ch['id']}/trained")
    client.delete(f"/api/characters/{ch['id']}/training")
    for lo in db.list_models("lora"):  # the finished look and its in-between saves
        if (lo.get("meta") or {}).get("character_id") == ch["id"] or "ilsa" in lo["name"].lower():
            for fn in lo.get("files") or []:
                (config.kind_dir("lora") / fn).unlink(missing_ok=True)
            db.delete_model(lo["id"])
    client.delete(f"/api/characters/{ch['id']}")


def test_plan_is_shown_before_a_goal_runs(client):
    from burrow import goals
    mdl = next(x for x in client.get("/api/models").json() if x["repo"] == "someone/Flow-GGUF")
    assert client.post(f"/api/models/{mdl['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    f = client.post("/api/flows", json={"kind": "goal", "conversation_id": conv["id"], "goal": "five characters"}).json()
    f = _wait(client, f["id"], lambda x: x["goal"] and x["goal"]["state"] == "draft")
    assert f["goal"]["plan"], "a plan was written"
    gid = f["goal"]["id"]
    time.sleep(0.5)
    assert goals.get(gid)["state"] == "draft"  # nothing runs before Start
    f = client.post(f"/api/flows/{f['id']}/act", json={"action": "save_plan", "steps": ["Make Ada", "Make Bo", ""]}).json()
    assert [s["text"] for s in f["goal"]["plan"]] == ["Make Ada", "Make Bo"]
    f = client.post(f"/api/flows/{f['id']}/act", json={"action": "start"}).json()
    assert goals.get(gid)["state"] in ("queued", "running", "done", "error")
    client.post(f"/api/goals/{gid}/stop")


def test_parse_plan():
    from burrow import goals
    assert goals.parse_plan("1. Write the story\n- Draw pictures\n\nStep 3: Check it\nok") == \
        ["Write the story", "Draw pictures", "Check it"]


def test_rewind_to_here_and_undo(client):
    from burrow import db
    conv = client.post("/api/conversations", json={}).json()
    ids = [db.add_message(conv["id"], r, t)["id"] for r, t in
           (("user", "one"), ("assistant", "two"), ("user", "three"), ("assistant", "four"))]
    r = client.post(f"/api/conversations/{conv['id']}/messages/{ids[1]}/rewind").json()
    assert [m["content"] for m in r["messages"]] == ["one", "two"] and r["undo"]
    back = client.post(f"/api/conversations/{conv['id']}/versions/{r['undo']}").json()
    assert [m["content"] for m in back["messages"]] == ["one", "two", "three", "four"]


def test_job_window_lists_what_runs(client):
    r = client.get("/api/jobs/now").json()
    assert "jobs" in r
