"""v0.10.1: private web search + page reading (coding helper and chats with Web on), talk-first tasks, Build this in Code."""
import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from test_coder import Script, pending, wait_state


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def fake_web(monkeypatch):
    from burrow import websearch
    seen = {"search": [], "read": []}

    async def search(q, n=6):
        seen["search"].append(q)
        return [{"title": "Fabric docs", "url": "https://docs.fabricmc.net/", "snippet": "Minecraft 26.3"},
                {"title": "Example", "url": "https://example.org/x", "snippet": "more"}]

    async def read(url, limit=12000):
        seen["read"].append(url)
        return {"url": url, "title": "Page", "text": "Loom 1.19 is current."}

    monkeypatch.setattr(websearch, "search", search)
    monkeypatch.setattr(websearch, "read", read)
    return seen


@pytest.fixture()
def fake_model(monkeypatch):
    from burrow import coder, llm

    async def no_load(t):
        return None

    monkeypatch.setattr(coder, "ensure_model", no_load)
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "ready", "ctx": 32768, "model_id": "m",
                                                         "model_name": "Fake coder"})

    def use(replies):
        s = Script(replies)
        monkeypatch.setattr(llm.manager, "complete_tools", s)
        return s
    return use


def test_page_text_and_queries():
    from burrow import websearch
    title, text = websearch.html_to_text("<html><head><title>T &amp; Co</title><style>x{}</style></head><body>"
                                         "<nav>menu</nav><h1>Hello</h1><p>One   two</p><script>evil()</script>"
                                         "<ul><li>a</li></ul></body></html>")
    assert title == "T & Co" and "## Hello" in text and "One two" in text and "- a" in text
    assert "evil" not in text and "menu" not in text
    assert websearch._queries("NONE") == []
    assert websearch._queries("1. fabric loom version\n- Query 2: minecraft 26.3 java\nthird") == \
        ["fabric loom version", "minecraft 26.3 java"]


@pytest.mark.parametrize("url", ["http://127.0.0.1:7700/api/settings", "http://localhost/x", "http://192.168.1.1/",
                                 "http://10.0.0.5/", "http://[::1]/", "http://169.254.169.254/latest/meta-data"])
def test_reading_never_reaches_this_pc_or_home_network(url):
    from burrow import websearch
    with pytest.raises(websearch.WebError):
        asyncio.run(websearch.read(url))


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://x.org/", "javascript:alert(1)", "https://a:b@x.org/"])
def test_only_plain_web_addresses(url):
    from burrow import websearch
    with pytest.raises(websearch.WebError):
        websearch.check_url(url)


def test_helper_asks_before_the_web_then_can_be_trusted(client, fake_model, fake_web):
    pid = client.post("/api/code/projects", json={"name": "Web", "starter": "empty"}).json()["project"]["id"]
    s = fake_model([("web_search", {"query": "fabric latest minecraft"}),
                    ("read_page", {"url": "https://docs.fabricmc.net/"}),
                    ("web_search", {"query": "neoforge"}),
                    ("finish", {"summary": "Looked it up."})])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "check versions"}).json()["id"]
    t = wait_state(client, tid, ("waiting_ok",))
    w = pending(t, "web")
    assert w["what"] == "web_search" and w["target"] == "fabric latest minecraft" and not fake_web["search"]
    client.post(f"/api/code/tasks/{tid}/answer", json={"event": w["n"], "allow": True})
    t = wait_state(client, tid, ("waiting_ok",))
    w2 = pending(t, "web")
    assert w2["what"] == "read_page"
    client.post(f"/api/code/tasks/{tid}/answer", json={"event": w2["n"], "allow": True, "all_web": True})
    t = wait_state(client, tid, ("done",))
    assert fake_web["search"] == ["fabric latest minecraft", "neoforge"]  # third one didn't ask: web switched on
    assert t["allow_web"] is True
    tools = [m["content"] for m in s.seen[-1] if m["role"] == "tool"]
    assert "https://docs.fabricmc.net/" in tools[0] and "Loom 1.19" in tools[1]
    assert "The web is ON" in s.seen[-1][0]["content"]


def test_web_off_by_default_and_skip_keeps_going(client, fake_model, fake_web):
    pid = client.post("/api/code/projects", json={"name": "Web2", "starter": "empty"}).json()["project"]["id"]
    s = fake_model([("web_search", {"query": "x"}), "Fine, no web."])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "x"}).json()["id"]
    t = wait_state(client, tid, ("waiting_ok",))
    assert t["allow_web"] is False and "The web is OFF" in s.seen[0][0]["content"]
    client.post(f"/api/code/tasks/{tid}/answer", json={"event": pending(t, "web")["n"], "allow": False})
    wait_state(client, tid, ("idle",))
    assert fake_web["search"] == []


