"""v0.52.0: Build and check stays in the chat (with a test in Minecraft after it), the self-check finds missing
classes and stray braces, and replies remember how long they took and the steps Burrow took."""
import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf

HERE = Path(__file__).parent
SECOND = (HERE / "fixtures" / "glowcap_second.md").read_text()


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


# ---------------------------------------------------------------- the self-check

def test_lint_finds_the_mistakes_from_bens_second_answer():
    from burrow import coding
    probs = coding.lint(SECOND)
    assert any("ModRegistries.java" in p and "extra or wrong `}`" in p for p in probs), probs
    assert any("`ModBlocks.GLOWCAP`" in p and "declared in ModRegistries" in p for p in probs), probs
    assert not any("LOGGER" in p or "Identifier" in p for p in probs), probs


def test_unknown_classes_stay_quiet_on_good_code():
    from burrow import coding
    one_file = "`A.java`\n```java\npackage a;\npublic class A { int x = Helper.VALUE; }\n```\n"
    assert not coding._unknown_classes([b for b in coding.code_blocks(one_file)])  # one file may lean on others
    two = ("`a/A.java`\n```java\npackage a;\nimport net.minecraft.world.level.block.Block;\n"
           "public class A extends Block {\n  public A() { super(Properties.of()); }\n"
           "  static final int MAX = Math.max(1, B.SIZE);\n}\n```\n"
           "`a/B.java`\n```java\npackage a;\npublic class B { public static final int SIZE = 3; }\n```\n")
    blocks = [b for b in coding.code_blocks(two) if b["lang"] == "java"]
    assert coding._unknown_classes(blocks) == []
    assert not any("extra" in p or "never closed" in p for p in coding.lint(two))


def test_coding_rules_say_not_to_leave_textures_to_the_user():
    from burrow import coding
    assert "Build and check" in coding.RULES and "textures" in coding.RULES


# ---------------------------------------------------------------- the chat

@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Build-GGUF" / "build-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        m = next(x for x in c.get("/api/models").json() if x["repo"] == "someone/Build-GGUF")
        assert c.post(f"/api/models/{m['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
        yield c


def test_reply_remembers_time_and_steps(client, monkeypatch):
    from burrow import coding, db
    monkeypatch.setattr(coding, "online_ok", lambda: False)
    conv = client.post("/api/conversations", json={}).json()
    sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "fake mod code in python please"}))
    msg = db.list_messages(conv["id"])[-1]
    stats = json.loads(msg["stats"])
    assert stats["secs"] >= 0 and stats["tokens"] > 0
    assert any("Checked the code" in s["text"] for s in stats["steps"]), stats
    got = client.get(f"/api/conversations/{conv['id']}").json()["messages"][-1]
    assert json.loads(got["stats"])["steps"] == stats["steps"]


def test_build_and_check_stays_in_the_chat(client, monkeypatch):
    from burrow import coder, db, sandbox

    async def ready():
        return {"ready": True, "note": ""}
    started = {}

    async def fake_build(t, starter, text):
        started.update(task=t["id"], starter=starter, text=text)
    monkeypatch.setattr(sandbox, "status", ready)
    monkeypatch.setattr(coder, "_starter_then_build", fake_build)
    conv = db.create_conversation("Glowcap", None, "")
    reply = db.add_message(conv["id"], "assistant", SECOND)
    r = client.post("/api/code/from-chat", json={"conversation_id": conv["id"], "message_id": reply["id"],
                                                 "build": True, "test": True}).json()
    t = coder.load_task(r["task"])
    assert t["allow_edits"] is True and t["test_after"] is True
    assert t["from_chat"] == {"conversation_id": conv["id"], "message_id": reply["id"]}
    builds = db.get_conversation(conv["id"])["settings"]["builds"]
    assert builds[reply["id"]] == {"task": r["task"], "project": r["project"]["id"], "test": True}
    assert "test_in_game" in client.get("/api/code/settings").json()


