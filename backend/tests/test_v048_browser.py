"""v0.48: the browser in a chat, the browser that sees the page, and saving what it found to a project."""
import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from test_v045_browse import PAGE, FakeDriver, Script


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def fake(monkeypatch):
    from burrow import browse, llm
    d = FakeDriver()

    async def element_at(x, y):
        return {"n": 0, "tag": "button", "type": "", "label": "Pay now", "name": "", "href": "", "in_form": False}

    async def click_at(x, y):
        d.did.append(("click_at", x, y))
    d.element_at, d.click_at = element_at, click_at
    monkeypatch.setattr(browse, "make_driver", lambda: d)
    monkeypatch.setattr(browse, "_public_url", lambda url: "127.0.0.1" not in url)
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "ready", "ctx": 32768, "model_id": "m", "model_name": "Fake"})

    def use(replies, sees=False):
        s = Script(replies)
        monkeypatch.setattr(llm.manager, "complete_tools", s)
        monkeypatch.setattr(llm.manager, "can_see", lambda: sees)
        return s
    yield d, use
    end = time.time() + 5
    while browse.busy() and time.time() < end:
        time.sleep(0.05)
    if browse._driver.get("d"):
        asyncio.run(browse.close_driver())


def test_browser_in_a_chat_skips_big_clicks_and_hands_back_what_it_found(client, fake):
    from burrow import browse
    d, use = fake
    s = use([("open", {"url": "shop.example"}), ("click", {"n": 3}), ("finish", {"answer": "Rubies cost 5 coins."})])

    async def go():
        out = []
        async for item in browse.in_chat("How much are rubies on shop.example?", "conv1"):
            out.append(item)
        return out
    out = asyncio.run(go())
    steps = [x for x in out if x[0] == "step"]
    assert any("Opened https://shop.example" in x[2] for x in steps)
    assert any(x[2].startswith("Skipped: Click “Buy now”") and x[3] == "error" for x in steps)
    assert ("click", 3) not in d.did  # nothing waits for an Allow in a chat: the big click is skipped
    result = next(x for x in out if x[0] == "result")
    assert "Rubies cost 5 coins." in result[2] and "https://shop.example/" in result[2]
    assert "comes from a chat" in s.seen[0][1]["content"]
    t = browse.load(result[1])
    assert t["chat"] == "conv1" and t["state"] == "done"  # it shows on the Browser page too


def test_browser_that_sees_gets_the_page_picture_and_can_click_by_looking(client, fake):
    d, use = fake
    s = use([("open", {"url": "shop.example"}), ("click_at", {"x": 640, "y": 300}),
             ("click_at", {"x": 5000, "y": 1}), ("finish", {"answer": "Done."})], sees=True)
    tid = client.post("/api/browse/start", json={"text": "Look at the shop"}).json()["id"]
    end = time.time() + 10
    while True:
        t = client.get(f"/api/browse/tasks/{tid}").json()
        if t["state"] == "waiting_ok" or time.time() > end:
            break
        time.sleep(0.05)
    ok = next(e for e in t["events"] if e["kind"] == "ok" and e["state"] == "pending")
    assert "Pay now" in ok["text"]  # a click picked by looking is still checked for buying
    client.post(f"/api/browse/tasks/{tid}/answer", json={"event": ok["n"], "allow": True})
    end = time.time() + 10
    while client.get(f"/api/browse/tasks/{tid}").json()["state"] != "done" and time.time() < end:
        time.sleep(0.05)
    assert ("click_at", 640, 300) in d.did
    pic = s.seen[1][-1]
    assert pic["role"] == "user" and pic["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "picture of the page" in s.seen[1][0]["content"]
    tools = [m["content"] for m in s.seen[-1] if m["role"] == "tool"]
    assert any("outside the page picture" in x for x in tools)
    # without a model that can see, there is no picture and no click_at
    s2 = use([("finish", {"answer": "ok"})], sees=False)
    client.post(f"/api/browse/tasks/{tid}/say", json={"text": "again"})
    end = time.time() + 10
    while not s2.seen and time.time() < end:
        time.sleep(0.05)
    assert all(m["role"] != "user" or isinstance(m["content"], str) for m in s2.seen[0])


def test_save_what_it_found_to_a_project(client, fake):
    from burrow import db
    d, use = fake
    use([("open", {"url": "shop.example"}), ("finish", {"answer": "Rubies cost 5 coins."})])
    tid = client.post("/api/browse/start", json={"text": "Ruby prices"}).json()["id"]
    end = time.time() + 10
    while client.get(f"/api/browse/tasks/{tid}").json()["state"] != "done" and time.time() < end:
        time.sleep(0.05)
    pid = client.post("/api/projects", json={"name": "Shop notes"}).json()["id"]
    r = client.post(f"/api/browse/tasks/{tid}/to-project", json={"project_id": pid}).json()
    assert r["ok"] and "5 coins" in r["note"]["content"] and "shop.example" in r["note"]["content"]
    assert "Ruby prices" in db.get_note(r["note"]["id"])["title"]
    assert client.get(f"/api/browse/tasks/{tid}").json()["saved_to"] == pid
    assert client.post(f"/api/browse/tasks/{tid}/to-project", json={"project_id": "nope"}).status_code == 404


def test_chat_with_the_browser_switch(client, monkeypatch, tmp_path):
    import json as _json
    from burrow import browse, config
    from conftest import write_gguf
    write_gguf(config.LLM_DIR / "bw__Test-GGUF" / "bw-Q4_K_M.gguf")
    client.post("/api/models/scan")
    bodies = tmp_path / "bodies.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    m = next(x for x in client.get("/api/models").json() if x["repo"] == "bw/Test-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192})

    async def fake_in_chat(text, chat_id):
        yield "step", "browser", "Opened https://shop.example", "done"
        yield "result", "x", "WHAT BURROW'S BROWSER FOUND: rubies cost 5 coins", "done"
    monkeypatch.setattr(browse, "in_chat", fake_in_chat)
    cid = client.post("/api/conversations", json={}).json()["id"]
    with client.stream("POST", f"/api/conversations/{cid}/chat", json={"content": "ruby price?", "browser": True}) as r:
        text = "".join(r.iter_text())
    assert "Opened https://shop.example" in text
    sent = _json.loads(bodies.read_text().splitlines()[-1])["messages"]
    assert any("rubies cost 5 coins" in (x["content"] if isinstance(x["content"], str) else "") for x in sent)