def test_talk_first_then_start_building(client, fake_model, fake_web):
    s = fake_model([("update_plan", {"steps": [{"text": "Set up the Fabric starter"}, {"text": "Add a ruby"}]}),
                    "Here's the plan. Press Start building when you're happy."])
    r = client.post("/api/code/start", json={"text": "I want a mod with rubies", "web": True}).json()
    tid, pid = r["task"], r["project"]["id"]
    t = wait_state(client, tid, ("idle",))
    assert t["mode"] == "talk" and t["allow_web"] is True and t["plan"][1]["text"] == "Add a ruby"
    from burrow import coder
    assert "TALK mode" in s.seen[0][0]["content"]
    # in talk mode a change is refused without touching files
    s2 = fake_model([("write_file", {"path": "a.txt", "content": "x"})])
    client.post(f"/api/code/tasks/{tid}/say", json={"text": "just write it"})
    t = wait_state(client, tid, ("idle",))
    assert not (coder.project_root(pid) / "a.txt").exists()
    assert "Start building" in t["events"][-1]["text"]
    s3 = fake_model([("write_file", {"path": "a.txt", "content": "x"}), ("finish", {"summary": "Built."}),
                     ("finish", {"summary": "Built."})])  # the plan's steps are still open: asked once
    client.post(f"/api/code/tasks/{tid}/trust", json={"allow_edits": True})
    assert client.post(f"/api/code/tasks/{tid}/build").json()["ok"]
    t = wait_state(client, tid, ("done",))
    assert t["mode"] == "build" and (coder.project_root(pid) / "a.txt").read_text() == "x"
    assert "TALK mode" not in s3.seen[0][0]["content"]
    assert any(m["content"].startswith("I want a mod") for m in s3.seen[0] if m["role"] == "user")  # same conversation


def test_build_this_in_code_from_a_project_chat(client, fake_model):
    from burrow import db
    proj = client.post("/api/projects", json={"name": "Mods"}).json()
    conv = db.create_conversation("Ruby ideas", None, "", project_id=proj["id"])
    db.add_message(conv["id"], "user", "ideas for a ruby mod?")
    reply = db.add_message(conv["id"], "assistant", "A ruby ore, ruby tools and a ruby block.")
    s = fake_model(["What Minecraft version do you play?"])
    r = client.post("/api/code/from-chat", json={"conversation_id": conv["id"], "message_id": reply["id"]}).json()
    t = wait_state(client, r["task"], ("idle",))
    assert t["mode"] == "talk" and r["project"]["burrow_project"] == proj["id"]
    first = next(m for m in s.seen[0] if m["role"] == "user")["content"]
    assert "ruby tools" in first and "Ruby ideas" in first and "ideas for a ruby mod" in first
    linked = client.get("/api/code/projects", params={"burrow_project": proj["id"]}).json()
    assert [p["id"] for p in linked] == [r["project"]["id"]]


def test_chat_with_web_on_searches_and_cites(client, fake_web):
    from burrow import db, websearch
    from conftest import write_gguf
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Web-GGUF" / "web-Q4_K_M.gguf")
    main.scan_local_models()
    m = next(x for x in db.list_models() if x["repo"] == "someone/Web-GGUF")
    assert client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"web": False}})
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "what is the newest minecraft?"})
    assert "Searching the web" not in r.text and not fake_web["search"]  # Web switched off: never searches
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {}})
    client.put("/api/settings", json={"web_auto": True})
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hi there, how are you"})
    assert not fake_web["search"] and "Deciding whether" not in r.text  # automatic: small talk never goes online
    client.put("/api/settings", json={"web_auto": False})
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"web": True}})
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "what is the newest minecraft?"})
    assert "Searching the web" in r.text and 1 <= len(fake_web["search"]) <= 2
    assert fake_web["read"][:1] == ["https://docs.fabricmc.net/"]
    client.post("/api/models/unload")


