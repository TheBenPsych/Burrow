"""v0.29.0: smart mini-apps (ask the AI, remember things) and Burrow as an installable app."""
import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "ma__Test-GGUF" / "ma-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def test_store_roundtrip_and_limits(client):
    app = "abc123:flashcards"
    assert client.get(f"/api/miniapp/store/{app}").json() == {}
    assert client.put(f"/api/miniapp/store/{app}", json={"key": "cards", "value": [{"q": "2+2", "a": "4"}]}).json()["ok"]
    assert client.get(f"/api/miniapp/store/{app}").json() == {"cards": [{"q": "2+2", "a": "4"}]}
    client.put(f"/api/miniapp/store/{app}", json={"key": "cards", "value": None})
    assert client.get(f"/api/miniapp/store/{app}").json() == {}
    assert client.put(f"/api/miniapp/store/{app}", json={"key": "big", "value": "x" * 300_000}).status_code == 400
    assert client.get("/api/miniapp/store/bad id!").status_code in (400, 404)


def test_ask_needs_a_model_then_answers(client):
    from burrow import artifacts
    assert "burrow.ask" in artifacts.PROMPT and "burrow.store" in artifacts.PROMPT
    r = client.post("/api/miniapp/ask", json={"app": "c1:quiz", "prompt": "Give me a word"})
    assert r.status_code == 409
    m = next(x for x in client.get("/api/models").json() if x["repo"] == "ma/Test-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096})
    r = client.post("/api/miniapp/ask", json={"app": "c1:quiz", "prompt": "Give me a word"})
    assert r.status_code == 200 and "Give me a word" in r.json()["text"]
    client.post("/api/models/unload")


def test_app_window_files_served(client):
    from burrow import config
    if not (config.STATIC_DIR / "index.html").exists():
        pytest.skip("web UI not built")
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200 and r.json()["display"] == "standalone"
    assert client.get("/sw.js").status_code == 200
