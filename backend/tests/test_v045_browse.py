"""v0.45.0 browser use: the locked browser, its safety rules and the AI's step loop."""
import asyncio
import http.server
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


class Script:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    async def __call__(self, messages, tools, params, on_text=None):
        self.seen.append(messages)
        await asyncio.sleep(0)
        if not self.replies:
            return {"content": "", "reasoning": "", "tool_calls": [], "finish": "stop"}
        r = self.replies.pop(0)
        if isinstance(r, str):
            return {"content": r, "reasoning": "", "tool_calls": [], "finish": "stop"}
        name, args = r
        return {"content": "", "reasoning": "", "finish": "tool_calls",
                "tool_calls": [{"id": f"c{len(self.seen)}", "name": name, "arguments": json.dumps(args)}]}


PAGE = {"url": "https://shop.example/", "title": "Shop", "text": "Welcome to the shop. Rubies 5 coins.", "scroll": 0,
        "height": 800, "vh": 800, "shot": b"\xff\xd8jpeg",
        "elements": [{"n": 1, "tag": "input", "type": "search", "label": "Search", "placeholder": "", "name": "q",
                      "autocomplete": "", "value": "", "in_form": True, "href": ""},
                     {"n": 2, "tag": "input", "type": "password", "label": "Password", "placeholder": "", "name": "pw",
                      "autocomplete": "", "value": "", "in_form": True, "href": ""},
                     {"n": 3, "tag": "button", "type": "", "label": "Buy now", "placeholder": "", "name": "",
                      "autocomplete": "", "value": "", "in_form": False, "href": ""},
                     {"n": 4, "tag": "a", "type": "", "label": "About us", "placeholder": "", "name": "",
                      "autocomplete": "", "value": "", "in_form": False, "href": "https://shop.example/about"}]}


class FakeDriver:
    def __init__(self):
        self.did = []

    async def start(self):
        self.did.append("start")

    async def open(self, url):
        self.did.append(("open", url))

    async def click(self, n):
        self.did.append(("click", n))

    async def type(self, n, text, enter):
        self.did.append(("type", n, text, enter))

    async def choose(self, n, option):
        self.did.append(("choose", n, option))

    async def scroll(self, down):
        self.did.append(("scroll", down))

    async def back(self):
        self.did.append("back")

    async def snapshot(self):
        return dict(PAGE)

    async def close(self):
        self.did.append("close")


@pytest.fixture()
def fake(monkeypatch):
    from burrow import browse, llm
    d = FakeDriver()
    monkeypatch.setattr(browse, "make_driver", lambda: d)
    monkeypatch.setattr(browse, "_public_url", lambda url: "127.0.0.1" not in url and "localhost" not in url)
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "ready", "ctx": 32768, "model_id": "m", "model_name": "Fake"})

    def use(replies):
        s = Script(replies)
        monkeypatch.setattr(llm.manager, "complete_tools", s)
        return s
    yield d, use
    end = time.time() + 5
    while browse.busy() and time.time() < end:
        time.sleep(0.05)
    asyncio.run(browse.close_driver()) if browse._driver.get("d") else None