def test_old_years_are_dropped_and_date_is_given(monkeypatch):
    from datetime import datetime, timezone
    from burrow import autoupdate, websearch
    monkeypatch.setattr(autoupdate, "local_now", lambda now=None: datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert websearch._drop_old_years("Latest Minecraft version 2024", "What is the newest Minecraft version?") == \
        "Latest Minecraft version"
    assert websearch._drop_old_years("minecraft 2024 updates", "what changed in 2024?") == "minecraft 2024 updates"
    assert websearch._drop_old_years("news 2026", "news") == "news 2026"
    assert "2026" in websearch.today()


def test_research_skips_video_pages_and_says_results_win(monkeypatch):
    from burrow import websearch
    opened = []

    async def search(q, n=6):
        return [{"title": "Video", "url": "https://www.youtube.com/watch?v=1", "snippet": "v"},
                {"title": "Official", "url": "https://www.minecraft.net/x", "snippet": "26.3"}]

    async def read(url, limit=12000):
        opened.append(url)
        return {"url": url, "title": "", "text": "Minecraft 26.3 is out"}

    async def stream(msgs, params):
        assert "Today's date is" in msgs[0]["content"]
        yield {"type": "content", "text": "Latest Minecraft version 2024"}

    monkeypatch.setattr(websearch, "search", search)
    monkeypatch.setattr(websearch, "read", read)

    async def go():
        return [x async for x in websearch.research("What is the newest Minecraft version?", [], stream)]
    out = asyncio.run(go())
    assert opened == ["https://www.minecraft.net/x"]
    assert any("“Latest Minecraft version”" in x[2] for x in out if x[0] == "step")
    block = out[-1][2]
    assert "results win" in block and "Today's date is" in block and "youtube" in block  # snippet kept, page not opened


def test_deep_research_plans_fills_gaps_and_reads_many(monkeypatch):
    """v0.23.0 Research mode: several planned searches, a gap check, more pages, a report block with numbers."""
    from burrow import websearch
    searched, opened = [], []

    async def search(q, n=6):
        searched.append(q)
        return [{"title": f"{q} {i}", "url": f"https://site{len(searched)}-{i}.org/", "snippet": "s"} for i in range(3)]

    async def read(url, limit=12000):
        opened.append(url)
        return {"url": url, "title": "", "text": "page " * 10}

    calls = []

    async def stream(msgs, params):
        calls.append(msgs[0]["content"])
        text = "a\nb\nc\nd" if "planning" in msgs[0]["content"] else "e"
        yield {"type": "content", "text": text}

    monkeypatch.setattr(websearch, "search", search)
    monkeypatch.setattr(websearch, "read", read)

    async def go():
        return [x async for x in websearch.deep_research("How do solar panels work?", stream, room_chars=30000)]
    out = asyncio.run(go())
    assert searched == ["a", "b", "c", "d", "e"] and len(calls) == 3  # v0.42.0: a second gap check finds nothing new
    assert 3 <= len(opened) <= 10
    kind, _, block, _ = out[-1]
    assert kind == "found" and "RESEARCH RESULTS" in block and "[1]" in block and "5 searches" in block


def test_research_flag_on_chat(client, fake_web, monkeypatch):
    from burrow import config, db, main
    from conftest import write_gguf
    write_gguf(config.LLM_DIR / "someone__Web-GGUF" / "web-Q4_K_M.gguf")
    main.scan_local_models()
    m = next(x for x in db.list_models() if x["repo"] == "someone/Web-GGUF")
    assert client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "compare heat pumps", "research": True})
    assert "Planning the research" in r.text and fake_web["search"] and fake_web["read"]
    client.put("/api/settings", json={"online_checks": "off"})
    fake_web["search"].clear()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "compare heat pumps", "research": True})
    assert "going online is off" in r.text and not fake_web["search"]
    client.put("/api/settings", json={"online_checks": "updates"})
    client.post("/api/models/unload")


def test_research_weighs_both_sides(monkeypatch):
    """v0.97.0: a question with more than one fair answer is searched for and against, and the report weighs them."""
    from burrow import db, websearch
    assert websearch.both_sides("Should I buy a heat pump or a gas boiler?")
    assert websearch.both_sides("Does intermittent fasting really work?")
    assert not websearch.both_sides("How do solar panels work?")
    systems = []

    async def search(q, n=6):
        return [{"title": q, "url": f"https://x.org/{abs(hash(q))}", "snippet": "s"}]

    async def read(url, limit=12000):
        return {"url": url, "title": "", "text": "page"}

    async def stream(msgs, params):
        systems.append(msgs[0]["content"])
        yield {"type": "content", "text": "for\nagainst\nexperts\npeople" if len(systems) == 1 else "NONE"}

    monkeypatch.setattr(websearch, "search", search)
    monkeypatch.setattr(websearch, "read", read)

    async def go(q):
        return [x async for x in websearch.deep_research(q, stream, room_chars=30000)]
    out = asyncio.run(go("Is a standing desk worth it?"))
    assert "AGAINST" in systems[0]
    assert any("for and against" in x[2] for x in out if x[0] == "step")
    assert "The case against" in out[-1][2]
    db.set_setting("both_sides", False)
    systems.clear()
    out = asyncio.run(go("Is a standing desk worth it?"))
    assert "AGAINST" not in systems[0] and "The case against" not in out[-1][2]
    db.set_setting("both_sides", True)
