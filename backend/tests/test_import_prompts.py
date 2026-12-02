"""v0.30.0: import ChatGPT / Claude history, and the prompt library."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

CHATGPT = [{
    "id": "g1", "title": "Garden ideas", "create_time": 1700000000.0, "update_time": 1700000500.0, "current_node": "c",
    "mapping": {
        "root": {"message": None, "parent": None},
        "s": {"message": {"author": {"role": "system"}, "content": {"content_type": "text", "parts": [""]}}, "parent": "root"},
        "a": {"message": {"author": {"role": "user"}, "content": {"content_type": "text", "parts": ["What grows in shade?"]},
                          "create_time": 1700000001.0}, "parent": "s"},
        "old": {"message": {"author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["Old branch"]}}, "parent": "a"},
        "b": {"message": {"author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["Ferns and hostas."]},
                          "create_time": 1700000002.0}, "parent": "a"},
        "c": {"message": {"author": {"role": "user"}, "content": {"content_type": "multimodal_text",
                          "parts": [{"content_type": "image_asset_pointer"}, "Like this one?"]}, "create_time": 1700000003.0}, "parent": "b"},
    }}]
CLAUDE = [{"uuid": "k1", "name": "Bread baking", "created_at": "2025-01-02T10:00:00Z", "updated_at": "2025-01-02T11:00:00Z",
           "chat_messages": [
               {"sender": "human", "text": "How long do I knead?", "created_at": "2025-01-02T10:00:00Z"},
               {"sender": "assistant", "text": "", "content": [{"type": "text", "text": "About 10 minutes."}],
                "created_at": "2025-01-02T10:00:05Z"}]}]


@pytest.fixture(scope="module")
def client(_env):
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _zip(data):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("conversations.json", json.dumps(data))
        z.writestr("user.json", "{}")
    return buf.getvalue()


def test_import_chatgpt_and_claude(client):
    from burrow import db
    r = client.post("/api/import/history", content=_zip(CHATGPT)).json()
    assert r["added"] == 1 and r["sources"] == ["chatgpt"] and r["messages"] == 3
    conv = next(c for c in client.get("/api/conversations").json() if c["title"] == "Garden ideas")
    msgs = db.list_messages(conv["id"])
    assert [m["content"] for m in msgs] == ["What grows in shade?", "Ferns and hostas.", "[picture not imported]\nLike this one?"]
    assert abs(conv["updated_at"] - 1700000500.0) < 1
    assert client.post("/api/import/history", content=_zip(CHATGPT)).json() == {"added": 0, "skipped": 1, "messages": 0, "sources": []}
    r = client.post("/api/import/history", content=json.dumps(CLAUDE).encode()).json()
    assert r["added"] == 1 and r["sources"] == ["claude"]
    conv = next(c for c in client.get("/api/conversations").json() if c["title"] == "Bread baking")
    assert [m["role"] for m in db.list_messages(conv["id"])] == ["user", "assistant"]
    assert db.list_messages(conv["id"])[1]["content"] == "About 10 minutes."
    assert client.post("/api/import/history", content=b"not json").status_code == 400
    assert client.post("/api/import/history", content=_zip({"x": 1})[:0] or b"").status_code == 400
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("other.json", "[]")
    assert client.post("/api/import/history", content=bad.getvalue()).status_code == 400


def test_prompt_library(client):
    items = client.get("/api/prompts").json()
    assert any(p["title"] == "Explain like I'm new" for p in items)
    items = client.post("/api/prompts", json={"title": "Meal plan", "text": "Plan dinners for {number} people."}).json()
    pid = items[0]["id"]
    assert items[0]["title"] == "Meal plan"
    items = client.put(f"/api/prompts/{pid}", json={"title": "Meals", "text": "x {y}"}).json()
    assert next(p for p in items if p["id"] == pid)["title"] == "Meals"
    items = client.delete(f"/api/prompts/{pid}").json()
    assert all(p["id"] != pid for p in items)
    assert client.put("/api/prompts/nope", json={"title": "a", "text": "b"}).status_code == 404