def wait(client, tid, states, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        t = client.get(f"/api/browse/tasks/{tid}").json()
        if t["state"] in states:
            return t
        time.sleep(0.05)
    raise AssertionError(f"stuck in {t['state']}: {t['events'][-3:]}")


def test_safety_rules():
    from burrow import browse
    els = {e["n"]: e for e in PAGE["elements"]}
    assert browse._secret_box(els[2]) and not browse._secret_box(els[1])
    assert browse._risky_click(els[3]) and not browse._risky_click(els[4])
    assert browse._risky_click({"tag": "button", "type": "submit", "label": "Go", "name": "", "in_form": True, "href": ""})
    assert not browse._risky_click({"tag": "button", "type": "submit", "label": "Search", "name": "", "in_form": True, "href": ""})
    assert not browse._public_url("http://127.0.0.1:7700/api/settings")
    assert not browse._public_url("file:///etc/passwd") and not browse._public_url("chrome://settings")
    text = browse._snapshot_text(PAGE)
    assert '[3] button "Buy now"' in text and "Page words (part 1 of 1)" in text and "Address: https://shop.example/" in text


def test_steps_secret_refused_risky_click_asks(client, fake):
    d, use = fake
    s = use([("open", {"url": "shop.example"}),
             ("type", {"n": 2, "text": "hunter2"}),
             ("type", {"n": 1, "text": "rubies", "enter": True}),
             ("click", {"n": 3}),
             ("open", {"url": "http://127.0.0.1:7700/"}),
             ("finish", {"answer": "Rubies cost 5 coins."})])
    t = client.post("/api/browse/start", json={"text": "How much are rubies?"}).json()
    tid = t["id"]
    t = wait(client, tid, ("waiting_ok",))
    ok = next(e for e in t["events"] if e["kind"] == "ok" and e["state"] == "pending")
    assert "Buy now" in ok["text"]
    assert ("open", "https://shop.example") in d.did
    assert not any(x[0] == "type" and x[1] == 2 for x in d.did if isinstance(x, tuple))  # never typed the password
    assert ("type", 1, "rubies", True) in d.did  # a search box needs no Allow
    assert client.post(f"/api/browse/tasks/{tid}/answer", json={"event": ok["n"], "allow": False}).json()["ok"]
    t = wait(client, tid, ("done",))
    assert ("click", 3) not in d.did
    assert t["events"][-1]["kind"] == "done" and "5 coins" in t["events"][-1]["text"]
    tools = [m["content"] for m in s.seen[-1] if m["role"] == "tool"]
    assert any("never types" in x for x in tools) and any("Ben said no" in x for x in tools)
    assert any("public internet" in x for x in tools)
    shots = [e["shot"] for e in t["events"] if e["kind"] == "step" and e.get("shot")]
    assert shots and client.get(f"/api/browse/tasks/{tid}/shot/{shots[0]}").content == b"\xff\xd8jpeg"
    assert "messages" not in t
    assert any(x["id"] == tid for x in client.get("/api/browse/tasks").json())
    # older page views are shortened, the newest is whole
    from burrow import browse
    long_ = "line\n" * 200
    trimmed = browse._trim([{"role": "tool", "content": long_}, {"role": "tool", "content": long_}])
    assert "[older page view shortened]" in trimmed[0]["content"] and trimmed[1]["content"] == long_
    assert client.delete(f"/api/browse/tasks/{tid}").json()["ok"]
    assert client.get(f"/api/browse/tasks/{tid}").status_code == 404


def test_offline_setting_stops_it(client, fake):
    from burrow import db
    db.set_setting("online_checks", "off")
    try:
        assert client.post("/api/browse/start", json={"text": "x"}).status_code == 409
        assert client.get("/api/browse/status").json()["online"] is False
    finally:
        db.set_setting("online_checks", "updates")


def _real_browser_works():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
        return True
    except Exception:  # noqa: BLE001
        return False


HTML = b"""<!doctype html><title>Test page</title><h1>Rubies</h1><p>A ruby costs 5 coins.</p>
<form action="/found"><input name="q" placeholder="Search"><button>Search</button></form>
<a href="/about">About</a><input type="password" name="pw">"""


@pytest.mark.skipif(not _real_browser_works(), reason="no real browser on this machine")
def test_real_locked_browser(monkeypatch):
    from burrow import browse

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = HTML if self.path == "/" else f"<title>Found</title><p>You asked {self.path}</p>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"

    async def go():
        d = browse.make_driver()
        await d.start()
        try:
            # locked: this PC's pages are blocked
            with pytest.raises(browse.BrowseError):
                await d.open(url)
            monkeypatch.setattr(browse, "_allow_local", True)
            d.ok_hosts.clear()
            await d.open(url)
            snap = await d.snapshot()
            assert snap["title"] == "Test page" and "5 coins" in snap["text"] and snap["shot"][:2] == b"\xff\xd8"
            box = next(e for e in snap["elements"] if e.get("name") == "q")
            assert browse._secret_box(next(e for e in snap["elements"] if e.get("type") == "password"))
            await d.type(box["n"], "ruby", True)
            snap = await d.snapshot()
            assert snap["title"] == "Found" and "q=ruby" in snap["text"]
        finally:
            await d.close()
            srv.shutdown()
    asyncio.run(go())


def test_take_over_then_hand_back(client, fake, monkeypatch):
    """v0.97.0 (batch 17, 10): you click and type in the AI's browser, then it carries on."""
    d, use = fake

    class Keys:
        def __init__(self):
            self.typed, self.pressed = [], []

        async def type(self, text, delay=0):
            self.typed.append(text)

        async def press(self, key):
            self.pressed.append(key)

    class Page:
        keyboard = Keys()

        async def evaluate(self, js, *a):
            return [1000, 800]

    d.page = Page()

    async def click_at(x, y):
        d.did.append(("click_at", x, y))

    async def settle():
        return None
    d.click_at, d._settle = click_at, settle
    s = use([("open", {"url": "shop.example"}), "Waiting for you.", ("finish", {"answer": "Signed up for the newsletter."})])
    tid = client.post("/api/browse/start", json={"text": "Find the newsletter"}).json()["id"]
    wait(client, tid, ("idle", "done"))
    t = client.post(f"/api/browse/tasks/{tid}/take").json()
    assert t["state"] == "yours"
    client.post(f"/api/browse/tasks/{tid}/take/act", json={"kind": "click", "x": 0.5, "y": 0.25})
    client.post(f"/api/browse/tasks/{tid}/take/act", json={"kind": "type", "text": "me@example.com"})
    t = client.post(f"/api/browse/tasks/{tid}/take/act", json={"kind": "key", "key": "Enter"}).json()
    assert ("click_at", 500, 200) in d.did and d.page.keyboard.typed == ["me@example.com"]
    assert d.page.keyboard.pressed == ["Enter"]
    assert not any("me@example.com" in (e.get("text") or "") for e in t["events"])  # what you type isn't logged
    assert client.post(f"/api/browse/tasks/{tid}/take/act", json={"kind": "key", "key": "F12"}).status_code == 400
    assert client.post(f"/api/browse/tasks/{tid}/hand-back", json={"text": ""}).json()["ok"]
    t = wait(client, tid, ("done",))
    note = [m["content"] for m in s.seen[-1] if m["role"] == "user"][-1]
    assert "took over the browser" in note and "You clicked on the page; You typed some text; You pressed Enter" in note
    client.delete(f"/api/browse/tasks/{tid}")