def test_passing_build_opens_minecraft(monkeypatch):
    from burrow import coder, mctest
    monkeypatch.setenv("BURROW_MCTEST_ANY", "1")
    calls = []

    async def fake_start(pid):
        calls.append(pid)
        return {}
    monkeypatch.setattr(mctest, "start", fake_start)
    monkeypatch.setattr(coder, "save_task", lambda t: None)
    t = {"id": "tt", "project_id": "p1", "events": [], "state": "done"}
    asyncio.run(coder._test_in_game(t))
    assert calls == ["p1"] and t["tested"] and "opening Minecraft" in t["events"][-1]["text"]

    monkeypatch.delenv("BURROW_MCTEST_ANY")
    monkeypatch.setattr(mctest.sys, "platform", "linux")
    t2 = {"id": "t2", "project_id": "p2", "events": [], "state": "done"}
    asyncio.run(coder._test_in_game(t2))
    assert calls == ["p1"] and "Windows" in t2["events"][-1]["text"]


# ---------------------------------------------------------------- Ben's texture page

def test_js_check_finds_a_row_without_quotes():
    from burrow import coding
    page = ('<html><body><script>\nconst v=[{dirt:[\n  "8b6b",\n  8b6b4a9b7b5a7b5b3a\n  "7b5b"\n]}];\n'
            '</script></body></html>')
    probs = coding.js_problems(page, "html")
    assert probs and "missing comma" in probs[0] or "follows another value" in probs[0], probs
    assert coding.js_balance('const a = ["x", "y"]; f(a, b); for (const k of o) {}; x = /a/gi.test(s);') == ""
    assert coding.js_balance('f("a" "b")') != ""


@pytest.mark.parametrize("text,what,kind", [
    ("Make me a texture for a new grass block in Minecraft, four variants", "grass block", "block"),
    ("can you make a minecraft texture for a ruby sword", "ruby sword", "item"),
])
def test_texture_requests(text, what, kind):
    from burrow import coding
    assert coding.texture_request(text) == {"what": what, "kind": kind}


@pytest.mark.parametrize("text", ["why does my minecraft texture show purple and black",
                                  "add the texture to my mod code in java", "make a texture for my story cover",
                                  "Make me a Minecraft mod for 1.21 Fabric that adds copper tools (pickaxe, axe, shovel, "
                                  "sword, hoe) with their own textures and crafting recipes."])
def test_not_texture_requests(text):
    from burrow import coding
    assert coding.texture_request(text) is None


def test_texture_in_chat_goes_to_game_art(client, monkeypatch):
    """v0.87.0: textures asked for in a chat go to the Pixel Designer; with no chat model that can run, they still
    go to the Game art texture maker (it needs only the picture model)."""
    from burrow import db, designer, gameart
    asked = {}
    real = designer.check
    monkeypatch.setattr(designer, "check", lambda kind="texture": {**real(kind), "verdict": "none"})

    async def fake_start(body):
        asked.update(what=body.what, kind=body.kind)
        return {"id": "art123"}
    monkeypatch.setattr(gameart, "start_texture", fake_start)
    conv = client.post("/api/conversations", json={}).json()
    evs = sse(client.post(f"/api/conversations/{conv['id']}/chat",
                          json={"content": "Make me a texture for a new grass block in Minecraft"}))
    assert asked == {"what": "grass block", "kind": "block"}
    assert [e["type"] for e in evs] == ["user", "step", "content", "done"]
    c = db.get_conversation(conv["id"])
    msg = db.list_messages(conv["id"])[-1]
    assert c["settings"]["art"] == {msg["id"]: "art123"} and "Game art" in msg["content"]


def test_thinking_written_into_the_reply_moves_to_thought_process(client, monkeypatch):
    from burrow import db, llm
    orig = llm.manager.chat_stream

    async def thinking_in_text(messages, gen):
        for t in ["Let me draft the rows. Row0: ccdc", "</think>", "Here is the answer."]:
            yield {"type": "content", "text": t}
        yield {"type": "finish", "reason": "stop"}
    monkeypatch.setattr(llm.manager, "chat_stream", thinking_in_text)
    conv = client.post("/api/conversations", json={}).json()
    sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hello there"}))
    msg = db.list_messages(conv["id"])[-1]
    assert msg["content"] == "Here is the answer." and "draft the rows" in msg["reasoning"]
    assert orig
