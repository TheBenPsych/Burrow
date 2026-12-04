"""Stage 8: the coding helper (projects, safe paths, the agent loop with approvals and caps) and its sandbox."""
import asyncio
import io
import json
import time
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


class Script:
    """A pretend model: hands out the queued replies one by one."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    async def __call__(self, messages, tools, params, on_text=None):
        self.seen.append(messages)
        await asyncio.sleep(0)
        if not self.replies:
            return {"content": "All done.", "reasoning": "", "tool_calls": [], "finish": "stop"}
        r = self.replies.pop(0)
        if isinstance(r, str):
            return {"content": r, "reasoning": "", "tool_calls": [], "finish": "stop"}
        name, args = r
        return {"content": "", "reasoning": "", "finish": "tool_calls",
                "tool_calls": [{"id": f"c{len(self.seen)}", "name": name, "arguments": json.dumps(args)}]}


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


def wait_state(client, tid, states, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        t = client.get(f"/api/code/tasks/{tid}").json()
        if t["state"] in states:
            return t
        time.sleep(0.05)
    raise AssertionError(f"task stuck in {t['state']}: {t['events'][-3:]}")


def pending(t, kind):
    return next(e for e in t["events"] if e["kind"] == kind and e.get("state") == "pending")


def test_safe_paths(tmp_path):
    from burrow import coder
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.txt").write_text("x")
    assert coder.safe_path(root, "a.txt") == (root / "a.txt").resolve()
    assert coder.safe_path(root, "/work/a.txt") == (root / "a.txt").resolve()
    for bad in ("../x", "/etc/passwd", "a/../../x", "C:/Windows", "..\\..\\x"):
        with pytest.raises(coder.PathError):
            coder.safe_path(root, bad)
    (root / "link").symlink_to(tmp_path)  # a link pointing out of the project
    with pytest.raises(coder.PathError):
        coder.safe_path(root, "link/secret")


def test_project_files_zip_and_preview(client):
    r = client.post("/api/code/projects", json={"name": "Page", "starter": "web"}).json()
    pid = r["project"]["id"]
    from burrow import coder
    root = coder.project_root(pid)
    (root / "designs").mkdir()
    (root / "designs" / "tex.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 20)
    (root / "designs" / "s.css").write_text("body{color:red}")
    (root / "designs" / "items.html").write_text(
        '<link rel="stylesheet" href="s.css"><img src="tex.png"><img src="https://evil.example/x.png">'
        '<img src="../../../etc/passwd">')
    (root / "build" / "libs").mkdir(parents=True)
    (root / "build" / "libs" / "mymod-1.0.jar").write_bytes(b"PK")
    (root / "build" / "libs" / "mymod-1.0-sources.jar").write_bytes(b"PK")
    p = client.get(f"/api/code/projects/{pid}").json()
    paths = [f["path"] for f in p["files"]]
    assert "index.html" in paths and "build" in paths and "build/libs" not in paths  # build output isn't opened
    assert [j["name"] for j in p["jars"]] == ["mymod-1.0.jar"]
    html = client.get(f"/api/code/projects/{pid}/preview", params={"path": "designs/items.html"}).json()["html"]
    assert "data:image/png;base64," in html and "<style>body{color:red}</style>" in html
    assert "https://evil.example/x.png" in html  # left alone (the preview frame has no network anyway)
    assert "../../../etc/passwd" in html  # outside the project: not inlined
    assert client.get(f"/api/code/projects/{pid}/file", params={"path": "../../burrow.db"}).status_code == 400
    assert client.get(f"/api/code/projects/{pid}/file", params={"path": "index.html"}).json()["text"].startswith("<!doctype")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/code/projects/{pid}/zip").content))
    names = z.namelist()
    assert "Page/index.html" in names and not any("/build/" in n for n in names)
    assert client.delete(f"/api/code/projects/{pid}").status_code == 400  # needs confirm
    assert client.delete(f"/api/code/projects/{pid}", params={"confirm": "delete"}).json()["ok"]
    assert not root.exists()


def test_upload_zip_is_unpacked_safely(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mymod/src/Main.java", "class Main {}")
        z.writestr("mymod/../../evil.txt", "nope")
        info = zipfile.ZipInfo("mymod/link")
        info.external_attr = 0o120777 << 16
        z.writestr(info, "/etc/passwd")
    r = client.post("/api/code/projects/upload", params={"name": "Up"}, content=buf.getvalue()).json()
    from burrow import coder
    root = coder.project_root(r["project"]["id"])
    assert (root / "src" / "Main.java").read_text() == "class Main {}"
    assert not (root / "link").exists() and not (root.parent / "evil.txt").exists()
    assert client.post("/api/code/projects/upload", content=b"not a zip").status_code == 400


def test_agent_reads_edits_with_approval_and_finishes(client, fake_model):
    pid = client.post("/api/code/projects", json={"name": "Agent", "starter": "web"}).json()["project"]["id"]
    s = fake_model([
        ("update_plan", {"steps": [{"text": "Change the title"}, {"text": "Check it"}]}),
        ("read_file", {"path": "index.html"}),
        ("edit_file", {"path": "index.html", "old_text": "<h1>Agent</h1>", "new_text": "<h1>Hello</h1>"}),
        ("write_file", {"path": "notes/readme.txt", "content": "hi"}),
        ("update_plan", {"steps": [{"text": "Change the title", "done": True}, {"text": "Check it", "done": True}]}),
        ("finish", {"summary": "Changed the title."}),
    ])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "Make the title say Hello"}).json()["id"]
    t = wait_state(client, tid, ("waiting_ok",))
    ch = pending(t, "change")
    assert ch["path"] == "index.html" and "-  <h1>Agent</h1>" in ch["diff"] and "+  <h1>Hello</h1>" in ch["diff"]
    from burrow import coder
    root = coder.project_root(pid)
    assert "<h1>Agent</h1>" in (root / "index.html").read_text()  # nothing saved before Allow
    assert client.post(f"/api/code/tasks/{tid}/answer", json={"event": ch["n"], "allow": True, "all_edits": True}).json()["ok"]
    t = wait_state(client, tid, ("done",))
    assert "<h1>Hello</h1>" in (root / "index.html").read_text()
    assert (root / "notes" / "readme.txt").read_text() == "hi"  # second change went through: "allow all changes"
    kinds = [e["kind"] for e in t["events"]]
    assert kinds[0] == "you" and "plan" in kinds and kinds[-1] == "done"
    assert next(e for e in t["events"] if e.get("path") == "notes/readme.txt")["state"] == "auto"
    assert "Change the title" in s.seen[-1][0]["content"]  # the plan is in the system prompt every step
    tool_msgs = [m for m in s.seen[-1] if m["role"] == "tool"]
    assert any(m["content"].startswith("1: <!doctype html>") for m in tool_msgs)  # read_file gave numbered lines
    assert "messages" not in t  # the model's memory isn't sent to the page


def test_skipped_change_is_not_saved_and_follow_up_continues(client, fake_model):
    pid = client.post("/api/code/projects", json={"name": "Skip", "starter": "web"}).json()["project"]["id"]
    s = fake_model([("write_file", {"path": "index.html", "content": "gone"}), "OK, I left it alone."])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "wipe it"}).json()["id"]
    ch = pending(wait_state(client, tid, ("waiting_ok",)), "change")
    client.post(f"/api/code/tasks/{tid}/answer", json={"event": ch["n"], "allow": False, "note": "keep it"})
    t = wait_state(client, tid, ("idle",))
    from burrow import coder
    assert "<h1>Skip</h1>" in (coder.project_root(pid) / "index.html").read_text()
    assert any(e["kind"] == "say" and "left it alone" in e["text"] for e in t["events"])
    tool = next(m for m in s.seen[-1] if m["role"] == "tool")
    assert "NOT changed" in tool["content"] and "keep it" in tool["content"]
    fake_model([("finish", {"summary": "Fine."})])
    assert client.post(f"/api/code/tasks/{tid}/say", json={"text": "thanks"}).json()["ok"]
    assert wait_state(client, tid, ("done",))["events"][-1]["text"] == "Fine."


def test_commands_need_approval_and_failures_are_capped(client, fake_model, monkeypatch):
    from burrow import coder, sandbox
    runs = []

    async def fake_run(project_id, command, *, internet, on_output, handle=None):
        runs.append((command, internet))
        on_output("\x1b[31merror: cannot find symbol\x1b[0m\r\nBUILD FAILED\n")
        return {"exit": 1, "seconds": 0.1, "timed_out": False, "oom": False, "stopped": False}

    monkeypatch.setattr(sandbox, "run", fake_run)
    pid = client.post("/api/code/projects", json={"name": "Fail", "starter": "empty"}).json()["project"]["id"]
    fake_model([("run", {"command": f"./gradlew build --try {i}", "why": "Build", "internet": i == 0})
                for i in range(10)])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "build"}).json()["id"]
    t = wait_state(client, tid, ("waiting_ok",))
    r = pending(t, "run")
    assert r["internet"] is True and r["why"] == "Build" and not runs  # nothing runs before Allow
    # Allow, but without internet, and allow later offline commands without asking
    client.post(f"/api/code/tasks/{tid}/answer", json={"event": r["n"], "allow": True, "internet": False, "all_runs": True})
    t = wait_state(client, tid, ("idle",))
    assert runs[0] == ("./gradlew build --try 0", False)
    assert len(runs) == coder.FAIL_LIMIT  # stopped itself after 4 failures in a row
    assert t["events"][-1]["kind"] == "stuck"
    first = next(e for e in t["events"] if e["kind"] == "run")
    assert first["exit"] == 1 and "BUILD FAILED" in first["output"] and "\x1b" not in first["output"]


def test_same_call_three_times_stops(client, fake_model):
    pid = client.post("/api/code/projects", json={"name": "Loop", "starter": "web"}).json()["project"]["id"]
    fake_model([("read_file", {"path": "index.html"})] * 5)
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "loop"}).json()["id"]
    t = wait_state(client, tid, ("idle",))
    assert t["events"][-1]["kind"] == "stuck"
    assert sum(1 for e in t["events"] if e["kind"] == "look") == 3


def test_stop_button_and_one_task_at_a_time(client, fake_model):
    pid = client.post("/api/code/projects", json={"name": "Stop", "starter": "web"}).json()["project"]["id"]
    fake_model([("write_file", {"path": "x.txt", "content": "1"})])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "go"}).json()["id"]
    wait_state(client, tid, ("waiting_ok",))
    assert client.get("/api/busy").json()["reasons"]  # updates and shutdown wait for it
    r = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "another"})
    assert r.status_code == 409
    client.post(f"/api/code/tasks/{tid}/stop")
    t = wait_state(client, tid, ("stopped",))
    assert all(e.get("state") != "pending" for e in t["events"])
    from burrow import coder
    assert not (coder.project_root(pid) / "x.txt").exists()


def test_bad_paths_and_json_are_reported_to_the_model(client, fake_model):
    pid = client.post("/api/code/projects", json={"name": "Bad", "starter": "web"}).json()["project"]["id"]
    s = fake_model([("read_file", {"path": "../../burrow.db"}), ("nope", {}), "done"])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "x"}).json()["id"]
    wait_state(client, tid, ("idle",))
    tools = [m["content"] for m in s.seen[-1] if m["role"] == "tool"]
    assert "outside the project" in tools[0] and "no tool called" in tools[1]


def test_trim_keeps_the_newest_and_pairs():
    from burrow import coder
    msgs = [{"role": "user", "content": "goal"}]
    for i in range(40):
        msgs.append({"role": "assistant", "content": "", "tool_calls": [{"id": str(i), "type": "function",
                                                                       "function": {"name": "read_file", "arguments": "{}"}}]})
        msgs.append({"role": "tool", "tool_call_id": str(i), "content": "x" * 5000})
    out = coder._trim(msgs, 16384)
    assert out[-1]["content"] == "x" * 5000  # newest result whole
    assert sum(len(m.get("content") or "") for m in out) < 16384 * 0.7 * 3.2 + 2000
    assert out[1]["role"] != "tool"  # never a result without its call
    assert out[0]["content"] == "goal"


def test_output_is_shortened_head_and_tail():
    from burrow import coder
    text = "\n".join(f"line {i}" for i in range(1000))
    out = coder._short_output(text)
    assert "line 0" in out and "line 999" in out and "left out" in out


# ---------- the sandbox itself ----------

def test_container_is_locked_down():
    from burrow import sandbox
    spec = sandbox.container_spec("abc123abc123", "ls", False, "burrow_burrow-data",
                                  {"mem_mb": 4096, "cpus": 4, "timeout_min": 20})
    hc = spec["HostConfig"]
    assert spec["NetworkDisabled"] is True and hc["NetworkMode"] == "none"
    assert spec["User"] == "1000:1000" and hc["Privileged"] is False and hc["CapDrop"] == ["ALL"]
    assert "no-new-privileges" in hc["SecurityOpt"] and hc["ReadonlyRootfs"] is True
    assert hc["Memory"] == hc["MemorySwap"] == 4096 * 1024 * 1024 and hc["PidsLimit"] > 0
    targets = {m["Target"]: m for m in hc["Mounts"]}
    assert set(targets) == {"/work", "/cache"}  # nothing else: no Docker socket, no models, no settings
    assert targets["/work"]["VolumeOptions"]["Subpath"] == "code/abc123abc123"
    assert "Binds" not in hc and "DeviceRequests" not in hc  # no PC folders, no graphics card
    online = sandbox.container_spec("abc123abc123", "ls", True, "v", {"mem_mb": 1024, "cpus": 1, "timeout_min": 1})
    assert online["NetworkDisabled"] is False and online["HostConfig"]["NetworkMode"] == "bridge"


class FakeDocker(httpx.AsyncBaseTransport):
    def __init__(self, data_dir):
        self.calls = []
        self.data_dir = str(data_dir)
        self.killed = False

    async def handle_async_request(self, request):
        path, method = request.url.path, request.method
        self.calls.append((method, path))
        if path == "/version":
            return httpx.Response(200, json={"ApiVersion": "1.47"})
        if path.startswith("/images/"):
            return httpx.Response(200, json={})
        if path == "/containers/burrow/json":
            return httpx.Response(200, json={"Mounts": [{"Type": "volume", "Name": "burrow_burrow-data",
                                                          "Destination": self.data_dir}]})
        if path == "/containers/create":
            self.spec = json.loads(request.content)
            return httpx.Response(201, json={"Id": "c1"})
        if path.endswith("/logs"):
            return httpx.Response(200, content=b"compiling\nBUILD SUCCESSFUL\n")
        if path.endswith("/wait"):
            return httpx.Response(200, json={"StatusCode": 0})
        if path.endswith("/kill"):
            self.killed = True
        if path == "/containers/c1/json":
            return httpx.Response(200, json={"State": {"OOMKilled": False}})
        return httpx.Response(204)


def test_sandbox_run_with_fake_docker(monkeypatch):
    from burrow import config, sandbox
    fake = FakeDocker(config.DATA_DIR)
    monkeypatch.setattr(sandbox, "docker_transport", fake)
    (sandbox.CODE_DIR / "aaaaaaaaaaaa").mkdir(exist_ok=True)
    out = []
    res = asyncio.run(sandbox.run("aaaaaaaaaaaa", "./gradlew build", internet=False, on_output=out.append))
    assert res["exit"] == 0 and "BUILD SUCCESSFUL" in "".join(out)
    assert fake.spec["HostConfig"]["Mounts"][0]["Source"] == "burrow_burrow-data"
    assert ("DELETE", "/containers/c1") in fake.calls  # the container is always removed
    assert (sandbox.CACHE_DIR / "gradle" / "gradle.properties").read_text().count("/opt/jdk21") == 1
    st = asyncio.run(sandbox.status())
    assert st["ready"] and st["api_ok"]


def test_sandbox_refuses_when_ram_is_low(monkeypatch):
    from burrow import sandbox, warm
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 24000, "available_mb": 5000})
    (sandbox.CODE_DIR / "bbbbbbbbbbbb").mkdir(exist_ok=True)
    with pytest.raises(sandbox.SandboxError) as e:
        asyncio.run(sandbox.run("bbbbbbbbbbbb", "ls", internet=False, on_output=lambda s: None))
    assert e.value.code == "low_ram"


def test_old_docker_is_explained(monkeypatch):
    from burrow import config, sandbox

    class Old(FakeDocker):
        async def handle_async_request(self, request):
            if request.url.path == "/version":
                return httpx.Response(200, json={"ApiVersion": "1.43"})
            return await super().handle_async_request(request)

    monkeypatch.setattr(sandbox, "docker_transport", Old(config.DATA_DIR))
    st = asyncio.run(sandbox.status())
    assert not st["ready"] and "too old" in st["note"]


def test_clean_terminal_output():
    from burrow import sandbox
    assert sandbox.clean("\x1b[1mBold\x1b[0m\n10%\r50%\r100%\ndone") == "Bold\n100%\ndone"


def test_no_online_calls_without_a_click(client):
    """Privacy: making an empty or web project, or looking at the page, never goes online."""
    from burrow import coder
    assert coder.STARTERS["empty"].get("repo") is None
    r = client.post("/api/code/projects", json={"name": "Quiet", "starter": "empty"}).json()
    assert r["task"] is None


def test_end_to_end_with_the_engine(client, monkeypatch):
    """The real path: model loaded by the helper itself (fit checks), streamed tool calls from llama-server parsed,
    approvals, a command in the (fake) sandbox, finish."""
    from conftest import write_gguf
    from burrow import config, db, main, sandbox
    write_gguf(config.LLM_DIR / "someone__Coder-GGUF" / "coder-Q4_K_M.gguf")
    main.scan_local_models()
    m = next(x for x in db.list_models() if x["repo"] == "someone/Coder-GGUF")
    client.put("/api/code/settings", json={"code_model": m["id"], "code_ctx": 16384})

    async def fake_run(project_id, command, *, internet, on_output, handle=None):
        on_output("index.html\nall good\n")
        return {"exit": 0, "seconds": 0.2, "timed_out": False, "oom": False, "stopped": False}

    monkeypatch.setattr(sandbox, "run", fake_run)
    pid = client.post("/api/code/projects", json={"name": "E2E", "starter": "web"}).json()["project"]["id"]
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "Change the heading"}).json()["id"]
    for kind in ("change", "run"):
        t = wait_state(client, tid, ("waiting_ok", "error"), timeout=30)
        assert t["state"] == "waiting_ok", t["events"][-2:]
        client.post(f"/api/code/tasks/{tid}/answer", json={"event": pending(t, kind)["n"], "allow": True})
    t = wait_state(client, tid, ("done", "error"), timeout=30)
    assert t["state"] == "done", t["events"][-2:]
    from burrow import coder, llm
    assert "(made by the helper)</h1>" in (coder.project_root(pid) / "index.html").read_text()
    st = llm.manager.status()
    assert st["model_id"] == m["id"] and st["ctx"] >= 16384  # loaded for the task, with the longer memory
    kinds = [e["kind"] for e in t["events"]]
    assert kinds.count("thought") == 6 and "status" in kinds and t["plan"][0]["text"] == "Look at the page"
    assert t["model"] == m["name"]
    client.put("/api/code/settings", json={"code_model": "auto"})
    client.post("/api/models/unload")


def test_plan_helpers_and_finish_guard(client, fake_model):
    from burrow import coder
    plan = [{"text": "a", "done": True}, {"text": "b"}, {"text": "c"}]
    assert coder.current_step(plan) == 1
    assert coder.current_step([{"text": "a"}, {"text": "b", "doing": True}]) == 1
    assert coder.current_step([{"text": "a", "done": True}]) == -1
    assert "step 2: b" in coder.plan_nudge({"plan": plan}) and "[>] 2. b" in coder.plan_text({"plan": plan})
    assert "update_plan" in coder.plan_nudge({"plan": []})
    pid = client.post("/api/code/projects", json={"name": "Guard", "starter": "web"}).json()["project"]["id"]
    s = fake_model([
        ("update_plan", {"steps": [{"text": "One"}, {"text": "Two"}]}),
        ("finish", {"summary": "Early."}),
        ("finish", {"summary": "Really done."}),
    ])
    tid = client.post(f"/api/code/projects/{pid}/tasks", json={"text": "Do two things"}).json()["id"]
    t = wait_state(client, tid, ("done",))
    tool_msgs = [m["content"] for m in s.seen[-1] if m["role"] == "tool"]
    assert any("plan still has steps" in m for m in tool_msgs)
    assert "Really done." in t["events"][-1]["text"]
