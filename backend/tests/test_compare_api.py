"""v0.15.0: compare two models, and the local app connection (OpenAI-compatible /v1)."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "cmpa__One-GGUF" / "one-Q4_K_M.gguf")
    write_gguf(config.LLM_DIR / "cmpb__Two-GGUF" / "two-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _ids(c):
    ms = c.get("/api/models").json()
    return next(m["id"] for m in ms if m["repo"] == "cmpa/One-GGUF"), next(m["id"] for m in ms if m["repo"] == "cmpb/Two-GGUF")


def _events(r):
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def test_compare_runs_both_and_puts_model_back(client):
    from burrow import llm
    a, b = _ids(client)
    client.post(f"/api/models/{a}/load", json={"ctx": 4096})
    ev = _events(client.post("/api/compare", json={"models": [a, b], "message": "Tell me a story", "ctx": 4096}))
    done = next(e for e in ev if e["type"] == "done")
    assert {m["id"] for m in done["models"]} == {a, b}
    for slot in (0, 1):
        assert "".join(e["text"] for e in ev if e["type"] == "content" and e["slot"] == slot)
    # blind: names never appear before the end
    assert not any(e["type"] == "step" and ("One" in e["text"] or "Two" in e["text"]) for e in ev)
    assert llm.manager.status()["model_id"] == a  # your model is back

    assert client.post("/api/compare", json={"models": [a, a], "message": "x"}).status_code == 400
    assert client.post("/api/compare", json={"models": [a, "nope"], "message": "x"}).status_code == 404


def test_votes_add_up(client):
    a, b = _ids(client)
    client.delete("/api/compare/scores")
    client.post("/api/compare/vote", json={"winner": a, "models": [a, b]})
    s = client.post("/api/compare/vote", json={"winner": "", "models": [a, b]}).json()["scores"]
    top = s[0]
    assert top["id"] == a and top["wins"] == 1 and top["ties"] == 1 and top["rate"] == 75
    assert client.post("/api/compare/vote", json={"winner": "zzz", "models": [a, b]}).status_code == 400


def test_app_connection_is_off_and_locked(client):
    a, _ = _ids(client)
    client.post(f"/api/models/{a}/load", json={"ctx": 4096})
    msg = {"messages": [{"role": "user", "content": "hi"}]}
    assert client.get("/api/apps").json() == {"on": False, "key": "", "path": "/v1"}
    assert client.post("/v1/chat/completions", json=msg).status_code == 403  # off by default
    st = client.put("/api/apps", json={"on": True}).json()
    key = st["key"]
    assert st["on"] and key.startswith("burrow-")
    assert client.post("/v1/chat/completions", json=msg).status_code == 401
    assert client.post("/v1/chat/completions", json=msg, headers={"Authorization": "Bearer wrong"}).status_code == 401
    h = {"Authorization": f"Bearer {key}"}
    assert client.post("/v1/chat/completions", json=msg, headers={**h, "Origin": "http://evil.example"}).status_code == 403
    r = client.post("/v1/chat/completions", json={**msg, "model": "anything"}, headers=h)
    assert r.status_code == 200 and "fake" in r.json()["choices"][0]["message"]["content"]
    r = client.post("/v1/chat/completions", json={**msg, "stream": True}, headers=h)
    assert r.status_code == 200 and "data:" in r.text and "fake" in r.text
    assert client.get("/v1/models", headers=h).json()["data"][0]["loaded"] is True
    new = client.put("/api/apps", json={"new_key": True}).json()["key"]
    assert new != key and client.get("/v1/models", headers=h).status_code == 401
    client.put("/api/apps", json={"on": False})
    assert client.get("/v1/models", headers={"Authorization": f"Bearer {new}"}).status_code == 403


def test_api_key_stays_out_of_backups():
    from burrow import backup
    assert "api_key" in backup.SECRETS and "api_on" in backup.KEEP_LOCAL
