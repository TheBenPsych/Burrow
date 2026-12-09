import json

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Test-GGUF" / "test-Q4_K_M.gguf")
    write_gguf(config.LLM_DIR / "broken-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def test_health_and_system(client):
    assert client.get("/api/health").json()["ok"]
    s = client.get("/api/system").json()
    assert s["llm"]["state"] == "idle"
    assert s["gpu"]["available"] is False  # no GPU in CI


def test_gguf_reader():
    from burrow import config, gguf
    info = gguf.summarize(gguf.read_metadata(config.LLM_DIR / "someone__Test-GGUF" / "test-Q4_K_M.gguf"))
    assert info["architecture"] == "llama"
    assert info["layers"] == 32 and info["context_length"] == 131072
    assert info["kv_bytes_per_token"] == 32 * 8 * 256 * 2  # layers * kv heads * (k+v dims) * f16


def test_scan_found_local_models(client):
    models = client.get("/api/models").json()
    repos = sorted(m["repo"] for m in models)
    assert repos == ["local", "someone/Test-GGUF"]


def test_characters_crud(client):
    chars = client.get("/api/characters").json()
    assert any(c["name"] == "Storyteller" for c in chars)
    c = client.post("/api/characters", json={"name": "Mira", "avatar": "🧝", "system_prompt": "You are Mira."}).json()
    assert client.put(f"/api/characters/{c['id']}", json={"name": "Mira 2"}).json()["name"] == "Mira 2"
    client.delete(f"/api/characters/{c['id']}")
    assert all(x["id"] != c["id"] for x in client.get("/api/characters").json())


def test_chat_requires_model(client):
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hi"})
    assert r.status_code == 409 and r.json()["code"] == "not_loaded"


def test_broken_model_reports_error(client):
    broken = next(m for m in client.get("/api/models").json() if m["repo"] == "local")
    r = client.post(f"/api/models/{broken['id']}/load", json={"ctx": 2048})
    assert r.status_code == 409
    assert "didn't start" in r.json()["detail"]  # v0.83.6: a short reason; the engine's log is in details
    assert "failed to load" in r.json()["details"]["log"]
    assert client.get("/api/system").json()["llm"]["state"] == "error"


def test_load_chat_stream_regenerate_unload(client):
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
    st = client.post(f"/api/models/{model['id']}/load", json={"ctx": 4096}).json()
    assert st["state"] == "ready" and st["ctx"] == 4096

    story = next(c for c in client.get("/api/characters").json() if c["name"] == "Storyteller")
    conv = client.post("/api/conversations", json={"character_id": story["id"]}).json()
    assert conv["messages"][0]["role"] == "assistant"  # the greeting

    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "A dragon in a library"}))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "user" and kinds[-1] == "done"
    assert "reasoning" not in kinds  # "Think first" is off by default for the Storyteller
    text = "".join(e["text"] for e in events if e["type"] == "content")
    assert "A dragon in a library" in text and "I follow my character" in text

    full = client.get(f"/api/conversations/{conv['id']}").json()
    assert [m["role"] for m in full["messages"]] == ["assistant", "user", "assistant"]
    assert full["title"] == "A dragon in a library"
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"think": True}})
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"regenerate": True}))
    assert "reasoning" in [e["type"] for e in events]
    assert client.get(f"/api/conversations/{conv['id']}").json()["messages"][-1]["reasoning"].startswith("Thinking")

    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"regenerate": True}))
    assert events[-1]["type"] == "done"
    assert len(client.get(f"/api/conversations/{conv['id']}").json()["messages"]) == 3

    assert client.post("/api/models/unload").json()["state"] == "idle"


def test_no_graphics_card_checks_ram_instead(client, monkeypatch):
    """v0.75.2: on a PC with no separate card the model runs on the processor and must fit in free RAM."""
    from burrow import gpu, llm, warm
    monkeypatch.setattr(gpu, "status", lambda max_age=0: {"available": False, "no_card": True, "reason": "no card"})
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 8000, "available_mb": llm.MOE_RAM_FLOOR_MB + 10})
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
    r = client.post(f"/api/models/{model['id']}/load", json={"ctx": 8192})
    assert r.status_code == 409 and r.json()["code"] == "ram_short"
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 64000, "available_mb": 48000})
    r = client.post(f"/api/models/{model['id']}/load", json={"ctx": 8192})
    assert r.status_code == 200 and "processor" in r.json()["fit_note"]
    assert client.post("/api/models/unload").json()["state"] == "idle"


def test_fit_refuses_too_big(client, monkeypatch):
    from burrow import gpu
    monkeypatch.setattr(gpu, "status", lambda max_age=0: {
        "available": True, "name": "RTX 3090", "total_mb": 24576, "used_mb": 23000, "free_mb": 1576})
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
    r = client.post(f"/api/models/{model['id']}/load", json={"ctx": 32768})
    assert r.status_code == 409 and r.json()["code"] == "too_big"
    assert "protect your PC" in r.json()["detail"]


def test_build_prompt_trims_old_history():
    from burrow.main import build_prompt
    hist = [{"role": "user" if i % 2 == 0 else "assistant", "content": "x" * 3000} for i in range(40)]
    msgs = build_prompt({"system_prompt": "sys"}, hist, ctx=4096, reserve=1024)
    assert msgs[0] == {"role": "system", "content": "sys"}
    assert 1 < len(msgs) < 10


def test_group_gguf_files():
    from burrow import hf
    tree = [
        {"type": "file", "path": "README.md", "size": 10},
        {"type": "file", "path": "m-Q4_K_M.gguf", "lfs": {"size": 5, "oid": "a"}},
        {"type": "file", "path": "mmproj-F16.gguf", "lfs": {"size": 1, "oid": "b"}},
        {"type": "file", "path": "Q8_0/m-Q8_0-00002-of-00002.gguf", "lfs": {"size": 7, "oid": "c"}},
        {"type": "file", "path": "Q8_0/m-Q8_0-00001-of-00002.gguf", "lfs": {"size": 8, "oid": "d"}},
        {"type": "file", "path": "m-UD-Q4_K_XL.gguf", "lfs": {"size": 6, "oid": "e"}},
        {"type": "file", "path": "LFM2.5-24B-A2B.imatrix.gguf", "lfs": {"size": 9, "oid": "f"}},
        {"type": "file", "path": "tiny-helper.gguf", "lfs": {"size": 23 * 1024 * 1024, "oid": "g"}},
    ]
    groups = hf.group_gguf_files(tree)
    assert [g["quant"] for g in groups] == ["Q4_K_M", "UD-Q4_K_XL", "Q8_0"]
    assert groups[-1]["parts"] == 2 and groups[-1]["size_bytes"] == 15
    assert groups[-1]["files"][0].endswith("00001-of-00002.gguf")


def test_hub_search_and_download(client, monkeypatch):
    from burrow import config, hf
    payload = b"GGUF" + b"\0" * 4096

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/api/models":
            assert req.url.params["filter"] == "gguf"
            return httpx.Response(200, json=[{"id": "acme/Story-12B-GGUF", "downloads": 9, "likes": 3,
                                              "tags": ["gguf", "license:apache-2.0"]}])
        if p == "/api/models/acme/Story-12B-GGUF":
            return httpx.Response(200, json={"id": "acme/Story-12B-GGUF", "tags": ["gguf", "license:mit"]})
        if p == "/api/models/acme/Story-12B-GGUF/tree/main":
            return httpx.Response(200, json=[{"type": "file", "path": "story-Q4_K_M.gguf",
                                              "lfs": {"size": len(payload), "oid": "abc"}}])
        if p == "/acme/Story-12B-GGUF/resolve/main/story-Q4_K_M.gguf":
            return httpx.Response(200, content=payload)
        return httpx.Response(404)

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    res = client.get("/api/hub/search", params={"q": "story"}).json()
    assert res[0]["repo"] == "acme/Story-12B-GGUF" and res[0]["tags"] == ["gguf"]

    repo = client.get("/api/hub/repo", params={"repo": "acme/Story-12B-GGUF"}).json()
    f = repo["files"][0]
    assert f["quant"] == "Q4_K_M" and f["installed"] is False and repo["license"] == "mit"

    job = client.post("/api/downloads", json={"repo": "acme/Story-12B-GGUF", "key": f["key"], "files": f["files"],
                                              "size_bytes": f["size_bytes"], "oids": f["oids"],
                                              "quant": f["quant"]}).json()
    import time
    for _ in range(50):
        j = next(x for x in client.get("/api/downloads").json() if x["id"] == job["id"])
        if j["state"] not in ("queued", "downloading"):
            break
        time.sleep(0.05)
    assert j["state"] == "done", j
    assert (config.LLM_DIR / "acme__Story-12B-GGUF" / "story-Q4_K_M.gguf").read_bytes() == payload
    assert any(m["id"] == job["model_id"] for m in client.get("/api/models").json())
    assert client.get("/api/models/updates").json()[job["model_id"]]["update"] is False

    assert client.delete(f"/api/models/{job['model_id']}").json()["ok"]
    assert not (config.LLM_DIR / "acme__Story-12B-GGUF").exists()


def test_parallel_download_with_ranges(client, monkeypatch):
    import os
    import time
    from burrow import config, downloads, hf
    payload = os.urandom(10_000)
    seen_ranges = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path != "/acme/Big-GGUF/resolve/main/big-Q4_K_M.gguf":
            return httpx.Response(404)
        rng = req.headers.get("range")
        if not rng:
            return httpx.Response(200, content=payload)
        s, e = rng.removeprefix("bytes=").split("-")
        s, e = int(s), min(int(e or len(payload) - 1), len(payload) - 1)
        seen_ranges.append((s, e))
        return httpx.Response(206, content=payload[s:e + 1],
                              headers={"Content-Range": f"bytes {s}-{e}/{len(payload)}"})

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(downloads, "SEGMENT", 1024)
    monkeypatch.setattr(downloads, "PARALLEL_MIN", 2048)
    job = client.post("/api/downloads", json={"repo": "acme/Big-GGUF", "key": "big-Q4_K_M",
                                              "files": ["big-Q4_K_M.gguf"], "size_bytes": len(payload)}).json()
    for _ in range(100):
        j = next(x for x in client.get("/api/downloads").json() if x["id"] == job["id"])
        if j["state"] not in ("queued", "downloading"):
            break
        time.sleep(0.05)
    assert j["state"] == "done", j
    dest = config.LLM_DIR / "acme__Big-GGUF" / "big-Q4_K_M.gguf"
    assert dest.read_bytes() == payload
    assert not dest.with_name(dest.name + ".part.json").exists()
    assert len(seen_ranges) == 1 + 10  # probe + 10 pieces
    client.delete(f"/api/models/{job['model_id']}")


def test_cut_off_reply_can_continue(client):
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
    client.post(f"/api/models/{model['id']}/load", json={"ctx": 4096})
    conv = client.post("/api/conversations", json={}).json()
    client.put("/api/settings", json={"auto_continue": False})
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"generation": {"max_tokens": 3}}})
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "tell me a story"}))
    client.put("/api/settings", json={"auto_continue": True})
    assert events[-1]["type"] == "done" and events[-1]["truncated"] is True
    msg = events[-1]["message"]
    assert msg["truncated"] == 1 and msg["content"].startswith("You said:")

    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"generation": {"max_tokens": 500}}})
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"cont": True}))
    done = events[-1]
    assert done["truncated"] is False
    assert done["message"]["id"] == msg["id"]  # same message, extended
    assert done["message"]["content"].rstrip().endswith("how the story ends.")
    assert done["message"]["truncated"] == 0
    msgs = client.get(f"/api/conversations/{conv['id']}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]

    # v0.29.0: with "never cut off" on (the default), a long answer keeps going by itself
    conv = client.post("/api/conversations", json={}).json()
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"generation": {"max_tokens": 8}}})
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "explain it"}))
    done = events[-1]
    assert any(e["type"] == "step" and e["id"] == "more" for e in events)
    assert done["truncated"] is False and done["message"]["content"].startswith("You said:")
    assert done["message"]["content"].rstrip().endswith("how the story ends.")
    client.post("/api/models/unload")


def test_update_check_and_changelog(client, monkeypatch):
    from burrow import config, updater

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/backend/burrow/config.py"):
            return httpx.Response(200, text='APP_NAME = "Burrow"\nVERSION = "9.0.0"\n')
        if req.url.path.endswith("/CHANGELOG.md"):
            return httpx.Response(200, text=f"# Changelog\n\n## [9.0.0] – x\n- big thing\n\n## [{config.VERSION}] – y\n- old\n")
        return httpx.Response(404)

    monkeypatch.setattr(updater, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(updater, "DOCKER_SOCK", "/nonexistent/docker.sock")
    r = client.get("/api/update").json()
    assert r["available"] is True and r["latest"] == "9.0.0"
    assert [n["version"] for n in r["notes"]] == ["9.0.0"]
    assert r["minutes"] == [2, 5]
    assert r["can_update"] is False  # no docker socket in tests
    assert client.post("/api/update").status_code == 409
    assert updater.parse_version("0.10.0") > updater.parse_version("0.9.9")


def test_update_progress_and_estimate(client, monkeypatch):
    from burrow import updater

    assert updater.estimate_minutes([]) == (2, 5)
    notes = [{"version": "0.3.1", "notes": "- small fix"},
             {"version": "0.3.0", "notes": "> It can take 10 to 30 minutes."}]
    assert updater.estimate_minutes(notes) == (10, 30)

    p = updater.progress("== STEP 1/4: Getting the update helper ready\n")
    assert p["step"] == 1 and p["percent"] == 0
    log = ("== STEP 1/4: Getting the update helper ready\nUpdate started: now\n"
           "== STEP 2/4: Downloading the newest Burrow\n== STEP 3/4: Building the new version\n"
           "#5 [ui 1/4] FROM node\n#6 [ui 4/4] RUN npm run build\n#7 [stage-1  2/10] RUN apt-get update\n"
           "#8 [internal] load build context\n")
    p = updater.progress(log)
    assert p["step"] == 3 and 8 < p["percent"] < 95
    later = updater.progress(log + "#9 [stage-1 9/10] RUN pip install\n")
    assert later["percent"] > p["percent"]
    assert updater.progress(log + "== STEP 4/4: Swapping in\nUPDATE OK\n")["percent"] == 100

    updater.UPDATE_LOG.write_text(log)
    st = client.get("/api/update/status").json()
    assert st["state"] == "running" and st["step"] == 3 and "npm run build" in st["log"] and st["quiet_s"] >= 0
    updater.UPDATE_LOG.unlink()
    assert client.get("/api/update/status").json()["state"] == "idle"
